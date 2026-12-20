"""Bind a private observation-pair review to accepted activity history.

This offline composition replays the complete cooperating pacing, activity and
acceptance journals before and after balance arithmetic.  It never reads a
credential, contacts a provider, writes evidence or grants order authority.
"""
import argparse
import getpass
import json
import os
import re
import sqlite3
import stat
from pathlib import Path

from nexus.alpaca_paper_contract import sha
from nexus.broker_activity_store import BrokerActivityStore
from nexus.broker_activity_store import MAX_DATABASE_BYTES as ACTIVITY_DATABASE_BYTES
from nexus import paper_observation_review
from nexus import portable_paper_observation as portable
from nexus import alpaca_activity_normalizer as adapter
from nexus.paper_activity_acceptance_store import PaperActivityAcceptanceStore
from nexus.paper_activity_acceptance_store import MAX_DATABASE_BYTES as ACCEPTANCE_DATABASE_BYTES
from nexus.paper_activity_acceptance_probe import status as acceptance_status
from nexus.paper_read_pacing import PaperReadPacing
from nexus.paper_read_pacing import MAX_DATABASE_BYTES as PACING_DATABASE_BYTES
from nexus.sqlite_journal_guard import (
    capture_file_fingerprints, capture_file_identities, check_path_set,
    require_file_fingerprints, require_file_identities)

POLICY = 'nexus.paper-reconciliation-acceptance.v2'
STABILITY_POLICY = 'nexus.paper-reconciliation-stability-guard.v9'
JOURNAL_FINGERPRINT_PREFIX = 'PAPER_RECONCILIATION_ACCEPTANCE_'
PACING_STORE_TYPE=PaperReadPacing
ACTIVITY_STORE_TYPE=BrokerActivityStore
ACCEPTANCE_STORE_TYPE=PaperActivityAcceptanceStore

FIXTURE_CHECKS = (
    'passed', 'repeat_review_matches', 'stability_guard_repeat_matches',
    'journal_file_fingerprints_rechecked',
    'journal_file_identities_rechecked', 'journal_store_bindings_rechecked',
    'selected_journal_leaf_links_rejected',
    'semantic_reader_failures_rechecked',
    'identity_replacement_failure_rejected', 'store_retarget_rejected',
    'journals_unchanged', 'unbound_history_rejected',
    'continuation_required_history_rejected',
    'out_of_window_observations_rejected',
    'declared_windows_cover_observation_envelope', 'stability_guard_bound',
    'declared_source_mismatch_rejected', 'guard_declared_sources_agree',
    'changed_guard_balance_rejected', 'unavailable_position_balance_rejected',
    'cash_buying_power_divergence_rejected',
    'unordered_guard_windows_rejected',
    'outer_guard_window_coverage_rejected',
    'guard_retained_fill_events_absent',
    'guard_collection_observed_fill_events_absent',
    'late_collected_historical_fill_rejected',
    'guard_collection_observed_fee_events_absent',
    'late_collected_historical_fee_rejected',
    'guard_retained_fee_date_overlaps_absent',
    'guard_fee_date_overlap_detected', 'exact_activity_head_bound',
    'complete_accepted_history_replayed', 'legacy_baseline_absent',
    'complete_pacing_sessions_accepted', 'accepted_pacing_operations_typed',
    'accepted_pacing_result_receipts_bound',
    'accepted_pacing_request_targets_bound',
    'complete_retained_batches_accepted',
    'complete_collection_observations_accepted',
    'all_collection_cursor_sequences_complete',
    'observation_arithmetic_evaluated', 'private_scope_omitted')
FIXTURE_AUTHORITY_FLAGS = (
    'guard_balance_instants_verified',
    'guard_observation_windows_verified_quiet',
    'requested_window_boundaries_verified', 'actual_provider_access',
    'actual_vault_access', 'broker_account_reconciled',
    'spendable_funds_verified', 'ready_for_routing', 'broker_connected',
    'live_orders_enabled', 'money_movement_enabled', 'release_approved')
PUBLIC_FIXTURE_KEYS = frozenset(
    ('source', *FIXTURE_CHECKS, *FIXTURE_AUTHORITY_FLAGS))


def _fail(code):
    raise ValueError('PAPER_RECONCILIATION_ACCEPTANCE_' + code)


def _accepted(status):
    """Require every retained cooperating transition, not merely accepted tail replay."""
    return (
        status['cross_journal_recovery_state'] == 'BOUND_TRANSITIONS_REPLAYED_REVIEW_REQUIRED'
        and status['cross_journal_heads_match'] is True
        and status['accepted_transitions'] > 0
        and status['preexisting_history_unverified'] is False
        and status['accepted_transitions'] == status['sessions']
        and status['accepted_transitions'] == status['retained_batches']
        and status['accepted_transitions'] == status['retained_collection_observations']
        and status['all_collection_cursor_sequences_complete'] is True
        and status['all_pacing_operations_typed'] is True
        and status['all_pacing_result_receipts_bound'] is True
        and status['all_pacing_request_targets_bound'] is True
        and status['all_pacing_normalized_results_bound'] is True
        and status['replayed_accepted_transitions'] == status['accepted_transitions']
        and status['latest_acceptance_record_replayed'] is True
        and status['all_accepted_transitions_replayed'] is True
    )


def _journal_file_scope(pacing_path, activity_store_path, acceptance_store_path):
    selected=tuple(Path(value) for value in
        (pacing_path,activity_store_path,acceptance_store_path))
    observed=[]
    for path in selected:
        try:value=path.lstat()
        except OSError:_fail('SELECTED_JOURNAL_UNAVAILABLE')
        if (stat.S_ISLNK(value.st_mode) or not stat.S_ISREG(value.st_mode) or
                value.st_nlink!=1):
            _fail('SELECTED_JOURNAL_LEAF_INVALID')
        observed.append(value)
    paths = check_path_set(selected,JOURNAL_FINGERPRINT_PREFIX)
    # check_path_set intentionally resolves relationships between the three
    # stores.  Rebind that canonical result to the caller-selected leaves so a
    # final-component link or pathname swap cannot silently select a different
    # private history before the ordinary identity/fingerprint fence begins.
    for path,resolved,before in zip(selected,paths,observed):
        try:
            after=path.lstat();canonical=resolved.lstat()
        except OSError:_fail('SELECTED_JOURNAL_CHANGED')
        if (stat.S_ISLNK(after.st_mode) or not stat.S_ISREG(after.st_mode) or
                after.st_nlink!=1 or not os.path.samestat(before,after) or
                not os.path.samestat(after,canonical)):
            _fail('SELECTED_JOURNAL_CHANGED')
    limits = (PACING_DATABASE_BYTES, ACTIVITY_DATABASE_BYTES, ACCEPTANCE_DATABASE_BYTES)
    identities=capture_file_identities(paths,JOURNAL_FINGERPRINT_PREFIX)
    fingerprints=capture_file_fingerprints(paths,limits,JOURNAL_FINGERPRINT_PREFIX)
    return paths,limits,identities,fingerprints


def _store_binding(stores,paths):
    if (type(stores) is not tuple or len(stores)!=3 or
            tuple(type(value) for value in stores)!=(PACING_STORE_TYPE,
                ACTIVITY_STORE_TYPE,ACCEPTANCE_STORE_TYPE)):
        _fail('STORE_BINDING_CHANGED')
    try:
        binding=tuple((value.path.resolve(),value.account_digest) for value in stores)
    except (AttributeError,OSError,RuntimeError,TypeError,ValueError):
        _fail('STORE_BINDING_CHANGED')
    if (tuple(value[0] for value in binding)!=paths or
            len({value[1] for value in binding})!=1):
        _fail('STORE_BINDING_CHANGED')
    return binding


def _require_journals(paths,limits,identities,fingerprints,stores=None,binding=None):
    require_file_identities(paths,identities,JOURNAL_FINGERPRINT_PREFIX)
    require_file_fingerprints(paths,limits,fingerprints,JOURNAL_FINGERPRINT_PREFIX)
    if stores is not None and _store_binding(stores,paths)!=binding:
        _fail('STORE_BINDING_CHANGED')


def _stable_reader(paths,limits,identities,fingerprints,stores=None,binding=None):
    """Recheck the complete journal set after every semantic reader exit."""
    def require_unchanged():
        _require_journals(paths,limits,identities,fingerprints,stores,binding)
    def read(reader):
        try:
            value=reader()
        except BaseException:
            require_unchanged()
            raise
        require_unchanged()
        return value
    return read


def _declared_window_coverage(receipts, scopes, first, last):
    """Union requested windows exactly; never infer received/provider coverage."""
    opening = {k:paper_observation_review._instant(first['read_timing'][k])
        for k in ('started_at','completed_at')}
    closing = {k:paper_observation_review._instant(last['read_timing'][k])
        for k in ('started_at','completed_at')}
    if opening['completed_at'] >= closing['started_at']:
        _fail('OBSERVATION_WINDOWS_NOT_ORDERED')
    windows = []
    for scope in scopes:
        receipt = receipts.get(scope['retained_receipt_sha256'])
        if receipt is None: _fail('ACCEPTED_RECEIPT_CHANGED')
        start, end = adapter._instant(receipt['after']), adapter._instant(receipt['until'])
        if start >= end: _fail('DECLARED_WINDOW_INVALID')
        windows.append((start, end))
    merged = []
    for start, end in sorted(windows):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else: merged.append([start, end])
    if not any(start <= opening['started_at'] and end >= closing['completed_at']
        for start, end in merged):
        _fail('DECLARED_WINDOWS_DO_NOT_COVER_OBSERVATION_ENVELOPE')
    return [dict(after=start, until=end) for start, end in merged]


def _preflight_pair_observations(*, expected_account_id,
        opening_observation, closing_observation):
    """Validate and detach public pair identity before private journals."""
    if type(expected_account_id) is not str:
        _fail('ACCOUNT_REFERENCE')
    try:
        account = adapter._uuid(expected_account_id)
    except ValueError:
        _fail('ACCOUNT_REFERENCE')
    first, last = (portable.validate(opening_observation),
        portable.validate(closing_observation))
    if first['account_id'] != account or last['account_id'] != account:
        _fail('ACCOUNT_DISAGREEMENT')
    return first, last


def review(*, expected_account_id, pacing_path, activity_store_path,
           acceptance_store_path, expected_activity_head,
           opening_observation, closing_observation):
    """Read-only composition of accepted collection history and balance review."""
    if (type(expected_activity_head) is not str or
            re.fullmatch(r'[0-9a-f]{64}',expected_activity_head) is None):
        _fail('ACTIVITY_HEAD_REFERENCE')
    first,last=_preflight_pair_observations(
        expected_account_id=expected_account_id,
        opening_observation=opening_observation,
        closing_observation=closing_observation)
    journal_paths,journal_limits,journal_identities,journal_fingerprints=_journal_file_scope(
        pacing_path, activity_store_path, acceptance_store_path)
    stable_files=_stable_reader(journal_paths,journal_limits,journal_identities,
        journal_fingerprints)
    stores=stable_files(lambda:(PaperReadPacing(journal_paths[0],expected_account_id),
        BrokerActivityStore(journal_paths[1],expected_account_id),
        PaperActivityAcceptanceStore(journal_paths[2],expected_account_id)))
    binding=_store_binding(stores,journal_paths)
    _pacing_store,activity_store,acceptance_store=stores
    stable_read=_stable_reader(journal_paths,journal_limits,journal_identities,
        journal_fingerprints,stores,binding)
    status_options=dict(expected_account_id=expected_account_id,
        pacing_path=journal_paths[0],activity_store_path=journal_paths[1],
        acceptance_store_path=journal_paths[2])
    before = stable_read(lambda: acceptance_status(**status_options))
    if not _accepted(before):
        _fail('ACCEPTED_HISTORY_REQUIRED')
    if before['retention_head_sha256'] != expected_activity_head:
        _fail('ACTIVITY_HEAD_DISAGREEMENT')

    retained=stable_read(activity_store.inspect)
    scopes=stable_read(acceptance_store.replay_scopes)
    if retained['head_sha256'] != expected_activity_head or len(scopes) != before['accepted_transitions']:
        _fail('JOURNALS_CHANGED_DURING_REVIEW')
    windows=stable_read(lambda:_declared_window_coverage(
        retained['receipts'],scopes,first,last))
    window_digest=stable_read(lambda:sha(dict(
        account_sha256=before['account_sha256'],windows=windows)))
    component = stable_read(lambda: paper_observation_review.review(
        activity_store,
        expected_account_id=expected_account_id, expected_head=expected_activity_head,
        opening_observation=first, closing_observation=last))

    after = stable_read(lambda: acceptance_status(**status_options))
    if before != after:
        _fail('JOURNALS_CHANGED_DURING_REVIEW')
    if component['head_sha256'] != after['retention_head_sha256']:
        _fail('COMPONENT_HEAD_DISAGREEMENT')
    scope = dict(policy=POLICY, account_sha256=after['account_sha256'],
        pacing_head_sha256=after['pacing_head_sha256'],
        activity_head_sha256=after['retention_head_sha256'],
        acceptance_head_sha256=after['acceptance_head_sha256'],
        declared_collection_window_union_sha256=window_digest,
        accepted_transitions=after['accepted_transitions'],
        opening_manifest_sha256=component['opening_manifest_sha256'],
        closing_manifest_sha256=component['closing_manifest_sha256'],
        observation_review_sha256=component['input_sha256'])
    return stable_read(lambda:dict(mode='PAPER_RECONCILIATION_ACCEPTANCE_REVIEW',
        status='REVIEW_REQUIRED', read_only=True, **scope, input_sha256=sha(scope),
        journals_rechecked_unchanged=True, journal_files_rechecked_unchanged=True,
        journal_file_identities_rechecked=True,journal_store_bindings_rechecked=True,
        semantic_reader_failures_rechecked=True,
        complete_accepted_history_replayed=True,
        legacy_baseline_absent=True, complete_pacing_sessions_accepted=True,
        accepted_pacing_operations_typed=True,
        accepted_pacing_result_receipts_bound=True,
        accepted_pacing_request_targets_bound=True,
        complete_retained_batches_accepted=True,
        complete_collection_observations_accepted=True,
        all_collection_cursor_sequences_complete=True,
        declared_collection_windows_cover_observation_envelope=True,
        declared_window_coverage_scope='REQUESTED_CREATION_WINDOWS_ONLY_NOT_RECEIVED_ACTIVITY_COVERAGE',
        requested_window_boundaries_verified=False,
        acceptance_recovery_state=after['cross_journal_recovery_state'],
        observation_review=component,
        admission_reserved=False, source_attested=False,
        source_coverage_verified=False, activity_coverage_verified=False,
        fee_coverage_complete=False, fee_execution_links_verified=False,
        balance_instants_verified=False, observation_windows_verified_quiet=False,
        holds_reconciled=False, broker_account_reconciled=False,
        spendable_funds_verified=False, ledger_applied=False,
        ready_for_routing=False, broker_connected=False, live_orders_enabled=False,
        money_movement_enabled=False, automatic_retry=False,
        automatic_continuation=False, release_approved=False,
        limitations='Complete local accepted-history replay binds this supplied observation pair to one exact retained activity head. The union of declared creation windows covers the full observation envelope geometrically only; it does not prove provider boundary semantics or received/late/corrected activity coverage. It does not attest the provider, prove complete activity/fee coverage, turn sequential reads into atomic balances, verify holds or spendable funds, coordinate other hosts/writers, authorize orders or approve release. Keep all journals, observations and output outside Git; never erase uncertainty to retry.'))


def _guard_windows(pre_opening, opening, closing, post_closing):
    try:
        windows = {label:{key:paper_observation_review._instant(observation['read_timing'][key])
            for key in ('started_at','completed_at')}
            for label,observation in (('pre_opening',pre_opening),('opening',opening),
                                      ('closing',closing),('post_closing',post_closing))}
    except (KeyError, TypeError, ValueError):
        _fail('GUARD_TIME_INVALID')
    ordered = ('pre_opening','opening','closing','post_closing')
    if any(windows[label]['started_at'] > windows[label]['completed_at'] for label in ordered):
        _fail('GUARD_TIME_INVALID')
    if any(windows[first]['completed_at'] >= windows[second]['started_at']
        for first,second in zip(ordered,ordered[1:])):
        _fail('GUARD_WINDOWS_NOT_ORDERED')
    return windows


def _guard_fill_events(retained, windows):
    """Return explicit retained fills in either stability band, never infer coverage."""
    bands=((windows['pre_opening']['started_at'],windows['opening']['completed_at']),
           (windows['closing']['started_at'],windows['post_closing']['completed_at']))
    events=[]
    for row in retained['normalized_activities']:
        if row['kind']=='FILL' and any(start <= row['occurred_at'] <= end for start,end in bands):
            events.append(row['activity_id'])
    return sorted(set(events))


def _guard_fee_date_events(retained, windows):
    """Return fee IDs whose unverified date overlaps the observation envelope.

    Fee dates are not posting/execution instants, including when the provider
    supplies a timestamp-shaped value.  Compare UTC calendar dates only and
    fail closed anywhere from the pre-opening read through the post-closing
    read rather than inventing a quiet fee interval between the edge bands.
    """
    first_date=windows['pre_opening']['started_at'][:10]
    last_date=windows['post_closing']['completed_at'][:10]
    events=[]
    for row in retained['normalized_activities']:
        if (row['kind'] in ('CFEE','FEE') and
            first_date <= row['reported_date'][:10] <= last_date):
            events.append(row['activity_id'])
    return sorted(set(events))


def _guard_collection_events(retained, scopes, windows, kinds):
    """Return selected activities read during the outer envelope.

    Event/reporting time alone cannot prove stability: an older fill or fee may
    first become visible in a collection read while the four account
    observations are in progress.  Treat touching collection intervals as
    overlapping and report identifiers only to the private caller; public
    evidence retains counts.
    """
    envelope=(windows['pre_opening']['started_at'],
        windows['post_closing']['completed_at'])
    event_ids={row['activity_id'] for row in retained['normalized_activities']
        if row['kind'] in kinds}
    events=[]
    for scope in scopes:
        receipt=retained['receipts'].get(scope['retained_receipt_sha256'])
        if receipt is None: _fail('ACCEPTED_RECEIPT_CHANGED')
        observation=receipt.get('collection_observation')
        if not isinstance(observation,dict): _fail('ACCEPTED_HISTORY_REQUIRED')
        try:
            started=paper_observation_review._instant(observation['read_started_at'])
            completed=paper_observation_review._instant(observation['read_completed_at'])
        except (KeyError,TypeError,ValueError):
            _fail('GUARD_COLLECTION_TIME_INVALID')
        if started>completed: _fail('GUARD_COLLECTION_TIME_INVALID')
        if started<=envelope[1] and completed>=envelope[0]:
            events.extend(event_ids.intersection(receipt['activity_ids']))
    return sorted(set(events))


def _guard_collection_fill_events(retained, scopes, windows):
    return _guard_collection_events(retained,scopes,windows,('FILL',))


def _guard_collection_fee_events(retained, scopes, windows):
    return _guard_collection_events(retained,scopes,windows,('CFEE','FEE'))


def _guard_declared_sources_agree(retained, scopes, source):
    """Bind every accepted activity receipt to the observations' source label.

    Both labels remain unverified declarations.  Equality only prevents a
    composed review from silently mixing injected history with HTTPS-labelled
    balances (or the reverse); it does not attest either source.
    """
    for scope in scopes:
        receipt=retained['receipts'].get(scope['retained_receipt_sha256'])
        if receipt is None: _fail('ACCEPTED_RECEIPT_CHANGED')
        observation=receipt.get('collection_observation')
        if not isinstance(observation,dict): _fail('ACCEPTED_HISTORY_REQUIRED')
        if observation.get('declared_transport')!=source:
            return False
    return True


def _preflight_stability_observations(*,expected_account_id,
        pre_opening_observation,opening_observation,closing_observation,
        post_closing_observation):
    """Validate and detach all public guard evidence before private paths."""
    if type(expected_account_id) is not str:
        _fail('GUARD_ACCOUNT_DISAGREEMENT')
    observations=tuple(portable.validate(value) for value in
        (pre_opening_observation,opening_observation,closing_observation,
         post_closing_observation))
    pre_opening,opening,closing,post_closing=observations
    if any(value['account_id']!=expected_account_id for value in observations):
        _fail('GUARD_ACCOUNT_DISAGREEMENT')
    if len({value['manifest_sha256'] for value in observations})!=4:
        _fail('GUARD_MANIFEST_REUSE')
    if len({value['source'] for value in observations})!=1:
        _fail('GUARD_SOURCE_DISAGREEMENT')
    if any(value['open_order_count']!=0 for value in observations):
        _fail('GUARD_OPEN_ORDERS_UNRECONCILED')
    if any(value['checks']!='OBSERVED_FIELDS_COVERED' for value in observations):
        _fail('GUARD_OBSERVATION_REQUIRES_REVIEW')
    if any(value['observed_inventory']['btc_unavailable_difference']!='0'
            for value in observations):
        _fail('GUARD_UNAVAILABLE_POSITION_BALANCE')
    if any(value['observed_inventory']['cash']!=
            value['observed_inventory']['non_marginable_buying_power']
            for value in observations):
        _fail('GUARD_CASH_BUYING_POWER_DIVERGENCE')
    windows=_guard_windows(pre_opening,opening,closing,post_closing)
    for guard,inner in ((pre_opening,opening),(closing,post_closing)):
        if (guard['account_fields_sha256']!=inner['account_fields_sha256'] or
            guard['position_count']!=inner['position_count'] or
            guard['observed_inventory']!=inner['observed_inventory']):
            _fail('GUARD_BALANCE_CHANGED')
    return observations,windows


def review_with_stability_guards(*, expected_account_id, pacing_path, activity_store_path,
        acceptance_store_path, expected_activity_head, pre_opening_observation,
        opening_observation, closing_observation, post_closing_observation):
    """Bind four ordered supplied observations without promoting them to quiet instants."""
    if (type(expected_activity_head) is not str or
            re.fullmatch(r'[0-9a-f]{64}',expected_activity_head) is None):
        _fail('ACTIVITY_HEAD_REFERENCE')
    observations,windows=_preflight_stability_observations(
        expected_account_id=expected_account_id,
        pre_opening_observation=pre_opening_observation,
        opening_observation=opening_observation,
        closing_observation=closing_observation,
        post_closing_observation=post_closing_observation)
    pre_opening,opening,closing,post_closing=observations
    journal_paths,journal_limits,journal_identities,journal_fingerprints=_journal_file_scope(
        pacing_path, activity_store_path, acceptance_store_path)
    stable_files=_stable_reader(journal_paths,journal_limits,journal_identities,
        journal_fingerprints)
    stores=stable_files(lambda:(PaperReadPacing(journal_paths[0],expected_account_id),
        BrokerActivityStore(journal_paths[1],expected_account_id),
        PaperActivityAcceptanceStore(journal_paths[2],expected_account_id)))
    binding=_store_binding(stores,journal_paths)
    _pacing_store,activity_store,acceptance_store=stores
    stable_read=_stable_reader(journal_paths,journal_limits,journal_identities,
        journal_fingerprints,stores,binding)
    status_options=dict(expected_account_id=expected_account_id,
        pacing_path=journal_paths[0],activity_store_path=journal_paths[1],
        acceptance_store_path=journal_paths[2])
    before=stable_read(lambda: acceptance_status(**status_options))
    if not _accepted(before): _fail('ACCEPTED_HISTORY_REQUIRED')

    accepted=stable_read(lambda: review(expected_account_id=expected_account_id,
        pacing_path=journal_paths[0],activity_store_path=journal_paths[1],
        acceptance_store_path=journal_paths[2],
        expected_activity_head=expected_activity_head,opening_observation=opening,
        closing_observation=closing))
    if accepted['observation_review']['arithmetic_evaluated'] is not True:
        _fail('GUARD_INNER_REVIEW_BLOCKED')
    retained=stable_read(activity_store.inspect)
    scopes=stable_read(acceptance_store.replay_scopes)
    if retained['head_sha256']!=expected_activity_head or len(scopes)!=before['accepted_transitions']:
        _fail('JOURNALS_CHANGED_DURING_REVIEW')
    if not stable_read(lambda:_guard_declared_sources_agree(
            retained,scopes,pre_opening['source'])):
        _fail('GUARD_DECLARED_SOURCE_DISAGREEMENT')
    declared_windows=stable_read(lambda:_declared_window_coverage(
        retained['receipts'],scopes,pre_opening,post_closing))
    fill_events=stable_read(lambda:_guard_fill_events(retained,windows))
    if fill_events: _fail('GUARD_RETAINED_FILL_PRESENT')
    collection_fill_events=stable_read(lambda:_guard_collection_fill_events(
        retained,scopes,windows))
    if collection_fill_events: _fail('GUARD_COLLECTION_FILL_PRESENT')
    collection_fee_events=stable_read(lambda:_guard_collection_fee_events(
        retained,scopes,windows))
    if collection_fee_events: _fail('GUARD_COLLECTION_FEE_PRESENT')
    fee_date_events=stable_read(lambda:_guard_fee_date_events(retained,windows))
    if fee_date_events: _fail('GUARD_RETAINED_FEE_TIMING_AMBIGUOUS')
    after=stable_read(lambda: acceptance_status(**status_options))
    final_activity=stable_read(activity_store.inspect)
    if before!=after or final_activity['head_sha256']!=expected_activity_head:
        _fail('JOURNALS_CHANGED_DURING_REVIEW')
    scope=dict(policy=STABILITY_POLICY,account_sha256=after['account_sha256'],
        activity_head_sha256=expected_activity_head,
        accepted_reconciliation_sha256=accepted['input_sha256'],
        pre_opening_manifest_sha256=pre_opening['manifest_sha256'],
        opening_manifest_sha256=opening['manifest_sha256'],
        closing_manifest_sha256=closing['manifest_sha256'],
        post_closing_manifest_sha256=post_closing['manifest_sha256'],
        declared_guard_window_union_sha256=sha(dict(account_sha256=after['account_sha256'],
            windows=declared_windows)))
    return stable_read(lambda:dict(mode='PAPER_RECONCILIATION_STABILITY_GUARD_REVIEW',status='REVIEW_REQUIRED',
        read_only=True,**scope,input_sha256=sha(scope),accepted_reconciliation_review=accepted,
        guard_windows=windows,guard_manifests_distinct=True,guard_windows_ordered=True,
        adjacent_guard_balances_stable=True,guard_declared_sources_agree=True,
        guard_retained_fill_events=0,
        guard_collection_observed_fill_events=0,
        guard_collection_observed_fee_events=0,
        guard_retained_fee_date_overlaps=0,
        accepted_declared_windows_cover_guard_envelope=True,journals_rechecked_unchanged=True,
        journal_files_rechecked_unchanged=True,
        journal_file_identities_rechecked=True,journal_store_bindings_rechecked=True,
        semantic_reader_failures_rechecked=True,
        admission_reserved=False,source_attested=False,source_coverage_verified=False,
        activity_coverage_verified=False,fee_coverage_complete=False,
        fee_execution_links_verified=False,balance_instants_verified=False,
        observation_windows_verified_quiet=False,holds_reconciled=False,
        broker_account_reconciled=False,spendable_funds_verified=False,ledger_applied=False,
        ready_for_routing=False,broker_connected=False,live_orders_enabled=False,
        money_movement_enabled=False,automatic_retry=False,automatic_continuation=False,
        release_approved=False,
        limitations='Four supplied manifests are distinct, ordered and locally balance-stable around the accepted inner comparison, and each reports zero unavailable BTC. Every accepted activity receipt and all four balance observations carry the same unverified declared source label; equality is not source attestation. Accepted declared creation windows cover the outer envelope, no retained fill appears in either guard band, no accepted receipt containing a retained fill or fee was collected during the outer observation envelope, and no retained fee reported date overlaps any UTC calendar date in that envelope. Collection-time absence is local retained-history evidence only. Fee dates are not posting/execution instants, so an overlap fails closed and absence does not prove quiet or complete fee history. This is not provider/source attestation, received-activity coverage, a quiet or atomic balance instant, fee/hold reconciliation, spendable-funds proof, routing permission or release approval. Missing, late, corrected, fee-only or activity outside retained history remains possible.'))


def fixture_report():
    """Synthetic disposable acceptance/reconciliation evidence; no external IO."""
    import tempfile
    from pathlib import Path
    from nexus.paper_activity_acceptance_evidence import ACCOUNT, _scope
    from nexus.paper_observation_review import _fixture_observation

    with tempfile.TemporaryDirectory(prefix='nexus-reconciliation-acceptance-') as directory:
        root = Path(directory)
        pacing, activity, acceptance, scope = _scope(root)
        acceptance.append(scope, admission=lambda:(pacing.inspect()['head_sha256'],
            activity.inspect()['head_sha256']))
        head = activity.inspect()['head_sha256']
        epoch = 1792195200  # 2026-10-17T00:00:00Z: inside the retained requested window.
        pre_opening = _fixture_observation(ACCOUNT, '1000', '0', epoch+98, epoch+99)
        opening = _fixture_observation(ACCOUNT, '1000', '0', epoch+100, epoch+101)
        closing = _fixture_observation(ACCOUNT, '1000', '0', epoch+102, epoch+103)
        post_closing = _fixture_observation(ACCOUNT, '1000', '0', epoch+104, epoch+105)
        paths = dict(expected_account_id=ACCOUNT, pacing_path=root/'pacing.sqlite3',
            activity_store_path=root/'activity.sqlite3',
            acceptance_store_path=root/'acceptance.sqlite3',
            expected_activity_head=head, opening_observation=opening,
            closing_observation=closing)
        result = review(**paths)
        linked_path=root/'selected-journal-link.sqlite3'
        os.link(paths['pacing_path'],linked_path)
        selected_journal_leaf_links_rejected=False
        try:
            review(**dict(paths,pacing_path=linked_path))
        except ValueError as error:
            selected_journal_leaf_links_rejected=(str(error)==
                'PAPER_RECONCILIATION_ACCEPTANCE_SELECTED_JOURNAL_LEAF_INVALID')
        finally:
            linked_path.unlink()
        before = tuple((path.name, path.read_bytes()) for path in sorted(root.iterdir()))
        repeated = review(**paths)
        guarded_paths=dict(paths,pre_opening_observation=pre_opening,
            post_closing_observation=post_closing)
        guarded=review_with_stability_guards(**guarded_paths)
        guarded_repeated=review_with_stability_guards(**guarded_paths)
        def relabel_source(observation):
            value=dict(observation,source='PAPER_HTTPS_READS')
            timing={key:float(token) if '.' in token or 'e' in token else int(token)
                for key,token in value['read_timing'].items()}
            observation_scope=dict(profile='nexus.paper-account-observation.v1',
                **{key:value[key] for key in ('account_fields_sha256',
                    'reported_inventory_sha256','position_count','open_order_count','source')},
                read_timing=timing)
            value['observation_sha256']=sha(observation_scope)
            value['manifest_sha256']=sha({key:item for key,item in value.items()
                if key!='manifest_sha256'})
            return portable.validate(value)
        source_mismatch_paths=dict(guarded_paths,**{field:relabel_source(guarded_paths[field])
            for field in ('pre_opening_observation','opening_observation',
                          'closing_observation','post_closing_observation')})
        declared_source_mismatch_rejected=False
        try: review_with_stability_guards(**source_mismatch_paths)
        except ValueError as error:
            declared_source_mismatch_rejected=(str(error)==
                'PAPER_RECONCILIATION_ACCEPTANCE_GUARD_DECLARED_SOURCE_DISAGREEMENT')
        unavailable_paths=dict(guarded_paths,
            pre_opening_observation=_fixture_observation(
                ACCOUNT,'1000','1',epoch+98,epoch+99,available='0.5'),
            opening_observation=_fixture_observation(
                ACCOUNT,'1000','1',epoch+100,epoch+101,available='0.5'),
            closing_observation=_fixture_observation(
                ACCOUNT,'1000','1',epoch+102,epoch+103,available='0.5'),
            post_closing_observation=_fixture_observation(
                ACCOUNT,'1000','1',epoch+104,epoch+105,available='0.5'))
        unavailable_position_balance_rejected=False
        try: review_with_stability_guards(**unavailable_paths)
        except ValueError as error:
            unavailable_position_balance_rejected=(str(error)==
                'PAPER_RECONCILIATION_ACCEPTANCE_GUARD_UNAVAILABLE_POSITION_BALANCE')
        cash_buying_power_paths=dict(guarded_paths,**{
            field:_fixture_observation(ACCOUNT,'1000','0',start,end,buying='999')
            for field,start,end in (
                ('pre_opening_observation',epoch+98,epoch+99),
                ('opening_observation',epoch+100,epoch+101),
                ('closing_observation',epoch+102,epoch+103),
                ('post_closing_observation',epoch+104,epoch+105))})
        cash_buying_power_divergence_rejected=False
        try: review_with_stability_guards(**cash_buying_power_paths)
        except ValueError as error:
            cash_buying_power_divergence_rejected=(str(error)==
                'PAPER_RECONCILIATION_ACCEPTANCE_GUARD_CASH_BUYING_POWER_DIVERGENCE')
        after = tuple((path.name, path.read_bytes()) for path in sorted(root.iterdir()))
        unbound_root = root/'unbound'; unbound_root.mkdir()
        _, unbound_activity, _, _ = _scope(unbound_root)
        unbound_rejected = False
        try:
            review(expected_account_id=ACCOUNT,
                pacing_path=unbound_root/'pacing.sqlite3',
                activity_store_path=unbound_root/'activity.sqlite3',
                acceptance_store_path=unbound_root/'acceptance.sqlite3',
                expected_activity_head=unbound_activity.inspect()['head_sha256'],
                opening_observation=opening, closing_observation=closing)
        except ValueError as error:
            unbound_rejected = str(error) == 'PAPER_RECONCILIATION_ACCEPTANCE_ACCEPTED_HISTORY_REQUIRED'
        continuation_root = root/'continuation'; continuation_root.mkdir()
        partial_pacing, partial_activity, partial_acceptance, partial_scope = _scope(
            continuation_root, full_page=True)
        partial_acceptance.append(partial_scope, admission=lambda:(
            partial_pacing.inspect()['head_sha256'],partial_activity.inspect()['head_sha256']))
        continuation_rejected = False
        try:
            review(expected_account_id=ACCOUNT,
                pacing_path=continuation_root/'pacing.sqlite3',
                activity_store_path=continuation_root/'activity.sqlite3',
                acceptance_store_path=continuation_root/'acceptance.sqlite3',
                expected_activity_head=partial_activity.inspect()['head_sha256'],
                opening_observation=opening, closing_observation=closing)
        except ValueError as error:
            continuation_rejected = str(error) == 'PAPER_RECONCILIATION_ACCEPTANCE_ACCEPTED_HISTORY_REQUIRED'
        outside_rejected = False
        try:
            review(**dict(paths,opening_observation=_fixture_observation(ACCOUNT,'1000','0',1800000000,1800000001),
                closing_observation=_fixture_observation(ACCOUNT,'1000','0',1800000002,1800000003)))
        except ValueError as error:
            outside_rejected = str(error) == 'PAPER_RECONCILIATION_ACCEPTANCE_DECLARED_WINDOWS_DO_NOT_COVER_OBSERVATION_ENVELOPE'
        changed_guard_rejected = False
        try:
            review_with_stability_guards(**dict(guarded_paths,
                pre_opening_observation=_fixture_observation(ACCOUNT,'999','0',epoch+98,epoch+99)))
        except ValueError as error:
            changed_guard_rejected = str(error) == 'PAPER_RECONCILIATION_ACCEPTANCE_GUARD_BALANCE_CHANGED'
        unordered_guard_rejected = False
        try:
            review_with_stability_guards(**dict(guarded_paths,
                pre_opening_observation=_fixture_observation(ACCOUNT,'1000','0',epoch+99,epoch+100)))
        except ValueError as error:
            unordered_guard_rejected = str(error) == 'PAPER_RECONCILIATION_ACCEPTANCE_GUARD_WINDOWS_NOT_ORDERED'
        outer_guard_coverage_rejected = False
        try:
            review_with_stability_guards(**dict(guarded_paths,
                pre_opening_observation=_fixture_observation(ACCOUNT,'1000','0',epoch-2,epoch-1)))
        except ValueError as error:
            outer_guard_coverage_rejected = str(error) == 'PAPER_RECONCILIATION_ACCEPTANCE_DECLARED_WINDOWS_DO_NOT_COVER_OBSERVATION_ENVELOPE'
        exact_bound=(result['activity_head_sha256']==head and
            result['opening_manifest_sha256']==opening['manifest_sha256'] and
            result['closing_manifest_sha256']==closing['manifest_sha256'])
        replayed=(result['complete_accepted_history_replayed'] is True and
            result['journals_rechecked_unchanged'] is True and result['accepted_transitions']==1)
        complete=(result['legacy_baseline_absent'] is True and
            result['complete_pacing_sessions_accepted'] is True and
            result['accepted_pacing_operations_typed'] is True and
            result['accepted_pacing_result_receipts_bound'] is True and
            result['accepted_pacing_request_targets_bound'] is True and
            result['complete_retained_batches_accepted'] is True and
            result['complete_collection_observations_accepted'] is True)
        cursor_complete=result['all_collection_cursor_sequences_complete'] is True
        arithmetic=result['observation_review']['arithmetic_evaluated'] is True
        covered=result['declared_collection_windows_cover_observation_envelope'] is True
        guard_bound=(guarded['guard_manifests_distinct'] is True and
            guarded['guard_windows_ordered'] is True and
            guarded['adjacent_guard_balances_stable'] is True and
            guarded['guard_declared_sources_agree'] is True and
            guarded['guard_retained_fill_events']==0 and
            guarded['guard_collection_observed_fill_events']==0 and
            guarded['guard_collection_observed_fee_events']==0 and
            guarded['guard_retained_fee_date_overlaps']==0 and
            guarded['accepted_declared_windows_cover_guard_envelope'] is True and
            guarded['journals_rechecked_unchanged'] is True and
            guarded['balance_instants_verified'] is False and
            guarded['observation_windows_verified_quiet'] is False)
        fee_date_overlap_detected=_guard_fee_date_events({'normalized_activities':[{
            'kind':'FEE','activity_id':'synthetic-private-id','reported_date':'2026-10-18'}]},
            {'pre_opening':{'started_at':'2026-10-17T23:59:56+00:00'},
             'post_closing':{'completed_at':'2026-10-19T00:00:04+00:00'}}
            )==['synthetic-private-id']
        late_collection_fill_detected=_guard_collection_fill_events(
            {'normalized_activities':[{'kind':'FILL','activity_id':'synthetic-private-id'}],
             'receipts':{'receipt':{'activity_ids':['synthetic-private-id'],
                 'collection_observation':{'read_started_at':epoch+99,
                     'read_completed_at':epoch+99}}}},
            [{'retained_receipt_sha256':'receipt'}],_guard_windows(
                pre_opening,opening,closing,post_closing))==['synthetic-private-id']
        late_collection_fee_detected=_guard_collection_fee_events(
            {'normalized_activities':[{'kind':'FEE','activity_id':'synthetic-private-fee',
                'reported_date':'2026-10-01'}],
             'receipts':{'receipt':{'activity_ids':['synthetic-private-fee'],
                 'collection_observation':{'read_started_at':epoch+99,
                     'read_completed_at':epoch+99}}}},
            [{'retained_receipt_sha256':'receipt'}],_guard_windows(
                pre_opening,opening,closing,post_closing))==['synthetic-private-fee']
        file_fingerprints_rechecked=(result['journal_files_rechecked_unchanged'] is True and
            guarded['journal_files_rechecked_unchanged'] is True)
        semantic_reader_failures_rechecked=(
            result['semantic_reader_failures_rechecked'] is True and
            guarded['semantic_reader_failures_rechecked'] is True)
        file_identities_rechecked=(result['journal_file_identities_rechecked'] is True and
            guarded['journal_file_identities_rechecked'] is True)
        store_bindings_rechecked=(result['journal_store_bindings_rechecked'] is True and
            guarded['journal_store_bindings_rechecked'] is True)
        mutation_root=root/'identity-mutation';mutation_root.mkdir()
        mutation_pacing,mutation_activity,mutation_acceptance,mutation_scope=_scope(
            mutation_root)
        mutation_acceptance.append(mutation_scope,admission=lambda:(
            mutation_pacing.inspect()['head_sha256'],
            mutation_activity.inspect()['head_sha256']))
        mutation_paths=dict(expected_account_id=ACCOUNT,
            pacing_path=mutation_root/'pacing.sqlite3',
            activity_store_path=mutation_root/'activity.sqlite3',
            acceptance_store_path=mutation_root/'acceptance.sqlite3',
            expected_activity_head=mutation_activity.inspect()['head_sha256'],
            opening_observation=opening,closing_observation=closing)
        mutation_file=mutation_paths['acceptance_store_path']
        original_window_coverage=_declared_window_coverage
        def replace_then_fail(*args,**kwargs):
            replacement=mutation_file.with_name(mutation_file.name+'.replacement')
            replacement.write_bytes(mutation_file.read_bytes())
            replacement.replace(mutation_file)
            raise RuntimeError('injected lower semantic failure')
        globals()['_declared_window_coverage']=replace_then_fail
        identity_replacement_failure_rejected=False
        try:review(**mutation_paths)
        except ValueError as error:
            identity_replacement_failure_rejected=(str(error)==
                'PAPER_RECONCILIATION_ACCEPTANCE_FILE_IDENTITY_CHANGED')
        finally:globals()['_declared_window_coverage']=original_window_coverage
        retarget_root=root/'store-retarget';retarget_root.mkdir()
        retarget_pacing,retarget_activity,retarget_acceptance,retarget_scope=_scope(
            retarget_root)
        retarget_acceptance.append(retarget_scope,admission=lambda:(
            retarget_pacing.inspect()['head_sha256'],retarget_activity.inspect()['head_sha256']))
        retarget_paths=dict(expected_account_id=ACCOUNT,
            pacing_path=retarget_root/'pacing.sqlite3',
            activity_store_path=retarget_root/'activity.sqlite3',
            acceptance_store_path=retarget_root/'acceptance.sqlite3',
            expected_activity_head=retarget_activity.inspect()['head_sha256'],
            opening_observation=opening,closing_observation=closing)
        original_activity_store=BrokerActivityStore
        def retargeted_store(path,account):
            value=original_activity_store(path,account)
            value.path=retarget_root/'retargeted.sqlite3'
            return value
        globals()['BrokerActivityStore']=retargeted_store
        store_retarget_rejected=False
        try:review(**retarget_paths)
        except ValueError as error:
            store_retarget_rejected=(str(error)==
                'PAPER_RECONCILIATION_ACCEPTANCE_STORE_BINDING_CHANGED')
        finally:globals()['BrokerActivityStore']=original_activity_store
        passed=(result == repeated and guarded == guarded_repeated and before == after and
            unbound_rejected and continuation_rejected and outside_rejected and covered and
            changed_guard_rejected and unavailable_position_balance_rejected and
            cash_buying_power_divergence_rejected and
            unordered_guard_rejected and outer_guard_coverage_rejected and
            exact_bound and replayed and complete and cursor_complete and arithmetic and guard_bound and
            declared_source_mismatch_rejected and fee_date_overlap_detected and late_collection_fill_detected and
            late_collection_fee_detected and file_fingerprints_rechecked and
            semantic_reader_failures_rechecked and file_identities_rechecked and
            store_bindings_rechecked and identity_replacement_failure_rejected and
            store_retarget_rejected and selected_journal_leaf_links_rejected)
        return dict(passed=passed, repeat_review_matches=result == repeated,
            stability_guard_repeat_matches=guarded == guarded_repeated,
            journal_file_fingerprints_rechecked=file_fingerprints_rechecked,
            journal_file_identities_rechecked=file_identities_rechecked,
            journal_store_bindings_rechecked=store_bindings_rechecked,
            selected_journal_leaf_links_rejected=selected_journal_leaf_links_rejected,
            semantic_reader_failures_rechecked=semantic_reader_failures_rechecked,
            identity_replacement_failure_rejected=identity_replacement_failure_rejected,
            store_retarget_rejected=store_retarget_rejected,
            journals_unchanged=before == after, unbound_history_rejected=unbound_rejected,
            continuation_required_history_rejected=continuation_rejected,
            out_of_window_observations_rejected=outside_rejected,
            declared_windows_cover_observation_envelope=covered,
            stability_guard_bound=guard_bound,
            declared_source_mismatch_rejected=declared_source_mismatch_rejected,
            guard_declared_sources_agree=guarded['guard_declared_sources_agree'],
            changed_guard_balance_rejected=changed_guard_rejected,
            unavailable_position_balance_rejected=unavailable_position_balance_rejected,
            cash_buying_power_divergence_rejected=cash_buying_power_divergence_rejected,
            unordered_guard_windows_rejected=unordered_guard_rejected,
            outer_guard_window_coverage_rejected=outer_guard_coverage_rejected,
            guard_retained_fill_events_absent=guarded['guard_retained_fill_events']==0,
            guard_collection_observed_fill_events_absent=
                guarded['guard_collection_observed_fill_events']==0,
            late_collected_historical_fill_rejected=late_collection_fill_detected,
            guard_collection_observed_fee_events_absent=
                guarded['guard_collection_observed_fee_events']==0,
            late_collected_historical_fee_rejected=late_collection_fee_detected,
            guard_retained_fee_date_overlaps_absent=guarded['guard_retained_fee_date_overlaps']==0,
            guard_fee_date_overlap_detected=fee_date_overlap_detected,
            guard_balance_instants_verified=False,guard_observation_windows_verified_quiet=False,
            requested_window_boundaries_verified=False,
            exact_activity_head_bound=exact_bound, complete_accepted_history_replayed=replayed,
            legacy_baseline_absent=result['legacy_baseline_absent'],
            complete_pacing_sessions_accepted=result['complete_pacing_sessions_accepted'],
            accepted_pacing_operations_typed=result['accepted_pacing_operations_typed'],
            accepted_pacing_result_receipts_bound=result['accepted_pacing_result_receipts_bound'],
            accepted_pacing_request_targets_bound=result['accepted_pacing_request_targets_bound'],
            complete_retained_batches_accepted=result['complete_retained_batches_accepted'],
            complete_collection_observations_accepted=result['complete_collection_observations_accepted'],
            all_collection_cursor_sequences_complete=cursor_complete,
            observation_arithmetic_evaluated=arithmetic, private_scope_omitted=True,
            source='SYNTHETIC_LOCAL_ACCEPTED_RECONCILIATION_FIXTURE',
            actual_provider_access=False, actual_vault_access=False,
            broker_account_reconciled=False, spendable_funds_verified=False,
            ready_for_routing=False, broker_connected=False, live_orders_enabled=False,
            money_movement_enabled=False, release_approved=False)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, 'PAPER_RECONCILIATION_ACCEPTANCE_USAGE_ERROR\n')


def main():
    parser = _Parser(description=__doc__)
    for name in ('expected-account','pacing','activity-store','acceptance-store',
                 'activity-head','opening','closing'):
        parser.add_argument('--'+name, required=True)
    for name in ('pre-opening','post-closing'):
        parser.add_argument('--'+name)
    for name in ('opening','closing','pre-opening','post-closing'):
        parser.add_argument('--'+name+'-encrypted', action='store_true',
            help='Decrypt this bounded input in memory after a private prompt; write no plaintext file.')
    args = parser.parse_args()
    try:
        if (bool(args.pre_opening) != bool(args.post_closing) or
            (args.pre_opening_encrypted or args.post_closing_encrypted) and not args.pre_opening):
            _fail('BOTH_STABILITY_GUARDS_REQUIRED')
        inputs=dict(expected_account_id=args.expected_account,
            pacing_path=args.pacing, activity_store_path=args.activity_store,
            acceptance_store_path=args.acceptance_store,
            expected_activity_head=args.activity_head,
            opening_observation=paper_observation_review._load_file(args.opening,
                encrypted=args.opening_encrypted, label='Opening'),
            closing_observation=paper_observation_review._load_file(args.closing,
                encrypted=args.closing_encrypted, label='Closing'))
        if args.pre_opening:
            result=review_with_stability_guards(**inputs,
                pre_opening_observation=paper_observation_review._load_file(args.pre_opening,
                    encrypted=args.pre_opening_encrypted,label='Pre-opening guard'),
                post_closing_observation=paper_observation_review._load_file(args.post_closing,
                    encrypted=args.post_closing_encrypted,label='Post-closing guard'))
        else:
            result=review(**inputs)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, EOFError,
            KeyboardInterrupt, MemoryError, RecursionError, getpass.GetPassWarning):
        print('PAPER_RECONCILIATION_ACCEPTANCE_FAILED')
        return 2
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
