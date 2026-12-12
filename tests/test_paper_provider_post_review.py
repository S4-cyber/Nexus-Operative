"""Exact-head composition of provider POST and request-journal histories."""
import hashlib
import os
import shutil
import sqlite3

import pytest

from nexus import paper_provider_post_recovery
from nexus import paper_provider_post_review as subject
from nexus.broker_request_journal import BrokerRequestJournal
from nexus.paper_provider_post_budget import PaperProviderPostBudget, ZERO
from test_alpaca_paper_contract import plan, response
from test_broker_request_journal import ACCOUNT, OTHER


def retained(tmp_path, *, account=ACCOUNT, identity='nx_fixture', outcome='NOT_SENT',
        post_head=ZERO, at=1000, budget=None, observed=False, timed=True):
    prepared = plan(client_order_id=identity)
    journal = BrokerRequestJournal(tmp_path/f'{identity}.sqlite3', account)
    journal.prepare(prepared); selected = journal.lookup_request(identity)
    budget = budget or PaperProviderPostBudget(tmp_path/'post.sqlite3')
    with budget.ownership() as owner:
        token = budget.begin(account_id=account,
            request_before_head_sha256=selected['head_sha256'],
            payload_sha256=prepared['payload_sha256'], client_order_id=identity,
            admission=lambda:at, ownership=owner, expected_head=post_head)
        if timed:
            journal.begin_submission_checked(identity,
                expected_head=selected['head_sha256'],
                expected_payload_sha256=prepared['payload_sha256'],
                admission=lambda:at)
        else:
            journal.mark_submission_uncertain(identity)
        if observed:
            journal.observe(identity,response(client_order_id=identity))
        head = budget.finish(token, outcome=outcome,
            request_after_head_sha256=journal.recovery()['head_sha256'],
            actual_posts=0 if outcome == 'NOT_SENT' else 1,
            admission=lambda:at + 1, ownership=owner)
    return journal, budget, head


def binding(journal):
    return dict(journal=journal, expected_head=journal.recovery()['head_sha256'])


def resolved_unknown(tmp_path):
    journal,budget,_=retained(tmp_path,outcome='OUTCOME_UNKNOWN')
    journal.observe('nx_fixture',response(status='filled',filled_qty='2',
        filled_avg_price='99'))
    request_head=journal.recovery()['head_sha256']
    result=paper_provider_post_recovery.recover(budget.path,journal.path,
        expected_account_id=ACCOUNT,client_order_id='nx_fixture',
        expected_post_budget_head=budget.inspect()['head_sha256'],
        expected_request_head=request_head,confirm_original_id_resolved=True,
        confirm_no_resubmission=True,admission=lambda:1002)
    return journal,budget,result['head_sha256']


def resolved_interrupted(tmp_path):
    prepared=plan();journal=BrokerRequestJournal(tmp_path/'interrupted.sqlite3',ACCOUNT)
    journal.prepare(prepared);selected=journal.lookup_request('nx_fixture')
    budget=PaperProviderPostBudget(tmp_path/'interrupted-post.sqlite3')
    owner=budget.ownership();owner.__enter__()
    token=budget.begin(account_id=ACCOUNT,
        request_before_head_sha256=selected['head_sha256'],
        payload_sha256=prepared['payload_sha256'],client_order_id='nx_fixture',
        admission=lambda:1000,ownership=owner,expected_head=ZERO)
    journal.begin_submission_checked('nx_fixture',
        expected_head=selected['head_sha256'],
        expected_payload_sha256=prepared['payload_sha256'],admission=lambda:1000)
    owner.__exit__()
    budget.interrupt(token,expected_head=budget.inspect()['head_sha256'],
        confirm_interrupted=True,admission=lambda:1001)
    journal.observe('nx_fixture',response(status='filled',filled_qty='2',
        filled_avg_price='99'))
    request_head=journal.recovery()['head_sha256']
    recovered=paper_provider_post_recovery.recover(budget.path,journal.path,
        expected_account_id=ACCOUNT,client_order_id='nx_fixture',
        expected_post_budget_head=budget.inspect()['head_sha256'],
        expected_request_head=request_head,confirm_original_id_resolved=True,
        confirm_no_resubmission=True,admission=lambda:1002)
    return journal,budget,recovered['head_sha256']


def test_complete_multi_account_checked_history_is_read_only(tmp_path):
    first,budget,head=retained(tmp_path,at=1000)
    second,budget,head=retained(tmp_path,account=OTHER,identity='nx_other',
        outcome='RESPONSE_OBSERVED',post_head=head,at=1061,budget=budget,
        observed=True)
    before={path:path.read_bytes() for path in (budget.path,first.path,second.path)}
    result=subject.review(budget,expected_post_head=head,
        request_bindings=[binding(first),binding(second)])
    assert result['status']=='COMPLETE_LOCAL_HISTORY_CONSISTENT'
    assert result['post_attempts']==result['exact_attempt_bindings']==2
    assert result['outcome_bound_attempts']==2
    assert result['retained_checked_request_markers']==2
    assert result['reasons']==[] and result['read_only']
    assert result['journal_files_rechecked_unchanged']
    assert result['semantic_reader_failures_rechecked']
    assert all(result[field] is False for field in subject.FLAGS)
    assert before=={path:path.read_bytes() for path in before}


@pytest.mark.parametrize('outcome,observed',[
    ('RESPONSE_OBSERVED',False),('NOT_SENT',True)])
def test_provider_outcome_must_match_exact_request_after_prefix(
        tmp_path,outcome,observed):
    journal,budget,head=retained(tmp_path,outcome=outcome,observed=observed)
    result=subject.review(budget,expected_post_head=head,
        request_bindings=[binding(journal)])
    assert not result['complete_local_history_consistent']
    assert result['exact_attempt_bindings']==1
    assert result['outcome_bound_attempts']==0
    assert result['outcome_request_history_disagreements']==1
    assert result['reasons']==['POST_OUTCOME_REQUEST_HISTORY_DISAGREEMENT']


@pytest.mark.parametrize('observed',[False,True])
def test_unknown_outcome_preserves_uncertainty_with_or_without_snapshot(
        tmp_path,observed):
    journal,budget,head=retained(tmp_path,outcome='OUTCOME_UNKNOWN',
        observed=observed)
    result=subject.review(budget,expected_post_head=head,
        request_bindings=[binding(journal)])
    assert result['complete_local_history_consistent']
    assert result['outcome_bound_attempts']==1
    assert result['uncertainty_preserved']
    assert not result['automatic_recovery'] and not result['ready_for_routing']


def test_resolved_unknown_recovery_binds_exact_terminal_request_prefix(tmp_path):
    journal,budget,head=resolved_unknown(tmp_path)
    before=(budget.path.read_bytes(),journal.path.read_bytes())
    result=subject.review(budget,expected_post_head=head,
        request_bindings=[binding(journal)])
    assert result['complete_local_history_consistent']
    assert result['post_recoveries']==result['exact_recovery_bindings']==1
    assert result['recovery_request_history_disagreements']==0
    assert result['uncertainty_preserved'] and not result['automatic_recovery']
    assert before==(budget.path.read_bytes(),journal.path.read_bytes())


def test_recovery_resolution_prefix_disagreement_requires_review(
        tmp_path,monkeypatch):
    journal,budget,head=resolved_unknown(tmp_path)
    recoveries=budget.recovery_history()
    monkeypatch.setattr(budget,'recovery_history',lambda:(dict(recoveries[0],
        request_resolution_head_sha256='f'*64),))
    result=subject.review(budget,expected_post_head=head,
        request_bindings=[binding(journal)])
    assert not result['complete_local_history_consistent']
    assert result['exact_attempt_bindings']==result['outcome_bound_attempts']==1
    assert result['exact_recovery_bindings']==0
    assert result['recovery_request_history_disagreements']==1
    assert result['reasons']==['POST_RECOVERY_REQUEST_HISTORY_DISAGREEMENT']


def test_pre_submission_terminal_recovery_history_requires_review(tmp_path):
    journal,budget,_=retained(tmp_path,outcome='OUTCOME_UNKNOWN')
    journal.observe('nx_fixture',response(status='filled',filled_qty='2',
        filled_avg_price='99',
        updated_at='1970-01-01T00:16:39.999999999Z'))
    request_head=journal.recovery()['head_sha256']
    prepared=plan()
    proof=dict(account_sha256=hashlib.sha256(ACCOUNT.encode()).hexdigest(),
        payload_sha256=prepared['payload_sha256'],
        client_order_sha256=hashlib.sha256(b'nx_fixture').hexdigest(),
        request_resolution_head_sha256=request_head,
        recovery_state='OBSERVED_TERMINAL_RECONCILIATION_REQUIRED',
        lookup_by_original_client_id_required=False,
        submission_attempt_marked=True)
    with budget.ownership() as owner:
        recovered=budget.recover_resolved_unknown(
            expected_head=budget.inspect()['head_sha256'],
            expected_account_id=ACCOUNT,
            expected_payload_sha256=prepared['payload_sha256'],
            expected_client_order_id='nx_fixture',
            expected_request_resolution_head=request_head,
            resolution_check=lambda:dict(proof),
            confirm_original_id_resolved=True,confirm_no_resubmission=True,
            admission=lambda:1002,ownership=owner)
    result=subject.review(budget,expected_post_head=recovered['head_sha256'],
        request_bindings=[binding(journal)])
    assert result['complete_local_history_consistent'] is False
    assert result['exact_recovery_bindings']==0
    assert result['recovery_request_history_disagreements']==1
    assert result['reasons']==['POST_RECOVERY_REQUEST_HISTORY_DISAGREEMENT']


def test_legacy_masked_pre_submission_observation_recovery_requires_review(
        tmp_path):
    journal,budget,_=retained(tmp_path,outcome='OUTCOME_UNKNOWN')
    journal.observe('nx_fixture',response(1,status='new',filled_qty='0',
        filled_avg_price=None,
        updated_at='1970-01-01T00:16:39.999999999Z'))
    journal.observe('nx_fixture',response(2,status='filled',filled_qty='2',
        filled_avg_price='99',
        updated_at='1970-01-01T00:16:40.000000001Z'))
    request_head=journal.recovery()['head_sha256']
    prepared=plan()
    proof=dict(account_sha256=hashlib.sha256(ACCOUNT.encode()).hexdigest(),
        payload_sha256=prepared['payload_sha256'],
        client_order_sha256=hashlib.sha256(b'nx_fixture').hexdigest(),
        request_resolution_head_sha256=request_head,
        recovery_state='OBSERVED_TERMINAL_RECONCILIATION_REQUIRED',
        lookup_by_original_client_id_required=False,
        submission_attempt_marked=True)
    with budget.ownership() as owner:
        recovered=budget.recover_resolved_unknown(
            expected_head=budget.inspect()['head_sha256'],
            expected_account_id=ACCOUNT,
            expected_payload_sha256=prepared['payload_sha256'],
            expected_client_order_id='nx_fixture',
            expected_request_resolution_head=request_head,
            resolution_check=lambda:dict(proof),
            confirm_original_id_resolved=True,confirm_no_resubmission=True,
            admission=lambda:1002,ownership=owner)
    before=(budget.path.read_bytes(),journal.path.read_bytes())
    result=subject.review(budget,
        expected_post_head=recovered['head_sha256'],
        request_bindings=[binding(journal)])
    assert result['complete_local_history_consistent'] is False
    assert result['exact_recovery_bindings']==0
    assert result['recovery_request_history_disagreements']==1
    assert result['reasons']==['POST_RECOVERY_REQUEST_HISTORY_DISAGREEMENT']
    assert before==(budget.path.read_bytes(),journal.path.read_bytes())


def test_legacy_untimed_terminal_recovery_history_remains_readable(tmp_path):
    journal,budget,_=retained(tmp_path,outcome='OUTCOME_UNKNOWN',timed=False)
    journal.observe('nx_fixture',response(status='filled',filled_qty='2',
        filled_avg_price='99',updated_at='1970-01-01T00:00:00Z'))
    request_head=journal.recovery()['head_sha256']
    recovered=paper_provider_post_recovery.recover(budget.path,journal.path,
        expected_account_id=ACCOUNT,client_order_id='nx_fixture',
        expected_post_budget_head=budget.inspect()['head_sha256'],
        expected_request_head=request_head,confirm_original_id_resolved=True,
        confirm_no_resubmission=True,admission=lambda:1002)
    result=subject.review(budget,expected_post_head=recovered['head_sha256'],
        request_bindings=[binding(journal)])
    assert result['complete_local_history_consistent'] is False
    assert result['exact_recovery_bindings']==1
    assert result['recovery_request_history_disagreements']==0
    assert 'LEGACY_REQUEST_MARKER_UNBOUND' in result['reasons']
    assert 'POST_RECOVERY_REQUEST_HISTORY_DISAGREEMENT' not in result['reasons']
    assert journal.recovery()['requests'][0]['submission_admission'] is None


def test_resolved_interruption_binds_exact_terminal_request_prefix(tmp_path):
    journal,budget,head=resolved_interrupted(tmp_path)
    result=subject.review(budget,expected_post_head=head,
        request_bindings=[binding(journal)])
    assert result['complete_local_history_consistent']
    assert result['post_recoveries']==result['exact_recovery_bindings']==1
    assert result['interrupted_unknown_attempts']==1
    assert result['recovered_interrupted_attempts']==1
    assert result['unrecovered_interrupted_attempts']==0
    assert result['reasons']==[]


def test_recovered_interruption_outcome_mismatch_requires_review(
        tmp_path,monkeypatch):
    journal,budget,head=resolved_interrupted(tmp_path)
    recoveries=budget.recovery_history()
    monkeypatch.setattr(budget,'recovery_history',lambda:(dict(recoveries[0],
        blocked_outcome='OUTCOME_UNKNOWN'),))
    result=subject.review(budget,expected_post_head=head,
        request_bindings=[binding(journal)])
    assert not result['complete_local_history_consistent']
    assert result['recovery_request_history_disagreements']==1
    assert 'POST_RECOVERY_REQUEST_HISTORY_DISAGREEMENT' in result['reasons']


def test_invalid_interruption_recovery_is_not_counted_as_recovered(
        tmp_path,monkeypatch):
    journal,budget,head=resolved_interrupted(tmp_path)
    recoveries=budget.recovery_history()
    monkeypatch.setattr(budget,'recovery_history',lambda:(dict(recoveries[0],
        request_resolution_head_sha256='f'*64),))
    result=subject.review(budget,expected_post_head=head,
        request_bindings=[binding(journal)])
    assert not result['complete_local_history_consistent']
    assert result['exact_recovery_bindings']==0
    assert result['recovered_interrupted_attempts']==0
    assert result['unrecovered_interrupted_attempts']==1
    assert 'POST_RECOVERY_REQUEST_HISTORY_DISAGREEMENT' in result['reasons']
    assert 'INTERRUPTED_POST_ATTEMPT_UNBOUND' in result['reasons']


def test_duplicate_interruption_recovery_binding_requires_review(
        tmp_path,monkeypatch):
    journal,budget,head=resolved_interrupted(tmp_path)
    recovery=budget.recovery_history()[0]
    monkeypatch.setattr(budget,'recovery_history',lambda:(recovery,dict(recovery)))
    monkeypatch.setattr(budget,'inspect',lambda:dict(
        PaperProviderPostBudget(budget.path).inspect(),recoveries=2))
    result=subject.review(budget,expected_post_head=head,
        request_bindings=[binding(journal)])
    assert not result['complete_local_history_consistent']
    assert result['duplicate_recovery_bindings']==1
    assert 'DUPLICATE_RECOVERY_BINDING' in result['reasons']


def test_stale_heads_and_related_paths_fail_before_mutation(tmp_path):
    journal,budget,head=retained(tmp_path);before=(budget.path.read_bytes(),journal.path.read_bytes())
    for post,request in (('f'*64,journal.recovery()['head_sha256']),
                         (head,'e'*64)):
        with pytest.raises(ValueError,match='HEAD_CHANGED'):
            subject.review(budget,expected_post_head=post,
                request_bindings=[dict(journal=journal,expected_head=request)])
        assert before==(budget.path.read_bytes(),journal.path.read_bytes())
    with pytest.raises(ValueError,match='RELATED_PATHS_REQUIRED_DISTINCT'):
        subject.review(budget,expected_post_head=head,
            request_bindings=[dict(journal=BrokerRequestJournal(budget.path,ACCOUNT),
                expected_head=journal.recovery()['head_sha256'])])


def test_omitted_account_and_unbound_checked_marker_require_review(tmp_path):
    first,budget,head=retained(tmp_path,at=1000)
    second,budget,head=retained(tmp_path,account=OTHER,identity='nx_other',
        post_head=head,at=1061,budget=budget)
    omitted=subject.review(budget,expected_post_head=head,
        request_bindings=[binding(first)])
    assert not omitted['complete_local_history_consistent']
    assert 'POST_ACCOUNT_JOURNAL_MISSING' in omitted['reasons']
    extra=plan(client_order_id='nx_extra');first.prepare(extra)
    selected=first.lookup_request('nx_extra')
    first.begin_submission_checked('nx_extra',expected_head=selected['head_sha256'],
        expected_payload_sha256=extra['payload_sha256'],admission=lambda:2000)
    unbound=subject.review(budget,expected_post_head=head,
        request_bindings=[binding(first),binding(second)])
    assert not unbound['complete_local_history_consistent']
    assert unbound['unbound_checked_request_markers']==1
    assert 'CHECKED_REQUEST_MARKER_UNBOUND' in unbound['reasons']


def test_interrupted_provider_attempt_remains_explicitly_unbound(tmp_path):
    prepared=plan();journal=BrokerRequestJournal(tmp_path/'request.sqlite3',ACCOUNT)
    journal.prepare(prepared);selected=journal.lookup_request('nx_fixture')
    budget=PaperProviderPostBudget(tmp_path/'post.sqlite3')
    owner=budget.ownership();owner.__enter__()
    token=budget.begin(account_id=ACCOUNT,
        request_before_head_sha256=selected['head_sha256'],
        payload_sha256=prepared['payload_sha256'],client_order_id='nx_fixture',
        admission=lambda:1000,ownership=owner,expected_head=ZERO)
    owner.__exit__();head=budget.inspect()['head_sha256']
    budget.interrupt(token,expected_head=head,confirm_interrupted=True,
        admission=lambda:1001)
    result=subject.review(budget,expected_post_head=budget.inspect()['head_sha256'],
        request_bindings=[binding(journal)])
    assert not result['complete_local_history_consistent']
    assert result['interrupted_unknown_attempts']==1
    assert result['reasons']==['INTERRUPTED_POST_ATTEMPT_UNBOUND']


def test_pending_provider_attempt_never_reports_complete(tmp_path):
    prepared=plan();journal=BrokerRequestJournal(tmp_path/'request.sqlite3',ACCOUNT)
    journal.prepare(prepared);selected=journal.lookup_request('nx_fixture')
    budget=PaperProviderPostBudget(tmp_path/'post.sqlite3')
    owner=budget.ownership();owner.__enter__()
    budget.begin(account_id=ACCOUNT,request_before_head_sha256=selected['head_sha256'],
        payload_sha256=prepared['payload_sha256'],client_order_id='nx_fixture',
        admission=lambda:1000,ownership=owner,expected_head=ZERO)
    owner.__exit__()
    result=subject.review(budget,expected_post_head=budget.inspect()['head_sha256'],
        request_bindings=[binding(journal)])
    assert not result['complete_local_history_consistent']
    assert result['reasons']==['POST_ATTEMPT_PENDING']


def test_request_change_during_composition_fails_closed(tmp_path,monkeypatch):
    journal,budget,head=retained(tmp_path);before=budget.path.read_bytes()
    original=journal.observations_at_heads
    def changed(heads):
        result=original(heads)
        with sqlite3.connect(journal.path) as db:
            db.execute("UPDATE events SET digest=? WHERE seq=2",('f'*64,));db.commit()
        return result
    monkeypatch.setattr(journal,'observations_at_heads',changed)
    with pytest.raises(ValueError):
        subject.review(budget,expected_post_head=head,request_bindings=[binding(journal)])
    assert budget.path.read_bytes()==before


@pytest.mark.parametrize('target', ('post_budget', 'first_journal',
    'second_journal'))
def test_every_store_object_is_pinned_across_multi_account_review(
        tmp_path, monkeypatch, target):
    first,budget,head=retained(tmp_path,at=1000)
    second,budget,head=retained(tmp_path,account=OTHER,identity='nx_other',
        outcome='RESPONSE_OBSERVED',post_head=head,at=1061,budget=budget,
        observed=True)
    stores=dict(post_budget=budget, first_journal=first,
        second_journal=second)
    store=stores[target];original_path=store.path
    clone=tmp_path/f'{target}-clone.sqlite3'
    method='history' if target=='post_budget' else 'observations_at_heads'
    original=getattr(store,method)

    def retarget(*args,**kwargs):
        result=original(*args,**kwargs)
        shutil.copyfile(original_path,clone)
        store.path=clone
        return result

    monkeypatch.setattr(store,method,retarget)
    with pytest.raises(ValueError,match='STORE_BINDING_CHANGED'):
        subject.review(budget,expected_post_head=head,
            request_bindings=[binding(first),binding(second)])
    assert original_path.exists() and clone.exists()


@pytest.mark.parametrize('target', ('post_budget', 'first_journal',
    'second_journal'))
def test_every_selected_file_replacement_at_same_path_fails_closed(
        tmp_path, monkeypatch, target):
    first,budget,head=retained(tmp_path,at=1000)
    second,budget,head=retained(tmp_path,account=OTHER,identity='nx_other',
        outcome='RESPONSE_OBSERVED',post_head=head,at=1061,budget=budget,
        observed=True)
    stores=dict(post_budget=budget, first_journal=first,
        second_journal=second)
    store=stores[target];path=store.path
    clone=tmp_path/f'{target}-replacement.sqlite3'
    backup=tmp_path/f'{target}-original.sqlite3'
    shutil.copyfile(path,clone)
    method='history' if target=='post_budget' else 'observations_at_heads'
    original=getattr(store,method)

    def replace(*args,**kwargs):
        result=original(*args,**kwargs)
        path.replace(backup);shutil.copyfile(clone,path)
        return result

    monkeypatch.setattr(store,method,replace)
    with pytest.raises(ValueError,
            match='PAPER_PROVIDER_POST_REVIEW_FILE_IDENTITY_CHANGED'):
        subject.review(budget,expected_post_head=head,
            request_bindings=[binding(first),binding(second)])
    assert path.read_bytes()==backup.read_bytes()==clone.read_bytes()


@pytest.mark.parametrize('target', ('post_budget', 'first_journal',
    'second_journal'))
def test_every_selected_same_head_rewrite_fails_closed(
        tmp_path, monkeypatch, target):
    first,budget,head=retained(tmp_path,at=1000)
    second,budget,head=retained(tmp_path,account=OTHER,identity='nx_other',
        outcome='RESPONSE_OBSERVED',post_head=head,at=1061,budget=budget,
        observed=True)
    stores=dict(post_budget=budget, first_journal=first,
        second_journal=second)
    store=stores[target];path=store.path
    method='history' if target=='post_budget' else 'observations_at_heads'
    original=getattr(store,method)

    def rewrite(*args,**kwargs):
        result=original(*args,**kwargs)
        with sqlite3.connect(path) as database:
            database.execute('PRAGMA user_version=1')
        return result

    monkeypatch.setattr(store,method,rewrite)
    with pytest.raises(ValueError,
            match='PAPER_PROVIDER_POST_REVIEW_FILE_SET_CHANGED'):
        subject.review(budget,expected_post_head=head,
            request_bindings=[binding(first),binding(second)])


def _mutate_metadata_and_fail(path):
    stat = os.stat(path)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    raise RuntimeError('injected provider post history reader failure')


@pytest.mark.parametrize('target', (
    'post_budget', 'first_journal', 'second_journal'))
def test_initial_post_reader_failure_rechecks_all_journals(
        tmp_path, monkeypatch, target):
    first,budget,head=retained(tmp_path,at=1000)
    second,budget,head=retained(tmp_path,account=OTHER,identity='nx_other',
        outcome='RESPONSE_OBSERVED',post_head=head,at=1061,budget=budget,
        observed=True)
    bindings=[binding(first),binding(second)]
    paths=dict(post_budget=budget.path,first_journal=first.path,
        second_journal=second.path)
    before={path:path.read_bytes() for path in paths.values()}
    original=budget.inspect

    def failed():
        original()
        _mutate_metadata_and_fail(paths[target])

    monkeypatch.setattr(budget,'inspect',failed)
    with pytest.raises(ValueError,match='PAPER_PROVIDER_POST_REVIEW_FILE_SET_CHANGED'):
        subject.review(budget,expected_post_head=head,request_bindings=bindings)
    assert before=={path:path.read_bytes() for path in before}


@pytest.mark.parametrize('reader', (
    'post_history', 'post_recovery_history', 'initial_request',
    'request_prefixes', 'final_request', 'final_post'))
def test_later_reader_failure_rechecks_all_journals(
        tmp_path, monkeypatch, reader):
    first,budget,head=retained(tmp_path,at=1000)
    second,budget,head=retained(tmp_path,account=OTHER,identity='nx_other',
        outcome='RESPONSE_OBSERVED',post_head=head,at=1061,budget=budget,
        observed=True)
    bindings=[binding(first),binding(second)]
    before={path:path.read_bytes() for path in
        (budget.path,first.path,second.path)}
    if reader in ('post_history','post_recovery_history'):
        method='history' if reader=='post_history' else 'recovery_history'
        original=getattr(budget,method)

        def failed():
            original()
            _mutate_metadata_and_fail(
                budget.path if reader=='post_history' else second.path)

        monkeypatch.setattr(budget,method,failed)
    elif reader in ('initial_request','final_request'):
        original=first.recovery;calls=0

        def failed():
            nonlocal calls
            result=original();calls+=1
            if calls==(1 if reader=='initial_request' else 2):
                _mutate_metadata_and_fail(first.path)
            return result

        monkeypatch.setattr(first,'recovery',failed)
    elif reader=='request_prefixes':
        original=second.observations_at_heads

        def failed(heads):
            original(heads)
            _mutate_metadata_and_fail(second.path)

        monkeypatch.setattr(second,'observations_at_heads',failed)
    else:
        original=budget.inspect;calls=0

        def failed():
            nonlocal calls
            result=original();calls+=1
            if calls==2:_mutate_metadata_and_fail(budget.path)
            return result

        monkeypatch.setattr(budget,'inspect',failed)
    with pytest.raises(ValueError,match='PAPER_PROVIDER_POST_REVIEW_FILE_SET_CHANGED'):
        subject.review(budget,expected_post_head=head,request_bindings=bindings)
    assert before=={path:path.read_bytes() for path in before}


def test_rollback_sidecar_fails_before_request_replay(tmp_path, monkeypatch):
    journal,budget,head=retained(tmp_path)
    selected=binding(journal)
    sidecar=budget.path.with_name(budget.path.name+'-journal')
    original=budget.history
    request_called=False

    def add_sidecar():
        result=original();sidecar.write_bytes(b'uncommitted');return result

    def request_replay():
        nonlocal request_called
        request_called=True

    monkeypatch.setattr(budget,'history',add_sidecar)
    monkeypatch.setattr(journal,'recovery',request_replay)
    with pytest.raises(ValueError,match=
            'PAPER_PROVIDER_POST_REVIEW_SQLITE_SIDECAR_REVIEW_REQUIRED'):
        subject.review(budget,expected_post_head=head,
            request_bindings=[selected])
    assert not request_called


def test_fixture_has_no_authority():
    result=subject.fixture_report()
    assert frozenset(result)==subject.PUBLIC_FIXTURE_KEYS
    assert result['passed'] and all(result[field] is False for field in subject.FLAGS)
