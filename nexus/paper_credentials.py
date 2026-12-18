"""Explicit Windows paper-read credentials. No startup, order or funding authority.

One OS entry keeps the pair together. It is not a transactional database or a
cross-process lease. Python cannot promise erasure of immutable secret strings.
"""
import hmac
import json
import os
import re
import threading
import time
from uuid import UUID, uuid4

from nexus.alpaca_paper_inspection import inspect_account

SERVICE = 'NexusOperativeBrokerPaper'
ACCOUNT = 'AlpacaPaperReadOnlyV1'
MAX_RECORD = 1024
_operations = threading.Lock()
_control = threading.Lock()
_epoch = 0
_blocked = False


class PaperVaultError(ValueError):
    pass


def _fail(code):
    raise PaperVaultError('PAPER_VAULT_' + code)


def _vault():
    if os.name != 'nt':
        _fail('WINDOWS_ONLY')
    try:
        import keyring
        backend = keyring.get_keyring()
        if type(backend).__module__ != 'keyring.backends.Windows' or type(backend).__name__ != 'WinVaultKeyring':
            _fail('TRUSTED_BACKEND_REQUIRED')
        return backend  # Keep the exact checked backend; no later fallback lookup.
    except PaperVaultError:
        raise
    except Exception:
        raise PaperVaultError('PAPER_VAULT_UNAVAILABLE') from None


def _credential(value):
    if type(value) is not str or not re.fullmatch(r'[A-Za-z0-9_-]{16,256}', value):
        _fail('CREDENTIAL_FORMAT_INVALID')


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            _fail('RECORD_INVALID')
        result[key] = value
    return result


def _decode(raw):
    if type(raw) is not str or len(raw) > MAX_RECORD:
        _fail('RECORD_INVALID')
    try:
        record = json.loads(raw, object_pairs_hook=_pairs)
        if type(record) is not dict or set(record) != {'version', 'provider', 'environment', 'scope', 'revision', 'api_key', 'api_secret'}:
            _fail('RECORD_INVALID')
        if (type(record['version']) is not int or record['version'] != 1 or
                any(type(record[key]) is not str for key in ('provider','environment','scope','revision')) or
                record['provider'] != 'alpaca' or record['environment'] != 'paper' or
                record['scope'] != 'account_read'):
            _fail('RECORD_INVALID')
        revision = record['revision']
        if len(revision) != 36 or str(UUID(revision)) != revision or UUID(revision).version != 4:
            _fail('RECORD_INVALID')
        _credential(record['api_key']); _credential(record['api_secret'])
        return record
    except PaperVaultError:
        raise
    except Exception:
        raise PaperVaultError('PAPER_VAULT_RECORD_INVALID') from None


def _summary(configured):
    with _control:
        blocked = _blocked
    return dict(configured=configured, storage='WINDOWS_CREDENTIAL_MANAGER',
                scope='PAPER_ACCOUNT_READ_ONLY', review_required=blocked,
                broker_connected=False, automatic_requests=False,
                ready_for_routing=False, live_orders_enabled=False, money_movement_enabled=False)


def _begin_mutation():
    global _epoch, _blocked
    with _control:
        _epoch += 1
        _blocked = True  # Revoke reads before attempting vault IO or waiting.
        epoch = _epoch
    if not _operations.acquire(blocking=False):
        _fail('BUSY_REVIEW_REQUIRED')
    return epoch


def _complete_mutation(epoch):
    global _blocked
    with _control:
        if epoch != _epoch:
            _fail('MUTATION_SUPERSEDED')
        _blocked = False


def install(api_key, api_secret, *, confirm_store=False):
    """Explicit save/replace only; acknowledges after exact OS readback."""
    if confirm_store is not True:
        _fail('STORE_CONFIRMATION_REQUIRED')
    _credential(api_key); _credential(api_secret)
    epoch = _begin_mutation()
    try:
        backend = _vault()
        record = dict(version=1, provider='alpaca', environment='paper', scope='account_read',
                      revision=str(uuid4()), api_key=api_key, api_secret=api_secret)
        raw = json.dumps(record, sort_keys=True, separators=(',', ':'), allow_nan=False)
        if len(raw) > MAX_RECORD:
            _fail('RECORD_INVALID')
        backend.set_password(SERVICE, ACCOUNT, raw)
        if backend.get_password(SERVICE, ACCOUNT) != raw:
            _fail('SAVE_UNCONFIRMED')
        _complete_mutation(epoch)
        return _summary(True)
    except PaperVaultError:
        raise
    except Exception:
        raise PaperVaultError('PAPER_VAULT_SAVE_UNCONFIRMED') from None
    finally:
        _operations.release()


def status():
    """Explicit local OS inspection only; never a provider request or permission."""
    if not _operations.acquire(blocking=False):
        _fail('BUSY_REVIEW_REQUIRED')
    try:
        raw = _vault().get_password(SERVICE, ACCOUNT)
        if raw is not None:
            _decode(raw)
        return _summary(raw is not None)
    except PaperVaultError:
        raise
    except Exception:
        raise PaperVaultError('PAPER_VAULT_STATUS_UNAVAILABLE') from None
    finally:
        _operations.release()


def remove(*, confirm_remove=False):
    """Revoke this process first, then delete and verify absence; no false ack."""
    if confirm_remove is not True:
        _fail('REMOVE_CONFIRMATION_REQUIRED')
    epoch = _begin_mutation()
    try:
        backend = _vault()
        if backend.get_password(SERVICE, ACCOUNT) is not None:
            backend.delete_password(SERVICE, ACCOUNT)
        if backend.get_password(SERVICE, ACCOUNT) is not None:
            _fail('DELETE_UNCONFIRMED')
        _complete_mutation(epoch)
        return _summary(False)
    except PaperVaultError:
        raise
    except Exception:
        raise PaperVaultError('PAPER_VAULT_DELETE_UNCONFIRMED') from None
    finally:
        _operations.release()


def _current(epoch):
    with _control:
        return not _blocked and epoch == _epoch


def _saved_pair_current(epoch, raw):
    """Require the exact captured vault record at a transport checkpoint.

    The process-local epoch rejects local mutation immediately.  The fresh
    opaque vault read also rejects replacement by another process.  A busy or
    unavailable vault is uncertainty and therefore denial, never permission.
    """
    if not _current(epoch) or not _operations.acquire(blocking=False):
        return False
    try:
        current_raw = _vault().get_password(SERVICE, ACCOUNT)
        return (type(current_raw) is str and type(raw) is str and
                hmac.compare_digest(current_raw, raw) and
                _current(epoch))
    except Exception:
        return False
    finally:
        _operations.release()


def _capture():
    if not _operations.acquire(blocking=False):
        _fail('BUSY_REVIEW_REQUIRED')
    try:
        with _control:
            if _blocked:
                _fail('LOCAL_REVIEW_REQUIRED')
            epoch = _epoch
        raw = _vault().get_password(SERVICE, ACCOUNT)
        if raw is None:
            _fail('NOT_CONFIGURED')
        record = _decode(raw)
        if not _current(epoch):
            _fail('READ_REVOKED')
        return epoch, raw, record
    except PaperVaultError:
        raise
    except Exception:
        raise PaperVaultError('PAPER_VAULT_STATUS_UNAVAILABLE') from None
    finally:
        _operations.release()


def _read_preflight(expected_account_id,pacing,wall_clock,expected_pacing_head):
    """No vault, writes or reservation. Actual owned admission rechecks the head."""
    if expected_pacing_head is not None and (pacing is None or type(expected_pacing_head) is not str or
        re.fullmatch('[0-9a-f]{64}',expected_pacing_head) is None):_fail('READ_PACING_HEAD_INVALID')
    if pacing is None:return None
    from nexus.paper_read_pacing import PaperReadPacing
    from nexus.alpaca_paper_inspection import _uuid,_sanitize,PaperInspectionError
    from nexus.broker_lookup_policy import clock
    if type(pacing) is not PaperReadPacing or pacing.account!=_uuid(expected_account_id):_fail('READ_PACING_SCOPE')
    state=pacing.inspect()
    try:pacing._admit(state,clock(wall_clock()))
    except ValueError as exc:
        # Preserve the existing inspection exception class and the quote
        # preflight's fixed pacing codes. Never forward arbitrary callback text.
        codes=('PENDING_REVIEW','BLOCKED_REVIEW','CLOCK_REGRESSION','COOLDOWN','SESSION_CAP')
        if str(exc) in tuple('PAPER_READ_PACING_'+code for code in codes):
            raise PaperInspectionError(str(exc)) from None
        _sanitize(exc)
    if expected_pacing_head is not None and state['head_sha256']!=expected_pacing_head:_fail('READ_PACING_HEAD_CHANGED')
    return state['head_sha256']


def _provider_preflight(provider_budget,pacing,wall_clock,expected_provider_budget_head):
    """Provider-scope budget check before opening the OS credential pair."""
    if expected_provider_budget_head is not None and (provider_budget is None or
        type(expected_provider_budget_head) is not str or
        re.fullmatch('[0-9a-f]{64}',expected_provider_budget_head) is None):
        _fail('READ_PROVIDER_BUDGET_HEAD_INVALID')
    if provider_budget is None:return None
    from nexus.paper_provider_read_budget import PaperProviderReadBudget
    from nexus.paper_read_pacing import PaperReadPacing
    from nexus.sqlite_journal_guard import check_path_set
    if type(provider_budget) is not PaperProviderReadBudget or type(pacing) is not PaperReadPacing:
        _fail('READ_PROVIDER_BUDGET_SCOPE')
    check_path_set((provider_budget.path,pacing.path),'PAPER_VAULT_PROVIDER_BUDGET_')
    try:return provider_budget.preflight(admission=wall_clock,expected_head=expected_provider_budget_head)
    except ValueError as exc:
        from nexus.alpaca_paper_inspection import PaperInspectionError
        raise PaperInspectionError(str(exc)) from None


def inspect_saved(*, confirm_read_only_paper=False, expected_account_id=None,
                  opener=None, wall_clock=time.time, elapsed_clock=time.monotonic, pacing=None, expected_pacing_head=None,
                  provider_budget=None, expected_provider_budget_head=None):
    """One explicitly confirmed read. Keep secrets out of all returned records.

    Local mutation epochs fence IO checkpoints. Final OS readback also rejects a
    changed entry from another process; it cannot physically cancel remote IO or
    establish cross-process ownership. No automatic retry/rearm after a failure.
    """
    if confirm_read_only_paper is not True:
        _fail('READ_CONFIRMATION_REQUIRED')
    expected_pacing_head=_read_preflight(expected_account_id,pacing,wall_clock,expected_pacing_head)
    expected_provider_budget_head=_provider_preflight(provider_budget,pacing,wall_clock,expected_provider_budget_head)
    epoch, raw, record = _capture()
    def credential_check():
        return _saved_pair_current(epoch, raw)
    result = inspect_account(record['api_key'], record['api_secret'], confirm_read_only_paper=True,
        expected_account_id=expected_account_id, opener=opener, wall_clock=wall_clock,
        elapsed_clock=elapsed_clock, permission_check=credential_check, pacing=pacing,expected_pacing_head=expected_pacing_head,
        provider_budget=provider_budget,expected_provider_budget_head=expected_provider_budget_head)
    current_epoch, current_raw, _ = _capture()
    if (epoch != current_epoch or raw != current_raw or
            not credential_check()):
        _fail('READ_REVOKED')
    return result


def recover_saved(journal, client_order_id, *, expected_account_id,
                  confirm_read_only_paper=False, opener=None, wall_clock=time.time,
                  elapsed_clock=time.monotonic, pacing=None, expected_request_head=None, expected_pacing_head=None,
                  provider_budget=None, expected_provider_budget_head=None):
    """Internal opt-in original-ID recovery; no application endpoint/default path."""
    if confirm_read_only_paper is not True:
        _fail('READ_CONFIRMATION_REQUIRED')
    from nexus.broker_paper_recovery import recover_original,_storage_paths
    _storage_paths(journal,pacing,provider_budget)
    expected_pacing_head=_read_preflight(expected_account_id,pacing,wall_clock,expected_pacing_head)
    expected_provider_budget_head=_provider_preflight(provider_budget,pacing,wall_clock,expected_provider_budget_head)
    epoch, raw, record = _capture()
    def credential_check():
        current_epoch, current_raw, _ = _capture()
        return (epoch == current_epoch and raw == current_raw and
                _saved_pair_current(epoch, raw))
    def permission_check():
        return _saved_pair_current(epoch, raw)
    result = recover_original(journal, client_order_id, record['api_key'], record['api_secret'],
        expected_account_id=expected_account_id, confirm_read_only_paper=True, opener=opener,
        wall_clock=wall_clock, elapsed_clock=elapsed_clock, permission_check=permission_check,
        credential_check=credential_check, pacing=pacing,expected_request_head=expected_request_head,expected_pacing_head=expected_pacing_head,
        provider_budget=provider_budget,expected_provider_budget_head=expected_provider_budget_head)

    if not credential_check():
        _fail('READ_REVOKED')
    return result


def collect_saved(orders, *, expected_account_id, after, until,
                  confirm_read_only_paper=False, opener=None, wall_clock=time.time,
                  elapsed_clock=time.monotonic, activity_store=None, pacing=None, input_guard=lambda:True,expected_pacing_head=None,
                  provider_budget=None, expected_provider_budget_head=None):
    """Internal one-shot activity collection; no runtime route or automatic start."""
    if confirm_read_only_paper is not True:
        _fail('READ_CONFIRMATION_REQUIRED')
    from nexus.alpaca_activity_collection import collect_activities
    from nexus.alpaca_activity_collection import _storage_paths
    _storage_paths(activity_store,pacing,provider_budget)
    if input_guard() is not True:_fail('ACTIVITY_INPUT_CHANGED')
    expected_pacing_head=_read_preflight(expected_account_id,pacing,wall_clock,expected_pacing_head)
    expected_provider_budget_head=_provider_preflight(provider_budget,pacing,wall_clock,expected_provider_budget_head)
    epoch, raw, record = _capture()
    def credential_check():
        current_epoch, current_raw, _ = _capture()
        return (epoch == current_epoch and raw == current_raw and
                _saved_pair_current(epoch, raw))
    def permission_check():
        return input_guard() is True and _saved_pair_current(epoch, raw)
    result = collect_activities(record['api_key'], record['api_secret'], orders,
        expected_account_id=expected_account_id, after=after, until=until,
        confirm_read_only_paper=True, opener=opener, wall_clock=wall_clock,
        elapsed_clock=elapsed_clock, permission_check=permission_check,
        credential_check=credential_check, activity_store=activity_store, pacing=pacing,expected_pacing_head=expected_pacing_head,
        provider_budget=provider_budget,expected_provider_budget_head=expected_provider_budget_head)
    if input_guard() is not True or not credential_check():
        _fail('READ_REVOKED')
    return result


def collect_activity_sse_saved(*, expected_account_id, initial_events,
        reconnect_reason, cursor_store, expected_cursor_head,
        reconnect_budget, expected_budget_head, evaluated_at,
        confirm_reconnect_attempt=False, confirm_read_only_paper=False,
        confirm_cursor_checkpoint=False, opener=None, wall_clock=time.time,
        elapsed_clock=time.monotonic, outcome_clock=time.time,
        permission_check=lambda: True, emergency_stop_check=None):
    """One explicit saved-pair Activity SSE attempt; no loop or retry."""
    from nexus.alpaca_activity_sse_reconnect_budget import (
        REASONS, collect_and_checkpoint_due)
    if (confirm_reconnect_attempt is not True or
            confirm_read_only_paper is not True or
            confirm_cursor_checkpoint is not True):
        _fail('READ_CONFIRMATION_REQUIRED')
    if (type(reconnect_reason) is not str or
            reconnect_reason not in REASONS):
        _fail('READ_RECONNECT_REASON_INVALID')
    if not callable(permission_check) or not callable(emergency_stop_check):
        _fail('READ_REVOKED')
    try:
        permission_admitted = permission_check()
        emergency_stopped = emergency_stop_check()
    except Exception:
        _fail('READ_REVOKED')
    if permission_admitted is not True or emergency_stopped is not False:
        _fail('READ_REVOKED')
    epoch, raw, record = _capture()

    def current():
        return (_current(epoch) and permission_check() is True and
                _saved_pair_current(epoch, raw))

    def credential_check():
        if not current():
            return False
        current_epoch, current_raw, _ = _capture()
        return (epoch == current_epoch and raw == current_raw and
                current())

    result = collect_and_checkpoint_due(record['api_key'],
        record['api_secret'], expected_account_id=expected_account_id,
        initial_events=initial_events, reconnect_reason=reconnect_reason,
        cursor_store=cursor_store, expected_cursor_head=expected_cursor_head,
        reconnect_budget=reconnect_budget,
        expected_budget_head=expected_budget_head,
        evaluated_at=evaluated_at,
        confirm_reconnect_attempt=confirm_reconnect_attempt,
        confirm_read_only_paper=confirm_read_only_paper,
        confirm_cursor_checkpoint=confirm_cursor_checkpoint, opener=opener,
        wall_clock=wall_clock, elapsed_clock=elapsed_clock,
        outcome_clock=outcome_clock, permission_check=current,
        emergency_stop_check=emergency_stop_check,
        credential_check=credential_check)
    if not credential_check():
        _fail('READ_REVOKED')
    return dict(result, actual_vault_access=True)


def inspect_rules_saved(*,expected_account_id,confirm_read_only_paper=False,opener=None,
                        wall_clock=time.time,elapsed_clock=time.monotonic,pacing=None,expected_pacing_head=None,
                        provider_budget=None,expected_provider_budget_head=None):
    """Explicit saved-pair asset read with mutation fence and final OS readback."""
    if confirm_read_only_paper is not True:_fail('READ_CONFIRMATION_REQUIRED')
    from nexus.paper_asset_rules import inspect_rules
    from nexus.alpaca_paper_inspection import _uuid
    expected_account_id=_uuid(expected_account_id)
    expected_pacing_head=_read_preflight(expected_account_id,pacing,wall_clock,expected_pacing_head)
    expected_provider_budget_head=_provider_preflight(provider_budget,pacing,wall_clock,expected_provider_budget_head)
    epoch,raw,record=_capture()
    def credential_check():return _saved_pair_current(epoch,raw)
    result=inspect_rules(record['api_key'],record['api_secret'],expected_account_id=expected_account_id,
        confirm_read_only_paper=True,opener=opener,wall_clock=wall_clock,elapsed_clock=elapsed_clock,
        permission_check=credential_check,pacing=pacing,expected_pacing_head=expected_pacing_head,
        provider_budget=provider_budget,expected_provider_budget_head=expected_provider_budget_head)
    current_epoch,current_raw,_=_capture()
    if epoch!=current_epoch or raw!=current_raw or not credential_check():_fail('READ_REVOKED')
    return result


def inspect_quote_saved(*,expected_account_id,confirm_read_only_paper=False,pacing=None,opener=None,
                        wall_clock=time.time,elapsed_clock=time.monotonic,expected_pacing_head=None,
                        provider_budget=None,expected_provider_budget_head=None):
    """Internal explicit fixed-host quote observation; no Portal route/startup read."""
    return _consume_quote_saved(expected_account_id=expected_account_id,confirm_read_only_paper=confirm_read_only_paper,
        pacing=pacing,opener=opener,wall_clock=wall_clock,elapsed_clock=elapsed_clock,expected_pacing_head=expected_pacing_head,
        provider_budget=provider_budget,expected_provider_budget_head=expected_provider_budget_head)


def _consume_quote_saved(*,expected_account_id,confirm_read_only_paper=False,pacing=None,opener=None,
                         wall_clock=time.time,elapsed_clock=time.monotonic,consumer=None,permission_check=lambda:True,expected_pacing_head=None,
                         provider_budget=None,expected_provider_budget_head=None):
    """Keep saved-pair fencing through an internal private retention consumer."""
    if confirm_read_only_paper is not True:_fail('READ_CONFIRMATION_REQUIRED')
    from nexus.paper_quote_observation import inspect_quote,_scope
    account=_scope(expected_account_id,pacing)
    if permission_check() is not True:_fail('READ_REVOKED')
    expected_pacing_head=_read_preflight(expected_account_id,pacing,wall_clock,expected_pacing_head)
    expected_provider_budget_head=_provider_preflight(provider_budget,pacing,wall_clock,expected_provider_budget_head)
    epoch,raw,record=_capture()
    def current():return _current(epoch) and permission_check() is True and _saved_pair_current(epoch,raw)
    def rechecked():
        if not current():_fail('READ_REVOKED')
        current_epoch,current_raw,_=_capture()
        if epoch!=current_epoch or raw!=current_raw or not current():_fail('READ_REVOKED')
        return True
    result=inspect_quote(record['api_key'],record['api_secret'],expected_account_id=account,
        confirm_read_only_paper=True,pacing=pacing,opener=opener,wall_clock=wall_clock,elapsed_clock=elapsed_clock,
        permission_check=current,expected_pacing_head=expected_pacing_head,
        provider_budget=provider_budget,expected_provider_budget_head=expected_provider_budget_head)
    rechecked()
    if consumer is None:return result
    retained=consumer(result,rechecked)
    rechecked()
    return retained
