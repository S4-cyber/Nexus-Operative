"""Placement hints only. Nothing in this table selects or excludes a test."""

# Use exact function names for the existing reconciliation fixture, including
# its parameterized variants. All consumers share a single in-process sample.
SSE_CONSUMERS = frozenset({
    "test_explicit_activity_sse_transport_requires_no_actual_stream_connection",
    "test_installed_activity_sse_release_authority_does_not_trust_producer_flags",
    "test_installed_activity_sse_release_reports_require_exact_builtin_schema",
    "test_provider_post_release_authority_does_not_trust_producer_flags",
    "test_provider_post_release_schemas_do_not_trust_producer_keys",
    "test_reconciliation_release_authority_does_not_trust_producer_flags",
    "test_reconciliation_release_checks_do_not_trust_producer_lists",
    "test_reconciliation_release_schemas_do_not_trust_producer_keys",
    "test_reconciliation_top_level_schema_does_not_trust_producer_authorities",
    "test_reconciliation_top_level_schema_does_not_trust_producer_keys",
    "test_transport_release_accepts_exact_component_digest_references",
    "test_transport_release_rejects_invalid_component_digest_references",
    "test_transport_release_scope_does_not_trust_producer_constants",
    "test_upstream_activity_sse_release_authority_does_not_trust_producer_flags",
    "test_upstream_activity_sse_release_reports_require_exact_builtin_schema",
})

TRIALS = "tests/test_release_trials.py::"


def schedule_key(nodeid):
    if nodeid.startswith("tests/test_paper_transport_uncertainty_matrix.py::"):
        return "fixture/transport_matrix"
    if nodeid.startswith(TRIALS):
        function = nodeid[len(TRIALS):].partition("[")[0]
        if function in SSE_CONSUMERS:
            return "fixture/activity_sse_release_result"
        if function.startswith("test_pacing_profile_") or function == "test_pacing_samples_isolate_nested_mutations":
            return "fixture/pacing_sample"
        if function.startswith("test_operations_profile_") or function == "test_schema_samples_isolate_nested_mutations":
            return "fixture/operations_sample"
    return nodeid


# Estimated seconds, rounded from the offline Python 3.12 release trial
# profiles at a44c216. These are scheduling hints, never acceptance evidence.
SLOW_CASES = {
    # The additional fixture and four cases below were timed locally on
    # Python 3.12 with the four-worker baseline.
    "fixture/transport_matrix": 9,
    "tests/test_typed_paper_read_pacing.py::test_release_evidence_validates_derived_typed_summary_after_individual_checks": 17,
    "tests/test_owner_acquisition_evidence.py::test_pacing_profile_requires_owner_acquisition_cleanup_fences": 17,
    "tests/test_paper_provider_post_known_fee_reserve_review.py::test_independently_named_replay_matches_complete_primary_report": 13,
    "tests/test_paper_provider_post_known_fee_reserve_review.py::test_caller_observations_are_detached_before_composed_review": 7,
    "fixture/activity_sse_release_result": 49,
    "fixture/operations_sample": 18,
    "fixture/pacing_sample": 13,
    TRIALS + "test_reconciliation_acceptance_profile_requires_exact_binding_and_no_authority": 49,
    TRIALS + "test_reconciliation_trial_requires_partial_fill_fee_history_rejection": 49,
    TRIALS + "test_multi_epoch_order_offload_metrics_are_mandatory": 18,
    TRIALS + "test_operations_trial_consumes_exact_durable_scope": 18,
    TRIALS + "test_pacing_fixture_reports_actual_retained_fences_without_provider_authority": 13,
    TRIALS + "test_pacing_trial_requires_exact_root_and_typed_operation_schemas": 13,
    TRIALS + "test_real_http_process_starts_stopped_without_data_credentials_or_external_io": 12,
}
