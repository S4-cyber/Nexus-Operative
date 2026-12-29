import json
import os
import sqlite3
import subprocess
import sys
import pytest
from nexus import forward_drill as drill
from nexus import paper_forward


@pytest.mark.parametrize('rounds',[0,21,-1,True,None,1.5,'3'])
def test_round_bound_rejects_before_launch(monkeypatch,rounds):
    monkeypatch.setattr(drill,'_child',lambda *args:pytest.fail('invalid input launched child'))
    with pytest.raises(ValueError,match='INVALID_FORWARD_DRILL_ROUNDS'):drill.run(rounds)


@pytest.mark.parametrize('launch',(
    drill._no_fill_crash,
    drill._repeated_interruption,
    drill._exchange_admission_crash,
))
def test_crash_drills_use_shared_bounded_windows_timeout(
        tmp_path,monkeypatch,launch):
    observed=[]

    def timeout(*args,**kwargs):
        observed.append(kwargs['timeout'])
        raise subprocess.TimeoutExpired(args[0],kwargs['timeout'])

    monkeypatch.setattr(drill.subprocess,'run',timeout)
    with pytest.raises(subprocess.TimeoutExpired):
        launch(tmp_path)
    assert observed==[drill.CRASH_CHILD_TIMEOUT_SECONDS]==[180]


def test_repeated_runner_drill_isolated_and_recovered(tmp_path,monkeypatch):
    data=tmp_path/'caller';data.mkdir();sentinel=data/'keep.txt';sentinel.write_text('untouched')
    monkeypatch.setenv('NEXUS_PORTABLE_DATA',str(data));before=dict(os.environ)
    report=drill.run(2)
    assert dict(os.environ)==before and list(data.iterdir())==[sentinel]
    assert report['passed'] and report['rounds']==2 and report['cycles']==28
    assert not report['application_accounts_changed'] and not report['target_validated']
    assert not report['release_approved'] and not report['broker_connected']
    recovered=report['recovered']
    assert recovered['flat'] and recovered['portfolio_reconciled'] and recovered['halted']
    assert recovered['forward_stopped'] and recovered['ownership_released']
    assert recovered['intermediate_event_policy_identity_rejected'] is True
    assert recovered['intermediate_event_lifecycle_rejected'] is True
    assert len(recovered['sessions'])==2
    assert all(s['quote_observations']==14 for s in recovered['sessions'])
    assert all(s['modeled_buy_orders']==s['modeled_sell_orders']==1 for s in recovered['sessions'])
    assert set(report['cycle_latency'])=={'p50_ms','p95_ms','p99_ms'}
    assert set(report['scheduler_cadence'])==drill.SCHEDULER_CADENCE_PUBLIC_KEYS
    assert report['scheduler_cadence']['passed']
    repeated=report['repeated_interruption']
    assert set(repeated)==drill.REPEATED_INTERRUPTION_PUBLIC_KEYS
    assert repeated['passed'] and repeated['process_exit_codes']==[77,78]
    assert repeated['interruptions']==2 and repeated['no_fill_attempts']==1
    assert all(repeated[key] is True for key in (
        'first_gap_stable','no_fill_digest_stable','fill_sequence_monotonic',
        'position_equation_preserved','explicit_review_action',
        'old_session_review_required','no_fill_session_review_required',
        'quote_outcome_gaps'))
    assert all(repeated[key] is False for key in (
        'automatic_repair','automatic_retries','automatic_restart','forward_enabled',
        'ownership_held','actual_provider_requests','broker_connected','live_orders_enabled',
        'release_approved'))


def test_fresh_review_fails_if_event_policy_negative_is_not_rejected(
        tmp_path,monkeypatch):
    baseline=drill._child(tmp_path,1)
    sessions=[item['session'] for item in baseline['recovered']['sessions']]
    monkeypatch.setenv('NEXUS_PORTABLE_DATA',str(tmp_path))
    monkeypatch.setattr(drill,'_intermediate_event_policy_identity_rejected',
        lambda *args:False)
    with pytest.raises(ValueError,match='FORWARD_DRILL_EVENT_POLICY_IDENTITY'):
        drill._review(sessions)


def test_fresh_review_fails_if_event_lifecycle_negative_is_not_rejected(
        tmp_path,monkeypatch):
    baseline=drill._child(tmp_path,1)
    sessions=[item['session'] for item in baseline['recovered']['sessions']]
    monkeypatch.setenv('NEXUS_PORTABLE_DATA',str(tmp_path))
    monkeypatch.setattr(drill,'_intermediate_event_lifecycle_rejected',
        lambda *args:False)
    with pytest.raises(ValueError,match='FORWARD_DRILL_EVENT_LIFECYCLE'):
        drill._review(sessions)


@pytest.mark.parametrize('damage',['ledger','quotes','missing'])
def test_fresh_review_rejects_damaged_retained_evidence(tmp_path,damage):
    baseline=drill._child(tmp_path,1);sessions=[s['session'] for s in baseline['recovered']['sessions']]
    if damage=='missing':(tmp_path/'paper_forward.sqlite3').unlink()
    elif damage=='ledger':
        with sqlite3.connect(tmp_path/'paper_portfolio.sqlite3') as db:
            db.execute("UPDATE meta SET value='1' WHERE key='cash'")
    else:
        with sqlite3.connect(tmp_path/'paper_forward.sqlite3') as db:
            db.execute("UPDATE forward_quote_heads SET head='corrupt'")
    with pytest.raises(ValueError,match='FORWARD_DRILL_CHILD_FAILED'):drill._child(tmp_path,1,sessions)


def test_cross_process_disagreement_is_not_passed(monkeypatch):
    calls=[]
    def child(*args):
        calls.append(args)
        return {'recovered':{'sessions':[{'session':'fixture'}]}} if len(calls)==1 else {'changed':True}
    monkeypatch.setattr(drill,'_child',child)
    with pytest.raises(ValueError,match='FRESH_PROCESS_DISAGREEMENT'):drill.run(1)


def test_cli_reports_injected_fixture_scope():
    # The complete CLI drill launches seven sequential children, each with the
    # production-independent 180-second fixture deadline, before running the
    # remaining in-process crash/durability treatments.  Keep one finite outer
    # bound without pre-empting those child hang detectors on slower Windows
    # runners.  This changes no runtime, transport or safety deadline.
    timeout=drill.CLI_CHILD_PROCESS_COUNT*drill.CRASH_CHILD_TIMEOUT_SECONDS+180
    result=subprocess.run([sys.executable,'-m','nexus.forward_drill','--rounds','1'],capture_output=True,text=True,timeout=timeout)
    assert result.returncode==0,result.stderr
    report=json.loads(result.stdout)
    assert report['mode']=='DISPOSABLE_FORWARD_RUNNER_DRILL' and report['cycles']==14


def test_cli_child_process_budget_names_every_sequential_launch():
    assert drill.CLI_CHILD_PROCESS_ROLES==(
        'baseline_exercise','fresh_process_replay','fault_injection',
        'no_fill_crash','repeated_interruption_fill_crash',
        'repeated_interruption_no_fill_crash','exchange_admission_crash')
    assert drill.CLI_CHILD_PROCESS_COUNT==len(drill.CLI_CHILD_PROCESS_ROLES)==7


def test_repeated_interruption_uses_one_history_and_never_resumes(tmp_path):
    result=drill._repeated_interruption(tmp_path)
    from contextlib import closing
    from nexus.feed_guard import GAP_WAIT
    with closing(sqlite3.connect(tmp_path/'paper_forward.sqlite3')) as db:
        events=[json.loads(row[0]) for row in db.execute(
            'SELECT detail FROM cycles WHERE at>=2000 ORDER BY id')]
    assert [event['decision'] for event in events]==['START','VETO','SELL','STOP','START']
    start,sample,confirmed,stop,restart=events
    assert start['session']==sample['session']==stop['session']!=restart['session']
    assert (sample['cycle'],confirmed['cycle'])==(1,2)
    assert (sample['decision'],sample['reason'])==('VETO',GAP_WAIT)
    assert sample['session']==confirmed['session']
    assert confirmed['at']>sample['at'] and confirmed['decision']=='SELL'
    assert set(result)==drill.REPEATED_INTERRUPTION_PUBLIC_KEYS
    assert result['mode']=='DISPOSABLE_REPEATED_INTERRUPTION_RECOVERY'
    assert result['process_exit_codes']==[77,78] and result['interruptions']==2
    assert result['first_gap_stable'] and result['no_fill_digest_stable']
    assert result['fill_sequence_monotonic'] and result['position_equation_preserved']
    assert result['explicit_review_action'] and result['old_session_review_required']
    assert result['no_fill_session_review_required'] and result['quote_outcome_gaps']
    assert not result['automatic_repair'] and not result['automatic_retries']
    assert not result['automatic_restart'] and not result['forward_enabled']
    assert not result['ownership_held'] and not result['actual_provider_requests']
def test_fault_injection_is_bounded_orderless_and_fail_closed(tmp_path):
    result=drill._faults(tmp_path)
    assert set(result)==drill.FAULT_PUBLIC_KEYS
    assert result['passed'] and result['orders_created']==0
    assert result['sessions_paused']==4 and result['ownership_released']
    assert result['actual_provider_requests'] is result['automatic_retries'] is False
    assert set(result['process_control_cleanup'])==drill.PROCESS_CONTROL_PUBLIC_KEYS
    for name,signal in (('keyboard_interrupt','KeyboardInterrupt'),
            ('system_exit','SystemExit')):
        case=result['process_control_cleanup'][name]
        assert set(case)==drill.PROCESS_CONTROL_CASE_PUBLIC_KEYS
        assert case['signal']==signal and case['worker_started']
        assert case['signal_observed'] and case['worker_stopped']
        assert case['runner_disabled'] and case['ownership_released']
        assert case['orders_created']==0 and case['stored_state']=='RUNNING'
        assert case['effective_state']=='STOPPED_WITHOUT_FINAL_RECORD'
        assert case['automatic_restart'] is False
    assert result['source_loss']['reasons']==['QUOTE_UNAVAILABLE_OR_INVALID']*3
    assert result['stale_quote']['reasons']==['QUOTE_UNAVAILABLE_OR_INVALID']*3
    assert result['clock_regression']['reasons']==['RUNTIME_CLOCK_DISCONTINUITY']
    assert result['invalid_clock']['reasons']==['INVALID_RUNTIME_CLOCK']
    for name in ('source_loss','stale_quote','clock_regression','invalid_clock'):
        case=result[name]
        assert case['worker_started'] and case['worker_paused_while_alive']
        assert case['cleanup_blocked_before_process_death'] and case['process_terminated']
        assert case['post_pause_fetches']==0 and case['automatic_restart'] is False
        assert case['stored_state']=='PAUSED' and case['paused']
        assert case['cold_reopen_disabled'] and case['cold_worker_alive'] is False
        assert case['cold_fetches_before_prepare']==0 and case['cold_ownership_available']
        assert case['ownership_released'] and case['new_session_distinct']
        assert case['order_hash_preserved'] and case['evidence_hash_preserved']
        assert case['failed_orders_sha256']==case['reopened_orders_sha256']
        assert case['failed_evidence_sha256']==case['reopened_evidence_sha256']
        assert len(case['failed_session'])==16 and len(case['failed_orders_sha256'])==64
        assert case['healthy_decision']=='HOLD'
        assert case['healthy_reason']=='WARMUP_REQUIRES_SIX_DISTINCT_TICKS'
        assert case['healthy_orders_created']==0
    for name in ('source_loss','stale_quote'):
        case=result[name]
        assert case['counts']=={'START':1,'VETO':2,'PAUSED':1}
        assert case['quote_observations']==case['rejected_observations']==3
        assert case['review_reasons']==[]
    for name in ('clock_regression','invalid_clock'):
        case=result[name]
        assert case['counts']=={'START':1,'PAUSED':1}
        assert case['quote_observations']==case['rejected_observations']==0
        assert case['review_reasons']==['NO_RECORDED_QUOTE_EVIDENCE']


def test_scheduler_cadence_uses_actual_worker_and_fails_closed(tmp_path):
    result=drill._scheduler_cadence(tmp_path)
    assert set(result)==drill.SCHEDULER_CADENCE_PUBLIC_KEYS
    assert result['passed'] and result['interval_seconds']==5
    assert result['nominal']['cycle_starts']==[100.0,105.0,110.0]
    assert result['nominal']['start_intervals']==[5.0,5.0]
    assert result['overrun']['cycle_starts']==[100.0,112.0]
    assert result['overrun']['start_intervals']==[12.0]
    assert result['overrun']['scheduler_reasons']==['SCHEDULER_OVERRUN']
    assert result['overrun']['cycle_duration_seconds']==7.0
    assert result['overrun']['overrun_seconds']==2.0
    expected={'invalid_clock':'INVALID_SCHEDULER_CLOCK',
        'clock_regression':'SCHEDULER_CLOCK_REGRESSION',
        'stalled_clock':'SCHEDULER_CLOCK_STALLED'}
    for name,reason in expected.items():
        assert result[name]['scheduler_reasons']==[reason]
    for name in ('nominal','overrun',*expected):
        case=result[name]
        assert set(case)==drill.SCHEDULER_CADENCE_CASE_PUBLIC_KEYS
        assert case['orders_created']==0 and case['stored_state']=='PAUSED'
        assert case['ownership_released'] and case['worker_stopped']
        assert case['burst_catchup_allowed'] is False
    for field in ('actual_provider_requests','automatic_retries','broker_connected',
            'live_orders_enabled','sustained_forward_accepted','release_approved'):
        assert result[field] is False


def test_scheduler_cadence_worker_budget_covers_durable_write_and_stop_bounds():
    assert drill.SCHEDULER_CADENCE_JOIN_TIMEOUT_SECONDS >= (
        paper_forward.DB_BUSY_TIMEOUT_MS / 1000
        + paper_forward.STOP_JOIN_TIMEOUT + 4)
    assert 0 < drill.SCHEDULER_CADENCE_CLEANUP_TIMEOUT_SECONDS <= 10


def test_scheduler_cadence_worker_timeout_requests_bounded_cleanup():
    class Stop:
        def __init__(self):self.calls=0
        def set(self):self.calls+=1

    class Worker:
        def __init__(self):self.joins=[];self.checks=0
        def join(self,timeout):self.joins.append(timeout)
        def is_alive(self):
            self.checks+=1
            return self.checks==1

    class Runner:
        def __init__(self):self._stop=Stop();self._thread=Worker()

    runner=Runner()
    with pytest.raises(ValueError,match='FORWARD_DRILL_SCHEDULER_WORKER_ALIVE'):
        drill._await_scheduler_cadence_worker(runner)
    assert runner._stop.calls==1
    assert runner._thread.joins==[
        drill.SCHEDULER_CADENCE_JOIN_TIMEOUT_SECONDS,
        drill.SCHEDULER_CADENCE_CLEANUP_TIMEOUT_SECONDS]
