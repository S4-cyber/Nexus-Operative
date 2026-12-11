"""Exact-head provider POST to accepted-activity composition tests."""
import json
import os
import shutil
import sqlite3
from pathlib import Path

import pytest

from nexus import paper_provider_post_activity_review as subject
from nexus.alpaca_paper_contract import preview
from nexus.broker_request_journal import BrokerRequestJournal


def prepared(tmp_path, *, resolve_unknown=True, interrupted=False):
    budget, head, binding = subject._case(tmp_path,
        resolve_unknown=resolve_unknown, interrupted=interrupted)
    return budget, head, binding


def files(root):
    return {path.relative_to(root): path.read_bytes()
        for path in root.rglob('*') if path.is_file()}


class MutablePath:
    def __init__(self, path):
        self.path = path

    def __fspath__(self):
        return str(self.path)


def test_recovered_unknown_and_not_sent_bind_exact_accepted_history(tmp_path):
    budget, head, binding = prepared(tmp_path)
    before = files(tmp_path)
    result = subject.review(budget, expected_post_head=head,
        account_bindings=[binding])
    assert result['status'] == 'COMPLETE_LOCAL_POST_ACTIVITY_CONSISTENT'
    assert result['complete_local_post_activity_consistent']
    assert result['post_attempts'] == 2
    assert result['exact_activity_bindings'] == 1
    assert result['exact_not_sent_bindings'] == 1
    assert result['unresolved_unknown_attempts'] == 0
    assert result['reasons'] == []
    assert result['journal_files_rechecked_unchanged']
    assert result['semantic_reader_failures_rechecked']
    assert all(result[flag] is False for flag in subject.FLAGS)
    assert files(tmp_path) == before
    encoded = json.dumps(result)
    assert 'nx_accept_fixture' not in encoded
    assert 'nx_not_sent' not in encoded
    assert binding['account_id'] not in encoded


def test_unresolved_unknown_stays_review_required_even_with_accepted_activity(tmp_path):
    budget, head, binding = prepared(tmp_path, resolve_unknown=False)
    result = subject.review(budget, expected_post_head=head,
        account_bindings=[binding])
    assert result['status'] == 'REVIEW_REQUIRED'
    assert not result['complete_local_post_activity_consistent']
    assert result['exact_activity_bindings'] == 0
    assert result['unresolved_unknown_attempts'] == 1
    assert result['reasons'] == ['UNRESOLVED_POST_OUTCOME']
    assert result['uncertainty_preserved'] and not result['automatic_retry']


def test_recovered_interruption_binds_exact_accepted_activity(tmp_path):
    budget,head,binding=prepared(tmp_path,interrupted=True)
    result=subject.review(budget,expected_post_head=head,
        account_bindings=[binding])
    assert result['complete_local_post_activity_consistent']
    assert result['exact_activity_bindings']==1
    assert result['recovered_interrupted_attempts']==1
    assert result['unresolved_unknown_attempts']==0
    assert result['reasons']==[]


def test_recovered_interruption_outcome_mismatch_cannot_bind_activity(
        tmp_path,monkeypatch):
    budget,head,binding=prepared(tmp_path,interrupted=True)
    recoveries=budget.recovery_history()
    monkeypatch.setattr(budget,'recovery_history',lambda:(dict(recoveries[0],
        blocked_outcome='OUTCOME_UNKNOWN'),))
    result=subject.review(budget,expected_post_head=head,
        account_bindings=[binding])
    assert not result['complete_local_post_activity_consistent']
    assert result['recovered_interrupted_attempts']==0
    assert 'POST_HISTORY_INCOMPLETE' in result['reasons']
    assert 'UNRESOLVED_POST_OUTCOME' in result['reasons']


def test_unbound_prepared_request_row_requires_review(tmp_path):
    budget, head, binding = prepared(tmp_path)
    journal = binding['journal']
    asset = dict(symbol='BTC/USD', **{'class': 'crypto'}, status='active',
        tradable=True, fractionable=True, min_order_size='.5',
        min_trade_increment='.5', price_increment='.5')
    journal.prepare(preview('nx_unbound', 'BTC-USD', 'BUY', '2', '100', asset,
        metadata_at=90000, evaluated_at=90001))
    binding['expected_request_head'] = journal.recovery()['head_sha256']
    result = subject.review(budget, expected_post_head=head,
        account_bindings=[binding])
    assert not result['complete_local_post_activity_consistent']
    assert result['unbound_request_activity_rows'] == 1
    assert 'ACTIVITY_HISTORY_DISAGREEMENT' in result['reasons']
    assert 'UNBOUND_REQUEST_ACTIVITY_ROW' in result['reasons']


def test_activity_row_mutation_fails_complete_component_replay(monkeypatch,
        tmp_path):
    budget, head, binding = prepared(tmp_path)
    original = subject.activity.review
    def changed(**kwargs):
        result = original(**kwargs)
        rows = result['request_activity_review']['request_reviews']
        rows[0]['payload_sha256'] = 'f' * 64
        return result
    monkeypatch.setattr(subject.activity, 'review', changed)
    with pytest.raises(ValueError, match=
            'PAPER_PROVIDER_POST_ACTIVITY_ACTIVITY_COMPONENT_INVALID'):
        subject.review(budget, expected_post_head=head,
            account_bindings=[binding])


@pytest.mark.parametrize(('field', 'value'), (
    ('mode', 'FORGED_MODE'),
    ('status', 'REVIEW_REQUIRED'),
    ('read_only', False),
    ('reasons', ['FORGED_REASON']),
    ('unbound_post_attempts', 1),
    ('limitations', 'forged limitation'),
    ('private_extension', 'forged'),
))
def test_post_history_component_requires_independent_complete_replay(
        tmp_path, monkeypatch, field, value):
    budget, head, binding = prepared(tmp_path)
    original = subject.posts.review

    def malformed(*args, **kwargs):
        result = original(*args, **kwargs)
        result[field] = value
        return result

    monkeypatch.setattr(subject.posts, 'review', malformed)
    with pytest.raises(ValueError, match=
            'PAPER_PROVIDER_POST_ACTIVITY_POST_COMPONENT_INVALID'):
        subject.review(budget, expected_post_head=head,
            account_bindings=[binding])


@pytest.mark.parametrize(('field', 'value'), (
    ('mode', 'FORGED_MODE'),
    ('policy', 'forged.policy'),
    ('input_sha256', 'f' * 64),
    ('complete_collection_observations_accepted', False),
    ('legacy_baseline_absent', False),
    ('limitations', 'forged limitation'),
    ('private_extension', 'forged'),
))
def test_activity_component_requires_independent_complete_replay(
        tmp_path, monkeypatch, field, value):
    budget, head, binding = prepared(tmp_path)
    original = subject.activity.review

    def malformed(**kwargs):
        result = original(**kwargs)
        result[field] = value
        return result

    monkeypatch.setattr(subject.activity, 'review', malformed)
    with pytest.raises(ValueError, match=
            'PAPER_PROVIDER_POST_ACTIVITY_ACTIVITY_COMPONENT_INVALID'):
        subject.review(budget, expected_post_head=head,
            account_bindings=[binding])


def test_stale_post_head_and_aliased_paths_fail_before_mutation(tmp_path):
    budget, head, binding = prepared(tmp_path)
    before = files(tmp_path)
    with pytest.raises(ValueError, match='POST_HEAD_CHANGED'):
        subject.review(budget, expected_post_head='f' * 64,
            account_bindings=[binding])
    assert files(tmp_path) == before
    alias = dict(binding, pacing_path=binding['journal'].path)
    with pytest.raises(ValueError, match='RELATED_PATHS_REQUIRED_DISTINCT'):
        subject.review(budget, expected_post_head=head,
            account_bindings=[alias])


def test_request_change_after_activity_component_fails_final_recheck(
        tmp_path, monkeypatch):
    budget, head, binding = prepared(tmp_path)
    original = subject.activity.review
    def changed(**kwargs):
        result = original(**kwargs)
        asset = dict(symbol='BTC/USD', **{'class': 'crypto'}, status='active',
            tradable=True, fractionable=True, min_order_size='.5',
            min_trade_increment='.5', price_increment='.5')
        binding['journal'].prepare(preview('nx_raced', 'BTC-USD', 'BUY', '2',
            '100', asset, metadata_at=91000, evaluated_at=91001))
        return result
    monkeypatch.setattr(subject.activity, 'review', changed)
    with pytest.raises(ValueError, match=
            'PAPER_PROVIDER_POST_ACTIVITY_FILE_SET_CHANGED'):
        subject.review(budget, expected_post_head=head,
            account_bindings=[binding])


def _selected_paths(budget, binding):
    return dict(post_budget=budget.path, request_journal=binding['journal'].path,
        pacing=Path(binding['pacing_path']),
        activity=Path(binding['activity_store_path']),
        acceptance=Path(binding['acceptance_store_path']))


def _mutate_metadata_and_fail(path):
    stat = os.stat(path)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    raise RuntimeError('injected provider post activity reader failure')


@pytest.mark.parametrize('target', (
    'post_budget', 'request_journal', 'pacing', 'activity', 'acceptance'))
def test_initial_reader_failure_rechecks_every_selected_journal(
        tmp_path, monkeypatch, target):
    budget,head,binding=prepared(tmp_path)
    paths=_selected_paths(budget,binding)
    before={path:path.read_bytes() for path in paths.values()}
    original=budget.inspect

    def failed():
        original()
        _mutate_metadata_and_fail(paths[target])

    monkeypatch.setattr(budget,'inspect',failed)
    with pytest.raises(ValueError,match=
            'PAPER_PROVIDER_POST_ACTIVITY_FILE_SET_CHANGED'):
        subject.review(budget,expected_post_head=head,
            account_bindings=[binding])
    assert before=={path:path.read_bytes() for path in before}


@pytest.mark.parametrize(('reader','target'), (
    ('post_history','pacing'),
    ('post_recovery_history','acceptance'),
    ('post_review','activity'),
    ('activity_review','request_journal'),
    ('request_recovery','post_budget'),
    ('acceptance_status','pacing'),
    ('final_post','activity'),
    ('final_history','acceptance'),
    ('final_recovery','request_journal')))
def test_later_reader_failure_rechecks_every_selected_journal(
        tmp_path, monkeypatch, reader, target):
    budget,head,binding=prepared(tmp_path)
    paths=_selected_paths(budget,binding)
    before={path:path.read_bytes() for path in paths.values()}
    if reader in ('post_history','post_recovery_history'):
        method='history' if reader=='post_history' else 'recovery_history'
        original=getattr(budget,method)

        def failed():
            original()
            _mutate_metadata_and_fail(paths[target])

        monkeypatch.setattr(budget,method,failed)
    elif reader in ('post_review','activity_review'):
        component=subject.posts if reader=='post_review' else subject.activity
        original=component.review

        def failed(*args,**kwargs):
            original(*args,**kwargs)
            _mutate_metadata_and_fail(paths[target])

        monkeypatch.setattr(component,'review',failed)
    elif reader=='request_recovery':
        original=binding['journal'].recovery;calls=0

        def failed():
            nonlocal calls
            result=original();calls+=1
            if calls==3:_mutate_metadata_and_fail(paths[target])
            return result

        monkeypatch.setattr(binding['journal'],'recovery',failed)
    elif reader=='acceptance_status':
        original=subject.activity.acceptance_status;calls=0

        def failed(**kwargs):
            nonlocal calls
            result=original(**kwargs);calls+=1
            if calls==3:_mutate_metadata_and_fail(paths[target])
            return result

        monkeypatch.setattr(subject.activity,'acceptance_status',failed)
    else:
        method = dict(final_post='inspect', final_history='history',
            final_recovery='recovery_history')[reader]
        fail_at = 4 if reader=='final_post' else 3
        original=getattr(budget,method);calls=0

        def failed():
            nonlocal calls
            result=original();calls+=1
            if calls==fail_at:_mutate_metadata_and_fail(paths[target])
            return result

        monkeypatch.setattr(budget,method,failed)
    with pytest.raises(ValueError,match=
            'PAPER_PROVIDER_POST_ACTIVITY_FILE_SET_CHANGED'):
        subject.review(budget,expected_post_head=head,
            account_bindings=[binding])
    assert before=={path:path.read_bytes() for path in before}


@pytest.mark.parametrize('target', ('post_budget', 'journal'))
def test_store_objects_cannot_retarget_during_activity_component(
        tmp_path, monkeypatch, target):
    budget,head,binding=prepared(tmp_path)
    store=budget if target=='post_budget' else binding['journal']
    original_path=store.path;clone=tmp_path/f'{target}-clone.sqlite3'
    original=subject.activity.review

    def retarget(**kwargs):
        result=original(**kwargs)
        shutil.copyfile(original_path,clone)
        store.path=clone
        return result

    monkeypatch.setattr(subject.activity,'review',retarget)
    with pytest.raises(ValueError,match='STORE_BINDING_CHANGED'):
        subject.review(budget,expected_post_head=head,
            account_bindings=[binding])
    assert original_path.exists() and clone.exists()


@pytest.mark.parametrize('field', (
    'pacing_path', 'activity_store_path', 'acceptance_store_path'))
def test_account_binding_paths_are_frozen_before_post_review(
        tmp_path, monkeypatch, field):
    budget,head,binding=prepared(tmp_path)
    original_path=Path(binding[field])
    clone=tmp_path/f'{field}-clone.sqlite3'
    shutil.copyfile(original_path,clone)
    supplied=MutablePath(original_path);binding[field]=supplied
    original_posts=subject.posts.review
    original_activity=subject.activity.review
    seen=[]

    def retarget(*args,**kwargs):
        result=original_posts(*args,**kwargs);supplied.path=clone
        return result

    def inspect_path(**kwargs):
        seen.append(Path(kwargs[field]))
        return original_activity(**kwargs)

    monkeypatch.setattr(subject.posts,'review',retarget)
    monkeypatch.setattr(subject.activity,'review',inspect_path)
    result=subject.review(budget,expected_post_head=head,
        account_bindings=[binding])
    assert result['complete_local_post_activity_consistent']
    assert seen and all(path==original_path for path in seen)


@pytest.mark.parametrize('field', (
    'pacing_path', 'activity_store_path', 'acceptance_store_path'))
def test_account_binding_parent_aliases_are_resolved_before_nested_reviews(
        tmp_path, monkeypatch, field):
    budget,head,binding=prepared(tmp_path)
    original_path=Path(binding[field]).resolve()
    alias=tmp_path/'caller-alias-component';alias.mkdir()
    binding[field]=alias/'..'/original_path.name
    original_activity=subject.activity.review
    seen=[]

    def inspect_path(**kwargs):
        seen.append(Path(kwargs[field]))
        return original_activity(**kwargs)

    monkeypatch.setattr(subject.activity,'review',inspect_path)
    result=subject.review(budget,expected_post_head=head,
        account_bindings=[binding])
    assert result['complete_local_post_activity_consistent']
    assert seen and all(path==original_path for path in seen)


@pytest.mark.parametrize('field', (
    'pacing_path', 'activity_store_path', 'acceptance_store_path'))
def test_ancillary_file_replacement_at_same_path_fails_closed(
        tmp_path, monkeypatch, field):
    budget,head,binding=prepared(tmp_path)
    path=Path(binding[field]);clone=tmp_path/f'{field}-clone.sqlite3'
    backup=tmp_path/f'{field}-original.sqlite3'
    shutil.copyfile(path,clone)
    original=subject.posts.review

    def replace(*args,**kwargs):
        result=original(*args,**kwargs)
        path.replace(backup);shutil.copyfile(clone,path)
        return result

    monkeypatch.setattr(subject.posts,'review',replace)
    with pytest.raises(ValueError,
            match='PAPER_PROVIDER_POST_ACTIVITY_FILE_IDENTITY_CHANGED'):
        subject.review(budget,expected_post_head=head,
            account_bindings=[binding])
    assert path.read_bytes()==backup.read_bytes()==clone.read_bytes()


@pytest.mark.parametrize(('target','code'), (
    ('post_budget','PAPER_PROVIDER_POST_ACTIVITY_FILE_SET_CHANGED'),
    ('journal','PAPER_PROVIDER_POST_ACTIVITY_FILE_SET_CHANGED'),
    ('pacing_path','PAPER_PROVIDER_POST_ACTIVITY_FILE_SET_CHANGED'),
    ('activity_store_path','PAPER_PROVIDER_POST_ACTIVITY_FILE_SET_CHANGED'),
    ('acceptance_store_path','PAPER_PROVIDER_POST_ACTIVITY_FILE_SET_CHANGED')))
def test_selected_same_head_rewrite_fails_closed(
        tmp_path, monkeypatch, target, code):
    budget,head,binding=prepared(tmp_path)
    path=Path(budget.path if target=='post_budget' else
        binding['journal'].path if target=='journal' else binding[target])
    original=budget.recovery_history

    def rewrite():
        result=original()
        with sqlite3.connect(path) as database:
            database.execute('PRAGMA user_version=1')
        return result

    monkeypatch.setattr(budget,'recovery_history',rewrite)
    with pytest.raises(ValueError,match=code):
        subject.review(budget,expected_post_head=head,
            account_bindings=[binding])


def test_rollback_sidecar_fails_before_result(tmp_path, monkeypatch):
    budget,head,binding=prepared(tmp_path)
    sidecar=budget.path.with_name(budget.path.name+'-journal')
    original=budget.recovery_history
    calls=[]

    def add_sidecar():
        result=original();calls.append(1)
        if len(calls)==3:sidecar.write_bytes(b'uncommitted')
        return result

    monkeypatch.setattr(budget,'recovery_history',add_sidecar)
    with pytest.raises(ValueError,match=
            'PAPER_PROVIDER_POST_ACTIVITY_SQLITE_SIDECAR_REVIEW_REQUIRED'):
        subject.review(budget,expected_post_head=head,
            account_bindings=[binding])


def test_account_scope_and_binding_shape_fail_closed(tmp_path):
    budget, head, binding = prepared(tmp_path)
    wrong = dict(binding, journal=BrokerRequestJournal(
        binding['journal'].path, 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'))
    with pytest.raises(ValueError, match='ACCOUNT_SCOPE_DISAGREEMENT'):
        subject.review(budget, expected_post_head=head,
            account_bindings=[wrong])
    malformed = dict(binding); malformed['extra'] = True
    with pytest.raises(ValueError, match='ACCOUNT_BINDING_INVALID'):
        subject.review(budget, expected_post_head=head,
            account_bindings=[malformed])


def test_path_guard_supports_full_seven_account_shape_and_rejects_aliases(
        tmp_path):
    paths = [tmp_path / 'post.sqlite3']
    for index in range(7):
        paths.extend(tmp_path / f'account-{index}-{name}.sqlite3'
            for name in ('request', 'pacing', 'activity', 'acceptance'))
    subject._check_related_paths(paths)
    paths[-1] = paths[1].with_name(paths[1].name + '-wal')
    with pytest.raises(ValueError, match='RELATED_PATHS_REQUIRED_DISTINCT'):
        subject._check_related_paths(paths)


def test_fixture_is_private_and_never_authoritative():
    result = subject.fixture_report()
    assert result['passed']
    assert result['recovered_unknown_bound_to_accepted_activity']
    assert result['not_sent_bound_without_activity']
    assert result['unresolved_unknown_requires_review']
    assert result['journals_unchanged']
    assert result['journal_file_fingerprints_rechecked']
    assert result['semantic_reader_failures_rechecked']
    assert result['output_never_authoritative']
    assert all(result[flag] is False for flag in subject.FLAGS)

@pytest.mark.parametrize('field', (
    'pacing_path', 'activity_store_path', 'acceptance_store_path'))
def test_selected_leaf_symlink_cannot_be_hidden_by_parent_pinning(tmp_path, field):
    budget, head, binding = prepared(tmp_path)
    selected = Path(binding[field])
    link = tmp_path / (field + '-selected-leaf.sqlite3')
    try:
        link.symlink_to(selected)
    except (OSError, NotImplementedError):
        pytest.skip('symlink creation unavailable for this Windows profile')
    alias = tmp_path / (field + '-parent-alias')
    alias.mkdir()
    selected_alias = alias / '..' / link.name
    assert subject._frozen_path(selected_alias, 'TEST_PATH_INVALID') == link
    binding = dict(binding, **{field: selected_alias})
    before = files(tmp_path)
    with pytest.raises(ValueError, match='FILE_IDENTITY_UNAVAILABLE'):
        subject.review(budget, expected_post_head=head,
            account_bindings=[binding])
    assert files(tmp_path) == before

@pytest.mark.parametrize('field', (
    'pacing_path', 'activity_store_path', 'acceptance_store_path'))
def test_selected_leaf_replaced_with_symlink_during_semantic_read_fails_closed(
        tmp_path, monkeypatch, field):
    budget, head, binding = prepared(tmp_path)
    selected = Path(binding[field])
    backup = tmp_path / (field + '-original.sqlite3')
    staged_link = tmp_path / (field + '-replacement-link.sqlite3')
    try:
        staged_link.symlink_to(backup)
    except (OSError, NotImplementedError):
        pytest.skip('symlink creation unavailable for this Windows profile')
    original_bytes = selected.read_bytes()
    original = subject.posts.review

    def replace(*args, **kwargs):
        result = original(*args, **kwargs)
        selected.replace(backup)
        staged_link.replace(selected)
        return result

    monkeypatch.setattr(subject.posts, 'review', replace)
    with pytest.raises(ValueError, match='PAPER_PROVIDER_POST_ACTIVITY_FILE_IDENTITY_CHANGED'):
        subject.review(budget, expected_post_head=head,
            account_bindings=[binding])
    assert selected.is_symlink()
    assert backup.read_bytes() == original_bytes

@pytest.mark.parametrize('field', (
    'pacing_path', 'activity_store_path', 'acceptance_store_path'))
def test_selected_hardlink_alias_is_rejected_before_semantic_read(tmp_path, field):
    budget, head, binding = prepared(tmp_path)
    selected = Path(binding[field])
    alias = tmp_path / (field + '-hardlink.sqlite3')
    try:
        alias.hardlink_to(selected)
    except (OSError, NotImplementedError):
        pytest.skip('hardlink creation unavailable for this test volume')
    parent = tmp_path / (field + '-hardlink-parent')
    parent.mkdir()
    supplied = parent / '..' / alias.name
    assert subject._frozen_path(supplied, 'TEST_PATH_INVALID') == alias
    binding = dict(binding, **{field: supplied})
    before = files(tmp_path)
    with pytest.raises(ValueError, match='FILE_IDENTITY_UNAVAILABLE'):
        subject.review(budget, expected_post_head=head,
            account_bindings=[binding])
    assert files(tmp_path) == before
