"""Failure-atomic acquisition for the four broker-paper owner locks."""
import builtins
import os

import pytest

import nexus.local_owner_scope as owner_scope
import nexus.alpaca_activity_sse_cursor_store as cursor_module
import nexus.paper_provider_post_budget as post_module
import nexus.paper_provider_read_budget as provider_read_module
import nexus.paper_read_pacing as account_read_module
from nexus.alpaca_activity_sse_cursor_store import ActivitySSECursorStore
from nexus.paper_provider_post_budget import PaperProviderPostBudget
from nexus.paper_provider_read_budget import PaperProviderReadBudget
from nexus.paper_read_pacing import PaperReadPacing


ACCOUNT = '01234567-89ab-cdef-0123-456789abcdef'
OWNER_MODULES = (post_module, provider_read_module, account_read_module,
    cursor_module)


def subjects(root):
    return (
        PaperProviderPostBudget(root / 'post.sqlite3'),
        PaperProviderReadBudget(root / 'provider-read.sqlite3'),
        PaperReadPacing(root / 'account-read.sqlite3', ACCOUNT),
        ActivitySSECursorStore(root / 'sse-cursor.sqlite3', ACCOUNT),
    )


@pytest.mark.parametrize('index', range(4))
def test_claim_published_then_interrupted_is_released(tmp_path, index):
    subject = subjects(tmp_path)[index]
    owner = subject.ownership()
    original_acquire = owner.process_owner.acquire
    raised = KeyboardInterrupt()

    def acquire_then_interrupt(claim_id=None):
        assert original_acquire(claim_id) is True
        raise raised

    owner.process_owner.acquire = acquire_then_interrupt
    try:
        with pytest.raises(BaseException) as observed:
            owner.__enter__()
        assert observed.value is raised
        assert owner.process_owner.key is None
        assert owner.fd is None
        assert not subject.path.exists()
    finally:
        if owner.process_owner.key is not None:
            owner.process_owner.release()
    with subject.ownership() as recovered:
        recovered.validate()


@pytest.mark.parametrize('index', range(4))
def test_busy_reentrant_enter_cannot_release_or_corrupt_active_attempt(
        tmp_path, monkeypatch, index):
    subject = subjects(tmp_path)[index]
    owner = subject.ownership()
    module = OWNER_MODULES[index]
    original_open = module.open_owner_file
    nested_denials = []

    def open_after_reentrant_denial(path):
        with pytest.raises(ValueError) as observed:
            owner.__enter__()
        nested_denials.append(str(observed.value))
        return original_open(path)

    monkeypatch.setattr(module, 'open_owner_file', open_after_reentrant_denial)
    with owner as acquired:
        acquired.validate()
        assert owner.process_owner.key is not None
    assert nested_denials and 'OWNER_BUSY_OR_UNAVAILABLE' in nested_denials[0]
    assert owner.process_owner.key is None and owner.fd is None


@pytest.mark.parametrize('index', range(4))
@pytest.mark.parametrize('cleanup_mode', ('release_after', 'close_before'))
@pytest.mark.parametrize('control_mode', ('bare', 'grouped'))
def test_post_lock_process_control_survives_attempt_all_cleanup(
        tmp_path, monkeypatch, index, cleanup_mode, control_mode):
    subject = subjects(tmp_path)[index]
    owner = subject.ownership()
    raised = KeyboardInterrupt()
    if control_mode == 'grouped' and not hasattr(
            builtins, 'BaseExceptionGroup'):
        pytest.skip('native exception groups require Python 3.11+')
    if control_mode == 'grouped':
        raised = builtins.BaseExceptionGroup('private acquisition group', [
            RuntimeError('private ordinary member'),
            builtins.BaseExceptionGroup('private nested', [SystemExit(0)])])
    cleanup_error = RuntimeError('private cleanup failure')
    original_close = owner_scope.os.close
    original_release = owner.process_owner.release
    captured = []
    events = []

    def fail_validation():
        captured.append(owner.fd)
        raise raised

    def close(descriptor):
        if captured and descriptor == captured[0]:
            events.append('close')
            if cleanup_mode == 'close_before':
                raise cleanup_error
        return original_close(descriptor)

    def release(expected_claim=None):
        events.append('release')
        original_release(expected_claim)
        if cleanup_mode == 'release_after':
            raise cleanup_error

    owner.validate = fail_validation
    owner.process_owner.release = release
    monkeypatch.setattr(owner_scope.os, 'close', close)
    try:
        with pytest.raises(BaseException) as observed:
            owner.__enter__()
        assert observed.value is raised
        assert raised.__cause__ is cleanup_error
        assert events == ['close', 'release']
        assert owner.fd is None and owner.directory_identity is None
        assert owner.entry_parent_identity is None
        assert owner.process_owner.key is None
        assert len(captured) == 1 and type(captured[0]) is int
        if cleanup_mode == 'release_after':
            with pytest.raises(OSError):
                os.fstat(captured[0])
        else:
            assert os.fstat(captured[0]).st_nlink == 1
    finally:
        monkeypatch.setattr(owner_scope.os, 'close', original_close)
        if captured and cleanup_mode == 'close_before':
            try:
                original_close(captured[0])
            except OSError:
                pass
        if owner.process_owner.key is not None:
            original_release()
    with subject.ownership() as recovered:
        recovered.validate()
