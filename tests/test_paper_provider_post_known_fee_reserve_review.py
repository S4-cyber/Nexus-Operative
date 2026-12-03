"""Provider POST/reference composition to retained known-fee reserve path."""
import json
import os
import shutil
import sqlite3
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

from nexus import paper_provider_post_known_fee_reserve_review as subject


def snapshot(root):
    return {path.relative_to(root): path.read_bytes()
        for path in root.rglob('*') if path.is_file()}


class MutablePath:
    def __init__(self, path):
        self.path = path

    def __fspath__(self):
        return str(self.path)


def test_known_fee_reserve_path_matches_supplied_closing_without_writes(tmp_path):
    args = subject._fixture(tmp_path)
    before = snapshot(tmp_path)
    result = subject.review(**args)
    assert result['fee_reference_component_bound']
    assert result['retained_known_fee_reservations_applied']
    assert result['retained_known_fee_debits_covered']
    assert result['known_fee_adjusted_closing_balances_match']
    assert result['accepted_orders_with_referenced_fees'] == 1
    assert result['execution_groups_reviewed'] == 2
    assert result['accepted_fills_reviewed'] == 2
    assert result['retained_fees_reviewed'] == 2
    assert result['retained_known_fee_debits'] == {'USD': '1', 'BTC': '0'}
    assert result['minimum_known_fee_reserved_balances'] == {
        'USD': '801', 'BTC': '0'}
    assert result['journal_files_rechecked_unchanged']
    assert result['semantic_reader_failures_rechecked']
    assert result['known_fee_reservation_is_retrospective']
    assert all(result[flag] is False for flag in subject.FLAGS)
    assert subject.review(**args) == result
    assert snapshot(tmp_path) == before


def test_independently_named_replay_matches_complete_primary_report(tmp_path):
    args = subject._fixture(tmp_path)
    assert subject.replay(**args) == subject.review(**args)


def test_caller_observations_are_detached_before_composed_review(
        tmp_path,monkeypatch):
    from nexus.paper_observation_review import _fixture_observation
    from nexus.portable_paper_observation import validate
    args=subject._fixture(tmp_path)
    opening=args['opening_observation'];closing=args['closing_observation']
    original_opening=deepcopy(opening);original_closing=deepcopy(closing)
    epoch=1792195200+18*3600
    transient_opening=_fixture_observation(
        args['account_id'],'2000','0',epoch-2,epoch-1)
    transient_closing=_fixture_observation(
        args['account_id'],'1801','2',epoch+3,epoch+4)
    original=subject._totals

    def mutate_caller_then_read(observation):
        opening.clear();opening.update(transient_opening)
        closing.clear();closing.update(transient_closing)
        try:return original(observation)
        finally:
            opening.clear();opening.update(original_opening)
            closing.clear();closing.update(original_closing)

    monkeypatch.setattr(subject,'_totals',mutate_caller_then_read)
    result=subject.review(**args)
    assert result['opening_manifest_sha256']==validate(original_opening)['manifest_sha256']
    assert result['closing_manifest_sha256']==validate(original_closing)['manifest_sha256']
    assert result['known_fee_adjusted_closing_balances_match']
    assert opening==original_opening and closing==original_closing


def test_date_only_fee_is_reserved_without_inventing_posting_time(tmp_path):
    result = subject.review(**subject._fixture(tmp_path, fee_mode='linked'))
    assert result['retained_known_fee_reservations_applied']
    assert not result['known_fee_posting_verified']
    assert not result['fee_posting_interval_verified']


def test_zero_fee_record_cannot_make_reserve_path_vacuously_pass(tmp_path):
    from nexus.broker_activity_store import BrokerActivityStore
    args = subject._fixture(tmp_path)
    records = BrokerActivityStore(args['activity_store_path'],
        args['account_id']).inspect()['normalized_activities']
    for record in records:
        if record['kind'] != 'FILL':
            record['amount'] = '0'
    with pytest.raises(ValueError, match='POSITIVE_FEE_OBLIGATION_REQUIRED'):
        subject._reserve_path(records, {'USD': Decimal(1000),
            'BTC': Decimal(0)})


def test_each_accepted_fill_requires_its_own_explicit_fee_reference():
    order = '11234567-89ab-cdef-0123-456789abcdef'
    first = dict(kind='FILL', activity_id='fill_1', broker_order_id=order,
        occurred_at='2026-10-17T18:00:01+00:00', quantity='1', price='98',
        side='BUY')
    second = dict(kind='FILL', activity_id='fill_2', broker_order_id=order,
        occurred_at='2026-10-17T18:00:02+00:00', quantity='1', price='100',
        side='BUY')
    fee = dict(kind='FEE', activity_id='fee_2', order_reference=order,
        unverified_execution_reference='fill_2', asset='USD', amount='1')

    with pytest.raises(ValueError,
            match='ACCEPTED_FILL_WITHOUT_REFERENCED_FEE'):
        subject._reserve_path([first, second, fee],
            {'USD': Decimal(1000), 'BTC': Decimal(0)})


@pytest.mark.parametrize(('changes','code'), [
    ({'closing_cash': '802'}, 'KNOWN_FEE_ADJUSTED_BALANCE_DISAGREEMENT'),
    ({'opening_cash': '50', 'closing_cash': '1'},
        'KNOWN_FEE_DEBITS_NOT_COVERED'),
    ({'fee_mode': None}, 'PAPER_PROVIDER_POST_FEE_REFERENCE_FEES_REQUIRED')])
def test_balance_funding_and_missing_fee_fail_closed(tmp_path, changes, code):
    args = subject._fixture(tmp_path, **changes)
    before = snapshot(tmp_path)
    with pytest.raises(ValueError, match=code):
        subject.review(**args)
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize('field', [
    'fee_coverage_complete', 'fee_execution_links_verified',
    'spendable_funds_verified', 'ready_for_routing'])
def test_reference_component_authority_promotion_is_rejected(
        tmp_path, monkeypatch, field):
    args = subject._fixture(tmp_path)
    original = subject.references.review
    def promoted(**kwargs):
        result = original(**kwargs)
        result[field] = True
        return result
    monkeypatch.setattr(subject.references, 'review', promoted)
    with pytest.raises(ValueError, match='REFERENCE_COMPONENT_INVALID'):
        subject.review(**args)


@pytest.mark.parametrize(('field', 'value'), (
    ('policy', 'forged.policy'),
    ('account_sha256', 'f' * 64),
    ('input_sha256', 'f' * 64),
    ('retained_fee_records', 999),
    ('explicitly_referenced_fee_records', 999),
    ('timestamped_fee_references', 999),
    ('date_only_fee_references', 999),
    ('reference_semantics_unverified', False),
    ('limitations', 'forged limitation'),
    ('private_extension', 'forged'),
))
def test_reference_requires_independent_complete_component_replay(
        tmp_path, monkeypatch, field, value):
    args = subject._fixture(tmp_path)
    original = subject.references.review

    def changed(**kwargs):
        result = original(**kwargs)
        result[field] = value
        return result

    monkeypatch.setattr(subject.references, 'review', changed)
    with pytest.raises(ValueError, match='REFERENCE_COMPONENT_INVALID'):
        subject.review(**args)


def test_concurrent_activity_change_is_retained_and_refused(tmp_path, monkeypatch):
    args = subject._fixture(tmp_path)
    original = subject._reserve_path
    def changed(records, opening):
        result = original(records, opening)
        from nexus.broker_activity_store import BrokerActivityStore
        BrokerActivityStore(args['activity_store_path'], args['account_id']).retain(
            [], [], after='2026-10-16T00:00:00Z',
            until='2026-10-17T00:00:00Z')
        return result
    monkeypatch.setattr(subject, '_reserve_path', changed)
    with pytest.raises(ValueError):
        subject.review(**args)


@pytest.mark.parametrize('target', ('post_budget', 'journal'))
def test_store_objects_cannot_retarget_during_fee_reserve_path(
        tmp_path, monkeypatch, target):
    args=subject._fixture(tmp_path);store=args[target]
    original_path=store.path;clone=tmp_path/f'{target}-clone.sqlite3'
    original=subject._reserve_path

    def retarget(records,opening):
        result=original(records,opening)
        shutil.copyfile(original_path,clone)
        store.path=clone
        return result

    monkeypatch.setattr(subject,'_reserve_path',retarget)
    with pytest.raises(ValueError,match='STORE_BINDING_CHANGED'):
        subject.review(**args)
    assert original_path.exists() and clone.exists()


@pytest.mark.parametrize('field', (
    'pacing_path', 'activity_store_path', 'acceptance_store_path'))
def test_ancillary_paths_are_frozen_before_reference_review(
        tmp_path, monkeypatch, field):
    args=subject._fixture(tmp_path);original_path=Path(args[field])
    clone=tmp_path/f'{field}-clone.sqlite3'
    shutil.copyfile(original_path,clone)
    supplied=MutablePath(original_path);args[field]=supplied
    original=subject.references.review
    calls=[];seen=[]

    def retarget(**kwargs):
        seen.append(Path(kwargs[field]))
        result=original(**kwargs);calls.append(1)
        if len(calls)==1:supplied.path=clone
        return result

    monkeypatch.setattr(subject.references,'review',retarget)
    result=subject.review(**args)
    assert result['journals_rechecked_unchanged']
    assert len(seen)>=2 and all(path==original_path for path in seen)


@pytest.mark.parametrize('field', (
    'pacing_path', 'activity_store_path', 'acceptance_store_path'))
def test_ancillary_parent_aliases_are_resolved_before_reference_review(
        tmp_path, monkeypatch, field):
    args=subject._fixture(tmp_path);original_path=Path(args[field]).resolve()
    alias=tmp_path/'caller-alias-component';alias.mkdir()
    args[field]=alias/'..'/original_path.name
    original=subject.references.review
    seen=[]

    def inspect_path(**kwargs):
        seen.append(Path(kwargs[field]))
        return original(**kwargs)

    monkeypatch.setattr(subject.references,'review',inspect_path)
    result=subject.review(**args)
    assert result['journals_rechecked_unchanged']
    assert len(seen)>=2 and all(path==original_path for path in seen)


@pytest.mark.parametrize('target', (
    'post_budget', 'journal', 'pacing_path', 'activity_store_path',
    'acceptance_store_path'))
def test_selected_file_replacement_at_same_path_fails_closed(
        tmp_path, monkeypatch, target):
    args=subject._fixture(tmp_path)
    path=Path(args[target].path if target in ('post_budget','journal')
        else args[target])
    clone=tmp_path/f'{target}-replacement.sqlite3'
    backup=tmp_path/f'{target}-original.sqlite3'
    shutil.copyfile(path,clone)
    original=subject.references.review

    def replace(**kwargs):
        result=original(**kwargs)
        path.replace(backup);shutil.copyfile(clone,path)
        return result

    monkeypatch.setattr(subject.references,'review',replace)
    with pytest.raises(ValueError,
            match='PAPER_PROVIDER_POST_KNOWN_FEE_RESERVE_FILE_IDENTITY_CHANGED'):
        subject.review(**args)
    assert path.read_bytes()==backup.read_bytes()==clone.read_bytes()


@pytest.mark.parametrize('target', (
    'post_budget', 'journal', 'pacing_path', 'activity_store_path',
    'acceptance_store_path'))
def test_same_head_journal_rewrite_fails_closed(tmp_path, monkeypatch, target):
    args = subject._fixture(tmp_path)
    path = Path(args[target].path if target in ('post_budget', 'journal')
        else args[target])
    original = subject.references.review

    def rewrite(**kwargs):
        result = original(**kwargs)
        with sqlite3.connect(path) as database:
            database.execute('PRAGMA user_version=1')
        return result

    monkeypatch.setattr(subject.references, 'review', rewrite)
    with pytest.raises(ValueError, match=
            'PAPER_PROVIDER_POST_KNOWN_FEE_RESERVE_FILE_SET_CHANGED'):
        subject.review(**args)


def _mutate_metadata_and_fail(path):
    stat = os.stat(path)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    raise RuntimeError('injected known fee reserve reader failure')


@pytest.mark.parametrize('target', (
    'post_budget', 'journal', 'pacing_path', 'activity_store_path',
    'acceptance_store_path'))
def test_initial_reference_failure_rechecks_all_journals(
        tmp_path, monkeypatch, target):
    args = subject._fixture(tmp_path)
    path = Path(args[target].path if target in ('post_budget', 'journal')
        else args[target])
    before = snapshot(tmp_path)
    original = subject.references.review

    def failed_reference(**kwargs):
        original(**kwargs)
        _mutate_metadata_and_fail(path)

    monkeypatch.setattr(subject.references, 'review', failed_reference)
    with pytest.raises(ValueError, match=
            'PAPER_PROVIDER_POST_KNOWN_FEE_RESERVE_FILE_SET_CHANGED'):
        subject.review(**args)
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize('reader', (
    'opening_totals', 'closing_totals', 'retained_activity', 'reserve_path',
    'repeated_reference', 'final_retained'))
def test_later_reader_failure_rechecks_all_journals(
        tmp_path, monkeypatch, reader):
    args = subject._fixture(tmp_path)
    before = snapshot(tmp_path)
    if reader in ('opening_totals', 'closing_totals'):
        original = subject._totals
        calls = 0

        def failed(observation):
            nonlocal calls
            result = original(observation)
            calls += 1
            if calls == (1 if reader == 'opening_totals' else 2):
                target = (args['pacing_path'] if reader == 'opening_totals'
                    else args['acceptance_store_path'])
                _mutate_metadata_and_fail(target)
            return result

        monkeypatch.setattr(subject, '_totals', failed)
    elif reader in ('retained_activity', 'final_retained'):
        original = subject.BrokerActivityStore.inspect
        calls = 0

        def failed(store):
            nonlocal calls
            result = original(store)
            calls += 1
            if calls == (1 if reader == 'retained_activity' else 2):
                _mutate_metadata_and_fail(args['activity_store_path'])
            return result

        monkeypatch.setattr(subject.BrokerActivityStore, 'inspect', failed)
    elif reader == 'reserve_path':
        original = subject._reserve_path

        def failed(records, opening):
            original(records, opening)
            _mutate_metadata_and_fail(args['journal'].path)

        monkeypatch.setattr(subject, '_reserve_path', failed)
    else:
        original = subject.references.review
        calls = 0

        def failed(**kwargs):
            nonlocal calls
            result = original(**kwargs)
            calls += 1
            if calls == 2:
                _mutate_metadata_and_fail(args['post_budget'].path)
            return result

        monkeypatch.setattr(subject.references, 'review', failed)
    with pytest.raises(ValueError, match=
            'PAPER_PROVIDER_POST_KNOWN_FEE_RESERVE_FILE_SET_CHANGED'):
        subject.review(**args)
    assert snapshot(tmp_path) == before


def test_rollback_sidecar_fails_before_reserve_path(tmp_path, monkeypatch):
    args = subject._fixture(tmp_path)
    sidecar = Path(str(args['post_budget'].path) + '-journal')
    original = subject.references.review
    reserve_called = False

    def add_sidecar(**kwargs):
        result = original(**kwargs)
        sidecar.write_bytes(b'uncommitted')
        return result

    def reserve(records, opening):
        nonlocal reserve_called
        reserve_called = True

    monkeypatch.setattr(subject.references, 'review', add_sidecar)
    monkeypatch.setattr(subject, '_reserve_path', reserve)
    with pytest.raises(ValueError, match=
            'PAPER_PROVIDER_POST_KNOWN_FEE_RESERVE_SQLITE_SIDECAR_REVIEW_REQUIRED'):
        subject.review(**args)
    assert not reserve_called


def test_fixture_is_public_aggregate_only():
    result = subject.fixture_report()
    assert result['passed']
    assert result['primary_replay_matches']
    assert set(result) == subject.PUBLIC_FIXTURE_KEYS
    assert all(result[flag] is False for flag in subject.FLAGS)
    encoded = json.dumps(result)
    assert all(token not in encoded for token in (
        '01234567', 'retained_known_fee_path_sha256', '"retained_known_fee_debits":',
        'minimum_known_fee_reserved_balances', '2026-10-18'))


def test_fixture_negative_controls_require_exact_diagnostics(monkeypatch):
    original = subject.review

    def wrapped(**kwargs):
        try:
            return original(**kwargs)
        except ValueError as error:
            if str(error) == ('PAPER_PROVIDER_POST_KNOWN_FEE_RESERVE_'
                    'ACCEPTED_FILL_WITHOUT_REFERENCED_FEE'):
                raise ValueError('WRAPPED_PAPER_PROVIDER_POST_KNOWN_FEE_'
                    'RESERVE_ACCEPTED_FILL_WITHOUT_REFERENCED_FEE')
            raise

    monkeypatch.setattr(subject, 'review', wrapped)
    result = subject.fixture_report()
    assert result['partial_fill_fee_history_rejected'] is False
    assert result['passed'] is False

@pytest.mark.parametrize('field', (
    'pacing_path', 'activity_store_path', 'acceptance_store_path'))
def test_selected_leaf_symlink_cannot_be_hidden_by_parent_pinning(tmp_path, field):
    args = subject._fixture(tmp_path)
    selected = Path(args[field])
    link = tmp_path / (field + '-selected-leaf.sqlite3')
    try:
        link.symlink_to(selected)
    except (OSError, NotImplementedError):
        pytest.skip('symlink creation unavailable for this Windows profile')
    alias = tmp_path / (field + '-parent-alias')
    alias.mkdir()
    selected_alias = alias / '..' / link.name
    assert subject._frozen_path(selected_alias, 'TEST_PATH_INVALID') == link
    args[field] = selected_alias
    before = snapshot(tmp_path)
    with pytest.raises(ValueError, match='FILE_IDENTITY_UNAVAILABLE'):
        subject.review(**args)
    assert snapshot(tmp_path) == before

@pytest.mark.parametrize('field', (
    'pacing_path', 'activity_store_path', 'acceptance_store_path'))
def test_selected_leaf_replaced_with_symlink_during_semantic_read_fails_closed(
        tmp_path, monkeypatch, field):
    args = subject._fixture(tmp_path)
    selected = Path(args[field])
    backup = tmp_path / (field + '-original.sqlite3')
    staged_link = tmp_path / (field + '-replacement-link.sqlite3')
    try:
        staged_link.symlink_to(backup)
    except (OSError, NotImplementedError):
        pytest.skip('symlink creation unavailable for this Windows profile')
    original_bytes = selected.read_bytes()
    original = subject.references.review

    def replace(*args, **kwargs):
        result = original(*args, **kwargs)
        selected.replace(backup)
        staged_link.replace(selected)
        return result

    monkeypatch.setattr(subject.references, 'review', replace)
    with pytest.raises(ValueError, match='PAPER_PROVIDER_POST_KNOWN_FEE_RESERVE_FILE_IDENTITY_CHANGED'):
        subject.review(**args)
    assert selected.is_symlink()
    assert backup.read_bytes() == original_bytes

@pytest.mark.parametrize('field', (
    'pacing_path', 'activity_store_path', 'acceptance_store_path'))
def test_selected_hardlink_alias_is_rejected_before_semantic_read(tmp_path, field):
    args = subject._fixture(tmp_path)
    selected = Path(args[field])
    alias = tmp_path / (field + '-hardlink.sqlite3')
    try:
        alias.hardlink_to(selected)
    except (OSError, NotImplementedError):
        pytest.skip('hardlink creation unavailable for this test volume')
    parent = tmp_path / (field + '-hardlink-parent')
    parent.mkdir()
    supplied = parent / '..' / alias.name
    assert subject._frozen_path(supplied, 'TEST_PATH_INVALID') == alias
    args[field] = supplied
    before = snapshot(tmp_path)
    with pytest.raises(ValueError, match='FILE_IDENTITY_UNAVAILABLE'):
        subject.review(**args)
    assert snapshot(tmp_path) == before
