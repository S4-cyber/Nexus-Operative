"""Disposable evidence for failure-atomic broker-paper owner acquisition.

The fixture opens only temporary local owner files.  It does not access a
provider, credentials, retained market evidence, or an account.
"""
import builtins
import os
from pathlib import Path
import tempfile

from nexus.alpaca_activity_sse_cursor_store import ActivitySSECursorStore
from nexus.paper_provider_post_budget import PaperProviderPostBudget
from nexus.paper_provider_read_budget import PaperProviderReadBudget
from nexus.paper_read_pacing import PaperReadPacing


SOURCE = 'TEMPORARY_OWNER_ACQUISITION_CLEANUP_FIXTURE'
ACCOUNT = '01234567-89ab-cdef-0123-456789abcdef'
OWNER_NAMES = ('provider_post', 'provider_read', 'account_read',
    'activity_sse_cursor')
CHECKS = tuple(
    field
    for name in OWNER_NAMES
    for field in (
        name + '_claim_interrupt_released',
        name + '_cleanup_process_control_preserved',
        name + '_descriptor_closed_before_release'))
FLAGS = ('actual_provider_access', 'actual_vault_access',
    'credential_access_requested', 'broker_connected', 'ready_for_routing',
    'live_orders_enabled', 'money_movement_enabled', 'release_approved')
PUBLIC_FIXTURE_KEYS = frozenset(('source', 'passed',
    'process_control_groups_supported',
    'nested_process_control_cleanup_preserved', *CHECKS, *FLAGS))


def _subjects(root):
    return (
        PaperProviderPostBudget(root / 'post.sqlite3'),
        PaperProviderReadBudget(root / 'provider-read.sqlite3'),
        PaperReadPacing(root / 'account-read.sqlite3', ACCOUNT),
        ActivitySSECursorStore(root / 'sse-cursor.sqlite3', ACCOUNT),
    )


def _fresh_reacquisition(subject):
    try:
        with subject.ownership() as recovered:
            recovered.validate()
    except BaseException:
        return False
    return True


def _claim_interruption_released(subject):
    owner = subject.ownership()
    original_acquire = owner.process_owner.acquire
    raised = KeyboardInterrupt()

    def acquire_then_interrupt(claim_id=None):
        if original_acquire(claim_id) is not True:
            raise RuntimeError('OWNER_ACQUISITION_FIXTURE_PRECONDITION')
        raise raised

    owner.process_owner.acquire = acquire_then_interrupt
    observed = None
    try:
        owner.__enter__()
    except BaseException as error:
        observed = error
    production_clean = (observed is raised and
        owner.process_owner.key is None and owner.fd is None and
        not subject.path.exists())
    recovered = _fresh_reacquisition(subject)
    if owner.process_owner.key is not None:
        owner.process_owner.release()
    return production_clean and recovered


def _cleanup_process_control_preserved(subject, grouped):
    owner = subject.ownership()
    if grouped:
        raised = builtins.BaseExceptionGroup('owner acquisition fixture', [
            RuntimeError('ordinary fixture member'),
            builtins.BaseExceptionGroup('nested fixture member', [
                SystemExit(0)])])
    else:
        raised = SystemExit(0)
    cleanup_error = RuntimeError('owner acquisition cleanup fixture')
    original_release = owner.process_owner.release
    captured = []
    captured_info = []
    closed_before_release = []

    def fail_validation():
        captured.append(owner.fd)
        captured_info.append(os.fstat(owner.fd))
        raise raised

    def release_after_close(expected_claim=None):
        closed = False
        if captured and type(captured[0]) is int:
            try:
                current = os.fstat(captured[0])
            except OSError:
                closed = True
            else:
                closed = not os.path.samestat(captured_info[0], current)
        closed_before_release.append(closed)
        original_release(expected_claim)
        raise cleanup_error

    owner.validate = fail_validation
    owner.process_owner.release = release_after_close
    observed = None
    try:
        owner.__enter__()
    except BaseException as error:
        observed = error
    production_clean = (owner.fd is None and
        owner.process_owner.key is None)
    preserved = (observed is raised and raised.__cause__ is cleanup_error and
        production_clean and
        len(captured) == 1 and type(captured[0]) is int)
    recovered = _fresh_reacquisition(subject)
    if owner.process_owner.key is not None:
        original_release()
    return (preserved and closed_before_release == [True] and recovered,
        closed_before_release == [True])


def fixture_report():
    """Exercise all four owner types using only disposable local files."""
    supported = hasattr(builtins, 'BaseExceptionGroup')
    checks = {}
    grouped_results = []
    with tempfile.TemporaryDirectory(
            prefix='nexus-owner-acquisition-evidence-') as directory:
        for name, subject in zip(OWNER_NAMES, _subjects(Path(directory))):
            checks[name + '_claim_interrupt_released'] = \
                _claim_interruption_released(subject)
            bare_preserved, bare_ordered = \
                _cleanup_process_control_preserved(subject, False)
            grouped_preserved = grouped_ordered = True
            if supported:
                grouped_preserved, grouped_ordered = \
                    _cleanup_process_control_preserved(subject, True)
                grouped_results.append(grouped_preserved)
            checks[name + '_cleanup_process_control_preserved'] = (
                bare_preserved and grouped_preserved)
            checks[name + '_descriptor_closed_before_release'] = (
                bare_ordered and grouped_ordered)
    return dict(source=SOURCE, passed=all(checks.values()),
        process_control_groups_supported=supported,
        nested_process_control_cleanup_preserved=(
            supported and all(grouped_results)),
        **checks,
        **{name: False for name in FLAGS})
