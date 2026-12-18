import copy
import pytest
from nexus.recovery_drill import _child
from nexus.durable_orders import DurableOrderGateway
from nexus.paper_forward import PaperForwardRunner
from tools.installed_smoke import verify_recovery


def fixture(tmp_path,monkeypatch):
    expected=_child(tmp_path)
    monkeypatch.setenv('NEXUS_PORTABLE_DATA',str(tmp_path))
    g=DurableOrderGateway(tmp_path/'order_lifecycle.sqlite3');r=PaperForwardRunner(g)
    if g.recovery_report()['halted']:r.request_cut()
    def fetch(base,path):
        if path=='/api/execution/recovery':return g.recovery_report()
        if path.endswith('/evidence'):return r.evidence_report(expected['session'])
        if path.startswith('/api/execution/intent/'):return g.order_report(path.rsplit('/',1)[1])
        if path=='/api/paper/forward':return r.status()
        raise AssertionError(path)
    return expected,fetch


def test_installed_recovery_checker_validates_complete_fixture(tmp_path,monkeypatch):
    expected,fetch=fixture(tmp_path,monkeypatch)
    report=verify_recovery('local',expected,fetch)
    assert all(report.values())


@pytest.mark.parametrize('field',['account_sha256','order_sha256','quote_head_sha256','policy_sha256',
    'event_head_sha256','event_reconciliation_sha256','review_receipt_sha256',
    'review_reason_codes_sha256'])
def test_installed_checker_rejects_baseline_mismatch(tmp_path,monkeypatch,field):
    expected,fetch=fixture(tmp_path,monkeypatch)
    changed=copy.deepcopy(expected);changed[field]='wrong'
    with pytest.raises(AssertionError):verify_recovery('local',changed,fetch)


@pytest.mark.parametrize(('field','value'),(
    ('cut_evidence_stable',False),('cut_binding_verified',False),
    ('order_snapshot_stable',False)))
def test_installed_checker_rejects_unstable_review_receipt(
        tmp_path,monkeypatch,field,value):
    expected,fetch=fixture(tmp_path,monkeypatch)
    changed=copy.deepcopy(expected);changed[field]=value
    with pytest.raises(AssertionError):verify_recovery('local',changed,fetch)


def test_installed_checker_reads_legacy_eventless_fixture_as_incomplete(tmp_path,monkeypatch):
    import sqlite3
    expected,fetch=fixture(tmp_path,monkeypatch)
    for key in ('event_records','event_head_sha256','event_reconciliation_sha256',
                'quote_outcome_bijection','durable_order_outcomes_reconciled'):
        expected.pop(key)
    with sqlite3.connect(tmp_path/'paper_forward.sqlite3') as db:
        db.execute('DROP TABLE forward_events');db.execute('DROP TABLE forward_event_heads')
    assert all(verify_recovery('local',expected,fetch).values())


@pytest.mark.parametrize('mutation',[None,'event_id','no_fill','bound_no_fill',
    'old_digest','report_digest','missing_digest'])
def test_pinned_legacy_order_shape_preserves_both_digests(tmp_path,monkeypatch,mutation):
    """Old session digests omit event IDs; pinned order reports bind them."""
    import sqlite3
    from nexus.recovery_drill import fingerprint
    expected,fetch=fixture(tmp_path,monkeypatch)
    reports=[fetch('local','/api/execution/intent/'+oid) for oid in expected['session_order_ids']]
    historical=[dict(order=report['order'],quote_events=[
        {key:value for key,value in quote.items() if key!='event_id'}
        for quote in report['quote_events']]) for report in reports]
    expected['order_sha256']=fingerprint(historical)
    expected['order_report_sha256']=fingerprint([
        dict(order=report['order'],quote_events=report['quote_events'],
             no_fill_events=[{'unexpected':True}] if mutation=='bound_no_fill' else [])
        for report in reports])
    expected['fixture_source_commit']='1'*40
    expected['fixture_version']='0.340.252'
    for key in ('event_records','event_head_sha256','event_reconciliation_sha256',
                'quote_outcome_bijection','durable_order_outcomes_reconciled'):
        expected.pop(key)
    with sqlite3.connect(tmp_path/'paper_forward.sqlite3') as db:
        db.execute('DROP TABLE forward_events');db.execute('DROP TABLE forward_event_heads')
    def observed(base,path):
        result=fetch(base,path)
        if path.startswith('/api/execution/intent/'):
            if mutation=='event_id':result['quote_events'][0]['event_id']='different'
            if mutation in ('no_fill','bound_no_fill'):result['no_fill_events']=[{'unexpected':True}]
        return result
    if mutation=='old_digest':expected['order_sha256']='0'*64
    if mutation=='report_digest':expected['order_report_sha256']='0'*64
    if mutation=='missing_digest':expected.pop('order_report_sha256')
    if mutation is None:
        assert all(verify_recovery('local',expected,observed).values())
    else:
        with pytest.raises(AssertionError):verify_recovery('local',expected,observed)
