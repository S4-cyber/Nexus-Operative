"""Strict offline POST/GET/SSE uncertainty coverage matrix.

This module composes existing disposable fixtures.  It performs no provider,
vault, retained-storage, routing, or financial operation and grants no runtime
authority.  The matrix is deliberately compact: component details stay in
their separately validated release-profile reports.
"""
import builtins
import hashlib
import json

MODE = 'OFFLINE_PAPER_TRANSPORT_UNCERTAINTY_MATRIX'
SOURCE = 'SYNTHETIC_LOCAL_POST_GET_SSE_UNCERTAINTY_MATRIX'
LIMITATIONS = (
    'Exact-schema composition of disposable injected POST, GET and Activity '
    'SSE fixtures only. It proves that the reviewed local treatments cover '
    'single-attempt admission, unknown outcomes, lost acknowledgements, '
    'explicit recovery, bounded pacing, emergency-stop revocation and cold '
    'replay together. Canonical SHA-256 references identify the exact '
    'validated public component dictionaries, but do not attest their '
    'execution or origin. It does not attest provider identity, an authorized '
    'paper account, credentials, source delivery, broker-wide quotas, native '
    'durability, fees, funds, holdings, routing, sustained operation, '
    'performance, profitability or release acceptance.')

AUTHORITY_FLAGS = (
    'actual_provider_access', 'actual_vault_access',
    'actual_stream_connection', 'actual_storage_retained',
    'provider_source_attested', 'stream_delivery_verified',
    'broker_wide_quota_verified', 'distributed_ownership_verified',
    'native_power_loss_durability_verified', 'broker_account_reconciled',
    'spendable_funds_verified', 'fee_coverage_complete',
    'historical_replay_complete', 'ready_for_routing',
    'live_orders_enabled', 'money_movement_enabled', 'release_approved')

CHECKS = (
    'get_auth_denial_review_bound', 'get_lost_acknowledgement_replayed',
    'get_commit_durability_uncertainty_not_replayed',
    'get_cooldown_and_capacity_preserved',
    'get_permission_revocation_retained_pending_without_retry',
    'get_permission_check_failure_retained_pending_without_retry',
    'get_clock_check_failure_retained_pending_without_retry',
    'get_recovery_permission_check_failure_retained_pending_without_retry',
    'get_recovery_clock_check_failure_retained_pending_without_retry',
    'get_recovery_post_commit_permission_loss_retained_without_retry',
    'get_recovery_post_commit_clock_failure_retained_without_retry',
    'get_credential_revocation_retained_pending_without_retry',
    'get_credential_change_blocks_next_request',
    'get_credential_check_failure_retained_pending_without_retry',
    'get_recovery_credential_check_failure_retained_pending_without_retry',
    'get_recovery_post_commit_credential_failure_retained_without_retry',
    'recovery_terminal_result_head_advance_blocked',
    'recovery_terminal_result_forgery_blocked',
    'post_single_attempt_and_safety_windows_bound',
    'post_response_observation_commit_durability_review_blocked',
    'post_unknown_outcome_retained_for_original_id',
    'post_terminal_recovery_lost_acknowledgement_replayed',
    'post_original_request_never_rearmed',
    'post_replaced_owner_interruption_review_bound',
    'post_interrupted_terminal_recovery_bound',
    'sse_failure_retained_without_automatic_retry',
    'sse_due_retry_explicit_and_single',
    'sse_emergency_stop_independent',
    'sse_lost_acknowledgements_replayed_without_extra_get',
    'sse_reconciliation_replay_byte_stable',
    'all_component_schemas_exact', 'all_external_authority_denied')

GET_KEYS = frozenset((
    'source', 'passed', 'exact_review_block_bound',
    'recovery_acknowledgement_cold_replayed',
    'commit_durability_uncertainty_not_cold_replayed',
    'provider_budget_file_identity_rechecked',
    'provider_budget_file_fingerprint_rechecked',
    'provider_budget_file_set_rechecked_on_return',
    'provider_budget_ownership_rechecked_on_exit',
    'blocked_history_preserved', 'cooldown_preserved',
    'session_capacity_not_reclaimed', 'actual_provider_access',
    'actual_vault_access', 'broker_account_reconciled',
    'spendable_funds_verified', 'ready_for_routing',
    'live_orders_enabled', 'money_movement_enabled', 'release_approved'))
GET_FALSE = frozenset((
    'actual_provider_access', 'actual_vault_access',
    'broker_account_reconciled', 'spendable_funds_verified',
    'ready_for_routing', 'live_orders_enabled', 'money_movement_enabled',
    'release_approved'))

POST_TRANSPORT_KEYS = frozenset((
    'source', 'passed', 'exactly_one_post', 'marker_committed_before_post',
    'account_and_position_capacity_resampled',
    'post_reservation_risk_resampled', 'post_reservation_asset_resampled',
    'open_order_reservations_absent_at_three_samples',
    'post_transport_credentials_rechecked',
    'post_transport_controls_rechecked',
    'typed_local_transport_authorization_consumed',
    'pre_post_journal_writer_exclusion',
    'explicit_emergency_stop_binding',
    'trusted_transport_deadline_enforced',
    'terminal_store_bindings_rechecked',
    'request_and_post_budget_store_bindings_pinned',
    'request_and_post_budget_file_identities_pinned',
    'post_reservation_durable_heads_rechecked',
    'post_budget_reservation_cold_replayed',
    'reservation_admission_window_bound', 'request_marker_cold_replayed',
    'request_marker_admission_window_bound',
    'provider_budget_commit_durability_stops_before_post',
    'request_marker_commit_durability_stops_before_post',
    'response_budget_completion_commit_durability_stops_before_replay',
    'safety_closure_completion_process_control_preserved',
    'safety_closure_commit_durability_stops_before_replay',
    'active_process_control_survives_safety_closure_failure',
    'response_observation_cold_replayed',
    'response_observation_commit_durability_review_blocked',
    'response_observation_head_bound_to_post_budget',
    'response_budget_completion_cold_replayed',
    'post_response_persistence_stop_independent',
    'post_response_local_completion_stop_independent',
    'response_observation_completion_bracketed',
    'response_completion_window_bound', 'not_sent_completion_window_bound',
    'outcome_unknown_completion_window_bound',
    'safety_closure_request_head_bracketed',
    'alpaca_post_budget_scope_required',
    'late_open_order_blocked_before_reservation',
    'foreign_position_blocked_before_reservation',
    'post_reservation_open_order_blocked_before_post',
    'late_risk_change_blocked_before_reservation',
    'post_reservation_risk_change_blocked_before_post',
    'post_reservation_asset_change_blocked_before_post',
    'exact_asset_flag_types_required',
    'final_provider_owner_reproved_before_post',
    'safety_closure_cold_replayed', 'response_retained',
    'transport_loss_preserved_for_original_id_lookup',
    'local_provider_post_budget_retained', 'repeat_submission_blocked',
    'output_never_sendable', 'actual_provider_access',
    'actual_vault_access', 'broker_account_reconciled',
    'spendable_funds_verified', 'ready_for_routing',
    'live_orders_enabled', 'money_movement_enabled', 'release_approved'))
POST_TRANSPORT_FALSE = GET_FALSE

POST_RECOVERY_KEYS = frozenset((
    'source', 'passed', 'exact_terminal_resolution_bound',
    'pre_submission_terminal_rejected',
    'pre_submission_observation_rejected',
    'recovery_acknowledgement_cold_replayed',
    'request_path_identity_rechecked', 'request_file_fingerprint_rechecked',
    'request_replay_fingerprint_rechecked_after_load',
    'request_proof_final_before_budget_commit',
    'request_proof_rechecked_after_budget_receipts',
    'request_snapshot_rechecked_on_exit',
    'post_budget_file_identity_rechecked',
    'post_budget_file_fingerprint_rechecked',
    'post_budget_file_set_rechecked_on_return',
    'post_budget_ownership_rechecked_on_exit',
    'write_process_control_preserved',
    'receipt_process_control_preserved',
    'owner_finalization_process_control_preserved',
    'process_control_groups_supported',
    'write_process_control_group_preserved',
    'receipt_process_control_group_preserved',
    'owner_finalization_process_control_group_preserved',
    'process_control_group_boundary_safe',
    'request_writer_excluded_through_commit', 'unknown_history_preserved',
    'cooldown_preserved', 'original_request_not_rearmed',
    'unresolved_request_denied', 'actual_provider_access',
    'actual_vault_access', 'broker_account_reconciled',
    'spendable_funds_verified', 'ready_for_routing',
    'live_orders_enabled', 'money_movement_enabled', 'release_approved'))
POST_RECOVERY_FALSE = GET_FALSE | (frozenset() if hasattr(
    builtins, 'BaseExceptionGroup') else frozenset((
        'process_control_groups_supported',
        'write_process_control_group_preserved',
        'receipt_process_control_group_preserved',
        'owner_finalization_process_control_group_preserved')))

POST_INTERRUPTION_KEYS = frozenset((
    'source', 'passed', 'ordinary_interrupt_refused_replaced_owner',
    'replaced_owner_interrupted_exactly_once',
    'lost_acknowledgement_cold_replayed',
    'unknown_outcome_and_cooldown_preserved',
    'terminal_original_id_recovery_bound',
    'write_process_control_preserved',
    'receipt_process_control_preserved',
    'owner_finalization_process_control_preserved',
    'process_control_groups_supported',
    'write_process_control_group_preserved',
    'receipt_process_control_group_preserved',
    'owner_finalization_process_control_group_preserved',
    'process_control_group_boundary_safe',
    'commit_durability_denial_preserved',
    'actual_provider_access', 'actual_vault_access', 'owner_repaired',
    'attempt_rearmed', 'automatic_retry', 'ready_for_routing',
    'live_orders_enabled', 'money_movement_enabled', 'release_approved'))
POST_INTERRUPTION_FALSE = frozenset((
    'actual_provider_access', 'actual_vault_access', 'owner_repaired',
    'attempt_rearmed', 'automatic_retry', 'ready_for_routing',
    'live_orders_enabled', 'money_movement_enabled', 'release_approved'))
if not hasattr(builtins, 'BaseExceptionGroup'):
    POST_INTERRUPTION_FALSE |= frozenset((
        'process_control_groups_supported',
        'write_process_control_group_preserved',
        'receipt_process_control_group_preserved',
        'owner_finalization_process_control_group_preserved'))

SSE_KEYS = frozenset((
    'source', 'passed', 'first_failure_retained_without_retry',
    'lost_reservation_ack_replays_without_provider_request',
    'lost_retry_result_ack_replays_without_new_attempt',
    'cursor_commit_durability_diagnostic_preserved',
    'reservation_commit_durability_replays_exactly',
    'commit_sync_preserves_process_control',
    'emergency_stop_blocks_before_reconnect_storage',
    'control_callback_mutation_blocks_before_provider_request',
    'control_callback_cursor_advance_blocks_before_provider_request',
    'preopen_cross_store_cursor_advance_blocks_provider_request',
    'provider_open_cursor_owner_blocks_competing_checkpoint',
    'provider_open_owner_release_failure_closes_response',
    'due_second_attempt_explicit_and_single',
    'checkpoint_and_budget_recover_together',
    'success_exception_rechecks_settled_files',
    'failure_exception_rechecks_settled_files',
    'pending_checkpoint_result_recovers_without_second_get',
    'checkpoint_reconciliation_lost_result_ack_recovers_exactly_once',
    'reconciliation_pins_budget_before_cursor_decision',
    'reconciliation_exception_rechecks_entry_files',
    'pending_checkpoint_exception_rechecks_settled_files',
    'reconciliation_exception_rechecks_settled_files',
    'checkpoint_reconciliation_replay_is_byte_stable',
    'type_confused_replays_rejected',
    'emergency_stop_retires_pending_without_external_access',
    'emergency_stop_closes_retry_wait_without_new_attempt',
    'emergency_stop_blocks_retry_schedule_during_result',
    'provider_retry_after_extends_durable_backoff',
    'provider_service_retry_after_extends_durable_backoff',
    'attempt_completion_anchors_reconnect_cooldown',
    'failed_clock_uncertainty_closes_from_trusted_admission',
    'checkpoint_uncertainty_closes_without_retry_or_external_access',
    'uncertain_outcome_closes_without_retry_or_external_access',
    'uncertain_outcome_close_replay_is_byte_stable',
    'no_private_identifier_or_credential_echo',
    'no_sleep_loop_or_financial_authority', 'actual_provider_access',
    'actual_vault_access', 'actual_stream_connection',
    'actual_storage_retained', 'provider_source_attested',
    'stream_delivery_verified', 'fee_coverage_complete',
    'historical_replay_complete', 'native_power_loss_durability_verified',
    'broker_account_reconciled', 'ready_for_routing',
    'live_orders_enabled', 'money_movement_enabled', 'release_approved'))
SSE_FALSE = frozenset((
    'actual_provider_access', 'actual_vault_access',
    'actual_stream_connection', 'actual_storage_retained',
    'provider_source_attested', 'stream_delivery_verified',
    'fee_coverage_complete', 'historical_replay_complete',
    'native_power_loss_durability_verified', 'broker_account_reconciled',
    'ready_for_routing', 'live_orders_enabled', 'money_movement_enabled',
    'release_approved'))

GET_REVOCATION_SOURCE = (
    'TEMPORARY_INJECTED_GET_PERMISSION_REVOCATION_FIXTURE')
GET_REVOCATION_KEYS = frozenset((
    'source', 'passed', 'permission_revoked_after_page_response',
    'permission_check_failure_blocks_continuation_get',
    'clock_check_failure_blocks_continuation_get',
    'recovery_permission_check_failure_preserves_lookup_pending',
    'recovery_permission_check_failure_preserves_read_budgets',
    'recovery_permission_check_failure_cold_replayed',
    'recovery_permission_retry_blocked_before_provider_io',
    'recovery_permission_retry_preserved_all_journals',
    'recovery_clock_check_failure_preserves_lookup_pending',
    'recovery_clock_check_failure_preserves_read_budgets',
    'recovery_clock_check_failure_cold_replayed',
    'recovery_clock_retry_blocked_before_provider_io',
    'recovery_clock_retry_preserved_all_journals',
    'recovery_post_commit_permission_loss_preserves_terminal_observation',
    'recovery_post_commit_permission_loss_preserves_read_budgets',
    'recovery_post_commit_permission_loss_cold_replayed',
    'recovery_post_commit_permission_retry_blocked_before_provider_io',
    'recovery_post_commit_permission_retry_preserved_all_journals',
    'recovery_post_commit_clock_failure_preserves_terminal_observation',
    'recovery_post_commit_clock_failure_preserves_read_budgets',
    'recovery_post_commit_clock_failure_cold_replayed',
    'recovery_post_commit_clock_retry_blocked_before_provider_io',
    'recovery_post_commit_clock_retry_preserved_all_journals',
    'collection_result_suppressed',
    'second_activity_page_not_requested', 'all_responses_closed',
    'account_pacing_pending', 'provider_budget_pending',
    'pending_operations_bound', 'cold_replay_heads_match',
    'cold_replay_tokens_match', 'retry_blocked_before_provider_io',
    'retry_preserved_pending_state',
    'no_private_identifier_or_credential_echo', 'automatic_retry',
    'actual_provider_access', 'actual_vault_access',
    'broker_account_reconciled', 'spendable_funds_verified',
    'ready_for_routing', 'live_orders_enabled', 'money_movement_enabled',
    'release_approved'))
GET_REVOCATION_FALSE = frozenset((
    'automatic_retry', 'actual_provider_access', 'actual_vault_access',
    'broker_account_reconciled', 'spendable_funds_verified',
    'ready_for_routing', 'live_orders_enabled', 'money_movement_enabled',
    'release_approved'))

GET_CREDENTIAL_REVOCATION_SOURCE = (
    'TEMPORARY_INJECTED_GET_CREDENTIAL_REVOCATION_FIXTURE')
GET_CREDENTIAL_REVOCATION_KEYS = frozenset((
    'source', 'passed', 'credential_revoked_after_final_response',
    'credential_change_blocks_continuation_get',
    'credential_check_failure_blocks_continuation_get',
    'recovery_credential_check_failure_preserves_lookup_pending',
    'recovery_credential_check_failure_preserves_read_budgets',
    'recovery_credential_check_failure_cold_replayed',
    'recovery_post_commit_credential_failure_preserves_terminal_observation',
    'recovery_post_commit_credential_failure_preserves_read_budgets',
    'recovery_post_commit_credential_failure_cold_replayed',
    'recovery_post_commit_credential_retry_blocked_before_provider_io',
    'recovery_post_commit_credential_retry_preserved_all_journals',
    'recovery_terminal_result_head_advance_preserves_terminal_observation',
    'recovery_terminal_result_head_advance_preserves_read_budgets',
    'recovery_terminal_result_head_advance_cold_replayed',
    'recovery_terminal_result_head_advance_retry_blocked_before_provider_io',
    'recovery_terminal_result_head_advance_retry_preserved_all_journals',
    'recovery_terminal_result_head_advance_private_safe_and_closed',
    'recovery_terminal_result_forgery_preserves_terminal_observation',
    'recovery_terminal_result_forgery_preserves_read_budgets',
    'recovery_terminal_result_forgery_cold_replayed',
    'recovery_terminal_result_forgery_retry_blocked_before_provider_io',
    'recovery_terminal_result_forgery_retry_preserved_all_journals',
    'recovery_terminal_result_forgery_private_safe_and_closed',
    'recovery_retry_blocked_before_provider_io',
    'recovery_retry_preserved_all_journals',
    'collection_result_suppressed', 'all_responses_closed',
    'account_pacing_pending', 'provider_budget_pending',
    'pending_operations_bound', 'cold_replay_heads_match',
    'cold_replay_tokens_match', 'retry_blocked_before_provider_io',
    'retry_preserved_pending_state',
    'no_private_identifier_or_credential_echo', 'automatic_retry',
    'actual_provider_access', 'actual_vault_access',
    'broker_account_reconciled', 'spendable_funds_verified',
    'ready_for_routing', 'live_orders_enabled', 'money_movement_enabled',
    'release_approved'))
GET_CREDENTIAL_REVOCATION_FALSE = GET_REVOCATION_FALSE

PUBLIC_FIXTURE_KEYS = frozenset((
    'mode', 'source', 'passed', 'surfaces_verified',
    'component_report_sha256', *CHECKS,
    *AUTHORITY_FLAGS, 'limitations'))

COMPONENT_REPORT_NAMES = (
    'get_recovery', 'post_transport', 'post_recovery',
    'post_interruption', 'sse_reconnect', 'get_revocation',
    'get_epoch_revocation')


def _report_sha256(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True,
        separators=(',', ':')).encode()).hexdigest()


def _component(value, *, keys, source, false_fields):
    if (type(value) is not dict or any(type(key) is not str for key in value)
            or frozenset(value) != keys):
        raise ValueError('PAPER_TRANSPORT_UNCERTAINTY_MATRIX_SCHEMA')
    if type(value.get('source')) is not str or value['source'] != source:
        raise ValueError('PAPER_TRANSPORT_UNCERTAINTY_MATRIX_SOURCE')
    for key in keys - {'source'}:
        if type(value[key]) is not bool:
            raise ValueError('PAPER_TRANSPORT_UNCERTAINTY_MATRIX_TYPE')
        expected = key not in false_fields
        if value[key] is not expected:
            raise ValueError('PAPER_TRANSPORT_UNCERTAINTY_MATRIX_COMPONENT')


def review(get_recovery, post_transport, post_recovery, post_interruption,
        sse_reconnect, get_revocation, get_credential_revocation):
    """Validate exact disposable component reports and return no raw evidence."""
    _component(get_recovery, keys=GET_KEYS,
        source='TEMPORARY_PROVIDER_READ_BUDGET_RECOVERY_FIXTURE',
        false_fields=GET_FALSE)
    _component(post_transport, keys=POST_TRANSPORT_KEYS,
        source='INJECTED_SINGLE_ATTEMPT_PAPER_SUBMISSION_FIXTURE',
        false_fields=POST_TRANSPORT_FALSE)
    _component(post_recovery, keys=POST_RECOVERY_KEYS,
        source='TEMPORARY_RESOLVED_UNKNOWN_POST_RECOVERY_FIXTURE',
        false_fields=POST_RECOVERY_FALSE)
    _component(post_interruption, keys=POST_INTERRUPTION_KEYS,
        source='TEMPORARY_REPLACED_OWNER_INTERRUPTION_FIXTURE',
        false_fields=POST_INTERRUPTION_FALSE)
    _component(sse_reconnect, keys=SSE_KEYS,
        source='TEMPORARY_INJECTED_ACTIVITY_SSE_RECONNECT_BUDGET_FIXTURE',
        false_fields=SSE_FALSE)
    _component(get_revocation, keys=GET_REVOCATION_KEYS,
        source=GET_REVOCATION_SOURCE, false_fields=GET_REVOCATION_FALSE)
    _component(get_credential_revocation,
        keys=GET_CREDENTIAL_REVOCATION_KEYS,
        source=GET_CREDENTIAL_REVOCATION_SOURCE,
        false_fields=GET_CREDENTIAL_REVOCATION_FALSE)
    reports=(get_recovery, post_transport, post_recovery, post_interruption,
        sse_reconnect, get_revocation, get_credential_revocation)
    component_report_sha256={name:_report_sha256(report)
        for name,report in zip(COMPONENT_REPORT_NAMES,reports,strict=True)}
    checks = dict(
        get_auth_denial_review_bound=True,
        get_lost_acknowledgement_replayed=True,
        get_commit_durability_uncertainty_not_replayed=True,
        get_cooldown_and_capacity_preserved=True,
        get_permission_revocation_retained_pending_without_retry=True,
        get_permission_check_failure_retained_pending_without_retry=True,
        get_clock_check_failure_retained_pending_without_retry=True,
        get_recovery_permission_check_failure_retained_pending_without_retry=True,
        get_recovery_clock_check_failure_retained_pending_without_retry=True,
        get_recovery_post_commit_permission_loss_retained_without_retry=True,
        get_recovery_post_commit_clock_failure_retained_without_retry=True,
        get_credential_revocation_retained_pending_without_retry=True,
        get_credential_change_blocks_next_request=True,
        get_credential_check_failure_retained_pending_without_retry=True,
        get_recovery_credential_check_failure_retained_pending_without_retry=True,
        get_recovery_post_commit_credential_failure_retained_without_retry=True,
        recovery_terminal_result_head_advance_blocked=True,
        recovery_terminal_result_forgery_blocked=True,
        post_single_attempt_and_safety_windows_bound=True,
        post_response_observation_commit_durability_review_blocked=True,
        post_unknown_outcome_retained_for_original_id=True,
        post_terminal_recovery_lost_acknowledgement_replayed=True,
        post_original_request_never_rearmed=True,
        post_replaced_owner_interruption_review_bound=True,
        post_interrupted_terminal_recovery_bound=True,
        sse_failure_retained_without_automatic_retry=True,
        sse_due_retry_explicit_and_single=True,
        sse_emergency_stop_independent=True,
        sse_lost_acknowledgements_replayed_without_extra_get=True,
        sse_reconciliation_replay_byte_stable=True,
        all_component_schemas_exact=True,
        all_external_authority_denied=True)
    return dict(mode=MODE, source=SOURCE, passed=all(checks.values()),
        surfaces_verified=3,
        component_report_sha256=component_report_sha256, **checks,
        **{flag: False for flag in AUTHORITY_FLAGS},
        limitations=LIMITATIONS)


def _get_revocation_fixture_state(kind):
    """Exercise one revoked injected GET with disposable durable budgets."""
    import io
    import json
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from nexus import alpaca_activity_collection as activity
    from nexus import alpaca_paper_inspection as inspection
    from nexus.paper_provider_read_budget import PaperProviderReadBudget
    from nexus.paper_read_pacing import PaperReadPacing

    if kind not in ('permission', 'permission_failure_runtime',
            'permission_failure_inspection', 'clock_failure_wall_runtime',
            'clock_failure_wall_inspection',
            'clock_failure_elapsed_runtime',
            'clock_failure_elapsed_inspection', 'credential',
            'credential_page', 'credential_failure'):
        raise ValueError('PAPER_TRANSPORT_UNCERTAINTY_FIXTURE_KIND')

    account_id = '01234567-89ab-cdef-0123-456789abcdef'
    api_key = 'fixture_key_only_123'
    api_secret = 'fixture_secret_only_123'
    after = '2026-10-17T00:00:00Z'
    until = '2026-10-18T00:00:00Z'
    now = 1792368000.0
    account = dict(id=account_id, currency='USD', status='ACTIVE',
        crypto_status='ACTIVE', account_blocked=False,
        trading_blocked=False, trade_suspended_by_user=False, cash='1000',
        non_marginable_buying_power='900', pending_transfer_in='0',
        pending_transfer_out='0', accrued_fees='0', buying_power='4000')
    page = [dict(
        id='20261017000000000::11234567-89ab-cdef-0123-'+f'{i:012d}',
        activity_type='FEE', symbol='BTCUSD', net_amount='-0.01',
        status='executed', date='2026-10-16', description='fixture')
        for i in range(1, 101)]
    permission_allowed = [True]
    permission_failure_ready = [False]
    clock_failure_ready = [False]
    credential_allowed = [True]
    credential_order = []

    def fail_permission_after_close():
        permission_failure_ready[0] = True

    def fail_clock_after_close():
        clock_failure_ready[0] = True

    def clock_value(name, value):
        if clock_failure_ready[0] and kind.startswith(
                'clock_failure_' + name):
            if kind.endswith('_inspection'):
                raise inspection.PaperInspectionError(
                    'private clock inspection detail')
            raise RuntimeError('private clock backend detail')
        return value

    def permission_check():
        if permission_failure_ready[0]:
            if kind == 'permission_failure_inspection':
                raise inspection.PaperInspectionError(
                    'private permission inspection detail')
            raise RuntimeError('private permission backend detail')
        return permission_allowed[0]

    def revoke_credential_after_close():
        credential_order.append('final_response_closed' if kind ==
            'credential' else 'page_response_closed')
        credential_allowed[0] = False
        credential_order.append('credential_revoked')

    def credential_check():
        if not credential_allowed[0]:
            credential_order.append('credential_checked')
            if kind == 'credential_failure':
                raise RuntimeError('private credential backend detail')
        return credential_allowed[0]

    class Response:
        def __init__(self, value, on_close=None):
            self.stream = io.BytesIO(json.dumps(value).encode())
            self.url = None
            self.headers = {'Content-Type': 'application/json'}
            self.status = 200
            self.closed = False
            self.reads = 0
            self.on_close = on_close

        def __enter__(self):
            return self

        def __exit__(self, *unused):
            self.closed = True
            if self.on_close is not None:
                self.on_close()

        def geturl(self):
            return self.url

        def read(self, size):
            self.reads += 1
            return self.stream.read(size)

    class Opener:
        def __init__(self, values):
            self.values = values
            self.requests = []
            self.responses = []

        def open(self, request, timeout):
            del timeout
            self.requests.append(request)
            response = Response(self.values[len(self.requests) - 1],
                revoke_credential_after_close
                if (kind == 'credential' and len(self.requests) == 4) or
                (kind in ('credential_page', 'credential_failure') and
                    len(self.requests) == 2)
                else fail_permission_after_close
                if kind.startswith('permission_failure_') and
                    len(self.requests) == 2
                else fail_clock_after_close
                if kind.startswith('clock_failure_') and
                    len(self.requests) == 2
                else None)
            response.url = request.full_url
            self.responses.append(response)
            if kind == 'permission' and len(self.requests) == 2:
                permission_allowed[0] = False
            return response

    with TemporaryDirectory(
            prefix='nexus-get-'+kind+'-revocation-') as temporary:
        root = Path(temporary)
        pacing_path = root / 'account.sqlite3'
        provider_path = root / 'provider.sqlite3'
        pacing = PaperReadPacing(pacing_path, account_id)
        provider = PaperProviderReadBudget(provider_path)
        opener = Opener([account, page] if kind == 'permission' or
            kind.startswith(('permission_failure_', 'clock_failure_')) else
            [account, page, [], account])
        revoked = False
        result = None
        caught_error = None
        try:
            result = activity.collect_activities(api_key, api_secret, [],
                expected_account_id=account_id, after=after, until=until,
                confirm_read_only_paper=True, opener=opener,
                wall_clock=lambda: clock_value('wall', now),
                elapsed_clock=lambda: clock_value('elapsed', 50),
                permission_check=permission_check,
                credential_check=credential_check, pacing=pacing,
                provider_budget=provider)
        except inspection.PaperInspectionError as error:
            expected = ('PAPER_INSPECTION_PERMISSION_REVOKED'
                if kind == 'permission' else
                'PAPER_INSPECTION_PERMISSION_CHECK_FAILED'
                if kind.startswith('permission_failure_') else
                'PAPER_INSPECTION_CLOCK_CHECK_FAILED'
                if kind.startswith('clock_failure_') else
                'PAPER_ACTIVITY_CREDENTIAL_CHECK_FAILED'
                if kind == 'credential_failure' else
                'PAPER_ACTIVITY_CREDENTIALS_CHANGED')
            revoked = str(error) == expected
            caught_error = error

        pacing_state = pacing.inspect()
        provider_state = provider.inspect()
        cold_pacing_state = PaperReadPacing(
            pacing_path, account_id).inspect()
        cold_provider_state = PaperProviderReadBudget(
            provider_path).inspect()

        retry_opener = Opener([account, page])
        retry_blocked = False
        try:
            activity.collect_activities(api_key, api_secret, [],
                expected_account_id=account_id, after=after, until=until,
                confirm_read_only_paper=True, opener=retry_opener,
                wall_clock=lambda: now, elapsed_clock=lambda: 50,
                pacing=PaperReadPacing(pacing_path, account_id),
                provider_budget=PaperProviderReadBudget(provider_path))
        except inspection.PaperInspectionError as error:
            retry_blocked = (
                str(error) == 'PAPER_INSPECTION_PENDING_REVIEW' and
                not retry_opener.requests)

        post_retry_pacing_state = PaperReadPacing(
            pacing_path, account_id).inspect()
        post_retry_provider_state = PaperProviderReadBudget(
            provider_path).inspect()
        retained_fields = (
            'head_sha256', 'pending_token', 'pending_operation',
            'events', 'sessions')

        return dict(
            revoked=revoked, result=result,
            requests=len(opener.requests),
            credential_revocation_ordered=(tuple(credential_order) == (
                ('final_response_closed' if kind == 'credential' else
                    'page_response_closed'), 'credential_revoked',
                'credential_checked')),
            all_responses_closed=(
                len(opener.responses) ==
                    (2 if kind in ('permission', 'credential_page',
                        'credential_failure') or
                        kind.startswith(('permission_failure_',
                            'clock_failure_')) else 4)
                and all(response.closed for response in opener.responses)),
            diagnostic_private_safe=(
                caught_error is not None and
                caught_error.__context__ is None and
                caught_error.__cause__ is None and
                'private permission' not in str(caught_error) and
                'private clock' not in str(caught_error) and
                'private credential' not in str(caught_error)),
            account_pacing_pending=(
                pacing_state['pending_token'] is not None and
                pacing_state['sessions'] == 1 and
                pacing_state['events'] == 1),
            provider_budget_pending=(
                provider_state['pending_token'] is not None and
                provider_state['sessions'] == 1 and
                provider_state['events'] == 1),
            pending_operations_bound=(
                pacing_state['pending_operation'] == 'ACTIVITY_COLLECTION' and
                provider_state['pending_operation'] ==
                    'ACTIVITY_COLLECTION'),
            cold_replay_heads_match=(
                pacing_state['head_sha256'] ==
                    cold_pacing_state['head_sha256'] and
                provider_state['head_sha256'] ==
                    cold_provider_state['head_sha256']),
            cold_replay_tokens_match=(
                pacing_state['pending_token'] ==
                    cold_pacing_state['pending_token'] and
                provider_state['pending_token'] ==
                    cold_provider_state['pending_token']),
            retry_blocked_before_provider_io=retry_blocked,
            retry_preserved_pending_state=(
                all(post_retry_pacing_state[field] ==
                    cold_pacing_state[field] for field in retained_fields) and
                all(post_retry_provider_state[field] ==
                    cold_provider_state[field] for field in retained_fields) and
                post_retry_pacing_state['pending_operation'] ==
                    'ACTIVITY_COLLECTION' and
                post_retry_provider_state['pending_operation'] ==
                    'ACTIVITY_COLLECTION'))


def get_permission_revocation_fixture_report():
    """Prove a revoked permission leaves both GET budgets pending."""
    revoked_state = _get_revocation_fixture_state('permission')
    failure_states = tuple(_get_revocation_fixture_state(kind) for kind in (
        'permission_failure_runtime', 'permission_failure_inspection'))
    clock_states = tuple(_get_revocation_fixture_state(kind) for kind in (
        'clock_failure_wall_runtime', 'clock_failure_wall_inspection',
        'clock_failure_elapsed_runtime',
        'clock_failure_elapsed_inspection'))
    recovery_permission_states = tuple(
        _get_recovery_callback_failure_state('permission', kind)
        for kind in ('runtime', 'inspection'))
    recovery_clock_states = tuple(
        _get_recovery_callback_failure_state(control, kind)
        for control in ('wall_clock', 'elapsed_clock')
        for kind in ('runtime', 'inspection'))
    recovery_post_commit_permission_states = tuple(
        _get_recovery_callback_failure_state('permission', kind,
            post_commit=True)
        for kind in ('revoked', 'runtime', 'inspection'))
    recovery_post_commit_clock_states = tuple(
        _get_recovery_callback_failure_state(control, kind,
            post_commit=True)
        for control in ('wall_clock', 'elapsed_clock')
        for kind in ('runtime', 'inspection'))
    states = (revoked_state, *failure_states, *clock_states)
    checks = dict(
        permission_revoked_after_page_response=revoked_state['revoked'],
        permission_check_failure_blocks_continuation_get=all(
            state['revoked'] and state['requests'] == 2
            for state in failure_states),
        clock_check_failure_blocks_continuation_get=all(
            state['revoked'] and state['requests'] == 2
            for state in clock_states),
        recovery_permission_check_failure_preserves_lookup_pending=all(
            state['lookup_pending'] and state['snapshot_absent'] and
            state['diagnostic_private_safe'] and
            state['all_responses_closed'] and
            state['all_responses_consumed']
            for state in recovery_permission_states),
        recovery_permission_check_failure_preserves_read_budgets=all(
            state['read_budgets_pending_and_bound']
            for state in recovery_permission_states),
        recovery_permission_check_failure_cold_replayed=all(
            state['cold_replay_matches']
            for state in recovery_permission_states),
        recovery_permission_retry_blocked_before_provider_io=all(
            state['retry_blocked_before_provider_io']
            for state in recovery_permission_states),
        recovery_permission_retry_preserved_all_journals=all(
            state['retry_preserved_all_journals']
            for state in recovery_permission_states),
        recovery_clock_check_failure_preserves_lookup_pending=all(
            state['lookup_pending'] and state['snapshot_absent'] and
            state['diagnostic_private_safe'] and
            state['all_responses_closed'] and
            state['all_responses_consumed']
            for state in recovery_clock_states),
        recovery_clock_check_failure_preserves_read_budgets=all(
            state['read_budgets_pending_and_bound']
            for state in recovery_clock_states),
        recovery_clock_check_failure_cold_replayed=all(
            state['cold_replay_matches']
            for state in recovery_clock_states),
        recovery_clock_retry_blocked_before_provider_io=all(
            state['retry_blocked_before_provider_io']
            for state in recovery_clock_states),
        recovery_clock_retry_preserved_all_journals=all(
            state['retry_preserved_all_journals']
            for state in recovery_clock_states),
        recovery_post_commit_permission_loss_preserves_terminal_observation=
            all(state['terminal_observation_committed'] and
                state['diagnostic_private_safe'] and
                state['all_responses_closed'] and
                state['all_responses_consumed']
                for state in recovery_post_commit_permission_states),
        recovery_post_commit_permission_loss_preserves_read_budgets=all(
            state['read_budgets_pending_and_bound']
            for state in recovery_post_commit_permission_states),
        recovery_post_commit_permission_loss_cold_replayed=all(
            state['cold_replay_matches']
            for state in recovery_post_commit_permission_states),
        recovery_post_commit_permission_retry_blocked_before_provider_io=all(
            state['retry_blocked_before_provider_io']
            for state in recovery_post_commit_permission_states),
        recovery_post_commit_permission_retry_preserved_all_journals=all(
            state['retry_preserved_all_journals']
            for state in recovery_post_commit_permission_states),
        recovery_post_commit_clock_failure_preserves_terminal_observation=all(
            state['terminal_observation_committed'] and
            state['diagnostic_private_safe'] and
            state['all_responses_closed'] and
            state['all_responses_consumed']
            for state in recovery_post_commit_clock_states),
        recovery_post_commit_clock_failure_preserves_read_budgets=all(
            state['read_budgets_pending_and_bound']
            for state in recovery_post_commit_clock_states),
        recovery_post_commit_clock_failure_cold_replayed=all(
            state['cold_replay_matches']
            for state in recovery_post_commit_clock_states),
        recovery_post_commit_clock_retry_blocked_before_provider_io=all(
            state['retry_blocked_before_provider_io']
            for state in recovery_post_commit_clock_states),
        recovery_post_commit_clock_retry_preserved_all_journals=all(
            state['retry_preserved_all_journals']
            for state in recovery_post_commit_clock_states),
        collection_result_suppressed=all(
            state['result'] is None for state in states),
        second_activity_page_not_requested=all(
            state['requests'] == 2 for state in states),
        all_responses_closed=all(
            state['all_responses_closed'] for state in states),
        account_pacing_pending=all(
            state['account_pacing_pending'] for state in states),
        provider_budget_pending=all(
            state['provider_budget_pending'] for state in states),
        pending_operations_bound=all(
            state['pending_operations_bound'] for state in states),
        cold_replay_heads_match=all(
            state['cold_replay_heads_match'] for state in states),
        cold_replay_tokens_match=all(
            state['cold_replay_tokens_match'] for state in states),
        retry_blocked_before_provider_io=all(
            state['retry_blocked_before_provider_io'] for state in states),
        retry_preserved_pending_state=all(
            state['retry_preserved_pending_state'] for state in states),
        no_private_identifier_or_credential_echo=all(
            state['diagnostic_private_safe'] for state in states))
    return dict(source=GET_REVOCATION_SOURCE,
        passed=all(checks.values()), **checks,
        **{flag: False for flag in GET_REVOCATION_FALSE})


def _get_recovery_callback_failure_state(control, kind, *, post_commit=False):
    """Exercise a recovery publication failure with three durable journals."""
    import hashlib
    import io
    import json
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from nexus import alpaca_paper_inspection as inspection
    from nexus import broker_paper_recovery as recovery
    from nexus.alpaca_paper_contract import preview
    from nexus.broker_request_journal import BrokerRequestJournal
    from nexus.paper_provider_read_budget import PaperProviderReadBudget
    from nexus.paper_read_pacing import PaperReadPacing

    result_binding = control == 'result_binding'
    callback_controls = ('credential', 'permission', 'wall_clock',
        'elapsed_clock')
    if ((result_binding and (kind not in ('head_advance', 'forgery') or
            post_commit)) or (not result_binding and
            (control not in callback_controls or
            kind not in ('runtime', 'inspection', 'revoked') or
            (kind == 'revoked' and
            (control != 'permission' or not post_commit))))):
        raise ValueError('PAPER_TRANSPORT_UNCERTAINTY_RECOVERY_KIND')

    account_id = '01234567-89ab-cdef-0123-456789abcdef'
    api_key = 'fixture_key_only_123'
    api_secret = 'fixture_secret_only_123'
    identity = 'nx_recovery_fixture'
    now = 1792368000.0
    account = dict(id=account_id, currency='USD', status='ACTIVE',
        crypto_status='ACTIVE', account_blocked=False,
        trading_blocked=False, trade_suspended_by_user=False, cash='1000',
        non_marginable_buying_power='900', pending_transfer_in='0',
        pending_transfer_out='0', accrued_fees='0')
    asset = dict(id='11234567-89ab-cdef-0123-456789abcdef',
        symbol='BTC/USD', **{'class': 'crypto'}, status='active',
        tradable=True, fractionable=True, min_order_size='.5',
        min_trade_increment='.5', price_increment='.5')
    plan = preview(identity, 'BTC-USD', 'BUY', '2', '100', asset,
        metadata_at=1000, evaluated_at=1001)
    order = dict(plan['payload'], id=asset['id'], asset_class='crypto',
        status='partially_filled', filled_qty='1', filled_avg_price='99',
        updated_at='2026-10-18T00:00:00Z')

    class Response:
        def __init__(self, value):
            self.stream = io.BytesIO(json.dumps(value).encode())
            self.url = None
            self.headers = {'Content-Type': 'application/json'}
            self.status = 200
            self.closed = False
            self.reads = 0

        def __enter__(self):
            return self

        def __exit__(self, *unused):
            self.closed = True
            self.stream.close()

        def geturl(self):
            return self.url

        def read(self, size):
            self.reads += 1
            return self.stream.read(size)

    armed = [False]

    class ArmAfterClose:
        def __init__(self, value):
            self.value = value

        def __enter__(self):
            return self.value.__enter__()

        def __exit__(self, *args):
            try:
                return self.value.__exit__(*args)
            finally:
                armed[0] = True

    class Opener:
        def __init__(self, values, *, arm_after_final=False):
            self.values = values
            self.requests = []
            self.responses = []
            self.arm_after_final = arm_after_final

        def open(self, request, timeout):
            del timeout
            self.requests.append(request)
            response = Response(self.values[len(self.requests) - 1])
            response.url = request.full_url
            self.responses.append(response)
            if self.arm_after_final and len(self.requests) == 3:
                return ArmAfterClose(response)
            return response

    def failed_callback(value):
        if not armed[0] and (control != 'credential' or post_commit):
            return value
        if kind == 'revoked':
            return False
        if kind == 'inspection':
            raise inspection.PaperInspectionError(
                'private recovery read-control inspection detail')
        raise RuntimeError('private recovery read-control backend detail')

    permission_check = (lambda: failed_callback(True)) \
        if control == 'permission' else (lambda: True)
    wall_clock = (lambda: failed_callback(now)) \
        if control == 'wall_clock' else (lambda: now)
    elapsed_clock = (lambda: failed_callback(50)) \
        if control == 'elapsed_clock' else (lambda: 50)
    credential_check = (lambda: failed_callback(True)) \
        if control == 'credential' else (lambda: True)

    def file_snapshot(paths):
        rows = []
        for path in paths:
            for candidate in (path, Path(str(path) + '-journal'),
                    Path(str(path) + '-wal'), Path(str(path) + '-shm')):
                if candidate.exists():
                    content = candidate.read_bytes()
                    rows.append((candidate.name, len(content),
                        hashlib.sha256(content).hexdigest()))
        return tuple(rows)

    with TemporaryDirectory(prefix='nexus-recovery-credential-failure-') \
            as temporary:
        root = Path(temporary)
        request_path = root / 'requests.sqlite3'
        pacing_path = root / 'account.sqlite3'
        provider_path = root / 'provider.sqlite3'
        journal = BrokerRequestJournal(request_path, account_id)
        journal.prepare(plan)
        journal.mark_submission_uncertain(identity)
        if result_binding:
            original_finish = journal.finish_lookup_checked

            class ForgedText(str):
                def __eq__(self, other):
                    return True

            def altered_finish(*args, **kwargs):
                value = original_finish(*args, **kwargs)
                if kind == 'head_advance':
                    concurrent = preview('nx_concurrent_recovery_fixture',
                        'BTC-USD', 'BUY', '2', '100', asset,
                        metadata_at=1000, evaluated_at=1001)
                    journal.prepare(concurrent)
                else:
                    value['snapshot'] = dict(value['snapshot'],
                        filled_quantity=ForgedText('2'))
                return value

            journal.finish_lookup_checked = altered_finish
        elif post_commit:
            original_lookup_write = journal._lookup_write

            def arm_after_result_commit(identity_value, evaluated_at,
                    result=None, admission=None):
                value = original_lookup_write(identity_value, evaluated_at,
                    result, admission=admission)
                if result is not None:
                    armed[0] = True
                return value

            journal._lookup_write = arm_after_result_commit
        pacing = PaperReadPacing(pacing_path, account_id)
        provider = PaperProviderReadBudget(provider_path)
        opener = Opener([account, order, account],
            arm_after_final=(not result_binding and not post_commit and
                control != 'credential'))
        caught_error = None
        try:
            recovery.recover_original(journal, identity, api_key, api_secret,
                expected_account_id=account_id,
                confirm_read_only_paper=True, opener=opener,
                wall_clock=wall_clock, elapsed_clock=elapsed_clock,
                permission_check=permission_check,
                credential_check=credential_check, pacing=pacing,
                provider_budget=provider)
        except inspection.PaperInspectionError as error:
            caught_error = error

        request_state = journal.recovery()
        request = next(row for row in request_state['requests']
            if row['client_order_id'] == identity)
        pacing_state = pacing.inspect()
        provider_state = provider.inspect()
        cold_journal = BrokerRequestJournal(request_path, account_id)
        cold_pacing = PaperReadPacing(pacing_path, account_id)
        cold_provider = PaperProviderReadBudget(provider_path)
        cold_request_state = cold_journal.recovery()
        cold_pacing_state = cold_pacing.inspect()
        cold_provider_state = cold_provider.inspect()
        paths = (request_path, pacing_path, provider_path)
        before_retry_files = file_snapshot(paths)

        retry_opener = Opener([])
        retry_blocked = False
        try:
            recovery.recover_original(cold_journal, identity, api_key,
                api_secret, expected_account_id=account_id,
                confirm_read_only_paper=True, opener=retry_opener,
                wall_clock=lambda: now, elapsed_clock=lambda: 50,
                pacing=cold_pacing, provider_budget=cold_provider)
        except inspection.PaperInspectionError as error:
            retry_blocked = (
                str(error) == 'PAPER_INSPECTION_PENDING_REVIEW' and
                not retry_opener.requests)

        post_request_state = BrokerRequestJournal(
            request_path, account_id).recovery()
        post_pacing_state = PaperReadPacing(
            pacing_path, account_id).inspect()
        post_provider_state = PaperProviderReadBudget(
            provider_path).inspect()
        after_retry_files = file_snapshot(paths)
        pacing_fields = ('head_sha256', 'pending_token',
            'pending_operation', 'events', 'sessions')

        return dict(
            lookup_pending=(request['lookup']['pending'] is True),
            snapshot_absent=(request['snapshot'] is None),
            terminal_observation_committed=(
                request['lookup']['pending'] is False and
                request['lookup']['attempts'] == 1 and
                request['lookup']['last_outcome'] == 'FOUND' and
                request['snapshot'] is not None and
                request['snapshot']['filled_quantity'] == '1' and
                request['automatic_retry'] is False),
            diagnostic_private_safe=(
                caught_error is not None and
                str(caught_error) == (
                    'PAPER_RECOVERY_RESULT_REPLAY_DISAGREEMENT'
                    if result_binding else
                    ('PAPER_INSPECTION_PERMISSION_REVOKED'
                    if kind == 'revoked' else {
                    'credential': 'PAPER_RECOVERY_CREDENTIAL_CHECK_FAILED',
                    'permission':
                        'PAPER_INSPECTION_PERMISSION_CHECK_FAILED',
                    'wall_clock': 'PAPER_INSPECTION_CLOCK_CHECK_FAILED',
                    'elapsed_clock': 'PAPER_INSPECTION_CLOCK_CHECK_FAILED',
                }[control])) and
                caught_error.__context__ is None and
                caught_error.__cause__ is None and
                'private recovery' not in str(caught_error)),
            all_responses_closed=(len(opener.responses) == 3 and
                all(response.closed for response in opener.responses)),
            all_responses_consumed=(len(opener.responses) == 3 and
                all(response.reads > 0 for response in opener.responses)),
            read_budgets_pending_and_bound=(
                pacing_state['pending_token'] is not None and
                provider_state['pending_token'] is not None and
                pacing_state['pending_operation'] ==
                    'ORIGINAL_ID_RECOVERY' and
                provider_state['pending_operation'] ==
                    'ORIGINAL_ID_RECOVERY' and
                pacing_state['sessions'] == provider_state['sessions'] == 1),
            cold_replay_matches=(
                request_state == cold_request_state and
                all(pacing_state[field] == cold_pacing_state[field]
                    for field in pacing_fields) and
                all(provider_state[field] == cold_provider_state[field]
                    for field in pacing_fields)),
            retry_blocked_before_provider_io=retry_blocked,
            retry_preserved_all_journals=(
                before_retry_files == after_retry_files and
                cold_request_state == post_request_state and
                all(cold_pacing_state[field] == post_pacing_state[field]
                    for field in pacing_fields) and
                all(cold_provider_state[field] == post_provider_state[field]
                    for field in pacing_fields)))


def get_credential_revocation_fixture_report():
    """Prove credential changes block later GETs and leave budgets pending."""
    final_state = _get_revocation_fixture_state('credential')
    page_state = _get_revocation_fixture_state('credential_page')
    failure_state = _get_revocation_fixture_state('credential_failure')
    states = (final_state, page_state, failure_state)
    recovery_states = tuple(_get_recovery_callback_failure_state(
        'credential', kind)
        for kind in ('runtime', 'inspection'))
    recovery_post_commit_states = tuple(_get_recovery_callback_failure_state(
        'credential', kind, post_commit=True)
        for kind in ('runtime', 'inspection'))
    result_binding_states = {
        kind: _get_recovery_callback_failure_state('result_binding', kind)
        for kind in ('head_advance', 'forgery')}
    head_advance = result_binding_states['head_advance']
    forgery = result_binding_states['forgery']
    checks = dict(
        credential_revoked_after_final_response=(final_state['revoked'] and
            final_state['credential_revocation_ordered']),
        credential_change_blocks_continuation_get=(
            page_state['revoked'] and
            page_state['credential_revocation_ordered'] and
            page_state['requests'] == 2),
        credential_check_failure_blocks_continuation_get=(
            failure_state['revoked'] and
            failure_state['credential_revocation_ordered'] and
            failure_state['requests'] == 2),
        recovery_credential_check_failure_preserves_lookup_pending=all(
            state['lookup_pending'] and state['snapshot_absent'] and
            state['diagnostic_private_safe'] and
            state['all_responses_closed'] and
            state['all_responses_consumed'] for state in recovery_states),
        recovery_credential_check_failure_preserves_read_budgets=all(
            state['read_budgets_pending_and_bound']
            for state in recovery_states),
        recovery_credential_check_failure_cold_replayed=all(
            state['cold_replay_matches'] for state in recovery_states),
        recovery_post_commit_credential_failure_preserves_terminal_observation=
            all(state['terminal_observation_committed'] and
                state['diagnostic_private_safe'] and
                state['all_responses_closed'] and
                state['all_responses_consumed']
                for state in recovery_post_commit_states),
        recovery_post_commit_credential_failure_preserves_read_budgets=all(
            state['read_budgets_pending_and_bound']
            for state in recovery_post_commit_states),
        recovery_post_commit_credential_failure_cold_replayed=all(
            state['cold_replay_matches']
            for state in recovery_post_commit_states),
        recovery_post_commit_credential_retry_blocked_before_provider_io=all(
            state['retry_blocked_before_provider_io']
            for state in recovery_post_commit_states),
        recovery_post_commit_credential_retry_preserved_all_journals=all(
            state['retry_preserved_all_journals']
            for state in recovery_post_commit_states),
        recovery_terminal_result_head_advance_preserves_terminal_observation=(
            head_advance['terminal_observation_committed']),
        recovery_terminal_result_head_advance_preserves_read_budgets=(
            head_advance['read_budgets_pending_and_bound']),
        recovery_terminal_result_head_advance_cold_replayed=(
            head_advance['cold_replay_matches']),
        recovery_terminal_result_head_advance_retry_blocked_before_provider_io=(
            head_advance['retry_blocked_before_provider_io']),
        recovery_terminal_result_head_advance_retry_preserved_all_journals=(
            head_advance['retry_preserved_all_journals']),
        recovery_terminal_result_head_advance_private_safe_and_closed=(
            head_advance['diagnostic_private_safe'] and
            head_advance['all_responses_closed'] and
            head_advance['all_responses_consumed']),
        recovery_terminal_result_forgery_preserves_terminal_observation=(
            forgery['terminal_observation_committed']),
        recovery_terminal_result_forgery_preserves_read_budgets=(
            forgery['read_budgets_pending_and_bound']),
        recovery_terminal_result_forgery_cold_replayed=(
            forgery['cold_replay_matches']),
        recovery_terminal_result_forgery_retry_blocked_before_provider_io=(
            forgery['retry_blocked_before_provider_io']),
        recovery_terminal_result_forgery_retry_preserved_all_journals=(
            forgery['retry_preserved_all_journals']),
        recovery_terminal_result_forgery_private_safe_and_closed=(
            forgery['diagnostic_private_safe'] and
            forgery['all_responses_closed'] and
            forgery['all_responses_consumed']),
        recovery_retry_blocked_before_provider_io=all(
            state['retry_blocked_before_provider_io']
            for state in recovery_states),
        recovery_retry_preserved_all_journals=all(
            state['retry_preserved_all_journals']
            for state in recovery_states),
        collection_result_suppressed=all(
            state['result'] is None for state in states),
        all_responses_closed=all(
            state['all_responses_closed'] for state in states),
        account_pacing_pending=all(
            state['account_pacing_pending'] for state in states),
        provider_budget_pending=all(
            state['provider_budget_pending'] for state in states),
        pending_operations_bound=all(
            state['pending_operations_bound'] for state in states),
        cold_replay_heads_match=all(
            state['cold_replay_heads_match'] for state in states),
        cold_replay_tokens_match=all(
            state['cold_replay_tokens_match'] for state in states),
        retry_blocked_before_provider_io=all(
            state['retry_blocked_before_provider_io'] for state in states),
        retry_preserved_pending_state=all(
            state['retry_preserved_pending_state'] for state in states),
        no_private_identifier_or_credential_echo=all(
            state['diagnostic_private_safe'] for state in states))
    return dict(source=GET_CREDENTIAL_REVOCATION_SOURCE,
        passed=all(checks.values()), **checks,
        **{flag: False for flag in GET_CREDENTIAL_REVOCATION_FALSE})


def fixture_report():
    """Run disposable local fixtures; never use real credentials."""
    from nexus.alpaca_activity_sse_reconnect_budget import (
        fixture_report as sse_fixture)
    from nexus.alpaca_paper_submission import fixture_report as post_fixture
    from nexus.paper_provider_budget_recovery import (
        fixture_report as get_fixture)
    from nexus.paper_provider_post_recovery import (
        fixture_report as post_recovery_fixture)
    from nexus.paper_provider_post_interruption import (
        fixture_report as post_interruption_fixture)
    return review(get_fixture(), post_fixture(), post_recovery_fixture(),
        post_interruption_fixture(), sse_fixture(),
        get_permission_revocation_fixture_report(),
        get_credential_revocation_fixture_report())
