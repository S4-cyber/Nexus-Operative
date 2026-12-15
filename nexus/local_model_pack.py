"""Owner-approved inspection of local reasoning weights; never loads a model.

Hashes associate bytes, not publisher authenticity or model quality. The owner
must control the directory and ancestors. A later loader needs new admission
and containment; this check is not a lease or a hard I/O deadline.
"""
from dataclasses import dataclass, field
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import time

SCHEMA = 'nexus-operative-local-model-v1'
MAX_MANIFEST = 32768
MAX_FILES = 16
MAX_BYTES = 128 * 1024**3
CHUNK = 1024**2
HEX = re.compile(r'[0-9a-f]{64}')
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,95}\.gguf')
DEVICE = re.compile(r'(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])')
_WINDOWS_STAT_COMPAT = os.name == 'nt'
_MISSING_BIRTH = object()


@dataclass(frozen=True)
class Inspection:
    manifest_sha256: str
    revision: str
    file_count: int
    total_bytes: int
    model_validated: bool = field(default=False, init=False)
    execution_authority: bool = field(default=False, init=False)
    paper_orders_enabled: bool = field(default=False, init=False)
    live_orders_enabled: bool = field(default=False, init=False)


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate manifest member')
        result[key] = value
    return result


def _constant(_value):
    raise ValueError('nonstandard JSON constant')


def _digest(value):
    return type(value) is str and HEX.fullmatch(value) and value != '0' * 64


def _parse(raw, expected, budget):
    if (type(raw) is not bytes or not 1 <= len(raw) <= MAX_MANIFEST
            or not _digest(expected) or sha256(raw).hexdigest() != expected):
        raise ValueError('manifest pin mismatch')
    try:
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=_pairs, parse_constant=_constant)
    except (ValueError, RecursionError) as exc:
        raise ValueError('invalid model manifest') from exc
    if (type(data) is not dict or set(data) != {'schema', 'revision', 'files'}
            or data['schema'] != SCHEMA or not _digest(data['revision'])
            or type(data['files']) is not list or not 1 <= len(data['files']) <= MAX_FILES):
        raise ValueError('invalid manifest schema')
    seen, total = set(), 0
    for row in data['files']:
        if (type(row) is not dict or set(row) != {'name', 'bytes', 'sha256'}
                or type(row['name']) is not str or not NAME.fullmatch(row['name'])
                or DEVICE.fullmatch(row['name'][:-5]) or row['name'].lower() in seen
                or type(row['bytes']) is not int or not 1 <= row['bytes'] <= budget
                or not _digest(row['sha256'])):
            raise ValueError('invalid weight entry')
        seen.add(row['name'].lower())
        total += row['bytes']
        if total > budget:
            raise ValueError('weight budget exceeded')
    return data, total


def _stamp(info, *, directory=False):
    expected_type = stat.S_ISDIR if directory else stat.S_ISREG
    if (not expected_type(info.st_mode)
            or getattr(info, 'st_file_attributes', 0) & 0x400
            or (not directory and info.st_nlink != 1)):
        raise ValueError('unsafe model path')
    birth = getattr(info, 'st_birthtime_ns', _MISSING_BIRTH)
    if _WINDOWS_STAT_COMPAT and birth is not _MISSING_BIRTH and type(birth) is not int:
        raise ValueError('unsafe model path metadata')
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns,
            birth if _WINDOWS_STAT_COMPAT else _MISSING_BIRTH)


def _same_path_and_descriptor(path_stamp, descriptor_stamp):
    """Bind stable file identity without mixing Windows ctime semantics."""
    if not _WINDOWS_STAT_COMPAT:
        return path_stamp == descriptor_stamp
    if path_stamp[:6] != descriptor_stamp[:6]:
        return False
    path_birth, descriptor_birth = path_stamp[7], descriptor_stamp[7]
    return (path_birth is _MISSING_BIRTH or descriptor_birth is _MISSING_BIRTH
            or path_birth == descriptor_birth)


def inspect(directory, raw_manifest, expected_sha256, *, approved, halt_check,
            byte_budget, timeout_seconds=60):
    """Verify pinned GGUF byte identities only; fail closed on uncertainty."""
    if (type(byte_budget) is not int or not 1 <= byte_budget <= MAX_BYTES
            or type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 1800):
        raise ValueError('invalid inspection budget')
    deadline = time.monotonic() + timeout_seconds

    def check():
        try:
            permitted = approved is True and halt_check() is False
        except Exception:
            permitted = False
        if not permitted:
            raise PermissionError('local inspection not authorized')
        if time.monotonic() >= deadline:
            raise TimeoutError('model inspection deadline exceeded')

    check()
    data, total = _parse(raw_manifest, expected_sha256, byte_budget)
    root = Path(directory).absolute()
    root_stamp = _stamp(root.lstat(), directory=True)
    verified = []
    for row in data['files']:
        check()
        path = root / row['name']
        before = _stamp(path.lstat())
        flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
        fd = os.open(path, flags)
        try:
            opened = _stamp(os.fstat(fd))
            if not _same_path_and_descriptor(before, opened) or before[4] != row['bytes']:
                raise ValueError('weight identity or length mismatch')
            digest, remaining = sha256(), row['bytes']
            while remaining:
                check()
                block = os.read(fd, min(remaining, CHUNK))
                if not block:
                    raise ValueError('truncated weight')
                digest.update(block)
                remaining -= len(block)
            check()
            if (os.read(fd, 1) or digest.hexdigest() != row['sha256']
                    or _stamp(os.fstat(fd)) != opened or _stamp(path.lstat()) != before):
                raise ValueError('weight changed or digest mismatch')
        finally:
            os.close(fd)
        verified.append((path, before))
    for path, before in verified:
        check()
        if _stamp(path.lstat()) != before:
            raise ValueError('weight changed after inspection')
    if _stamp(root.lstat(), directory=True) != root_stamp:
        raise ValueError('model directory changed')
    check()
    return Inspection(expected_sha256, data['revision'], len(verified), total)
