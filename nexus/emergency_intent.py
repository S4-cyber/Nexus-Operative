"""Bounded local cut latch independent of SQLite; never grants running permission.

Cut persistence precedes ordinary trading-control serialization; reset races are
resolved by a dedicated intent-entry boundary plus the application cut epoch and
re-persistence fence. Presence, including an incomplete or unreadable file, means
cut requested. No timestamps, secrets or ledger payloads are stored. This is local
crash recovery, not a distributed stop service.
"""
import os
import stat
import hashlib
import re
from pathlib import Path

RECORD = b'NEXUS_LOCAL_TRADING_CUT_V1\n'
WINDOWS_LEASE_NAME = '.nexus-emergency-directory.lease'
GENERATION_PREFIX = '.nexus-emergency-cut.'
MAX_GENERATIONS = 1024
MAX_DIRECTORY_ENTRIES = 2048
_GENERATION_NAME = re.compile(r'\.nexus-emergency-cut\.[0-9a-f]{4}\Z')


def _windows_failure() -> OSError:
    """Capture the first handle error before any further Win32 operation."""
    import ctypes
    last_error=getattr(ctypes,'get_last_error',None)
    win_error=getattr(ctypes,'WinError',None)
    if last_error is None or win_error is None:
        return OSError('EMERGENCY_INTENT_WIN32_UNAVAILABLE')
    return win_error(last_error())


class _WindowsDirectoryLease:
    """Win32 directory and child handles opened without delete sharing."""
    __slots__=('handle','child_handle','_close')

    def __init__(self,handle,close,child_handle=None):
        self.handle=handle;self.child_handle=child_handle;self._close=close

    def close(self):
        handles=(self.child_handle,self.handle)
        self.child_handle=None;self.handle=None
        error=None
        for handle in handles:
            if handle is not None and not self._close(handle) and error is None:
                error=_windows_failure()
        if error is not None:
            raise error


def path(order_path):
    return Path(order_path).parent / 'emergency_cut.intent'


def _canonical_present(target):
    """Treat every exact canonical entry as cut evidence without following it."""
    try:target.lstat()
    except FileNotFoundError:return False
    return True


def _fixed_generation_present(target):
    """Probe the complete bounded generation namespace without following entries."""
    # Reuse only the common path text. Even the last slot requires a fresh
    # no-follow lookup on every scan, including after an earlier clear sample.
    prefix=os.fspath(target.with_name(GENERATION_PREFIX))
    for slot in range(MAX_GENERATIONS):
        try:os.lstat(prefix+f'{slot:04x}')
        except FileNotFoundError:continue
        return True
    return False


def requested(order_path):
    # lstat deliberately treats malformed files, directories and symlinks as a cut.
    target=path(order_path)
    if _canonical_present(target):return True
    # Each cut also publishes a unique fixed-slot sibling generation.  A reset
    # removes only the generations it observed before durable reset work.
    # During this bounded snapshot, even a malformed reserved-prefix name is
    # conservative cut evidence; the exact post-close probe covers the complete
    # namespace emitted by the cooperating publisher.
    try:
        with os.scandir(target.parent) as entries:
            for index,entry in enumerate(entries):
                if (entry.name==target.name or
                        entry.name.startswith(GENERATION_PREFIX)):return True
                # One extra observation distinguishes an exactly full clean
                # directory from an oversized one.  Exhaustion is conservative
                # cut evidence; never let status polling enumerate without end.
                if index>=MAX_DIRECTORY_ENTRIES:return True
    except FileNotFoundError:pass
    # Directory iterators may snapshot before a concurrent publisher. Recheck
    # only after the iterator context has closed, so canonical or fixed-slot
    # publication during close remains conservative exact-entry evidence.
    if _canonical_present(target) or _fixed_generation_present(target):return True
    # A cooperating publisher may also land the canonical latch while we
    # sweep the slots. Sample it once more before reporting a clear result.
    return _canonical_present(target)


def _validated_identity(order_path):
    """Read one exact durable latch record without following aliases."""
    target=path(order_path)
    try:before=target.lstat()
    except OSError:return None
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or
            before.st_size!=len(RECORD)):
        return None
    flags=(os.O_RDONLY | getattr(os,'O_NOFOLLOW',0) |
        getattr(os,'O_BINARY',0) | getattr(os,'O_NONBLOCK',0))
    try:fd=os.open(target,flags)
    except OSError:return None
    try:
        with os.fdopen(fd,'rb') as stream:
            opened=os.fstat(stream.fileno())
            if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink!=1 or
                    opened.st_size!=len(RECORD) or
                    not os.path.samestat(before,opened)):
                return None
            record=stream.read(len(RECORD)+1)
            after=os.fstat(stream.fileno())
    except OSError:return None
    try:final=target.lstat()
    except OSError:return None
    if (record!=RECORD or not stat.S_ISREG(final.st_mode) or
            final.st_nlink!=1 or final.st_size!=len(RECORD) or
            not os.path.samestat(opened,after) or
            not os.path.samestat(after,final)):
        return None
    if any(getattr(opened,key)!=getattr(after,key) or
            getattr(before,key)!=getattr(final,key)
            for key in ('st_size','st_mtime_ns','st_ctime_ns','st_nlink')):
        return None
    return final


def review_sample(order_path):
    """Return privacy-safe latch state plus a private same-entry identity."""
    target=path(order_path)
    try:target.lstat()
    except FileNotFoundError:
        if requested(order_path):
            return dict(status='PRESENT_UNVERIFIED',requested=True,
                canonical=False,record_sha256=None),None
        return dict(status='CLEAR',requested=False,canonical=False,
            record_sha256=None),None
    except OSError:
        return dict(status='PRESENT_UNVERIFIED',requested=True,canonical=False,
            record_sha256=None),None
    identity=_validated_identity(order_path)
    if identity is None:
        return dict(status='PRESENT_UNVERIFIED',requested=True,canonical=False,
            record_sha256=None),None
    return dict(status='CANONICAL_REQUESTED',requested=True,canonical=True,
        record_sha256=hashlib.sha256(RECORD).hexdigest()),identity


# Capture the canonical reader in its defining module.  Consumers may import
# after this module's public slot has been replaced, so consumer-local capture
# is not a sufficient implementation boundary.
_TRUSTED_REVIEW_SAMPLE=review_sample


def same_canonical(order_path,identity):
    """Require one sampled canonical entry to remain the same exact object."""
    if identity is None:return False
    current=_validated_identity(order_path)
    return current is not None and os.path.samestat(identity,current)


def _sample_directory(directory):
    """Capture one resolved parent identity for descriptorless fallbacks."""
    resolved_before=directory.resolve(strict=True)
    before=directory.lstat()
    resolved_after=directory.resolve(strict=True)
    after=directory.lstat()
    if (resolved_before!=resolved_after or
            not stat.S_ISDIR(before.st_mode) or
            not stat.S_ISDIR(after.st_mode) or
            not os.path.samestat(before,after)):
        raise OSError('EMERGENCY_INTENT_DIRECTORY_CHANGED')
    return resolved_after,after


def _verify_directory(directory,identity,fd):
    """Require the sampled public parent and optional owner descriptor."""
    expected_resolved,expected_stat=identity
    try:
        resolved_before=directory.resolve(strict=True)
        before=directory.lstat()
        resolved_after=directory.resolve(strict=True)
        after=directory.lstat()
        opened=None if fd is None or isinstance(fd,_WindowsDirectoryLease) else os.fstat(fd)
    except OSError:
        raise OSError('EMERGENCY_INTENT_DIRECTORY_CHANGED') from None
    if (resolved_before!=expected_resolved or
            resolved_after!=expected_resolved or
            not stat.S_ISDIR(before.st_mode) or
            not stat.S_ISDIR(after.st_mode) or
            not os.path.samestat(expected_stat,before) or
            not os.path.samestat(before,after) or
            (opened is not None and (
                not stat.S_ISDIR(opened.st_mode) or
                not os.path.samestat(expected_stat,opened)))):
        raise OSError('EMERGENCY_INTENT_DIRECTORY_CHANGED')


def _pin_directory(directory):
    if os.name == 'nt':return _windows_pin_directory(directory)
    before=directory.lstat()
    flags=os.O_RDONLY | getattr(os,'O_DIRECTORY',0) | getattr(os,'O_NOFOLLOW',0)
    fd=os.open(directory,flags)
    try:
        opened=os.fstat(fd);after=directory.lstat()
        if (not stat.S_ISDIR(opened.st_mode) or
                not os.path.samestat(before,opened) or
                not os.path.samestat(opened,after)):
            raise OSError('EMERGENCY_INTENT_DIRECTORY_CHANGED')
    except BaseException:
        os.close(fd);raise
    return fd


def _windows_pin_directory(directory):
    """Hold the exact public directory against retargeting until acknowledgement.

    Windows permits a directory rename despite a handle opened without delete
    sharing on some supported filesystems. A fixed regular child opened without
    delete sharing supplies the effective parent-rename barrier. Both handles
    remain necessary: the directory handle proves the selected public object,
    while the child handle keeps that object named until the operation is
    durably acknowledged.
    """
    import ctypes
    from ctypes import wintypes
    if not hasattr(ctypes,'WinDLL'):
        raise OSError('EMERGENCY_INTENT_WIN32_UNAVAILABLE')
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    create=kernel.CreateFileW;inspect=kernel.GetFileInformationByHandle
    close=kernel.CloseHandle
    class FileInformation(ctypes.Structure):
        _fields_=(('dwFileAttributes',wintypes.DWORD),
                  ('ftCreationTime',wintypes.FILETIME),
                  ('ftLastAccessTime',wintypes.FILETIME),
                  ('ftLastWriteTime',wintypes.FILETIME),
                  ('dwVolumeSerialNumber',wintypes.DWORD),
                  ('nFileSizeHigh',wintypes.DWORD),
                  ('nFileSizeLow',wintypes.DWORD),
                  ('nNumberOfLinks',wintypes.DWORD),
                  ('nFileIndexHigh',wintypes.DWORD),
                  ('nFileIndexLow',wintypes.DWORD))
    create.argtypes=(wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,
                     wintypes.LPVOID,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE)
    create.restype=wintypes.HANDLE
    inspect.argtypes=(wintypes.HANDLE,ctypes.POINTER(FileInformation))
    inspect.restype=wintypes.BOOL
    close.argtypes=(wintypes.HANDLE,);close.restype=wintypes.BOOL
    # FILE_READ_ATTRIBUTES; share reads/writes but deliberately not DELETE.
    # Open the public path itself rather than its resolved target. Combined
    # with OPEN_REPARSE_POINT, this lets the handle inspection reject a late
    # junction/symlink replacement instead of leasing its redirected target.
    handle=create(str(directory.absolute()),0x00000080,0x00000003,
                  None,3,0x02000000|0x00200000,None)
    if handle in (None,ctypes.c_void_p(-1).value):
        raise _windows_failure()
    lease=_WindowsDirectoryLease(handle,close);information=FileInformation()
    try:
        if not inspect(handle,ctypes.byref(information)):
            raise _windows_failure()
        # FILE_ATTRIBUTE_DIRECTORY and FILE_ATTRIBUTE_REPARSE_POINT.
        if (not information.dwFileAttributes&0x00000010 or
                information.dwFileAttributes&0x00000400):
            raise OSError('EMERGENCY_INTENT_DIRECTORY_CHANGED')
        child=create(str((directory/WINDOWS_LEASE_NAME).absolute()),
                     0x00000080,0x00000003,None,4,0x00200000,None)
        if child in (None,ctypes.c_void_p(-1).value):
            raise _windows_failure()
        lease.child_handle=child;child_information=FileInformation()
        if not inspect(child,ctypes.byref(child_information)):
            raise _windows_failure()
        if (child_information.dwFileAttributes&0x00000010 or
                child_information.dwFileAttributes&0x00000400 or
                child_information.nNumberOfLinks!=1):
            raise OSError('EMERGENCY_INTENT_DIRECTORY_CHANGED')
    except BaseException:
        lease.close();raise
    return lease


def _directory_fd(lease):
    return None if lease is None or isinstance(lease,_WindowsDirectoryLease) else lease


def _close_directory(lease):
    if lease is None:return
    if isinstance(lease,_WindowsDirectoryLease):lease.close()
    else:os.close(lease)


def _sync_directory(directory,fd,identity):
    # Sync the directory actually used for the entry operation, then ensure its
    # pathname still resolves to that same directory before acknowledging it.
    # Windows has no standard directory-fsync descriptor, so the resolved-path
    # and identity sample remains mandatory even when ``fd`` is unavailable.
    if fd is not None and not isinstance(fd,_WindowsDirectoryLease):os.fsync(fd)
    _verify_directory(directory,identity,fd)


def _entry_requested(order_path,target,fd):
    fd=_directory_fd(fd)
    if fd is None:return requested(order_path)
    try:os.stat(target.name,dir_fd=fd,follow_symlinks=False)
    except FileNotFoundError:return False
    return True


def _generation_names(target,directory_fd,*,reserve_generation_slots=False):
    """Return exact canonical generation names or fail closed.

    The caller holds the selected parent identity.  Unknown siblings are
    ignored; anything using the reserved generation prefix must be one of our
    bounded, fixed-content, single-link records.
    """
    entry_fd=_directory_fd(directory_fd)
    selected=entry_fd if entry_fd is not None else target.parent
    try:
        names: list[str]=[]
        with os.scandir(selected) as entries:
            for sibling in entries:
                if len(names)>=MAX_DIRECTORY_ENTRIES:
                    raise OSError('EMERGENCY_INTENT_DIRECTORY_LIMIT')
                names.append(sibling.name)
    except (FileNotFoundError,NotADirectoryError):return ()
    generations=[]
    for name in names:
        if not name.startswith(GENERATION_PREFIX):continue
        if (not _GENERATION_NAME.fullmatch(name) or
                int(name[len(GENERATION_PREFIX):],16)>=MAX_GENERATIONS):
            raise OSError('EMERGENCY_INTENT_GENERATION_MALFORMED')
        generations.append(name)
        if len(generations)>MAX_GENERATIONS:
            raise OSError('EMERGENCY_INTENT_GENERATION_LIMIT')
    # A cooperating cut may publish every remaining fixed generation slot.
    # Reserve that whole bounded set so concurrent writers cannot each
    # acknowledge the same final directory headroom.
    if (reserve_generation_slots and
            len(names)+MAX_GENERATIONS-len(generations)>
            MAX_DIRECTORY_ENTRIES):
        raise OSError('EMERGENCY_INTENT_DIRECTORY_LIMIT')
    flags=(os.O_RDONLY | getattr(os,'O_NOFOLLOW',0) |
        getattr(os,'O_BINARY',0) | getattr(os,'O_NONBLOCK',0))
    options={} if entry_fd is None else {'dir_fd':entry_fd}
    identities=[]
    reparse=getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0)
    for name in generations:
        entry=target.parent/name if entry_fd is None else name
        try:before=os.stat(entry,follow_symlinks=False,**options)
        except OSError as error:
            raise OSError('EMERGENCY_INTENT_GENERATION_CHANGED') from error
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or
                before.st_size!=len(RECORD) or
                bool(getattr(before,'st_file_attributes',0)&reparse)):
            raise OSError('EMERGENCY_INTENT_GENERATION_MALFORMED')
        try:fd=os.open(entry,flags,**options)
        except OSError as error:
            raise OSError('EMERGENCY_INTENT_GENERATION_CHANGED') from error
        try:
            with os.fdopen(fd,'rb') as stream:
                opened=os.fstat(stream.fileno())
                record=stream.read(len(RECORD)+1)
                after=os.fstat(stream.fileno())
        except OSError as error:
            raise OSError('EMERGENCY_INTENT_GENERATION_CHANGED') from error
        try:final=os.stat(entry,follow_symlinks=False,**options)
        except OSError as error:
            raise OSError('EMERGENCY_INTENT_GENERATION_CHANGED') from error
        if (record!=RECORD or not os.path.samestat(before,opened) or
                not os.path.samestat(opened,after) or
                not os.path.samestat(after,final) or
                bool(getattr(final,'st_file_attributes',0)&reparse) or
                getattr(before,'st_file_attributes',0)!=
                getattr(final,'st_file_attributes',0)):
            raise OSError('EMERGENCY_INTENT_GENERATION_CHANGED')
        metadata=('st_mode','st_size','st_mtime_ns','st_ctime_ns','st_nlink')
        if any(getattr(before,key)!=getattr(final,key) for key in metadata):
            raise OSError('EMERGENCY_INTENT_GENERATION_CHANGED')
        identities.append((name,before.st_dev,before.st_ino,before.st_mode,
            before.st_size,before.st_mtime_ns,before.st_ctime_ns,
            before.st_nlink,getattr(before,'st_file_attributes',0)))
    return tuple(sorted(identities))


def generation_snapshot(order_path):
    """Capture the exact bounded cut generations under one parent lease."""
    target=path(order_path)
    try:directory_identity=_sample_directory(target.parent)
    except FileNotFoundError:return ()
    directory_fd=_pin_directory(target.parent)
    try:
        _verify_directory(target.parent,directory_identity,directory_fd)
        result=_generation_names(target,directory_fd)
        _verify_directory(target.parent,directory_identity,directory_fd)
        return result
    finally:_close_directory(directory_fd)


def _publish_generation(target,directory_fd,directory_identity):
    entry_fd=_directory_fd(directory_fd)
    options={} if entry_fd is None else {'dir_fd':entry_fd}
    # Every remaining fixed slot must fit under the same review ceiling, so
    # cooperating publishers cannot acknowledge the same final headroom.
    current=_generation_names(target,directory_fd,
        reserve_generation_slots=True)
    occupied={identity[0] for identity in current}
    if len(occupied)>=MAX_GENERATIONS:
        raise OSError('EMERGENCY_INTENT_GENERATION_LIMIT')
    # Fixed slots make the bound atomic under cooperating concurrent writers:
    # O_EXCL can collide, but no writer can create a 1,025th reserved name.
    for slot in range(MAX_GENERATIONS):
        name=f'{GENERATION_PREFIX}{slot:04x}'
        if name in occupied:continue
        entry=target.parent/name if entry_fd is None else name
        try:
            fd=os.open(entry,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600,**options)
        except FileExistsError:continue
        try:
            with os.fdopen(fd,'wb') as stream:
                stream.write(RECORD);stream.flush();os.fsync(stream.fileno())
        finally:_sync_directory(target.parent,directory_fd,directory_identity)
        return
    raise OSError('EMERGENCY_INTENT_GENERATION_LIMIT')


def _retire_generation(target,directory_fd,identity):
    """Atomically move one exact marker out of its live name before removal."""
    entry_fd=_directory_fd(directory_fd);name=identity[0]
    tombstone=name+'.reset'
    if entry_fd is None:
        source=target.parent/name;retired=target.parent/tombstone
        rename_options={};stat_options={};unlink_options={}
    else:
        source=name;retired=tombstone
        rename_options={'src_dir_fd':entry_fd,'dst_dir_fd':entry_fd}
        stat_options={'dir_fd':entry_fd};unlink_options={'dir_fd':entry_fd}
    try:os.rename(source,retired,**rename_options)
    except FileNotFoundError:return False
    try:observed=os.stat(retired,follow_symlinks=False,**stat_options)
    except OSError:return False
    reparse=getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0)
    stable=(observed.st_dev,observed.st_ino,observed.st_mode,observed.st_size,
        observed.st_mtime_ns,observed.st_nlink,
        getattr(observed,'st_file_attributes',0))
    expected=(identity[1],identity[2],identity[3],identity[4],identity[5],
        identity[7],identity[8])
    if (stable!=expected or not stat.S_ISREG(observed.st_mode) or
            bool(getattr(observed,'st_file_attributes',0)&reparse)):
        # Preserve the unexpected object under the reserved prefix. Presence
        # remains a conservative cut and requires explicit operator recovery.
        return False
    try:os.unlink(retired,**unlink_options)
    except FileNotFoundError:return False
    return True


def persist(order_path):
    target = path(order_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    directory_identity=_sample_directory(target.parent)
    directory_fd=_pin_directory(target.parent)
    try:
        _verify_directory(target.parent,directory_identity,directory_fd)
        entry_fd=_directory_fd(directory_fd)
        entry=target if entry_fd is None else target.name
        options={} if entry_fd is None else {'dir_fd':entry_fd}
        try:fd = os.open(entry, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600,**options)
        except (FileExistsError, PermissionError):
            # Windows reports an existing directory as EACCES rather than EEXIST.
            # A genuine denial with no observable latch must still fail closed.
            if not _entry_requested(order_path,target,directory_fd):raise
            # A previous/interrupted latch is already conservative recovery evidence.
            # Do not follow it or rewrite it; only an explicit reset removes it.
            _sync_directory(target.parent,directory_fd,directory_identity)
        else:
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(RECORD)
                    stream.flush()
                    os.fsync(stream.fileno())
            finally:_sync_directory(target.parent,directory_fd,directory_identity)
        # Publish a distinct request generation even when the conservative
        # fixed latch already exists.  This is the cross-process reset fence.
        _publish_generation(target,directory_fd,directory_identity)
    finally:
        _close_directory(directory_fd)


def clear_if_generation(order_path,expected):
    if type(expected) is not tuple:
        raise ValueError('EMERGENCY_INTENT_GENERATION_INVALID')
    target = path(order_path)
    try:directory_identity=_sample_directory(target.parent)
    except FileNotFoundError:return not expected
    directory_fd=_pin_directory(target.parent)
    try:
        _verify_directory(target.parent,directory_identity,directory_fd)
        entry_fd=_directory_fd(directory_fd)
        current=_generation_names(target,directory_fd)
        if current!=expected or len(expected)>=MAX_GENERATIONS:return False
        for identity in expected:
            if not _retire_generation(target,directory_fd,identity):
                _sync_directory(target.parent,directory_fd,directory_identity)
                return False
        try:
            if entry_fd is None:target.unlink()
            else:os.unlink(target.name,dir_fd=entry_fd)
        except FileNotFoundError:pass
        _sync_directory(target.parent,directory_fd,directory_identity)
        # A concurrent standalone cut owns a new name and must survive this
        # reset.  The fixed latch may also have been recreated after unlink.
        if _generation_names(target,directory_fd) or _entry_requested(
                order_path,target,directory_fd):
            return False
        return True
    finally:
        _close_directory(directory_fd)


def clear(order_path):
    target=path(order_path)
    try:directory_identity=_sample_directory(target.parent)
    except FileNotFoundError:return
    directory_fd=_pin_directory(target.parent)
    try:
        _verify_directory(target.parent,directory_identity,directory_fd)
        expected=_generation_names(target,directory_fd)
        entry_fd=_directory_fd(directory_fd)
        for identity in expected:
            if not _retire_generation(target,directory_fd,identity):
                _sync_directory(target.parent,directory_fd,directory_identity)
                raise OSError('EMERGENCY_INTENT_GENERATION_CHANGED') from None
        try:
            if entry_fd is None:target.unlink()
            else:os.unlink(target.name,dir_fd=entry_fd)
        except FileNotFoundError:pass
        _sync_directory(target.parent,directory_fd,directory_identity)
        if (_generation_names(target,directory_fd) or
                _entry_requested(order_path,target,directory_fd)):
            raise OSError('EMERGENCY_INTENT_GENERATION_CHANGED')
    finally:_close_directory(directory_fd)
