"""Explicit local coverage/quote-capacity review, never session admission."""
from contextlib import contextmanager,nullcontext
from datetime import datetime,timezone
import hashlib
import math
import os
import stat
import time
from pathlib import Path
from nexus import (emergency_intent,forward_trial_review as trial,
    forward_evidence,forward_event_evidence)
from nexus.durable_orders import DurableOrderGateway
from nexus.execution_capacity import CONTROL_RESERVE,resumable_exit_mandate
from nexus.forward_ownership import ForwardOwnership
from nexus.forward_trial_reconciliation import MAX_BUNDLE_BYTES
from nexus.paper_forward import SESSION_LIMIT
from nexus.paper_policy import POLICY
from nexus.sqlite_journal_guard import (capture_file_fingerprints,
    capture_file_identities,check_existing,check_path_set,
    require_file_fingerprints,require_file_identities)

HOURS=(1,24,72,168)
MAX_FILE_BYTES=1024*1024*1024
FILE_PREFIX='TRIAL_READINESS_'


def _emergency_cut_sample(order_path):
    review,identity=emergency_intent._TRUSTED_REVIEW_SAMPLE(order_path)
    if (type(review) is not dict or set(review) !=
            {'status','requested','canonical','record_sha256'} or
            type(review['status']) is not str or
            type(review['requested']) is not bool or
            type(review['canonical']) is not bool or
            review not in (
                dict(status='CLEAR',requested=False,canonical=False,
                    record_sha256=None),
                dict(status='PRESENT_UNVERIFIED',requested=True,
                    canonical=False,record_sha256=None),
                dict(status='CANONICAL_REQUESTED',requested=True,
                    canonical=True,record_sha256=
                    hashlib.sha256(emergency_intent.RECORD).hexdigest()))):
        raise ValueError(FILE_PREFIX+'EMERGENCY_CUT_INVALID')
    return review,identity


def _emergency_cut_review(order_path,before,before_identity,after,
        after_identity):
    clear_stable=(before['status']==after['status']=='CLEAR')
    canonical_stable=(before['status']==after['status']==
        'CANONICAL_REQUESTED' and
        emergency_intent.same_canonical(order_path,before_identity) and
        emergency_intent.same_canonical(order_path,after_identity))
    stable=bool(clear_stable or canonical_stable)
    requested=bool(before['requested'] or after['requested'] or not stable)
    status=(after['status'] if before['status']==after['status'] else
        'CHANGED_DURING_REVIEW')
    return dict(status=status,requested=requested,stable=stable,
        canonical=canonical_stable,
        record_sha256=(after['record_sha256'] if canonical_stable else None),
        read_only=True)


class _ReadinessFiles:
    """Bind one storage root and every file used by a readiness result.

    This is a sampled local evidence fence, not a lock or atomic snapshot.  It
    prevents one public diagnostic from acknowledging a mixture of file
    generations and also binds absence: a file that appears during review is
    a changed result, not still "no retained history".
    """
    def __init__(self,root,paths,*,identity_only_indexes=(),
            maximum_bytes=None,cap_codes=None):
        self.configured_root=Path(root)
        try:observed=self.configured_root.lstat()
        except FileNotFoundError:
            self.root_observed=None;self.root=self.configured_root
        except OSError:self._fail('STORAGE_ROOT_CHANGED')
        else:
            if stat.S_ISLNK(observed.st_mode) or not stat.S_ISDIR(observed.st_mode):
                self._fail('STORAGE_ROOT_CHANGED')
            try:
                resolved=self.configured_root.resolve(strict=True)
                after=self.configured_root.lstat()
            except OSError:self._fail('STORAGE_ROOT_CHANGED')
            if (stat.S_ISLNK(after.st_mode) or not stat.S_ISDIR(after.st_mode) or
                    not os.path.samestat(observed,after)):
                self._fail('STORAGE_ROOT_CHANGED')
            self.root_observed=observed;self.root=resolved
        self.paths=tuple(Path(path) for path in paths)
        self.maximum_bytes=(tuple(maximum_bytes) if maximum_bytes is not None
            else (MAX_FILE_BYTES,)*len(self.paths))
        self.cap_codes=(tuple(cap_codes) if cap_codes is not None else
            ('DATABASE_CAP',)*len(self.paths))
        if (len(self.maximum_bytes)!=len(self.paths) or
                len(self.cap_codes)!=len(self.paths) or
                any(type(limit) is not int or limit<=0
                    for limit in self.maximum_bytes) or
                any(type(code) is not str or not code for code in self.cap_codes)):
            self._fail('FILE_SCOPE_INVALID')
        identity_only=frozenset(identity_only_indexes)
        self.identity_only=identity_only
        self.present=tuple(self._present(path,
            maximum=self.maximum_bytes[index],
            cap_code=self.cap_codes[index],
            identity_only=index in identity_only)
            for index,path in enumerate(self.paths))
        # The owner marker is validated through the descriptor that holds its
        # byte-range lock.  Windows denies a second handle while that lock is
        # active, so the generic pathname-open identity helper must not reopen
        # it. ForwardOwnership still checks its exact path/descriptor identity,
        # marker byte, directory and finalization while the lease is held.
        existing=tuple(path for index,(path,present) in
            enumerate(zip(self.paths,self.present))
            if present and index not in identity_only)
        self.existing=existing
        self.identities=(capture_file_identities(existing,FILE_PREFIX) if existing else ())
        self.identity_only_identities={}
        for index in identity_only:
            if index>=len(self.paths) or not self.present[index]:continue
            identity=capture_file_identities((self.paths[index],),FILE_PREFIX)[0]
            self.identity_only_identities[index]=(identity[1],identity[2])
        self.fingerprinted=tuple(path for index,(path,present) in
            enumerate(zip(self.paths,self.present))
            if present and index not in identity_only)
        self.fingerprint_limits=tuple(limit for index,(limit,present) in
            enumerate(zip(self.maximum_bytes,self.present))
            if present and index not in identity_only)
        self.fingerprints=(capture_file_fingerprints(self.fingerprinted,
            self.fingerprint_limits,FILE_PREFIX)
            if self.fingerprinted else ())

    @staticmethod
    def _fail(code):raise ValueError(FILE_PREFIX+code) from None

    @staticmethod
    def _rollback_clear(path):
        try:Path(str(path)+'-journal').lstat()
        except FileNotFoundError:return
        except OSError:_ReadinessFiles._fail('FILE_SET_UNAVAILABLE')
        _ReadinessFiles._fail('SQLITE_SIDECAR_REVIEW_REQUIRED')

    def _present(self,path,*,maximum,cap_code,identity_only=False):
        self._rollback_clear(path)
        if identity_only:
            for suffix in ('-wal','-shm'):
                try:Path(str(path)+suffix).lstat()
                except FileNotFoundError:continue
                except OSError:self._fail('FILE_UNAVAILABLE')
                self._fail('WAL_SIDECAR_REVIEW_REQUIRED')
            try:observed=path.lstat()
            except FileNotFoundError:return False
            except OSError:self._fail('FILE_UNAVAILABLE')
            if (stat.S_ISLNK(observed.st_mode) or
                    not stat.S_ISREG(observed.st_mode) or
                    observed.st_nlink!=1 or observed.st_size>maximum):
                self._fail('FILE_UNAVAILABLE')
            return True
        return check_existing(path,maximum,FILE_PREFIX,cap_code=cap_code)

    def require_current(self):
        try:current=self.configured_root.lstat()
        except FileNotFoundError:
            if self.root_observed is not None:self._fail('STORAGE_ROOT_CHANGED')
        except OSError:self._fail('STORAGE_ROOT_CHANGED')
        else:
            if (self.root_observed is None or stat.S_ISLNK(current.st_mode) or
                    not stat.S_ISDIR(current.st_mode) or
                    not os.path.samestat(self.root_observed,current)):
                self._fail('STORAGE_ROOT_CHANGED')
        try:present=tuple(self._present(path,
            maximum=self.maximum_bytes[index],
            cap_code=self.cap_codes[index],
            identity_only=index in self.identity_only)
            for index,path in enumerate(self.paths))
        except ValueError:self._fail('FILE_SET_CHANGED')
        if present!=self.present:self._fail('FILE_SET_CHANGED')
        if self.existing:
            try:
                require_file_identities(self.existing,self.identities,FILE_PREFIX)
                if self.fingerprinted:
                    require_file_fingerprints(self.fingerprinted,
                        self.fingerprint_limits,
                        self.fingerprints,FILE_PREFIX)
            except ValueError:self._fail('FILE_SET_CHANGED')

    def require_identity_only_lease(self,index,lease):
        expected=self.identity_only_identities.get(index)
        if expected is None:self._fail('FILE_SET_CHANGED')
        try:lease.require_identity(expected)
        except ValueError:self._fail('FILE_SET_CHANGED')


@contextmanager
def _readiness_scope(root,paths,*,owner_index=None,history_index=0,
        maximum_bytes=None,cap_codes=None):
    binding=_ReadinessFiles(root,paths,
        identity_only_indexes=(() if owner_index is None else (owner_index,)),
        maximum_bytes=maximum_bytes,cap_codes=cap_codes)
    owner_present=owner_index is not None and binding.present[owner_index]
    history_present=binding.present[history_index]
    if owner_index is not None and history_present and not owner_present:
        binding.require_current();_ReadinessFiles._fail('OWNER_REVIEW_REQUIRED')
    if owner_present:
        owner=ForwardOwnership(root)
        lease=owner.existing_lease()
    else:
        owner=None
        lease=nullcontext()
    state=('LOCAL_OWNER_LEASE_HELD_DURING_REVIEW' if owner_present else
        'OWNER_PATH_ABSENCE_BOUND') if owner_index is not None else 'CUSTOM_GATEWAY_NOT_CHECKED'
    try:
        with lease:
            if owner_present:binding.require_identity_only_lease(owner_index,owner)
            try:yield state
            except BaseException as error:
                if not isinstance(error,Exception):raise
                binding.require_current()
                if owner_present:binding.require_identity_only_lease(owner_index,owner)
                raise
            binding.require_current()
            if owner_present:binding.require_identity_only_lease(owner_index,owner)
    except ValueError as error:
        if str(error).startswith('PAPER_FORWARD_'):
            binding.require_current();_ReadinessFiles._fail('OWNER_REVIEW_REQUIRED')
        raise

def _capacity_horizon(limits,needed,command_shortfall,intent_shortfall):
    """Inclusive observation count and elapsed span under the reserve model."""
    cycles=min(limits.values())
    return dict(cycles=cycles,span_seconds=max(0,cycles-1)*POLICY['interval_seconds'],
        limiting_factors=[key for key,value in limits.items() if value==cycles],
        command_shortfall=max(0,command_shortfall),intent_shortfall=max(0,intent_shortfall),
        requested_window_fits=cycles>=needed)


def build(path,*,hours=72,now=None,order_gateway=None,
        reconciliation_bundle=None,expected_reconciliation_sha256=None,compare_local_orders=False):
    if type(compare_local_orders) is not bool or (compare_local_orders and
            (order_gateway is not None or reconciliation_bundle is not None or
             expected_reconciliation_sha256 is not None)):
        raise ValueError(FILE_PREFIX+'INVALID_JOURNAL_COMPARISON')
    if expected_reconciliation_sha256 is not None and reconciliation_bundle is None:
        raise ValueError(FILE_PREFIX+'BUNDLE_REQUIRED_FOR_PIN')
    if type(hours) is not int or hours not in HOURS:raise ValueError('INVALID_TRIAL_WINDOW')
    now=time.time() if now is None else now
    if type(now) not in (int,float) or not math.isfinite(now) or not 7*86400<now<253402300799:
        raise ValueError('INVALID_TRIAL_CLOCK')
    path=Path(path);root=path.parent
    try:canonical_root=root.resolve()
    except (OSError,RuntimeError):
        raise ValueError(FILE_PREFIX+'STORAGE_ROOT_MISMATCH') from None
    bundle_path=(None if reconciliation_bundle is None else
        Path(reconciliation_bundle))
    if (bundle_path is not None and
            bundle_path.parent.resolve()!=canonical_root):
        raise ValueError(FILE_PREFIX+'STORAGE_ROOT_MISMATCH')
    order_path=root/'order_lifecycle.sqlite3'
    gateway=order_gateway or DurableOrderGateway(order_path)
    gateway_path=getattr(gateway,'_path',None)
    owner_index=None
    if callable(gateway_path):
        order_path=Path(gateway_path())
        if order_path.parent.resolve()!=canonical_root:
            raise ValueError(FILE_PREFIX+'STORAGE_ROOT_MISMATCH')
        configured: tuple[Path,...]=(path,order_path,root/'paper_portfolio.sqlite3',
            root/'paper_forward.owner.lock')
        if bundle_path is not None:configured=(*configured,bundle_path)
        paths=tuple(check_path_set(configured,FILE_PREFIX))
        if any(candidate.parent!=canonical_root for candidate in paths):
            raise ValueError(FILE_PREFIX+'STORAGE_ROOT_MISMATCH')
        # check_path_set preserves the reviewed order while resolving every
        # pathname.  Do not search that canonical tuple with the original
        # lexical owner path: Windows may normalize drive spelling, case or a
        # reparse alias during resolve(), making an equivalent path compare
        # differently.  The fourth checked path is always the owner path by
        # construction; an optional fifth path is the reconciliation bundle.
        # Binding by position keeps both inside the reviewed set without
        # another normalization boundary.
        owner_index=3
        path=paths[0]
        if bundle_path is not None:bundle_path=paths[4]
    elif bundle_path is None:paths=(path,)
    else:
        raise ValueError(FILE_PREFIX+
            'RECONCILIATION_REQUIRES_PATH_BOUND_GATEWAY')
    bundle_index=None
    if bundle_path is not None:
        bundle_index=4
        check_existing(bundle_path,MAX_BUNDLE_BYTES,FILE_PREFIX,
            cap_code='RECONCILIATION_BUNDLE_CAP')
    maximum_bytes=[MAX_FILE_BYTES]*len(paths)
    cap_codes=['DATABASE_CAP']*len(paths)
    if bundle_index is not None:
        maximum_bytes[bundle_index]=MAX_BUNDLE_BYTES
        cap_codes[bundle_index]='RECONCILIATION_BUNDLE_CAP'
    with _readiness_scope(root,paths,owner_index=owner_index,
            maximum_bytes=maximum_bytes,cap_codes=cap_codes) as owner_state:
        end=int(now);seconds=hours*3600
        utc=lambda value:datetime.fromtimestamp(value,timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        after,until=utc(end-seconds),utc(end)
        present=trial.existing_history(path)
        if bundle_path is not None and not present:
            raise ValueError(FILE_PREFIX+'BUNDLE_WITHOUT_HISTORY')
        cut_before,cut_before_identity=_emergency_cut_sample(order_path)
        if compare_local_orders:
            if not present or owner_index is None or not order_path.is_file():
                raise ValueError(FILE_PREFIX+'JOURNAL_AND_HISTORY_REQUIRED')
            review=trial._review_with_journal(path,after=after,until=until,orders=gateway)
        else:
            review=(trial.review(path,after=after,until=until,
                reconciliation_bundle=bundle_path,
                expected_reconciliation_sha256=expected_reconciliation_sha256) if present else None)
        retained=review['retained_observations'] if review else 0
        retained_events=review['retained_event_records'] if review else 0
        retained_admissions=(review['retained_exchange_admissions']
            if review else 0)
        sessions=review['retained_sessions'] if review else 0
        remaining=max(0,forward_evidence.LIMIT-retained)
        needed=math.ceil(seconds/POLICY['interval_seconds'])+1
        events_per_cycle=2
        fixed_events=3
        needed_events=events_per_cycle*needed+fixed_events
        orders=gateway.recovery_report()
        if compare_local_orders and orders.get('journal_present') is not True:
            raise ValueError(FILE_PREFIX+'JOURNAL_AND_HISTORY_REQUIRED')
        try:
            halted=orders['halted']
            capacity=orders['capacity']
            execution_account=orders['execution_account']
            account_initialized=execution_account['initialized']
            portfolio_reconciled=orders['portfolio_reconciled']
            intent_count=capacity['intent_count']
            intent_limit=capacity['intent_limit']
            ordinary_intent_limit=capacity['ordinary_intent_limit']
            ordinary_remaining=capacity['ordinary_commands_remaining']
            intents_remaining=capacity['intents_remaining']
            ordinary_intents_remaining=capacity['ordinary_intents_remaining']
            exit_reserve_active=capacity['exit_intent_reserve_active']
            exit_intents_remaining=capacity['exit_intents_remaining']
            total_remaining=capacity['total_commands_remaining']
            control_reserved=capacity['control_commands_reserved']
            new_intents_allowed=capacity['new_intents_allowed']
            lifecycle_allowed=capacity['lifecycle_intake_allowed']
        except (KeyError,TypeError):
            raise ValueError(FILE_PREFIX+'ORDER_CAPACITY_INVALID') from None
        if (any(type(value) is not int or value<0 for value in
                (intent_count,intent_limit,ordinary_intent_limit,
                 ordinary_remaining,intents_remaining,ordinary_intents_remaining,
                 exit_intents_remaining,total_remaining,
                 control_reserved)) or
                type(halted) is not bool or
                type(new_intents_allowed) is not bool or
                type(lifecycle_allowed) is not bool or type(exit_reserve_active) is not bool or
                type(account_initialized) is not bool or
                type(portfolio_reconciled) is not bool or
                control_reserved!=min(CONTROL_RESERVE,total_remaining) or
                ordinary_remaining!=max(0,total_remaining-CONTROL_RESERVE) or
                intent_count>intent_limit or intents_remaining!=intent_limit-intent_count or
                ordinary_intent_limit!=intent_limit-(1 if exit_reserve_active else 0) or
                ordinary_intents_remaining!=max(0,ordinary_intent_limit-intent_count) or
                exit_intents_remaining!=intents_remaining-ordinary_intents_remaining or
                lifecycle_allowed!=(not halted and ordinary_remaining>0) or
                new_intents_allowed!=(lifecycle_allowed and
                    ordinary_intents_remaining>0)):
            raise ValueError(FILE_PREFIX+'ORDER_CAPACITY_INVALID')
        emergency_reserve_clear=(control_reserved==CONTROL_RESERVE)
        account=execution_account['account']
        if account is None:account={}
        if type(account) is not dict or type(account.get('positions',{})) is not dict:
            raise ValueError(FILE_PREFIX+'ORDER_CAPACITY_INVALID')
        positions=account.get('positions',{})
        if any(type(product) is not str or product!=POLICY['product']
                for product in positions):
            raise ValueError(FILE_PREFIX+'BTC_ONLY_ACCOUNT_REQUIRED')
        retained_position=bool(positions)
        exit_mandate=resumable_exit_mandate(
            orders.get('orders',[]),positions)
        # Credit current state only to the immediate cycle. Every later cycle gets
        # the larger flat-state entry/exit bound because the present position or
        # reducing mandate cannot reserve capacity after that exit completes.
        setup_writes=(int(not account_initialized)+
            int(not portfolio_reconciled))
        next_writes=(4 if retained_position else 12)+setup_writes
        next_intents=(0 if retained_position and exit_mandate is not None else
            1 if retained_position else 2)
        writes_per_cycle=12
        intents_per_cycle=2
        later_cycles=max(0,needed-1)
        forecast_commands=next_writes+later_cycles*writes_per_cycle
        forecast_intents=next_intents+later_cycles*intents_per_cycle
        next_intent_reserve_clear=(True if next_intents==0 else
            exit_intents_remaining>=1 if retained_position else
            ordinary_intents_remaining>=1 and exit_intents_remaining>=1
            if exit_reserve_active else intents_remaining>=2)
        cut_after,cut_after_identity=_emergency_cut_sample(order_path)
        cut=_emergency_cut_review(order_path,cut_before,
            cut_before_identity,cut_after,cut_after_identity)
        if compare_local_orders and not cut['stable']:
            raise ValueError(FILE_PREFIX+'EMERGENCY_CUT_UNSTABLE')
        # Invert the very same first-cycle and subsequent-cycle reservation
        # formula. No later cycle gets a second credit for an existing exit.
        order_limits=dict(
            ordinary_commands=(1+(ordinary_remaining-next_writes)//writes_per_cycle
                if ordinary_remaining>=next_writes else 0),
            order_ids=(1+(intents_remaining-next_intents)//intents_per_cycle
                if next_intent_reserve_clear else 0))
        if not lifecycle_allowed:order_limits['order_intake']=0
        if not emergency_reserve_clear:order_limits['control_reserve']=0
        if cut['requested']:order_limits['emergency_cut']=0
        order_cycles=min(order_limits.values())
        # One session covers the window. Each observation needs two event
        # records in addition to the same three fixed rows used above.
        event_room=max(0,forward_event_evidence.LIMIT-retained_events)
        admission_room=max(0,forward_evidence.ADMISSION_LIMIT-retained_admissions)
        limits=dict(**order_limits,quotes=remaining,
            events=max(0,(event_room-fixed_events)//events_per_cycle),
            exchange_admissions=admission_room)
        if sessions>=SESSION_LIMIT:limits['sessions']=0
        return dict(mode='READ_ONLY_PAPER_TRIAL_READINESS',read_only=True,
        status='REVIEW_REQUIRED' if present else 'NO_RETAINED_HISTORY',hours=hours,after=after,until=until,
        minimum_trial_hours=72,history_present=present,review=review,
        capacity_horizon=_capacity_horizon(limits,needed,
            forecast_commands-ordinary_remaining,forecast_intents-intents_remaining),
        quote_capacity=dict(retained=retained,limit=forward_evidence.LIMIT,remaining=remaining,
            estimated_additional_observations=needed,policy_interval_seconds=POLICY['interval_seconds'],
            room_for_additional_requested_window=remaining>=needed,
            scope='Quote records only, estimated at policy cadence; no reservation, uptime, order/ID/session/disk capacity or exit guarantee. No pruning or automatic repair.'),
        event_capacity=dict(retained=retained_events,limit=forward_event_evidence.LIMIT,
            remaining=event_room,
            estimated_additional_events=needed_events,
            room_for_additional_requested_window=event_room>=needed_events,
            scope='Conservative START, outcome, scheduler-overrun and terminal event-row estimate only; no reservation, uptime, disk-space, incident-free-trial or execution guarantee. Durable event evidence is never pruned automatically.'),
        exchange_admission_capacity=dict(retained=retained_admissions,
            limit=forward_evidence.ADMISSION_LIMIT,
            remaining=admission_room,
            estimated_additional_admissions=needed,
            room_for_additional_requested_window=admission_room>=needed,
            scope='One durable exchange-admission marker per estimated policy-cadence observation; no reservation, source attestation, uptime, execution or automatic pruning.'),
        session_capacity=dict(retained=sessions,limit=SESSION_LIMIT,remaining=max(0,SESSION_LIMIT-sessions),
            additional_sessions_required=1,room_for_additional_session=sessions<SESSION_LIMIT,
            scope='One additional local session record only; no ownership, uptime, cleanup or automatic-start guarantee.'),
        order_capacity=dict(journal_present=orders['journal_present'],retained_position=retained_position,
            lifecycle_intake_allowed=lifecycle_allowed,
            ordinary_commands_remaining=ordinary_remaining,intents_remaining=intents_remaining,
            ordinary_intents_remaining=ordinary_intents_remaining,
            exit_intent_reserve_active=exit_reserve_active,
            exit_intents_remaining=exit_intents_remaining,
            total_commands_remaining=total_remaining,
            control_commands_reserved=control_reserved,
            required_control_command_reserve=CONTROL_RESERVE,
            emergency_control_reserve_clear=emergency_reserve_clear,
            commands_per_cycle_upper_bound=writes_per_cycle,intents_per_cycle_upper_bound=intents_per_cycle,
            next_cycle_commands_required=next_writes,
            next_cycle_intents_required=next_intents,
            estimated_cycle_observations=needed,estimated_upper_bound_commands=forecast_commands,
            estimated_upper_bound_intents=forecast_intents,
            next_cycle_reserve_clear=order_cycles>=1,
            room_for_conservative_requested_window=order_cycles>=needed,
            scope='Conservative local upper bound using the runner admission reserve on every policy-cadence cycle. A linked account protects one existing intent slot for an exact account-bound reducing exit without raising the total ID limit. The fixed control reserve is reported separately for halt, cancel and expiry paths; neither reserve guarantees that an operation will succeed. This is not an expected trade count, a storage reservation, strategy evidence or permission. Logical archival preserves retained commands and cannot create indefinite capacity.'),
        local_owner_quiescence=dict(checked=owner_index is not None,state=owner_state,
            retained_history_requires_owner_lock=True,active_owner_detected=False,
            cross_host_or_distributed_owner_checked=False,owner_file_created=False,
            scope='Existing local OS owner lease held across retained review, or owner-path absence bound while no history exists. This is not distributed ownership, an ACL, administrator isolation or execution permission.'),
        independent_emergency_cut=cut,
        **{flag:False for flag in trial.FLAGS},
        limitations='Local sampled operational review only. The existing local owner lease prevents a cooperating paper-forward process from running during retained review, but the forward/order/portfolio file-set fence is not an atomic snapshot, distributed lock, ACL or administrator boundary. Clear quote, session or order capacity estimates and a declared coverage target never accept a sustained trial, strategy, source, account, broker or release. Stop for stable final evidence. No engine/session starts, vault/provider access, repairs or account writes.')
