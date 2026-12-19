"""Small POSIX mode-bit fence for cooperating local owner-lock files.

This is deliberately not an ACL, administrator, sandbox, or distributed
ownership boundary.  Windows callers retain their existing OS-lock behavior;
POSIX mode bits must not be presented as Windows ACL evidence.
"""
import os
from pathlib import Path
import stat
import threading


_PROCESS_OWNER_GUARD = threading.Lock()
_PROCESS_OWNER_KEYS = {}
_MARKER_CONTENT_LOCK = threading.Lock()
_POSITIONAL_READ = getattr(os, 'pread', None)


class ProcessOwnerClaim:
    """Process-local companion to an OS lock.

    Windows byte-range locks may allow or reject a second handle in the same
    process before the caller reaches the lock operation.  Claiming the exact
    normalized path first gives every cooperating in-process caller one
    deterministic busy boundary while the OS lock remains authoritative
    across processes and process death.
    """

    def __init__(self, path):
        self.path = Path(path).resolve()
        self.key = None
        self.claim_id = None

    def acquire(self, claim_id=None):
        key = (os.getpid(), os.path.normcase(str(self.path)))
        claim_id = self if claim_id is None else claim_id
        with _PROCESS_OWNER_GUARD:
            if self.key is not None or key in _PROCESS_OWNER_KEYS:
                return False
            # Bind an attempt-local identity before publication so an
            # interrupted caller can discard only its own claim. This also
            # prevents a busy concurrent call on the same claim object from
            # releasing the winner's in-flight claim.
            self.claim_id = claim_id
            self.key = key
            _PROCESS_OWNER_KEYS[key] = (self, claim_id)
        return True

    def release(self, expected_claim=None):
        with _PROCESS_OWNER_GUARD:
            if (expected_claim is not None and
                    self.claim_id is not expected_claim):
                return False
            key = self.key
            if key is None:
                self.claim_id = None
                return False
            # Another claim object can publish the same normalized path if an
            # interruption landed before this attempt reached the registry.
            # Never discard a registry entry owned by a different attempt.
            registered = _PROCESS_OWNER_KEYS.get(key)
            if (registered is not None and registered[0] is self and
                    registered[1] is self.claim_id):
                del _PROCESS_OWNER_KEYS[key]
            self.key = None
            self.claim_id = None
        return True


def close_owner_resources(descriptor, process_owner, expected_claim=None):
    """Attempt one descriptor close then one process-claim release.

    Return the first cleanup failure so the acquisition boundary can apply its
    exception-precedence policy. Neither action is retried because an error can
    occur after the resource was already released.
    """
    cleanup_error = None
    try:
        try:
            if descriptor is not None:
                os.close(descriptor)
        except BaseException as error:
            cleanup_error = error
    finally:
        try:
            if expected_claim is None:
                process_owner.release()
            else:
                process_owner.release(expected_claim)
        except BaseException as error:
            if cleanup_error is None:
                cleanup_error = error
    return cleanup_error


def posix_owner_file_safe(info):
    """Return whether one opened/current lock file has a safe POSIX scope."""
    if os.name == 'nt':
        return True
    mode = stat.S_IMODE(info.st_mode)
    return (info.st_uid == os.geteuid() and mode & 0o600 == 0o600 and
        mode & 0o022 == 0)


def posix_owner_directory_safe(info):
    """Return whether the exact lock directory resists peer-account writes."""
    if os.name == 'nt':
        return True
    mode = stat.S_IMODE(info.st_mode)
    return (stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and
        mode & 0o022 == 0)


def owner_directory_identity(path):
    """Return one safe exact-directory identity, or ``None`` on disagreement."""
    try:
        info = path.stat()
    except OSError:
        return None
    if not posix_owner_directory_safe(info):
        return None
    return info.st_dev, info.st_ino


def owner_directory_matches(path, identity):
    """Recheck a previously sampled exact-directory identity and mode scope."""
    return identity is not None and owner_directory_identity(path) == identity


def _posix_owner_entry_parent_identity(path):
    """Walk one directory chain from root with held no-follow descriptors."""
    nofollow = getattr(os, 'O_NOFOLLOW', 0)
    directory = getattr(os, 'O_DIRECTORY', 0)
    if not nofollow or not directory:
        return None
    flags = (os.O_RDONLY | directory | nofollow |
        getattr(os, 'O_CLOEXEC', 0))
    absolute = Path(os.path.abspath(os.fspath(path)))
    parts = absolute.parts
    if not parts or not absolute.anchor:
        return None
    descriptors = []
    chain = []
    seen = set()
    result = None
    cleanup_failed = False
    try:
        descriptors.append(os.open(absolute.anchor, flags))
        info = os.fstat(descriptors[-1])
        if not stat.S_ISDIR(info.st_mode):
            raise OSError('owner ancestry root is not a directory')
        identity = (info.st_dev, info.st_ino)
        chain.append(identity)
        seen.add(identity)
        for component in parts[1:]:
            descriptors.append(os.open(
                component, flags, dir_fd=descriptors[-1]))
            child = os.fstat(descriptors[-1])
            if not stat.S_ISDIR(child.st_mode):
                raise OSError('owner ancestry component is not a directory')
            identity = (child.st_dev, child.st_ino)
            if identity in seen:
                raise OSError('owner ancestry contains a repeated identity')
            seen.add(identity)
            chain.append(identity)
        result = tuple(reversed(chain))
    except (OSError, TypeError, ValueError, RuntimeError):
        result = None
    finally:
        for descriptor in reversed(descriptors):
            try:
                os.close(descriptor)
            except OSError:
                # POSIX close errors are ambiguous: the descriptor may already
                # be released and reused, so retrying can close unrelated
                # state. One failed cleanup attempt invalidates this sample.
                cleanup_failed = True
    return None if cleanup_failed else result


def _windows_owner_entry_parent_identity(path):
    """Return a conservative Windows path snapshot without acceptance claims.

    Python exposes no portable descriptor-relative Windows directory walk.
    Inspect root-to-leaf so a stable reparse component is rejected before any
    descendant is sampled. Native reparse-race acceptance remains independent.
    """
    absolute = Path(os.path.abspath(os.fspath(path)))
    parts = absolute.parts
    if not parts or not absolute.anchor:
        return None
    reparse = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)
    current = Path(absolute.anchor)
    chain = []
    seen = set()
    try:
        for index, component in enumerate(parts):
            if index:
                current = current / component
            info = current.lstat()
            if (not stat.S_ISDIR(info.st_mode) or
                    getattr(info, 'st_file_attributes', 0) & reparse):
                return None
            identity = (info.st_dev, info.st_ino)
            if identity in seen:
                return None
            seen.add(identity)
            chain.append(identity)
        return tuple(reversed(chain))
    except (OSError, RuntimeError):
        return None


def owner_entry_parent_identity(path):
    """Return the identity chain publishing an owner directory.

    POSIX walks root-to-leaf using held descriptor-relative ``O_NOFOLLOW``
    opens, so every sampled component belongs to one connected topology. The
    first returned entry identifies ``path`` and each following entry its
    parent through the root. Windows rejects stable reparse components but is
    not promoted as native reparse-race acceptance.
    """
    if os.name == 'nt':
        return _windows_owner_entry_parent_identity(path)
    return _posix_owner_entry_parent_identity(path)


def owner_entry_parent_matches(path, identity):
    """Recheck the complete directory chain publishing the owner entry."""
    return (identity is not None and
        owner_entry_parent_identity(path) == identity)


def _owner_entry_parent_head(identity):
    """Return the exact immediate entry-parent identity from a valid chain."""
    if (type(identity) is not tuple or not identity or
            any(type(item) is not tuple or len(item) != 2 or
                type(item[0]) is not int or type(item[1]) is not int
                for item in identity)):
        return None
    return identity[0]


def open_owner_file(path):
    """Open an owner file and distinguish an exclusive creation from inheritance."""
    flags = os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0)
    try:
        return os.open(path, flags | os.O_CREAT | os.O_EXCL, 0o600), True
    except FileExistsError:
        return os.open(path, flags), False


def owner_marker_valid(fd):
    """Require the complete fixed owner marker without changing it."""
    try:
        if _POSITIONAL_READ is not None:
            # POSIX descriptors can share one open-file offset across threads
            # and fork. Positional reads observe the immutable marker without
            # consuming or depending on that shared position.
            marker = _POSITIONAL_READ(fd, 2, 0)
        else:
            # Windows exposes no pread. Serialize the entire offset-based
            # fallback so no concurrent validation can observe end-of-file.
            with _MARKER_CONTENT_LOCK:
                os.lseek(fd, 0, os.SEEK_SET)
                marker = os.read(fd, 2)
                os.lseek(fd, 0, os.SEEK_SET)
    except OSError:
        return False
    return marker == b'0'


def _sync_owner(path, fd, directory_identity, entry_parent_identity):
    """Durably publish one exact owner marker where supported."""
    try:
        os.fsync(fd)
    except OSError:
        return False
    if os.name == 'nt':
        # Python exposes no portable Windows directory-fsync API.  The exact
        # file barrier remains mandatory; native owner-profile acceptance is
        # an independent release gate.
        return True
    flags = (os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) |
        getattr(os, 'O_CLOEXEC', 0) | getattr(os, 'O_NOFOLLOW', 0))
    entry_parent = path.parent.parent
    entry_parent_head = _owner_entry_parent_head(entry_parent_identity)
    if entry_parent_head is None:
        return False
    if not owner_entry_parent_matches(entry_parent, entry_parent_identity):
        return False
    try:
        directory_fd = os.open(path.parent, flags)
    except OSError:
        return False
    try:
        opened = os.fstat(directory_fd)
        if (not stat.S_ISDIR(opened.st_mode) or
                (opened.st_dev, opened.st_ino) != directory_identity or
                not posix_owner_directory_safe(opened)):
            return False
        os.fsync(directory_fd)
        final = os.fstat(directory_fd)
        if not (stat.S_ISDIR(final.st_mode) and
            (final.st_dev, final.st_ino) == directory_identity and
            posix_owner_directory_safe(final) and
            owner_directory_matches(path.parent, directory_identity)):
            return False
    except OSError:
        return False
    finally:
        os.close(directory_fd)
    try:
        entry_parent_fd = os.open(entry_parent, flags)
    except OSError:
        return False
    try:
        opened = os.fstat(entry_parent_fd)
        if (not stat.S_ISDIR(opened.st_mode) or
                (opened.st_dev, opened.st_ino) != entry_parent_head):
            return False
        os.fsync(entry_parent_fd)
        final = os.fstat(entry_parent_fd)
        return (stat.S_ISDIR(final.st_mode) and
            (final.st_dev, final.st_ino) == entry_parent_head and
            owner_entry_parent_matches(entry_parent, entry_parent_identity) and
            owner_directory_matches(path.parent, directory_identity))
    except OSError:
        return False
    finally:
        os.close(entry_parent_fd)


def prepare_owner_file(path, fd, created, directory_identity,
        entry_parent_identity):
    """Initialize only a fresh owner file; inherited state is never repaired."""
    try:
        current = path.stat()
        opened = os.fstat(fd)
    except OSError:
        return False
    if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1 or
            (current.st_dev, current.st_ino) !=
            (opened.st_dev, opened.st_ino) or
            not posix_owner_file_safe(current) or
            not posix_owner_file_safe(opened) or
            not owner_directory_matches(path.parent, directory_identity) or
            not owner_entry_parent_matches(path.parent.parent,
                entry_parent_identity)):
        return False
    if created:
        if opened.st_size != 0:
            return False
        try:
            os.lseek(fd, 0, os.SEEK_SET)
            if os.write(fd, b'0') != 1:
                return False
        except OSError:
            return False
    elif opened.st_size != 1:
        return False
    if not owner_marker_valid(fd):
        return False
    if not _sync_owner(path, fd, directory_identity, entry_parent_identity):
        return False
    try:
        current = path.stat()
        opened = os.fstat(fd)
    except OSError:
        return False
    return (stat.S_ISREG(opened.st_mode) and opened.st_nlink == 1 and
        opened.st_size == 1 and
        (current.st_dev, current.st_ino) ==
        (opened.st_dev, opened.st_ino) and
        posix_owner_file_safe(current) and
        posix_owner_file_safe(opened) and
        owner_directory_matches(path.parent, directory_identity) and
        owner_entry_parent_matches(path.parent.parent,
            entry_parent_identity) and
        owner_marker_valid(fd))
