"""Explicit original-ID paper lookup with retained attempt and outcome admission.

No default path, request preparation, sending, cancellation, retries or ledger
application. Only a previously uncertain original journal request is admitted.
"""
import hashlib
import time
from nexus import alpaca_paper_inspection as transport
from nexus.broker_lookup_policy import LOOKUP_URL


def _credential_current(check):
    """Sample an untrusted credential binding without exposing its failure."""
    try:
        return check() is True
    except Exception:
        pass
    raise transport.PaperInspectionError(
        'PAPER_RECOVERY_CREDENTIAL_CHECK_FAILED') from None


def _exact_plain_equal(value, expected):
    """Compare one JSON-like value without invoking subclass equality."""
    if type(value) is not type(expected):
        return False
    if type(expected) is dict:
        if (len(value) != len(expected) or
                any(type(key) is not str for key in value) or
                set(value) != set(expected)):
            return False
        return all(_exact_plain_equal(value[key], expected[key])
            for key in expected)
    if type(expected) is list:
        return (len(value) == len(expected) and
            all(_exact_plain_equal(item, expected[index])
                for index, item in enumerate(value)))
    return (type(expected) in (str, int, float, bool, type(None)) and
        value == expected)


def _storage_paths(journal,pacing,provider_budget=None):
    if pacing is None:return
    from nexus.broker_request_journal import BrokerRequestJournal
    from nexus.paper_read_pacing import PaperReadPacing
    from nexus.sqlite_journal_guard import check_path_set
    if type(journal) is not BrokerRequestJournal or type(pacing) is not PaperReadPacing:
        transport._fail('PAPER_RECOVERY_STORES_REQUIRED')
    paths=[journal.path,pacing.path]
    if provider_budget is not None:
        from nexus.paper_provider_read_budget import PaperProviderReadBudget
        if type(provider_budget) is not PaperProviderReadBudget:
            transport._fail('PAPER_RECOVERY_STORES_REQUIRED')
        paths.append(provider_budget.path)
    check_path_set(paths,'PAPER_RECOVERY_')


def recover_original(journal, client_order_id, api_key, api_secret, *, expected_account_id,
                     confirm_read_only_paper=False, opener=None, wall_clock=time.time,
                     elapsed_clock=time.monotonic, permission_check=lambda: True,
                     credential_check=lambda: True, pacing=None, expected_request_head=None, expected_pacing_head=None,
                     provider_budget=None, expected_provider_budget_head=None):
    if confirm_read_only_paper is not True:transport._fail('PAPER_INSPECTION_EXPLICIT_AUTHORIZATION_REQUIRED')
    _storage_paths(journal,pacing,provider_budget)
    session = transport._ReadSession(api_key, api_secret,
        confirm_read_only_paper=confirm_read_only_paper, opener=opener,
        wall_clock=wall_clock, elapsed_clock=elapsed_clock, permission_check=permission_check,
        pacing=pacing, expected_account_id=expected_account_id,expected_pacing_head=expected_pacing_head,
        provider_budget=provider_budget,expected_provider_budget_head=expected_provider_budget_head,
        operation='ORIGINAL_ID_RECOVERY')
    expected = transport._uuid(expected_account_id)
    # Read-only before any network or write. No untracked/foreign lookup target.
    request = journal.lookup_request(client_order_id)
    if expected_request_head is not None and request['head_sha256']!=expected_request_head:
        transport._fail('PAPER_RECOVERY_SELECTION_HEAD_CHANGED')
    if request['account_sha256'] != hashlib.sha256(expected.encode()).hexdigest():
        transport._fail('PAPER_RECOVERY_ACCOUNT_SCOPE_DISAGREEMENT')
    with session:
        ticket = journal.begin_lookup_checked(client_order_id, admission=session.evaluated_at,expected_head=expected_request_head)
        before = transport._account(session.get(transport.URLS[0]))
        if before['id'] != expected:
            transport._fail('PAPER_RECOVERY_ACCOUNT_ID_DISAGREEMENT')
        outcome = session.get(LOOKUP_URL + '?client_order_id=' + client_order_id, lookup=True)
        double_checked = False
        if outcome.get('status_code') == 200:
            after = transport._account(session.get(transport.URLS[0]))
            if before != after:
                transport._fail('PAPER_RECOVERY_ACCOUNT_CHANGED_DURING_READ')
            double_checked = True
        # Non-found outcomes credit no observation. Preserve their cooldown/auth
        # blocks without extra requests after a rate limit or authentication loss.
        if not _credential_current(credential_check):
            transport._fail('PAPER_RECOVERY_CREDENTIALS_CHANGED')
        session.checkpoint()
        result = journal.finish_lookup_checked(client_order_id, ticket['lookup_token'],
                                                admission=session.evaluated_at, **outcome)
        result_head=result.get('head_sha256') if type(result) is dict else None
        if type(result_head) is not str:
            transport._fail('PAPER_RECOVERY_RESULT_REPLAY_DISAGREEMENT')
        try:
            with journal.locked_request_snapshot(client_order_id,
                    expected_head=result_head) as read_request:
                retained=read_request()
                expected_result=dict(**retained['request'],duplicate=False,
                    lookup_token=ticket['lookup_token'],head_sha256=result_head,
                    hypothetical_lookup=dict(method='GET',url=LOOKUP_URL,
                        query=dict(client_order_id=client_order_id),sendable=False))
                if not _exact_plain_equal(result, expected_result):
                    transport._fail('PAPER_RECOVERY_RESULT_REPLAY_DISAGREEMENT')
                if not _credential_current(credential_check):
                    transport._fail('PAPER_RECOVERY_CREDENTIALS_CHANGED')
                session.checkpoint()  # A revoked/lost acknowledgment never erases a committed observation.
                if outcome.get('status_code')==200:
                    session.bind_result_projection(dict(
                        client_order_id=client_order_id,journal=expected_result))
                return dict(mode='EXPLICIT_PAPER_ORIGINAL_ID_RECOVERY',
                            source='INJECTED_UNATTESTED' if session.injected else 'PAPER_HTTPS_READS',
                            account_identity_checked=True, account_fields_double_checked=double_checked,
                            journal=expected_result, automatic_retry=False,
                            sendable=False,
                            ready_for_routing=False, spendable_funds_verified=False,
                            broker_account_reconciled=False, broker_connected=False,
                            live_orders_enabled=False, ledger_applied=False,
                            limitations='Original-ID lookup observations only. No inferred execution prices, fees, holdings, order absence or resubmission permission. Account reads are sequential, not atomic. Interrupted lookups remain pending for explicit review.')
        except transport.PaperInspectionError:
            raise
        except ValueError:
            pass
        transport._fail('PAPER_RECOVERY_RESULT_REPLAY_DISAGREEMENT')
