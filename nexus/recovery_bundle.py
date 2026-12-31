"""Offline data-directory snapshots. Close Nexus before using this tool.

Use trusted local storage. A separately saved SHA-256 identifies a snapshot,
but does not authenticate the publisher, encrypt data or authorize a restart.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import tempfile
from contextlib import closing

from nexus.artifact_manifest import file_entry

MANIFEST = 'nexus-backup-manifest.json'
SCHEMA = 'nexus.offline-backup.v1'
SCOPE = 'Offline file copy; no independent attestation, encryption or release approval.'
MAX_MANIFEST_BYTES = 4 * 1024 * 1024


def _plain(path):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('BACKUP_SYMLINK_NOT_ALLOWED')
    return info


def inventory(root):
    """Fail on unreadable subtrees. Never derive a pathname from JSON."""
    root = Path(root)
    if not stat.S_ISDIR(_plain(root).st_mode):
        raise ValueError('BACKUP_SOURCE_MUST_BE_DIRECTORY')
    pending = [root]
    paths = []
    while pending:
        with os.scandir(pending.pop()) as children:
            for child in children:
                path = Path(child.path)
                info = _plain(path)
                if path == root / MANIFEST:
                    if not stat.S_ISREG(info.st_mode):
                        raise ValueError('INVALID_BACKUP_MANIFEST')
                    continue
                if stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                elif not stat.S_ISREG(info.st_mode):
                    raise ValueError('BACKUP_SPECIAL_FILE_NOT_ALLOWED')
                elif path.name.lower().endswith(('-wal', '-shm', '-journal')):
                    raise ValueError('PENDING_SQLITE_SIDECARS_REQUIRE_OFFLINE_REVIEW')
                else:
                    paths.append(path)
    if not paths:
        raise ValueError('BACKUP_SOURCE_EMPTY')
    # Preserve v1 ordering, including the platform's normal Path ordering.
    entries = []
    for path in sorted(paths):
        entry = file_entry(path)
        entry['name'] = path.relative_to(root).as_posix()
        entries.append(entry)
    return entries


def check_sqlite(root, entries):
    for entry in entries:
        path = Path(root) / entry['name']
        if path.suffix.lower() not in ('.sqlite3', '.sqlite', '.db'):
            continue
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA query_only=ON')
            if db.execute('PRAGMA quick_check(1)').fetchall() != [('ok',)]:
                raise ValueError('BACKUP_SQLITE_INTEGRITY_FAILED')


def _document(files):
    return dict(schema=SCHEMA, application_closed_confirmation=True, files=files, scope=SCOPE)


def _read(root):
    path = root / MANIFEST
    if not stat.S_ISDIR(_plain(root).st_mode):
        raise ValueError('BACKUP_SOURCE_MUST_BE_DIRECTORY')
    info = _plain(path)
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or not 1 <= info.st_size <= MAX_MANIFEST_BYTES):
        raise ValueError('INVALID_BACKUP_MANIFEST')
    with path.open('rb') as stream:
        data = stream.read(MAX_MANIFEST_BYTES + 1)
    if len(data) != info.st_size:
        raise ValueError('BACKUP_MANIFEST_CHANGED')
    return data


def _unique(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError('DUPLICATE_BACKUP_FIELD')
        data[key] = value
    return data


def _pin(value):
    if type(value) is not str or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('EXPECTED_BACKUP_MANIFEST_SHA256_REQUIRED')
    return value


def verify(root, *, expected_manifest_sha256=None):
    root = Path(root)
    if expected_manifest_sha256 is not None:
        _pin(expected_manifest_sha256)
    raw = _read(root)
    digest = hashlib.sha256(raw).hexdigest()
    if expected_manifest_sha256 is not None and expected_manifest_sha256 != digest:
        raise ValueError('BACKUP_MANIFEST_SHA256_MISMATCH')
    try:
        document = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
        # Compare JSON types, too. Python considers True and 1 equal.
        canonical = json.dumps(document, sort_keys=True, allow_nan=False)
    except (ValueError, RecursionError):
        raise ValueError('INVALID_BACKUP_MANIFEST') from None
    if type(document) is not dict or document.get('schema') != SCHEMA:
        raise ValueError('INVALID_BACKUP_MANIFEST')
    actual = inventory(root)
    if canonical != json.dumps(_document(actual), sort_keys=True):
        raise ValueError('BACKUP_CONTENT_DISAGREEMENT')
    check_sqlite(root, actual)
    if inventory(root) != actual or _read(root) != raw:
        raise ValueError('BACKUP_CHANGED_DURING_VERIFICATION')
    return dict(document, manifest_sha256=digest)


def _check_copy(directory, expected):
    if os.path.lexists(directory / MANIFEST) or inventory(directory) != expected:
        raise ValueError('RESTORED_CONTENT_DISAGREEMENT')


def verify_restored_state(source, restored, *, application_closed=False, expected_manifest_sha256=None):
    """Read an unused restoration without launching or initializing any store."""
    if application_closed is not True:
        raise ValueError('CLOSE_APPLICATION_BEFORE_VERIFICATION')
    pin = _pin(expected_manifest_sha256)
    source, restored = Path(source), Path(restored)
    _plain(source)
    _plain(restored)
    first, second = source.resolve(strict=True), restored.resolve(strict=True)
    if first.is_relative_to(second) or second.is_relative_to(first):
        raise ValueError('DISTINCT_RESTORED_DIRECTORY_REQUIRED')
    files = verify(source, expected_manifest_sha256=pin)['files']
    _check_copy(restored, files)
    check_sqlite(restored, files)
    verify(source, expected_manifest_sha256=pin)
    _check_copy(restored, files)
    return dict(verified=True, exact_restored_state_verified=True, verified_restored_files=len(files),
                backup_manifest_sha256=pin, automatic_resume=False)


def _publish(source, destination, selection=None):
    source, destination = Path(source), Path(destination)
    _plain(source)
    source = source.resolve(strict=True)
    if os.path.lexists(destination):
        raise ValueError('BACKUP_DESTINATION_MUST_BE_NEW')
    destination = destination.resolve()
    if destination.is_relative_to(source):
        raise ValueError('BACKUP_DESTINATION_INSIDE_SOURCE')
    before = inventory(source)
    if selection is None:
        if os.path.lexists(source / MANIFEST):
            raise ValueError('SOURCE_ALREADY_CONTAINS_BACKUP_MANIFEST')
        raw = (json.dumps(_document(before), sort_keys=True, indent=2) + '\n').encode('utf-8')
        if len(raw) > MAX_MANIFEST_BYTES:
            raise ValueError('BACKUP_MANIFEST_TOO_LARGE')
        pin = hashlib.sha256(raw).hexdigest()
    else:
        pin = selection['manifest_sha256']
        raw = _read(source)
        if before != selection['files'] or hashlib.sha256(raw).hexdigest() != pin:
            raise ValueError('BACKUP_SELECTION_CHANGED')
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='nexus-recovery-', dir=destination.parent))
    try:
        for entry in before:
            target = stage / entry['name']
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / entry['name'], target)
        with (stage / MANIFEST).open('xb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        verify(stage, expected_manifest_sha256=pin)
        if inventory(source) != before:
            raise ValueError('SOURCE_CHANGED_DURING_BACKUP')
        result: dict[str, object] = dict(files=len(before), verified=True, automatic_resume=False)
        if selection is not None:
            if _read(source) != raw:
                raise ValueError('BACKUP_MANIFEST_CHANGED')
            (stage / MANIFEST).unlink()
            result['backup_manifest_sha256'] = pin
        else:
            if os.path.lexists(source / MANIFEST):
                raise ValueError('SOURCE_CHANGED_DURING_BACKUP')
            result['manifest_sha256'] = pin
        if os.path.lexists(destination):
            raise ValueError('BACKUP_DESTINATION_MUST_BE_NEW')
        os.rename(stage, destination)
        return result
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def backup(source, destination, *, application_closed=False):
    if application_closed is not True:
        raise ValueError('CLOSE_APPLICATION_BEFORE_BACKUP')
    return _publish(source, destination)


def restore(source, destination, *, application_closed=False, expected_manifest_sha256=None):
    if application_closed is not True:
        raise ValueError('CLOSE_APPLICATION_BEFORE_RESTORE')
    selection = verify(source, expected_manifest_sha256=expected_manifest_sha256)
    return _publish(source, destination, selection)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('backup', 'restore', 'verify', 'verify-restored'):
        command = sub.add_parser(action)
        command.add_argument('source', type=Path)
        if action != 'verify':
            command.add_argument('destination', type=Path)
            command.add_argument('--confirm-application-closed', action='store_true')
        if action != 'backup':
            command.add_argument('--expected-manifest-sha256', required=action == 'verify-restored')
    args = parser.parse_args()
    try:
        if args.action == 'verify':
            doc = verify(args.source, expected_manifest_sha256=args.expected_manifest_sha256)
            result = dict(verified=True, files=len(doc['files']), manifest_sha256=doc['manifest_sha256'])
        elif args.action == 'backup':
            result = backup(args.source, args.destination, application_closed=args.confirm_application_closed)
        else:
            operation = restore if args.action == 'restore' else verify_restored_state
            result = operation(args.source, args.destination, application_closed=args.confirm_application_closed,
                               expected_manifest_sha256=args.expected_manifest_sha256)
        print(json.dumps(result))
    except (ValueError, OSError, sqlite3.Error, TypeError, KeyError) as exc:
        parser.exit(1, f'Offline recovery failed: {exc}\n')


if __name__ == '__main__':
    main()
