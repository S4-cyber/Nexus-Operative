"""POSIX mode-bit fences shared by broker-paper coordination locks."""
import os
from pathlib import Path
import stat
import threading

import pytest

import nexus.local_owner_scope as owner_scope
from nexus.alpaca_activity_sse_cursor_store import ActivitySSECursorStore
from nexus.paper_provider_post_budget import PaperProviderPostBudget
from nexus.paper_provider_read_budget import PaperProviderReadBudget
from nexus.paper_read_pacing import PaperReadPacing


ACCOUNT = '01234567-89ab-cdef-0123-456789abcdef'


def subjects(root):
    return (
        ('PAPER_PROVIDER_POST_BUDGET', PaperProviderPostBudget(root / 'post.sqlite3')),
        ('PAPER_PROVIDER_READ_BUDGET', PaperProviderReadBudget(root / 'provider-read.sqlite3')),
        ('PAPER_READ_PACING', PaperReadPacing(root / 'account-read.sqlite3', ACCOUNT)),
        ('ALPACA_ACTIVITY_SSE_CURSOR_STORE',
            ActivitySSECursorStore(root / 'sse-cursor.sqlite3', ACCOUNT)),
    )


def test_failed_owner_resource_cleanup_is_ordered_and_attempts_every_action(
        monkeypatch):
    events = []
    close_error = OSError('private close failure')
    release_error = RuntimeError('private release failure')

    class Claim:
        def release(self):
            events.append('release')
            raise release_error

    def close(descriptor):
        assert descriptor == 91
        events.append('close')
        raise close_error

    monkeypatch.setattr(owner_scope.os, 'close', close)
    observed = owner_scope.close_owner_resources(91, Claim())
    assert observed is close_error
    assert events == ['close', 'release']


def test_failed_owner_resource_cleanup_returns_release_failure_after_close(
        monkeypatch):
    events = []
    release_error = RuntimeError('private release failure')

    class Claim:
        def release(self):
            events.append('release')
            raise release_error

    monkeypatch.setattr(owner_scope.os, 'close',
        lambda descriptor: events.append(('close', descriptor)))
    observed = owner_scope.close_owner_resources(92, Claim())
    assert observed is release_error
    assert events == [('close', 92), 'release']


def test_interrupted_partial_claim_cannot_release_another_attempt(tmp_path):
    path = tmp_path / 'shared.owner.lock'
    interrupted = owner_scope.ProcessOwnerClaim(path)
    winner = owner_scope.ProcessOwnerClaim(path)
    contender = owner_scope.ProcessOwnerClaim(path)
    interrupted_attempt = object()
    winner_attempt = object()
    key = (os.getpid(), os.path.normcase(str(path.resolve())))

    # Model interruption after attempt-local state publication but before the
    # shared registry write. A different claim can then legitimately win.
    interrupted.key = key
    interrupted.claim_id = interrupted_attempt
    assert winner.acquire(winner_attempt) is True
    assert interrupted.release(interrupted_attempt) is True
    assert contender.acquire(object()) is False
    assert winner.release(winner_attempt) is True
    assert contender.acquire(object()) is True
    contender.release()


@pytest.mark.skipif(os.name == 'nt',
    reason='POSIX mode bits are not Windows ACL evidence')
@pytest.mark.parametrize('index', range(4))
def test_created_broker_owner_lock_is_private(tmp_path, index):
    prefix, subject = subjects(tmp_path)[index]
    with subject.ownership() as owner:
        assert stat.S_IMODE(owner.path.stat().st_mode) == 0o600
        assert owner.path.stat().st_uid == os.geteuid()
        assert owner.path.parent.stat().st_uid == os.geteuid()
    assert prefix


@pytest.mark.parametrize('index', range(4))
def test_created_broker_owner_marker_is_synced_before_use(
        tmp_path, monkeypatch, index):
    _, subject = subjects(tmp_path)[index]
    original = owner_scope.os.fsync
    synced = []

    def fsync(descriptor):
        synced.append('directory' if stat.S_ISDIR(
            os.fstat(descriptor).st_mode) else 'file')
        return original(descriptor)

    monkeypatch.setattr(owner_scope.os, 'fsync', fsync)
    with subject.ownership() as owner:
        owner.validate()
    assert synced == (['file'] if os.name == 'nt' else
        ['file', 'directory', 'directory'])


@pytest.mark.parametrize('index', range(4))
def test_created_broker_owner_rejects_file_sync_uncertainty(
        tmp_path, monkeypatch, index):
    prefix, subject = subjects(tmp_path)[index]
    original = owner_scope.os.fsync
    failed = False

    def fsync(descriptor):
        nonlocal failed
        if not failed and stat.S_ISREG(os.fstat(descriptor).st_mode):
            failed = True
            raise OSError('injected owner-marker flush failure')
        return original(descriptor)

    monkeypatch.setattr(owner_scope.os, 'fsync', fsync)
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_INVALID$'):
        with subject.ownership():
            pass
    assert failed


@pytest.mark.skipif(os.name == 'nt',
    reason='Python exposes no portable Windows directory fsync')
def test_created_broker_owner_rejects_parent_sync_uncertainty(
        tmp_path, monkeypatch):
    prefix, subject = subjects(tmp_path)[0]
    original = owner_scope.os.fsync
    failed = False

    def fsync(descriptor):
        nonlocal failed
        if not failed and stat.S_ISDIR(os.fstat(descriptor).st_mode):
            failed = True
            raise OSError('injected owner-directory flush failure')
        return original(descriptor)

    monkeypatch.setattr(owner_scope.os, 'fsync', fsync)
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_INVALID$'):
        with subject.ownership():
            pass
    assert failed


@pytest.mark.skipif(os.name == 'nt',
    reason='Python exposes no portable Windows directory fsync')
def test_created_broker_owner_rejects_parent_entry_sync_uncertainty(
        tmp_path, monkeypatch):
    prefix, subject = subjects(tmp_path)[0]
    original = owner_scope.os.fsync
    directory_syncs = 0

    def fsync(descriptor):
        nonlocal directory_syncs
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            directory_syncs += 1
            if directory_syncs == 2:
                raise OSError('injected owner-directory-entry flush failure')
        return original(descriptor)

    monkeypatch.setattr(owner_scope.os, 'fsync', fsync)
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_INVALID$'):
        with subject.ownership():
            pass
    assert directory_syncs == 2


@pytest.mark.skipif(os.name == 'nt',
    reason='Python exposes no portable Windows directory fsync')
def test_created_broker_owner_binds_parent_sync_descriptor(
        tmp_path, monkeypatch):
    prefix, subject = subjects(tmp_path)[0]
    foreign = tmp_path / 'foreign-owner-root'
    foreign.mkdir()
    original_open = owner_scope.os.open
    original_fsync = owner_scope.os.fsync
    substituted = False
    directory_syncs = 0

    def open_file(path, flags, *args, **kwargs):
        nonlocal substituted
        if (not substituted and
                path == subject.path.parent and
                flags & getattr(os, 'O_DIRECTORY', 0) and
                kwargs.get('dir_fd') is None):
            substituted = True
            return original_open(foreign, flags, *args, **kwargs)
        return original_open(path, flags, *args, **kwargs)

    def fsync(descriptor):
        nonlocal directory_syncs
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            directory_syncs += 1
        return original_fsync(descriptor)

    monkeypatch.setattr(owner_scope.os, 'open', open_file)
    monkeypatch.setattr(owner_scope.os, 'fsync', fsync)
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_INVALID$'):
        with subject.ownership():
            pass
    assert substituted and directory_syncs == 0


@pytest.mark.skipif(os.name == 'nt',
    reason='Python exposes no portable Windows directory fsync')
def test_created_broker_owner_binds_parent_entry_sync_descriptor(
        tmp_path, monkeypatch):
    prefix, subject = subjects(tmp_path)[0]
    foreign = tmp_path / 'foreign-entry-parent'
    foreign.mkdir()
    original_open = owner_scope.os.open
    original_fsync = owner_scope.os.fsync
    directory_opens = 0
    directory_syncs = 0

    def open_file(path, flags, *args, **kwargs):
        nonlocal directory_opens
        if (path in (subject.path.parent, subject.path.parent.parent) and
                flags & getattr(os, 'O_DIRECTORY', 0) and
                kwargs.get('dir_fd') is None):
            directory_opens += 1
            if path == subject.path.parent.parent:
                return original_open(foreign, flags, *args, **kwargs)
        return original_open(path, flags, *args, **kwargs)

    def fsync(descriptor):
        nonlocal directory_syncs
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            directory_syncs += 1
        return original_fsync(descriptor)

    monkeypatch.setattr(owner_scope.os, 'open', open_file)
    monkeypatch.setattr(owner_scope.os, 'fsync', fsync)
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_INVALID$'):
        with subject.ownership():
            pass
    assert directory_opens == 2 and directory_syncs == 1


@pytest.mark.parametrize('index', range(4))
def test_inherited_broker_owner_repeats_durability_barrier(
        tmp_path, monkeypatch, index):
    _, subject = subjects(tmp_path)[index]
    lock = subject.path.resolve().with_name(subject.path.name + '.owner.lock')
    lock.write_bytes(b'0')
    original = owner_scope.os.fsync
    synced = []

    def fsync(descriptor):
        synced.append('directory' if stat.S_ISDIR(
            os.fstat(descriptor).st_mode) else 'file')
        return original(descriptor)

    monkeypatch.setattr(owner_scope.os, 'fsync', fsync)
    with subject.ownership() as owner:
        owner.validate()
    assert synced == (['file'] if os.name == 'nt' else
        ['file', 'directory', 'directory'])


@pytest.mark.skipif(os.name == 'nt',
    reason='POSIX mode bits are not Windows ACL evidence')
@pytest.mark.parametrize('index', range(4))
def test_inherited_broker_owner_lock_rejects_foreign_write_without_repair(
        tmp_path, index):
    prefix, subject = subjects(tmp_path)[index]
    lock = subject.path.resolve().with_name(subject.path.name + '.owner.lock')
    lock.write_bytes(b'0')
    lock.chmod(0o660)
    before = lock.read_bytes()
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_INVALID$'):
        with subject.ownership():
            pass
    assert lock.read_bytes() == before
    assert stat.S_IMODE(lock.stat().st_mode) == 0o660


@pytest.mark.skipif(os.name == 'nt',
    reason='POSIX mode bits are not Windows ACL evidence')
@pytest.mark.parametrize('index', range(4))
def test_active_broker_owner_detects_posix_mode_drift(tmp_path, index):
    prefix, subject = subjects(tmp_path)[index]
    owner = subject.ownership()
    owner.__enter__()
    owner.path.chmod(0o660)
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_CHANGED$'):
        owner.validate()
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_CHANGED$'):
        owner.__exit__(None, None, None)
    assert owner.fd is None


@pytest.mark.skipif(os.name == 'nt',
    reason='POSIX mode bits are not Windows ACL evidence')
@pytest.mark.parametrize('index', range(4))
def test_broker_owner_rejects_writable_exact_directory_without_repair(
        tmp_path, index):
    root = tmp_path / 'shared'
    root.mkdir()
    root.chmod(0o770)
    prefix, subject = subjects(root)[index]
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_INVALID$'):
        with subject.ownership():
            pass
    assert stat.S_IMODE(root.stat().st_mode) == 0o770
    assert not subject.path.resolve().with_name(
        subject.path.name + '.owner.lock').exists()


@pytest.mark.parametrize('index', range(4))
def test_inherited_broker_owner_rejects_corrupt_marker_without_repair(
        tmp_path, index):
    prefix, subject = subjects(tmp_path)[index]
    lock = subject.path.resolve().with_name(subject.path.name + '.owner.lock')
    lock.write_bytes(b'1')
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_INVALID$'):
        with subject.ownership():
            pass
    assert lock.read_bytes() == b'1'


@pytest.mark.parametrize('index', range(4))
def test_inherited_empty_broker_owner_is_not_initialized(
        tmp_path, index):
    prefix, subject = subjects(tmp_path)[index]
    lock = subject.path.resolve().with_name(subject.path.name + '.owner.lock')
    lock.touch()
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_INVALID$'):
        with subject.ownership():
            pass
    assert lock.read_bytes() == b''


@pytest.mark.skipif(os.name == 'nt',
    reason='POSIX hard-link scope is not Windows ACL evidence')
@pytest.mark.parametrize('index', range(4))
def test_inherited_multilink_broker_owner_is_not_initialized(
        tmp_path, index):
    prefix, subject = subjects(tmp_path)[index]
    lock = subject.path.resolve().with_name(subject.path.name + '.owner.lock')
    lock.touch()
    alias = tmp_path / f'owner-alias-{index}.lock'
    os.link(lock, alias)
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_INVALID$'):
        with subject.ownership():
            pass
    assert lock.read_bytes() == alias.read_bytes() == b''
    assert lock.stat().st_nlink == 2


@pytest.mark.parametrize('index', range(4))
def test_inherited_valid_broker_owner_remains_usable(
        tmp_path, index):
    _, subject = subjects(tmp_path)[index]
    lock = subject.path.resolve().with_name(subject.path.name + '.owner.lock')
    lock.write_bytes(b'0')
    with subject.ownership() as owner:
        owner.validate()
    assert lock.read_bytes() == b'0'


@pytest.mark.skipif(not hasattr(os, 'pread'),
    reason='platform requires serialized marker-read fallback')
@pytest.mark.parametrize('index', range(4))
def test_concurrent_broker_owner_validation_never_touches_shared_marker_offset(
        tmp_path, monkeypatch, index):
    _, subject = subjects(tmp_path)[index]
    owner = subject.ownership()
    owner.__enter__()
    start = threading.Barrier(2)
    errors = []

    def shared_offset_used(*_args):
        raise AssertionError('validation used the shared descriptor offset')

    monkeypatch.setattr(owner_scope.os, 'lseek', shared_offset_used)
    monkeypatch.setattr(owner_scope.os, 'read', shared_offset_used)

    def validate():
        start.wait(timeout=2)
        try:
            owner.validate()
        except BaseException as error:
            errors.append(error)

    workers = [threading.Thread(target=validate) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=3)

    assert not any(worker.is_alive() for worker in workers)
    assert errors == []
    assert owner.path.read_bytes() == b'0'
    owner.__exit__(None, None, None)


@pytest.mark.parametrize('index', range(4))
def test_broker_owner_offset_marker_fallback_serializes_complete_transaction(
        tmp_path, monkeypatch, index):
    _, subject = subjects(tmp_path)[index]
    owner = subject.ownership()
    owner.__enter__()
    gate = threading.Lock()
    counts = dict(enters=0, active=0, maximum=0)
    events = []

    class Guard:
        def __enter__(self):
            gate.acquire()
            counts['enters'] += 1
            counts['active'] += 1
            counts['maximum'] = max(counts['maximum'], counts['active'])

        def __exit__(self, *_args):
            counts['active'] -= 1
            gate.release()

    monkeypatch.setattr(owner_scope, '_POSITIONAL_READ', None, raising=False)
    monkeypatch.setattr(owner_scope, '_MARKER_CONTENT_LOCK', Guard(),
        raising=False)

    def seek(*_args):
        assert counts['active'] == 1
        events.append((threading.get_ident(), 'seek'))
        return 0

    def read(*_args):
        assert counts['active'] == 1
        events.append((threading.get_ident(), 'read'))
        return b'0'

    monkeypatch.setattr(owner_scope.os, 'lseek', seek)
    monkeypatch.setattr(owner_scope.os, 'read', read)
    start = threading.Barrier(2)
    errors = []

    def validate():
        start.wait(timeout=2)
        try:
            owner.validate()
        except BaseException as error:
            errors.append(error)

    workers = [threading.Thread(target=validate) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=3)

    assert not any(worker.is_alive() for worker in workers)
    assert errors == []
    assert counts == dict(enters=2, active=0, maximum=1)
    assert [event for _, event in events] == ['seek', 'read', 'seek'] * 2
    assert events[0][0] == events[1][0] == events[2][0]
    assert events[3][0] == events[4][0] == events[5][0]
    owner.__exit__(None, None, None)


@pytest.mark.parametrize('index', range(4))
def test_active_broker_owner_blocks_same_process_before_second_open(
        tmp_path, index):
    prefix, subject = subjects(tmp_path)[index]
    contender = subject.ownership()
    with subject.ownership():
        with pytest.raises(ValueError,
                match=f'^{prefix}_OWNER_BUSY_OR_UNAVAILABLE$'):
            contender.__enter__()
        assert contender.fd is None and contender.process_owner.key is None
    with contender:
        contender.validate()


@pytest.mark.parametrize('index', range(4))
def test_active_broker_owner_detects_same_inode_marker_corruption(
        tmp_path, index):
    prefix, subject = subjects(tmp_path)[index]
    owner = subject.ownership()
    owner.__enter__()
    if os.name == 'nt':
        os.lseek(owner.fd, 0, os.SEEK_SET)
        assert os.write(owner.fd, b'1') == 1
        os.fsync(owner.fd)
    else:
        owner.path.write_bytes(b'1')
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_CHANGED$'):
        owner.validate()
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_CHANGED$'):
        owner.__exit__(None, None, None)
    assert owner.fd is None and owner.path.read_bytes() == b'1'


@pytest.mark.parametrize('index', range(4))
def test_active_broker_owner_detects_exact_directory_replacement(
        tmp_path, index):
    root = tmp_path / 'owner-root'
    root.mkdir()
    prefix, subject = subjects(root)[index]
    owner = subject.ownership()
    owner.__enter__()
    if os.name == 'nt':
        owner.directory_identity = (-1, -1)
    else:
        retired = tmp_path / 'retired-owner-root'
        os.replace(root, retired)
        root.mkdir()
        os.replace(retired / owner.path.name, root / owner.path.name)
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_CHANGED$'):
        owner.validate()
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_CHANGED$'):
        owner.__exit__(None, None, None)
    assert (owner.fd is None and owner.directory_identity is None and
        owner.entry_parent_identity is None)


@pytest.mark.skipif(os.name == 'nt',
    reason='Windows does not portably rename an opened owner hierarchy')
def test_broker_owner_rejects_parent_entry_replacement_before_prepare(
        tmp_path):
    entry_parent = tmp_path / 'entry-parent'
    owner_directory = entry_parent / 'owner-directory'
    owner_directory.mkdir(parents=True)
    path = owner_directory / 'owner.lock'
    directory_identity = owner_scope.owner_directory_identity(owner_directory)
    entry_parent_identity = owner_scope.owner_entry_parent_identity(
        entry_parent)
    descriptor, created = owner_scope.open_owner_file(path)
    retired = tmp_path / 'retired-entry-parent'
    os.replace(entry_parent, retired)
    entry_parent.mkdir()
    os.replace(retired / owner_directory.name, owner_directory)
    try:
        assert not owner_scope.prepare_owner_file(path, descriptor, created,
            directory_identity, entry_parent_identity)
    finally:
        os.close(descriptor)
    assert path.read_bytes() == b''


@pytest.mark.parametrize('index', range(4))
def test_active_broker_owner_detects_parent_entry_replacement(
        tmp_path, index):
    entry_parent = tmp_path / 'entry-parent'
    owner_directory = entry_parent / 'owner-directory'
    owner_directory.mkdir(parents=True)
    prefix, subject = subjects(owner_directory)[index]
    owner = subject.ownership()
    owner.__enter__()
    if os.name == 'nt':
        owner.entry_parent_identity = (-1, -1)
    else:
        retired = tmp_path / 'retired-entry-parent'
        os.replace(entry_parent, retired)
        entry_parent.mkdir()
        os.replace(retired / owner_directory.name, owner_directory)
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_CHANGED$'):
        owner.validate()
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_CHANGED$'):
        owner.__exit__(None, None, None)
    assert (owner.fd is None and owner.directory_identity is None and
        owner.entry_parent_identity is None)


@pytest.mark.skipif(os.name == 'nt',
    reason='Windows does not portably rename an opened owner hierarchy')
def test_broker_owner_rejects_ancestor_replacement_before_prepare(tmp_path):
    scope_root = tmp_path / 'scope-root'
    entry_parent = scope_root / 'entry-parent'
    owner_directory = entry_parent / 'owner-directory'
    owner_directory.mkdir(parents=True)
    path = owner_directory / 'owner.lock'
    directory_identity = owner_scope.owner_directory_identity(owner_directory)
    entry_parent_identity = owner_scope.owner_entry_parent_identity(
        entry_parent)
    descriptor, created = owner_scope.open_owner_file(path)
    retired = tmp_path / 'retired-scope-root'
    os.replace(scope_root, retired)
    scope_root.mkdir()
    os.replace(retired / entry_parent.name, entry_parent)
    try:
        assert not owner_scope.prepare_owner_file(path, descriptor, created,
            directory_identity, entry_parent_identity)
    finally:
        os.close(descriptor)
    assert path.read_bytes() == b''


def test_relative_owner_entry_chain_reaches_filesystem_root(tmp_path,
        monkeypatch):
    entry_parent = tmp_path / 'scope-root' / 'entry-parent'
    entry_parent.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    identity = owner_scope.owner_entry_parent_identity(
        Path('scope-root') / 'entry-parent')
    root_info = Path(tmp_path.anchor).lstat()
    assert identity[-1] == (root_info.st_dev, root_info.st_ino)


@pytest.mark.skipif(os.name == 'nt',
    reason='POSIX descriptor-relative no-follow traversal')
def test_owner_entry_chain_rejects_stable_symlink_component(tmp_path):
    target = tmp_path / 'target'
    entry_parent = target / 'entry-parent'
    entry_parent.mkdir(parents=True)
    published = tmp_path / 'published'
    published.symlink_to(target, target_is_directory=True)
    requested = published / entry_parent.name
    assert owner_scope.owner_entry_parent_identity(requested) is None


@pytest.mark.skipif(os.name == 'nt',
    reason='POSIX descriptor-relative no-follow traversal')
def test_owner_entry_chain_keeps_one_topology_during_path_replacement(
        tmp_path, monkeypatch):
    published = tmp_path / 'published'
    entry_parent = published / 'entry-parent'
    entry_parent.mkdir(parents=True)
    replacement = tmp_path / 'replacement'
    (replacement / entry_parent.name).mkdir(parents=True)
    displaced = tmp_path / 'displaced'
    published_info = published.stat()
    entry_info = entry_parent.stat()
    original_open = owner_scope.os.open
    published_fd = None
    swapped = False

    def replace_between_components(path, flags, *args, **kwargs):
        nonlocal published_fd, swapped
        if (not swapped and path == entry_parent.name and
                kwargs.get('dir_fd') == published_fd):
            published.rename(displaced)
            published.symlink_to(replacement, target_is_directory=True)
            swapped = True
        descriptor = original_open(path, flags, *args, **kwargs)
        if path == published.name:
            published_fd = descriptor
        return descriptor

    monkeypatch.setattr(owner_scope.os, 'open', replace_between_components)
    identity = owner_scope.owner_entry_parent_identity(entry_parent)
    assert swapped is True
    assert identity[:2] == ((entry_info.st_dev, entry_info.st_ino),
        (published_info.st_dev, published_info.st_ino))
    assert owner_scope.owner_entry_parent_identity(entry_parent) is None


@pytest.mark.skipif(os.name == 'nt',
    reason='POSIX descriptor-relative no-follow traversal')
def test_owner_entry_chain_closes_invalid_child_descriptor_once(
        tmp_path, monkeypatch):
    entry_parent = tmp_path / 'scope-root' / 'entry-parent'
    entry_parent.mkdir(parents=True)
    original_open = owner_scope.os.open
    original_fstat = owner_scope.os.fstat
    original_close = owner_scope.os.close
    leaf_fd = None
    close_calls = 0

    def record_open(path, flags, *args, **kwargs):
        nonlocal leaf_fd
        descriptor = original_open(path, flags, *args, **kwargs)
        if path == entry_parent.name:
            leaf_fd = descriptor
        return descriptor

    def reject_leaf(descriptor):
        if descriptor == leaf_fd:
            return type('NotDirectory', (), {'st_mode': stat.S_IFREG})()
        return original_fstat(descriptor)

    def fail_after_close(descriptor):
        nonlocal close_calls
        if descriptor == leaf_fd:
            close_calls += 1
            if close_calls == 1:
                original_close(descriptor)
            raise OSError('ambiguous close result')
        original_close(descriptor)

    monkeypatch.setattr(owner_scope.os, 'open', record_open)
    monkeypatch.setattr(owner_scope.os, 'fstat', reject_leaf)
    monkeypatch.setattr(owner_scope.os, 'close', fail_after_close)
    assert owner_scope.owner_entry_parent_identity(entry_parent) is None
    assert close_calls == 1


@pytest.mark.skipif(os.name == 'nt',
    reason='POSIX descriptor-relative no-follow traversal')
def test_owner_entry_chain_rejects_final_descriptor_close_uncertainty(
        tmp_path, monkeypatch):
    entry_parent = tmp_path / 'scope-root' / 'entry-parent'
    entry_parent.mkdir(parents=True)
    original_open = owner_scope.os.open
    original_close = owner_scope.os.close
    leaf_fd = None
    close_calls = 0

    def record_open(path, flags, *args, **kwargs):
        nonlocal leaf_fd
        descriptor = original_open(path, flags, *args, **kwargs)
        if path == entry_parent.name:
            leaf_fd = descriptor
        return descriptor

    def fail_after_close(descriptor):
        nonlocal close_calls
        original_close(descriptor)
        if descriptor == leaf_fd:
            close_calls += 1
            raise OSError('ambiguous final close result')

    monkeypatch.setattr(owner_scope.os, 'open', record_open)
    monkeypatch.setattr(owner_scope.os, 'close', fail_after_close)
    assert owner_scope.owner_entry_parent_identity(entry_parent) is None
    assert close_calls == 1


@pytest.mark.parametrize('index', range(4))
def test_active_broker_owner_detects_ancestor_replacement(tmp_path, index):
    scope_root = tmp_path / 'scope-root'
    entry_parent = scope_root / 'entry-parent'
    owner_directory = entry_parent / 'owner-directory'
    owner_directory.mkdir(parents=True)
    prefix, subject = subjects(owner_directory)[index]
    owner = subject.ownership()
    owner.__enter__()
    if os.name == 'nt':
        owner.entry_parent_identity = ((-1, -1),)
    else:
        retired = tmp_path / 'retired-scope-root'
        os.replace(scope_root, retired)
        scope_root.mkdir()
        os.replace(retired / entry_parent.name, entry_parent)
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_CHANGED$'):
        owner.validate()
    with pytest.raises(ValueError, match=f'^{prefix}_OWNER_FILE_CHANGED$'):
        owner.__exit__(None, None, None)
    assert (owner.fd is None and owner.directory_identity is None and
        owner.entry_parent_identity is None)
