"""Placement hints only. Nothing in this table selects or excludes a test."""

from hashlib import sha256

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
    if "[" in nodeid:
        # Retain per-case costs without copying parameter values into source.
        return "param/" + sha256(nodeid.encode()).hexdigest()[:24]
    return nodeid


# Approximate seconds. Windows run 50733779151, 25 slowest phases per
# worker, summed by scheduling key. Refresh existing hints and add groups
# at or above 14 seconds. Keep prior estimates when a group was unreported.
SLOW_CASES = {
    "fixture/activity_sse_release_result": 260,
    "fixture/operations_sample": 43,
    "fixture/pacing_sample": 135,
    "fixture/transport_matrix": 112,
    "param/0aae7a2a361e9b344f6f51de": 23,
    "param/2b811d06148a83cb2da615aa": 91,
    "param/2ba6f33f498f92a5bcd0638d": 117,
    "param/2cecd0c681a936c876933313": 16,
    "param/2cf71fe2787372a44143c2ef": 22,
    "param/2f4e6cacdf5de7540ae75f45": 22,
    "param/3b99e115595b575b247f31d7": 24,
    "param/3f7018e429a3d865f84e3082": 23,
    "param/4112ff2293ae0d5e346d711f": 125,
    "param/5b404cc3326206065fdf9723": 112,
    "param/5e5af7b4d71333bb154a4a94": 22,
    "param/6c5d97a49313d2f6d86700c2": 169,
    "param/6f4cf762725c727e5bdb65d3": 15,
    "param/74f3d899817474c914d0842f": 16,
    "param/81c7c14586d4dc53cff41bda": 22,
    "param/85a2a70ed4c2ddaa76b73e8e": 66,
    "param/883fd15d679685663184e36b": 15,
    "param/88a890fe771bf32ba9cfe329": 93,
    "param/90ede08b86bf83ac3009389a": 23,
    "param/9de624b3ad26468a471b00fc": 16,
    "param/9e53581d37629dcabbe479fb": 17,
    "param/ae568a0b2500738223a424f8": 67,
    "param/b183d7fe19bd905854096d92": 24,
    "param/c40ae57a6ff971cd65105958": 117,
    "param/c9491d7af85f006ece860de0": 15,
    "param/c9f93a144690c82d9e33ef39": 120,
    "param/d782be7df16b4ea6d0b260ba": 115,
    "param/e853bea2bb5d2dd1105358a7": 87,
    "param/f424315371e20d9efc9ca304": 23,
    "param/fb24c654e070243eadb1b7ea": 15,
    "param/fce85fe23de3232d42f182a4": 22,
    "tests/test_alpaca_paper_submission.py::test_fixture_report_serializes_global_seams_and_restores_methods": 242,
    "tests/test_alpaca_paper_submission.py::test_fixture_restores_terminal_hooks_after_interrupted_installation": 20,
    "tests/test_forward_drill.py::test_cli_reports_injected_fixture_scope": 26,
    "tests/test_forward_drill.py::test_repeated_runner_drill_isolated_and_recovered": 21,
    "tests/test_order_archival.py::test_repeated_linked_operation_across_24_epochs": 57,
    "tests/test_order_offload.py::test_fixture_is_bounded_and_grants_no_authority": 31,
    "tests/test_owner_acquisition_evidence.py::test_pacing_profile_binds_owner_acquisition_group_support": 100,
    "tests/test_owner_acquisition_evidence.py::test_pacing_profile_requires_owner_acquisition_cleanup_fences": 136,
    "tests/test_packaged_paper_tools.py::test_actual_source_child_smoke_covers_all_tools_without_default_data": 17,
    "tests/test_paper_provider_post_fee_reference_review.py::test_fixture_is_public_aggregate_only": 36,
    "tests/test_paper_provider_post_known_fee_reserve_review.py::test_caller_observations_are_detached_before_composed_review": 22,
    "tests/test_paper_provider_post_known_fee_reserve_review.py::test_concurrent_activity_change_is_retained_and_refused": 16,
    "tests/test_paper_provider_post_known_fee_reserve_review.py::test_date_only_fee_is_reserved_without_inventing_posting_time": 24,
    "tests/test_paper_provider_post_known_fee_reserve_review.py::test_fixture_is_public_aggregate_only": 109,
    "tests/test_paper_provider_post_known_fee_reserve_review.py::test_fixture_negative_controls_require_exact_diagnostics": 138,
    "tests/test_paper_provider_post_known_fee_reserve_review.py::test_independently_named_replay_matches_complete_primary_report": 31,
    "tests/test_paper_provider_post_known_fee_reserve_review.py::test_known_fee_reserve_path_matches_supplied_closing_without_writes": 66,
    "tests/test_paper_provider_post_recovery.py::test_fixture_report_is_concurrency_isolated": 109,
    "tests/test_paper_recovery_drill.py::test_release_profile_rejects_missing_crash_evidence_or_promoted_authority": 106,
    "tests/test_paper_response_bundle_review.py::test_fixture_report_makes_outer_file_set_guarantee_release_visible": 45,
    "tests/test_read_result_binding.py::test_all_five_readers_and_release_evidence_require_normalized_binding": 60,
    "tests/test_release_trials.py::test_capacity_trial_consumes_exact_bounded_scope": 94,
    "tests/test_release_trials.py::test_multi_epoch_order_offload_metrics_are_mandatory": 61,
    "tests/test_release_trials.py::test_operations_trial_consumes_exact_durable_scope": 58,
    "tests/test_release_trials.py::test_pacing_fixture_reports_actual_retained_fences_without_provider_authority": 97,
    "tests/test_release_trials.py::test_pacing_trial_requires_exact_root_and_typed_operation_schemas": 117,
    "tests/test_release_trials.py::test_real_http_process_starts_stopped_without_data_credentials_or_external_io": 29,
    "tests/test_release_trials.py::test_reconciliation_acceptance_profile_requires_exact_binding_and_no_authority": 257,
    "tests/test_release_trials.py::test_reconciliation_trial_requires_partial_fill_fee_history_rejection": 173,
    "tests/test_release_trials.py::test_single_attempt_submission_fixture_proves_terminal_durability_denial": 20,
    "tests/test_typed_paper_read_pacing.py::test_release_evidence_validates_derived_typed_summary_after_individual_checks": 62,
}
