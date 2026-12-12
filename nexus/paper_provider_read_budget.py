"""One explicit local provider-scope budget for cooperating paper GET readers.

The journal coordinates callers that deliberately share one path on one host.
It does not discover other clients, reserve an Alpaca quota, coordinate another
machine, or grant account, routing, funding, live-trading, or release authority.
"""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from nexus.alpaca_paper_contract import canonical, sha
from nexus.alpaca_paper_inspection import _uuid
from nexus.broker_lookup_policy import classify, clock
from nexus.local_owner_scope import (
    ProcessOwnerClaim, close_owner_resources, open_owner_file,
    owner_directory_identity,
    owner_directory_matches,
    owner_entry_parent_identity, owner_entry_parent_matches,
    owner_marker_valid, posix_owner_directory_safe, posix_owner_file_safe,
    prepare_owner_file)
from nexus.process_control import (
    preserve_process_control_after_finalization_failure)
from nexus.paper_read_pacing import OPERATIONS, OPERATION_PATTERNS
from nexus.sqlite_journal_guard import (
    capture_file_fingerprints, check_existing, require_file_fingerprints)

SCHEMA = 'nexus.paper-provider-read-budget.v1'
RECOVERY_POLICY = 'nexus.paper-provider-read-budget-recovery.v1'
MAX_SESSIONS = 256
MAX_RECOVERIES = MAX_SESSIONS
MAX_DATABASE_BYTES = 4 * 1024 * 1024
DB_BUSY_TIMEOUT_MS = 10_000
MIN_COOLDOWN = 60
INTERRUPTED_COOLDOWN = 86400
MAX_EVENT_BYTES = 1024
ZERO = '0' * 64


def _fail(code):
    raise ValueError('PAPER_PROVIDER_READ_BUDGET_' + code) from None


def _database_busy(error):
    code = getattr(error, 'sqlite_errorcode', None)
    return (code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) or
        any(word in str(error).lower() for word in ('busy', 'locked')))


@contextmanager
def _transaction(db):
    """Normalize bounded SQLite operation/commit contention without retry."""
    try:
        with db:
            yield
    except sqlite3.OperationalError as error:
        if _database_busy(error):
            _fail('DATABASE_BUSY')
        raise


def _digest(value, code):
    if type(value) is not str or re.fullmatch(r'[0-9a-f]{64}', value) is None:
        _fail(code)
    return value


def _frozen_path(value, code='PATH_INVALID'):
    """Pin one selected parent while retaining the final leaf for lstat."""
    try:
        selected = Path(value).absolute()
        return selected.parent.resolve() / selected.name
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
        _fail(code)


def _file_identity(path, code='FILE_CHANGED'):
    """Capture one regular single-link main-file identity without following."""
    try:
        path = Path(path); observed = path.lstat()
        if (stat.S_ISLNK(observed.st_mode) or
                not stat.S_ISREG(observed.st_mode) or
                observed.st_nlink != 1):
            raise RuntimeError
        return str(path.resolve()), observed.st_dev, observed.st_ino
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
        _fail(code)


def _require_file_identity(path, identity):
    if _file_identity(path) != identity:
        _fail('FILE_CHANGED')


def _require_main_connection(db, path):
    """Reject a valid SQLite handle that is not the captured main pathname."""
    try:
        rows = db.execute('PRAGMA database_list').fetchall()
        if (len(rows) != 1 or len(rows[0]) != 3 or
                type(rows[0][0]) is not int or rows[0][1] != 'main' or
                type(rows[0][2]) is not str or not rows[0][2] or
                _frozen_path(rows[0][2], 'CONNECTION_BINDING_CHANGED') != path):
            _fail('CONNECTION_BINDING_CHANGED')
    except ValueError:
        raise
    except (AttributeError, OSError, RuntimeError, sqlite3.Error, TypeError):
        _fail('CONNECTION_BINDING_CHANGED')


def _main_fingerprint(path):
    """Return one exact bounded quiescent main-file fingerprint."""
    return capture_file_fingerprints((path,), (MAX_DATABASE_BYTES,),
        'PAPER_PROVIDER_READ_BUDGET_')[0]


def _require_main_connection_content(db, path):
    """Require serialized main bytes to match stable pathname bytes."""
    expected = _main_fingerprint(path)
    try:
        serialized = db.serialize(name='main')
        observed = _main_fingerprint(path)
        if (observed != expected or type(serialized) is not bytes or
                len(serialized) != expected[3] or
                hashlib.sha256(serialized).hexdigest() != expected[7]):
            _fail('CONNECTION_CONTENT_CHANGED')
        return (observed,)
    except ValueError:
        raise
    except sqlite3.OperationalError as error:
        if _database_busy(error):
            _fail('DATABASE_BUSY')
        try:
            db.execute('SELECT 1 FROM sqlite_schema LIMIT 1').fetchone()
        except sqlite3.Error as probe:
            if (isinstance(probe, sqlite3.OperationalError) and
                    _database_busy(probe)):
                _fail('DATABASE_BUSY')
        _fail('CONNECTION_CONTENT_CHANGED')
    except (MemoryError, OSError, OverflowError, RuntimeError,
            sqlite3.Error, TypeError):
        _fail('CONNECTION_CONTENT_CHANGED')


def _active_fingerprint_boundary(item, host=None):
    """Use fields shared by pathname and open-handle APIs on this host."""
    host = os.name if host is None else host
    return (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns,
        item.st_ctime_ns if host != 'nt' else None, item.st_nlink)


def _committed_fingerprint_boundary(fingerprint, host=None):
    """Normalize a one-file pathname fingerprint for descriptor comparison."""
    host = os.name if host is None else host
    if (type(fingerprint) is not tuple or len(fingerprint) != 1 or
            type(fingerprint[0]) is not tuple or len(fingerprint[0]) != 8):
        raise RuntimeError
    path, device, inode, size, mtime, ctime, links, digest = fingerprint[0]
    if (type(path) is not str or any(type(value) is not int for value in
            (device, inode, size, mtime, ctime, links)) or
            re.fullmatch(r'[0-9a-f]{64}', digest) is None):
        raise RuntimeError
    return (path, device, inode, size, mtime,
        ctime if host != 'nt' else None, links, digest)


def _descriptor_file_fingerprint(descriptor, resolved):
    """Hash bounded bytes through the exact writable committed descriptor."""
    before = os.fstat(descriptor)
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or
            not 1 <= before.st_size <= MAX_DATABASE_BYTES):
        raise RuntimeError
    original_offset = os.lseek(descriptor, 0, os.SEEK_CUR)
    digest = hashlib.sha256(); remaining = MAX_DATABASE_BYTES + 1
    try:
        os.lseek(descriptor, 0, os.SEEK_SET)
        while remaining:
            block = os.read(descriptor, min(1024 * 1024, remaining))
            if not block:
                break
            digest.update(block); remaining -= len(block)
    finally:
        os.lseek(descriptor, original_offset, os.SEEK_SET)
    after = os.fstat(descriptor)
    if (remaining == 0 or
            _active_fingerprint_boundary(before) !=
                _active_fingerprint_boundary(after) or
            before.st_ctime_ns != after.st_ctime_ns):
        raise RuntimeError
    return (str(resolved), after.st_dev, after.st_ino, after.st_size,
        after.st_mtime_ns, after.st_ctime_ns if os.name != 'nt' else None,
        after.st_nlink, digest.hexdigest())


def _sync_parent_directory(resolved):
    """Flush only the exact POSIX parent directory identity."""
    parent = resolved.parent; before = parent.lstat()
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISDIR(before.st_mode):
        raise RuntimeError
    expected = (before.st_dev, before.st_ino)
    flags = (os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) |
        getattr(os, 'O_CLOEXEC', 0) | getattr(os, 'O_NOFOLLOW', 0))
    descriptor = os.open(parent, flags)
    try:
        opened = os.fstat(descriptor)
        if (not stat.S_ISDIR(opened.st_mode) or
                (opened.st_dev, opened.st_ino) != expected):
            raise RuntimeError
        os.fsync(descriptor)
        final = os.fstat(descriptor); observed = parent.lstat()
        if (not stat.S_ISDIR(final.st_mode) or
                (final.st_dev, final.st_ino) != expected or
                stat.S_ISLNK(observed.st_mode) or
                not stat.S_ISDIR(observed.st_mode) or
                (observed.st_dev, observed.st_ino) != expected):
            raise RuntimeError
    finally:
        os.close(descriptor)


def _sync_committed_store(path, identity, fingerprint, *, new):
    """Flush the exact committed main file and a new POSIX directory entry."""
    try:
        if (type(new) is not bool or type(identity) is not tuple or
                len(identity) != 3 or type(identity[0]) is not str):
            raise RuntimeError
        path = Path(path); resolved = path.resolve()
        expected_path, expected_device, expected_inode = identity
        if str(resolved) != expected_path:
            raise RuntimeError
        expected_descriptor = _committed_fingerprint_boundary(fingerprint)
        _require_file_identity(path, identity)
        require_file_fingerprints((path,), (MAX_DATABASE_BYTES,), fingerprint,
            'PAPER_PROVIDER_READ_BUDGET_')
        flags = (os.O_RDWR | getattr(os, 'O_BINARY', 0) |
            getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
        descriptor = os.open(resolved, flags)
        try:
            before = os.fstat(descriptor)
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or
                    not 1 <= before.st_size <= MAX_DATABASE_BYTES or
                    (before.st_dev, before.st_ino) !=
                        (expected_device, expected_inode)):
                raise RuntimeError
            if (_descriptor_file_fingerprint(descriptor, resolved) !=
                    expected_descriptor):
                raise RuntimeError
            os.fsync(descriptor)
            if (_descriptor_file_fingerprint(descriptor, resolved) !=
                    expected_descriptor):
                raise RuntimeError
        finally:
            os.close(descriptor)
        _require_file_identity(path, identity)
        require_file_fingerprints((path,), (MAX_DATABASE_BYTES,), fingerprint,
            'PAPER_PROVIDER_READ_BUDGET_')
        if new and os.name != 'nt':
            _sync_parent_directory(resolved)
            _require_file_identity(path, identity)
            require_file_fingerprints((path,), (MAX_DATABASE_BYTES,),
                fingerprint, 'PAPER_PROVIDER_READ_BUDGET_')
    except Exception:
        _fail('COMMIT_DURABILITY_UNCERTAIN')


def _discard_uncommitted_new(path, identity):
    """Remove only the exact empty file from an aborted first transaction."""
    path = Path(path)
    sidecars = tuple(Path(str(path) + suffix) for suffix in
                     ('-journal', '-wal', '-shm'))
    try:
        if (type(identity) is not tuple or len(identity) != 3 or
                type(identity[0]) is not str):
            raise RuntimeError
        observed = path.lstat()
        if ((str(path.resolve()), observed.st_dev, observed.st_ino) != identity or
                stat.S_ISLNK(observed.st_mode) or
                not stat.S_ISREG(observed.st_mode) or observed.st_nlink != 1 or
                observed.st_size != 0):
            raise RuntimeError
        for sidecar in sidecars:
            try:
                sidecar.lstat()
            except FileNotFoundError:
                continue
            raise RuntimeError
        path.unlink()
        for candidate in (path, *sidecars):
            try:
                candidate.lstat()
            except FileNotFoundError:
                continue
            raise RuntimeError
    except (OSError, RuntimeError, TypeError, ValueError):
        _fail('UNCOMMITTED_CLEANUP_UNCERTAIN')


class PaperProviderReadBudget:
    """Hash-chained local budget shared across account pacing journals."""

    def __init__(self, path, provider_scope='ALPACA_PAPER'):
        if type(provider_scope) is not str or re.fullmatch(r'[A-Z][A-Z0-9_]{0,63}', provider_scope) is None:
            _fail('PROVIDER_SCOPE_INVALID')
        self.path = _frozen_path(path)
        self.provider_scope = provider_scope
        self.provider_digest = hashlib.sha256(provider_scope.encode()).hexdigest()
        self._active_completion = None

    def _capture_binding(self):
        """Bind mutable public attributes to one selected journal scope."""
        path = _frozen_path(self.path, 'STORE_BINDING_CHANGED')
        scope = self.provider_scope
        digest = self.provider_digest
        if (type(scope) is not str or
                re.fullmatch(r'[A-Z][A-Z0-9_]{0,63}', scope) is None or
                type(digest) is not str or
                hashlib.sha256(scope.encode()).hexdigest() != digest):
            _fail('STORE_BINDING_CHANGED')
        return path, scope, digest

    def _require_binding(self, binding):
        try:
            path, scope, digest = binding
            if (self._capture_binding() != (path, scope, digest) or
                    self.path != path):
                _fail('STORE_BINDING_CHANGED')
        except ValueError:
            raise
        except (AttributeError, OSError, RuntimeError, TypeError):
            _fail('STORE_BINDING_CHANGED')

    def _path_check(self, path=None):
        check_existing(self.path if path is None else path,
            MAX_DATABASE_BYTES, 'PAPER_PROVIDER_READ_BUDGET_')

    def _open(self, write=False):
        binding = self._capture_binding(); bound_path = binding[0]
        self._path_check(bound_path); self._require_binding(binding)
        new = False; created_identity = None; db = None
        try:
            main_identity = _file_identity(bound_path)
        except ValueError as error:
            if (str(error) != 'PAPER_PROVIDER_READ_BUDGET_FILE_CHANGED' or
                    bound_path.exists()):
                raise
            main_identity = None
        if write and not bound_path.exists():
            bound_path.parent.mkdir(parents=True, exist_ok=True)
            self._require_binding(binding)
            try:
                fd = os.open(bound_path,
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                new = True
                try:
                    opened = os.fstat(fd)
                    created_identity = (str(bound_path.resolve()),
                                        opened.st_dev, opened.st_ino)
                    main_identity = created_identity
                finally:
                    os.close(fd)
            self._path_check(bound_path); self._require_binding(binding)
        try:
            self._require_binding(binding)
            if main_identity is not None:
                _require_file_identity(bound_path, main_identity)
            db = sqlite3.connect(bound_path.resolve().as_uri() +
                                 ('?mode=rw' if write else '?mode=ro'),
                                 uri=True, timeout=DB_BUSY_TIMEOUT_MS / 1000)
            def setup(statement):
                self._require_binding(binding)
                _require_file_identity(bound_path, main_identity)
                result = db.execute(statement)
                _require_main_connection(db, bound_path)
                _require_file_identity(bound_path, main_identity)
                self._require_binding(binding)
                return result
            _require_main_connection(db, bound_path)
            setup(f'PRAGMA busy_timeout={DB_BUSY_TIMEOUT_MS}')
            if write:
                setup('PRAGMA journal_mode=DELETE'); setup('PRAGMA synchronous=FULL')
                page_size = setup('PRAGMA page_size').fetchone()[0]
                setup(f'PRAGMA max_page_count={MAX_DATABASE_BYTES // page_size}')
                setup('BEGIN IMMEDIATE')
                if new:
                    setup('CREATE TABLE events (seq INTEGER PRIMARY KEY, body TEXT NOT NULL, previous TEXT NOT NULL, digest TEXT NOT NULL)')
                    self._append(db, 0, dict(schema=SCHEMA,
                        provider_sha256=binding[2]), ZERO)
                    self._require_binding(binding)
            return db, new, created_identity, binding, main_identity
        except sqlite3.OperationalError as error:
            if db is not None:
                try:
                    db.close()
                except BaseException:
                    if new: _fail('UNCOMMITTED_CLEANUP_UNCERTAIN')
                    raise
            if new: _discard_uncommitted_new(bound_path, created_identity)
            self._require_binding(binding)
            if _database_busy(error):
                _fail('DATABASE_BUSY')
            raise
        except BaseException:
            if db is not None:
                try:
                    db.close()
                except BaseException:
                    if new: _fail('UNCOMMITTED_CLEANUP_UNCERTAIN')
                    raise
            if new: _discard_uncommitted_new(bound_path, created_identity)
            self._require_binding(binding)
            raise

    def _connect(self):
        db, _new, _created, _binding, _main = self._open()
        return db

    @contextmanager
    def _write_connection(self):
        """Require the captured main file through write acknowledgement."""
        db, new, created_identity, binding, main_identity = self._open(write=True)
        bound_path = binding[0]
        try:
            yield db
        except BaseException:
            try:
                db.close()
            except BaseException:
                if new: _fail('UNCOMMITTED_CLEANUP_UNCERTAIN')
                raise
            if new: _discard_uncommitted_new(bound_path, created_identity)
            self._require_binding(binding)
            if not new:
                _require_file_identity(bound_path, main_identity)
            raise
        else:
            acknowledgement_error = None
            committed_fingerprint = None
            uncommitted = db.in_transaction
            try:
                self._require_binding(binding)
                _require_main_connection(db, bound_path)
                _require_file_identity(bound_path, main_identity)
                if not uncommitted:
                    committed_fingerprint = _require_main_connection_content(
                        db, bound_path)
                self._require_binding(binding)
            except BaseException as error:
                acknowledgement_error = error
            try:
                db.close()
            except BaseException:
                if new: _fail('UNCOMMITTED_CLEANUP_UNCERTAIN')
                raise
            if new and uncommitted:
                _discard_uncommitted_new(bound_path, created_identity)
            if acknowledgement_error is not None:
                raise acknowledgement_error
            self._require_binding(binding)
            if not (new and uncommitted):
                _require_file_identity(bound_path, main_identity)
            if committed_fingerprint is not None:
                require_file_fingerprints((bound_path,),
                    (MAX_DATABASE_BYTES,), committed_fingerprint,
                    'PAPER_PROVIDER_READ_BUDGET_')
                _sync_committed_store(bound_path, main_identity,
                    committed_fingerprint, new=new)
            if uncommitted:
                _fail('UNCOMMITTED_TRANSACTION')

    @staticmethod
    def _append(db, seq, body, previous):
        encoded = canonical(body)
        if len(encoded.encode()) > MAX_EVENT_BYTES:
            _fail('EVENT_CAP')
        digest = sha(dict(seq=seq, body=body, previous=previous))
        db.execute('INSERT INTO events VALUES (?,?,?,?)', (seq, encoded, previous, digest))
        return digest

    @staticmethod
    def _empty():
        return dict(head_sha256=ZERO, events=0, sessions=0, pending=None,
                    last_evaluated_at=0, next_allowed_at=0, review_required=False,
                    last_outcome=None, completed=[], interruptions=0,
                    recoveries=0, last_recovery=None)

    @staticmethod
    def _admit(state, now):
        if state['pending'] is not None: _fail('PENDING_REVIEW')
        if state['review_required']: _fail('BLOCKED_REVIEW')
        if now < state['last_evaluated_at']: _fail('CLOCK_REGRESSION')
        if now < state['next_allowed_at']: _fail('COOLDOWN')
        if state['sessions'] >= MAX_SESSIONS: _fail('SESSION_CAP')

    def _load(self, db):
        max_events = 2 * MAX_SESSIONS + MAX_RECOVERIES
        rows = db.execute('SELECT seq,body,previous,digest FROM events ORDER BY seq LIMIT ?',
                          (max_events + 2,)).fetchall()
        if not rows: _fail('BINDING_MISSING')
        if len(rows) > max_events + 1: _fail('EVENT_CAP')
        state = self._empty()
        for index, (seq, encoded, previous, digest) in enumerate(rows):
            if type(encoded) is not str or len(encoded.encode()) > MAX_EVENT_BYTES:
                _fail('EVENT_CAP')
            try: body = json.loads(encoded)
            except (TypeError, ValueError): _fail('PAYLOAD_INVALID')
            if (seq != index or previous != state['head_sha256'] or canonical(body) != encoded or
                    digest != sha(dict(seq=seq, body=body, previous=previous))):
                _fail('CHAIN_DISAGREEMENT')
            if index == 0:
                if body != dict(schema=SCHEMA, provider_sha256=self.provider_digest):
                    _fail('PROVIDER_OR_SCHEMA')
            else:
                if type(body) is not dict: _fail('PAYLOAD_INVALID')
                kind = body.get('kind')
                if kind == 'BEGIN' and set(body) == {'kind','evaluated_at','account_sha256','account_before_head_sha256','operation','reserved_gets','owner_sha256'}:
                    now = clock(body['evaluated_at']); self._admit(state, now)
                    _digest(body['account_sha256'], 'ACCOUNT_DIGEST_INVALID')
                    _digest(body['account_before_head_sha256'], 'ACCOUNT_HEAD_INVALID')
                    _digest(body['owner_sha256'], 'OWNER_MARKER_INVALID')
                    operation = body['operation']
                    if type(operation) is not str or operation not in OPERATIONS: _fail('OPERATION_INVALID')
                    reserved = max(map(len, OPERATION_PATTERNS[operation]))
                    if body['reserved_gets'] != reserved: _fail('RESERVATION_INVALID')
                    state['pending'] = dict(token=digest, owner_sha256=body['owner_sha256'],
                        account_sha256=body['account_sha256'], account_before_head_sha256=body['account_before_head_sha256'],
                        operation=operation, reserved_gets=reserved, started_at=now)
                    state['sessions'] += 1
                elif kind == 'RESULT' and set(body) == {'kind','evaluated_at','token','outcome','delay','account_after_head_sha256','actual_gets'}:
                    now = clock(body['evaluated_at']); pending = state['pending']
                    if pending is None or body['token'] != pending['token']: _fail('TOKEN_DISAGREEMENT')
                    if now < state['last_evaluated_at']: _fail('CLOCK_REGRESSION')
                    outcome, delay = body['outcome'], body['delay']
                    if outcome not in ('SUCCESS','NOT_FOUND','TIMEOUT','NETWORK_ERROR','RATE_LIMITED','SERVER_ERROR','AUTH_DENIED','REVIEW_REQUIRED'):
                        _fail('OUTCOME_INVALID')
                    if type(delay) is not int or (outcome == 'RATE_LIMITED' and not 1 <= delay <= 86400) or (outcome != 'RATE_LIMITED' and delay != 0):
                        _fail('DELAY_INVALID')
                    _digest(body['account_after_head_sha256'], 'ACCOUNT_HEAD_INVALID')
                    actual = body['actual_gets']
                    lengths = tuple(map(len, OPERATION_PATTERNS[pending['operation']]))
                    if type(actual) is not int or not 1 <= actual <= pending['reserved_gets']:
                        _fail('ACTUAL_GETS_INVALID')
                    if outcome == 'SUCCESS' and actual not in lengths:
                        _fail('ACTUAL_GETS_INVALID')
                    state['completed'].append(dict(**pending, completed_at=now, after_head_sha256=digest,
                        account_after_head_sha256=body['account_after_head_sha256'], actual_gets=actual, outcome=outcome))
                    state['pending'] = None
                    state['last_outcome'] = outcome
                    state['review_required'] = outcome in ('AUTH_DENIED','REVIEW_REQUIRED')
                    state['next_allowed_at'] = now + max(MIN_COOLDOWN, delay)
                elif kind == 'INTERRUPTED' and set(body) == {'kind','evaluated_at','token','expected_head','confirm_interrupted'}:
                    now = clock(body['evaluated_at']); pending = state['pending']
                    if body['confirm_interrupted'] is not True: _fail('CONFIRMATION_REQUIRED')
                    if pending is None or body['token'] != pending['token']: _fail('TOKEN_DISAGREEMENT')
                    if body['expected_head'] != previous: _fail('HEAD_DISAGREEMENT')
                    if now < state['last_evaluated_at']: _fail('CLOCK_REGRESSION')
                    state['completed'].append(dict(**pending, completed_at=now, after_head_sha256=digest,
                        account_after_head_sha256=None, actual_gets=None, outcome='INTERRUPTED_UNKNOWN'))
                    state['pending'] = None; state['last_outcome'] = 'INTERRUPTED_UNKNOWN'
                    state['next_allowed_at'] = max(state['next_allowed_at'], now + INTERRUPTED_COOLDOWN)
                    state['interruptions'] += 1; state['review_required'] = True
                elif kind == 'RECOVERY' and set(body) == {
                        'kind','policy','evaluated_at','expected_head','account_sha256',
                        'blocked_session_head_sha256','blocked_outcome','owner_sha256',
                        'confirm_block_reviewed','confirm_uncertainty_preserved'}:
                    now = clock(body['evaluated_at'])
                    if body['policy'] != RECOVERY_POLICY: _fail('RECOVERY_POLICY_INVALID')
                    if body['expected_head'] != previous: _fail('HEAD_DISAGREEMENT')
                    if state['pending'] is not None: _fail('PENDING_REVIEW')
                    if not state['review_required'] or not state['completed']:
                        _fail('RECOVERY_NOT_REQUIRED')
                    if now < state['last_evaluated_at']: _fail('CLOCK_REGRESSION')
                    last = state['completed'][-1]
                    _digest(body['account_sha256'], 'ACCOUNT_DIGEST_INVALID')
                    _digest(body['blocked_session_head_sha256'], 'HEAD_INVALID')
                    _digest(body['owner_sha256'], 'OWNER_MARKER_INVALID')
                    if (body['account_sha256'] != last['account_sha256'] or
                            body['blocked_session_head_sha256'] != last['after_head_sha256'] or
                            body['blocked_outcome'] != last['outcome'] or
                            body['blocked_outcome'] not in ('AUTH_DENIED','REVIEW_REQUIRED','INTERRUPTED_UNKNOWN')):
                        _fail('RECOVERY_SCOPE_DISAGREEMENT')
                    if (body['confirm_block_reviewed'] is not True or
                            body['confirm_uncertainty_preserved'] is not True):
                        _fail('CONFIRMATION_REQUIRED')
                    if state['recoveries'] >= MAX_RECOVERIES: _fail('RECOVERY_CAP')
                    state['review_required'] = False
                    state['recoveries'] += 1
                    state['last_recovery'] = dict(recovered_at=now,
                        account_sha256=body['account_sha256'],
                        blocked_session_head_sha256=last['after_head_sha256'],
                        blocked_outcome=last['outcome'], recovery_head_sha256=digest)
                else:
                    _fail('PAYLOAD_INVALID')
                state['last_evaluated_at'] = now
            state['head_sha256'] = digest; state['events'] = index
        return state

    def inspect(self):
        self._path_check()
        if not self.path.exists(): state = self._empty()
        else:
            with closing(self._connect()) as db:
                with _transaction(db): state = self._load(db)
        completed = state.pop('completed'); pending = state.pop('pending')
        operation_counts = {name: sum(row['operation'] == name for row in completed) for name in OPERATIONS}
        account_count = len({row['account_sha256'] for row in completed})
        return dict(state, provider_sha256=self.provider_digest, operation_counts=operation_counts,
                    completed_sessions=len(completed), completed_account_count=account_count,
                    pending_token=None if pending is None else pending['token'],
                    pending_operation=None if pending is None else pending['operation'],
                    min_post_result_cooldown_seconds=MIN_COOLDOWN, automatic_retry=False,
                    recovery_policy=RECOVERY_POLICY, automatic_recovery=False,
                    uncertainty_preserved=True,
                    local_provider_scope_coordinated=bool(completed), broker_wide_quota_verified=False,
                    distributed_ownership_verified=False, ready_for_routing=False, release_approved=False,
                    limitations='One explicitly shared local provider-scope journal for cooperating callers only. It cannot discover another process using another path, credential, host or machine and does not attest provider quotas, source, coverage, funds, routing or release.')

    def history(self):
        self._path_check()
        if not self.path.exists(): return ()
        with closing(self._connect()) as db:
            with _transaction(db): state = self._load(db)
        return tuple(dict(row) for row in state['completed'])

    def preflight(self, *, admission, expected_head=None):
        if expected_head is not None: _digest(expected_head, 'HEAD_INVALID')
        self._path_check()
        if not self.path.exists(): state = self._empty()
        else:
            with closing(self._connect()) as db:
                with _transaction(db): state = self._load(db)
        now = clock(admission()); self._admit(state, now)
        if expected_head is not None and state['head_sha256'] != expected_head: _fail('HEAD_CHANGED')
        return state['head_sha256']

    def recovery_receipt(self):
        """Cold-replay the latest exact recovery without granting authority.

        The write-side return from :meth:`recover_review_block` is transport,
        not durable evidence.  This read-only receipt exposes only retained
        digests and conservative state needed to prove one exact unblock.
        """
        self._path_check()
        if not self.path.exists(): _fail('RECOVERY_MISSING')
        with closing(self._connect()) as db:
            with _transaction(db):
                db.execute('BEGIN'); state = self._load(db)
        recovery = state['last_recovery']
        if recovery is None: _fail('RECOVERY_MISSING')
        pending = state['pending']
        return dict(recovery, head_sha256=state['head_sha256'],
            recoveries=state['recoveries'], sessions=state['sessions'],
            last_evaluated_at=state['last_evaluated_at'],
            next_allowed_at=state['next_allowed_at'],
            review_required=state['review_required'],
            pending_token=None if pending is None else pending['token'],
            exact_recovery_replayed=True, read_only=True,
            uncertainty_preserved=True, history_rewritten=False,
            session_capacity_reclaimed=False, admission_reserved=False,
            automatic_retry=False, automatic_continuation=False,
            broker_wide_quota_verified=False,
            distributed_ownership_verified=False, ready_for_routing=False,
            live_orders_enabled=False, money_movement_enabled=False,
            release_approved=False)

    def ownership(self):
        return _ProviderOwnership(self)

    def _owned(self, owner):
        if type(owner) is not _ProviderOwnership or owner.budget is not self: _fail('OWNER_REQUIRED')
        owner.validate()

    def begin(self, *, account_id, account_before_head_sha256, operation, admission, ownership, expected_head=None):
        account = _uuid(account_id); account_head = _digest(account_before_head_sha256, 'ACCOUNT_HEAD_INVALID')
        if type(operation) is not str or operation not in OPERATIONS: _fail('OPERATION_INVALID')
        if expected_head is not None: _digest(expected_head, 'HEAD_INVALID')
        self._owned(ownership)
        with self._write_connection() as db:
            with _transaction(db):
                state = self._load(db); self._owned(ownership); now = clock(admission()); self._admit(state, now)
                if expected_head is not None and state['head_sha256'] != expected_head: _fail('HEAD_CHANGED')
                body = dict(kind='BEGIN', evaluated_at=now, account_sha256=hashlib.sha256(account.encode()).hexdigest(),
                    account_before_head_sha256=account_head, operation=operation,
                    reserved_gets=max(map(len, OPERATION_PATTERNS[operation])), owner_sha256=ownership.identity())
                token = self._append(db, state['events'] + 1, body, state['head_sha256']); self._load(db)
                if clock(admission()) < now: _fail('CLOCK_REGRESSION')
                self._owned(ownership)
            self._active_completion = (token, ownership, ownership.lease)
            return token

    def finish(self, token, *, account_after_head_sha256, actual_gets, admission,
               ownership, status_code=None, transport_error=None, retry_after=None):
        after = _digest(account_after_head_sha256, 'ACCOUNT_HEAD_INVALID'); self._owned(ownership)
        with self._write_connection() as db:
            with _transaction(db):
                state = self._load(db); pending = state['pending']
                if pending is None or token != pending['token']: _fail('TOKEN_DISAGREEMENT')
                active = self._active_completion
                if active is None or active[0] != token or active[1] is not ownership or active[2] is not ownership.lease:
                    _fail('ORIGINAL_LEASE_REQUIRED')
                if pending['owner_sha256'] != ownership.identity(): _fail('OWNER_SCOPE_CHANGED')
                now = clock(admission())
                if now < state['last_evaluated_at']: _fail('CLOCK_REGRESSION')
                result = classify(status_code=status_code, transport_error=transport_error,
                                  retry_after=retry_after, evaluated_at=now)
                outcome = 'SUCCESS' if result['outcome'] == 'FOUND' else result['outcome']
                body = dict(kind='RESULT', evaluated_at=now, token=token, outcome=outcome,
                    delay=result['retry_after_seconds'], account_after_head_sha256=after, actual_gets=actual_gets)
                head = self._append(db, state['events'] + 1, body, state['head_sha256']); self._load(db)
                if clock(admission()) < now: _fail('CLOCK_REGRESSION')
                self._owned(ownership)
            self._active_completion = None
            return head

    def interrupt(self, token, *, expected_head, confirm_interrupted=False, admission):
        _digest(token, 'TOKEN_INVALID'); _digest(expected_head, 'HEAD_INVALID')
        if confirm_interrupted is not True: _fail('CONFIRMATION_REQUIRED')
        with self.ownership() as owner:
            with self._write_connection() as db:
                with _transaction(db):
                    state = self._load(db); self._owned(owner); now = clock(admission())
                    pending = state['pending']
                    if state['head_sha256'] != expected_head: _fail('HEAD_DISAGREEMENT')
                    if pending is None or pending['token'] != token: _fail('TOKEN_DISAGREEMENT')
                    if pending['owner_sha256'] != owner.identity(): _fail('OWNER_SCOPE_CHANGED')
                    body = dict(kind='INTERRUPTED', evaluated_at=now, token=token,
                                expected_head=expected_head, confirm_interrupted=True)
                    head = self._append(db, state['events'] + 1, body, state['head_sha256']); self._load(db)
                    if clock(admission()) < now: _fail('CLOCK_REGRESSION')
                    self._owned(owner)
                return dict(head_sha256=head, interruption_recorded=True,
                            automatic_retry=False, ready_for_routing=False)

    def recover_review_block(self, *, expected_head, expected_account_id,
            confirm_block_reviewed=False, confirm_uncertainty_preserved=False,
            admission, ownership):
        """Append one reviewed unblock without shortening cooldown or erasing history."""
        head = _digest(expected_head, 'HEAD_INVALID')
        account = _uuid(expected_account_id)
        if confirm_block_reviewed is not True or confirm_uncertainty_preserved is not True:
            _fail('CONFIRMATION_REQUIRED')
        self._owned(ownership)
        with self._write_connection() as db:
            with _transaction(db):
                state = self._load(db); self._owned(ownership); now = clock(admission())
                if state['head_sha256'] != head: _fail('HEAD_DISAGREEMENT')
                if state['pending'] is not None: _fail('PENDING_REVIEW')
                if not state['review_required'] or not state['completed']:
                    _fail('RECOVERY_NOT_REQUIRED')
                if now < state['last_evaluated_at']: _fail('CLOCK_REGRESSION')
                last = state['completed'][-1]
                account_sha256 = hashlib.sha256(account.encode()).hexdigest()
                if account_sha256 != last['account_sha256']:
                    _fail('RECOVERY_SCOPE_DISAGREEMENT')
                body = dict(kind='RECOVERY', policy=RECOVERY_POLICY,
                    evaluated_at=now, expected_head=head,
                    account_sha256=account_sha256,
                    blocked_session_head_sha256=last['after_head_sha256'],
                    blocked_outcome=last['outcome'], owner_sha256=ownership.identity(),
                    confirm_block_reviewed=True, confirm_uncertainty_preserved=True)
                recovered_head = self._append(db, state['events'] + 1, body, head)
                recovered = self._load(db)
                if clock(admission()) < now: _fail('CLOCK_REGRESSION')
                self._owned(ownership)
            return dict(mode='PAPER_PROVIDER_READ_BUDGET_REVIEWED_RECOVERY',
                status='REVIEW_REQUIRED', head_sha256=recovered_head,
                blocked_outcome=last['outcome'], review_block_cleared=True,
                next_allowed_at=recovered['next_allowed_at'],
                cooldown_shortened=False, uncertainty_preserved=True,
                history_rewritten=False, session_capacity_reclaimed=False,
                admission_reserved=False, automatic_retry=False,
                automatic_continuation=False, broker_wide_quota_verified=False,
                distributed_ownership_verified=False, ready_for_routing=False,
                live_orders_enabled=False, money_movement_enabled=False,
                release_approved=False)


# Preserve immutable in-process readers for exact completion proofs.  Runtime
# callers can inject a writer seam, but cannot replace the cold semantic reads
# used to decide whether that writer actually committed.
_TRUSTED_INSPECT = PaperProviderReadBudget.inspect
_TRUSTED_HISTORY = PaperProviderReadBudget.history


class _ProviderOwnership:
    def __init__(self, budget):
        self.budget = budget
        self.budget_binding = budget._capture_binding()
        bound_path = self.budget_binding[0]
        self.path = bound_path.with_name(bound_path.name + '.owner.lock')
        self.fd = None; self.lease = None; self.directory_identity = None
        self.entry_parent_identity = None
        self.process_owner = ProcessOwnerClaim(self.path)

    def validate(self):
        self.budget._require_binding(self.budget_binding)
        if (self.fd is None or self.directory_identity is None or
                self.entry_parent_identity is None): _fail('OWNER_REQUIRED')
        if not owner_entry_parent_matches(self.path.parent.parent,
                self.entry_parent_identity):
            _fail('OWNER_FILE_CHANGED')
        if not owner_directory_matches(self.path.parent, self.directory_identity):
            _fail('OWNER_FILE_CHANGED')
        try:
            if self.path.is_symlink(): _fail('OWNER_FILE_CHANGED')
            current, opened = self.path.stat(), os.fstat(self.fd)
            directory = self.path.parent.stat()
        except OSError:
            _fail('OWNER_FILE_CHANGED')
        if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1 or opened.st_size != 1 or
                (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino) or
                not posix_owner_file_safe(current) or
                not posix_owner_file_safe(opened) or
                not posix_owner_directory_safe(directory) or
                not owner_marker_valid(self.fd)):
            _fail('OWNER_FILE_CHANGED')
        if not owner_directory_matches(self.path.parent, self.directory_identity):
            _fail('OWNER_FILE_CHANGED')
        if not owner_entry_parent_matches(self.path.parent.parent,
                self.entry_parent_identity):
            _fail('OWNER_FILE_CHANGED')

    def identity(self):
        self.validate(); info = os.fstat(self.fd)
        return sha(dict(journal_path=str(self.budget_binding[0]),
                        lock_device=info.st_dev, lock_inode=info.st_ino))

    def __enter__(self):
        if self.fd is not None: _fail('OWNER_ALREADY_HELD')
        self.budget._require_binding(self.budget_binding)
        self.budget._path_check(self.budget_binding[0])
        if self.path.is_symlink(): _fail('OWNER_SYMLINK')
        claim_id = object()
        acquire_state = None
        fd = None
        try:
            acquire_state = self.process_owner.acquire(claim_id)
            if acquire_state is not True:
                acquire_state = False
                _fail('OWNER_BUSY_OR_UNAVAILABLE')
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.directory_identity = owner_directory_identity(self.path.parent)
            self.entry_parent_identity = owner_entry_parent_identity(
                self.path.parent.parent)
            if (self.directory_identity is None or
                    self.entry_parent_identity is None):
                _fail('OWNER_FILE_INVALID')
            fd, created = open_owner_file(self.path)
            if not prepare_owner_file(self.path, fd, created,
                    self.directory_identity, self.entry_parent_identity):
                _fail('OWNER_FILE_INVALID')
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.fd = fd; self.validate(); self.lease = object(); return self
        except BaseException as error:
            if acquire_state is False:
                raise
            if acquire_state is True:
                self.fd = None; self.directory_identity = None
                self.entry_parent_identity = None
            cleanup_error = close_owner_resources(
                fd, self.process_owner, claim_id)
            if cleanup_error is not None:
                if preserve_process_control_after_finalization_failure(
                        error, cleanup_error):
                    raise
                raise cleanup_error
            if isinstance(error, OSError): _fail('OWNER_BUSY_OR_UNAVAILABLE')
            raise

    def __exit__(self, *args):
        fd = self.fd
        if fd is None:
            return
        exit_error = None
        try:
            # Retain the opened ownership proof through caller finalization;
            # a replaced pathname must not turn a completed read into success.
            self.validate()
        except BaseException as error:
            exit_error = error
        finally:
            self.fd = None; self.directory_identity = None
            self.entry_parent_identity = None
            try:
                os.close(fd)
            except BaseException:
                if exit_error is None:
                    raise
            finally:
                self.process_owner.release()
        if exit_error is not None:
            raise exit_error
