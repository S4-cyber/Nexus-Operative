"""Disposable cross-database recovery exercise with injected quotes, never market IO."""
import hashlib
import json
import os
from contextlib import closing
from pathlib import Path
import subprocess
import sys
import tempfile

CHILD_TIMEOUT_SECONDS=180
LIMITATIONS=('Temporary fixture and fresh Python processes; not a real-feed run, process-kill test, '
    'cross-version migration or independent release acceptance.')
PUBLIC_KEYS=frozenset(('mode','passed','verified_files','recovered','broker_connected',
    'live_orders_enabled','release_approved','limitations','cold_halt_independence'))
RECOVERED_PUBLIC_KEYS=frozenset(('session','halted','portfolio_reconciled','forward_stopped',
    'archived_session_orders','session_order_ids','order_sha256','account_sha256','quote_head_sha256',
    'quote_observations','policy_sha256','modeled_buy_orders','modeled_sell_orders','source_modes',
    'event_records','event_head_sha256','event_reconciliation_sha256',
    'review_receipt_sha256','review_reason_codes_sha256',
    'quote_outcome_bijection','durable_order_outcomes_reconciled','durable_fill_attempts_bound',
    'cut_evidence_stable','cut_binding_verified','order_snapshot_stable'))
COLD_HALT_CHECKS=('verified_halt_without_portfolio','clear_requires_portfolio_reconciliation',
    'positive_files_unchanged','negative_files_unchanged','engagement_remained_off',
    'root_retarget_crossing_rejected','clear_to_halt_crossing_rejected',
    'halt_to_clear_crossing_rejected','wal_mode_rejected',
    'missing_history_artifacts_rejected')
COLD_HALT_FLAGS=('broker_connected','live_orders_enabled','money_movement_enabled',
    'automatic_start','automatic_repair','release_approved')
COLD_HALT_PUBLIC_KEYS=frozenset(('mode','passed',*COLD_HALT_CHECKS,*COLD_HALT_FLAGS))


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'))


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def _review(session):
    from nexus.durable_orders import DurableOrderGateway
    from nexus.paper_forward import PaperForwardRunner
    root=Path(os.environ['NEXUS_PORTABLE_DATA'])
    # Missing database copies must fail rather than become fresh empty accounts.
    for name in ('order_lifecycle.sqlite3','paper_portfolio.sqlite3','paper_forward.sqlite3','portal_settings.sqlite3'):
        if not (root/name).is_file():raise ValueError('RECOVERY_DRILL_DATABASE_MISSING')
    gateway=DurableOrderGateway(root/'order_lifecycle.sqlite3')
    report=gateway.recovery_report()
    runner=PaperForwardRunner(gateway)
    # Match the application startup fence: a replay-verified durable halt must
    # publish the independent process-local cut before evidence is sealed.
    # Otherwise the direct baseline records a CLEAR cut while the packaged
    # application correctly records PROCESS_SIGNAL, making identical restored
    # journals produce different reconciliation and receipt hashes.
    if report['halted']:runner.request_cut()
    evidence=runner.evidence_report(session)
    orders=gateway.session_orders(session)
    if not report['halted'] or not report['portfolio_reconciled']:
        raise ValueError('RECOVERY_DRILL_HALT_OR_LINK_FAILED')
    if runner.status()['enabled'] or not evidence['local_consistency_ok']:
        raise ValueError('RECOVERY_DRILL_EVIDENCE_OR_RESUME_FAILED')
    if len(orders)!=2 or report['orders'] or report['execution_account']['account']['positions']:
        raise ValueError('RECOVERY_DRILL_ARCHIVE_OR_POSITION_FAILED')
    events=evidence['durable_event_evidence']
    receipt=evidence['review_receipt']
    if (not events['event_trace_complete'] or not events['quote_outcome_bijection'] or
            not events['durable_order_outcomes_reconciled'] or
            not events['durable_fill_attempts_bound']):
        raise ValueError('RECOVERY_DRILL_EVENT_RECONCILIATION_FAILED')
    if (not receipt['local_consistency_ok'] or receipt['reason_count'] or
            not receipt['cut_evidence_stable'] or not receipt['independent_cut_binding_verified'] or
            not receipt['order_snapshot_stable_during_review']):
        raise ValueError('RECOVERY_DRILL_REVIEW_RECEIPT_FAILED')
    return dict(session=session,halted=True,portfolio_reconciled=True,forward_stopped=True,
                archived_session_orders=len(orders),session_order_ids=[item['order']['id'] for item in orders],
                order_sha256=fingerprint(orders),account_sha256=fingerprint(report['execution_account']),
                quote_head_sha256=evidence['quote_evidence']['head_sha256'],
                quote_observations=evidence['quote_evidence']['observations'],
                policy_sha256=evidence['policy']['policy_sha256'],
                modeled_buy_orders=evidence['execution_crosscheck']['modeled_buy_orders'],
                modeled_sell_orders=evidence['execution_crosscheck']['modeled_sell_orders'],
                event_records=events['events'],event_head_sha256=events['head_sha256'],
                event_reconciliation_sha256=events['reconciliation_sha256'],
                review_receipt_sha256=receipt['receipt_sha256'],
                review_reason_codes_sha256=receipt['reason_codes_sha256'],
                quote_outcome_bijection=True,durable_order_outcomes_reconciled=True,
                durable_fill_attempts_bound=True,
                cut_evidence_stable=True,cut_binding_verified=True,
                order_snapshot_stable=True,
                source_modes=evidence['quote_evidence']['source_modes'])


def _create():
    from datetime import datetime,timezone
    from nexus.durable_orders import DurableOrderGateway
    from nexus.paper_forward import PaperForwardRunner
    from nexus.tier_permissions import configure
    configure('terrestrial',True)
    root=Path(os.environ['NEXUS_PORTABLE_DATA'])
    gateway=DurableOrderGateway(root/'order_lifecycle.sqlite3')
    clock: dict[str, float]={'now':1000,'price':100}
    def quote(product):
        return dict(product=product,provider='coinbase_exchange_public',read_only=True,orders_allowed=False,
                    bid=clock['price'],ask=clock['price']+.01,last=clock['price'],received_at=clock['now'],
                    exchange_time=datetime.fromtimestamp(clock['now'],timezone.utc).isoformat())
    runner=PaperForwardRunner(gateway,quote,lambda:clock['now'])
    runner.prepare('terrestrial')
    for i in range(7):
        clock.update(now=1000+i*5,price=100+i*.1)
        result=runner.single_cycle()
    if result['decision']!='BUY':raise ValueError('RECOVERY_DRILL_ENTRY_FAILED')
    configure('terrestrial',False)
    clock.update(now=1035,price=102)
    if runner.single_cycle()['decision']!='SELL':raise ValueError('RECOVERY_DRILL_EXIT_FAILED')
    runner.stop('DISPOSABLE_RECOVERY_DRILL')
    gateway.emergency_halt()
    gateway.archive_terminal('recovery_drill_archive')
    return _review(runner.status()['session'])


def _child(directory,session=None):
    expression='from nexus.recovery_drill import _create,_review; import json; print(json.dumps('+('_create()' if session is None else '_review('+repr(session)+')')+'))'
    env={**os.environ,'NEXUS_PORTABLE_DATA':str(directory)}
    # SQLite setup can be substantially slower on a busy hosted Windows runner
    # because antivirus and filesystem filters inspect each fresh database.  The
    # drill is an offline acceptance fixture, not a runtime latency contract, so
    # retain a bounded allowance that covers that platform without weakening any
    # recovery assertion.
    result=subprocess.run([sys.executable,'-c',expression],env=env,capture_output=True,text=True,
                          timeout=CHILD_TIMEOUT_SECONDS)
    if result.returncode:raise ValueError('RECOVERY_DRILL_CHILD_FAILED: '+result.stderr[-2000:])
    return json.loads(result.stdout)


def _cold_halt_status(directory):
    expression=('import json; from nexus import app; '
        'print(json.dumps(app.status(),sort_keys=True))')
    env={**os.environ,'NEXUS_PORTABLE_DATA':str(directory)}
    result=subprocess.run([sys.executable,'-c',expression],env=env,
        capture_output=True,text=True,timeout=CHILD_TIMEOUT_SECONDS)
    if result.returncode:raise ValueError('RECOVERY_DRILL_COLD_HALT_CHILD_FAILED')
    try:return json.loads(result.stdout)
    except ValueError:raise ValueError('RECOVERY_DRILL_COLD_HALT_REPORT_INVALID') from None


def _cold_halt_case(directory, *, halted):
    from nexus.durable_orders import DurableOrderGateway
    gateway=DurableOrderGateway(directory/'order_lifecycle.sqlite3')
    gateway.initialize_account(10000);gateway.link_portfolio()
    if halted:gateway.emergency_halt()
    portfolio=directory/'paper_portfolio.sqlite3'
    portfolio.write_bytes(b'disposable-corrupt-linked-portfolio')
    before={path.name:path.read_bytes() for path in directory.iterdir() if path.is_file()}
    status=_cold_halt_status(directory)
    after={path.name:path.read_bytes() for path in directory.iterdir() if path.is_file()}
    return status,before==after


def _cold_observation_crossings(root):
    """Exercise identity/content leases using disposable same-host journals."""
    from nexus.durable_orders import DurableOrderGateway

    retarget_root=root/'cross-retarget';retarget_root.mkdir()
    retarget=DurableOrderGateway(retarget_root/'order_lifecycle.sqlite3')
    retarget.emergency_halt()
    first=retarget.startup_recovery_report(include_binding=True)
    hidden=root/'cross-retarget-hidden';retarget_root.rename(hidden);retarget_root.mkdir()
    try:
        retarget.startup_recovery_report(expected_binding=first['_binding'],
            include_binding=True)
    except ValueError as error:
        root_retarget_rejected=str(error)=='ORDER_HISTORY_CHANGED'
    else:root_retarget_rejected=False
    retained_halt=DurableOrderGateway(
        hidden/'order_lifecycle.sqlite3').halt_recovery_report()['halted']

    clear_root=root/'cross-clear-halt';clear_root.mkdir()
    clear=DurableOrderGateway(clear_root/'order_lifecycle.sqlite3')
    clear.emergency_halt();clear.reset()
    clear_identity=clear._path().lstat()
    first=clear.startup_recovery_report(include_binding=True)
    clear.emergency_halt()
    same_clear_inode=os.path.samestat(clear_identity,clear._path().lstat())
    try:
        clear.startup_recovery_report(expected_binding=first['_binding'],
            include_binding=True)
    except ValueError as error:
        clear_to_halt_rejected=str(error)=='ORDER_HISTORY_CHANGED'
    else:clear_to_halt_rejected=False

    halt_root=root/'cross-halt-clear';halt_root.mkdir()
    halt=DurableOrderGateway(halt_root/'order_lifecycle.sqlite3')
    halt.emergency_halt()
    halt_identity=halt._path().lstat()
    first=halt.startup_recovery_report(include_binding=True)
    halt.reset()
    same_halt_inode=os.path.samestat(halt_identity,halt._path().lstat())
    try:
        halt.startup_recovery_report(expected_binding=first['_binding'],
            include_binding=True)
    except ValueError as error:
        halt_to_clear_rejected=str(error)=='ORDER_HISTORY_CHANGED'
    else:halt_to_clear_rejected=False

    wal_root=root/'cross-wal';wal_root.mkdir()
    wal=DurableOrderGateway(wal_root/'order_lifecycle.sqlite3')
    wal.emergency_halt();wal.reset()
    import sqlite3
    with closing(sqlite3.connect(wal._path())) as db,db:
        wal_enabled=db.execute('PRAGMA journal_mode=WAL').fetchone()==('wal',)
    try:wal.startup_recovery_report(include_binding=True)
    except ValueError as error:
        wal_rejected=str(error)=='ORDER_HISTORY_JOURNAL_MODE_UNSUPPORTED'
    else:wal_rejected=False

    missing_artifacts_rejected=True
    for label,suffix,expected_error in (
            ('journal','-journal','ORDER_HISTORY_JOURNAL_MODE_UNSUPPORTED'),
            ('wal','-wal','ORDER_HISTORY_JOURNAL_MODE_UNSUPPORTED'),
            ('shm','-shm','ORDER_HISTORY_JOURNAL_MODE_UNSUPPORTED'),
            ('rotation',None,'ORDER_ROTATION_RECOVERY_REQUIRED')):
        missing_root=root/('cross-missing-'+label);missing_root.mkdir()
        missing=DurableOrderGateway(missing_root/'order_lifecycle.sqlite3')
        retained=(missing_root/'nexus-order-rotation.intent' if suffix is None
            else Path(str(missing._path())+suffix))
        retained.write_bytes(b'disposable-retained-order-history')
        before=retained.read_bytes()
        try:missing.startup_recovery_report(include_binding=True)
        except ValueError as observed:
            rejected=str(observed)==expected_error
        else:rejected=False
        missing_artifacts_rejected=(missing_artifacts_rejected and rejected and
            not missing._path().exists() and retained.read_bytes()==before)

    return dict(
        root_retarget_crossing_rejected=root_retarget_rejected and retained_halt,
        clear_to_halt_crossing_rejected=clear_to_halt_rejected and same_clear_inode,
        halt_to_clear_crossing_rejected=halt_to_clear_rejected and same_halt_inode,
        wal_mode_rejected=wal_enabled and wal_rejected,
        missing_history_artifacts_rejected=missing_artifacts_rejected)


def _cold_halt_independence_trial(root):
    positive=root/'cold-halted';negative=root/'cold-clear'
    positive.mkdir();negative.mkdir()
    halted,positive_unchanged=_cold_halt_case(positive,halted=True)
    clear,negative_unchanged=_cold_halt_case(negative,halted=False)
    checks=dict(
        verified_halt_without_portfolio=(halted.get('halted') is True and
            halted.get('emergency_cut_state')=='VERIFIED'),
        clear_requires_portfolio_reconciliation=(clear.get('halted') is True and
            clear.get('emergency_cut_state')=='UNCONFIRMED'),
        positive_files_unchanged=positive_unchanged,
        negative_files_unchanged=negative_unchanged,
        engagement_remained_off=(halted.get('portal_enabled') is False and
            clear.get('portal_enabled') is False))
    checks.update(_cold_observation_crossings(root))
    return dict(mode='DISPOSABLE_COLD_EMERGENCY_HALT_INDEPENDENCE',passed=all(checks.values()),
        **checks,broker_connected=False,live_orders_enabled=False,
        money_movement_enabled=False,automatic_start=False,automatic_repair=False,
        release_approved=False)


def _require_cold_halt_independence(report):
    if (type(report) is not dict or frozenset(report)!=COLD_HALT_PUBLIC_KEYS or
            report.get('mode')!='DISPOSABLE_COLD_EMERGENCY_HALT_INDEPENDENCE' or
            report.get('passed') is not True or
            any(report.get(key) is not True for key in COLD_HALT_CHECKS) or
            any(report.get(key) is not False for key in COLD_HALT_FLAGS)):
        raise ValueError('RECOVERY_DRILL_COLD_HALT_INDEPENDENCE_FAILED')


def run():
    from nexus.recovery_bundle import backup,restore,verify,verify_restored_state
    with tempfile.TemporaryDirectory(prefix='nexus-recovery-drill-') as temporary:
        root=Path(temporary);data=root/'source';data.mkdir()
        baseline=_child(data)
        receipt=backup(data,root/'backup',application_closed=True)
        pin=receipt['manifest_sha256']
        verified=verify(root/'backup',expected_manifest_sha256=pin)
        restore(root/'backup',root/'restored',application_closed=True,expected_manifest_sha256=pin)
        verify_restored_state(root/'backup',root/'restored',application_closed=True,expected_manifest_sha256=pin)
        recovered=_child(root/'restored',baseline['session'])
        if baseline!=recovered:raise ValueError('RECOVERY_DRILL_RESTORED_STATE_DISAGREEMENT')
        # Fresh-process validation must not change any retained backup file.
        verify(root/'backup',expected_manifest_sha256=pin)
        cold_halt=_cold_halt_independence_trial(root)
        _require_cold_halt_independence(cold_halt)
        return dict(mode='DISPOSABLE_INJECTED_QUOTE_RECOVERY_DRILL',passed=True,
                    verified_files=len(verified['files']),recovered=recovered,
                    cold_halt_independence=cold_halt,
                    broker_connected=False,live_orders_enabled=False,release_approved=False,
                    limitations=LIMITATIONS)


def main():
    try:print(json.dumps(run(),sort_keys=True,indent=2))
    except (ValueError,OSError,subprocess.SubprocessError) as exc:
        raise SystemExit(f'Recovery drill failed: {exc}')


if __name__=='__main__':main()
