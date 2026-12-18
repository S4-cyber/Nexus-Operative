"""Bind exact provider POST reconciliation to retained fee references.

This private offline composition reads caller-selected journals and supplied
observations only. It requires every retained fee record to carry an explicit
order/execution pair resolving to an accepted original fill. Those REST fields
remain unverified reference hints: this grants no fee-coverage, posting-time,
funds, order, ledger, routing or release authority.
"""
from pathlib import Path

from nexus.alpaca_paper_contract import sha, timestamp_order_ns
from nexus.broker_activity_store import BrokerActivityStore
from nexus.broker_request_journal import BrokerRequestJournal
from nexus.paper_activity_acceptance_store import PaperActivityAcceptanceStore
from nexus.paper_provider_post_budget import PaperProviderPostBudget
from nexus import paper_provider_post_reconciliation_review as reconciliation
from nexus import paper_request_activity_acceptance as accepted
from nexus import portable_paper_observation as portable
from nexus.sqlite_journal_guard import (
    capture_file_fingerprints, capture_file_identities, check_path_set,
    require_file_fingerprints, require_file_identities)


POLICY = 'nexus.paper-provider-post-fee-reference-review.v1'
JOURNAL_LIMITS = reconciliation.JOURNAL_LIMITS
FLAGS = tuple(dict.fromkeys((*reconciliation.FLAGS, *accepted.FLAGS,
    'retained_fee_references_verified', 'fee_execution_links_verified',
    'fee_coverage_complete', 'fee_posting_interval_verified',
    'fee_debits_allocated_to_interval', 'fee_reserved_funding_verified')))
PUBLIC_FIXTURE_KEYS = frozenset(('source', 'passed',
    'post_reconciliation_bound', 'complete_accepted_history_replayed',
    'accepted_receipt_partition_complete',
    'all_retained_fees_explicitly_referenced',
    'references_resolve_to_accepted_original_fills',
    'journal_file_fingerprints_rechecked',
    'semantic_reader_failures_rechecked', 'date_only_scope_preserved',
    'date_before_fill_day_rejected',
    'missing_fee_history_rejected', 'unreferenced_fee_rejected',
    'unknown_execution_reference_rejected', 'repeat_review_matches',
    'journals_unchanged', 'output_never_authoritative', *FLAGS))


def _fail(code):
    raise ValueError('PAPER_PROVIDER_POST_FEE_REFERENCE_' + code) from None


def _component_valid(result):
    return (result.get('mode') == 'PAPER_PROVIDER_POST_RECONCILIATION_REVIEW'
        and result.get('status') == 'REVIEW_REQUIRED'
        and result.get('read_only') is True
        and result.get('post_activity_component_bound') is True
        and result.get('account_evidence_component_bound') is True
        and result.get('complete_accepted_history_replayed') is True
        and result.get('guarded_balance_evidence_bound') is True
        and result.get('journals_rechecked_unchanged') is True
        and result.get('journal_files_rechecked_unchanged') is True
        and result.get('semantic_reader_failures_rechecked') is True
        and any(result.get(flag) is not False for flag in reconciliation.FLAGS)
            is False)


def _store_binding(post_budget, journal):
    return (post_budget.path, post_budget.provider_scope,
        post_budget.provider_digest, journal.path, journal.account_digest)


def _require_store_binding(post_budget, journal, expected):
    if (type(post_budget) is not PaperProviderPostBudget or
            type(journal) is not BrokerRequestJournal or
            _store_binding(post_budget, journal) != expected):
        _fail('STORE_BINDING_CHANGED')


def _require_bindings(post_budget, journal, store_binding, paths,
                      file_binding, file_fingerprints):
    _require_store_binding(post_budget, journal, store_binding)
    require_file_identities(paths, file_binding,
        'PAPER_PROVIDER_POST_FEE_REFERENCE_')
    require_file_fingerprints(paths, JOURNAL_LIMITS, file_fingerprints,
        'PAPER_PROVIDER_POST_FEE_REFERENCE_')


def _stable_reader(post_budget, journal, store_binding, paths,
                   file_binding, file_fingerprints):
    def read(reader):
        try:
            value = reader()
        except BaseException:
            _require_bindings(post_budget, journal, store_binding, paths,
                file_binding, file_fingerprints)
            raise
        _require_bindings(post_budget, journal, store_binding, paths,
            file_binding, file_fingerprints)
        return value
    return read


def _frozen_path(value, code):
    try:
        # Pin the parent but retain the caller-selected leaf for lstat/O_NOFOLLOW.
        # Resolving the whole path here would hide a final-component symlink.
        path = Path(value).absolute()
        return path.parent.resolve() / path.name
    except (TypeError, ValueError, OSError, RuntimeError, AttributeError):
        _fail(code)


def _review_exact(post_budget, *, expected_post_head, account_id, journal,
                  expected_request_head, pacing_path, activity_store_path,
                  acceptance_store_path, expected_activity_head,
                  pre_opening_observation, opening_observation,
                  closing_observation, post_closing_observation):
    """Require complete local fee-reference partition after exact reconciliation."""
    if type(post_budget) is not PaperProviderPostBudget:
        _fail('POST_BUDGET_REQUIRED')
    if type(journal) is not BrokerRequestJournal:
        _fail('REQUEST_JOURNAL_REQUIRED')
    # Keep the primary reconciliation, independent replay and final repeat on
    # one detached observation set. Direct callers receive the same mutation
    # boundary as the higher-level known-fee reserve composer.
    observations = tuple(portable.validate(value) for value in (
        pre_opening_observation, opening_observation,
        closing_observation, post_closing_observation))
    (pre_opening_observation, opening_observation,
        closing_observation, post_closing_observation) = observations
    pacing_path = _frozen_path(pacing_path, 'PACING_PATH_INVALID')
    activity_store_path = _frozen_path(
        activity_store_path, 'ACTIVITY_STORE_PATH_INVALID')
    acceptance_store_path = _frozen_path(
        acceptance_store_path, 'ACCEPTANCE_STORE_PATH_INVALID')
    store_binding = _store_binding(post_budget, journal)
    journal_path = journal.path
    journal_account = journal.account_digest
    paths = (post_budget.path, journal_path, pacing_path,
        activity_store_path, acceptance_store_path)
    check_path_set(paths, 'PAPER_PROVIDER_POST_FEE_REFERENCE_')
    file_binding = capture_file_identities(paths,
        'PAPER_PROVIDER_POST_FEE_REFERENCE_')
    file_fingerprints = capture_file_fingerprints(paths, JOURNAL_LIMITS,
        'PAPER_PROVIDER_POST_FEE_REFERENCE_')
    _require_bindings(post_budget, journal, store_binding, paths,
        file_binding, file_fingerprints)
    stable_read = _stable_reader(post_budget, journal, store_binding, paths,
        file_binding, file_fingerprints)
    options = dict(post_budget=post_budget,
        expected_post_head=expected_post_head, account_id=account_id,
        journal=journal, expected_request_head=expected_request_head,
        pacing_path=pacing_path, activity_store_path=activity_store_path,
        acceptance_store_path=acceptance_store_path,
        expected_activity_head=expected_activity_head,
        pre_opening_observation=pre_opening_observation,
        opening_observation=opening_observation,
        closing_observation=closing_observation,
        post_closing_observation=post_closing_observation)
    base = stable_read(lambda: reconciliation.review(**options))
    if not _component_valid(base):
        _fail('RECONCILIATION_INVALID')
    replayed_base = stable_read(lambda: reconciliation.replay(**options))
    if type(replayed_base) is not dict or replayed_base != base:
        _fail('RECONCILIATION_COMPONENT_INVALID')

    common = dict(expected_account_id=account_id,
        request_journal_path=journal_path, pacing_path=pacing_path,
        activity_store_path=activity_store_path,
        acceptance_store_path=acceptance_store_path,
        expected_request_head=expected_request_head,
        expected_activity_head=expected_activity_head)
    activity = stable_read(lambda: accepted.review(**common))
    if (activity.get('read_only') is not True or
            activity.get('complete_accepted_history_replayed') is not True or
            any(activity.get(flag) is not False for flag in accepted.FLAGS)):
        _fail('ACCEPTED_ACTIVITY_INVALID')
    replayed_activity = stable_read(lambda: accepted.replay(**common))
    if type(replayed_activity) is not dict or replayed_activity != activity:
        _fail('ACCEPTED_ACTIVITY_COMPONENT_INVALID')

    store = BrokerActivityStore(activity_store_path, account_id)
    retained = stable_read(store.inspect)
    acceptance = PaperActivityAcceptanceStore(acceptance_store_path, account_id)
    scopes = stable_read(acceptance.replay_scopes)
    accepted_receipts = {scope['retained_receipt_sha256'] for scope in scopes}
    if accepted_receipts != set(retained['receipts']):
        _fail('ACCEPTED_RECEIPT_PARTITION')
    records = {row['activity_id']: row
        for row in retained['normalized_activities']}
    if len(records) != len(retained['normalized_activities']):
        _fail('ACTIVITY_IDENTITY_CONFLICT')
    fees = [row for row in retained['normalized_activities']
        if row['kind'] != 'FILL']
    if not fees:
        _fail('FEES_REQUIRED')
    requests = {row['broker_order_id']: row
        for row in activity['request_activity_review']['request_reviews']
        if row['broker_order_id'] is not None and row['local_terms_agree'] is True}
    links = []
    timestamped = 0
    date_only = 0
    for fee in fees:
        order_id = fee.get('order_reference')
        execution_id = fee.get('unverified_execution_reference')
        if order_id is None or execution_id is None:
            _fail('REFERENCE_REQUIRED')
        fill = records.get(execution_id)
        if fill is None or fill.get('kind') != 'FILL':
            _fail('REFERENCE_EXECUTION_UNKNOWN')
        if fill.get('broker_order_id') != order_id:
            _fail('REFERENCE_PAIR_DISAGREEMENT')
        request = requests.get(order_id)
        if (request is None or request['client_order_id'] !=
                fill.get('client_order_id')):
            _fail('REFERENCE_NOT_ACCEPTED_ORIGINAL_FILL')
        reported = fee.get('reported_date')
        if type(reported) is not str:
            _fail('REPORTED_DATE_INVALID')
        if 'T' in reported:
            try:
                if timestamp_order_ns(reported) < timestamp_order_ns(
                        fill['occurred_at']):
                    _fail('REFERENCE_TIME_PRECEDES_FILL')
            except (ValueError, TypeError, KeyError, OverflowError,
                    AttributeError):
                _fail('REPORTED_DATE_INVALID')
            timestamped += 1
        else:
            if reported < fill['occurred_at'][:10]:
                _fail('DATE_PRECEDES_FILL')
            date_only += 1
        links.append(dict(fee_activity_id=fee['activity_id'],
            fee_kind=fee['kind'], fee_asset=fee['asset'],
            fee_amount=fee['amount'], reported_date=reported,
            fill_activity_id=execution_id, broker_order_id=order_id,
            client_order_id=fill['client_order_id']))

    repeated = stable_read(lambda: reconciliation.review(**options))
    final_retained = stable_read(store.inspect)
    final_scopes = stable_read(acceptance.replay_scopes)
    if repeated != base or final_retained != retained or final_scopes != scopes:
        _fail('HISTORY_CHANGED_DURING_REVIEW')
    scope = dict(policy=POLICY, account_sha256=journal_account,
        post_head_sha256=expected_post_head,
        request_head_sha256=expected_request_head,
        activity_head_sha256=expected_activity_head,
        pacing_head_sha256=base['pacing_head_sha256'],
        acceptance_head_sha256=base['acceptance_head_sha256'],
        post_reconciliation_sha256=sha(base),
        accepted_activity_sha256=sha(activity),
        retained_fee_reference_sha256=sha(sorted(links,
            key=lambda row: row['fee_activity_id'])))
    return dict(mode='PAPER_PROVIDER_POST_FEE_REFERENCE_REVIEW',
        status='REVIEW_REQUIRED', read_only=True, **scope,
        input_sha256=sha(scope), post_reconciliation_bound=True,
        complete_accepted_history_replayed=True,
        accepted_receipt_partition_complete=True,
        retained_fee_records=len(fees),
        explicitly_referenced_fee_records=len(links),
        timestamped_fee_references=timestamped,
        date_only_fee_references=date_only,
        all_retained_fees_explicitly_referenced=True,
        all_references_resolve_to_accepted_original_fills=True,
        journals_rechecked_unchanged=True,
        journal_files_rechecked_unchanged=True,
        semantic_reader_failures_rechecked=True,
        reference_semantics_unverified=True,
        **{flag: False for flag in FLAGS},
        limitations='One private exact-head local composition binds every retained fee reference pair to an accepted original fill after provider POST, request/activity and guarded balance reconciliation. REST order/execution reference fields remain unverified hints; a date-only fee cannot precede its referenced fill calendar day but still has no verified posting instant. This does not prove provider source, fee completeness, fee allocation to the observed balance interval, holds, settled/spendable funds, profitability or broker-account acceptance. Separate journals are not atomic or distributed. No provider/vault IO, write, retry, continuation, ledger, routing, funding, live trading or release approval.')


def review(post_budget, *, expected_post_head, account_id, journal,
           expected_request_head, pacing_path, activity_store_path,
           acceptance_store_path, expected_activity_head,
           pre_opening_observation, opening_observation, closing_observation,
           post_closing_observation):
    """Return the primary exact retained fee-reference review."""
    return _review_exact(post_budget, expected_post_head=expected_post_head,
        account_id=account_id, journal=journal,
        expected_request_head=expected_request_head, pacing_path=pacing_path,
        activity_store_path=activity_store_path,
        acceptance_store_path=acceptance_store_path,
        expected_activity_head=expected_activity_head,
        pre_opening_observation=pre_opening_observation,
        opening_observation=opening_observation,
        closing_observation=closing_observation,
        post_closing_observation=post_closing_observation)


def replay(post_budget, *, expected_post_head, account_id, journal,
           expected_request_head, pacing_path, activity_store_path,
           acceptance_store_path, expected_activity_head,
           pre_opening_observation, opening_observation, closing_observation,
           post_closing_observation):
    """Independently named complete replay for distrustful composers."""
    return _review_exact(post_budget, expected_post_head=expected_post_head,
        account_id=account_id, journal=journal,
        expected_request_head=expected_request_head, pacing_path=pacing_path,
        activity_store_path=activity_store_path,
        acceptance_store_path=acceptance_store_path,
        expected_activity_head=expected_activity_head,
        pre_opening_observation=pre_opening_observation,
        opening_observation=opening_observation,
        closing_observation=closing_observation,
        post_closing_observation=post_closing_observation)


def _fixture(root, *, fee_mode='linked'):
    return reconciliation._fixture(root, fee_mode=fee_mode)


def fixture_report():
    """Synthetic linked, missing and unreferenced controls; no external IO."""
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory(
            prefix='nexus-post-fee-reference-') as directory:
        root = Path(directory)
        options = _fixture(root / 'linked')
        before = {path.relative_to(root): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}
        result = review(**options)
        repeated = review(**options)
        unchanged = before == {path.relative_to(root): path.read_bytes()
            for path in root.rglob('*') if path.is_file()}
        negative = {}
        for name, mode, code in (
                ('missing', None, 'FEES_REQUIRED'),
                ('unreferenced', 'unreferenced', 'REFERENCE_REQUIRED'),
                ('unknown', 'unknown', 'REFERENCE_EXECUTION_UNKNOWN'),
                ('early_date', 'early_date', 'DATE_PRECEDES_FILL')):
            args = _fixture(root / name, fee_mode=mode)
            try:
                review(**args)
                negative[name] = False
            except ValueError as error:
                negative[name] = str(error) == \
                    'PAPER_PROVIDER_POST_FEE_REFERENCE_' + code
        checks = dict(
            post_reconciliation_bound=result['post_reconciliation_bound'],
            complete_accepted_history_replayed=
                result['complete_accepted_history_replayed'],
            accepted_receipt_partition_complete=
                result['accepted_receipt_partition_complete'],
            all_retained_fees_explicitly_referenced=
                result['all_retained_fees_explicitly_referenced'] and
                result['retained_fee_records'] == 2 and
                result['explicitly_referenced_fee_records'] == 2,
            references_resolve_to_accepted_original_fills=
                result['all_references_resolve_to_accepted_original_fills'],
            journal_file_fingerprints_rechecked=
                result['journal_files_rechecked_unchanged'],
            semantic_reader_failures_rechecked=
                result['semantic_reader_failures_rechecked'],
            date_only_scope_preserved=result['date_only_fee_references'] == 2 and
                result['timestamped_fee_references'] == 0 and
                result['reference_semantics_unverified'] is True,
            date_before_fill_day_rejected=negative['early_date'],
            missing_fee_history_rejected=negative['missing'],
            unreferenced_fee_rejected=negative['unreferenced'],
            unknown_execution_reference_rejected=negative['unknown'],
            repeat_review_matches=result == repeated,
            journals_unchanged=unchanged,
            output_never_authoritative=
                all(result[flag] is False for flag in FLAGS))
        return dict(source='SYNTHETIC_LOCAL_PROVIDER_POST_FEE_REFERENCE_FIXTURE',
            passed=all(checks.values()), **checks,
            **{flag: False for flag in FLAGS})
