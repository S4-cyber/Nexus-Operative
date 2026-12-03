"""Durable caller-driven Activity SSE reconnect budget tests."""
import copy
from contextlib import contextmanager
import io
import json
import os
import sqlite3
from email.message import Message
from urllib.error import HTTPError

import pytest

from nexus import alpaca_activity_sse_reconnect_budget as subject
from nexus import alpaca_activity_sse_transport as transport
from nexus import alpaca_activity_sse_wire_review as wire
from nexus import sqlite_journal_guard as durability
from nexus.alpaca_activity_sse_cursor_store import (
    ZERO, ActivitySSECursorCommitDurabilityError, ActivitySSECursorStore)
from nexus.alpaca_activity_sse_review import _event
from nexus.alpaca_paper_contract import canonical, sha


ACCOUNT = '01234567-89ab-cdef-0123-456789abcdef'
KEY = 'fixture_key_only_123'
SECRET = 'fixture_secret_only_123'
USE_RESERVED_TOKEN = object()
STOP_CLEAR = lambda: False


class EqualText(str):
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False


def segments():
    first_trade = _event('01K00000000000000000000001',
        '11111111-1111-1111-1111-111111111111', 'TRD')
    first_fee = _event('01K00000000000000000000002',
        '22222222-2222-2222-2222-222222222222', 'FEE')
    later_trade = _event('01K00000000000000000000003',
        '33333333-3333-3333-3333-333333333333', 'TRD',
        details={**first_trade['details'],
            'order_id': 'cccccccc-cccc-cccc-cccc-cccccccccccc',
            'client_order_id': 'fixture_client_2'},
        at='2026-10-18T18:02:00.100000000Z',
        executed_at='2026-10-18T18:02:00.000000000Z')
    later_fee = _event('01K00000000000000000000004',
        '44444444-4444-4444-4444-444444444444', 'FEE',
        details={'parent_id': later_trade['ref_id'],
            'system_date': '2026-10-18'},
        at='2026-10-18T18:03:00.100000000Z',
        executed_at='2026-10-18T18:03:00.000000000Z')
    initial = [first_trade, first_fee, later_trade]
    replay = [copy.deepcopy(later_trade), later_fee]
    raw = ''.join('data: ' + canonical(row) + '\n\n'
        for row in replay).encode()
    return initial, raw


class Response:
    status = 200
    headers = {'Content-Type': 'text/event-stream; charset=utf-8'}
    def __init__(self, raw, target):
        self.body = io.BytesIO(raw)
        self.target = target
        self.closed = False
    def __enter__(self): return self
    def __exit__(self, *args): self.closed = True
    def geturl(self): return self.target
    def read(self, size): return self.body.read(size)


class Opener:
    def __init__(self, values):
        self.values = iter(values)
        self.requests = []
    def open(self, request, timeout):
        self.requests.append((request, timeout))
        value = next(self.values)
        if isinstance(value, BaseException):
            raise value
        return Response(value, request.full_url)


def stores(tmp_path):
    return (ActivitySSECursorStore(tmp_path / 'cursor.sqlite3', ACCOUNT),
        subject.ActivitySSEReconnectBudget(tmp_path / 'budget.sqlite3', ACCOUNT))


@pytest.mark.parametrize('reason', (
    'UNKNOWN', None, EqualText('CONNECTION_DROPPED')))
def test_begin_invalid_reason_is_callback_and_storage_silent(tmp_path, reason):
    _, budget = stores(tmp_path)

    def callback():
        pytest.fail('emergency callback invoked')

    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RECONNECT_REASON_INVALID'):
        budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
            expected_head=ZERO, reconnect_reason=reason,
            confirm_reconnect_attempt=True, emergency_stop_check=callback)
    assert not budget.path.exists()


@pytest.mark.parametrize('reason', (
    'UNKNOWN', None, EqualText('CONNECTION_DROPPED')))
def test_coordinator_invalid_reason_is_network_callback_and_storage_silent(
        tmp_path, reason):
    initial, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])

    def callback():
        pytest.fail('admission callback invoked')

    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RECONNECT_REASON_INVALID'):
        subject.collect_and_checkpoint_due(KEY, SECRET,
            expected_account_id=ACCOUNT, initial_events=initial,
            reconnect_reason=reason, cursor_store=cursor,
            expected_cursor_head=ZERO, reconnect_budget=budget,
            expected_budget_head=ZERO, evaluated_at=1000,
            confirm_reconnect_attempt=True, confirm_read_only_paper=True,
            confirm_cursor_checkpoint=True, opener=opener,
            wall_clock=lambda: 1000, elapsed_clock=lambda: 50,
            outcome_clock=lambda: 1000, permission_check=callback,
            emergency_stop_check=callback, credential_check=callback)
    assert not opener.requests
    assert not cursor.path.exists() and not budget.path.exists()


def test_begin_lock_contention_fails_closed_then_recovers(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    # Establish a complete schema before holding a separate writer open.
    assert budget.inspect()['head_sha256'] == ZERO
    initialized = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, expected_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED',
        confirm_reconnect_attempt=True, emergency_stop_check=STOP_CLEAR)
    budget.finish(initialized['token'], evaluated_at=1000,
        outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
        emergency_stop_check=STOP_CLEAR)
    state = budget.inspect()
    monkeypatch.setattr(subject, 'DB_BUSY_TIMEOUT_MS', 50)
    blocker = sqlite3.connect(budget.path)
    blocker.execute('BEGIN IMMEDIATE')
    try:
        with pytest.raises(subject.ActivitySSEReconnectBudgetError,
                match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_DATABASE_BUSY'):
            budget.begin(evaluated_at=state['next_allowed_at'],
                expected_cursor_head=ZERO,
                expected_head=state['head_sha256'],
                reconnect_reason='CONNECTION_DROPPED',
                confirm_reconnect_attempt=True,
                emergency_stop_check=STOP_CLEAR)
    finally:
        blocker.rollback()
        blocker.close()
    recovered = budget.begin(evaluated_at=state['next_allowed_at'],
        expected_cursor_head=ZERO, expected_head=state['head_sha256'],
        reconnect_reason='CONNECTION_DROPPED',
        confirm_reconnect_attempt=True, emergency_stop_check=STOP_CLEAR)
    assert recovered['attempt'] == 2


def test_begin_commit_contention_fails_closed_then_recovers(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    initialized = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, expected_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED',
        confirm_reconnect_attempt=True, emergency_stop_check=STOP_CLEAR)
    budget.finish(initialized['token'], evaluated_at=1000,
        outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
        emergency_stop_check=STOP_CLEAR)
    state = budget.inspect()
    monkeypatch.setattr(subject, 'DB_BUSY_TIMEOUT_MS', 50)
    blocker = sqlite3.connect(budget.path)
    blocker.execute('BEGIN')
    blocker.execute('SELECT seq FROM events LIMIT 1').fetchone()
    try:
        with pytest.raises(subject.ActivitySSEReconnectBudgetError,
                match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_DATABASE_BUSY'):
            budget.begin(evaluated_at=state['next_allowed_at'],
                expected_cursor_head=ZERO,
                expected_head=state['head_sha256'],
                reconnect_reason='CONNECTION_DROPPED',
                confirm_reconnect_attempt=True,
                emergency_stop_check=STOP_CLEAR)
    finally:
        blocker.rollback()
        blocker.close()
    assert budget.inspect()['head_sha256'] == state['head_sha256']
    recovered = budget.begin(evaluated_at=state['next_allowed_at'],
        expected_cursor_head=ZERO, expected_head=state['head_sha256'],
        reconnect_reason='CONNECTION_DROPPED',
        confirm_reconnect_attempt=True, emergency_stop_check=STOP_CLEAR)
    assert recovered['attempt'] == 2


def test_begin_postcommit_same_inode_rewrite_withholds_request_authority(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    original_inspect = budget.inspect
    calls = 0

    def rewrite_before_postcommit_replay():
        nonlocal calls
        calls += 1
        if calls == 2:
            with budget.path.open('r+b', buffering=0) as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
        return original_inspect()

    monkeypatch.setattr(budget, 'inspect', rewrite_before_postcommit_replay)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError, match=
            'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
            expected_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
            confirm_reconnect_attempt=True,
            emergency_stop_check=STOP_CLEAR)
    retained = subject.ActivitySSEReconnectBudget(
        budget.path, ACCOUNT).inspect()
    assert retained['pending_token'] == retained['head_sha256']
    assert retained['attempts'] == 1 and retained['last_outcome'] is None
    assert retained['next_allowed_at'] == 0 and not retained['review_required']


def test_finish_postcommit_same_inode_rewrite_withholds_result_acknowledgement(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reservation = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, expected_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED',
        confirm_reconnect_attempt=True, emergency_stop_check=STOP_CLEAR)
    original_inspect = budget.inspect
    calls = 0

    def rewrite_before_postcommit_replay():
        nonlocal calls
        calls += 1
        if calls == 2:
            with budget.path.open('r+b', buffering=0) as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
        return original_inspect()

    monkeypatch.setattr(budget, 'inspect', rewrite_before_postcommit_replay)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError, match=
            'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        budget.finish(reservation['token'], evaluated_at=1000,
            outcome='CHECKPOINT_UNCERTAIN',
            detail_code='CHECKPOINT_STATE_UNCERTAIN')
    cold = subject.ActivitySSEReconnectBudget(budget.path, ACCOUNT)
    retained = cold.inspect()
    assert retained['pending_token'] is None
    assert retained['last_outcome'] == 'CHECKPOINT_UNCERTAIN'
    assert retained['review_required'] and retained['next_allowed_at'] == 0
    replay = cold.finish(reservation['token'], evaluated_at=1000,
        outcome='CHECKPOINT_UNCERTAIN',
        detail_code='CHECKPOINT_STATE_UNCERTAIN')
    assert replay['duplicate_result']
    assert replay['head_sha256'] == retained['head_sha256']


def test_finish_exact_replay_same_inode_rewrite_withholds_acknowledgement(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reservation = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, expected_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED',
        confirm_reconnect_attempt=True, emergency_stop_check=STOP_CLEAR)
    options = dict(evaluated_at=1000, outcome='CHECKPOINT_UNCERTAIN',
        detail_code='CHECKPOINT_STATE_UNCERTAIN')
    committed = budget.finish(reservation['token'], **options)
    original_inspect = budget.inspect
    calls = 0

    def rewrite_before_cold_replay():
        nonlocal calls
        calls += 1
        if calls == 2:
            with budget.path.open('r+b', buffering=0) as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
        return original_inspect()

    monkeypatch.setattr(budget, 'inspect', rewrite_before_cold_replay)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError, match=
            'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        budget.finish(reservation['token'], **options)
    cold = subject.ActivitySSEReconnectBudget(budget.path, ACCOUNT)
    retained = cold.inspect()
    assert retained['head_sha256'] == committed['head_sha256']
    assert retained['last_attempt_head_sha256'] == reservation['token']
    assert retained['last_outcome'] == 'CHECKPOINT_UNCERTAIN'
    replay = cold.finish(reservation['token'], **options)
    assert replay['duplicate_result']
    assert replay['head_sha256'] == committed['head_sha256']


def test_public_read_lock_contention_fails_closed_then_recovers(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, expected_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED',
        confirm_reconnect_attempt=True, emergency_stop_check=STOP_CLEAR)
    budget.finish(reserved['token'], evaluated_at=1000,
        outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
        emergency_stop_check=STOP_CLEAR)
    expected = budget.inspect()
    original = budget.path.read_bytes()
    monkeypatch.setattr(subject, 'DB_BUSY_TIMEOUT_MS', 50)
    blocker = sqlite3.connect(budget.path)
    blocker.execute('BEGIN EXCLUSIVE')
    try:
        with pytest.raises(subject.ActivitySSEReconnectBudgetError,
                match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_DATABASE_BUSY'):
            budget.inspect()
    finally:
        blocker.rollback()
        blocker.close()
    assert budget.path.read_bytes() == original
    assert budget.inspect() == expected


def call(tmp_path, opener, at=1000, **changes):
    initial, _ = segments()
    cursor, budget = changes.pop('stores', stores(tmp_path))
    if 'expected_budget_head' in changes:
        expected_budget_head = changes.pop('expected_budget_head')
    else:
        expected_budget_head = budget.inspect()['head_sha256']
    options = dict(expected_account_id=ACCOUNT, initial_events=initial,
        reconnect_reason='CONNECTION_DROPPED', cursor_store=cursor,
        expected_cursor_head=ZERO, reconnect_budget=budget,
        expected_budget_head=expected_budget_head,
        evaluated_at=at, confirm_reconnect_attempt=True,
        confirm_read_only_paper=True, confirm_cursor_checkpoint=True,
        opener=opener, wall_clock=lambda: at,
        elapsed_clock=lambda: 50, outcome_clock=lambda: at,
        permission_check=lambda: True,
        emergency_stop_check=lambda: False,
        credential_check=lambda: True)
    options.update(changes)
    result = subject.collect_and_checkpoint_due(KEY, SECRET, **options)
    return result, cursor, budget


def test_success_reserves_before_one_get_and_closes_episode(tmp_path):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = opener.open
    def guarded(request, timeout):
        state = subject.ActivitySSEReconnectBudget(
            budget.path, ACCOUNT).inspect()
        assert state['attempts'] == 1 and state['pending_token']
        return original(request, timeout)
    opener.open = guarded
    result, cursor, budget = call(tmp_path, opener,
        stores=(cursor, budget))
    state = subject.ActivitySSEReconnectBudget(
        budget.path, ACCOUNT).inspect()
    assert len(opener.requests) == 1
    assert result['reconnect_attempt_number'] == 1
    assert result['bounded_backoff_enforced']
    assert result['emergency_stop_admission_fenced']
    assert result['emergency_stop_sampled_before_reservation']
    assert not result['automatic_retry']
    assert state['completed'] and state['last_outcome'] == 'CHECKPOINT_COMMITTED'
    assert state['checkpoint_head_sha256'] == cursor.inspect()['head_sha256']
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='EPISODE_CLOSED'):
        budget.begin(evaluated_at=1001, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED',
            expected_head=state['head_sha256'],
            emergency_stop_check=STOP_CLEAR,
            confirm_reconnect_attempt=True)


@pytest.mark.parametrize('store_name', ('cursor', 'budget'))
def test_success_final_same_inode_rewrite_withholds_acknowledgement(
        tmp_path, monkeypatch, store_name):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    if store_name == 'cursor':
        original = subject._validated_checkpoint_binding
        inspections = 0

        def rewrite_before_final_replay(*args, **kwargs):
            nonlocal inspections
            inspections += 1
            if inspections == 3:
                with cursor.path.open('r+b', buffering=0) as stream:
                    stream.seek(60)
                    stream.write((1).to_bytes(4, 'big'))
            return original(*args, **kwargs)

        monkeypatch.setattr(subject, '_validated_checkpoint_binding',
            rewrite_before_final_replay)
    else:
        original = subject._inspect_after_result_error
        inspections = 0

        def rewrite_before_final_replay(*args, **kwargs):
            nonlocal inspections
            inspections += 1
            if inspections == 2:
                with budget.path.open('r+b', buffering=0) as stream:
                    stream.seek(60)
                    stream.write((1).to_bytes(4, 'big'))
            return original(*args, **kwargs)

        monkeypatch.setattr(subject, '_inspect_after_result_error',
            rewrite_before_final_replay)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1
    state = budget.inspect()
    checkpoint_binding = cursor.latest_checkpoint_binding()
    assert state['completed'] and state['pending_token'] is None
    assert state['last_outcome'] == 'CHECKPOINT_COMMITTED'
    monkeypatch.undo()
    recovered = subject.reconcile_pending_checkpoint(cursor_store=cursor,
        reconnect_budget=budget,
        expected_budget_head=state['last_attempt_head_sha256'],
        expected_checkpoint_head=checkpoint_binding['head_sha256'],
        evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert recovered['duplicate_recovery']
    assert not recovered['provider_request_performed']
    assert len(opener.requests) == 1


def test_initial_cursor_inspection_failure_is_sanitized_before_reservation(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    monkeypatch.setattr(cursor, 'inspect',
        lambda: (_ for _ in ()).throw(
            RuntimeError('private cursor storage detail')))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget))
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_CURSOR_STATE_UNCERTAIN'
    assert 'private' not in str(raised.value)
    assert not opener.requests
    assert not cursor.path.exists() and not budget.path.exists()


def test_legacy_cursor_checkpoint_cannot_authorize_new_reconnect_attempt(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    original = cursor.inspect

    def legacy_view():
        return {**original(), 'initialized': True,
            'complete_review_counts_bound': False}

    monkeypatch.setattr(cursor, 'inspect', legacy_view)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CURSOR_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert not opener.requests
    assert not cursor.path.exists() and not budget.path.exists()


@pytest.mark.parametrize('malformed', (None, {}, [],
    {'head_sha256': None}))
def test_malformed_initial_cursor_view_fails_closed_before_reservation(
        tmp_path, monkeypatch, malformed):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    monkeypatch.setattr(cursor, 'inspect', lambda: malformed)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CURSOR_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert not opener.requests
    assert not cursor.path.exists() and not budget.path.exists()


@pytest.mark.parametrize('kind', ('extra_field', 'mapping_subclass',
    'foreign_key', 'wrong_account', 'promoted_authority',
    'uninitialized_count', 'uninitialized_cursor',
    'uninitialized_proof', 'initialized_without_cursor',
    'cursor_digest_mismatch'))
def test_initial_cursor_view_requires_exact_total_shape_and_invariants(
        tmp_path, monkeypatch, kind):
    class CursorMapping(dict):
        pass

    class CursorKey(str):
        pass

    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    original = cursor.inspect

    def altered():
        value = original()
        if kind == 'extra_field':
            return {**value, 'private_extension': False}
        if kind == 'mapping_subclass':
            return CursorMapping(value)
        if kind == 'foreign_key':
            value[CursorKey('mode')] = value.pop('mode')
            return value
        if kind == 'wrong_account':
            return {**value, 'account_sha256': 'f' * 64}
        if kind == 'promoted_authority':
            return {**value, 'ready_for_routing': True}
        if kind == 'uninitialized_count':
            return {**value, 'retained_checkpoints': 1}
        if kind == 'uninitialized_cursor':
            return {**value,
                'current_event_id': '01K00000000000000000000001',
                'current_cursor_sha256': sha(
                    '01K00000000000000000000001')}
        if kind == 'uninitialized_proof':
            return {**value, 'complete_review_counts_bound': True}
        if kind == 'initialized_without_cursor':
            return {**value, 'initialized': True,
                'retained_checkpoints': 1,
                'local_cursor_checkpoint_committed': True,
                'process_restart_recoverable': True,
                'complete_review_counts_bound': True}
        return {**value, 'initialized': True,
            'retained_checkpoints': 1,
            'local_cursor_checkpoint_committed': True,
            'process_restart_recoverable': True,
            'complete_review_counts_bound': True,
            'current_event_id': '01K00000000000000000000001',
            'current_cursor_sha256': 'f' * 64}

    monkeypatch.setattr(cursor, 'inspect', altered)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CURSOR_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert not opener.requests
    assert not cursor.path.exists() and not budget.path.exists()


def test_initial_budget_inspection_failure_is_sanitized_before_reservation(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    monkeypatch.setattr(budget, 'inspect',
        lambda: (_ for _ in ()).throw(
            RuntimeError('private budget storage detail')))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            expected_budget_head=ZERO)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_ADMISSION_STATE_UNCERTAIN'
    assert 'private' not in str(raised.value)
    assert not opener.requests
    assert not cursor.path.exists() and not budget.path.exists()


@pytest.mark.parametrize('malformed', (None, {}, [],
    {'head_sha256': ZERO}))
def test_malformed_initial_budget_view_fails_closed_before_reservation(
        tmp_path, monkeypatch, malformed):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    monkeypatch.setattr(budget, 'inspect', lambda: malformed)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ADMISSION_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget),
            expected_budget_head=ZERO)
    assert not opener.requests
    assert not cursor.path.exists() and not budget.path.exists()


@pytest.mark.parametrize('field', subject.FLAGS)
def test_initial_budget_view_cannot_promote_authority_before_reservation(
        tmp_path, monkeypatch, field):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    original = budget.inspect
    monkeypatch.setattr(budget, 'inspect',
        lambda: {**original(), field: True})
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ADMISSION_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget),
            expected_budget_head=ZERO)
    assert not opener.requests
    assert not cursor.path.exists() and not budget.path.exists()


@pytest.mark.parametrize('kind', ('extra_field', 'mapping_subclass',
    'mutable_backoff'))
def test_initial_budget_view_requires_exact_total_shape(tmp_path,
        monkeypatch, kind):
    class BudgetMapping(dict):
        pass

    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    original = budget.inspect

    def altered():
        value = original()
        if kind == 'extra_field':
            return {**value, 'private_extension': False}
        if kind == 'mapping_subclass':
            return BudgetMapping(value)
        return {**value, 'backoff_seconds': list(value['backoff_seconds'])}

    monkeypatch.setattr(budget, 'inspect', altered)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ADMISSION_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget),
            expected_budget_head=ZERO)
    assert not opener.requests
    assert not cursor.path.exists() and not budget.path.exists()


def test_reservation_failure_before_commit_is_sanitized(tmp_path,
        monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    monkeypatch.setattr(budget, 'begin',
        lambda **kwargs: (_ for _ in ()).throw(
            RuntimeError('private reservation storage detail')))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            expected_budget_head=ZERO)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RESERVATION_STATE_UNCERTAIN'
    assert 'private' not in str(raised.value)
    assert not opener.requests
    assert not cursor.path.exists() and not budget.path.exists()


def test_reservation_lost_ack_preserves_pending_without_provider_io(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    original_begin = budget.begin
    original_inspect = budget.inspect

    def lost_ack(**kwargs):
        original_begin(**kwargs)
        raise RuntimeError('private reservation acknowledgement detail')

    monkeypatch.setattr(budget, 'begin', lost_ack)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            expected_budget_head=ZERO)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RESERVATION_STATE_UNCERTAIN'
    assert 'private' not in str(raised.value)
    assert not opener.requests and not cursor.path.exists()
    state = original_inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['attempts'] == 1 and state['last_outcome'] is None
    assert state['next_allowed_at'] == 0 and not state['review_required']


@pytest.mark.parametrize('malformed', (None, {}, [],
    {'token': ZERO}, {'duplicate_reservation': False}))
def test_malformed_reservation_ack_fails_closed_before_provider_io(
        tmp_path, monkeypatch, malformed):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    monkeypatch.setattr(budget, 'begin', lambda **kwargs: malformed)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            expected_budget_head=ZERO)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RESERVATION_STATE_UNCERTAIN'
    assert not opener.requests
    assert not cursor.path.exists() and not budget.path.exists()


def test_committed_reservation_corrupt_ack_preserves_pending_without_io(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    original_begin = budget.begin
    original_inspect = budget.inspect

    def corrupt_ack(**kwargs):
        reservation = original_begin(**kwargs)
        return {**reservation, 'provider_request_authorized': 'private'}

    monkeypatch.setattr(budget, 'begin', corrupt_ack)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            expected_budget_head=ZERO)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RESERVATION_STATE_UNCERTAIN'
    assert 'private' not in str(raised.value)
    assert not opener.requests and not cursor.path.exists()
    state = original_inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['attempts'] == 1 and state['last_outcome'] is None
    assert state['next_allowed_at'] == 0 and not state['review_required']


def test_well_formed_uncommitted_reservation_ack_has_no_request_authority(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    token = 'a' * 64
    monkeypatch.setattr(budget, 'begin', lambda **kwargs: dict(
        token=token, head_sha256=token, attempt=1,
        expected_cursor_head_sha256=ZERO,
        duplicate_reservation=False, provider_request_authorized=True))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            expected_budget_head=ZERO)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RESERVATION_STATE_UNCERTAIN'
    assert not opener.requests
    assert not cursor.path.exists() and not budget.path.exists()


@pytest.mark.parametrize('changed', (
    {'token': 'a' * 64, 'head_sha256': 'a' * 64},
    {'attempt': 2}))
def test_structurally_valid_corrupt_ack_must_match_durable_reservation(
        tmp_path, monkeypatch, changed):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    original_begin = budget.begin

    def corrupt_ack(**kwargs):
        return {**original_begin(**kwargs), **changed}

    monkeypatch.setattr(budget, 'begin', corrupt_ack)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            expected_budget_head=ZERO)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RESERVATION_STATE_UNCERTAIN'
    assert not opener.requests and not cursor.path.exists()
    state = subject.ActivitySSEReconnectBudget(
        budget.path, ACCOUNT).inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['attempts'] == 1 and state['last_outcome'] is None
    assert state['next_allowed_at'] == 0 and not state['review_required']


def test_post_reservation_inspection_failure_blocks_provider_io(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    original_begin = budget.begin

    def unreadable_after_commit(**kwargs):
        reservation = original_begin(**kwargs)
        monkeypatch.setattr(budget, 'inspect', lambda: (_ for _ in ()).throw(
            RuntimeError('private post-reservation inspection detail')))
        return reservation

    monkeypatch.setattr(budget, 'begin', unreadable_after_commit)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            expected_budget_head=ZERO)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RESERVATION_STATE_UNCERTAIN'
    assert 'private' not in str(raised.value)
    assert not opener.requests and not cursor.path.exists()
    state = subject.ActivitySSEReconnectBudget(
        budget.path, ACCOUNT).inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['attempts'] == 1 and state['last_outcome'] is None
    assert state['next_allowed_at'] == 0 and not state['review_required']


def test_concurrent_reservation_result_at_preopen_fence_blocks_provider_io(
        tmp_path):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    samples = []

    def permission():
        samples.append(True)
        # The first permission fence is checkpoint admission.  Change the
        # durable reservation at the transport's final pre-open fence.
        if len(samples) == 2:
            state = budget.inspect()
            budget.finish(state['pending_token'], evaluated_at=1000,
                outcome='REVIEW_REQUIRED',
                detail_code='CONCURRENT_OWNER_REVIEW')
        return True

    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            permission_check=permission)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RESERVATION_STATE_UNCERTAIN'
    assert samples == [True, True]
    assert not opener.requests and not cursor.path.exists()
    state = subject.ActivitySSEReconnectBudget(
        budget.path, ACCOUNT).inspect()
    assert state['pending_token'] is None and state['review_required']
    assert state['last_detail_code'] == 'CONCURRENT_OWNER_REVIEW'


def test_credential_callback_result_at_preopen_fence_blocks_provider_io(
        tmp_path):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    samples = []

    def credential():
        samples.append(True)
        # The second credential sample is the transport's final pre-open
        # fence. Retire the grant there to prove its post-callback check.
        if len(samples) == 2:
            state = budget.inspect()
            budget.finish(state['pending_token'], evaluated_at=1000,
                outcome='REVIEW_REQUIRED',
                detail_code='CONCURRENT_CREDENTIAL_REVIEW')
        return True

    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            credential_check=credential)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RESERVATION_STATE_UNCERTAIN'
    assert samples == [True, True]
    assert not opener.requests and not cursor.path.exists()
    state = subject.ActivitySSEReconnectBudget(
        budget.path, ACCOUNT).inspect()
    assert state['pending_token'] is None and state['review_required']
    assert state['last_detail_code'] == 'CONCURRENT_CREDENTIAL_REVIEW'


def test_control_callback_cursor_advance_at_preopen_blocks_provider_io(
        tmp_path):
    initial, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])

    # Establish the exact cursor expected by the reconnect reservation, then
    # prepare a second legitimate checkpoint that a concurrent callback can
    # commit without touching the budget journal.
    first_replay = [copy.deepcopy(initial[1]), copy.deepcopy(initial[2])]
    first_review = subject.checkpoint.reconnect.review(initial[:2],
        first_replay, expected_account_id=ACCOUNT,
        persisted_event_id=initial[1]['event_id'],
        reconnect_since_id=initial[1]['event_id'],
        reconnect_reason='CONNECTION_DROPPED')
    first = cursor.checkpoint(first_review,
        previous_cursor=initial[1]['event_id'],
        next_cursor=initial[2]['event_id'], expected_head=ZERO)
    later_replay = [json.loads(line[6:]) for line in raw.decode().splitlines()
        if line.startswith('data: ')]
    later_review = subject.checkpoint.reconnect.review(initial,
        later_replay, expected_account_id=ACCOUNT,
        persisted_event_id=initial[-1]['event_id'],
        reconnect_since_id=initial[-1]['event_id'],
        reconnect_reason='CONNECTION_DROPPED')
    samples = []

    def permission():
        samples.append(True)
        if len(samples) == 2:
            cursor.checkpoint(later_review,
                previous_cursor=initial[-1]['event_id'],
                next_cursor=later_replay[-1]['event_id'],
                expected_head=first['head_sha256'])
        return True

    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            expected_cursor_head=first['head_sha256'],
            permission_check=permission)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_CURSOR_HEAD_CHANGED'
    assert samples == [True, True, True]
    assert not opener.requests
    assert cursor.inspect()['head_sha256'] != first['head_sha256']
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['attempts'] == 1 and state['last_outcome'] is None


def test_preopen_cross_store_sampling_catches_cursor_advance(
        tmp_path, monkeypatch):
    initial, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])

    first_replay = [copy.deepcopy(initial[1]), copy.deepcopy(initial[2])]
    first_review = subject.checkpoint.reconnect.review(initial[:2],
        first_replay, expected_account_id=ACCOUNT,
        persisted_event_id=initial[1]['event_id'],
        reconnect_since_id=initial[1]['event_id'],
        reconnect_reason='CONNECTION_DROPPED')
    first = cursor.checkpoint(first_review,
        previous_cursor=initial[1]['event_id'],
        next_cursor=initial[2]['event_id'], expected_head=ZERO)
    later_replay = [json.loads(line[6:]) for line in raw.decode().splitlines()
        if line.startswith('data: ')]
    later_review = subject.checkpoint.reconnect.review(initial,
        later_replay, expected_account_id=ACCOUNT,
        persisted_event_id=initial[-1]['event_id'],
        reconnect_since_id=initial[-1]['event_id'],
        reconnect_reason='CONNECTION_DROPPED')
    original_inspect = budget.inspect
    state = {'armed': False, 'advanced': False}

    def arm_after_final_control_samples():
        state['armed'] = True
        return 50

    def advance_cursor_during_reservation_replay():
        retained = original_inspect()
        if state['armed'] and not state['advanced']:
            state['advanced'] = True
            # Bypass the cooperating ownership wrapper to retain coverage for
            # the crossed-sample defense against an unowned/internal writer.
            cursor._checkpoint_owned(later_review,
                previous_cursor=initial[-1]['event_id'],
                next_cursor=later_replay[-1]['event_id'],
                expected_head=first['head_sha256'])
        return retained

    monkeypatch.setattr(budget, 'inspect',
        advance_cursor_during_reservation_replay)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            expected_cursor_head=first['head_sha256'],
            elapsed_clock=arm_after_final_control_samples)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_CURSOR_HEAD_CHANGED'
    assert state['advanced'] and not opener.requests
    assert cursor.inspect()['head_sha256'] != first['head_sha256']
    retained = original_inspect()
    assert retained['pending_token'] == retained['head_sha256']
    assert retained['attempts'] == 1 and retained['last_outcome'] is None


def test_provider_open_holds_cursor_owner_against_competing_checkpoint(
        tmp_path):
    initial, raw = segments()
    cursor, budget = stores(tmp_path)

    first_replay = [copy.deepcopy(initial[1]), copy.deepcopy(initial[2])]
    first_review = subject.checkpoint.reconnect.review(initial[:2],
        first_replay, expected_account_id=ACCOUNT,
        persisted_event_id=initial[1]['event_id'],
        reconnect_since_id=initial[1]['event_id'],
        reconnect_reason='CONNECTION_DROPPED')
    first = cursor.checkpoint(first_review,
        previous_cursor=initial[1]['event_id'],
        next_cursor=initial[2]['event_id'], expected_head=ZERO)
    later_replay = [json.loads(line[6:]) for line in raw.decode().splitlines()
        if line.startswith('data: ')]
    later_review = subject.checkpoint.reconnect.review(initial,
        later_replay, expected_account_id=ACCOUNT,
        persisted_event_id=initial[-1]['event_id'],
        reconnect_since_id=initial[-1]['event_id'],
        reconnect_reason='CONNECTION_DROPPED')

    class CompetingCheckpointOpener(Opener):
        def __init__(self):
            super().__init__([raw])
            self.competing_error = None
        def open(self, request, timeout):
            try:
                cursor.checkpoint(later_review,
                    previous_cursor=initial[-1]['event_id'],
                    next_cursor=later_replay[-1]['event_id'],
                    expected_head=first['head_sha256'])
            except ValueError as error:
                self.competing_error = str(error)
            return super().open(request, timeout)

    opener = CompetingCheckpointOpener()
    result, _, _ = call(tmp_path, opener, stores=(cursor, budget),
        expected_cursor_head=first['head_sha256'])
    assert opener.competing_error == \
        'ALPACA_ACTIVITY_SSE_CURSOR_STORE_OWNER_BUSY_OR_UNAVAILABLE'
    assert len(opener.requests) == 1
    assert result['reconnect_attempt_number'] == 1
    assert budget.inspect()['last_outcome'] == 'CHECKPOINT_COMMITTED'
    assert cursor.inspect()['head_sha256'] != first['head_sha256']


def test_preheld_cursor_owner_blocks_request_and_requires_review(tmp_path):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])

    with cursor.ownership() as owner:
        owner.validate()
        with pytest.raises(subject.ActivitySSETransportError,
                match='ALPACA_ACTIVITY_SSE_TRANSPORT_PRE_OPEN_GUARD_FAILED'):
            call(tmp_path, opener, stores=(cursor, budget))

    assert opener.requests == []
    retained = budget.inspect()
    assert retained['attempts'] == 1
    assert retained['last_outcome'] == 'REVIEW_REQUIRED'
    assert retained['last_detail_code'] == 'NONRETRYABLE_FAILURE'


@pytest.mark.parametrize(('failure','code'), [
    ('permission', 'PERMISSION_REVOKED'),
    ('stop', 'EMERGENCY_STOP_ACTIVE'),
    ('credential', 'CREDENTIALS_CHANGED'),
])
def test_guard_acquisition_safety_veto_is_network_silent_and_retained(
        tmp_path, failure, code):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    state = {'permission': True, 'stop': False, 'credential': True}
    original_ownership = cursor.ownership

    @contextmanager
    def acquire_owner_then_revoke():
        with original_ownership() as owner:
            state[failure] = failure == 'stop'
            yield owner

    cursor.ownership = acquire_owner_then_revoke
    with pytest.raises(transport.ActivitySSETransportError, match=code):
        call(tmp_path, opener, stores=(cursor, budget),
            permission_check=lambda: state['permission'],
            emergency_stop_check=lambda: state['stop'],
            credential_check=lambda: state['credential'])

    assert not opener.requests
    assert cursor.inspect()['head_sha256'] == ZERO
    retained = subject.ActivitySSEReconnectBudget(
        budget.path, ACCOUNT).inspect()
    assert retained['attempts'] == 1
    assert retained['pending_token'] is None
    assert retained['last_outcome'] == 'REVIEW_REQUIRED'
    assert retained['last_detail_code'] == 'NONRETRYABLE_FAILURE'
    assert retained['last_applied_backoff_seconds'] == 0
    assert not retained['automatic_retry'] and not retained['automatic_sleep']


def test_owner_release_failure_closes_open_response_and_requires_review(
        tmp_path):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    lock_path = cursor.path.resolve().with_name(
        cursor.path.name + '.owner.lock')

    class OwnerReleaseFailureOpener:
        def __init__(self):
            self.requests = []
            self.response = None
        def open(self, request, timeout):
            self.requests.append((request, timeout))
            self.response = Response(raw, request.full_url)
            return self.response

    opener = OwnerReleaseFailureOpener()
    original_ownership = cursor.ownership

    class OwnerReleaseFailure:
        """Inject the portable equivalent of a late identity failure."""

        def __init__(self):
            self.owner = original_ownership()

        def __enter__(self):
            entered = self.owner.__enter__()
            original_validate = entered.validate

            def validate():
                if opener.response is not None:
                    raise ValueError(
                        'ALPACA_ACTIVITY_SSE_CURSOR_STORE_OWNER_FILE_CHANGED')
                return original_validate()

            entered.validate = validate
            return entered

        def __exit__(self, *args):
            return self.owner.__exit__(*args)

    cursor.ownership = OwnerReleaseFailure
    with pytest.raises(subject.ActivitySSETransportError,
            match='ALPACA_ACTIVITY_SSE_TRANSPORT_PRE_OPEN_GUARD_FAILED'):
        call(tmp_path, opener, stores=(cursor, budget))

    assert len(opener.requests) == 1
    assert opener.response is not None and opener.response.closed
    assert cursor.inspect()['head_sha256'] == ZERO
    retained = budget.inspect()
    assert retained['attempts'] == 1
    assert retained['last_outcome'] == 'REVIEW_REQUIRED'
    assert retained['last_detail_code'] == 'NONRETRYABLE_FAILURE'
    assert lock_path.is_file()


def test_redirect_close_failure_preserves_denial_and_requires_review(tmp_path):
    cursor, budget = stores(tmp_path)

    class RedirectResponse:
        closed = False
        def close(self):
            self.closed = True
            raise RuntimeError('private redirect cleanup detail')

    class RedirectOpener:
        def __init__(self):
            self.requests = []
            self.response = RedirectResponse()
        def open(self, request, timeout):
            self.requests.append((request, timeout))
            transport._NoRedirect().redirect_request(request, self.response,
                302, SECRET, {}, 'https://example.invalid/private')

    opener = RedirectOpener()
    with pytest.raises(subject.ActivitySSETransportError) as raised:
        call(tmp_path, opener, stores=(cursor, budget))
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_TRANSPORT_REDIRECT_DENIED'
    assert 'private' not in str(raised.value)
    assert len(opener.requests) == 1 and opener.response.closed
    assert cursor.inspect()['head_sha256'] == ZERO
    retained = budget.inspect()
    assert retained['attempts'] == 1
    assert retained['last_outcome'] == 'REVIEW_REQUIRED'
    assert retained['last_detail_code'] == 'NONRETRYABLE_FAILURE'
    assert retained['last_applied_backoff_seconds'] == 0
    assert not retained['automatic_retry'] and not retained['automatic_sleep']


@pytest.mark.parametrize('cleanup', ('suppress', 'fail'))
def test_response_scope_cleanup_preserves_nonretryable_failure_and_budget(
        tmp_path, cleanup):
    cursor, budget = stores(tmp_path)

    class HostileExitResponse(Response):
        status = 204
        def __exit__(self, *args):
            self.closed = True
            if cleanup == 'suppress':
                return True
            raise RuntimeError('private response cleanup detail')

    class HostileExitOpener:
        def __init__(self):
            self.requests = []
            self.response = None
        def open(self, request, timeout):
            self.requests.append((request, timeout))
            self.response = HostileExitResponse(b'', request.full_url)
            return self.response

    opener = HostileExitOpener()
    with pytest.raises(subject.ActivitySSETransportError) as raised:
        call(tmp_path, opener, stores=(cursor, budget))
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_TRANSPORT_HTTP_STATUS_REVIEW'
    assert 'private' not in str(raised.value)
    assert len(opener.requests) == 1 and opener.response.closed
    assert opener.response.body.tell() == 0
    assert cursor.inspect()['head_sha256'] == ZERO
    retained = budget.inspect()
    assert retained['attempts'] == 1
    assert retained['last_outcome'] == 'REVIEW_REQUIRED'
    assert retained['last_detail_code'] == 'NONRETRYABLE_FAILURE'
    assert retained['last_applied_backoff_seconds'] == 0
    assert not retained['automatic_retry'] and not retained['automatic_sleep']


def test_stop_callback_result_at_preopen_fence_blocks_provider_io(tmp_path):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    samples = []

    def stop_clear():
        samples.append(False)
        # Coordinator admission and BEGIN sample this check three times;
        # checkpoint admission is fourth and final transport pre-open is fifth.
        if len(samples) == 5:
            state = budget.inspect()
            budget.finish(state['pending_token'], evaluated_at=1000,
                outcome='REVIEW_REQUIRED',
                detail_code='CONCURRENT_STOP_REVIEW')
        return False

    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            emergency_stop_check=stop_clear)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RESERVATION_STATE_UNCERTAIN'
    assert samples == [False] * 5
    assert not opener.requests and not cursor.path.exists()
    state = subject.ActivitySSEReconnectBudget(
        budget.path, ACCOUNT).inspect()
    assert state['pending_token'] is None and state['review_required']
    assert state['last_detail_code'] == 'CONCURRENT_STOP_REVIEW'


def test_unreadable_reservation_at_preopen_fence_blocks_provider_io(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    original_inspect = budget.inspect
    samples = []

    def permission():
        samples.append(True)
        if len(samples) == 2:
            monkeypatch.setattr(budget, 'inspect',
                lambda: (_ for _ in ()).throw(
                    RuntimeError('private preopen storage detail')))
        return True

    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            permission_check=permission)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RESERVATION_STATE_UNCERTAIN'
    assert 'private' not in str(raised.value)
    assert samples == [True, True]
    assert not opener.requests and not cursor.path.exists()
    state = original_inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['attempts'] == 1 and state['last_outcome'] is None
    assert state['next_allowed_at'] == 0 and not state['review_required']


def test_emergency_stop_callback_cannot_retarget_cursor_store(tmp_path):
    cursor, budget = stores(tmp_path)
    original_cursor_path = cursor.path
    retargeted = tmp_path / 'retargeted-cursor.sqlite3'
    opener = Opener([b'private provider response'])

    def stop_clear():
        cursor.path = retargeted
        return False

    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget),
            emergency_stop_check=stop_clear)
    assert not opener.requests
    assert not original_cursor_path.exists()
    assert not retargeted.exists() and not budget.path.exists()


def test_budget_inspect_check_cannot_retarget_store(tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    original_path = budget.path
    original_check = budget._check
    retargeted = tmp_path / 'inspect-check-retargeted.sqlite3'

    def retarget_after_check():
        original_check()
        budget.path = retargeted

    monkeypatch.setattr(budget, '_check', retarget_after_check)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        budget.inspect()
    assert not original_path.exists() and not retargeted.exists()


def test_budget_inspect_connection_cannot_retarget_store(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
        emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original_path = budget.path
    original_connect = budget._connect
    retargeted = tmp_path / 'inspect-connect-retargeted.sqlite3'

    def retarget_after_connect(*args, **kwargs):
        retained = original_connect(*args, **kwargs)
        budget.path = retargeted
        return retained

    monkeypatch.setattr(budget, '_connect', retarget_after_connect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        budget.inspect()
    assert original_path.exists() and not retargeted.exists()


def test_budget_inspect_rejects_same_path_byte_identical_replacement(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    path = budget.path
    replacement = tmp_path / 'inspect-replacement.sqlite3'
    replacement.write_bytes(path.read_bytes())
    original_connect = budget._connect

    def replace_before_connect(*args, **kwargs):
        replacement.replace(path)
        return original_connect(*args, **kwargs)

    monkeypatch.setattr(budget, '_connect', replace_before_connect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='FILE_IDENTITY_CHANGED'):
        budget.inspect()
    assert not replacement.exists()
    retained = subject.ActivitySSEReconnectBudget(path, ACCOUNT).inspect()
    assert retained['pending_token'] == reserved['token']
    assert retained['head_sha256'] == reserved['head_sha256']


def test_budget_inspect_rejects_same_inode_rewrite(tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
        emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    path = budget.path
    original_load = budget._load

    def rewrite(*args, **kwargs):
        result = original_load(*args, **kwargs)
        with path.open('r+b', buffering=0) as stream:
            stream.seek(60)
            stream.write((1).to_bytes(4, 'big'))
        return result

    monkeypatch.setattr(budget, '_load', rewrite)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError, match=
            'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        budget.inspect()


@pytest.mark.parametrize('suffix', ('-wal', '-shm'))
def test_budget_inspect_refuses_sqlite_sidecars(tmp_path, suffix):
    _, budget = stores(tmp_path)
    budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
        emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    path = budget.path
    path.with_name(path.name + suffix).write_bytes(b'uncommitted')
    with pytest.raises(ValueError, match=
            'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_WAL_SIDECAR_REVIEW_REQUIRED'):
        budget.inspect()


@pytest.mark.parametrize('retarget_field', ('path', 'account_sha256'))
def test_budget_inspect_replay_cannot_retarget_store(
        tmp_path, monkeypatch, retarget_field):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original_path = budget.path
    original_load = budget._load
    retargeted = tmp_path / f'inspect-load-{retarget_field}.sqlite3'

    def retarget_after_load(*args, **kwargs):
        retained = original_load(*args, **kwargs)
        if retarget_field == 'path':
            budget.path = retargeted
        else:
            budget.account_sha256 = 'f' * 64
        return retained

    monkeypatch.setattr(budget, '_load', retarget_after_load)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        budget.inspect()
    assert not retargeted.exists()
    retained = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert retained['pending_token'] == reserved['token']
    assert retained['head_sha256'] == reserved['head_sha256']


@pytest.mark.parametrize('retarget_sample', (1, 2))
def test_budget_begin_stop_samples_cannot_retarget_store(
        tmp_path, retarget_sample):
    _, budget = stores(tmp_path)
    original_path = budget.path
    retargeted = tmp_path / f'begin-stop-retargeted-{retarget_sample}.sqlite3'
    samples = []

    def retargeting_stop():
        samples.append(True)
        if len(samples) == retarget_sample:
            budget.path = retargeted
        return False

    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=retargeting_stop,
            confirm_reconnect_attempt=True)
    assert len(samples) == retarget_sample and not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert state['attempts'] == 0 and state['pending_token'] is None


def test_budget_begin_inspection_cannot_retarget_store(tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    original_path = budget.path
    original_inspect = budget.inspect
    retargeted = tmp_path / 'begin-inspect-retargeted.sqlite3'

    def retarget_after_inspect():
        retained = original_inspect()
        budget.path = retargeted
        return retained

    monkeypatch.setattr(budget, 'inspect', retarget_after_inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=STOP_CLEAR,
            confirm_reconnect_attempt=True)
    assert not original_path.exists() and not retargeted.exists()


def test_budget_begin_commit_cannot_retarget_store(tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    original_path = budget.path
    original_insert = budget._insert
    retargeted = tmp_path / 'begin-commit-retargeted.sqlite3'
    inserts = []

    def retarget_after_insert(*args, **kwargs):
        retained = original_insert(*args, **kwargs)
        inserts.append(True)
        if len(inserts) == 2:
            budget.path = retargeted
        return retained

    monkeypatch.setattr(budget, '_insert', retarget_after_insert)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=STOP_CLEAR,
            confirm_reconnect_attempt=True)
    assert inserts == [True, True] and not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert state['attempts'] == 0 and state['pending_token'] is None


def test_duplicate_budget_begin_stop_sample_cannot_retarget_store(tmp_path):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original_path = budget.path
    retargeted = tmp_path / 'duplicate-begin-stop-retargeted.sqlite3'
    samples = []

    def retargeting_stop():
        samples.append(True)
        if len(samples) == 2:
            budget.path = retargeted
        return False

    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=retargeting_stop,
            confirm_reconnect_attempt=True)
    assert samples == [True, True] and not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert state['pending_token'] == reserved['token']
    assert state['last_outcome'] is None


@pytest.mark.parametrize('retarget_sample', (1, 2))
def test_budget_finish_retry_stop_samples_cannot_retarget_store(
        tmp_path, retarget_sample):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original_path = budget.path
    retargeted = tmp_path / f'finish-stop-retargeted-{retarget_sample}.sqlite3'
    samples = []

    def retargeting_stop():
        samples.append(True)
        if len(samples) == retarget_sample:
            budget.path = retargeted
        return False

    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        budget.finish(reserved['token'], evaluated_at=1001,
            outcome='RETRY_REQUIRED',
            detail_code=
                'ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
            emergency_stop_check=retargeting_stop)
    assert len(samples) == retarget_sample and not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert state['pending_token'] == reserved['token']
    assert state['last_outcome'] is None


def test_budget_finish_inspection_cannot_retarget_store(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original_path = budget.path
    original_inspect = budget.inspect
    retargeted = tmp_path / 'finish-inspect-retargeted.sqlite3'

    def retarget_after_inspect():
        retained = original_inspect()
        budget.path = retargeted
        return retained

    monkeypatch.setattr(budget, 'inspect', retarget_after_inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        budget.finish(reserved['token'], evaluated_at=1001,
            outcome='REVIEW_REQUIRED', detail_code='INJECTED_REVIEW')
    assert not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert state['pending_token'] == reserved['token']
    assert state['last_outcome'] is None


def test_budget_finish_commit_cannot_retarget_store(tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original_path = budget.path
    original_insert = budget._insert
    retargeted = tmp_path / 'finish-commit-retargeted.sqlite3'

    def retarget_after_insert(*args, **kwargs):
        retained = original_insert(*args, **kwargs)
        budget.path = retargeted
        return retained

    monkeypatch.setattr(budget, '_insert', retarget_after_insert)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        budget.finish(reserved['token'], evaluated_at=1001,
            outcome='REVIEW_REQUIRED', detail_code='INJECTED_REVIEW')
    assert not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert state['pending_token'] == reserved['token']
    assert state['last_outcome'] is None


def test_budget_finish_final_inspection_cannot_retarget_store(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original_path = budget.path
    original_inspect = budget.inspect
    retargeted = tmp_path / 'finish-final-inspect-retargeted.sqlite3'
    samples = []

    def retarget_on_final_inspect():
        retained = original_inspect()
        samples.append(True)
        if len(samples) == 2:
            budget.path = retargeted
        return retained

    monkeypatch.setattr(budget, 'inspect', retarget_on_final_inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        budget.finish(reserved['token'], evaluated_at=1001,
            outcome='REVIEW_REQUIRED', detail_code='INJECTED_REVIEW')
    assert samples == [True, True] and not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert state['pending_token'] is None and state['review_required']
    assert state['last_detail_code'] == 'INJECTED_REVIEW'


def test_permission_callback_cannot_retarget_budget_store(tmp_path):
    cursor, budget = stores(tmp_path)
    original_budget_path = budget.path
    retargeted = tmp_path / 'retargeted-budget.sqlite3'
    opener = Opener([b'private provider response'])
    samples = []

    def permission():
        samples.append(True)
        if len(samples) == 2:
            budget.path = retargeted
        return True

    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget),
            permission_check=permission)
    assert samples == [True, True]
    assert not opener.requests and not cursor.path.exists()
    assert not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_budget_path, ACCOUNT).inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None


@pytest.mark.parametrize('store_name', ('cursor', 'budget'))
def test_completed_checkpoint_call_cannot_retarget_store_before_result(
        tmp_path, monkeypatch, store_name):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    original_cursor_path = cursor.path
    original_budget_path = budget.path
    retargeted = tmp_path / f'retargeted-{store_name}.sqlite3'
    opener = Opener([raw])
    original = subject.checkpoint.collect_and_checkpoint_once

    def retarget_after_checkpoint(*args, **kwargs):
        result = original(*args, **kwargs)
        setattr(cursor if store_name == 'cursor' else budget,
            'path', retargeted)
        return result

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        retarget_after_checkpoint)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1 and not retargeted.exists()
    binding = ActivitySSECursorStore(
        original_cursor_path, ACCOUNT).latest_checkpoint_binding()
    assert binding['reconnect_reservation_bound']
    state = subject.ActivitySSEReconnectBudget(
        original_budget_path, ACCOUNT).inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']


@pytest.mark.parametrize('store_name', ('cursor', 'budget'))
def test_result_commit_cannot_retarget_store_before_stability_check(
        tmp_path, monkeypatch, store_name):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    original_cursor_path = cursor.path
    original_budget_path = budget.path
    retargeted = tmp_path / f'retargeted-result-{store_name}.sqlite3'
    opener = Opener([raw])
    original_finish = budget.finish

    def retarget_after_finish(*args, **kwargs):
        retained = original_finish(*args, **kwargs)
        setattr(cursor if store_name == 'cursor' else budget,
            'path', retargeted)
        return retained

    monkeypatch.setattr(budget, 'finish', retarget_after_finish)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1 and not retargeted.exists()
    assert ActivitySSECursorStore(
        original_cursor_path, ACCOUNT).inspect()['initialized']
    state = subject.ActivitySSEReconnectBudget(
        original_budget_path, ACCOUNT).inspect()
    assert state['completed'] and state['pending_token'] is None
    assert state['last_outcome'] == 'CHECKPOINT_COMMITTED'


def test_provider_failure_cannot_retarget_budget_before_failure_record(
        tmp_path):
    cursor, budget = stores(tmp_path)
    original_budget_path = budget.path
    retargeted = tmp_path / 'retargeted-failure-budget.sqlite3'
    opener = Opener([TimeoutError('private')])
    original_open = opener.open

    def retarget_then_fail(request, timeout):
        budget.path = retargeted
        return original_open(request, timeout)

    opener.open = retarget_then_fail
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1 and not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_budget_path, ACCOUNT).inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and state['next_allowed_at'] == 0


def test_checkpoint_ack_requires_exact_durable_cursor_binding(tmp_path,
        monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = subject.checkpoint.collect_and_checkpoint_once

    def corrupt_ack(*args, **kwargs):
        result = original(*args, **kwargs)
        return {**result, 'checkpoint_receipt_sha256': 'f' * 64}

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        corrupt_ack)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget))
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_CHECKPOINT_STATE_UNCERTAIN'
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']
    binding = cursor.latest_checkpoint_binding()
    assert binding['reconnect_reservation_bound']
    recovered = subject.reconcile_pending_checkpoint(cursor_store=cursor,
        reconnect_budget=budget, expected_budget_head=state['head_sha256'],
        expected_checkpoint_head=binding['head_sha256'], evaluated_at=1001,
        confirm_checkpoint_reconciliation=True)
    assert recovered['pending_checkpoint_reconciled']
    assert budget.inspect()['completed']


@pytest.mark.parametrize('store_name', ('cursor', 'budget'))
def test_malformed_checkpoint_ack_file_change_fails_closed(tmp_path,
        monkeypatch, store_name):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original_collect = subject.checkpoint.collect_and_checkpoint_once
    original_validate = subject._validated_checkpoint_binding
    replays = 0

    def corrupt_ack(*args, **kwargs):
        result = original_collect(*args, **kwargs)
        return {**result, 'checkpoint_receipt_sha256': 'f' * 64}

    def change_during_final_split_state_proof(*args, **kwargs):
        nonlocal replays
        retained = original_validate(*args, **kwargs)
        replays += 1
        if replays == 3:
            target = cursor.path if store_name == 'cursor' else budget.path
            with target.open('r+b', buffering=0) as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
        return retained

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        corrupt_ack)
    monkeypatch.setattr(subject, '_validated_checkpoint_binding',
        change_during_final_split_state_proof)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert replays == 3 and len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']


@pytest.mark.parametrize('field', subject.FLAGS)
def test_checkpoint_ack_cannot_promote_authority_flags(tmp_path, monkeypatch,
        field):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = subject.checkpoint.collect_and_checkpoint_once

    def promoted_ack(*args, **kwargs):
        result = original(*args, **kwargs)
        return {**result, field: True}

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        promoted_ack)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget))
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_CHECKPOINT_STATE_UNCERTAIN'
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']
    assert cursor.latest_checkpoint_binding()['reconnect_reservation_bound']


@pytest.mark.parametrize(('field', 'value'), [
    *[(field, False) for field in subject.CHECKPOINT_ACK_TRUE],
    *[(field, True) for field in subject.CHECKPOINT_ACK_FALSE],
    ('duplicate_checkpoint', 1),
    ('actual_provider_access', 1),
    ('actual_stream_connection', 1),
    ('actual_reconnect_performed', 1),
    ('source', 'PAPER_HTTPS_READS'),
])
def test_checkpoint_ack_requires_exact_safety_shape(tmp_path, monkeypatch,
        field, value):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = subject.checkpoint.collect_and_checkpoint_once

    def malformed_ack(*args, **kwargs):
        result = original(*args, **kwargs)
        return {**result, field: value}

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        malformed_ack)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CHECKPOINT_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']


@pytest.mark.parametrize('field', (
    'mode', 'status', 'policy', 'source', 'account_sha256', 'limitations'))
def test_checkpoint_ack_rejects_type_confused_text(tmp_path, monkeypatch,
        field):
    class EqualText:
        def __init__(self, expected): self.expected = expected
        def __eq__(self, other): return other == self.expected
        def __ne__(self, other): return other != self.expected

    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = subject.checkpoint.collect_and_checkpoint_once

    def type_confused_ack(*args, **kwargs):
        result = original(*args, **kwargs)
        return {**result, field: EqualText(result[field])}

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        type_confused_ack)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CHECKPOINT_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']


def test_fresh_reservation_rejects_duplicate_checkpoint_acknowledgement(
        tmp_path, monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = subject.checkpoint.collect_and_checkpoint_once

    def duplicate_acknowledgement(*args, **kwargs):
        result = original(*args, **kwargs)
        return {**result, 'duplicate_checkpoint': True}

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        duplicate_acknowledgement)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CHECKPOINT_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1
    binding = cursor.latest_checkpoint_binding()
    state = budget.inspect()
    assert binding['transport_input_bound']
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']
    reconciled = subject.reconcile_pending_checkpoint(cursor_store=cursor,
        reconnect_budget=budget, expected_budget_head=state['head_sha256'],
        expected_checkpoint_head=binding['head_sha256'], evaluated_at=1001,
        confirm_checkpoint_reconciliation=True)
    assert reconciled['pending_checkpoint_reconciled']
    assert not reconciled['provider_request_performed']
    assert len(opener.requests) == 1 and budget.inspect()['completed']


def test_malformed_ack_without_checkpoint_closes_terminal_uncertainty(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([])

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        lambda *args, **kwargs: {})
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CHECKPOINT_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert not opener.requests
    state = budget.inspect()
    assert state['pending_token'] is None
    assert state['last_outcome'] == 'CHECKPOINT_UNCERTAIN'
    assert state['last_detail_code'] == 'CHECKPOINT_STATE_UNCERTAIN'
    assert state['review_required'] and not state['completed']
    assert state['next_allowed_at'] == 0
    assert not cursor.path.exists()


def test_checkpoint_ack_cannot_coherently_promote_injected_transport(
        tmp_path, monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = subject.checkpoint.collect_and_checkpoint_once

    def promoted_ack(*args, **kwargs):
        result = original(*args, **kwargs)
        return {**result, 'source': 'PAPER_HTTPS_READS',
            'actual_provider_access': True,
            'actual_stream_connection': True,
            'actual_reconnect_performed': True}

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        promoted_ack)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CHECKPOINT_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']
    assert cursor.latest_checkpoint_binding()['reconnect_reservation_bound']


def test_checkpoint_ack_rejects_unexpected_private_extension(tmp_path,
        monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = subject.checkpoint.collect_and_checkpoint_once

    def extended_ack(*args, **kwargs):
        result = original(*args, **kwargs)
        return {**result,
            'unexpected_private_detail': 'must-not-cross-boundary'}

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        extended_ack)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CHECKPOINT_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']
    assert cursor.latest_checkpoint_binding()['reconnect_reservation_bound']


def test_checkpoint_ack_review_counts_must_match_durable_binding(tmp_path,
        monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = subject.checkpoint.collect_and_checkpoint_once

    def altered_counts(*args, **kwargs):
        result = original(*args, **kwargs)
        return {**result,
            'replay_events_reviewed': result['replay_events_reviewed'] + 1,
            'redelivered_events_deduplicated':
                result['redelivered_events_deduplicated'] + 1}

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        altered_counts)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CHECKPOINT_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']
    assert cursor.latest_checkpoint_binding()['complete_review_counts_bound']


def test_checkpoint_ack_transport_digest_must_match_durable_binding(tmp_path,
        monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = subject.checkpoint.collect_and_checkpoint_once

    def altered_transport_digest(*args, **kwargs):
        result = original(*args, **kwargs)
        return {**result, 'transport_input_sha256': 'f' * 64}

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        altered_transport_digest)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CHECKPOINT_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']


def test_forged_checkpoint_ack_cannot_complete_reconnect_budget(tmp_path,
        monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([b'private provider response'])
    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        lambda *args, **kwargs: dict(
            mode='EXPLICIT_ALPACA_ACTIVITY_SSE_CHECKPOINT',
            status='REVIEW_REQUIRED', account_sha256=cursor.account_sha256,
            checkpoint_head_sha256='a' * 64,
            checkpoint_receipt_sha256='b' * 64,
            checkpoint_cursor_sha256='c' * 64,
            local_cursor_checkpoint_committed=True,
            process_restart_recoverable=True,
            reconnect_reservation_bound=True))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget))
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_CHECKPOINT_STATE_UNCERTAIN'
    assert not opener.requests and not cursor.path.exists()
    state = budget.inspect()
    assert state['pending_token'] is None
    assert state['last_outcome'] == 'CHECKPOINT_UNCERTAIN'
    assert state['last_detail_code'] == 'CHECKPOINT_STATE_UNCERTAIN'
    assert state['review_required'] and not state['completed']
    assert state['next_allowed_at'] == 0


def test_checkpoint_binding_must_remain_stable_across_result_commit(tmp_path,
        monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = cursor.latest_checkpoint_binding
    samples = []

    def changed_binding():
        samples.append(True)
        retained = original()
        # The checkpoint coordinator now performs its own cold receipt replay;
        # mutate the later budget-finalization sample exercised by this test.
        if len(samples) == 3:
            return {**retained, 'head_sha256': 'f' * 64}
        return retained

    monkeypatch.setattr(cursor, 'latest_checkpoint_binding', changed_binding)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget))
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RESULT_RECORD_UNCERTAIN'
    assert samples == [True, True, True] and len(opener.requests) == 1
    state = budget.inspect()
    binding = original()
    assert state['completed'] and state['pending_token'] is None
    assert state['checkpoint_head_sha256'] == binding['head_sha256']
    assert state['checkpoint_receipt_sha256'] == \
        binding['checkpoint_receipt_sha256']


@pytest.mark.parametrize('field', subject.FLAGS)
def test_durable_checkpoint_binding_cannot_promote_authority(tmp_path,
        monkeypatch, field):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = cursor.latest_checkpoint_binding

    def promoted_binding():
        return {**original(), field: True}

    monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
        promoted_binding)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CHECKPOINT_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    state = budget.inspect()
    assert len(opener.requests) == 1
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']


def test_incomplete_checkpoint_binding_cannot_complete_reconnect_budget(
        tmp_path, monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = cursor.latest_checkpoint_binding

    def incomplete_binding():
        return {**original(), 'complete_review_counts_bound': False}

    monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
        incomplete_binding)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CHECKPOINT_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    state = budget.inspect()
    assert len(opener.requests) == 1
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']


def test_post_result_binding_rejects_custom_equality_mapping(tmp_path,
        monkeypatch):
    class EqualMapping(dict):
        def __eq__(self, other): return True
        def __ne__(self, other): return False

    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = cursor.latest_checkpoint_binding
    samples = []

    def forged_stability_view():
        samples.append(True)
        retained = original()
        return retained if len(samples) < 3 else EqualMapping(retained)

    monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
        forged_stability_view)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RESULT_RECORD_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert samples == [True, True, True] and len(opener.requests) == 1
    state = budget.inspect()
    assert state['completed'] and state['pending_token'] is None


@pytest.mark.parametrize(('reader_name', 'failed_read'), (
    ('cursor', 1), ('cursor', 2), ('budget', 1), ('budget', 2)))
@pytest.mark.parametrize('changed_store', ('cursor', 'budget'))
def test_success_failed_post_result_read_rechecks_settled_files(
        tmp_path, monkeypatch, reader_name, failed_read, changed_store):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original_finish = budget.finish
    original_cursor_binding = cursor.latest_checkpoint_binding
    original_budget_inspect = budget.inspect
    original_result_inspect = subject._inspect_after_result_error
    changed_path = cursor.path if changed_store == 'cursor' else budget.path
    retained_bytes = []
    settled = False
    reads = 0

    def finish(*args, **kwargs):
        nonlocal settled
        result = original_finish(*args, **kwargs)
        settled = True
        return result

    def fail_changed_cursor_read():
        nonlocal reads
        if settled:
            reads += 1
            if reads == failed_read:
                retained_bytes.append(changed_path.read_bytes())
                with changed_path.open('r+b') as stream:
                    stream.seek(60)
                    stream.write((1).to_bytes(4, 'big'))
                    stream.flush()
                raise RuntimeError('private failed post-result read')
        return original_cursor_binding()

    def fail_changed_result_inspect(reconnect_budget, code):
        nonlocal reads
        if settled:
            reads += 1
            if reads == failed_read:
                retained_bytes.append(changed_path.read_bytes())
                with changed_path.open('r+b') as stream:
                    stream.seek(60)
                    stream.write((1).to_bytes(4, 'big'))
                    stream.flush()
                raise RuntimeError('private failed post-result read')
        return original_result_inspect(reconnect_budget, code)

    monkeypatch.setattr(budget, 'finish', finish)
    if reader_name == 'cursor':
        monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
            fail_changed_cursor_read)
    else:
        monkeypatch.setattr(subject, '_inspect_after_result_error',
            fail_changed_result_inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget))
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'
    assert 'private' not in str(raised.value)
    assert reads == failed_read and len(opener.requests) == 1
    assert len(retained_bytes) == 1
    changed_path.write_bytes(retained_bytes[0])
    state = original_budget_inspect()
    assert state['completed'] and state['pending_token'] is None
    assert state['last_outcome'] == 'CHECKPOINT_COMMITTED'


def test_success_result_and_exact_replay_bind_observed_completion_time(
        tmp_path):
    _, raw = segments()
    result, _, budget = call(tmp_path, Opener([raw]),
        outcome_clock=lambda: 1007)
    state = budget.inspect()
    assert state['completed'] and state['last_evaluated_at'] == 1007
    saved = budget.path.read_bytes()
    replay = budget.finish(state['last_attempt_head_sha256'],
        evaluated_at=1007, outcome='CHECKPOINT_COMMITTED',
        detail_code='SUCCESS',
        checkpoint_head_sha256=result['checkpoint_head_sha256'],
        checkpoint_receipt_sha256=result['checkpoint_receipt_sha256'])
    assert replay['duplicate_result']
    assert budget.path.read_bytes() == saved


def test_success_recovers_only_exact_lost_result_acknowledgement(
        tmp_path, monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = budget.finish

    def lost_ack(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError('private lost acknowledgement')

    monkeypatch.setattr(budget, 'finish', lost_ack)
    result, _, _ = call(tmp_path, opener, stores=(cursor, budget),
        outcome_clock=lambda: 1007)
    state = budget.inspect()
    assert len(opener.requests) == 1
    assert result['result_acknowledgement_recovered']
    assert state['completed'] and state['pending_token'] is None
    assert state['last_evaluated_at'] == 1007
    assert state['last_attempt_head_sha256'] != state['head_sha256']
    assert state['last_outcome'] == state['last_requested_outcome'] == \
        'CHECKPOINT_COMMITTED'
    assert state['last_detail_code'] == \
        state['last_requested_detail_code'] == 'SUCCESS'


def test_success_does_not_recover_authoritative_typed_result_denial(
        tmp_path, monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = budget.finish

    def denied_after_commit(*args, **kwargs):
        original(*args, **kwargs)
        subject._fail('STORE_BINDING_CHANGED')

    monkeypatch.setattr(budget, 'finish', denied_after_commit)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: 1007)
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['completed'] and state['pending_token'] is None


def test_success_rejects_uncommitted_result_acknowledgement_failure(
        tmp_path, monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    monkeypatch.setattr(budget, 'finish',
        lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError('private uncommitted failure')))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RESULT_RECORD_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1 and cursor.inspect()['initialized']
    state = budget.inspect()
    assert state['pending_token'] and not state['completed']


@pytest.mark.parametrize('kind', ('mapping_subclass', 'extra_field',
    'promoted_authority'))
def test_success_recovers_noncanonical_budget_result_acknowledgement(
        tmp_path, monkeypatch, kind):
    class BudgetMapping(dict):
        pass

    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original_finish = budget.finish
    original_inspect = budget.inspect

    def altered_finish(*args, **kwargs):
        value = original_finish(*args, **kwargs)
        if kind == 'mapping_subclass':
            return BudgetMapping(value)
        if kind == 'extra_field':
            return {**value, 'private_extension': False}
        return {**value, 'release_approved': True}

    monkeypatch.setattr(budget, 'finish', altered_finish)
    result, _, _ = call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1
    assert result['result_acknowledgement_recovered']
    state = original_inspect()
    assert state['completed'] and state['pending_token'] is None


def test_success_with_uncertain_outcome_clock_uses_no_network_recovery(
        tmp_path):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='OUTCOME_CLOCK_REGRESSION'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: 999)
    cursor_state = cursor.inspect()
    budget_state = budget.inspect()
    assert len(opener.requests) == 1 and cursor_state['initialized']
    assert budget_state['pending_token'] and budget_state['last_outcome'] is None
    recovered = subject.reconcile_pending_checkpoint(cursor_store=cursor,
        reconnect_budget=budget,
        expected_budget_head=budget_state['head_sha256'],
        expected_checkpoint_head=cursor_state['head_sha256'],
        evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert recovered['pending_checkpoint_reconciled']
    assert not recovered['provider_request_performed']
    assert len(opener.requests) == 1 and budget.inspect()['completed']


def test_lost_checkpoint_ack_with_uncertain_clock_uses_no_network_recovery(
        tmp_path, monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = subject.checkpoint.collect_and_checkpoint_once

    def lose_acknowledgement(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError('private lost checkpoint acknowledgement')

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        lose_acknowledgement)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='OUTCOME_CLOCK_REGRESSION'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: 999)
    binding = cursor.latest_checkpoint_binding()
    state = budget.inspect()
    assert len(opener.requests) == 1 and binding['reconnect_reservation_bound']
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']
    recovered = subject.reconcile_pending_checkpoint(cursor_store=cursor,
        reconnect_budget=budget, expected_budget_head=state['head_sha256'],
        expected_checkpoint_head=binding['head_sha256'], evaluated_at=1001,
        confirm_checkpoint_reconciliation=True)
    assert recovered['pending_checkpoint_reconciled']
    assert not recovered['provider_request_performed']
    assert len(opener.requests) == 1 and budget.inspect()['completed']


def test_lost_checkpoint_ack_with_valid_clock_uses_no_network_recovery(
        tmp_path, monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = subject.checkpoint.collect_and_checkpoint_once

    def lose_acknowledgement(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError('private lost checkpoint acknowledgement')

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        lose_acknowledgement)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget))
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_' \
        'CHECKPOINT_ACKNOWLEDGEMENT_LOST'
    assert 'private' not in str(raised.value)
    assert raised.value.__cause__ is None
    assert raised.value.__suppress_context__
    binding = cursor.latest_checkpoint_binding()
    state = budget.inspect()
    assert len(opener.requests) == 1 and binding['reconnect_reservation_bound']
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']
    recovered = subject.reconcile_pending_checkpoint(cursor_store=cursor,
        reconnect_budget=budget, expected_budget_head=state['head_sha256'],
        expected_checkpoint_head=binding['head_sha256'], evaluated_at=1002,
        confirm_checkpoint_reconciliation=True)
    assert recovered['pending_checkpoint_reconciled']
    assert not recovered['provider_request_performed']
    assert len(opener.requests) == 1 and budget.inspect()['completed']


def test_matching_durability_text_without_cursor_error_type_closes_result(
        tmp_path, monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original_finish = budget.finish
    samples = {'clock': 0, 'finish': 0}

    def imitate_cursor_diagnostic(*args, **kwargs):
        raise ValueError(
            'ALPACA_ACTIVITY_SSE_CURSOR_STORE_COMMIT_DURABILITY_UNCERTAIN')

    def outcome_clock():
        samples['clock'] += 1
        return 1000

    def finish(*args, **kwargs):
        samples['finish'] += 1
        return original_finish(*args, **kwargs)

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        imitate_cursor_diagnostic)
    monkeypatch.setattr(budget, 'finish', finish)
    with pytest.raises(ValueError, match=(
            '^ALPACA_ACTIVITY_SSE_CURSOR_STORE_'
            'COMMIT_DURABILITY_UNCERTAIN$')):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=outcome_clock)

    state = budget.inspect()
    assert samples == {'clock': 1, 'finish': 1}
    assert not opener.requests and not cursor.path.exists()
    assert state['attempts'] == 1 and state['pending_token'] is None
    assert state['last_outcome'] == 'REVIEW_REQUIRED'
    assert state['last_detail_code'] == 'NONRETRYABLE_FAILURE'


def test_cursor_commit_flush_failure_preserves_exact_diagnostic_without_recovery_reads(
        tmp_path, monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original_fsync = durability.os.fsync
    original_binding = cursor.latest_checkpoint_binding
    original_finish = budget.finish
    samples = {'flush': 0, 'clock': 0, 'binding': 0, 'finish': 0}

    def fail_cursor_main_flush(descriptor):
        if cursor.path.exists():
            opened = os.fstat(descriptor)
            observed = cursor.path.stat()
            if ((opened.st_dev, opened.st_ino) ==
                    (observed.st_dev, observed.st_ino)):
                samples['flush'] += 1
                raise OSError('injected private cursor main-file flush failure')
        return original_fsync(descriptor)

    def outcome_clock():
        samples['clock'] += 1
        return 1000

    def latest_checkpoint_binding():
        samples['binding'] += 1
        return original_binding()

    def finish(*args, **kwargs):
        samples['finish'] += 1
        return original_finish(*args, **kwargs)

    monkeypatch.setattr(durability.os, 'fsync', fail_cursor_main_flush)
    monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
        latest_checkpoint_binding)
    monkeypatch.setattr(budget, 'finish', finish)
    with pytest.raises(ValueError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=outcome_clock)
    monkeypatch.setattr(durability.os, 'fsync', original_fsync)

    assert type(raised.value) is ActivitySSECursorCommitDurabilityError
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_CURSOR_STORE_COMMIT_DURABILITY_UNCERTAIN'
    assert len(opener.requests) == 1
    assert samples == {'flush': 1, 'clock': 0, 'binding': 0, 'finish': 0}
    cursor_state = cursor.inspect()
    budget_state = budget.inspect()
    assert cursor_state['initialized']
    assert cursor_state['current_event_id'] == \
        '01K00000000000000000000004'
    assert budget_state['attempts'] == 1
    assert budget_state['pending_token'] == budget_state['head_sha256']
    assert budget_state['last_outcome'] is None
    assert not budget_state['completed']


@pytest.mark.parametrize('store_name', ('cursor', 'budget'))
def test_lost_checkpoint_ack_valid_clock_file_change_fails_closed(
        tmp_path, monkeypatch, store_name):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original_collect = subject.checkpoint.collect_and_checkpoint_once
    original_validate = subject._validated_checkpoint_binding
    replays = 0

    def lose_acknowledgement(*args, **kwargs):
        original_collect(*args, **kwargs)
        raise RuntimeError('private lost checkpoint acknowledgement')

    def change_after_recovery_replay(*args, **kwargs):
        nonlocal replays
        retained = original_validate(*args, **kwargs)
        replays += 1
        if replays == 2:
            target = cursor.path if store_name == 'cursor' else budget.path
            with target.open('r+b', buffering=0) as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
        return retained

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        lose_acknowledgement)
    monkeypatch.setattr(subject, '_validated_checkpoint_binding',
        change_after_recovery_replay)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']


@pytest.mark.parametrize('store_name', ('cursor', 'budget'))
def test_lost_checkpoint_ack_uncertain_clock_file_change_fails_closed(
        tmp_path, monkeypatch, store_name):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original_collect = subject.checkpoint.collect_and_checkpoint_once
    original_validate = subject._validated_checkpoint_binding
    replays = 0

    def lose_acknowledgement(*args, **kwargs):
        original_collect(*args, **kwargs)
        raise RuntimeError('private lost checkpoint acknowledgement')

    def change_after_recovery_replay(*args, **kwargs):
        nonlocal replays
        retained = original_validate(*args, **kwargs)
        replays += 1
        if replays == 2:
            target = cursor.path if store_name == 'cursor' else budget.path
            with target.open('r+b', buffering=0) as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
        return retained

    monkeypatch.setattr(subject.checkpoint, 'collect_and_checkpoint_once',
        lose_acknowledgement)
    monkeypatch.setattr(subject, '_validated_checkpoint_binding',
        change_after_recovery_replay)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: 999)
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']


@pytest.mark.parametrize('store_name', ('cursor', 'budget'))
def test_uncertain_success_clock_final_file_change_withholds_clock_error(
        tmp_path, monkeypatch, store_name):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    original = subject._validated_checkpoint_binding
    replays = 0

    def change_after_checkpoint_replay(*args, **kwargs):
        nonlocal replays
        retained = original(*args, **kwargs)
        replays += 1
        if replays == 2:
            target = cursor.path if store_name == 'cursor' else budget.path
            with target.open('r+b', buffering=0) as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
        return retained

    monkeypatch.setattr(subject, '_validated_checkpoint_binding',
        change_after_checkpoint_replay)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: 999)
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']


def test_transport_failure_records_backoff_without_sleep_or_second_get(tmp_path):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    with pytest.raises(ValueError, match='TRANSPORT_UNAVAILABLE'):
        call(tmp_path, opener, stores=(cursor, budget))
    state = budget.inspect()
    assert len(opener.requests) == 1
    assert state['last_outcome'] == 'RETRY_REQUIRED'
    assert state['next_allowed_at'] == 1001
    assert not state['automatic_retry'] and not state['automatic_sleep']
    assert not cursor.path.exists()
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='BACKOFF_ACTIVE'):
        budget.begin(evaluated_at=1000.5, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED',
            expected_head=state['head_sha256'],
            emergency_stop_check=STOP_CLEAR,
            confirm_reconnect_attempt=True)
    second = budget.begin(evaluated_at=1001,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=state['head_sha256'], emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    assert second['attempt'] == 2


def test_response_entry_failure_closes_response_and_retains_bounded_retry(
        tmp_path):
    _, raw = segments()
    cursor, budget = stores(tmp_path)

    class EntryFailureResponse(Response):
        def __enter__(self):
            raise RuntimeError('private response admission detail')
        def close(self):
            self.closed = True

    class EntryFailureOpener(Opener):
        def open(self, request, timeout):
            self.requests.append((request, timeout))
            self.response = EntryFailureResponse(raw, request.full_url)
            return self.response

    opener = EntryFailureOpener([])
    with pytest.raises(ValueError) as raised:
        call(tmp_path, opener, stores=(cursor, budget))
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_FAILED'
    assert 'private' not in str(raised.value)
    assert len(opener.requests) == 1 and opener.response.closed
    assert not cursor.path.exists()
    state = budget.inspect()
    assert state['last_outcome'] == 'RETRY_REQUIRED'
    assert state['last_detail_code'] == \
        'ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_FAILED'
    assert state['attempts'] == 1 and state['next_allowed_at'] == 1001
    assert not state['automatic_retry'] and not state['automatic_sleep']


def test_http_error_close_failure_retains_provider_directed_backoff(tmp_path):
    cursor, budget = stores(tmp_path)

    class CloseFailureHTTPError(HTTPError):
        closed = False
        def close(self):
            self.closed = True
            raise RuntimeError('private HTTP cleanup detail')

    class HTTPFailureOpener(Opener):
        def open(self, request, timeout):
            self.requests.append((request, timeout))
            headers = Message()
            headers['Retry-After'] = '120'
            self.error = CloseFailureHTTPError(request.full_url, 429,
                'private HTTP reason', headers, None)
            raise self.error

    opener = HTTPFailureOpener([])
    with pytest.raises(ValueError) as raised:
        call(tmp_path, opener, stores=(cursor, budget), outcome_clock=lambda: 1007)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_TRANSPORT_RATE_LIMITED'
    assert 'private' not in str(raised.value)
    assert len(opener.requests) == 1 and opener.error.closed
    assert not cursor.path.exists()
    state = budget.inspect()
    assert state['last_outcome'] == 'RETRY_REQUIRED'
    assert state['last_detail_code'] == \
        'ALPACA_ACTIVITY_SSE_TRANSPORT_RATE_LIMITED'
    assert state['last_requested_retry_after_seconds'] == 120
    assert state['last_applied_backoff_seconds'] == 120
    assert state['attempts'] == 1 and state['next_allowed_at'] == 1127
    assert not state['automatic_retry'] and not state['automatic_sleep']


@pytest.mark.parametrize('store_name', ('cursor', 'budget'))
def test_failure_final_file_change_withholds_provider_failure_acknowledgement(
        tmp_path, monkeypatch, store_name):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    original = subject._inspect_after_result_error

    def change_file_after_sample(*args, **kwargs):
        if store_name == 'budget':
            with budget.path.open('r+b', buffering=0) as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
        retained = original(*args, **kwargs)
        if store_name == 'cursor':
            cursor.path.write_bytes(b'appeared after failure decision')
        return retained

    monkeypatch.setattr(subject, '_inspect_after_result_error',
        change_file_after_sample)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] is None
    assert state['last_outcome'] == 'RETRY_REQUIRED'
    assert state['next_allowed_at'] == 1001


@pytest.mark.parametrize(('reader_name', 'failed_read'), (
    ('cursor', 1), ('cursor', 2), ('budget', 1), ('budget', 2)))
@pytest.mark.parametrize('changed_store', ('cursor', 'budget'))
def test_failure_failed_post_result_read_rechecks_settled_files(
        tmp_path, monkeypatch, reader_name, failed_read, changed_store):
    # Retain a real cursor journal so both settled files exercise same-inode
    # rewrites. The failing attempt uses a fresh independent budget episode.
    initial, raw = segments()
    cursor, completed_budget = stores(tmp_path)
    call(tmp_path, Opener([raw]), stores=(cursor, completed_budget))
    cursor_head = cursor.inspect()['head_sha256']
    replay = [json.loads(line.removeprefix('data: '))
        for line in raw.decode().splitlines() if line.startswith('data: ')]
    retained_events = [*initial, replay[-1]]
    budget = subject.ActivitySSEReconnectBudget(
        tmp_path / 'failure-budget.sqlite3', ACCOUNT)
    opener = Opener([TimeoutError('private')])
    original_finish = budget.finish
    original_cursor_inspect = cursor.inspect
    original_budget_inspect = budget.inspect
    original_result_inspect = subject._inspect_after_result_error
    changed_path = cursor.path if changed_store == 'cursor' else budget.path
    retained_bytes = []
    settled = False
    reads = 0

    def finish(*args, **kwargs):
        nonlocal settled
        result = original_finish(*args, **kwargs)
        settled = True
        return result

    def fail_changed_cursor_read():
        nonlocal reads
        if settled:
            reads += 1
            if reads == failed_read:
                retained_bytes.append(changed_path.read_bytes())
                with changed_path.open('r+b') as stream:
                    stream.seek(60)
                    stream.write((1).to_bytes(4, 'big'))
                    stream.flush()
                raise RuntimeError('private failed post-result read')
        return original_cursor_inspect()

    def fail_changed_result_inspect(reconnect_budget, code):
        nonlocal reads
        reads += 1
        if reads == failed_read:
            retained_bytes.append(changed_path.read_bytes())
            with changed_path.open('r+b') as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
                stream.flush()
            raise RuntimeError('private failed post-result read')
        return original_result_inspect(reconnect_budget, code)

    monkeypatch.setattr(budget, 'finish', finish)
    if reader_name == 'cursor':
        monkeypatch.setattr(cursor, 'inspect', fail_changed_cursor_read)
    else:
        monkeypatch.setattr(subject, '_inspect_after_result_error',
            fail_changed_result_inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        call(tmp_path, opener, stores=(cursor, budget),
            expected_cursor_head=cursor_head, initial_events=retained_events)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'
    assert 'private' not in str(raised.value)
    assert reads == failed_read and len(opener.requests) == 1
    assert len(retained_bytes) == 1
    changed_path.write_bytes(retained_bytes[0])
    state = original_budget_inspect()
    assert not state['completed'] and state['pending_token'] is None
    assert state['last_outcome'] == 'RETRY_REQUIRED'
    assert state['next_allowed_at'] == 1001


def test_failure_recovers_exact_lost_result_acknowledgement(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    original = budget.finish

    def lost_ack(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError('private lost acknowledgement')

    monkeypatch.setattr(budget, 'finish', lost_ack)
    with pytest.raises(ValueError, match='TRANSPORT_UNAVAILABLE'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: 1007)
    state = budget.inspect()
    assert len(opener.requests) == 1
    assert state['pending_token'] is None and not state['review_required']
    assert state['last_outcome'] == 'RETRY_REQUIRED'
    assert state['last_evaluated_at'] == 1007
    assert state['last_applied_backoff_seconds'] == 1
    assert state['next_allowed_at'] == 1008


def test_failure_does_not_recover_authoritative_typed_result_denial(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    original = budget.finish

    def denied_after_commit(*args, **kwargs):
        original(*args, **kwargs)
        subject._fail('CLOCK_REGRESSION')

    monkeypatch.setattr(budget, 'finish', denied_after_commit)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CLOCK_REGRESSION'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: 1007)
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] is None
    assert state['last_outcome'] == 'RETRY_REQUIRED'


def test_failure_recovers_malformed_result_acknowledgement(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    original = budget.finish

    def malformed_ack(*args, **kwargs):
        return {**original(*args, **kwargs), 'release_approved': True}

    monkeypatch.setattr(budget, 'finish', malformed_ack)
    with pytest.raises(ValueError, match='TRANSPORT_UNAVAILABLE'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: 1007)
    state = budget.inspect()
    assert len(opener.requests) == 1
    assert state['pending_token'] is None and not state['review_required']
    assert state['last_outcome'] == 'RETRY_REQUIRED'
    assert state['last_evaluated_at'] == 1007
    assert state['next_allowed_at'] == 1008


def test_failure_rejects_uncommitted_result_acknowledgement_failure(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    monkeypatch.setattr(budget, 'finish',
        lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError('private uncommitted failure')))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RESULT_RECORD_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget))
    assert len(opener.requests) == 1 and not cursor.path.exists()
    state = budget.inspect()
    assert state['pending_token'] and state['last_outcome'] is None


def test_failure_lost_ack_accepts_exact_emergency_stop_conversion(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    original = budget.finish
    samples = []

    def check():
        value = len(samples) >= 6
        samples.append(value)
        return value

    def lost_ack(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError('private lost acknowledgement')

    monkeypatch.setattr(budget, 'finish', lost_ack)
    with pytest.raises(ValueError, match='TRANSPORT_UNAVAILABLE'):
        call(tmp_path, opener, stores=(cursor, budget),
            emergency_stop_check=check)
    state = budget.inspect()
    assert len(opener.requests) == 1
    assert samples == [False] * 6 + [True]
    assert state['pending_token'] is None and state['review_required']
    assert state['last_requested_outcome'] == 'RETRY_REQUIRED'
    assert state['last_outcome'] == 'REVIEW_REQUIRED'
    assert state['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE'
    assert state['last_applied_backoff_seconds'] == 0
    assert state['next_allowed_at'] == 0


def test_slow_failure_starts_fixed_backoff_when_outcome_is_observed(tmp_path):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    with pytest.raises(ValueError, match='TRANSPORT_UNAVAILABLE'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: 1007)
    state = budget.inspect()
    assert len(opener.requests) == 1
    assert state['last_evaluated_at'] == 1007
    assert state['last_applied_backoff_seconds'] == 1
    assert state['next_allowed_at'] == 1008
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='BACKOFF_ACTIVE'):
        budget.begin(evaluated_at=1007.999, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED',
            expected_head=state['head_sha256'],
            emergency_stop_check=STOP_CLEAR,
            confirm_reconnect_attempt=True)


@pytest.mark.parametrize(('clock','code'), [
    (lambda: 999, 'OUTCOME_CLOCK_REGRESSION'),
    (lambda: 'private', 'OUTCOME_CLOCK_INVALID'),
])
def test_failed_attempt_with_uncertain_outcome_clock_closes_for_review(
        tmp_path, clock, code):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    with pytest.raises(subject.ActivitySSEReconnectBudgetError, match=code):
        call(tmp_path, opener, stores=(cursor, budget), outcome_clock=clock)
    state = budget.inspect()
    assert len(opener.requests) == 1
    assert state['attempts'] == 1 and state['pending_token'] is None
    assert state['review_required'] and not state['completed']
    assert state['last_outcome'] == 'REVIEW_REQUIRED'
    assert state['last_detail_code'] == 'OUTCOME_CLOCK_UNCERTAIN'
    assert state['last_evaluated_at'] == 1000
    assert state['next_allowed_at'] == 0 and not cursor.path.exists()
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='EPISODE_CLOSED'):
        budget.begin(evaluated_at=2000, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED',
            expected_head=state['head_sha256'],
            emergency_stop_check=STOP_CLEAR,
            confirm_reconnect_attempt=True)


def test_uncertain_outcome_can_be_explicitly_closed_without_retry_or_io(
        tmp_path):
    _, budget = stores(tmp_path)
    pending = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    result = subject.close_pending_reconnect_for_outcome_uncertainty(
        reconnect_budget=budget,
        expected_budget_head=pending['head_sha256'], evaluated_at=1001,
        confirm_outcome_uncertain=True, confirm_no_retry=True)
    state = budget.inspect()
    assert result['pending_outcome_closed'] and not result['duplicate_close']
    assert result['outcome_uncertainty_preserved']
    assert not result['provider_request_performed']
    assert not result['credential_access_performed']
    assert not result['cursor_read_performed']
    assert not result['cursor_write_performed']
    assert not result['reconnect_attempt_reserved']
    assert not result['reconnect_attempt_consumed']
    assert not result['retry_scheduled'] and not result['automatic_retry']
    assert state['attempts'] == 1 and state['pending_token'] is None
    assert state['review_required'] and not state['completed']
    assert state['last_outcome'] == 'REVIEW_REQUIRED'
    assert state['last_detail_code'] == 'OUTCOME_CLOCK_UNCERTAIN'
    assert state['next_allowed_at'] == 0
    assert all(result[flag] is False for flag in subject.FLAGS)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='EPISODE_CLOSED'):
        budget.begin(evaluated_at=9999, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED',
            expected_head=state['head_sha256'],
            emergency_stop_check=STOP_CLEAR,
            confirm_reconnect_attempt=True)


def test_failed_clock_uncertainty_recovers_lost_result_acknowledgement(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    original = budget.finish

    def lost_ack(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError('private lost acknowledgement')

    monkeypatch.setattr(budget, 'finish', lost_ack)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='OUTCOME_CLOCK_UNAVAILABLE'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: (_ for _ in ()).throw(
                RuntimeError('private clock failure')))
    state = budget.inspect()
    assert len(opener.requests) == 1 and not cursor.path.exists()
    assert state['review_required'] and state['pending_token'] is None
    assert state['last_outcome'] == 'REVIEW_REQUIRED'
    assert state['last_detail_code'] == 'OUTCOME_CLOCK_UNCERTAIN'
    assert state['last_evaluated_at'] == 1000


def test_failed_clock_does_not_recover_authoritative_typed_result_denial(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    original = budget.finish

    def denied_after_commit(*args, **kwargs):
        original(*args, **kwargs)
        subject._fail('HEAD_CHANGED')

    monkeypatch.setattr(budget, 'finish', denied_after_commit)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='HEAD_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: (_ for _ in ()).throw(
                RuntimeError('private clock failure')))
    assert len(opener.requests) == 1 and not cursor.path.exists()
    state = budget.inspect()
    assert state['review_required'] and state['pending_token'] is None
    assert state['last_detail_code'] == 'OUTCOME_CLOCK_UNCERTAIN'


@pytest.mark.parametrize('change', [
    {'head_sha256': 'f' * 64},
    {'last_result_head_sha256': 'f' * 64},
    {'last_requested_detail_code': 'NONRETRYABLE_FAILURE'},
    {'checkpoint_head_sha256': 'f' * 64},
])
def test_failed_clock_lost_ack_requires_exact_current_result(
        tmp_path, monkeypatch, change):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    original_finish = budget.finish
    original_inspect = budget.inspect
    committed = []

    def lost_ack(*args, **kwargs):
        original_finish(*args, **kwargs)
        committed.append(True)
        raise RuntimeError('private lost acknowledgement')

    def mismatched_inspect():
        retained = original_inspect()
        if committed:
            retained.update(change)
        return retained

    monkeypatch.setattr(budget, 'finish', lost_ack)
    monkeypatch.setattr(budget, 'inspect', mismatched_inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RESULT_RECORD_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: (_ for _ in ()).throw(
                RuntimeError('private clock failure')))
    assert len(opener.requests) == 1 and not cursor.path.exists()
    state = original_inspect()
    assert state['review_required'] and state['pending_token'] is None
    assert state['last_detail_code'] == 'OUTCOME_CLOCK_UNCERTAIN'


def test_failed_clock_result_inspection_failure_is_sanitized(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    original_inspect = budget.inspect
    original_finish = budget.finish
    committed = []

    def lost_ack(*args, **kwargs):
        original_finish(*args, **kwargs)
        committed.append(True)
        raise RuntimeError('private lost acknowledgement')

    def failed_inspect():
        if committed:
            raise RuntimeError('private path')
        return original_inspect()

    monkeypatch.setattr(budget, 'finish', lost_ack)
    monkeypatch.setattr(budget, 'inspect', failed_inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RESULT_RECORD_UNCERTAIN') as error:
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: (_ for _ in ()).throw(
                RuntimeError('private clock failure')))
    assert 'private' not in str(error.value)
    assert len(opener.requests) == 1 and not cursor.path.exists()
    assert original_inspect()['last_detail_code'] == \
        'OUTCOME_CLOCK_UNCERTAIN'


@pytest.mark.parametrize('store_name', ('cursor', 'budget'))
def test_failed_clock_final_file_change_withholds_clock_error_acknowledgement(
        tmp_path, monkeypatch, store_name):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private')])
    original = subject._inspect_after_result_error

    def change_file_after_sample(*args, **kwargs):
        if store_name == 'budget':
            with budget.path.open('r+b', buffering=0) as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
        retained = original(*args, **kwargs)
        if store_name == 'cursor':
            cursor.path.write_bytes(b'appeared after clock closure')
        return retained

    monkeypatch.setattr(subject, '_inspect_after_result_error',
        change_file_after_sample)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: (_ for _ in ()).throw(
                RuntimeError('private clock failure')))
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] is None and state['review_required']
    assert state['last_outcome'] == 'REVIEW_REQUIRED'
    assert state['last_detail_code'] == 'OUTCOME_CLOCK_UNCERTAIN'
    assert state['last_evaluated_at'] == 1000


@pytest.mark.parametrize('post_attempt', ['failure', 'malformed'])
def test_provider_failure_cursor_recovery_inspection_is_fail_closed(
        tmp_path, monkeypatch, post_attempt):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private provider')])
    original_inspect = cursor.inspect

    def inspect():
        if not opener.requests:
            return original_inspect()
        if post_attempt == 'failure':
            raise RuntimeError('private cursor path')
        return {'head_sha256': 'private cursor value'}

    monkeypatch.setattr(cursor, 'inspect', inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CURSOR_STATE_UNCERTAIN') as error:
        call(tmp_path, opener, stores=(cursor, budget))
    assert 'private' not in str(error.value)
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] and state['last_outcome'] is None
    assert state['next_allowed_at'] == 0


def test_failed_clock_cursor_recovery_inspection_cannot_terminalize(
        tmp_path, monkeypatch):
    cursor, budget = stores(tmp_path)
    opener = Opener([TimeoutError('private provider')])
    original_inspect = cursor.inspect

    def inspect():
        if opener.requests:
            raise RuntimeError('private cursor path')
        return original_inspect()

    monkeypatch.setattr(cursor, 'inspect', inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CURSOR_STATE_UNCERTAIN') as error:
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: (_ for _ in ()).throw(
                RuntimeError('private clock failure')))
    assert 'private' not in str(error.value)
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] and state['last_outcome'] is None
    assert not state['review_required'] and state['next_allowed_at'] == 0


def test_uncertain_outcome_close_lost_ack_replay_is_byte_stable(tmp_path):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    options = dict(reconnect_budget=budget,
        expected_budget_head=reserved['head_sha256'], evaluated_at=1001,
        confirm_outcome_uncertain=True, confirm_no_retry=True)
    first = subject.close_pending_reconnect_for_outcome_uncertainty(
        **options)
    saved = budget.path.read_bytes()
    replay = subject.close_pending_reconnect_for_outcome_uncertainty(
        **options)
    assert not first['duplicate_close'] and replay['duplicate_close']
    assert replay['reconnect_budget_head_sha256'] == \
        first['reconnect_budget_head_sha256']
    assert budget.path.read_bytes() == saved
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RESULT_REPLAY_DISAGREEMENT'):
        subject.close_pending_reconnect_for_outcome_uncertainty(
            **dict(options, evaluated_at=1002))
    assert budget.path.read_bytes() == saved


def test_control_closure_exact_replay_same_inode_rewrite_withholds_acknowledgement(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    options = dict(reconnect_budget=budget,
        expected_budget_head=reserved['head_sha256'], evaluated_at=1001,
        confirm_outcome_uncertain=True, confirm_no_retry=True)
    first = subject.close_pending_reconnect_for_outcome_uncertainty(
        **options)
    original = subject._inspect_after_result_error
    inspections = 0

    def rewrite_before_final_replay(reconnect_budget, code):
        nonlocal inspections
        inspections += 1
        if inspections == 3:
            with budget.path.open('r+b') as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
                stream.flush()
        return original(reconnect_budget, code)

    monkeypatch.setattr(subject, '_inspect_after_result_error',
        rewrite_before_final_replay)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        subject.close_pending_reconnect_for_outcome_uncertainty(**options)
    stable = budget.inspect()
    assert stable['review_required'] and stable['pending_token'] is None
    assert stable['head_sha256'] == \
        first['reconnect_budget_head_sha256']
    monkeypatch.setattr(subject, '_inspect_after_result_error', original)
    replay = subject.close_pending_reconnect_for_outcome_uncertainty(
        **options)
    assert replay['duplicate_close']
    assert replay['reconnect_budget_head_sha256'] == \
        first['reconnect_budget_head_sha256']


def test_uncertain_outcome_close_recovers_malformed_result_acknowledgement(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original = budget.close_pending_for_outcome_uncertainty

    def altered_acknowledgement(**kwargs):
        retained, duplicate = original(**kwargs)
        return dict(retained, head_sha256='f' * 64), duplicate

    monkeypatch.setattr(budget, 'close_pending_for_outcome_uncertainty',
        altered_acknowledgement)
    result = subject.close_pending_reconnect_for_outcome_uncertainty(
        reconnect_budget=budget,
        expected_budget_head=reserved['head_sha256'],
        evaluated_at=1001, confirm_outcome_uncertain=True,
        confirm_no_retry=True)
    state = budget.inspect()
    assert result['pending_outcome_closed'] and not result['duplicate_close']
    assert result['reconnect_budget_head_sha256'] == state['head_sha256']
    assert state['review_required'] and state['pending_token'] is None
    assert state['last_detail_code'] == 'OUTCOME_CLOCK_UNCERTAIN'


def test_control_closure_rejects_malformed_return_without_exact_commit(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    saved = budget.path.read_bytes()
    monkeypatch.setattr(budget, 'close_pending_for_outcome_uncertainty',
        lambda **kwargs: ({'head_sha256': 'f' * 64}, False))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='OUTCOME_UNCERTAIN_CLOSE_UNCERTAIN'):
        subject.close_pending_reconnect_for_outcome_uncertainty(
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            evaluated_at=1001, confirm_outcome_uncertain=True,
            confirm_no_retry=True)
    assert budget.path.read_bytes() == saved
    state = budget.inspect()
    assert state['pending_token'] == reserved['token']
    assert not state['review_required'] and not state['completed']


@pytest.mark.parametrize('domain_error', (False, True))
def test_uncertain_outcome_close_recovers_lost_acknowledgement(
        tmp_path, monkeypatch, domain_error):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original = budget.close_pending_for_outcome_uncertainty

    def lost_acknowledgement(**kwargs):
        original(**kwargs)
        if domain_error:
            subject._fail('OUTCOME_UNCERTAIN_CLOSE_UNCERTAIN')
        raise RuntimeError('private acknowledgement channel')

    monkeypatch.setattr(budget, 'close_pending_for_outcome_uncertainty',
        lost_acknowledgement)
    result = subject.close_pending_reconnect_for_outcome_uncertainty(
        reconnect_budget=budget,
        expected_budget_head=reserved['head_sha256'], evaluated_at=1001,
        confirm_outcome_uncertain=True, confirm_no_retry=True)
    state = budget.inspect()
    assert result['pending_outcome_closed'] and not result['duplicate_close']
    assert result['reconnect_budget_head_sha256'] == state['head_sha256']
    assert state['last_detail_code'] == 'OUTCOME_CLOCK_UNCERTAIN'


def test_uncertain_outcome_close_read_cannot_retarget_budget_store(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original_path = budget.path
    original_inspect = budget.inspect
    retargeted = tmp_path / 'outcome-close-retargeted-read.sqlite3'

    def retarget_after_inspect():
        retained = original_inspect()
        budget.path = retargeted
        return retained

    monkeypatch.setattr(budget, 'inspect', retarget_after_inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        subject.close_pending_reconnect_for_outcome_uncertainty(
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            evaluated_at=1001, confirm_outcome_uncertain=True,
            confirm_no_retry=True)
    assert not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert state['pending_token'] == reserved['token']
    assert state['last_outcome'] is None


def test_uncertain_outcome_close_result_cannot_retarget_budget_store(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original_path = budget.path
    original_finish = budget.finish
    retargeted = tmp_path / 'outcome-close-retargeted-result.sqlite3'

    def retarget_after_finish(*args, **kwargs):
        retained = original_finish(*args, **kwargs)
        budget.path = retargeted
        return retained

    monkeypatch.setattr(budget, 'finish', retarget_after_finish)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        subject.close_pending_reconnect_for_outcome_uncertainty(
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            evaluated_at=1001, confirm_outcome_uncertain=True,
            confirm_no_retry=True)
    assert not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert state['pending_token'] is None and state['review_required']
    assert state['last_detail_code'] == 'OUTCOME_CLOCK_UNCERTAIN'


@pytest.mark.parametrize(('change','code'), [
    ({'confirm_outcome_uncertain': False},
        'OUTCOME_UNCERTAIN_CONFIRMATION_REQUIRED'),
    ({'confirm_no_retry': False},
        'OUTCOME_UNCERTAIN_NO_RETRY_CONFIRMATION_REQUIRED'),
    ({'expected_budget_head': 'f' * 64}, 'HEAD_CHANGED'),
    ({'evaluated_at': 999}, 'CLOCK_REGRESSION'),
])
def test_uncertain_outcome_close_denials_preserve_pending_attempt(
        tmp_path, change, code):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    saved = budget.path.read_bytes()
    options = dict(reconnect_budget=budget,
        expected_budget_head=reserved['head_sha256'], evaluated_at=1001,
        confirm_outcome_uncertain=True, confirm_no_retry=True)
    options.update(change)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError, match=code):
        subject.close_pending_reconnect_for_outcome_uncertainty(**options)
    assert budget.path.read_bytes() == saved
    state = budget.inspect()
    assert state['pending_token'] == reserved['token']
    assert state['last_outcome'] is None and not state['review_required']


@pytest.mark.parametrize(('status','detail'), [
    (429, 'ALPACA_ACTIVITY_SSE_TRANSPORT_RATE_LIMITED'),
    (503, 'ALPACA_ACTIVITY_SSE_TRANSPORT_SERVICE_UNAVAILABLE'),
])
def test_provider_retry_after_is_durable_and_never_shortened(
        tmp_path, status, detail):
    cursor, budget = stores(tmp_path)
    headers = Message()
    headers['Retry-After'] = '120'
    body = io.BytesIO(SECRET.encode())
    error = HTTPError(
        wire.activity_url('01K00000000000000000000003'),
        status, SECRET, headers, body)
    opener = Opener([error])
    with pytest.raises(ValueError,
            match='RATE_LIMITED|SERVICE_UNAVAILABLE'):
        call(tmp_path, opener, stores=(cursor, budget),
            outcome_clock=lambda: 1007)
    state = budget.inspect()
    assert body.closed and len(opener.requests) == 1
    assert state['last_outcome'] == 'RETRY_REQUIRED'
    assert state['last_detail_code'] == detail
    assert state['last_requested_retry_after_seconds'] == 120
    assert state['last_applied_backoff_seconds'] == 120
    assert state['provider_directed_backoff_observed']
    assert state['last_evaluated_at'] == 1007
    assert state['next_allowed_at'] == 1127
    saved = budget.path.read_bytes()
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='BACKOFF_ACTIVE'):
        budget.begin(evaluated_at=1126.999, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED',
            expected_head=state['head_sha256'],
            emergency_stop_check=STOP_CLEAR,
            confirm_reconnect_attempt=True)
    assert budget.path.read_bytes() == saved
    second = budget.begin(evaluated_at=1127,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=state['head_sha256'],
        emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    assert second['attempt'] == 2


@pytest.mark.parametrize('status', [429, 503])
def test_provider_backoff_without_exact_retry_after_closes_for_review(
        tmp_path, status):
    cursor, budget = stores(tmp_path)
    body = io.BytesIO(SECRET.encode())
    error = HTTPError(
        wire.activity_url('01K00000000000000000000003'),
        status, SECRET, {}, body)
    with pytest.raises(ValueError, match='HTTP_STATUS_REVIEW'):
        call(tmp_path, Opener([error]), stores=(cursor, budget))
    state = budget.inspect()
    assert body.closed
    assert state['review_required'] and state['next_allowed_at'] == 0
    assert not state['provider_directed_backoff_observed']


@pytest.mark.parametrize(('change','code'), [
    ({'confirm_reconnect_attempt': False}, 'CONFIRMATION_REQUIRED'),
    ({'confirm_read_only_paper': False}, 'READ_AUTHORIZATION_REQUIRED'),
    ({'confirm_cursor_checkpoint': False}, 'CHECKPOINT_AUTHORIZATION_REQUIRED'),
    ({'outcome_clock': 0}, 'OUTCOME_CLOCK_INVALID'),
    ({'expected_budget_head': 'f' * 64}, 'HEAD_CHANGED'),
    ({'expected_cursor_head': 'f' * 64}, 'CURSOR_HEAD_CHANGED'),
])
def test_preflight_denials_are_network_silent(tmp_path, change, code):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    with pytest.raises(ValueError, match=code):
        call(tmp_path, opener, stores=(cursor, budget), **change)
    assert not opener.requests
    assert not budget.path.exists() and not cursor.path.exists()


@pytest.mark.parametrize(('change','code'), [
    ({'permission_check': None}, 'PERMISSION_CHECK_INVALID'),
    ({'credential_check': None}, 'CREDENTIAL_CHECK_INVALID'),
])
def test_invalid_control_checks_are_storage_and_network_silent(
        tmp_path, change, code):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match=code):
        call(tmp_path, opener, stores=(cursor, budget), **change)
    assert not opener.requests
    assert not budget.path.exists() and not cursor.path.exists()


@pytest.mark.parametrize(('check','code'), [
    (lambda: True, 'EMERGENCY_STOP_ACTIVE'),
    (lambda: None, 'EMERGENCY_STOP_ACTIVE'),
    (lambda: (_ for _ in ()).throw(RuntimeError()),
        'EMERGENCY_STOP_ACTIVE'),
    (None, 'EMERGENCY_STOP_CHECK_INVALID'),
])
def test_emergency_stop_blocks_before_reconnect_storage_or_network(
        tmp_path, check, code):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    opener = Opener([raw])
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match=code):
        call(tmp_path, opener, stores=(cursor, budget),
            emergency_stop_check=check)
    assert not opener.requests
    assert not budget.path.exists() and not cursor.path.exists()


def test_budget_rechecks_clear_stop_inside_reservation_transaction(tmp_path):
    _, budget = stores(tmp_path)
    samples = []
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO,
        emergency_stop_check=lambda: samples.append(False) or False,
        confirm_reconnect_attempt=True)
    assert len(samples) == 2
    assert reserved['attempt'] == 1
    assert budget.inspect()['pending_token'] == reserved['token']


def test_budget_stop_raised_during_reservation_consumes_no_attempt(
        tmp_path):
    _, budget = stores(tmp_path)
    samples = iter((False, True))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='EMERGENCY_STOP_ACTIVE'):
        budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=lambda: next(samples),
            confirm_reconnect_attempt=True)
    state = budget.inspect()
    assert state['attempts'] == 0 and state['pending_token'] is None
    assert not state['review_required'] and state['head_sha256'] != ZERO
    retry = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=state['head_sha256'], emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    assert retry['attempt'] == 1


def test_reservation_lost_ack_exact_replay_is_byte_stable(tmp_path):
    _, budget = stores(tmp_path)
    samples = []
    options = dict(evaluated_at=1000, expected_cursor_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
        emergency_stop_check=lambda: samples.append(False) or False,
        confirm_reconnect_attempt=True)
    first = budget.begin(**options)
    saved = budget.path.read_bytes()
    replay = budget.begin(**options)
    assert not first['duplicate_reservation']
    assert first['provider_request_authorized']
    assert replay['duplicate_reservation']
    assert not replay['provider_request_authorized']
    assert replay['token'] == first['token']
    assert replay['attempt'] == first['attempt'] == 1
    assert budget.path.read_bytes() == saved
    assert samples == [False, False, False, False]


def test_reservation_exact_replay_same_inode_rewrite_withholds_acknowledgement(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    options = dict(evaluated_at=1000, expected_cursor_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
        emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    reserved = budget.begin(**options)
    original = subject._budget_state_for_attempt
    calls = 0

    def rewrite_before_cold_replay(store):
        nonlocal calls
        calls += 1
        if calls == 2:
            with budget.path.open('r+b', buffering=0) as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
        return original(store)

    monkeypatch.setattr(subject, '_budget_state_for_attempt',
        rewrite_before_cold_replay)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError, match=
            'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        budget.begin(**options)
    cold = subject.ActivitySSEReconnectBudget(budget.path, ACCOUNT)
    retained = cold.inspect()
    assert retained['pending_token'] == reserved['token']
    assert retained['head_sha256'] == reserved['head_sha256']
    assert retained['attempts'] == 1 and retained['last_outcome'] is None
    replay = cold.begin(**options)
    assert replay['duplicate_reservation']
    assert not replay['provider_request_authorized']
    assert replay['token'] == reserved['token']


@pytest.mark.parametrize('change', [
    {'evaluated_at': 1001},
    {'expected_cursor_head': 'a' * 64},
    {'reconnect_reason': 'SLOW_CONSUMER'},
])
def test_reservation_replay_requires_exact_original_inputs(tmp_path, change):
    _, budget = stores(tmp_path)
    options = dict(evaluated_at=1000, expected_cursor_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
        emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    budget.begin(**options)
    saved = budget.path.read_bytes()
    options.update(change)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='BEGIN_REPLAY_DISAGREEMENT'):
        budget.begin(**options)
    assert budget.path.read_bytes() == saved


def test_reservation_replay_stop_race_preserves_pending_attempt(tmp_path):
    _, budget = stores(tmp_path)
    options = dict(evaluated_at=1000, expected_cursor_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
        emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    reserved = budget.begin(**options)
    saved = budget.path.read_bytes()
    samples = iter((False, True))
    options['emergency_stop_check'] = lambda: next(samples)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='EMERGENCY_STOP_ACTIVE'):
        budget.begin(**options)
    assert budget.path.read_bytes() == saved
    assert budget.inspect()['pending_token'] == reserved['token']


def test_coordinator_refuses_replayed_reservation_before_provider_io(
        tmp_path):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
        emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    saved = budget.path.read_bytes()
    opener = Opener([raw])
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RESERVATION_REPLAY_REQUIRES_REVIEW'):
        call(tmp_path, opener, stores=(cursor, budget),
            expected_budget_head=ZERO)
    assert not opener.requests
    assert budget.path.read_bytes() == saved
    assert not cursor.path.exists()


def test_corrupt_replayed_reservation_ack_cannot_restore_request_authority(
        tmp_path, monkeypatch):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
        emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    saved = budget.path.read_bytes()
    original_begin = budget.begin

    def corrupt_replay_ack(**kwargs):
        replay = original_begin(**kwargs)
        assert replay['duplicate_reservation']
        return {**replay, 'duplicate_reservation': False,
            'provider_request_authorized': True}

    monkeypatch.setattr(budget, 'begin', corrupt_replay_ack)
    opener = Opener([raw])
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RESERVATION_STATE_UNCERTAIN'):
        call(tmp_path, opener, stores=(cursor, budget),
            expected_budget_head=ZERO)
    assert not opener.requests
    assert budget.path.read_bytes() == saved
    assert not cursor.path.exists()


def test_legacy_pending_reservation_remains_readable_without_replay(
        tmp_path):
    _, budget = stores(tmp_path)
    budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
        reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
        emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    with sqlite3.connect(budget.path) as db:
        encoded, parent = db.execute(
            'SELECT body,previous FROM events WHERE seq=1').fetchone()
        body = json.loads(encoded)
        body.pop('expected_budget_head_sha256')
        digest = sha(dict(seq=1, body=body, previous=parent))
        db.execute('UPDATE events SET body=?,digest=? WHERE seq=1',
            (canonical(body), digest))
    legacy = budget.inspect()
    assert legacy['pending_token'] == legacy['head_sha256']
    assert legacy['last_begin_expected_head_sha256'] is None
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='HEAD_CHANGED'):
        budget.begin(evaluated_at=1000, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=STOP_CLEAR,
            confirm_reconnect_attempt=True)


def test_budget_stop_raised_at_due_retry_preserves_exact_backoff_state(
        tmp_path):
    _, budget = stores(tmp_path)
    first = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    waiting = budget.finish(first['token'], evaluated_at=1000,
        outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
        emergency_stop_check=STOP_CLEAR)
    saved = budget.path.read_bytes()
    samples = iter((False, True))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='EMERGENCY_STOP_ACTIVE'):
        budget.begin(evaluated_at=1001, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED',
            expected_head=waiting['head_sha256'],
            emergency_stop_check=lambda: next(samples),
            confirm_reconnect_attempt=True)
    assert budget.path.read_bytes() == saved
    state = budget.inspect()
    assert state['attempts'] == 1
    assert state['last_outcome'] == 'RETRY_REQUIRED'
    assert state['next_allowed_at'] == 1001


def test_nonretryable_failure_closes_for_review(tmp_path):
    _, raw = segments()
    cursor, budget = stores(tmp_path)
    with pytest.raises(ValueError, match='ADMISSION_REVOKED'):
        call(tmp_path, Opener([raw]), stores=(cursor, budget),
            permission_check=lambda: False)
    state = budget.inspect()
    assert state['review_required']
    assert state['last_outcome'] == 'REVIEW_REQUIRED'
    assert not cursor.path.exists()


def test_retry_result_requires_emergency_stop_check(tmp_path):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    saved = budget.path.read_bytes()
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='EMERGENCY_STOP_CHECK_INVALID'):
        budget.finish(reserved['token'], evaluated_at=1000,
            outcome='RETRY_REQUIRED',
            detail_code=
                'ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE')
    assert budget.path.read_bytes() == saved
    assert budget.inspect()['pending_token'] == reserved['token']


def test_retry_result_rechecks_clear_stop_inside_transaction(tmp_path):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    samples = []
    state = budget.finish(reserved['token'], evaluated_at=1000,
        outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
        emergency_stop_check=lambda: samples.append(False) or False)
    assert samples == [False, False]
    assert state['last_outcome'] == 'RETRY_REQUIRED'
    assert state['next_allowed_at'] == 1001


def test_retry_result_lost_ack_exact_replay_is_byte_stable(tmp_path):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    options = dict(evaluated_at=1000, outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
        emergency_stop_check=STOP_CLEAR)
    first = budget.finish(reserved['token'], **options)
    saved = budget.path.read_bytes()
    replay = budget.finish(reserved['token'], **options)
    assert not first['duplicate_result'] and replay['duplicate_result']
    assert replay['head_sha256'] == first['head_sha256']
    assert budget.path.read_bytes() == saved
    assert replay['attempts'] == 1 and replay['next_allowed_at'] == 1001


@pytest.mark.parametrize('detail', [
    'ALPACA_ACTIVITY_SSE_TRANSPORT_RATE_LIMITED',
    'ALPACA_ACTIVITY_SSE_TRANSPORT_SERVICE_UNAVAILABLE',
])
def test_provider_backoff_result_replay_requires_exact_delay(
        tmp_path, detail):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    options = dict(evaluated_at=1000, outcome='RETRY_REQUIRED',
        detail_code=detail,
        provider_retry_after_seconds=120,
        emergency_stop_check=STOP_CLEAR)
    first = budget.finish(reserved['token'], **options)
    saved = budget.path.read_bytes()
    replay = budget.finish(reserved['token'], **options)
    assert replay['duplicate_result']
    assert replay['head_sha256'] == first['head_sha256']
    assert budget.path.read_bytes() == saved
    options['provider_retry_after_seconds'] = 121
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RESULT_REPLAY_DISAGREEMENT'):
        budget.finish(reserved['token'], **options)
    assert budget.path.read_bytes() == saved


@pytest.mark.parametrize('change', [
    {'evaluated_at': 1001},
    {'detail_code': 'ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_FAILED'},
    {'outcome': 'REVIEW_REQUIRED', 'detail_code': 'NONRETRYABLE_FAILURE'},
    {'checkpoint_head_sha256': 'a' * 64},
])
def test_retry_result_replay_requires_exact_original_inputs(
        tmp_path, change):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    options = dict(evaluated_at=1000, outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
        emergency_stop_check=STOP_CLEAR)
    budget.finish(reserved['token'], **options)
    saved = budget.path.read_bytes()
    options.update(change)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RESULT_REPLAY_DISAGREEMENT'):
        budget.finish(reserved['token'], **options)
    assert budget.path.read_bytes() == saved


def test_converted_retry_result_exact_replay_recovers_lost_ack(tmp_path):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    options = dict(evaluated_at=1000, outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE')
    samples = iter((False, True))
    first = budget.finish(reserved['token'],
        emergency_stop_check=lambda: next(samples), **options)
    saved = budget.path.read_bytes()
    replay = budget.finish(reserved['token'],
        emergency_stop_check=lambda: True, **options)
    assert first['last_outcome'] == 'REVIEW_REQUIRED'
    assert first['last_requested_outcome'] == 'RETRY_REQUIRED'
    assert replay['duplicate_result']
    assert budget.path.read_bytes() == saved


def test_stop_conversion_retains_provider_instruction_but_schedules_nothing(
        tmp_path):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    options = dict(evaluated_at=1000, outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_RATE_LIMITED',
        provider_retry_after_seconds=120)
    samples = iter((False, True))
    first = budget.finish(reserved['token'],
        emergency_stop_check=lambda: next(samples), **options)
    saved = budget.path.read_bytes()
    assert first['last_outcome'] == 'REVIEW_REQUIRED'
    assert first['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE'
    assert first['last_requested_retry_after_seconds'] == 120
    assert first['last_applied_backoff_seconds'] == 0
    assert first['provider_directed_backoff_observed']
    assert first['next_allowed_at'] == 0 and first['review_required']
    replay = budget.finish(reserved['token'],
        emergency_stop_check=lambda: True, **options)
    assert replay['duplicate_result']
    assert budget.path.read_bytes() == saved


def test_old_result_record_remains_replayable_after_upgrade(tmp_path):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    state = budget.finish(reserved['token'], evaluated_at=1000,
        outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
        emergency_stop_check=STOP_CLEAR)
    with sqlite3.connect(budget.path) as db:
        encoded, parent = db.execute(
            'SELECT body,previous FROM events WHERE seq=2').fetchone()
        body = json.loads(encoded)
        body.pop('requested_outcome')
        body.pop('requested_detail_code')
        body.pop('requested_retry_after_seconds')
        body.pop('applied_backoff_seconds')
        digest = sha(dict(seq=2, body=body, previous=parent))
        db.execute('UPDATE events SET body=?,digest=? WHERE seq=2',
            (canonical(body), digest))
    legacy = subject.ActivitySSEReconnectBudget(
        budget.path, ACCOUNT).inspect()
    assert legacy['head_sha256'] != state['head_sha256']
    assert legacy['last_requested_outcome'] == 'RETRY_REQUIRED'
    assert legacy['last_requested_detail_code'] == \
        'ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE'
    saved = budget.path.read_bytes()
    replay = budget.finish(reserved['token'], evaluated_at=1000,
        outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
        emergency_stop_check=STOP_CLEAR)
    assert replay['duplicate_result']
    assert budget.path.read_bytes() == saved


def test_old_result_cannot_be_replayed_after_next_attempt_begins(tmp_path):
    _, budget = stores(tmp_path)
    first = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    waiting = budget.finish(first['token'], evaluated_at=1000,
        outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
        emergency_stop_check=STOP_CLEAR)
    second = budget.begin(evaluated_at=1001,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=waiting['head_sha256'],
        emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    saved = budget.path.read_bytes()
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='TOKEN_CHANGED'):
        budget.finish(first['token'], evaluated_at=1000,
            outcome='RETRY_REQUIRED',
            detail_code=
                'ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
            emergency_stop_check=STOP_CLEAR)
    assert budget.path.read_bytes() == saved
    assert budget.inspect()['pending_token'] == second['token']


@pytest.mark.parametrize('check', [
    lambda: True,
    lambda: None,
    lambda: (_ for _ in ()).throw(RuntimeError()),
])
def test_active_or_indeterminate_stop_closes_retry_result_for_review(
        tmp_path, check):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    state = budget.finish(reserved['token'], evaluated_at=1000,
        outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
        emergency_stop_check=check)
    assert state['last_outcome'] == 'REVIEW_REQUIRED'
    assert state['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE'
    assert state['next_allowed_at'] == 0 and state['review_required']
    assert state['pending_token'] is None


def test_stop_raised_inside_retry_result_transaction_schedules_no_retry(
        tmp_path):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    samples = iter((False, True))
    state = budget.finish(reserved['token'], evaluated_at=1000,
        outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
        emergency_stop_check=lambda: next(samples))
    assert state['last_outcome'] == 'REVIEW_REQUIRED'
    assert state['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE'
    assert state['next_allowed_at'] == 0 and state['review_required']
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='EPISODE_CLOSED'):
        budget.begin(evaluated_at=9999, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED',
            expected_head=state['head_sha256'],
            emergency_stop_check=STOP_CLEAR,
            confirm_reconnect_attempt=True)


def test_coordinator_stop_raised_during_failure_result_schedules_no_retry(
        tmp_path):
    cursor, budget = stores(tmp_path)
    samples = []
    def check():
        # The first six samples cover preflight, reservation, and transport;
        # the seventh is the in-transaction retry-result fence.
        value = len(samples) >= 6
        samples.append(value)
        return value
    with pytest.raises(ValueError, match='TRANSPORT_UNAVAILABLE'):
        call(tmp_path, Opener([TimeoutError('private')]),
            stores=(cursor, budget), emergency_stop_check=check)
    state = budget.inspect()
    assert samples == [False] * 6 + [True]
    assert state['last_outcome'] == 'REVIEW_REQUIRED'
    assert state['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE'
    assert state['next_allowed_at'] == 0 and state['review_required']
    assert state['pending_token'] is None


def test_crash_after_begin_is_never_expired_or_retried(tmp_path):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    cold = subject.ActivitySSEReconnectBudget(budget.path, ACCOUNT)
    assert cold.inspect()['pending_token'] == reserved['token']
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='PENDING_REVIEW'):
        cold.begin(evaluated_at=999999,
            expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED',
            expected_head=reserved['head_sha256'],
            emergency_stop_check=STOP_CLEAR,
            confirm_reconnect_attempt=True)


def test_emergency_stop_aborts_pending_reservation_without_external_access(
        tmp_path):
    cursor, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    cursor_before = cursor.inspect()
    samples = []
    result = subject.abort_pending_reconnect_for_emergency_stop(
        reconnect_budget=budget,
        expected_budget_head=reserved['head_sha256'], evaluated_at=1001,
        emergency_stop_check=lambda: samples.append(True) or True,
        confirm_emergency_stop_abort=True)
    state = budget.inspect()
    assert len(samples) == 2
    assert result['pending_reconnect_aborted']
    assert not result['duplicate_abort']
    assert not result['provider_request_performed']
    assert not result['credential_access_performed']
    assert not result['cursor_read_performed']
    assert not result['cursor_write_performed']
    assert state['pending_token'] is None and state['review_required']
    assert not state['completed']
    assert state['last_outcome'] == 'REVIEW_REQUIRED'
    assert state['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE'
    assert state['last_attempt_head_sha256'] == reserved['head_sha256']
    assert cursor.inspect() == cursor_before and not cursor.path.exists()
    assert all(result[flag] is False for flag in subject.FLAGS)


def test_emergency_stop_abort_lost_ack_replay_is_idempotent(tmp_path):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    options = dict(reconnect_budget=budget,
        expected_budget_head=reserved['head_sha256'], evaluated_at=1001,
        emergency_stop_check=lambda: True,
        confirm_emergency_stop_abort=True)
    first = subject.abort_pending_reconnect_for_emergency_stop(**options)
    saved = budget.path.read_bytes()
    options['evaluated_at'] = 1002
    replay = subject.abort_pending_reconnect_for_emergency_stop(**options)
    assert replay['duplicate_abort']
    assert replay['reconnect_budget_head_sha256'] == \
        first['reconnect_budget_head_sha256']
    assert budget.path.read_bytes() == saved


def test_emergency_stop_abort_recovers_malformed_result_acknowledgement(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original = budget.abort_pending_for_emergency_stop

    def altered_acknowledgement(**kwargs):
        retained, duplicate = original(**kwargs)
        return dict(retained, head_sha256='f' * 64), duplicate

    monkeypatch.setattr(budget, 'abort_pending_for_emergency_stop',
        altered_acknowledgement)
    result = subject.abort_pending_reconnect_for_emergency_stop(
        reconnect_budget=budget,
        expected_budget_head=reserved['head_sha256'], evaluated_at=1001,
        emergency_stop_check=lambda: True,
        confirm_emergency_stop_abort=True)
    state = budget.inspect()
    assert result['pending_reconnect_aborted'] and \
        not result['duplicate_abort']
    assert result['reconnect_budget_head_sha256'] == state['head_sha256']
    assert state['review_required'] and state['pending_token'] is None
    assert state['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE'


@pytest.mark.parametrize('domain_error', (False, True))
def test_emergency_stop_abort_recovers_lost_acknowledgement(
        tmp_path, monkeypatch, domain_error):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original = budget.abort_pending_for_emergency_stop

    def lost_acknowledgement(**kwargs):
        original(**kwargs)
        if domain_error:
            subject._fail('EMERGENCY_STOP_ABORT_UNCERTAIN')
        raise RuntimeError('private acknowledgement channel')

    monkeypatch.setattr(budget, 'abort_pending_for_emergency_stop',
        lost_acknowledgement)
    result = subject.abort_pending_reconnect_for_emergency_stop(
        reconnect_budget=budget,
        expected_budget_head=reserved['head_sha256'], evaluated_at=1001,
        emergency_stop_check=lambda: True,
        confirm_emergency_stop_abort=True)
    state = budget.inspect()
    assert result['pending_reconnect_aborted'] and not result['duplicate_abort']
    assert result['reconnect_budget_head_sha256'] == state['head_sha256']
    assert state['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE'


@pytest.mark.parametrize(('error','code'), [
    (RuntimeError('private acknowledgement channel'),
        'EMERGENCY_STOP_ABORT_UNCERTAIN'),
    (subject.ActivitySSEReconnectBudgetError('HEAD_CHANGED'),
        'HEAD_CHANGED'),
])
def test_emergency_stop_abort_uncommitted_internal_failure_is_sanitized(
        tmp_path, monkeypatch, error, code):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)

    def failed_abort(**kwargs):
        raise error

    monkeypatch.setattr(budget, 'abort_pending_for_emergency_stop',
        failed_abort)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match=code) as raised:
        subject.abort_pending_reconnect_for_emergency_stop(
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'], evaluated_at=1001,
            emergency_stop_check=lambda: True,
            confirm_emergency_stop_abort=True)
    assert 'private' not in str(raised.value)
    assert budget.inspect()['pending_token'] == reserved['token']


@pytest.mark.parametrize(('change','code'), [
    ({'confirm_emergency_stop_abort': False},
        'EMERGENCY_STOP_ABORT_CONFIRMATION_REQUIRED'),
    ({'emergency_stop_check': None}, 'EMERGENCY_STOP_CHECK_INVALID'),
    ({'emergency_stop_check': lambda: False},
        'EMERGENCY_STOP_NOT_ACTIVE'),
    ({'emergency_stop_check': lambda: (_ for _ in ()).throw(RuntimeError())},
        'EMERGENCY_STOP_NOT_ACTIVE'),
    ({'expected_budget_head': 'f' * 64}, 'HEAD_CHANGED'),
])
def test_emergency_stop_abort_denials_preserve_pending_state(
        tmp_path, change, code):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    saved = budget.path.read_bytes()
    options = dict(reconnect_budget=budget,
        expected_budget_head=reserved['head_sha256'], evaluated_at=1001,
        emergency_stop_check=lambda: True,
        confirm_emergency_stop_abort=True)
    options.update(change)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError, match=code):
        subject.abort_pending_reconnect_for_emergency_stop(**options)
    assert budget.path.read_bytes() == saved
    assert budget.inspect()['pending_token'] == reserved['token']


def test_emergency_stop_must_remain_active_through_abort_admission(tmp_path):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    saved = budget.path.read_bytes()
    samples = iter((True, False))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='EMERGENCY_STOP_NOT_ACTIVE'):
        subject.abort_pending_reconnect_for_emergency_stop(
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'], evaluated_at=1001,
            emergency_stop_check=lambda: next(samples),
            confirm_emergency_stop_abort=True)
    assert budget.path.read_bytes() == saved
    assert budget.inspect()['pending_token'] == reserved['token']


@pytest.mark.parametrize('retarget_sample', (1, 2))
def test_emergency_stop_abort_samples_cannot_retarget_budget_store(
        tmp_path, retarget_sample):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original_path = budget.path
    retargeted = tmp_path / f'abort-retargeted-{retarget_sample}.sqlite3'
    samples = []

    def retargeting_stop():
        samples.append(True)
        if len(samples) == retarget_sample:
            budget.path = retargeted
        return True

    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        subject.abort_pending_reconnect_for_emergency_stop(
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            evaluated_at=1001, emergency_stop_check=retargeting_stop,
            confirm_emergency_stop_abort=True)
    assert len(samples) == retarget_sample and not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert state['pending_token'] == reserved['token']
    assert state['last_outcome'] is None


def test_emergency_stop_abort_result_cannot_retarget_budget_store(
        tmp_path, monkeypatch):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    original_path = budget.path
    original_finish = budget.finish
    retargeted = tmp_path / 'abort-retargeted-result.sqlite3'

    def retarget_after_finish(*args, **kwargs):
        retained = original_finish(*args, **kwargs)
        budget.path = retargeted
        return retained

    monkeypatch.setattr(budget, 'finish', retarget_after_finish)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        subject.abort_pending_reconnect_for_emergency_stop(
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            evaluated_at=1001, emergency_stop_check=lambda: True,
            confirm_emergency_stop_abort=True)
    assert not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert state['pending_token'] is None and state['review_required']
    assert state['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE'


def test_emergency_stop_abort_cannot_create_or_close_an_absent_episode(tmp_path):
    _, budget = stores(tmp_path)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='PENDING_RECONNECT_MISSING'):
        subject.abort_pending_reconnect_for_emergency_stop(
            reconnect_budget=budget, expected_budget_head=ZERO,
            evaluated_at=1000, emergency_stop_check=lambda: True,
            confirm_emergency_stop_abort=True)
    assert not budget.path.exists()


def waiting_retry(tmp_path):
    _, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    state = budget.finish(reserved['token'], evaluated_at=1000,
        outcome='RETRY_REQUIRED',
        detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
        emergency_stop_check=STOP_CLEAR)
    return budget, reserved, state


def test_emergency_stop_closes_waiting_retry_without_new_attempt(tmp_path):
    budget, _, waiting = waiting_retry(tmp_path)
    samples = []
    result = subject.close_waiting_reconnect_for_emergency_stop(
        reconnect_budget=budget,
        expected_budget_head=waiting['head_sha256'], evaluated_at=1000.5,
        emergency_stop_check=lambda: samples.append(True) or True,
        confirm_emergency_stop_close=True)
    state = budget.inspect()
    assert len(samples) == 2
    assert result['waiting_retry_closed'] and not result['duplicate_close']
    assert not result['reconnect_attempt_reserved']
    assert not result['reconnect_attempt_consumed']
    assert not result['provider_request_performed']
    assert not result['credential_access_performed']
    assert not result['cursor_read_performed']
    assert not result['cursor_write_performed']
    assert state['attempts'] == 1 and state['pending_token'] is None
    assert state['review_required'] and not state['completed']
    assert state['next_allowed_at'] == 0
    assert state['last_outcome'] == 'REVIEW_REQUIRED'
    assert state['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE'
    assert state['emergency_stop_prior_head_sha256'] == waiting['head_sha256']
    assert all(result[flag] is False for flag in subject.FLAGS)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='EPISODE_CLOSED'):
        budget.begin(evaluated_at=9999, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED',
            expected_head=state['head_sha256'],
            emergency_stop_check=STOP_CLEAR,
            confirm_reconnect_attempt=True)


def test_emergency_stop_waiting_close_lost_ack_replay_is_idempotent(tmp_path):
    budget, _, waiting = waiting_retry(tmp_path)
    options = dict(reconnect_budget=budget,
        expected_budget_head=waiting['head_sha256'], evaluated_at=1000.5,
        emergency_stop_check=lambda: True,
        confirm_emergency_stop_close=True)
    first = subject.close_waiting_reconnect_for_emergency_stop(**options)
    saved = budget.path.read_bytes()
    options['evaluated_at'] = 1001
    replay = subject.close_waiting_reconnect_for_emergency_stop(**options)
    assert replay['duplicate_close']
    assert replay['reconnect_budget_head_sha256'] == \
        first['reconnect_budget_head_sha256']
    assert budget.path.read_bytes() == saved


def test_emergency_stop_waiting_close_recovers_malformed_acknowledgement(
        tmp_path, monkeypatch):
    budget, _, waiting = waiting_retry(tmp_path)
    original = budget.close_waiting_retry_for_emergency_stop

    def altered_acknowledgement(**kwargs):
        retained, duplicate = original(**kwargs)
        return dict(retained, head_sha256='f' * 64), duplicate

    monkeypatch.setattr(budget, 'close_waiting_retry_for_emergency_stop',
        altered_acknowledgement)
    result = subject.close_waiting_reconnect_for_emergency_stop(
        reconnect_budget=budget,
        expected_budget_head=waiting['head_sha256'],
        evaluated_at=1000.5, emergency_stop_check=lambda: True,
        confirm_emergency_stop_close=True)
    state = budget.inspect()
    assert result['waiting_retry_closed'] and not result['duplicate_close']
    assert result['reconnect_budget_head_sha256'] == state['head_sha256']
    assert state['review_required'] and state['pending_token'] is None
    assert state['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE'


@pytest.mark.parametrize('domain_error', (False, True))
def test_emergency_stop_waiting_close_recovers_lost_acknowledgement(
        tmp_path, monkeypatch, domain_error):
    budget, _, waiting = waiting_retry(tmp_path)
    original = budget.close_waiting_retry_for_emergency_stop

    def lost_acknowledgement(**kwargs):
        original(**kwargs)
        if domain_error:
            subject._fail('EMERGENCY_STOP_CLOSE_UNCERTAIN')
        raise RuntimeError('private acknowledgement channel')

    monkeypatch.setattr(budget, 'close_waiting_retry_for_emergency_stop',
        lost_acknowledgement)
    result = subject.close_waiting_reconnect_for_emergency_stop(
        reconnect_budget=budget,
        expected_budget_head=waiting['head_sha256'], evaluated_at=1000.5,
        emergency_stop_check=lambda: True,
        confirm_emergency_stop_close=True)
    state = budget.inspect()
    assert result['waiting_retry_closed'] and not result['duplicate_close']
    assert result['reconnect_budget_head_sha256'] == state['head_sha256']
    assert state['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE'


@pytest.mark.parametrize(('change','code'), [
    ({'confirm_emergency_stop_close': False},
        'EMERGENCY_STOP_CLOSE_CONFIRMATION_REQUIRED'),
    ({'emergency_stop_check': None}, 'EMERGENCY_STOP_CHECK_INVALID'),
    ({'emergency_stop_check': lambda: False},
        'EMERGENCY_STOP_NOT_ACTIVE'),
    ({'emergency_stop_check': lambda: (_ for _ in ()).throw(RuntimeError())},
        'EMERGENCY_STOP_NOT_ACTIVE'),
    ({'expected_budget_head': 'f' * 64}, 'HEAD_CHANGED'),
])
def test_emergency_stop_waiting_close_denials_preserve_backoff(
        tmp_path, change, code):
    budget, _, waiting = waiting_retry(tmp_path)
    saved = budget.path.read_bytes()
    options = dict(reconnect_budget=budget,
        expected_budget_head=waiting['head_sha256'], evaluated_at=1000.5,
        emergency_stop_check=lambda: True,
        confirm_emergency_stop_close=True)
    options.update(change)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError, match=code):
        subject.close_waiting_reconnect_for_emergency_stop(**options)
    assert budget.path.read_bytes() == saved
    state = budget.inspect()
    assert state['last_outcome'] == 'RETRY_REQUIRED'
    assert state['next_allowed_at'] == 1001


def test_emergency_stop_waiting_close_requires_stable_active_sample(tmp_path):
    budget, _, waiting = waiting_retry(tmp_path)
    saved = budget.path.read_bytes()
    samples = iter((True, False))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='EMERGENCY_STOP_NOT_ACTIVE'):
        subject.close_waiting_reconnect_for_emergency_stop(
            reconnect_budget=budget,
            expected_budget_head=waiting['head_sha256'],
            evaluated_at=1000.5,
            emergency_stop_check=lambda: next(samples),
            confirm_emergency_stop_close=True)
    assert budget.path.read_bytes() == saved
    assert budget.inspect()['last_outcome'] == 'RETRY_REQUIRED'


@pytest.mark.parametrize('retarget_sample', (1, 2))
def test_emergency_stop_waiting_close_samples_cannot_retarget_budget_store(
        tmp_path, retarget_sample):
    budget, _, waiting = waiting_retry(tmp_path)
    original_path = budget.path
    retargeted = tmp_path / \
        f'waiting-close-retargeted-{retarget_sample}.sqlite3'
    samples = []

    def retargeting_stop():
        samples.append(True)
        if len(samples) == retarget_sample:
            budget.path = retargeted
        return True

    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        subject.close_waiting_reconnect_for_emergency_stop(
            reconnect_budget=budget,
            expected_budget_head=waiting['head_sha256'],
            evaluated_at=1000.5, emergency_stop_check=retargeting_stop,
            confirm_emergency_stop_close=True)
    assert len(samples) == retarget_sample and not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert state['head_sha256'] == waiting['head_sha256']
    assert state['last_outcome'] == 'RETRY_REQUIRED'
    assert not state['review_required']


def test_emergency_stop_waiting_close_commit_cannot_retarget_budget_store(
        tmp_path, monkeypatch):
    budget, _, waiting = waiting_retry(tmp_path)
    original_path = budget.path
    original_insert = budget._insert
    retargeted = tmp_path / 'waiting-close-retargeted-commit.sqlite3'

    def retarget_after_insert(*args, **kwargs):
        retained = original_insert(*args, **kwargs)
        budget.path = retargeted
        return retained

    monkeypatch.setattr(budget, '_insert', retarget_after_insert)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        subject.close_waiting_reconnect_for_emergency_stop(
            reconnect_budget=budget,
            expected_budget_head=waiting['head_sha256'],
            evaluated_at=1000.5, emergency_stop_check=lambda: True,
            confirm_emergency_stop_close=True)
    assert not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_path, ACCOUNT).inspect()
    assert state['review_required'] and state['pending_token'] is None
    assert state['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE'


def test_emergency_stop_waiting_close_rejects_pending_or_absent_episode(
        tmp_path):
    _, pending = stores(tmp_path)
    reserved = pending.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    saved = pending.path.read_bytes()
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='WAITING_RETRY_MISSING'):
        subject.close_waiting_reconnect_for_emergency_stop(
            reconnect_budget=pending,
            expected_budget_head=reserved['head_sha256'], evaluated_at=1000,
            emergency_stop_check=lambda: True,
            confirm_emergency_stop_close=True)
    assert pending.path.read_bytes() == saved
    absent = subject.ActivitySSEReconnectBudget(
        tmp_path / 'absent.sqlite3', ACCOUNT)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='WAITING_RETRY_MISSING'):
        subject.close_waiting_reconnect_for_emergency_stop(
            reconnect_budget=absent, expected_budget_head=ZERO,
            evaluated_at=1000, emergency_stop_check=lambda: True,
            confirm_emergency_stop_close=True)
    assert not absent.path.exists()


def committed_pending_checkpoint(tmp_path,
        reservation_token=USE_RESERVED_TOKEN, transport_bound=True):
    initial, raw = segments()
    cursor, budget = stores(tmp_path)
    reserved = budget.begin(evaluated_at=1000,
        expected_cursor_head=ZERO, reconnect_reason='CONNECTION_DROPPED',
        expected_head=ZERO, emergency_stop_check=STOP_CLEAR,
        confirm_reconnect_attempt=True)
    token = (reserved['token'] if reservation_token is USE_RESERVED_TOKEN
        else reservation_token)
    opener = Opener([raw])
    if not transport_bound:
        original_checkpoint = cursor.checkpoint

        def legacy_checkpoint(*args, **kwargs):
            kwargs.pop('transport_input_sha256', None)
            return original_checkpoint(*args, **kwargs)

        cursor.checkpoint = legacy_checkpoint
    try:
        checkpoint = subject.checkpoint.collect_and_checkpoint_once(
            KEY, SECRET, expected_account_id=ACCOUNT, initial_events=initial,
            reconnect_reason='CONNECTION_DROPPED', cursor_store=cursor,
            expected_cursor_head=ZERO, confirm_read_only_paper=True,
            confirm_cursor_checkpoint=True, opener=opener,
            wall_clock=lambda: 1000, elapsed_clock=lambda: 50,
            permission_check=lambda: True,
            emergency_stop_check=lambda: False,
            credential_check=lambda: True,
            reconnect_reservation_token=token)
    except subject.checkpoint.ActivitySSECheckpointError as error:
        if (transport_bound or str(error) !=
                'ALPACA_ACTIVITY_SSE_CHECKPOINT_'
                'CURSOR_STORE_ACKNOWLEDGEMENT_UNCERTAIN'):
            raise
        # The exact coordinator correctly refuses the legacy receipt, while
        # the deliberately committed legacy row remains available to prove
        # that later recovery and reconciliation also reject it.
        binding = cursor.latest_checkpoint_binding()
        checkpoint = dict(
            checkpoint_head_sha256=binding['head_sha256'],
            transport_input_bound=binding['transport_input_bound'])
    return cursor, budget, reserved, checkpoint, opener


@pytest.mark.parametrize(('reader_name', 'failed_read'), (
    ('cursor', 1), ('cursor', 2), ('budget', 1), ('budget', 2)))
@pytest.mark.parametrize('changed_store', ('cursor', 'budget'))
def test_pending_checkpoint_failed_replay_rechecks_settled_files(
        tmp_path, monkeypatch, reader_name, failed_read, changed_store):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    checkpoint_binding = cursor.latest_checkpoint_binding()
    cursor_bytes = cursor.path.read_bytes()
    budget_bytes = budget.path.read_bytes()
    original_cursor_reader = subject._validated_checkpoint_binding
    original_budget_reader = subject._budget_state_for_attempt
    changed_path = cursor.path if changed_store == 'cursor' else budget.path
    reads = 0

    def rewrite_then_fail():
        with changed_path.open('r+b') as stream:
            stream.seek(60)
            stream.write((1).to_bytes(4, 'big'))
            stream.flush()
        raise RuntimeError('private failed pending replay')

    def cursor_reader(*args, **kwargs):
        nonlocal reads
        reads += 1
        if reads == failed_read:
            rewrite_then_fail()
        return original_cursor_reader(*args, **kwargs)

    def budget_reader(*args, **kwargs):
        nonlocal reads
        reads += 1
        if reads == failed_read:
            rewrite_then_fail()
        return original_budget_reader(*args, **kwargs)

    monkeypatch.setattr(subject,
        ('_validated_checkpoint_binding' if reader_name == 'cursor'
            else '_budget_state_for_attempt'),
        cursor_reader if reader_name == 'cursor' else budget_reader)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        subject._bind_pending_checkpoint_files(cursor, budget,
            journal_paths=subject.check_path_set((cursor.path, budget.path),
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_'),
            file_prefix='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_',
            require_store_bindings=lambda: None,
            checkpoint_binding=checkpoint_binding,
            token=reserved['token'], attempt=1,
            expected_cursor_head=ZERO, expected_budget_head=ZERO,
            evaluated_at=1000, reconnect_reason='CONNECTION_DROPPED')
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'
    assert 'private' not in str(raised.value)
    assert reads == failed_read and len(opener.requests) == 1
    cursor.path.write_bytes(cursor_bytes)
    budget.path.write_bytes(budget_bytes)
    state = budget.inspect()
    assert state['pending_token'] == reserved['token']
    assert not state['completed'] and not state['review_required']


def test_current_attempt_recovery_rejects_legacy_transport_unbound_checkpoint(
        tmp_path):
    cursor, _, reserved, checkpoint, _ = committed_pending_checkpoint(
        tmp_path, transport_bound=False)
    assert not checkpoint['transport_input_bound']
    assert not cursor.latest_checkpoint_binding()['transport_input_bound']
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CHECKPOINT_STATE_UNCERTAIN'):
        subject._recover_checkpoint_binding_for_attempt(cursor,
            token=reserved['token'], expected_cursor_head=ZERO)


def test_reconciliation_rejects_legacy_transport_unbound_checkpoint(tmp_path):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path, transport_bound=False)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CHECKPOINT_BINDING_DISAGREEMENT'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['pending_token'] == state['head_sha256']
    assert state['last_outcome'] is None and not state['completed']


def test_exact_bound_checkpoint_recovers_pending_result_without_network(tmp_path):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    assert budget.inspect()['pending_token'] == reserved['token']
    result = subject.reconcile_pending_checkpoint(cursor_store=
        ActivitySSECursorStore(cursor.path, ACCOUNT),
        reconnect_budget=subject.ActivitySSEReconnectBudget(
            budget.path, ACCOUNT), expected_budget_head=reserved['head_sha256'],
        expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
        evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    state = budget.inspect()
    assert len(opener.requests) == 1
    assert result['pending_checkpoint_reconciled']
    assert not result['provider_request_performed']
    assert not result['automatic_retry']
    assert state['completed'] and state['pending_token'] is None
    assert state['checkpoint_head_sha256'] == checkpoint['checkpoint_head_sha256']
    assert all(result[flag] is False for flag in subject.FLAGS)
    replay = subject.reconcile_pending_checkpoint(cursor_store=
        ActivitySSECursorStore(cursor.path, ACCOUNT),
        reconnect_budget=subject.ActivitySSEReconnectBudget(
            budget.path, ACCOUNT), expected_budget_head=reserved['head_sha256'],
        expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
        evaluated_at=1002, confirm_checkpoint_reconciliation=True)
    assert replay['duplicate_recovery']
    assert replay['reconnect_budget_head_sha256'] == state['head_sha256']
    assert len(opener.requests) == 1


def test_reconciliation_initial_budget_read_cannot_retarget_cursor_store(
        tmp_path, monkeypatch):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original_cursor_path = cursor.path
    original_inspect = budget.inspect
    retargeted = tmp_path / 'recovery-retargeted-cursor.sqlite3'

    def retarget_after_budget_read():
        retained = original_inspect()
        cursor.path = retargeted
        return retained

    monkeypatch.setattr(budget, 'inspect', retarget_after_budget_read)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1 and not retargeted.exists()
    assert ActivitySSECursorStore(
        original_cursor_path, ACCOUNT).inspect()['initialized']
    state = original_inspect()
    assert state['pending_token'] == reserved['token']
    assert state['last_outcome'] is None


def test_reconciliation_cursor_read_cannot_retarget_budget_store(
        tmp_path, monkeypatch):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original_budget_path = budget.path
    original_binding = cursor.latest_checkpoint_binding
    retargeted = tmp_path / 'recovery-retargeted-budget.sqlite3'

    def retarget_after_cursor_read():
        retained = original_binding()
        budget.path = retargeted
        return retained

    monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
        retarget_after_cursor_read)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1 and not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_budget_path, ACCOUNT).inspect()
    assert state['pending_token'] == reserved['token']
    assert state['last_outcome'] is None


@pytest.mark.parametrize('store_name', ('cursor', 'budget'))
def test_reconciliation_result_cannot_retarget_store_before_stability(
        tmp_path, monkeypatch, store_name):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original_cursor_path = cursor.path
    original_budget_path = budget.path
    original_finish = budget.finish
    retargeted = tmp_path / f'recovery-result-{store_name}.sqlite3'

    def retarget_after_finish(*args, **kwargs):
        retained = original_finish(*args, **kwargs)
        setattr(cursor if store_name == 'cursor' else budget,
            'path', retargeted)
        return retained

    monkeypatch.setattr(budget, 'finish', retarget_after_finish)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1 and not retargeted.exists()
    assert ActivitySSECursorStore(
        original_cursor_path, ACCOUNT).inspect()['initialized']
    state = subject.ActivitySSEReconnectBudget(
        original_budget_path, ACCOUNT).inspect()
    assert state['completed'] and state['pending_token'] is None
    assert state['last_outcome'] == 'CHECKPOINT_COMMITTED'


def test_reconciliation_lost_ack_cannot_retarget_before_recovery_read(
        tmp_path, monkeypatch):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original_budget_path = budget.path
    original_finish = budget.finish
    retargeted = tmp_path / 'recovery-lost-ack-retargeted.sqlite3'

    def lost_ack_after_retarget(*args, **kwargs):
        original_finish(*args, **kwargs)
        budget.path = retargeted
        raise RuntimeError('private lost acknowledgement')

    monkeypatch.setattr(budget, 'finish', lost_ack_after_retarget)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1 and not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_budget_path, ACCOUNT).inspect()
    assert state['completed'] and state['pending_token'] is None


def test_reconciliation_final_cursor_read_cannot_retarget_budget_store(
        tmp_path, monkeypatch):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original_budget_path = budget.path
    original_binding = cursor.latest_checkpoint_binding
    retargeted = tmp_path / 'recovery-final-budget.sqlite3'
    samples = []

    def retarget_on_final_cursor_read():
        retained = original_binding()
        samples.append(True)
        if len(samples) == 2:
            budget.path = retargeted
        return retained

    monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
        retarget_on_final_cursor_read)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert samples == [True, True]
    assert len(opener.requests) == 1 and not retargeted.exists()
    state = subject.ActivitySSEReconnectBudget(
        original_budget_path, ACCOUNT).inspect()
    assert state['completed'] and state['pending_token'] is None


def test_reconciliation_final_budget_read_cannot_retarget_cursor_store(
        tmp_path, monkeypatch):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original_cursor_path = cursor.path
    original_inspect = budget.inspect
    retargeted = tmp_path / 'recovery-final-cursor.sqlite3'
    samples = []

    def retarget_on_final_budget_read():
        retained = original_inspect()
        samples.append(True)
        if len(samples) == 3:
            cursor.path = retargeted
        return retained

    monkeypatch.setattr(budget, 'inspect', retarget_on_final_budget_read)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='STORE_BINDING_CHANGED'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert samples == [True, True, True]
    assert len(opener.requests) == 1 and not retargeted.exists()
    assert ActivitySSECursorStore(
        original_cursor_path, ACCOUNT).inspect()['initialized']
    assert original_inspect()['completed']


def test_reconciliation_recovers_exact_lost_result_acknowledgement(
        tmp_path, monkeypatch):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original = budget.finish

    def lost_ack(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError('private lost acknowledgement')

    monkeypatch.setattr(budget, 'finish', lost_ack)
    result = subject.reconcile_pending_checkpoint(cursor_store=cursor,
        reconnect_budget=budget,
        expected_budget_head=reserved['head_sha256'],
        expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
        evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    assert result['pending_checkpoint_reconciled']
    assert result['result_acknowledgement_recovered']
    assert not result['duplicate_recovery']
    assert budget.inspect()['completed']


def test_reconciliation_does_not_recover_authoritative_typed_result_denial(
        tmp_path, monkeypatch):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original = budget.finish

    def denied_after_commit(*args, **kwargs):
        original(*args, **kwargs)
        subject._fail('CONFIRMATION_REQUIRED')

    monkeypatch.setattr(budget, 'finish', denied_after_commit)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CONFIRMATION_REQUIRED'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    assert budget.inspect()['completed']


def test_reconciliation_lost_ack_inspection_failure_is_sanitized(
        tmp_path, monkeypatch):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original_finish = budget.finish
    original_inspect = budget.inspect
    committed = False

    def lost_ack(*args, **kwargs):
        nonlocal committed
        original_finish(*args, **kwargs)
        committed = True
        raise RuntimeError('private lost acknowledgement')

    def failed_recovery_inspect():
        if committed:
            raise RuntimeError('private recovery inspection detail')
        return original_inspect()

    monkeypatch.setattr(budget, 'finish', lost_ack)
    monkeypatch.setattr(budget, 'inspect', failed_recovery_inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RECOVERY_RESULT_UNCERTAIN'
    assert 'private' not in str(raised.value)
    assert len(opener.requests) == 1
    assert original_inspect()['completed']


def test_reconciliation_final_result_inspection_failure_is_sanitized(
        tmp_path, monkeypatch):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original_finish = budget.finish
    original_inspect = budget.inspect
    committed = False

    def finish(*args, **kwargs):
        nonlocal committed
        result = original_finish(*args, **kwargs)
        committed = True
        return result

    def failed_stable_inspect():
        if committed:
            raise RuntimeError('private stable inspection detail')
        return original_inspect()

    monkeypatch.setattr(budget, 'finish', finish)
    monkeypatch.setattr(budget, 'inspect', failed_stable_inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RECOVERY_RESULT_UNCERTAIN'
    assert 'private' not in str(raised.value)
    assert len(opener.requests) == 1
    assert original_inspect()['completed']


@pytest.mark.parametrize('malformed', (None, {}, [], {'head_sha256': None}))
def test_reconciliation_lost_ack_malformed_result_view_fails_closed(
        tmp_path, monkeypatch, malformed):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original_finish = budget.finish
    original_inspect = budget.inspect
    committed = False

    def lost_ack(*args, **kwargs):
        nonlocal committed
        original_finish(*args, **kwargs)
        committed = True
        raise RuntimeError('private lost acknowledgement')

    def malformed_recovery_inspect():
        return malformed if committed else original_inspect()

    monkeypatch.setattr(budget, 'finish', lost_ack)
    monkeypatch.setattr(budget, 'inspect', malformed_recovery_inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RECOVERY_RESULT_UNCERTAIN'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    assert original_inspect()['completed']


def test_reconciliation_rejects_uncommitted_result_acknowledgement_failure(
        tmp_path, monkeypatch):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    saved = budget.path.read_bytes()
    monkeypatch.setattr(budget, 'finish',
        lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError('private uncommitted failure')))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RECOVERY_RESULT_UNCERTAIN'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    assert budget.path.read_bytes() == saved
    assert budget.inspect()['pending_token'] == reserved['token']


def test_reconciliation_initial_budget_inspection_failure_is_sanitized(
        tmp_path, monkeypatch):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    saved = budget.path.read_bytes()
    original_inspect = budget.inspect
    monkeypatch.setattr(budget, 'inspect',
        lambda: (_ for _ in ()).throw(
            RuntimeError('private initial inspection detail')))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_RECOVERY_STATE_UNCERTAIN'
    assert 'private' not in str(raised.value)
    assert len(opener.requests) == 1
    assert budget.path.read_bytes() == saved
    assert original_inspect()['pending_token'] == reserved['token']


@pytest.mark.parametrize('changed_store', ('cursor', 'budget'))
def test_reconciliation_failed_budget_read_rechecks_entry_files(tmp_path,
        monkeypatch, changed_store):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    cursor_bytes = cursor.path.read_bytes()
    budget_bytes = budget.path.read_bytes()
    original_inspect = budget.inspect
    changed_path = cursor.path if changed_store == 'cursor' else budget.path

    def rewrite_then_fail():
        with changed_path.open('r+b') as stream:
            stream.seek(60)
            stream.write((1).to_bytes(4, 'big'))
            stream.flush()
        raise RuntimeError('private failed budget read')

    monkeypatch.setattr(budget, 'inspect', rewrite_then_fail)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    cursor.path.write_bytes(cursor_bytes)
    budget.path.write_bytes(budget_bytes)
    state = original_inspect()
    assert state['pending_token'] == reserved['token']
    assert not state['completed'] and not state['review_required']


@pytest.mark.parametrize('malformed', (None, {}, [], {'head_sha256': None}))
def test_reconciliation_malformed_initial_budget_view_fails_closed(
        tmp_path, monkeypatch, malformed):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    saved = budget.path.read_bytes()
    original_inspect = budget.inspect
    monkeypatch.setattr(budget, 'inspect', lambda: malformed)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RECOVERY_STATE_UNCERTAIN'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    assert budget.path.read_bytes() == saved
    assert original_inspect()['pending_token'] == reserved['token']


@pytest.mark.parametrize('field', subject.FLAGS)
def test_reconciliation_budget_view_cannot_promote_authority(tmp_path,
        monkeypatch, field):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    saved = budget.path.read_bytes()
    original = budget.inspect
    monkeypatch.setattr(budget, 'inspect',
        lambda: {**original(), field: True})
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RECOVERY_STATE_UNCERTAIN'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    assert budget.path.read_bytes() == saved
    assert original()['pending_token'] == reserved['token']


@pytest.mark.parametrize('field', (
    'mode', 'status', 'account_sha256', 'max_attempts',
    'backoff_seconds', 'last_reconnect_reason'))
def test_reconciliation_budget_view_rejects_type_confusion(tmp_path,
        monkeypatch, field):
    class EqualText(str):
        pass

    class EqualInt(int):
        pass

    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    saved = budget.path.read_bytes()
    original = budget.inspect

    def type_confused_view():
        retained = original()
        value = retained[field]
        if field == 'max_attempts':
            value = EqualInt(value)
        elif field == 'backoff_seconds':
            value = tuple(EqualInt(item) for item in value)
        else:
            value = EqualText(value)
        return {**retained, field: value}

    monkeypatch.setattr(budget, 'inspect', type_confused_view)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RECOVERY_STATE_UNCERTAIN'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    assert budget.path.read_bytes() == saved
    assert original()['pending_token'] == reserved['token']


@pytest.mark.parametrize('kind', ('mapping_subclass', 'extra_field',
    'promoted_authority'))
def test_reconciliation_recovers_noncanonical_budget_result_acknowledgement(
        tmp_path, monkeypatch, kind):
    class BudgetMapping(dict):
        pass

    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original_finish = budget.finish
    original_inspect = budget.inspect

    def altered_finish(*args, **kwargs):
        value = original_finish(*args, **kwargs)
        if kind == 'mapping_subclass':
            return BudgetMapping(value)
        if kind == 'extra_field':
            return {**value, 'private_extension': False}
        return {**value, 'release_approved': True}

    monkeypatch.setattr(budget, 'finish', altered_finish)
    result = subject.reconcile_pending_checkpoint(cursor_store=cursor,
        reconnect_budget=budget,
        expected_budget_head=reserved['head_sha256'],
        expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
        evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    assert result['result_acknowledgement_recovered']
    assert not result['provider_request_performed']
    state = original_inspect()
    assert state['completed'] and state['pending_token'] is None


def test_reconciliation_cursor_binding_failure_is_sanitized(
        tmp_path, monkeypatch):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    saved = budget.path.read_bytes()
    monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
        lambda: (_ for _ in ()).throw(
            RuntimeError('private cursor binding detail')))
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_CURSOR_BINDING_REVIEW_FAILED'
    assert 'private' not in str(raised.value)
    assert len(opener.requests) == 1
    assert budget.path.read_bytes() == saved


@pytest.mark.parametrize('changed_store', ('cursor', 'budget'))
def test_reconciliation_failed_cursor_read_rechecks_entry_files(tmp_path,
        monkeypatch, changed_store):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    cursor_bytes = cursor.path.read_bytes()
    budget_bytes = budget.path.read_bytes()
    original_inspect = budget.inspect
    changed_path = cursor.path if changed_store == 'cursor' else budget.path

    def rewrite_then_fail():
        with changed_path.open('r+b') as stream:
            stream.seek(60)
            stream.write((1).to_bytes(4, 'big'))
            stream.flush()
        raise RuntimeError('private failed cursor read')

    monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
        rewrite_then_fail)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    cursor.path.write_bytes(cursor_bytes)
    budget.path.write_bytes(budget_bytes)
    state = original_inspect()
    assert state['pending_token'] == reserved['token']
    assert not state['completed'] and not state['review_required']


@pytest.mark.parametrize(('reader_name', 'failed_read'), (
    ('cursor', 2), ('cursor', 3), ('budget', 1), ('budget', 2)))
@pytest.mark.parametrize('changed_store', ('cursor', 'budget'))
def test_reconciliation_failed_post_result_read_rechecks_settled_files(
        tmp_path, monkeypatch, reader_name, failed_read, changed_store):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original_cursor_binding = cursor.latest_checkpoint_binding
    original_budget_inspect = budget.inspect
    original_result_inspect = subject._inspect_after_result_error
    changed_path = cursor.path if changed_store == 'cursor' else budget.path
    retained_bytes = []
    reads = 0

    def fail_changed_read():
        nonlocal reads
        reads += 1
        if reads == failed_read:
            retained_bytes.append(changed_path.read_bytes())
            with changed_path.open('r+b') as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
                stream.flush()
            raise RuntimeError('private failed post-result read')
        return original_cursor_binding()

    def fail_changed_result_inspect(reconnect_budget, code):
        nonlocal reads
        reads += 1
        if reads == failed_read:
            retained_bytes.append(changed_path.read_bytes())
            with changed_path.open('r+b') as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
                stream.flush()
            raise RuntimeError('private failed post-result read')
        return original_result_inspect(reconnect_budget, code)

    if reader_name == 'cursor':
        monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
            fail_changed_read)
    else:
        monkeypatch.setattr(subject, '_inspect_after_result_error',
            fail_changed_result_inspect)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError) as raised:
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert str(raised.value) == \
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'
    assert 'private' not in str(raised.value)
    assert reads == failed_read and len(opener.requests) == 1
    assert len(retained_bytes) == 1
    changed_path.write_bytes(retained_bytes[0])
    state = original_budget_inspect()
    assert state['completed'] and state['pending_token'] is None
    assert state['last_outcome'] == 'CHECKPOINT_COMMITTED'


@pytest.mark.parametrize('malformed', (None, {}, [], {'head_sha256': None}))
def test_reconciliation_malformed_cursor_binding_fails_closed(
        tmp_path, monkeypatch, malformed):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    saved = budget.path.read_bytes()
    monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
        lambda: malformed)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CURSOR_BINDING_REVIEW_FAILED'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    assert budget.path.read_bytes() == saved


@pytest.mark.parametrize('field', subject.FLAGS)
def test_reconciliation_binding_cannot_promote_authority(tmp_path,
        monkeypatch, field):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    saved = budget.path.read_bytes()
    original = cursor.latest_checkpoint_binding
    monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
        lambda: {**original(), field: True})
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CURSOR_BINDING_REVIEW_FAILED'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    assert budget.path.read_bytes() == saved


@pytest.mark.parametrize('field', ('mode', 'status', 'account_sha256'))
def test_reconciliation_binding_rejects_type_confused_text(tmp_path,
        monkeypatch, field):
    class EqualText(str):
        pass

    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    saved = budget.path.read_bytes()
    original = cursor.latest_checkpoint_binding

    def type_confused_binding():
        retained = original()
        return {**retained, field: EqualText(retained[field])}

    monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
        type_confused_binding)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='CURSOR_BINDING_REVIEW_FAILED'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    assert budget.path.read_bytes() == saved


def test_reconciliation_post_result_binding_rejects_custom_equality(
        tmp_path, monkeypatch):
    class EqualMapping(dict):
        def __eq__(self, other): return True
        def __ne__(self, other): return False

    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    original = cursor.latest_checkpoint_binding
    samples = []

    def forged_stability_view():
        samples.append(True)
        retained = original()
        return retained if len(samples) == 1 else EqualMapping(retained)

    monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
        forged_stability_view)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='RECOVERY_RESULT_UNCERTAIN'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert samples == [True, True] and len(opener.requests) == 1
    state = budget.inspect()
    assert state['completed'] and state['pending_token'] is None


def test_reconciliation_budget_rewrite_before_cursor_binding_fails_closed(
        tmp_path, monkeypatch):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    saved = budget.path.read_bytes()
    original = cursor.latest_checkpoint_binding

    def rewrite_budget_before_binding_return():
        retained = original()
        with budget.path.open('r+b') as stream:
            stream.seek(60)
            stream.write((1).to_bytes(4, 'big'))
            stream.flush()
        return retained

    monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
        rewrite_budget_before_binding_return)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    budget.path.write_bytes(saved)
    state = budget.inspect()
    assert state['pending_token'] == reserved['token']
    assert not state['completed'] and not state['review_required']


@pytest.mark.parametrize('store_name', ('cursor', 'budget'))
def test_reconciliation_final_same_inode_rewrite_withholds_acknowledgement(
        tmp_path, monkeypatch, store_name):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path)
    options = dict(cursor_store=cursor, reconnect_budget=budget,
        expected_budget_head=reserved['head_sha256'],
        expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
        evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    if store_name == 'cursor':
        original = cursor.latest_checkpoint_binding
        inspections = 0

        def rewrite_before_final_replay():
            nonlocal inspections
            inspections += 1
            if inspections == 3:
                with cursor.path.open('r+b') as stream:
                    stream.seek(60)
                    stream.write((1).to_bytes(4, 'big'))
                    stream.flush()
            return original()

        monkeypatch.setattr(cursor, 'latest_checkpoint_binding',
            rewrite_before_final_replay)
    else:
        original = subject._inspect_after_result_error
        inspections = 0

        def rewrite_before_final_replay(reconnect_budget, code):
            nonlocal inspections
            inspections += 1
            if inspections == 2:
                with budget.path.open('r+b') as stream:
                    stream.seek(60)
                    stream.write((1).to_bytes(4, 'big'))
                    stream.flush()
            return original(reconnect_budget, code)

        monkeypatch.setattr(subject, '_inspect_after_result_error',
            rewrite_before_final_replay)
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_FILE_SET_CHANGED'):
        subject.reconcile_pending_checkpoint(**options)
    assert len(opener.requests) == 1
    state = budget.inspect()
    assert state['completed'] and state['pending_token'] is None
    monkeypatch.undo()
    replay = subject.reconcile_pending_checkpoint(**dict(options,
        evaluated_at=1002))
    assert replay['duplicate_recovery']
    assert replay['reconnect_budget_head_sha256'] == state['head_sha256']


@pytest.mark.parametrize(('token','code'), [
    ('b' * 64, 'CHECKPOINT_BINDING_DISAGREEMENT'),
    (None, 'CHECKPOINT_BINDING_DISAGREEMENT'),
])
def test_unbound_or_foreign_checkpoint_cannot_close_pending_budget(
        tmp_path, token, code):
    cursor, budget, reserved, checkpoint, opener = \
        committed_pending_checkpoint(tmp_path,
            reservation_token=token)
    saved = budget.path.read_bytes()
    with pytest.raises(subject.ActivitySSEReconnectBudgetError, match=code):
        subject.reconcile_pending_checkpoint(cursor_store=cursor,
            reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
    assert len(opener.requests) == 1
    assert budget.path.read_bytes() == saved
    assert budget.inspect()['pending_token'] == reserved['token']


def test_reconciliation_confirmation_and_heads_fail_before_budget_mutation(tmp_path):
    cursor, budget, reserved, checkpoint, _ = \
        committed_pending_checkpoint(tmp_path)
    saved = budget.path.read_bytes()
    for changes, code in (
            ({'confirm_checkpoint_reconciliation': False},
                'RECONCILIATION_CONFIRMATION_REQUIRED'),
            ({'expected_budget_head': 'f' * 64}, 'HEAD_CHANGED'),
            ({'expected_checkpoint_head': 'f' * 64},
                'CHECKPOINT_BINDING_DISAGREEMENT')):
        options = dict(cursor_store=cursor, reconnect_budget=budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=checkpoint['checkpoint_head_sha256'],
            evaluated_at=1001, confirm_checkpoint_reconciliation=True)
        options.update(changes)
        with pytest.raises(subject.ActivitySSEReconnectBudgetError,
                match=code):
            subject.reconcile_pending_checkpoint(**options)
        assert budget.path.read_bytes() == saved


def test_fourth_retryable_failure_closes_for_review_at_fixed_cap(tmp_path):
    cursor, budget = stores(tmp_path)
    for attempt, at in enumerate((1000, 1001, 1003, 1007), start=1):
        opener = Opener([TimeoutError('private')])
        with pytest.raises(ValueError, match='TRANSPORT_UNAVAILABLE'):
            call(tmp_path, opener, at=at, stores=(cursor, budget))
        state = budget.inspect()
        assert len(opener.requests) == 1
        assert state['attempts'] == attempt
        if attempt < subject.MAX_ATTEMPTS:
            assert state['last_outcome'] == 'RETRY_REQUIRED'
            assert state['next_allowed_at'] == at + subject.BACKOFF_SECONDS[attempt - 1]
        else:
            assert state['last_outcome'] == 'REVIEW_REQUIRED'
            assert state['review_required'] and state['next_allowed_at'] == 0
    with pytest.raises(subject.ActivitySSEReconnectBudgetError,
            match='EPISODE_CLOSED'):
        budget.begin(evaluated_at=999999, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED',
            expected_head=state['head_sha256'],
            emergency_stop_check=STOP_CLEAR,
            confirm_reconnect_attempt=True)


def test_account_binding_and_private_values_never_reach_result(tmp_path):
    _, raw = segments()
    result, _, budget = call(tmp_path, Opener([raw]))
    encoded = json.dumps([result, budget.inspect()], sort_keys=True)
    assert all(value not in encoded for value in (
        ACCOUNT, KEY, SECRET, '01K0000', 'fixture_client'))
    assert all(result[flag] is False for flag in subject.FLAGS)
