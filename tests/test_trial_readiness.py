"""Installed-API coverage diagnostics are not a trial pass or permission."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import shutil
import subprocess
import pytest
from fastapi.testclient import TestClient
from nexus import trial_readiness as ready
from nexus import forward_trial_review as trial
from nexus.forward_trial_reconciliation import MAX_BUNDLE_BYTES
from test_forward_trial_review import (database,rewrite_first_outcome_decision,
    write_reconciliation_bundle,START)


def snapshot(path,owner=None):
    result={}
    for p in path.rglob('*'):
        if not p.is_file():continue
        if owner is not None and p==owner.path:
            owner.validate()
            position=os.lseek(owner._fd,0,os.SEEK_CUR)
            try:
                os.lseek(owner._fd,0,os.SEEK_SET)
                content=os.read(owner._fd,2)
            finally:os.lseek(owner._fd,position,os.SEEK_SET)
        else:content=p.read_bytes()
        result[str(p.relative_to(path))]=content
    return result


def recovery_snapshot(*,halted=False,new_intents_allowed=True,
        lifecycle_intake_allowed=True,journal_present=False,orders=None,
        ordinary_commands_remaining=20,intents_remaining=4,
        intent_count=96,intent_limit=100,ordinary_intent_limit=100,
        ordinary_intents_remaining=4,exit_intent_reserve_active=False,
        exit_intents_remaining=0,total_commands_remaining=1021,
        control_commands_reserved=1001,initialized=False,account=None,
        portfolio_reconciled=False):
    return dict(journal_present=journal_present,halted=halted,
        orders=[] if orders is None else orders,capacity=dict(
            ordinary_commands_remaining=ordinary_commands_remaining,
            intents_remaining=intents_remaining,intent_count=intent_count,
            intent_limit=intent_limit,
            ordinary_intent_limit=ordinary_intent_limit,
            ordinary_intents_remaining=ordinary_intents_remaining,
            exit_intent_reserve_active=exit_intent_reserve_active,
            exit_intents_remaining=exit_intents_remaining,
            total_commands_remaining=total_commands_remaining,
            control_commands_reserved=control_commands_reserved,
            new_intents_allowed=new_intents_allowed,
            lifecycle_intake_allowed=lifecycle_intake_allowed),
        execution_account=dict(initialized=initialized,account=account),
        portfolio_reconciled=portfolio_reconciled)


def test_absent_history_forecasts_quote_room_without_creating_anything(tmp_path):
    path=tmp_path/'unused'/'paper_forward.sqlite3'
    report=ready.build(path,now=START+72*3600)
    assert report['status']=='NO_RETAINED_HISTORY' and report['review'] is None and not path.parent.exists()
    cap=report['quote_capacity'];assert cap['estimated_additional_observations']==51841 and cap['room_for_additional_requested_window']
    event_cap=report['event_capacity'];assert event_cap['estimated_additional_events']==103685 and event_cap['room_for_additional_requested_window']
    admission_cap=report['exchange_admission_capacity']
    assert admission_cap['retained']==0
    assert admission_cap['remaining']==admission_cap['limit']
    assert admission_cap['estimated_additional_admissions']==51841
    assert admission_cap['room_for_additional_requested_window']
    sessions=report['session_capacity'];assert sessions['retained']==0 and sessions['remaining']==sessions['limit'] and sessions['room_for_additional_session']
    orders=report['order_capacity']
    assert not orders['journal_present'] and orders['next_cycle_reserve_clear']
    assert orders['total_commands_remaining']==10000
    assert orders['control_commands_reserved']==orders['required_control_command_reserve']==1001
    assert orders['emergency_control_reserve_clear']
    assert orders['commands_per_cycle_upper_bound']==12 and orders['intents_per_cycle_upper_bound']==2
    assert orders['next_cycle_commands_required']==14
    assert orders['estimated_upper_bound_commands']==51841*12+2
    assert not orders['room_for_conservative_requested_window']
    assert report['capacity_horizon']==dict(cycles=500,span_seconds=2495,
        limiting_factors=['order_ids'],command_shortfall=613095,
        intent_shortfall=102682,requested_window_fits=False)
    owner=report['local_owner_quiescence']
    assert owner['checked'] and owner['state']=='OWNER_PATH_ABSENCE_BOUND'
    assert owner['retained_history_requires_owner_lock'] and not owner['owner_file_created']
    assert all(report[k] is False for k in trial.FLAGS)
    week=ready.build(path,hours=168,now=START+168*3600)
    assert not week['quote_capacity']['room_for_additional_requested_window']
    assert not week['event_capacity']['room_for_additional_requested_window']


@pytest.mark.parametrize('commands,expected',[(8653,720),(8654,721)])
def test_trial_horizon_counts_first_observation_and_setup_once(tmp_path,commands,expected):
    class Gateway:
        def recovery_report(self):
            return recovery_snapshot(ordinary_commands_remaining=commands,
                total_commands_remaining=commands+1001,intents_remaining=1442,
                intent_count=0,intent_limit=1442,ordinary_intent_limit=1442,
                ordinary_intents_remaining=1442)
    report=ready.build(tmp_path/'unused'/'paper_forward.sqlite3',hours=1,
        now=START+3600,order_gateway=Gateway())
    horizon=report['capacity_horizon']
    assert horizon['cycles']==expected
    assert horizon['span_seconds']==(expected-1)*5
    assert horizon['requested_window_fits']==(expected==721)
    assert horizon['command_shortfall']==8654-commands
    assert horizon['intent_shortfall']==0
    assert horizon['limiting_factors']==(['ordinary_commands','order_ids']
        if expected==721 else ['ordinary_commands'])
    assert not (tmp_path/'unused').exists()


def test_trial_horizon_event_overhead_and_session_exhaustion(tmp_path,monkeypatch):
    path=tmp_path/'unused'/'paper_forward.sqlite3'
    monkeypatch.setattr(ready.forward_event_evidence,'LIMIT',10)
    monkeypatch.setattr(ready.forward_evidence,'LIMIT',3)
    horizon=ready.build(path,now=START+72*3600)['capacity_horizon']
    assert horizon['cycles']==3 and horizon['span_seconds']==10
    assert horizon['limiting_factors']==['quotes','events']
    monkeypatch.setattr(ready,'SESSION_LIMIT',0)
    horizon=ready.build(path,now=START+72*3600)['capacity_horizon']
    assert horizon['cycles']==horizon['span_seconds']==0
    assert horizon['limiting_factors']==['sessions']
    assert not path.parent.exists()


def test_owner_absence_binding_survives_windows_style_path_normalization(tmp_path,monkeypatch):
    root=tmp_path/'unused';path=root/'paper_forward.sqlite3'
    owner=root/'paper_forward.owner.lock'
    normalized_owner=root/'PAPER_FORWARD.OWNER.LOCK'
    original_resolve=Path.resolve
    def windows_style_resolve(self,*args,**kwargs):
        if self==owner:return normalized_owner
        return original_resolve(self,*args,**kwargs)
    monkeypatch.setattr(Path,'resolve',windows_style_resolve)
    report=ready.build(path,now=START+72*3600)
    assert report['status']=='NO_RETAINED_HISTORY'
    assert report['local_owner_quiescence']['state']=='OWNER_PATH_ABSENCE_BOUND'
    assert not root.exists()


def test_retained_injected_history_remains_review_and_file_bytes_unchanged(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True),(5,True),(10,True)],trial.INJECTED,'STOPPED')]);before=snapshot(tmp_path)
    from nexus.forward_ownership import ForwardOwnership
    owner=ForwardOwnership(tmp_path);owner.acquire();owner.release();before=snapshot(tmp_path)
    report=ready.build(path,hours=1,now=START+3600)
    assert report['review']['injected_observations']==3 and not report['review']['declared_coverage_target_met']
    assert report['review']['retained_sessions']==1 and report['session_capacity']['retained']==1
    assert report['quote_capacity']['retained']==3 and report['quote_capacity']['remaining']==99997
    admission_cap=report['exchange_admission_capacity']
    assert admission_cap['retained']==0
    assert admission_cap['remaining']==admission_cap['limit']
    assert snapshot(tmp_path)==before
    assert report['local_owner_quiescence']['state']=='LOCAL_OWNER_LEASE_HELD_DURING_REVIEW'
    assert all(report[k] is False and report['review'][k] is False for k in trial.FLAGS)


def test_exchange_admission_capacity_tracks_retained_markers_and_blocks_false_room(
        tmp_path,monkeypatch):
    monkeypatch.setattr(ready.forward_evidence,'ADMISSION_LIMIT',2)
    path=database(tmp_path,monkeypatch,[([(0,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    from nexus.forward_ownership import ForwardOwnership
    owner=ForwardOwnership(tmp_path);owner.acquire();owner.release()
    before=snapshot(tmp_path)

    report=ready.build(path,hours=1,now=START+3600)

    capacity=report['exchange_admission_capacity']
    assert capacity==dict(retained=1,limit=2,remaining=1,
        estimated_additional_admissions=721,
        room_for_additional_requested_window=False,
        scope=('One durable exchange-admission marker per estimated policy-cadence '
            'observation; no reservation, source attestation, uptime, execution or '
            'automatic pruning.'))
    assert report['quote_capacity']['room_for_additional_requested_window']
    assert report['capacity_horizon']['cycles']==1
    assert report['capacity_horizon']['span_seconds']==0
    assert report['capacity_horizon']['limiting_factors']==['exchange_admissions']
    assert snapshot(tmp_path)==before


def test_readiness_preserves_unreconciled_modeled_execution_blocker_without_order_journal(
        tmp_path,monkeypatch):
    monkeypatch.setattr(trial,'MINIMUM_SECONDS',3600)
    points=[(i,True) for i in range(0,3601,5)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY')
    from nexus.forward_ownership import ForwardOwnership
    owner=ForwardOwnership(tmp_path);owner.acquire();owner.release()
    before=snapshot(tmp_path)
    report=ready.build(path,hours=1,now=START+3600)
    assert report['review']['declared_coverage_target_met'] is True
    assert report['review']['modeled_execution_events_in_window']==1
    assert report['review']['bundle_bound_modeled_execution_events_in_window']==0
    assert report['review']['unreconciled_modeled_execution_events_in_window']==1
    assert report['review']['reconciliation_bundle_sha256'] is None
    assert report['review']['incident_free_coverage_target_met'] is False
    assert 'MODELED_EXECUTION_LOCAL_BUNDLE_NOT_BOUND' in report['review'][
        'review_reasons']
    assert report['order_capacity']['journal_present'] is False
    assert not (tmp_path/'order_lifecycle.sqlite3').exists()
    assert snapshot(tmp_path)==before


def test_explicit_reconciliation_bundle_binds_modeled_execution_without_authority(
        tmp_path,monkeypatch):
    monkeypatch.setattr(trial,'MINIMUM_SECONDS',3600)
    points=[(i,True) for i in range(0,3601,5)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY')
    bundle_path=tmp_path/'trial-reconciliation.json'
    write_reconciliation_bundle(path,bundle_path)
    from nexus.forward_ownership import ForwardOwnership
    owner=ForwardOwnership(tmp_path);owner.acquire();owner.release()
    before=snapshot(tmp_path)

    report=ready.build(path,hours=1,now=START+3600,
        reconciliation_bundle=bundle_path)

    review=report['review']
    assert review['modeled_execution_events_in_window']==1
    assert review['bundle_bound_modeled_execution_events_in_window']==1
    assert review['unreconciled_modeled_execution_events_in_window']==0
    assert review['reconciliation_bundle_sha256']==hashlib.sha256(
        bundle_path.read_bytes()).hexdigest()
    assert 'MODELED_EXECUTION_LOCAL_BUNDLE_NOT_BOUND' not in review[
        'review_reasons']
    assert review['operational_incidents_present'] is False
    assert review['incident_free_coverage_target_met'] is True
    assert all(report[key] is False and review[key] is False
        for key in trial.FLAGS)
    assert snapshot(tmp_path)==before


def test_reconciliation_bundle_replacement_during_capacity_review_fails_closed(
        tmp_path,monkeypatch):
    points=[(i,True) for i in range(0,6)]
    path=database(tmp_path,monkeypatch,[(points,trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'SELL')
    bundle_path=tmp_path/'trial-reconciliation.json'
    write_reconciliation_bundle(path,bundle_path)
    raw=bundle_path.read_bytes()
    from nexus.forward_ownership import ForwardOwnership
    owner=ForwardOwnership(tmp_path);owner.acquire();owner.release()
    from nexus.durable_orders import DurableOrderGateway
    original=DurableOrderGateway.recovery_report
    def replace_bundle_after_retained_review(self):
        result=original(self)
        bundle_path.rename(tmp_path/'retired-reconciliation.json')
        bundle_path.write_bytes(raw)
        return result
    monkeypatch.setattr(DurableOrderGateway,'recovery_report',
        replace_bundle_after_retained_review)

    with pytest.raises(ValueError,
            match='^TRIAL_READINESS_FILE_SET_CHANGED$'):
        ready.build(path,hours=1,now=START+3600,
            reconciliation_bundle=bundle_path)


def test_reconciliation_bundle_without_retained_history_is_not_credited(
        tmp_path):
    root=tmp_path/'unused';root.mkdir()
    path=root/'paper_forward.sqlite3'
    bundle_path=root/'trial-reconciliation.json'
    bundle_path.write_bytes(b'{}')
    before=snapshot(root)

    with pytest.raises(ValueError,
            match='^TRIAL_READINESS_BUNDLE_WITHOUT_HISTORY$'):
        ready.build(path,hours=1,now=START+3600,
            reconciliation_bundle=bundle_path)
    assert snapshot(root)==before


def test_oversized_reconciliation_bundle_is_rejected_before_composite_hashing(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY')
    bundle_path=tmp_path/'trial-reconciliation.json'
    bundle_path.write_bytes(b'x'*(MAX_BUNDLE_BYTES+1))
    from nexus.forward_ownership import ForwardOwnership
    owner=ForwardOwnership(tmp_path);owner.acquire();owner.release()
    before=snapshot(tmp_path)

    with pytest.raises(ValueError,
            match='^TRIAL_READINESS_RECONCILIATION_BUNDLE_CAP$'):
        ready.build(path,hours=1,now=START+3600,
            reconciliation_bundle=bundle_path)
    assert snapshot(tmp_path)==before


def test_reconciliation_bundle_growth_after_preflight_keeps_readiness_cap(
        tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY')
    bundle_path=tmp_path/'trial-reconciliation.json'
    write_reconciliation_bundle(path,bundle_path)
    from nexus.forward_ownership import ForwardOwnership
    owner=ForwardOwnership(tmp_path);owner.acquire();owner.release()
    original=ready.check_existing
    preflight_complete=False
    def grow_after_preflight(candidate,maximum,prefix,**kwargs):
        nonlocal preflight_complete
        result=original(candidate,maximum,prefix,**kwargs)
        if Path(candidate)==bundle_path and maximum==MAX_BUNDLE_BYTES and not preflight_complete:
            preflight_complete=True
            bundle_path.write_bytes(b'x'*(MAX_BUNDLE_BYTES+1))
        return result
    review_called=False
    def reject_review(*args,**kwargs):
        nonlocal review_called
        review_called=True
        raise AssertionError('oversized bundle reached semantic review')
    monkeypatch.setattr(ready,'check_existing',grow_after_preflight)
    monkeypatch.setattr(trial,'review',reject_review)

    with pytest.raises(ValueError,
            match='^TRIAL_READINESS_RECONCILIATION_BUNDLE_CAP$'):
        ready.build(path,hours=1,now=START+3600,
            reconciliation_bundle=bundle_path)
    assert preflight_complete and not review_called


def test_bundle_path_position_survives_windows_owner_normalization(
        tmp_path,monkeypatch):
    root=tmp_path/'unused';root.mkdir()
    path=root/'paper_forward.sqlite3'
    bundle_path=root/'trial-reconciliation.json';bundle_path.write_bytes(b'{}')
    owner=root/'paper_forward.owner.lock'
    normalized_owner=root/'PAPER_FORWARD.OWNER.LOCK'
    original_resolve=Path.resolve
    def windows_style_resolve(self,*args,**kwargs):
        if self==owner:return normalized_owner
        return original_resolve(self,*args,**kwargs)
    observed={}
    from contextlib import contextmanager
    @contextmanager
    def capture_scope(scope_root,paths,*,owner_index=None,history_index=0,
            maximum_bytes=None,cap_codes=None):
        observed.update(paths=paths,owner_index=owner_index,
            maximum_bytes=maximum_bytes,cap_codes=cap_codes)
        yield 'OWNER_PATH_ABSENCE_BOUND'
    monkeypatch.setattr(Path,'resolve',windows_style_resolve)
    monkeypatch.setattr(ready,'_readiness_scope',capture_scope)

    with pytest.raises(ValueError,
            match='^TRIAL_READINESS_BUNDLE_WITHOUT_HISTORY$'):
        ready.build(path,hours=1,now=START+3600,
            reconciliation_bundle=bundle_path)
    assert observed['owner_index']==3
    assert observed['paths'][3]==normalized_owner
    assert observed['paths'][4]==bundle_path
    assert observed['maximum_bytes'][4]==MAX_BUNDLE_BYTES
    assert observed['cap_codes'][4]=='RECONCILIATION_BUNDLE_CAP'


def test_bundle_requires_path_bound_order_gateway(tmp_path):
    class Gateway:
        def recovery_report(self):
            raise AssertionError('unbound custom gateway must not be reviewed')
    root=tmp_path/'unused';root.mkdir()
    bundle_path=root/'trial-reconciliation.json';bundle_path.write_bytes(b'{}')

    with pytest.raises(ValueError,match=(
            '^TRIAL_READINESS_RECONCILIATION_REQUIRES_PATH_BOUND_GATEWAY$')):
        ready.build(root/'paper_forward.sqlite3',hours=1,now=START+3600,
            order_gateway=Gateway(),reconciliation_bundle=bundle_path)


def test_reconciliation_bundle_cannot_resolve_outside_trial_root(
        tmp_path,monkeypatch):
    root=tmp_path/'trial';root.mkdir()
    path=database(root,monkeypatch,[([(0,True)],trial.PUBLIC,'STOPPED')],
        admissions=True)
    rewrite_first_outcome_decision(path,'BUY')
    external=tmp_path/'external';external.mkdir()
    external_bundle=external/'trial-reconciliation.json'
    write_reconciliation_bundle(path,external_bundle)
    linked_bundle=root/'trial-reconciliation.json'
    try:linked_bundle.symlink_to(external_bundle)
    except OSError:pytest.skip('local filesystem cannot create file symlink')
    from nexus.forward_ownership import ForwardOwnership
    owner=ForwardOwnership(root);owner.acquire();owner.release()
    review_called=False
    original=trial.review
    def observe_review(*args,**kwargs):
        nonlocal review_called
        review_called=True
        return original(*args,**kwargs)
    monkeypatch.setattr(trial,'review',observe_review)

    with pytest.raises(ValueError,
            match='^TRIAL_READINESS_STORAGE_ROOT_MISMATCH$'):
        ready.build(path,hours=1,now=START+3600,
            reconciliation_bundle=linked_bundle)
    assert not review_called


def test_order_gateway_path_cannot_resolve_outside_trial_root(tmp_path):
    root=tmp_path/'trial';root.mkdir()
    external=tmp_path/'external';external.mkdir()
    external_order=external/'order_lifecycle.sqlite3'
    linked_order=root/'order_lifecycle.sqlite3'
    try:linked_order.symlink_to(external_order)
    except OSError:pytest.skip('local filesystem cannot create file symlink')
    recovery_called=False
    class Gateway:
        def _path(self):return linked_order
        def recovery_report(self):
            nonlocal recovery_called
            recovery_called=True
            raise AssertionError('outside-root journal reached recovery')

    with pytest.raises(ValueError,
            match='^TRIAL_READINESS_STORAGE_ROOT_MISMATCH$'):
        ready.build(root/'paper_forward.sqlite3',hours=1,now=START+3600,
            order_gateway=Gateway())
    assert not recovery_called


def test_retained_review_never_reopens_owner_marker_through_generic_guard(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True)],trial.INJECTED,'STOPPED')])
    from nexus.forward_ownership import ForwardOwnership
    owner=ForwardOwnership(tmp_path);owner.acquire();owner.release()
    original=ready.check_existing
    def reject_owner_reopen(candidate,*args,**kwargs):
        if Path(candidate).name=='paper_forward.owner.lock':
            raise AssertionError('owner marker must use its locking descriptor')
        return original(candidate,*args,**kwargs)
    monkeypatch.setattr(ready,'check_existing',reject_owner_reopen)
    report=ready.build(path,hours=1,now=START+3600)
    assert report['local_owner_quiescence']['state']=='LOCAL_OWNER_LEASE_HELD_DURING_REVIEW'


def test_owner_replacement_before_readiness_lease_fails_closed(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[([(0,True)],trial.INJECTED,'STOPPED')])
    from nexus.forward_ownership import ForwardOwnership
    owner=ForwardOwnership(tmp_path);owner.acquire();owner.release()
    original=ForwardOwnership.acquire_existing
    def replace_before_acquire(self):
        self.path.rename(tmp_path/'retired-owner.lock')
        self.path.write_bytes(b'0')
        return original(self)
    monkeypatch.setattr(ForwardOwnership,'acquire_existing',replace_before_acquire)
    with pytest.raises(ValueError,match='^TRIAL_READINESS_FILE_SET_CHANGED$'):
        ready.build(path,hours=1,now=START+3600)


@pytest.mark.parametrize('kind',['journal','wal','shm','corrupt','hardlink','oversized'])
def test_unsafe_history_is_not_opened_recovered_or_echoed(tmp_path,monkeypatch,kind):
    path=database(tmp_path,monkeypatch,[])
    if kind in ('journal','wal','shm'):Path(str(path)+'-'+kind).write_bytes(b'PRIVATE_RETAINED_SIDECAR')
    elif kind=='corrupt':path.write_bytes(b'PRIVATE_BAD_HISTORY')
    elif kind=='hardlink':os.link(path,tmp_path/'retained-copy')
    else:
        from nexus.sqlite_journal_guard import check_existing
        monkeypatch.setattr('nexus.sqlite_journal_guard.check_existing',lambda path,maximum,prefix:check_existing(path,16,prefix))
    before=snapshot(tmp_path)
    with pytest.raises((ValueError,sqlite3.Error)):ready.build(path,now=START+3600)
    assert snapshot(tmp_path)==before


@pytest.mark.parametrize('hours',[0,2,True,169])
def test_unsupported_windows_fail_without_io(tmp_path,hours):
    with pytest.raises(ValueError):ready.build(tmp_path/'missing',hours=hours,now=START)
    assert not list(tmp_path.iterdir())


def test_api_fixed_path_errors_no_start_and_missing_history_no_creation(tmp_path,monkeypatch):
    from nexus import app as backend
    from nexus.durable_orders import DurableOrderGateway
    root=tmp_path/'unused';monkeypatch.setattr(backend,'research_order_gateway',DurableOrderGateway(root/'orders.sqlite3'))
    client=TestClient(backend.app)
    response=client.get('/api/paper/forward/trial-readiness')
    assert response.status_code==200 and response.json()['review'] is None and response.headers['cache-control']=='no-store'
    assert client.get('/api/paper/forward/trial-readiness?hours=2').status_code==422
    assert client.post('/api/paper/forward/trial-readiness').status_code==405
    assert not root.exists()
    root.mkdir();path=root/'paper_forward.sqlite3';path.write_bytes(b'PRIVATE_BROKEN_HISTORY');before=snapshot(root)
    response=client.get('/api/paper/forward/trial-readiness')
    assert response.status_code==503 and response.json()=={'detail':'TRIAL_HISTORY_REVIEW_REQUIRED'}
    assert snapshot(root)==before


@pytest.mark.parametrize("admissions", [False, True])
def test_portal_explains_retained_trial_blockers(tmp_path, monkeypatch, admissions):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node required for actual controller")
    path = database(tmp_path, monkeypatch, [
        ([(0, True), (5, True), (10, True)], trial.PUBLIC, 'STOPPED')
    ], admissions=admissions)
    if admissions:
        rewrite_first_outcome_decision(path, 'BUY')
    from nexus.forward_ownership import ForwardOwnership
    owner = ForwardOwnership(tmp_path)
    owner.acquire()
    owner.release()
    before = snapshot(tmp_path)
    report = ready.build(path, hours=72, now=START + 3600)
    reason = ('MODELED_EXECUTION_LOCAL_BUNDLE_NOT_BOUND' if admissions
              else 'LEGACY_EXCHANGE_ADMISSIONS_UNBOUND')
    assert reason in report['review']['review_reasons']
    script = Path(__file__).resolve().parents[1] / 'tools' / 'trial_readiness_smoke.cjs'
    result = subprocess.run([node, str(script), '--retained'], input=json.dumps(report),
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    expected = ('lack a matching reconciliation bundle' if admissions
                else 'lack durable exchange admission records')
    assert expected in result.stdout
    assert 'local coverage target is not met' in result.stdout
    assert snapshot(tmp_path) == before


def test_actual_trial_controller():
    node=shutil.which('node')
    if not node:pytest.skip('Node required for actual controller')
    result=subprocess.run([node,str(Path(__file__).resolve().parents[1]/'tools/trial_readiness_smoke.cjs')],capture_output=True,text=True,timeout=15)
    assert result.returncode==0,result.stderr


def test_order_capacity_snapshot_is_read_only_and_uses_retained_position_reserve(tmp_path):
    class Gateway:
        def recovery_report(self):
            return recovery_snapshot(journal_present=True,
                ordinary_intent_limit=99,ordinary_intents_remaining=3,
                exit_intent_reserve_active=True,exit_intents_remaining=1,
                initialized=True,
                account=dict(positions={'BTC-USD':'fixture'}),
                portfolio_reconciled=True)
    report=ready.build(tmp_path/'unused'/'paper_forward.sqlite3',hours=1,now=START+3600,order_gateway=Gateway())
    capacity=report['order_capacity']
    assert capacity['retained_position'] and capacity['commands_per_cycle_upper_bound']==12
    assert capacity['intents_per_cycle_upper_bound']==2
    assert capacity['next_cycle_commands_required']==4
    assert capacity['next_cycle_intents_required']==1
    assert capacity['next_cycle_reserve_clear']
    assert not capacity['room_for_conservative_requested_window'] and not (tmp_path/'unused').exists()


@pytest.mark.parametrize('positions',[
    {'ETH-USD':dict(quantity='1',entry='100')},
    {
        'BTC-USD':dict(quantity='1',entry='100'),
        'ETH-USD':dict(quantity='1',entry='100'),
    },
])
def test_foreign_retained_position_cannot_receive_trial_capacity(
        tmp_path,positions):
    class Gateway:
        def recovery_report(self):
            return recovery_snapshot(journal_present=True,
                ordinary_intent_limit=99,ordinary_intents_remaining=3,
                exit_intent_reserve_active=True,exit_intents_remaining=1,
                initialized=True,account=dict(positions=positions),
                portfolio_reconciled=True)

    with pytest.raises(ValueError,
            match='^TRIAL_READINESS_BTC_ONLY_ACCOUNT_REQUIRED$'):
        ready.build(tmp_path/'unused'/'paper_forward.sqlite3',hours=1,
            now=START+3600,order_gateway=Gateway())

    assert not (tmp_path/'unused').exists()


def test_existing_exit_mandate_cannot_zero_multi_cycle_intent_bound(tmp_path):
    mandate=dict(id='exit',product='BTC-USD',side='SELL',provider='nexus_local_paper',
        tier='terrestrial',status='SIMULATED_ACK_ONLY',
        intent_scope='POSITION_REDUCING_EXIT',expected_position_quantity='1',
        reduction_quantity='1',notional='200',sent_to_broker=False,
        live_orders_enabled=False)
    position=dict(quantity='1',entry='100')
    class Gateway:
        def recovery_report(self):
            return recovery_snapshot(journal_present=True,orders=[mandate],
                ordinary_commands_remaining=8999,intents_remaining=0,
                intent_count=1000,intent_limit=1000,
                ordinary_intent_limit=999,ordinary_intents_remaining=0,
                exit_intent_reserve_active=True,exit_intents_remaining=0,
                total_commands_remaining=10000,
                new_intents_allowed=False,initialized=True,
                account=dict(positions={'BTC-USD':position}),
                portfolio_reconciled=True)

    report=ready.build(tmp_path/'unused'/'paper_forward.sqlite3',hours=1,
        now=START+3600,order_gateway=Gateway())

    capacity=report['order_capacity']
    assert capacity['retained_position']
    assert capacity['estimated_cycle_observations'] > 1
    assert capacity['next_cycle_commands_required']==4
    assert capacity['next_cycle_intents_required']==0
    assert report['capacity_horizon']['cycles']==1
    assert report['capacity_horizon']['limiting_factors']==['order_ids']
    assert capacity['estimated_upper_bound_intents'] > 0
    assert capacity['estimated_upper_bound_commands']==(
        4+(capacity['estimated_cycle_observations']-1)*12)
    assert capacity['estimated_upper_bound_intents']==(
        (capacity['estimated_cycle_observations']-1)*2)
    assert capacity['next_cycle_reserve_clear']
    assert not capacity['room_for_conservative_requested_window']
    assert not (tmp_path/'unused').exists()


def test_retained_position_requires_dedicated_exit_intent_capacity(tmp_path):
    position=dict(quantity='1',entry='100')
    class Gateway:
        def recovery_report(self):
            return recovery_snapshot(journal_present=True,
                ordinary_commands_remaining=4,
                total_commands_remaining=1005,initialized=True,
                account=dict(positions={'BTC-USD':position}),
                portfolio_reconciled=True)

    report=ready.build(tmp_path/'unused'/'paper_forward.sqlite3',hours=1,
        now=START+3600,order_gateway=Gateway())

    capacity=report['order_capacity']
    assert capacity['next_cycle_commands_required']==4
    assert capacity['next_cycle_intents_required']==1
    assert not capacity['next_cycle_reserve_clear']
    assert report['capacity_horizon']['cycles']==0
    assert report['capacity_horizon']['limiting_factors']==['order_ids']
    assert not (tmp_path/'unused').exists()


def test_first_start_capacity_includes_one_time_account_setup_commands(tmp_path):
    class Gateway:
        def recovery_report(self):
            return recovery_snapshot(ordinary_commands_remaining=12,
                total_commands_remaining=1013)

    report=ready.build(tmp_path/'unused'/'paper_forward.sqlite3',hours=1,
        now=START+3600,order_gateway=Gateway())

    capacity=report['order_capacity']
    assert capacity['next_cycle_commands_required']==14
    assert capacity['estimated_upper_bound_commands']==(
        14+(capacity['estimated_cycle_observations']-1)*12)
    assert not capacity['next_cycle_reserve_clear']
    assert not (tmp_path/'unused').exists()


@pytest.mark.parametrize(('initialized','reconciled'),(
    (1,False),(False,0),(None,False),(False,None)))
def test_account_setup_capacity_flags_require_exact_booleans(
        tmp_path,initialized,reconciled):
    class Gateway:
        def recovery_report(self):
            return dict(journal_present=False,orders=[],capacity=dict(
                ordinary_commands_remaining=20,intents_remaining=4,
                intent_count=96,intent_limit=100,ordinary_intent_limit=100,
                ordinary_intents_remaining=4,exit_intent_reserve_active=False,
                exit_intents_remaining=0,total_commands_remaining=1021,
                control_commands_reserved=1001,lifecycle_intake_allowed=True),
                execution_account=dict(initialized=initialized,account=None),
                portfolio_reconciled=reconciled)
    with pytest.raises(ValueError,
            match='^TRIAL_READINESS_ORDER_CAPACITY_INVALID$'):
        ready.build(tmp_path/'unused'/'paper_forward.sqlite3',hours=1,
            now=START+3600,order_gateway=Gateway())
    assert not (tmp_path/'unused').exists()


def test_depleted_control_reserve_blocks_trial_capacity_without_io(tmp_path):
    class Gateway:
        def recovery_report(self):
            return recovery_snapshot(journal_present=True,
                ordinary_commands_remaining=0,
                total_commands_remaining=1000,
                control_commands_reserved=1000,
                new_intents_allowed=False,lifecycle_intake_allowed=False)
    report=ready.build(tmp_path/'unused'/'paper_forward.sqlite3',hours=1,
        now=START+3600,order_gateway=Gateway())
    capacity=report['order_capacity']
    assert capacity['required_control_command_reserve']==1001
    assert not capacity['emergency_control_reserve_clear']
    assert report['capacity_horizon']['cycles']==0
    assert 'control_reserve' in report['capacity_horizon']['limiting_factors']
    assert not capacity['next_cycle_reserve_clear']
    assert not capacity['room_for_conservative_requested_window']
    assert not (tmp_path/'unused').exists()


def test_ordinary_command_capacity_must_exclude_control_reserve(tmp_path):
    class Gateway:
        def recovery_report(self):
            return dict(journal_present=False,orders=[],capacity=dict(
                ordinary_commands_remaining=20,intents_remaining=4,
                ordinary_intents_remaining=4,
                intent_count=96,intent_limit=100,ordinary_intent_limit=100,
                exit_intent_reserve_active=False,exit_intents_remaining=0,
                total_commands_remaining=1001,control_commands_reserved=1001,
                lifecycle_intake_allowed=True),execution_account=dict(
                    initialized=False,account=None),portfolio_reconciled=False)

    with pytest.raises(ValueError,
            match='^TRIAL_READINESS_ORDER_CAPACITY_INVALID$'):
        ready.build(tmp_path/'unused'/'paper_forward.sqlite3',hours=1,
            now=START+3600,order_gateway=Gateway())

    assert not (tmp_path/'unused').exists()


@pytest.mark.parametrize(('halted','new_intents','lifecycle'),(
    (True,True,True),
    (False,False,True),
    (False,True,False),
    (1,True,True),
    (False,1,True),
))
def test_halt_and_capacity_authority_must_be_exact_and_consistent(
        tmp_path,halted,new_intents,lifecycle):
    class Gateway:
        def recovery_report(self):
            return recovery_snapshot(halted=halted,
                new_intents_allowed=new_intents,
                lifecycle_intake_allowed=lifecycle)

    with pytest.raises(ValueError,
            match='^TRIAL_READINESS_ORDER_CAPACITY_INVALID$'):
        ready.build(tmp_path/'unused'/'paper_forward.sqlite3',hours=1,
            now=START+3600,order_gateway=Gateway())

    assert not (tmp_path/'unused').exists()


def test_real_halted_gateway_reports_no_trial_intake_room(tmp_path):
    from nexus.durable_orders import DurableOrderGateway
    gateway=DurableOrderGateway(tmp_path/'order_lifecycle.sqlite3')
    gateway.emergency_halt()
    before=snapshot(tmp_path)

    report=ready.build(tmp_path/'paper_forward.sqlite3',hours=1,
        now=START+3600,order_gateway=gateway)

    capacity=report['order_capacity']
    assert capacity['emergency_control_reserve_clear'] is True
    assert capacity['next_cycle_reserve_clear'] is False
    assert report['capacity_horizon']['cycles']==0
    assert 'order_intake' in report['capacity_horizon']['limiting_factors']
    assert capacity['room_for_conservative_requested_window'] is False
    assert snapshot(tmp_path)==before


def test_independent_emergency_latch_blocks_trial_intake_room_read_only(
        tmp_path):
    from nexus import emergency_intent

    order_path=tmp_path/'order_lifecycle.sqlite3'
    emergency_intent.persist(order_path)
    before=snapshot(tmp_path)

    report=ready.build(tmp_path/'paper_forward.sqlite3',hours=1,
        now=START+3600)

    cut=report['independent_emergency_cut']
    assert cut['requested'] is True
    assert cut['status']=='CANONICAL_REQUESTED'
    assert cut['stable'] is True
    assert report['capacity_horizon']['cycles']==0
    assert report['capacity_horizon']['limiting_factors']==['emergency_cut']
    capacity=report['order_capacity']
    assert capacity['lifecycle_intake_allowed'] is True
    assert capacity['next_cycle_reserve_clear'] is False
    assert capacity['room_for_conservative_requested_window'] is False
    assert snapshot(tmp_path)==before


def test_malformed_independent_emergency_latch_blocks_trial_room_read_only(
        tmp_path):
    latch=tmp_path/'emergency_cut.intent'
    latch.write_bytes(b'INCOMPLETE')
    before=snapshot(tmp_path)

    report=ready.build(tmp_path/'paper_forward.sqlite3',hours=1,
        now=START+3600)

    assert report['independent_emergency_cut']==dict(
        status='PRESENT_UNVERIFIED',requested=True,stable=False,
        canonical=False,record_sha256=None,read_only=True)
    capacity=report['order_capacity']
    assert capacity['next_cycle_reserve_clear'] is False
    assert capacity['room_for_conservative_requested_window'] is False
    assert snapshot(tmp_path)==before


def test_emergency_latch_published_during_readiness_blocks_trial_room(
        tmp_path):
    from nexus import emergency_intent

    order_path=tmp_path/'order_lifecycle.sqlite3'
    class Gateway:
        def recovery_report(self):
            emergency_intent.persist(order_path)
            return recovery_snapshot()

    report=ready.build(tmp_path/'paper_forward.sqlite3',hours=1,
        now=START+3600,order_gateway=Gateway())

    assert report['independent_emergency_cut']==dict(
        status='CHANGED_DURING_REVIEW',requested=True,stable=False,
        canonical=False,record_sha256=None,read_only=True)
    capacity=report['order_capacity']
    assert capacity['next_cycle_reserve_clear'] is False
    assert capacity['room_for_conservative_requested_window'] is False


def test_invalid_emergency_cut_review_schema_fails_closed(tmp_path,
        monkeypatch):
    monkeypatch.setattr(ready.emergency_intent,'_TRUSTED_REVIEW_SAMPLE',
        lambda _path: (dict(status='CLEAR',requested=False),None))

    with pytest.raises(ValueError,
            match='^TRIAL_READINESS_EMERGENCY_CUT_INVALID$'):
        ready.build(tmp_path/'paper_forward.sqlite3',hours=1,
            now=START+3600)


@pytest.mark.parametrize('capacity',[
    dict(ordinary_commands_remaining=20,intents_remaining=4,
        total_commands_remaining=1021,lifecycle_intake_allowed=True),
    dict(ordinary_commands_remaining=20,intents_remaining=4,
        total_commands_remaining=1021,control_commands_reserved=1000,
        lifecycle_intake_allowed=True),
    dict(ordinary_commands_remaining=20,intents_remaining=4,
        total_commands_remaining=1021,control_commands_reserved=1001,
        lifecycle_intake_allowed=1),
])
def test_invalid_control_capacity_schema_fails_closed_without_io(tmp_path,capacity):
    class Gateway:
        def recovery_report(self):
            return dict(journal_present=False,capacity=capacity,
                execution_account=dict(initialized=False,account=None),
                portfolio_reconciled=False)
    with pytest.raises(ValueError,match='^TRIAL_READINESS_ORDER_CAPACITY_INVALID$'):
        ready.build(tmp_path/'unused'/'paper_forward.sqlite3',hours=1,
            now=START+3600,order_gateway=Gateway())
    assert not (tmp_path/'unused').exists()


def test_late_forward_history_appearance_invalidates_absent_review(tmp_path):
    path=tmp_path/'paper_forward.sqlite3'
    class Gateway:
        def recovery_report(self):
            path.write_bytes(b'LATE_RETAINED_HISTORY')
            return dict(journal_present=False,capacity=dict(ordinary_commands_remaining=20,
                intents_remaining=4,ordinary_intents_remaining=4,
                intent_count=96,intent_limit=100,ordinary_intent_limit=100,
                exit_intent_reserve_active=False,exit_intents_remaining=0,
                total_commands_remaining=1021,control_commands_reserved=1001,
                lifecycle_intake_allowed=True),
                execution_account=dict(initialized=False,account=None),
                portfolio_reconciled=False)
    with pytest.raises(ValueError,match='^TRIAL_READINESS_FILE_SET_CHANGED$'):
        ready.build(path,hours=1,now=START+3600,order_gateway=Gateway())


def test_late_order_journal_mutation_invalidates_composite_result(tmp_path,monkeypatch):
    from nexus.durable_orders import DurableOrderGateway
    gateway=DurableOrderGateway(tmp_path/'order_lifecycle.sqlite3')
    gateway.emergency_halt()
    original=DurableOrderGateway.recovery_report
    changed=False
    def mutate_after_review(self):
        nonlocal changed
        result=original(self)
        if not changed:
            changed=True
            self.reset();self.emergency_halt()
        return result
    monkeypatch.setattr(DurableOrderGateway,'recovery_report',mutate_after_review)
    with pytest.raises(ValueError,match='^TRIAL_READINESS_FILE_SET_CHANGED$'):
        ready.build(tmp_path/'paper_forward.sqlite3',hours=1,now=START+3600,
            order_gateway=gateway)


def test_late_portfolio_appearance_invalidates_composite_result(tmp_path,monkeypatch):
    from nexus.durable_orders import DurableOrderGateway
    gateway=DurableOrderGateway(tmp_path/'order_lifecycle.sqlite3')
    gateway.emergency_halt()
    original=DurableOrderGateway.recovery_report
    def create_after_review(self):
        result=original(self)
        (tmp_path/'paper_portfolio.sqlite3').write_bytes(b'LATE_PORTFOLIO')
        return result
    monkeypatch.setattr(DurableOrderGateway,'recovery_report',create_after_review)
    with pytest.raises(ValueError,match='^TRIAL_READINESS_FILE_SET_CHANGED$'):
        ready.build(tmp_path/'paper_forward.sqlite3',hours=1,now=START+3600,
            order_gateway=gateway)


def test_late_storage_root_replacement_invalidates_composite_result(tmp_path):
    root=tmp_path/'storage';root.mkdir();path=root/'paper_forward.sqlite3'
    class Gateway:
        def recovery_report(self):
            retired=tmp_path/'retired';root.rename(retired);root.mkdir()
            return dict(journal_present=False,capacity=dict(ordinary_commands_remaining=20,
                intents_remaining=4,ordinary_intents_remaining=4,
                intent_count=96,intent_limit=100,ordinary_intent_limit=100,
                exit_intent_reserve_active=False,exit_intents_remaining=0,
                total_commands_remaining=1021,control_commands_reserved=1001,
                lifecycle_intake_allowed=True),
                execution_account=dict(initialized=False,account=None),
                portfolio_reconciled=False)
    with pytest.raises(ValueError,match='^TRIAL_READINESS_STORAGE_ROOT_CHANGED$'):
        ready.build(path,hours=1,now=START+3600,order_gateway=Gateway())


def test_initial_sqlite_sidecar_is_rejected_without_mutation(tmp_path):
    path=tmp_path/'paper_forward.sqlite3';sidecar=Path(str(path)+'-journal')
    sidecar.write_bytes(b'PRIVATE_RETAINED_ROLLBACK')
    before=snapshot(tmp_path)
    with pytest.raises(ValueError,match='^TRIAL_READINESS_SQLITE_SIDECAR_REVIEW_REQUIRED$'):
        ready.build(path,hours=1,now=START+3600)
    assert snapshot(tmp_path)==before


def test_process_control_signal_is_not_replaced_by_late_file_change(tmp_path):
    path=tmp_path/'paper_forward.sqlite3'
    class Gateway:
        def recovery_report(self):
            path.write_bytes(b'LATE_RETAINED_HISTORY')
            raise KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        ready.build(path,hours=1,now=START+3600,order_gateway=Gateway())


def test_retained_history_without_existing_owner_lease_fails_closed(tmp_path,monkeypatch):
    path=database(tmp_path,monkeypatch,[]);before=snapshot(tmp_path)
    with pytest.raises(ValueError,match='^TRIAL_READINESS_OWNER_REVIEW_REQUIRED$'):
        ready.build(path,hours=1,now=START+3600)
    assert snapshot(tmp_path)==before


def test_active_forward_owner_blocks_trial_readiness_without_mutation(tmp_path):
    from nexus.forward_ownership import ForwardOwnership
    owner=ForwardOwnership(tmp_path);owner.acquire();before=snapshot(tmp_path,owner)
    try:
        with pytest.raises(ValueError,match='^TRIAL_READINESS_OWNER_REVIEW_REQUIRED$'):
            ready.build(tmp_path/'paper_forward.sqlite3',hours=1,now=START+3600)
        assert snapshot(tmp_path,owner)==before
    finally:owner.release()
