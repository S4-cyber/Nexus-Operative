"""Process-independent local paper emergency cut; no network or reset path.

The installed launcher exposes this only through an exact ``--emergency-stop``
command.  The intent file is published before SQLite work so a running paper
loop can veto intake even when its Portal/event loop is unavailable.  Durable
order cancellation remains the authoritative cleanup acknowledgment.
"""
import json
import os
import sqlite3
import stat
import time
import builtins
import contextlib
import io
from pathlib import Path

from nexus import emergency_intent
from nexus import emergency_priority
from nexus.durable_orders import DurableOrderGateway,emergency_halt_replayed
from nexus.process_control import contains_process_control

PUBLIC_KEYS = frozenset(('mode','passed','halted','emergency_cut_state',
    'intent_preceded_durable_halt','emergency_intent_present',
    'durable_order_halt_confirmed','emergency_priority_attempted',
    'emergency_priority_confirmed','emergency_priority_class',
    'data_root_path_pinned','desktop_started','network_requested',
    'credential_access_requested','broker_connected','live_orders_enabled',
    'money_movement_enabled','reset_available','automatic_restart','scope'))
CLI_PROCESS_CONTROL_CHECKS = (
    'emergency_cli_keyboard_interrupt_failed_closed',
    'emergency_cli_system_exit_zero_failed_closed',
    'emergency_cli_system_exit_nonzero_failed_closed',
    'launcher_keyboard_interrupt_failed_closed',
    'launcher_system_exit_zero_failed_closed',
    'launcher_system_exit_nonzero_failed_closed',
    'launcher_import_failure_failed_closed',
    'process_control_group_boundary_safe',
    'unrelated_base_exception_propagated')
CLI_PROCESS_CONTROL_GROUP_FIELDS = (
    'process_control_groups_supported',
    'emergency_cli_process_control_group_failed_closed',
    'launcher_process_control_group_failed_closed')
CLI_PROCESS_CONTROL_AUTHORITY_FLAGS = (
    'emergency_cut_attempted','emergency_cut_confirmed','data_root_created',
    'desktop_started','network_requested','credential_access_requested',
    'broker_connected','live_orders_enabled','money_movement_enabled',
    'release_approved')
CLI_PROCESS_CONTROL_PUBLIC_KEYS = frozenset((
    'source','passed',*CLI_PROCESS_CONTROL_CHECKS,
    *CLI_PROCESS_CONTROL_GROUP_FIELDS,*CLI_PROCESS_CONTROL_AUTHORITY_FLAGS))
TRANSIENT_OBSERVATION_DELAYS = (0.02, 0.05)


def _resolved_data_root(data_root):
    """Resolve one non-symlink data-root and lease an absent root's ancestor."""
    candidate = Path(data_root or os.environ.get('NEXUS_PORTABLE_DATA',
        str(Path.home()/'.nexus-operative'))).expanduser()
    if candidate.is_symlink():raise ValueError('DATA_ROOT_SYMLINK')
    try:before = candidate.lstat()
    except FileNotFoundError:
        resolved=candidate.resolve(strict=False)
        anchor=resolved.parent
        while True:
            try:anchor_identity=anchor.lstat()
            except FileNotFoundError:
                parent=anchor.parent
                if parent==anchor:raise ValueError('DATA_ROOT_CHANGED')
                anchor=parent
                continue
            if (anchor.is_symlink() or
                    not stat.S_ISDIR(anchor_identity.st_mode)):
                raise ValueError('DATA_ROOT_DIRECTORY_REQUIRED')
            if anchor.resolve(strict=True)!=anchor:
                raise ValueError('DATA_ROOT_CHANGED')
            final=anchor.lstat()
            if not os.path.samestat(anchor_identity,final):
                raise ValueError('DATA_ROOT_CHANGED')
            return resolved,None,(anchor,final)
    if not stat.S_ISDIR(before.st_mode):raise ValueError('DATA_ROOT_DIRECTORY_REQUIRED')
    resolved = candidate.resolve(strict=True)
    after = candidate.lstat()
    if candidate.is_symlink() or not os.path.samestat(before,after):
        raise ValueError('DATA_ROOT_CHANGED')
    return resolved,before,None


def _same_directory(path,identity):
    """Sample one exact canonical directory without accepting parent aliases."""
    try:
        resolved_before=path.resolve(strict=True)
        before=path.lstat()
        resolved_after=path.resolve(strict=True)
        after=path.lstat()
        resolved_final=path.resolve(strict=True)
    except OSError:return False
    return (resolved_before==path and resolved_after==path
        and resolved_final==path
        and stat.S_ISDIR(before.st_mode) and stat.S_ISDIR(after.st_mode)
        and os.path.samestat(identity,before)
        and os.path.samestat(before,after))


def _initialize_data_root(root,anchor_lease):
    """Create an absent root only inside its still-identical resolved ancestor."""
    anchor,anchor_identity=anchor_lease
    if not _same_directory(anchor,anchor_identity):
        raise ValueError('DATA_ROOT_CHANGED')
    root.parent.mkdir(parents=True,exist_ok=True)
    if not _same_directory(anchor,anchor_identity):
        raise ValueError('DATA_ROOT_CHANGED')
    try:parent_identity=root.parent.lstat()
    except OSError:raise ValueError('DATA_ROOT_CHANGED') from None
    if (root.parent.is_symlink() or
            not stat.S_ISDIR(parent_identity.st_mode)):
        raise ValueError('DATA_ROOT_DIRECTORY_REQUIRED')
    try:root.mkdir(mode=0o700)
    except FileExistsError:raise ValueError('DATA_ROOT_CHANGED')
    try:identity=root.lstat()
    except OSError:raise ValueError('DATA_ROOT_CHANGED') from None
    if (not _same_directory(anchor,anchor_identity) or
            not _same_directory(root.parent,parent_identity)):
        raise ValueError('DATA_ROOT_CHANGED')
    if root.is_symlink() or not stat.S_ISDIR(identity.st_mode):
        raise ValueError('DATA_ROOT_DIRECTORY_REQUIRED')
    return identity


def _same_data_root(root,identity):
    """Conservatively sample the public root identity throughout the cut."""
    return identity is not None and _same_directory(root,identity)


def _request_priority():
    """Contain all best-effort priority faults before authoritative cut work."""
    fallback = dict(attempted=os.name == 'nt',confirmed=False,
        priority_class='STANDARD')
    try:result=emergency_priority.request()
    except Exception:return fallback
    if type(result) is not dict:return fallback
    attempted=result.get('attempted');confirmed=result.get('confirmed')
    priority_class=result.get('priority_class')
    if (type(attempted) is not bool or type(confirmed) is not bool
            or (attempted,confirmed,priority_class) not in (
                (False,False,'STANDARD'),(True,False,'STANDARD'),
                (True,True,'HIGH'))):
        return fallback
    return dict(attempted=attempted,confirmed=confirmed,
        priority_class=priority_class)


def _intent_present(result):
    """Accept only the intent reader's exact boolean presence result."""
    return result is True


def _validated_intent_identity(order_path):
    """Read one exact durable latch record without following aliases."""
    return emergency_intent._validated_identity(order_path)


def _intent_identity(order_path):
    """Sample one complete, regular, single-link latch record."""
    return _validated_intent_identity(order_path)


def _same_intent(order_path,identity):
    """Require the exact validated latch to survive until durable handoff."""
    return emergency_intent.same_canonical(order_path,identity)


def _observed_order_identity(order_path):
    """Classify a no-follow journal sample without hiding read denial."""
    try:before=order_path.lstat()
    except OSError:return None,None
    if (stat.S_ISLNK(before.st_mode) or
            not stat.S_ISREG(before.st_mode) or before.st_nlink!=1):
        return False,None
    try:after=order_path.lstat()
    except OSError:return None,None
    if (stat.S_ISLNK(after.st_mode) or
            not stat.S_ISREG(after.st_mode) or after.st_nlink!=1 or
            not os.path.samestat(before,after)):
        return False,None
    return True,after


def _order_identity(order_path):
    """Sample one regular single-link order journal without following aliases."""
    observed,identity=_observed_order_identity(order_path)
    return identity if observed is True else None


def _order_identity_bounded(order_path):
    """Acquire one baseline identity with the same strict read-only ceiling."""
    for attempt in range(3):
        observed,identity=_observed_order_identity(order_path)
        if observed is True:return identity
        if observed is False:return None
        if attempt<2:time.sleep(TRANSIENT_OBSERVATION_DELAYS[attempt])
    return None


def _order_identity_match(order_path,identity):
    """Return agreement, mismatch, or transient observation unavailability."""
    if identity is None:return False
    observed,current=_observed_order_identity(order_path)
    if observed is None:return None
    return bool(observed and os.path.samestat(identity,current))


def _same_order(order_path,identity):
    """Return journal identity agreement, mismatch, or read unavailability."""
    return _order_identity_match(order_path,identity)


def _halt_replayed_bounded(order_path,result,identity):
    """Retry only transient read faults while the exact journal survives.

    A Windows file observer can briefly deny or defer a cold SQLite reopen
    after the committed halt.  Re-reading is side-effect free, so permit at
    most three observations.  A definitive negative or any identity drift is
    authoritative immediately; neither the halt command nor reset is retried.
    """
    for attempt in range(3):
        before=_same_order(order_path,identity)
        if before is False:return False
        if before is None:
            if attempt==2:return False
            time.sleep(TRANSIENT_OBSERVATION_DELAYS[attempt])
            continue
        try:replayed=emergency_halt_replayed(order_path,result)
        except (OSError,sqlite3.OperationalError):
            after=_same_order(order_path,identity)
            if after is False:return False
            if attempt==2:return False
            time.sleep(TRANSIENT_OBSERVATION_DELAYS[attempt])
            continue
        except ValueError as error:
            if error.args!=('ORDER_JOURNAL_DATABASE_BUSY',):raise
            after=_same_order(order_path,identity)
            if after is False:return False
            if attempt==2:return False
            time.sleep(TRANSIENT_OBSERVATION_DELAYS[attempt])
            continue
        if not replayed:return False
        after=_same_order(order_path,identity)
        if after is False:return False
        if after is None:
            if attempt==2:return False
            time.sleep(TRANSIENT_OBSERVATION_DELAYS[attempt])
            continue
        return True
    return False


def activate(data_root=None):
    root,root_identity,root_anchor = _resolved_data_root(data_root)
    priority = _request_priority()
    if root_identity is None:
        root_identity=_initialize_data_root(root,root_anchor)
    root_stable = _same_data_root(root,root_identity)
    order_path = root/'order_lifecycle.sqlite3'
    intent_preceded = durable_halt = final_intent = False
    first_durable_halt = False
    intent_identity = final_intent_identity = None
    halt_result = order_identity = None
    try:
        if not root_stable:raise ValueError('DATA_ROOT_CHANGED')
        try:
            emergency_intent.persist(order_path)
            if not _same_data_root(root,root_identity):
                raise ValueError('DATA_ROOT_CHANGED')
            # ``persist`` deliberately has no success return value.  Observe
            # the latch itself before claiming that intake was fenced ahead
            # of the durable cancellation phase.  A silent/malformed helper
            # can never manufacture the ordering evidence required by
            # ``VERIFIED``.
            intent_preceded = _intent_present(
                emergency_intent.requested(order_path))
            if intent_preceded:intent_identity=_intent_identity(order_path)
            intent_preceded = intent_identity is not None
        finally:
            try:
                if _same_data_root(root,root_identity):
                    # Reset is intentionally a separate explicit workflow.
                    # If it removes or replaces the independently observed
                    # latch before this handoff, retain the authoritative
                    # SQLite halt attempt but never claim that intake stayed
                    # fenced ahead of it.
                    if not _same_intent(order_path,intent_identity):
                        intent_preceded = False
                    if not _same_data_root(root,root_identity):
                        intent_preceded = False
                        raise ValueError('DATA_ROOT_CHANGED')
                    halt_result = DurableOrderGateway(order_path).emergency_halt()
                    # The independent reset workflow may have cleared or
                    # replaced the exact latch after the pre-halt sample but
                    # before SQLite acquired its writer lock. The durable halt
                    # still stands; only the ordering claim is invalidated.
                    if not emergency_intent.same_canonical(
                            order_path,intent_identity):
                        intent_preceded = False
                    # The warm return is not durable evidence.  Reopen and
                    # replay the journal through a fresh gateway before any
                    # public result may claim cleanup was confirmed.
                    order_identity = _order_identity_bounded(order_path)
                    first_durable_halt = _halt_replayed_bounded(
                        order_path,halt_result,order_identity)
                    if not _same_data_root(root,root_identity):
                        first_durable_halt = False
                        raise ValueError('DATA_ROOT_CHANGED')
                else:raise ValueError('DATA_ROOT_CHANGED')
            finally:
                # Reassert after SQLite so a concurrently finishing explicit
                # reset cannot leave the standalone request without a latch.
                if _same_data_root(root,root_identity):
                    emergency_intent.persist(order_path)
                    if not _same_data_root(root,root_identity):
                        raise ValueError('DATA_ROOT_CHANGED')
                    final_intent = _intent_present(
                        emergency_intent.requested(order_path))
                    if final_intent:
                        final_intent_identity = _intent_identity(order_path)
                    final_intent = final_intent_identity is not None
                    # The first cold replay can become stale if the separate
                    # explicit reset workflow wins before this latch is
                    # reasserted while preserving the SQLite inode.  Sample
                    # the durable journal again after the final latch.  Reset,
                    # retry and a second halt mutation remain intentionally
                    # outside this emergency command.
                    if first_durable_halt:
                        durable_halt = _halt_replayed_bounded(
                            order_path,halt_result,order_identity)
    except Exception:
        # An emergency command must still return a conservative structured
        # result after an unforeseen ordinary storage/helper fault.  System
        # exits and interrupts are intentionally not swallowed here.  The
        # nested finally blocks above already attempted the independent latch,
        # durable halt and final latch before control reaches this boundary.
        if _same_data_root(root,root_identity):
            try:
                final_intent = _intent_present(
                    emergency_intent.requested(order_path))
                if final_intent:
                    final_intent_identity = _intent_identity(order_path)
                final_intent = final_intent_identity is not None
            except Exception:final_intent = False
        else:final_intent = False
    root_stable = _same_data_root(root,root_identity)
    # The final presence read is evidence only if that exact no-follow entry
    # survives until this last result sample.  A clear/replacement observed
    # here cannot leave a stale positive flag or promote ``VERIFIED``.  This
    # remains sampled evidence; a later explicit reset is still possible.
    final_intent = bool(root_stable and final_intent and
        _same_intent(order_path,final_intent_identity))
    # Bracket the last latch sample with the data-root identity.  A same-inode
    # latch moved into a replacement root during ``_same_intent`` must not keep
    # the earlier root sample authoritative for the public VERIFIED result.
    root_stable = bool(root_stable and
        _same_data_root(root,root_identity))
    final_intent = bool(root_stable and final_intent)
    # Retain durable evidence only while the public journal still names the
    # exact file cold-replayed above.  Bracket that read with the pinned root:
    # a root displaced during the journal sample keeps historical durable
    # evidence but cannot keep current latch/root authority.  This is bounded
    # read-only observation: no halt, reset or retry enters the cut path.
    if root_stable and durable_halt:
        journal_stable = _same_order(order_path,order_identity) is True
        root_stable = _same_data_root(root,root_identity)
        if root_stable:durable_halt = journal_stable
        else:final_intent = False
    verified = root_stable and intent_preceded and durable_halt and final_intent
    return dict(mode='NEXUS_LOCAL_PAPER_EMERGENCY_STOP',passed=verified,
        halted=final_intent or durable_halt,
        emergency_cut_state='VERIFIED' if verified else 'UNCONFIRMED',
        intent_preceded_durable_halt=intent_preceded,
        emergency_intent_present=final_intent,
        durable_order_halt_confirmed=durable_halt,
        emergency_priority_attempted=priority['attempted'],
        emergency_priority_confirmed=priority['confirmed'],
        emergency_priority_class=priority['priority_class'],
        data_root_path_pinned=root_stable,
        desktop_started=False,network_requested=False,credential_access_requested=False,
        broker_connected=False,live_orders_enabled=False,money_movement_enabled=False,
        reset_available=False,automatic_restart=False,
        scope='Local paper execution cut only. No broker, funding, cloud, live-order or reset authority.')


def _run_cli(operation):
    """Run one emergency operation behind the fixed public CLI boundary."""
    try:
        result=operation();print(json.dumps(result,sort_keys=True,indent=2))
        return 0 if result['passed'] else 2
    except BaseException as error:
        if not (isinstance(error,Exception) or
                contains_process_control(error)):
            raise
        print('NEXUS_EMERGENCY_STOP_FAILED')
        return 2


def main():
    return _run_cli(activate)


def cli_process_control_fixture():
    """Exercise fixed CLI failure mapping without performing an emergency cut."""
    from portable import desktop

    def failing(error):
        def operation():
            raise error
        return operation

    def fixed(boundary,error):
        output=io.StringIO()
        try:
            with contextlib.redirect_stdout(output):
                status=boundary(failing(error))
        except BaseException:
            return False
        return status==2 and output.getvalue()=='NEXUS_EMERGENCY_STOP_FAILED\n'

    def unrelated(boundary):
        error=GeneratorExit('private fixture generator exit')
        output=io.StringIO()
        try:
            with contextlib.redirect_stdout(output):
                boundary(failing(error))
        except GeneratorExit as observed:
            return observed is error and output.getvalue()==''
        except BaseException:
            return False
        return False

    emergency_group=False;launcher_group=False
    groups_supported=hasattr(builtins,'BaseExceptionGroup')
    if groups_supported:
        emergency_group=fixed(_run_cli,builtins.BaseExceptionGroup(
            'private fixture group',[RuntimeError('ordinary'),
            builtins.BaseExceptionGroup('nested',[SystemExit(0)])]))
        launcher_group=fixed(desktop._run_emergency_stop,
            builtins.BaseExceptionGroup('private fixture group',[
                RuntimeError('ordinary'),
                builtins.BaseExceptionGroup('nested',[KeyboardInterrupt()])]))
    checks=dict(
        emergency_cli_keyboard_interrupt_failed_closed=
            fixed(_run_cli,KeyboardInterrupt()),
        emergency_cli_system_exit_zero_failed_closed=
            fixed(_run_cli,SystemExit(0)),
        emergency_cli_system_exit_nonzero_failed_closed=
            fixed(_run_cli,SystemExit(7)),
        launcher_keyboard_interrupt_failed_closed=
            fixed(desktop._run_emergency_stop,KeyboardInterrupt()),
        launcher_system_exit_zero_failed_closed=
            fixed(desktop._run_emergency_stop,SystemExit(0)),
        launcher_system_exit_nonzero_failed_closed=
            fixed(desktop._run_emergency_stop,SystemExit(7)),
        launcher_import_failure_failed_closed=
            fixed(desktop._run_emergency_stop,
                ImportError('private fixture import failure')),
        process_control_group_boundary_safe=(not groups_supported or
            emergency_group and launcher_group),
        unrelated_base_exception_propagated=(
            unrelated(_run_cli) and unrelated(desktop._run_emergency_stop)))
    return dict(source='TEMPORARY_EMERGENCY_CLI_PROCESS_CONTROL_FIXTURE',
        passed=all(checks.values()),**checks,
        process_control_groups_supported=groups_supported,
        emergency_cli_process_control_group_failed_closed=emergency_group,
        launcher_process_control_group_failed_closed=launcher_group,
        **{flag:False for flag in CLI_PROCESS_CONTROL_AUTHORITY_FLAGS})


if __name__=='__main__':raise SystemExit(main())
