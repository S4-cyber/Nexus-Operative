"""Compare saved paper setup across one installed Windows emergency-halt check."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat


MAX_AUDIT_EVENTS = 64
HEX = set('0123456789abcdef')


class ReviewError(ValueError):
    pass


def _digest(rows):
    body = json.dumps(rows, ensure_ascii=True, separators=(',', ':')).encode('ascii')
    return hashlib.sha256(body).hexdigest()


def _regular_file(path, code):
    try:
        info = path.lstat()
    except OSError:
        raise ReviewError(code) from None
    if path.is_symlink() or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ReviewError(code)


def _snapshot(path, *, maximum_audit_events=MAX_AUDIT_EVENTS):
    _regular_file(path, 'DATABASE_NOT_SINGLE_REGULAR_FILE')
    uri = path.resolve().as_uri() + '?mode=ro'
    try:
        with sqlite3.connect(uri, uri=True, timeout=5) as database:
            database.execute('PRAGMA query_only=ON')
            database.execute('BEGIN')
            tables = {
                row[0] for row in database.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            if not {'configuration', 'tier_permissions', 'audit_events'} <= tables:
                raise ReviewError('REQUIRED_TABLE_MISSING')
            configuration = database.execute(
                'SELECT key,value,typeof(value) FROM configuration ORDER BY key LIMIT 65'
            ).fetchall()
            tiers = database.execute(
                'SELECT tier,enabled,typeof(enabled) FROM tier_permissions ORDER BY tier LIMIT 65'
            ).fetchall()
            audits = database.execute(
                'SELECT id,time,event,typeof(time),typeof(event) '
                'FROM audit_events ORDER BY id LIMIT ?',
                (maximum_audit_events + 1,),
            ).fetchall()
    except ReviewError:
        raise
    except sqlite3.Error:
        raise ReviewError('DATABASE_READ_FAILED') from None
    if len(configuration) > 64 or len(tiers) > 64:
        raise ReviewError('SAVED_SETUP_TOO_LARGE')
    if len(audits) > maximum_audit_events:
        raise ReviewError('AUDIT_HISTORY_TOO_LARGE')
    if any(type(value) is not str or storage != 'text' for _, value, storage in configuration):
        raise ReviewError('CONFIGURATION_ROW_INVALID')
    if any(type(enabled) is not int or enabled not in (0, 1) or storage != 'integer'
           for _, enabled, storage in tiers):
        raise ReviewError('TIER_PERMISSION_ROW_INVALID')
    if any(type(identifier) is not int or type(timestamp) is not int or type(event) is not str
           or time_type != 'integer' or event_type != 'text'
           for identifier, timestamp, event, time_type, event_type in audits):
        raise ReviewError('AUDIT_ROW_INVALID')
    return configuration, tiers, audits


def _write_new(path, payload):
    if path.exists():
        raise ReviewError('OUTPUT_ALREADY_EXISTS')
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    try:
        with temporary.open('x', encoding='utf-8', newline='\n') as output:
            json.dump(payload, output, indent=2, sort_keys=True)
            output.write('\n')
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def capture(database, output):
    configuration, tiers, audits = _snapshot(database)
    payload = {
        'mode': 'NEXUS_WINDOWS_SAVED_SETUP_BASELINE',
        'configuration_sha256': _digest(configuration),
        'tier_permissions_sha256': _digest(tiers),
        'audit_prefix_sha256': _digest(audits),
        'audit_count': len(audits),
        'audit_last_id': audits[-1][0] if audits else 0,
        'live_orders_enabled': False,
        'money_movement_enabled': False,
        'release_approved': False,
    }
    _write_new(output, payload)


def _baseline(path):
    _regular_file(path, 'BASELINE_NOT_SINGLE_REGULAR_FILE')
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ReviewError('BASELINE_INVALID') from None
    expected = {
        'mode', 'configuration_sha256', 'tier_permissions_sha256',
        'audit_prefix_sha256', 'audit_count', 'audit_last_id',
        'live_orders_enabled', 'money_movement_enabled', 'release_approved',
    }
    if type(payload) is not dict or set(payload) != expected:
        raise ReviewError('BASELINE_INVALID')
    if payload['mode'] != 'NEXUS_WINDOWS_SAVED_SETUP_BASELINE':
        raise ReviewError('BASELINE_INVALID')
    for key in ('configuration_sha256', 'tier_permissions_sha256', 'audit_prefix_sha256'):
        value = payload[key]
        if type(value) is not str or len(value) != 64 or not set(value) <= HEX:
            raise ReviewError('BASELINE_INVALID')
    if type(payload['audit_count']) is not int or not 0 <= payload['audit_count'] <= MAX_AUDIT_EVENTS:
        raise ReviewError('BASELINE_INVALID')
    if type(payload['audit_last_id']) is not int or payload['audit_last_id'] < 0:
        raise ReviewError('BASELINE_INVALID')
    if any(payload[key] is not False for key in (
            'live_orders_enabled', 'money_movement_enabled', 'release_approved')):
        raise ReviewError('BASELINE_INVALID')
    return payload


def verify(database, baseline_path, output):
    baseline = _baseline(baseline_path)
    configuration, tiers, audits = _snapshot(
        database, maximum_audit_events=MAX_AUDIT_EVENTS + 1,
    )
    if _digest(configuration) != baseline['configuration_sha256']:
        raise ReviewError('CONFIGURATION_CHANGED')
    if _digest(tiers) != baseline['tier_permissions_sha256']:
        raise ReviewError('TIER_PERMISSIONS_CHANGED')
    count = baseline['audit_count']
    if len(audits) != count + 1:
        raise ReviewError('UNEXPECTED_AUDIT_COUNT')
    if _digest(audits[:count]) != baseline['audit_prefix_sha256']:
        raise ReviewError('AUDIT_PREFIX_CHANGED')
    appended = audits[-1]
    if appended[0] != baseline['audit_last_id'] + 1 or appended[2] != 'emergency_halt':
        raise ReviewError('EXPECTED_EMERGENCY_HALT_MISSING')
    _write_new(output, {
        'mode': 'NEXUS_WINDOWS_SAVED_SETUP_REVIEW',
        'configuration_unchanged': True,
        'tier_permissions_unchanged': True,
        'audit_prefix_unchanged': True,
        'expected_emergency_halt_appended': True,
        'live_orders_enabled': False,
        'money_movement_enabled': False,
        'release_approved': False,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest='command', required=True)
    capture_parser = subparsers.add_parser('capture')
    capture_parser.add_argument('--database', required=True, type=Path)
    capture_parser.add_argument('--output', required=True, type=Path)
    verify_parser = subparsers.add_parser('verify')
    verify_parser.add_argument('--database', required=True, type=Path)
    verify_parser.add_argument('--baseline', required=True, type=Path)
    verify_parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == 'capture':
            capture(args.database, args.output)
        else:
            verify(args.database, args.baseline, args.output)
    except ReviewError as error:
        parser.exit(2, f'WINDOWS_SAVED_SETUP_REVIEW_FAILED:{error}\n')


if __name__ == '__main__':
    main()
