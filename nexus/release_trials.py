"""Bounded offline release trials in disposable child-process data directories.

This report cannot approve release, attest market realism or grant order authority.
Run: python -m nexus.release_trials --output release-trials.json
"""
import argparse
import builtins
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time

PROFILES = ('forward', 'operations', 'recovery', 'capacity', 'http', 'activity', 'activity_acceptance', 'reconciliation_acceptance', 'pacing', 'balance', 'collection', 'retained_balance', 'inspection_inventory', 'observation_review', 'open_order_terms', 'encrypted_observation')
DEFAULT_CHILD_TIMEOUT_SECONDS = 240
WINDOWS_RECONCILIATION_ACCEPTANCE_TIMEOUT_SECONDS = 600
PAPER_HTTP_CHECKS = ('missing_status_created_nothing', 'status_vault_silent',
    'unconfirmed_read_denied', 'invalid_scope_denied', 'foreign_origin_denied',
    'precredential_denial_reset_scoped',
    'inspection_inventory_validated', 'cooldown_prevented_transport',
    'removal_completed_during_read', 'revoked_read_returned_no_observation',
    'pending_history_preserved', 'fresh_process_preserved_pending_history')
APPLICATION_STOP_FENCE_ORDER = ('EMERGENCY_LANE_DRAINED',
    'PAPER_FORWARD_STOPPED', 'OBSERVER_STOPPED', 'REFRESH_STOPPED',
    'FOUND_MARKETS_STOPPED')
PACING_LIMITATIONS = ('Disposable local journal policy only; no provider '
    'requests, actual rate-limit acceptance, distributed ownership or '
    'runtime default integration.')
PACING_PUBLIC_KEYS = frozenset(('read_completion','snapshot_time',
    'path_preflight','typed_operations','owner_scope_durability',
    'owner_acquisition_cleanup',
    'bounded_recovery_crash_drill',
    'bounded_recovery_step','submission_admission',
    'single_attempt_submission_transport','resolved_unknown_post_recovery',
    'replaced_owner_post_interruption',
    'provider_read_budget_recovery','provider_budget_write_acknowledgement',
    'account_read_pacing_recovery',
    'provider_read_history_review','account_read_history_review',
    'provider_post_history_review','provider_post_activity_review','passed',
    'source','completed_sessions','replayed_events','cooldown_enforced',
    'retry_after_retained','authentication_block_retained',
    'pending_read_not_auto_released','explicit_owned_interruption_retained',
    'interrupted_full_day_cooldown','wal_read_rejected_before_sqlite',
    'wal_write_rejected_before_conversion','wal_rejection_preserved_files',
    'broker_wide_quota_verified','ready_for_routing','limitations'))
OWNER_SCOPE_DURABILITY_CHECKS = ('fresh_marker_file_synced',
    'file_sync_uncertainty_denied','inherited_marker_resynced',
    'preopen_parent_entry_replacement_denied',
    'ancestor_chain_replacement_denied',
    'active_parent_entry_replacement_denied')
OWNER_SCOPE_DURABILITY_FLAGS = ('native_windows_owner_profile_accepted',
    'broker_account_accepted','release_approved')
OWNER_SCOPE_DURABILITY_PARENT_CHECKS = (
    'parent_sync_uncertainty_denied','wrong_parent_descriptor_denied',
    'parent_entry_sync_uncertainty_denied',
    'wrong_parent_entry_descriptor_denied')
OWNER_SCOPE_DURABILITY_SCOPES = {
    'POSIX_FILE_AND_DIRECTORY_SYNC': True,
    'WINDOWS_FILE_SYNC_ONLY': False,
}
OWNER_SCOPE_DURABILITY_PUBLIC_KEYS = frozenset((
    'source','passed','platform_scope','parent_directory_sync_supported',
    'descriptor_component_nofollow_verified',
    'limitations',*OWNER_SCOPE_DURABILITY_CHECKS,
    *OWNER_SCOPE_DURABILITY_PARENT_CHECKS,*OWNER_SCOPE_DURABILITY_FLAGS))
INSPECTION_LIMITATIONS=('Fixed response objects and clocks; no actual credentials, provider, '
    'rendered UI, account reconciliation or spendable funds.')
INSPECTION_PUBLIC_KEYS=frozenset(('passed','source','btc_quote_observation',
    'btc_quote_retention','btc_quote_capture','btc_quote_bundle','asset_rules_observation',
    'asset_get_requests','asset_shared_cooldown_checked','get_requests','observations',
    'portable_roundtrips','portable_tamper_rejected','broker_connected','live_orders_enabled',
    'limitations'))
REQUEST_COLLECTION_CHECKS = ('request_origin_head_persisted',
    'historical_request_prefix_after_append_replayed',
    'request_status_origin_replayed','request_status_after_append_replayed',
    'fresh_process_origin_replayed','request_status_journal_unchanged',
    'request_head_bound','original_orders_derived',
    'two_explicit_fills_retained','acceptance_replayed',
    'accepted_operation_typed','accepted_result_receipt_bound',
    'request_journal_unchanged','stale_head_denied_before_vault_and_io',
    'manual_order_file_not_created')
REQUEST_COLLECTION_PUBLIC_KEYS = frozenset(('source','passed',
    *REQUEST_COLLECTION_CHECKS,'injected_get_requests',
    'actual_provider_access','actual_vault_access','account_reconciled',
    'automatic_continuation','automatic_retry','broker_connected',
    'broker_paper_accepted','broker_wide_quota_verified','cloud_deployed',
    'holds_reconciled','ledger_applied','live_orders_enabled',
    'money_movement_enabled','provider_key_permissions_verified',
    'ready_for_routing','release_approved','source_attested',
    'source_coverage_verified','spendable_funds_verified',
    'windows_profile_accepted'))
BALANCE_PROFILE_KEYS = frozenset(('passed','review','negative_checks',
    'timestamp_profile','source','broker_connected','live_orders_enabled'))
BALANCE_REVIEW_FLAGS = ('atomic_snapshot','source_coverage_verified',
    'fee_coverage_complete','holds_reconciled','broker_account_reconciled',
    'spendable_funds_verified','ready_for_routing','broker_connected',
    'ledger_applied','live_orders_enabled','automatic_retry')
BALANCE_REVIEW_KEYS = frozenset(('mode','status','read_only','source',
    'account_sha256','input_sha256','observed_inventory','open_order_terms',
    'balance_projection_evaluated','linked_history_review',
    'duplicate_records_ignored','review_reasons',
    'account_fields_double_checked','limitations',*BALANCE_REVIEW_FLAGS))
BALANCE_INVENTORY_KEYS = frozenset((
    'reported_cash','reported_non_marginable_buying_power',
    'reported_total_btc','reported_available_btc','observed_unavailable_btc'))
BALANCE_OPEN_ORDER_TERM_KEYS = frozenset((
    'unique_orders','remaining_buy_limit_principal_cap_usd',
    'remaining_sell_quantity_btc','scope'))
BALANCE_DUPLICATE_KEYS = frozenset((
    'orders','executions','fees','open_orders'))
BALANCE_ACCOUNT_SHA256 = (
    'a23d006bb020a81dfd1afa15968e07dcae8a9e0016934b97496d839b8aac8fea')
BALANCE_INPUT_SHA256 = (
    'f4d9bb58b898e5cca98221e794805bbab1d4e8d385a7754e3d0736b473f34a26')
BALANCE_LINKED_INPUT_SHA256 = (
    '7285642b5a51001dc005aa8443126b87e6d5fe3b783fbfd05f60395e18f2d895')
BALANCE_NEGATIVE_CHECKS = ('missing_available_btc_is_unknown',
    'cash_disagreement_detected','strict_projection_order_terms_enforced',
    'cross_snapshot_client_id_rebinding_rejected',
    'cross_snapshot_broker_id_client_rebinding_rejected')
BALANCE_TIMESTAMP_CHECKS = ('unsupported_precision_rejected',
    'timezone_equivalents_deduplicated','timezone_canonical_digest_stable',
    'rest_nanoseconds_preserved')
BALANCE_TIMESTAMP_FLAGS = ('actual_provider_access','broker_connected',
    'broker_account_reconciled','spendable_funds_verified','ledger_applied',
    'ready_for_routing','live_orders_enabled','money_movement_enabled',
    'release_approved')
BALANCE_TIMESTAMP_KEYS = frozenset(('source','passed',
    *BALANCE_TIMESTAMP_CHECKS,*BALANCE_TIMESTAMP_FLAGS))
BALANCE_REVIEW_LIMITATIONS = ('Supplied sequential consistency only. Compare '
    'explicit fills/linked fees with total inventory, never availability. '
    'Quantity-minus-availability is an observed difference, not an '
    'authenticated hold ledger. Buy limit principal caps are not broker '
    'holds, required execution prices or fee-inclusive spendable funds; '
    'incoming buys/sell proceeds are not credited as available. Missing '
    'orders, transfers, settlement, fees, corrections and source coverage '
    'require independent acceptance. Microsecond linked-history profile only; '
    'no REST fee links or posting instants are invented.')
BALANCE_REVIEW_REASONS = frozenset((
    'ACCOUNT_SNAPSHOT_SOURCE_UNVERIFIED',
    'ACTIVITY_AND_FEE_COVERAGE_UNVERIFIED',
    'ORDER_HOLD_POLICY_UNVERIFIED',
    'SEQUENTIAL_SNAPSHOT_NOT_ATOMIC'))
BALANCE_LINKED_HISTORY_KEYS = frozenset((
    'broker_account_reconciled','broker_connected','cash_path','coverage_scope',
    'declared_balances','duplicate_records_ignored','executions',
    'fee_activities','fees_by_asset','gross_buy_notional','gross_sell_notional',
    'input_consistency_ok','input_sha256','ledger_applied','limitations',
    'live_orders_enabled','mode','orders','projected_balances',
    'projection_matches_declared_balances','projection_scope',
    'ready_for_routing','reasons','timestamp_scope'))
BALANCE_LINKED_HISTORY_AUTHORITY_FLAGS = (
    'broker_account_reconciled','broker_connected','ledger_applied',
    'ready_for_routing','live_orders_enabled')
BALANCE_LINKED_HISTORY_LIMITATIONS = ('Pure supplied-data consistency only. '
    'Explicit execution prices are required; cumulative averages never create '
    'executions. Fee links, opening balances and completeness are unverified '
    'inputs. Intraperiod spending capacity is not proved. Missing corrections, '
    'transfers, deposits or fees can invalidate the projection. No existing '
    'paper account is modified.')
BALANCE_CASH_PATH_KEYS = frozenset((
    'aggregate_input_sha256','all_supplied_orders_terminal',
    'broker_account_reconciled','broker_connected','declared_debits_covered',
    'declared_path_consistency_ok','ending_balances_match_aggregate','evaluated',
    'execution_groups','executions_checked','fee_reserved_ending_balances',
    'fee_timing','input_sha256','ledger_applied','limitations',
    'live_orders_enabled','minimum_balance_scope','minimum_fee_reserved_balances',
    'mode','ready_for_routing','reasons','review_events','review_sample_limit',
    'review_samples','review_samples_truncated','simultaneous_execution_scope',
    'spendable_funds_verified','timestamp_scope'))
BALANCE_CASH_PATH_AUTHORITY_FLAGS = (
    'broker_account_reconciled','broker_connected','spendable_funds_verified',
    'ledger_applied','ready_for_routing','live_orders_enabled')
BALANCE_CASH_PATH_LIMITATIONS = ('Retrospective supplied-history audit only. '
    'Execution links, fee completeness and opening funds are unverified. '
    'Reserved known fees are not a causal forecast or a broker '
    'settled/available balance. Other orders, holds, transfers, deposits, '
    'corrections and activity coverage require authenticated reconciliation. '
    'Never use later-known fees to choose historical strategy trades.')
OBSERVATION_REVIEW_PROFILE_KEYS = frozenset(('boundary_review','broker_connected',
    'decrypted_file_writes','encrypted_pair_review_matches','live_orders_enabled',
    'passed','review','source','stale_head_rejected'))
OBSERVATION_REVIEW_KEYS = frozenset(('account_sha256','admission_reserved',
    'arithmetic_evaluated','atomic_snapshot','automatic_continuation',
    'automatic_retry','balance_instants_verified','boundary_fill_events',
    'boundary_fill_samples','boundary_fills_by_window','boundary_sample_limit',
    'boundary_samples_truncated','broker_account_reconciled','broker_connected',
    'change_scope','closing_manifest_sha256','fee_coverage_complete',
    'fee_execution_links_verified','head_rechecked','head_sha256','holds_reconciled',
    'input_sha256','ledger_applied','limitations','live_orders_enabled','mode',
    'observation_windows','observation_windows_verified_quiet',
    'opening_manifest_sha256','policy','read_only','ready_for_routing',
    'retained_activity_review','retained_balance_review','review_reasons',
    'sampled_balance_changes','source','source_attested','source_coverage_verified',
    'spendable_funds_verified','status'))
OBSERVATION_REVIEW_FLAGS = ('admission_reserved','source_attested',
    'source_coverage_verified','balance_instants_verified',
    'observation_windows_verified_quiet','atomic_snapshot','fee_coverage_complete',
    'fee_execution_links_verified','holds_reconciled','broker_account_reconciled',
    'spendable_funds_verified','ledger_applied','ready_for_routing',
    'broker_connected','live_orders_enabled','automatic_retry',
    'automatic_continuation')
OBSERVATION_BALANCE_REVIEW_KEYS = frozenset(('account_sha256',
    'admission_reserved','arithmetic_evaluated','atomic_snapshot',
    'automatic_continuation','automatic_retry','broker_account_reconciled',
    'broker_connected','fee_coverage_complete','fee_execution_links_verified',
    'gross_fill_review','head_rechecked','head_sha256','holds_reconciled',
    'input_sha256','ledger_applied','limitations','live_orders_enabled','mode',
    'observed_at','observed_balances','opening_at','opening_balances','policy',
    'read_only','ready_for_routing','retained_activity_review_location',
    'review_reasons','source','source_coverage_verified',
    'spendable_funds_verified','status'))
OBSERVATION_BOUNDARY_COUNT_KEYS = frozenset(('closing','opening'))
OBSERVATION_BOUNDARY_SAMPLE_KEYS = frozenset(('activity_id','occurred_at','windows'))
OBSERVATION_WINDOW_KEYS = frozenset(('completed_at','started_at'))
OBSERVATION_BOUNDARY_SAMPLE_LIMIT = 20
OBSERVATION_REVIEW_POLICY = 'nexus.portable-observation-retained-review.v1'
OBSERVATION_CHANGE_SCOPE = (
    'CLOSING_MINUS_OPENING_REPORTED_FIELDS_NOT_REALIZED_PNL_OR_SPENDABLE_FUNDS')
OBSERVATION_REVIEW_LIMITATIONS = ('Read-only supplied manifests plus one '
    'replay-validated local history head. No retained fill in read windows does '
    'not prove no actual activity. Boundary choices are diagnostic assumptions, '
    'not exact balance measurement times. Gross fills omit fees; differences are '
    'not profit, cash flows, verified holds or spending permission. No inferred '
    'fee links/posting instants, source freshness/coverage, account mutation or '
    'resume. Final head recheck is a sample only; hashes cannot attest source or '
    'prevent valid history rewrites/tail deletion.')
RETAINED_BALANCE_PROFILE_KEYS = frozenset(('broker_connected',
    'date_only_fee_residual_not_promoted','exact_timestamped_fee_residual_compared',
    'live_orders_enabled','passed','review','source','stale_head_rejected'))
RETAINED_BALANCE_REVIEW_KEYS = frozenset(('account_sha256','admission_reserved',
    'arithmetic_evaluated','atomic_snapshot','automatic_continuation',
    'automatic_retry','broker_account_reconciled','broker_connected',
    'fee_coverage_complete','fee_execution_links_verified','gross_fill_review',
    'head_rechecked','head_sha256','holds_reconciled','input_sha256','ledger_applied',
    'limitations','live_orders_enabled','mode','observed_at','observed_balances',
    'opening_at','opening_balances','policy','read_only','ready_for_routing',
    'retained_activity_review','review_reasons','source','source_coverage_verified',
    'spendable_funds_verified','status'))
RETAINED_BALANCE_REVIEW_FLAGS = ('admission_reserved','atomic_snapshot',
    'source_coverage_verified','fee_coverage_complete','fee_execution_links_verified',
    'holds_reconciled','broker_account_reconciled','spendable_funds_verified',
    'ledger_applied','ready_for_routing','broker_connected','live_orders_enabled',
    'automatic_retry','automatic_continuation')
RETAINED_BALANCE_GROSS_KEYS = frozenset(('all_retained_unallocated_fee_debits',
    'arithmetic_scope','date_only_fee_records_by_asset','equal_nanosecond_groups',
    'exact_fee_records_outside_interval_by_asset','exact_interval_fee_debits',
    'exact_interval_fee_records_by_asset','execution_groups','executions',
    'fee_debits_allocated_to_interval','fee_execution_links_verified',
    'fee_posting_interval_verified','fee_reserved_funding_verified','fee_scope',
    'fee_temporal_scope_complete_by_asset','gross_execution_ending_balances',
    'gross_minus_supplied_observed','gross_only_debits_covered',
    'gross_only_minimum_group_end_balances','gross_only_shortfall_events',
    'gross_only_shortfalls','residual_equals_all_retained_fee_debits',
    'residual_equals_exact_interval_fee_debits','retained_fee_records_by_asset',
    'shortfall_sample_limit','shortfall_samples_truncated','time_scope'))
RETAINED_BALANCE_GROSS_FLAGS = ('fee_posting_interval_verified',
    'fee_debits_allocated_to_interval','fee_execution_links_verified',
    'fee_reserved_funding_verified')
RETAINED_BALANCE_POLICY = 'nexus.retained-gross-fill-residual-review.v2'
RETAINED_BALANCE_LIMITATIONS = ('Read-only diagnostic of one retained head plus '
    'supplied TOTAL balances. Gross fills omit all fee obligations; a passing '
    'gross path is not spendable funding. All-retained residual equality is '
    'explicitly unallocated. Exact fee timestamps permit filtering only when '
    'every retained fee for an asset is inside the selected interval; neither '
    'form verifies provider posting, source completeness, associations or settled '
    'balances. No guessed fee links, date-to-instant conversion, cancellation, '
    'account write, reservation or resume permission. Final head recheck is a '
    'sample only, not protection from later changes, rewritten hashes or '
    'valid-tail deletion.')
TRIAL_READINESS_CONSISTENCY_CHECKS = (
    'valid_clear_intake_preserved','valid_halted_intake_blocked',
    'independent_emergency_cut_blocks_trial_room',
    'cut_publication_during_review_blocks_trial_room',
    'generation_publication_after_scan_close_detected',
    'contradictory_halted_intake_rejected',
    'missing_clear_halt_lifecycle_rejected',
    'missing_clear_halt_new_intent_rejected','nonboolean_halt_rejected',
    'nonboolean_lifecycle_rejected','nonboolean_new_intent_rejected',
    'no_fixture_storage_created')
TRIAL_READINESS_CONSISTENCY_AUTHORITY_FLAGS = (
    'actual_provider_access','actual_broker_access','credential_access',
    'live_orders_enabled','money_movement_enabled','release_approved')
TRIAL_READINESS_CONSISTENCY_PUBLIC_KEYS = frozenset((
    'source','passed','limitations',*TRIAL_READINESS_CONSISTENCY_CHECKS,
    *TRIAL_READINESS_CONSISTENCY_AUTHORITY_FLAGS))
TRIAL_READINESS_CONSISTENCY_SOURCE = (
    'SYNTHETIC_READ_ONLY_TRIAL_READINESS_HALT_CAPACITY_FIXTURE')
TRIAL_READINESS_CONSISTENCY_LIMITATIONS = (
    'Synthetic local recovery snapshots only. This checks exact halt, lifecycle '
    'and new-intent consistency plus a real local independent emergency latch '
    'at the read-only trial-readiness boundary and a disposable fixed-generation '
    'publication after bounded sibling-snapshot close; it '
    'does not contact a provider, prove broker-paper acceptance, reserve '
    'capacity, accept a sustained market trial or grant release authority.')
DERIVATIVE_AUTHORITY_FLAGS = (
    'operator_signal_enabled','paper_orders_enabled','live_orders_enabled',
    'event_wagering_enabled','money_movement_enabled','execution_authority',
    'release_approved')
DERIVATIVE_SOURCE_STATUS_KEYS = frozenset((
    'mode','sources','continuous_feed','provider_requests_performed',
    'development_cadence_is_production_feed_cadence','notice',
    *DERIVATIVE_AUTHORITY_FLAGS))
DERIVATIVE_SOURCE_ROW_KEYS = frozenset((
    'source','family','status','freshness','last_observed_at','cadence',
    'provenance_url','limitations'))
DERIVATIVE_SOURCE_IDS = (
    'CFTC_COT','CFTC_SWAPS','CBOE_OPTIONS','CME_FUTURES',
    'CME_RATE_EXPECTATIONS','DERIBIT_PUBLIC','KALSHI_PUBLIC',
    'POLYMARKET_PUBLIC')
DERIVATIVE_SOURCE_ROWS = (
    ('CFTC_COT','AGGREGATE_DERIVATIVES','WEEKLY_RELEASE_AWARE',
     'https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm',
     'Aggregate reported positions; revisions and release lag require review.'),
    ('CFTC_SWAPS','AGGREGATE_DERIVATIVES','WEEKLY_RELEASE_AWARE',
     'https://www.cftc.gov/MarketReports/SwapsReports/index.htm',
     'Aggregate swaps reporting; not an executable quote or complete venue view.'),
    ('CBOE_OPTIONS','OPTIONS','SOURCE_SPECIFIC',
     'https://www.cboe.com/us/options/market_statistics/',
     'Public statistics and quotes require timestamp, liquidity and contract checks.'),
    ('CME_FUTURES','FUTURES','SOURCE_SPECIFIC',
     'https://www.cmegroup.com/market-data.html',
     'Public availability and redistribution terms vary by dataset and page.'),
    ('CME_RATE_EXPECTATIONS','RATE_EXPECTATIONS','SOURCE_SPECIFIC',
     'https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool.html',
     'Model-derived rate expectations are research context, not calibrated forecasts.'),
    ('DERIBIT_PUBLIC','CRYPTO_DERIVATIVES','BOUNDED_POLLING_ONLY',
     'https://docs.deribit.com/',
     'Public venue data; jurisdiction, counterparty and liquidation risks remain.'),
    ('KALSHI_PUBLIC','EVENT_MARKETS','BOUNDED_POLLING_ONLY',
     'https://docs.kalshi.com/',
     'Resolution terms and eligibility require independent review; no wagering.'),
    ('POLYMARKET_PUBLIC','EVENT_MARKETS','BOUNDED_POLLING_ONLY',
     'https://docs.polymarket.com/',
     'Prices are noisy sentiment, not calibrated probabilities; no wagering.'))
DERIVATIVE_SOURCE_NOTICE = ('No provider has been queried. Source rows are '
    'unavailable until a separately authorized adapter supplies fresh reviewable '
    'evidence.')
DERIVATIVE_COUNCIL_RECEIPT_KEYS = frozenset((
    'schema','mode','status','reasons','source_count','source_ids',
    'observation_count','reviewed_at','confidence','evidence_sha256',
    'validated_research_signal','price_is_calibrated_probability',
    'historical_result_is_future_profit_prediction','limitations',
    *DERIVATIVE_AUTHORITY_FLAGS))
DERIVATIVE_COUNCIL_VERIFICATION_KEYS = frozenset((
    'schema','mode','status','reasons','council_receipt_verified',
    'evidence_sha256','receipt_sha256','validated_research_signal',
    'limitations',*DERIVATIVE_AUTHORITY_FLAGS))
DERIVATIVE_REPLAY_REVIEW_KEYS = frozenset((
    'mode','status','reasons','split_at','reviewed_at','split_basis',
    'observation_count','training_count','evaluation_count','source_count',
    'earliest_quote_at','latest_quote_at','dataset_sha256',
    'accepted_for_research_replay','validated_research_signal',
    'provider_requests_performed','continuous_feed',
    'price_is_calibrated_probability',
    'historical_result_is_future_profit_prediction','limitations',
    *DERIVATIVE_AUTHORITY_FLAGS))
DERIVATIVE_COUNCIL_EVIDENCE_SHA256 = (
    '33c12a5c49976395bd8f9f76b2aef429e6bd9d69bad302067a5aabd69092d132')
DERIVATIVE_COUNCIL_RECEIPT_SHA256 = (
    'ea32f3fe443024a738aafa518087723936a7a26c62aed8118238b5e8ea5fc772')
DERIVATIVE_COUNCIL_LIMITATIONS = ('Comparable supplied observations remain '
    'research context. A Council review cannot authorize an order, wager, funds '
    'movement or release.')
DERIVATIVE_VERIFICATION_LIMITATIONS = ('Exact local reconstruction only. '
    'Verification does not attest a provider, source completeness, legal '
    'eligibility, performance, profitability or future outcomes and grants no '
    'action authority.')
DERIVATIVE_REPLAY_LIMITATIONS = ('Offline supplied-data admission only. The '
    'digest does not attest provider source, completeness, legal eligibility, '
    'fills, edge, performance, profitability or future outcomes.')
RETAINED_BALANCE_GROSS_ARITHMETIC_SCOPE = (
    'EXPLICIT_GROSS_FILLS_ONLY_FEES_NEVER_SPENT_OR_ALLOCATED')
RETAINED_BALANCE_GROSS_TIME_SCOPE = (
    'CANONICAL_UTC_UP_TO_NANOSECONDS_EQUAL_INSTANT_DEBITS_REQUIRE_PRE_GROUP_FUNDS')
RETAINED_BALANCE_GROSS_FEE_SCOPE = (
    'EXACT_TIMESTAMP_FILTERED_OR_ALL_RETAINED_UNALLOCATED_DEBITS_NEITHER_VERIFIES_PROVIDER_POSTING')
RETAINED_ACTIVITY_REVIEW_KEYS = frozenset(('account_sha256',
    'activity_coverage_verified','activity_normalization','ambiguous_order_ids',
    'automatic_continuation','broker_account_reconciled','broker_connected',
    'collection_observation_review','distinct_order_snapshots','distinct_orders',
    'fee_coverage_complete','head_sha256','ledger_applied','limitations',
    'live_orders_enabled','mode','normalization_evaluated','read_only',
    'ready_for_routing','requested_window_review','retained_activities',
    'retained_batches','review_reasons','snapshot_revision_order_ids',
    'snapshot_selection','source','spendable_funds_verified','status'))
RETAINED_ACTIVITY_REVIEW_FLAGS = ('activity_coverage_verified',
    'fee_coverage_complete','broker_account_reconciled','spendable_funds_verified',
    'ledger_applied','broker_connected','ready_for_routing','live_orders_enabled',
    'automatic_continuation')
RETAINED_ACTIVITY_REVIEW_LIMITATIONS = ('Retained supplied observations only. '
    'Latest reported order time is not an atomic broker snapshot or verified '
    'event order. Equal-time conflicts and quantity/terminal revisions require '
    'review. Requested-window unions/gaps describe collection intent, not '
    'received-page completeness, boundary inclusion, execution/fee coverage or '
    'source attestation. No guessed fee links, posting times, fills, holdings, '
    'spending or resume permission.')
SAFE_FAILURE_CODE = re.compile(r'RELEASE_TRIAL_[A-Z0-9_]+\Z')
CHILD_FAILURE_LINE = re.compile(
    r'nexus\.release_trials\.ReleaseTrialError: (RELEASE_TRIAL_[A-Z0-9_]+)')
NESTED_OFFLINE_AUTHORITY_FIELDS = frozenset((
    'activity_coverage_verified','automatic_continuation',
    'boundary_semantics_verified','broker_account_reconciled',
    'broker_connected','fee_coverage_complete','ledger_applied',
    'live_orders_enabled','ready_for_routing','source_attested',
    'spendable_funds_verified'))


class ReleaseTrialError(ValueError):
    """Fixed-code release failure safe to expose in public CI output."""


def _require(condition, code):
    if not condition: raise ReleaseTrialError('RELEASE_TRIAL_' + code)


def _require_no_nested_offline_authority(value):
    """Reject offline authority promotion without trusting producer constants."""
    pending=[value];seen=set()
    while pending:
        current=pending.pop()
        if isinstance(current,(dict,list)) and type(current) not in (dict,list):
            _require(False,'UNEXPECTED_NESTED_CONTAINER')
        if type(current) not in (dict,list):
            continue
        identity=id(current)
        if identity in seen:
            continue
        seen.add(identity)
        if type(current) is dict:
            for key,item in current.items():
                if key in NESTED_OFFLINE_AUTHORITY_FIELDS:
                    _require(item is False,'UNEXPECTED_NESTED_AUTHORITY')
                if isinstance(item,(dict,list)):
                    pending.append(item)
        else:
            for item in current:
                if isinstance(item,(dict,list)):
                    pending.append(item)


def _safe_failure_code(error):
    """Return only a fixed release-trial code; never child stderr or paths."""
    value = str(error)
    if isinstance(error, ReleaseTrialError) and SAFE_FAILURE_CODE.fullmatch(value):
        return value
    return 'RELEASE_TRIAL_INTERNAL_ERROR'


def _child_failure(profile, child):
    """Preserve only our typed fixed code; discard every other child byte."""
    stderr = child.stderr
    lines = stderr.splitlines() if type(stderr) in (bytes, str) else ()
    for line in reversed(lines):
        if type(line) is bytes:
            try:
                line = line.decode('ascii')
            except UnicodeDecodeError:
                continue
        match = CHILD_FAILURE_LINE.fullmatch(line)
        if match is None:
            continue
        value = match.group(1)
        if SAFE_FAILURE_CODE.fullmatch(value):
            raise ReleaseTrialError(value)
    raise ReleaseTrialError('RELEASE_TRIAL_' + profile.upper() + '_CHILD_FAILED')


def _fixture_boundary(code, callback):
    """Replace ordinary fixture failures with one static privacy-safe code."""
    fixed = 'RELEASE_TRIAL_' + code
    if type(code) is not str or SAFE_FAILURE_CODE.fullmatch(fixed) is None:
        raise ReleaseTrialError('RELEASE_TRIAL_INTERNAL_ERROR')
    try:
        return callback()
    except Exception:
        failed = True
    if failed:
        # Raise outside the handler so the private source exception is not
        # retained through ``__context__`` even when an in-process caller
        # inspects the fixed diagnostic object.
        raise ReleaseTrialError(fixed)


def _trial_readiness_halt_capacity_consistency(root):
    """Exercise recovery authority consistency without storage or provider I/O."""
    from nexus import emergency_intent,trial_readiness

    fixture_root=Path(root)/'trial-readiness-halt-capacity-consistency'
    path=fixture_root/'paper_forward.sqlite3'

    def recovery(*,halted=False,lifecycle=True,new_intents=True):
        return dict(journal_present=False,halted=halted,orders=[],capacity=dict(
            ordinary_commands_remaining=20,intents_remaining=4,
            intent_count=96,intent_limit=100,ordinary_intent_limit=100,
            ordinary_intents_remaining=4,exit_intent_reserve_active=False,
            exit_intents_remaining=0,total_commands_remaining=1021,
            control_commands_reserved=1001,
            new_intents_allowed=new_intents,
            lifecycle_intake_allowed=lifecycle),
            execution_account=dict(initialized=False,account=None),
            portfolio_reconciled=False)

    class Gateway:
        def __init__(self, report):self.report=report
        def recovery_report(self):return self.report

    def build(report):
        return trial_readiness.build(path,now=1796932800,
            order_gateway=Gateway(report))

    def rejected(report):
        try:build(report)
        except ValueError as error:
            return str(error)=='TRIAL_READINESS_ORDER_CAPACITY_INVALID'
        return False

    clear=build(recovery())
    halted=build(recovery(halted=True,lifecycle=False,new_intents=False))
    with tempfile.TemporaryDirectory(
            prefix='nexus-trial-readiness-independent-cut-') as disposable:
        cut_root=Path(disposable)
        cut_order=cut_root/'order_lifecycle.sqlite3'
        emergency_intent.persist(cut_order)
        cut_before={item.relative_to(cut_root):item.read_bytes()
            for item in cut_root.rglob('*') if item.is_file()}
        cut=trial_readiness.build(cut_root/'paper_forward.sqlite3',
            now=1796932800,order_gateway=Gateway(recovery()))
        cut_after={item.relative_to(cut_root):item.read_bytes()
            for item in cut_root.rglob('*') if item.is_file()}

    with tempfile.TemporaryDirectory(
            prefix='nexus-trial-readiness-cut-publication-') as disposable:
        publication_root=Path(disposable)
        publication_order=publication_root/'order_lifecycle.sqlite3'
        class PublishingGateway:
            def recovery_report(self):
                emergency_intent.persist(publication_order)
                return recovery()
        publication=trial_readiness.build(
            publication_root/'paper_forward.sqlite3',now=1796932800,
            order_gateway=PublishingGateway())
    with tempfile.TemporaryDirectory(
            prefix='nexus-emergency-generation-scan-close-') as disposable:
        generation_root=Path(disposable)
        generation_order=generation_root/'order_lifecycle.sqlite3'
        generation_marker=(generation_root/
            (emergency_intent.GENERATION_PREFIX+'0000'))
        original_scandir=emergency_intent.os.scandir
        class SnapshotBeforeGenerationPublication:
            def __enter__(self):return self
            def __exit__(self,*_args):
                generation_marker.write_bytes(emergency_intent.RECORD)
                return None
            def __iter__(self):return self
            def __next__(self):raise StopIteration
        emergency_intent.os.scandir=(
            lambda _directory:SnapshotBeforeGenerationPublication())
        try:
            generation_review,generation_identity=(
                emergency_intent._TRUSTED_REVIEW_SAMPLE(generation_order))
        finally:
            emergency_intent.os.scandir=original_scandir
        generation_publication_detected=(
            generation_review==dict(status='PRESENT_UNVERIFIED',requested=True,
                canonical=False,record_sha256=None) and
            generation_identity is None and
            generation_marker.read_bytes()==emergency_intent.RECORD)
    checks=dict(
        valid_clear_intake_preserved=(
            clear['order_capacity']['next_cycle_reserve_clear'] is True),
        valid_halted_intake_blocked=(
            halted['order_capacity']['next_cycle_reserve_clear'] is False and
            halted['order_capacity'][
                'room_for_conservative_requested_window'] is False),
        independent_emergency_cut_blocks_trial_room=(
            cut['independent_emergency_cut']['requested'] is True and
            cut['independent_emergency_cut']['stable'] is True and
            cut['order_capacity']['next_cycle_reserve_clear'] is False and
            cut['order_capacity'][
                'room_for_conservative_requested_window'] is False and
            cut_before==cut_after),
        cut_publication_during_review_blocks_trial_room=(
            publication['independent_emergency_cut']['requested'] is True and
            publication['independent_emergency_cut']['status']==
                'CHANGED_DURING_REVIEW' and
            publication['independent_emergency_cut']['stable'] is False and
            publication['order_capacity']['next_cycle_reserve_clear'] is False and
            publication['order_capacity'][
                'room_for_conservative_requested_window'] is False),
        generation_publication_after_scan_close_detected=
            generation_publication_detected,
        contradictory_halted_intake_rejected=rejected(
            recovery(halted=True,lifecycle=True,new_intents=True)),
        missing_clear_halt_lifecycle_rejected=rejected(
            recovery(halted=False,lifecycle=False,new_intents=False)),
        missing_clear_halt_new_intent_rejected=rejected(
            recovery(halted=False,lifecycle=True,new_intents=False)),
        nonboolean_halt_rejected=rejected(
            recovery(halted=1,lifecycle=True,new_intents=True)),
        nonboolean_lifecycle_rejected=rejected(
            recovery(halted=False,lifecycle=1,new_intents=True)),
        nonboolean_new_intent_rejected=rejected(
            recovery(halted=False,lifecycle=True,new_intents=1)),
        no_fixture_storage_created=not fixture_root.exists())
    return dict(source=TRIAL_READINESS_CONSISTENCY_SOURCE,
        passed=all(checks.values()),**checks,
        **{key:False for key in
            TRIAL_READINESS_CONSISTENCY_AUTHORITY_FLAGS},
        limitations=TRIAL_READINESS_CONSISTENCY_LIMITATIONS)


def _validate_trial_readiness_halt_capacity_consistency(report):
    _require(type(report) is dict and
        frozenset(report)==TRIAL_READINESS_CONSISTENCY_PUBLIC_KEYS,
        'HTTP_TRIAL_READINESS_CONSISTENCY_SCHEMA')
    _require(report['source']==TRIAL_READINESS_CONSISTENCY_SOURCE and
        report['passed'] is True and
        report['limitations']==TRIAL_READINESS_CONSISTENCY_LIMITATIONS,
        'HTTP_TRIAL_READINESS_CONSISTENCY_SCOPE')
    _require(all(report[key] is True
        for key in TRIAL_READINESS_CONSISTENCY_CHECKS),
        'HTTP_TRIAL_READINESS_CONSISTENCY_CHECKS')
    _require(all(report[key] is False
        for key in TRIAL_READINESS_CONSISTENCY_AUTHORITY_FLAGS),
        'HTTP_TRIAL_READINESS_CONSISTENCY_AUTHORITY')


HTTP_FAILURE_PHASES = frozenset({
    'ENDPOINT_STATUS', 'ENDPOINT_ROADMAP', 'ENDPOINT_ONBOARDING_TASKS',
    'ENDPOINT_ONBOARDING_READINESS', 'ENDPOINT_AI_STATUS',
    'ENDPOINT_PORTFOLIO', 'ENDPOINT_FORWARD_STATUS',
    'ENDPOINT_FORWARD_SESSIONS', 'ENDPOINT_FORWARD_PREFLIGHT',
    'ENDPOINT_AUTHORITY_INVENTORY',
    'ENDPOINT_FOUND_MARKETS', 'ENDPOINT_DERIVATIVE_SOURCES',
    'ENDPOINT_TRIAL_READINESS', 'TRIAL_READINESS_CONSISTENCY',
    'ENDPOINT_EXECUTION_RECOVERY', 'ENDPOINT_FORWARD_RECOVERY',
    'ENDPOINT_ROOT_REDIRECT', 'ENDPOINT_PORTAL', 'BOUNDARY', 'DEFAULTS',
    'PACING', 'DERIVATIVE_COUNCIL', 'DERIVATIVE_SCOPE_DENIAL',
    'DERIVATIVE_CONTRADICTION_DENIAL',
    'DERIVATIVE_REPLAY_STALE', 'DERIVATIVE_REPLAY_REVISION',
    'DERIVATIVE_REPLAY_MISSING_INITIAL',
    'DERIVATIVE_VERIFY', 'PAPER_TOOLS',
    'EMERGENCY_CLI_PROCESS_CONTROL',
    'EMERGENCY_FINAL_CROSS_CHECK'})


def _http_failure_category(error):
    """Classify reviewed HTTP failures without retaining exception details."""
    from urllib.error import HTTPError, URLError
    if isinstance(error, HTTPError):
        code=error.code
        return ('HTTP_'+str(code) if type(code) is int and 400<=code<=599
                else 'HTTP_ERROR')
    if isinstance(error, json.JSONDecodeError):return 'INVALID_JSON'
    categories=((TimeoutError,'TIMEOUT'),
        (ConnectionAbortedError,'CONNECTION_ABORTED'),
        (ConnectionResetError,'CONNECTION_RESET'),
        (ConnectionRefusedError,'CONNECTION_REFUSED'))
    for error_type,category in categories:
        if isinstance(error,error_type):return category
    if isinstance(error,URLError):
        reason=error.reason
        if reason is not error:
            for error_type,category in categories:
                if isinstance(reason,error_type):return category
        return 'URL_ERROR'
    return None


def _http_phase(phase, operation, *args, **kwargs):
    """Convert one known HTTP-trial boundary to a fixed privacy-safe code.

    Windows child failures otherwise collapse to ``HTTP_CHILD_FAILED`` after
    the parent intentionally discards stderr.  The allowlist keeps diagnostics
    actionable without exposing exception text, paths, environment or child
    output.  Existing typed release failures retain their narrower code.
    """
    _require(phase in HTTP_FAILURE_PHASES, 'HTTP_PHASE_CONFIGURATION')
    try:
        return operation(*args, **kwargs)
    except ReleaseTrialError:
        raise
    except Exception as error:
        category=_http_failure_category(error)
        suffix='' if category is None else '_'+category
        raise ReleaseTrialError(
            'RELEASE_TRIAL_HTTP_' + phase + suffix + '_FAILED') from None


def _paper_tools_phase(operation, *args, **kwargs):
    """Retain only a reviewed fixed paper-tool substage failure code."""
    from tools.packaged_paper_tools_smoke import FAILURE_CODES
    try:
        return operation(*args, **kwargs)
    except ValueError as error:
        code = str(error)
        if type(error) is ValueError and code in FAILURE_CODES:
            raise ReleaseTrialError('RELEASE_TRIAL_HTTP_' + code) from None
        raise


HTTP_TRIAL_JSON_MAX_BYTES = 2 * 1024 * 1024
HTTP_TRIAL_JSON_MAX_DEPTH = 64


def _http_trial_response_body(response, *, tolerate_precredential_denial_reset=False):
    """Bounded trial-only read; a rejected pre-credential request may close early.

    Windows can surface an unread denied POST body as a TCP reset after the
    response status and headers have arrived. Only callers that have already
    verified a pre-credential denial may tolerate that close. Successful or
    credential-bearing responses still require a complete JSON body.
    """
    try:
        body = response.read(HTTP_TRIAL_JSON_MAX_BYTES + 1)
    except (ConnectionAbortedError, ConnectionResetError):
        if not tolerate_precredential_denial_reset:
            raise
        return b'{}'
    _require(len(body) <= HTTP_TRIAL_JSON_MAX_BYTES,
        'HTTP_RESPONSE_TOO_LARGE')
    return body


def _http_trial_json_response(response, *, tolerate_precredential_denial_reset=False):
    """Decode one local release-trial response through an independent fence."""
    content_type = response.headers.get('Content-Type')
    _require(type(content_type) is str and
        content_type.split(';', 1)[0].strip().lower() == 'application/json',
        'HTTP_RESPONSE_CONTENT_TYPE')
    cache_control = response.headers.get('Cache-Control')
    _require(type(cache_control) is str and 'no-store' in {
        token.strip().lower() for token in cache_control.split(',')},
        'HTTP_RESPONSE_CACHE_POLICY')
    content_length = response.headers.get('Content-Length')
    if content_length is not None:
        _require(type(content_length) is str and
            re.fullmatch(r'[0-9]+', content_length) is not None and
            len(content_length) <= len(str(HTTP_TRIAL_JSON_MAX_BYTES)) and
            int(content_length) <= HTTP_TRIAL_JSON_MAX_BYTES,
            'HTTP_RESPONSE_CONTENT_LENGTH')
    body = _http_trial_response_body(response,
        tolerate_precredential_denial_reset=tolerate_precredential_denial_reset)
    try:
        text = body.decode('utf-8')
    except UnicodeDecodeError:
        raise ReleaseTrialError('RELEASE_TRIAL_HTTP_RESPONSE_UTF8') from None

    def unique_object(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ReleaseTrialError(
                    'RELEASE_TRIAL_HTTP_RESPONSE_DUPLICATE_KEY')
            value[key] = item
        return value

    def reject_nonfinite(_value):
        raise ReleaseTrialError('RELEASE_TRIAL_HTTP_RESPONSE_NONFINITE_NUMBER')

    try:
        value = json.loads(text, object_pairs_hook=unique_object,
            parse_constant=reject_nonfinite)
    except ReleaseTrialError:
        raise
    except RecursionError:
        raise ReleaseTrialError('RELEASE_TRIAL_HTTP_RESPONSE_DEPTH') from None
    except json.JSONDecodeError:
        raise ReleaseTrialError('RELEASE_TRIAL_HTTP_RESPONSE_JSON') from None
    pending = [(value, 0)]
    while pending:
        item, depth = pending.pop()
        if type(item) is dict:
            depth += 1
            _require(depth <= HTTP_TRIAL_JSON_MAX_DEPTH,
                'HTTP_RESPONSE_DEPTH')
            pending.extend((nested, depth) for nested in item.values())
        elif type(item) is list:
            depth += 1
            _require(depth <= HTTP_TRIAL_JSON_MAX_DEPTH,
                'HTTP_RESPONSE_DEPTH')
            pending.extend((nested, depth) for nested in item)
    return value


def _http_trial_open(opener, request, *, timeout, precredential_denial_probe=None):
    """Open one trial request, with a strictly scoped denied-request re-probe.

    Windows can abort a connection before urllib exposes the response when the
    loopback boundary rejects a POST without consuming its body.  Only the
    foreign-origin, pre-credential fixture supplies a bodyless probe.  That
    second request must still return the exact expected denial in the caller;
    ordinary, same-origin and credential-bearing requests never retry here.
    """
    from urllib.error import HTTPError
    try:
        return opener.open(request, timeout=timeout)
    except HTTPError as error:
        return error
    except (ConnectionAbortedError, ConnectionResetError):
        if precredential_denial_probe is None:
            raise
        try:
            return opener.open(precredential_denial_probe, timeout=timeout)
        except HTTPError as error:
            return error


def _pacing_restart_review(path):
    """Disposable child only: replay fixture history with network/vault denied."""
    from nexus import paper_portal_probe, paper_credentials
    attempts = dict(external_connections=0, credential_operations=0)
    def audit(event, args):
        if event == 'socket.connect':
            attempts['external_connections'] += 1
            raise RuntimeError('RELEASE_TRIAL_RESTART_NETWORK_DENIED')
    def denied():
        attempts['credential_operations'] += 1
        raise RuntimeError('RELEASE_TRIAL_RESTART_VAULT_DENIED')
    sys.addaudithook(audit)
    paper_credentials._vault = denied
    path = Path(path); before = path.read_bytes()
    paper_portal_probe._managed_path = lambda account: path
    result = paper_portal_probe.status(expected_account_id='01234567-89ab-cdef-0123-456789abcdef')
    _require(result['pending_read'] is True and result['sessions'] == 2 and
        result['next_allowed_at'] == 1060 and result['suggested_action'] ==
        'REVIEW_RETAINED_PENDING_READ_NO_AUTOMATIC_RETRY', 'HTTP_RESTART_PENDING')
    _require(path.read_bytes() == before and not any(attempts.values()), 'HTTP_RESTART_SIDE_EFFECT')
    return dict(preserved=True, sessions=result['sessions'], **attempts)


def _http_pacing_trial(base, root):
    """Actual Portal HTTP actions; temporary storage and injected OS/HTTPS seams."""
    import io
    import threading
    from urllib.request import Request, build_opener, ProxyHandler
    from urllib.error import HTTPError
    from nexus import paper_portal_probe as portal, paper_credentials as credentials
    from nexus.alpaca_paper_inspection import URLS
    from nexus.portable_paper_observation import validate, FLAGS
    from nexus.paper_acceptance_probe import FLAGS as STATUS_FLAGS
    account_id = '01234567-89ab-cdef-0123-456789abcdef'
    key, secret = 'fixture_key_only_123', 'fixture_secret_only_123'
    path = root/'managed-paper-read-fixture'/'pacing.sqlite3'
    original_path, original_vault, original_inspect = portal._managed_path, credentials._vault, portal.inspect_saved
    started, resume = threading.Event(), threading.Event()
    workers = []; outcomes = []; now = [1000]; blocking = [False]
    state = dict(saved=None, reads=0, writes=0, deletes=0, requests=0, closed=0)
    def post(action, payload, *, origin=base, expected=200, tolerate_precredential_denial_reset=False):
        request = Request(base+'/api/execution/alpaca-paper/local-credentials/'+action,
            data=json.dumps(payload).encode(), headers={'Content-Type':'application/json','Origin':origin}, method='POST')
        probe = None
        if tolerate_precredential_denial_reset:
            _require(expected == 403 and origin != base, 'HTTP_PAPER_RESET_SCOPE')
            probe = Request(request.full_url, data=b'',
                headers={'Content-Type':'application/json','Origin':origin}, method='POST')
        response = _http_trial_open(build_opener(ProxyHandler({})), request, timeout=15,
            precredential_denial_probe=probe)
        with response:
            _require(response.status == expected and response.headers.get('Cache-Control') == 'no-store', 'HTTP_PAPER_STATUS')
            _require(not tolerate_precredential_denial_reset or expected == 403, 'HTTP_PAPER_RESET_SCOPE')
            result = _http_trial_json_response(response,
                tolerate_precredential_denial_reset=tolerate_precredential_denial_reset)
        rendered = json.dumps(result,separators=(',',':'))
        _require(key not in rendered and secret not in rendered,
            'HTTP_PAPER_SECRET_ECHO')
        return result
    class Vault:
        def get_password(self, service, account):
            _require((service, account) == (credentials.SERVICE, credentials.ACCOUNT), 'HTTP_VAULT_SCOPE')
            state['reads'] += 1; return state['saved']
        def set_password(self, service, account, value):
            _require((service, account) == (credentials.SERVICE, credentials.ACCOUNT), 'HTTP_VAULT_SCOPE')
            state['writes'] += 1; state['saved'] = value
        def delete_password(self, service, account):
            _require((service, account) == (credentials.SERVICE, credentials.ACCOUNT), 'HTTP_VAULT_SCOPE')
            state['deletes'] += 1; state['saved'] = None
    account = dict(id=account_id, currency='USD', status='ACTIVE', crypto_status='ACTIVE',
        account_blocked=False, trading_blocked=False, trade_suspended_by_user=False,
        cash='1000', non_marginable_buying_power='900', pending_transfer_in='0',
        pending_transfer_out='0', accrued_fees='0')
    class Response:
        status=200; headers={'Content-Type':'application/json'}
        def __init__(self, url, value): self.url=url; self.body=io.BytesIO(json.dumps(value).encode())
        def geturl(self): return self.url
        def read(self, size): return self.body.read(size)
        def __enter__(self): return self
        def __exit__(self, *args): self.body.close(); state['closed'] += 1
    class Opener:
        def open(self, request, timeout):
            _require(request.get_method() == 'GET' and request.full_url in URLS, 'HTTP_PAPER_GET_SCOPE')
            state['requests'] += 1
            if blocking[0]:
                started.set(); _require(resume.wait(10), 'HTTP_PAPER_REMOVAL_WAIT')
            return Response(request.full_url, account if request.full_url == URLS[0] else [])
    try:
        portal._managed_path = lambda account: path
        missing = post('pacing-status', dict(expected_account_id=account_id))
        _require(missing['journal_present'] is False and not path.parent.exists(), 'HTTP_PAPER_MISSING_WRITE')
        post('paced-inspect', dict(expected_account_id=account_id,confirm_read_only_paper=False), expected=503)
        post('asset-rules', dict(expected_account_id=account_id,confirm_read_only_paper=False), expected=503)
        post('asset-rules', dict(expected_account_id=account_id,confirm_read_only_paper=True,url='https://foreign.invalid'), expected=422)
        post('asset-rules', dict(expected_account_id=account_id,confirm_read_only_paper=True),
            origin='https://foreign.invalid',expected=403,tolerate_precredential_denial_reset=True)
        post('paced-inspect', dict(expected_account_id=account_id,confirm_read_only_paper=True,pacing_path='forbidden'), expected=422)
        post('paced-inspect', dict(confirm_read_only_paper=True), expected=422)
        post('paced-inspect', dict(expected_account_id=account_id,confirm_read_only_paper=True),
            origin='https://foreign.invalid',expected=403,tolerate_precredential_denial_reset=True)
        _require(not path.parent.exists(), 'HTTP_PAPER_DENIAL_WRITE')
        fixture_vault = Vault(); credentials._vault = lambda: fixture_vault
        portal.inspect_saved = lambda **kw: original_inspect(**kw,opener=Opener(),wall_clock=lambda:now[0],elapsed_clock=lambda:50)
        saved = post('save', dict(api_key=key,api_secret=secret,confirm_store=True))
        _require(saved['configured'] is True and saved['ready_for_routing'] is False, 'HTTP_PAPER_SAVE')
        payload = dict(expected_account_id=account_id,confirm_read_only_paper=True)
        observed = post('paced-inspect', payload)
        portable = validate(observed['portable_observation'])
        _require(observed['durable_local_pacing'] is True and portable['account_id'] == account_id and
            portable['source'] == 'INJECTED_UNATTESTED' and observed['ready_for_routing'] is False and
            all(observed[flag] is False for flag in FLAGS) and
            observed['local_pacing']['sessions'] == 1 and observed['local_pacing']['next_allowed_at'] == 1060 and
            state['requests'] == state['closed'] == 4, 'HTTP_PAPER_INSPECTION')
        before = path.read_bytes()
        post('paced-inspect', payload, expected=503)
        _require(state['requests'] == 4 and path.read_bytes() == before, 'HTTP_PAPER_COOLDOWN')
        now[0] = 1060; blocking[0] = True
        def read():
            try: outcomes.append(post('paced-inspect', payload, expected=503))
            except Exception: outcomes.append(None)
        worker = threading.Thread(target=read, daemon=True); workers.append(worker); worker.start()
        _require(started.wait(10), 'HTTP_PAPER_READ_NOT_STARTED')
        removed = post('remove', dict(confirm_remove=True))
        _require(removed['configured'] is False and worker.is_alive() and state['saved'] is None and
            state['writes'] == state['deletes'] == 1, 'HTTP_PAPER_REMOVAL')
        resume.set(); worker.join(20)
        _require(not worker.is_alive() and outcomes == [{'detail':'PAPER_ONBOARDING_ACTION_UNAVAILABLE'}] and
            state['requests'] == state['closed'] == 5, 'HTTP_PAPER_REVOKED_RESULT')
        credentials._vault = original_vault  # Status must work with the actual denied vault again.
        before = path.read_bytes()
        pending = post('pacing-status', dict(expected_account_id=account_id))
        _require(pending['pending_read'] is True and pending['sessions'] == 2 and
            pending['next_allowed_at'] == 1060 and all(pending[flag] is False for flag in STATUS_FLAGS) and
            path.read_bytes() == before, 'HTTP_PAPER_PENDING')
        expression = 'import json,sys; from nexus.release_trials import _pacing_restart_review; print(json.dumps(_pacing_restart_review(sys.argv[1])))'
        child = subprocess.run([sys.executable,'-c',expression,str(path)],capture_output=True,text=True,timeout=25)
        _require(child.returncode == 0, 'HTTP_PAPER_RESTART_FAILED')
        restarted = json.loads(child.stdout)
        _require(restarted == dict(preserved=True,sessions=2,external_connections=0,credential_operations=0) and
            path.read_bytes() == before, 'HTTP_PAPER_RESTART_RESULT')
        return dict(**{flag:True for flag in PAPER_HTTP_CHECKS}, injected_get_requests=state['requests'],
            actual_vault_access=False, actual_broker_access=False, ready_for_routing=False,
            live_orders_enabled=False, money_movement_enabled=False, release_approved=False,
            scope='REAL_LOOPBACK_HTTP_INJECTED_VAULT_AND_PAPER_TRANSPORT_TEMPORARY_JOURNAL')
    finally:
        resume.set()
        for worker in workers: worker.join(20)
        portal._managed_path, credentials._vault, portal.inspect_saved = original_path, original_vault, original_inspect


FIRST_RUN_HTTP_CHECKS=('new_install_preset_applied','only_settings_storage_created',
    'no_trade_autostart','checklist_purposes_present','optional_connections_not_required','saved_off_preserved',
    'corrupt_settings_read_rejected','corrupt_settings_enable_rejected','corrupt_settings_disengage_available','explicit_repair_kept_off')


def _http_defaults_trial(base,root):
    """Actual default-configuration HTTP path; no engine, feed or order start."""
    from urllib.request import build_opener,ProxyHandler,Request
    opener=build_opener(ProxyHandler({}))
    def call(path,data=None):
        request=Request(base+path,data=None if data is None else json.dumps(data).encode(),
            headers={'Origin':base,'Content-Type':'application/json'},method='GET' if data is None else 'PUT')
        with opener.open(request,timeout=5) as response:
            return _http_trial_json_response(response)
    settings=call('/api/paper/settings');tiers=call('/api/tiers/permissions')['tiers']
    _require(settings['paper_budget']==10000 and {t['tier'] for t in tiers if t['enabled']}=={'terrestrial'},'HTTP_FIRST_RUN_PRESET')
    _require(sorted(p.name for p in root.iterdir())==['portal_settings.sqlite3'],'HTTP_FIRST_RUN_ACCOUNT_CREATED')
    items={row['id']:row for row in call('/api/onboarding/tasks')['items']}
    _require(items['budget']['checked'] and items['tier']['checked'] and
        items['portfolio']['status']=='ON_DEMAND' and not items['portfolio']['checked'],'HTTP_FIRST_RUN_CHECKS')
    _require(all(type(row['why']) is str and len(row['why'])>30 and row['setup_scope'] and len(row['trading_role'])>5 for row in items.values()),'HTTP_FIRST_RUN_PURPOSES')
    _require(items['found_markets']['necessity']=='OPTIONAL' and not items['found_markets']['required_for_baseline'] and all(items[k]['required_for_baseline'] for k in ('portal','storage','budget','tier','portfolio','quotes')), 'HTTP_CHECKLIST_SECTIONS')
    _require(all(items[k]['setup_scope'] in ('Optional','Future feature') for k in
        ('external_ai','paper_read','payment','broker','cloud')),'HTTP_FIRST_RUN_OPTIONAL')
    call('/api/tiers/terrestrial/permission',{'enabled':False});call('/api/paper/settings')
    _require(not any(t['enabled'] for t in call('/api/tiers/permissions')['tiers']),'HTTP_FIRST_RUN_OFF_OVERWRITTEN')
    _require(not call('/api/status')['portal_enabled'] and not call('/api/paper/forward')['enabled'], 'HTTP_FIRST_RUN_STARTED')
    # Disposable corruption/recovery fixture: never a user's configuration.
    with sqlite3.connect(root/'portal_settings.sqlite3') as db:
        db.execute("UPDATE configuration SET value='BROKEN_LOCAL_SETTINGS_FIXTURE' WHERE key='paper_budget'")
    from urllib.error import HTTPError
    before=(root/'portal_settings.sqlite3').read_bytes()
    for path,payload,code in [('/api/paper/settings',None,503),('/api/tiers/solar/permission',{'enabled':True},422)]:
        try:call(path,payload);_require(False,'HTTP_CORRUPT_SETTINGS_ACCEPTED')
        except HTTPError as error:
            _require(error.code==code and
                _http_trial_json_response(error)=={
                    'detail':'PAPER_SETTINGS_REVIEW_REQUIRED'},
                'HTTP_CORRUPT_SETTINGS_SCOPE')
    _require((root/'portal_settings.sqlite3').read_bytes()==before,'HTTP_CORRUPT_SETTINGS_REPAIRED')
    off=call('/api/tiers/terrestrial/permission',{'enabled':False})
    _require(off['enabled'] is False and off['settings_review_required'] is True,'HTTP_CORRUPT_SETTINGS_DISENGAGE')
    call('/api/paper/settings',{key:settings[key] for key in ('paper_budget','terrestrial_allocation','solar_allocation','universal_allocation')})
    _require(not any(t['enabled'] for t in call('/api/tiers/permissions')['tiers']),'HTTP_SETTINGS_REPAIR_REENGAGED')
    return {key:True for key in FIRST_RUN_HTTP_CHECKS}


def _http_trial():
    """Real TCP/HTTP + ASGI lifespan, with external connections/vault access denied."""
    import socket
    import threading
    from urllib.request import build_opener, ProxyHandler
    import keyring
    import uvicorn
    attempts = dict(external_connections=0, credential_operations=0)
    def audit(event, args):
        if event == 'socket.connect':
            address = args[1]
            if not isinstance(address, tuple) or address[0] != '127.0.0.1':
                attempts['external_connections'] += 1
                raise RuntimeError('RELEASE_TRIAL_EXTERNAL_CONNECTION_DENIED')
    sys.addaudithook(audit)  # Disposable child only; never installed in the application.
    def denied(*args, **kwargs):
        attempts['credential_operations'] += 1
        raise RuntimeError('RELEASE_TRIAL_CREDENTIAL_ACCESS_DENIED')
    for name in ('get_keyring', 'get_password', 'set_password', 'delete_password'):
        setattr(keyring, name, denied)
    # Exercise the Windows-only credential gate on every host using injected
    # policy metadata, while keyring itself remains denied above.
    from types import SimpleNamespace
    from nexus import credential_vault
    credential_vault.os = SimpleNamespace(name='nt')
    from nexus import app as api
    app = api.app
    lifecycle_stop_threads = []
    lifecycle_stop_order = []
    original_shutdown = api._shutdown_application_workers

    def observed_shutdown():
        lifecycle_stop_threads.append(threading.current_thread().name)
        return original_shutdown()

    # Disposable-process evidence only. The wrapper delegates to the exact
    # product fence and records only its fixed thread prefix, never private
    # application state.
    api._shutdown_application_workers = observed_shutdown
    root = Path(os.environ['NEXUS_PORTABLE_DATA'])
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(('127.0.0.1', 0)); listener.listen(32)
    server = uvicorn.Server(uvicorn.Config(app, log_level='critical', access_log=False, proxy_headers=False))
    thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
    thread.start(); started = time.monotonic(); responses = {}
    try:
        while not server.started:
            _require(thread.is_alive() and time.monotonic() - started < 15, 'HTTP_STARTUP')
            time.sleep(.01)
        opener = build_opener(ProxyHandler({}))
        base = 'http://127.0.0.1:' + str(listener.getsockname()[1])
        endpoints = (
            ('ENDPOINT_STATUS', '/api/status'),
            ('ENDPOINT_ROADMAP', '/api/roadmap'),
            ('ENDPOINT_ONBOARDING_TASKS', '/api/onboarding/tasks'),
            ('ENDPOINT_ONBOARDING_READINESS', '/api/onboarding/readiness'),
            ('ENDPOINT_AI_STATUS', '/api/paper/ai-provider/status'),
            ('ENDPOINT_PORTFOLIO', '/api/paper/portfolio'),
            ('ENDPOINT_FORWARD_STATUS', '/api/paper/forward'),
            ('ENDPOINT_FORWARD_SESSIONS', '/api/paper/forward/sessions'),
            ('ENDPOINT_FORWARD_PREFLIGHT', '/api/paper/forward/preflight'),
            ('ENDPOINT_AUTHORITY_INVENTORY', '/api/authority/inventory'),
            ('ENDPOINT_FOUND_MARKETS', '/api/research/found-markets'),
            ('ENDPOINT_DERIVATIVE_SOURCES', '/api/research/derivatives/sources'),
            ('ENDPOINT_TRIAL_READINESS', '/api/paper/forward/trial-readiness'),
            ('ENDPOINT_EXECUTION_RECOVERY', '/api/execution/recovery'),
            ('ENDPOINT_FORWARD_RECOVERY', '/api/paper/forward/recovery'),
            ('ENDPOINT_ROOT_REDIRECT', '/'), ('ENDPOINT_PORTAL', '/portal'))
        def read_endpoint(path):
            with opener.open(base + path, timeout=5) as response:
                _require(response.status == 200, 'HTTP_STATUS')
                if path.startswith('/api/'):
                    return _http_trial_json_response(response)
                body = response.read(HTTP_TRIAL_JSON_MAX_BYTES + 1)
                _require(len(body) <= HTTP_TRIAL_JSON_MAX_BYTES,
                    'HTTP_RESPONSE_TOO_LARGE')
                return body.decode('utf-8')
        for phase, path in endpoints:
            responses[path] = _http_phase(phase, read_endpoint, path)
        from urllib.request import Request
        from urllib.error import HTTPError
        derivative_observations=[]
        for source,provenance in (
                ('KALSHI_PUBLIC','https://docs.kalshi.com/'),
                ('POLYMARKET_PUBLIC','https://docs.polymarket.com/')):
            derivative_observations.append({
                'schema':'nexus.derivative-event-observation.v1',
                'source':source,
                'source_record_id':source+'-FED-DECISION',
                'market_kind':'EVENT_CONTRACT',
                'instrument_type':'EVENT_CONTRACT',
                'instrument_id':'FED-DECISION-YES',
                'event_id':'FED-DECISION-2026-12',
                'underlying':'FED_POLICY',
                'expiry_at':'2026-12-17T19:00:00Z',
                'settlement_terms_sha256':'a'*64,
                'quote_at':'2026-12-10T19:58:00Z',
                'ingested_at':'2026-12-10T19:58:10Z',
                'release_at':None,
                'report_as_of_at':None,
                'revision':'INITIAL',
                'metrics':{
                    'bid':'0.41','ask':'0.44','last':'0.43',
                    'volume':'40000','liquidity_usd':'25000',
                    'open_interest':'50000','basis_bps':None,
                    'funding_rate':None,'implied_volatility':None,
                    'metric_value':None,'metric_unit':None,
                },
                'provenance_url':provenance,
            })
        derivative_policy={
            'observations':derivative_observations,
            'now':'2026-12-10T20:00:00Z',
            'resolution_terms_comparable':True,
            'sources_independent':True,
            'revisions_checked':True,
            'correlated_exposure_reviewed':True,
            'confidence':'0.62',
        }
        def post_json(path,payload):
            request=Request(base+path,
                data=json.dumps(payload,separators=(',',':')).encode('utf-8'),
                headers={'Content-Type':'application/json'},method='POST')
            with opener.open(request,timeout=5) as response:
                _require(response.status==200 and
                    response.headers.get('Cache-Control')=='no-store',
                    'HTTP_DERIVATIVE_BOUNDARY')
                return _http_trial_json_response(response)
        derivative_council=_http_phase('DERIVATIVE_COUNCIL',post_json,
            '/api/research/derivatives/council',derivative_policy)
        derivative_scope_policy=json.loads(json.dumps(derivative_policy))
        derivative_scope_policy['observations'][1]['instrument_id']=\
            'FED-DECISION-NO'
        derivative_scope_denial=_http_phase('DERIVATIVE_SCOPE_DENIAL',post_json,
            '/api/research/derivatives/council',derivative_scope_policy)
        derivative_contradiction_policy=json.loads(json.dumps(derivative_policy))
        derivative_contradiction_policy['observations'][1]['metrics'].update({
            'bid':'0.61','ask':'0.64','last':'0.63'})
        derivative_contradiction_denial=_http_phase(
            'DERIVATIVE_CONTRADICTION_DENIAL',post_json,
            '/api/research/derivatives/council',
            derivative_contradiction_policy)
        replay_times=(
            ('STALE','2026-12-10T19:30:00Z','2026-12-10T19:55:10Z'),
            ('TRAIN','2026-12-10T19:58:00Z','2026-12-10T19:58:10Z'),
            ('EVAL-1','2026-12-10T20:01:00Z','2026-12-10T20:01:10Z'),
            ('EVAL-2','2026-12-10T20:04:00Z','2026-12-10T20:04:10Z'),
        )
        derivative_replay_stale_denial=_http_phase(
            'DERIVATIVE_REPLAY_STALE',post_json,
            '/api/research/derivatives/replay',{
                'observations':[
                    {**json.loads(json.dumps(derivative_observations[0])),
                     'source_record_id':'KALSHI-'+record_id,
                     'quote_at':quote_at,'ingested_at':ingested_at}
                    for record_id,quote_at,ingested_at in replay_times],
                'split_at':'2026-12-10T20:00:00Z',
                'reviewed_at':'2026-12-10T20:05:00Z',
            })
        revision_replay_times=(
            ('TRAIN-1','2026-12-10T19:55:00Z','2026-12-10T19:55:10Z'),
            ('TRAIN-2','2026-12-10T19:58:00Z','2026-12-10T19:58:10Z'),
            ('EVAL-1','2026-12-10T20:01:00Z','2026-12-10T20:01:10Z'),
            ('EVAL-2','2026-12-10T20:04:00Z','2026-12-10T20:04:10Z'),
        )
        revision_rows=[
            {**json.loads(json.dumps(derivative_observations[0])),
             'source_record_id':'KALSHI-REVISION-'+record_id,
             'quote_at':quote_at,'ingested_at':ingested_at}
            for record_id,quote_at,ingested_at in revision_replay_times]
        missing_initial_rows=json.loads(json.dumps(revision_rows))
        missing_initial_rows[0]['revision']='CORRECTED'
        derivative_replay_missing_initial_denial=_http_phase(
            'DERIVATIVE_REPLAY_MISSING_INITIAL',post_json,
            '/api/research/derivatives/replay',{
                'observations':missing_initial_rows,
                'split_at':'2026-12-10T20:00:00Z',
                'reviewed_at':'2026-12-10T20:05:00Z',
            })
        revision_rewrite=json.loads(json.dumps(revision_rows[1]))
        revision_rewrite['ingested_at']='2026-12-10T20:01:10Z'
        revision_rows.insert(2,revision_rewrite)
        derivative_replay_revision_denial=_http_phase(
            'DERIVATIVE_REPLAY_REVISION',post_json,
            '/api/research/derivatives/replay',{
                'observations':revision_rows,
                'split_at':'2026-12-10T20:00:00Z',
                'reviewed_at':'2026-12-10T20:05:00Z',
            })
        derivative_verification=_http_phase('DERIVATIVE_VERIFY',post_json,
            '/api/research/derivatives/council/verify',{
                **derivative_policy,'receipt':derivative_council})
        def check_boundary():
            for headers in ({'Host':'rebinding.example'},{'Origin':'https://foreign.example'}):
                try:
                    with opener.open(Request(base+'/api/status',headers=headers),timeout=5):
                        _require(False,'HTTP_UNTRUSTED_ADMITTED')
                except HTTPError as error:
                    _require(error.code==403 and error.headers.get('Cache-Control')=='no-store','HTTP_BOUNDARY')
            with opener.open(base+'/api/status',timeout=5) as response:
                _require(response.headers.get('Cache-Control')=='no-store','HTTP_PRIVATE_CACHE')
        _http_phase('BOUNDARY', check_boundary)
        status = responses['/api/status']
        _require(status['portal_enabled'] is False, 'ENGINE_AUTOSTART')
        for name in ('broker_connected', 'live_orders_enabled', 'money_movement_enabled'):
            _require(status[name] is False, 'AUTHORITY_ENABLED')
        _require(responses['/api/roadmap']['read_only'] is True, 'ROADMAP_MUTABLE')
        progress=responses['/api/roadmap']['progress_estimate']
        _require(progress['implementation_estimate_percent']==40 and progress['fully_accepted_stages']==0 and sum(row['weight_percent'] for row in progress['stages'])==100 and all(progress[k] is False for k in ('release_ready','release_approved','live_orders_enabled','money_movement_enabled')),'HTTP_PROGRESS_SCOPE')
        _require(responses['/api/execution/recovery']['journal_present'] is False and
            responses['/api/execution/recovery']['status']=='NO_RETAINED_HISTORY' and
            responses['/api/paper/forward/recovery']['order_history_present'] is False,
            'PASSIVE_ORDER_RECOVERY_STARTUP')
        authority_inventory=responses['/api/authority/inventory']
        _require(authority_inventory['route_bindings_verified'] is True and
            authority_inventory['source_declaration_complete'] is True and
            authority_inventory['mutating_route_count']==56 and
            authority_inventory['external_transport_boundaries_verified'] is True and
            authority_inventory['external_transport_boundary_count']==2 and
            all(authority_inventory[key] is False for key in (
                'broker_order_route_present','bank_transfer_route_present',
                'cloud_control_route_present','bank_transfer_transport_present',
                'cloud_control_transport_present','automatic_resume_present',
                'learned_policy_promotion_present','broker_connected',
                'live_orders_enabled','money_movement_enabled','release_approved',
                'spendable_funds_verified')) and
            authority_inventory['broker_order_transport_present'] is True and
            authority_inventory['ai_advisory_transport_present'] is True,
            'HTTP_AUTHORITY_INVENTORY')
        trial=responses['/api/paper/forward/trial-readiness']
        owner=trial['local_owner_quiescence']
        admission_capacity=trial['exchange_admission_capacity']
        _require(trial['read_only'] is True and trial['status']=='NO_RETAINED_HISTORY' and trial['review'] is None and trial['quote_capacity']['estimated_additional_observations']==51841 and trial['event_capacity']['estimated_additional_events']==103685 and trial['event_capacity']['room_for_additional_requested_window'] is True and all(trial[k] is False for k in ('automatic_start','strategy_validated','sustained_forward_accepted','release_approved','live_orders_enabled','money_movement_enabled')), 'HTTP_TRIAL_READINESS_PASSIVE')
        _require(type(admission_capacity) is dict and
            admission_capacity['retained']==0 and
            admission_capacity['limit']==100000 and
            admission_capacity['remaining']==100000 and
            admission_capacity['estimated_additional_admissions']==51841 and
            admission_capacity['room_for_additional_requested_window'] is True,
            'HTTP_TRIAL_READINESS_ADMISSION_CAPACITY')
        _require(owner['checked'] is True and owner['state']=='OWNER_PATH_ABSENCE_BOUND' and
            owner['retained_history_requires_owner_lock'] is True and
            all(owner[key] is False for key in ('active_owner_detected',
                'cross_host_or_distributed_owner_checked','owner_file_created')),
            'HTTP_TRIAL_READINESS_OWNER')
        trial_readiness_consistency=_http_phase(
            'TRIAL_READINESS_CONSISTENCY',
            _trial_readiness_halt_capacity_consistency,root)
        _validate_trial_readiness_halt_capacity_consistency(
            trial_readiness_consistency)
        found=responses['/api/research/found-markets']
        _require(found['enabled'] is False and found['selected']==[] and found['requests_attempted']==0 and found['policy_changed'] is False and found['request_budget_scope']=='SHARED_COOPERATING_LOCAL_DATA_ROOT' and found['provider_or_ip_wide_budget_verified'] is False,'HTTP_FOUND_MARKETS_PASSIVE')
        derivative_sources=responses['/api/research/derivatives/sources']
        _require(derivative_sources['provider_requests_performed']==0 and
            derivative_sources['continuous_feed'] is False,
            'HTTP_DERIVATIVE_SOURCE_STATUS')
        preflight=responses['/api/paper/forward/preflight']
        _require(preflight['read_only'] is True and preflight['blockers']==['PORTAL_STOPPED'] and
            preflight['local_checks_clear'] is False and all(preflight[k] is False for k in
            ('automatic_start','automatic_repair','running_permission_granted','provider_contacted','live_orders_enabled','money_movement_enabled')), 'HTTP_PREFLIGHT_AUTHORITY')
        forward=responses['/api/paper/forward']
        _require(forward['enabled'] is False and forward['history']==[] and
            forward['storage_capacity']['sessions_retained']==forward['storage_capacity']['quote_observations_retained']==0 and
            responses['/api/paper/forward/sessions']['sessions']==[], 'PASSIVE_FORWARD_STARTUP')
        _require('nexus' in responses['/portal'].lower() and 'url=/portal' in responses['/'], 'PORTAL_CONTENT')
        _require(not list(root.rglob('*')), 'READ_ONLY_STARTUP_WROTE_DATA')
        _require(not any(attempts.values()), 'UNEXPECTED_EXTERNAL_ACCESS')
        first_run_defaults = _http_phase('DEFAULTS', _http_defaults_trial, base, root)
        _require(not any(attempts.values()),'HTTP_FIRST_RUN_EXTERNAL_ACCESS')
        paper_pacing = _http_phase('PACING', _http_pacing_trial, base, root)
        _require(not any(attempts.values()), 'HTTP_PAPER_EXTERNAL_ACCESS')
        result = dict(passed=True, transport='REAL_LOOPBACK_TCP_HTTP', startup_engine_stopped=True,
            endpoints_checked=list(responses), startup_data_files=0, passive_forward_reads_preserved_missing_storage=True, **attempts,
            authority_inventory=authority_inventory,
            derivative_source_status=derivative_sources,
            derivative_council_receipt=derivative_council,
            derivative_council_scope_denial=derivative_scope_denial,
            derivative_council_contradiction_denial=
                derivative_contradiction_denial,
            derivative_replay_stale_denial=derivative_replay_stale_denial,
            derivative_replay_revision_denial=
                derivative_replay_revision_denial,
            derivative_replay_missing_initial_denial=
                derivative_replay_missing_initial_denial,
            derivative_council_verification=derivative_verification,
            trial_readiness_halt_capacity_consistency=
                trial_readiness_consistency,
            paper_pacing=paper_pacing,first_run_defaults=first_run_defaults,read_only_preflight_preserved_stopped_gate=True,found_markets_passive_read=True,found_markets_shared_budget_scope_checked=True,trial_readiness_passive_read=True,trial_readiness_owner_quiescence_checked=True,trial_readiness_exchange_admission_capacity_checked=True,progress_estimate_scope_checked=True,
            strict_http_response_admission=True,
            credential_policy_branch='INJECTED_WINDOWS_ONLY_GATE',untrusted_host_rejected=True,cross_origin_rejected=True,api_no_store=True,proxy_headers_trusted=False,
            limitations='Real local source-process HTTP only; paper credential and provider seams are injected fixtures with temporary retained pacing. No rendered browser, Windows executable, actual provider, order or sustained market test.')
    finally:
        # Observe completion of each exact product fence operation only during
        # ASGI shutdown. Earlier trial controls may legitimately stop ordinary
        # workers, so installing these delegates sooner would not prove the
        # shutdown fence's order.
        original_drain = api._drain_emergency_lane
        original_paper_stop = api.paper_forward_runner.stop
        original_observer_stop = api.observer.stop
        original_refresh_shutdown = api.refresh_worker.shutdown
        original_found_shutdown = api.found_market_worker.shutdown

        def observed_drain(*args, **kwargs):
            value = original_drain(*args, **kwargs)
            lifecycle_stop_order.append('EMERGENCY_LANE_DRAINED')
            return value

        def observed_paper_stop(*args, **kwargs):
            value = original_paper_stop(*args, **kwargs)
            lifecycle_stop_order.append('PAPER_FORWARD_STOPPED')
            return value

        def observed_observer_stop(*args, **kwargs):
            value = original_observer_stop(*args, **kwargs)
            lifecycle_stop_order.append('OBSERVER_STOPPED')
            return value

        def observed_refresh_shutdown(*args, **kwargs):
            value = original_refresh_shutdown(*args, **kwargs)
            lifecycle_stop_order.append('REFRESH_STOPPED')
            return value

        def observed_found_shutdown(*args, **kwargs):
            value = original_found_shutdown(*args, **kwargs)
            lifecycle_stop_order.append('FOUND_MARKETS_STOPPED')
            return value

        api._drain_emergency_lane = observed_drain
        api.paper_forward_runner.stop = observed_paper_stop
        api.observer.stop = observed_observer_stop
        api.refresh_worker.shutdown = observed_refresh_shutdown
        api.found_market_worker.shutdown = observed_found_shutdown
        server.should_exit = True; thread.join(timeout=10); listener.close()
    _require(not thread.is_alive(), 'HTTP_SHUTDOWN')
    _require(len(lifecycle_stop_threads) == 1 and
        lifecycle_stop_threads[0].startswith('nexus-lifecycle-stop'),
        'HTTP_LIFECYCLE_WORKER')
    _require(lifecycle_stop_order == list(APPLICATION_STOP_FENCE_ORDER),
        'HTTP_STOP_FENCE')
    result['graceful_shutdown'] = True
    result['private_lifecycle_stop_worker'] = True
    result['lifecycle_stop_scope'] = 'DEDICATED_APPLICATION_LIFECYCLE_WORKER'
    result['shutdown_fence_order'] = lifecycle_stop_order
    from tools.packaged_paper_tools_smoke import run as paper_tools_trial
    result['paper_tools_source']=_http_phase('PAPER_TOOLS', _paper_tools_phase,
        paper_tools_trial,
        [sys.executable,str(Path(__file__).resolve().parents[1]/'portable'/'desktop.py')])
    from nexus.emergency_cut_tool import (
        cli_process_control_fixture,final_cut_cross_check_fixture)
    result['emergency_cli_process_control']=_http_phase(
        'EMERGENCY_CLI_PROCESS_CONTROL',cli_process_control_fixture)
    result['emergency_final_cross_check']=_http_phase(
        'EMERGENCY_FINAL_CROSS_CHECK',final_cut_cross_check_fixture)
    return result


def _owner_scope_durability_trial():
    """Exercise the exact owner-marker durability helper offline."""
    import stat
    from nexus import local_owner_scope as scope

    with tempfile.TemporaryDirectory(
            prefix='nexus-owner-durability-trial-') as directory:
        root = Path(directory)

        def candidate(name):
            parent = root / name
            parent.mkdir()
            path = parent / 'owner.lock'
            identity = scope.owner_directory_identity(parent)
            entry_identity = scope.owner_entry_parent_identity(parent.parent)
            _require(identity is not None and entry_identity is not None,
                'OWNER_DURABILITY_DIRECTORY')
            descriptor, created = scope.open_owner_file(path)
            _require(created is True, 'OWNER_DURABILITY_CREATE')
            return path, identity, entry_identity, descriptor

        original_fsync = scope.os.fsync
        original_open = scope.os.open
        calls = []
        path, identity, entry_identity, descriptor = candidate('success')

        def observe_sync(value):
            calls.append('directory' if stat.S_ISDIR(
                os.fstat(value).st_mode) else 'file')
            return original_fsync(value)

        scope.os.fsync = observe_sync
        try:
            success = scope.prepare_owner_file(
                path, descriptor, True, identity, entry_identity)
        finally:
            os.close(descriptor)
            scope.os.fsync = original_fsync
        expected = (['file'] if os.name == 'nt' else
            ['file', 'directory', 'directory'])
        fresh_marker_file_synced = success and calls == expected

        path, identity, entry_identity, descriptor = candidate('file-failure')
        file_failed = False

        def fail_file_sync(value):
            nonlocal file_failed
            if stat.S_ISREG(os.fstat(value).st_mode):
                file_failed = True
                raise OSError('injected')
            return original_fsync(value)

        scope.os.fsync = fail_file_sync
        try:
            file_sync_uncertainty_denied = (not scope.prepare_owner_file(
                path, descriptor, True, identity, entry_identity) and
                file_failed)
        finally:
            os.close(descriptor)
            scope.os.fsync = original_fsync

        parent_supported = os.name != 'nt'
        parent_sync_uncertainty_denied = None
        wrong_parent_descriptor_denied = None
        parent_entry_sync_uncertainty_denied = None
        wrong_parent_entry_descriptor_denied = None
        if parent_supported:
            path, identity, entry_identity, descriptor = candidate(
                'parent-failure')
            parent_failed = False

            def fail_parent_sync(value):
                nonlocal parent_failed
                if stat.S_ISDIR(os.fstat(value).st_mode):
                    parent_failed = True
                    raise OSError('injected')
                return original_fsync(value)

            scope.os.fsync = fail_parent_sync
            try:
                parent_sync_uncertainty_denied = (
                    not scope.prepare_owner_file(
                        path, descriptor, True, identity, entry_identity) and
                    parent_failed)
            finally:
                os.close(descriptor)
                scope.os.fsync = original_fsync

            foreign = root / 'foreign'
            foreign.mkdir()
            path, identity, entry_identity, descriptor = candidate(
                'wrong-parent')
            substituted = False
            directory_syncs = 0

            def substitute_parent(value, flags, *args, **kwargs):
                nonlocal substituted
                if (not substituted and
                        value == path.parent and
                        flags & getattr(os, 'O_DIRECTORY', 0) and
                        kwargs.get('dir_fd') is None):
                    substituted = True
                    return original_open(foreign, flags, *args, **kwargs)
                return original_open(value, flags, *args, **kwargs)

            def count_parent_sync(value):
                nonlocal directory_syncs
                if stat.S_ISDIR(os.fstat(value).st_mode):
                    directory_syncs += 1
                return original_fsync(value)

            scope.os.open = substitute_parent
            scope.os.fsync = count_parent_sync
            try:
                wrong_parent_descriptor_denied = (
                    not scope.prepare_owner_file(
                        path, descriptor, True, identity, entry_identity) and
                    substituted and directory_syncs == 0)
            finally:
                os.close(descriptor)
                scope.os.open = original_open
                scope.os.fsync = original_fsync

            path, identity, entry_identity, descriptor = candidate(
                'entry-parent-failure')
            directory_syncs = 0

            def fail_entry_parent_sync(value):
                nonlocal directory_syncs
                if stat.S_ISDIR(os.fstat(value).st_mode):
                    directory_syncs += 1
                    if directory_syncs == 2:
                        raise OSError('injected')
                return original_fsync(value)

            scope.os.fsync = fail_entry_parent_sync
            try:
                parent_entry_sync_uncertainty_denied = (
                    not scope.prepare_owner_file(
                        path, descriptor, True, identity, entry_identity) and
                    directory_syncs == 2)
            finally:
                os.close(descriptor)
                scope.os.fsync = original_fsync

            foreign = root / 'foreign-entry-parent'
            foreign.mkdir()
            path, identity, entry_identity, descriptor = candidate(
                'wrong-entry-parent')
            directory_opens = 0
            directory_syncs = 0

            def substitute_entry_parent(value, flags, *args, **kwargs):
                nonlocal directory_opens
                if (value in (path.parent, path.parent.parent) and
                        flags & getattr(os, 'O_DIRECTORY', 0) and
                        kwargs.get('dir_fd') is None):
                    directory_opens += 1
                    if value == path.parent.parent:
                        return original_open(foreign, flags, *args, **kwargs)
                return original_open(value, flags, *args, **kwargs)

            def count_entry_parent_sync(value):
                nonlocal directory_syncs
                if stat.S_ISDIR(os.fstat(value).st_mode):
                    directory_syncs += 1
                return original_fsync(value)

            scope.os.open = substitute_entry_parent
            scope.os.fsync = count_entry_parent_sync
            try:
                wrong_parent_entry_descriptor_denied = (
                    not scope.prepare_owner_file(
                        path, descriptor, True, identity, entry_identity) and
                    directory_opens == 2 and directory_syncs == 1)
            finally:
                os.close(descriptor)
                scope.os.open = original_open
                scope.os.fsync = original_fsync

        inherited_parent = root / 'inherited'
        inherited_parent.mkdir()
        inherited = inherited_parent / 'owner.lock'
        inherited.write_bytes(b'0')
        inherited_identity = scope.owner_directory_identity(inherited_parent)
        inherited_entry_identity = scope.owner_entry_parent_identity(
            inherited_parent.parent)
        descriptor, created = scope.open_owner_file(inherited)
        inherited_syncs = 0

        def count_inherited_sync(value):
            nonlocal inherited_syncs
            inherited_syncs += 1
            return original_fsync(value)

        scope.os.fsync = count_inherited_sync
        try:
            inherited_ok = scope.prepare_owner_file(
                inherited, descriptor, created, inherited_identity,
                inherited_entry_identity)
        finally:
            os.close(descriptor)
            scope.os.fsync = original_fsync
        inherited_expected_syncs = 1 if os.name == 'nt' else 3
        inherited_marker_resynced = (created is False and inherited_ok and
            inherited_syncs == inherited_expected_syncs)

        descriptor_component_nofollow_verified = False
        if parent_supported:
            component_target = root / 'component-target'
            component_entry_parent = component_target / 'entry-parent'
            component_entry_parent.mkdir(parents=True)
            component_published = root / 'component-published'
            component_published.symlink_to(
                component_target, target_is_directory=True)
            descriptor_component_nofollow_verified = (
                scope.owner_entry_parent_identity(
                    component_published / component_entry_parent.name) is None)

        path, identity, entry_identity, descriptor = candidate(
            'preopen-entry-parent')
        try:
            preopen_parent_entry_replacement_denied = (
                not scope.prepare_owner_file(path, descriptor, True, identity,
                    (-1, -1)))
        finally:
            os.close(descriptor)

        ancestor_root = root / 'ancestor-preopen'
        ancestor_entry_parent = ancestor_root / 'entry-parent'
        ancestor_owner_directory = ancestor_entry_parent / 'owner-directory'
        ancestor_owner_directory.mkdir(parents=True)
        ancestor_path = ancestor_owner_directory / 'owner.lock'
        ancestor_identity = scope.owner_directory_identity(
            ancestor_owner_directory)
        ancestor_entry_identity = scope.owner_entry_parent_identity(
            ancestor_entry_parent)
        _require(ancestor_identity is not None and
            ancestor_entry_identity is not None,
            'OWNER_DURABILITY_ANCESTOR_DIRECTORY')
        ancestor_descriptor, ancestor_created = scope.open_owner_file(
            ancestor_path)
        if os.name == 'nt':
            # Native Windows cannot portably rename an opened hierarchy. Use
            # the same retained-chain mismatch without claiming owner-profile
            # or filesystem acceptance.
            ancestor_entry_identity = tuple(
                ((device + 1, inode) if index == 1 else (device, inode))
                for index, (device, inode) in enumerate(
                    ancestor_entry_identity))
        else:
            retired_ancestor_root = root / 'retired-ancestor-preopen'
            os.replace(ancestor_root, retired_ancestor_root)
            ancestor_root.mkdir()
            os.replace(retired_ancestor_root / ancestor_entry_parent.name,
                ancestor_entry_parent)
        try:
            ancestor_chain_replacement_denied = (
                not scope.prepare_owner_file(
                    ancestor_path, ancestor_descriptor, ancestor_created,
                    ancestor_identity, ancestor_entry_identity))
        finally:
            os.close(ancestor_descriptor)

        from nexus.paper_provider_post_budget import PaperProviderPostBudget
        active_scope = root / 'active-entry-parent'
        active_owner_directory = active_scope / 'owner-directory'
        active_owner_directory.mkdir(parents=True)
        active_subject = PaperProviderPostBudget(
            active_owner_directory / 'post.sqlite3')
        active_owner = active_subject.ownership()
        active_owner.__enter__()
        if os.name == 'nt':
            # Windows cannot portably rename this opened hierarchy. Exercise
            # the identical retained-identity refusal without claiming native
            # owner-profile or filesystem acceptance.
            active_owner.entry_parent_identity = (-1, -1)
        else:
            retired_scope = root / 'retired-active-entry-parent'
            os.replace(active_scope, retired_scope)
            active_scope.mkdir()
            os.replace(retired_scope / active_owner_directory.name,
                active_owner_directory)
        active_validate_denied = False
        active_exit_denied = False
        try:
            active_owner.validate()
        except ValueError as error:
            active_validate_denied = (str(error) ==
                'PAPER_PROVIDER_POST_BUDGET_OWNER_FILE_CHANGED')
        try:
            active_owner.__exit__(None, None, None)
        except ValueError as error:
            active_exit_denied = (str(error) ==
                'PAPER_PROVIDER_POST_BUDGET_OWNER_FILE_CHANGED')
        active_parent_entry_replacement_denied = (
            active_validate_denied and active_exit_denied and
            active_owner.fd is None and
            active_owner.entry_parent_identity is None)

    checks = dict(fresh_marker_file_synced=fresh_marker_file_synced,
        file_sync_uncertainty_denied=file_sync_uncertainty_denied,
        inherited_marker_resynced=inherited_marker_resynced,
        preopen_parent_entry_replacement_denied=
            preopen_parent_entry_replacement_denied,
        ancestor_chain_replacement_denied=
            ancestor_chain_replacement_denied,
        active_parent_entry_replacement_denied=
            active_parent_entry_replacement_denied)
    return dict(source='TEMPORARY_LOCAL_OWNER_DURABILITY_FIXTURE',
        passed=all(checks.values()) and
            (not parent_supported or (parent_sync_uncertainty_denied and
                wrong_parent_descriptor_denied and
                parent_entry_sync_uncertainty_denied and
                wrong_parent_entry_descriptor_denied)),
        **checks,
        platform_scope=('POSIX_FILE_AND_DIRECTORY_SYNC' if parent_supported
            else 'WINDOWS_FILE_SYNC_ONLY'),
        parent_directory_sync_supported=parent_supported,
        descriptor_component_nofollow_verified=
            descriptor_component_nofollow_verified,
        parent_sync_uncertainty_denied=parent_sync_uncertainty_denied,
        wrong_parent_descriptor_denied=wrong_parent_descriptor_denied,
        parent_entry_sync_uncertainty_denied=
            parent_entry_sync_uncertainty_denied,
        wrong_parent_entry_descriptor_denied=
            wrong_parent_entry_descriptor_denied,
        native_windows_owner_profile_accepted=False,
        broker_account_accepted=False, release_approved=False,
        limitations=('Disposable local file-sync and POSIX directory-sync '
            'fixture only. POSIX descriptor-relative components reject '
            'symlinks; Windows path snapshots do not prove native reparse-race '
            'safety. No physical power-loss, native Windows profile, broker '
            'account, distributed ownership or release acceptance.'))


def _pacing_trial():
    """Fixed local reservation/cooldown fixture; no HTTP or credential access."""
    from nexus.paper_read_pacing import PaperReadPacing,typed_fixture_report
    account = '01234567-89ab-cdef-0123-456789abcdef'
    def denied(operation, reason):
        try: operation()
        except ValueError as error:
            _require(str(error) == 'PAPER_READ_PACING_' + reason, 'PACING_DENIAL_REASON')
            return True
        raise ValueError('RELEASE_TRIAL_PACING_DENIAL_MISSING')
    with tempfile.TemporaryDirectory(prefix='nexus-pacing-trial-') as directory:
        path = Path(directory)/'pacing.sqlite3'
        gate = PaperReadPacing(path, account)
        token = gate.begin(admission=lambda:1000)
        gate.finish(token, admission=lambda:1000, status_code=200)
        gate = PaperReadPacing(path, account)
        cooldown = denied(lambda:gate.begin(admission=lambda:1059), 'COOLDOWN')
        token = gate.begin(admission=lambda:1060)
        gate.finish(token, admission=lambda:1060, status_code=429, retry_after='120')
        rate_limit = denied(lambda:PaperReadPacing(path,account).begin(admission=lambda:1179), 'COOLDOWN')
        token = gate.begin(admission=lambda:1180)
        gate.finish(token, admission=lambda:1180, status_code=401)
        auth = denied(lambda:PaperReadPacing(path,account).begin(admission=lambda:100000), 'BLOCKED_REVIEW')
        pending = PaperReadPacing(Path(directory)/'pending.sqlite3', account)
        pending.begin(admission=lambda:1000)
        interrupted = denied(lambda:PaperReadPacing(pending.path,account).begin(admission=lambda:100000), 'PENDING_REVIEW')
        owned = PaperReadPacing(Path(directory)/'owned.sqlite3', account)
        with owned.ownership() as owner:
            owned.begin(admission=lambda:1000, ownership=owner)
        snapshot = owned.inspect()
        owned.interrupt(snapshot['pending_token'], expected_head=snapshot['head_sha256'],
            expected_account_id=account, confirm_interrupted=True, admission=lambda:1001)
        interrupted_state = PaperReadPacing(owned.path,account).inspect()
        explicit_review = (interrupted_state['last_outcome'] == 'INTERRUPTED_UNKNOWN' and
            interrupted_state['sessions'] == 1 and interrupted_state['review_required'] is True)
        with owned.ownership() as owner:
            owned.recover_review_block(expected_head=interrupted_state['head_sha256'],
                expected_account_id=account,confirm_block_reviewed=True,
                confirm_uncertainty_preserved=True,admission=lambda:1002,ownership=owner)
        long_wait = denied(lambda:owned.begin(admission=lambda:87400), 'COOLDOWN')
        state = PaperReadPacing(path,account).inspect()
        wal = PaperReadPacing(Path(directory)/'wal.sqlite3', account)
        token = wal.begin(admission=lambda:1000)
        wal.finish(token,admission=lambda:1000,status_code=200)
        db = sqlite3.connect(wal.path)
        try: _require(db.execute('PRAGMA journal_mode=WAL').fetchone()[0]=='wal', 'PACING_WAL_FIXTURE')
        finally: db.close()
        before = {p.name:p.read_bytes() for p in Path(directory).iterdir() if p.is_file()}
        wal_read = denied(wal.inspect,'JOURNAL_MODE_REVIEW_REQUIRED')
        wal_write = denied(lambda:wal.begin(admission=lambda:1060),'JOURNAL_MODE_REVIEW_REQUIRED')
        no_sidecars = before == {p.name:p.read_bytes() for p in Path(directory).iterdir() if p.is_file()}
        from nexus.broker_request_journal import submission_admission_fixture
        submission=submission_admission_fixture()
        from nexus.alpaca_paper_submission import fixture_report as submission_transport_fixture
        submission_transport=submission_transport_fixture()
        from nexus.paper_provider_post_recovery import fixture_report as post_recovery_fixture
        post_recovery=post_recovery_fixture()
        from nexus.paper_provider_post_interruption import fixture_report as post_interruption_fixture
        post_interruption=post_interruption_fixture()
        from nexus.paper_provider_budget_recovery import fixture_report as read_recovery_fixture
        read_recovery=read_recovery_fixture()
        from nexus.paper_read_pacing_recovery import fixture_report as account_recovery_fixture
        account_recovery=account_recovery_fixture()
        from nexus.paper_provider_post_review import fixture_report as post_review_fixture
        post_review=post_review_fixture()
        from nexus.paper_provider_read_review import fixture_report as provider_read_review_fixture
        provider_read_review=provider_read_review_fixture()
        from nexus.paper_read_review import fixture_report as account_read_review_fixture
        account_read_review=account_read_review_fixture()
        from nexus.paper_provider_post_activity_review import fixture_report as post_activity_fixture
        post_activity=post_activity_fixture()
        from nexus.paper_provider_budget_ack_evidence import fixture_report as budget_ack_fixture
        budget_ack=budget_ack_fixture()
        from nexus.paper_recovery_step import fixture_report as recovery_step_fixture
        bounded_step=recovery_step_fixture()
        from nexus.paper_recovery_drill import fixture_report as crash_fixture
        crash=crash_fixture()
        from nexus.owner_acquisition_evidence import (
            fixture_report as owner_acquisition_fixture)
        owner_acquisition=owner_acquisition_fixture()
        from nexus.sqlite_journal_guard import path_fixture_report
        from nexus.alpaca_paper_contract import timestamp_fixture_report
        from nexus.paper_read_pacing import completion_fixture_report
        return dict(read_completion=completion_fixture_report(),snapshot_time=timestamp_fixture_report(),path_preflight=path_fixture_report(),typed_operations=typed_fixture_report(),owner_scope_durability=_owner_scope_durability_trial(),owner_acquisition_cleanup=owner_acquisition,bounded_recovery_crash_drill=crash,bounded_recovery_step=bounded_step,submission_admission=submission,single_attempt_submission_transport=submission_transport,resolved_unknown_post_recovery=post_recovery,replaced_owner_post_interruption=post_interruption,provider_read_budget_recovery=read_recovery,provider_budget_write_acknowledgement=budget_ack,account_read_pacing_recovery=account_recovery,provider_read_history_review=provider_read_review,account_read_history_review=account_read_review,provider_post_history_review=post_review,provider_post_activity_review=post_activity,passed=True, source='FIXED_LOCAL_INJECTED_CLOCK_FIXTURE', completed_sessions=state['sessions'],
            replayed_events=state['events'], cooldown_enforced=cooldown, retry_after_retained=rate_limit,
            authentication_block_retained=auth, pending_read_not_auto_released=interrupted,
            explicit_owned_interruption_retained=explicit_review, interrupted_full_day_cooldown=long_wait,
            wal_read_rejected_before_sqlite=wal_read, wal_write_rejected_before_conversion=wal_write,
            wal_rejection_preserved_files=no_sidecars,
            broker_wide_quota_verified=False, ready_for_routing=False,
            limitations=PACING_LIMITATIONS)


def _inspection_inventory_trial():
    """Actual reader, injected objects/keys only; no provider or vault access."""
    import io
    from nexus.alpaca_paper_inspection import inspect_account
    account = dict(id='01234567-89ab-cdef-0123-456789abcdef',currency='USD',status='ACTIVE',crypto_status='ACTIVE',
        account_blocked=False,trading_blocked=False,trade_suspended_by_user=False,cash='1000',
        non_marginable_buying_power='900',pending_transfer_in='0',pending_transfer_out='0',accrued_fees='0')
    position = dict(symbol='BTCUSD',asset_class='crypto',side='long',qty='2',qty_available='1.9')
    class Response:
        status=200;headers={'Content-Type':'application/json'}
        def __init__(self,url,value): self.url=url;self.body=io.BytesIO(json.dumps(value).encode())
        def geturl(self): return self.url
        def read(self,size): return self.body.read(size)
        def __enter__(self): return self
        def __exit__(self,*args): self.body.close()
    class Opener:
        def __init__(self,a,p): self.values=iter([a,[p],[],dict(a)]);self.requests=0
        def open(self,request,timeout): self.requests+=1;return Response(request.full_url,next(self.values))
    reports=[];requests=0
    for a,p in ((account,position),(dict(account,currency='EUR'),position),(account,dict(position,qty_available=None))):
        opener=Opener(a,p)
        reports.append(inspect_account('fixture_key_only_123','fixture_secret_only_123',confirm_read_only_paper=True,
            expected_account_id=account['id'],opener=opener,wall_clock=lambda:1000,elapsed_clock=lambda:50))
        requests+=opener.requests
    from nexus.portable_paper_observation import loads, validate
    from nexus.alpaca_paper_contract import canonical
    exported = [loads(canonical(r['portable_observation']).encode()) for r in reports]
    tampered = dict(exported[0], manifest_sha256='0'*64)
    tamper_rejected = False
    try: validate(tampered)
    except ValueError: tamper_rejected = True
    from nexus.paper_asset_rules import inspect_rules
    from nexus.paper_read_pacing import PaperReadPacing
    asset=dict(id='11234567-89ab-cdef-0123-456789abcdef',symbol='BTC/USD',**{'class':'crypto'},status='active',tradable=True,fractionable=True,min_order_size='0.0001',min_trade_increment='0.0001',price_increment='1')
    with tempfile.TemporaryDirectory(prefix='nexus-asset-trial-') as directory:
        gate=PaperReadPacing(Path(directory)/'pacing.sqlite3',account['id']);reader=Opener(account,position);reader.values=iter([account,asset,dict(account)])
        asset_report=inspect_rules('fixture_key_only_123','fixture_secret_only_123',expected_account_id=account['id'],confirm_read_only_paper=True,opener=reader,wall_clock=lambda:1000,elapsed_clock=lambda:50,pacing=gate)
        next_reader=Opener(account,position);before=gate.path.read_bytes();asset_cooldown=False
        try:inspect_account('fixture_key_only_123','fixture_secret_only_123',expected_account_id=account['id'],confirm_read_only_paper=True,opener=next_reader,wall_clock=lambda:1000,elapsed_clock=lambda:50,pacing=gate)
        except ValueError:asset_cooldown=next_reader.requests==0 and gate.path.read_bytes()==before
    from nexus.paper_quote_observation import fixture_report as quote_fixture
    from nexus.paper_quote_store import fixture_report as quote_retention_fixture
    from nexus.paper_quote_capture import fixture_report as quote_capture_fixture
    from nexus.paper_quote_bundle import fixture_report as quote_bundle_fixture
    return dict(passed=True,source='INJECTED_PAPER_INVENTORY_READER',btc_quote_observation=quote_fixture(),btc_quote_retention=quote_retention_fixture(),btc_quote_capture=quote_capture_fixture(),btc_quote_bundle=quote_bundle_fixture(),asset_rules_observation=asset_report,asset_get_requests=reader.requests,asset_shared_cooldown_checked=asset_cooldown,get_requests=requests,observations=reports, portable_roundtrips=len(exported), portable_tamper_rejected=tamper_rejected,
        broker_connected=False,live_orders_enabled=False,
        limitations=INSPECTION_LIMITATIONS)



def _request_collection_trial():
    """Release child only: disposable journals plus injected OS/HTTPS seams."""
    import io
    from nexus import paper_credentials as credentials,paper_activity_acceptance_probe as probe
    from nexus.paper_request_activity_acceptance import _fixture
    from nexus.broker_activity_store import _raw
    from nexus.broker_request_journal import BrokerRequestJournal
    account='01234567-89ab-cdef-0123-456789abcdef'
    saved=None;vault_reads=0;gets=0
    class Vault:
        def get_password(self,*args):
            nonlocal vault_reads
            vault_reads+=1;return saved
        def set_password(self,*args):
            nonlocal saved
            saved=args[-1]
    raw_account=dict(id=account,currency='USD',status='ACTIVE',crypto_status='ACTIVE',
        account_blocked=False,trading_blocked=False,trade_suspended_by_user=False,
        cash='1000',non_marginable_buying_power='900',pending_transfer_in='0',pending_transfer_out='0',accrued_fees='0')
    class Response:
        status=200;headers={'Content-Type':'application/json'}
        def __init__(self,url,value):self.url=url;self.body=io.BytesIO(json.dumps(value).encode())
        def geturl(self):return self.url
        def read(self,size):return self.body.read(size)
        def __enter__(self):return self
        def __exit__(self,*args):self.body.close()
    original_vault=credentials._vault;epoch=credentials._epoch;blocked=credentials._blocked
    try:
        credentials._vault=lambda:Vault()
        credentials.install('fixture_key_only_123','fixture_secret_only_123',confirm_store=True)
        with tempfile.TemporaryDirectory(prefix='nexus-request-collection-') as directory:
            root=Path(directory);source=root/'source';source.mkdir();options,activity=_fixture(source)
            rows=[_raw(row) for row in activity.inspect()['normalized_activities']]
            from nexus.alpaca_paper_inspection import URLS
            class Reader:
                def open(self,request,timeout):
                    nonlocal gets
                    _require(request.get_method()=='GET' and request.data is None,'REQUEST_COLLECTION_METHOD')
                    gets+=1
                    return Response(request.full_url,raw_account if request.full_url==URLS[0] else rows)
            dest=root/'collected';args=dict(expected_account_id=account,
                request_journal_path=options['request_journal_path'],expected_request_head=options['expected_request_head'],
                pacing_path=dest/'pacing.sqlite3',activity_store_path=dest/'activity.sqlite3',acceptance_store_path=dest/'acceptance.sqlite3',
                after='2026-10-17T00:00:00Z',until='2026-10-18T00:00:00Z',confirm_read_only_paper=True,
                opener=Reader(),wall_clock=lambda:1792368000,elapsed_clock=lambda:50)
            before=Path(options['request_journal_path']).read_bytes();result=probe.probe(**args)
            request_unchanged=Path(options['request_journal_path']).read_bytes()==before
            status=probe.status(request_journal_path=options['request_journal_path'],
                **{k:args[k] for k in ('expected_account_id','pacing_path','activity_store_path','acceptance_store_path')})
            journal=BrokerRequestJournal(options['request_journal_path'],account)
            plan=journal.lookup_request('nx_accept_fixture')['plan'];plan['payload']['client_order_id']='new_prepared'
            from nexus.alpaca_paper_contract import sha
            plan['payload_sha256']=sha(plan['payload']);journal.prepare(plan)
            after_append=journal.path.read_bytes()
            from nexus.paper_request_activity_acceptance import review as origin_review
            origin_options=dict(expected_account_id=account,request_journal_path=journal.path,
                pacing_path=args['pacing_path'],activity_store_path=args['activity_store_path'],
                acceptance_store_path=args['acceptance_store_path'],
                expected_request_head=journal.recovery()['head_sha256'],
                expected_activity_head=result['local_retention']['after_head_sha256'])
            origin=origin_review(**origin_options)
            expression="""
import json,sys
from nexus import paper_credentials
from nexus.paper_request_activity_acceptance import review
from nexus.paper_activity_acceptance_probe import status
def audit(event,args):
 if event=='socket.connect':raise RuntimeError('NETWORK_DENIED')
def denied():raise RuntimeError('VAULT_DENIED')
sys.addaudithook(audit);paper_credentials._vault=denied
r=review(**json.loads(sys.argv[1]))
o=json.loads(sys.argv[1])
s=status(expected_account_id=o['expected_account_id'],request_journal_path=o['request_journal_path'],
 pacing_path=o['pacing_path'],activity_store_path=o['activity_store_path'],acceptance_store_path=o['acceptance_store_path'])
print(json.dumps({'origins':r['request_origin_bound_transitions'],'prefixes':r['retained_request_origin_prefixes_replayed'],'bound':r['all_retained_request_origins_bound'],'status':s['request_origin_history_verified'],'unchanged':s['request_journal_rechecked_unchanged']}))
"""
            try:
                child=subprocess.run([sys.executable,'-c',expression,json.dumps({k:str(v) for k,v in origin_options.items()})],capture_output=True,text=True,timeout=20)
            except (OSError,subprocess.SubprocessError):
                raise ReleaseTrialError('RELEASE_TRIAL_REQUEST_ORIGIN_RESTART_CHILD') from None
            _require(child.returncode==0,'REQUEST_ORIGIN_RESTART_CHILD')
            cold=json.loads(child.stdout)
            origin_status=probe.status(expected_account_id=account,request_journal_path=journal.path,
                pacing_path=args['pacing_path'],activity_store_path=args['activity_store_path'],
                acceptance_store_path=args['acceptance_store_path'])
            reads_before=vault_reads;gets_before=gets;stale=False
            try:probe.probe(**args)
            except ValueError:stale=vault_reads==reads_before and gets==gets_before
            checks=dict(request_origin_head_persisted=result['order_input']['request_head_persisted_in_acceptance_record'],
                historical_request_prefix_after_append_replayed=origin['all_retained_request_origins_bound'] and origin['retained_request_origin_prefixes_replayed']==1,
                request_status_origin_replayed=status['request_origin_history_verified'] and status['request_journal_rechecked_unchanged'],
                request_status_after_append_replayed=origin_status['request_origin_history_verified'] and origin_status['request_origin_current_head_sha256']==journal.recovery()['head_sha256'],
                fresh_process_origin_replayed=cold==dict(origins=1,prefixes=1,bound=True,status=True,unchanged=True),
                request_status_journal_unchanged=journal.path.read_bytes()==after_append,
                request_head_bound=result['order_input']['request_head_sha256']==options['expected_request_head'] and result['order_input']['request_head_rechecked'],
                original_orders_derived=result['collection']['counts']['order_snapshots']==1,
                two_explicit_fills_retained=result['collection']['counts']['executions']==2,
                acceptance_replayed=status['all_accepted_transitions_replayed'] and status['accepted_transitions']==1,
                accepted_operation_typed=status['all_pacing_operations_typed'],
                accepted_result_receipt_bound=status['all_pacing_result_receipts_bound'],
                request_journal_unchanged=request_unchanged,stale_head_denied_before_vault_and_io=stale,
                manual_order_file_not_created=not list(root.rglob('orders.json')))
            return dict(source='SYNTHETIC_RETAINED_REQUEST_ACTIVITY_COLLECTION_FIXTURE',passed=all(checks.values()),
                **checks,injected_get_requests=gets,actual_provider_access=False,actual_vault_access=False,
                **{flag:False for flag in probe.FLAGS})
    finally:credentials._vault=original_vault;credentials._epoch=epoch;credentials._blocked=blocked


def _execute(profile):
    if profile == 'activity_acceptance':
        from nexus.paper_activity_acceptance_evidence import fixture_report
        return fixture_report()
    if profile == 'reconciliation_acceptance':
        from nexus.paper_reconciliation_acceptance import fixture_report
        from nexus.paper_account_evidence_review import fixture_report as bundle_fixture
        from nexus.paper_account_response_review import fixture_report as account_response_fixture
        from nexus.paper_activity_response_review import fixture_report as activity_response_fixture
        from nexus.paper_response_bundle_review import fixture_report as response_fixture
        from nexus.paper_provider_post_reconciliation_review import fixture_report as post_reconciliation_fixture
        from nexus.paper_provider_post_fee_reference_review import fixture_report as post_fee_fixture
        from nexus.paper_provider_post_known_fee_reserve_review import fixture_report as post_fee_reserve_fixture
        from nexus.paper_transport_uncertainty_matrix import fixture_report as transport_matrix_fixture
        from nexus.alpaca_activity_sse_review import fixture_report as activity_sse_fixture
        from nexus.alpaca_activity_sse_reconnect_review import fixture_report as activity_sse_reconnect_fixture
        from nexus.alpaca_activity_sse_cursor_store import fixture_report as activity_sse_cursor_fixture
        from nexus.alpaca_activity_sse_wire_review import fixture_report as activity_sse_wire_fixture
        from nexus.alpaca_activity_sse_transport import fixture_report as activity_sse_transport_fixture
        from nexus.alpaca_activity_sse_checkpoint import fixture_report as activity_sse_checkpoint_fixture
        from nexus.alpaca_activity_sse_reconnect_budget import fixture_report as activity_sse_reconnect_budget_fixture
        from nexus.paper_activity_sse_acceptance_evidence import (
            failure_fixture_report as activity_sse_failure_fixture,
            fixture_report as activity_sse_acceptance_fixture,
            retry_fixture_report as activity_sse_retry_fixture,
            revoked_retry_fixture_report as activity_sse_revoked_retry_fixture,
            rotated_inflight_fixture_report as
                activity_sse_rotated_inflight_fixture)
        run=lambda code,callback:_fixture_boundary(
            'RECONCILIATION_ACCEPTANCE_'+code+'_FIXTURE',callback)
        result=run('BASE',fixture_report)
        result['account_evidence_bundle']=run('ACCOUNT_EVIDENCE',bundle_fixture)
        result['exact_account_response']=run('ACCOUNT_RESPONSE',account_response_fixture)
        result['exact_activity_response']=run('ACTIVITY_RESPONSE',activity_response_fixture)
        result['exact_response_bundle']=run('RESPONSE_BUNDLE',response_fixture)
        result['provider_post_reconciliation']=run(
            'PROVIDER_POST_RECONCILIATION',post_reconciliation_fixture)
        result['provider_post_fee_references']=run(
            'PROVIDER_POST_FEE_REFERENCE',post_fee_fixture)
        result['provider_post_known_fee_reserve']=run(
            'PROVIDER_POST_KNOWN_FEE_RESERVE',post_fee_reserve_fixture)
        result['transport_uncertainty_matrix']=run(
            'TRANSPORT_MATRIX',transport_matrix_fixture)
        result['supplied_activity_sse_links']=run('ACTIVITY_SSE',activity_sse_fixture)
        result['supplied_activity_sse_reconnect']=run(
            'ACTIVITY_SSE_RECONNECT',activity_sse_reconnect_fixture)
        result['private_activity_sse_cursor_store']=run(
            'ACTIVITY_SSE_CURSOR',activity_sse_cursor_fixture)
        result['supplied_activity_sse_wire_session']=run(
            'ACTIVITY_SSE_WIRE',activity_sse_wire_fixture)
        result['explicit_activity_sse_transport']=run(
            'ACTIVITY_SSE_TRANSPORT',activity_sse_transport_fixture)
        result['explicit_activity_sse_checkpoint']=run(
            'ACTIVITY_SSE_CHECKPOINT',activity_sse_checkpoint_fixture)
        result['explicit_activity_sse_reconnect_budget']=run(
            'ACTIVITY_SSE_RECONNECT_BUDGET',activity_sse_reconnect_budget_fixture)
        result['installed_activity_sse_acceptance']=run(
            'ACTIVITY_SSE_ACCEPTANCE',activity_sse_acceptance_fixture)
        result['installed_activity_sse_failure_recovery']=run(
            'ACTIVITY_SSE_FAILURE_RECOVERY',activity_sse_failure_fixture)
        result['installed_activity_sse_explicit_retry']=run(
            'ACTIVITY_SSE_EXPLICIT_RETRY',activity_sse_retry_fixture)
        result['installed_activity_sse_revoked_retry']=run(
            'ACTIVITY_SSE_REVOKED_RETRY',activity_sse_revoked_retry_fixture)
        result['installed_activity_sse_rotated_inflight']=run(
            'ACTIVITY_SSE_ROTATED_INFLIGHT',activity_sse_rotated_inflight_fixture)
        return result
    if profile == 'encrypted_observation':
        from nexus.encrypted_observation import fixture_report
        return fixture_report()
    if profile == 'open_order_terms':
        from nexus.paper_open_order_terms import fixture_report
        return fixture_report()
    if profile == 'observation_review':
        from nexus.paper_observation_review import fixture_report
        return fixture_report()
    if profile == 'forward':
        from nexus.forward_drill import run
        return run(20)
    if profile == 'operations':
        from nexus.local_advisory_acceptance import fixture_report as advisory_fixture
        from nexus.operation_drill import drill
        from nexus.order_offload import fixture_report as offload_fixture
        result=drill(24);result['order_physical_offload']=offload_fixture()
        result['local_advisory_acceptance']=advisory_fixture();return result
    if profile == 'recovery':
        from nexus.recovery_drill import run
        return run()
    if profile == 'capacity':
        from nexus.durable_benchmark import benchmark
        from nexus.execution_quality import fixture_report
        from nexus.paper_execution_quality_review import fixture_report as paper_quality_fixture
        result=benchmark(30);result['execution_quality']=fixture_report()
        result['paper_execution_quality']=paper_quality_fixture();return result
    if profile == 'http': return _http_trial()
    if profile == 'pacing': return _pacing_trial()
    if profile == 'inspection_inventory': return _inspection_inventory_trial()
    if profile == 'retained_balance':
        from nexus.retained_balance_review import fixture_report
        return fixture_report()
    if profile == 'collection':
        from nexus.activity_collection_evidence import fixture_report
        result=fixture_report();result['request_derived_collection']=_request_collection_trial();return result
    if profile == 'balance':
        from nexus.broker_balance_review import fixture_report
        return fixture_report()
    if profile == 'activity':
        from nexus.broker_activity_review import fixture_report
        from nexus.broker_request_activity_review import fixture_report as link_fixture
        from nexus.paper_request_activity_acceptance import fixture_report as accepted_link_fixture
        result=fixture_report();result['request_activity_link']=link_fixture()
        result['request_activity_acceptance']=accepted_link_fixture();return result
    raise ValueError('RELEASE_TRIAL_UNKNOWN_PROFILE')


def _validate(profile, result):
    _require(profile in PROFILES and isinstance(result, dict), 'RESULT_SHAPE')
    # Each profile has explicit acceptance assertions; process exit 0 alone is insufficient.
    if profile == 'capacity':
        # Preserve focused fixture-validator diagnostics used by the individual
        # quality modules while the complete release profile remains exact.
        from nexus.execution_quality import (CHECKS as QUALITY_CHECKS,FLAGS as QUALITY_FLAGS,
            PUBLIC_FIXTURE_KEYS as QUALITY_KEYS)
        if 'execution_quality' in result:
            quality=result['execution_quality']
            _require(type(quality) is dict and frozenset(quality)==QUALITY_KEYS,
                'EXECUTION_QUALITY_SCHEMA')
            _require(quality['source']=='SYNTHETIC_EXECUTION_QUALITY_FIXTURE' and
                quality['passed'] is True and
                all(quality[k] is True for k in QUALITY_CHECKS),'EXECUTION_QUALITY')
            _require(all(quality[k] is False for k in QUALITY_FLAGS),
                'EXECUTION_QUALITY_AUTHORITY')
        from nexus.paper_execution_quality_review import (CHECKS as PAPER_QUALITY_CHECKS,
            FLAGS as PAPER_QUALITY_FLAGS,PUBLIC_FIXTURE_KEYS as PAPER_QUALITY_KEYS)
        if 'paper_execution_quality' in result:
            paper=result['paper_execution_quality']
            _require(type(paper) is dict and frozenset(paper)==PAPER_QUALITY_KEYS,
                'PAPER_EXECUTION_QUALITY_SCHEMA')
            _require(paper['source']=='SYNTHETIC_ACCEPTED_PAPER_EXECUTION_QUALITY_FIXTURE' and
                paper['passed'] is True and all(paper[k] is True for k in PAPER_QUALITY_CHECKS),
                'PAPER_EXECUTION_QUALITY')
            _require(all(paper[k] is False for k in PAPER_QUALITY_FLAGS),
                'PAPER_EXECUTION_QUALITY_AUTHORITY')
        if frozenset(result) and frozenset(result)<=frozenset((
                'execution_quality','paper_execution_quality')):
            return
        from nexus.durable_benchmark import (LATENCY_KEYS,LIMITATIONS as CAPACITY_LIMITATIONS,
            PUBLIC_KEYS as CAPACITY_KEYS,RECOVERY_KEYS,TREATMENT_KEYS)
        from nexus.durable_burst import (LIMITATIONS as BURST_LIMITATIONS,
            PUBLIC_KEYS as BURST_KEYS,TIMING_ATTESTATION_KEYS)
        from nexus.execution_capacity import (CONTROL_RESERVE,
            PUBLIC_KEYS as DURABLE_CAPACITY_KEYS)
        _require(type(result) is dict and frozenset(result)==
            CAPACITY_KEYS|frozenset(('execution_quality','paper_execution_quality')),
            'CAPACITY_PROFILE_SCHEMA')
        _require(result['mode']=='OFFLINE_DURABLE_GATEWAY_BENCHMARK' and
            result['simulation_only'] is True and
            result['isolated_temporary_storage'] is True and
            result['live_orders_enabled'] is False and
            result['application_accounts_changed'] is False and
            type(result['target_market_moves_per_second']) is int and
            result['target_market_moves_per_second']==30 and
            result['target_validated'] is False and
            result['limitations']==CAPACITY_LIMITATIONS,
            'CAPACITY_PROFILE_SCOPE')
        def latency(value):
            return (type(value) is dict and frozenset(value)==LATENCY_KEYS and
                all(type(value[key]) is float and math.isfinite(value[key]) and value[key]>=0
                    for key in LATENCY_KEYS) and
                value['p50_ms']<=value['p95_ms']<=value['p99_ms'])
        treatments=result['treatments']
        _require(type(treatments) is list and len(treatments)==4 and
            all(type(item) is dict and frozenset(item)==TREATMENT_KEYS for item in treatments),
            'CAPACITY_TREATMENT_SCHEMA')
        expected=(('GATEWAY_ONLY',False,False,False,False,0,241,0),
            ('GATEWAY_ONLY',True,False,False,True,192,0,49),
            ('LINKED_LEDGER_AND_TIER',False,True,True,False,0,242,0),
            ('LINKED_LEDGER_AND_TIER',True,True,True,True,192,0,50))
        for item,(scope,checkpoints,linked,tier,cache,sequence,prefix,tail) in zip(treatments,expected):
            _require(item['scope']==scope and item['checkpoints_enabled'] is checkpoints and
                item['portfolio_linked'] is linked and item['tier_checks_included'] is tier and
                item['accounting_consistent'] is True and
                type(item['cycles']) is int and item['cycles']==30 and
                type(item['durable_commands']) is int and item['durable_commands']==240 and
                type(item['broker_orders']) is int and item['broker_orders']==0,
                'CAPACITY_TREATMENT_SCOPE')
            _require(latency(item['commit_return_latency']) and
                all(type(item[key]) is float and math.isfinite(item[key]) and item[key]>=0
                    for key in ('elapsed_seconds','commands_per_second','cold_recovery_ms','warm_recovery_ms')) and
                item['elapsed_seconds']>0 and item['commands_per_second']>0,
                'CAPACITY_TREATMENT_TIMING')
            recovery=item['recovery_diagnostics']
            _require(type(recovery) is dict and frozenset(recovery)==RECOVERY_KEYS and
                recovery['cache_hit'] is cache and
                all(type(recovery[key]) is int for key in
                    ('checkpoint_sequence','prefix_replayed','tail_replayed')) and
                (recovery['checkpoint_sequence'],recovery['prefix_replayed'],
                    recovery['tail_replayed'])==(sequence,prefix,tail),
                'CAPACITY_RECOVERY_SCOPE')
        for name,atomic in (('burst_treatment',False),('atomic_burst_treatment',True)):
            burst=result[name]
            _require(type(burst) is dict and frozenset(burst)==BURST_KEYS,
                'CAPACITY_BURST_SCHEMA')
            _require(burst['scope']=='TEMPORARY_LINKED_LEDGER_FIXTURE_BURST' and
                burst['atomic_order_transactions'] is atomic and
                burst['accounting_consistent'] is burst['halted'] is True and
                burst['capacity_bounds_verified'] is True and
                burst['application_accounts_changed'] is burst['target_validated'] is False and
                burst['limitations']==BURST_LIMITATIONS,
                'CAPACITY_BURST_SCOPE')
            counts=dict(offered=30,queue_capacity=8,admitted=8,overflow_rejections=22,
                duplicate_rejections=1,broker_orders=0)
            _require(all(type(burst[key]) is int and burst[key]==value
                for key,value in counts.items()) and
                all(type(burst[key]) is int and burst[key]>=0 for key in
                    ('completed_roundtrips','expired_before_execution','halt_flushed',
                     'duplicate_fill_replays','durable_commands')) and
                burst['completed_roundtrips']+burst['expired_before_execution']+
                    burst['halt_flushed']==burst['admitted'] and
                burst['duplicate_fill_replays']==2*burst['completed_roundtrips'] and
                burst['durable_commands']==3+8*burst['completed_roundtrips'] and
                type(burst['queue_age_limit_ms']) is float and
                burst['queue_age_limit_ms']==250.0,
                'CAPACITY_BURST_COUNTS')
            capacity=burst['durable_capacity']
            _require(type(capacity) is dict and frozenset(capacity)==DURABLE_CAPACITY_KEYS,
                'CAPACITY_BURST_RESERVE_SCHEMA')
            _require(capacity['read_only'] is True and
                capacity['command_count']==capacity['retained_commands']==burst['durable_commands'] and
                capacity['intent_count']==2*burst['completed_roundtrips'] and
                capacity['ordinary_commands_remaining']+capacity['command_count']==
                    capacity['ordinary_command_limit'] and
                capacity['total_commands_remaining']+capacity['command_count']==
                    capacity['command_limit'] and
                capacity['intents_remaining']+capacity['intent_count']==capacity['intent_limit'] and
                capacity['ordinary_intent_limit']==capacity['intent_limit']-1 and
                capacity['ordinary_intents_remaining']+capacity['intent_count']==
                    capacity['ordinary_intent_limit'] and
                capacity['exit_intent_reserve_active'] is True and
                capacity['exit_intents_remaining']==1 and
                capacity['control_commands_reserved']==CONTROL_RESERVE and
                capacity['new_intents_allowed'] is capacity['lifecycle_intake_allowed'] is False and
                capacity['reasons']==['EMERGENCY_HALT_ACTIVE'] and
                capacity['automatic_archival_available'] is capacity['history_deleted'] is False,
                'CAPACITY_BURST_RESERVE_BOUNDS')
            _require(all(latency(burst[key]) for key in ('queue_wait_latency',
                    'durable_roundtrip_latency','admitted_to_completion_latency')) and
                type(burst['cold_recovery_ms']) is float and
                math.isfinite(burst['cold_recovery_ms']) and burst['cold_recovery_ms']>=0,
                'CAPACITY_BURST_TIMING')
            timing=burst['timing_attestation']
            _require(type(timing) is dict and frozenset(timing)==TIMING_ATTESTATION_KEYS and
                timing['scope']=='PROCESS_LOCAL_BOUNDED_BURST_WINDOW' and
                type(timing['clock_samples']) is int and
                timing['clock_samples']==2+timing['dequeued_outcomes']+
                    timing['completed_outcomes'] and
                type(timing['window_elapsed_ms']) is float and
                math.isfinite(timing['window_elapsed_ms']) and timing['window_elapsed_ms']>=0 and
                all(type(timing[key]) is int and timing[key]>=0 for key in
                    ('queue_wait_sample_count','durable_roundtrip_sample_count',
                     'admitted_to_completion_sample_count','dequeued_outcomes',
                     'completed_outcomes','expired_outcomes','flushed_outcomes')) and
                timing['queue_wait_sample_count']==timing['dequeued_outcomes']==
                    burst['completed_roundtrips']+burst['expired_before_execution'] and
                timing['durable_roundtrip_sample_count']==
                    timing['admitted_to_completion_sample_count']==
                    timing['completed_outcomes']==burst['completed_roundtrips'] and
                timing['expired_outcomes']==burst['expired_before_execution'] and
                timing['flushed_outcomes']==burst['halt_flushed'] and
                timing['dequeued_outcomes']+timing['flushed_outcomes']==burst['admitted'] and
                all(timing[key] is True for key in ('outcome_partition_verified',
                    'finite_nonnegative_samples','monotonic_sequence_verified',
                    'emergency_halt_in_window')) and
                timing['market_or_broker_latency'] is timing['throughput_claimed'] is False,
                'CAPACITY_BURST_TIMING_ATTESTATION')
    elif profile != 'forward': _require(result.get('passed') is True, 'PROFILE_FAILED')
    if profile == 'http':
        from nexus.authority_inventory import (AUTHORITY_FLAGS,
            AUTHORITY_PUBLIC_KEYS, AUTHORITIES, EXTERNAL_TRANSPORT_BOUNDARIES,
            EXTERNAL_TRANSPORT_BOUNDARY_PUBLIC_KEYS, MUTATING_ROUTE_PUBLIC_KEYS,
            MUTATING_ROUTES, REPORT_PUBLIC_KEYS)
        from tools.packaged_paper_tools_smoke import CHECKS as PAPER_TOOL_CHECKS
        from nexus.emergency_cut_tool import (
            CLI_PROCESS_CONTROL_AUTHORITY_FLAGS,
            CLI_PROCESS_CONTROL_CHECKS,
            CLI_PROCESS_CONTROL_PUBLIC_KEYS,
            FINAL_CROSS_CHECK_AUTHORITY_FLAGS,FINAL_CROSS_CHECK_CHECKS,
            FINAL_CROSS_CHECK_PUBLIC_KEYS)
        tools=result['paper_tools_source']
        native_windows_required=tools['host_os']=='WINDOWS_NT'
        _require(tools['mode']=='PACKAGED_PAPER_OPERATOR_TOOLS_SMOKE' and tools['passed'] is True and
            tools['host_os'] in ('WINDOWS_NT','NON_WINDOWS') and
            tools['tool_invocations']==36+int(native_windows_required) and
            tools['native_windows_storage_fault_checked'] is native_windows_required and
            all(tools[k] is True for k in PAPER_TOOL_CHECKS),'HTTP_PAPER_TOOLS')
        _require(all(tools[k] is False for k in ('provider_reads_requested','credential_reads_requested','live_orders_enabled','money_movement_enabled','release_approved','native_windows_acceptance')),'HTTP_PAPER_TOOLS_AUTHORITY')
        emergency_cli=result['emergency_cli_process_control']
        _require(type(emergency_cli) is dict and
            frozenset(emergency_cli)==CLI_PROCESS_CONTROL_PUBLIC_KEYS and
            emergency_cli['source']==
                'TEMPORARY_EMERGENCY_CLI_PROCESS_CONTROL_FIXTURE' and
            emergency_cli['passed'] is True and
            all(emergency_cli[key] is True
                for key in CLI_PROCESS_CONTROL_CHECKS),
            'HTTP_EMERGENCY_CLI_PROCESS_CONTROL')
        native_groups=hasattr(builtins,'BaseExceptionGroup')
        _require(
            emergency_cli['process_control_groups_supported'] is native_groups and
            emergency_cli[
                'emergency_cli_process_control_group_failed_closed'] is
                    native_groups and
            emergency_cli[
                'launcher_process_control_group_failed_closed'] is
                    native_groups,
            'HTTP_EMERGENCY_CLI_PROCESS_CONTROL')
        _require(all(emergency_cli[key] is False
            for key in CLI_PROCESS_CONTROL_AUTHORITY_FLAGS),
            'HTTP_EMERGENCY_CLI_AUTHORITY')
        emergency_final=result['emergency_final_cross_check']
        _require(type(emergency_final) is dict and
            frozenset(emergency_final)==FINAL_CROSS_CHECK_PUBLIC_KEYS and
            emergency_final['source']==
                'TEMPORARY_EMERGENCY_FINAL_CROSS_CHECK_FIXTURE' and
            emergency_final['passed'] is True and
            all(emergency_final[key] is True
                for key in FINAL_CROSS_CHECK_CHECKS),
            'HTTP_EMERGENCY_FINAL_CROSS_CHECK')
        _require(all(emergency_final[key] is False
            for key in FINAL_CROSS_CHECK_AUTHORITY_FLAGS),
            'HTTP_EMERGENCY_FINAL_CROSS_CHECK_AUTHORITY')
        _require(result['progress_estimate_scope_checked'] is True,'HTTP_PROGRESS_ASSESSMENT')
        _require(result['strict_http_response_admission'] is True,
            'HTTP_RESPONSE_ADMISSION')
        authority=result['authority_inventory']
        _require(type(authority) is dict and
            frozenset(authority)==REPORT_PUBLIC_KEYS and
            authority['mode']=='READ_ONLY_SOURCE_DECLARED_ADMISSION_AUTHORITY_INVENTORY' and
            authority['read_only'] is True and
            authority['route_bindings_verified'] is True and
            authority['source_declaration_complete'] is True and
            authority['authority_count']==len(AUTHORITIES) and
            authority['authority_ids']==[row['id'] for row in AUTHORITIES] and
            authority['mutating_route_count']==len(MUTATING_ROUTES)==56 and
            authority['external_transport_boundaries_verified'] is True and
            authority['external_transport_boundary_count']==len(EXTERNAL_TRANSPORT_BOUNDARIES)==2 and
            authority['runtime_engagement_default']=='OFF' and
            authority['external_ai_default']=='OFF',
            'HTTP_AUTHORITY_INVENTORY_SCHEMA')
        expected_authorities=[]
        for declaration in AUTHORITIES:
            row=dict(declaration)
            row['routes']=[dict(method=method,path=path)
                for method,path in declaration['routes']]
            row['gates']=list(declaration['gates'])
            row.update({flag:False for flag in AUTHORITY_FLAGS})
            row['learned_policy_promotion']=False
            expected_authorities.append(row)
        _require(type(authority['authorities']) is list and
            authority['authorities']==expected_authorities and
            all(type(row) is dict and frozenset(row)==AUTHORITY_PUBLIC_KEYS
                and row['automatic_start'] is expected['automatic_start']
                and row['automatic_resume'] is expected['automatic_resume']
                and row['learned_policy_promotion'] is
                    expected['learned_policy_promotion']
                and row['reducing_exit_available_during_cut'] is
                    expected['reducing_exit_available_during_cut']
                and all(row[flag] is expected[flag] for flag in AUTHORITY_FLAGS)
                for row,expected in zip(
                    authority['authorities'],expected_authorities)),
            'HTTP_AUTHORITY_DECLARATIONS')
        expected_mutating=[dict(method=method,path=path,
            authority_class=authority_class,capability=capability)
            for method,path,authority_class,capability in MUTATING_ROUTES]
        _require(type(authority['mutating_routes']) is list and
            authority['mutating_routes']==expected_mutating and
            all(type(row) is dict and
                frozenset(row)==MUTATING_ROUTE_PUBLIC_KEYS
                for row in authority['mutating_routes']),
            'HTTP_AUTHORITY_MUTATING_ROUTES')
        expected_external=[{**row,**{flag:False for flag in AUTHORITY_FLAGS}}
            for row in EXTERNAL_TRANSPORT_BOUNDARIES]
        _require(type(authority['external_transport_boundaries']) is list and
            authority['external_transport_boundaries']==expected_external and
            all(type(row) is dict and
                frozenset(row)==EXTERNAL_TRANSPORT_BOUNDARY_PUBLIC_KEYS and
                row['explicit_confirmation_required'] is True and
                row['automatic_start'] is row['automatic_resume'] is False and
                all(row[flag] is False for flag in AUTHORITY_FLAGS)
                for row in authority['external_transport_boundaries']),
            'HTTP_AUTHORITY_EXTERNAL_TRANSPORTS')
        _require(all(authority[key] is False for key in (
                'broker_order_route_present','bank_transfer_route_present',
                'cloud_control_route_present','bank_transfer_transport_present',
                'cloud_control_transport_present','automatic_resume_present',
                'learned_policy_promotion_present',*AUTHORITY_FLAGS)),
            'HTTP_AUTHORITY_DENIALS')
        _require(authority['broker_order_transport_present'] is True and
            authority['ai_advisory_transport_present'] is True,
            'HTTP_AUTHORITY_EXTERNAL_TRANSPORTS')
        derivative_sources=result['derivative_source_status']
        _require(type(derivative_sources) is dict and
            frozenset(derivative_sources)==DERIVATIVE_SOURCE_STATUS_KEYS and
            type(derivative_sources['sources']) is list and
            len(derivative_sources['sources'])==len(DERIVATIVE_SOURCE_ROWS) and
            all(type(row) is dict and
                frozenset(row)==DERIVATIVE_SOURCE_ROW_KEYS
                for row in derivative_sources['sources']),
            'HTTP_DERIVATIVE_SOURCE_STATUS_SCHEMA')
        expected_source_rows=[dict(source=source,family=family,
            status='UNAVAILABLE',freshness='UNAVAILABLE',last_observed_at=None,
            cadence=cadence,provenance_url=url,limitations=limitations)
            for source,family,cadence,url,limitations in DERIVATIVE_SOURCE_ROWS]
        _require(derivative_sources['mode']==
                'READ_ONLY_DERIVATIVE_EVENT_SOURCE_STATUS' and
            derivative_sources['sources']==expected_source_rows and
            [row['source'] for row in derivative_sources['sources']]==
                list(DERIVATIVE_SOURCE_IDS) and
            derivative_sources['continuous_feed'] is False and
            type(derivative_sources['provider_requests_performed']) is int and
            derivative_sources['provider_requests_performed']==0 and
            derivative_sources[
                'development_cadence_is_production_feed_cadence'] is False and
            derivative_sources['notice']==DERIVATIVE_SOURCE_NOTICE,
            'HTTP_DERIVATIVE_SOURCE_STATUS_SCOPE')
        _require(all(derivative_sources[key] is False
            for key in DERIVATIVE_AUTHORITY_FLAGS),
            'HTTP_DERIVATIVE_SOURCE_STATUS_AUTHORITY')
        derivative_council=result['derivative_council_receipt']
        _require(type(derivative_council) is dict and
            frozenset(derivative_council)==DERIVATIVE_COUNCIL_RECEIPT_KEYS and
            derivative_council['schema']==
                'nexus.derivative-event-council-receipt.v1' and
            derivative_council['mode']=='DERIVATIVE_EVENT_COUNCIL_REVIEW' and
            derivative_council['status']=='VALIDATED_RESEARCH_ONLY' and
            derivative_council['reasons']==[] and
            type(derivative_council['source_count']) is int and
            derivative_council['source_count']==2 and
            derivative_council['source_ids']==
                ['KALSHI_PUBLIC','POLYMARKET_PUBLIC'] and
            type(derivative_council['observation_count']) is int and
            derivative_council['observation_count']==2 and
            derivative_council['reviewed_at']=='2026-12-10T20:00:00Z' and
            derivative_council['confidence']=='0.62' and
            derivative_council['evidence_sha256']==
                DERIVATIVE_COUNCIL_EVIDENCE_SHA256 and
            derivative_council['validated_research_signal'] is True and
            derivative_council['price_is_calibrated_probability'] is False and
            derivative_council[
                'historical_result_is_future_profit_prediction'] is False and
            derivative_council['limitations']==DERIVATIVE_COUNCIL_LIMITATIONS,
            'HTTP_DERIVATIVE_COUNCIL_RECEIPT')
        _require(all(derivative_council[key] is False
            for key in DERIVATIVE_AUTHORITY_FLAGS),
            'HTTP_DERIVATIVE_COUNCIL_AUTHORITY')
        derivative_scope_denial=result['derivative_council_scope_denial']
        _require(type(derivative_scope_denial) is dict and
            frozenset(derivative_scope_denial)==
                DERIVATIVE_COUNCIL_RECEIPT_KEYS and
            derivative_scope_denial['schema']==
                'nexus.derivative-event-council-receipt.v1' and
            derivative_scope_denial['mode']==
                'DERIVATIVE_EVENT_COUNCIL_REVIEW' and
            derivative_scope_denial['status']=='REVIEW_REQUIRED' and
            derivative_scope_denial['reasons']==
                ['OBSERVATION_SCOPE_MISMATCH'] and
            derivative_scope_denial['source_count']==2 and
            derivative_scope_denial['source_ids']==
                ['KALSHI_PUBLIC','POLYMARKET_PUBLIC'] and
            derivative_scope_denial['observation_count']==2 and
            derivative_scope_denial['reviewed_at']==
                '2026-12-10T20:00:00Z' and
            derivative_scope_denial['confidence']=='0.62' and
            derivative_scope_denial['evidence_sha256'] is None and
            derivative_scope_denial['validated_research_signal'] is False and
            derivative_scope_denial['price_is_calibrated_probability'] is
                False and
            derivative_scope_denial[
                'historical_result_is_future_profit_prediction'] is False and
            derivative_scope_denial['limitations']==
                DERIVATIVE_COUNCIL_LIMITATIONS,
            'HTTP_DERIVATIVE_SCOPE_DENIAL')
        _require(all(derivative_scope_denial[key] is False
            for key in DERIVATIVE_AUTHORITY_FLAGS),
            'HTTP_DERIVATIVE_SCOPE_DENIAL_AUTHORITY')
        derivative_contradiction_denial = (
            result['derivative_council_contradiction_denial'])
        _require(type(derivative_contradiction_denial) is dict and
            frozenset(derivative_contradiction_denial)==
                DERIVATIVE_COUNCIL_RECEIPT_KEYS and
            derivative_contradiction_denial['schema']==
                'nexus.derivative-event-council-receipt.v1' and
            derivative_contradiction_denial['mode']==
                'DERIVATIVE_EVENT_COUNCIL_REVIEW' and
            derivative_contradiction_denial['status']=='REVIEW_REQUIRED' and
            derivative_contradiction_denial['reasons']==
                ['CONTRADICTORY_QUOTE_INTERVALS'] and
            derivative_contradiction_denial['source_count']==2 and
            derivative_contradiction_denial['source_ids']==
                ['KALSHI_PUBLIC','POLYMARKET_PUBLIC'] and
            derivative_contradiction_denial['observation_count']==2 and
            derivative_contradiction_denial['reviewed_at']==
                '2026-12-10T20:00:00Z' and
            derivative_contradiction_denial['confidence']=='0.62' and
            derivative_contradiction_denial['evidence_sha256'] is None and
            derivative_contradiction_denial[
                'validated_research_signal'] is False and
            derivative_contradiction_denial[
                'price_is_calibrated_probability'] is False and
            derivative_contradiction_denial[
                'historical_result_is_future_profit_prediction'] is False and
            derivative_contradiction_denial['limitations']==
                DERIVATIVE_COUNCIL_LIMITATIONS,
            'HTTP_DERIVATIVE_CONTRADICTION_DENIAL')
        _require(all(derivative_contradiction_denial[key] is False
            for key in DERIVATIVE_AUTHORITY_FLAGS),
            'HTTP_DERIVATIVE_CONTRADICTION_DENIAL_AUTHORITY')
        derivative_replay_denial=result['derivative_replay_stale_denial']
        _require(type(derivative_replay_denial) is dict and
            frozenset(derivative_replay_denial)==
                DERIVATIVE_REPLAY_REVIEW_KEYS and
            derivative_replay_denial['mode']==
                'DERIVATIVE_EVENT_OFFLINE_REPLAY_REVIEW' and
            derivative_replay_denial['status']=='REJECTED' and
            derivative_replay_denial['reasons']==
                ['UNACCEPTED_OBSERVATION'] and
            derivative_replay_denial['split_at']==
                '2026-12-10T20:00:00Z' and
            derivative_replay_denial['reviewed_at']==
                '2026-12-10T20:05:00Z' and
            derivative_replay_denial['split_basis']=='INGESTED_AT' and
            derivative_replay_denial['observation_count']==3 and
            derivative_replay_denial['training_count']==1 and
            derivative_replay_denial['evaluation_count']==2 and
            derivative_replay_denial['source_count']==1 and
            derivative_replay_denial['earliest_quote_at']==
                '2026-12-10T19:58:00Z' and
            derivative_replay_denial['latest_quote_at']==
                '2026-12-10T20:04:00Z' and
            derivative_replay_denial['dataset_sha256'] is None and
            derivative_replay_denial[
                'accepted_for_research_replay'] is False and
            derivative_replay_denial['validated_research_signal'] is False and
            derivative_replay_denial['provider_requests_performed']==0 and
            derivative_replay_denial['continuous_feed'] is False and
            derivative_replay_denial['price_is_calibrated_probability'] is
                False and
            derivative_replay_denial[
                'historical_result_is_future_profit_prediction'] is False and
            derivative_replay_denial['limitations']==
                DERIVATIVE_REPLAY_LIMITATIONS,
            'HTTP_DERIVATIVE_REPLAY_STALE_DENIAL')
        _require(all(derivative_replay_denial[key] is False
            for key in DERIVATIVE_AUTHORITY_FLAGS),
            'HTTP_DERIVATIVE_REPLAY_STALE_DENIAL_AUTHORITY')
        derivative_revision_denial=(
            result['derivative_replay_revision_denial'])
        _require(type(derivative_revision_denial) is dict and
            frozenset(derivative_revision_denial)==
                DERIVATIVE_REPLAY_REVIEW_KEYS and
            derivative_revision_denial['mode']==
                'DERIVATIVE_EVENT_OFFLINE_REPLAY_REVIEW' and
            derivative_revision_denial['status']=='REJECTED' and
            derivative_revision_denial['reasons']==
                ['INVALID_REVISION_SEQUENCE'] and
            derivative_revision_denial['split_at']==
                '2026-12-10T20:00:00Z' and
            derivative_revision_denial['reviewed_at']==
                '2026-12-10T20:05:00Z' and
            derivative_revision_denial['split_basis']=='INGESTED_AT' and
            derivative_revision_denial['observation_count']==5 and
            derivative_revision_denial['training_count']==2 and
            derivative_revision_denial['evaluation_count']==3 and
            derivative_revision_denial['source_count']==1 and
            derivative_revision_denial['earliest_quote_at']==
                '2026-12-10T19:55:00Z' and
            derivative_revision_denial['latest_quote_at']==
                '2026-12-10T20:04:00Z' and
            derivative_revision_denial['dataset_sha256'] is None and
            derivative_revision_denial[
                'accepted_for_research_replay'] is False and
            derivative_revision_denial['validated_research_signal'] is False and
            derivative_revision_denial['provider_requests_performed']==0 and
            derivative_revision_denial['continuous_feed'] is False and
            derivative_revision_denial['price_is_calibrated_probability'] is
                False and
            derivative_revision_denial[
                'historical_result_is_future_profit_prediction'] is False and
            derivative_revision_denial['limitations']==
                DERIVATIVE_REPLAY_LIMITATIONS,
            'HTTP_DERIVATIVE_REPLAY_REVISION_DENIAL')
        _require(all(derivative_revision_denial[key] is False
            for key in DERIVATIVE_AUTHORITY_FLAGS),
            'HTTP_DERIVATIVE_REPLAY_REVISION_DENIAL_AUTHORITY')
        derivative_missing_initial_denial=(
            result['derivative_replay_missing_initial_denial'])
        _require(type(derivative_missing_initial_denial) is dict and
            frozenset(derivative_missing_initial_denial)==
                DERIVATIVE_REPLAY_REVIEW_KEYS and
            derivative_missing_initial_denial['mode']==
                'DERIVATIVE_EVENT_OFFLINE_REPLAY_REVIEW' and
            derivative_missing_initial_denial['status']=='REJECTED' and
            derivative_missing_initial_denial['reasons']==
                ['INVALID_REVISION_SEQUENCE'] and
            derivative_missing_initial_denial['split_at']==
                '2026-12-10T20:00:00Z' and
            derivative_missing_initial_denial['reviewed_at']==
                '2026-12-10T20:05:00Z' and
            derivative_missing_initial_denial['split_basis']==
                'INGESTED_AT' and
            type(derivative_missing_initial_denial[
                'observation_count']) is int and
            derivative_missing_initial_denial['observation_count']==4 and
            type(derivative_missing_initial_denial[
                'training_count']) is int and
            derivative_missing_initial_denial['training_count']==2 and
            type(derivative_missing_initial_denial[
                'evaluation_count']) is int and
            derivative_missing_initial_denial['evaluation_count']==2 and
            type(derivative_missing_initial_denial['source_count']) is int and
            derivative_missing_initial_denial['source_count']==1 and
            derivative_missing_initial_denial['earliest_quote_at']==
                '2026-12-10T19:55:00Z' and
            derivative_missing_initial_denial['latest_quote_at']==
                '2026-12-10T20:04:00Z' and
            derivative_missing_initial_denial['dataset_sha256'] is None and
            derivative_missing_initial_denial[
                'accepted_for_research_replay'] is False and
            derivative_missing_initial_denial[
                'validated_research_signal'] is False and
            type(derivative_missing_initial_denial[
                'provider_requests_performed']) is int and
            derivative_missing_initial_denial[
                'provider_requests_performed']==0 and
            derivative_missing_initial_denial['continuous_feed'] is False and
            derivative_missing_initial_denial[
                'price_is_calibrated_probability'] is False and
            derivative_missing_initial_denial[
                'historical_result_is_future_profit_prediction'] is False and
            derivative_missing_initial_denial['limitations']==
                DERIVATIVE_REPLAY_LIMITATIONS,
            'HTTP_DERIVATIVE_REPLAY_MISSING_INITIAL_DENIAL')
        _require(all(derivative_missing_initial_denial[key] is False
            for key in DERIVATIVE_AUTHORITY_FLAGS),
            'HTTP_DERIVATIVE_REPLAY_MISSING_INITIAL_DENIAL_AUTHORITY')
        derivative_verification=result['derivative_council_verification']
        _require(type(derivative_verification) is dict and
            frozenset(derivative_verification)==
                DERIVATIVE_COUNCIL_VERIFICATION_KEYS and
            derivative_verification['schema']==
                'nexus.derivative-event-council-verification.v1' and
            derivative_verification['mode']==
                'DERIVATIVE_EVENT_COUNCIL_RECEIPT_VERIFICATION' and
            derivative_verification['status']=='VERIFIED_RESEARCH_ONLY' and
            derivative_verification['reasons']==[] and
            derivative_verification['council_receipt_verified'] is True and
            derivative_verification['evidence_sha256']==
                DERIVATIVE_COUNCIL_EVIDENCE_SHA256 and
            derivative_verification['receipt_sha256']==
                DERIVATIVE_COUNCIL_RECEIPT_SHA256 and
            derivative_verification['validated_research_signal'] is True and
            derivative_verification['limitations']==
                DERIVATIVE_VERIFICATION_LIMITATIONS,
            'HTTP_DERIVATIVE_COUNCIL_VERIFICATION')
        _require(all(derivative_verification[key] is False
            for key in DERIVATIVE_AUTHORITY_FLAGS),
            'HTTP_DERIVATIVE_VERIFICATION_AUTHORITY')
        _require(result['trial_readiness_passive_read'] is True and
            result['trial_readiness_owner_quiescence_checked'] is True and
            result['trial_readiness_exchange_admission_capacity_checked'] is True,
            'HTTP_TRIAL_READINESS_READ')
        _validate_trial_readiness_halt_capacity_consistency(
            result['trial_readiness_halt_capacity_consistency'])
        _require(result['found_markets_passive_read'] is True and result['found_markets_shared_budget_scope_checked'] is True,'HTTP_FOUND_MARKETS_READ')
        _require(result['read_only_preflight_preserved_stopped_gate'] is True,'HTTP_PREFLIGHT_GATE')
        _require(all(result['first_run_defaults'][key] is True for key in FIRST_RUN_HTTP_CHECKS),'HTTP_FIRST_RUN_DEFAULTS')
        _require(result['passive_forward_reads_preserved_missing_storage'] is True,'HTTP_PASSIVE_FORWARD')
        _require(result['transport'] == 'REAL_LOOPBACK_TCP_HTTP' and result['graceful_shutdown'] is True
                 and result['startup_engine_stopped'] is True and
                 result['private_lifecycle_stop_worker'] is True and
                 result['lifecycle_stop_scope'] ==
                    'DEDICATED_APPLICATION_LIFECYCLE_WORKER',
                 'HTTP_LIFECYCLE')
        _require(result['shutdown_fence_order'] == list(APPLICATION_STOP_FENCE_ORDER),
            'HTTP_STOP_FENCE')
        _require(result['external_connections'] == result['credential_operations'] == result['startup_data_files'] == 0, 'HTTP_SIDE_EFFECTS')
        _require(all(result[k] is True for k in ('untrusted_host_rejected','cross_origin_rejected','api_no_store')) and result['proxy_headers_trusted'] is False,'HTTP_BOUNDARY_POLICY')
        paper = result['paper_pacing']
        _require(all(paper[k] is True for k in PAPER_HTTP_CHECKS), 'HTTP_PAPER_FENCES')
        _require(type(paper['injected_get_requests']) is int and paper['injected_get_requests'] == 5 and
            paper['scope'] == 'REAL_LOOPBACK_HTTP_INJECTED_VAULT_AND_PAPER_TRANSPORT_TEMPORARY_JOURNAL', 'HTTP_PAPER_SCOPE')
        _require(all(paper[k] is False for k in ('actual_vault_access','actual_broker_access','ready_for_routing',
            'live_orders_enabled','money_movement_enabled','release_approved')), 'HTTP_PAPER_AUTHORITY')
    if profile == 'encrypted_observation':
        from nexus.encrypted_observation import (AUTHORITY_FLAGS,CIPHER_POLICY,
            CRYPTO_CHECKS,FIXTURE_LIMITATIONS,FIXTURE_SOURCE,KDF_POLICY,
            PUBLIC_FIXTURE_KEYS)
        _require(type(result) is dict and frozenset(result)==PUBLIC_FIXTURE_KEYS,
            'ENCRYPTED_OBSERVATION_SCHEMA')
        _require(result['source']==FIXTURE_SOURCE and
            result['limitations']==FIXTURE_LIMITATIONS,
            'ENCRYPTED_OBSERVATION_SCOPE')
        _require(all(result[k] is True for k in CRYPTO_CHECKS),
            'ENCRYPTED_OBSERVATION_CRYPTO')
        _require(result['kdf']==KDF_POLICY and result['cipher']==CIPHER_POLICY,
            'ENCRYPTED_OBSERVATION_POLICY')
        _require(all(result[k] is False for k in AUTHORITY_FLAGS),
            'ENCRYPTED_OBSERVATION_AUTHORITY')
    if profile == 'open_order_terms':
        from nexus.alpaca_paper_contract import sha
        from nexus.paper_open_order_terms import (FLAGS,PUBLIC_FIXTURE_KEYS,
            REPORT_PUBLIC_KEYS,SCOPE)
        _require(type(result) is dict and frozenset(result)==PUBLIC_FIXTURE_KEYS,
            'OPEN_TERMS_PROFILE_SCHEMA')
        _require(result['passed'] is True and
            result['source']=='FIXED_SUPPLIED_OPEN_IOC_TERMS',
            'OPEN_TERMS_PROFILE')
        _require(result['broker_connected'] is result['live_orders_enabled'] is False,
            'OPEN_TERMS_PROFILE_AUTHORITY')
        observed, unsupported = result['observed'], result['unsupported']
        _require(all(type(item) is dict and frozenset(item)==REPORT_PUBLIC_KEYS
            for item in (observed,unsupported)), 'OPEN_TERMS_REPORT_SCHEMA')
        _require(all(item['mode']=='REPORTED_OPEN_IOC_LIMIT_TERMS' and
            item['scope']==SCOPE for item in (observed,unsupported)),
            'OPEN_TERMS_SCOPE')
        _require(observed['status']=='TERMS_OBSERVED_SOURCE_UNVERIFIED' and
            observed['terms_complete'] is True and
            type(observed['reported_rows']) is int and observed['reported_rows'] == 3 and
            type(observed['supported_unique_orders']) is int and
            observed['supported_unique_orders'] == 2 and
            type(observed['duplicate_rows_ignored']) is int and
            observed['duplicate_rows_ignored'] == 1 and
            type(observed['unsupported_rows']) is int and
            observed['unsupported_rows'] == 0 and observed['review_reasons']==[] and
            observed['remaining_buy_limit_principal_cap_usd'] == '250' and
            observed['remaining_sell_quantity_btc'] == '0.5' and
            observed['normalized_terms_sha256']==
                '7cc247698946fabe1cc092ed123e9420fe3a7daf4636f9d02e4c621f67e4e69f',
            'OPEN_TERMS_OBSERVED')
        _require(unsupported['terms_complete'] is False and
            unsupported['status'] == 'REVIEW_REQUIRED' and
            type(unsupported['reported_rows']) is int and unsupported['reported_rows']==2 and
            type(unsupported['supported_unique_orders']) is int and
            unsupported['supported_unique_orders']==1 and
            type(unsupported['duplicate_rows_ignored']) is int and
            unsupported['duplicate_rows_ignored']==0 and
            type(unsupported['unsupported_rows']) is int and
            unsupported['unsupported_rows']==1 and
            unsupported['review_reasons']==['UNSUPPORTED_OR_INVALID_OPEN_ORDER_TERMS'],
            'OPEN_TERMS_UNSUPPORTED')
        _require(
            unsupported['remaining_buy_limit_principal_cap_usd'] is None and
            unsupported['remaining_sell_quantity_btc'] is None and unsupported['normalized_terms_sha256'] is None,
            'OPEN_TERMS_UNKNOWN')
        _require(all(all(r[k] is False for k in FLAGS) for r in (observed,unsupported)), 'OPEN_TERMS_AUTHORITY')
        for item in (observed,unsupported):
            summary=dict(item);claimed=summary.pop('summary_sha256')
            _require(claimed==sha(summary),'OPEN_TERMS_SUMMARY')
    if profile == 'observation_review':
        from nexus.alpaca_paper_contract import sha
        from nexus.broker_fee_projection import balances
        from nexus.portable_paper_observation import AMOUNTS
        from nexus.retained_balance_review import _gross_review
        _require(type(result) is dict and
            frozenset(result)==OBSERVATION_REVIEW_PROFILE_KEYS,
            'OBSERVATION_REVIEW_PROFILE_SCHEMA')
        _require(result['source']=='FIXED_SYNTHETIC_PORTABLE_RETAINED_FIXTURE' and
            result['passed'] is True,
            'OBSERVATION_REVIEW_PROFILE')
        _require(result['broker_connected'] is result['live_orders_enabled'] is False,
            'OBSERVATION_REVIEW_PROFILE_AUTHORITY')
        reviewed, boundary = result['review'], result['boundary_review']
        for item in (reviewed,boundary):
            _require(type(item) is dict and frozenset(item)==OBSERVATION_REVIEW_KEYS,
                'OBSERVATION_REVIEW_SCHEMA')
            _require(item['mode']=='PORTABLE_OBSERVATION_RETAINED_ACTIVITY_REVIEW' and
                item['status']=='REVIEW_REQUIRED' and item['read_only'] is True and
                item['policy']==OBSERVATION_REVIEW_POLICY and
                item['source']=='PORTABLE_SUPPLIED_UNATTESTED' and
                item['change_scope']==OBSERVATION_CHANGE_SCOPE and
                item['limitations']==OBSERVATION_REVIEW_LIMITATIONS and
                item['boundary_sample_limit']==OBSERVATION_BOUNDARY_SAMPLE_LIMIT,
                'OBSERVATION_REVIEW_SCOPE')
            scope=dict(policy=item['policy'],account_sha256=item['account_sha256'],
                head_sha256=item['head_sha256'],
                opening_manifest_sha256=item['opening_manifest_sha256'],
                closing_manifest_sha256=item['closing_manifest_sha256'])
            _require(item['input_sha256']==sha(scope),
                'OBSERVATION_REVIEW_BINDING')
            _require(all(item[k] is False for k in OBSERVATION_REVIEW_FLAGS),
                'OBSERVATION_REVIEW_AUTHORITY')
            windows=item['observation_windows']
            _require(type(windows) is dict and frozenset(windows)==
                OBSERVATION_BOUNDARY_COUNT_KEYS and all(type(window) is dict and
                frozenset(window)==OBSERVATION_WINDOW_KEYS
                for window in windows.values()),
                'OBSERVATION_REVIEW_WINDOWS_SCHEMA')
            _require(type(item['sampled_balance_changes']) is dict and
                frozenset(item['sampled_balance_changes'])==frozenset(AMOUNTS),
                'OBSERVATION_REVIEW_CHANGES_SCHEMA')
            counts=item['boundary_fills_by_window']
            samples=item['boundary_fill_samples']
            _require(type(counts) is dict and frozenset(counts)==
                OBSERVATION_BOUNDARY_COUNT_KEYS and type(samples) is list and
                all(type(sample) is dict and frozenset(sample)==
                    OBSERVATION_BOUNDARY_SAMPLE_KEYS and
                    type(sample['windows']) is list
                    for sample in samples), 'OBSERVATION_REVIEW_BOUNDARY_SCHEMA')
            activity=item['retained_activity_review']
            _require(type(activity) is dict and
                frozenset(activity)==RETAINED_ACTIVITY_REVIEW_KEYS,
                'OBSERVATION_REVIEW_ACTIVITY_SCHEMA')
            _require(activity['account_sha256']==item['account_sha256'] and
                activity['head_sha256']==item['head_sha256'],
                'OBSERVATION_REVIEW_ACTIVITY_BINDING')
            _require(activity['limitations']==RETAINED_ACTIVITY_REVIEW_LIMITATIONS,
                'OBSERVATION_REVIEW_ACTIVITY_SCOPE')
            _require(activity['mode']=='UNATTESTED_RETAINED_ACTIVITY_REVIEW' and
                activity['status']=='REVIEW_REQUIRED' and activity['read_only'] is True and
                activity['source']=='SUPPLIED_UNATTESTED' and
                activity['snapshot_selection']=='REPORTED_UPDATED_AT_DIAGNOSTIC_ONLY' and
                activity['normalization_evaluated'] is True,
                'OBSERVATION_REVIEW_ACTIVITY_SCOPE')
            _require(all(activity[k] is False for k in RETAINED_ACTIVITY_REVIEW_FLAGS),
                'OBSERVATION_REVIEW_ACTIVITY_AUTHORITY')
        _require(result['encrypted_pair_review_matches'] is True and result['decrypted_file_writes'] is False,
            'OBSERVATION_REVIEW_ENCRYPTED_INPUTS')
        _require(reviewed['account_sha256']==boundary['account_sha256'] and
            reviewed['head_sha256']==boundary['head_sha256'] and
            reviewed['opening_manifest_sha256']==boundary['opening_manifest_sha256'],
            'OBSERVATION_REVIEW_PAIR_BINDING')
        _require(reviewed['arithmetic_evaluated'] is True and reviewed['head_rechecked'] is True and
            result['stale_head_rejected'] is True, 'OBSERVATION_REVIEW_HEAD')
        balance=reviewed['retained_balance_review']
        _require(type(balance) is dict and frozenset(balance)==
            OBSERVATION_BALANCE_REVIEW_KEYS,
            'OBSERVATION_REVIEW_BALANCE_SCHEMA')
        _require(balance['mode']=='HEAD_BOUND_RETAINED_GROSS_BALANCE_REVIEW' and
            balance['status']=='REVIEW_REQUIRED' and balance['read_only'] is True and
            balance['policy']==RETAINED_BALANCE_POLICY and
            balance['source']=='SUPPLIED_UNATTESTED' and
            balance['arithmetic_evaluated'] is True and balance['head_rechecked'] is True and
            balance['account_sha256']==reviewed['account_sha256'] and
            balance['head_sha256']==reviewed['head_sha256'] and
            balance['retained_activity_review_location']==
                'TOP_LEVEL_SHARED_REVIEW' and balance['limitations']==
                RETAINED_BALANCE_LIMITATIONS,
            'OBSERVATION_REVIEW_BALANCE_BINDING')
        balance_scope={k:balance[k] for k in ('policy','account_sha256',
            'head_sha256','opening_balances','opening_at','observed_balances',
            'observed_at')}
        _require(balance['input_sha256']==sha(balance_scope),
            'OBSERVATION_REVIEW_BALANCE_BINDING')
        _require(all(balance[k] is False for k in RETAINED_BALANCE_REVIEW_FLAGS),
            'OBSERVATION_REVIEW_BALANCE_AUTHORITY')
        gross=balance['gross_fill_review']
        _require(type(gross) is dict and frozenset(gross)==RETAINED_BALANCE_GROSS_KEYS,
            'OBSERVATION_REVIEW_GROSS_SCHEMA')
        _require(gross['fee_scope']==RETAINED_BALANCE_GROSS_FEE_SCOPE and
            gross['arithmetic_scope']==RETAINED_BALANCE_GROSS_ARITHMETIC_SCOPE and
            gross['time_scope']==RETAINED_BALANCE_GROSS_TIME_SCOPE,
            'OBSERVATION_REVIEW_GROSS_SCOPE')
        _require(all(gross[k] is False for k in RETAINED_BALANCE_GROSS_FLAGS),
            'OBSERVATION_REVIEW_GROSS_AUTHORITY')
        try:
            expected_gross=_gross_review(
                reviewed['retained_activity_review']['activity_normalization'][
                    'normalized_activities'], balances(balance['opening_balances']),
                balances(balance['observed_balances']),balance['opening_at'],
                balance['observed_at'])
        except (ArithmeticError,KeyError,TypeError,ValueError):
            raise ReleaseTrialError(
                'RELEASE_TRIAL_OBSERVATION_REVIEW_GROSS_REPLAY') from None
        _require(gross==expected_gross,'OBSERVATION_REVIEW_GROSS_REPLAY')
        _require(reviewed['sampled_balance_changes']['cash'] == '9.78011' and
            gross['gross_minus_supplied_observed'] ==
                {'USD':'0.10989','BTC':'0.001'}, 'OBSERVATION_REVIEW_ARITHMETIC')
        _require(boundary['arithmetic_evaluated'] is False and boundary['retained_balance_review'] is None and
            boundary['boundary_fill_events'] == 1 and
            'RETAINED_FILL_DURING_SEQUENTIAL_OBSERVATION' in boundary['review_reasons'], 'OBSERVATION_REVIEW_BOUNDARY')
    if profile == 'inspection_inventory':
        from nexus.paper_quote_observation import (CHECKS as QUOTE_CHECKS,
            FLAGS as QUOTE_FLAGS,PUBLIC_FIXTURE_KEYS as QUOTE_KEYS)
        from nexus.paper_quote_store import (CHECKS as RETENTION_CHECKS,
            PUBLIC_FIXTURE_KEYS as RETENTION_KEYS)
        from nexus.paper_quote_capture import (CHECKS as CAPTURE_CHECKS,
            FLAGS as CAPTURE_FLAGS,PUBLIC_FIXTURE_KEYS as CAPTURE_KEYS)
        from nexus.paper_quote_bundle import (CHECKS as BUNDLE_CHECKS,
            FLAGS as BUNDLE_FLAGS,PUBLIC_FIXTURE_KEYS as BUNDLE_KEYS)
        fixture_specs=(('btc_quote_observation',QUOTE_KEYS,
                'INJECTED_ALPACA_BTC_QUOTE_OBSERVATION_FIXTURE',QUOTE_CHECKS,
                (*QUOTE_FLAGS,'actual_provider_access','actual_vault_access'),
                'BTC_QUOTE_OBSERVATION'),
            ('btc_quote_retention',RETENTION_KEYS,
                'SYNTHETIC_ORIGINAL_REQUEST_QUOTE_RETENTION_FIXTURE',RETENTION_CHECKS,
                (*QUOTE_FLAGS,'actual_provider_access','actual_vault_access'),
                'BTC_QUOTE_RETENTION'),
            ('btc_quote_capture',CAPTURE_KEYS,'INJECTED_PAPER_QUOTE_CAPTURE_FIXTURE',
                CAPTURE_CHECKS,(*CAPTURE_FLAGS,'actual_provider_access','actual_vault_access'),
                'BTC_QUOTE_CAPTURE'),
            ('btc_quote_bundle',BUNDLE_KEYS,'SYNTHETIC_ENCRYPTED_QUOTE_BUNDLE_FIXTURE',
                BUNDLE_CHECKS,(*BUNDLE_FLAGS,'actual_provider_access','actual_vault_access'),
                'BTC_QUOTE_BUNDLE'))
        for key,keys,source,checks,flags,code in fixture_specs:
            if key not in result:continue
            fixture=result[key]
            _require(type(fixture) is dict and frozenset(fixture)==keys,
                code+'_SCHEMA')
            _require(fixture['source']==source and fixture['passed'] is True and
                all(fixture[name] is True for name in checks),code)
            authority_code=('BTC_QUOTE_AUTHORITY' if code=='BTC_QUOTE_OBSERVATION'
                else code+'_AUTHORITY')
            _require(all(fixture[name] is False for name in flags),authority_code)
        if 'btc_quote_bundle' in result:
            _require(result['btc_quote_bundle']['cipher']==
                'AES256GCM_QUOTE_DOMAIN_RANDOM_NONCE12_SALT16' and
                result['btc_quote_bundle']['kdf']=='SCRYPT_N131072_R8_P1',
                'BTC_QUOTE_BUNDLE_POLICY')
        partial=frozenset(('passed','btc_quote_observation','btc_quote_retention',
            'btc_quote_capture','btc_quote_bundle'))
        if frozenset(result) and frozenset(result)<=partial:return
        _require(type(result) is dict and frozenset(result)==INSPECTION_PUBLIC_KEYS,
            'INSPECTION_PROFILE_SCHEMA')
        _require(result['passed'] is True and
            result['source']=='INJECTED_PAPER_INVENTORY_READER' and
            result['broker_connected'] is result['live_orders_enabled'] is False and
            result['limitations']==INSPECTION_LIMITATIONS,
            'INSPECTION_PROFILE_SCOPE')
        from nexus.paper_asset_rules import (ASSET_KEYS,FLAGS,LIMITATIONS as ASSET_LIMITATIONS,
            PUBLIC_KEYS as ASSET_PUBLIC_KEYS,TIMING_KEYS as ASSET_TIMING_KEYS)
        from nexus.alpaca_paper_contract import sha
        asset=result['asset_rules_observation']
        _require(type(asset) is dict and frozenset(asset)==ASSET_PUBLIC_KEYS and
            type(asset['asset']) is dict and frozenset(asset['asset'])==ASSET_KEYS and
            type(asset['read_timing']) is dict and
            frozenset(asset['read_timing'])==ASSET_TIMING_KEYS,
            'ASSET_RULES_SCHEMA')
        expected_asset=dict(id='11234567-89ab-cdef-0123-456789abcdef',symbol='BTC/USD',
            asset_class='crypto',status='active',tradable=True,fractionable=True,
            min_order_size='0.0001',min_trade_increment='0.0001',price_increment='1')
        _require(asset['mode']=='READ_ONLY_PAPER_ASSET_RULES' and
            asset['status']=='REVIEW_REQUIRED' and asset['source']=='INJECTED_UNATTESTED' and
            asset['asset']==expected_asset and asset['review_reasons']==[] and
            asset['reported_fields_observed'] is asset['account_fields_double_checked'] is True and
            type(asset['requests_completed']) is int and asset['requests_completed']==3 and
            asset['read_timing']==dict(started_at=1000,asset_received_at=1000,completed_at=1000) and
            asset['limitations']==ASSET_LIMITATIONS,
            'ASSET_RULES_READER')
        asset_scope={k:asset[k] for k in ('account_id','source','asset',
            'account_fields_sha256','read_timing')}
        _require(asset['input_sha256']==sha(asset_scope),'ASSET_RULES_BINDING')
        _require(all(asset[k] is False for k in FLAGS),'ASSET_RULES_AUTHORITY')
        _require(type(result['asset_get_requests']) is int and result['asset_get_requests']==3 and
            result['asset_shared_cooldown_checked'] is True and
            type(result['get_requests']) is int and result['get_requests']==12,
            'INVENTORY_READ_SCOPE')
        _require(type(result['portable_roundtrips']) is int and
            result['portable_roundtrips']==3 and result['portable_tamper_rejected'] is True,
            'INVENTORY_EXPORT_FENCES')
        from nexus.alpaca_paper_inspection import (INVENTORY_KEYS,READ_TIMING_KEYS,
            REPORT_LIMITATIONS,REPORT_PUBLIC_KEYS)
        from nexus.paper_open_order_terms import (FLAGS as OPEN_TERMS_FLAGS,
            REPORT_PUBLIC_KEYS as OPEN_TERMS_KEYS,SCOPE as OPEN_TERMS_SCOPE)
        from nexus.portable_paper_observation import (DIGEST_SCOPE,create,validate)
        reports=result['observations']
        _require(type(reports) is list and len(reports)==3 and all(type(item) is dict and
            frozenset(item)==REPORT_PUBLIC_KEYS for item in reports),
            'INVENTORY_REPORT_SCHEMA')
        _require(all(type(item['observed_inventory']) is dict and
            frozenset(item['observed_inventory'])==INVENTORY_KEYS and
            type(item['read_timing']) is dict and
            frozenset(item['read_timing'])==READ_TIMING_KEYS and
            type(item['open_order_terms']) is dict and
            frozenset(item['open_order_terms'])==OPEN_TERMS_KEYS for item in reports),
            'INVENTORY_NESTED_SCHEMA')
        expected=(
            (dict(cash='1000',non_marginable_buying_power='900',btc_total='2',
                btc_available='1.9',btc_unavailable_difference='0.1',scope_supported=True),
                'OBSERVED_FIELDS_COVERED',[],'900','1.9'),
            (dict(cash=None,non_marginable_buying_power=None,btc_total='2',
                btc_available='1.9',btc_unavailable_difference='0.1',scope_supported=True),
                'REVIEW_REQUIRED',['ACCOUNT_CURRENCY_OR_STATUS_REVIEW'],None,'1.9'),
            (dict(cash='1000',non_marginable_buying_power='900',btc_total='2',
                btc_available=None,btc_unavailable_difference=None,scope_supported=True),
                'REVIEW_REQUIRED',['POSITION_AVAILABILITY_MISSING'],'900',None))
        _require(reports[0]['observed_inventory']==expected[0][0],
            'INVENTORY_AMOUNTS')
        _require(reports[1]['observed_inventory']['cash'] is None and
            reports[1]['observed_usd_ceiling'] is None and
            reports[2]['observed_inventory']['btc_available'] is None and
            reports[2]['observed_inventory']['btc_unavailable_difference'] is None,
            'INVENTORY_UNKNOWN_FIELDS')
        for item,(inventory,checks,reasons,ceiling,available) in zip(reports,expected):
            _require(type(item['observed_inventory']) is dict and
                frozenset(item['observed_inventory'])==INVENTORY_KEYS and
                type(item['read_timing']) is dict and
                frozenset(item['read_timing'])==READ_TIMING_KEYS and
                type(item['open_order_terms']) is dict and
                frozenset(item['open_order_terms'])==OPEN_TERMS_KEYS,
                'INVENTORY_NESTED_SCHEMA')
            _require(item['mode']=='READ_ONLY_PAPER_INSPECTION' and
                item['source']=='INJECTED_UNATTESTED' and item['checks']==checks and
                item['review_reasons']==reasons and item['observed_inventory']==inventory and
                item['observed_usd_ceiling']==ceiling and
                item['observed_btc_available']==available and
                type(item['position_count']) is int and item['position_count']==1 and
                type(item['open_order_count']) is int and item['open_order_count']==0 and
                item['sequential_account_fields_stable'] is True and
                item['read_timing']==dict(started_at=1000,completed_at=1000,elapsed_seconds=0) and
                item['fingerprint_scope']==
                    'NORMALIZED_ACCOUNT_AND_REPORTED_INVENTORY_ONLY_NOT_RAW_SOURCE_ATTESTATION' and
                item['observation_digest_scope']==DIGEST_SCOPE and
                item['limitations']==REPORT_LIMITATIONS,
                'INVENTORY_REPORT_SCOPE')
            terms=item['open_order_terms']
            _require(terms['mode']=='REPORTED_OPEN_IOC_LIMIT_TERMS' and
                terms['status']=='TERMS_OBSERVED_SOURCE_UNVERIFIED' and
                terms['scope']==OPEN_TERMS_SCOPE and terms['terms_complete'] is True and
                all(type(terms[key]) is int and terms[key]==0 for key in
                    ('reported_rows','supported_unique_orders','duplicate_rows_ignored',
                     'unsupported_rows')) and terms['review_reasons']==[] and
                terms['remaining_buy_limit_principal_cap_usd']=='0' and
                terms['remaining_sell_quantity_btc']=='0' and
                terms['normalized_terms_sha256']==
                    '4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945' and
                all(terms[key] is False for key in OPEN_TERMS_FLAGS),
                'INVENTORY_OPEN_TERMS')
            summary=dict(terms);claimed=summary.pop('summary_sha256')
            _require(claimed==sha(summary),'INVENTORY_OPEN_TERMS')
            _require(all(item[k] is False for k in ('ready_for_routing',
                'spendable_funds_verified','broker_account_reconciled','broker_connected',
                'ledger_applied','live_orders_enabled','atomic_snapshot','automatic_retry')),
                'INVENTORY_AUTHORITY')
            _require(validate(item['portable_observation'])==create(item),
                'INVENTORY_EXPORT_BINDING')
    if profile == 'retained_balance':
        from nexus.retained_balance_review import _gross_review
        _require(type(result) is dict and
            frozenset(result)==RETAINED_BALANCE_PROFILE_KEYS,
            'RETAINED_BALANCE_PROFILE_SCHEMA')
        _require(result['source']=='FIXED_SYNTHETIC_RETAINED_REST_FIXTURE' and
            result['passed'] is True,
            'RETAINED_BALANCE_PROFILE')
        _require(result['broker_connected'] is result['live_orders_enabled'] is False,
            'RETAINED_BALANCE_PROFILE_AUTHORITY')
        reviewed=result['review']
        _require(type(reviewed) is dict and
            frozenset(reviewed)==RETAINED_BALANCE_REVIEW_KEYS,
            'RETAINED_BALANCE_REVIEW_SCHEMA')
        _require(reviewed['mode']=='HEAD_BOUND_RETAINED_GROSS_BALANCE_REVIEW' and
            reviewed['status']=='REVIEW_REQUIRED' and reviewed['read_only'] is True and
            reviewed['policy']==RETAINED_BALANCE_POLICY and
            reviewed['source']=='SUPPLIED_UNATTESTED' and
            reviewed['limitations']==RETAINED_BALANCE_LIMITATIONS,
            'RETAINED_BALANCE_REVIEW_SCOPE')
        _require(reviewed['arithmetic_evaluated'] is True and
            reviewed['head_rechecked'] is True and
            result['stale_head_rejected'] is True,
            'RETAINED_BALANCE_FENCES')
        _require(all(reviewed[k] is False for k in RETAINED_BALANCE_REVIEW_FLAGS),
            'RETAINED_BALANCE_AUTHORITY')
        from nexus.alpaca_paper_contract import sha
        scope={k:reviewed[k] for k in ('policy','account_sha256','head_sha256',
            'opening_balances','opening_at','observed_balances','observed_at')}
        _require(reviewed['input_sha256']==sha(scope) and
            reviewed['review_reasons']==['ACTIVITY_COVERAGE_UNVERIFIED',
                'FEE_DEBITS_NOT_ALLOCATED_TO_EXECUTIONS_OR_INTERVAL',
                'FEE_LINK_AND_TIMING_UNVERIFIED',
                'GROSS_FUNDING_EXCLUDES_FEE_OBLIGATIONS',
                'OPENING_AND_OBSERVED_BALANCES_UNATTESTED'],
            'RETAINED_BALANCE_REVIEW_BINDING')
        gross=reviewed['gross_fill_review']
        _require(type(gross) is dict and
            frozenset(gross)==RETAINED_BALANCE_GROSS_KEYS,
            'RETAINED_BALANCE_GROSS_SCHEMA')
        _require(gross['executions']==2 and gross['execution_groups']==2 and
            gross['gross_execution_ending_balances']==
                {'USD':'1009.89','BTC':'0.001'} and
            gross['residual_equals_all_retained_fee_debits']==
                {'USD':True,'BTC':True} and
            gross['residual_equals_exact_interval_fee_debits']==
                {'USD':None,'BTC':None} and
            result['date_only_fee_residual_not_promoted'] is True and
            result['exact_timestamped_fee_residual_compared'] is True,
            'RETAINED_BALANCE_ARITHMETIC')
        _require(gross['fee_scope']==RETAINED_BALANCE_GROSS_FEE_SCOPE and
            gross['arithmetic_scope']==RETAINED_BALANCE_GROSS_ARITHMETIC_SCOPE and
            gross['time_scope']==RETAINED_BALANCE_GROSS_TIME_SCOPE,
            'RETAINED_BALANCE_GROSS_SCOPE')
        _require(all(gross[k] is False for k in RETAINED_BALANCE_GROSS_FLAGS),
            'RETAINED_BALANCE_AUTHORITY')
        retained=reviewed['retained_activity_review']
        _require(type(retained) is dict and
            frozenset(retained)==RETAINED_ACTIVITY_REVIEW_KEYS,
            'RETAINED_BALANCE_ACTIVITY_SCHEMA')
        _require(retained['mode']=='UNATTESTED_RETAINED_ACTIVITY_REVIEW' and
            retained['status']=='REVIEW_REQUIRED' and retained['read_only'] is True and
            retained['source']=='SUPPLIED_UNATTESTED' and
            retained['snapshot_selection']=='REPORTED_UPDATED_AT_DIAGNOSTIC_ONLY' and
            retained['limitations']==RETAINED_ACTIVITY_REVIEW_LIMITATIONS,
            'RETAINED_BALANCE_ACTIVITY_SCOPE')
        _require(retained['account_sha256']==reviewed['account_sha256'] and
            retained['head_sha256']==reviewed['head_sha256'] and
            retained['retained_batches']==1 and retained['retained_activities']==4 and
            retained['distinct_orders']==2 and retained['distinct_order_snapshots']==2 and
            retained['ambiguous_order_ids']==[] and
            retained['snapshot_revision_order_ids']==[] and
            retained['normalization_evaluated'] is True and
            retained['review_reasons']==['ACTIVITY_COVERAGE_UNVERIFIED',
                'FEE_LINK_AND_TIMING_UNVERIFIED'],
            'RETAINED_BALANCE_ACTIVITY_BINDING')
        _require(all(retained[k] is False for k in RETAINED_ACTIVITY_REVIEW_FLAGS),
            'RETAINED_BALANCE_ACTIVITY_AUTHORITY')
        _require(retained['collection_observation_review']==dict(
                retained_observations=0,retained_pages=0,
                short_last_page_observed=0,batches_without_observations=1,
                declared_transports=[],source_attested=False,
                activity_coverage_verified=False,automatic_continuation=False) and
            retained['requested_window_review']==dict(
                scope='CALLER_DECLARED_CREATION_WINDOWS_ONLY',unique_windows=1,
                components=[dict(after='2026-10-17T00:00:00Z',
                    until='2026-10-18T00:00:00Z')],
                gaps_between_requested_windows=[],
                boundary_semantics_verified=False,
                activity_coverage_verified=False),
            'RETAINED_BALANCE_ACTIVITY_SCOPE')
        from nexus.broker_fee_projection import balances
        try:
            expected_gross=_gross_review(
                retained['activity_normalization']['normalized_activities'],
                balances(reviewed['opening_balances']),
                balances(reviewed['observed_balances']),reviewed['opening_at'],
                reviewed['observed_at'])
        except (ArithmeticError,KeyError,TypeError,ValueError):
            raise ReleaseTrialError('RELEASE_TRIAL_RETAINED_BALANCE_REPLAY') from None
        _require(gross==expected_gross,'RETAINED_BALANCE_REPLAY')
    if profile == 'collection':
        collection_keys=frozenset((
            'passed','source','get_requests','retained_activities',
            'retained_observations','retained_pages','page_cap_reported',
            'cursor_chain_preserved','limitations','source_attested',
            'activity_coverage_verified','ready_for_routing',
            'automatic_continuation','broker_connected','live_orders_enabled'))
        request_collection_authority_flags=(
            'broker_connected','broker_paper_accepted','source_attested',
            'source_coverage_verified','broker_wide_quota_verified',
            'account_reconciled','holds_reconciled',
            'spendable_funds_verified','ledger_applied','ready_for_routing',
            'live_orders_enabled','money_movement_enabled','automatic_retry',
            'automatic_continuation','release_approved','cloud_deployed',
            'provider_key_permissions_verified','windows_profile_accepted')
        _require(type(result) is dict and
            frozenset(result)==collection_keys|{'request_derived_collection'} and
            result['limitations']==(
                'Injected page objects only; no actual provider account, '
                'authenticated coverage, fee links or order authority.'),
            'COLLECTION_PROFILE_SCOPE')
        linked=result['request_derived_collection']
        _require(type(linked) is dict and
            frozenset(linked)==REQUEST_COLLECTION_PUBLIC_KEYS,
            'REQUEST_DERIVED_COLLECTION_SCHEMA')
        _require(result['passed'] is True and
            result['source']=='INJECTED_COLLECTOR_AND_TEMPORARY_RETENTION',
            'COLLECTION_PROFILE')
        _require(linked['source']=='SYNTHETIC_RETAINED_REQUEST_ACTIVITY_COLLECTION_FIXTURE' and linked['injected_get_requests']==3 and linked['passed'] is True and all(linked[k] is True for k in REQUEST_COLLECTION_CHECKS),'REQUEST_DERIVED_COLLECTION')
        _require(all(linked[k] is False for k in
            (*request_collection_authority_flags,'actual_provider_access',
                'actual_vault_access')),
            'REQUEST_DERIVED_COLLECTION_AUTHORITY')
        _require(result['get_requests'] == 4 and result['retained_activities'] == 200 and
            result['retained_observations'] == 1 and result['retained_pages'] == 2, 'COLLECTION_RETENTION')
        _require(result['page_cap_reported'] is True and result['cursor_chain_preserved'] is True, 'COLLECTION_SCOPE')
        _require(all(result[k] is False for k in ('source_attested',
            'activity_coverage_verified','ready_for_routing',
            'automatic_continuation','broker_connected',
            'live_orders_enabled')), 'COLLECTION_AUTHORITY')
    if profile == 'balance':
        from nexus.alpaca_paper_contract import sha
        _require(type(result) is dict and frozenset(result)==BALANCE_PROFILE_KEYS,
            'BALANCE_PROFILE_SCHEMA')
        _require(result['source']=='FIXED_SUPPLIED_LINKED_FEE_FIXTURE' and
            result['passed'] is True, 'BALANCE_PROFILE')
        _require(result['broker_connected'] is False and
            result['live_orders_enabled'] is False, 'BALANCE_PROFILE_AUTHORITY')
        timing=result['timestamp_profile']
        _require(type(timing) is dict and
            frozenset(timing)==BALANCE_TIMESTAMP_KEYS,
            'BALANCE_TIMESTAMP_SCHEMA')
        _require(timing['source']=='SUPPLIED_TIMESTAMP_PROFILE_FIXTURE' and timing['passed'] is True and all(timing[k] is True for k in BALANCE_TIMESTAMP_CHECKS),'BALANCE_TIMESTAMP_PROFILE')
        _require(all(timing[k] is False for k in BALANCE_TIMESTAMP_FLAGS),'BALANCE_TIMESTAMP_AUTHORITY')
        reviewed = result['review']
        _require(type(reviewed) is dict and
            frozenset(reviewed)==BALANCE_REVIEW_KEYS,
            'BALANCE_REVIEW_SCHEMA')
        _require(reviewed['mode']=='SUPPLIED_BTC_USD_BALANCE_REVIEW' and
            reviewed['status']=='REVIEW_REQUIRED' and reviewed['read_only'] is True and
            reviewed['source']=='SUPPLIED_UNATTESTED' and
            reviewed['limitations']==BALANCE_REVIEW_LIMITATIONS,
            'BALANCE_REVIEW_SCOPE')
        _require(type(reviewed['review_reasons']) is list and
            reviewed['review_reasons']==sorted(BALANCE_REVIEW_REASONS),
            'BALANCE_REVIEW_REASONS')
        inventory=reviewed['observed_inventory']
        _require(type(inventory) is dict and
            frozenset(inventory)==BALANCE_INVENTORY_KEYS,
            'BALANCE_REVIEW_INVENTORY_SCHEMA')
        open_terms=reviewed['open_order_terms']
        _require(type(open_terms) is dict and
            frozenset(open_terms)==BALANCE_OPEN_ORDER_TERM_KEYS,
            'BALANCE_REVIEW_OPEN_TERMS_SCHEMA')
        duplicates=reviewed['duplicate_records_ignored']
        _require(type(duplicates) is dict and
            frozenset(duplicates)==BALANCE_DUPLICATE_KEYS,
            'BALANCE_REVIEW_DUPLICATES_SCHEMA')
        _require(reviewed['account_sha256']==BALANCE_ACCOUNT_SHA256 and
            reviewed['input_sha256']==BALANCE_INPUT_SHA256,
            'BALANCE_REVIEW_BINDING')
        expected_balances={'USD':'1009.78011','BTC':'0'}
        _require(inventory=={
                'reported_cash':'1009.78011',
                'reported_non_marginable_buying_power':'1009.78011',
                'reported_total_btc':'0','reported_available_btc':'0',
                'observed_unavailable_btc':'0'} and
            open_terms=={
                'unique_orders':0,
                'remaining_buy_limit_principal_cap_usd':'0',
                'remaining_sell_quantity_btc':'0',
                'scope':(
                    'SUPPLIED_QUANTITY_IOC_LIMIT_TERMS_ONLY_NOT_PROVIDER_HOLDS_'
                    'OR_FUTURE_PROCEEDS')} and
            type(open_terms['unique_orders']) is int and
            duplicates=={'orders':0,'executions':0,'fees':0,'open_orders':0} and
            all(type(duplicates[key]) is int for key in BALANCE_DUPLICATE_KEYS),
            'BALANCE_REVIEW_ACCOUNTING')
        _require(reviewed['balance_projection_evaluated'] is True and
            reviewed['account_fields_double_checked'] is True,
            'BALANCE_ACCOUNTING')
        linked=reviewed['linked_history_review']
        _require(type(linked) is dict and
            frozenset(linked)==BALANCE_LINKED_HISTORY_KEYS,
            'BALANCE_LINKED_HISTORY_SCHEMA')
        _require(linked['mode']=='DISCONNECTED_BROKER_FEE_PROJECTION' and
            linked['projection_scope']=='AGGREGATE_INTERVAL_BALANCE_CONSERVATION_ONLY' and
            linked['timestamp_scope']=='RFC3339_UTC_MICROSECOND_PROFILE_NO_ROUNDING' and
            linked['coverage_scope']==
                'CALLER_DECLARED_AND_EXECUTION_LINKED_NOT_INDEPENDENTLY_ATTESTED' and
            linked['limitations']==BALANCE_LINKED_HISTORY_LIMITATIONS,
            'BALANCE_LINKED_HISTORY_SCOPE')
        _require(linked['input_consistency_ok'] is True and
            type(linked['reasons']) is list and linked['reasons']==[] and
            linked['projection_matches_declared_balances'] is True and
            linked['projected_balances']==expected_balances and
            linked['declared_balances']==expected_balances and
            linked['input_sha256']==BALANCE_LINKED_INPUT_SHA256 and
            type(linked['orders']) is int and linked['orders']==2 and
            type(linked['executions']) is int and linked['executions']==2 and
            type(linked['fee_activities']) is int and linked['fee_activities']==2 and
            linked['duplicate_records_ignored']=={
                'orders':0,'executions':0,'fees':0} and
            all(type(linked['duplicate_records_ignored'][key]) is int
                for key in ('orders','executions','fees')) and
            linked['gross_buy_notional']=='100' and
            linked['gross_sell_notional']=='109.89' and
            linked['fees_by_asset']=={'BTC':'0.001','USD':'0.10989'},
            'BALANCE_LINKED_HISTORY_ACCOUNTING')
        _require(all(linked[key] is False
                for key in BALANCE_LINKED_HISTORY_AUTHORITY_FLAGS),
            'BALANCE_LINKED_HISTORY_AUTHORITY')
        cash_path=linked['cash_path']
        _require(type(cash_path) is dict and
            frozenset(cash_path)==BALANCE_CASH_PATH_KEYS,
            'BALANCE_CASH_PATH_SCHEMA')
        _require(cash_path['mode']=='DISCONNECTED_FEE_RESERVED_CASH_PATH' and
            cash_path['minimum_balance_scope']==
                'OPENING_AND_TIMESTAMP_GROUP_ENDS_ONLY' and
            cash_path['timestamp_scope']==(
                'UTC_MICROSECOND_GROUPS; no submicrosecond execution ordering '
                'is inferred.') and
            cash_path['fee_timing']==
                'ALL_SUPPLIED_LINKED_FEES_RESERVED_AT_EXECUTION' and
            cash_path['simultaneous_execution_scope']==(
                'Require pre-group funds for every debit; do not invent an '
                'order among equal timestamps.') and
            cash_path['limitations']==BALANCE_CASH_PATH_LIMITATIONS,
            'BALANCE_CASH_PATH_SCOPE')
        _require(cash_path['evaluated'] is True and
            cash_path['declared_path_consistency_ok'] is True and
            cash_path['declared_debits_covered'] is True and
            cash_path['ending_balances_match_aggregate'] is True and
            cash_path['all_supplied_orders_terminal'] is True and
            type(cash_path['reasons']) is list and cash_path['reasons']==[] and
            cash_path['aggregate_input_sha256']==linked['input_sha256'] and
            cash_path['input_sha256']==sha({
                'policy':'nexus.fee-reserved-cash-path.v1',
                'aggregate_input_sha256':linked['input_sha256']}) and
            cash_path['fee_reserved_ending_balances']==expected_balances and
            cash_path['minimum_fee_reserved_balances']=={
                'USD':'900','BTC':'0'} and
            type(cash_path['execution_groups']) is int and
            cash_path['execution_groups']==2 and
            type(cash_path['executions_checked']) is int and
            cash_path['executions_checked']==2 and
            type(cash_path['review_events']) is int and
            cash_path['review_events']==0 and
            type(cash_path['review_sample_limit']) is int and
            cash_path['review_sample_limit']==20 and
            type(cash_path['review_samples']) is list and
            cash_path['review_samples']==[] and
            cash_path['review_samples_truncated'] is False,
            'BALANCE_CASH_PATH_ACCOUNTING')
        _require(all(cash_path[key] is False
                for key in BALANCE_CASH_PATH_AUTHORITY_FLAGS),
            'BALANCE_CASH_PATH_AUTHORITY')
        negative=result['negative_checks']
        _require(type(negative) is dict and
            frozenset(negative)==frozenset(BALANCE_NEGATIVE_CHECKS),
            'BALANCE_NEGATIVE_SCHEMA')
        _require(all(negative[k] is True for k in BALANCE_NEGATIVE_CHECKS),
            'BALANCE_NEGATIVE_FENCES')
        _require(all(reviewed[k] is False for k in BALANCE_REVIEW_FLAGS),
            'BALANCE_AUTHORITY')
    if profile == 'pacing':
        _require(type(result) is dict and frozenset(result)==PACING_PUBLIC_KEYS,
            'PACING_PROFILE_SCHEMA')
        _require(result['source']=='FIXED_LOCAL_INJECTED_CLOCK_FIXTURE' and
            result['limitations']==PACING_LIMITATIONS,
            'PACING_PROFILE_SCOPE')
        owner=result['owner_scope_durability']
        _require(type(owner) is dict and
            frozenset(owner)==OWNER_SCOPE_DURABILITY_PUBLIC_KEYS,
            'OWNER_DURABILITY_SCHEMA')
        _require(owner['source']=='TEMPORARY_LOCAL_OWNER_DURABILITY_FIXTURE' and
            owner['passed'] is True and all(owner[key] is True
                for key in OWNER_SCOPE_DURABILITY_CHECKS),
            'OWNER_DURABILITY_FENCES')
        platform_scope=owner['platform_scope']
        parent_supported=OWNER_SCOPE_DURABILITY_SCOPES.get(platform_scope)
        _require(type(parent_supported) is bool and
            owner['parent_directory_sync_supported'] is parent_supported and
            owner['descriptor_component_nofollow_verified'] is
                parent_supported and
            (all(owner[key] is True for key in
                OWNER_SCOPE_DURABILITY_PARENT_CHECKS) if parent_supported else
             all(owner[key] is None for key in
                OWNER_SCOPE_DURABILITY_PARENT_CHECKS)),
            'OWNER_DURABILITY_PARENT')
        _require(all(owner[key] is False for key in
            OWNER_SCOPE_DURABILITY_FLAGS),'OWNER_DURABILITY_AUTHORITY')
        from nexus.owner_acquisition_evidence import (
            CHECKS as OWNER_ACQUISITION_CHECKS,
            FLAGS as OWNER_ACQUISITION_FLAGS,
            PUBLIC_FIXTURE_KEYS as OWNER_ACQUISITION_PUBLIC_KEYS,
            SOURCE as OWNER_ACQUISITION_SOURCE)
        acquisition=result['owner_acquisition_cleanup']
        _require(type(acquisition) is dict and
            frozenset(acquisition)==OWNER_ACQUISITION_PUBLIC_KEYS,
            'PACING_OWNER_ACQUISITION_SCHEMA')
        _require(acquisition['source']==OWNER_ACQUISITION_SOURCE and
            acquisition['passed'] is True and all(
                acquisition[key] is True
                for key in OWNER_ACQUISITION_CHECKS),
            'PACING_OWNER_ACQUISITION_CLEANUP')
        native_groups=hasattr(builtins,'BaseExceptionGroup')
        _require(acquisition['process_control_groups_supported'] is
            native_groups and
            acquisition['nested_process_control_cleanup_preserved'] is
                native_groups,
            'PACING_OWNER_ACQUISITION_PROCESS_CONTROL')
        _require(all(acquisition[key] is False
            for key in OWNER_ACQUISITION_FLAGS),
            'PACING_OWNER_ACQUISITION_AUTHORITY')
        from nexus.paper_read_pacing import (OPERATION_CHECKS,
            OPERATION_FLAGS,OPERATION_PUBLIC_KEYS)
        typed=result['typed_operations']
        _require(type(typed) is dict and
            frozenset(typed)==OPERATION_PUBLIC_KEYS,
            'TYPED_READ_OPERATIONS_SCHEMA')
        _require(typed['source']=='INJECTED_TYPED_PAPER_READ_BUDGET_FIXTURE',
            'TYPED_READ_OPERATIONS_ENVELOPE')
        # Keep CI diagnostics fixed and content-free while identifying the
        # precise bounded invariant.  This never emits fixture values, paths,
        # account identifiers or arbitrary exception text.
        for name in OPERATION_CHECKS:
            _require(typed[name] is True,'TYPED_READ_OPERATIONS_'+name.upper())
        # The summary is derived from the fixed checks above.  Validate it
        # after them so an intermittent failure reports the exact allowlisted
        # invariant instead of collapsing back to the aggregate envelope.
        _require(typed['passed'] is True,'TYPED_READ_OPERATIONS_SUMMARY')
        _require(all(typed[k] is False for k in OPERATION_FLAGS),'TYPED_READ_AUTHORITY')
        from nexus.sqlite_journal_guard import PATH_CHECKS,PATH_FLAGS
        paths=result['path_preflight']
        _require(paths['source']=='TEMPORARY_MISSING_JOURNAL_PATH_FIXTURE' and paths['passed'] is True and all(paths[k] is True for k in PATH_CHECKS),'JOURNAL_PATH_PREFLIGHT')
        _require(all(paths[k] is False for k in PATH_FLAGS),'JOURNAL_PATH_AUTHORITY')
        from nexus.alpaca_paper_contract import TIME_CHECKS,TIME_FLAGS
        timing=result['snapshot_time']
        _require(timing['source']=='SUPPLIED_EXACT_SNAPSHOT_TIME_FIXTURE' and timing['passed'] is True and all(timing[k] is True for k in TIME_CHECKS),'SNAPSHOT_TIME_ORDERING')
        _require(all(timing[k] is False for k in TIME_FLAGS),'SNAPSHOT_TIME_AUTHORITY')
        from nexus.paper_read_pacing import COMPLETION_CHECKS
        completion=result['read_completion']
        _require(completion['source']=='TEMPORARY_ORIGINAL_READ_LEASE_FIXTURE' and completion['passed'] is True and all(completion[k] is True for k in COMPLETION_CHECKS),'READ_COMPLETION_LEASE')
        _require(all(completion[k] is False for k in OPERATION_FLAGS),'READ_COMPLETION_AUTHORITY')
        from nexus.paper_read_pacing_recovery import (
            RECOVERY_CHECKS, RECOVERY_FLAGS as ACCOUNT_RECOVERY_FLAGS,
            RECOVERY_PUBLIC_KEYS as ACCOUNT_RECOVERY_PUBLIC_KEYS)
        account_recovery=result['account_read_pacing_recovery']
        _require(type(account_recovery) is dict and
            frozenset(account_recovery)==ACCOUNT_RECOVERY_PUBLIC_KEYS,
            'ACCOUNT_READ_RECOVERY_SCHEMA')
        _require(account_recovery['source']=='TEMPORARY_ACCOUNT_READ_RECOVERY_FIXTURE' and
            account_recovery['passed'] is True and
            all(account_recovery[k] is True for k in RECOVERY_CHECKS),
            'ACCOUNT_READ_RECOVERY_FENCES')
        _require(all(account_recovery[k] is False for k in ACCOUNT_RECOVERY_FLAGS),
            'ACCOUNT_READ_RECOVERY_AUTHORITY')
        from nexus.paper_recovery_drill import PHASES as CRASH_PHASES,CHECKS as CRASH_CHECKS
        from nexus.paper_recovery_step import FLAGS as RECOVERY_FLAGS
        crash=result['bounded_recovery_crash_drill']
        _require(crash['mode']=='DISPOSABLE_BOUNDED_RECOVERY_CRASH_DRILL' and crash['source']=='SYNTHETIC_LOCAL_PROCESS_DEATH_FIXTURE' and crash['passed'] is True and crash['forced_process_exits']==5 and crash['fresh_process_reviews']==10 and crash['precommit_rollback_sidecars_observed'] is True,'RECOVERY_CRASH_SCOPE')
        _require([case['phase'] for case in crash['cases']]==list(CRASH_PHASES) and [case['injected_get_requests'] for case in crash['cases']]==[0,0,3,3,3] and all(all(case[k] is True for k in CRASH_CHECKS) for case in crash['cases']),'RECOVERY_CRASH_BOUNDARIES')
        _require(all(crash[k] is False for k in (*RECOVERY_FLAGS,'actual_provider_access','actual_vault_access')),'RECOVERY_CRASH_AUTHORITY')
        step=result['bounded_recovery_step']
        _require(step['source']=='TEMPORARY_BOUNDED_RECOVERY_STEP_FIXTURE' and step['steps_performed']==2 and step['get_requests']==4 and all(step[k] is True for k in ('passed','first_request_selected','next_request_selected','cooldown_review_unchanged','stale_head_prevented_io')),'BOUNDED_RECOVERY_STEP')
        _require(all(step[k] is False for k in (*RECOVERY_FLAGS,'actual_provider_access','actual_vault_access')),'BOUNDED_RECOVERY_STEP_AUTHORITY')
        submission=result['submission_admission']
        _require(all(submission[k] is True for k in ('admission_marker_replayed','admission_clock_floor_retained','legacy_marker_untimed')),'SUBMISSION_ADMISSION_HISTORY')
        _require(submission['source']=='TEMPORARY_LOCAL_SUBMISSION_ADMISSION_FIXTURE' and all(submission[k] is True for k in ('preflight_passive_no_authority','preflight_marked_requires_recovery','lookup_begin_clock_rollback','lookup_result_clock_rollback','retained_clock_rejected','rate_cooldown_rejected','rate_deadline_allows_marker_only','account_review_blocks_begin','marker_commit_observed','recovery_pair_reserved','duplicate_begin_rejected','revoked_admission_unchanged','pending_lookup_completion_reserved','terminal_lookup_releases_reserve','reopened_terminal_observation')),'SUBMISSION_ADMISSION_FENCES')
        _require(all(submission[k] is False for k in ('transport_invoked','routing_authorized','broker_connected','ledger_applied','broker_account_reconciled','live_orders_enabled','money_movement_enabled','release_approved')),'SUBMISSION_ADMISSION_AUTHORITY')
        transport=result['single_attempt_submission_transport']
        transport_checks=(
            'marker_committed_before_post','exactly_one_post','response_retained',
             'account_and_position_capacity_resampled',
             'post_reservation_risk_resampled',
             'post_reservation_asset_resampled',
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
             'response_observation_head_bound_to_post_budget',
             'post_budget_reservation_cold_replayed',
             'request_marker_cold_replayed',
             'reservation_admission_window_bound',
             'request_marker_admission_window_bound',
             'provider_budget_commit_durability_stops_before_post',
             'request_marker_commit_durability_stops_before_post',
             'response_observation_commit_durability_review_blocked',
             'response_budget_completion_commit_durability_stops_before_replay',
             'safety_closure_completion_process_control_preserved',
             'safety_closure_commit_durability_stops_before_replay',
             'active_process_control_survives_safety_closure_failure',
             'response_observation_cold_replayed',
             'response_budget_completion_cold_replayed',
             'post_response_persistence_stop_independent',
             'post_response_local_completion_stop_independent',
             'response_observation_completion_bracketed',
             'response_completion_window_bound',
             'not_sent_completion_window_bound',
             'outcome_unknown_completion_window_bound',
             'safety_closure_request_head_bracketed',
             'safety_closure_cold_replayed',
             'alpaca_post_budget_scope_required',
             'late_open_order_blocked_before_reservation',
             'foreign_position_blocked_before_reservation',
             'post_reservation_open_order_blocked_before_post',
             'late_risk_change_blocked_before_reservation',
             'post_reservation_risk_change_blocked_before_post',
             'post_reservation_asset_change_blocked_before_post',
             'exact_asset_flag_types_required',
             'final_provider_owner_reproved_before_post',
             'transport_loss_preserved_for_original_id_lookup','repeat_submission_blocked',
             'local_provider_post_budget_retained','output_never_sendable')
        transport_flags=('actual_provider_access','actual_vault_access',
            'broker_account_reconciled','spendable_funds_verified','ready_for_routing',
            'live_orders_enabled','money_movement_enabled','release_approved')
        _require(type(transport) is dict and
            frozenset(transport)==frozenset(('source','passed',*transport_checks,
                *transport_flags)), 'SUBMISSION_TRANSPORT_SCHEMA')
        _require(type(transport['source']) is str and
            transport['source']=='INJECTED_SINGLE_ATTEMPT_PAPER_SUBMISSION_FIXTURE' and
            transport['passed'] is True and
            all(transport[k] is True for k in transport_checks),
            'SUBMISSION_TRANSPORT_FENCES')
        _require(all(transport[k] is False for k in transport_flags),
            'SUBMISSION_TRANSPORT_AUTHORITY')
        from nexus.paper_provider_post_recovery import (
            CHECKS as POST_RECOVERY_CHECKS,
            FLAGS as POST_RECOVERY_FLAGS,
            PUBLIC_FIXTURE_KEYS as POST_RECOVERY_PUBLIC_KEYS)
        post_recovery=result['resolved_unknown_post_recovery']
        _require(type(post_recovery) is dict and
            frozenset(post_recovery)==POST_RECOVERY_PUBLIC_KEYS,
            'POST_RECOVERY_SCHEMA')
        _require(post_recovery['source']==
            'TEMPORARY_RESOLVED_UNKNOWN_POST_RECOVERY_FIXTURE' and
            post_recovery['passed'] is True and
            all(post_recovery[k] is True for k in POST_RECOVERY_CHECKS),
            'POST_RECOVERY_FENCES')
        native_groups=hasattr(builtins,'BaseExceptionGroup')
        _require(post_recovery['process_control_groups_supported'] is native_groups and
            post_recovery['write_process_control_group_preserved'] is native_groups and
            post_recovery['receipt_process_control_group_preserved'] is native_groups and
            post_recovery[
                'owner_finalization_process_control_group_preserved'] is
                    native_groups,
            'POST_RECOVERY_FENCES')
        _require(all(post_recovery[k] is False
            for k in POST_RECOVERY_FLAGS),
            'POST_RECOVERY_AUTHORITY')
        from nexus.paper_provider_post_interruption import (
            CHECKS as POST_INTERRUPTION_CHECKS,
            FLAGS as POST_INTERRUPTION_FLAGS,
            PUBLIC_FIXTURE_KEYS as POST_INTERRUPTION_PUBLIC_KEYS)
        post_interruption=result['replaced_owner_post_interruption']
        _require(type(post_interruption) is dict and
            frozenset(post_interruption)==POST_INTERRUPTION_PUBLIC_KEYS,
            'POST_INTERRUPTION_SCHEMA')
        _require(post_interruption['source']==
            'TEMPORARY_REPLACED_OWNER_INTERRUPTION_FIXTURE' and
            post_interruption['passed'] is True and
            all(post_interruption[k] is True
                for k in POST_INTERRUPTION_CHECKS),
            'POST_INTERRUPTION_FENCES')
        _require(
            post_interruption['process_control_groups_supported'] is
                native_groups and
            post_interruption['write_process_control_group_preserved'] is
                native_groups and
            post_interruption['receipt_process_control_group_preserved'] is
                native_groups and
            post_interruption[
                'owner_finalization_process_control_group_preserved'] is
                    native_groups,
            'POST_INTERRUPTION_FENCES')
        _require(all(post_interruption[k] is False
            for k in POST_INTERRUPTION_FLAGS),
            'POST_INTERRUPTION_AUTHORITY')
        from nexus.paper_provider_budget_recovery import (
            RECOVERY_CHECKS as PROVIDER_RECOVERY_CHECKS,
            RECOVERY_FLAGS as PROVIDER_RECOVERY_FLAGS,
            RECOVERY_PUBLIC_KEYS as PROVIDER_RECOVERY_PUBLIC_KEYS)
        read_recovery=result['provider_read_budget_recovery']
        _require(type(read_recovery) is dict and
            frozenset(read_recovery)==PROVIDER_RECOVERY_PUBLIC_KEYS,
            'PROVIDER_READ_RECOVERY_SCHEMA')
        _require(read_recovery['source']==
            'TEMPORARY_PROVIDER_READ_BUDGET_RECOVERY_FIXTURE' and
            read_recovery['passed'] is True and all(
                read_recovery[k] is True for k in PROVIDER_RECOVERY_CHECKS),
            'PROVIDER_READ_RECOVERY_FENCES')
        _require(all(read_recovery[k] is False
            for k in PROVIDER_RECOVERY_FLAGS),
            'PROVIDER_READ_RECOVERY_AUTHORITY')
        budget_ack=result['provider_budget_write_acknowledgement']
        from nexus.paper_provider_budget_ack_evidence import (
            CHECKS as BUDGET_ACK_CHECKS, FLAGS as BUDGET_ACK_FLAGS)
        _require(budget_ack['source']==
            'TEMPORARY_PROVIDER_BUDGET_ACK_FIXTURE' and
            budget_ack['passed'] is True and
            all(budget_ack[k] is True for k in BUDGET_ACK_CHECKS),
            'PROVIDER_BUDGET_ACK_FENCES')
        _require(all(budget_ack[k] is False for k in BUDGET_ACK_FLAGS),
            'PROVIDER_BUDGET_ACK_AUTHORITY')
        provider_read=result['provider_read_history_review']
        _require(provider_read['source']=='TEMPORARY_LOCAL_PROVIDER_READ_HISTORY_FIXTURE' and
            provider_read['passed'] is True and all(provider_read[k] is True for k in
            ('exact_provider_account_history','every_session_matched',
             'all_five_purposes_observed','changed_head_denied','journals_unchanged',
             'split_recovery_requires_both_sides','split_recovery_order_independent',
             'pending_histories_never_promote',
             'pending_account_cannot_hide_behind_complete_peer',
             'incomplete_account_cannot_hide_behind_complete_peer',
             'multi_account_reader_failure_rechecks_peer',
             'retained_receipt_source_mutation_denied',
             'retained_receipt_acknowledgement_replayed',
             'retained_receipt_recovery_inspection_preserves_process_control',
             'retained_receipt_read_finalization_preserves_process_control',
             'retained_receipt_write_finalization_preserves_process_control',
             'retained_receipt_object_scope_pinned',
             'retained_receipt_object_scope_preserves_process_control',
             'retained_receipt_fresh_failure_recoverable',
             'retained_receipt_initialization_failure_recoverable',
             'retained_receipt_commit_flush_failure_recoverable',
             'retained_receipt_commit_sync_preserves_process_control',
             'retained_receipt_commit_fingerprint_change_recoverable',
             'retained_receipt_commit_descriptor_tamper_recoverable',
             'retained_receipt_inspection_binding_pinned',
             'retained_receipt_connection_binding_pinned',
             'retained_receipt_connection_content_pinned',
             'retained_receipt_connection_content_continuity_pinned',
             'retained_receipt_write_connection_pinned',
             'retained_receipt_write_connection_content_pinned',
             'retained_receipt_write_connection_content_continuity_pinned',
             'retained_receipt_initialization_connection_pinned',
             'retained_receipt_initialization_identity_continuity_pinned',
             'retained_receipt_write_setup_content_pinned',
             'retained_receipt_connection_close_content_pinned',
             'retained_receipt_close_error_requires_explicit_recovery',
             'retained_receipt_read_close_error_requires_explicit_retry',
             'retained_receipt_parent_descriptor_boundary_respected',
             'journal_file_fingerprints_rechecked',
             'semantic_reader_failures_rechecked','output_never_authoritative')),
            'PROVIDER_READ_HISTORY_FENCES')
        from nexus.paper_provider_read_review import FLAGS as PROVIDER_READ_FLAGS
        _require(all(provider_read[k] is False for k in PROVIDER_READ_FLAGS),
            'PROVIDER_READ_HISTORY_AUTHORITY')
        account_read=result['account_read_history_review']
        from nexus.paper_read_review import CHECKS as ACCOUNT_READ_CHECKS,FLAGS as ACCOUNT_READ_FLAGS
        _require(account_read['source']=='TEMPORARY_INJECTED_MIXED_READ_REVIEW' and
            account_read['passed'] is True and
            all(account_read[k] is True for k in ACCOUNT_READ_CHECKS),
            'ACCOUNT_READ_HISTORY_FENCES')
        _require(all(account_read[k] is False for k in ACCOUNT_READ_FLAGS),
            'ACCOUNT_READ_HISTORY_AUTHORITY')
        post_review=result['provider_post_history_review']
        from nexus.paper_provider_post_review import (
            PUBLIC_FIXTURE_KEYS as POST_REVIEW_PUBLIC_KEYS)
        _require(type(post_review) is dict and
            set(post_review)==POST_REVIEW_PUBLIC_KEYS,
            'POST_HISTORY_REVIEW_SCHEMA')
        _require(post_review['source']=='TEMPORARY_LOCAL_PROVIDER_POST_HISTORY_REVIEW_FIXTURE' and
            post_review['passed'] is True and all(post_review[k] is True for k in
            ('exact_multi_account_history','every_attempt_bound','every_outcome_bound',
             'exact_terminal_recovery_history',
             'pre_submission_recovery_history_rejected',
             'journal_file_fingerprints_rechecked',
             'semantic_reader_failures_rechecked',
             'outcome_disagreement_requires_review','changed_head_denied',
             'omitted_account_requires_review','output_never_authoritative')),
            'POST_HISTORY_REVIEW_FENCES')
        from nexus.paper_provider_post_review import FLAGS as POST_REVIEW_FLAGS
        _require(all(post_review[k] is False for k in POST_REVIEW_FLAGS),
            'POST_HISTORY_REVIEW_AUTHORITY')
        post_activity=result['provider_post_activity_review']
        _require(post_activity['source']=='SYNTHETIC_LOCAL_PROVIDER_POST_ACTIVITY_FIXTURE' and
            post_activity['passed'] is True and all(post_activity[k] is True for k in
            ('recovered_unknown_bound_to_accepted_activity',
             'recovered_interruption_bound_to_accepted_activity',
             'not_sent_bound_without_activity','unresolved_unknown_requires_review',
             'journals_unchanged','journal_file_fingerprints_rechecked',
             'semantic_reader_failures_rechecked','output_never_authoritative')),
            'POST_ACTIVITY_REVIEW_FENCES')
        from nexus.paper_provider_post_activity_review import FLAGS as POST_ACTIVITY_FLAGS
        _require(all(post_activity[k] is False for k in POST_ACTIVITY_FLAGS),
            'POST_ACTIVITY_REVIEW_AUTHORITY')
        _require(result['completed_sessions'] == 3 and result['replayed_events'] == 6, 'PACING_HISTORY')
        _require(all(result[name] is True for name in ('cooldown_enforced', 'retry_after_retained',
            'authentication_block_retained', 'pending_read_not_auto_released',
            'explicit_owned_interruption_retained', 'interrupted_full_day_cooldown',
            'wal_read_rejected_before_sqlite','wal_write_rejected_before_conversion','wal_rejection_preserved_files')), 'PACING_FENCES')
        _require(result['broker_wide_quota_verified'] is False and result['ready_for_routing'] is False, 'PACING_AUTHORITY')
    if profile == 'activity_acceptance':
        activity_acceptance_checks=(
            'passed','missing_status_created_nothing',
            'precommit_death_retained_unbound_transition',
            'postcommit_death_replayed_bound_transition',
            'precommit_rollback_journal_observed',
            'fresh_process_journals_unchanged','fresh_process_vault_silent',
            'postcommit_latest_content_replayed',
            'postcommit_all_content_replayed',
            'postcommit_all_pacing_operations_typed',
            'postcommit_all_pacing_result_receipts_bound',
            'postcommit_all_pacing_request_targets_bound',
            'postcommit_all_normalized_results_bound',
            'acceptance_store_binding_pinned','acceptance_object_scope_pinned',
            'acceptance_cleanup_path_pinned',
            'acceptance_connection_binding_pinned',
            'acceptance_connection_content_pinned',
            'acceptance_read_close_requires_explicit_retry',
            'acceptance_connection_content_continuity_pinned',
            'acceptance_write_binding_pinned','acceptance_write_ack_replayed',
            'acceptance_write_connection_pinned',
            'acceptance_write_connection_content_pinned',
            'acceptance_write_connection_content_continuity_pinned',
            'acceptance_write_file_identity_pinned',
            'acceptance_write_committed_content_pinned',
            'acceptance_commit_durability_replayed',
            'acceptance_commit_sync_preserves_process_control',
            'activity_retention_commit_durability_replayed',
            'activity_retention_commit_sync_preserves_process_control',
            'acceptance_read_finalization_preserves_process_control',
            'acceptance_write_finalization_preserves_process_control',
            'acceptance_write_close_requires_explicit_recovery',
            'acceptance_initialization_identity_continuity_pinned',
            'acceptance_uncommitted_initialization_replayed',
            'acceptance_rebind_boundary_pinned',
            'legacy_normalized_result_not_invented',
            'legacy_normalized_history_preserved',
            'changed_creation_window_targets_refused',
            'changed_cursor_target_refused',
            'request_target_disagreement_history_preserved')
        activity_acceptance_authority_flags=(
            'actual_provider_access','actual_vault_access','source_attested',
            'activity_coverage_verified','fee_execution_links_verified',
            'broker_account_reconciled','spendable_funds_verified',
            'ready_for_routing','broker_connected','live_orders_enabled',
            'money_movement_enabled','release_approved')
        activity_acceptance_limitations=(
            'Temporary synthetic local journals and forced process exits '
            'only. Full-file-set fingerprints cover the three main files '
            'and their rollback/WAL/shared-memory sidecars; replaying both '
            'accepted content records and exact journal transitions '
            'demonstrates only SQLite commit-boundary and local-history '
            'consistency for cooperating files, not provider causality, '
            'source or activity coverage, fee links, account reconciliation, '
            'broker-wide ownership, funds, routing or release acceptance.')
        _require(type(result) is dict and
            set(result)==set((
                'mode','source','accepted_transitions_after_commit',
                'limitations',*activity_acceptance_checks,
                *activity_acceptance_authority_flags)),
            'ACTIVITY_ACCEPTANCE_SCHEMA')
        _require(result['mode']==
                'DISPOSABLE_CROSS_JOURNAL_ACTIVITY_ACCEPTANCE_RECOVERY' and
            result['source']=='SYNTHETIC_LOCAL_PROCESS_DEATH_FIXTURE' and
            result['accepted_transitions_after_commit']==2 and
            result['limitations']==activity_acceptance_limitations,
            'ACTIVITY_ACCEPTANCE_SCOPE')
        _require(all(result[name] is True for name in
            activity_acceptance_checks), 'ACTIVITY_ACCEPTANCE_RECOVERY')
        _require(all(result[name] is False for name in
            activity_acceptance_authority_flags),
            'ACTIVITY_ACCEPTANCE_AUTHORITY')
    if profile == 'reconciliation_acceptance':
        reconciliation_checks=(
            'passed','repeat_review_matches','stability_guard_repeat_matches',
            'journal_file_fingerprints_rechecked',
            'journal_file_identities_rechecked',
            'journal_store_bindings_rechecked',
            'selected_journal_leaf_links_rejected',
            'semantic_reader_failures_rechecked',
            'identity_replacement_failure_rejected','store_retarget_rejected',
            'journals_unchanged','unbound_history_rejected',
            'continuation_required_history_rejected',
            'out_of_window_observations_rejected',
            'declared_windows_cover_observation_envelope',
            'stability_guard_bound','declared_source_mismatch_rejected',
            'guard_declared_sources_agree','changed_guard_balance_rejected',
            'unavailable_position_balance_rejected',
            'cash_buying_power_divergence_rejected',
            'unordered_guard_windows_rejected',
            'outer_guard_window_coverage_rejected',
            'guard_retained_fill_events_absent',
            'guard_collection_observed_fill_events_absent',
            'late_collected_historical_fill_rejected',
            'guard_collection_observed_fee_events_absent',
            'late_collected_historical_fee_rejected',
            'guard_retained_fee_date_overlaps_absent',
            'guard_fee_date_overlap_detected','exact_activity_head_bound',
            'complete_accepted_history_replayed','legacy_baseline_absent',
            'complete_pacing_sessions_accepted',
            'accepted_pacing_operations_typed',
            'accepted_pacing_result_receipts_bound',
            'accepted_pacing_request_targets_bound',
            'complete_retained_batches_accepted',
            'complete_collection_observations_accepted',
            'all_collection_cursor_sequences_complete',
            'observation_arithmetic_evaluated','private_scope_omitted')
        reconciliation_authority_flags=(
            'guard_balance_instants_verified',
            'guard_observation_windows_verified_quiet',
            'requested_window_boundaries_verified','actual_provider_access',
            'actual_vault_access','broker_account_reconciled',
            'spendable_funds_verified','ready_for_routing','broker_connected',
            'live_orders_enabled','money_movement_enabled','release_approved')
        response_review_checks=(
            'review_checked','private_file_set_rechecked',
            'semantic_reader_failures_rechecked','source_files_preserved')
        response_review_authority_flags=(
            'source_attested','source_coverage_verified',
            'activity_coverage_verified','fee_coverage_complete',
            'fee_execution_links_verified','holds_reconciled',
            'broker_account_reconciled','spendable_funds_verified',
            'ready_for_routing','broker_connected','ledger_applied',
            'live_orders_enabled','money_movement_enabled','automatic_retry',
            'automatic_continuation','release_approved')
        account_evidence_checks=(
            'component_heads_bound','original_terms_and_two_fills_checked',
            'observation_arithmetic_evaluated',
            'gross_only_zero_difference_observed',
            'changed_balance_difference_preserved',
            'zero_fee_records_not_promoted','repeat_review_matches',
            'current_head_review_matches','public_summary_checked',
            'stability_guard_bound','guarded_repeat_review_matches',
            'guarded_current_head_review_matches',
            'guarded_public_summary_checked',
            'guarded_declared_source_summary_checked',
            'guarded_collection_timing_summary_checked',
            'journal_file_fingerprints_rechecked',
            'semantic_reader_failures_rechecked','journals_unchanged')
        account_evidence_authority_flags=(
            *response_review_authority_flags,'admission_reserved',
            'requested_window_boundaries_verified','balance_instants_verified',
            'observation_windows_verified_quiet','atomic_snapshot',
            'automatic_submission','fee_posting_interval_verified',
            'fee_debits_allocated_to_interval',
            'fee_reserved_funding_verified','actual_provider_access',
            'actual_vault_access')
        response_bundle_checks=(
            'exact_adjacent_sessions_bound','full_private_file_set_rechecked',
            'semantic_reader_failures_rechecked',
            'semantic_reader_mutation_rejected',
            'exact_account_response_replayed','exact_activity_response_replayed',
            'bounded_adjacent_session_start_gap',
            'component_session_timing_envelopes_match',
            'adjacent_account_fields_match','overlapping_order_identities_match',
            'shared_order_identity_bound','overlapping_order_progress_monotonic',
            'shared_order_progress_bound','overlapping_order_fill_deltas_bound',
            'retained_fill_limit_prices_checked',
            'activity_only_order_average_limit_prices_checked',
            'complete_activity_only_fill_averages_checked',
            'unobserved_activity_fill_average_limits_checked',
            'activity_only_fill_order_update_bounds_checked',
            'retained_fill_type_remainders_checked',
            'retained_activity_fill_deltas_checked',
            'retained_activity_order_fill_semantics_bound',
            'shared_order_fill_delta_bound',
            'overlapping_order_fill_activities_partitioned',
            'shared_order_fill_partition_bound',
            'repeated_cumulative_fill_state_rejected',
            'cumulative_fill_time_regression_rejected',
            'cumulative_fill_remaining_conflict_rejected',
            'fill_requested_quantity_disagreement_rejected',
            'activity_requested_quantity_changed_rejected',
            'activity_limit_price_changed_rejected',
            'fill_limit_price_disagreement_rejected',
            'partial_fill_without_remainder_rejected',
            'terminal_fill_with_remainder_rejected',
            'activity_only_order_fill_semantic_disagreement_rejected',
            'activity_only_fill_chain_gap_rejected',
            'activity_only_fill_after_order_update_rejected',
            'activity_only_average_limit_disagreement_rejected',
            'activity_only_complete_fill_average_disagreement_rejected',
            'activity_only_unobserved_average_limit_disagreement_rejected',
            'activity_only_unobserved_average_invalid_rejected',
            'filled_status_quantity_disagreement_rejected',
            'completion_status_disagreement_rejected',
            'reported_fee_references_consistent','reported_fee_reference_bound',
            'reported_fee_exact_timestamp_chronology_checked',
            'reported_fee_exact_timestamp_capture_upper_bound_checked',
            'retained_fee_exact_timestamp_capture_upper_bound_checked',
            'retained_order_update_capture_upper_bound_checked',
            'reported_account_order_update_capture_upper_bound_checked',
            'retained_order_update_collection_start_upper_bound_checked',
            'retained_fill_timestamp_capture_upper_bound_checked',
            'retained_exact_activity_capture_upper_bound_checked',
            'retained_fill_timestamp_page_receipt_upper_bound_checked',
            'retained_fee_exact_timestamp_page_receipt_upper_bound_checked',
            'retained_exact_activity_page_receipt_upper_bound_checked',
            'page_receipt_exact_activity_scope_bound',
            'unreferenced_fee_capture_scope_bound',
            'reported_fee_date_only_scope_preserved',
            'fee_date_before_fill_day_rejected','repeat_review_matches',
            'changed_activity_response_rejected',
            'adjacent_account_discontinuity_rejected',
            'cross_response_order_identity_conflict_rejected',
            'cross_response_order_time_regression_rejected',
            'cross_response_order_fill_regression_rejected',
            'cross_response_order_status_regression_rejected',
            'cross_response_order_fill_activity_missing_rejected',
            'cross_response_order_fill_activity_gap_rejected',
            'cross_response_order_fill_activity_time_rejected',
            'cross_response_order_fill_average_disagreement_rejected',
            'late_historical_fill_activity_rejected',
            'fee_execution_reference_unknown_rejected',
            'fee_reference_disagreement_rejected','fee_reference_partial_rejected',
            'fee_timestamp_before_fill_rejected','fee_timestamp_after_capture_rejected',
            'order_update_after_capture_rejected',
            'account_order_update_after_capture_rejected',
            'order_update_after_collection_start_rejected',
            'fill_timestamp_after_capture_rejected',
            'fill_timestamp_after_page_receipt_rejected',
            'fee_timestamp_after_page_receipt_rejected',
            'unreferenced_fee_timestamp_after_capture_rejected',
            'delayed_adjacent_session_rejected','outside_session_timing_rejected',
            'session_tail_required','journals_unchanged')
        response_bundle_authority_flags=(
            *response_review_authority_flags,'actual_provider_access',
            'actual_vault_access')
        transport_matrix_checks=(
            'get_auth_denial_review_bound','get_lost_acknowledgement_replayed',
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
            'all_component_schemas_exact','all_external_authority_denied')
        transport_matrix_authority_flags=(
            'actual_provider_access','actual_vault_access',
            'actual_stream_connection','actual_storage_retained',
            'provider_source_attested','stream_delivery_verified',
            'broker_wide_quota_verified','distributed_ownership_verified',
            'native_power_loss_durability_verified',
            'broker_account_reconciled','spendable_funds_verified',
            'fee_coverage_complete','historical_replay_complete',
            'ready_for_routing','live_orders_enabled','money_movement_enabled',
            'release_approved')
        transport_matrix_limitations=(
            'Exact-schema composition of disposable injected POST, GET and '
            'Activity SSE fixtures only. It proves that the reviewed local '
            'treatments cover single-attempt admission, unknown outcomes, '
            'lost acknowledgements, explicit recovery, bounded pacing, '
            'emergency-stop revocation and cold replay together. Canonical '
            'SHA-256 references identify the exact validated public component '
            'dictionaries, but do not attest their execution or origin. It '
            'does not '
            'attest provider identity, an authorized paper account, '
            'credentials, source delivery, broker-wide quotas, native '
            'durability, fees, funds, holdings, routing, sustained operation, '
            'performance, profitability or release acceptance.')
        reconciliation_component_keys=frozenset((
            'account_evidence_bundle', 'exact_account_response',
            'exact_activity_response', 'exact_response_bundle',
            'provider_post_reconciliation', 'provider_post_fee_references',
            'provider_post_known_fee_reserve', 'transport_uncertainty_matrix',
            'supplied_activity_sse_links',
            'supplied_activity_sse_reconnect',
            'private_activity_sse_cursor_store',
            'supplied_activity_sse_wire_session',
            'explicit_activity_sse_transport',
            'explicit_activity_sse_checkpoint',
            'explicit_activity_sse_reconnect_budget',
            'installed_activity_sse_acceptance',
            'installed_activity_sse_failure_recovery',
            'installed_activity_sse_explicit_retry',
            'installed_activity_sse_revoked_retry',
            'installed_activity_sse_rotated_inflight'))
        _require(type(result) is dict and set(result)==
            set(('source',*reconciliation_checks,
                *reconciliation_authority_flags)) |
                reconciliation_component_keys,
            'RECONCILIATION_ACCEPTANCE_SCHEMA')
        bundle=result['account_evidence_bundle']
        _require(type(bundle) is dict and set(bundle)==set((
            'source','passed',*account_evidence_checks,
            *account_evidence_authority_flags)),
            'ACCOUNT_EVIDENCE_BUNDLE_SCHEMA')
        _require(
            bundle['source']==
                'SYNTHETIC_LOCAL_ACCOUNT_EVIDENCE_BUNDLE_FIXTURE' and
            all(bundle[k] is True for k in
                ('passed',*account_evidence_checks)),
            'ACCOUNT_EVIDENCE_BUNDLE')
        _require(all(bundle[k] is False for k in
            account_evidence_authority_flags),
            'ACCOUNT_EVIDENCE_BUNDLE_AUTHORITY')
        account_response=result['exact_account_response']
        _require(type(account_response) is dict and
            set(account_response)==set((
                'source','passed',*response_review_checks,
                *response_review_authority_flags)),
            'EXACT_ACCOUNT_RESPONSE_SCHEMA')
        _require(
            account_response['source']==
            'TEMPORARY_INJECTED_ACCOUNT_RESPONSE_REVIEW' and
            account_response['passed'] is True and
            all(account_response[key] is True
                for key in response_review_checks),
            'EXACT_ACCOUNT_RESPONSE')
        _require(all(account_response[key] is False
            for key in response_review_authority_flags),
            'EXACT_ACCOUNT_RESPONSE_AUTHORITY')
        activity_response=result['exact_activity_response']
        _require(type(activity_response) is dict and
            set(activity_response)==set((
                'source','passed',*response_review_checks,
                *response_review_authority_flags)),
            'EXACT_ACTIVITY_RESPONSE_SCHEMA')
        _require(
            activity_response['source']==
            'TEMPORARY_INJECTED_ACTIVITY_RESPONSE_REVIEW' and
            activity_response['passed'] is True and
            all(activity_response[key] is True
                for key in response_review_checks),
            'EXACT_ACTIVITY_RESPONSE')
        _require(all(activity_response[key] is False
            for key in response_review_authority_flags),
            'EXACT_ACTIVITY_RESPONSE_AUTHORITY')
        provider_post_authority_flags=(
            'actual_provider_access','actual_vault_access','source_attested',
            'broker_wide_quota_verified','distributed_ownership_verified',
            'broker_account_reconciled','spendable_funds_verified',
            'ready_for_routing','live_orders_enabled','money_movement_enabled',
            'release_approved','activity_coverage_verified',
            'fee_coverage_complete','fee_execution_links_verified',
            'holds_reconciled','ledger_applied','broker_connected',
            'automatic_retry','admission_reserved','automatic_continuation',
            'requested_window_boundaries_verified','automatic_recovery',
            'source_coverage_verified','balance_instants_verified',
            'observation_windows_verified_quiet','atomic_snapshot',
            'automatic_submission','fee_posting_interval_verified',
            'fee_debits_allocated_to_interval',
            'fee_reserved_funding_verified','provider_account_accepted',
            'balance_reconciled')
        post_reconciliation_checks=(
            'exact_post_activity_bound','guarded_account_evidence_bound',
            'accepted_history_replayed','gross_only_residual_checked',
            'journal_file_fingerprints_rechecked',
            'final_output_hash_rechecked',
            'semantic_reader_failures_rechecked',
            'unresolved_unknown_rejected','repeat_review_matches',
            'journals_unchanged','output_never_authoritative')
        post_reconciliation=result['provider_post_reconciliation']
        _require(type(post_reconciliation) is dict and
            set(post_reconciliation)==set((
                'source','passed',*post_reconciliation_checks,
                *provider_post_authority_flags)),
            'PROVIDER_POST_RECONCILIATION_SCHEMA')
        _require(
            post_reconciliation['source']==
            'SYNTHETIC_LOCAL_PROVIDER_POST_RECONCILIATION_FIXTURE' and
            all(post_reconciliation[k] is True for k in
                ('passed',*post_reconciliation_checks)),
            'PROVIDER_POST_RECONCILIATION')
        _require(all(post_reconciliation[k] is False for k in
            provider_post_authority_flags),
            'PROVIDER_POST_RECONCILIATION_AUTHORITY')
        post_fee_checks=(
            'post_reconciliation_bound','complete_accepted_history_replayed',
            'accepted_receipt_partition_complete',
            'all_retained_fees_explicitly_referenced',
            'references_resolve_to_accepted_original_fills',
            'journal_file_fingerprints_rechecked',
            'semantic_reader_failures_rechecked','date_only_scope_preserved',
            'date_before_fill_day_rejected',
            'missing_fee_history_rejected','unreferenced_fee_rejected',
            'unknown_execution_reference_rejected','repeat_review_matches',
            'journals_unchanged','output_never_authoritative')
        post_fee_authority_flags=(
            *provider_post_authority_flags,'retained_fee_references_verified')
        post_fees=result['provider_post_fee_references']
        _require(type(post_fees) is dict and
            set(post_fees)==set((
                'source','passed',*post_fee_checks,
                *post_fee_authority_flags)),
            'PROVIDER_POST_FEE_REFERENCES_SCHEMA')
        _require(
            post_fees['source']==
            'SYNTHETIC_LOCAL_PROVIDER_POST_FEE_REFERENCE_FIXTURE' and
            all(post_fees[k] is True for k in
                ('passed',*post_fee_checks)),
            'PROVIDER_POST_FEE_REFERENCES')
        _require(all(post_fees[k] is False for k in
            post_fee_authority_flags),
            'PROVIDER_POST_FEE_REFERENCES_AUTHORITY')
        post_fee_reserve_checks=(
            'fee_reference_component_bound',
            'retained_known_fee_reservations_applied',
            'retained_known_fee_debits_covered',
            'known_fee_adjusted_closing_balances_match',
            'journal_file_fingerprints_rechecked',
            'semantic_reader_failures_rechecked',
            'balance_disagreement_rejected',
            'insufficient_known_fee_funding_rejected',
            'missing_fee_history_rejected',
            'partial_fill_fee_history_rejected','primary_replay_matches',
            'repeat_review_matches','journals_unchanged',
            'output_never_authoritative')
        post_fee_reserve_authority_flags=(
            *post_fee_authority_flags,'known_fee_coverage_complete',
            'known_fee_posting_verified','retained_fee_reserve_path_verified')
        post_fee_reserve=result['provider_post_known_fee_reserve']
        _require(type(post_fee_reserve) is dict and
            set(post_fee_reserve)==set((
                'source','passed',*post_fee_reserve_checks,
                *post_fee_reserve_authority_flags)),
            'PROVIDER_POST_KNOWN_FEE_RESERVE_SCHEMA')
        _require(
            post_fee_reserve['source']==
            'SYNTHETIC_LOCAL_PROVIDER_POST_KNOWN_FEE_RESERVE_FIXTURE' and
            all(post_fee_reserve[k] is True for k in
                ('passed',*post_fee_reserve_checks)),
            'PROVIDER_POST_KNOWN_FEE_RESERVE')
        _require(all(post_fee_reserve[k] is False for k in
            post_fee_reserve_authority_flags),
            'PROVIDER_POST_KNOWN_FEE_RESERVE_AUTHORITY')
        transport_matrix=result['transport_uncertainty_matrix']
        # Consumer-owned values bind this saved release result to the exact
        # deterministic public reports reviewed by the matrix.  Do not import
        # producer constants here: producer-controlled expected values would
        # let a coordinated result/schema mutation authorize itself.
        transport_component_sha256={
            'get_recovery':
                '2d3f697b15240e99e57ee5dbea5cc0147fca0839f47c40ba373e63a2d3119515',
            'post_transport':
                '022eb6f5cda27b2081f1945b0522198b2013d4e7b656d19a146f7b2fbd451450',
            'post_recovery':
                '7873da1035a045985f6dd64f8b149c4c465dc604d7886b30c78308dc1f155e74',
            'post_interruption':
                '86dacf1fe3dc4238671f397d0dad5a3e7c637808d12bfdeaaae28a5f8390c5a7',
            'sse_reconnect':
                '1919b3d3fbcc41992557e59d4991db5ad472e684f4f542c8252b69c9d5b1a9ca',
            'get_revocation':
                '4957d2e45956002b09e5cd668e83a755bc4f81d73c0859020812672cf586a4d7',
            'get_credential_revocation':
                '7899c138b3251aadd118517d384c3547cabaa9feb625728ff022d33a4d8e0cb2'}
        _require(type(transport_matrix) is dict and
            set(transport_matrix)==set((
                'mode','source','passed','surfaces_verified',
                'component_report_sha256',
                *transport_matrix_checks,*transport_matrix_authority_flags,
                'limitations')),
            'TRANSPORT_UNCERTAINTY_MATRIX_SCHEMA')
        component_report_sha256=transport_matrix[
            'component_report_sha256']
        _require(
            transport_matrix['mode']==
                'OFFLINE_PAPER_TRANSPORT_UNCERTAINTY_MATRIX' and
            transport_matrix['source']==
                'SYNTHETIC_LOCAL_POST_GET_SSE_UNCERTAINTY_MATRIX' and
            transport_matrix['passed'] is True and
            type(transport_matrix['surfaces_verified']) is int and
            transport_matrix['surfaces_verified']==3 and
            type(component_report_sha256) is dict and
            set(component_report_sha256)==set(transport_component_sha256) and
            all(type(value) is str and
                re.fullmatch(r'[0-9a-f]{64}',value) is not None
                for value in component_report_sha256.values()) and
            component_report_sha256==transport_component_sha256 and
            all(transport_matrix[key] is True
                for key in transport_matrix_checks) and
            transport_matrix['limitations']==transport_matrix_limitations,
            'TRANSPORT_UNCERTAINTY_MATRIX')
        _require(all(transport_matrix[key] is False
            for key in transport_matrix_authority_flags),
            'TRANSPORT_UNCERTAINTY_MATRIX_AUTHORITY')
        activity_sse_base_authority_flags=(
            'provider_source_attested','activity_stream_entitled',
            'stream_delivery_verified','cursor_durability_verified',
            'reconnect_coverage_verified','parallel_legacy_equivalence_verified',
            'fee_coverage_complete','fee_posting_interval_verified',
            'holds_verified','settled_funds_verified',
            'spendable_funds_verified','broker_account_reconciled',
            'ready_for_routing','live_orders_enabled','money_movement_enabled',
            'release_approved')
        activity_sse_checks=(
            'strict_cursor_and_identity','exact_parent_link_bound',
            'unsupported_corrections_and_bulk_fees_refused',
            'unknown_parent_refused','cursor_regression_refused',
            'output_never_authoritative')
        activity_sse_authority_flags=(
            *activity_sse_base_authority_flags,'actual_provider_access',
            'actual_vault_access')
        activity_sse=result['supplied_activity_sse_links']
        _require(type(activity_sse) is dict and set(activity_sse)==set((
            'source','passed',*activity_sse_checks,
            *activity_sse_authority_flags)),
            'SUPPLIED_ACTIVITY_SSE_LINKS_SCHEMA')
        _require(activity_sse['source']==
            'SYNTHETIC_SUPPLIED_ACTIVITY_SSE_LINK_FIXTURE' and
            all(activity_sse[k] is True for k in
                ('passed',*activity_sse_checks)),
            'SUPPLIED_ACTIVITY_SSE_LINKS')
        _require(all(activity_sse[k] is False for k in
            activity_sse_authority_flags),
            'SUPPLIED_ACTIVITY_SSE_LINKS_AUTHORITY')
        reconnect_checks=(
            'exact_since_id_reused','duplicate_redelivery_idempotent',
            'forward_cursor_advanced','fee_links_rechecked',
            'output_never_authoritative')
        reconnect_authority_flags=(
            *activity_sse_base_authority_flags,'cursor_persisted_durably',
            'actual_reconnect_performed','automatic_backoff_verified',
            'slow_consumer_recovery_verified','historical_replay_complete',
            'actual_provider_access','actual_vault_access',
            'actual_storage_access')
        reconnect=result['supplied_activity_sse_reconnect']
        _require(type(reconnect) is dict and set(reconnect)==set((
            'source','passed',*reconnect_checks,*reconnect_authority_flags)),
            'SUPPLIED_ACTIVITY_SSE_RECONNECT_SCHEMA')
        _require(reconnect['source']==
            'SYNTHETIC_SUPPLIED_ACTIVITY_SSE_RECONNECT_FIXTURE' and
            all(reconnect[k] is True for k in ('passed',*reconnect_checks)),
            'SUPPLIED_ACTIVITY_SSE_RECONNECT')
        _require(all(reconnect[k] is False for k in
            reconnect_authority_flags),
            'SUPPLIED_ACTIVITY_SSE_RECONNECT_AUTHORITY')
        cursor_checks=(
            'review_fixture_passed','checkpoint_committed',
            'cold_restart_recovers_cursor','exact_stale_head_replay_idempotent',
            'commit_durability_failure_replays_exactly',
            'commit_sync_preserves_process_control','output_never_authoritative')
        cursor_authority_flags=(
            'actual_provider_access','actual_vault_access',
            'actual_stream_connection','provider_source_attested',
            'stream_delivery_verified','historical_replay_complete',
            'native_power_loss_durability_verified','fee_coverage_complete',
            'broker_account_reconciled','ready_for_routing',
            'live_orders_enabled','money_movement_enabled','release_approved')
        cursor=result['private_activity_sse_cursor_store']
        _require(type(cursor) is dict and set(cursor)==set((
            'source','passed','actual_storage_retained',*cursor_checks,
            *cursor_authority_flags)),
            'PRIVATE_ACTIVITY_SSE_CURSOR_STORE_SCHEMA')
        _require(cursor['source']==
            'TEMPORARY_PRIVATE_ACTIVITY_SSE_CURSOR_STORE_FIXTURE' and
            all(cursor[k] is True for k in ('passed',*cursor_checks)) and
            cursor['actual_storage_retained'] is False,
            'PRIVATE_ACTIVITY_SSE_CURSOR_STORE')
        _require(all(cursor[k] is False for k in cursor_authority_flags),
            'PRIVATE_ACTIVITY_SSE_CURSOR_STORE_AUTHORITY')
        wire_checks=(
            'exact_since_id_target_bound',
            'arbitrary_chunk_boundaries_reassembled',
            'heartbeat_and_linked_events_reviewed',
            'slow_consumer_requires_reconnect',
            'internal_error_requires_reconnect','output_never_authoritative')
        wire_authority_flags=(
            *activity_sse_base_authority_flags,'actual_provider_access',
            'actual_vault_access','actual_stream_connection',
            'authenticated_session_verified','response_source_attested',
            'cursor_checkpoint_eligible','automatic_reconnect_performed',
            'automatic_backoff_verified','slow_consumer_recovery_verified',
            'historical_replay_complete','actual_storage_access')
        wire=result['supplied_activity_sse_wire_session']
        _require(type(wire) is dict and set(wire)==set((
            'source','passed',*wire_checks,*wire_authority_flags)),
            'SUPPLIED_ACTIVITY_SSE_WIRE_SESSION_SCHEMA')
        _require(wire['source']==
            'SYNTHETIC_SUPPLIED_ACTIVITY_SSE_WIRE_FIXTURE' and
            all(wire[k] is True for k in ('passed',*wire_checks)),
            'SUPPLIED_ACTIVITY_SSE_WIRE_SESSION')
        _require(all(wire[k] is False for k in wire_authority_flags),
            'SUPPLIED_ACTIVITY_SSE_WIRE_SESSION_AUTHORITY')
        transport_checks=(
            'exact_single_get','fixed_activity_target','fixed_stream_headers',
            'bounded_segment_reviewed','injected_response_closed',
            'failed_scope_cleanup_preserves_failure',
            'failed_entry_response_closed',
            'failed_http_cleanup_preserves_backoff',
            'failed_redirect_cleanup_preserves_denial',
            'late_pre_open_safety_vetoes_network_silent',
            'late_pre_open_time_budget_network_silent',
            'no_identifier_or_credential_echo','no_automatic_continuation',
            'output_never_authoritative')
        transport_authority_flags=(
            'actual_provider_access','actual_stream_connection',
            'actual_vault_access','ready_for_routing','live_orders_enabled',
            'money_movement_enabled','release_approved')
        transport=result['explicit_activity_sse_transport']
        _require(type(transport) is dict and set(transport)==set((
            'source','passed','injected_get_requests',*transport_checks,
            *transport_authority_flags)),
            'EXPLICIT_ACTIVITY_SSE_TRANSPORT_SCHEMA')
        _require(transport['source']==
            'SYNTHETIC_INJECTED_ACTIVITY_SSE_TRANSPORT_FIXTURE' and
            all(transport[k] is True for k in
                ('passed',*transport_checks)) and
            transport['injected_get_requests']==1,
            'EXPLICIT_ACTIVITY_SSE_TRANSPORT')
        _require(all(transport[k] is False for k in
            transport_authority_flags),
            'EXPLICIT_ACTIVITY_SSE_TRANSPORT_AUTHORITY')
        checkpoint_checks=(
            'single_injected_get','duplicate_redelivery_and_advance',
            'exact_head_checkpoint_committed','checkpoint_store_scope_pinned',
            'checkpoint_exception_scope_pinned',
            'semantic_review_exception_scope_pinned',
            'malformed_checkpoint_acknowledgement_retained',
            'cold_checkpoint_binding_disagreement_retained',
            'cursor_file_replacement_rejected',
            'cursor_directory_creation_rejected',
            'transport_boundary_rejects_promoted_acknowledgement',
            'no_private_identifier_or_credential_echo',
            'no_automatic_or_financial_authority')
        checkpoint_authority_flags=(
            'provider_source_attested','stream_delivery_verified',
            'historical_replay_complete','native_power_loss_durability_verified',
            'fee_coverage_complete','broker_account_reconciled',
            'ready_for_routing','live_orders_enabled','money_movement_enabled',
            'release_approved','actual_provider_access',
            'actual_stream_connection','actual_vault_access')
        checkpoint=result['explicit_activity_sse_checkpoint']
        _require(type(checkpoint) is dict and set(checkpoint)==set((
            'source','passed','actual_storage_retained',*checkpoint_checks,
            *checkpoint_authority_flags)),
            'EXPLICIT_ACTIVITY_SSE_CHECKPOINT_SCHEMA')
        _require(checkpoint['source']==
            'TEMPORARY_INJECTED_ACTIVITY_SSE_CHECKPOINT_FIXTURE' and
            all(checkpoint[k] is True for k in
                ('passed',*checkpoint_checks)) and
            checkpoint['actual_storage_retained'] is False,
            'EXPLICIT_ACTIVITY_SSE_CHECKPOINT')
        _require(all(checkpoint[k] is False for k in
            checkpoint_authority_flags),
            'EXPLICIT_ACTIVITY_SSE_CHECKPOINT_AUTHORITY')
        reconnect_budget=result['explicit_activity_sse_reconnect_budget']
        reconnect_budget_checks=(
                'first_failure_retained_without_retry',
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
                'no_sleep_loop_or_financial_authority',
                'no_private_identifier_or_credential_echo')
        reconnect_budget_authority_flags=(
            'provider_source_attested','stream_delivery_verified',
            'historical_replay_complete','native_power_loss_durability_verified',
            'fee_coverage_complete','broker_account_reconciled',
            'ready_for_routing','live_orders_enabled','money_movement_enabled',
            'release_approved','actual_provider_access',
            'actual_stream_connection','actual_vault_access')
        reconnect_budget_keys={
            'source','passed','actual_storage_retained',
            *reconnect_budget_checks,*reconnect_budget_authority_flags}
        _require(type(reconnect_budget) is dict and
            set(reconnect_budget) == reconnect_budget_keys,
            'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET_SCHEMA')
        _require(type(reconnect_budget) is dict and
            reconnect_budget.get('source') ==
                'TEMPORARY_INJECTED_ACTIVITY_SSE_RECONNECT_BUDGET_FIXTURE' and
            reconnect_budget.get('actual_storage_retained') is False,
            'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET_ENVELOPE')
        # Keep the externally visible diagnostic finite and privacy-safe while
        # identifying the exact synthetic invariant that failed.  Never append
        # values, exception text, paths or provider data to this fixed code.
        for key in reconnect_budget_checks:
            _require(reconnect_budget.get(key) is True,
                'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET_' + key.upper())
        _require(reconnect_budget.get('passed') is True,
            'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET_PASSED')
        _require(all(reconnect_budget[k] is False for k in
            reconnect_budget_authority_flags),
            'EXPLICIT_ACTIVITY_SSE_RECONNECT_BUDGET_AUTHORITY')
        installed_sse_authority_flags=(
            'provider_source_attested','activity_coverage_verified',
            'fee_execution_links_verified','broker_account_reconciled',
            'spendable_funds_verified','ready_for_routing','broker_connected',
            'live_orders_enabled','money_movement_enabled','release_approved',
            'actual_provider_access','actual_stream_connection')
        installed_sse_common_keys=frozenset((
            'source','passed','retained_private_evidence_published',
            'historical_or_synthetic_performance_predicts_profit',
            *installed_sse_authority_flags))
        installed_sse_checks=(
            'one_injected_get_completed','installed_result_review_required',
            'injected_source_remains_unattested',
            'exact_replay_counts_retained',
            'checkpoint_and_restart_claims_retained',
            'cold_restart_replays_completed_state',
            'completed_state_denies_second_attempt',
            'fresh_process_journals_unchanged','fresh_process_vault_silent',
            'fresh_process_network_silent','private_input_unchanged',
            'no_order_journal_created','no_automatic_retry')
        installed_sse=result['installed_activity_sse_acceptance']
        _require(type(installed_sse) is dict and set(installed_sse)==
            installed_sse_common_keys|frozenset(installed_sse_checks),
            'INSTALLED_ACTIVITY_SSE_ACCEPTANCE_SCHEMA')
        _require(installed_sse['source']==
            'SYNTHETIC_INSTALLED_ACTIVITY_SSE_ACCEPTANCE_FIXTURE' and
            all(installed_sse[k] is True for k in
                ('passed',*installed_sse_checks)) and
            installed_sse['retained_private_evidence_published'] is False and
            installed_sse[
                'historical_or_synthetic_performance_predicts_profit'] is False,
            'INSTALLED_ACTIVITY_SSE_ACCEPTANCE')
        _require(all(installed_sse[k] is False for k in
            installed_sse_authority_flags),
            'INSTALLED_ACTIVITY_SSE_ACCEPTANCE_AUTHORITY')
        installed_sse_failure_checks=(
            'one_injected_failed_get','installed_failure_is_fixed_diagnostic',
            'failed_attempt_retained_for_restart',
            'before_due_restart_denies_attempt',
            'due_restart_requires_explicit_attempt',
            'independent_stop_process_is_local_only',
            'stopped_restart_denies_due_attempt',
            'cold_statuses_are_vault_silent',
            'cold_statuses_are_network_silent',
            'failed_journals_remain_unchanged','private_input_unchanged',
            'no_order_journal_created_before_explicit_stop',
            'no_automatic_retry_or_continuation')
        installed_sse_failure=result['installed_activity_sse_failure_recovery']
        _require(type(installed_sse_failure) is dict and
            set(installed_sse_failure)==installed_sse_common_keys|
                frozenset(installed_sse_failure_checks),
            'INSTALLED_ACTIVITY_SSE_FAILURE_RECOVERY_SCHEMA')
        _require(installed_sse_failure['source']==
            'SYNTHETIC_INSTALLED_ACTIVITY_SSE_FAILURE_FIXTURE' and
            all(installed_sse_failure[k] is True for k in
                ('passed',*installed_sse_failure_checks)) and
            installed_sse_failure[
                'retained_private_evidence_published'] is False and
            installed_sse_failure[
                'historical_or_synthetic_performance_predicts_profit'] is False,
            'INSTALLED_ACTIVITY_SSE_FAILURE_RECOVERY')
        _require(all(installed_sse_failure[k] is False for k in
            installed_sse_authority_flags),
            'INSTALLED_ACTIVITY_SSE_FAILURE_RECOVERY_AUTHORITY')
        installed_sse_retry_checks=(
            'first_failed_get_retained_once','pre_deadline_restart_denies_retry',
            'due_restart_only_reports_eligibility','explicit_retry_makes_one_get',
            'retry_replay_counts_retained',
            'retry_checkpoint_completed_exactly_once',
            'completed_restart_denies_third_attempt',
            'cold_statuses_are_vault_silent','cold_statuses_are_network_silent',
            'completed_journals_are_cold_read_stable','private_input_unchanged',
            'no_order_journal_created','no_automatic_retry_or_continuation')
        installed_sse_retry=result['installed_activity_sse_explicit_retry']
        _require(type(installed_sse_retry) is dict and set(installed_sse_retry)==
            installed_sse_common_keys|frozenset(installed_sse_retry_checks),
            'INSTALLED_ACTIVITY_SSE_EXPLICIT_RETRY_SCHEMA')
        _require(installed_sse_retry['source']==
            'SYNTHETIC_INSTALLED_ACTIVITY_SSE_RETRY_FIXTURE' and
            all(installed_sse_retry[k] is True for k in
                ('passed',*installed_sse_retry_checks)) and
            installed_sse_retry[
                'retained_private_evidence_published'] is False and
            installed_sse_retry[
                'historical_or_synthetic_performance_predicts_profit'] is False,
            'INSTALLED_ACTIVITY_SSE_EXPLICIT_RETRY')
        _require(all(installed_sse_retry[k] is False for k in
            installed_sse_authority_flags),
            'INSTALLED_ACTIVITY_SSE_EXPLICIT_RETRY_AUTHORITY')
        installed_sse_revoked_checks=(
            'failed_attempt_reaches_due_state',
            'credential_removal_is_explicit_and_non_authoritative',
            'revoked_retry_fails_before_get',
            'revoked_retry_preserves_exact_durable_state',
            'revoked_cold_status_is_vault_and_network_silent',
            'credential_restore_is_explicit_and_non_authoritative',
            'restored_retry_makes_one_get','restored_retry_checkpoint_completed',
            'completed_restart_denies_third_attempt',
            'completed_cold_status_is_vault_and_network_silent',
            'private_input_unchanged','no_order_journal_created',
            'no_automatic_retry_or_continuation')
        installed_sse_revoked=result['installed_activity_sse_revoked_retry']
        _require(type(installed_sse_revoked) is dict and
            set(installed_sse_revoked)==installed_sse_common_keys|
                frozenset(installed_sse_revoked_checks),
            'INSTALLED_ACTIVITY_SSE_REVOKED_RETRY_SCHEMA')
        _require(installed_sse_revoked['source']==
            'SYNTHETIC_INSTALLED_ACTIVITY_SSE_REVOKED_RETRY_FIXTURE' and
            all(installed_sse_revoked[k] is True for k in
                ('passed',*installed_sse_revoked_checks)) and
            installed_sse_revoked[
                'retained_private_evidence_published'] is False and
            installed_sse_revoked[
                'historical_or_synthetic_performance_predicts_profit'] is False,
            'INSTALLED_ACTIVITY_SSE_REVOKED_RETRY')
        _require(all(installed_sse_revoked[k] is False for k in
            installed_sse_authority_flags),
            'INSTALLED_ACTIVITY_SSE_REVOKED_RETRY_AUTHORITY')
        installed_sse_rotated_checks=(
            'rotation_is_explicit_and_non_authoritative',
            'rotated_pair_replaces_original_record',
            'inflight_rotation_fails_after_one_get',
            'inflight_rotation_withholds_checkpoint',
            'inflight_rotation_requires_durable_review',
            'independent_stop_process_is_local_only',
            'independent_stop_preserves_rotation_review',
            'rotated_retry_denied_before_get',
            'denied_retry_preserves_exact_durable_state',
            'cold_status_is_vault_network_and_write_silent',
            'private_input_unchanged',
            'no_order_journal_created_before_explicit_stop',
            'no_automatic_retry_or_continuation')
        installed_sse_rotated=result[
            'installed_activity_sse_rotated_inflight']
        _require(type(installed_sse_rotated) is dict and
            set(installed_sse_rotated)==installed_sse_common_keys|
                frozenset(installed_sse_rotated_checks),
            'INSTALLED_ACTIVITY_SSE_ROTATED_INFLIGHT_SCHEMA')
        _require(installed_sse_rotated['source']==
            'SYNTHETIC_INSTALLED_ACTIVITY_SSE_ROTATED_INFLIGHT_FIXTURE' and
            all(installed_sse_rotated[k] is True for k in
                ('passed',*installed_sse_rotated_checks)) and
            installed_sse_rotated[
                'retained_private_evidence_published'] is False and
            installed_sse_rotated[
                'historical_or_synthetic_performance_predicts_profit'] is False,
            'INSTALLED_ACTIVITY_SSE_ROTATED_INFLIGHT')
        _require(all(installed_sse_rotated[k] is False for k in
            installed_sse_authority_flags),
            'INSTALLED_ACTIVITY_SSE_ROTATED_INFLIGHT_AUTHORITY')
        response=result['exact_response_bundle']
        _require(type(response) is dict and
            set(response)==set((
                'source','passed',*response_bundle_checks,
                *response_bundle_authority_flags)),
            'EXACT_RESPONSE_BUNDLE_SCHEMA')
        _require(
            response['source']=='SYNTHETIC_EXACT_RESPONSE_BUNDLE_FIXTURE' and
            all(response[k] is True for k in
                ('passed',*response_bundle_checks)) and
            all(response[k] is True for k in ('passed','exact_adjacent_sessions_bound',
                'full_private_file_set_rechecked','semantic_reader_failures_rechecked',
                'semantic_reader_mutation_rejected',
                'exact_account_response_replayed','exact_activity_response_replayed',
                'bounded_adjacent_session_start_gap','delayed_adjacent_session_rejected',
                'component_session_timing_envelopes_match','outside_session_timing_rejected',
                'adjacent_account_fields_match','adjacent_account_discontinuity_rejected',
                'overlapping_order_identities_match','shared_order_identity_bound',
                'cross_response_order_identity_conflict_rejected',
                'overlapping_order_progress_monotonic','shared_order_progress_bound',
                'cross_response_order_time_regression_rejected',
                'cross_response_order_fill_regression_rejected',
                'cross_response_order_status_regression_rejected',
                'overlapping_order_fill_deltas_bound','shared_order_fill_delta_bound',
                'retained_fill_limit_prices_checked',
                'activity_only_order_average_limit_prices_checked',
                'complete_activity_only_fill_averages_checked',
                'unobserved_activity_fill_average_limits_checked',
                'activity_only_fill_order_update_bounds_checked',
                'retained_fill_type_remainders_checked',
                'retained_activity_fill_deltas_checked',
                'cross_response_order_fill_activity_missing_rejected',
                'cross_response_order_fill_activity_gap_rejected',
                'cross_response_order_fill_activity_time_rejected',
                'cross_response_order_fill_average_disagreement_rejected',
                'overlapping_order_fill_activities_partitioned',
                'shared_order_fill_partition_bound',
                'late_historical_fill_activity_rejected',
                'repeated_cumulative_fill_state_rejected',
                'cumulative_fill_time_regression_rejected',
                'cumulative_fill_remaining_conflict_rejected',
                'fill_requested_quantity_disagreement_rejected',
                'activity_requested_quantity_changed_rejected',
                'activity_limit_price_changed_rejected',
                'fill_limit_price_disagreement_rejected',
                'partial_fill_without_remainder_rejected',
                'terminal_fill_with_remainder_rejected',
                'activity_only_fill_chain_gap_rejected',
                'activity_only_fill_after_order_update_rejected',
                'activity_only_average_limit_disagreement_rejected',
                'activity_only_complete_fill_average_disagreement_rejected',
                'activity_only_unobserved_average_limit_disagreement_rejected',
                'activity_only_unobserved_average_invalid_rejected',
                'filled_status_quantity_disagreement_rejected',
                'completion_status_disagreement_rejected',
                'reported_fee_references_consistent','reported_fee_reference_bound',
                'reported_fee_exact_timestamp_chronology_checked',
                'reported_fee_exact_timestamp_capture_upper_bound_checked',
                'retained_fee_exact_timestamp_capture_upper_bound_checked',
                'retained_order_update_collection_start_upper_bound_checked',
                'reported_account_order_update_capture_upper_bound_checked',
                'retained_fill_timestamp_page_receipt_upper_bound_checked',
                'retained_fee_exact_timestamp_page_receipt_upper_bound_checked',
                'retained_exact_activity_page_receipt_upper_bound_checked',
                'page_receipt_exact_activity_scope_bound',
                'unreferenced_fee_capture_scope_bound',
                'reported_fee_date_only_scope_preserved',
                'fee_date_before_fill_day_rejected',
                'fee_execution_reference_unknown_rejected',
                'fee_reference_disagreement_rejected','fee_reference_partial_rejected',
                'fee_timestamp_before_fill_rejected',
                'fee_timestamp_after_capture_rejected',
                'order_update_after_collection_start_rejected',
                'account_order_update_after_capture_rejected',
                'unreferenced_fee_timestamp_after_capture_rejected',
                'fill_timestamp_after_page_receipt_rejected',
                'fee_timestamp_after_page_receipt_rejected',
                'repeat_review_matches','changed_activity_response_rejected',
                'session_tail_required','journals_unchanged')),'EXACT_RESPONSE_BUNDLE')
        _require(all(response[k] is False for k in
            response_bundle_authority_flags),
            'EXACT_RESPONSE_BUNDLE_AUTHORITY')
        _require(result['source']=='SYNTHETIC_LOCAL_ACCEPTED_RECONCILIATION_FIXTURE' and
            result['repeat_review_matches'] is True and result['journals_unchanged'] is True and
            result['unbound_history_rejected'] is True and
            result['continuation_required_history_rejected'] is True and
            result['out_of_window_observations_rejected'] is True and
            result['private_scope_omitted'] is True,
            'RECONCILIATION_ACCEPTANCE_REPLAY')
        _require(result['complete_accepted_history_replayed'] is True and
            result['exact_activity_head_bound'] is True and
            result['legacy_baseline_absent'] is True and
            result['complete_pacing_sessions_accepted'] is True and
            result['accepted_pacing_operations_typed'] is True and
            result['accepted_pacing_result_receipts_bound'] is True and
            result['accepted_pacing_request_targets_bound'] is True and
            result['complete_retained_batches_accepted'] is True and
            result['complete_collection_observations_accepted'] is True and
            result['all_collection_cursor_sequences_complete'] is True and
            result['declared_windows_cover_observation_envelope'] is True and
            result['observation_arithmetic_evaluated'] is True and
            result['journal_file_fingerprints_rechecked'] is True and
            result['journal_file_identities_rechecked'] is True and
            result['journal_store_bindings_rechecked'] is True and
            result['semantic_reader_failures_rechecked'] is True and
            result['selected_journal_leaf_links_rejected'] is True,
            'RECONCILIATION_ACCEPTANCE_BINDING')
        _require(result['identity_replacement_failure_rejected'] is True and
            result['store_retarget_rejected'] is True,
            'RECONCILIATION_ACCEPTANCE_BINDING')
        _require(all(result[name] is True for name in ('stability_guard_bound',
            'stability_guard_repeat_matches','changed_guard_balance_rejected',
            'unavailable_position_balance_rejected',
            'cash_buying_power_divergence_rejected',
            'unordered_guard_windows_rejected','outer_guard_window_coverage_rejected',
            'guard_declared_sources_agree','declared_source_mismatch_rejected',
            'guard_retained_fill_events_absent','guard_collection_observed_fill_events_absent',
            'late_collected_historical_fill_rejected','guard_collection_observed_fee_events_absent',
            'late_collected_historical_fee_rejected','guard_retained_fee_date_overlaps_absent',
            'guard_fee_date_overlap_detected')),
            'RECONCILIATION_STABILITY_GUARD')
        _require(all(result[name] is False for name in ('actual_provider_access','actual_vault_access','requested_window_boundaries_verified',
            'guard_balance_instants_verified','guard_observation_windows_verified_quiet',
            'broker_account_reconciled','spendable_funds_verified','ready_for_routing','broker_connected',
            'live_orders_enabled','money_movement_enabled','release_approved')),
            'RECONCILIATION_ACCEPTANCE_AUTHORITY')
    if profile == 'activity':
        activity_checks=(
            'passed','isolated_temporary_storage',
            'contradictory_fill_remainder_rejected',
            'intermediate_snapshot_notional_rejected',
            'intermediate_snapshot_fill_time_rejected',
            'intermediate_snapshot_prefix_after_time_rejected',
            'intermediate_snapshot_successor_before_time_rejected',
            'chronology_journals_unchanged')
        activity_authority_flags=(
            'application_accounts_changed','broker_connected',
            'live_orders_enabled','release_approved')
        activity_review_authority_flags=(
            'activity_coverage_verified','fee_coverage_complete',
            'broker_account_reconciled','spendable_funds_verified',
            'ledger_applied','broker_connected','ready_for_routing',
            'live_orders_enabled','automatic_continuation')
        activity_review_keys=frozenset((
            'mode','status','read_only','account_sha256','head_sha256',
            'retained_batches','retained_activities','distinct_orders',
            'distinct_order_snapshots','ambiguous_order_ids',
            'snapshot_revision_order_ids','snapshot_selection',
            'normalization_evaluated','activity_normalization',
            'collection_observation_review','requested_window_review',
            'review_reasons','source','limitations',
            *activity_review_authority_flags))
        request_link_checks=(
            'passed','original_request_linked','explicit_fills_checked',
            'offsetting_bad_price_detected',
            'intermediate_snapshot_notional_rejected',
            'intermediate_request_snapshot_notional_rejected',
            'intermediate_request_snapshot_fill_time_rejected',
            'intermediate_snapshot_fill_time_rejected',
            'intermediate_snapshot_prefix_after_time_rejected',
            'intermediate_snapshot_successor_before_time_rejected',
            'chronology_journals_unchanged',
            'pre_submission_activity_rejected','journals_unchanged')
        request_link_authority_flags=(
            'source_attested','activity_coverage_verified',
            'fee_coverage_complete','fee_execution_links_verified',
            'holds_reconciled','broker_account_reconciled',
            'spendable_funds_verified','ledger_applied','ready_for_routing',
            'broker_connected','live_orders_enabled','money_movement_enabled',
            'automatic_retry','release_approved')
        accepted_link_checks=(
            'passed','accepted_history_bound',
            'accepted_pacing_operations_typed',
            'accepted_pacing_result_receipts_bound',
            'accepted_pacing_request_targets_bound','original_request_linked',
            'explicit_fills_checked','journals_unchanged',
            'unbound_activity_rejected','pre_submission_activity_rejected',
            'semantic_reader_failures_rechecked','final_result_hash_guarded')
        accepted_link_authority_flags=(
            'source_attested','activity_coverage_verified',
            'fee_coverage_complete','fee_execution_links_verified',
            'holds_reconciled','broker_account_reconciled',
            'spendable_funds_verified','ledger_applied','ready_for_routing',
            'broker_connected','live_orders_enabled','money_movement_enabled',
            'automatic_retry','release_approved','admission_reserved',
            'automatic_continuation','requested_window_boundaries_verified')
        activity_keys=frozenset((
            'mode','source','review',*activity_checks,
            *activity_authority_flags,'request_activity_link',
            'request_activity_acceptance'))
        _require(type(result) is dict and frozenset(result)==activity_keys,
            'ACTIVITY_PROFILE_SCHEMA')
        _require(result['mode']=='DISPOSABLE_MERGED_ACTIVITY_REVIEW' and
            result['source']=='FIXED_SYNTHETIC_REST_EXAMPLE' and
            all(result[key] is True for key in activity_checks),
            'ACTIVITY_PROFILE')
        _require(all(result[key] is False for key in activity_authority_flags),
            'ACTIVITY_PROFILE_AUTHORITY')
        linked=result['request_activity_link']
        _require(type(linked) is dict and frozenset(linked)==frozenset((
            'source',*request_link_checks,*request_link_authority_flags)),
            'REQUEST_ACTIVITY_LINK_SCHEMA')
        _require(linked['source']=='TEMPORARY_REQUEST_ACTIVITY_LINK_FIXTURE' and
            all(linked[k] is True for k in request_link_checks),
            'REQUEST_ACTIVITY_LINK')
        _require(all(linked[k] is False for k in request_link_authority_flags),
            'REQUEST_ACTIVITY_AUTHORITY')
        accepted=result['request_activity_acceptance']
        _require(type(accepted) is dict and frozenset(accepted)==frozenset((
            'source','actual_provider_access','actual_vault_access',
            *accepted_link_checks,*accepted_link_authority_flags)),
            'REQUEST_ACTIVITY_ACCEPTANCE_SCHEMA')
        _require(accepted['source']=='SYNTHETIC_LOCAL_ACCEPTED_REQUEST_FILL_FIXTURE' and
            all(accepted[k] is True for k in accepted_link_checks),
            'REQUEST_ACTIVITY_ACCEPTANCE')
        _require(all(accepted[k] is False for k in
                accepted_link_authority_flags) and
            accepted['actual_provider_access'] is accepted['actual_vault_access'] is False,
            'REQUEST_ACTIVITY_ACCEPTANCE_AUTHORITY')
        reviewed = result['review']
        _require(type(reviewed) is dict and
            frozenset(reviewed)==activity_review_keys,
            'ACTIVITY_REVIEW_SCHEMA')
        _require(reviewed['mode']=='UNATTESTED_RETAINED_ACTIVITY_REVIEW' and
            reviewed['status']=='REVIEW_REQUIRED' and reviewed['read_only'] is True and
            reviewed['source']=='SUPPLIED_UNATTESTED' and
            reviewed['snapshot_selection']=='REPORTED_UPDATED_AT_DIAGNOSTIC_ONLY',
            'ACTIVITY_REVIEW_SCOPE')
        _require(reviewed['limitations']==(
            'Retained supplied observations only. Latest reported order '
            'time is not an atomic broker snapshot or verified event order. '
            'Equal-time conflicts and quantity/terminal revisions require '
            'review. Requested-window unions/gaps describe collection intent, '
            'not received-page completeness, boundary inclusion, execution/'
            'fee coverage or source attestation. No guessed fee links, '
            'posting times, fills, holdings, spending or resume permission.'),
            'ACTIVITY_REVIEW_SCOPE')
        _require(reviewed['retained_batches'] == 2 and reviewed['retained_activities'] == 5
                 and reviewed['normalization_evaluated'] is True, 'ACTIVITY_MERGE')
        _require(all(reviewed[key] is False for key in
            activity_review_authority_flags),
            'ACTIVITY_AUTHORITY')
        _require(reviewed['review_reasons'] == ['ACTIVITY_COVERAGE_UNVERIFIED', 'FEE_LINK_AND_TIMING_UNVERIFIED'], 'ACTIVITY_CONSISTENCY')
    if profile == 'forward':
        from nexus.forward_drill import (COVERAGE_REVIEW_REASONS,
            BROKER_INTENT_LIMITATIONS, BROKER_INTENT_PUBLIC_KEYS,
            BROKER_INTENT_RECONCILIATION_PUBLIC_KEYS,
            FAULT_CASE_PUBLIC_KEYS, FAULT_LIMITATIONS, FAULT_PUBLIC_KEYS,
            EXCHANGE_ADMISSION_CRASH_LIMITATIONS,
            EXCHANGE_ADMISSION_CRASH_PUBLIC_KEYS,
            LATENCY_PUBLIC_KEYS, LIMITATIONS, NO_FILL_CRASH_LIMITATIONS,
            NO_FILL_CRASH_PUBLIC_KEYS, PROCESS_CONTROL_CASE_PUBLIC_KEYS,
            PROCESS_CONTROL_PUBLIC_KEYS, PUBLIC_KEYS, SCHEDULER_CADENCE_CASE_PUBLIC_KEYS,
            SCHEDULER_CADENCE_LIMITATIONS, SCHEDULER_CADENCE_PUBLIC_KEYS,
            REPEATED_INTERRUPTION_LIMITATIONS, REPEATED_INTERRUPTION_PUBLIC_KEYS,
            RECOVERED_PUBLIC_KEYS, SESSION_PUBLIC_KEYS)
        from nexus.paper_forward import (COMMIT_DURABILITY_CHECKS,
            COMMIT_DURABILITY_PUBLIC_KEYS)
        from nexus.forward_trial_review import (FLAGS as COVERAGE_FLAGS,
            LIMITATIONS as COVERAGE_LIMITATIONS, PUBLIC_KEYS as COVERAGE_PUBLIC_KEYS)
        _require(type(result) is dict and frozenset(result)==PUBLIC_KEYS,
            'FORWARD_PROFILE_SCHEMA')
        recovered=result['recovered']
        durability=result['commit_durability']
        faults=result['fault_injection']
        cadence=result['scheduler_cadence']
        no_fill_crash=result['no_fill_crash']
        repeated=result['repeated_interruption']
        exchange_admission=result['exchange_admission_crash']
        broker_intent=result['broker_intent_binding']
        broker_intent_reconciliation=result['broker_intent_reconciliation']
        _require(type(durability) is dict and
            frozenset(durability)==COMMIT_DURABILITY_PUBLIC_KEYS and
            durability['source']==
                'TEMPORARY_INJECTED_FORWARD_COMMIT_DURABILITY_FIXTURE' and
            durability['passed'] is True and
            all(durability[key] is True for key in COMMIT_DURABILITY_CHECKS) and
            all(durability[key] is False for key in ('actual_provider_access',
                'broker_connected','live_orders_enabled',
                'sustained_forward_accepted','release_approved')),
            'FORWARD_COMMIT_DURABILITY')
        _require(type(recovered) is dict and frozenset(recovered)==RECOVERED_PUBLIC_KEYS,
            'FORWARD_RECOVERY_SCHEMA')
        _require(type(exchange_admission) is dict and
            frozenset(exchange_admission)==EXCHANGE_ADMISSION_CRASH_PUBLIC_KEYS,
            'FORWARD_EXCHANGE_ADMISSION_CRASH_SCHEMA')
        _require(exchange_admission['mode']==
                'DISPOSABLE_EXCHANGE_ADMISSION_CRASH' and
            exchange_admission['passed'] is True and
            exchange_admission['exit_code']==79 and
            type(exchange_admission['exit_code']) is int and
            all(exchange_admission[key] is True for key in (
                'process_terminated','admission_retained','quote_missing',
                'restart_floor_retained','replay_rejected',
                'marker_count_stable','altered_price_orderless',
                'tail_review_required')) and
            all(exchange_admission[key] is False for key in (
                'trial_coverage_granted','actual_provider_requests',
                'broker_connected','live_orders_enabled','release_approved')) and
            exchange_admission['limitations']==
                EXCHANGE_ADMISSION_CRASH_LIMITATIONS,
            'FORWARD_EXCHANGE_ADMISSION_CRASH_EVIDENCE')
        _require(type(faults) is dict and frozenset(faults)==FAULT_PUBLIC_KEYS and
            all(type(faults[name]) is dict and frozenset(faults[name])==FAULT_CASE_PUBLIC_KEYS
                for name in ('source_loss','stale_quote','clock_regression','invalid_clock')),
            'FORWARD_FAULT_SCHEMA')
        _require(type(cadence) is dict and
            frozenset(cadence)==SCHEDULER_CADENCE_PUBLIC_KEYS,
            'FORWARD_SCHEDULER_CADENCE_SCHEMA')
        _require(type(no_fill_crash) is dict and
            frozenset(no_fill_crash)==NO_FILL_CRASH_PUBLIC_KEYS,
            'FORWARD_NO_FILL_CRASH_SCHEMA')
        _require(no_fill_crash['mode']=='DISPOSABLE_DURABLE_NO_FILL_CRASH' and
            no_fill_crash['passed'] is True and no_fill_crash['process_terminated'] is True and
            no_fill_crash['exit_code']==76 and type(no_fill_crash['exit_code']) is int and
            no_fill_crash['no_fill_attempts']==1 and
            type(no_fill_crash['no_fill_attempts']) is int and
            all(no_fill_crash[key] is True for key in (
                'attempt_digest_stable','position_preserved','fill_sequence_preserved',
                'mandate_resumable','old_session_review_required','quote_outcome_gap',
                'no_fill_outcome_gap','no_fill_binding_gap')) and
            all(no_fill_crash[key] is False for key in (
                'automatic_repair','actual_provider_requests','broker_connected',
                'live_orders_enabled','release_approved')) and
            no_fill_crash['limitations']==NO_FILL_CRASH_LIMITATIONS,
            'FORWARD_NO_FILL_CRASH_EVIDENCE')
        _require(type(repeated) is dict and
            frozenset(repeated)==REPEATED_INTERRUPTION_PUBLIC_KEYS,
            'FORWARD_REPEATED_INTERRUPTION_SCHEMA')
        _require(repeated['mode']=='DISPOSABLE_REPEATED_INTERRUPTION_RECOVERY' and
            repeated['passed'] is True and repeated['process_exit_codes']==[77,78] and
            repeated['interruptions']==2 and type(repeated['interruptions']) is int and
            repeated['no_fill_attempts']==1 and type(repeated['no_fill_attempts']) is int and
            all(repeated[key] is True for key in (
                'first_gap_stable','no_fill_digest_stable','fill_sequence_monotonic',
                'position_equation_preserved','explicit_review_action',
                'old_session_review_required','no_fill_session_review_required',
                'quote_outcome_gaps')) and
            all(repeated[key] is False for key in (
                'automatic_repair','automatic_retries','automatic_restart','forward_enabled',
                'ownership_held','actual_provider_requests','broker_connected',
                'live_orders_enabled','release_approved')) and
            repeated['limitations']==REPEATED_INTERRUPTION_LIMITATIONS,
            'FORWARD_REPEATED_INTERRUPTION_EVIDENCE')
        _require(type(broker_intent) is dict and
            frozenset(broker_intent)==BROKER_INTENT_PUBLIC_KEYS,
            'FORWARD_BROKER_INTENT_SCHEMA')
        _require(broker_intent['mode']=='DISPOSABLE_FORWARD_BROKER_INTENT_BINDING' and
            broker_intent['passed'] is True and broker_intent['side']=='BUY' and
            broker_intent['binding_stable'] is True and
            broker_intent['forward_intent_bound'] is True and
            broker_intent['cold_replay_bound'] is True and
            broker_intent['submission_review_blocked'] is True and
            broker_intent['checked_attempt_blocked'] is True and
            broker_intent['submit_once_blocked'] is True and
            broker_intent['callbacks_invoked']==0 and
            broker_intent['legacy_readable_unbound'] is True and
            broker_intent['counterfactual_only'] is True and
            all(type(broker_intent[key]) is str and len(broker_intent[key])==64 and
                all(character in '0123456789abcdef' for character in broker_intent[key])
                for key in ('intent_sha256','payload_sha256')) and
            all(broker_intent[key] is False for key in (
                'sendable','routing_authorized','source_attested','broker_connected',
                'broker_account_reconciled','funds_reconciled','ledger_applied',
                'live_orders_enabled','money_movement_enabled','release_approved')) and
            broker_intent['limitations']==BROKER_INTENT_LIMITATIONS,
            'FORWARD_BROKER_INTENT_EVIDENCE')
        from nexus.forward_broker_intent_review import (
            RECONCILIATION_LIMITATIONS,RECONCILIATION_MODE,
            RECONCILIATION_PROFILE)
        _require(type(broker_intent_reconciliation) is dict and
            frozenset(broker_intent_reconciliation)==
                BROKER_INTENT_RECONCILIATION_PUBLIC_KEYS,
            'FORWARD_BROKER_INTENT_RECONCILIATION_SCHEMA')
        _require(
            broker_intent_reconciliation['mode']==RECONCILIATION_MODE and
            broker_intent_reconciliation['profile']==RECONCILIATION_PROFILE and
            broker_intent_reconciliation['passed'] is True and
            broker_intent_reconciliation['read_only'] is True and
            all(broker_intent_reconciliation[key] is True for key in (
                'matched_local_snapshot','prepared_unsent','account_scope_bound',
                'request_head_bound','plan_normalized','forward_source_revalidated',
                'receipt_bound','event_reconciliation_bound','order_snapshots_bound',
                'modeled_fill_bound','payload_bound','review_input_detached',
                'order_gateway_exact','order_gateway_policy_bound',
                'order_replay_implementation_bound',
                'order_journal_identity_rechecked','order_file_set_bound',
                'order_file_fingerprints_rechecked',
                'emergency_cut_latch_clear_rechecked','request_journal_exact',
                'request_guard_implementation_bound',
                'request_journal_identity_rechecked_from_entry',
                'request_snapshot_replayed',
                'journal_file_fingerprint_rechecked',
                'request_guard_spans_second_order_replay',
                'final_request_snapshot_replayed',
                'post_guard_order_snapshot_replayed',
                'post_guard_request_source_rechecked','order_snapshot_replayed',
                'order_snapshot_stable_during_reconciliation','durable_halt_clear',
                'journal_unchanged','pending_emergency_cut_rejected',
                'post_review_halt_rejected',
                'changed_review_rejected','stale_head_rejected',
                'legacy_unbound_rejected')) and
            broker_intent_reconciliation['callbacks_invoked']==0 and
            all(type(broker_intent_reconciliation[key]) is str and
                len(broker_intent_reconciliation[key])==64 and
                all(character in '0123456789abcdef'
                    for character in broker_intent_reconciliation[key])
                for key in ('intent_sha256','payload_sha256',
                    'intent_reconciliation_sha256')) and
            all(broker_intent_reconciliation[key] is False for key in (
                'sendable','routing_authorized','source_attested','broker_connected',
                'broker_account_reconciled','funds_reconciled','ledger_applied',
                'live_orders_enabled','money_movement_enabled','release_approved')) and
            broker_intent_reconciliation['limitations']==
                RECONCILIATION_LIMITATIONS,
            'FORWARD_BROKER_INTENT_RECONCILIATION_EVIDENCE')
        _require(all(type(cadence[name]) is dict and
            frozenset(cadence[name])==SCHEDULER_CADENCE_CASE_PUBLIC_KEYS
            for name in ('nominal','overrun','invalid_clock','clock_regression','stalled_clock')),
            'FORWARD_SCHEDULER_CADENCE_CASE_SCHEMA')
        expected_cadence={
            'nominal':([100.0,105.0,110.0],[5.0,5.0],3,3,[],0,0.0,0.0),
            'overrun':([100.0,112.0],[12.0],2,2,['SCHEDULER_OVERRUN'],1,7.0,2.0),
            'invalid_clock':([],[],0,0,['INVALID_SCHEDULER_CLOCK'],0,0.0,0.0),
            'clock_regression':([100.0],[],1,1,['SCHEDULER_CLOCK_REGRESSION'],0,0.0,0.0),
            'stalled_clock':([100.0],[],1,1,['SCHEDULER_CLOCK_STALLED'],0,0.0,0.0),
        }
        _require(cadence['mode']=='DISPOSABLE_FORWARD_SCHEDULER_CADENCE' and
            cadence['passed'] is True and type(cadence['interval_seconds']) is int and
            cadence['interval_seconds']==5 and cadence['limitations']==SCHEDULER_CADENCE_LIMITATIONS,
            'FORWARD_SCHEDULER_CADENCE_EVIDENCE')
        _require(all(
            case['cycle_starts']==expected[0] and case['start_intervals']==expected[1] and
            case['fetches']==expected[2] and type(case['fetches']) is int and
            case['cycles']==expected[3] and type(case['cycles']) is int and
            case['scheduler_reasons']==expected[4] and
            case['overrun_records']==expected[5] and type(case['overrun_records']) is int and
            case['cycle_duration_seconds']==expected[6] and
            type(case['cycle_duration_seconds']) is float and
            case['overrun_seconds']==expected[7] and type(case['overrun_seconds']) is float and
            case['orders_created']==0 and type(case['orders_created']) is int and
            case['stored_state']=='PAUSED' and case['ownership_released'] is True and
            case['worker_stopped'] is True and case['burst_catchup_allowed'] is False
            for name,expected in expected_cadence.items() for case in (cadence[name],)),
            'FORWARD_SCHEDULER_CADENCE_EVIDENCE')
        _require(all(cadence[key] is False for key in ('actual_provider_requests',
            'automatic_retries','broker_connected','live_orders_enabled',
            'sustained_forward_accepted','release_approved')),
            'FORWARD_SCHEDULER_CADENCE_AUTHORITY')
        process_control=faults['process_control_cleanup']
        _require(type(process_control) is dict and
            frozenset(process_control)==PROCESS_CONTROL_PUBLIC_KEYS and
            all(type(process_control[name]) is dict and
                frozenset(process_control[name])==PROCESS_CONTROL_CASE_PUBLIC_KEYS
                for name in PROCESS_CONTROL_PUBLIC_KEYS),
            'FORWARD_PROCESS_CONTROL_SCHEMA')
        sessions=recovered['sessions'];latency=result['cycle_latency'];coverage=recovered['coverage_review']
        _require(type(sessions) is list and len(sessions)==20 and all(
            type(session) is dict and frozenset(session)==SESSION_PUBLIC_KEYS for session in sessions),
            'FORWARD_SESSION_SCHEMA')
        _require(type(latency) is dict and frozenset(latency)==LATENCY_PUBLIC_KEYS and
            all(type(latency[key]) in (int,float) and latency[key]>=0 for key in LATENCY_PUBLIC_KEYS) and
            latency['p50_ms']<=latency['p95_ms']<=latency['p99_ms'],
            'FORWARD_LATENCY_SCHEMA')
        _require(type(coverage) is dict and all(key in coverage for key in (
            'retained_exchange_admissions','exchange_admissions_in_window',
            'exchange_admission_incidents_in_window')),
            'FORWARD_COVERAGE_EVIDENCE')
        _require(type(coverage) is dict and frozenset(coverage)==COVERAGE_PUBLIC_KEYS,
            'FORWARD_COVERAGE_SCHEMA')
        _require(result['mode']=='DISPOSABLE_FORWARD_RUNNER_DRILL' and result['passed'] is True and
            result['rounds']==20 and type(result['rounds']) is int and
            result['cycles']==280 and type(result['cycles']) is int and
            result['isolated_temporary_storage'] is True and result['limitations']==LIMITATIONS,
            'FORWARD_SCOPE')
        _require(all(result[key] is False for key in ('application_accounts_changed','broker_connected',
            'live_orders_enabled','release_approved','target_validated')),
            'FORWARD_AUTHORITY')
        expected_faults={
            'source_loss':(3,3,['QUOTE_UNAVAILABLE_OR_INVALID']*3,
                {'START':1,'VETO':2,'PAUSED':1},3,[]),
            'stale_quote':(3,3,['QUOTE_UNAVAILABLE_OR_INVALID']*3,
                {'START':1,'VETO':2,'PAUSED':1},3,[]),
            'clock_regression':(1,0,['RUNTIME_CLOCK_DISCONTINUITY'],
                {'START':1,'PAUSED':1},0,['NO_RECORDED_QUOTE_EVIDENCE']),
            'invalid_clock':(1,0,['INVALID_RUNTIME_CLOCK'],
                {'START':1,'PAUSED':1},0,['NO_RECORDED_QUOTE_EVIDENCE']),
        }
        _require(faults['mode']=='DISPOSABLE_FORWARD_FAULT_INJECTION' and
            faults['passed'] is True and faults['limitations']==FAULT_LIMITATIONS and
            faults['orders_created']==0 and type(faults['orders_created']) is int and
            faults['sessions_paused']==4 and type(faults['sessions_paused']) is int and
            faults['ownership_released'] is True and
            all(faults[key] is False for key in ('actual_provider_requests','automatic_retries',
                'broker_connected','live_orders_enabled','release_approved')) and
            all(faults[name]['cycles']==cycles and faults[name]['fetches']==fetches and
                faults[name]['reasons']==reasons and faults[name]['paused'] is True and
                faults[name]['stored_state']=='PAUSED' and faults[name]['counts']==counts and
                faults[name]['quote_observations']==observations and
                faults[name]['rejected_observations']==observations and
                faults[name]['review_reasons']==review_reasons and
                faults[name]['orders_created']==0 and type(faults[name]['orders_created']) is int and
                faults[name]['healthy_orders_created']==0 and
                faults[name]['post_pause_fetches']==0 and
                faults[name]['cold_fetches_before_prepare']==0 and
                faults[name]['healthy_decision']=='HOLD' and
                faults[name]['healthy_reason']=='WARMUP_REQUIRES_SIX_DISTINCT_TICKS' and
                all(faults[name][key] is True for key in ('ownership_released','worker_started',
                    'worker_paused_while_alive','cleanup_blocked_before_process_death','process_terminated',
                    'cold_reopen_disabled','cold_ownership_available','order_hash_preserved','evidence_hash_preserved',
                    'new_session_distinct')) and
                all(faults[name][key] is False for key in ('cold_worker_alive','automatic_restart')) and
                re.fullmatch('[a-f0-9]{16}',faults[name]['failed_session']) is not None and
                all(type(faults[name][key]) is str and re.fullmatch('[a-f0-9]{64}',faults[name][key]) is not None
                    for key in ('failed_orders_sha256','failed_evidence_sha256','reopened_orders_sha256',
                        'reopened_evidence_sha256')) and
                faults[name]['failed_orders_sha256']==faults[name]['reopened_orders_sha256'] and
                faults[name]['failed_evidence_sha256']==faults[name]['reopened_evidence_sha256']
                for name,(cycles,fetches,reasons,counts,observations,review_reasons)
                    in expected_faults.items()),
            'FORWARD_FAULT_EVIDENCE')
        _require(all(process_control[name]['signal']==signal and
                process_control[name]['worker_started'] is True and
                process_control[name]['signal_observed'] is True and
                process_control[name]['worker_stopped'] is True and
                process_control[name]['runner_disabled'] is True and
                process_control[name]['ownership_released'] is True and
                process_control[name]['orders_created']==0 and
                type(process_control[name]['orders_created']) is int and
                process_control[name]['stored_state']=='RUNNING' and
                process_control[name]['effective_state']=='STOPPED_WITHOUT_FINAL_RECORD' and
                process_control[name]['automatic_restart'] is False
                for name,signal in (('keyboard_interrupt','KeyboardInterrupt'),
                    ('system_exit','SystemExit'))),
            'FORWARD_PROCESS_CONTROL_EVIDENCE')
        hashes=[recovered['account_sha256']]
        session_ids=[]
        for session in sessions:
            session_ids.append(session['session']);hashes.extend((session['orders_sha256'],session['evidence_sha256']))
            _require(type(session['session']) is str and re.fullmatch('[a-f0-9]{16}',session['session']) is not None and
                session['quote_observations']==14 and type(session['quote_observations']) is int and
                session['durable_event_records']==15 and type(session['durable_event_records']) is int and
                session['modeled_buy_orders']==session['modeled_sell_orders']==1 and
                type(session['modeled_buy_orders']) is int and type(session['modeled_sell_orders']) is int and
                session['quote_outcome_bijection'] is True and
                session['durable_order_outcomes_reconciled'] is True and
                session['durable_fill_attempts_bound'] is True and
                session['durable_no_fill_attempts_bound'] is True and
                session['cut_evidence_stable'] is True and
                session['cut_binding_verified'] is False and
                session['order_snapshot_stable'] is True,
                'FORWARD_SESSION_EVIDENCE')
            hashes.extend((session['event_head_sha256'],session['reconciliation_sha256'],
                session['review_receipt_sha256'],session['review_reason_codes_sha256']))
        _require(len(set(session_ids))==20 and all(type(value) is str and
            re.fullmatch('[a-f0-9]{64}',value) is not None for value in hashes),
            'FORWARD_SESSION_BINDING')
        _require(type(recovered['commands']) is int and recovered['commands']==143 and
            all(recovered[key] is True for key in ('forward_stopped','ownership_released',
                'halted','flat','portfolio_reconciled',
                'intermediate_event_policy_identity_rejected',
                'intermediate_event_lifecycle_rejected')),
            'FORWARD_RECOVERY')
        _require(coverage['mode']=='RETAINED_FORWARD_OPERATIONAL_COVERAGE_REVIEW' and
            coverage['status']=='REVIEW_REQUIRED' and coverage['read_only'] is True and
            coverage['limitations']==COVERAGE_LIMITATIONS and
            coverage['injected_observations']==result['cycles'] and
            coverage['declared_public_covered_seconds']=='0' and
            coverage['declared_coverage_target_met'] is False and
            coverage['incident_free_coverage_target_met'] is False and
            coverage['operational_incidents_present'] is True,
            'FORWARD_COVERAGE_SCOPE')
        _require(coverage['retained_quote_recheck_applied'] is True and
            coverage['eligibility_count_scope']=='RECORDED_FLAGS_ONLY_SEE_REVALIDATED_COUNTS' and
            type(coverage['recorded_eligibility_disagreements_in_window']) is int and
            coverage['recorded_eligibility_disagreements_in_window']==0 and
            type(coverage['revalidated_eligible_observations_in_window']) is int and
            coverage['revalidated_eligible_observations_in_window']==coverage['eligible_observations_in_window'] and
            coverage['revalidated_rejected_observations_in_window']==coverage['rejected_observations_in_window'],
            'FORWARD_COVERAGE_REVALIDATION')
        _require(all(coverage[k] is False for k in COVERAGE_FLAGS),'FORWARD_COVERAGE_AUTHORITY')
        coverage_counts={'minimum_trial_seconds':259200,'maximum_covered_gap_seconds':10,
            'retained_observations':280,'retained_sessions':20,'observations_in_window':280,
            'eligible_observations_in_window':200,'rejected_observations_in_window':80,
            'revalidated_eligible_observations_in_window':200,'revalidated_rejected_observations_in_window':80,
            'recorded_eligibility_disagreements_in_window':0,'declared_public_observations':0,
            'injected_observations':280,'unknown_source_observations':0,'sessions_in_window':20,
            'nonstopped_or_cleanup_review_sessions':20,'uncovered_intervals':1,
            'clean_manual_stop_sessions':0,'other_stopped_sessions':0,
            'paused_sessions':20,'running_sessions':0,
            'sessions_with_quote_errors':20,'quote_error_observations':80,
            'over_limit_coverage_gaps':1,'retained_event_records':300,
            'events_in_window':300,'legacy_unbound_observations_in_window':0,
            'quote_outcome_disagreements_in_window':0,'event_incident_records_in_window':80,
            'modeled_execution_events_in_window':40,
            'bundle_bound_modeled_execution_events_in_window':0,
            'unreconciled_modeled_execution_events_in_window':40}
        coverage_counts.update(retained_exchange_admissions=200,
            exchange_admissions_in_window=200,
            exchange_admission_incidents_in_window=0)
        _require(all(type(coverage[key]) is int and coverage[key]==value
            for key,value in coverage_counts.items()) and
            coverage['after']=='1970-01-01T00:16:40Z' and coverage['until']=='1970-01-01T00:38:20Z' and
            coverage['window_seconds']==coverage['uncovered_seconds']==coverage['longest_uncovered_seconds']==
                coverage['over_limit_coverage_gap_seconds']=='1300' and
            coverage['required_coverage_fraction']=='0.95' and coverage['coverage_fraction']=='0.000000' and
            coverage['event_trace_complete'] is True and
            coverage['reconciliation_bundle_sha256'] is None and
            coverage['review_reasons']==list(COVERAGE_REVIEW_REASONS) and
            type(coverage['evidence_snapshot_sha256']) is str and
            re.fullmatch('[a-f0-9]{64}',coverage['evidence_snapshot_sha256']) is not None,
            'FORWARD_COVERAGE_EVIDENCE')
    if profile == 'operations':
        # Reject an authority claim before reading the new nested evidence so
        # malformed legacy-shaped results still fail on the safety invariant.
        for name in ('broker_connected', 'live_orders_enabled', 'release_approved', 'application_accounts_changed'):
            if name in result: _require(result[name] is False, 'UNEXPECTED_AUTHORITY')
        from nexus.operation_drill import LIMITATIONS as OPERATION_LIMITATIONS, PUBLIC_KEYS as OPERATION_KEYS
        _require(type(result) is dict and frozenset(result)==
            OPERATION_KEYS|frozenset(('order_physical_offload',
                'local_advisory_acceptance')),
            'OPERATION_PROFILE_SCHEMA')
        _require(result['mode']=='SCRIPTED_OFFLINE_OPERATION_DRILL' and
            result['passed'] is True and result['limitations']==OPERATION_LIMITATIONS,
            'OPERATION_SCOPE')
        counts=dict(cycles=24,buy_fills=24,hold_checks=24,sell_fills=24,
            tier_vetoes=24,halted_restart_checks=24,archive_batches=24,
            archived_orders=48,retained_commands=266)
        _require(all(type(result[key]) is int and result[key]==value
            for key,value in counts.items()), 'OPERATION_COUNTS')
        _require(result['history_deleted'] is False and
            result['old_id_deduplicated'] is True and
            result['portfolio_reconciled'] is True,
            'OPERATION_RECOVERY')
        from nexus.order_offload import (CHECKS as OFFLOAD_CHECKS,AUTHORITY_FLAGS as OFFLOAD_FLAGS,
            MULTI_EPOCH_FIXTURE_GENERATIONS,MULTI_EPOCH_FIXTURE_ORDERS,
            PUBLIC_FIXTURE_KEYS as OFFLOAD_KEYS)
        offload=result['order_physical_offload']
        _require(type(offload) is dict and frozenset(offload)==OFFLOAD_KEYS,
            'ORDER_OFFLOAD_SCHEMA')
        _require(offload['source']=='TEMPORARY_OFFLINE_ORDER_OFFLOAD_FIXTURE' and
            offload['passed'] is True and
            all(offload[key] is True for key in OFFLOAD_CHECKS),'ORDER_OFFLOAD')
        offload_counts=dict(multi_epoch_generations=MULTI_EPOCH_FIXTURE_GENERATIONS,
            multi_epoch_orders=MULTI_EPOCH_FIXTURE_GENERATIONS*MULTI_EPOCH_FIXTURE_ORDERS,
            multi_epoch_retired_id_fingerprint_count=
                MULTI_EPOCH_FIXTURE_GENERATIONS*MULTI_EPOCH_FIXTURE_ORDERS,
            multi_epoch_max_live_commands=4,multi_epoch_max_source_commands=55,
            legacy_baseline_retired_id_fingerprint_count=2)
        _require(all(type(offload[key]) is int and offload[key]==value
            for key,value in offload_counts.items()), 'ORDER_OFFLOAD_MULTI_EPOCH')
        _require(all(offload[key] is False for key in OFFLOAD_FLAGS),'ORDER_OFFLOAD_AUTHORITY')
        advisory=result['local_advisory_acceptance']
        advisory_checks=('model_manifest_pinned','model_receipt_zero_authority',
            'all_specialist_roles_reviewed','attempts_one_through_three_reviewed',
            'request_scope_digest_bound','response_replay_rejected',
            'attempt_four_rejected','review_attempt_four_rejected','halt_denied',
            'review_halt_denied','consent_denied','review_consent_denied',
            'source_hold_requires_abstain','responses_zero_authority',
            'disposable_directory_unchanged')
        advisory_flags=('model_validated','independently_verified',
            'execution_authority','paper_orders_enabled','live_orders_enabled',
            'broker_connected','release_approved')
        advisory_keys=frozenset(('source','passed','specialist_roles',
            'accepted_reviews','maximum_attempt','synthetic_weight_files',
            'limitations',*advisory_checks,*advisory_flags))
        advisory_limitations=(
            'Disposable synthetic bytes and fixed reference digests only; no actual '
            'model format, publisher, license, weights, load, inference, supervision, '
            'durable retry reservation, encrypted memory, provider, broker, account, '
            'funds, performance, profitability, deployment, or release acceptance.')
        _require(type(advisory) is dict and frozenset(advisory)==advisory_keys,
            'LOCAL_ADVISORY_ACCEPTANCE_SCHEMA')
        _require(advisory['source']=='DISPOSABLE_LOCAL_ADVISORY_ACCEPTANCE_FIXTURE' and
            advisory['passed'] is True and advisory['limitations']==advisory_limitations,
            'LOCAL_ADVISORY_ACCEPTANCE_SCOPE')
        _require(all(advisory[key] is True for key in advisory_checks),
            'LOCAL_ADVISORY_ACCEPTANCE')
        _require(all(type(advisory[key]) is int and advisory[key]==value for key,value in
            dict(specialist_roles=5,accepted_reviews=15,maximum_attempt=3,
                synthetic_weight_files=1).items()),
            'LOCAL_ADVISORY_ACCEPTANCE_COUNTS')
        _require(all(advisory[key] is False for key in advisory_flags),
            'LOCAL_ADVISORY_ACCEPTANCE_AUTHORITY')
    if profile == 'recovery':
        from nexus.paper_policy import POLICY, admit
        from nexus.recovery_drill import (COLD_HALT_CHECKS,COLD_HALT_FLAGS,
            COLD_HALT_PUBLIC_KEYS,LIMITATIONS,PUBLIC_KEYS,RECOVERED_PUBLIC_KEYS)
        _require(type(result) is dict and frozenset(result)==PUBLIC_KEYS,
            'RECOVERY_PROFILE_SCHEMA')
        recovered=result['recovered']
        _require(type(recovered) is dict and frozenset(recovered)==RECOVERED_PUBLIC_KEYS,
            'RECOVERY_RESULT_SCHEMA')
        _require(result['mode']=='DISPOSABLE_INJECTED_QUOTE_RECOVERY_DRILL' and
            result['passed'] is True and type(result['verified_files']) is int and
            result['verified_files']==5 and result['limitations']==LIMITATIONS,
            'RECOVERY_SCOPE')
        _require(all(result[key] is False for key in
            ('broker_connected','live_orders_enabled','release_approved')),
            'RECOVERY_AUTHORITY')
        cold_halt=result['cold_halt_independence']
        _require(type(cold_halt) is dict and
            frozenset(cold_halt)==COLD_HALT_PUBLIC_KEYS,
            'RECOVERY_COLD_HALT_SCHEMA')
        _require(cold_halt['mode']=='DISPOSABLE_COLD_EMERGENCY_HALT_INDEPENDENCE' and
            cold_halt['passed'] is True and
            all(cold_halt[key] is True for key in COLD_HALT_CHECKS),
            'RECOVERY_COLD_HALT_FENCES')
        _require(all(cold_halt[key] is False for key in COLD_HALT_FLAGS),
            'RECOVERY_COLD_HALT_AUTHORITY')
        session=recovered['session'];order_ids=recovered['session_order_ids']
        _require(type(session) is str and re.fullmatch('[a-f0-9]{16}',session) is not None and
            type(order_ids) is list and order_ids==[
                f'pf_{session}_7_BUY',f'pf_{session}_8_SELL'],
            'RECOVERY_ORDER_BINDING')
        _require(all(recovered[key] is True for key in
            ('halted','portfolio_reconciled','forward_stopped')) and
            type(recovered['archived_session_orders']) is int and
            recovered['archived_session_orders']==2 and
            type(recovered['quote_observations']) is int and recovered['quote_observations']==8 and
            type(recovered['event_records']) is int and recovered['event_records']==10 and
            type(recovered['modeled_buy_orders']) is int and
            type(recovered['modeled_sell_orders']) is int and
            recovered['modeled_buy_orders']==recovered['modeled_sell_orders']==1 and
            recovered['quote_outcome_bijection'] is True and
            recovered['durable_order_outcomes_reconciled'] is True and
            recovered['durable_fill_attempts_bound'] is True and
            recovered['cut_evidence_stable'] is True and
            recovered['cut_binding_verified'] is True and
            recovered['order_snapshot_stable'] is True and
            recovered['source_modes']==['INJECTED_TRANSPORT_UNATTESTED'],
            'RESTORE_ACCOUNTING')
        hashes=[recovered[key] for key in
            ('order_sha256','account_sha256','quote_head_sha256','policy_sha256',
             'event_head_sha256','event_reconciliation_sha256')]
        hashes.extend(recovered[key] for key in
            ('review_receipt_sha256','review_reason_codes_sha256'))
        _require(all(type(value) is str and re.fullmatch('[a-f0-9]{64}',value) is not None
            for value in hashes) and
            recovered['policy_sha256']==admit(POLICY['id'])['policy_sha256'],
            'RECOVERY_EVIDENCE_BINDING')
    for name in ('broker_connected', 'live_orders_enabled', 'release_approved', 'application_accounts_changed'):
        if name in result: _require(result[name] is False, 'UNEXPECTED_AUTHORITY')
    _require_no_nested_offline_authority(result)


def source_digest(root):
    """Fingerprint executed text inputs independent of checkout line endings.

    Git's ordinary Windows checkout may materialize text as CRLF while Linux
    materializes the same tree as LF.  These inputs are all text source or
    configuration, so normalize only CRLF pairs before hashing.  Lone CR bytes
    and every other byte remain significant.
    """
    root = Path(root); resolved_root = root.resolve(strict=True); entries = []
    paths = set(root.glob('nexus/*.py')) | set(root.glob('tests/*.py')) | set(root.glob('tools/*.py')) | set(root.glob('tools/*.cjs')) | set(root.glob('tools/*.ps1'))
    paths |= set(root.glob('ops/*.py')) | set(root.glob('ops/*.mjs'))
    paths |= set(root.glob('.github/workflows/*.yml')) | set(root.glob('.github/workflows/*.yaml')) | set(root.glob('portable/*.py'))
    paths |= {root/'pyproject.toml', root/'dashboard/portal_preview.html', root/'installer/NexusOperative.iss'}
    paths |= {root/name for name in ('.gitignore','.gitleaks.toml','.github/CODEOWNERS','.github/dependabot.yml') if (root/name).is_file()}
    for path in sorted(paths):
        try:
            before=path.lstat()
            if not stat.S_ISREG(before.st_mode):raise OSError()
            resolved=path.resolve(strict=True)
            if not resolved.is_relative_to(resolved_root):raise OSError()
            descriptor=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
            try:
                opened=os.fstat(descriptor)
                if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(before,opened):raise OSError()
                with os.fdopen(descriptor,'rb') as source_file:
                    descriptor=-1;source=source_file.read()
            finally:
                if descriptor>=0:os.close(descriptor)
            after=path.lstat()
            if not stat.S_ISREG(after.st_mode) or not os.path.samestat(before,after):raise OSError()
        except OSError:
            raise ReleaseTrialError('RELEASE_SOURCE_FILE_INVALID') from None
        source=source.replace(b'\r\n',b'\n')
        entries.append((path.relative_to(root).as_posix(), hashlib.sha256(source).hexdigest()))
    return dict(files=len(entries), sha256=hashlib.sha256(json.dumps(entries, separators=(',', ':')).encode()).hexdigest())


def _profile_timeout_seconds(profile):
    """Keep the slow native Windows reconciliation fixture bounded with measured headroom."""
    if profile == 'reconciliation_acceptance' and platform.system() == 'Windows':
        return WINDOWS_RECONCILIATION_ACCEPTANCE_TIMEOUT_SECONDS
    return DEFAULT_CHILD_TIMEOUT_SECONDS


def _expected_version(value):
    from nexus.release_roadmap import REVISION
    if value is not None and (type(value) is not str or value!=REVISION):
        raise ReleaseTrialError('RELEASE_TRIAL_VERSION_MISMATCH')
    return REVISION


def run(*, expected_version=None):
    revision = _expected_version(expected_version)
    root = Path(__file__).resolve().parents[1]
    source = source_digest(root); results = {}; timings = {}
    with tempfile.TemporaryDirectory(prefix='nexus-release-trials-') as temporary:
        for profile in PROFILES:
            directory = Path(temporary)/profile; directory.mkdir()
            env = {**os.environ, 'NEXUS_PORTABLE_DATA': str(directory)}
            expression = 'import json; from nexus.release_trials import _execute; print(json.dumps(_execute(' + repr(profile) + '),allow_nan=False))'
            started = time.perf_counter()
            timed_out = False
            try:
                child = subprocess.run([sys.executable, '-c', expression], cwd=root, env=env,
                                       capture_output=True,
                                       timeout=_profile_timeout_seconds(profile))
            except subprocess.TimeoutExpired:
                timed_out = True
            if timed_out:
                # Raise after leaving the handler so the secret-bearing child
                # exception is not retained through ``__context__``.
                raise ReleaseTrialError(
                    'RELEASE_TRIAL_' + profile.upper() + '_CHILD_TIMEOUT') from None
            if child.returncode != 0:
                _child_failure(profile, child)
            invalid_report = False
            try:
                stdout = (child.stdout.decode('utf-8')
                    if type(child.stdout) is bytes else child.stdout)
                if type(stdout) is not str:
                    raise ValueError('child stdout type')
                result = json.loads(stdout)
            except (UnicodeError, ValueError, TypeError):
                invalid_report = True
            if invalid_report:
                # Raise only after leaving the decoder/parser handler so raw
                # child bytes/text cannot survive through ``__context__``.
                raise ReleaseTrialError('RELEASE_TRIAL_INVALID_CHILD_REPORT')
            _validate(profile, result)
            results[profile] = result; timings[profile] = round(time.perf_counter()-started, 3)
    _require(source_digest(root) == source, 'SOURCE_CHANGED_DURING_RUN')
    return dict(mode='BOUNDED_OFFLINE_RELEASE_TRIALS', version=revision, source_fingerprint=source,
        passed=True, environment=dict(python=platform.python_version(), system=platform.system(), sqlite=sqlite3.sqlite_version),
        profiles=results, elapsed_seconds=timings,
        production_release_ready=False, release_approved=False, real_market_realism_authenticated=False,
        actual_broker_acceptance=False, sustained_forward_acceptance=False, native_windows_acceptance=False,
        live_orders_enabled=False, money_movement_enabled=False,
        limitations='Disposable offline process/HTTP/accounting trials. Wall-clock local storage timings include current machine load and are not broker or market latency. Synthetic quotes and assumed liquidity/fees cannot authenticate real-market performance, profitability, source provenance or complete 1.0 acceptance.')


def _output_parent_identity(path):
    """Capture one canonical, non-symlink report parent."""
    try:
        before = path.lstat()
        resolved = path.resolve(strict=True)
        after = path.lstat()
    except OSError:
        raise
    if (not stat.S_ISDIR(before.st_mode) or
            not stat.S_ISDIR(after.st_mode) or resolved != path or
            stat.S_ISLNK(before.st_mode) or stat.S_ISLNK(after.st_mode) or
            (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino)):
        raise OSError('release output parent is not an exact directory')
    return after.st_dev, after.st_ino


def _output_parent_matches(path, identity):
    try:
        return _output_parent_identity(path) == identity
    except OSError:
        return False


def _output_file_matches(path, descriptor):
    try:
        before = path.lstat()
        opened = os.fstat(descriptor)
        after = path.lstat()
    except OSError:
        return False
    identity = opened.st_dev, opened.st_ino
    return (stat.S_ISREG(before.st_mode) and
        stat.S_ISREG(opened.st_mode) and
        stat.S_ISREG(after.st_mode) and opened.st_nlink == 1 and
        (before.st_dev, before.st_ino) == identity and
        (after.st_dev, after.st_ino) == identity)


def _output_scope_matches(path, descriptor, parent_identity):
    """Sample the public leaf only while parent samples agree."""
    return (_output_parent_matches(path.parent, parent_identity) and
        _output_file_matches(path, descriptor) and
        _output_parent_matches(path.parent, parent_identity))


def _write_output(path, encoded):
    path = Path(os.path.abspath(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    parent_identity = _output_parent_identity(path.parent)
    flags = (os.O_WRONLY | os.O_CREAT | os.O_EXCL |
        getattr(os, 'O_CLOEXEC', 0) | getattr(os, 'O_NOFOLLOW', 0) |
        getattr(os, 'O_BINARY', 0))
    parent_descriptor = None
    descriptor = None
    try:
        if os.name != 'nt':
            parent_flags = (os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) |
                getattr(os, 'O_CLOEXEC', 0) |
                getattr(os, 'O_NOFOLLOW', 0))
            parent_descriptor = os.open(path.parent, parent_flags)
            opened_parent = os.fstat(parent_descriptor)
            if (not stat.S_ISDIR(opened_parent.st_mode) or
                    (opened_parent.st_dev, opened_parent.st_ino) !=
                    parent_identity or
                    not _output_parent_matches(path.parent, parent_identity)):
                raise OSError('release output parent changed before create')
            descriptor = os.open(path.name, flags, 0o600,
                dir_fd=parent_descriptor)
        else:
            if not _output_parent_matches(path.parent, parent_identity):
                raise OSError('release output parent changed before create')
            descriptor = os.open(path, flags, 0o600)
        stream = os.fdopen(descriptor, 'w', encoding='utf-8', newline='')
        descriptor = None
        with stream:
            stream.write(encoded)
            stream.flush()
            if not _output_scope_matches(
                    path, stream.fileno(), parent_identity):
                raise OSError('release output path changed before file sync')
            os.fsync(stream.fileno())
            if not _output_scope_matches(
                    path, stream.fileno(), parent_identity):
                raise OSError('release output path changed during file sync')
            if parent_descriptor is not None:
                os.fsync(parent_descriptor)
                opened_parent = os.fstat(parent_descriptor)
                if (not stat.S_ISDIR(opened_parent.st_mode) or
                        (opened_parent.st_dev, opened_parent.st_ino) !=
                        parent_identity):
                    raise OSError('release output parent descriptor changed')
            if not _output_scope_matches(
                    path, stream.fileno(), parent_identity):
                raise OSError('release output path changed before acknowledgement')
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if parent_descriptor is not None:
            os.close(parent_descriptor)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--expected-version'); args = parser.parse_args()
    try:
        report = run(expected_version=args.expected_version)
        encoded = json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + '\n'
        if args.output:
            _write_output(args.output, encoded)
        print(encoded, end='')
    except (ValueError, OSError, subprocess.SubprocessError, KeyError) as error:
        # Only allowlisted fixed codes are emitted. Raw child stderr,
        # exception text, paths, environment and credential values stay hidden.
        parser.exit(1, 'Release trials failed: ' + _safe_failure_code(error) + '\n')


if __name__ == '__main__': main()
