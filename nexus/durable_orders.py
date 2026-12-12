"""Transactional, replay-validated offline order journal. No broker IO.

Requests verify retained command history and use replay-validated checkpoints.
Fresh processes replay prefixes before accepting cached state.
No positions or account balances are inferred from reference-notional fills.
"""
import copy
import hashlib
import json
import math
import os
import sqlite3
import stat
from contextlib import ExitStack, closing, contextmanager
from decimal import Decimal
from pathlib import Path
from nexus.order_gateway import OrderGateway
from nexus.order_accounting import (AccountingOrderGateway, MAX_ARCHIVED_INTENTS, MAX_ARCHIVE_BATCHES,
    MAX_RETIRED_ORDER_ID_FINGERPRINTS, RETIRED_ID_POLICY, retired_id_set_sha256)
from nexus import emergency_intent, execution_portfolio, order_checkpoints
from nexus.execution_capacity import report as capacity_report, CONTROL_RESERVE

MAX_COMMANDS = 10000
MAX_RETAINED_COMMANDS = 100000
MAX_PORTFOLIO_SNAPSHOT_ROWS = MAX_RETAINED_COMMANDS*4+256
MAX_STARTUP_JOURNAL_BYTES = 256*1024*1024
DB_BUSY_TIMEOUT_MS = 10_000
ROTATION_MARKER = 'nexus-order-rotation.intent'
METHODS = frozenset(('submit', 'submit_reducing', 'simulate_event', 'cancel', 'emergency_halt', 'reset', 'initialize_account', 'simulate_priced_fill', 'link_portfolio', 'set_execution_terms', 'expire_order', 'simulate_quote_fill', 'expire_due', 'archive_terminal', 'bind_replacement_epoch'))
SAFETY_METHODS = frozenset(('emergency_halt','cancel','expire_order','expire_due'))
MAX_COMMAND_ARGUMENT_NODES = 1024
MAX_COMMAND_ARGUMENT_DEPTH = 16


def _require_exact_command_value(value, *, depth=0, budget=None):
    """Reject polymorphic command values before storage or state access.

    Durable commands must apply the same scalar literals that JSON retains for
    cold replay.  Bounded exact built-ins prevent a caller subclass from
    presenting one value to warm validation and serializing a different one.
    """
    if budget is None:budget=[MAX_COMMAND_ARGUMENT_NODES]
    budget[0]-=1
    if budget[0]<0 or depth>MAX_COMMAND_ARGUMENT_DEPTH:
        raise ValueError('ORDER_COMMAND_ARGUMENT_INVALID')
    kind=type(value)
    if value is None or kind in (bool,int,str):return
    if kind is float:
        if math.isfinite(value):return
        raise ValueError('ORDER_COMMAND_ARGUMENT_INVALID')
    if kind in (tuple,list):
        for item in value:_require_exact_command_value(item,depth=depth+1,budget=budget)
        return
    if kind is dict:
        for key,item in value.items():
            if type(key) is not str:raise ValueError('ORDER_COMMAND_ARGUMENT_INVALID')
            _require_exact_command_value(item,depth=depth+1,budget=budget)
        return
    raise ValueError('ORDER_COMMAND_ARGUMENT_INVALID')


def _database_busy(error):
    code=getattr(error,'sqlite_errorcode',None)
    return (code in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED) or
        any(word in str(error).lower() for word in ('busy','locked')))


def _busy():raise ValueError('ORDER_JOURNAL_DATABASE_BUSY') from None


def _state_snapshot(gateway):
    return (gateway.halted,gateway.portfolio_linked,json.dumps([
        gateway.intents,gateway.archived_intents,gateway.archive_batches,
        gateway.archival_boundary,gateway.epoch_lineage,
        gateway.retired_order_id_fingerprints,gateway.account,
        gateway.order_terms,sorted((str(key),value) for key,value in gateway.executions.items()),
        sorted((str(key),value) for key,value in gateway.quote_events.items()),
        sorted((str(key),value) for key,value in gateway.no_fill_events.items())],sort_keys=True))


@contextmanager
def _transaction(db):
    """Normalize bounded statement/final-commit contention without retry."""
    try:
        with db:yield
    except sqlite3.OperationalError as error:
        if _database_busy(error):_busy()
        raise


class _OrderRootIdentity:
    """One physical storage root plus a fail-closed public-path identity fence."""
    def __init__(self, configured_path, *, create):
        configured_path=Path(configured_path)
        parent=configured_path.parent
        if create:
            try:parent.mkdir(parents=True,exist_ok=True)
            except FileExistsError:pass
            except OSError:raise ValueError('ORDER_STORAGE_ROOT_UNAVAILABLE') from None
        try:before=parent.lstat()
        except FileNotFoundError:
            if create:raise ValueError('ORDER_STORAGE_ROOT_UNAVAILABLE') from None
            # Retain the absent public parent as an identity fence. A caller
            # inspecting first-launch state must not silently follow a parent
            # that appears (or is retargeted) during the observation.
            self.path=configured_path;self.parent=parent;self.observed=None
            return
        if stat.S_ISLNK(before.st_mode):raise ValueError('ORDER_STORAGE_ROOT_SYMLINK')
        if not stat.S_ISDIR(before.st_mode):raise ValueError('ORDER_STORAGE_ROOT_DIRECTORY_REQUIRED')
        try:
            resolved=parent.resolve(strict=True)
            after=parent.lstat()
        except OSError:raise ValueError('ORDER_STORAGE_ROOT_CHANGED') from None
        if stat.S_ISLNK(after.st_mode) or not os.path.samestat(before,after):
            raise ValueError('ORDER_STORAGE_ROOT_CHANGED')
        self.path=resolved/configured_path.name
        self.parent=parent
        self.observed=before

    def require_current(self):
        if self.observed is None:
            try:self.parent.lstat()
            except FileNotFoundError:return
            except OSError:raise ValueError('ORDER_STORAGE_ROOT_CHANGED') from None
            raise ValueError('ORDER_STORAGE_ROOT_CHANGED')
        try:current=self.parent.lstat()
        except OSError:raise ValueError('ORDER_STORAGE_ROOT_CHANGED') from None
        if stat.S_ISLNK(current.st_mode) or not os.path.samestat(self.observed,current):
            raise ValueError('ORDER_STORAGE_ROOT_CHANGED')


class _StartupRecoveryBinding:
    """Private identity and content lease carried across cold observations."""
    __slots__=('root','leaf','image','intent_requested')
    def __init__(self,root,leaf,image,intent_requested):
        self.root=root;self.leaf=leaf;self.image=image
        self.intent_requested=intent_requested

    @staticmethod
    def _same_identity(left,right):
        if left is None or right is None:return left is right
        # ``samestat`` binds only device and inode.  A filesystem may recycle
        # an unlinked inode between the two cold-start observations, including
        # for a byte-identical replacement journal.  Bind the stable stat
        # samples as well so a recycled device/inode is rejected whenever its
        # captured metadata differs. Matching samples are not proof of physical
        # continuity on every filesystem.
        return (os.path.samestat(left,right) and
            left.st_mode==right.st_mode and
            left.st_nlink==right.st_nlink and
            left.st_size==right.st_size and
            left.st_mtime_ns==right.st_mtime_ns and
            left.st_ctime_ns==right.st_ctime_ns)

    def matches(self,other):
        return (type(other) is _StartupRecoveryBinding and
            self._same_identity(self.root,other.root) and
            self._same_identity(self.leaf,other.leaf) and
            self.image==other.image and
            self.intent_requested is other.intent_requested)


def _startup_journal_image(path,expected):
    """Hash one bounded, no-follow regular journal through its exact inode."""
    flags=(os.O_RDONLY | getattr(os,'O_CLOEXEC',0) |
        getattr(os,'O_NOFOLLOW',0) | getattr(os,'O_NONBLOCK',0) |
        getattr(os,'O_BINARY',0))
    descriptor=None
    try:
        before=path.lstat()
        if (stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode) or
                before.st_nlink!=1 or not os.path.samestat(expected,before)):
            raise ValueError('ORDER_HISTORY_CHANGED')
        descriptor=os.open(path,flags)
        opened=os.fstat(descriptor)
        if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink!=1 or
                not os.path.samestat(expected,opened) or
                opened.st_size>MAX_STARTUP_JOURNAL_BYTES):
            raise ValueError('ORDER_HISTORY_CHANGED')
        digest=hashlib.sha256();total=0
        while True:
            block=os.read(descriptor,1024*1024)
            if not block:break
            total+=len(block)
            if total>MAX_STARTUP_JOURNAL_BYTES:
                raise ValueError('ORDER_HISTORY_CHANGED')
            digest.update(block)
        after=path.lstat()
        if (stat.S_ISLNK(after.st_mode) or not stat.S_ISREG(after.st_mode) or
                after.st_nlink!=1 or not os.path.samestat(opened,after)):
            raise ValueError('ORDER_HISTORY_CHANGED')
        return total,digest.digest()
    except OSError:raise ValueError('ORDER_HISTORY_CHANGED') from None
    finally:
        if descriptor is not None:os.close(descriptor)


def _require_startup_sidecars_absent(path):
    """Cold admission accepts only a sidecar-free rollback-journal main file."""
    for suffix in ('-journal','-wal','-shm'):
        try:Path(str(path)+suffix).lstat()
        except FileNotFoundError:continue
        except OSError:raise ValueError('ORDER_HISTORY_CHANGED') from None
        raise ValueError('ORDER_HISTORY_JOURNAL_MODE_UNSUPPORTED')


class _MutableOrderLeaf:
    """Retain one regular, single-link journal leaf across a write."""
    def __init__(self,path,root_guard):
        self.path=Path(path);self.root_guard=root_guard
        root_guard.require_current()
        try:observed=self.path.lstat()
        except FileNotFoundError:
            flags=os.O_RDWR|os.O_CREAT|os.O_EXCL
            flags|=getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_BINARY',0)
            try:fd=os.open(self.path,flags,0o600)
            except FileExistsError:
                observed=self._observe()
            except OSError:raise ValueError('ORDER_HISTORY_CHANGED') from None
            else:
                try:
                    opened=os.fstat(fd)
                    observed=self._observe()
                    if not os.path.samestat(opened,observed):
                        raise ValueError('ORDER_HISTORY_CHANGED')
                finally:os.close(fd)
        self._require_valid(observed)
        try:resolved=self.path.resolve(strict=True)
        except OSError:raise ValueError('ORDER_HISTORY_CHANGED') from None
        after=self._observe()
        self._require_valid(after)
        if not os.path.samestat(observed,after):
            raise ValueError('ORDER_HISTORY_CHANGED')
        root_guard.require_current()
        self.observed=observed;self.resolved=resolved

    def _observe(self):
        try:return self.path.lstat()
        except OSError:raise ValueError('ORDER_HISTORY_CHANGED') from None

    @staticmethod
    def _require_valid(observed):
        if stat.S_ISLNK(observed.st_mode):raise ValueError('ORDER_HISTORY_SYMLINK')
        if not stat.S_ISREG(observed.st_mode):
            raise ValueError('ORDER_HISTORY_REGULAR_FILE_REQUIRED')
        if observed.st_nlink!=1:raise ValueError('ORDER_HISTORY_SINGLE_LINK_REQUIRED')

    def require_current(self):
        self.root_guard.require_current()
        current=self._observe()
        if (stat.S_ISLNK(current.st_mode) or not stat.S_ISREG(current.st_mode) or
                current.st_nlink!=1 or
                not os.path.samestat(self.observed,current)):
            raise ValueError('ORDER_HISTORY_CHANGED')
        try:resolved=self.path.resolve(strict=True)
        except OSError:raise ValueError('ORDER_HISTORY_CHANGED') from None
        if resolved!=self.resolved:raise ValueError('ORDER_HISTORY_CHANGED')
        self.root_guard.require_current()

    def require_attached(self,db):
        self.require_current()
        try:
            attached=[Path(filename).resolve(strict=True)
                for _,name,filename in db.execute('PRAGMA database_list')
                if name=='main']
        except OSError:raise ValueError('ORDER_HISTORY_CONNECTION_MISMATCH') from None
        if len(attached)!=1 or attached[0]!=self.resolved:
            raise ValueError('ORDER_HISTORY_CONNECTION_MISMATCH')
        self.require_current()


class _GuardedOrderConnection(sqlite3.Connection):
    """SQLite connection carrying its exact write-side filesystem leases."""


class DurableOrderGateway:
    def __init__(self, path=None, checkpoints_enabled=True, rotation_recovery=False):
        if type(checkpoints_enabled) is not bool:raise ValueError('INVALID_CHECKPOINT_OPTION')
        if type(rotation_recovery) is not bool:raise ValueError('INVALID_ROTATION_RECOVERY_OPTION')
        self.path = Path(path) if path is not None else None
        self.checkpoints_enabled = checkpoints_enabled
        self.rotation_recovery = rotation_recovery
        self.restore_diagnostics = {}

    def _path(self):
        if self.path is not None:
            return self.path
        root = Path(os.environ.get('NEXUS_PORTABLE_DATA', str(Path.home()/'.nexus-operative')))
        return root.expanduser()/'order_lifecycle.sqlite3'

    def _require_rotation_clear(self,path=None):
        if self.rotation_recovery:return
        path=self._path() if path is None else Path(path)
        marker=path.parent/ROTATION_MARKER
        try:marker.lstat()
        except FileNotFoundError:return
        except OSError:raise ValueError('ORDER_ROTATION_STATE_UNAVAILABLE') from None
        raise ValueError('ORDER_ROTATION_RECOVERY_REQUIRED')

    def _require_stable_startup_absence(self,path,root_guard):
        """Require one read-only, unambiguous missing-history sample."""
        root_guard.require_current()
        self._require_rotation_clear(path)
        _require_startup_sidecars_absent(path)
        try:path.lstat()
        except FileNotFoundError:pass
        except OSError:raise ValueError('ORDER_HISTORY_CHANGED') from None
        else:raise ValueError('ORDER_HISTORY_CHANGED')
        root_guard.require_current()

    def _connect(self,path=None):
        path=self._path() if path is None else Path(path)
        root_guard=_OrderRootIdentity(path,create=True)
        path=root_guard.path
        root_guard.require_current();self._require_rotation_clear(path)
        leaf_guard=_MutableOrderLeaf(path,root_guard)
        db = None
        try:
            db = sqlite3.connect(leaf_guard.resolved,
                timeout=DB_BUSY_TIMEOUT_MS/1000,factory=_GuardedOrderConnection)
            db.order_leaf_guard=leaf_guard;db.order_root_guard=root_guard
            leaf_guard.require_attached(db)
            db.execute(f'PRAGMA busy_timeout={DB_BUSY_TIMEOUT_MS}')
            db.execute('PRAGMA synchronous=FULL')
            db.execute('''CREATE TABLE IF NOT EXISTS commands(
                sequence INTEGER PRIMARY KEY, payload TEXT NOT NULL)''')
            db.execute('CREATE TABLE IF NOT EXISTS order_checkpoints(sequence INTEGER PRIMARY KEY,prefix_sha256 TEXT NOT NULL,state_json TEXT NOT NULL)')
            leaf_guard.require_attached(db)
            return db
        except sqlite3.OperationalError as error:
            if db is not None:db.close()
            if _database_busy(error):_busy()
            raise
        except BaseException:
            if db is not None:db.close()
            raise

    @contextmanager
    def _read_connection(self,path=None,root_guard=None):
        path=self._path() if path is None else Path(path)
        root_guard=_OrderRootIdentity(path,create=False) if root_guard is None else root_guard
        path=root_guard.path
        root_guard.require_current()
        self._require_rotation_clear(path)
        try:observed=path.lstat()
        except FileNotFoundError:
            yield None
            return
        if stat.S_ISLNK(observed.st_mode):raise ValueError('ORDER_HISTORY_SYMLINK')
        if not stat.S_ISREG(observed.st_mode):raise ValueError('ORDER_HISTORY_REGULAR_FILE_REQUIRED')
        if observed.st_nlink!=1:raise ValueError('ORDER_HISTORY_SINGLE_LINK_REQUIRED')
        def require_current():
            try:current=path.lstat()
            except OSError:raise ValueError('ORDER_HISTORY_CHANGED') from None
            if (stat.S_ISLNK(current.st_mode) or not stat.S_ISREG(current.st_mode) or
                    current.st_nlink!=1 or not os.path.samestat(observed,current)):
                raise ValueError('ORDER_HISTORY_CHANGED')
        db=None
        try:
            try:resolved=path.resolve(strict=True)
            except OSError:raise ValueError('ORDER_HISTORY_CHANGED') from None
            require_current()
            db=sqlite3.connect(resolved.as_uri()+'?mode=ro',uri=True,
                timeout=DB_BUSY_TIMEOUT_MS/1000)
            db.execute(f'PRAGMA busy_timeout={DB_BUSY_TIMEOUT_MS}')
            db.execute('BEGIN')
            root_guard.require_current()
            require_current()
            yield db
            require_current()
            root_guard.require_current()
        except sqlite3.OperationalError as error:
            if _database_busy(error):_busy()
            raise
        finally:
            if db is not None:db.close()

    def _read_restore(self, db, *, compare_portfolio=False, path=None, root_guard=None):
        if db is None:
            self.restore_diagnostics=dict(checkpoint_sequence=0,prefix_replayed=0,tail_replayed=0,cache_hit=False)
            return AccountingOrderGateway(clock=lambda:0),0
        gateway,count=self._restore(db)
        if compare_portfolio and gateway.portfolio_linked:
            path=self._path() if path is None else Path(path)
            if root_guard is not None:root_guard.require_current()
            portfolio=execution_portfolio.attach_read_only(db,path.parent/'paper_portfolio.sqlite3')
            execution_portfolio.compare_linked(portfolio,gateway)
            if root_guard is not None:root_guard.require_current()
        return gateway,count

    def _restore(self, db):
        rows = db.execute('SELECT sequence,payload FROM commands ORDER BY sequence').fetchmany(MAX_RETAINED_COMMANDS+1)
        if len(rows)>MAX_RETAINED_COMMANDS:raise ValueError('RETAINED_COMMAND_HISTORY_CAP_EXCEEDED')
        if any(type(sequence) is not int or sequence!=expected for expected,(sequence,_) in enumerate(rows,1)):
            raise ValueError('ORDER_JOURNAL_RECOVERY_FAILED')
        def replay(commands,gateway=None):
            if gateway is None:gateway=AccountingOrderGateway(clock=lambda:0)
            try:
                for sequence,payload in commands:
                    command=json.loads(payload)
                    if command['method'] not in METHODS:raise ValueError('INVALID_COMMAND')
                    if command['method']=='archive_terminal' and (len(command['args'])!=2 or command['args'][1]!=sequence):
                        raise ValueError('INVALID_ARCHIVE_BOUNDARY')
                    if (gateway.portfolio_linked and command['method']=='simulate_event' and
                            (command['kwargs'].get('kind') or
                             (command['args'][3] if len(command['args'])>3 else None))=='FILL'):
                        raise ValueError('LINKED_ACCOUNT_REQUIRES_PRICED_FILLS')
                    getattr(gateway,command['method'])(*command['args'],**command['kwargs'])
            except (ValueError,TypeError,KeyError,AttributeError) as exc:
                raise ValueError('ORDER_JOURNAL_RECOVERY_FAILED') from exc
            return gateway
        if self.checkpoints_enabled:
            gateway,self.restore_diagnostics=order_checkpoints.restore(db,rows,replay)
        else:
            gateway=replay(rows)
            self.restore_diagnostics=dict(checkpoint_sequence=0,prefix_replayed=len(rows),tail_replayed=0,cache_hit=False)
        if len(rows)-gateway.archival_boundary>MAX_COMMANDS:raise ValueError('ORDER_JOURNAL_CAP_EXCEEDED')
        return gateway,len(rows)

    def _call(self, method, *args, **kwargs):
        return self._call_many(((method,args,kwargs),))[0]

    def _call_many(self,steps,execution_clock=None):
        if execution_clock is not None and not callable(execution_clock):raise ValueError('INVALID_EXECUTION_CLOCK')
        steps=tuple(steps)
        if not steps or len(steps)>4:raise ValueError('INVALID_ORDER_TRANSACTION_SIZE')
        prepared=[]
        for step in steps:
            if (type(step) is not tuple or len(step)!=3 or type(step[0]) is not str or
                    type(step[1]) is not tuple or type(step[2]) is not dict):
                raise ValueError('ORDER_COMMAND_ARGUMENT_INVALID')
            method,args,kwargs=step
            if method not in METHODS:raise ValueError('INVALID_COMMAND')
            budget=[MAX_COMMAND_ARGUMENT_NODES]
            _require_exact_command_value(args,budget=budget)
            _require_exact_command_value(kwargs,budget=budget)
            payload=json.dumps(dict(method=method,args=args,kwargs=kwargs),allow_nan=False)
            command=json.loads(payload)
            prepared.append((command['method'],command['args'],command['kwargs'],payload))
        root_guard=_OrderRootIdentity(self._path(),create=True)
        path=root_guard.path
        root_guard.require_current()
        cut_guarded=any(step[0] in ('submit','submit_reducing','simulate_event','simulate_priced_fill','simulate_quote_fill') for step in steps)
        def require_cut_clear():
            """Revoke stale mutation authority at every transactional seam."""
            root_guard.require_current()
            try:cut=emergency_intent.requested(path)
            except (ValueError,OSError):cut=True
            if cut:raise ValueError('EMERGENCY_CUT_REQUESTED')
            root_guard.require_current()
        if cut_guarded:require_cut_clear()
        if len(prepared)>1:
            if [step[0] for step in prepared]!=['submit','set_execution_terms','simulate_quote_fill','cancel']:
                raise ValueError('INVALID_QUOTE_ORDER_TRANSACTION')
            if len({step[1][0] for step in prepared})!=1:raise ValueError('QUOTE_ORDER_TRANSACTION_ID_MISMATCH')
        with closing(self._connect(path)) as db,ExitStack() as entry_guards:
            leaf_guard=getattr(db,'order_leaf_guard',None)
            if not isinstance(leaf_guard,_MutableOrderLeaf):
                raise ValueError('ORDER_HISTORY_CONNECTION_MISMATCH')
            leaf_guard.require_attached(db)
            with _transaction(db):
                db.execute('BEGIN IMMEDIATE')
                # Linearize ordinary mutation against the independent latch
                # after any SQLite wait. A cut published first must win.
                if cut_guarded:require_cut_clear()
                gateway,count=self._restore(db)
                leaf_guard.require_attached(db)
                portfolio=None
                # A linked quote fill must sample its runtime clock only after
                # both durable stores are writable. Otherwise a portfolio-lock
                # wait can age an already sampled quote into a stale fill.
                if (execution_clock is not None and gateway.portfolio_linked and
                        any(method=='simulate_quote_fill' for method,_,_,_ in prepared)):
                    portfolio=execution_portfolio.attach(
                        db,path.parent/'paper_portfolio.sqlite3')
                    execution_portfolio.reserve_writer(portfolio)
                    root_guard.require_current()
                evaluated_prepared=[]
                for method,args,kwargs,payload in prepared:
                    if method=='simulate_quote_fill' and execution_clock is not None:
                        if cut_guarded:require_cut_clear()
                        evaluated=execution_clock()
                        try:valid=type(evaluated) in (int,float) and math.isfinite(evaluated)
                        except OverflowError:valid=False
                        if not valid:raise ValueError('INVALID_EXECUTION_CLOCK_SAMPLE')
                        if len(args)>8:args=(*args[:8],evaluated,*args[9:])
                        else:kwargs={**kwargs,'evaluated_at':evaluated}
                        payload=json.dumps(dict(method=method,args=args,kwargs=kwargs),allow_nan=False)
                        command=json.loads(payload);args=command['args'];kwargs=command['kwargs']
                        if cut_guarded:require_cut_clear()
                    evaluated_prepared.append((method,args,kwargs,payload))
                prepared=evaluated_prepared
                self._require_last_halt_reserve(db,gateway,count,prepared)
                if (portfolio is None and
                        any(method not in SAFETY_METHODS
                            for method,_,_,_ in prepared)):
                    portfolio=execution_portfolio.attach(
                        db,path.parent/'paper_portfolio.sqlite3')
                    root_guard.require_current()
                results=[]
                for method,args,kwargs,payload in prepared:
                    if cut_guarded:require_cut_clear()
                    leaf_guard.require_attached(db)
                    result,count=self._apply(db,portfolio,gateway,count,method,args,kwargs,payload,entry_guards)
                    results.append(result)
                # A cut published by or during the final mutation must still
                # win before SQLite can commit the order and linked portfolio.
                if cut_guarded:require_cut_clear()
                if portfolio is not None:portfolio.require_current()
                leaf_guard.require_attached(db)
                root_guard.require_current()
            # The order and linked portfolio commit before ExitStack releases
            # the settings writer reservation held by any admitted BUY fill.
        return results

    def _require_last_halt_reserve(self,db,gateway,count,prepared):
        if (count+len(prepared)<MAX_RETAINED_COMMANDS and
                count-gateway.archival_boundary+len(prepared)<MAX_COMMANDS):
            return
        preview,preview_count=self._restore(db)
        if preview_count!=count:raise ValueError('ORDER_JOURNAL_RECOVERY_FAILED')
        for method,args,kwargs,_payload in prepared:
            active_count=count-preview.archival_boundary
            if method=='archive_terminal':args=(*args,count+1)
            if (preview.portfolio_linked and method=='simulate_event' and
                    (kwargs.get('kind') or (args[3] if len(args)>3 else None))=='FILL'):
                raise ValueError('LINKED_ACCOUNT_REQUIRES_PRICED_FILLS')
            before=_state_snapshot(preview)
            getattr(preview,method)(*args,**kwargs)
            after=_state_snapshot(preview)
            if before!=after:
                if (not preview.halted and
                        ((method!='archive_terminal' and active_count+1>=MAX_COMMANDS) or
                         count+1>=MAX_RETAINED_COMMANDS)):
                    raise ValueError('ORDER_JOURNAL_LAST_HALT_RESERVE')
                count+=1

    def _apply(self,db,portfolio,gateway,count,method,args,kwargs,payload,entry_guards):
        active_count=count-gateway.archival_boundary
        if method=='archive_terminal':
            args=(*args,count+1)
            payload=json.dumps(dict(method=method,args=args,kwargs=kwargs),allow_nan=False)
        linked=gateway.portfolio_linked
        portfolio_checked=linked and method not in SAFETY_METHODS
        if linked and method=='simulate_event' and (kwargs.get('kind') or (args[3] if len(args)>3 else None))=='FILL':
            raise ValueError('LINKED_ACCOUNT_REQUIRES_PRICED_FILLS')
        if portfolio_checked:
            if portfolio is None:raise ValueError('LINKED_PORTFOLIO_UNAVAILABLE')
            execution_portfolio.compare_linked(portfolio,gateway)
        before=_state_snapshot(gateway)
        result = getattr(gateway, method)(*args, **kwargs)
        after=_state_snapshot(gateway)
        if before != after:
            # Never spend the final durable slot on a command that leaves the
            # gateway running.  A subsequent emergency halt must remain
            # appendable under both the active epoch and retained-history caps.
            if (not gateway.halted and
                    ((method!='archive_terminal' and active_count+1>=MAX_COMMANDS) or
                     count+1>=MAX_RETAINED_COMMANDS)):
                raise ValueError('ORDER_JOURNAL_LAST_HALT_RESERVE')
        if before != after:
            if method=='link_portfolio':
                execution_portfolio.link(portfolio,gateway.account)
                portfolio.execute("INSERT OR REPLACE INTO meta VALUES ('execution_linked','1')")
            if method in ('simulate_priced_fill','simulate_quote_fill') and gateway.portfolio_linked and not result.get('expired'):
                oid=args[0] if args else kwargs['client_order_id']
                eid=args[1] if len(args)>1 else kwargs['event_id']
                order=gateway.intents[oid]
                if order['side']=='BUY':
                    from nexus.tier_permissions import entry_commit_guard
                    entry_guards.enter_context(entry_commit_guard(
                        order['tier'],Decimal(order['notional'])))
                execution_portfolio.apply_fill(portfolio,order,eid,gateway.executions[(oid,eid)],gateway.account)
                execution_portfolio.compare_linked(portfolio,gateway)
            # Halt/cancel/reset must remain possible when normal intake is full.
            if (active_count >= MAX_COMMANDS-CONTROL_RESERVE or count>=MAX_RETAINED_COMMANDS-CONTROL_RESERVE) and method in ('submit','submit_reducing','simulate_event','simulate_priced_fill','initialize_account','link_portfolio','set_execution_terms','simulate_quote_fill','bind_replacement_epoch'):
                raise ValueError('ORDER_JOURNAL_CAP_REACHED')
            if (active_count >= MAX_COMMANDS and method!='archive_terminal') or count>=MAX_RETAINED_COMMANDS:
                raise ValueError('ORDER_JOURNAL_CAP_REACHED')
            db.execute('INSERT INTO commands VALUES (?,?)', (count+1, payload))
            if self.checkpoints_enabled and (count+1)%order_checkpoints.INTERVAL==0:
                order_checkpoints.save(db,gateway,count+1)
        return result,count+(before!=after)

    def execute_quote_order(self,client_order_id,product,side,notional,*,tier,created_at,ttl_seconds,
                            quantity,bid,ask,available_quantity,quote_at,evaluated_at,fee_bps=10,slippage_bps=5,execution_clock=None):
        """Opt-in offline atomic order treatment; not used by the forward runner.

        Retains ordinary replayable commands. Any failure rolls back new changes
        and linked ledger writes; only the completed transaction is acknowledged.
        """
        results=self._call_many((
            ('submit',(client_order_id,product,side,notional),dict(tier=tier)),
            ('set_execution_terms',(client_order_id,created_at,ttl_seconds),{}),
            ('simulate_quote_fill',(client_order_id,'fill',1,quantity,bid,ask,available_quantity,quote_at,evaluated_at),dict(fee_bps=fee_bps,slippage_bps=slippage_bps)),
            ('cancel',(client_order_id,),{})),execution_clock=execution_clock)
        return dict(order=results[3],fill=results[2],atomic_transaction=True,live_orders_enabled=False)

    def submit(self, *args, **kwargs):
        return self._call('submit', *args, **kwargs)

    def submit_reducing(self, *args, **kwargs):
        return self._call('submit_reducing', *args, **kwargs)

    def simulate_event(self, *args, **kwargs):
        return self._call('simulate_event', *args, **kwargs)

    def cancel(self, *args, **kwargs):
        return self._call('cancel', *args, **kwargs)

    def emergency_halt(self):
        return self._call('emergency_halt')

    def reset(self):
        return self._call('reset')

    def initialize_account(self, capital):
        return self._call('initialize_account', capital)

    def simulate_priced_fill(self, *args, **kwargs):
        return self._call('simulate_priced_fill', *args, **kwargs)

    def link_portfolio(self):
        return self._call('link_portfolio')

    def set_execution_terms(self, *args, **kwargs):
        return self._call('set_execution_terms', *args, **kwargs)

    def expire_order(self, *args, **kwargs):
        return self._call('expire_order', *args, **kwargs)

    def simulate_quote_fill(self, *args, execution_clock=None, **kwargs):
        return self._call_many((('simulate_quote_fill',args,kwargs),),execution_clock=execution_clock)[0]

    def expire_due(self, evaluated_at):
        return self._call('expire_due', evaluated_at)

    def archive_terminal(self,batch_id):
        return self._call('archive_terminal',batch_id)

    def bind_replacement_epoch(self,generation,predecessor_archive_sha256,predecessor_epoch_sha256,
                               retired_order_id_fingerprints=None,retired_order_id_baseline_review_sha256=None):
        args=(generation,predecessor_archive_sha256,predecessor_epoch_sha256)
        if retired_order_id_fingerprints is not None:args=(*args,retired_order_id_fingerprints)
        if retired_order_id_baseline_review_sha256 is not None:
            if retired_order_id_fingerprints is None:raise ValueError('INVALID_RETIRED_ORDER_ID_BASELINE_REVIEW')
            args=(*args,retired_order_id_baseline_review_sha256)
        return self._call('bind_replacement_epoch',*args)

    def _retired_order_id_fingerprints(self):
        """Private rotation helper; public status exposes only count and set hash."""
        root_guard=_OrderRootIdentity(self._path(),create=False);path=root_guard.path
        with self._read_connection(path,root_guard) as db:
            gateway,_=self._read_restore(db,path=path,root_guard=root_guard)
        return tuple(gateway.retired_order_id_fingerprints)

    def connections(self):
        from nexus.alpaca_paper_contract import catalogue
        return {**OrderGateway().connections(),'alpaca_paper_contract':catalogue()}

    def session_orders(self,session_id):
        return self.session_orders_snapshot(session_id)['orders']

    def session_orders_snapshot(self,session_id):
        """Return session orders and their exact journal/linked-ledger snapshot."""
        import re
        if not isinstance(session_id,str) or not re.fullmatch(r'[a-f0-9]{16}',session_id):raise ValueError('INVALID_FORWARD_SESSION_ID')
        prefix='pf_'+session_id+'_'
        root_guard=_OrderRootIdentity(self._path(),create=False);path=root_guard.path
        with self._read_connection(path,root_guard) as db:
            present=db is not None
            gateway,count=self._read_restore(db,path=path,root_guard=root_guard)
            portfolio_snapshot=None
            if db is not None and gateway.portfolio_linked:
                root_guard.require_current()
                portfolio=execution_portfolio.attach_read_only(db,path.parent/'paper_portfolio.sqlite3')
                # Bound linked-ledger intake before semantic audit readers can
                # materialize a corrupted oversized ledger.
                portfolio_snapshot=execution_portfolio.snapshot(portfolio,MAX_PORTFOLIO_SNAPSHOT_ROWS)
                execution_portfolio.compare_linked(portfolio,gateway)
                root_guard.require_current()
            journal_digest=hashlib.sha256(b'nexus.order-journal-snapshot.v1\n');command_rows=checkpoint_rows=0
            if db is not None:
                for row in db.execute('SELECT sequence,typeof(payload),hex(payload) FROM commands ORDER BY sequence'):
                    command_rows+=1
                    if command_rows>MAX_RETAINED_COMMANDS:raise ValueError('RETAINED_COMMAND_HISTORY_CAP_EXCEEDED')
                    journal_digest.update(json.dumps(('command',*row),ensure_ascii=True,separators=(',',':')).encode()+b'\n')
                for row in db.execute('SELECT sequence,typeof(prefix_sha256),hex(prefix_sha256),typeof(state_json),hex(state_json) FROM order_checkpoints ORDER BY sequence'):
                    checkpoint_rows+=1
                    if checkpoint_rows>2:raise ValueError('ORDER_CHECKPOINT_RETENTION_FAILED')
                    journal_digest.update(json.dumps(('checkpoint',*row),ensure_ascii=True,separators=(',',':')).encode()+b'\n')
            if command_rows!=count:raise ValueError('ORDER_JOURNAL_RECOVERY_FAILED')
            journal_sha256=journal_digest.hexdigest()
            combined=hashlib.sha256(b'nexus.order-reconciliation-snapshot.v1\n')
            combined.update(json.dumps(dict(journal_sha256=journal_sha256,
                halted=gateway.halted,
                portfolio_linked=gateway.portfolio_linked,
                portfolio_sha256=portfolio_snapshot['snapshot_sha256'] if portfolio_snapshot else None),
                sort_keys=True,separators=(',',':')).encode())
            snapshot_sha256=combined.hexdigest()
            if portfolio_snapshot is not None:portfolio.require_current()
        records={**gateway.archived_intents,**gateway.intents}
        matched={key:dict(order=copy.deepcopy(record),quote_events=[],no_fill_events=[])
                 for key,record in records.items() if key.startswith(prefix)}
        for (oid,eid),detail in gateway.quote_events.items():
            belongs=(detail.get('evidence_session')==session_id or
                ('evidence_session' not in detail and oid.startswith(prefix)))
            if not belongs:continue
            if oid not in matched and oid in records:
                matched[oid]=dict(order=copy.deepcopy(records[oid]),quote_events=[],no_fill_events=[])
            if oid in matched:
                matched[oid]['quote_events'].append(dict(
                    event_id=eid,**copy.deepcopy(detail)))
        for (_,_,oid,eid),detail in gateway.no_fill_events.items():
            if detail.get('evidence_session')!=session_id:continue
            if oid not in matched and oid in records:
                matched[oid]=dict(order=copy.deepcopy(records[oid]),quote_events=[],no_fill_events=[])
            if oid in matched:
                matched[oid]['no_fill_events'].append(copy.deepcopy(detail))
        # A durable reducing mandate may cross explicitly started sessions.
        # Project cumulative public fields to this session's exact slices so
        # its counters and modeled costs remain independently reviewable.
        for item in matched.values():
            order=item['order'];events=item['quote_events']
            if (order.get('intent_scope')=='POSITION_REDUCING_EXIT' and events and
                    any('evidence_session' in event for event in events)):
                order['simulated_filled_notional']=str(sum(
                    (Decimal(event['quantity'])*Decimal(event['price']) for event in events),Decimal(0)))
                order['simulated_fee_total']=str(sum(
                    (Decimal(event['fee']) for event in events),Decimal(0)))
            events.sort(key=lambda event:(event.get('evidence_cycle',-1),
                event.get('sequence',-1),event.get('evidence_session','')))
            item['no_fill_events'].sort(key=lambda event:(event.get('evidence_cycle',-1),
                event.get('sequence',-1),event.get('event_id','')))
        selected_terms={key:copy.deepcopy(gateway.order_terms[key])
            for key in sorted(matched) if key in gateway.order_terms}
        return dict(read_only=True,journal_present=present,commands=count,journal_sha256=journal_sha256,
                    halted=gateway.halted,
                    portfolio_linked=gateway.portfolio_linked,
                    portfolio_rows=portfolio_snapshot['rows'] if portfolio_snapshot else 0,
                    portfolio_sha256=portfolio_snapshot['snapshot_sha256'] if portfolio_snapshot else None,
                    snapshot_sha256=snapshot_sha256,
                    orders=[matched[key] for key in sorted(matched)],
                    execution_terms=selected_terms,
                    live_orders_enabled=False,
                    note='Local replay-validated order and linked-ledger snapshot only; it grants no provider, account, funds or execution authority.')

    def order_report(self,client_order_id):
        import copy
        root_guard=_OrderRootIdentity(self._path(),create=False);path=root_guard.path
        with self._read_connection(path,root_guard) as db:
            gateway,_=self._read_restore(db,path=path,root_guard=root_guard)
            record=gateway.lookup(client_order_id)
            if record is None:raise ValueError('UNKNOWN_ORDER_ID')
            return dict(read_only=True,archived=client_order_id in gateway.archived_intents,
                        order=copy.deepcopy(record),execution_terms=copy.deepcopy(gateway.order_terms.get(client_order_id)),
                        executions=[dict(event_id=eid,**copy.deepcopy(detail)) for (oid,eid),detail in gateway.executions.items() if oid==client_order_id],
                        quote_events=[dict(event_id=eid,**copy.deepcopy(detail)) for (oid,eid),detail in gateway.quote_events.items() if oid==client_order_id],
                        no_fill_events=[copy.deepcopy(detail) for (_,_,oid,_),detail in gateway.no_fill_events.items() if oid==client_order_id],
                        live_orders_enabled=False)

    def recovery_report(self):
        root_guard=_OrderRootIdentity(self._path(),create=False);path=root_guard.path
        with self._read_connection(path,root_guard) as db:
            present=db is not None
            gateway,count=self._read_restore(db,compare_portfolio=True,path=path,root_guard=root_guard)
        return dict(mode='OFFLINE_ORDER_RECOVERY', status='REPLAY_VERIFIED' if present else 'NO_RETAINED_HISTORY',journal_present=present,
                    commands=count, halted=gateway.halted,
                    orders=list(gateway.intents.values()),execution_terms=gateway.order_terms,
                    quote_model_events=len(gateway.quote_events), live_orders_enabled=False,
                    portfolio_reconciled=gateway.portfolio_linked, execution_account=gateway.account_report(),
                    recovery_diagnostics=dict(self.restore_diagnostics),
                    retention=dict(command_history_deleted=False,checkpoint_limit=2,journal_command_limit=MAX_COMMANDS,retained_history_command_limit=MAX_RETAINED_COMMANDS),
                    capacity=capacity_report(count-gateway.archival_boundary,len(gateway.intents),gateway.halted,MAX_COMMANDS,
                        retained_commands=count,retained_limit=MAX_RETAINED_COMMANDS,
                        exit_intent_reserve_active=gateway.portfolio_linked),
                    lineage=(copy.deepcopy(gateway.epoch_lineage) if gateway.epoch_lineage is not None else
                             dict(generation=0,epoch_sha256='0'*64,predecessor_archive_sha256=None,
                                  predecessor_epoch_sha256=None)),
                    retired_order_ids=dict(policy=RETIRED_ID_POLICY,
                        fingerprint_count=len(gateway.retired_order_id_fingerprints),
                        fingerprint_set_sha256=retired_id_set_sha256(gateway.retired_order_id_fingerprints),
                        fingerprint_limit=MAX_RETIRED_ORDER_ID_FINGERPRINTS,
                        cross_epoch_reuse_fenced=('retired_order_id_fingerprints_sha256' in (gateway.epoch_lineage or {}))),
                    archival=dict(active_epoch_commands=count-gateway.archival_boundary,
                                  retained_commands=count,retained_limit=MAX_RETAINED_COMMANDS,
                                  archived_order_count=len(gateway.archived_intents),archived_order_limit=MAX_ARCHIVED_INTENTS,
                                  archive_batch_limit=MAX_ARCHIVE_BATCHES,batches=list(gateway.archive_batches.values()),
                                  command_history_deleted=False,physical_compaction=False),
                    note='Missing order history is not evidence of a flat account or absence of a separate portfolio. Reference notionals cannot establish quantities, positions or ownership. Read-only snapshots grant no execution permission.')

    def startup_recovery_report(self, *, expected_leaf=None,
                                expected_binding=None,include_binding=False,
                                _publish=None):
        """Make one identity-bound cold-admission observation.

        A durable halt is independently authoritative and therefore returns
        without opening the linked portfolio.  A clear journal is admitted
        only after its linked portfolio is reconciled while the same read-only
        journal connection and leaf-identity guard remain active. Startup
        admission uses two matching observations so an in-place journal change
        or storage-root retarget cannot cross the published decision.
        """
        if type(include_binding) is not bool:
            raise ValueError('ORDER_STARTUP_BINDING_INVALID')
        if expected_leaf is not None and expected_binding is not None:
            raise ValueError('ORDER_STARTUP_BINDING_INVALID')
        if expected_binding is not None and type(expected_binding) is not _StartupRecoveryBinding:
            raise ValueError('ORDER_STARTUP_BINDING_INVALID')
        if _publish is not None and (expected_binding is None or not callable(_publish)):
            raise ValueError('ORDER_STARTUP_BINDING_INVALID')
        root_guard=_OrderRootIdentity(self._path(),create=False);path=root_guard.path
        root_guard.require_current()
        try:first_intent=emergency_intent.requested(path)
        except (ValueError,OSError):raise ValueError('ORDER_INTENT_UNAVAILABLE') from None
        root_guard.require_current()
        try:initial=path.lstat()
        except FileNotFoundError:
            self._require_stable_startup_absence(path,root_guard)
            try:second_intent=emergency_intent.requested(path)
            except (ValueError,OSError):raise ValueError('ORDER_INTENT_UNAVAILABLE') from None
            self._require_stable_startup_absence(path,root_guard)
            intent_requested=first_intent or second_intent
            binding=_StartupRecoveryBinding(root_guard.observed,None,None,intent_requested)
            if expected_leaf is not None or (expected_binding is not None and
                    not binding.matches(expected_binding)):
                raise ValueError('ORDER_HISTORY_CHANGED')
            report=dict(journal_present=False,commands=0,halted=False)
            if include_binding:
                report.update(intent_requested=intent_requested,_binding=binding)
            if _publish is not None:_publish(report)
            return report
        except OSError:raise ValueError('ORDER_HISTORY_CHANGED') from None
        expected=initial if expected_leaf is None else expected_leaf
        if (stat.S_ISLNK(initial.st_mode) or not stat.S_ISREG(initial.st_mode) or
                initial.st_nlink!=1 or not os.path.samestat(expected,initial) or
                initial.st_size>MAX_STARTUP_JOURNAL_BYTES):
            raise ValueError('ORDER_HISTORY_CHANGED')
        _require_startup_sidecars_absent(path)
        expected_image=_startup_journal_image(path,expected)
        with self._read_connection(path,root_guard) as db:
            present=db is not None
            if db is None:raise ValueError('ORDER_HISTORY_CHANGED')
            mode=db.execute('PRAGMA journal_mode').fetchone()
            if mode!=('delete',):
                raise ValueError('ORDER_HISTORY_JOURNAL_MODE_UNSUPPORTED')
            _require_startup_sidecars_absent(path)
            page_size=db.execute('PRAGMA page_size').fetchone()[0]
            page_count=db.execute('PRAGMA page_count').fetchone()[0]
            if (type(page_size) is not int or type(page_count) is not int or
                    page_size<1 or page_count<1 or
                    page_size*page_count>MAX_STARTUP_JOURNAL_BYTES):
                raise ValueError('ORDER_HISTORY_CONNECTION_MISMATCH')
            serialize=getattr(db,'serialize',None)
            if not callable(serialize):
                raise ValueError('ORDER_HISTORY_CONNECTION_UNVERIFIABLE')
            try:image=serialize()
            except (MemoryError,OverflowError):
                raise ValueError('ORDER_HISTORY_CONNECTION_UNVERIFIABLE') from None
            if (len(image),hashlib.sha256(image).digest())!=expected_image:
                raise ValueError('ORDER_HISTORY_CONNECTION_MISMATCH')
            gateway,count=self._read_restore(db,path=path,root_guard=root_guard)
            if db is not None and not gateway.halted and gateway.portfolio_linked:
                root_guard.require_current()
                portfolio=execution_portfolio.attach_read_only(
                    db,path.parent/'paper_portfolio.sqlite3')
                execution_portfolio.compare_linked(portfolio,gateway)
                root_guard.require_current()
            root_guard.require_current()
            try:second_intent=emergency_intent.requested(path)
            except (ValueError,OSError):raise ValueError('ORDER_INTENT_UNAVAILABLE') from None
            root_guard.require_current()
            if _startup_journal_image(path,initial)!=expected_image:
                raise ValueError('ORDER_HISTORY_CHANGED')
            root_guard.require_current()
            _require_startup_sidecars_absent(path)
            try:final_leaf=path.lstat()
            except OSError:raise ValueError('ORDER_HISTORY_CHANGED') from None
            if (stat.S_ISLNK(final_leaf.st_mode) or
                    not stat.S_ISREG(final_leaf.st_mode) or
                    final_leaf.st_nlink!=1 or
                    not os.path.samestat(initial,final_leaf)):
                raise ValueError('ORDER_HISTORY_CHANGED')
            intent_requested=first_intent or second_intent
            binding=_StartupRecoveryBinding(root_guard.observed,initial,
                expected_image,intent_requested)
            if expected_binding is not None and not binding.matches(expected_binding):
                raise ValueError('ORDER_HISTORY_CHANGED')
            report=dict(journal_present=present,commands=count,halted=gateway.halted)
            if include_binding:
                report.update(intent_requested=intent_requested,_binding=binding)
            # Publish while the exact read transaction and all identity/content
            # checks are still live. The application cannot insert work between
            # this verified state and its process-local admission decision.
            if _publish is not None:_publish(report)
        return report

    def halt_recovery_report(self):
        """Replay only the order journal when confirming an independent halt."""
        root_guard=_OrderRootIdentity(self._path(),create=False);path=root_guard.path
        with self._read_connection(path,root_guard) as db:
            present=db is not None
            gateway,count=self._read_restore(db,path=path,root_guard=root_guard)
        return dict(journal_present=present,commands=count,halted=gateway.halted)


def emergency_halt_replayed(path,result):
    """Require an exact warm acknowledgement and a fresh durable replay.

    The caller's gateway result is only an in-process acknowledgement.  A new
    gateway must independently reopen the journal and reconstruct the halt
    before any control surface may describe cleanup as confirmed.
    """
    if type(result) is not dict or result.get('halted') is not True:return False
    report=DurableOrderGateway(path).halt_recovery_report()
    return (type(report) is dict
        and report.get('journal_present') is True
        and type(report.get('commands')) is int and report['commands'] >= 1
        and report.get('halted') is True)


gateway = DurableOrderGateway()
