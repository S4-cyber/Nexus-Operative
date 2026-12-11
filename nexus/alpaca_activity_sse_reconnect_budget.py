"""Durable, caller-driven Activity SSE reconnect attempts.

The budget records one explicit attempt before network I/O and enforces a
small fixed backoff schedule across process restarts.  It never sleeps, loops,
retries automatically, stores credentials, or grants order/funds authority.
"""
from contextlib import closing, contextmanager
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import time

from nexus import alpaca_activity_sse_checkpoint as checkpoint
from nexus.alpaca_activity_sse_cursor_store import (
    FLAGS as CURSOR_FLAGS, MAX_CHECKPOINTS, COMMIT_DURABILITY_UNCERTAIN,
    MAX_DATABASE_BYTES as MAX_CURSOR_DATABASE_BYTES,
    ActivitySSECursorCommitDurabilityError, ActivitySSECursorStore)
from nexus.alpaca_activity_sse_review import ULID
from nexus.alpaca_activity_sse_transport import ActivitySSETransportError
from nexus.alpaca_paper_contract import canonical, sha
from nexus.sqlite_journal_guard import (
    capture_file_fingerprints, capture_file_identities, check_existing,
    check_path_set, committed_main_fingerprint,
    require_file_fingerprints, require_file_identities,
    require_main_connection, sync_committed_main)


SCHEMA = 'nexus.private-alpaca-activity-sse-reconnect-budget.v1'
POLICY = 'nexus.explicit-alpaca-activity-sse-reconnect-budget.v1'
ZERO = '0' * 64
MAX_ATTEMPTS = 4
BACKOFF_SECONDS = (1, 2, 4, 8)
MAX_PROVIDER_RETRY_AFTER = 86400
MAX_RECORD_BYTES = 4096
MAX_DATABASE_BYTES = 1024 * 1024
DB_BUSY_TIMEOUT_MS = 10_000
REASONS = frozenset(('CONNECTION_DROPPED', 'SLOW_CONSUMER',
    'INTERNAL_SERVER_ERROR'))
OUTCOMES = frozenset(('CHECKPOINT_COMMITTED', 'RETRY_REQUIRED',
    'REVIEW_REQUIRED', 'CHECKPOINT_UNCERTAIN'))
RETRYABLE_ERRORS = frozenset((
    'ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
    'ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_FAILED',
    'ALPACA_ACTIVITY_SSE_TRANSPORT_TIME_BUDGET',
    'ALPACA_ACTIVITY_SSE_TRANSPORT_SEGMENT_INCOMPLETE',
    'ALPACA_ACTIVITY_SSE_CHECKPOINT_INTERRUPTED_SEGMENT_INELIGIBLE',
    'ALPACA_ACTIVITY_SSE_TRANSPORT_RATE_LIMITED',
    'ALPACA_ACTIVITY_SSE_TRANSPORT_SERVICE_UNAVAILABLE'))
PROVIDER_DELAY_ERRORS = frozenset((
    'ALPACA_ACTIVITY_SSE_TRANSPORT_RATE_LIMITED',
    'ALPACA_ACTIVITY_SSE_TRANSPORT_SERVICE_UNAVAILABLE'))
FLAGS = ('provider_source_attested', 'stream_delivery_verified',
    'historical_replay_complete', 'native_power_loss_durability_verified',
    'fee_coverage_complete', 'broker_account_reconciled',
    'ready_for_routing', 'live_orders_enabled', 'money_movement_enabled',
    'release_approved')
BUDGET_VIEW_KEYS = frozenset((
    'mode', 'status', 'account_sha256', 'max_attempts', 'backoff_seconds',
    'automatic_retry', 'automatic_sleep', 'head_sha256', 'attempts',
    'pending_token', 'expected_cursor_head_sha256', 'next_allowed_at',
    'last_evaluated_at', 'last_outcome', 'last_detail_code',
    'last_requested_outcome', 'last_requested_detail_code',
    'last_requested_retry_after_seconds', 'last_applied_backoff_seconds',
    'provider_directed_backoff_observed',
    'last_begin_expected_head_sha256', 'last_reconnect_reason',
    'review_required', 'completed', 'checkpoint_head_sha256',
    'checkpoint_receipt_sha256', 'last_attempt_head_sha256',
    'last_result_head_sha256', 'emergency_stop_prior_head_sha256', *FLAGS))
CHECKPOINT_BINDING_FALSE = ('actual_provider_access',
    'actual_vault_access', 'actual_stream_connection', *FLAGS)
CHECKPOINT_ACK_TRUE = ('single_get_attempt', 'single_reconnect_attempt',
    'explicit_read_authorization', 'explicit_checkpoint_authorization',
    'cursor_checkpoint_eligible', 'cursor_written',
    'local_cursor_checkpoint_committed', 'process_restart_recoverable',
    'reconnect_reservation_bound', 'transport_input_bound',
    'complete_review_counts_bound')
CHECKPOINT_ACK_FALSE = ('actual_vault_access', 'automatic_retry',
    'automatic_reconnect_performed', 'automatic_backoff_verified',
    'ledger_applied')
CHECKPOINT_ACK_COUNTS = ('initial_events_reviewed',
    'replay_events_reviewed', 'redelivered_events_deduplicated',
    'new_events_processed')
CHECKPOINT_ACK_KEYS = frozenset((
    'mode', 'status', 'policy', 'source', 'account_sha256',
    'transport_input_sha256', 'reconnect_input_sha256',
    'checkpoint_head_sha256', 'checkpoint_receipt_sha256',
    'checkpoint_cursor_sha256', *CHECKPOINT_ACK_COUNTS,
    *CHECKPOINT_ACK_TRUE, 'duplicate_checkpoint',
    'actual_provider_access', 'actual_stream_connection',
    'actual_reconnect_performed', *CHECKPOINT_ACK_FALSE, *FLAGS,
    'limitations'))
CHECKPOINT_BINDING_KEYS = frozenset((
    'mode', 'status', 'account_sha256', 'head_sha256',
    'expected_head_sha256', 'checkpoint_receipt_sha256', 'cursor_sha256',
    'transport_input_sha256', 'transport_input_bound',
    'review_input_sha256', *CHECKPOINT_ACK_COUNTS,
    'reconnect_reservation_sha256', 'reconnect_reservation_bound',
    'complete_review_counts_bound',
    'read_only', *CHECKPOINT_BINDING_FALSE))
CURSOR_VIEW_KEYS = frozenset((
    'mode', 'status', 'initialized', 'account_sha256', 'head_sha256',
    'current_event_id', 'current_cursor_sha256', 'retained_checkpoints',
    'read_only', 'local_cursor_checkpoint_committed',
    'process_restart_recoverable', 'complete_review_counts_bound',
    *CURSOR_FLAGS))


class ActivitySSEReconnectBudgetError(ValueError):
    """Fixed diagnostics only; never echo credentials, cursors, or paths."""


def _fail(code):
    raise ActivitySSEReconnectBudgetError(
        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_' + code) from None


def _cursor_commit_durability_uncertain(error: BaseException) -> bool:
    """Recognize only the cursor store's fixed post-COMMIT flush denial."""
    return (type(error) is ActivitySSECursorCommitDurabilityError and
        error.args == (COMMIT_DURABILITY_UNCERTAIN,))


def _database_busy(error):
    code = getattr(error, 'sqlite_errorcode', None)
    return (code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or
        any(word in str(error).lower() for word in ('busy', 'locked')))


@contextmanager
def _transaction(db):
    """Normalize bounded SQLite operation/commit contention without retry."""
    try:
        with db:
            yield
    except sqlite3.OperationalError as error:
        if _database_busy(error):
            _fail('DATABASE_BUSY')
        raise


def _digest(value, code='DIGEST_INVALID'):
    if type(value) is not str or re.fullmatch(r'[0-9a-f]{64}', value) is None:
        _fail(code)
    return value


def _clock(value):
    if (type(value) not in (int, float) or not math.isfinite(value) or
            not 0 <= value <= 1e12):
        _fail('CLOCK_INVALID')
    return value


def _outcome_time(clock, not_before):
    """Sample a sanitized result time after the provider attempt returns."""
    try:
        value = clock()
    except Exception:
        _fail('OUTCOME_CLOCK_UNAVAILABLE')
    try:
        value = _clock(value)
    except ActivitySSEReconnectBudgetError:
        _fail('OUTCOME_CLOCK_INVALID')
    if value < not_before:
        _fail('OUTCOME_CLOCK_REGRESSION')
    return value


def _inspect_after_result_error(reconnect_budget, code):
    """Inspect a possibly committed result without leaking recovery faults."""
    try:
        retained = reconnect_budget.inspect()
    except Exception:
        _fail(code)
    return _validated_budget_view(reconnect_budget, retained, code)


def _finish_with_exact_recovery(reconnect_budget, operation, code):
    """Treat a returned result acknowledgement as untrusted transport.

    A result write may commit before its return is lost *or* malformed.  Both
    cases receive only a cold, totally validated journal replay; callers must
    still prove the exact requested terminal semantics before acknowledging
    success or surfacing the original provider failure.
    """
    recovered = False
    try:
        retained = operation()
    except ActivitySSEReconnectBudgetError as error:
        # Only ``finish``'s own fixed post-commit acknowledgement diagnostic
        # is eligible for exact durable recovery.  Store binding, token,
        # clock, confirmation, emergency-stop and state denials are current
        # safety decisions and must not be replaced by an older exact result
        # that happens to match the requested terminal semantics.
        if str(error) != (
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_'
                'RESULT_ACKNOWLEDGEMENT_UNCERTAIN'):
            raise
        retained = _inspect_after_result_error(reconnect_budget, code)
        recovered = True
    except Exception:
        retained = _inspect_after_result_error(reconnect_budget, code)
        recovered = True
    else:
        try:
            retained = _validated_budget_view(reconnect_budget, retained,
                code, result_acknowledgement=True)
        except ActivitySSEReconnectBudgetError:
            retained = _inspect_after_result_error(reconnect_budget, code)
            recovered = True
    return retained, recovered


def _validated_cursor_view(cursor_store, value, code):
    """Validate one complete public replay of the private cursor journal."""
    try:
        if (type(value) is not dict or
                any(type(key) is not str for key in value) or
                set(value) != CURSOR_VIEW_KEYS):
            raise TypeError
        if (type(value['mode']) is not str or
                value['mode'] != 'PRIVATE_ALPACA_ACTIVITY_SSE_CURSOR_HISTORY' or
                type(value['status']) is not str or
                value['status'] != 'REVIEW_REQUIRED' or
                type(value['account_sha256']) is not str or
                value['account_sha256'] != cursor_store.account_sha256 or
                value['read_only'] is not True or
                any(value[flag] is not False for flag in CURSOR_FLAGS)):
            raise ValueError
        _digest(value['head_sha256'])
        initialized = value['initialized']
        committed = value['local_cursor_checkpoint_committed']
        recoverable = value['process_restart_recoverable']
        complete = value['complete_review_counts_bound']
        if any(type(field) is not bool for field in
                (initialized, committed, recoverable, complete)):
            raise TypeError
        retained = value['retained_checkpoints']
        if type(retained) is not int or not 0 <= retained <= MAX_CHECKPOINTS:
            raise TypeError
        event_id = value['current_event_id']
        cursor_digest = value['current_cursor_sha256']
        if initialized:
            if (retained == 0 or committed is not True or
                    recoverable is not True or type(event_id) is not str or
                    ULID.fullmatch(event_id) is None or
                    _digest(cursor_digest) != sha(event_id)):
                raise ValueError
        elif (retained != 0 or event_id is not None or
                cursor_digest is not None or committed is not False or
                recoverable is not False or complete is not False):
            raise ValueError
    except Exception:
        _fail(code)
    return value


def _cursor_head_for_attempt(cursor_store):
    """Read one attempt-bound cursor head with a fixed uncertainty failure."""
    try:
        retained = _validated_cursor_view(cursor_store,
            cursor_store.inspect(), 'CURSOR_STATE_UNCERTAIN')
        if (retained['initialized'] and
                not retained['complete_review_counts_bound']):
            raise ValueError
    except ActivitySSEReconnectBudgetError:
        raise
    except Exception:
        _fail('CURSOR_STATE_UNCERTAIN')
    return retained['head_sha256']


def _store_bindings_match(cursor_store, reconnect_budget, *,
        cursor_binding, budget_binding):
    """Return whether both mutable store objects still name one exact scope."""
    try:
        return ((cursor_store.path, cursor_store.account_sha256) ==
                cursor_binding and
            (reconnect_budget.path, reconnect_budget.account_sha256) ==
                budget_binding)
    except Exception:
        return False


def _budget_binding_matches(reconnect_budget, budget_binding):
    """Return whether one mutable budget object still names one scope."""
    try:
        return ((reconnect_budget.path, reconnect_budget.account_sha256) ==
            budget_binding)
    except Exception:
        return False


def _validated_budget_view(reconnect_budget, value, code, *,
        result_acknowledgement=False):
    """Validate one complete public replay of the private budget journal."""
    try:
        keys = BUDGET_VIEW_KEYS | ({'duplicate_result'}
            if result_acknowledgement else set())
        if (type(value) is not dict or
                any(type(key) is not str for key in value) or
                set(value) != keys):
            raise TypeError
        if (type(value['mode']) is not str or value['mode'] !=
                'PRIVATE_ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET' or
                type(value['status']) is not str or
                value['status'] != 'REVIEW_REQUIRED' or
                _digest(value['account_sha256'], code) !=
                    reconnect_budget.account_sha256 or
                type(value['max_attempts']) is not int or
                value['max_attempts'] != MAX_ATTEMPTS or
                type(value['backoff_seconds']) is not tuple or
                any(type(item) is not int
                    for item in value['backoff_seconds']) or
                value['backoff_seconds'] != BACKOFF_SECONDS or
                value['automatic_retry'] is not False or
                value['automatic_sleep'] is not False or
                any(value[flag] is not False for flag in FLAGS)):
            raise ValueError
        _digest(value['head_sha256'])
        for field in ('pending_token', 'expected_cursor_head_sha256',
                'last_begin_expected_head_sha256',
                'checkpoint_head_sha256', 'checkpoint_receipt_sha256',
                'last_attempt_head_sha256', 'last_result_head_sha256',
                'emergency_stop_prior_head_sha256'):
            if value[field] is not None:
                _digest(value[field])
        _clock(value['last_evaluated_at'])
        _clock(value['next_allowed_at'])
        attempts = value['attempts']
        if type(attempts) is not int or not 0 <= attempts <= MAX_ATTEMPTS:
            raise TypeError
        for field in ('review_required', 'completed',
                'provider_directed_backoff_observed'):
            if type(value[field]) is not bool:
                raise TypeError
        for field in ('last_outcome', 'last_requested_outcome'):
            if (value[field] is not None and
                    (type(value[field]) is not str or
                        value[field] not in OUTCOMES)):
                raise ValueError
        for field in ('last_detail_code', 'last_requested_detail_code'):
            if value[field] is not None and type(value[field]) is not str:
                raise TypeError
        for field in ('last_requested_retry_after_seconds',
                'last_applied_backoff_seconds'):
            delay = value[field]
            if (type(delay) is not int or
                    not 0 <= delay <= MAX_PROVIDER_RETRY_AFTER):
                raise TypeError
        reason = value['last_reconnect_reason']
        if (reason is not None and
                (type(reason) is not str or reason not in REASONS)):
            raise ValueError
        if (result_acknowledgement and
                type(value['duplicate_result']) is not bool):
            raise TypeError
    except Exception:
        _fail(code)
    return value


def _budget_state_for_attempt(reconnect_budget):
    """Read and totally validate admission state without exposing faults."""
    try:
        return _validated_budget_view(reconnect_budget,
            reconnect_budget.inspect(), 'ADMISSION_STATE_UNCERTAIN')
    except ActivitySSEReconnectBudgetError:
        raise
    except Exception:
        _fail('ADMISSION_STATE_UNCERTAIN')


def _validated_checkpoint_binding(cursor_store, value, code):
    """Validate the total public shape of one private cursor binding.

    Callers use the returned exact built-in dictionary for stability
    comparison.  Subclasses, extra private fields, promoted authority and
    custom equality therefore cannot stand in for a replayed journal view.
    """
    try:
        if (type(value) is not dict or
                any(type(key) is not str for key in value) or
                set(value) != CHECKPOINT_BINDING_KEYS):
            raise TypeError
        _digest(value['head_sha256'])
        _digest(value['expected_head_sha256'])
        _digest(value['checkpoint_receipt_sha256'])
        _digest(value['cursor_sha256'])
        transport_bound = value['transport_input_bound']
        if type(transport_bound) is not bool:
            raise TypeError
        if transport_bound:
            _digest(value['transport_input_sha256'])
        elif value['transport_input_sha256'] is not None:
            raise ValueError
        _digest(value['review_input_sha256'])
        counts = tuple(value[field] for field in CHECKPOINT_ACK_COUNTS)
        if (any(type(item) is not int or not 0 < item <= 2000
                    for item in counts) or
                counts[2] + counts[3] != counts[1]):
            raise ValueError
        bound = value['reconnect_reservation_bound']
        complete = value['complete_review_counts_bound']
        if type(bound) is not bool or type(complete) is not bool:
            raise TypeError
        reservation = value['reconnect_reservation_sha256']
        if bound:
            _digest(reservation)
        elif reservation is not None:
            raise ValueError
        if (type(value['mode']) is not str or value['mode'] !=
                    'PRIVATE_ALPACA_ACTIVITY_SSE_CURSOR_BINDING' or
                type(value['status']) is not str or
                value['status'] != 'REVIEW_REQUIRED' or
                _digest(value['account_sha256'], code) !=
                    cursor_store.account_sha256 or
                value['read_only'] is not True or
                any(value[flag] is not False
                    for flag in CHECKPOINT_BINDING_FALSE)):
            raise ValueError
    except Exception:
        _fail(code)
    return value


def _exact_pending_reservation(state, *, token, attempt, cursor_head,
        expected_budget_head, evaluated_at, reconnect_reason):
    """Prove one request still owns the exact durable pending BEGIN."""
    admission_time = _clock(evaluated_at)
    prior_result_is_due = (
        (attempt == 1 and state['last_outcome'] is None and
            state['next_allowed_at'] == 0) or
        (attempt > 1 and state['last_outcome'] == 'RETRY_REQUIRED' and
            0 < state['next_allowed_at'] <= admission_time))
    return (state['pending_token'] == token and
        state['head_sha256'] == token and
        state['attempts'] == attempt and
        state['expected_cursor_head_sha256'] == cursor_head and
        state['last_begin_expected_head_sha256'] == expected_budget_head and
        state['last_evaluated_at'] == admission_time and
        state['last_reconnect_reason'] == reconnect_reason and
        prior_result_is_due and not state['review_required'] and
        not state['completed'])


def _checkpoint_binding_for_attempt(cursor_store, result, *, token,
        expected_cursor_head, expected_actual_provider_access):
    """Prove a checkpoint acknowledgement against its durable journal.

    The checkpoint function is an internal boundary, but its return value is
    still not durable evidence.  Only the latest replayed cursor binding may
    authorize closing the reconnect budget.
    """
    try:
        if (type(result) is not dict or
                any(type(key) is not str for key in result) or
                set(result) != CHECKPOINT_ACK_KEYS or
                type(expected_actual_provider_access) is not bool):
            raise TypeError
        for field in ('mode', 'status', 'policy', 'source', 'limitations'):
            if type(result[field]) is not str:
                raise TypeError
        _digest(result['account_sha256'])
        _digest(result['transport_input_sha256'])
        _digest(result['reconnect_input_sha256'])
        acknowledged_head = _digest(result['checkpoint_head_sha256'])
        acknowledged_receipt = _digest(
            result['checkpoint_receipt_sha256'])
        acknowledged_cursor = _digest(result['checkpoint_cursor_sha256'])
        counts = tuple(result[field] for field in CHECKPOINT_ACK_COUNTS)
        if (any(type(value) is not int or not 0 <= value <= 2000
                    for value in counts) or
                counts[0] == 0 or counts[1] == 0 or counts[3] == 0 or
                counts[2] + counts[3] != counts[1] or
                result['mode'] != 'EXPLICIT_ALPACA_ACTIVITY_SSE_CHECKPOINT' or
                result['status'] != 'REVIEW_REQUIRED' or
                result['policy'] != checkpoint.POLICY or
                result['limitations'] != checkpoint.LIMITATIONS or
                result['account_sha256'] != cursor_store.account_sha256 or
                any(result[field] is not True
                    for field in CHECKPOINT_ACK_TRUE) or
                any(result[field] is not False
                    for field in CHECKPOINT_ACK_FALSE + FLAGS) or
                result['duplicate_checkpoint'] is not False or
                type(result['actual_provider_access']) is not bool or
                type(result['actual_stream_connection']) is not bool or
                type(result['actual_reconnect_performed']) is not bool or
                result['actual_provider_access'] is not
                    result['actual_stream_connection'] or
                result['actual_reconnect_performed'] is not
                    result['actual_stream_connection'] or
                result['actual_provider_access'] is not
                    expected_actual_provider_access or
                result['source'] != ('PAPER_HTTPS_READS'
                    if expected_actual_provider_access else
                    'INJECTED_UNATTESTED')):
            raise ValueError
        retained = _validated_checkpoint_binding(cursor_store,
            cursor_store.latest_checkpoint_binding(),
            'CHECKPOINT_STATE_UNCERTAIN')
        retained_head = _digest(retained['head_sha256'])
        retained_expected = _digest(retained['expected_head_sha256'])
        retained_receipt = _digest(retained['checkpoint_receipt_sha256'])
        retained_cursor = _digest(retained['cursor_sha256'])
        retained_reservation = _digest(
            retained['reconnect_reservation_sha256'])
        if (retained['mode'] !=
                'PRIVATE_ALPACA_ACTIVITY_SSE_CURSOR_BINDING' or
                retained['status'] != 'REVIEW_REQUIRED' or
                retained['account_sha256'] != cursor_store.account_sha256 or
                retained['reconnect_reservation_bound'] is not True or
                retained['transport_input_bound'] is not True or
                retained['complete_review_counts_bound'] is not True or
                retained['read_only'] is not True or
                retained_head != acknowledged_head or
                retained_expected != expected_cursor_head or
                retained_receipt != acknowledged_receipt or
                retained_cursor != acknowledged_cursor or
                retained['transport_input_sha256'] !=
                    result['transport_input_sha256'] or
                retained['review_input_sha256'] !=
                    result['reconnect_input_sha256'] or
                any(retained[field] != result[field]
                    for field in CHECKPOINT_ACK_COUNTS) or
                retained_reservation != sha(token)):
            raise ValueError
    except Exception:
        _fail('CHECKPOINT_STATE_UNCERTAIN')
    return retained


def _recover_checkpoint_binding_for_attempt(cursor_store, *, token,
        expected_cursor_head):
    """Recover one exact committed checkpoint after its return was lost.

    The checkpoint call may raise after its durable cursor commit, leaving no
    acknowledgement dictionary to validate.  Only the cold journal binding
    can recover that state, and it must prove the exact prior cursor head and
    reconnect reservation owned by this one attempt.
    """
    try:
        retained = _validated_checkpoint_binding(cursor_store,
            cursor_store.latest_checkpoint_binding(),
            'CHECKPOINT_STATE_UNCERTAIN')
        if (retained['expected_head_sha256'] != expected_cursor_head or
                retained['reconnect_reservation_bound'] is not True or
                retained['transport_input_bound'] is not True or
                retained['complete_review_counts_bound'] is not True or
                retained['reconnect_reservation_sha256'] != sha(token)):
            raise ValueError
    except Exception:
        _fail('CHECKPOINT_STATE_UNCERTAIN')
    return retained


def _close_failed_clock_uncertainty(reconnect_budget, token, evaluated_at):
    """Retain terminal review state from the last trusted admission time.

    This helper is used only after a failed attempt whose cursor did not move.
    It cannot schedule a retry.  Inspecting after an exception recovers a
    committed result whose acknowledgement was lost.
    """
    retained, _ = _finish_with_exact_recovery(reconnect_budget,
        lambda: reconnect_budget.finish(token,
            evaluated_at=evaluated_at, outcome='REVIEW_REQUIRED',
            detail_code='OUTCOME_CLOCK_UNCERTAIN'),
        'RESULT_RECORD_UNCERTAIN')
    if not _exact_failure_result(retained, token, evaluated_at,
            'REVIEW_REQUIRED', 'OUTCOME_CLOCK_UNCERTAIN', 0):
        _fail('RESULT_RECORD_UNCERTAIN')
    return retained


def _close_checkpoint_state_uncertainty(reconnect_budget, token,
        evaluated_at):
    """Close a reservation when no checkpoint commit can be proven.

    A malformed checkpoint acknowledgement is never evidence of success. If
    the cursor head also remains unchanged, there is no split commit to
    reconcile later, so retaining a pending reservation would strand the
    budget indefinitely. Record terminal review-required uncertainty without
    granting another attempt or scheduling a retry.
    """
    retained, _ = _finish_with_exact_recovery(reconnect_budget,
        lambda: reconnect_budget.finish(token,
            evaluated_at=evaluated_at, outcome='CHECKPOINT_UNCERTAIN',
            detail_code='CHECKPOINT_STATE_UNCERTAIN'),
        'RESULT_RECORD_UNCERTAIN')
    if not _exact_failure_result(retained, token, evaluated_at,
            'CHECKPOINT_UNCERTAIN', 'CHECKPOINT_STATE_UNCERTAIN', 0):
        _fail('RESULT_RECORD_UNCERTAIN')
    return retained


def _bind_failed_attempt_result_files(cursor_store, reconnect_budget, *,
        journal_paths, file_prefix, require_store_bindings, cursor_head,
        retained, token, evaluated_at, outcome, detail,
        provider_retry_after):
    """Hold the cursor decision and terminal budget result through return.

    A first failed attempt may legitimately have no cursor database yet. In
    that case the cursor main file and every SQLite sidecar must stay absent.
    Otherwise both journals retain one bounded identity/fingerprint sample.
    """
    cursor_path = journal_paths[0]

    def cursor_files_absent():
        for path in (cursor_path, *(cursor_path.with_name(
                cursor_path.name + suffix) for suffix in
                ('-journal', '-wal', '-shm'))):
            try:
                path.lstat()
            except FileNotFoundError:
                continue
            except OSError:
                raise ValueError(file_prefix +
                    'FILE_SET_UNAVAILABLE') from None
            return False
        return True

    try:
        cursor_missing = cursor_files_absent()
        failure_paths = ((journal_paths[1],) if cursor_missing else
            journal_paths)
        failure_limits = ((MAX_DATABASE_BYTES,) if cursor_missing else
            (MAX_CURSOR_DATABASE_BYTES, MAX_DATABASE_BYTES))
        failure_identities = capture_file_identities(
            failure_paths, file_prefix)
        failure_fingerprints = capture_file_fingerprints(
            failure_paths, failure_limits, file_prefix)
    except ValueError as failure:
        raise ActivitySSEReconnectBudgetError(str(failure)) from None

    def require_failure_files():
        try:
            if cursor_missing and not cursor_files_absent():
                raise ValueError(file_prefix + 'FILE_SET_CHANGED')
            require_file_identities(failure_paths,
                failure_identities, file_prefix)
            require_file_fingerprints(failure_paths, failure_limits,
                failure_fingerprints, file_prefix)
        except ValueError as failure:
            if str(failure) == file_prefix + \
                    'SQLITE_SIDECAR_REVIEW_REQUIRED':
                raise ActivitySSEReconnectBudgetError(
                    str(failure)) from None
            raise ActivitySSEReconnectBudgetError(file_prefix +
                'FILE_SET_CHANGED') from None
        require_store_bindings()

    try:
        stable_cursor_head = _cursor_head_for_attempt(cursor_store)
    except Exception:
        # A semantic reader cannot conceal a same-file rewrite behind its
        # broader cursor uncertainty diagnostic after the result committed.
        require_failure_files()
        raise
    require_failure_files()
    try:
        stable_failure = _inspect_after_result_error(reconnect_budget,
            'RESULT_RECORD_UNCERTAIN')
    except Exception:
        # The terminal result is already durable. Retain its exact sampled
        # file set even when the cold replay itself raises.
        require_failure_files()
        raise
    require_failure_files()
    if (stable_cursor_head != cursor_head or
            not _same_result_head(stable_failure, retained) or
            not _exact_failure_result(stable_failure, token,
                evaluated_at, outcome, detail, provider_retry_after)):
        _fail('RESULT_RECORD_UNCERTAIN')
    require_failure_files()
    try:
        confirmed_cursor_head = _cursor_head_for_attempt(cursor_store)
    except Exception:
        require_failure_files()
        raise
    require_failure_files()
    try:
        confirmed_failure = _inspect_after_result_error(reconnect_budget,
            'RESULT_RECORD_UNCERTAIN')
    except Exception:
        require_failure_files()
        raise
    require_failure_files()
    if (confirmed_cursor_head != stable_cursor_head or
            not _same_result_head(confirmed_failure, stable_failure) or
            not _exact_failure_result(confirmed_failure, token,
                evaluated_at, outcome, detail, provider_retry_after)):
        _fail('RESULT_RECORD_UNCERTAIN')
    require_failure_files()


def _bind_pending_checkpoint_files(cursor_store, reconnect_budget, *,
        journal_paths, file_prefix, require_store_bindings,
        checkpoint_binding, token, attempt, expected_cursor_head,
        expected_budget_head, evaluated_at, reconnect_reason):
    """Hold a committed cursor and pending reservation through clock error.

    A checkpoint may commit before the outcome clock can provide a trusted
    completion time. Preserve that recoverable split state, but acknowledge it
    only while both journals retain one exact bounded sample and cold replay.
    """
    try:
        journal_identities = capture_file_identities(
            journal_paths, file_prefix)
        journal_fingerprints = capture_file_fingerprints(journal_paths,
            (MAX_CURSOR_DATABASE_BYTES, MAX_DATABASE_BYTES), file_prefix)
    except ValueError as error:
        raise ActivitySSEReconnectBudgetError(str(error)) from None

    def require_journal_files():
        try:
            require_file_identities(journal_paths, journal_identities,
                file_prefix)
            require_file_fingerprints(journal_paths,
                (MAX_CURSOR_DATABASE_BYTES, MAX_DATABASE_BYTES),
                journal_fingerprints, file_prefix)
        except ValueError as error:
            if str(error) == file_prefix + \
                    'SQLITE_SIDECAR_REVIEW_REQUIRED':
                raise ActivitySSEReconnectBudgetError(str(error)) from None
            raise ActivitySSEReconnectBudgetError(file_prefix +
                'FILE_SET_CHANGED') from None
        require_store_bindings()

    require_journal_files()
    try:
        stable_checkpoint = _validated_checkpoint_binding(cursor_store,
            cursor_store.latest_checkpoint_binding(),
            'CHECKPOINT_STATE_UNCERTAIN')
    except ActivitySSEReconnectBudgetError:
        require_journal_files()
        raise
    except Exception:
        require_journal_files()
        _fail('RESULT_RECORD_UNCERTAIN')
    require_journal_files()
    try:
        stable_pending = _budget_state_for_attempt(reconnect_budget)
    except ActivitySSEReconnectBudgetError:
        require_journal_files()
        raise
    except Exception:
        require_journal_files()
        _fail('RESULT_RECORD_UNCERTAIN')
    require_journal_files()
    if (stable_checkpoint != checkpoint_binding or
            not _exact_pending_reservation(stable_pending,
                token=token, attempt=attempt,
                cursor_head=expected_cursor_head,
                expected_budget_head=expected_budget_head,
                evaluated_at=evaluated_at,
                reconnect_reason=reconnect_reason)):
        _fail('RESULT_RECORD_UNCERTAIN')
    require_journal_files()
    try:
        confirmed_checkpoint = _validated_checkpoint_binding(cursor_store,
            cursor_store.latest_checkpoint_binding(),
            'CHECKPOINT_STATE_UNCERTAIN')
    except ActivitySSEReconnectBudgetError:
        require_journal_files()
        raise
    except Exception:
        require_journal_files()
        _fail('RESULT_RECORD_UNCERTAIN')
    require_journal_files()
    try:
        confirmed_pending = _budget_state_for_attempt(reconnect_budget)
    except ActivitySSEReconnectBudgetError:
        require_journal_files()
        raise
    except Exception:
        require_journal_files()
        _fail('RESULT_RECORD_UNCERTAIN')
    require_journal_files()
    if (confirmed_checkpoint != stable_checkpoint or
            confirmed_pending != stable_pending or
            not _exact_pending_reservation(confirmed_pending,
                token=token, attempt=attempt,
                cursor_head=expected_cursor_head,
                expected_budget_head=expected_budget_head,
                evaluated_at=evaluated_at,
                reconnect_reason=reconnect_reason)):
        _fail('RESULT_RECORD_UNCERTAIN')
    require_journal_files()


def _exact_checkpoint_result(retained, token, checkpoint_head,
        checkpoint_receipt, evaluated_at=None):
    """Recognize only the exact terminal checkpoint result.

    This is intentionally stricter than checking the two checkpoint hashes:
    acknowledgement recovery must also remain bound to the reservation token,
    requested/final outcome, current result head and (when newly written) the
    supplied result time.
    """
    try:
        return (retained['completed'] and
            not retained['review_required'] and
            retained['pending_token'] is None and
            retained['head_sha256'] == retained['last_result_head_sha256'] and
            retained['last_attempt_head_sha256'] == token and
            (evaluated_at is None or
                retained['last_evaluated_at'] == evaluated_at) and
            retained['last_outcome'] == 'CHECKPOINT_COMMITTED' and
            retained['last_detail_code'] == 'SUCCESS' and
            retained['last_requested_outcome'] == 'CHECKPOINT_COMMITTED' and
            retained['last_requested_detail_code'] == 'SUCCESS' and
            retained['last_requested_retry_after_seconds'] == 0 and
            retained['last_applied_backoff_seconds'] == 0 and
            retained['next_allowed_at'] == 0 and
            retained['checkpoint_head_sha256'] == checkpoint_head and
            retained['checkpoint_receipt_sha256'] == checkpoint_receipt)
    except (AttributeError, IndexError, KeyError, TypeError):
        return False


def _same_result_head(left, right):
    """Compare recovery views without exposing malformed private state."""
    try:
        return left['head_sha256'] == right['head_sha256']
    except (AttributeError, IndexError, KeyError, TypeError):
        return False


def _exact_failure_result(retained, token, evaluated_at,
        requested_outcome, requested_detail, requested_delay):
    """Recognize one exact non-success result after acknowledgement loss."""
    try:
        common = (not retained['completed'] and
            retained['pending_token'] is None and
            retained['head_sha256'] == retained['last_result_head_sha256'] and
            retained['last_attempt_head_sha256'] == token and
            retained['last_evaluated_at'] == evaluated_at and
            retained['last_requested_outcome'] == requested_outcome and
            retained['last_requested_detail_code'] == requested_detail and
            retained['last_requested_retry_after_seconds'] ==
                requested_delay and
            retained['checkpoint_head_sha256'] is None and
            retained['checkpoint_receipt_sha256'] is None and
            retained['provider_directed_backoff_observed'] is
                (requested_detail in PROVIDER_DELAY_ERRORS and
                    requested_delay > 0))
        if not common:
            return False
        if requested_outcome == 'RETRY_REQUIRED':
            converted = (retained['review_required'] and
                retained['last_outcome'] == 'REVIEW_REQUIRED' and
                retained['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE' and
                retained['last_applied_backoff_seconds'] == 0 and
                retained['next_allowed_at'] == 0)
            applied = max(BACKOFF_SECONDS[retained['attempts'] - 1],
                requested_delay)
            scheduled = (not retained['review_required'] and
                retained['last_outcome'] == requested_outcome and
                retained['last_detail_code'] == requested_detail and
                retained['last_applied_backoff_seconds'] == applied and
                retained['next_allowed_at'] == evaluated_at + applied)
            return converted or scheduled
        return (retained['review_required'] and
            retained['last_outcome'] == requested_outcome and
            retained['last_detail_code'] == requested_detail and
            retained['last_applied_backoff_seconds'] == 0 and
            retained['next_allowed_at'] == 0)
    except (AttributeError, IndexError, KeyError, TypeError):
        return False


def _exact_control_failure_result(retained, token, evaluated_at, detail,
        duplicate):
    """Recognize one exact terminal control result, including replay."""
    try:
        result_time = (retained['last_evaluated_at']
            if duplicate else evaluated_at)
        return (retained['last_evaluated_at'] <= evaluated_at and
            _exact_failure_result(retained, token, result_time,
                'REVIEW_REQUIRED', detail, 0))
    except (AttributeError, IndexError, KeyError, TypeError):
        return False


def _exact_waiting_stop_result(retained, prior_head, evaluated_at,
        duplicate):
    """Recognize one exact emergency closure of a retry-waiting episode."""
    try:
        return (retained['review_required'] and not retained['completed'] and
            retained['pending_token'] is None and
            retained['head_sha256'] != prior_head and
            retained['emergency_stop_prior_head_sha256'] == prior_head and
            retained['last_evaluated_at'] <= evaluated_at and
            (duplicate or retained['last_evaluated_at'] == evaluated_at) and
            retained['last_outcome'] == 'REVIEW_REQUIRED' and
            retained['last_detail_code'] == 'EMERGENCY_STOP_ACTIVE' and
            retained['next_allowed_at'] == 0 and
            retained['checkpoint_head_sha256'] is None and
            retained['checkpoint_receipt_sha256'] is None)
    except (AttributeError, IndexError, KeyError, TypeError):
        return False


def _perform_control_closure(reconnect_budget, operation, *,
        budget_binding, expected_head, evaluated_at, detail, waiting, code):
    """Run one local safety closure with exact lost-ack recovery."""
    expected = _digest(expected_head, 'EXPECTED_HEAD_INVALID')
    initial = _inspect_after_result_error(reconnect_budget, code)
    if not _budget_binding_matches(reconnect_budget, budget_binding):
        _fail('STORE_BINDING_CHANGED')
    expected_duplicate = initial['head_sha256'] != expected

    def recover_exact_terminal():
        stable = _inspect_after_result_error(reconnect_budget, code)
        if not _budget_binding_matches(reconnect_budget, budget_binding):
            _fail('STORE_BINDING_CHANGED')
        exact = (_exact_waiting_stop_result(stable, expected,
                    evaluated_at, expected_duplicate) if waiting else
            _exact_control_failure_result(stable, expected,
                evaluated_at, detail, expected_duplicate))
        return ((stable, expected_duplicate) if exact else None)

    try:
        operation()
    except ActivitySSEReconnectBudgetError as error:
        if not _budget_binding_matches(reconnect_budget, budget_binding):
            _fail('STORE_BINDING_CHANGED')
        # Only the closure's own fixed acknowledgement-uncertainty result is
        # eligible for durable recovery.  Head, clock, confirmation, stop and
        # state denials remain authoritative even if an older terminal record
        # happens to match the requested attempt.
        if str(error) != 'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_' + code:
            raise
        try:
            recovered = recover_exact_terminal()
        except ActivitySSEReconnectBudgetError:
            if not _budget_binding_matches(reconnect_budget, budget_binding):
                _fail('STORE_BINDING_CHANGED')
            raise error
        if recovered is None:
            raise error
        retained, duplicate = recovered
    except Exception:
        if not _budget_binding_matches(reconnect_budget, budget_binding):
            _fail('STORE_BINDING_CHANGED')
        recovered = recover_exact_terminal()
        if recovered is None:
            _fail(code)
        retained, duplicate = recovered
    else:
        # A returned closure acknowledgement is transport, not durable
        # evidence.  It may be structurally malformed even though the exact
        # terminal journal record committed.  Discard every returned field
        # and accept only the same cold exact replay used after a completely
        # lost acknowledgement.  A forged return without that commit, or a
        # concurrently changed record, still fails closed.
        recovered = recover_exact_terminal()
        if recovered is None:
            _fail(code)
        retained, duplicate = recovered
    if not _budget_binding_matches(reconnect_budget, budget_binding):
        _fail('STORE_BINDING_CHANGED')
    if duplicate is not expected_duplicate:
        _fail(code)
    # recover_exact_terminal already returned a totally validated built-in
    # journal view and proved its exact requested closure semantics.
    stable = retained
    if not _budget_binding_matches(reconnect_budget, budget_binding):
        _fail('STORE_BINDING_CHANGED')
    try:
        committed_identity = capture_file_identities(
            (budget_binding[0],),
            'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
        committed_fingerprint = capture_file_fingerprints(
            (budget_binding[0],), (MAX_DATABASE_BYTES,),
            'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
        confirmed = _inspect_after_result_error(reconnect_budget, code)
        require_file_identities((budget_binding[0],), committed_identity,
            'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
        require_file_fingerprints((budget_binding[0],),
            (MAX_DATABASE_BYTES,), committed_fingerprint,
            'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
    except ValueError as error:
        raise ActivitySSEReconnectBudgetError(str(error)) from None
    exact = (_exact_waiting_stop_result(confirmed, expected,
                evaluated_at, duplicate) if waiting else
        _exact_control_failure_result(confirmed, expected,
            evaluated_at, detail, duplicate))
    if confirmed != stable or not exact:
        _fail(code)
    result = (confirmed, duplicate)
    try:
        require_file_identities((budget_binding[0],), committed_identity,
            'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
        require_file_fingerprints((budget_binding[0],),
            (MAX_DATABASE_BYTES,), committed_fingerprint,
            'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
    except ValueError as error:
        raise ActivitySSEReconnectBudgetError(str(error)) from None
    if not _budget_binding_matches(reconnect_budget, budget_binding):
        _fail('STORE_BINDING_CHANGED')
    return result


class ActivitySSEReconnectBudget:
    """Account-bound hash-chain for one bounded reconnect episode."""

    def __init__(self, path, paper_account_id):
        from nexus.alpaca_activity_normalizer import _uuid
        try:
            account = _uuid(paper_account_id)
        except (ValueError, TypeError, AttributeError):
            _fail('ACCOUNT_INVALID')
        self.path = Path(path)
        self.account_sha256 = sha(account)

    def _check(self):
        check_existing(self.path, MAX_DATABASE_BYTES,
            'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
        try:
            self.path.with_name(self.path.name + '-journal').lstat()
        except FileNotFoundError:
            pass
        except OSError:
            _fail('FILE_UNAVAILABLE')
        else:
            _fail('ROLLBACK_REVIEW_REQUIRED')

    def _connect(self, write=False):
        self._check()
        try:
            bound_path = self.path.resolve()
        except (OSError, RuntimeError, TypeError):
            _fail('CONNECTION_BINDING_CHANGED')
        new = False
        if write and not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            try:
                descriptor = os.open(self.path,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(descriptor)
                new = True
            except FileExistsError:
                pass
            self._check()
        db = sqlite3.connect(bound_path.as_uri() +
            ('?mode=rw' if write else '?mode=ro'), uri=True,
            timeout=DB_BUSY_TIMEOUT_MS / 1000)
        try:
            require_main_connection(db, bound_path,
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            db.execute(f'PRAGMA busy_timeout={DB_BUSY_TIMEOUT_MS}')
            if write:
                db.execute('PRAGMA journal_mode=DELETE')
                db.execute('PRAGMA synchronous=FULL')
                page_size = db.execute('PRAGMA page_size').fetchone()[0]
                db.execute(f'PRAGMA max_page_count={MAX_DATABASE_BYTES // page_size}')
                db.execute('BEGIN IMMEDIATE')
                if new:
                    db.execute('CREATE TABLE events (seq INTEGER PRIMARY KEY, body TEXT NOT NULL, previous TEXT NOT NULL, digest TEXT NOT NULL)')
                    self._insert(db, 0, dict(schema=SCHEMA,
                        account_sha256=self.account_sha256), ZERO)
            else:
                db.execute('BEGIN')
            return db, new, bound_path
        except sqlite3.OperationalError as error:
            db.close()
            if _database_busy(error):
                _fail('DATABASE_BUSY')
            raise
        except BaseException:
            db.close()
            raise

    @contextmanager
    def _write_connection(self):
        """Acknowledge only an exact committed and explicitly flushed main."""
        db, new, bound_path = self._connect(write=True)
        try:
            main_identity = capture_file_identities((bound_path,),
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')[0]
        except ValueError as error:
            db.close()
            raise ActivitySSEReconnectBudgetError(str(error)) from None
        try:
            yield db, new
        except BaseException:
            db.close()
            raise
        else:
            acknowledgement_error = None
            committed_fingerprint = None
            uncommitted = db.in_transaction
            try:
                require_main_connection(db, bound_path,
                    'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                if not uncommitted:
                    committed_fingerprint = committed_main_fingerprint(db,
                        bound_path, MAX_DATABASE_BYTES,
                        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            except BaseException as error:
                acknowledgement_error = error
            try:
                db.close()
            except BaseException as error:
                if acknowledgement_error is None:
                    acknowledgement_error = error
            try:
                if acknowledgement_error is not None:
                    raise acknowledgement_error
                if committed_fingerprint is not None:
                    sync_committed_main(bound_path, main_identity,
                        committed_fingerprint, MAX_DATABASE_BYTES,
                        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_', new=new)
                if uncommitted:
                    _fail('UNCOMMITTED_TRANSACTION')
            except ValueError as error:
                raise ActivitySSEReconnectBudgetError(str(error)) from None

    @staticmethod
    def _insert(db, seq, body, previous):
        encoded = canonical(body)
        if len(encoded.encode()) > MAX_RECORD_BYTES:
            _fail('RECORD_CAP')
        digest = sha(dict(seq=seq, body=body, previous=previous))
        db.execute('INSERT INTO events VALUES (?,?,?,?)',
            (seq, encoded, previous, digest))
        return digest

    def _load(self, db):
        rows = db.execute('SELECT seq,body,previous,digest FROM events ORDER BY seq LIMIT ?',
            (2 * MAX_ATTEMPTS + 2,)).fetchall()
        if not rows:
            _fail('BINDING_MISSING')
        if len(rows) > 2 * MAX_ATTEMPTS + 1:
            _fail('EVENT_CAP')
        state = dict(head_sha256=ZERO, attempts=0, pending_token=None,
            expected_cursor_head_sha256=None, next_allowed_at=0,
            last_evaluated_at=0, last_outcome=None, last_detail_code=None,
            last_requested_outcome=None, last_requested_detail_code=None,
            last_requested_retry_after_seconds=0,
            last_applied_backoff_seconds=0,
            provider_directed_backoff_observed=False,
            last_begin_expected_head_sha256=None,
            last_reconnect_reason=None,
            review_required=False,
            completed=False, checkpoint_head_sha256=None,
            checkpoint_receipt_sha256=None,
            last_attempt_head_sha256=None, last_result_head_sha256=None,
            emergency_stop_prior_head_sha256=None)
        previous = ZERO
        for index, (seq, encoded, parent, digest) in enumerate(rows):
            if type(encoded) is not str or len(encoded.encode()) > MAX_RECORD_BYTES:
                _fail('RECORD_CAP')
            try:
                body = json.loads(encoded)
            except (ValueError, TypeError):
                _fail('PAYLOAD_INVALID')
            if (seq != index or parent != previous or canonical(body) != encoded or
                    digest != sha(dict(seq=seq, body=body, previous=parent))):
                _fail('CHAIN_DISAGREEMENT')
            if index == 0:
                if body != dict(schema=SCHEMA,
                        account_sha256=self.account_sha256):
                    _fail('ACCOUNT_OR_SCHEMA')
            elif (type(body) is dict and body.get('kind') == 'BEGIN' and
                    set(body) in ({'kind', 'policy', 'account_sha256',
                        'attempt', 'evaluated_at',
                        'expected_cursor_head_sha256', 'reconnect_reason',
                        'confirm_reconnect_attempt'},
                    {'kind', 'policy', 'account_sha256', 'attempt',
                        'evaluated_at', 'expected_cursor_head_sha256',
                        'expected_budget_head_sha256', 'reconnect_reason',
                        'confirm_reconnect_attempt'})):
                if (state['pending_token'] is not None or state['completed'] or
                        state['review_required']):
                    _fail('BEGIN_STATE_INVALID')
                now = _clock(body['evaluated_at'])
                requested_head = body.get('expected_budget_head_sha256')
                if (body['policy'] != POLICY or
                        body['account_sha256'] != self.account_sha256 or
                        body['attempt'] != state['attempts'] + 1 or
                        body['attempt'] > MAX_ATTEMPTS or
                        body['reconnect_reason'] not in REASONS or
                        body['confirm_reconnect_attempt'] is not True):
                    _fail('BEGIN_SCOPE_INVALID')
                if requested_head is not None:
                    requested_head = _digest(requested_head,
                        'EXPECTED_HEAD_INVALID')
                    if (requested_head != state['head_sha256'] and not
                            (state['attempts'] == 0 and
                                requested_head == ZERO)):
                        _fail('BEGIN_SCOPE_INVALID')
                cursor_head = _digest(body['expected_cursor_head_sha256'],
                    'CURSOR_HEAD_INVALID')
                if (state['expected_cursor_head_sha256'] is not None and
                        cursor_head != state['expected_cursor_head_sha256']):
                    _fail('CURSOR_HEAD_DISAGREEMENT')
                if (now < state['last_evaluated_at'] or
                        now < state['next_allowed_at']):
                    _fail('CLOCK_OR_BACKOFF_DISAGREEMENT')
                state['attempts'] += 1
                state['pending_token'] = digest
                state['expected_cursor_head_sha256'] = cursor_head
                state['last_evaluated_at'] = now
                state['last_begin_expected_head_sha256'] = requested_head
                state['last_reconnect_reason'] = body['reconnect_reason']
            elif (type(body) is dict and body.get('kind') == 'RESULT' and
                    set(body) in ({'kind', 'policy', 'token',
                        'evaluated_at', 'outcome', 'detail_code',
                        'next_allowed_at', 'checkpoint_head_sha256',
                        'checkpoint_receipt_sha256'},
                    {'kind', 'policy', 'token', 'evaluated_at', 'outcome',
                        'detail_code', 'requested_outcome',
                        'requested_detail_code', 'next_allowed_at',
                        'checkpoint_head_sha256',
                        'checkpoint_receipt_sha256'},
                    {'kind', 'policy', 'token', 'evaluated_at', 'outcome',
                        'detail_code', 'requested_outcome',
                        'requested_detail_code',
                        'requested_retry_after_seconds',
                        'applied_backoff_seconds', 'next_allowed_at',
                        'checkpoint_head_sha256',
                        'checkpoint_receipt_sha256'})):
                now = _clock(body['evaluated_at'])
                requested_outcome = body.get('requested_outcome',
                    body['outcome'])
                requested_detail = body.get('requested_detail_code',
                    body['detail_code'])
                requested_delay = body.get('requested_retry_after_seconds', 0)
                applied_backoff = body.get('applied_backoff_seconds', 0)
                if (body['policy'] != POLICY or
                        state['pending_token'] is None or
                        body['token'] != state['pending_token'] or
                        body['outcome'] not in OUTCOMES or
                        requested_outcome not in OUTCOMES or
                        now < state['last_evaluated_at'] or
                        type(body['detail_code']) is not str or
                        re.fullmatch(r'[A-Z0-9_]{1,96}', body['detail_code']) is None or
                        type(requested_detail) is not str or
                        re.fullmatch(r'[A-Z0-9_]{1,96}', requested_detail) is None or
                        type(requested_delay) is not int or
                        not 0 <= requested_delay <= MAX_PROVIDER_RETRY_AFTER or
                        type(applied_backoff) is not int or
                        not 0 <= applied_backoff <= MAX_PROVIDER_RETRY_AFTER):
                    _fail('RESULT_SCOPE_INVALID')
                outcome = body['outcome']
                converted_stop_result = (
                    requested_outcome == 'RETRY_REQUIRED' and
                    requested_detail in RETRYABLE_ERRORS and
                    outcome == 'REVIEW_REQUIRED' and
                    body['detail_code'] == 'EMERGENCY_STOP_ACTIVE')
                if (not converted_stop_result and
                        (requested_outcome != outcome or
                            requested_detail != body['detail_code'])):
                    _fail('RESULT_SCOPE_INVALID')
                state['last_attempt_head_sha256'] = state['pending_token']
                state['last_result_head_sha256'] = digest
                next_at = _clock(body['next_allowed_at'])
                checkpoint_head = body['checkpoint_head_sha256']
                checkpoint_receipt = body['checkpoint_receipt_sha256']
                if outcome == 'CHECKPOINT_COMMITTED':
                    _digest(checkpoint_head, 'CHECKPOINT_HEAD_INVALID')
                    _digest(checkpoint_receipt, 'CHECKPOINT_RECEIPT_INVALID')
                    if (checkpoint_head == state['expected_cursor_head_sha256'] or
                            next_at != 0 or body['detail_code'] != 'SUCCESS' or
                            requested_delay != 0 or applied_backoff != 0):
                        _fail('RESULT_SCOPE_INVALID')
                    state['completed'] = True
                    state['next_allowed_at'] = 0
                    state['checkpoint_head_sha256'] = checkpoint_head
                    state['checkpoint_receipt_sha256'] = checkpoint_receipt
                else:
                    if checkpoint_head is not None or checkpoint_receipt is not None:
                        _fail('RESULT_SCOPE_INVALID')
                    if outcome == 'RETRY_REQUIRED':
                        provider_delay = (requested_delay if
                            body['detail_code'] in PROVIDER_DELAY_ERRORS
                            else 0)
                        if ((body['detail_code'] in PROVIDER_DELAY_ERRORS) !=
                                (requested_delay > 0)):
                            _fail('RESULT_SCOPE_INVALID')
                        expected_backoff = max(
                            BACKOFF_SECONDS[state['attempts'] - 1],
                            provider_delay)
                        # Earlier RESULT shapes had only the fixed schedule.
                        if 'applied_backoff_seconds' not in body:
                            applied_backoff = expected_backoff
                        if (body['detail_code'] not in RETRYABLE_ERRORS or
                                state['attempts'] >= MAX_ATTEMPTS or
                                applied_backoff != expected_backoff or
                                next_at != now + expected_backoff):
                            _fail('RESULT_SCOPE_INVALID')
                        state['next_allowed_at'] = next_at
                    else:
                        if (next_at != 0 or applied_backoff != 0 or
                                (requested_delay > 0 and not
                                    converted_stop_result)):
                            _fail('RESULT_SCOPE_INVALID')
                        state['review_required'] = True
                        state['next_allowed_at'] = 0
                state['pending_token'] = None
                state['last_evaluated_at'] = now
                state['last_outcome'] = outcome
                state['last_detail_code'] = body['detail_code']
                state['last_requested_outcome'] = requested_outcome
                state['last_requested_detail_code'] = requested_detail
                state['last_requested_retry_after_seconds'] = requested_delay
                state['last_applied_backoff_seconds'] = applied_backoff
                state['provider_directed_backoff_observed'] = (
                    requested_detail in PROVIDER_DELAY_ERRORS and
                    requested_delay > 0)
            elif (type(body) is dict and
                    body.get('kind') == 'EMERGENCY_STOP_CLOSE' and
                    set(body) == {'kind', 'policy', 'account_sha256',
                        'evaluated_at', 'confirm_emergency_stop_close'}):
                now = _clock(body['evaluated_at'])
                if (body['policy'] != POLICY or
                        body['account_sha256'] != self.account_sha256 or
                        body['confirm_emergency_stop_close'] is not True or
                        state['pending_token'] is not None or
                        state['completed'] or state['review_required'] or
                        state['attempts'] <= 0 or
                        state['last_outcome'] != 'RETRY_REQUIRED' or
                        state['next_allowed_at'] <= 0 or
                        now < state['last_evaluated_at']):
                    _fail('EMERGENCY_STOP_CLOSE_SCOPE_INVALID')
                state['emergency_stop_prior_head_sha256'] = \
                    state['head_sha256']
                state['review_required'] = True
                state['next_allowed_at'] = 0
                state['last_evaluated_at'] = now
                state['last_outcome'] = 'REVIEW_REQUIRED'
                state['last_detail_code'] = 'EMERGENCY_STOP_ACTIVE'
            else:
                _fail('PAYLOAD_INVALID')
            state['head_sha256'] = digest
            previous = digest
        return state

    def inspect(self):
        """Replay the full private budget; a missing path remains absent."""
        budget_binding = (self.path, self.account_sha256)
        file_binding = None
        file_fingerprint = None

        def require_budget_binding():
            if not _budget_binding_matches(self, budget_binding):
                _fail('STORE_BINDING_CHANGED')
            if file_binding is not None:
                try:
                    require_file_identities((budget_binding[0],),
                        file_binding,
                        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                    require_file_fingerprints((budget_binding[0],),
                        (MAX_DATABASE_BYTES,), file_fingerprint,
                        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                except ValueError as error:
                    raise ActivitySSEReconnectBudgetError(
                        str(error)) from None

        self._check()
        require_budget_binding()
        present = budget_binding[0].exists()
        if present:
            try:
                file_binding = capture_file_identities(
                    (budget_binding[0],),
                    'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                file_fingerprint = capture_file_fingerprints(
                    (budget_binding[0],), (MAX_DATABASE_BYTES,),
                    'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            except ValueError as error:
                raise ActivitySSEReconnectBudgetError(str(error)) from None
        if not present:
            state = dict(head_sha256=ZERO, attempts=0, pending_token=None,
                expected_cursor_head_sha256=None, next_allowed_at=0,
                last_evaluated_at=0, last_outcome=None,
                last_detail_code=None, last_requested_outcome=None,
                last_requested_detail_code=None,
                last_requested_retry_after_seconds=0,
                last_applied_backoff_seconds=0,
                provider_directed_backoff_observed=False,
                last_begin_expected_head_sha256=None,
                last_reconnect_reason=None,
                review_required=False, completed=False,
                checkpoint_head_sha256=None,
                checkpoint_receipt_sha256=None,
                last_attempt_head_sha256=None,
                last_result_head_sha256=None,
                emergency_stop_prior_head_sha256=None)
        else:
            with closing(self._connect()[0]) as db:
                with _transaction(db):
                    require_budget_binding()
                    state = self._load(db)
                    require_budget_binding()
        require_budget_binding()
        return dict(mode='PRIVATE_ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET',
            status='REVIEW_REQUIRED', account_sha256=budget_binding[1],
            max_attempts=MAX_ATTEMPTS, backoff_seconds=BACKOFF_SECONDS,
            automatic_retry=False, automatic_sleep=False,
            **state, **{flag: False for flag in FLAGS})

    def begin(self, *, evaluated_at, expected_cursor_head,
            reconnect_reason, expected_head, emergency_stop_check=None,
            confirm_reconnect_attempt=False):
        """Reserve one explicit attempt. The caller, never this store, runs I/O."""
        now = _clock(evaluated_at)
        cursor_head = _digest(expected_cursor_head, 'CURSOR_HEAD_INVALID')
        expected = _digest(expected_head, 'EXPECTED_HEAD_INVALID')
        budget_binding = (self.path, self.account_sha256)

        def require_budget_binding():
            if not _budget_binding_matches(self, budget_binding):
                _fail('STORE_BINDING_CHANGED')

        if confirm_reconnect_attempt is not True:
            _fail('CONFIRMATION_REQUIRED')
        if (type(reconnect_reason) is not str or
                reconnect_reason not in REASONS):
            _fail('RECONNECT_REASON_INVALID')
        if not callable(emergency_stop_check):
            _fail('EMERGENCY_STOP_CHECK_INVALID')

        def stop_clear():
            try:
                return emergency_stop_check() is False
            except Exception:
                return False

        clear = stop_clear()
        require_budget_binding()
        if not clear:
            _fail('EMERGENCY_STOP_ACTIVE')
        initial_identity = None
        initial_fingerprint = None
        if budget_binding[0].exists():
            try:
                initial_identity = capture_file_identities(
                    (budget_binding[0],),
                    'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                initial_fingerprint = capture_file_fingerprints(
                    (budget_binding[0],), (MAX_DATABASE_BYTES,),
                    'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            except ValueError as error:
                raise ActivitySSEReconnectBudgetError(str(error)) from None
        current = _budget_state_for_attempt(self)
        require_budget_binding()
        if current['head_sha256'] != expected:
            exact_reservation = (
                current['pending_token'] is not None and
                current['head_sha256'] == current['pending_token'] and
                current['last_begin_expected_head_sha256'] == expected)
            if not exact_reservation:
                _fail('HEAD_CHANGED')
            if (current['last_evaluated_at'] != now or
                    current['expected_cursor_head_sha256'] != cursor_head or
                    current['last_reconnect_reason'] != reconnect_reason):
                _fail('BEGIN_REPLAY_DISAGREEMENT')
            if initial_identity is None or initial_fingerprint is None:
                _fail('RESERVATION_ACKNOWLEDGEMENT_UNCERTAIN')
            try:
                require_file_identities((budget_binding[0],),
                    initial_identity,
                    'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                require_file_fingerprints((budget_binding[0],),
                    (MAX_DATABASE_BYTES,), initial_fingerprint,
                    'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            except ValueError as error:
                raise ActivitySSEReconnectBudgetError(str(error)) from None
            with self._write_connection() as (db, _):
                with _transaction(db):
                    state = self._load(db)
                    if (state['pending_token'] is None or
                            state['head_sha256'] != state['pending_token'] or
                            state['last_begin_expected_head_sha256'] !=
                                expected):
                        _fail('HEAD_CHANGED')
                    if (state['last_evaluated_at'] != now or
                            state['expected_cursor_head_sha256'] !=
                                cursor_head or
                            state['last_reconnect_reason'] !=
                                reconnect_reason):
                        _fail('BEGIN_REPLAY_DISAGREEMENT')
                    clear = stop_clear()
                    require_budget_binding()
                    if not clear:
                        _fail('EMERGENCY_STOP_ACTIVE')
                    token = state['pending_token']
                    attempt = state['attempts']
            try:
                retained = _budget_state_for_attempt(self)
                require_file_identities((budget_binding[0],),
                    initial_identity,
                    'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                require_file_fingerprints((budget_binding[0],),
                    (MAX_DATABASE_BYTES,), initial_fingerprint,
                    'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            except ValueError as error:
                raise ActivitySSEReconnectBudgetError(str(error)) from None
            require_budget_binding()
            if (retained != current or
                    retained['account_sha256'] != budget_binding[1] or
                    retained['pending_token'] != token or
                    retained['head_sha256'] != token or
                    retained['attempts'] != attempt or
                    retained['expected_cursor_head_sha256'] != cursor_head or
                    retained['last_evaluated_at'] != now or
                    retained['last_begin_expected_head_sha256'] != expected or
                    retained['last_reconnect_reason'] != reconnect_reason or
                    retained['review_required'] or retained['completed'] or
                    any(retained[flag] is not False for flag in FLAGS)):
                _fail('RESERVATION_ACKNOWLEDGEMENT_UNCERTAIN')
            result = dict(token=token, attempt=attempt,
                head_sha256=token,
                expected_cursor_head_sha256=cursor_head,
                duplicate_reservation=True,
                provider_request_authorized=False)
            try:
                require_file_identities((budget_binding[0],),
                    initial_identity,
                    'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                require_file_fingerprints((budget_binding[0],),
                    (MAX_DATABASE_BYTES,), initial_fingerprint,
                    'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            except ValueError as error:
                raise ActivitySSEReconnectBudgetError(str(error)) from None
            require_budget_binding()
            return result
        if current['pending_token'] is not None:
            _fail('PENDING_REVIEW')
        if current['review_required'] or current['completed']:
            _fail('EPISODE_CLOSED')
        if current['attempts'] >= MAX_ATTEMPTS:
            _fail('ATTEMPT_CAP')
        if now < current['last_evaluated_at']:
            _fail('CLOCK_REGRESSION')
        if now < current['next_allowed_at']:
            _fail('BACKOFF_ACTIVE')
        if (current['expected_cursor_head_sha256'] is not None and
                cursor_head != current['expected_cursor_head_sha256']):
            _fail('CURSOR_HEAD_CHANGED')
        body = dict(kind='BEGIN', policy=POLICY,
            account_sha256=self.account_sha256,
            attempt=current['attempts'] + 1, evaluated_at=now,
            expected_cursor_head_sha256=cursor_head,
            expected_budget_head_sha256=expected,
            reconnect_reason=reconnect_reason,
            confirm_reconnect_attempt=True)
        with self._write_connection() as (db, new):
            with _transaction(db):
                state = self._load(db)
                comparable = ZERO if new and state['attempts'] == 0 else state['head_sha256']
                if comparable != expected:
                    _fail('HEAD_CHANGED')
                if (state['pending_token'] is not None or state['review_required'] or
                        state['completed'] or state['attempts'] >= MAX_ATTEMPTS or
                        now < state['next_allowed_at']):
                    _fail('ADMISSION_CHANGED')
                db.execute('SAVEPOINT reconnect_begin_scope')

                def require_transaction_binding():
                    if _budget_binding_matches(self, budget_binding):
                        return
                    db.execute('ROLLBACK TO reconnect_begin_scope')
                    db.execute('RELEASE reconnect_begin_scope')
                    if new:
                        # Preserve only the account-bound schema for a fresh
                        # path.  Never leave an empty SQLite file that cannot
                        # be replayed after rejecting a retargeted callback.
                        db.commit()
                    _fail('STORE_BINDING_CHANGED')

                # Re-sample under the exact-head write transaction.  A stop
                # raised between review and reservation cannot consume an
                # attempt or create a pending episode.
                clear = stop_clear()
                require_transaction_binding()
                if not clear:
                    # On the first use, retain only the account-bound schema
                    # so the newly created file remains replayable.  No BEGIN
                    # attempt is appended and every existing journal remains
                    # byte-for-byte unchanged.
                    if new:
                        db.commit()
                    _fail('EMERGENCY_STOP_ACTIVE')
                token = self._insert(db, state['attempts'] + 1 + state['attempts'],
                    body, state['head_sha256'])
                require_transaction_binding()
                loaded = self._load(db)
                if loaded['pending_token'] != token:
                    _fail('COMMIT_REPLAY_DISAGREEMENT')
                db.execute('RELEASE reconnect_begin_scope')
        try:
            committed_identity = capture_file_identities(
                (budget_binding[0],),
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            committed_fingerprint = capture_file_fingerprints(
                (budget_binding[0],), (MAX_DATABASE_BYTES,),
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            retained = self.inspect()
            require_file_identities((budget_binding[0],),
                committed_identity,
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            require_file_fingerprints((budget_binding[0],),
                (MAX_DATABASE_BYTES,), committed_fingerprint,
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
        except ValueError as error:
            raise ActivitySSEReconnectBudgetError(str(error)) from None
        require_budget_binding()
        if (retained['account_sha256'] != budget_binding[1] or
                retained['head_sha256'] != token or
                retained['pending_token'] != token or
                retained['attempts'] != body['attempt'] or
                retained['expected_cursor_head_sha256'] != cursor_head or
                retained['last_evaluated_at'] != now or
                retained['last_begin_expected_head_sha256'] != expected or
                retained['last_reconnect_reason'] != reconnect_reason or
                retained['review_required'] or retained['completed'] or
                retained['last_outcome'] != current['last_outcome'] or
                retained['last_detail_code'] !=
                    current['last_detail_code'] or
                retained['next_allowed_at'] != current['next_allowed_at'] or
                any(retained[flag] is not False for flag in FLAGS)):
            _fail('RESERVATION_ACKNOWLEDGEMENT_UNCERTAIN')
        require_budget_binding()
        return dict(token=token, attempt=body['attempt'],
            head_sha256=token, expected_cursor_head_sha256=cursor_head,
            duplicate_reservation=False,
            provider_request_authorized=True)

    def finish(self, token, *, evaluated_at, outcome, detail_code,
            checkpoint_head_sha256=None, checkpoint_receipt_sha256=None,
            emergency_stop_check=None, provider_retry_after_seconds=0):
        """Record the exact outcome of the reserved attempt."""
        now = _clock(evaluated_at)
        token = _digest(token, 'TOKEN_INVALID')
        budget_binding = (self.path, self.account_sha256)

        def require_budget_binding():
            if not _budget_binding_matches(self, budget_binding):
                _fail('STORE_BINDING_CHANGED')

        if outcome not in OUTCOMES:
            _fail('OUTCOME_INVALID')
        if (type(detail_code) is not str or
                re.fullmatch(r'[A-Z0-9_]{1,96}', detail_code) is None):
            _fail('DETAIL_CODE_INVALID')
        if outcome == 'RETRY_REQUIRED' and detail_code not in RETRYABLE_ERRORS:
            _fail('RETRY_DETAIL_INVALID')
        if (type(provider_retry_after_seconds) is not int or
                not 0 <= provider_retry_after_seconds <=
                    MAX_PROVIDER_RETRY_AFTER or
                ((detail_code in PROVIDER_DELAY_ERRORS) !=
                    (provider_retry_after_seconds > 0)) or
                (provider_retry_after_seconds > 0 and
                    outcome != 'RETRY_REQUIRED')):
            _fail('PROVIDER_RETRY_AFTER_INVALID')
        retry_clear_before_commit = None
        if outcome == 'RETRY_REQUIRED':
            if not callable(emergency_stop_check):
                _fail('EMERGENCY_STOP_CHECK_INVALID')

            def stop_clear():
                try:
                    return emergency_stop_check() is False
                except Exception:
                    return False

            retry_clear_before_commit = stop_clear()
            require_budget_binding()
        try:
            initial_identity = capture_file_identities(
                (budget_binding[0],),
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            initial_fingerprint = capture_file_fingerprints(
                (budget_binding[0],), (MAX_DATABASE_BYTES,),
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
        except ValueError as error:
            raise ActivitySSEReconnectBudgetError(str(error)) from None
        current = self.inspect()
        require_budget_binding()
        if current['pending_token'] != token:
            exact_result = (
                current['pending_token'] is None and
                current['head_sha256'] == current['last_result_head_sha256'] and
                current['last_attempt_head_sha256'] == token)
            if exact_result:
                if (current['last_evaluated_at'] != now or
                        current['last_requested_outcome'] != outcome or
                        current['last_requested_detail_code'] != detail_code or
                        current['last_requested_retry_after_seconds'] !=
                            provider_retry_after_seconds or
                        current['checkpoint_head_sha256'] !=
                            checkpoint_head_sha256 or
                        current['checkpoint_receipt_sha256'] !=
                            checkpoint_receipt_sha256):
                    _fail('RESULT_REPLAY_DISAGREEMENT')
                try:
                    require_file_identities((budget_binding[0],),
                        initial_identity,
                        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                    require_file_fingerprints((budget_binding[0],),
                        (MAX_DATABASE_BYTES,), initial_fingerprint,
                        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                    retained = self.inspect()
                    require_file_identities((budget_binding[0],),
                        initial_identity,
                        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                    require_file_fingerprints((budget_binding[0],),
                        (MAX_DATABASE_BYTES,), initial_fingerprint,
                        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                except ValueError as error:
                    raise ActivitySSEReconnectBudgetError(
                        str(error)) from None
                require_budget_binding()
                if (retained != current or
                        retained['account_sha256'] != budget_binding[1] or
                        retained['pending_token'] is not None or
                        retained['head_sha256'] !=
                            retained['last_result_head_sha256'] or
                        retained['last_attempt_head_sha256'] != token or
                        retained['last_evaluated_at'] != now or
                        retained['last_requested_outcome'] != outcome or
                        retained['last_requested_detail_code'] != detail_code or
                        retained['last_requested_retry_after_seconds'] !=
                            provider_retry_after_seconds or
                        retained['checkpoint_head_sha256'] !=
                            checkpoint_head_sha256 or
                        retained['checkpoint_receipt_sha256'] !=
                            checkpoint_receipt_sha256 or
                        any(retained[flag] is not False for flag in FLAGS)):
                    _fail('RESULT_ACKNOWLEDGEMENT_UNCERTAIN')
                result = dict(retained, duplicate_result=True)
                try:
                    require_file_identities((budget_binding[0],),
                        initial_identity,
                        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                    require_file_fingerprints((budget_binding[0],),
                        (MAX_DATABASE_BYTES,), initial_fingerprint,
                        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
                except ValueError as error:
                    raise ActivitySSEReconnectBudgetError(
                        str(error)) from None
                try:
                    sync_committed_main(budget_binding[0],
                        initial_identity[0], initial_fingerprint[0],
                        MAX_DATABASE_BYTES,
                        'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_', new=False)
                except ValueError as error:
                    raise ActivitySSEReconnectBudgetError(
                        str(error)) from None
                require_budget_binding()
                return result
            _fail('TOKEN_CHANGED')
        with self._write_connection() as (db, _):
            with _transaction(db):
                state = self._load(db)
                if state['pending_token'] != token:
                    _fail('TOKEN_CHANGED')
                retained_outcome = outcome
                retained_detail = detail_code
                # A retry can be scheduled only while the independent stop is
                # exactly clear both before review and under the exact-token
                # write transaction.  Active, failing, or indeterminate checks
                # close the episode for review without a due reconnect.
                retry_clear_during_commit = retry_clear_before_commit
                if (outcome == 'RETRY_REQUIRED' and
                        retry_clear_before_commit):
                    retry_clear_during_commit = stop_clear()
                    require_budget_binding()
                if (outcome == 'RETRY_REQUIRED' and
                        (not retry_clear_before_commit or
                            not retry_clear_during_commit)):
                    retained_outcome = 'REVIEW_REQUIRED'
                    retained_detail = 'EMERGENCY_STOP_ACTIVE'
                next_at = (now + BACKOFF_SECONDS[state['attempts'] - 1]
                    if retained_outcome == 'RETRY_REQUIRED' else 0)
                applied_backoff = 0
                if retained_outcome == 'RETRY_REQUIRED':
                    applied_backoff = max(
                        BACKOFF_SECONDS[state['attempts'] - 1],
                        provider_retry_after_seconds)
                    next_at = now + applied_backoff
                body = dict(kind='RESULT', policy=POLICY, token=token,
                    evaluated_at=now, outcome=retained_outcome,
                    detail_code=retained_detail,
                    requested_outcome=outcome,
                    requested_detail_code=detail_code,
                    requested_retry_after_seconds=
                        provider_retry_after_seconds,
                    applied_backoff_seconds=applied_backoff,
                    next_allowed_at=next_at,
                    checkpoint_head_sha256=checkpoint_head_sha256,
                    checkpoint_receipt_sha256=checkpoint_receipt_sha256)
                head = self._insert(db, 2 * state['attempts'], body,
                    state['head_sha256'])
                require_budget_binding()
                loaded = self._load(db)
                if (loaded['head_sha256'] != head or
                        loaded['last_outcome'] != retained_outcome):
                    _fail('COMMIT_REPLAY_DISAGREEMENT')
        try:
            committed_identity = capture_file_identities(
                (budget_binding[0],),
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            committed_fingerprint = capture_file_fingerprints(
                (budget_binding[0],), (MAX_DATABASE_BYTES,),
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            retained = self.inspect()
            require_file_identities((budget_binding[0],),
                committed_identity,
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            require_file_fingerprints((budget_binding[0],),
                (MAX_DATABASE_BYTES,), committed_fingerprint,
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
        except ValueError as error:
            raise ActivitySSEReconnectBudgetError(str(error)) from None
        require_budget_binding()
        if (retained['account_sha256'] != budget_binding[1] or
                retained['head_sha256'] != head or
                retained['pending_token'] is not None or
                retained['attempts'] != state['attempts'] or
                retained['expected_cursor_head_sha256'] !=
                    state['expected_cursor_head_sha256'] or
                retained['last_evaluated_at'] != now or
                retained['last_outcome'] != retained_outcome or
                retained['last_detail_code'] != retained_detail or
                retained['last_requested_outcome'] != outcome or
                retained['last_requested_detail_code'] != detail_code or
                retained['last_requested_retry_after_seconds'] !=
                    provider_retry_after_seconds or
                retained['last_applied_backoff_seconds'] != applied_backoff or
                retained['provider_directed_backoff_observed'] !=
                    (detail_code in PROVIDER_DELAY_ERRORS and
                        provider_retry_after_seconds > 0) or
                retained['last_begin_expected_head_sha256'] !=
                    state['last_begin_expected_head_sha256'] or
                retained['last_reconnect_reason'] !=
                    state['last_reconnect_reason'] or
                retained['next_allowed_at'] != next_at or
                retained['checkpoint_head_sha256'] != checkpoint_head_sha256 or
                retained['checkpoint_receipt_sha256'] !=
                    checkpoint_receipt_sha256 or
                retained['last_attempt_head_sha256'] != token or
                retained['last_result_head_sha256'] != head or
                retained['review_required'] !=
                    (retained_outcome not in
                        ('CHECKPOINT_COMMITTED', 'RETRY_REQUIRED')) or
                retained['completed'] !=
                    (retained_outcome == 'CHECKPOINT_COMMITTED') or
                retained['emergency_stop_prior_head_sha256'] !=
                    state['emergency_stop_prior_head_sha256'] or
                any(retained[flag] is not False for flag in FLAGS)):
            _fail('RESULT_ACKNOWLEDGEMENT_UNCERTAIN')
        result = dict(retained, duplicate_result=False)
        try:
            require_file_identities((budget_binding[0],),
                committed_identity,
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
            require_file_fingerprints((budget_binding[0],),
                (MAX_DATABASE_BYTES,), committed_fingerprint,
                'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_')
        except ValueError as error:
            raise ActivitySSEReconnectBudgetError(str(error)) from None
        require_budget_binding()
        return result

    def close_pending_for_outcome_uncertainty(self, *, evaluated_at,
            expected_head, confirm_outcome_uncertain=False,
            confirm_no_retry=False):
        """Permanently close one pending attempt after clock uncertainty.

        This operator-reviewed path receives no credentials, cursor store,
        provider opener, or authority callback. It records only a terminal
        review-required result and cannot schedule or reserve another attempt.
        Exact replay supports a lost acknowledgement without another write.
        """
        now = _clock(evaluated_at)
        expected = _digest(expected_head, 'EXPECTED_HEAD_INVALID')
        budget_binding = (self.path, self.account_sha256)

        def require_budget_binding():
            if not _budget_binding_matches(self, budget_binding):
                _fail('STORE_BINDING_CHANGED')

        if confirm_outcome_uncertain is not True:
            _fail('OUTCOME_UNCERTAIN_CONFIRMATION_REQUIRED')
        if confirm_no_retry is not True:
            _fail('OUTCOME_UNCERTAIN_NO_RETRY_CONFIRMATION_REQUIRED')
        current = self.inspect()
        require_budget_binding()
        pending = (current['pending_token'] == expected and
            current['head_sha256'] == expected and
            not current['review_required'] and not current['completed'])
        duplicate = (current['pending_token'] is None and
            current['head_sha256'] == current['last_result_head_sha256'] and
            current['last_attempt_head_sha256'] == expected and
            current['review_required'] and not current['completed'] and
            current['last_outcome'] == 'REVIEW_REQUIRED' and
            current['last_detail_code'] == 'OUTCOME_CLOCK_UNCERTAIN')
        if not pending and not duplicate:
            _fail('HEAD_CHANGED')
        if now < current['last_evaluated_at']:
            _fail('CLOCK_REGRESSION')
        retained = self.finish(expected, evaluated_at=now,
            outcome='REVIEW_REQUIRED',
            detail_code='OUTCOME_CLOCK_UNCERTAIN')
        require_budget_binding()
        if (not retained['review_required'] or retained['completed'] or
                retained['pending_token'] is not None or
                retained['last_attempt_head_sha256'] != expected or
                retained['last_outcome'] != 'REVIEW_REQUIRED' or
                retained['last_detail_code'] !=
                    'OUTCOME_CLOCK_UNCERTAIN' or
                retained['next_allowed_at'] != 0):
            _fail('OUTCOME_UNCERTAIN_CLOSE_UNCERTAIN')
        return retained, retained['duplicate_result']

    def abort_pending_for_emergency_stop(self, *, evaluated_at,
            expected_head, emergency_stop_check,
            confirm_emergency_stop_abort=False):
        """Durably retire one pending attempt while the stop is active.

        This local-only path never receives credentials or cursor evidence and
        cannot contact the provider. Exact replay supports recovery when the
        abort result committed but its acknowledgement was lost.
        """
        now = _clock(evaluated_at)
        expected = _digest(expected_head, 'EXPECTED_HEAD_INVALID')
        budget_binding = (self.path, self.account_sha256)

        def require_budget_binding():
            if not _budget_binding_matches(self, budget_binding):
                _fail('STORE_BINDING_CHANGED')

        if confirm_emergency_stop_abort is not True:
            _fail('EMERGENCY_STOP_ABORT_CONFIRMATION_REQUIRED')
        if not callable(emergency_stop_check):
            _fail('EMERGENCY_STOP_CHECK_INVALID')

        def stop_active():
            try:
                return emergency_stop_check() is True
            except Exception:
                return False

        active = stop_active()
        require_budget_binding()
        if not active:
            _fail('EMERGENCY_STOP_NOT_ACTIVE')
        current = self.inspect()
        require_budget_binding()
        duplicate = current['head_sha256'] != expected
        if duplicate:
            if (current['pending_token'] is not None or
                    not current['review_required'] or current['completed'] or
                    current['last_attempt_head_sha256'] != expected or
                    current['last_outcome'] != 'REVIEW_REQUIRED' or
                    current['last_detail_code'] != 'EMERGENCY_STOP_ACTIVE'):
                _fail('HEAD_CHANGED')
            return current, True
        if (current['pending_token'] is None or current['review_required'] or
                current['completed']):
            _fail('PENDING_RECONNECT_MISSING')
        if now < current['last_evaluated_at']:
            _fail('CLOCK_REGRESSION')
        # Re-sample immediately before the exact-token transactional result.
        # A lifted, indeterminate, or failing stop check cannot mutate state.
        active = stop_active()
        require_budget_binding()
        if not active:
            _fail('EMERGENCY_STOP_NOT_ACTIVE')
        retained = self.finish(current['pending_token'], evaluated_at=now,
            outcome='REVIEW_REQUIRED', detail_code='EMERGENCY_STOP_ACTIVE')
        require_budget_binding()
        if (not retained['review_required'] or retained['completed'] or
                retained['last_attempt_head_sha256'] != expected or
                retained['last_outcome'] != 'REVIEW_REQUIRED' or
                retained['last_detail_code'] != 'EMERGENCY_STOP_ACTIVE'):
            _fail('EMERGENCY_STOP_ABORT_UNCERTAIN')
        return retained, False

    def close_waiting_retry_for_emergency_stop(self, *, evaluated_at,
            expected_head, emergency_stop_check,
            confirm_emergency_stop_close=False):
        """Close a retry-waiting episode without reserving another attempt."""
        now = _clock(evaluated_at)
        expected = _digest(expected_head, 'EXPECTED_HEAD_INVALID')
        budget_binding = (self.path, self.account_sha256)

        def require_budget_binding():
            if not _budget_binding_matches(self, budget_binding):
                _fail('STORE_BINDING_CHANGED')

        if confirm_emergency_stop_close is not True:
            _fail('EMERGENCY_STOP_CLOSE_CONFIRMATION_REQUIRED')
        if not callable(emergency_stop_check):
            _fail('EMERGENCY_STOP_CHECK_INVALID')

        def stop_active():
            try:
                return emergency_stop_check() is True
            except Exception:
                return False

        active = stop_active()
        require_budget_binding()
        if not active:
            _fail('EMERGENCY_STOP_NOT_ACTIVE')
        current = self.inspect()
        require_budget_binding()
        duplicate = current['head_sha256'] != expected
        if duplicate:
            if (current['pending_token'] is not None or
                    not current['review_required'] or current['completed'] or
                    current['emergency_stop_prior_head_sha256'] != expected or
                    current['last_outcome'] != 'REVIEW_REQUIRED' or
                    current['last_detail_code'] != 'EMERGENCY_STOP_ACTIVE'):
                _fail('HEAD_CHANGED')
            return current, True
        if (current['pending_token'] is not None or
                current['review_required'] or current['completed'] or
                current['attempts'] <= 0 or
                current['last_outcome'] != 'RETRY_REQUIRED' or
                current['next_allowed_at'] <= 0):
            _fail('WAITING_RETRY_MISSING')
        if now < current['last_evaluated_at']:
            _fail('CLOCK_REGRESSION')
        body = dict(kind='EMERGENCY_STOP_CLOSE', policy=POLICY,
            account_sha256=self.account_sha256, evaluated_at=now,
            confirm_emergency_stop_close=True)
        with self._write_connection() as (db, _):
            with _transaction(db):
                state = self._load(db)
                if state['head_sha256'] != expected:
                    _fail('HEAD_CHANGED')
                if (state['pending_token'] is not None or
                        state['review_required'] or state['completed'] or
                        state['attempts'] <= 0 or
                        state['last_outcome'] != 'RETRY_REQUIRED' or
                        state['next_allowed_at'] <= 0):
                    _fail('WAITING_RETRY_CHANGED')
                active = stop_active()
                require_budget_binding()
                if not active:
                    _fail('EMERGENCY_STOP_NOT_ACTIVE')
                head = self._insert(db, 2 * state['attempts'] + 1,
                    body, state['head_sha256'])
                loaded = self._load(db)
                if (loaded['head_sha256'] != head or
                        not loaded['review_required'] or
                        loaded['emergency_stop_prior_head_sha256'] !=
                            expected or
                        loaded['last_detail_code'] !=
                            'EMERGENCY_STOP_ACTIVE'):
                    _fail('EMERGENCY_STOP_CLOSE_UNCERTAIN')
        require_budget_binding()
        retained = self.inspect()
        require_budget_binding()
        return retained, False


def collect_and_checkpoint_due(api_key, api_secret, *, expected_account_id,
        initial_events, reconnect_reason, cursor_store, expected_cursor_head,
        reconnect_budget, expected_budget_head, evaluated_at,
        confirm_reconnect_attempt=False, confirm_read_only_paper=False,
        confirm_cursor_checkpoint=False, opener=None, wall_clock=None,
        elapsed_clock=None, outcome_clock=None, permission_check=None,
        emergency_stop_check=None, credential_check=None):
    """Run one explicitly requested due attempt; never loop or sleep."""
    if type(cursor_store) is not ActivitySSECursorStore:
        _fail('CURSOR_STORE_INVALID')
    if type(reconnect_budget) is not ActivitySSEReconnectBudget:
        _fail('BUDGET_INVALID')
    if confirm_reconnect_attempt is not True:
        _fail('CONFIRMATION_REQUIRED')
    if confirm_read_only_paper is not True:
        _fail('READ_AUTHORIZATION_REQUIRED')
    if confirm_cursor_checkpoint is not True:
        _fail('CHECKPOINT_AUTHORIZATION_REQUIRED')
    if (type(reconnect_reason) is not str or
            reconnect_reason not in REASONS):
        _fail('RECONNECT_REASON_INVALID')
    if reconnect_budget.account_sha256 != cursor_store.account_sha256:
        _fail('ACCOUNT_DISAGREEMENT')
    if not callable(permission_check):
        _fail('PERMISSION_CHECK_INVALID')
    if not callable(emergency_stop_check):
        _fail('EMERGENCY_STOP_CHECK_INVALID')
    if not callable(credential_check):
        _fail('CREDENTIAL_CHECK_INVALID')
    cursor_binding = (cursor_store.path, cursor_store.account_sha256)
    budget_binding = (reconnect_budget.path,
        reconnect_budget.account_sha256)
    file_prefix = 'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_'
    try:
        journal_paths = check_path_set(
            (cursor_binding[0], budget_binding[0]), file_prefix)
    except ValueError as error:
        raise ActivitySSEReconnectBudgetError(str(error)) from None

    def require_store_bindings():
        if not _store_bindings_match(cursor_store, reconnect_budget,
                cursor_binding=cursor_binding,
                budget_binding=budget_binding):
            _fail('STORE_BINDING_CHANGED')

    result_clock = (outcome_clock if outcome_clock is not None else
        (wall_clock if wall_clock is not None else time.time))
    if not callable(result_clock):
        _fail('OUTCOME_CLOCK_INVALID')
    try:
        if emergency_stop_check() is not False:
            _fail('EMERGENCY_STOP_ACTIVE')
    except ActivitySSEReconnectBudgetError:
        require_store_bindings()
        raise
    except Exception:
        require_store_bindings()
        _fail('EMERGENCY_STOP_ACTIVE')
    require_store_bindings()
    before_head = _cursor_head_for_attempt(cursor_store)
    require_store_bindings()
    if before_head != expected_cursor_head:
        _fail('CURSOR_HEAD_CHANGED')
    reservation_before = _budget_state_for_attempt(reconnect_budget)
    require_store_bindings()
    reservation_preexisted = (
        reservation_before['head_sha256'] != expected_budget_head)
    try:
        reservation = reconnect_budget.begin(evaluated_at=evaluated_at,
            expected_cursor_head=expected_cursor_head,
            reconnect_reason=reconnect_reason,
            expected_head=expected_budget_head,
            emergency_stop_check=emergency_stop_check,
            confirm_reconnect_attempt=confirm_reconnect_attempt)
    except ActivitySSEReconnectBudgetError:
        require_store_bindings()
        raise
    except Exception:
        require_store_bindings()
        _fail('RESERVATION_STATE_UNCERTAIN')
    require_store_bindings()
    try:
        if type(reservation) is not dict:
            raise TypeError('reservation acknowledgement shape')
        token = _digest(reservation['token'], 'TOKEN_INVALID')
        head = _digest(reservation['head_sha256'], 'HEAD_INVALID')
        cursor_head = _digest(
            reservation['expected_cursor_head_sha256'],
            'CURSOR_HEAD_INVALID')
        attempt = reservation['attempt']
        duplicate = reservation['duplicate_reservation']
        request_authorized = reservation['provider_request_authorized']
        if (token != head or cursor_head != expected_cursor_head or
                type(attempt) is not int or
                not 1 <= attempt <= MAX_ATTEMPTS or
                type(duplicate) is not bool or
                type(request_authorized) is not bool or
                duplicate == request_authorized or
                duplicate is not reservation_preexisted or
                request_authorized is reservation_preexisted):
            raise ValueError('reservation acknowledgement disagreement')
    except Exception:
        # A malformed return may follow a committed BEGIN whose caller-side
        # acknowledgement was corrupted.  Do not infer that no reservation
        # exists and never construct a provider request from uncertain state.
        _fail('RESERVATION_STATE_UNCERTAIN')
    try:
        retained_reservation = _budget_state_for_attempt(reconnect_budget)
        require_store_bindings()
        if not _exact_pending_reservation(retained_reservation,
                token=token, attempt=attempt, cursor_head=cursor_head,
                expected_budget_head=expected_budget_head,
                evaluated_at=evaluated_at,
                reconnect_reason=reconnect_reason):
            raise ValueError('reservation acknowledgement not durable')
    except Exception:
        # A structurally valid acknowledgement is not request authority until
        # the private journal independently proves the exact pending BEGIN.
        _fail('RESERVATION_STATE_UNCERTAIN')
    if reservation['duplicate_reservation']:
        _fail('RESERVATION_REPLAY_REQUIRES_REVIEW')

    # Re-prove the exact pending reservation at every downstream permission
    # fence, including the transport's last checkpoint immediately before
    # ``opener.open``.  The journal can be changed by another cooperating
    # process after BEGIN acknowledgement; a stale token must never retain
    # provider-request authority in that interval.
    reservation_state_uncertain = False
    cursor_state_uncertain = False
    cursor_head_changed = False
    store_binding_changed = False

    def prove_control_state():
        """Re-prove the pending grant after one foreign callback."""
        nonlocal reservation_state_uncertain, store_binding_changed
        if not _store_bindings_match(cursor_store, reconnect_budget,
                cursor_binding=cursor_binding,
                budget_binding=budget_binding):
            store_binding_changed = True
            return False
        try:
            current = _budget_state_for_attempt(reconnect_budget)
            exact = _exact_pending_reservation(current,
                token=token, attempt=attempt, cursor_head=cursor_head,
                expected_budget_head=expected_budget_head,
                evaluated_at=evaluated_at,
                reconnect_reason=reconnect_reason)
        except Exception:
            exact = False
        if not exact:
            reservation_state_uncertain = True
            return False
        return True

    def request_pre_open_check():
        """Final crossed two-sample fence for both durable stores.

        A cooperating cursor writer can commit while the reservation journal
        is being replayed.  One cursor-then-budget sample would consequently
        return a stale cursor decision.  Repeat the crossed pair and require
        both exact values so a change during the first pair is observed before
        provider IO.  A change after the final sample remains outside this
        local sampled proof and is not represented as cross-process locking.
        """
        nonlocal cursor_state_uncertain, cursor_head_changed
        nonlocal store_binding_changed

        def prove_cursor_state():
            nonlocal cursor_state_uncertain, cursor_head_changed
            nonlocal store_binding_changed
            if not _store_bindings_match(cursor_store, reconnect_budget,
                    cursor_binding=cursor_binding,
                    budget_binding=budget_binding):
                store_binding_changed = True
                return False
            try:
                current_cursor_head = _cursor_head_for_attempt(cursor_store)
            except Exception:
                cursor_state_uncertain = True
                return False
            if current_cursor_head != expected_cursor_head:
                cursor_head_changed = True
                return False
            return True

        if not prove_cursor_state() or not prove_control_state():
            return None
        if not prove_cursor_state() or not prove_control_state():
            return None
        return True

    def guarded_control_check(callback):
        """Re-prove the pending grant after each callback.

        Transport samples permission, stop and credential callbacks in that
        order immediately before ``opener.open``.  Any one of those callbacks
        can run foreign code, so checking only before the callback leaves a
        final mutation window.  Always perform the store and exact-token proof
        after the callback, including on veto or exception.  The transport's
        dedicated final pre-open fence separately binds the cursor head.
        """
        try:
            decision = callback()
        except Exception:
            prove_control_state()
            raise
        if not prove_control_state():
            return None
        return decision

    def request_permission_check():
        return guarded_control_check(permission_check)

    def request_emergency_stop_check():
        return guarded_control_check(emergency_stop_check)

    def request_credential_check():
        return guarded_control_check(credential_check)

    options = dict(expected_account_id=expected_account_id,
        initial_events=initial_events, reconnect_reason=reconnect_reason,
        cursor_store=cursor_store, expected_cursor_head=expected_cursor_head,
        confirm_read_only_paper=confirm_read_only_paper,
        confirm_cursor_checkpoint=confirm_cursor_checkpoint, opener=opener,
        permission_check=request_permission_check,
        emergency_stop_check=request_emergency_stop_check,
        credential_check=request_credential_check,
        pre_open_check=request_pre_open_check,
        pre_open_guard=cursor_store.ownership)
    options['reconnect_reservation_token'] = token
    if wall_clock is not None:
        options['wall_clock'] = wall_clock
    if elapsed_clock is not None:
        options['elapsed_clock'] = elapsed_clock
    try:
        result = checkpoint.collect_and_checkpoint_once(api_key, api_secret,
            **options)
    except Exception as error:
        if (store_binding_changed or
                not _store_bindings_match(cursor_store, reconnect_budget,
                    cursor_binding=cursor_binding,
                    budget_binding=budget_binding)):
            _fail('STORE_BINDING_CHANGED')
        if cursor_state_uncertain:
            _fail('CURSOR_STATE_UNCERTAIN')
        if cursor_head_changed:
            _fail('CURSOR_HEAD_CHANGED')
        if reservation_state_uncertain:
            # The durable BEGIN no longer grants this caller authority.  Do
            # not overwrite a concurrent result or infer a retryable outcome.
            _fail('RESERVATION_STATE_UNCERTAIN')
        if _cursor_commit_durability_uncertain(error):
            # The cursor transaction committed, but its exact main-file flush
            # was not acknowledged.  A replay cannot prove that failed flush
            # durable, so preserve the store diagnostic and pending budget
            # without sampling clocks, reading the checkpoint, or finishing.
            raise
        try:
            completed_at = _outcome_time(result_clock, evaluated_at)
        except ActivitySSEReconnectBudgetError:
            require_store_bindings()
            # A failed request with no committed cursor transition needs no
            # completion-time backoff. Close it from the trusted reservation
            # timestamp so it cannot linger pending or acquire retry authority.
            # If the cursor moved, preserve the reservation for the existing
            # exact no-network checkpoint reconciliation path instead.
            after_head = _cursor_head_for_attempt(cursor_store)
            if after_head == expected_cursor_head:
                retained = _close_failed_clock_uncertainty(reconnect_budget,
                    reservation['token'], evaluated_at)
                _bind_failed_attempt_result_files(cursor_store,
                    reconnect_budget, journal_paths=journal_paths,
                    file_prefix=file_prefix,
                    require_store_bindings=require_store_bindings,
                    cursor_head=after_head, retained=retained,
                    token=reservation['token'], evaluated_at=evaluated_at,
                    outcome='REVIEW_REQUIRED',
                    detail='OUTCOME_CLOCK_UNCERTAIN',
                    provider_retry_after=0)
            else:
                checkpoint_binding = \
                    _recover_checkpoint_binding_for_attempt(cursor_store,
                        token=token,
                        expected_cursor_head=expected_cursor_head)
                if checkpoint_binding['head_sha256'] != after_head:
                    _fail('CHECKPOINT_STATE_UNCERTAIN')
                _bind_pending_checkpoint_files(cursor_store,
                    reconnect_budget, journal_paths=journal_paths,
                    file_prefix=file_prefix,
                    require_store_bindings=require_store_bindings,
                    checkpoint_binding=checkpoint_binding, token=token,
                    attempt=attempt,
                    expected_cursor_head=expected_cursor_head,
                    expected_budget_head=expected_budget_head,
                    evaluated_at=evaluated_at,
                    reconnect_reason=reconnect_reason)
            raise
        require_store_bindings()
        after_head = _cursor_head_for_attempt(cursor_store)
        require_store_bindings()
        if after_head != expected_cursor_head:
            # The checkpoint call may have raised after its durable cursor
            # commit.  Do not overwrite an exactly recoverable split state
            # with a generic uncertainty result.  Preserve the pending budget
            # only when the cursor cold replay proves this attempt's prior
            # head and reservation, then require explicit no-network recovery.
            checkpoint_binding = _recover_checkpoint_binding_for_attempt(
                cursor_store, token=token,
                expected_cursor_head=expected_cursor_head)
            if checkpoint_binding['head_sha256'] != after_head:
                _fail('CHECKPOINT_STATE_UNCERTAIN')
            _bind_pending_checkpoint_files(cursor_store, reconnect_budget,
                journal_paths=journal_paths, file_prefix=file_prefix,
                require_store_bindings=require_store_bindings,
                checkpoint_binding=checkpoint_binding, token=token,
                attempt=attempt,
                expected_cursor_head=expected_cursor_head,
                expected_budget_head=expected_budget_head,
                evaluated_at=evaluated_at,
                reconnect_reason=reconnect_reason)
            # The durable checkpoint is recoverable, but the original
            # exception is not a safe public diagnostic: it may contain
            # provider, transport or private implementation detail.  Retain
            # the exact split state for explicit no-network reconciliation
            # and surface only one fixed typed acknowledgement failure.
            _fail('CHECKPOINT_ACKNOWLEDGEMENT_LOST')
        code = str(error)
        provider_retry_after = (error.provider_retry_after_seconds
            if isinstance(error, ActivitySSETransportError) else 0)
        if code in RETRYABLE_ERRORS and reservation['attempt'] < MAX_ATTEMPTS:
            outcome, detail = 'RETRY_REQUIRED', code
        else:
            outcome, detail = 'REVIEW_REQUIRED', 'NONRETRYABLE_FAILURE'
        if outcome != 'RETRY_REQUIRED':
            provider_retry_after = 0
        retained, _ = _finish_with_exact_recovery(reconnect_budget,
            lambda: reconnect_budget.finish(reservation['token'],
                evaluated_at=completed_at, outcome=outcome,
                detail_code=detail,
                emergency_stop_check=emergency_stop_check,
                provider_retry_after_seconds=provider_retry_after),
            'RESULT_RECORD_UNCERTAIN')
        require_store_bindings()
        if not _exact_failure_result(retained, reservation['token'],
                completed_at, outcome, detail, provider_retry_after):
            _fail('RESULT_RECORD_UNCERTAIN')

        # A failed provider attempt still returns a durable scheduling
        # decision to its caller (by re-raising the typed provider failure).
        _bind_failed_attempt_result_files(cursor_store, reconnect_budget,
            journal_paths=journal_paths, file_prefix=file_prefix,
            require_store_bindings=require_store_bindings,
            cursor_head=after_head, retained=retained,
            token=reservation['token'], evaluated_at=completed_at,
            outcome=outcome, detail=detail,
            provider_retry_after=provider_retry_after)
        raise
    require_store_bindings()
    try:
        checkpoint_binding = _checkpoint_binding_for_attempt(cursor_store,
            result, token=token, expected_cursor_head=expected_cursor_head,
            expected_actual_provider_access=opener is None)
    except ActivitySSEReconnectBudgetError:
        require_store_bindings()
        after_head = _cursor_head_for_attempt(cursor_store)
        require_store_bindings()
        if after_head != expected_cursor_head:
            # A malformed return is not evidence, but the cursor journal may
            # still prove that this exact attempt committed. Preserve that
            # recoverable split state only after the same two-file proof used
            # for a completely lost acknowledgement, then retain the fixed
            # acknowledgement diagnostic from the original validation.
            checkpoint_binding = _recover_checkpoint_binding_for_attempt(
                cursor_store, token=token,
                expected_cursor_head=expected_cursor_head)
            if checkpoint_binding['head_sha256'] != after_head:
                _fail('CHECKPOINT_STATE_UNCERTAIN')
            _bind_pending_checkpoint_files(cursor_store, reconnect_budget,
                journal_paths=journal_paths, file_prefix=file_prefix,
                require_store_bindings=require_store_bindings,
                checkpoint_binding=checkpoint_binding, token=token,
                attempt=attempt,
                expected_cursor_head=expected_cursor_head,
                expected_budget_head=expected_budget_head,
                evaluated_at=evaluated_at,
                reconnect_reason=reconnect_reason)
        else:
            retained = _close_checkpoint_state_uncertainty(
                reconnect_budget, token, evaluated_at)
            require_store_bindings()
            _bind_failed_attempt_result_files(cursor_store,
                reconnect_budget, journal_paths=journal_paths,
                file_prefix=file_prefix,
                require_store_bindings=require_store_bindings,
                cursor_head=after_head, retained=retained, token=token,
                evaluated_at=evaluated_at,
                outcome='CHECKPOINT_UNCERTAIN',
                detail='CHECKPOINT_STATE_UNCERTAIN',
                provider_retry_after=0)
        raise
    require_store_bindings()
    try:
        completed_at = _outcome_time(result_clock, evaluated_at)
    except ActivitySSEReconnectBudgetError:
        require_store_bindings()
        _bind_pending_checkpoint_files(cursor_store, reconnect_budget,
            journal_paths=journal_paths, file_prefix=file_prefix,
            require_store_bindings=require_store_bindings,
            checkpoint_binding=checkpoint_binding, token=token,
            attempt=attempt, expected_cursor_head=expected_cursor_head,
            expected_budget_head=expected_budget_head,
            evaluated_at=evaluated_at, reconnect_reason=reconnect_reason)
        raise
    require_store_bindings()
    retained, result_acknowledgement_recovered = \
        _finish_with_exact_recovery(reconnect_budget,
        lambda: reconnect_budget.finish(reservation['token'],
            evaluated_at=completed_at, outcome='CHECKPOINT_COMMITTED',
            detail_code='SUCCESS',
            checkpoint_head_sha256=checkpoint_binding['head_sha256'],
            checkpoint_receipt_sha256=
                checkpoint_binding['checkpoint_receipt_sha256']),
        'RESULT_RECORD_UNCERTAIN')
    require_store_bindings()

    # Both durable writes are complete. Pin their exact settled bytes before
    # invoking any later semantic reader: a reader that mutates either
    # journal and then raises must not hide the changed file behind generic
    # result uncertainty.
    try:
        journal_identities = capture_file_identities(
            journal_paths, file_prefix)
        journal_fingerprints = capture_file_fingerprints(journal_paths,
            (MAX_CURSOR_DATABASE_BYTES, MAX_DATABASE_BYTES), file_prefix)
    except ValueError as error:
        raise ActivitySSEReconnectBudgetError(str(error)) from None

    def require_journal_files():
        try:
            require_file_identities(journal_paths, journal_identities,
                file_prefix)
            require_file_fingerprints(journal_paths,
                (MAX_CURSOR_DATABASE_BYTES, MAX_DATABASE_BYTES),
                journal_fingerprints, file_prefix)
        except ValueError as error:
            raise ActivitySSEReconnectBudgetError(str(error)) from None
        require_store_bindings()

    try:
        stable_checkpoint_binding = _validated_checkpoint_binding(
            cursor_store, cursor_store.latest_checkpoint_binding(),
            'RESULT_RECORD_UNCERTAIN')
    except Exception:
        require_journal_files()
        _fail('RESULT_RECORD_UNCERTAIN')
    require_journal_files()
    try:
        stable_result = _inspect_after_result_error(reconnect_budget,
            'RESULT_RECORD_UNCERTAIN')
    except Exception:
        require_journal_files()
        raise
    require_journal_files()
    if (stable_checkpoint_binding != checkpoint_binding or
            not _same_result_head(stable_result, retained) or
            not _exact_checkpoint_result(stable_result,
                reservation['token'], checkpoint_binding['head_sha256'],
                checkpoint_binding['checkpoint_receipt_sha256'],
                completed_at)):
        _fail('RESULT_RECORD_UNCERTAIN')

    try:
        confirmed_checkpoint_binding = _validated_checkpoint_binding(
            cursor_store, cursor_store.latest_checkpoint_binding(),
            'RESULT_RECORD_UNCERTAIN')
    except Exception:
        require_journal_files()
        _fail('RESULT_RECORD_UNCERTAIN')
    require_journal_files()
    try:
        confirmed_result = _inspect_after_result_error(reconnect_budget,
            'RESULT_RECORD_UNCERTAIN')
    except Exception:
        require_journal_files()
        raise
    require_journal_files()
    if (confirmed_checkpoint_binding != checkpoint_binding or
            not _same_result_head(confirmed_result, stable_result) or
            not _exact_checkpoint_result(confirmed_result,
                reservation['token'], checkpoint_binding['head_sha256'],
                checkpoint_binding['checkpoint_receipt_sha256'],
                completed_at)):
        _fail('RESULT_RECORD_UNCERTAIN')
    acknowledgement = dict(result,
        mode='EXPLICIT_ALPACA_ACTIVITY_SSE_RECONNECT_ATTEMPT',
        reconnect_budget_policy=POLICY,
        reconnect_attempt_number=reservation['attempt'],
        reconnect_attempt_cap=MAX_ATTEMPTS,
        bounded_backoff_enforced=True, caller_driven_attempt=True,
        emergency_stop_admission_fenced=True,
        emergency_stop_sampled_before_reservation=True,
        result_acknowledgement_recovered=
            result_acknowledgement_recovered,
        automatic_retry=False, automatic_reconnect_performed=False,
        automatic_backoff_verified=False, actual_vault_access=False,
        ledger_applied=False, **{flag: False for flag in FLAGS},
        reconnect_budget_head_sha256=confirmed_result['head_sha256'],
        reconnect_budget_completed=True)
    require_journal_files()
    return acknowledgement


def abort_pending_reconnect_for_emergency_stop(*, reconnect_budget,
        expected_budget_head, evaluated_at, emergency_stop_check,
        confirm_emergency_stop_abort=False):
    """Retire a pending reconnect without credentials, cursor I/O, or network."""
    if type(reconnect_budget) is not ActivitySSEReconnectBudget:
        _fail('BUDGET_INVALID')
    budget_binding = (reconnect_budget.path,
        reconnect_budget.account_sha256)
    retained, duplicate = _perform_control_closure(reconnect_budget,
        lambda: reconnect_budget.abort_pending_for_emergency_stop(
            evaluated_at=evaluated_at, expected_head=expected_budget_head,
            emergency_stop_check=emergency_stop_check,
            confirm_emergency_stop_abort=confirm_emergency_stop_abort),
        budget_binding=budget_binding, expected_head=expected_budget_head,
        evaluated_at=evaluated_at, detail='EMERGENCY_STOP_ACTIVE',
        waiting=False, code='EMERGENCY_STOP_ABORT_UNCERTAIN')
    return dict(mode=
            'EXPLICIT_ALPACA_ACTIVITY_SSE_RECONNECT_EMERGENCY_STOP_ABORT',
        status='REVIEW_REQUIRED', policy=POLICY,
        pending_reconnect_aborted=True, duplicate_abort=duplicate,
        explicit_emergency_stop_abort_confirmation=True,
        emergency_stop_observed_active=True,
        provider_request_performed=False, credential_access_performed=False,
        cursor_read_performed=False, cursor_write_performed=False,
        automatic_retry=False, automatic_reconnect_performed=False,
        reconnect_budget_head_sha256=retained['head_sha256'],
        **{flag: False for flag in FLAGS})


def close_pending_reconnect_for_outcome_uncertainty(*, reconnect_budget,
        expected_budget_head, evaluated_at,
        confirm_outcome_uncertain=False, confirm_no_retry=False):
    """Close a clock-uncertain attempt without external or cursor access."""
    if type(reconnect_budget) is not ActivitySSEReconnectBudget:
        _fail('BUDGET_INVALID')
    budget_binding = (reconnect_budget.path,
        reconnect_budget.account_sha256)
    retained, duplicate = _perform_control_closure(reconnect_budget,
        lambda: reconnect_budget.close_pending_for_outcome_uncertainty(
            evaluated_at=evaluated_at, expected_head=expected_budget_head,
            confirm_outcome_uncertain=confirm_outcome_uncertain,
            confirm_no_retry=confirm_no_retry),
        budget_binding=budget_binding, expected_head=expected_budget_head,
        evaluated_at=evaluated_at, detail='OUTCOME_CLOCK_UNCERTAIN',
        waiting=False, code='OUTCOME_UNCERTAIN_CLOSE_UNCERTAIN')
    return dict(mode=
            'EXPLICIT_ALPACA_ACTIVITY_SSE_RECONNECT_OUTCOME_UNCERTAIN_CLOSE',
        status='REVIEW_REQUIRED', policy=POLICY,
        pending_outcome_closed=True, duplicate_close=duplicate,
        explicit_outcome_uncertainty_confirmation=True,
        explicit_no_retry_confirmation=True,
        outcome_uncertainty_preserved=True,
        provider_request_performed=False, credential_access_performed=False,
        cursor_read_performed=False, cursor_write_performed=False,
        reconnect_attempt_reserved=False, reconnect_attempt_consumed=False,
        retry_scheduled=False, automatic_retry=False,
        automatic_reconnect_performed=False,
        reconnect_budget_head_sha256=retained['head_sha256'],
        **{flag: False for flag in FLAGS})


def close_waiting_reconnect_for_emergency_stop(*, reconnect_budget,
        expected_budget_head, evaluated_at, emergency_stop_check,
        confirm_emergency_stop_close=False):
    """Close a durable retry wait without credentials, cursor I/O, or network."""
    if type(reconnect_budget) is not ActivitySSEReconnectBudget:
        _fail('BUDGET_INVALID')
    budget_binding = (reconnect_budget.path,
        reconnect_budget.account_sha256)
    retained, duplicate = _perform_control_closure(reconnect_budget,
        lambda: reconnect_budget.close_waiting_retry_for_emergency_stop(
            evaluated_at=evaluated_at, expected_head=expected_budget_head,
            emergency_stop_check=emergency_stop_check,
            confirm_emergency_stop_close=confirm_emergency_stop_close),
        budget_binding=budget_binding, expected_head=expected_budget_head,
        evaluated_at=evaluated_at, detail='EMERGENCY_STOP_ACTIVE',
        waiting=True, code='EMERGENCY_STOP_CLOSE_UNCERTAIN')
    return dict(mode=
            'EXPLICIT_ALPACA_ACTIVITY_SSE_RECONNECT_EMERGENCY_STOP_CLOSE',
        status='REVIEW_REQUIRED', policy=POLICY,
        waiting_retry_closed=True, duplicate_close=duplicate,
        explicit_emergency_stop_close_confirmation=True,
        emergency_stop_observed_active=True,
        provider_request_performed=False, credential_access_performed=False,
        cursor_read_performed=False, cursor_write_performed=False,
        reconnect_attempt_reserved=False, reconnect_attempt_consumed=False,
        automatic_retry=False, automatic_reconnect_performed=False,
        reconnect_budget_head_sha256=retained['head_sha256'],
        **{flag: False for flag in FLAGS})


def reconcile_pending_checkpoint(*, cursor_store, reconnect_budget,
        expected_budget_head, expected_checkpoint_head, evaluated_at,
        confirm_checkpoint_reconciliation=False):
    """Close one pending attempt only from its exact bound cursor receipt.

    This recovery path performs no provider or credential access and never
    retries the network request.  It exists solely for a process death after
    the cursor checkpoint committed but before the reconnect budget recorded
    that exact result.
    """
    if confirm_checkpoint_reconciliation is not True:
        _fail('RECONCILIATION_CONFIRMATION_REQUIRED')
    if type(cursor_store) is not ActivitySSECursorStore:
        _fail('CURSOR_STORE_INVALID')
    if type(reconnect_budget) is not ActivitySSEReconnectBudget:
        _fail('BUDGET_INVALID')
    budget_head = _digest(expected_budget_head, 'EXPECTED_HEAD_INVALID')
    checkpoint_head = _digest(expected_checkpoint_head,
        'CHECKPOINT_HEAD_INVALID')
    now = _clock(evaluated_at)
    if reconnect_budget.account_sha256 != cursor_store.account_sha256:
        _fail('ACCOUNT_DISAGREEMENT')
    budget_binding = (reconnect_budget.path,
        reconnect_budget.account_sha256)
    cursor_binding = (cursor_store.path, cursor_store.account_sha256)
    file_prefix = 'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_'
    try:
        journal_paths = check_path_set(
            (cursor_binding[0], budget_binding[0]), file_prefix)
        journal_identities = capture_file_identities(
            journal_paths, file_prefix)
        cursor_fingerprint = capture_file_fingerprints(
            (journal_paths[0],), (MAX_CURSOR_DATABASE_BYTES,), file_prefix)
        initial_budget_fingerprint = capture_file_fingerprints(
            (journal_paths[1],), (MAX_DATABASE_BYTES,), file_prefix)
    except ValueError as error:
        raise ActivitySSEReconnectBudgetError(str(error)) from None

    def require_store_bindings():
        if not _store_bindings_match(cursor_store, reconnect_budget,
                cursor_binding=cursor_binding,
                budget_binding=budget_binding):
            _fail('STORE_BINDING_CHANGED')

    def require_journal_files(budget_fingerprint=None):
        """Retain the exact two-file reconciliation scope through return."""
        try:
            require_file_identities(journal_paths, journal_identities,
                file_prefix)
            require_file_fingerprints((journal_paths[0],),
                (MAX_CURSOR_DATABASE_BYTES,), cursor_fingerprint,
                file_prefix)
            if budget_fingerprint is not None:
                require_file_fingerprints((journal_paths[1],),
                    (MAX_DATABASE_BYTES,), budget_fingerprint, file_prefix)
        except ValueError as error:
            raise ActivitySSEReconnectBudgetError(str(error)) from None
        require_store_bindings()

    try:
        state = _validated_budget_view(reconnect_budget,
            reconnect_budget.inspect(), 'RECOVERY_STATE_UNCERTAIN')
    except Exception:
        # A failing reader is not allowed to hide a same-inode change to
        # either journal behind the more general semantic-review diagnostic.
        # No local result has been committed yet, so the entry fingerprints
        # remain the exact expected two-file scope on this exceptional exit.
        require_journal_files(initial_budget_fingerprint)
        _fail('RECOVERY_STATE_UNCERTAIN')
    require_journal_files(initial_budget_fingerprint)
    try:
        duplicate = state['head_sha256'] != budget_head
        if duplicate:
            if (not state['completed'] or state['review_required'] or
                    state['last_attempt_head_sha256'] != budget_head or
                    state['checkpoint_head_sha256'] != checkpoint_head):
                _fail('HEAD_CHANGED')
            reservation_token = budget_head
        else:
            if (state['pending_token'] is None or state['completed'] or
                    state['review_required']):
                _fail('PENDING_CHECKPOINT_MISSING')
            reservation_token = state['pending_token']
    except ActivitySSEReconnectBudgetError:
        raise
    except (AttributeError, IndexError, KeyError, TypeError):
        _fail('RECOVERY_STATE_UNCERTAIN')
    try:
        retained = _validated_checkpoint_binding(cursor_store,
            cursor_store.latest_checkpoint_binding(),
            'CURSOR_BINDING_REVIEW_FAILED')
        retained_head = _digest(retained['head_sha256'],
            'CURSOR_BINDING_REVIEW_FAILED')
        retained_expected = _digest(retained['expected_head_sha256'],
            'CURSOR_BINDING_REVIEW_FAILED')
        reservation_bound = retained['reconnect_reservation_bound']
        transport_bound = retained['transport_input_bound']
        complete_counts_bound = retained['complete_review_counts_bound']
        if (type(reservation_bound) is not bool or
                type(transport_bound) is not bool or
                type(complete_counts_bound) is not bool):
            _fail('CURSOR_BINDING_REVIEW_FAILED')
        retained_reservation = (None if not reservation_bound else _digest(
            retained['reconnect_reservation_sha256'],
            'CURSOR_BINDING_REVIEW_FAILED'))
        binding_matches = (
            retained_head == checkpoint_head and
            retained_expected ==
                state['expected_cursor_head_sha256'] and
            reservation_bound is True and
            transport_bound is True and
            complete_counts_bound is True and
            retained_reservation == sha(reservation_token))
    except Exception:
        # Preserve the entry file proof on exceptional cursor-review exits as
        # well as successful ones.  A reader that changes a journal and then
        # raises must surface FILE_SET_CHANGED before the pending reservation
        # can be mistaken for an ordinary binding-review failure.
        require_journal_files(initial_budget_fingerprint)
        _fail('CURSOR_BINDING_REVIEW_FAILED')
    require_journal_files(initial_budget_fingerprint)
    if not binding_matches:
        _fail('CHECKPOINT_BINDING_DISAGREEMENT')
    result_acknowledgement_recovered = False
    if duplicate:
        if (state['checkpoint_receipt_sha256'] !=
                retained['checkpoint_receipt_sha256']):
            _fail('CHECKPOINT_BINDING_DISAGREEMENT')
        recovered = state
    else:
        require_journal_files(initial_budget_fingerprint)
        recovered, result_acknowledgement_recovered = \
            _finish_with_exact_recovery(reconnect_budget,
            lambda: reconnect_budget.finish(state['pending_token'],
                evaluated_at=now, outcome='CHECKPOINT_COMMITTED',
                detail_code='SUCCESS',
                checkpoint_head_sha256=retained['head_sha256'],
                checkpoint_receipt_sha256=
                    retained['checkpoint_receipt_sha256']),
            'RECOVERY_RESULT_UNCERTAIN')
        require_store_bindings()
    try:
        settled_budget_fingerprint = (initial_budget_fingerprint if duplicate
            else capture_file_fingerprints(
                (journal_paths[1],), (MAX_DATABASE_BYTES,), file_prefix))
    except ValueError as error:
        raise ActivitySSEReconnectBudgetError(str(error)) from None
    require_journal_files(settled_budget_fingerprint)
    try:
        unchanged = _validated_checkpoint_binding(cursor_store,
            cursor_store.latest_checkpoint_binding(),
            'RECOVERY_RESULT_UNCERTAIN')
    except Exception:
        # Once the expected result commits, later readers must not be able to
        # rewrite either settled journal and hide that change behind a generic
        # recovery diagnostic.  The cursor is still entry-pinned and the
        # budget is pinned to the exact post-result bytes captured above.
        require_journal_files(settled_budget_fingerprint)
        _fail('RECOVERY_RESULT_UNCERTAIN')
    require_journal_files(settled_budget_fingerprint)
    try:
        stable = _inspect_after_result_error(reconnect_budget,
            'RECOVERY_RESULT_UNCERTAIN')
    except Exception:
        require_journal_files(settled_budget_fingerprint)
        raise
    require_journal_files(settled_budget_fingerprint)
    result_time = None if duplicate else now
    if (unchanged != retained or
            not _same_result_head(stable, recovered) or
            not _exact_checkpoint_result(stable, reservation_token,
                retained['head_sha256'],
                retained['checkpoint_receipt_sha256'], result_time)):
        _fail('RECOVERY_RESULT_UNCERTAIN')
    try:
        confirmed_checkpoint = _validated_checkpoint_binding(cursor_store,
            cursor_store.latest_checkpoint_binding(),
            'RECOVERY_RESULT_UNCERTAIN')
        confirmed_budget = _inspect_after_result_error(reconnect_budget,
            'RECOVERY_RESULT_UNCERTAIN')
    except Exception:
        require_journal_files(settled_budget_fingerprint)
        _fail('RECOVERY_RESULT_UNCERTAIN')
    require_journal_files(settled_budget_fingerprint)
    if (confirmed_checkpoint != retained or confirmed_budget != stable or
            not _exact_checkpoint_result(confirmed_budget,
                reservation_token, retained['head_sha256'],
                retained['checkpoint_receipt_sha256'], result_time)):
        _fail('RECOVERY_RESULT_UNCERTAIN')
    result = dict(mode=
            'EXPLICIT_ALPACA_ACTIVITY_SSE_RECONNECT_RESULT_RECOVERY',
        status='REVIEW_REQUIRED', policy=POLICY,
        pending_checkpoint_reconciled=True,
        duplicate_recovery=duplicate,
        result_acknowledgement_recovered=
            result_acknowledgement_recovered,
        explicit_reconciliation_confirmation=True,
        provider_request_performed=False, automatic_retry=False,
        automatic_reconnect_performed=False,
        reconnect_budget_head_sha256=confirmed_budget['head_sha256'],
        checkpoint_head_sha256=confirmed_checkpoint['head_sha256'],
        checkpoint_receipt_sha256=
            confirmed_checkpoint['checkpoint_receipt_sha256'],
        **{flag: False for flag in FLAGS})
    require_journal_files(settled_budget_fingerprint)
    return result


def fixture_report():
    """Disposable timeout/backoff/success fixture; injected network only."""
    import copy
    from email.message import Message
    import io
    import tempfile
    from urllib.error import HTTPError
    from nexus import sqlite_journal_guard as durability
    from nexus.alpaca_activity_sse_cursor_store import ZERO
    from nexus.alpaca_activity_sse_review import _event

    account = '01234567-89ab-cdef-0123-456789abcdef'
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
    raw = ''.join('data: ' + canonical(row) + '\n\n'
        for row in (copy.deepcopy(later_trade), later_fee)).encode()

    class Response:
        status = 200
        headers = {'Content-Type': 'text/event-stream'}
        def __init__(self, target):
            self.target = target
            self.body = io.BytesIO(raw)
            self.closed = False
        def __enter__(self): return self
        def __exit__(self, *args): self.closed = True
        def geturl(self): return self.target
        def read(self, size): return self.body.read(size)

    class Opener:
        def __init__(self, value):
            self.value = value
            self.requests = []
        def open(self, request, timeout):
            self.requests.append((request, timeout))
            if isinstance(self.value, BaseException):
                raise self.value
            return Response(request.full_url)

    class ProviderBackoffOpener:
        def __init__(self, status):
            self.status = status
            self.requests = []
            self.body = io.BytesIO(b'private fixture body')
        def open(self, request, timeout):
            self.requests.append((request, timeout))
            headers = Message()
            headers['Retry-After'] = '120'
            raise HTTPError(request.full_url, self.status,
                'private fixture reason',
                headers, self.body)

    with tempfile.TemporaryDirectory(prefix='nexus-sse-reconnect-budget-') as folder:
        root = Path(folder)
        cursor = ActivitySSECursorStore(root / 'cursor.sqlite3', account)
        budget = ActivitySSEReconnectBudget(root / 'budget.sqlite3', account)
        first = Opener(TimeoutError('fixture timeout'))
        common = dict(expected_account_id=account, initial_events=initial,
            reconnect_reason='CONNECTION_DROPPED', cursor_store=cursor,
            expected_cursor_head=ZERO, reconnect_budget=budget,
            confirm_reconnect_attempt=True, confirm_read_only_paper=True,
            confirm_cursor_checkpoint=True, wall_clock=lambda: 1000,
            elapsed_clock=lambda: 50, permission_check=lambda: True,
            emergency_stop_check=lambda: False,
            credential_check=lambda: True)
        replay_cursor = ActivitySSECursorStore(
            root / 'replay-cursor.sqlite3', account)
        replay_budget = ActivitySSEReconnectBudget(
            root / 'replay-budget.sqlite3', account)
        replay_reserved = replay_budget.begin(evaluated_at=998,
            expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=lambda: False,
            confirm_reconnect_attempt=True)
        replay_bytes = replay_budget.path.read_bytes()
        replay_ack = replay_budget.begin(evaluated_at=998,
            expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=lambda: False,
            confirm_reconnect_attempt=True)
        replay_opener = Opener(raw)
        replay_code = None
        try:
            collect_and_checkpoint_due('fixture_key_only_123',
                'fixture_secret_only_123', expected_budget_head=ZERO,
                evaluated_at=998, opener=replay_opener,
                **dict(common, cursor_store=replay_cursor,
                    reconnect_budget=replay_budget,
                    wall_clock=lambda: 998))
        except ActivitySSEReconnectBudgetError as error:
            replay_code = str(error)
        blocked_cursor = ActivitySSECursorStore(
            root / 'blocked-cursor.sqlite3', account)
        blocked_budget = ActivitySSEReconnectBudget(
            root / 'blocked-budget.sqlite3', account)
        blocked_opener = Opener(raw)
        blocked_code = None
        try:
            collect_and_checkpoint_due('fixture_key_only_123',
                'fixture_secret_only_123', expected_budget_head=ZERO,
                evaluated_at=999, opener=blocked_opener,
                **dict(common, cursor_store=blocked_cursor,
                    reconnect_budget=blocked_budget,
                    emergency_stop_check=lambda: True))
        except ActivitySSEReconnectBudgetError as error:
            blocked_code = str(error)
        control_cursor = ActivitySSECursorStore(
            root / 'control-cursor.sqlite3', account)
        control_budget = ActivitySSEReconnectBudget(
            root / 'control-budget.sqlite3', account)
        control_opener = Opener(raw)
        control_samples = []
        def mutate_reservation_from_credential_check():
            control_samples.append(True)
            if len(control_samples) == 2:
                state = control_budget.inspect()
                control_budget.finish(state['pending_token'],
                    evaluated_at=999, outcome='REVIEW_REQUIRED',
                    detail_code='CONCURRENT_CREDENTIAL_REVIEW')
            return True
        control_code = None
        try:
            collect_and_checkpoint_due('fixture_key_only_123',
                'fixture_secret_only_123', expected_budget_head=ZERO,
                evaluated_at=999, opener=control_opener,
                **dict(common, cursor_store=control_cursor,
                    reconnect_budget=control_budget,
                    credential_check=
                        mutate_reservation_from_credential_check,
                    wall_clock=lambda: 999))
        except ActivitySSEReconnectBudgetError as error:
            control_code = str(error)
        control_state = control_budget.inspect()
        cursor_control_cursor = ActivitySSECursorStore(
            root / 'cursor-control-cursor.sqlite3', account)
        cursor_control_budget = ActivitySSEReconnectBudget(
            root / 'cursor-control-budget.sqlite3', account)
        cursor_control_opener = Opener(raw)
        first_replay = [copy.deepcopy(first_fee), copy.deepcopy(later_trade)]
        first_review = checkpoint.reconnect.review(
            [first_trade, first_fee], first_replay,
            expected_account_id=account,
            persisted_event_id=first_fee['event_id'],
            reconnect_since_id=first_fee['event_id'],
            reconnect_reason='CONNECTION_DROPPED')
        cursor_control_first = cursor_control_cursor.checkpoint(first_review,
            previous_cursor=first_fee['event_id'],
            next_cursor=later_trade['event_id'], expected_head=ZERO)
        later_replay = [copy.deepcopy(later_trade), copy.deepcopy(later_fee)]
        later_review = checkpoint.reconnect.review(initial, later_replay,
            expected_account_id=account,
            persisted_event_id=later_trade['event_id'],
            reconnect_since_id=later_trade['event_id'],
            reconnect_reason='CONNECTION_DROPPED')
        cursor_control_samples = []
        def advance_cursor_from_permission_check():
            cursor_control_samples.append(True)
            if len(cursor_control_samples) == 2:
                cursor_control_cursor.checkpoint(later_review,
                    previous_cursor=later_trade['event_id'],
                    next_cursor=later_fee['event_id'],
                    expected_head=cursor_control_first['head_sha256'])
            return True
        cursor_control_code = None
        try:
            collect_and_checkpoint_due('fixture_key_only_123',
                'fixture_secret_only_123', expected_budget_head=ZERO,
                evaluated_at=999, opener=cursor_control_opener,
                **dict(common, cursor_store=cursor_control_cursor,
                    reconnect_budget=cursor_control_budget,
                    expected_cursor_head=
                        cursor_control_first['head_sha256'],
                    permission_check=advance_cursor_from_permission_check,
                    wall_clock=lambda: 999))
        except ActivitySSEReconnectBudgetError as error:
            cursor_control_code = str(error)
        cursor_control_state = cursor_control_budget.inspect()
        cursor_control_retained = cursor_control_cursor.inspect()
        cross_cursor = ActivitySSECursorStore(
            root / 'cross-cursor.sqlite3', account)
        cross_budget = ActivitySSEReconnectBudget(
            root / 'cross-budget.sqlite3', account)
        cross_opener = Opener(raw)
        cross_first = cross_cursor.checkpoint(first_review,
            previous_cursor=first_fee['event_id'],
            next_cursor=later_trade['event_id'], expected_head=ZERO)
        cross_original_inspect = cross_budget.inspect
        cross_sample = {'armed': False, 'advanced': False}
        def arm_cross_sample():
            cross_sample['armed'] = True
            return 50
        def advance_cursor_during_budget_replay():
            retained = cross_original_inspect()
            if cross_sample['armed'] and not cross_sample['advanced']:
                cross_sample['advanced'] = True
                # Deliberately bypass the cooperating ownership wrapper so
                # the crossed sample continues to cover an internal/unowned
                # writer independently of the new provider-open lease.
                cross_cursor._checkpoint_owned(later_review,
                    previous_cursor=later_trade['event_id'],
                    next_cursor=later_fee['event_id'],
                    expected_head=cross_first['head_sha256'])
            return retained
        cross_budget.inspect = advance_cursor_during_budget_replay
        cross_code = None
        try:
            collect_and_checkpoint_due('fixture_key_only_123',
                'fixture_secret_only_123', expected_budget_head=ZERO,
                evaluated_at=999, opener=cross_opener,
                **dict(common, cursor_store=cross_cursor,
                    reconnect_budget=cross_budget,
                    expected_cursor_head=cross_first['head_sha256'],
                    elapsed_clock=arm_cross_sample,
                    wall_clock=lambda: 999))
        except ActivitySSEReconnectBudgetError as error:
            cross_code = str(error)
        cross_budget.inspect = cross_original_inspect
        cross_cursor_retained = cross_cursor.inspect()
        cross_budget_retained = cross_budget.inspect()
        owner_cursor = ActivitySSECursorStore(
            root / 'owner-cursor.sqlite3', account)
        owner_budget = ActivitySSEReconnectBudget(
            root / 'owner-budget.sqlite3', account)
        owner_first = owner_cursor.checkpoint(first_review,
            previous_cursor=first_fee['event_id'],
            next_cursor=later_trade['event_id'], expected_head=ZERO)
        class CompetingCheckpointOpener(Opener):
            def __init__(self):
                super().__init__(raw)
                self.competing_error = None
            def open(self, request, timeout):
                try:
                    owner_cursor.checkpoint(later_review,
                        previous_cursor=later_trade['event_id'],
                        next_cursor=later_fee['event_id'],
                        expected_head=owner_first['head_sha256'])
                except ValueError as error:
                    self.competing_error = str(error)
                return super().open(request, timeout)
        owner_opener = CompetingCheckpointOpener()
        owner_result = collect_and_checkpoint_due(
            'fixture_key_only_123', 'fixture_secret_only_123',
            expected_budget_head=ZERO, evaluated_at=999,
            opener=owner_opener,
            **dict(common, cursor_store=owner_cursor,
                reconnect_budget=owner_budget,
                expected_cursor_head=owner_first['head_sha256'],
                wall_clock=lambda: 999))
        owner_cursor_retained = owner_cursor.inspect()
        owner_budget_retained = owner_budget.inspect()
        release_cursor = ActivitySSECursorStore(
            root / 'release-cursor.sqlite3', account)
        release_budget = ActivitySSEReconnectBudget(
            root / 'release-budget.sqlite3', account)
        release_lock = release_cursor.path.resolve().with_name(
            release_cursor.path.name + '.owner.lock')
        class OwnerReleaseFailureOpener(Opener):
            def __init__(self):
                super().__init__(raw)
                self.response = None
            def open(self, request, timeout):
                self.requests.append((request, timeout))
                self.response = Response(request.full_url)
                return self.response
        release_opener = OwnerReleaseFailureOpener()
        original_release_ownership = release_cursor.ownership
        class OwnerReleaseFailure:
            """Portable late lease-release identity failure fixture."""
            def __init__(self):
                self.owner = original_release_ownership()
            def __enter__(self):
                entered = self.owner.__enter__()
                original_validate = entered.validate
                def validate():
                    if release_opener.response is not None:
                        raise ValueError(
                            'ALPACA_ACTIVITY_SSE_CURSOR_STORE_'
                            'OWNER_FILE_CHANGED')
                    return original_validate()
                entered.validate = validate
                return entered
            def __exit__(self, *args):
                return self.owner.__exit__(*args)
        release_cursor.ownership = OwnerReleaseFailure
        release_code = None
        try:
            collect_and_checkpoint_due(
                'fixture_key_only_123', 'fixture_secret_only_123',
                expected_budget_head=ZERO, evaluated_at=999,
                opener=release_opener,
                **dict(common, cursor_store=release_cursor,
                    reconnect_budget=release_budget,
                    wall_clock=lambda: 999))
        except ActivitySSETransportError as error:
            release_code = str(error)
        release_cursor_retained = release_cursor.inspect()
        release_budget_retained = release_budget.inspect()
        try:
            collect_and_checkpoint_due('fixture_key_only_123',
                'fixture_secret_only_123', expected_budget_head=ZERO,
                evaluated_at=1000, opener=first, **common)
        except ActivitySSETransportError:
            pass
        after_timeout = budget.inspect()
        retry_result_bytes = budget.path.read_bytes()
        replayed_timeout = budget.finish(
            after_timeout['last_attempt_head_sha256'], evaluated_at=1000,
            outcome='RETRY_REQUIRED',
            detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
            emergency_stop_check=lambda: False)
        retry_result_replay_unchanged = \
            budget.path.read_bytes() == retry_result_bytes
        second = Opener(raw)
        common['wall_clock'] = lambda: 1001
        result = collect_and_checkpoint_due('fixture_key_only_123',
            'fixture_secret_only_123',
            expected_budget_head=after_timeout['head_sha256'],
            evaluated_at=1001, opener=second, **common)
        cold_budget = ActivitySSEReconnectBudget(
            budget.path, account).inspect()
        cold_cursor = ActivitySSECursorStore(cursor.path, account).inspect()
        class TypeConfusedText(str):
            pass
        type_confused_budget_code = None
        try:
            _validated_budget_view(budget, {**cold_budget,
                'mode': TypeConfusedText(cold_budget['mode'])},
                'FIXTURE_TYPE_CONFUSED_BUDGET')
        except ActivitySSEReconnectBudgetError as error:
            type_confused_budget_code = str(error)
        cold_binding = cursor.latest_checkpoint_binding()
        type_confused_binding_code = None
        try:
            _validated_checkpoint_binding(cursor, {**cold_binding,
                'status': TypeConfusedText(cold_binding['status'])},
                'FIXTURE_TYPE_CONFUSED_CHECKPOINT_BINDING')
        except ActivitySSEReconnectBudgetError as error:
            type_confused_binding_code = str(error)
        settled_success_cursor = ActivitySSECursorStore(
            root / 'settled-success-cursor.sqlite3', account)
        settled_success_budget = ActivitySSEReconnectBudget(
            root / 'settled-success-budget.sqlite3', account)
        settled_success_opener = Opener(raw)
        original_success_finish = settled_success_budget.finish
        original_success_binding = \
            settled_success_cursor.latest_checkpoint_binding
        settled_success_finish_calls = []
        settled_success_budget_bytes = []
        def mark_settled_success(*args, **kwargs):
            retained = original_success_finish(*args, **kwargs)
            settled_success_finish_calls.append(True)
            return retained
        def rewrite_success_budget_then_fail_cursor_read():
            retained = original_success_binding()
            if settled_success_finish_calls:
                settled_success_budget_bytes.append(
                    settled_success_budget.path.read_bytes())
                with settled_success_budget.path.open('r+b') as stream:
                    stream.seek(60)
                    stream.write((1).to_bytes(4, 'big'))
                    stream.flush()
                raise RuntimeError(
                    'private fixture failed settled success cursor read')
            return retained
        settled_success_budget.finish = mark_settled_success
        settled_success_cursor.latest_checkpoint_binding = \
            rewrite_success_budget_then_fail_cursor_read
        settled_success_code = None
        try:
            collect_and_checkpoint_due('fixture_key_only_123',
                'fixture_secret_only_123', expected_budget_head=ZERO,
                evaluated_at=1500, opener=settled_success_opener,
                **dict(common, cursor_store=settled_success_cursor,
                    reconnect_budget=settled_success_budget,
                    wall_clock=lambda: 1500,
                    outcome_clock=lambda: 1501))
        except ActivitySSEReconnectBudgetError as error:
            settled_success_code = str(error)
        if settled_success_budget_bytes:
            settled_success_budget.path.write_bytes(
                settled_success_budget_bytes[0])
        settled_success_state = ActivitySSEReconnectBudget(
            settled_success_budget.path, account).inspect()
        settled_failure_cursor = ActivitySSECursorStore(
            settled_success_cursor.path, account)
        settled_failure_cursor_head = \
            settled_failure_cursor.inspect()['head_sha256']
        settled_failure_budget = ActivitySSEReconnectBudget(
            root / 'settled-failure-budget.sqlite3', account)
        settled_failure_opener = Opener(TimeoutError('fixture timeout'))
        original_failure_finish = settled_failure_budget.finish
        original_failure_cursor_inspect = settled_failure_cursor.inspect
        settled_failure_finish_calls = []
        settled_failure_cursor_reads = []
        settled_failure_budget_bytes = []
        def mark_settled_failure(*args, **kwargs):
            retained = original_failure_finish(*args, **kwargs)
            settled_failure_finish_calls.append(True)
            return retained
        def rewrite_failure_budget_then_fail_cursor_read():
            retained = original_failure_cursor_inspect()
            if settled_failure_finish_calls:
                settled_failure_cursor_reads.append(True)
                if len(settled_failure_cursor_reads) == 2:
                    settled_failure_budget_bytes.append(
                        settled_failure_budget.path.read_bytes())
                    with settled_failure_budget.path.open('r+b') as stream:
                        stream.seek(60)
                        stream.write((1).to_bytes(4, 'big'))
                        stream.flush()
                    raise RuntimeError(
                        'private fixture failed settled failure cursor read')
            return retained
        settled_failure_budget.finish = mark_settled_failure
        settled_failure_cursor.inspect = \
            rewrite_failure_budget_then_fail_cursor_read
        settled_failure_code = None
        try:
            collect_and_checkpoint_due('fixture_key_only_123',
                'fixture_secret_only_123', expected_budget_head=ZERO,
                evaluated_at=1600, opener=settled_failure_opener,
                **dict(common, cursor_store=settled_failure_cursor,
                    reconnect_budget=settled_failure_budget,
                    expected_cursor_head=settled_failure_cursor_head,
                    initial_events=[*initial, later_fee],
                    wall_clock=lambda: 1600,
                    outcome_clock=lambda: 1601))
        except ActivitySSEReconnectBudgetError as error:
            settled_failure_code = str(error)
        if settled_failure_budget_bytes:
            settled_failure_budget.path.write_bytes(
                settled_failure_budget_bytes[0])
        settled_failure_state = ActivitySSEReconnectBudget(
            settled_failure_budget.path, account).inspect()
        recovery_cursor = ActivitySSECursorStore(
            root / 'recovery-cursor.sqlite3', account)
        recovery_budget = ActivitySSEReconnectBudget(
            root / 'recovery-budget.sqlite3', account)
        reserved = recovery_budget.begin(evaluated_at=2000,
            expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=lambda: False,
            confirm_reconnect_attempt=True)
        recovery_opener = Opener(raw)
        committed = checkpoint.collect_and_checkpoint_once(
            'fixture_key_only_123', 'fixture_secret_only_123',
            expected_account_id=account, initial_events=initial,
            reconnect_reason='CONNECTION_DROPPED',
            cursor_store=recovery_cursor, expected_cursor_head=ZERO,
            confirm_read_only_paper=True, confirm_cursor_checkpoint=True,
            opener=recovery_opener, wall_clock=lambda: 2000,
            elapsed_clock=lambda: 50, permission_check=lambda: True,
            emergency_stop_check=lambda: False,
            credential_check=lambda: True,
            reconnect_reservation_token=reserved['token'])
        original_recovery_finish = recovery_budget.finish
        recovery_finish_calls = []
        def lose_recovery_result_acknowledgement(*args, **kwargs):
            recovery_finish_calls.append(True)
            original_recovery_finish(*args, **kwargs)
            raise RuntimeError(
                'private fixture lost reconciliation acknowledgement')
        recovery_budget.finish = lose_recovery_result_acknowledgement
        recovered = reconcile_pending_checkpoint(cursor_store=
            ActivitySSECursorStore(recovery_cursor.path, account),
            reconnect_budget=recovery_budget,
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=committed['checkpoint_head_sha256'],
            evaluated_at=2001, confirm_checkpoint_reconciliation=True)
        recovery_cursor_bytes = recovery_cursor.path.read_bytes()
        recovery_bytes = recovery_budget.path.read_bytes()
        recovered_replay = reconcile_pending_checkpoint(cursor_store=
            ActivitySSECursorStore(recovery_cursor.path, account),
            reconnect_budget=ActivitySSEReconnectBudget(
                recovery_budget.path, account),
            expected_budget_head=reserved['head_sha256'],
            expected_checkpoint_head=committed['checkpoint_head_sha256'],
            evaluated_at=2002, confirm_checkpoint_reconciliation=True)
        recovery_replay_unchanged = (
            recovery_cursor.path.read_bytes() == recovery_cursor_bytes and
            recovery_budget.path.read_bytes() == recovery_bytes)
        rewrite_cursor = ActivitySSECursorStore(
            root / 'rewrite-cursor.sqlite3', account)
        rewrite_budget = ActivitySSEReconnectBudget(
            root / 'rewrite-budget.sqlite3', account)
        rewrite_reserved = rewrite_budget.begin(evaluated_at=2500,
            expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=lambda: False,
            confirm_reconnect_attempt=True)
        rewrite_opener = Opener(raw)
        rewrite_checkpoint = checkpoint.collect_and_checkpoint_once(
            'fixture_key_only_123', 'fixture_secret_only_123',
            expected_account_id=account, initial_events=initial,
            reconnect_reason='CONNECTION_DROPPED',
            cursor_store=rewrite_cursor, expected_cursor_head=ZERO,
            confirm_read_only_paper=True, confirm_cursor_checkpoint=True,
            opener=rewrite_opener, wall_clock=lambda: 2500,
            elapsed_clock=lambda: 50, permission_check=lambda: True,
            emergency_stop_check=lambda: False,
            credential_check=lambda: True,
            reconnect_reservation_token=rewrite_reserved['token'])
        rewrite_budget_bytes = rewrite_budget.path.read_bytes()
        original_rewrite_binding = rewrite_cursor.latest_checkpoint_binding
        def rewrite_budget_before_binding_return():
            retained = original_rewrite_binding()
            with rewrite_budget.path.open('r+b') as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
                stream.flush()
            return retained
        rewrite_cursor.latest_checkpoint_binding = \
            rewrite_budget_before_binding_return
        rewrite_code = None
        try:
            reconcile_pending_checkpoint(cursor_store=rewrite_cursor,
                reconnect_budget=rewrite_budget,
                expected_budget_head=rewrite_reserved['head_sha256'],
                expected_checkpoint_head=
                    rewrite_checkpoint['checkpoint_head_sha256'],
                evaluated_at=2501,
                confirm_checkpoint_reconciliation=True)
        except ActivitySSEReconnectBudgetError as error:
            rewrite_code = str(error)
        rewrite_budget.path.write_bytes(rewrite_budget_bytes)
        rewrite_state = ActivitySSEReconnectBudget(
            rewrite_budget.path, account).inspect()
        rewrite_cursor.latest_checkpoint_binding = original_rewrite_binding
        exceptional_budget_bytes = rewrite_budget.path.read_bytes()
        def rewrite_budget_then_fail_cursor_read():
            with rewrite_budget.path.open('r+b') as stream:
                stream.seek(60)
                stream.write((1).to_bytes(4, 'big'))
                stream.flush()
            raise RuntimeError('private fixture failed cursor read')
        rewrite_cursor.latest_checkpoint_binding = \
            rewrite_budget_then_fail_cursor_read
        exceptional_rewrite_code = None
        try:
            reconcile_pending_checkpoint(cursor_store=rewrite_cursor,
                reconnect_budget=rewrite_budget,
                expected_budget_head=rewrite_reserved['head_sha256'],
                expected_checkpoint_head=
                    rewrite_checkpoint['checkpoint_head_sha256'],
                evaluated_at=2502,
                confirm_checkpoint_reconciliation=True)
        except ActivitySSEReconnectBudgetError as error:
            exceptional_rewrite_code = str(error)
        rewrite_budget.path.write_bytes(exceptional_budget_bytes)
        exceptional_rewrite_state = ActivitySSEReconnectBudget(
            rewrite_budget.path, account).inspect()
        rewrite_cursor.latest_checkpoint_binding = original_rewrite_binding
        pending_budget_bytes = rewrite_budget.path.read_bytes()
        pending_binding_reads = []
        pending_checkpoint_binding = original_rewrite_binding()
        def rewrite_pending_budget_then_fail_confirmation():
            retained = original_rewrite_binding()
            pending_binding_reads.append(True)
            if len(pending_binding_reads) == 2:
                with rewrite_budget.path.open('r+b') as stream:
                    stream.seek(60)
                    stream.write((1).to_bytes(4, 'big'))
                    stream.flush()
                raise RuntimeError(
                    'private fixture failed pending confirmation read')
            return retained
        rewrite_cursor.latest_checkpoint_binding = \
            rewrite_pending_budget_then_fail_confirmation
        pending_rewrite_code = None
        try:
            _bind_pending_checkpoint_files(rewrite_cursor, rewrite_budget,
                journal_paths=check_path_set(
                    (rewrite_cursor.path, rewrite_budget.path),
                    'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_'),
                file_prefix='ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_',
                require_store_bindings=lambda: None,
                checkpoint_binding=pending_checkpoint_binding,
                token=rewrite_reserved['token'], attempt=1,
                expected_cursor_head=ZERO, expected_budget_head=ZERO,
                evaluated_at=2500,
                reconnect_reason='CONNECTION_DROPPED')
        except ActivitySSEReconnectBudgetError as error:
            pending_rewrite_code = str(error)
        rewrite_budget.path.write_bytes(pending_budget_bytes)
        pending_rewrite_state = ActivitySSEReconnectBudget(
            rewrite_budget.path, account).inspect()
        rewrite_cursor.latest_checkpoint_binding = original_rewrite_binding
        settled_budget_bytes = []
        settled_binding_reads = []
        def rewrite_settled_budget_then_fail_cursor_read():
            retained = original_rewrite_binding()
            settled_binding_reads.append(True)
            if len(settled_binding_reads) == 2:
                settled_budget_bytes.append(rewrite_budget.path.read_bytes())
                with rewrite_budget.path.open('r+b') as stream:
                    stream.seek(60)
                    stream.write((1).to_bytes(4, 'big'))
                    stream.flush()
                raise RuntimeError(
                    'private fixture failed settled cursor read')
            return retained
        rewrite_cursor.latest_checkpoint_binding = \
            rewrite_settled_budget_then_fail_cursor_read
        settled_rewrite_code = None
        try:
            reconcile_pending_checkpoint(cursor_store=rewrite_cursor,
                reconnect_budget=rewrite_budget,
                expected_budget_head=rewrite_reserved['head_sha256'],
                expected_checkpoint_head=
                    rewrite_checkpoint['checkpoint_head_sha256'],
                evaluated_at=2503,
                confirm_checkpoint_reconciliation=True)
        except ActivitySSEReconnectBudgetError as error:
            settled_rewrite_code = str(error)
        if settled_budget_bytes:
            rewrite_budget.path.write_bytes(settled_budget_bytes[0])
        settled_rewrite_state = ActivitySSEReconnectBudget(
            rewrite_budget.path, account).inspect()
        stop_budget = ActivitySSEReconnectBudget(
            root / 'stop-budget.sqlite3', account)
        stop_reserved = stop_budget.begin(evaluated_at=3000,
            expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=lambda: False,
            confirm_reconnect_attempt=True)
        stop_samples = []
        stopped = abort_pending_reconnect_for_emergency_stop(
            reconnect_budget=stop_budget,
            expected_budget_head=stop_reserved['head_sha256'],
            evaluated_at=3001,
            emergency_stop_check=lambda: stop_samples.append(True) or True,
            confirm_emergency_stop_abort=True)
        waiting_budget = ActivitySSEReconnectBudget(
            root / 'waiting-budget.sqlite3', account)
        waiting_reserved = waiting_budget.begin(evaluated_at=4000,
            expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=lambda: False,
            confirm_reconnect_attempt=True)
        waiting_budget.finish(waiting_reserved['token'], evaluated_at=4000,
            outcome='RETRY_REQUIRED',
            detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
            emergency_stop_check=lambda: False)
        waiting_head = waiting_budget.inspect()['head_sha256']
        waiting_samples = []
        waiting_closed = close_waiting_reconnect_for_emergency_stop(
            reconnect_budget=waiting_budget,
            expected_budget_head=waiting_head, evaluated_at=4000.5,
            emergency_stop_check=
                lambda: waiting_samples.append(True) or True,
            confirm_emergency_stop_close=True)
        retry_stop_budget = ActivitySSEReconnectBudget(
            root / 'retry-stop-budget.sqlite3', account)
        retry_stop_reserved = retry_stop_budget.begin(evaluated_at=5000,
            expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=lambda: False,
            confirm_reconnect_attempt=True)
        retry_stop_values = iter((False, True))
        retry_stop_samples = []
        def retry_stop_check():
            value = next(retry_stop_values)
            retry_stop_samples.append(value)
            return value
        retry_stop_state = retry_stop_budget.finish(
            retry_stop_reserved['token'], evaluated_at=5000,
            outcome='RETRY_REQUIRED',
            detail_code='ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_UNAVAILABLE',
            emergency_stop_check=retry_stop_check)
        rate_cursor = ActivitySSECursorStore(
            root / 'rate-cursor.sqlite3', account)
        rate_budget = ActivitySSEReconnectBudget(
            root / 'rate-budget.sqlite3', account)
        rate_opener = ProviderBackoffOpener(429)
        try:
            collect_and_checkpoint_due('fixture_key_only_123',
                'fixture_secret_only_123', expected_budget_head=ZERO,
                evaluated_at=6000, opener=rate_opener,
                **dict(common, cursor_store=rate_cursor,
                    reconnect_budget=rate_budget,
                    wall_clock=lambda: 6000,
                    outcome_clock=lambda: 6007))
        except ActivitySSETransportError:
            pass
        rate_state = rate_budget.inspect()
        service_cursor = ActivitySSECursorStore(
            root / 'service-cursor.sqlite3', account)
        service_budget = ActivitySSEReconnectBudget(
            root / 'service-budget.sqlite3', account)
        service_opener = ProviderBackoffOpener(503)
        try:
            collect_and_checkpoint_due('fixture_key_only_123',
                'fixture_secret_only_123', expected_budget_head=ZERO,
                evaluated_at=7000, opener=service_opener,
                **dict(common, cursor_store=service_cursor,
                    reconnect_budget=service_budget,
                    wall_clock=lambda: 7000,
                    outcome_clock=lambda: 7009))
        except ActivitySSETransportError:
            pass
        service_state = service_budget.inspect()
        automatic_uncertain_cursor = ActivitySSECursorStore(
            root / 'automatic-uncertain-cursor.sqlite3', account)
        automatic_uncertain_budget = ActivitySSEReconnectBudget(
            root / 'automatic-uncertain-budget.sqlite3', account)
        automatic_uncertain_opener = Opener(
            TimeoutError('fixture timeout'))
        automatic_uncertain_code = None
        try:
            collect_and_checkpoint_due('fixture_key_only_123',
                'fixture_secret_only_123', expected_budget_head=ZERO,
                evaluated_at=7500, opener=automatic_uncertain_opener,
                **dict(common, cursor_store=automatic_uncertain_cursor,
                    reconnect_budget=automatic_uncertain_budget,
                    wall_clock=lambda: 7500,
                    outcome_clock=lambda: 7499))
        except ActivitySSEReconnectBudgetError as error:
            automatic_uncertain_code = str(error)
        automatic_uncertain_state = automatic_uncertain_budget.inspect()
        checkpoint_uncertain_cursor = ActivitySSECursorStore(
            root / 'checkpoint-uncertain-cursor.sqlite3', account)
        checkpoint_uncertain_budget = ActivitySSEReconnectBudget(
            root / 'checkpoint-uncertain-budget.sqlite3', account)
        checkpoint_uncertain_reserved = checkpoint_uncertain_budget.begin(
            evaluated_at=7600, expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=lambda: False,
            confirm_reconnect_attempt=True)
        checkpoint_uncertain_closed = _close_checkpoint_state_uncertainty(
            checkpoint_uncertain_budget,
            checkpoint_uncertain_reserved['token'], 7600)
        checkpoint_uncertain_state = checkpoint_uncertain_budget.inspect()
        uncertain_budget = ActivitySSEReconnectBudget(
            root / 'uncertain-budget.sqlite3', account)
        uncertain_reserved = uncertain_budget.begin(evaluated_at=8000,
            expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=lambda: False,
            confirm_reconnect_attempt=True)
        uncertain_closed = \
            close_pending_reconnect_for_outcome_uncertainty(
                reconnect_budget=uncertain_budget,
                expected_budget_head=uncertain_reserved['head_sha256'],
                evaluated_at=8001, confirm_outcome_uncertain=True,
                confirm_no_retry=True)
        uncertain_bytes = uncertain_budget.path.read_bytes()
        uncertain_replay = \
            close_pending_reconnect_for_outcome_uncertainty(
                reconnect_budget=uncertain_budget,
                expected_budget_head=uncertain_reserved['head_sha256'],
                evaluated_at=8001, confirm_outcome_uncertain=True,
                confirm_no_retry=True)
        uncertain_state = uncertain_budget.inspect()
        cursor_durability_cursor = ActivitySSECursorStore(
            root / 'cursor-durability-cursor.sqlite3', account)
        cursor_durability_budget = ActivitySSEReconnectBudget(
            root / 'cursor-durability-budget.sqlite3', account)
        cursor_durability_opener = Opener(raw)
        cursor_durability_original_binding = \
            cursor_durability_cursor.latest_checkpoint_binding
        cursor_durability_original_finish = cursor_durability_budget.finish
        cursor_durability_samples = dict(
            flush=0, clock=0, binding=0, finish=0)
        original_fsync = durability.os.fsync
        def fail_cursor_durability_main(descriptor):
            if cursor_durability_cursor.path.exists():
                opened = os.fstat(descriptor)
                observed = cursor_durability_cursor.path.stat()
                if ((opened.st_dev, opened.st_ino) ==
                        (observed.st_dev, observed.st_ino)):
                    cursor_durability_samples['flush'] += 1
                    raise OSError(
                        'injected private cursor main-file flush failure')
            return original_fsync(descriptor)
        def sample_cursor_durability_clock():
            cursor_durability_samples['clock'] += 1
            return 8500
        def sample_cursor_durability_binding():
            cursor_durability_samples['binding'] += 1
            return cursor_durability_original_binding()
        def sample_cursor_durability_finish(*args, **kwargs):
            cursor_durability_samples['finish'] += 1
            return cursor_durability_original_finish(*args, **kwargs)
        cursor_durability_cursor.latest_checkpoint_binding = \
            sample_cursor_durability_binding
        cursor_durability_budget.finish = sample_cursor_durability_finish
        durability.os.fsync = fail_cursor_durability_main
        cursor_durability_error = None
        cursor_durability_error_type = None
        try:
            collect_and_checkpoint_due('fixture_key_only_123',
                'fixture_secret_only_123', expected_budget_head=ZERO,
                evaluated_at=8500, opener=cursor_durability_opener,
                **dict(common, cursor_store=cursor_durability_cursor,
                    reconnect_budget=cursor_durability_budget,
                    wall_clock=lambda: 8500,
                    outcome_clock=sample_cursor_durability_clock))
        except ValueError as error:
            cursor_durability_error = str(error)
            cursor_durability_error_type = type(error)
        finally:
            durability.os.fsync = original_fsync
        cursor_durability_cursor_state = \
            cursor_durability_cursor.inspect()
        cursor_durability_budget_state = \
            cursor_durability_budget.inspect()
        durability_budget = ActivitySSEReconnectBudget(
            root / 'durability-budget.sqlite3', account)
        flush_failed = False
        def fail_exact_main(descriptor):
            nonlocal flush_failed
            if durability_budget.path.exists():
                opened = os.fstat(descriptor)
                observed = durability_budget.path.stat()
                if ((opened.st_dev, opened.st_ino) ==
                        (observed.st_dev, observed.st_ino)):
                    flush_failed = True
                    raise OSError('injected private reconnect flush failure')
            return original_fsync(descriptor)
        durability.os.fsync = fail_exact_main
        durability_code = None
        try:
            durability_budget.begin(evaluated_at=9000,
                expected_cursor_head=ZERO,
                reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
                emergency_stop_check=lambda: False,
                confirm_reconnect_attempt=True)
        except ActivitySSEReconnectBudgetError as error:
            durability_code = str(error)
        finally:
            durability.os.fsync = original_fsync
        durability_retained = durability_budget.inspect()
        durability_replay = durability_budget.begin(evaluated_at=9000,
            expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=lambda: False,
            confirm_reconnect_attempt=True)
        signal_budget = ActivitySSEReconnectBudget(
            root / 'signal-budget.sqlite3', account)
        def interrupt_exact_main(descriptor):
            if signal_budget.path.exists():
                opened = os.fstat(descriptor)
                observed = signal_budget.path.stat()
                if ((opened.st_dev, opened.st_ino) ==
                        (observed.st_dev, observed.st_ino)):
                    raise KeyboardInterrupt
            return original_fsync(descriptor)
        durability.os.fsync = interrupt_exact_main
        signal_observed = False
        try:
            signal_budget.begin(evaluated_at=9100,
                expected_cursor_head=ZERO,
                reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
                emergency_stop_check=lambda: False,
                confirm_reconnect_attempt=True)
        except KeyboardInterrupt:
            signal_observed = True
        finally:
            durability.os.fsync = original_fsync
        signal_retained = signal_budget.inspect()
        signal_replay = signal_budget.begin(evaluated_at=9100,
            expected_cursor_head=ZERO,
            reconnect_reason='CONNECTION_DROPPED', expected_head=ZERO,
            emergency_stop_check=lambda: False,
            confirm_reconnect_attempt=True)
        encoded = json.dumps(
            [result, cold_budget, settled_failure_state, recovered,
                recovered_replay, stopped,
                waiting_closed,
                retry_stop_state, rate_state, service_state,
                automatic_uncertain_state, checkpoint_uncertain_closed,
                checkpoint_uncertain_state, uncertain_closed,
                uncertain_replay, uncertain_state, cross_budget_retained,
                owner_result, owner_budget_retained,
                release_budget_retained],
            sort_keys=True)
        checks = dict(first_failure_retained_without_retry=
                after_timeout['last_outcome'] == 'RETRY_REQUIRED' and
                after_timeout['next_allowed_at'] == 1001 and
                len(first.requests) == 1,
            lost_reservation_ack_replays_without_provider_request=
                replay_ack['duplicate_reservation'] and
                not replay_ack['provider_request_authorized'] and
                replay_ack['token'] == replay_reserved['token'] and
                replay_budget.path.read_bytes() == replay_bytes and
                replay_budget.inspect()['attempts'] == 1 and
                replay_code is not None and replay_code.endswith(
                    'RESERVATION_REPLAY_REQUIRES_REVIEW') and
                not replay_opener.requests and
                not replay_cursor.path.exists(),
            lost_retry_result_ack_replays_without_new_attempt=
                replayed_timeout['duplicate_result'] and
                retry_result_replay_unchanged and
                replayed_timeout['attempts'] == 1 and
                replayed_timeout['last_outcome'] == 'RETRY_REQUIRED' and
                len(first.requests) == 1,
            cursor_commit_durability_diagnostic_preserved=
                cursor_durability_error_type is
                    ActivitySSECursorCommitDurabilityError and
                cursor_durability_error ==
                    COMMIT_DURABILITY_UNCERTAIN and
                cursor_durability_samples == dict(
                    flush=1, clock=0, binding=0, finish=0) and
                len(cursor_durability_opener.requests) == 1 and
                cursor_durability_cursor_state['initialized'] and
                cursor_durability_cursor_state['current_event_id'] ==
                    later_fee['event_id'] and
                cursor_durability_budget_state['attempts'] == 1 and
                cursor_durability_budget_state['pending_token'] ==
                    cursor_durability_budget_state['head_sha256'] and
                cursor_durability_budget_state['last_outcome'] is None and
                not cursor_durability_budget_state['completed'],
            reservation_commit_durability_replays_exactly=
                flush_failed and durability_code ==
                    'ALPACA_ACTIVITY_SSE_RECONNECT_BUDGET_'
                    'COMMIT_DURABILITY_UNCERTAIN' and
                durability_retained['pending_token'] ==
                    durability_retained['head_sha256'] and
                durability_replay['duplicate_reservation'] and
                not durability_replay['provider_request_authorized'] and
                durability_replay['token'] ==
                    durability_retained['pending_token'],
            commit_sync_preserves_process_control=signal_observed and
                signal_retained['pending_token'] ==
                    signal_retained['head_sha256'] and
                signal_replay['duplicate_reservation'] and
                not signal_replay['provider_request_authorized'] and
                signal_replay['token'] == signal_retained['pending_token'],
            emergency_stop_blocks_before_reconnect_storage=
                blocked_code is not None and
                blocked_code.endswith('EMERGENCY_STOP_ACTIVE') and
                not blocked_cursor.path.exists() and
                not blocked_budget.path.exists() and
                not blocked_opener.requests,
            control_callback_mutation_blocks_before_provider_request=
                control_code is not None and control_code.endswith(
                    'RESERVATION_STATE_UNCERTAIN') and
                control_samples == [True, True] and
                not control_opener.requests and
                not control_cursor.path.exists() and
                control_state['pending_token'] is None and
                control_state['review_required'] and
                control_state['last_detail_code'] ==
                    'CONCURRENT_CREDENTIAL_REVIEW',
            control_callback_cursor_advance_blocks_before_provider_request=
                cursor_control_code is not None and
                cursor_control_code.endswith('CURSOR_HEAD_CHANGED') and
                # The caller admission sample plus both transport checkpoints
                # must all remain observable after the cursor changes during
                # the second callback; none may progress to provider IO.
                cursor_control_samples == [True, True, True] and
                not cursor_control_opener.requests and
                cursor_control_retained['head_sha256'] !=
                    cursor_control_first['head_sha256'] and
                cursor_control_state['pending_token'] ==
                    cursor_control_state['head_sha256'] and
                cursor_control_state['attempts'] == 1 and
                cursor_control_state['last_outcome'] is None,
            preopen_cross_store_cursor_advance_blocks_provider_request=
                cross_code is not None and
                cross_code.endswith('CURSOR_HEAD_CHANGED') and
                cross_sample == {'armed': True, 'advanced': True} and
                not cross_opener.requests and
                cross_cursor_retained['head_sha256'] !=
                    cross_first['head_sha256'] and
                cross_budget_retained['pending_token'] ==
                    cross_budget_retained['head_sha256'] and
                cross_budget_retained['attempts'] == 1 and
                cross_budget_retained['last_outcome'] is None,
            provider_open_cursor_owner_blocks_competing_checkpoint=
                owner_opener.competing_error ==
                    'ALPACA_ACTIVITY_SSE_CURSOR_STORE_'
                    'OWNER_BUSY_OR_UNAVAILABLE' and
                len(owner_opener.requests) == 1 and
                owner_result['reconnect_attempt_number'] == 1 and
                owner_cursor_retained['head_sha256'] !=
                    owner_first['head_sha256'] and
                owner_budget_retained['completed'] and
                owner_budget_retained['last_outcome'] ==
                    'CHECKPOINT_COMMITTED' and
                owner_budget_retained['checkpoint_head_sha256'] ==
                    owner_cursor_retained['head_sha256'],
            provider_open_owner_release_failure_closes_response=
                release_code is not None and release_code.endswith(
                    'PRE_OPEN_GUARD_FAILED') and
                len(release_opener.requests) == 1 and
                release_opener.response is not None and
                release_opener.response.closed and
                release_cursor_retained['head_sha256'] == ZERO and
                release_budget_retained['attempts'] == 1 and
                release_budget_retained['last_outcome'] ==
                    'REVIEW_REQUIRED' and
                release_budget_retained['last_detail_code'] ==
                    'NONRETRYABLE_FAILURE' and
                release_lock.is_file(),
            due_second_attempt_explicit_and_single=
                result['reconnect_attempt_number'] == 2 and
                len(second.requests) == 1,
            checkpoint_and_budget_recover_together=
                cold_budget['completed'] and cold_cursor['initialized'] and
                cold_budget['checkpoint_head_sha256'] ==
                    cold_cursor['head_sha256'],
            type_confused_replays_rejected=
                type_confused_budget_code is not None and
                type_confused_budget_code.endswith(
                    'FIXTURE_TYPE_CONFUSED_BUDGET') and
                type_confused_binding_code is not None and
                type_confused_binding_code.endswith(
                    'FIXTURE_TYPE_CONFUSED_CHECKPOINT_BINDING'),
            success_exception_rechecks_settled_files=
                settled_success_code is not None and
                settled_success_code.endswith('FILE_SET_CHANGED') and
                settled_success_finish_calls == [True] and
                len(settled_success_budget_bytes) == 1 and
                len(settled_success_opener.requests) == 1 and
                settled_success_state['completed'] and
                settled_success_state['pending_token'] is None and
                settled_success_state['last_outcome'] ==
                    'CHECKPOINT_COMMITTED' and
                not settled_success_state['review_required'],
            failure_exception_rechecks_settled_files=
                settled_failure_code is not None and
                settled_failure_code.endswith('FILE_SET_CHANGED') and
                settled_failure_finish_calls == [True] and
                settled_failure_cursor_reads == [True, True] and
                len(settled_failure_budget_bytes) == 1 and
                len(settled_failure_opener.requests) == 1 and
                not settled_failure_state['completed'] and
                settled_failure_state['pending_token'] is None and
                settled_failure_state['last_outcome'] == 'RETRY_REQUIRED' and
                not settled_failure_state['review_required'],
            pending_checkpoint_result_recovers_without_second_get=
                recovered['pending_checkpoint_reconciled'] and
                not recovered['duplicate_recovery'] and
                recovered['result_acknowledgement_recovered'] and
                not recovered['provider_request_performed'] and
                recovery_finish_calls == [True] and
                len(recovery_opener.requests) == 1 and
                recovery_budget.inspect()['completed'],
            checkpoint_reconciliation_lost_result_ack_recovers_exactly_once=
                recovered['pending_checkpoint_reconciled'] and
                recovered['result_acknowledgement_recovered'] and
                not recovered['duplicate_recovery'] and
                recovery_finish_calls == [True] and
                len(recovery_opener.requests) == 1 and
                recovery_budget.inspect()['completed'],
            reconciliation_pins_budget_before_cursor_decision=
                rewrite_code is not None and rewrite_code.endswith(
                    'FILE_SET_CHANGED') and
                len(rewrite_opener.requests) == 1 and
                rewrite_state['pending_token'] == rewrite_reserved['token'] and
                not rewrite_state['completed'] and
                not rewrite_state['review_required'],
            reconciliation_exception_rechecks_entry_files=
                exceptional_rewrite_code is not None and
                exceptional_rewrite_code.endswith('FILE_SET_CHANGED') and
                len(rewrite_opener.requests) == 1 and
                exceptional_rewrite_state['pending_token'] ==
                    rewrite_reserved['token'] and
                not exceptional_rewrite_state['completed'] and
                not exceptional_rewrite_state['review_required'],
            pending_checkpoint_exception_rechecks_settled_files=
                pending_rewrite_code is not None and
                pending_rewrite_code.endswith('FILE_SET_CHANGED') and
                pending_binding_reads == [True, True] and
                len(rewrite_opener.requests) == 1 and
                pending_rewrite_state['pending_token'] ==
                    rewrite_reserved['token'] and
                not pending_rewrite_state['completed'] and
                not pending_rewrite_state['review_required'],
            reconciliation_exception_rechecks_settled_files=
                settled_rewrite_code is not None and
                settled_rewrite_code.endswith('FILE_SET_CHANGED') and
                settled_binding_reads == [True, True] and
                len(settled_budget_bytes) == 1 and
                len(rewrite_opener.requests) == 1 and
                settled_rewrite_state['completed'] and
                settled_rewrite_state['pending_token'] is None and
                settled_rewrite_state['last_outcome'] ==
                    'CHECKPOINT_COMMITTED' and
                not settled_rewrite_state['review_required'],
            checkpoint_reconciliation_replay_is_byte_stable=
                recovered_replay['pending_checkpoint_reconciled'] and
                recovered_replay['duplicate_recovery'] and
                not recovered_replay['result_acknowledgement_recovered'] and
                not recovered_replay['provider_request_performed'] and
                not recovered_replay['automatic_retry'] and
                recovery_replay_unchanged and
                recovered_replay['reconnect_budget_head_sha256'] ==
                    recovery_budget.inspect()['head_sha256'] and
                len(recovery_opener.requests) == 1,
            emergency_stop_retires_pending_without_external_access=
                stopped['pending_reconnect_aborted'] and
                len(stop_samples) == 2 and
                not stopped['provider_request_performed'] and
                not stopped['credential_access_performed'] and
                stop_budget.inspect()['review_required'],
            emergency_stop_closes_retry_wait_without_new_attempt=
                waiting_closed['waiting_retry_closed'] and
                len(waiting_samples) == 2 and
                waiting_budget.inspect()['attempts'] == 1 and
                not waiting_closed['reconnect_attempt_reserved'] and
                not waiting_closed['provider_request_performed'] and
                waiting_budget.inspect()['review_required'],
            emergency_stop_blocks_retry_schedule_during_result=
                retry_stop_samples == [False, True] and
                retry_stop_state['last_outcome'] == 'REVIEW_REQUIRED' and
                retry_stop_state['last_detail_code'] ==
                    'EMERGENCY_STOP_ACTIVE' and
                retry_stop_state['next_allowed_at'] == 0 and
                retry_stop_state['review_required'],
            provider_retry_after_extends_durable_backoff=
                len(rate_opener.requests) == 1 and
                rate_opener.body.closed and
                rate_state['last_outcome'] == 'RETRY_REQUIRED' and
                rate_state['last_detail_code'] ==
                    'ALPACA_ACTIVITY_SSE_TRANSPORT_RATE_LIMITED' and
                rate_state['last_requested_retry_after_seconds'] == 120 and
                rate_state['last_applied_backoff_seconds'] == 120 and
                rate_state['last_evaluated_at'] == 6007 and
                rate_state['next_allowed_at'] == 6127 and
                rate_state['provider_directed_backoff_observed'] and
                not rate_cursor.path.exists(),
            provider_service_retry_after_extends_durable_backoff=
                len(service_opener.requests) == 1 and
                service_opener.body.closed and
                service_state['last_outcome'] == 'RETRY_REQUIRED' and
                service_state['last_detail_code'] ==
                    'ALPACA_ACTIVITY_SSE_TRANSPORT_SERVICE_UNAVAILABLE' and
                service_state['last_requested_retry_after_seconds'] == 120 and
                service_state['last_applied_backoff_seconds'] == 120 and
                service_state['last_evaluated_at'] == 7009 and
                service_state['next_allowed_at'] == 7129 and
                service_state['provider_directed_backoff_observed'] and
                not service_cursor.path.exists(),
            attempt_completion_anchors_reconnect_cooldown=
                rate_state['last_evaluated_at'] == 6007 and
                rate_state['next_allowed_at'] == 6127 and
                service_state['last_evaluated_at'] == 7009 and
                service_state['next_allowed_at'] == 7129,
            failed_clock_uncertainty_closes_from_trusted_admission=
                automatic_uncertain_code is not None and
                automatic_uncertain_code.endswith(
                    'OUTCOME_CLOCK_REGRESSION') and
                len(automatic_uncertain_opener.requests) == 1 and
                not automatic_uncertain_cursor.path.exists() and
                automatic_uncertain_state['attempts'] == 1 and
                automatic_uncertain_state['pending_token'] is None and
                automatic_uncertain_state['review_required'] and
                not automatic_uncertain_state['completed'] and
                automatic_uncertain_state['last_evaluated_at'] == 7500 and
                automatic_uncertain_state['last_outcome'] ==
                    'REVIEW_REQUIRED' and
                automatic_uncertain_state['last_detail_code'] ==
                    'OUTCOME_CLOCK_UNCERTAIN' and
                automatic_uncertain_state['next_allowed_at'] == 0,
            checkpoint_uncertainty_closes_without_retry_or_external_access=
                not checkpoint_uncertain_closed['duplicate_result'] and
                checkpoint_uncertain_closed['head_sha256'] ==
                    checkpoint_uncertain_state['head_sha256'] and
                checkpoint_uncertain_state['attempts'] == 1 and
                checkpoint_uncertain_state['pending_token'] is None and
                checkpoint_uncertain_state['review_required'] and
                not checkpoint_uncertain_state['completed'] and
                checkpoint_uncertain_state['last_evaluated_at'] == 7600 and
                checkpoint_uncertain_state['last_outcome'] ==
                    'CHECKPOINT_UNCERTAIN' and
                checkpoint_uncertain_state['last_detail_code'] ==
                    'CHECKPOINT_STATE_UNCERTAIN' and
                checkpoint_uncertain_state['next_allowed_at'] == 0 and
                not checkpoint_uncertain_cursor.path.exists(),
            uncertain_outcome_closes_without_retry_or_external_access=
                uncertain_closed['pending_outcome_closed'] and
                not uncertain_closed['duplicate_close'] and
                uncertain_closed['outcome_uncertainty_preserved'] and
                not uncertain_closed['provider_request_performed'] and
                not uncertain_closed['credential_access_performed'] and
                not uncertain_closed['cursor_read_performed'] and
                not uncertain_closed['cursor_write_performed'] and
                not uncertain_closed['retry_scheduled'] and
                uncertain_state['review_required'] and
                uncertain_state['last_detail_code'] ==
                    'OUTCOME_CLOCK_UNCERTAIN' and
                uncertain_state['next_allowed_at'] == 0,
            uncertain_outcome_close_replay_is_byte_stable=
                uncertain_replay['duplicate_close'] and
                uncertain_budget.path.read_bytes() == uncertain_bytes and
                uncertain_state['attempts'] == 1,
            no_sleep_loop_or_financial_authority=
                not result['automatic_retry'] and
                not result['automatic_reconnect_performed'] and
                all(result[flag] is False for flag in FLAGS),
            no_private_identifier_or_credential_echo=all(token not in encoded
                for token in (account, '01K0000', '11111111',
                    'fixture_key_only_123', 'fixture_secret_only_123')))
    return dict(source='TEMPORARY_INJECTED_ACTIVITY_SSE_RECONNECT_BUDGET_FIXTURE',
        passed=all(checks.values()), **checks,
        actual_storage_retained=False, actual_provider_access=False,
        actual_stream_connection=False, actual_vault_access=False,
        **{flag: False for flag in FLAGS})
