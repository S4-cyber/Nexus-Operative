"""Private composed review: mismatches, races and CLI privacy, no actual IO."""
import copy
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
import pytest
from nexus import paper_account_evidence_review as subject
from nexus import paper_observation_review as observations
from nexus import paper_credentials
from nexus.broker_request_journal import BrokerRequestJournal
from nexus.alpaca_paper_contract import canonical,preview
from test_paper_request_activity_acceptance import prepared

EPOCH=1792195200+18*3600


class EqualText(str):
    __hash__=str.__hash__
    def __eq__(self,other):return True
    def __ne__(self,other):return False


def options(root,prices=('98','100')):
    result,_,_=prepared(root,prices)
    account=result['expected_account_id']
    return dict(**result,
        opening_observation=observations._fixture_observation(account,'1000','0',EPOCH-2,EPOCH-1),
        closing_observation=observations._fixture_observation(account,'802','2',EPOCH+3,EPOCH+4))


def guarded_options(root,prices=('98','100')):
    result=options(root,prices);account=result['expected_account_id']
    return dict(result,
        pre_opening_observation=observations._fixture_observation(account,'1000','0',EPOCH-4,EPOCH-3),
        post_closing_observation=observations._fixture_observation(account,'802','2',EPOCH+6,EPOCH+7))


def snapshot(root):return tuple((p.name,p.read_bytes()) for p in sorted(root.iterdir()) if p.is_file())


def test_complete_bundle_reuses_one_history_without_writes_or_authority(tmp_path,monkeypatch):
    args=options(tmp_path);before=snapshot(tmp_path)
    monkeypatch.setattr(paper_credentials,'_vault',lambda:pytest.fail('vault access'))
    r=subject.review(**args)
    assert r['component_heads_agree'] and r['journals_rechecked_unchanged']
    assert r['journal_files_rechecked_unchanged'] and r['complete_accepted_history_replayed']
    assert r['local_request_terms_agree'] and r['inventory_arithmetic_evaluated']
    assert r['original_requests_reviewed']==1 and r['explicit_fills_reviewed']==2
    assert r['gross_only_ending_balances']=={'USD':'802','BTC':'2'}
    assert r['gross_only_minus_observed']=={'USD':'0','BTC':'0'}
    assert r['retained_fee_record_counts']=={'USD':0,'BTC':0}
    assert all(r[k] is False for k in subject.FLAGS) and r['status']=='REVIEW_REQUIRED'
    assert snapshot(tmp_path)==before and subject.review(**args)==r


def test_guarded_bundle_binds_all_components_without_writes_or_authority(tmp_path,monkeypatch):
    args=guarded_options(tmp_path);before=snapshot(tmp_path)
    monkeypatch.setattr(paper_credentials,'_vault',lambda:pytest.fail('vault access'))
    r=subject.review_with_stability_guards(**args)
    assert r['mode']=='PAPER_ACCOUNT_EVIDENCE_STABILITY_GUARD_REVIEW'
    assert r['policy']==subject.STABILITY_POLICY and r['stability_guard_bound']
    assert r['component_heads_agree'] and r['local_request_terms_agree']
    assert r['journal_files_rechecked_unchanged']
    assert r['guard_manifests_distinct'] and r['guard_windows_ordered']
    assert r['adjacent_guard_balances_stable'] and r['guard_retained_fill_events_absent']
    assert r['guard_declared_sources_agree']
    assert r['guard_collection_observed_fill_events_absent']
    assert r['guard_collection_observed_fee_events_absent']
    assert r['guard_retained_fee_date_overlaps_absent']
    assert r['accepted_declared_windows_cover_guard_envelope']
    assert r['gross_only_minus_observed']=={'USD':'0','BTC':'0'}
    assert r['account_evidence_review']['input_sha256']==r['account_evidence_sha256']
    assert r['stability_guard_review']['input_sha256']==r['stability_guard_sha256']
    assert all(r[k] is False for k in subject.FLAGS)
    assert snapshot(tmp_path)==before and subject.review_with_stability_guards(**args)==r


@pytest.mark.parametrize('entrypoint',('review','review_current'))
def test_pair_public_evidence_preflights_before_private_journal_discovery(
        tmp_path,monkeypatch,entrypoint):
    args=options(tmp_path);before=snapshot(tmp_path);called=False
    if entrypoint=='review_current':args=current_options(args)
    args['opening_observation']=[]
    def forbidden(*_args,**_kwargs):
        nonlocal called;called=True
        raise AssertionError('private journal discovery must not run')
    monkeypatch.setattr(subject,'_review_paths',forbidden)
    with pytest.raises(ValueError,match='PAPER_OBSERVATION_INVALID'):
        getattr(subject,entrypoint)(**args)
    assert called is False and snapshot(tmp_path)==before


@pytest.mark.parametrize('entrypoint',('review','review_current'))
@pytest.mark.parametrize('change',(
    'forged_expected_account','foreign_opening','foreign_closing'))
def test_pair_account_identity_preflights_before_private_journal_discovery(
        tmp_path,monkeypatch,entrypoint,change):
    args=options(tmp_path);before=snapshot(tmp_path);called=False
    if entrypoint=='review_current':args=current_options(args)
    if change=='forged_expected_account':
        args['expected_account_id']=EqualText(args['expected_account_id'])
        error='ACCOUNT_REFERENCE'
    else:
        field='opening_observation' if change=='foreign_opening' else 'closing_observation'
        args[field]=observations._fixture_observation(
            'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb','1000','0',EPOCH-2,EPOCH-1)
        error='ACCOUNT_DISAGREEMENT'
    def forbidden(*_args,**_kwargs):
        nonlocal called;called=True
        raise AssertionError('private journal discovery must not run')
    monkeypatch.setattr(subject,'_review_paths',forbidden)
    with pytest.raises(ValueError,match=error):
        getattr(subject,entrypoint)(**args)
    assert called is False and snapshot(tmp_path)==before


@pytest.mark.parametrize('entrypoint',(
    'review_with_stability_guards','review_current_with_stability_guards'))
def test_guarded_public_evidence_preflights_before_private_journal_discovery(
        tmp_path,monkeypatch,entrypoint):
    args=guarded_options(tmp_path);before=snapshot(tmp_path);called=False
    if entrypoint=='review_current_with_stability_guards':args=current_options(args)
    args['pre_opening_observation']=copy.deepcopy(args['opening_observation'])
    def forbidden(*_args,**_kwargs):
        nonlocal called;called=True
        raise AssertionError('private journal discovery must not run')
    monkeypatch.setattr(subject,'_review_paths',forbidden)
    with pytest.raises(ValueError,match='GUARD_MANIFEST_REUSE'):
        getattr(subject,entrypoint)(**args)
    assert called is False and snapshot(tmp_path)==before


@pytest.mark.parametrize('field',('expected_request_head','expected_activity_head'))
def test_guarded_head_references_fail_before_private_journal_discovery(
        tmp_path,monkeypatch,field):
    args=guarded_options(tmp_path);before=snapshot(tmp_path);called=False
    args[field]=EqualText('0'*64)
    def forbidden(*_args,**_kwargs):
        nonlocal called;called=True
        raise AssertionError('private journal discovery must not run')
    monkeypatch.setattr(subject,'_review_paths',forbidden)
    with pytest.raises(ValueError,match='HEAD_REFERENCE'):
        subject.review_with_stability_guards(**args)
    assert called is False and snapshot(tmp_path)==before


@pytest.mark.parametrize('entrypoint',(
    'review_with_stability_guards','review_current_with_stability_guards'))
def test_guarded_account_identity_fails_before_private_journal_discovery(
        tmp_path,monkeypatch,entrypoint):
    args=guarded_options(tmp_path);before=snapshot(tmp_path);called=False
    if entrypoint=='review_current_with_stability_guards':args=current_options(args)
    args['expected_account_id']=EqualText(
        'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb')
    def forbidden(*_args,**_kwargs):
        nonlocal called;called=True
        raise AssertionError('private journal discovery must not run')
    monkeypatch.setattr(subject,'_review_paths',forbidden)
    with pytest.raises(ValueError,match='GUARD_ACCOUNT_DISAGREEMENT'):
        getattr(subject,entrypoint)(**args)
    assert called is False and snapshot(tmp_path)==before


def test_guarded_bundle_rejects_changed_guard_and_post_component_request_race(tmp_path,monkeypatch):
    args=guarded_options(tmp_path);changed=dict(args,
        pre_opening_observation=observations._fixture_observation(
            args['expected_account_id'],'999','0',EPOCH-4,EPOCH-3))
    with pytest.raises(ValueError,match='GUARD_BALANCE_CHANGED'):
        subject.review_with_stability_guards(**changed)
    original=subject.inventory.review_with_stability_guards
    def append(**kw):
        result=original(**kw)
        journal=BrokerRequestJournal(args['request_journal_path'],args['expected_account_id'])
        asset=dict(symbol='BTC/USD',**{'class':'crypto'},status='active',tradable=True,
            fractionable=True,min_order_size='.5',min_trade_increment='.5',price_increment='.5')
        journal.prepare(preview('guard_race','BTC-USD','BUY','2','100',asset,
            metadata_at=1000,evaluated_at=1001))
        return result
    monkeypatch.setattr(subject.inventory,'review_with_stability_guards',append)
    with pytest.raises(ValueError,match='FILE_SET_CHANGED'):
        subject.review_with_stability_guards(**args)


@pytest.mark.parametrize('field,value',[
    ('guard_collection_observed_fill_events',1),
    ('guard_collection_observed_fee_events',1),
    ('guard_declared_sources_agree',False)])
def test_guarded_bundle_rejects_invalid_guard_component(tmp_path,monkeypatch,field,value):
    args=guarded_options(tmp_path);original=subject.inventory.review_with_stability_guards
    def altered(**kw):
        result=original(**kw);result[field]=value;return result
    monkeypatch.setattr(subject.inventory,'review_with_stability_guards',altered)
    with pytest.raises(ValueError,match='COMPONENT_GUARD_DISAGREEMENT'):
        subject.review_with_stability_guards(**args)


def test_good_aggregate_balance_cannot_hide_individual_fill_limit_violation(tmp_path):
    args=options(tmp_path,prices=('85','113'));r=subject.review(**args)
    assert r['gross_only_minus_observed']=={'USD':'0','BTC':'0'}
    assert not r['local_request_terms_agree'] and 'INDIVIDUAL_FILL_LIMIT_DISAGREEMENT' in r['request_agreement_blockers']
    assert not r['ready_for_routing'] and not r['broker_account_reconciled']


def test_balance_mismatch_preserved_independently_of_good_request_terms(tmp_path):
    args=options(tmp_path);args['closing_observation']=observations._fixture_observation(args['expected_account_id'],'803','2',EPOCH+3,EPOCH+4)
    r=subject.review(**args)
    assert r['local_request_terms_agree'] and r['gross_only_minus_observed']=={'USD':'-1','BTC':'0'}
    assert not r['fee_coverage_complete'] and not r['spendable_funds_verified']


def test_retained_fill_during_observation_keeps_arithmetic_unavailable(tmp_path):
    args=options(tmp_path);args['opening_observation']=observations._fixture_observation(args['expected_account_id'],'1000','0',EPOCH+1,EPOCH+1.5)
    r=subject.review(**args)
    assert r['local_request_terms_agree'] and not r['inventory_arithmetic_evaluated']
    assert r['gross_only_minus_observed'] is None and r['gross_only_debits_covered'] is None
    assert 'RETAINED_FILL_DURING_SEQUENTIAL_OBSERVATION' in r['review_reasons']


@pytest.mark.parametrize('field',['expected_request_head','expected_activity_head'])
def test_stale_pinned_heads_refuse_without_writes(tmp_path,field):
    args=options(tmp_path);args[field]='0'*64;before=snapshot(tmp_path)
    with pytest.raises(ValueError,match='HEAD_DISAGREEMENT'):subject.review(**args)
    assert snapshot(tmp_path)==before


@pytest.mark.parametrize('field',['pacing_head_sha256','acceptance_head_sha256','account_sha256'])
def test_component_cannot_substitute_another_head_or_account(tmp_path,monkeypatch,field):
    args=options(tmp_path);original=subject.inventory.review
    def altered(**kw):
        r=original(**kw);r[field]='f'*64;return r
    monkeypatch.setattr(subject.inventory,'review',altered)
    with pytest.raises(ValueError,match='COMPONENT_HEAD_DISAGREEMENT'):subject.review(**args)


@pytest.mark.parametrize('flag',['fee_coverage_complete','ready_for_routing','spendable_funds_verified'])
def test_component_authority_promotion_is_rejected(tmp_path,monkeypatch,flag):
    args=options(tmp_path);original=subject.requests.review
    def altered(**kw):
        r=original(**kw);r[flag]=True;return r
    monkeypatch.setattr(subject.requests,'review',altered)
    with pytest.raises(ValueError,match='COMPONENT_AUTHORITY_DISAGREEMENT'):subject.review(**args)


@pytest.mark.parametrize('kind',['requests','pacing'])
def test_append_after_last_component_is_detected_without_repair(tmp_path,monkeypatch,kind):
    args=options(tmp_path);original=subject.inventory.review
    def append(**kw):
        r=original(**kw)
        if kind=='pacing':
            from nexus.paper_read_pacing import PaperReadPacing
            PaperReadPacing(args['pacing_path'],args['expected_account_id']).begin(admission=lambda:1060)
        else:
            journal=BrokerRequestJournal(args['request_journal_path'],args['expected_account_id'])
            asset=dict(symbol='BTC/USD',**{'class':'crypto'},status='active',tradable=True,fractionable=True,min_order_size='.5',min_trade_increment='.5',price_increment='.5')
            journal.prepare(preview('new_prepared','BTC-USD','BUY','2','100',asset,metadata_at=1000,evaluated_at=1001))
        return r
    monkeypatch.setattr(subject.inventory,'review',append)
    with pytest.raises(ValueError,match='FILE_SET_CHANGED'):subject.review(**args)
    if kind=='requests':assert len(BrokerRequestJournal(args['request_journal_path'],args['expected_account_id']).recovery()['requests'])==2


def test_same_head_request_journal_rewrite_during_bundle_is_rejected(tmp_path,monkeypatch):
    args=options(tmp_path);original=subject.inventory.review
    def changed(**kw):
        result=original(**kw)
        with sqlite3.connect(args['request_journal_path']) as db:db.execute('PRAGMA user_version=1')
        return result
    monkeypatch.setattr(subject.inventory,'review',changed)
    with pytest.raises(ValueError,match='FILE_SET_CHANGED'):subject.review(**args)


def _mutate_metadata_and_fail(path):
    stat=os.stat(path)
    os.utime(path,ns=(stat.st_atime_ns,stat.st_mtime_ns+1_000_000_000))
    raise RuntimeError('injected account evidence reader failure')


@pytest.mark.parametrize('reader',('initial_status','request_component'))
def test_account_bundle_rechecks_journals_when_semantic_reader_fails(
        tmp_path,monkeypatch,reader):
    args=options(tmp_path);before=snapshot(tmp_path)
    if reader=='initial_status':
        original=subject.acceptance_status
        def failed_status(**kwargs):
            original(**kwargs)
            _mutate_metadata_and_fail(args['acceptance_store_path'])
        monkeypatch.setattr(subject,'acceptance_status',failed_status)
    else:
        original=subject.requests.review
        def failed_review(**kwargs):
            original(**kwargs)
            _mutate_metadata_and_fail(args['request_journal_path'])
        monkeypatch.setattr(subject.requests,'review',failed_review)
    with pytest.raises(ValueError,match='PAPER_ACCOUNT_EVIDENCE_FILE_SET_CHANGED'):
        subject.review(**args)
    assert snapshot(tmp_path)==before


def test_guarded_account_bundle_rechecks_journals_when_final_status_reader_fails(
        tmp_path,monkeypatch):
    args=guarded_options(tmp_path);before=snapshot(tmp_path)
    original=subject.acceptance_status;calls=0
    def failed_status(**kwargs):
        nonlocal calls
        value=original(**kwargs);calls+=1
        if calls==3:
            _mutate_metadata_and_fail(args['acceptance_store_path'])
        return value
    monkeypatch.setattr(subject,'acceptance_status',failed_status)
    with pytest.raises(ValueError,match='PAPER_ACCOUNT_EVIDENCE_FILE_SET_CHANGED'):
        subject.review_with_stability_guards(**args)
    assert calls==3
    assert snapshot(tmp_path)==before


def test_current_account_bundle_rechecks_initial_status_reader_failure(
        tmp_path,monkeypatch):
    args=options(tmp_path);before=snapshot(tmp_path);original=subject.acceptance_status
    def failed_status(**kwargs):
        original(**kwargs)
        _mutate_metadata_and_fail(args['acceptance_store_path'])
    monkeypatch.setattr(subject,'acceptance_status',failed_status)
    with pytest.raises(ValueError,match='PAPER_ACCOUNT_EVIDENCE_FILE_SET_CHANGED'):
        subject.review_current(**current_options(args))
    assert snapshot(tmp_path)==before


def test_account_evidence_refuses_request_rollback_sidecar_before_components(tmp_path,monkeypatch):
    args=options(tmp_path)
    path=args['request_journal_path'].with_name(args['request_journal_path'].name+'-journal')
    path.write_bytes(b'retained rollback evidence')
    monkeypatch.setattr(subject.requests,'review',lambda **kw:pytest.fail('sidecar reached component review'))
    with pytest.raises(ValueError,match='SQLITE_SIDECAR_REVIEW_REQUIRED'):subject.review(**args)


def test_missing_history_stays_absent(tmp_path):
    root=tmp_path/'missing';account='01234567-89ab-cdef-0123-456789abcdef'
    with pytest.raises(ValueError,match='COMPLETE_ACCEPTED_HISTORY_REQUIRED'):
        subject.review(expected_account_id=account,request_journal_path=root/'requests.sqlite3',pacing_path=root/'pacing.sqlite3',activity_store_path=root/'activity.sqlite3',acceptance_store_path=root/'acceptance.sqlite3',expected_request_head='0'*64,expected_activity_head='0'*64,opening_observation=observations._fixture_observation(account,'1000','0',EPOCH-2,EPOCH-1),closing_observation=observations._fixture_observation(account,'1000','0',EPOCH+3,EPOCH+4))
    assert not root.exists()


def test_aliased_journals_refuse_before_replay(tmp_path,monkeypatch):
    args=options(tmp_path);args['pacing_path']=args['activity_store_path']
    monkeypatch.setattr(subject,'acceptance_status',lambda **kw:pytest.fail('replay should not run'))
    with pytest.raises(ValueError,match='DISTINCT_JOURNALS_REQUIRED'):subject.review(**args)


def command(args,opening,closing):
    result=[]
    for flag,key in (('expected-account','expected_account_id'),('request-journal','request_journal_path'),('pacing','pacing_path'),('activity-store','activity_store_path'),('acceptance-store','acceptance_store_path'),('request-head','expected_request_head'),('activity-head','expected_activity_head')):
        result+=['--'+flag,str(args[key])]
    return result+['--opening',str(opening),'--closing',str(closing)]


@pytest.mark.parametrize('change',('foreign_opening','foreign_closing'))
def test_cli_account_identity_preflights_before_private_journal_discovery(
        tmp_path,monkeypatch,capsys,change):
    args=options(tmp_path)
    supplied={
        'opening.json':args['opening_observation'],
        'closing.json':args['closing_observation'],
    }
    field='opening.json' if change=='foreign_opening' else 'closing.json'
    supplied[field]=observations._fixture_observation(
        'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb','1000','0',EPOCH-2,EPOCH-1)
    monkeypatch.setattr(subject.observations,'_load_file',
        lambda path,**_kwargs:copy.deepcopy(supplied[Path(path).name]))
    def observation_only(path):
        candidate=Path(path)
        if candidate.name not in supplied:
            pytest.fail('private journal discovery must not run')
        return candidate,candidate.resolve()
    monkeypatch.setattr(subject,'_private_path',observation_only)
    monkeypatch.setattr(sys,'argv',['fixture',
        *command(args,'opening.json','closing.json')])
    assert subject.main()==2
    assert capsys.readouterr().out=='PAPER_ACCOUNT_EVIDENCE_FAILED\n'


def test_cli_observation_path_safety_preflights_before_file_read(
        tmp_path,monkeypatch,capsys):
    args=options(tmp_path)
    protected=Path(subject.__file__).resolve()
    monkeypatch.setattr(subject.observations,'_load_file',
        lambda *_args,**_kwargs:pytest.fail('protected observation path read'))
    monkeypatch.setattr(sys,'argv',['fixture',
        *command(args,protected,'closing.json')])
    assert subject.main()==2
    assert capsys.readouterr().out=='PAPER_ACCOUNT_EVIDENCE_FAILED\n'


def test_actual_fresh_cli_is_network_vault_silent_and_preserves_files(tmp_path):
    args=options(tmp_path);opening=tmp_path/'opening.json';closing=tmp_path/'closing.json'
    opening.write_text(canonical(args['opening_observation']));closing.write_text(canonical(args['closing_observation']))
    before=snapshot(tmp_path)
    script='''
import sys
from nexus import paper_credentials
from nexus.paper_account_evidence_review import main
def audit(event,args):
 if event=='socket.connect':raise RuntimeError('NETWORK_DENIED')
def denied():raise RuntimeError('VAULT_DENIED')
sys.addaudithook(audit);paper_credentials._vault=denied
sys.argv=['fixture']+sys.argv[1:]
raise SystemExit(main())
'''
    child=subprocess.run([sys.executable,'-c',script,*command(args,opening,closing)],capture_output=True,text=True,timeout=20)
    assert child.returncode==0,child.stderr
    r=json.loads(child.stdout);assert r['local_request_terms_agree'] and r['ready_for_routing'] is False
    assert snapshot(tmp_path)==before


def test_encrypted_cli_inputs_stay_in_memory_and_output_is_private(tmp_path,monkeypatch,capsys):
    from nexus import encrypted_observation as encryption
    import getpass
    args=options(tmp_path);phrase='fixture phrase for in-memory review only'
    paths=[tmp_path/'opening.nexusenc',tmp_path/'closing.nexusenc']
    for p,k in zip(paths,('opening_observation','closing_observation')):p.write_bytes(encryption.seal(canonical(args[k]).encode(),phrase))
    before=snapshot(tmp_path);monkeypatch.setattr(getpass,'getpass',lambda *a,**k:phrase)
    monkeypatch.setattr(sys,'argv',['fixture',*command(args,*paths),'--opening-encrypted','--closing-encrypted'])
    assert subject.main()==0
    r=json.loads(capsys.readouterr().out);assert r['gross_only_minus_observed']=={'USD':'0','BTC':'0'}
    assert snapshot(tmp_path)==before


def test_guarded_cli_requires_pair_and_supports_encrypted_private_inputs(tmp_path,monkeypatch,capsys):
    from nexus import encrypted_observation as encryption
    import getpass
    args=guarded_options(tmp_path);phrase='fixture phrase for guarded account evidence'
    paths={}
    for name in ('pre_opening_observation','opening_observation','closing_observation','post_closing_observation'):
        path=tmp_path/(name+'.nexusenc');path.write_bytes(encryption.seal(canonical(args[name]).encode(),phrase))
        paths[name]=path
    argv=command(args,paths['opening_observation'],paths['closing_observation'])+[
        '--pre-opening',str(paths['pre_opening_observation']),
        '--post-closing',str(paths['post_closing_observation'])]
    monkeypatch.setattr(getpass,'getpass',lambda *a,**k:phrase)
    monkeypatch.setattr(sys,'argv',['fixture',*argv,'--pre-opening-encrypted','--opening-encrypted',
        '--closing-encrypted','--post-closing-encrypted'])
    before=snapshot(tmp_path);assert subject.main()==0
    output=capsys.readouterr();result=json.loads(output.out)
    assert not output.err and result['stability_guard_bound'] is True
    assert snapshot(tmp_path)==before and phrase not in output.out
    monkeypatch.setattr(sys,'argv',['fixture',*command(args,paths['opening_observation'],paths['closing_observation']),
        '--pre-opening',str(paths['pre_opening_observation'])])
    assert subject.main()==2
    assert capsys.readouterr().out=='PAPER_ACCOUNT_EVIDENCE_FAILED\n'


def test_cli_bad_input_and_unknown_secret_argument_do_not_echo_private_values(tmp_path):
    args=options(tmp_path);p=tmp_path/'PRIVATE_FIXTURE_PATH.json';p.write_text('PRIVATE_FIXTURE_CONTENT')
    base=[sys.executable,'-m','nexus.paper_account_evidence_review',*command(args,p,tmp_path/'missing.json')]
    # This is a privacy/exit-contract check, not a startup-latency benchmark.
    # Leave enough process budget for aggregate regression scheduler stalls.
    child=subprocess.run(base,capture_output=True,text=True,timeout=30)
    assert child.returncode==2 and child.stdout=='PAPER_ACCOUNT_EVIDENCE_FAILED\n' and not child.stderr
    child=subprocess.run(base+['--api-secret','PRIVATE_FIXTURE_SECRET'],capture_output=True,text=True,timeout=30)
    assert child.returncode==2 and child.stderr=='PAPER_ACCOUNT_EVIDENCE_USAGE_ERROR\n' and not child.stdout


def test_public_fixture_omits_account_balances_and_original_ids():
    r=subject.fixture_report();assert r['passed']
    assert set(r)==subject.PUBLIC_FIXTURE_KEYS
    assert all(r[k] is False for k in subject.FLAGS)
    assert all(token not in json.dumps(r) for token in ('01234567-89ab-cdef-0123-456789abcdef','nx_accept_fixture','802','1000'))


def current_options(args):return {k:v for k,v in args.items() if k not in ('expected_request_head','expected_activity_head')}


def test_current_heads_uses_same_pinned_result_and_preserves_all_files(tmp_path):
    args=options(tmp_path);before=snapshot(tmp_path)
    pinned=subject.review(**args);current=subject.review_current(**current_options(args))
    assert current.pop('head_selection')=='EXPLICIT_CURRENT_LOCAL_HEADS_NO_AUTOMATIC_RETRY'
    assert current==pinned and snapshot(tmp_path)==before


def test_guarded_current_heads_matches_pinned_and_public_summary_is_allowlisted(tmp_path):
    args=guarded_options(tmp_path);before=snapshot(tmp_path)
    pinned=subject.review_with_stability_guards(**args)
    current=subject.review_current_with_stability_guards(**current_options(args))
    assert current.pop('head_selection')=='EXPLICIT_CURRENT_LOCAL_HEADS_NO_AUTOMATIC_RETRY'
    assert current==pinned and snapshot(tmp_path)==before
    public=subject.public_summary(pinned);encoded=json.dumps(public)
    assert public['policy']==subject.STABILITY_POLICY and public['stability_guard_bound'] is True
    assert public['guard_manifests_distinct'] and public['guard_retained_fill_events_absent']
    assert public['guard_declared_sources_agree']
    assert public['guard_collection_observed_fill_events_absent']
    assert public['guard_collection_observed_fee_events_absent']
    assert all(public[k] is False for k in subject.FLAGS)
    assert all(pinned[k] not in encoded for k in (*subject.HEADS,'input_sha256',
        'pre_opening_manifest_sha256','post_closing_manifest_sha256'))


@pytest.mark.parametrize('field',[
    'guard_declared_sources_agree',
    'guard_collection_observed_fill_events_absent',
    'guard_collection_observed_fee_events_absent'])
def test_guarded_public_summary_requires_collection_timing_markers(tmp_path,field):
    result=subject.review_with_stability_guards(**guarded_options(tmp_path));result[field]=False
    with pytest.raises(ValueError,match='PUBLIC_SUMMARY_INVALID'):
        subject.public_summary(result)


def test_current_head_change_is_not_retried_or_repaired(tmp_path,monkeypatch):
    args=options(tmp_path);original=subject.review;calls=[]
    def changed(**kw):
        calls.append(kw['expected_request_head'])
        journal=BrokerRequestJournal(args['request_journal_path'],args['expected_account_id'])
        asset=dict(symbol='BTC/USD',**{'class':'crypto'},status='active',tradable=True,fractionable=True,
            min_order_size='.5',min_trade_increment='.5',price_increment='.5')
        journal.prepare(preview('new_after_sample','BTC-USD','BUY','2','100',asset,metadata_at=1000,evaluated_at=1001))
        return original(**kw)
    monkeypatch.setattr(subject,'review',changed)
    with pytest.raises(ValueError,match='FILE_SET_CHANGED'):subject.review_current(**current_options(args))
    assert calls==[args['expected_request_head']]
    assert len(BrokerRequestJournal(args['request_journal_path'],args['expected_account_id']).recovery()['requests'])==2


def test_current_head_wrapper_rejects_same_head_rewrite_after_sampling(tmp_path,monkeypatch):
    args=options(tmp_path);original=subject.review
    def changed(**kw):
        with sqlite3.connect(args['request_journal_path']) as db:db.execute('PRAGMA user_version=1')
        return original(**kw)
    monkeypatch.setattr(subject,'review',changed)
    with pytest.raises(ValueError,match='FILE_SET_CHANGED'):
        subject.review_current(**current_options(args))


def test_current_heads_missing_history_creates_nothing(tmp_path):
    args=options(tmp_path/'fixture');root=tmp_path/'missing'
    for name in ('request_journal_path','pacing_path','activity_store_path','acceptance_store_path'):
        args[name]=root/(name+'.sqlite3')
    with pytest.raises(ValueError,match='COMPLETE_ACCEPTED_HISTORY_REQUIRED'):
        subject.review_current(**current_options(args))
    assert not root.exists()


@pytest.mark.parametrize('field',['pacing_head_sha256','acceptance_head_sha256'])
def test_current_review_fences_first_sample_even_if_later_review_is_consistent(tmp_path,monkeypatch,field):
    args=options(tmp_path);original=subject.acceptance_status;calls=[]
    def sampled(**kw):
        r=original(**kw);calls.append(1)
        if len(calls)==1:r[field]='f'*64
        return r
    monkeypatch.setattr(subject,'acceptance_status',sampled)
    before=snapshot(tmp_path)
    with pytest.raises(ValueError,match='JOURNALS_CHANGED_DURING_REVIEW'):
        subject.review_current(**current_options(args))
    assert snapshot(tmp_path)==before and len(calls)>1


def test_encrypted_current_public_review_writes_no_plaintext(tmp_path,monkeypatch,capsys):
    from nexus import encrypted_observation as encryption
    import getpass
    args=options(tmp_path);phrase='fixture phrase for current private review'
    paths=[tmp_path/'opening.nexusenc',tmp_path/'closing.nexusenc']
    for p,k in zip(paths,('opening_observation','closing_observation')):
        p.write_bytes(encryption.seal(canonical(args[k]).encode(),phrase))
    argv=command(args,*paths)
    for flag in ('--request-head','--activity-head'):
        index=argv.index(flag);del argv[index:index+2]
    monkeypatch.setattr(getpass,'getpass',lambda *a,**k:phrase)
    monkeypatch.setattr(sys,'argv',['fixture',*argv,'--use-current-heads','--public-summary',
        '--opening-encrypted','--closing-encrypted'])
    before=snapshot(tmp_path)
    assert subject.main()==0
    output=capsys.readouterr()
    assert not output.err and json.loads(output.out)==subject.public_summary(subject.review(**args))
    assert snapshot(tmp_path)==before and not any(p.suffix=='.json' for p in tmp_path.iterdir())
    assert phrase not in output.out and args['expected_account_id'] not in output.out


def test_public_summary_omits_all_private_content_including_unexpected_extras(tmp_path):
    r=subject.review(**options(tmp_path))
    private_strings=[str(tmp_path),r['account_sha256'],r['request_head_sha256'],'PRIVATE_TEXT_FIXTURE',
        '01234567-89ab-cdef-0123-456789abcdef','nx_accept_fixture']
    r.update(private_extra=private_strings,review_reasons=private_strings,request_agreement_blockers=private_strings,
        gross_only_ending_balances={'USD':'123456789','BTC':'987654321'})
    public=subject.public_summary(r);encoded=json.dumps(public)
    assert all(value not in encoded for value in (*private_strings,'123456789','987654321'))
    assert public['mode']=='PAPER_ACCOUNT_EVIDENCE_PUBLIC_SUMMARY' and public['gross_difference_status']=='NO_GROSS_DIFFERENCE'
    assert public['explicit_fills_reviewed']==2 and all(public[k] is False for k in subject.FLAGS)
    assert not any(k in public for k in (*subject.HEADS,'review_reasons','request_agreement_blockers',
        'gross_only_minus_observed','opening_manifest_sha256','closing_manifest_sha256','input_sha256'))


@pytest.mark.parametrize('kind',['violation','difference','boundary'])
def test_public_summary_preserves_independent_diagnostic_disagreements(tmp_path,kind):
    args=options(tmp_path,prices=('85','113') if kind=='violation' else ('98','100'))
    if kind=='difference':args['closing_observation']=observations._fixture_observation(args['expected_account_id'],'803','2',EPOCH+3,EPOCH+4)
    if kind=='boundary':args['opening_observation']=observations._fixture_observation(args['expected_account_id'],'1000','0',EPOCH+1,EPOCH+1.5)
    r=subject.public_summary(subject.review(**args))
    assert r['local_request_terms_agree']==(kind!='violation')
    assert r['gross_difference_status']=={'violation':'NO_GROSS_DIFFERENCE','difference':'DIFFERENCES_PRESENT','boundary':'NOT_EVALUATED'}[kind]
    assert r['status']=='REVIEW_REQUIRED' and not r['spendable_funds_verified']


@pytest.mark.parametrize('field,value',[
    ('ready_for_routing',True),('fee_coverage_complete',0),('policy','PRIVATE_FIXTURE'),
    ('local_request_terms_agree',1),('component_heads_agree',False),
    ('original_requests_reviewed',True),('explicit_fills_reviewed',2001),
    ('gross_only_minus_observed',{'USD':'NaN','BTC':'0'}),
    ('gross_only_minus_observed',{'USD':'0','BTC':'0','private':'FIXTURE'})])
def test_public_summary_rejects_malformed_or_promoted_results(tmp_path,field,value):
    r=subject.review(**options(tmp_path));r[field]=value
    with pytest.raises(ValueError,match='PUBLIC_SUMMARY_INVALID'):subject.public_summary(r)


@pytest.mark.parametrize('field,value',[
    ('mode',EqualText('PRIVATE_MODE_TEXT')),
    ('policy',EqualText('PRIVATE_POLICY_TEXT')),
    ('status',EqualText('PRIVATE_STATUS_TEXT'))])
def test_public_summary_rejects_equality_forging_text_before_public_copy(
        tmp_path,field,value):
    r=subject.review(**options(tmp_path));r[field]=value
    with pytest.raises(ValueError,match='PUBLIC_SUMMARY_INVALID'):
        subject.public_summary(r)


def test_public_summary_rejects_non_builtin_keys_before_comparison(tmp_path):
    r=subject.review(**options(tmp_path))
    r[EqualText('private_extra')]='PRIVATE_TEXT'
    with pytest.raises(ValueError,match='PUBLIC_SUMMARY_INVALID'):
        subject.public_summary(r)


def test_public_summary_rejects_non_builtin_gross_currency_keys(tmp_path):
    r=subject.review(**options(tmp_path))
    r['gross_only_minus_observed']={EqualText('USD'):'0','BTC':'0'}
    with pytest.raises(ValueError,match='PUBLIC_SUMMARY_INVALID'):
        subject.public_summary(r)


def test_actual_current_public_cli_is_network_vault_silent_and_has_no_private_output(tmp_path):
    args=options(tmp_path);opening=tmp_path/'opening.json';closing=tmp_path/'closing.json'
    opening.write_text(canonical(args['opening_observation']));closing.write_text(canonical(args['closing_observation']))
    argv=command(args,opening,closing)
    for flag in ('--request-head','--activity-head'):
        index=argv.index(flag);del argv[index:index+2]
    before=snapshot(tmp_path)
    script='''
import sys
from nexus import paper_credentials
from nexus.paper_account_evidence_review import main
def audit(event,args):
 if event=='socket.connect':raise RuntimeError('NETWORK_DENIED')
def denied():raise RuntimeError('VAULT_DENIED')
sys.addaudithook(audit);paper_credentials._vault=denied
sys.argv=['fixture']+sys.argv[1:]
raise SystemExit(main())
'''
    child=subprocess.run([sys.executable,'-c',script,*argv,'--use-current-heads','--public-summary'],capture_output=True,text=True,timeout=20)
    assert child.returncode==0 and not child.stderr
    r=json.loads(child.stdout);assert r==subject.public_summary(subject.review(**args))
    assert all(token not in child.stdout for token in (str(tmp_path),args['expected_account_id'],args['expected_request_head'],args['expected_activity_head'],'802','1000'))
    assert snapshot(tmp_path)==before


@pytest.mark.parametrize('head_args',[[],['--request-head','PRIVATE_HEAD_FIXTURE'],
    ['--activity-head','PRIVATE_HEAD_FIXTURE'],['--use-current-heads','--request-head','PRIVATE_HEAD_FIXTURE']])
def test_ambiguous_or_missing_head_selection_fails_before_private_reads(tmp_path,monkeypatch,capsys,head_args):
    argv=[]
    for name in ('expected-account','request-journal','pacing','activity-store','acceptance-store','opening','closing'):
        argv+=['--'+name,'PRIVATE_ARGUMENT_FIXTURE']
    monkeypatch.setattr(subject.observations,'_load_file',lambda *a,**k:pytest.fail('input read'))
    monkeypatch.setattr(sys,'argv',['fixture',*argv,*head_args])
    with pytest.raises(SystemExit) as error:subject.main()
    assert error.value.code==2
    captured=capsys.readouterr()
    assert captured.err=='PAPER_ACCOUNT_EVIDENCE_USAGE_ERROR\n' and not captured.out


@pytest.mark.parametrize('field,code',[('pacing_head_sha256','COMPONENT_HEAD_DISAGREEMENT'),('source_attested','COMPONENT_AUTHORITY_DISAGREEMENT')])
def test_missing_component_binding_or_false_authority_fails_closed(tmp_path,monkeypatch,field,code):
    args=options(tmp_path);original=subject.requests.review
    def omitted(**kw):
        r=original(**kw);r.pop(field);return r
    monkeypatch.setattr(subject.requests,'review',omitted)
    with pytest.raises(ValueError,match=code):subject.review(**args)
