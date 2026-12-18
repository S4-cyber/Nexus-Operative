"""Reviewed interruption of one replaced-owner paper POST budget tail.

This command performs no provider or credential IO.  It converts one exact
pending reservation to permanent unknown-outcome review only after the local
owner marker identity changed and both consequences are explicitly confirmed.
"""
import argparse
import builtins
import json
import os
from pathlib import Path
import sqlite3
import stat
import time

from nexus.paper_activity_acceptance_probe import _private_path
from nexus.paper_provider_post_budget import (
    MAX_DATABASE_BYTES, PaperProviderPostBudget)
from nexus.process_control import (
    contains_process_control, raise_if_nonrecoverable_acknowledgement)
from nexus.sqlite_journal_guard import (
    capture_file_fingerprints, capture_file_identities,
    guard_file_set_finalization, require_file_fingerprints,
    require_file_identities)

CHECKS = ('ordinary_interrupt_refused_replaced_owner',
    'replaced_owner_interrupted_exactly_once',
    'lost_acknowledgement_cold_replayed',
    'unknown_outcome_and_cooldown_preserved',
    'terminal_original_id_recovery_bound',
    'write_process_control_preserved',
    'receipt_process_control_preserved',
    'owner_finalization_process_control_preserved',
    'process_control_group_boundary_safe',
    'commit_durability_denial_preserved')
FLAGS = ('actual_provider_access', 'actual_vault_access', 'owner_repaired',
    'attempt_rearmed', 'automatic_retry', 'ready_for_routing',
    'live_orders_enabled', 'money_movement_enabled', 'release_approved')
GROUP_FIELDS = ('process_control_groups_supported',
    'write_process_control_group_preserved',
    'receipt_process_control_group_preserved',
    'owner_finalization_process_control_group_preserved')
PUBLIC_FIXTURE_KEYS = frozenset(
    ('source','passed',*CHECKS,*GROUP_FIELDS,*FLAGS))


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, 'PAPER_PROVIDER_POST_INTERRUPTION_USAGE_ERROR\n')


def interrupt(post_budget_path, *, expected_head, expected_token,
        confirm_owner_replaced=False, confirm_uncertainty_preserved=False,
        admission=time.time):
    """Append at most one exact interruption and cold-replay its receipt."""
    return _interrupt(post_budget_path, expected_head=expected_head,
        expected_token=expected_token,
        confirm_owner_replaced=confirm_owner_replaced,
        confirm_uncertainty_preserved=confirm_uncertainty_preserved,
        admission=admission, budget_factory=PaperProviderPostBudget)


def _interrupt(post_budget_path, *, expected_head, expected_token,
        confirm_owner_replaced, confirm_uncertainty_preserved, admission,
        budget_factory):
    """Internal interruption composition with a fixture-only budget factory."""
    if (confirm_owner_replaced is not True or
            confirm_uncertainty_preserved is not True):
        raise ValueError(
            'PAPER_PROVIDER_POST_INTERRUPTION_CONFIRMATIONS_REQUIRED')
    post_path, post_resolved = _private_path(post_budget_path)
    budget = budget_factory(post_path)
    identity = capture_file_identities((post_resolved,),
        'PAPER_PROVIDER_POST_INTERRUPTION_')
    fingerprint = capture_file_fingerprints((post_resolved,),
        (MAX_DATABASE_BYTES,), 'PAPER_PROVIDER_POST_INTERRUPTION_')

    def check_identity():
        require_file_identities((post_resolved,), identity,
            'PAPER_PROVIDER_POST_INTERRUPTION_')

    def check_source():
        check_identity()
        require_file_fingerprints((post_resolved,), (MAX_DATABASE_BYTES,),
            fingerprint, 'PAPER_PROVIDER_POST_INTERRUPTION_')

    before = budget.inspect(); check_source()
    already_recorded = False
    pending = None
    if (before['events'] > 0 and before['head_sha256'] == expected_head and
            before['pending_token'] == expected_token and
            before['review_required'] is False):
        pending = budget.pending_receipt(); check_source()
        if (pending['head_sha256'] != expected_head or
                pending['token'] != expected_token or
                pending['exact_pending_reservation_replayed'] is not True or
                pending['read_only'] is not True):
            raise ValueError(
                'PAPER_PROVIDER_POST_INTERRUPTION_SOURCE_REQUIRED')
    elif (before['events'] > 0 and before['pending_token'] is None and
            before['review_required'] is True):
        recorded = budget.replaced_owner_interruption_receipt(); check_source()
        if (recorded['head_sha256'] != before['head_sha256'] or
                recorded['previous_head_sha256'] != expected_head or
                recorded['token'] != expected_token or
                recorded['exact_interruption_replayed'] is not True or
                recorded['read_only'] is not True):
            raise ValueError(
                'PAPER_PROVIDER_POST_INTERRUPTION_SOURCE_REQUIRED')
        already_recorded = True
    else:
        raise ValueError('PAPER_PROVIDER_POST_INTERRUPTION_SOURCE_REQUIRED')

    with budget.ownership() as owner:
        replacement_owner = owner.identity()
        retained_owner = (recorded['retained_owner_sha256'] if
            already_recorded else pending['owner_sha256'])
        if replacement_owner == retained_owner:
            raise ValueError(
                'PAPER_PROVIDER_POST_INTERRUPTION_OWNER_REPLACEMENT_REQUIRED')
        if (already_recorded and
                replacement_owner != recorded['replacement_owner_sha256']):
            raise ValueError(
                'PAPER_PROVIDER_POST_INTERRUPTION_OWNER_REPLACEMENT_REQUIRED')
        check_source(); write_error = None
        if not already_recorded:
            try:
                budget.interrupt_replaced_owner(expected_token,
                    expected_head=expected_head,
                    confirm_owner_replaced=confirm_owner_replaced,
                    confirm_uncertainty_preserved=
                        confirm_uncertainty_preserved,
                    admission=admission, ownership=owner)
            except (KeyboardInterrupt, SystemExit):
                raise
            except BaseException as error:
                raise_if_nonrecoverable_acknowledgement(error)
                # Acknowledgement may be lost after the exact append.  Never
                # retry the append; only the cold receipt may prove success.
                write_error = error
        receipt_error = None
        try:
            check_identity()
            committed_fingerprint = capture_file_fingerprints(
                (post_resolved,), (MAX_DATABASE_BYTES,),
                'PAPER_PROVIDER_POST_INTERRUPTION_')
            with guard_file_set_finalization((post_resolved,),
                    (MAX_DATABASE_BYTES,), identity, committed_fingerprint,
                    'PAPER_PROVIDER_POST_INTERRUPTION_'):
                receipt = budget.replaced_owner_interruption_receipt()
                check_identity()
                require_file_fingerprints((post_resolved,),
                    (MAX_DATABASE_BYTES,), committed_fingerprint,
                    'PAPER_PROVIDER_POST_INTERRUPTION_')
                receipt_again = budget.replaced_owner_interruption_receipt()
                check_identity()
                require_file_fingerprints((post_resolved,),
                    (MAX_DATABASE_BYTES,), committed_fingerprint,
                    'PAPER_PROVIDER_POST_INTERRUPTION_')
                after = budget.inspect()
                check_identity()
                require_file_fingerprints((post_resolved,),
                    (MAX_DATABASE_BYTES,), committed_fingerprint,
                    'PAPER_PROVIDER_POST_INTERRUPTION_')
                stable = (receipt == receipt_again and
                    receipt['head_sha256'] ==
                        receipt['interruption_head_sha256'] and
                    receipt['previous_head_sha256'] == expected_head and
                    receipt['token'] == expected_token and
                    receipt['retained_owner_sha256'] == retained_owner and
                    receipt['replacement_owner_sha256'] ==
                        replacement_owner and
                    receipt['retained_owner_sha256'] !=
                        receipt['replacement_owner_sha256'] and
                    receipt['outcome'] == 'INTERRUPTED_UNKNOWN' and
                    receipt['pending_token'] is None and
                    receipt['review_required'] is True and
                    receipt['next_allowed_at'] ==
                        receipt['interrupted_at'] + 86400 and
                    receipt['exact_interruption_replayed'] is True and
                    receipt['read_only'] is True and
                    after['head_sha256'] == receipt['head_sha256'] and
                    after['events'] == before['events'] +
                        (0 if already_recorded else 1) and
                    after['completed_attempts'] ==
                        before['completed_attempts'] +
                        (0 if already_recorded else 1) and
                    after['pending_token'] is None and
                    after['review_required'] is True and
                    all(receipt[key] is False for key in (
                        'automatic_retry','automatic_recovery',
                        'owner_repaired','attempt_rearmed',
                        'ready_for_routing','release_approved')))
                if not stable:
                    raise ValueError(
                        'PAPER_PROVIDER_POST_INTERRUPTION_DURABLE_STATE_CHANGED')
                return dict(
                    mode='PAPER_PROVIDER_POST_REPLACED_OWNER_INTERRUPTION',
                    status='REVIEW_REQUIRED',
                    head_sha256=receipt['interruption_head_sha256'],
                    previous_head_sha256=expected_head,
                    retained_owner_sha256=receipt['retained_owner_sha256'],
                    replacement_owner_sha256=
                        receipt['replacement_owner_sha256'],
                    outcome='INTERRUPTED_UNKNOWN', review_required=True,
                    unknown_cooldown_seconds=86400,
                    uncertainty_preserved=True, provider_accessed=False,
                    vault_accessed=False, automatic_retry=False,
                    automatic_recovery=False, owner_repaired=False,
                    attempt_rearmed=False, ready_for_routing=False,
                    live_orders_enabled=False, money_movement_enabled=False,
                    release_approved=False,
                    interruption_acknowledgement_cold_replayed=True,
                    interruption_already_recorded=already_recorded,
                    post_budget_file_identity_rechecked=True,
                    post_budget_file_fingerprint_rechecked=True,
                    post_budget_file_set_rechecked_on_return=True,
                    post_budget_ownership_rechecked_on_exit=True)
        except (KeyboardInterrupt, SystemExit):
            raise
        except BaseException as error:
            if contains_process_control(error):
                raise
            receipt_error = error
        if (type(receipt_error) is ValueError and
                str(receipt_error).startswith((
                    'PAPER_PROVIDER_POST_INTERRUPTION_FILE_IDENTITY_',
                    'PAPER_PROVIDER_POST_INTERRUPTION_FILE_SET_',
                    'PAPER_PROVIDER_POST_INTERRUPTION_SQLITE_SIDECAR_'))):
            raise receipt_error
        if (type(write_error) is ValueError and
                str(write_error).startswith('PAPER_PROVIDER_POST_BUDGET_')):
            raise write_error
        raise ValueError(
            'PAPER_PROVIDER_POST_INTERRUPTION_DURABLE_STATE_CHANGED')


class _PrivateOutput:
    """Create-only receipt held across the irreversible journal append."""
    def __init__(self, output_path):
        self.path, _resolved = _private_path(output_path)
        flags = (os.O_WRONLY | os.O_CREAT | os.O_EXCL |
            getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0))
        self.descriptor = os.open(self.path, flags, 0o600)
        observed = os.fstat(self.descriptor)
        path_observed = os.lstat(self.path)
        if (not stat.S_ISREG(observed.st_mode) or
                (observed.st_dev, observed.st_ino) !=
                (path_observed.st_dev, path_observed.st_ino)):
            self._abort()
            raise OSError('PAPER_PROVIDER_POST_INTERRUPTION_OUTPUT_CHANGED')
        self.identity = (observed.st_dev, observed.st_ino)
        self.written = False

    def __enter__(self):
        return self

    def write(self, value):
        payload = (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
        offset = 0
        while offset < len(payload):
            count = os.write(self.descriptor, payload[offset:])
            if type(count) is not int or count <= 0:
                raise OSError(
                    'PAPER_PROVIDER_POST_INTERRUPTION_OUTPUT_SHORT_WRITE')
            offset += count
        os.fsync(self.descriptor)
        observed = os.fstat(self.descriptor)
        path_observed = os.lstat(self.path)
        if ((observed.st_dev, observed.st_ino) != self.identity or
                (path_observed.st_dev, path_observed.st_ino) != self.identity or
                observed.st_size != len(payload)):
            raise OSError('PAPER_PROVIDER_POST_INTERRUPTION_OUTPUT_CHANGED')
        if os.name != 'nt':
            directory = os.open(self.path.parent,
                os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        self.written = True

    def _abort(self):
        descriptor = getattr(self, 'descriptor', None)
        if descriptor is not None:
            try:
                os.close(descriptor)
            except OSError:
                pass
            self.descriptor = None
        identity = getattr(self, 'identity', None)
        try:
            observed = os.lstat(self.path)
            if identity is None or (observed.st_dev, observed.st_ino) == identity:
                self.path.unlink()
        except OSError:
            pass

    def __exit__(self, error_type, _error, _traceback):
        try:
            if self.descriptor is not None:
                os.close(self.descriptor)
                self.descriptor = None
            if error_type is None and self.written:
                observed = os.lstat(self.path)
                if (observed.st_dev, observed.st_ino) != self.identity:
                    raise OSError(
                        'PAPER_PROVIDER_POST_INTERRUPTION_OUTPUT_CHANGED')
                return False
        except BaseException:
            self._abort()
            raise
        self._abort()
        return False


def _write_private_output(value, output_path):
    with _PrivateOutput(output_path) as output:
        output.write(value)


def fixture_report():
    """Disposable no-provider replacement and lost-ack composition."""
    import tempfile
    from nexus.alpaca_paper_contract import preview
    from nexus.broker_request_journal import BrokerRequestJournal
    from nexus.paper_provider_post_recovery import recover
    with tempfile.TemporaryDirectory(
            prefix='nexus-post-interruption-') as directory:
        root = Path(directory)
        account='01234567-89ab-cdef-0123-456789abcdef'
        identity='nx_replaced_owner_fixture'
        asset=dict(symbol='BTC/USD',**{'class':'crypto'},status='active',
            tradable=True,fractionable=True,min_order_size='.5',
            min_trade_increment='.5',price_increment='.5')
        plan=preview(identity,'BTC-USD','BUY','2','100',asset,
            metadata_at=1000,evaluated_at=1001)

        def replaced_budget(name):
            scenario = PaperProviderPostBudget(root/(name + '.sqlite3'))
            scenario_owner = scenario.ownership().__enter__()
            scenario_token = scenario.begin(account_id=account,
                request_before_head_sha256='a'*64,
                payload_sha256='b'*64, client_order_id=name,
                admission=lambda:1000, ownership=scenario_owner,
                expected_head='0'*64)
            scenario_owner.__exit__()
            scenario_owner_path = scenario.path.with_name(
                scenario.path.name + '.owner.lock')
            scenario_replacement = root/(name + '.owner.replacement')
            scenario_replacement.write_bytes(scenario_owner_path.read_bytes())
            os.replace(scenario_replacement, scenario_owner_path)
            return (scenario, scenario_token,
                scenario.inspect()['head_sha256'])

        def process_control_fixture(name, signal_type, *, stage, grouped=False,
                corrupt_owner=False):
            scenario, scenario_token, scenario_head = replaced_budget(name)
            raised = signal_type()
            if grouped:
                raised = builtins.BaseExceptionGroup('process control', [
                    RuntimeError('ordinary member'),
                    builtins.BaseExceptionGroup('nested', [raised])])
            expected_type = type(raised)

            def raise_process_control(subject):
                if corrupt_owner:
                    os.lseek(subject._fixture_owner.fd, 0, os.SEEK_SET)
                    if os.write(subject._fixture_owner.fd, b'X') != 1:
                        raise RuntimeError('fixture owner corruption failed')
                    os.fsync(subject._fixture_owner.fd)
                raise raised

            class ProcessControlBudget(PaperProviderPostBudget):
                def ownership(self):
                    owner = super().ownership()
                    self._fixture_owner = owner
                    return owner

                def interrupt_replaced_owner(self, *args, **kwargs):
                    if stage == 'write_before':
                        raise_process_control(self)
                    value = super().interrupt_replaced_owner(*args, **kwargs)
                    if stage == 'write_after':
                        raise_process_control(self)
                    return value

                def replaced_owner_interruption_receipt(self):
                    calls = getattr(self, '_fixture_receipt_calls', 0) + 1
                    self._fixture_receipt_calls = calls
                    if ((stage == 'receipt_first' and calls == 1) or
                            (stage == 'receipt_second' and calls == 2)):
                        raise_process_control(self)
                    return super().replaced_owner_interruption_receipt()

            observed = False
            try:
                _interrupt(scenario.path, expected_head=scenario_head,
                    expected_token=scenario_token,
                    confirm_owner_replaced=True,
                    confirm_uncertainty_preserved=True,
                    admission=lambda:1002,
                    budget_factory=ProcessControlBudget)
            except expected_type as error:
                observed = (error is raised and
                    (not corrupt_owner or
                     type(error.__cause__) is ValueError and
                     str(error.__cause__) ==
                        'PAPER_PROVIDER_POST_BUDGET_OWNER_FILE_CHANGED'))
            state = scenario.inspect()
            committed = stage != 'write_before'
            return (observed and
                state['review_required'] is committed and
                (state['pending_token'] is None) is committed and
                len(scenario.history()) == (1 if committed else 0))

        write_process_control = all(process_control_fixture(
            'nx_interrupt_write_' + signal_type.__name__.lower() + '_' +
                stage, signal_type, stage=stage)
            for signal_type in (KeyboardInterrupt, SystemExit)
            for stage in ('write_before', 'write_after'))
        receipt_process_control = all(process_control_fixture(
            'nx_interrupt_receipt_' + signal_type.__name__.lower() + '_' +
                stage, signal_type, stage=stage)
            for signal_type in (KeyboardInterrupt, SystemExit)
            for stage in ('receipt_first', 'receipt_second'))
        group_supported = hasattr(builtins, 'BaseExceptionGroup')
        write_process_control_group = (group_supported and all(
            process_control_fixture('nx_interrupt_group_write_' + stage,
                KeyboardInterrupt, stage=stage, grouped=True)
            for stage in ('write_before', 'write_after')))
        receipt_process_control_group = (group_supported and all(
            process_control_fixture('nx_interrupt_group_receipt_' + stage,
                SystemExit, stage=stage, grouped=True)
            for stage in ('receipt_first', 'receipt_second')))
        owner_finalization_process_control = all(process_control_fixture(
            'nx_interrupt_owner_finalization_' +
                signal_type.__name__.lower() + '_' + stage,
            signal_type, stage=stage, corrupt_owner=True)
            for signal_type in (KeyboardInterrupt, SystemExit)
            for stage in ('write_before', 'write_after',
                'receipt_first', 'receipt_second'))
        owner_finalization_process_control_group = (group_supported and all(
            process_control_fixture(
                'nx_interrupt_owner_finalization_group_' +
                    signal_type.__name__.lower() + '_' + stage,
                signal_type, stage=stage, grouped=True, corrupt_owner=True)
            for signal_type in (KeyboardInterrupt, SystemExit)
            for stage in ('write_before', 'write_after',
                'receipt_first', 'receipt_second')))

        ordinary_group_cold_replayed = not group_supported
        if group_supported:
            ordinary, ordinary_token, ordinary_head = replaced_budget(
                'nx_interrupt_ordinary_group')

            class OrdinaryGroupBudget(PaperProviderPostBudget):
                def interrupt_replaced_owner(self, *args, **kwargs):
                    super().interrupt_replaced_owner(*args, **kwargs)
                    raise builtins.ExceptionGroup('ordinary lost ack', [
                        RuntimeError('first'), ValueError('second')])

            ordinary_result = _interrupt(ordinary.path,
                expected_head=ordinary_head, expected_token=ordinary_token,
                confirm_owner_replaced=True,
                confirm_uncertainty_preserved=True, admission=lambda:1002,
                budget_factory=OrdinaryGroupBudget)
            ordinary_group_cold_replayed = (
                ordinary_result['interruption_acknowledgement_cold_replayed']
                    is True and len(ordinary.history()) == 1)

        durability, durability_token, durability_head = replaced_budget(
            'nx_interrupt_durability_denial')

        class DurabilityDenialBudget(PaperProviderPostBudget):
            def interrupt_replaced_owner(self, *args, **kwargs):
                super().interrupt_replaced_owner(*args, **kwargs)
                raise ValueError(
                    'PAPER_PROVIDER_POST_BUDGET_COMMIT_DURABILITY_UNCERTAIN')

        durability_denial_preserved = False
        try:
            _interrupt(durability.path, expected_head=durability_head,
                expected_token=durability_token, confirm_owner_replaced=True,
                confirm_uncertainty_preserved=True, admission=lambda:1002,
                budget_factory=DurabilityDenialBudget)
        except ValueError as error:
            durability_denial_preserved = (
                str(error) ==
                    'PAPER_PROVIDER_POST_BUDGET_COMMIT_DURABILITY_UNCERTAIN' and
                durability.inspect()['review_required'] is True and
                len(durability.history()) == 1)

        journal=BrokerRequestJournal(root/'requests.sqlite3',account)
        journal.prepare(plan);selected=journal.lookup_request(identity)
        budget = PaperProviderPostBudget(root/'post-budget.sqlite3')
        owner = budget.ownership().__enter__()
        token = budget.begin(
            account_id=account,
            request_before_head_sha256=selected['head_sha256'],
            payload_sha256=plan['payload_sha256'],
            client_order_id=identity,
            admission=lambda:1000, ownership=owner, expected_head='0'*64)
        journal.begin_submission_checked(identity,
            expected_head=selected['head_sha256'],
            expected_payload_sha256=plan['payload_sha256'],
            admission=lambda:1000)
        owner.__exit__()
        replacement = root/'replacement-owner.lock'
        owner_path = budget.path.with_name(budget.path.name+'.owner.lock')
        replacement.write_bytes(owner_path.read_bytes())
        os.replace(replacement, owner_path)
        before = budget.inspect(); ordinary_refused = False
        try:
            budget.interrupt(token, expected_head=before['head_sha256'],
                confirm_interrupted=True, admission=lambda:1002)
        except ValueError as error:
            ordinary_refused = str(error).endswith('OWNER_SCOPE_CHANGED')
        lost = 0

        class LostAcknowledgementBudget(PaperProviderPostBudget):
            def interrupt_replaced_owner(self, *args, **kwargs):
                nonlocal lost
                lost += 1
                super().interrupt_replaced_owner(*args, **kwargs)
                raise RuntimeError('fixture private lost acknowledgement')

        result = _interrupt(budget.path,
            expected_head=before['head_sha256'], expected_token=token,
            confirm_owner_replaced=True,
            confirm_uncertainty_preserved=True, admission=lambda:1002,
            budget_factory=LostAcknowledgementBudget)
        after = budget.inspect(); history = budget.history()
        raw=dict(**plan['payload'],id=account,asset_class='crypto',
            status='filled',filled_qty='2',filled_avg_price='99',
            updated_at='2026-10-23T18:00:00Z')
        journal.observe(identity,raw)
        request_head=journal.recovery()['head_sha256']
        recovered=recover(budget.path,journal.path,
            expected_account_id=account,client_order_id=identity,
            expected_post_budget_head=after['head_sha256'],
            expected_request_head=request_head,
            confirm_original_id_resolved=True,
            confirm_no_resubmission=True,admission=lambda:1003)
        recovered_state=budget.inspect();recovery_history=budget.recovery_history()
        checks = dict(
            ordinary_interrupt_refused_replaced_owner=
                ordinary_refused,
            replaced_owner_interrupted_exactly_once=
                after['events'] == before['events'] + 1 and
                len(history) == 1 and history[0]['actual_posts'] is None,
            lost_acknowledgement_cold_replayed=
                lost == 1 and
                result['interruption_acknowledgement_cold_replayed'] is True,
            unknown_outcome_and_cooldown_preserved=
                history[0]['outcome'] == 'INTERRUPTED_UNKNOWN' and
                after['review_required'] is True and
                after['next_allowed_at'] == 87402,
            terminal_original_id_recovery_bound=
                recovered['blocked_outcome']=='INTERRUPTED_UNKNOWN' and
                recovered['review_block_cleared'] is True and
                recovered['attempt_capacity_reclaimed'] is False and
                recovered['original_request_rearmed'] is False and
                recovered_state['review_required'] is False and
                recovered_state['attempts']==1 and
                recovered_state['next_allowed_at']==87402 and
                budget.history()==history and len(recovery_history)==1 and
                recovery_history[0]['blocked_outcome']=='INTERRUPTED_UNKNOWN',
            write_process_control_preserved=write_process_control,
            receipt_process_control_preserved=receipt_process_control,
            owner_finalization_process_control_preserved=
                owner_finalization_process_control,
            process_control_group_boundary_safe=(not group_supported or
                write_process_control_group and
                receipt_process_control_group and
                owner_finalization_process_control_group and
                ordinary_group_cold_replayed),
            commit_durability_denial_preserved=
                durability_denial_preserved)
        return dict(
            source='TEMPORARY_REPLACED_OWNER_INTERRUPTION_FIXTURE',
            passed=all(checks.values()), **checks,
            process_control_groups_supported=group_supported,
            write_process_control_group_preserved=
                write_process_control_group,
            receipt_process_control_group_preserved=
                receipt_process_control_group,
            owner_finalization_process_control_group_preserved=
                owner_finalization_process_control_group,
            actual_provider_access=False, actual_vault_access=False,
            owner_repaired=False, attempt_rearmed=False,
            automatic_retry=False, ready_for_routing=False,
            live_orders_enabled=False, money_movement_enabled=False,
            release_approved=False)


def main():
    parser = _Parser(description=__doc__)
    parser.add_argument('--post-budget', required=True)
    parser.add_argument('--expected-head', required=True)
    parser.add_argument('--expected-token', required=True)
    parser.add_argument('--confirm-owner-replaced', action='store_true',
        required=True)
    parser.add_argument('--confirm-uncertainty-preserved', action='store_true',
        required=True)
    parser.add_argument('--output', required=True,
        help='New private JSON receipt path outside the source/application tree.')
    args = parser.parse_args()
    try:
        # Reserve the create-only acknowledgement before the irreversible
        # append.  If writing it fails after commit, an exact rerun may only
        # cold-replay the already-recorded interruption.
        with _PrivateOutput(args.output) as output:
            result = interrupt(args.post_budget,
                expected_head=args.expected_head,
                expected_token=args.expected_token,
                confirm_owner_replaced=args.confirm_owner_replaced,
                confirm_uncertainty_preserved=
                    args.confirm_uncertainty_preserved)
            output.write(result)
    except BaseException as error:
        ordinary = (OSError, RuntimeError, ValueError, TypeError, KeyError,
            sqlite3.Error, OverflowError, MemoryError, RecursionError)
        if isinstance(error, ordinary) or contains_process_control(error):
            print('PAPER_PROVIDER_POST_INTERRUPTION_FAILED')
            return 2
        raise
    print('PAPER_PROVIDER_POST_INTERRUPTION_RECORDED')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
