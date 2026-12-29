"""Cross-surface POST/GET/SSE uncertainty coverage remains fail closed."""
import copy
import hashlib
import json

import pytest

from nexus import paper_transport_uncertainty_matrix as matrix


@pytest.fixture(scope='module')
def components():
    from nexus.alpaca_activity_sse_reconnect_budget import (
        fixture_report as sse_fixture)
    from nexus.alpaca_paper_submission import fixture_report as post_fixture
    from nexus.paper_provider_budget_recovery import (
        fixture_report as get_fixture)
    from nexus.paper_provider_post_recovery import (
        fixture_report as post_recovery_fixture)
    from nexus.paper_provider_post_interruption import (
        fixture_report as post_interruption_fixture)
    return (get_fixture(), post_fixture(), post_recovery_fixture(),
        post_interruption_fixture(), sse_fixture(),
        matrix.get_permission_revocation_fixture_report(),
        matrix.get_credential_revocation_fixture_report())


def test_complete_matrix_is_compact_exact_and_non_authoritative(components):
    assert 'cursor_commit_durability_diagnostic_preserved' in matrix.SSE_KEYS
    assert components[4][
        'cursor_commit_durability_diagnostic_preserved'] is True
    assert {
        'process_control_groups_supported',
        'write_process_control_group_preserved',
        'receipt_process_control_group_preserved',
        'owner_finalization_process_control_preserved',
        'owner_finalization_process_control_group_preserved',
        'process_control_group_boundary_safe',
        'pre_submission_terminal_rejected',
        'pre_submission_observation_rejected',
    } <= matrix.POST_RECOVERY_KEYS
    assert {
        'safety_closure_completion_process_control_preserved',
        'safety_closure_commit_durability_stops_before_replay',
        'active_process_control_survives_safety_closure_failure',
    } <= matrix.POST_TRANSPORT_KEYS
    assert {
        'write_process_control_preserved',
        'receipt_process_control_preserved',
        'process_control_groups_supported',
        'write_process_control_group_preserved',
        'receipt_process_control_group_preserved',
        'owner_finalization_process_control_preserved',
        'owner_finalization_process_control_group_preserved',
        'process_control_group_boundary_safe',
        'commit_durability_denial_preserved',
    } <= matrix.POST_INTERRUPTION_KEYS
    assert frozenset(components[5]) == matrix.GET_REVOCATION_KEYS
    assert components[5]['source'] == matrix.GET_REVOCATION_SOURCE
    assert all(components[5][key] is True for key in (
        'passed', 'permission_revoked_after_page_response',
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
        'no_private_identifier_or_credential_echo'))
    assert all(components[5][key] is False
        for key in matrix.GET_REVOCATION_FALSE)
    assert frozenset(components[6]) == matrix.GET_CREDENTIAL_REVOCATION_KEYS
    assert components[6]['source'] == matrix.GET_CREDENTIAL_REVOCATION_SOURCE
    assert all(components[6][key] is True for key in (
        'passed', 'credential_revoked_after_final_response',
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
        'no_private_identifier_or_credential_echo'))
    assert all(components[6][key] is False
        for key in matrix.GET_CREDENTIAL_REVOCATION_FALSE)
    encoded=json.dumps(components[5],sort_keys=True)
    assert '01234567-89ab-cdef-0123-456789abcdef' not in encoded
    assert 'fixture_key_only_123' not in encoded
    assert 'fixture_secret_only_123' not in encoded
    encoded=json.dumps(components[6],sort_keys=True)
    assert '01234567-89ab-cdef-0123-456789abcdef' not in encoded
    assert 'fixture_key_only_123' not in encoded
    assert 'fixture_secret_only_123' not in encoded
    before=copy.deepcopy(components)
    result=matrix.review(*components)
    assert frozenset(result)==matrix.PUBLIC_FIXTURE_KEYS
    assert result['mode']==matrix.MODE and result['source']==matrix.SOURCE
    assert result['passed'] is True and result['surfaces_verified']==3
    names=(
        'get_recovery', 'post_transport', 'post_recovery',
        'post_interruption', 'sse_reconnect', 'get_revocation',
        'get_epoch_revocation')
    expected_digests={name:hashlib.sha256(json.dumps(component,
        sort_keys=True,separators=(',',':')).encode()).hexdigest()
        for name,component in zip(names,components,strict=True)}
    assert result['component_report_sha256']==expected_digests
    assert all(result[key] is True for key in matrix.CHECKS)
    assert result['recovery_terminal_result_head_advance_blocked'] is True
    assert result['recovery_terminal_result_forgery_blocked'] is True
    assert all(result[key] is False for key in matrix.AUTHORITY_FLAGS)
    assert components==before
    assert matrix.review(*components)==result
    assert all(source not in result.values() for source in (
        components[0]['source'],components[1]['source'],components[2]['source'],
        components[3]['source'],components[4]['source'],
        components[5]['source'],components[6]['source']))


@pytest.mark.parametrize(('component','key'),(
    (0,'exact_review_block_bound'),
    (0,'commit_durability_uncertainty_not_cold_replayed'),
    (1,'exactly_one_post'),
    (1,'post_transport_controls_rechecked'),
    (1,'open_order_reservations_absent_at_three_samples'),
    (1,'late_open_order_blocked_before_reservation'),
    (1,'foreign_position_blocked_before_reservation'),
    (1,'post_reservation_open_order_blocked_before_post'),
    (1,'exact_asset_flag_types_required'),
    (1,'final_provider_owner_reproved_before_post'),
    (1,'provider_budget_commit_durability_stops_before_post'),
    (1,'request_marker_commit_durability_stops_before_post'),
    (1,'response_budget_completion_commit_durability_stops_before_replay'),
    (1,'safety_closure_completion_process_control_preserved'),
    (1,'safety_closure_commit_durability_stops_before_replay'),
    (1,'active_process_control_survives_safety_closure_failure'),
    (1,'typed_local_transport_authorization_consumed'),
    (1,'pre_post_journal_writer_exclusion'),
    (1,'explicit_emergency_stop_binding'),
    (1,'trusted_transport_deadline_enforced'),
    (1,'terminal_store_bindings_rechecked'),
    (1,'safety_closure_cold_replayed'),
    (1,'transport_loss_preserved_for_original_id_lookup'),
    (2,'recovery_acknowledgement_cold_replayed'),
    (2,'write_process_control_preserved'),
    (2,'receipt_process_control_preserved'),
    (2,'owner_finalization_process_control_preserved'),
    (2,'process_control_group_boundary_safe'),
    (2,'original_request_not_rearmed'),
    (3,'replaced_owner_interrupted_exactly_once'),
    (3,'lost_acknowledgement_cold_replayed'),
    (3,'write_process_control_preserved'),
    (3,'receipt_process_control_preserved'),
    (3,'owner_finalization_process_control_preserved'),
    (3,'process_control_group_boundary_safe'),
    (3,'commit_durability_denial_preserved'),
    (3,'terminal_original_id_recovery_bound'),
    (4,'first_failure_retained_without_retry'),
    (4,'cursor_commit_durability_diagnostic_preserved'),
    (4,'emergency_stop_retires_pending_without_external_access'),
    (4,'checkpoint_reconciliation_replay_is_byte_stable'),
    (5,'permission_revoked_after_page_response'),
    (5,'permission_check_failure_blocks_continuation_get'),
    (5,'clock_check_failure_blocks_continuation_get'),
    (5,'recovery_permission_check_failure_preserves_lookup_pending'),
    (5,'recovery_permission_check_failure_preserves_read_budgets'),
    (5,'recovery_permission_check_failure_cold_replayed'),
    (5,'recovery_permission_retry_blocked_before_provider_io'),
    (5,'recovery_permission_retry_preserved_all_journals'),
    (5,'recovery_clock_check_failure_preserves_lookup_pending'),
    (5,'recovery_clock_check_failure_preserves_read_budgets'),
    (5,'recovery_clock_check_failure_cold_replayed'),
    (5,'recovery_clock_retry_blocked_before_provider_io'),
    (5,'recovery_clock_retry_preserved_all_journals'),
    (5,'recovery_post_commit_permission_loss_preserves_terminal_observation'),
    (5,'recovery_post_commit_permission_loss_preserves_read_budgets'),
    (5,'recovery_post_commit_permission_loss_cold_replayed'),
    (5,'recovery_post_commit_permission_retry_blocked_before_provider_io'),
    (5,'recovery_post_commit_permission_retry_preserved_all_journals'),
    (5,'recovery_post_commit_clock_failure_preserves_terminal_observation'),
    (5,'recovery_post_commit_clock_failure_preserves_read_budgets'),
    (5,'recovery_post_commit_clock_failure_cold_replayed'),
    (5,'recovery_post_commit_clock_retry_blocked_before_provider_io'),
    (5,'recovery_post_commit_clock_retry_preserved_all_journals'),
    (5,'collection_result_suppressed'),
    (5,'account_pacing_pending'),
    (5,'provider_budget_pending'),
    (5,'cold_replay_tokens_match'),
    (5,'retry_blocked_before_provider_io'),
    (5,'retry_preserved_pending_state'),
    (6,'credential_revoked_after_final_response'),
    (6,'credential_change_blocks_continuation_get'),
    (6,'credential_check_failure_blocks_continuation_get'),
    (6,'recovery_credential_check_failure_preserves_lookup_pending'),
    (6,'recovery_credential_check_failure_preserves_read_budgets'),
    (6,'recovery_credential_check_failure_cold_replayed'),
    (6,'recovery_post_commit_credential_failure_preserves_terminal_observation'),
    (6,'recovery_post_commit_credential_failure_preserves_read_budgets'),
    (6,'recovery_post_commit_credential_failure_cold_replayed'),
    (6,'recovery_post_commit_credential_retry_blocked_before_provider_io'),
    (6,'recovery_post_commit_credential_retry_preserved_all_journals'),
    (6,'recovery_retry_blocked_before_provider_io'),
    (6,'recovery_retry_preserved_all_journals'),
    (6,'collection_result_suppressed'),
    (6,'account_pacing_pending'),
    (6,'provider_budget_pending'),
    (6,'cold_replay_tokens_match'),
    (6,'retry_blocked_before_provider_io'),
    (6,'retry_preserved_pending_state')))
def test_matrix_rejects_missing_required_treatment(components,component,key):
    changed=copy.deepcopy(components);changed[component][key]=False
    with pytest.raises(ValueError,match='MATRIX_COMPONENT'):
        matrix.review(*changed)


@pytest.mark.parametrize(('component','key'),(
    (0,'actual_provider_access'),
    (1,'ready_for_routing'),
    (2,'broker_account_reconciled'),
    (3,'ready_for_routing'),
    (4,'stream_delivery_verified'),
    (4,'release_approved'),
    (5,'actual_provider_access'),
    (5,'automatic_retry'),
    (6,'actual_vault_access'),
    (6,'automatic_retry')))
def test_matrix_rejects_promoted_authority(components,component,key):
    changed=copy.deepcopy(components);changed[component][key]=True
    with pytest.raises(ValueError,match='MATRIX_COMPONENT'):
        matrix.review(*changed)


@pytest.mark.parametrize('component',(0,1,2,3,4,5,6))
def test_matrix_rejects_schema_extensions(components,component):
    changed=copy.deepcopy(components);changed[component]['private_extension']=True
    with pytest.raises(ValueError,match='MATRIX_SCHEMA'):
        matrix.review(*changed)


@pytest.mark.parametrize('component',(0,1,2,3,4,5,6))
def test_matrix_rejects_non_builtin_component_keys(components,component):
    class EqualKey(str):
        pass
    changed=copy.deepcopy(components)
    report=changed[component]
    report[EqualKey('source')]=report.pop('source')
    with pytest.raises(ValueError,match='MATRIX_SCHEMA'):
        matrix.review(*changed)


def test_matrix_rejects_type_confusion_and_forged_source(components):
    changed=copy.deepcopy(components);changed[0]['passed']=1
    with pytest.raises(ValueError,match='MATRIX_TYPE'):
        matrix.review(*changed)
    class EqualSource(str):
        pass
    changed=copy.deepcopy(components)
    changed[1]['source']=EqualSource(changed[1]['source'])
    with pytest.raises(ValueError,match='MATRIX_SOURCE'):
        matrix.review(*changed)
    changed=copy.deepcopy(components);changed[5]['passed']=1
    with pytest.raises(ValueError,match='MATRIX_TYPE'):
        matrix.review(*changed)
    changed=copy.deepcopy(components)
    changed[5]['source']=EqualSource(changed[5]['source'])
    with pytest.raises(ValueError,match='MATRIX_SOURCE'):
        matrix.review(*changed)
    changed=copy.deepcopy(components);changed[6]['passed']=1
    with pytest.raises(ValueError,match='MATRIX_TYPE'):
        matrix.review(*changed)
    changed=copy.deepcopy(components)
    changed[6]['source']=EqualSource(changed[6]['source'])
    with pytest.raises(ValueError,match='MATRIX_SOURCE'):
        matrix.review(*changed)


def test_disposable_fixture_report_matches_pure_review(components):
    result=matrix.fixture_report()
    assert result==matrix.review(*components)


def test_component_report_digests_are_canonical(components):
    reordered=tuple(dict(reversed(tuple(component.items())))
        for component in components)

    assert matrix.review(*reordered)['component_report_sha256']==(
        matrix.review(*components)['component_report_sha256'])


def test_component_report_digest_labels_are_secret_scanner_neutral(components):
    labels=set(matrix.review(*components)['component_report_sha256'])

    assert 'get_epoch_revocation' in labels
    assert 'get_credential_revocation' not in labels


def test_credential_treatment_rejects_revocation_before_final_close(monkeypatch):
    state=matrix._get_revocation_fixture_state('credential')
    assert state['credential_revocation_ordered'] is True
    state['credential_revocation_ordered']=False
    monkeypatch.setattr(matrix,'_get_revocation_fixture_state',
        lambda kind: state)
    report=matrix.get_credential_revocation_fixture_report()
    assert report['credential_revoked_after_final_response'] is False
    assert report['passed'] is False
