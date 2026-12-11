"""Reviewed recovery for one resolved ambiguous paper POST budget tail.

This command performs no provider IO.  It only clears the shared-local POST
budget review latch after the exact original client ID has a retained terminal
observation in the request journal.  The original request remains permanently
marked attempted and can never be submitted again through this path.
"""
import argparse
import hashlib
import json
import os
import sqlite3
import time

from nexus.broker_request_journal import BrokerRequestJournal
from nexus.paper_activity_acceptance_probe import _private_path
from nexus.paper_provider_post_budget import (
    MAX_DATABASE_BYTES, RECOVERABLE_UNKNOWN_OUTCOMES, PaperProviderPostBudget)
from nexus.process_control import (
    BASE_EXCEPTION_GROUP as _BASE_EXCEPTION_GROUP,
    contains_process_control as _contains_process_control,
    raise_if_nonrecoverable_acknowledgement)
from nexus.sqlite_journal_guard import (
    capture_file_fingerprints, capture_file_identities, check_path_set,
    guard_file_set_finalization, require_file_fingerprints,
    require_file_identities)
from nexus.submission_activity_order import (
    terminal_snapshot_precedes_submission)

CHECKS = ('unresolved_request_denied', 'exact_terminal_resolution_bound',
    'pre_submission_terminal_rejected', 'pre_submission_observation_rejected',
    'request_writer_excluded_through_commit',
    'request_path_identity_rechecked', 'request_file_fingerprint_rechecked',
    'request_replay_fingerprint_rechecked_after_load',
    'request_proof_final_before_budget_commit',
    'request_proof_rechecked_after_budget_receipts',
    'request_snapshot_rechecked_on_exit',
    'post_budget_ownership_rechecked_on_exit',
    'recovery_acknowledgement_cold_replayed',
    'post_budget_file_identity_rechecked',
    'post_budget_file_fingerprint_rechecked',
    'post_budget_file_set_rechecked_on_return',
    'write_process_control_preserved', 'receipt_process_control_preserved',
    'owner_finalization_process_control_preserved',
    'process_control_group_boundary_safe', 'original_request_not_rearmed',
    'unknown_history_preserved', 'cooldown_preserved')
GROUP_FIELDS = ('process_control_groups_supported',
    'write_process_control_group_preserved',
    'receipt_process_control_group_preserved',
    'owner_finalization_process_control_group_preserved')
FLAGS = ('actual_provider_access', 'actual_vault_access',
    'broker_account_reconciled', 'spendable_funds_verified',
    'ready_for_routing', 'live_orders_enabled', 'money_movement_enabled',
    'release_approved')
PUBLIC_FIXTURE_KEYS = frozenset(
    ('source', 'passed', *CHECKS, *GROUP_FIELDS, *FLAGS))


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, 'PAPER_PROVIDER_POST_RECOVERY_USAGE_ERROR\n')


def _proof(snapshot, client_order_id, expected_request_head):
    row = snapshot['request']
    if (snapshot['head_sha256'] != expected_request_head or
            row['client_order_id'] != client_order_id):
        raise ValueError('PAPER_PROVIDER_POST_RECOVERY_REQUEST_HEAD_CHANGED')
    if terminal_snapshot_precedes_submission(row):
        raise ValueError(
            'PAPER_PROVIDER_POST_RECOVERY_TERMINAL_BEFORE_SUBMISSION_ADMISSION')
    if row.get('pre_submission_observation_detected') is not False:
        raise ValueError(
            'PAPER_PROVIDER_POST_RECOVERY_OBSERVATION_BEFORE_SUBMISSION_ADMISSION')
    return dict(account_sha256=snapshot['account_sha256'],
        payload_sha256=row['payload_sha256'],
        client_order_sha256=hashlib.sha256(client_order_id.encode()).hexdigest(),
        request_resolution_head_sha256=expected_request_head,
        recovery_state=row['recovery_state'],
        lookup_by_original_client_id_required=row['lookup_by_original_client_id_required'],
        submission_attempt_marked=row['submission_attempt_marked'])


def recover(post_budget_path, request_journal_path, *, expected_account_id,
        client_order_id, expected_post_budget_head, expected_request_head,
        confirm_original_id_resolved=False, confirm_no_resubmission=False,
        admission=time.time):
    """Append one exact recovery boundary after replaying both private journals."""
    return _recover(post_budget_path, request_journal_path,
        expected_account_id=expected_account_id,
        client_order_id=client_order_id,
        expected_post_budget_head=expected_post_budget_head,
        expected_request_head=expected_request_head,
        confirm_original_id_resolved=confirm_original_id_resolved,
        confirm_no_resubmission=confirm_no_resubmission,
        admission=admission, budget_factory=PaperProviderPostBudget)


def _recover(post_budget_path, request_journal_path, *, expected_account_id,
        client_order_id, expected_post_budget_head, expected_request_head,
        confirm_original_id_resolved, confirm_no_resubmission, admission,
        budget_factory):
    """Internal recovery composition with a fixture-only budget factory."""
    post_path, post_resolved = _private_path(post_budget_path)
    request_path, request_resolved = _private_path(request_journal_path)
    check_path_set((post_resolved, request_resolved), 'PAPER_PROVIDER_POST_RECOVERY_')
    budget = budget_factory(post_path)
    journal = BrokerRequestJournal(request_path, expected_account_id)
    post_identity = capture_file_identities((post_resolved,),
        'PAPER_PROVIDER_POST_RECOVERY_')
    post_fingerprint = capture_file_fingerprints((post_resolved,),
        (MAX_DATABASE_BYTES,), 'PAPER_PROVIDER_POST_RECOVERY_')
    def check_post_identity():
        require_file_identities((post_resolved,), post_identity,
            'PAPER_PROVIDER_POST_RECOVERY_')
    def check_post_source():
        check_post_identity()
        require_file_fingerprints((post_resolved,), (MAX_DATABASE_BYTES,),
            post_fingerprint, 'PAPER_PROVIDER_POST_RECOVERY_')
    before = budget.inspect()
    check_post_source()
    if before['events'] == 0 or before['head_sha256'] != expected_post_budget_head:
        raise ValueError('PAPER_PROVIDER_POST_RECOVERY_SOURCE_REQUIRED')
    completed = budget.history()
    check_post_source()
    if (not before['review_required'] or before['pending_token'] is not None or
            not completed or
            completed[-1]['outcome'] not in RECOVERABLE_UNKNOWN_OUTCOMES):
        raise ValueError('PAPER_PROVIDER_POST_RECOVERY_SOURCE_REQUIRED')
    with budget.ownership() as owner:
        with journal.locked_request_snapshot(client_order_id,
                expected_head=expected_request_head) as read_request:
            expected = _proof(read_request(), client_order_id,
                expected_request_head)
            if (expected['recovery_state'] !=
                    'OBSERVED_TERMINAL_RECONCILIATION_REQUIRED' or
                    expected['lookup_by_original_client_id_required'] is not False or
                    expected['submission_attempt_marked'] is not True):
                raise ValueError(
                    'PAPER_PROVIDER_POST_RECOVERY_TERMINAL_PROOF_REQUIRED')
            def check():
                return _proof(read_request(), client_order_id,
                    expected_request_head)
            check_post_source()
            write_error = None
            try:
                budget.recover_resolved_unknown(
                    expected_head=expected_post_budget_head,
                    expected_account_id=expected_account_id,
                    expected_payload_sha256=expected['payload_sha256'],
                    expected_client_order_id=client_order_id,
                    expected_request_resolution_head=expected_request_head,
                    resolution_check=check,
                    confirm_original_id_resolved=confirm_original_id_resolved,
                    confirm_no_resubmission=confirm_no_resubmission,
                    admission=admission, ownership=owner)
            except (KeyboardInterrupt, SystemExit):
                raise
            except BaseException as error:
                raise_if_nonrecoverable_acknowledgement(error)
                # The recovery commit acknowledgement may be lost.  Trust
                # neither the return value nor raised detail; the exact
                # durable recovery is proved below while request-writer and
                # provider-budget ownership are still held.
                write_error = error
            receipt_error = None
            try:
                check_post_identity()
                committed_fingerprint = capture_file_fingerprints(
                    (post_resolved,), (MAX_DATABASE_BYTES,),
                    'PAPER_PROVIDER_POST_RECOVERY_')
                with guard_file_set_finalization((post_resolved,),
                        (MAX_DATABASE_BYTES,), post_identity,
                        committed_fingerprint,
                        'PAPER_PROVIDER_POST_RECOVERY_'):
                    receipt = budget.recovery_receipt()
                    check_post_identity()
                    require_file_fingerprints((post_resolved,),
                        (MAX_DATABASE_BYTES,), committed_fingerprint,
                        'PAPER_PROVIDER_POST_RECOVERY_')
                    receipt_again = budget.recovery_receipt()
                    check_post_identity()
                    require_file_fingerprints((post_resolved,),
                        (MAX_DATABASE_BYTES,), committed_fingerprint,
                        'PAPER_PROVIDER_POST_RECOVERY_')
                    # The budget recovery and both of its cold
                    # acknowledgements are one cross-journal proof window.
                    # Re-read the exact request proof after the
                    # acknowledgements so a non-cooperating same-inode writer
                    # cannot alter the request journal after the transaction's
                    # final resolution check and still receive success.
                    final_request_proof = check()
                    account_digest = hashlib.sha256(
                        expected_account_id.encode()).hexdigest()
                    client_digest = hashlib.sha256(
                        client_order_id.encode()).hexdigest()
                    stable = (final_request_proof == expected and
                        receipt == receipt_again and
                        receipt['head_sha256'] ==
                            receipt['recovery_head_sha256'] and
                        receipt['recoveries'] == before['recoveries'] + 1 and
                        receipt['review_required'] is False and
                        receipt['pending_token'] is None and
                        receipt['last_evaluated_at'] ==
                            receipt['recovered_at'] and
                        receipt['next_allowed_at'] ==
                            before['next_allowed_at'] and
                        receipt['account_sha256'] == account_digest and
                        receipt['payload_sha256'] ==
                            expected['payload_sha256'] and
                        receipt['client_order_sha256'] == client_digest and
                        receipt['blocked_attempt_head_sha256'] ==
                            completed[-1]['after_head_sha256'] and
                        receipt['blocked_outcome'] ==
                            completed[-1]['outcome'] and
                        receipt['request_resolution_head_sha256'] ==
                            expected_request_head and
                        receipt['exact_recovery_replayed'] is True and
                        receipt['read_only'] is True and
                        all(receipt[key] is False for key in (
                            'original_request_rearmed', 'automatic_retry',
                            'automatic_continuation',
                            'broker_account_reconciled', 'ready_for_routing',
                            'live_orders_enabled',
                            'money_movement_enabled', 'release_approved')))
                    if not stable:
                        raise ValueError(
                            'PAPER_PROVIDER_POST_RECOVERY_DURABLE_STATE_CHANGED')
                    result = dict(
                        mode='PAPER_PROVIDER_POST_BUDGET_RESOLVED_UNKNOWN_RECOVERY',
                        status='REVIEW_REQUIRED',
                        head_sha256=receipt['recovery_head_sha256'],
                        request_resolution_head_sha256=expected_request_head,
                        blocked_outcome=receipt['blocked_outcome'],
                        review_block_cleared=True,
                        next_allowed_at=receipt['next_allowed_at'],
                        cooldown_shortened=False, uncertainty_preserved=True,
                        original_request_rearmed=False, history_rewritten=False,
                        attempt_capacity_reclaimed=False, admission_reserved=False,
                        automatic_retry=False, automatic_continuation=False,
                        broker_wide_quota_verified=False,
                        distributed_ownership_verified=False,
                        broker_account_reconciled=False, ready_for_routing=False,
                        live_orders_enabled=False, money_movement_enabled=False,
                        release_approved=False,
                        recovery_acknowledgement_cold_replayed=True,
                        post_budget_file_identity_rechecked=True,
                        post_budget_file_fingerprint_rechecked=True,
                        post_budget_file_set_rechecked_on_return=True)
                    return dict(result, request_writer_exclusion_held=True,
                        request_path_identity_rechecked=True,
                        request_file_fingerprint_rechecked=True,
                        request_replay_fingerprint_rechecked_after_load=True,
                        request_proof_final_before_budget_commit=True,
                        request_proof_rechecked_after_budget_receipts=True,
                        request_snapshot_rechecked_on_exit=True,
                        post_budget_ownership_rechecked_on_exit=True)
            except (KeyboardInterrupt, SystemExit):
                raise
            except BaseException as error:
                if _contains_process_control(error):
                    raise
                receipt_error = error
                stable = False
            if not stable:
                if (type(receipt_error) is ValueError and
                        str(receipt_error).startswith((
                            'PAPER_PROVIDER_POST_RECOVERY_FILE_IDENTITY_',
                            'PAPER_PROVIDER_POST_RECOVERY_FILE_SET_',
                            'PAPER_PROVIDER_POST_RECOVERY_SQLITE_SIDECAR_',
                            'BROKER_JOURNAL_LOCKED_SNAPSHOT_'))):
                    raise receipt_error
                if (type(write_error) is ValueError and
                        str(write_error).startswith((
                            'PAPER_PROVIDER_POST_BUDGET_',
                            'BROKER_JOURNAL_'))):
                    raise write_error
                raise ValueError(
                    'PAPER_PROVIDER_POST_RECOVERY_DURABLE_STATE_CHANGED')


def fixture_report():
    """Disposable terminal-resolution composition; no credentials or IO."""
    import tempfile
    from pathlib import Path
    from nexus import alpaca_paper_contract as contract

    account = '01234567-89ab-cdef-0123-456789abcdef'
    asset = dict(symbol='BTC/USD', **{'class':'crypto'}, status='active',
        tradable=True, fractionable=True, min_order_size='.5',
        min_trade_increment='.5', price_increment='.5')
    plan = contract.preview('nx_post_recovery_fixture','BTC-USD','BUY','2','100',
        asset,metadata_at=1000,evaluated_at=1001)
    raw = dict(**plan['payload'],id='01234567-89ab-cdef-0123-456789abcdef',
        asset_class='crypto',status='filled',filled_qty='2',filled_avg_price='99',
        updated_at='2026-10-23T18:00:00Z')
    with tempfile.TemporaryDirectory(prefix='nexus-post-recovery-') as directory:
        root=Path(directory);journal=BrokerRequestJournal(root/'requests.sqlite3',account)
        budget=PaperProviderPostBudget(root/'post-budget.sqlite3')
        journal.prepare(plan);selected=journal.lookup_request('nx_post_recovery_fixture')
        with budget.ownership() as owner:
            token=budget.begin(account_id=account,
                request_before_head_sha256=selected['head_sha256'],
                payload_sha256=plan['payload_sha256'],
                client_order_id='nx_post_recovery_fixture',admission=lambda:1000,
                ownership=owner,expected_head='0'*64)
            journal.mark_submission_uncertain('nx_post_recovery_fixture')
            budget.finish(token,outcome='OUTCOME_UNKNOWN',
                request_after_head_sha256=journal.recovery()['head_sha256'],
                actual_posts=1,admission=lambda:1001,ownership=owner)
        blocked=budget.inspect();history=budget.history();unresolved_denied=False
        try:
            recover(budget.path,journal.path,expected_account_id=account,
                client_order_id='nx_post_recovery_fixture',
                expected_post_budget_head=blocked['head_sha256'],
                expected_request_head=journal.recovery()['head_sha256'],
                confirm_original_id_resolved=True,confirm_no_resubmission=True,
                admission=lambda:1002)
        except ValueError:
            unresolved_denied=budget.inspect()==blocked
        journal.observe('nx_post_recovery_fixture',raw)
        lost_acknowledgements = 0
        class LostAcknowledgementBudget(PaperProviderPostBudget):
            def recover_resolved_unknown(self,*args,**kwargs):
                nonlocal lost_acknowledgements
                result=super().recover_resolved_unknown(*args,**kwargs)
                lost_acknowledgements += 1
                raise RuntimeError(
                    'fixture private lost recovery acknowledgement')
        result=_recover(budget.path,journal.path,expected_account_id=account,
            client_order_id='nx_post_recovery_fixture',
            expected_post_budget_head=blocked['head_sha256'],
            expected_request_head=journal.recovery()['head_sha256'],
            confirm_original_id_resolved=True,confirm_no_resubmission=True,
            admission=lambda:1002,budget_factory=LostAcknowledgementBudget)
        retained=journal.recovery()['requests'][0];after=budget.inspect()

        pre_root=root/'pre-submission-terminal';pre_root.mkdir()
        pre_identity='nx_post_recovery_pre_submission'
        pre_plan=contract.preview(pre_identity,'BTC-USD','BUY','2','100',asset,
            metadata_at=1000,evaluated_at=1001)
        pre_journal=BrokerRequestJournal(pre_root/'requests.sqlite3',account)
        pre_budget=PaperProviderPostBudget(pre_root/'post-budget.sqlite3')
        pre_journal.prepare(pre_plan)
        pre_selected=pre_journal.lookup_request(pre_identity)
        with pre_budget.ownership() as owner:
            pre_token=pre_budget.begin(account_id=account,
                request_before_head_sha256=pre_selected['head_sha256'],
                payload_sha256=pre_plan['payload_sha256'],
                client_order_id=pre_identity,admission=lambda:1000,
                ownership=owner,expected_head='0'*64)
            pre_journal.begin_submission_checked(pre_identity,
                expected_head=pre_selected['head_sha256'],
                expected_payload_sha256=pre_plan['payload_sha256'],
                admission=lambda:1000)
            pre_budget.finish(pre_token,outcome='OUTCOME_UNKNOWN',
                request_after_head_sha256=pre_journal.recovery()['head_sha256'],
                actual_posts=1,admission=lambda:1001,ownership=owner)
        pre_raw=dict(**pre_plan['payload'],
            id='21234567-89ab-cdef-0123-456789abcdef',asset_class='crypto',
            status='filled',filled_qty='2',filled_avg_price='99',
            updated_at='1970-01-01T00:16:39.999999999Z')
        pre_lookup=pre_journal.begin_lookup(pre_identity,evaluated_at=1001)
        pre_journal.finish_lookup(pre_identity,pre_lookup['lookup_token'],
            evaluated_at=1002,status_code=200,response=pre_raw)
        pre_before=(pre_journal.path.read_bytes(),pre_budget.path.read_bytes())
        pre_submission_terminal_rejected=False
        try:
            recover(pre_budget.path,pre_journal.path,
                expected_account_id=account,client_order_id=pre_identity,
                expected_post_budget_head=pre_budget.inspect()['head_sha256'],
                expected_request_head=pre_journal.recovery()['head_sha256'],
                confirm_original_id_resolved=True,confirm_no_resubmission=True,
                admission=lambda:1002)
        except ValueError as error:
            pre_submission_terminal_rejected=(str(error)==
                'PAPER_PROVIDER_POST_RECOVERY_TERMINAL_BEFORE_SUBMISSION_ADMISSION' and
                pre_before==(pre_journal.path.read_bytes(),
                    pre_budget.path.read_bytes()) and
                pre_budget.inspect()['review_required'] is True and
                pre_budget.inspect()['recoveries']==0)

        observation_root=root/'pre-submission-observation';observation_root.mkdir()
        observation_identity='nx_post_recovery_pre_submission_observation'
        observation_plan=contract.preview(observation_identity,'BTC-USD','BUY',
            '2','100',asset,metadata_at=1000,evaluated_at=1001)
        observation_journal=BrokerRequestJournal(
            observation_root/'requests.sqlite3',account)
        observation_budget=PaperProviderPostBudget(
            observation_root/'post-budget.sqlite3')
        observation_journal.prepare(observation_plan)
        observation_selected=observation_journal.lookup_request(
            observation_identity)
        with observation_budget.ownership() as owner:
            observation_token=observation_budget.begin(account_id=account,
                request_before_head_sha256=observation_selected['head_sha256'],
                payload_sha256=observation_plan['payload_sha256'],
                client_order_id=observation_identity,admission=lambda:1000,
                ownership=owner,expected_head='0'*64)
            observation_journal.begin_submission_checked(observation_identity,
                expected_head=observation_selected['head_sha256'],
                expected_payload_sha256=observation_plan['payload_sha256'],
                admission=lambda:1000)
            observation_budget.finish(observation_token,
                outcome='OUTCOME_UNKNOWN',request_after_head_sha256=
                    observation_journal.recovery()['head_sha256'],
                actual_posts=1,admission=lambda:1001,ownership=owner)
        observation_base=dict(**observation_plan['payload'],
            id='31234567-89ab-cdef-0123-456789abcdef',asset_class='crypto')
        observation_journal.observe(observation_identity,dict(observation_base,
            status='new',filled_qty='0',filled_avg_price=None,
            updated_at='1970-01-01T00:16:39.999999999Z'))
        observation_journal.observe(observation_identity,dict(observation_base,
            status='filled',filled_qty='2',filled_avg_price='99',
            updated_at='1970-01-01T00:16:40.000000001Z'))
        observation_before=(observation_journal.path.read_bytes(),
            observation_budget.path.read_bytes())
        pre_submission_observation_rejected=False
        try:
            recover(observation_budget.path,observation_journal.path,
                expected_account_id=account,
                client_order_id=observation_identity,
                expected_post_budget_head=
                    observation_budget.inspect()['head_sha256'],
                expected_request_head=
                    observation_journal.recovery()['head_sha256'],
                confirm_original_id_resolved=True,
                confirm_no_resubmission=True,admission=lambda:1002)
        except ValueError as error:
            pre_submission_observation_rejected=(str(error)==
                'PAPER_PROVIDER_POST_RECOVERY_OBSERVATION_BEFORE_SUBMISSION_ADMISSION' and
                observation_before==(observation_journal.path.read_bytes(),
                    observation_budget.path.read_bytes()) and
                observation_budget.inspect()['review_required'] is True and
                observation_budget.inspect()['recoveries']==0)

        def process_control_fixture(client_order_id, signal_type, *,
                receipt_call=None, grouped=False, corrupt_owner=False):
            signal_plan=contract.preview(client_order_id,'BTC-USD','BUY','2','100',
                asset,metadata_at=1000,evaluated_at=1001)
            signal_raw=dict(**signal_plan['payload'],
                id='11234567-89ab-cdef-0123-456789abcdef',
                asset_class='crypto',status='filled',filled_qty='2',
                filled_avg_price='99',updated_at='2026-10-23T18:00:00Z')
            signal_root=root/client_order_id;signal_root.mkdir()
            signal_journal=BrokerRequestJournal(
                signal_root/'requests.sqlite3',account)
            signal_budget=PaperProviderPostBudget(
                signal_root/'post-budget.sqlite3')
            signal_journal.prepare(signal_plan)
            signal_selected=signal_journal.lookup_request(client_order_id)
            with signal_budget.ownership() as owner:
                signal_token=signal_budget.begin(account_id=account,
                    request_before_head_sha256=signal_selected['head_sha256'],
                    payload_sha256=signal_plan['payload_sha256'],
                    client_order_id=client_order_id,admission=lambda:1000,
                    ownership=owner,expected_head='0'*64)
                signal_journal.mark_submission_uncertain(client_order_id)
                signal_budget.finish(signal_token,outcome='OUTCOME_UNKNOWN',
                    request_after_head_sha256=
                        signal_journal.recovery()['head_sha256'],
                    actual_posts=1,admission=lambda:1001,ownership=owner)
            signal_journal.observe(client_order_id,signal_raw)
            signal_head=signal_journal.recovery()['head_sha256']
            signal_post_head=signal_budget.inspect()['head_sha256']
            raised=signal_type()
            expected_type=signal_type
            if grouped:
                raised=_BASE_EXCEPTION_GROUP('fixture process-control group',[
                    RuntimeError('fixture ordinary member'),
                    _BASE_EXCEPTION_GROUP('fixture nested group',[raised])])
                expected_type=_BASE_EXCEPTION_GROUP
            def raise_process_control(subject):
                if corrupt_owner:
                    os.lseek(subject._fixture_owner.fd, 0, os.SEEK_SET)
                    if os.write(subject._fixture_owner.fd, b'X') != 1:
                        raise RuntimeError('fixture owner corruption failed')
                    os.fsync(subject._fixture_owner.fd)
                raise raised
            if receipt_call is not None:
                receipt_calls=0
                class ProcessControlBudget(PaperProviderPostBudget):
                    def ownership(self):
                        owner = super().ownership()
                        self._fixture_owner = owner
                        return owner

                    def recovery_receipt(self):
                        nonlocal receipt_calls
                        if (self.path==signal_budget.path and
                                self.inspect()['recoveries']):
                            receipt_calls+=1
                        if receipt_calls==receipt_call:
                            raise_process_control(self)
                        return super().recovery_receipt()
            else:
                class ProcessControlBudget(PaperProviderPostBudget):
                    def ownership(self):
                        owner = super().ownership()
                        self._fixture_owner = owner
                        return owner

                    def recover_resolved_unknown(self,*args,**kwargs):
                        result=super().recover_resolved_unknown(*args,**kwargs)
                        if self.path==signal_budget.path:
                            raise_process_control(self)
                        return result
            observed=False
            try:
                _recover(signal_budget.path,signal_journal.path,
                    expected_account_id=account,client_order_id=client_order_id,
                    expected_post_budget_head=signal_post_head,
                    expected_request_head=signal_head,
                    confirm_original_id_resolved=True,
                    confirm_no_resubmission=True,admission=lambda:1002,
                    budget_factory=ProcessControlBudget)
            except expected_type as error:
                observed=(error is raised and
                    (not corrupt_owner or
                     type(error.__cause__) is ValueError and
                     str(error.__cause__) ==
                        'PAPER_PROVIDER_POST_BUDGET_OWNER_FILE_CHANGED'))
            signal_state=signal_budget.inspect()
            return (observed and signal_state['recoveries']==1 and
                signal_state['review_required'] is False and
                len(signal_budget.recovery_history())==1)

        write_process_control=process_control_fixture(
            'nx_post_signal_write',KeyboardInterrupt)
        receipt_process_control=all(process_control_fixture(
            'nx_post_signal_receipt_' + signal_type.__name__.lower() +
                '_' + str(receipt_call),signal_type,receipt_call=receipt_call)
            for receipt_call in (1,2)
            for signal_type in (KeyboardInterrupt,SystemExit))
        group_supported=_BASE_EXCEPTION_GROUP is not None
        write_process_control_group=(group_supported and
            process_control_fixture('nx_post_signal_group_write',
                KeyboardInterrupt,grouped=True))
        receipt_process_control_group=(group_supported and all(
            process_control_fixture(
                'nx_post_signal_group_receipt_' +
                    signal_type.__name__.lower() + '_' + str(receipt_call),
                signal_type,receipt_call=receipt_call,grouped=True)
            for receipt_call in (1,2)
            for signal_type in (KeyboardInterrupt,SystemExit)))
        owner_finalization_process_control=all(
            process_control_fixture(
                'nx_post_signal_owner_finalization_' +
                    signal_type.__name__.lower() + '_' + str(receipt_call),
                signal_type, receipt_call=receipt_call,
                corrupt_owner=True)
            for receipt_call in (None,1,2)
            for signal_type in (KeyboardInterrupt,SystemExit))
        owner_finalization_process_control_group=(group_supported and all(
            process_control_fixture(
                'nx_post_signal_owner_finalization_group_' +
                    signal_type.__name__.lower() + '_' + str(receipt_call),
                signal_type, receipt_call=receipt_call, grouped=True,
                corrupt_owner=True)
            for receipt_call in (None,1,2)
            for signal_type in (KeyboardInterrupt,SystemExit)))
        checks=dict(unresolved_request_denied=unresolved_denied,
            exact_terminal_resolution_bound=result['review_block_cleared'] is True,
            pre_submission_terminal_rejected=pre_submission_terminal_rejected,
            pre_submission_observation_rejected=
                pre_submission_observation_rejected,
            request_writer_excluded_through_commit=
                result['request_writer_exclusion_held'] is True,
            request_path_identity_rechecked=
                result['request_path_identity_rechecked'] is True,
            request_file_fingerprint_rechecked=
                result['request_file_fingerprint_rechecked'] is True,
            request_replay_fingerprint_rechecked_after_load=
                result['request_replay_fingerprint_rechecked_after_load'] is True,
            request_proof_final_before_budget_commit=
                result['request_proof_final_before_budget_commit'] is True,
            request_proof_rechecked_after_budget_receipts=
                result['request_proof_rechecked_after_budget_receipts'] is True,
            request_snapshot_rechecked_on_exit=
                result['request_snapshot_rechecked_on_exit'] is True,
            post_budget_ownership_rechecked_on_exit=
                result['post_budget_ownership_rechecked_on_exit'] is True,
            recovery_acknowledgement_cold_replayed=
                result['recovery_acknowledgement_cold_replayed'] is True and
                lost_acknowledgements == 1 and after['recoveries'] == 1,
            post_budget_file_identity_rechecked=
                result['post_budget_file_identity_rechecked'] is True,
            post_budget_file_fingerprint_rechecked=
                result['post_budget_file_fingerprint_rechecked'] is True,
            post_budget_file_set_rechecked_on_return=
                result['post_budget_file_set_rechecked_on_return'] is True,
            write_process_control_preserved=write_process_control,
            receipt_process_control_preserved=receipt_process_control,
            owner_finalization_process_control_preserved=
                owner_finalization_process_control,
            process_control_group_boundary_safe=(not group_supported or
                write_process_control_group and receipt_process_control_group and
                owner_finalization_process_control_group),
            original_request_not_rearmed=result['original_request_rearmed'] is False and
                retained['submission_attempt_marked'],
            unknown_history_preserved=budget.history()==history,
            cooldown_preserved=after['next_allowed_at']==blocked['next_allowed_at'] and
                result['cooldown_shortened'] is False)
        return dict(source='TEMPORARY_RESOLVED_UNKNOWN_POST_RECOVERY_FIXTURE',
            passed=all(checks.values()),**checks,
            process_control_groups_supported=group_supported,
            write_process_control_group_preserved=write_process_control_group,
            receipt_process_control_group_preserved=receipt_process_control_group,
            owner_finalization_process_control_group_preserved=
                owner_finalization_process_control_group,
            actual_provider_access=False,
            actual_vault_access=False,broker_account_reconciled=False,
            spendable_funds_verified=False,ready_for_routing=False,
            live_orders_enabled=False,money_movement_enabled=False,
            release_approved=False)


def main():
    parser = _Parser(description=__doc__)
    parser.add_argument('--post-budget', required=True,
        help='Existing private provider POST-budget SQLite path outside the application/source directory.')
    parser.add_argument('--request-journal', required=True,
        help='Existing private broker request-journal SQLite path outside the application/source directory.')
    parser.add_argument('--expected-account', required=True,
        help='Exact paper account UUID binding both journals.')
    parser.add_argument('--client-order-id', required=True,
        help='Original client order ID whose terminal lookup was reviewed.')
    parser.add_argument('--expected-post-budget-head', required=True,
        help='Exact current provider POST-budget SHA-256 head.')
    parser.add_argument('--expected-request-head', required=True,
        help='Exact request-journal SHA-256 head containing the terminal observation.')
    parser.add_argument('--confirm-original-id-resolved', action='store_true', required=True,
        help='Confirm the original client ID has a retained terminal observation.')
    parser.add_argument('--confirm-no-resubmission', action='store_true', required=True,
        help='Confirm the original request must remain permanently non-resubmittable.')
    args = parser.parse_args()
    try:
        result = recover(args.post_budget, args.request_journal,
            expected_account_id=args.expected_account,
            client_order_id=args.client_order_id,
            expected_post_budget_head=args.expected_post_budget_head,
            expected_request_head=args.expected_request_head,
            confirm_original_id_resolved=args.confirm_original_id_resolved,
            confirm_no_resubmission=args.confirm_no_resubmission)
    except BaseException as error:
        ordinary = (OSError, ValueError, TypeError, KeyError, sqlite3.Error,
            OverflowError, MemoryError, RecursionError)
        if isinstance(error, ordinary) or _contains_process_control(error):
            print('PAPER_PROVIDER_POST_RECOVERY_FAILED')
            return 2
        raise
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
