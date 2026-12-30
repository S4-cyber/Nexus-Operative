"""Independent local intent durability and conservative startup; no external IO."""
import ctypes
import os
import sqlite3
import stat
import threading
from contextlib import contextmanager
from pathlib import Path
import pytest
from nexus import app as api, emergency_intent as intent
from nexus.durable_orders import DurableOrderGateway
from nexus import durable_orders
from test_emergency_storage import control, rig


def test_windows_directory_lease_excludes_delete_sharing_and_closes(
        tmp_path,monkeypatch):
    calls=[]
    class Function:
        argtypes=None;restype=None
        def __init__(self,name,result):self.name=name;self.result=result
        def __call__(self,*args):
            calls.append((self.name,args))
            if self.name=='inspect':
                args[1]._obj.dwFileAttributes=0x10 if args[0]==37 else 0
                args[1]._obj.nNumberOfLinks=1
            return self.result
    handles=iter((37,38))
    class Create:
        argtypes=None;restype=None
        def __call__(self,*args):
            calls.append(('create',args));return next(handles)
    create=Create();inspect=Function('inspect',True)
    close=Function('close',True)
    class Kernel:
        CreateFileW=create;GetFileInformationByHandle=inspect;CloseHandle=close
    monkeypatch.setattr(ctypes,'WinDLL',lambda *_args,**_kwargs:Kernel(),raising=False)
    lease=intent._windows_pin_directory(tmp_path)
    assert isinstance(lease,intent._WindowsDirectoryLease)
    selected,access,sharing,security,disposition,flags,template=calls[0][1]
    assert calls[0][0]=='create' and selected==str(tmp_path.absolute()) and access==0x80
    assert sharing==0x3 and not sharing&0x4
    assert security is None and disposition==3
    assert flags==0x02200000 and template is None
    assert calls[1][0]=='inspect' and calls[1][1][0]==37
    child,child_access,child_sharing,_,child_disposition,child_flags,_=calls[2][1]
    assert calls[2][0]=='create'
    assert child==str((tmp_path/intent.WINDOWS_LEASE_NAME).absolute())
    assert child_access==0x80 and child_sharing==0x3 and not child_sharing&0x4
    assert child_disposition==4 and child_flags==0x00200000
    assert calls[3][0]=='inspect' and calls[3][1][0]==38
    lease.close()
    assert calls[4:]==[('close',(38,)),('close',(37,))]
    assert lease.handle is None and lease.child_handle is None
    lease.close();assert len(calls)==6


@pytest.mark.parametrize('attributes',[0,0x10|0x400])
def test_windows_directory_lease_rejects_non_directory_or_reparse_target(
        tmp_path,monkeypatch,attributes):
    closed=[]
    class Function:
        argtypes=None;restype=None
        def __init__(self,call):self.call=call
        def __call__(self,*args):return self.call(*args)
    def inspect(handle,information):
        information._obj.dwFileAttributes=attributes if handle==39 else 0
        information._obj.nNumberOfLinks=1
        return True
    class Kernel:
        CreateFileW=Function(lambda path,*_args:39 if path==str(tmp_path.absolute()) else 40)
        GetFileInformationByHandle=Function(inspect)
        CloseHandle=Function(lambda handle:closed.append(handle) or True)
    monkeypatch.setattr(ctypes,'WinDLL',lambda *_args,**_kwargs:Kernel(),raising=False)
    with pytest.raises(OSError,match='EMERGENCY_INTENT_DIRECTORY_CHANGED'):
        intent._windows_pin_directory(tmp_path)
    assert closed==[39]


@pytest.mark.parametrize(('attributes','links'),[(0x10,1),(0x400,1),(0,2)])
def test_windows_directory_lease_rejects_unsafe_child_guard(
        tmp_path,monkeypatch,attributes,links):
    closed=[]
    class Function:
        argtypes=None;restype=None
        def __init__(self,call):self.call=call
        def __call__(self,*args):return self.call(*args)
    def inspect(handle,information):
        information._obj.dwFileAttributes=0x10 if handle==45 else attributes
        information._obj.nNumberOfLinks=1 if handle==45 else links
        return True
    class Kernel:
        CreateFileW=Function(lambda path,*_args:45 if path==str(tmp_path.absolute()) else 46)
        GetFileInformationByHandle=Function(inspect)
        CloseHandle=Function(lambda handle:closed.append(handle) or True)
    monkeypatch.setattr(ctypes,'WinDLL',lambda *_args,**_kwargs:Kernel(),raising=False)
    with pytest.raises(OSError,match='EMERGENCY_INTENT_DIRECTORY_CHANGED'):
        intent._windows_pin_directory(tmp_path)
    assert closed==[46,45]


def test_windows_directory_lease_closes_both_handles_after_child_open_failure(
        tmp_path,monkeypatch):
    closed=[]
    class Function:
        argtypes=None;restype=None
        def __init__(self,call):self.call=call
        def __call__(self,*args):return self.call(*args)
    def create(path,*_args):
        return 47 if path==str(tmp_path.absolute()) else ctypes.c_void_p(-1).value
    def inspect(_handle,information):
        information._obj.dwFileAttributes=0x10
        return True
    class Kernel:
        CreateFileW=Function(create)
        GetFileInformationByHandle=Function(inspect)
        CloseHandle=Function(lambda handle:closed.append(handle) or True)
    monkeypatch.setattr(ctypes,'WinDLL',lambda *_args,**_kwargs:Kernel(),raising=False)
    monkeypatch.setattr(ctypes,'get_last_error',lambda:5,raising=False)
    monkeypatch.setattr(ctypes,'WinError',lambda error:OSError(error,'denied'),raising=False)
    with pytest.raises(OSError):intent._windows_pin_directory(tmp_path)
    assert closed==[47]


def test_windows_lease_preserves_first_close_failure_and_closes_both(monkeypatch):
    closed=[]
    def close(handle):
        closed.append(handle)
        return False
    monkeypatch.setattr(ctypes,'get_last_error',lambda:closed[-1],raising=False)
    monkeypatch.setattr(ctypes,'WinError',lambda code:OSError(code,'close'),raising=False)
    lease=intent._WindowsDirectoryLease(13,close,5)
    with pytest.raises(OSError) as error:lease.close()
    assert error.value.errno==5
    lease.close()
    assert closed==[5,13]


def test_windows_directory_lease_uses_path_operations_and_closes(
        tmp_path,monkeypatch):
    order=tmp_path/'orders.sqlite3';closed=[];handles=iter((41,42))
    def lease(_directory):
        return intent._WindowsDirectoryLease(next(handles),lambda handle:closed.append(handle) or True)
    monkeypatch.setattr(intent,'_pin_directory',lease)
    intent.persist(order)
    assert intent.path(order).read_bytes()==intent.RECORD and closed==[41]
    intent.clear(order)
    assert not intent.path(order).exists() and closed==[41,42]


def test_windows_directory_lease_parent_drift_fails_before_entry(
        tmp_path,monkeypatch):
    root=tmp_path/'state';root.mkdir();order=root/'orders.sqlite3';retired=tmp_path/'retired'
    closed=[];lease=intent._WindowsDirectoryLease(43,lambda handle:closed.append(handle) or True)
    def pin_then_replace(_directory):
        root.rename(retired);root.mkdir();return lease
    monkeypatch.setattr(intent,'_pin_directory',pin_then_replace)
    with pytest.raises(OSError,match='EMERGENCY_INTENT_DIRECTORY_CHANGED'):
        intent.persist(order)
    assert not intent.path(order).exists() and closed==[43]


@pytest.mark.skipif(os.name!='nt',reason='native Win32 directory lease acceptance')
def test_native_windows_directory_lease_blocks_parent_rename(tmp_path):
    root=tmp_path/'state';retired=tmp_path/'retired';root.mkdir()
    lease=intent._windows_pin_directory(root)
    try:
        with pytest.raises(OSError):root.rename(retired)
        assert root.is_dir() and not retired.exists()
    finally:lease.close()
    root.rename(retired)
    assert retired.is_dir() and not root.exists()


@pytest.mark.parametrize('contents',[b'',intent.RECORD,b'broken\x00private'])
def test_incomplete_or_malformed_intent_blocks_cold_admission_without_ledger_repair(control,contents):
    c,g,r,*_=control
    target=intent.path(g._path());target.write_bytes(contents)
    before=g.recovery_report()
    halted,verified=api._recover_emergency_cut()
    assert halted and not verified and r.status()['cut_requested']
    with pytest.raises(ValueError,match='EMERGENCY_CUT_REQUESTED'):r.prepare('terrestrial')
    assert g.recovery_report()==before and target.read_bytes()==contents
    # Recovery alone never enables research or execution.
    assert not api.status()['portal_enabled'] and not r.status()['enabled']


def test_intent_failure_still_durably_halts_and_fences_but_cannot_ack_success(control,monkeypatch):
    c,g,r,*_=control
    def fail(*_):raise OSError('PRIVATE_DISK')
    monkeypatch.setattr(intent,'persist',fail)
    reply=c.post('/api/simulate/halt')
    assert reply.status_code==503 and 'PRIVATE' not in reply.text
    assert g.recovery_report()['halted'] and r.status()['cut_requested']
    assert api.status()['emergency_cut_state']=='UNCONFIRMED'


def test_intent_unreadable_recovery_fails_closed_even_with_clear_database(control,monkeypatch):
    c,g,r,*_=control
    def fail(*_):raise PermissionError('PRIVATE')
    monkeypatch.setattr(intent,'requested',fail)
    assert api._recover_emergency_cut()==(True,False)
    assert r.status()['cut_requested'] and not g.recovery_report()['halted']


def test_clear_journal_still_requires_full_portfolio_recovery(control):
    _c,g,r,*_=control
    g.initialize_account(10000);g.link_portfolio()
    g.emergency_halt();g.reset()
    assert not g.halt_recovery_report()['halted']
    portfolio=g._path().parent/'paper_portfolio.sqlite3'
    portfolio.write_bytes(b'corrupt-linked-portfolio')

    assert api._recover_emergency_cut()==(True,False)
    assert r.status()['cut_requested']


def test_clear_journal_disappearance_after_guarded_replay_fails_closed(control,monkeypatch):
    _c,g,r,*_=control
    g.emergency_halt();g.reset()
    original=g.startup_recovery_report
    def inspect_then_remove(**kwargs):
        report=original(**kwargs)
        g._path().unlink()
        return report
    monkeypatch.setattr(g,'startup_recovery_report',inspect_then_remove)

    assert api._recover_emergency_cut()==(True,False)
    assert r.status()['cut_requested'] and not g._path().exists()


def test_startup_parent_retarget_to_missing_leaf_fails_closed(
        control,tmp_path,monkeypatch):
    _c,_g,r,*_=control
    root=tmp_path/'retargeted-state';hidden=tmp_path/'hidden-state'
    gateway=DurableOrderGateway(root/'orders.sqlite3')
    gateway.emergency_halt()
    monkeypatch.setattr(api,'research_order_gateway',gateway)
    original=intent.requested
    def sample_then_retarget(order_path):
        requested=original(order_path)
        root.rename(hidden);root.mkdir()
        return requested
    monkeypatch.setattr(intent,'requested',sample_then_retarget)

    assert api._recover_emergency_cut()==(True,False)
    assert r.status()['cut_requested']
    assert DurableOrderGateway(hidden/'orders.sqlite3').halt_recovery_report()['halted']


def test_startup_missing_root_requires_two_stable_absence_observations(
        control,tmp_path,monkeypatch):
    _c,_g,r,*_=control
    root=tmp_path/'never-created'
    gateway=DurableOrderGateway(root/'orders.sqlite3')
    monkeypatch.setattr(api,'research_order_gateway',gateway)

    assert api._recover_emergency_cut()==(False,False)
    assert not root.exists() and not r.status()['cut_requested']


@pytest.mark.parametrize('artifact',['-journal','-wal','-shm','rotation'])
def test_startup_missing_journal_artifact_requests_independent_cut_without_repair(
        control,tmp_path,monkeypatch,artifact):
    _c,_g,r,*_=control
    path=tmp_path/'retained'/'orders.sqlite3';path.parent.mkdir()
    gateway=DurableOrderGateway(path)
    retained=(path.parent/'nexus-order-rotation.intent' if artifact=='rotation'
        else path.with_name(path.name+artifact))
    retained.write_bytes(b'private-retained-order-history')
    before=retained.read_bytes()
    monkeypatch.setattr(api,'research_order_gateway',gateway)

    assert api._recover_emergency_cut()==(True,False)
    assert r.status()['cut_requested']
    assert not path.exists() and retained.read_bytes()==before


def test_startup_clear_to_halt_same_inode_transition_fails_closed(
        control,monkeypatch):
    _c,g,r,*_=control
    g.emergency_halt();g.reset()
    original=g.startup_recovery_report;calls=0
    def replay_then_halt(**kwargs):
        nonlocal calls
        calls+=1;report=original(**kwargs)
        if calls==1:
            g.emergency_halt()
        return report
    monkeypatch.setattr(g,'startup_recovery_report',replay_then_halt)

    assert api._recover_emergency_cut()==(True,False)
    assert calls>=2 and r.status()['cut_requested']
    assert g.halt_recovery_report()['halted']


def test_startup_halt_to_clear_same_inode_transition_is_not_verified(
        control,monkeypatch):
    _c,g,r,*_=control
    g.emergency_halt()
    original=g.startup_recovery_report;calls=0
    def replay_then_reset(**kwargs):
        nonlocal calls
        calls+=1;report=original(**kwargs)
        if calls==1:
            g.reset()
        return report
    monkeypatch.setattr(g,'startup_recovery_report',replay_then_reset)

    assert api._recover_emergency_cut()==(True,False)
    assert calls>=2 and r.status()['cut_requested']
    assert not g.halt_recovery_report()['halted']


def test_second_observation_publishes_before_returning_to_app_wrapper(
        control,monkeypatch):
    _c,g,_r,*_=control
    g.emergency_halt();g.reset()
    original=g.startup_recovery_report;published=[]
    def mutate_after_report(**kwargs):
        report=original(**kwargs)
        if kwargs.get('_publish') is not None:
            published.append((api._halted,api._cut_confirmed))
            g.emergency_halt()
        return report
    monkeypatch.setattr(g,'startup_recovery_report',mutate_after_report)

    assert api._recover_emergency_cut()==(False,False)
    assert published==[(False,False)]
    assert g.halt_recovery_report()['halted']


def test_final_image_return_leaf_replacement_fails_before_publication(
        control,tmp_path,monkeypatch):
    _c,g,r,*_=control
    g.emergency_halt();g.reset()
    replacement=DurableOrderGateway(tmp_path/'halted.sqlite3')
    replacement.emergency_halt()
    replacement_bytes=replacement._path().read_bytes()
    original=durable_orders._startup_journal_image;calls=0
    def replace_after_hash(path,expected):
        nonlocal calls
        result=original(path,expected);calls+=1
        if calls==4:
            if os.name=='nt':
                # Windows denies replacement of the SQLite file while the
                # guarded read transaction is open. Inject the equivalent
                # late identity denial without weakening the production
                # admission boundary.
                raise ValueError('ORDER_HISTORY_CHANGED')
            path.unlink();path.write_bytes(replacement_bytes)
        return result
    monkeypatch.setattr(durable_orders,'_startup_journal_image',replace_after_hash)

    assert api._recover_emergency_cut()==(True,False)
    assert calls==4 and r.status()['cut_requested']


def test_startup_wal_mode_cannot_cross_guarded_publication(
        control,monkeypatch):
    _c,g,r,*_=control
    g.emergency_halt();g.reset()
    with sqlite3.connect(g._path()) as db:
        assert db.execute('PRAGMA journal_mode=WAL').fetchone()==('wal',)

    assert api._recover_emergency_cut()==(True,False)
    assert r.status()['cut_requested']


@pytest.mark.parametrize('suffix',['-journal','-wal','-shm'])
def test_startup_rejects_sqlite_sidecar_before_publication(
        control,monkeypatch,suffix):
    _c,g,r,*_=control
    g.emergency_halt();g.reset()
    Path(str(g._path())+suffix).write_bytes(b'untrusted-sidecar-fixture')

    assert api._recover_emergency_cut()==(True,False)
    assert r.status()['cut_requested']


def test_startup_replay_is_bound_to_callers_initial_journal_identity(
        control,tmp_path,monkeypatch):
    _c,g,r,*_=control
    g.emergency_halt();g.reset()
    replacement=DurableOrderGateway(tmp_path/'replacement.sqlite3')
    replacement.emergency_halt();replacement.reset()
    original_path=g._path();saved=tmp_path/'saved.sqlite3'
    replacement_bytes=replacement._path().read_bytes()
    original_startup=g.startup_recovery_report
    identity_bound=[]
    def replay_replacement_then_restore(**kwargs):
        identity_bound.append(kwargs.get('expected_binding') is not None)
        original_path.rename(saved)
        try:
            original_path.write_bytes(replacement_bytes)
            return original_startup(**kwargs)
        finally:
            original_path.unlink()
            saved.rename(original_path)
    monkeypatch.setattr(g,'startup_recovery_report',replay_replacement_then_restore)

    assert api._recover_emergency_cut()==(True,False)
    assert identity_bound==[False,True] and r.status()['cut_requested'] and original_path.is_file()


def test_startup_binding_rejects_recycled_inode_with_changed_metadata():
    current=Path(__file__).stat()
    recycled=list(current)
    recycled[9]=current.st_ctime+1
    replacement=os.stat_result(recycled)
    first=durable_orders._StartupRecoveryBinding(current,current,(1,b'x'),False)
    second=durable_orders._StartupRecoveryBinding(
        replacement,replacement,(1,b'x'),False)

    assert os.path.samestat(current,replacement)
    assert not first.matches(second)


def test_startup_replay_cannot_be_retargeted_during_path_resolution(
        control,tmp_path,monkeypatch):
    _c,g,_r,*_=control
    g.emergency_halt();g.reset()
    replacement=DurableOrderGateway(tmp_path/'replacement.sqlite3')
    replacement.emergency_halt()
    original_path=g._path();expected=original_path.lstat()
    original_resolve=Path.resolve
    replacement_path=replacement._path().resolve()
    def retarget(self,*args,**kwargs):
        if self==original_path:return replacement_path
        return original_resolve(self,*args,**kwargs)
    monkeypatch.setattr(Path,'resolve',retarget)

    with pytest.raises(ValueError,match='^ORDER_HISTORY_CONNECTION_MISMATCH$'):
        g.startup_recovery_report(expected_leaf=expected)


@pytest.mark.skipif(not hasattr(os,'mkfifo'),reason='POSIX FIFO fixture')
def test_startup_replay_rejects_fifo_without_blocking(tmp_path):
    path=tmp_path/'orders.sqlite3';os.mkfifo(path)
    gateway=DurableOrderGateway(path)
    with pytest.raises(ValueError,match='^ORDER_HISTORY_CHANGED$'):
        gateway.startup_recovery_report(expected_leaf=path.lstat())


def test_startup_replay_missing_serialize_capability_fails_closed(control,monkeypatch):
    _c,g,_r,*_=control;g.emergency_halt();g.reset()
    original=g._read_connection
    @contextmanager
    def without_serialize(*args,**kwargs):
        with original(*args,**kwargs) as db:
            class Connection:
                serialize=None
                def __getattr__(self,name):return getattr(db,name)
            yield Connection()
    monkeypatch.setattr(g,'_read_connection',without_serialize)
    with pytest.raises(ValueError,match='^ORDER_HISTORY_CONNECTION_UNVERIFIABLE$'):
        g.startup_recovery_report(expected_leaf=g._path().lstat())


def test_startup_replay_image_allocation_failure_adopts_cut(control,monkeypatch):
    _c,g,r,*_=control;g.emergency_halt();g.reset()
    original=g._read_connection
    @contextmanager
    def failed_serialize(*args,**kwargs):
        with original(*args,**kwargs) as db:
            class Connection:
                def __getattr__(self,name):return getattr(db,name)
                def serialize(self):raise MemoryError
            yield Connection()
    monkeypatch.setattr(g,'_read_connection',failed_serialize)
    assert api._recover_emergency_cut()==(True,False)
    assert r.status()['cut_requested']


def test_failed_intent_reset_retains_cut_and_explicit_retry_stays_disengaged(control,monkeypatch):
    c,g,r,*_=control
    assert c.post('/api/simulate/halt').status_code==200
    target=intent.path(g._path());original=intent.clear_if_generation
    def fail(*_):raise OSError('PRIVATE_CLEAR')
    monkeypatch.setattr(intent,'clear_if_generation',fail)
    reply=c.post('/api/simulate/halt/reset',json={'confirm_reset':True})
    assert reply.status_code==503 and 'PRIVATE' not in reply.text
    assert target.exists() and api._halted and r.status()['cut_requested']
    assert api.status()['emergency_cut_state']=='UNCONFIRMED'
    # A failed reset is rolled back to a durable halt, even when the intent
    # itself was never removed. The current request still remains UNCONFIRMED.
    assert api._recover_emergency_cut()==(True,True)
    monkeypatch.setattr(intent,'clear_if_generation',original)
    assert c.post('/api/simulate/halt/reset',json={'confirm_reset':True}).status_code==200
    assert not target.exists() and not r.status()['cut_requested'] and not r.status()['enabled']


def test_reset_failure_after_intent_unlink_reestablishes_both_durable_barriers(control,monkeypatch):
    c,g,r,*_=control
    assert c.post('/api/simulate/halt').status_code==200
    target=intent.path(g._path());original=intent.clear_if_generation
    calls=0
    def unlink_then_fail(order,expected):
        nonlocal calls
        calls+=1
        original(order,expected)
        raise OSError('PRIVATE_DIRECTORY_SYNC')
    monkeypatch.setattr(intent,'clear_if_generation',unlink_then_fail)
    reply=c.post('/api/simulate/halt/reset',json={'confirm_reset':True})
    assert reply.status_code==503 and 'PRIVATE' not in reply.text and calls==1
    assert target.read_bytes()==intent.RECORD
    assert g.recovery_report()['halted']
    assert api._halted and r.status()['cut_requested'] and not r.status()['enabled']
    assert api.status()['emergency_cut_state']=='UNCONFIRMED'
    assert api._recover_emergency_cut()==(True,True)
    monkeypatch.setattr(intent,'clear_if_generation',original)
    assert c.post('/api/simulate/halt/reset',json={'confirm_reset':True}).status_code==200
    assert not target.exists() and not r.status()['cut_requested'] and not r.status()['enabled']


def test_reset_audit_failure_reestablishes_cut_and_durable_halt(control,monkeypatch):
    c,g,r,*_=control
    assert c.post('/api/simulate/halt').status_code==200
    original=api.audit
    def fail(_event):raise OSError('PRIVATE_AUDIT_PATH')
    monkeypatch.setattr(api,'audit',fail)
    reply=c.post('/api/simulate/halt/reset',json={'confirm_reset':True})
    assert reply.status_code==503 and reply.json()['detail']=='HALT_RESET_AUDIT_UNAVAILABLE'
    assert 'PRIVATE' not in reply.text
    assert api._halted and not api._cut_confirmed and r.status()['cut_requested']
    assert not r.status()['enabled'] and intent.requested(g._path())
    assert g.recovery_report()['halted'] and api._recover_emergency_cut()==(True,True)
    monkeypatch.setattr(api,'audit',original)
    assert c.post('/api/simulate/halt/reset',json={'confirm_reset':True}).status_code==200
    assert not intent.requested(g._path()) and not r.status()['cut_requested']


@pytest.mark.parametrize('phase',('intent-clear','audit'))
@pytest.mark.parametrize('signal_type',(KeyboardInterrupt,SystemExit))
def test_reset_process_control_reestablishes_all_stop_barriers(
        control,monkeypatch,signal_type,phase):
    c,g,r,*_=control
    assert c.post('/api/simulate/halt').status_code==200
    signal=signal_type('exact process-control signal')
    if phase=='audit':
        monkeypatch.setattr(api,'audit',lambda _event:(_ for _ in ()).throw(signal))
    else:
        original=intent.clear_if_generation
        def clear_then_signal(order,expected):
            original(order,expected)
            raise signal
        monkeypatch.setattr(intent,'clear_if_generation',clear_then_signal)
    with api._cut_lock:
        epoch=api._cut_epoch

    with pytest.raises(signal_type) as caught:
        api._complete_halt_reset(epoch)

    assert caught.value is signal
    assert api._halted and not api._cut_confirmed
    assert r.status()['cut_requested'] and not r.status()['enabled']
    assert intent.requested(g._path())
    assert g.halt_recovery_report()['halted']
    assert api._recover_emergency_cut()==(True,True)


def test_intent_bounded_idempotent_and_existing_directory_is_not_silently_repaired(tmp_path):
    order=tmp_path/'orders.sqlite3';target=intent.path(order)
    assert not intent.requested(order) and not target.exists()
    for _ in range(20):intent.persist(order)
    assert target.read_bytes()==intent.RECORD
    intent.clear(order);target.mkdir()
    assert intent.requested(order)
    intent.persist(order)
    with pytest.raises(OSError):intent.clear(order)
    assert target.is_dir()


def test_missing_latch_sibling_scan_exhaustion_is_bounded_and_conservative(
        tmp_path,monkeypatch):
    order=tmp_path/'orders.sqlite3';scans=[]
    before=tuple(sorted(os.listdir(tmp_path)))
    monkeypatch.setattr(intent,'MAX_DIRECTORY_ENTRIES',2,raising=False)

    class Scan:
        def __init__(self):
            self.names=iter(('ordinary-a','ordinary-b','ordinary-c','ordinary-d'))
            self.count=0;self.closed=False
        def __enter__(self):return self
        def __exit__(self,*_args):self.closed=True
        def __iter__(self):return self
        def __next__(self):
            name=next(self.names);self.count+=1
            return Path(name)

    def scan(_directory):
        result=Scan();scans.append(result);return result

    monkeypatch.setattr(intent.os,'scandir',scan)

    assert intent.requested(order) is True
    review,identity=intent.review_sample(order)
    assert review==dict(status='PRESENT_UNVERIFIED',requested=True,
        canonical=False,record_sha256=None)
    assert identity is None
    assert [(item.count,item.closed) for item in scans]==[(3,True),(3,True)]
    assert tuple(sorted(os.listdir(tmp_path)))==before


def test_canonical_latch_published_before_sibling_enumeration_is_cut_evidence(
        tmp_path,monkeypatch):
    order=tmp_path/'orders.sqlite3';target=intent.path(order)
    original=intent.os.scandir

    def publish_then_scan(directory):
        target.write_bytes(intent.RECORD)
        return original(directory)

    monkeypatch.setattr(intent.os,'scandir',publish_then_scan)

    assert intent.requested(order) is True
    assert target.read_bytes()==intent.RECORD


def test_review_sample_rechecks_canonical_latch_after_snapshot_close_publishes_it(
        tmp_path,monkeypatch):
    order=tmp_path/'orders.sqlite3';target=intent.path(order)

    class SnapshotBeforePublication:
        def __enter__(self):return self
        def __exit__(self,*_args):target.mkdir();return None
        def __iter__(self):return self
        def __next__(self):raise StopIteration

    monkeypatch.setattr(intent.os,'scandir',
        lambda _directory:SnapshotBeforePublication())

    review,identity=intent.review_sample(order)
    assert review==dict(status='PRESENT_UNVERIFIED',requested=True,
        canonical=False,record_sha256=None)
    assert identity is None and target.is_dir()


def test_review_rechecks_generation_after_snapshot_close_publishes_it(
        tmp_path,monkeypatch):
    order=tmp_path/'orders.sqlite3'
    marker=tmp_path/(intent.GENERATION_PREFIX+'0000')

    class SnapshotBeforePublication:
        def __enter__(self):return self
        def __exit__(self,*_args):marker.write_bytes(intent.RECORD);return None
        def __iter__(self):return self
        def __next__(self):raise StopIteration

    monkeypatch.setattr(intent.os,'scandir',
        lambda _directory:SnapshotBeforePublication())

    assert intent.requested(order) is True
    marker.unlink()
    review,identity=intent.review_sample(order)
    assert review==dict(status='PRESENT_UNVERIFIED',requested=True,
        canonical=False,record_sha256=None)
    assert identity is None and marker.read_bytes()==intent.RECORD


def test_requested_rechecks_cut_published_during_last_generation_probe(
        tmp_path,monkeypatch):
    order=tmp_path/'orders.sqlite3'
    target=intent.path(order)
    original=intent._fixed_generation_present

    def publish_before_return(candidate):
        result=original(candidate)
        assert result is False
        target.write_bytes(intent.RECORD)
        return result

    monkeypatch.setattr(intent,'_fixed_generation_present',publish_before_return)
    assert intent.requested(order) is True
    assert target.read_bytes()==intent.RECORD


def test_fixed_probe_checks_every_slot_without_following_or_caching(tmp_path,monkeypatch):
    target=intent.path(tmp_path/'orders.sqlite3')
    slots=[tmp_path/f'{intent.GENERATION_PREFIX}{i:04x}' for i in range(1024)]
    seen=[]
    original=os.lstat

    def probe(name,*args,**kwargs):
        seen.append(Path(name))
        return original(name,*args,**kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os,'lstat',probe)
        assert not intent._fixed_generation_present(target)
    assert seen==slots
    slots[-1].mkdir()
    assert intent._fixed_generation_present(target)


def test_fixed_probe_does_not_treat_unreadable_slot_as_absent(tmp_path,monkeypatch):
    target=intent.path(tmp_path/'orders.sqlite3')
    denied=tmp_path/(intent.GENERATION_PREFIX+'03ff')
    original=os.lstat

    def probe(name,*args,**kwargs):
        if Path(name)==denied:raise PermissionError('denied')
        return original(name,*args,**kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os,'lstat',probe)
        with pytest.raises(PermissionError,match='denied'):
            intent._fixed_generation_present(target)


def test_generation_review_rejects_oversized_sibling_directory_with_bounded_scan(
        tmp_path,monkeypatch):
    order=tmp_path/'orders.sqlite3';scans=[]
    before=tuple(sorted(os.listdir(tmp_path)))
    # This case isolates the bounded sibling scan. Native Windows directory
    # leasing is covered separately and may establish its fixed coordination
    # marker before the scan without creating emergency-cut evidence.
    monkeypatch.setattr(intent,'_pin_directory',lambda _directory:None)
    monkeypatch.setattr(intent,'MAX_DIRECTORY_ENTRIES',2,raising=False)

    class Scan:
        def __init__(self):
            self.names=iter(('ordinary-a','ordinary-b','ordinary-c','ordinary-d'))
            self.count=0;self.closed=False
        def __enter__(self):return self
        def __exit__(self,*_args):self.closed=True
        def __iter__(self):return self
        def __next__(self):
            name=next(self.names);self.count+=1
            return Path(name)

    def scan(_directory):
        result=Scan();scans.append(result);return result

    monkeypatch.setattr(intent.os,'scandir',scan)

    with pytest.raises(OSError,match='EMERGENCY_INTENT_DIRECTORY_LIMIT'):
        intent.generation_snapshot(order)
    assert [(item.count,item.closed) for item in scans]==[(3,True)]
    assert tuple(sorted(os.listdir(tmp_path)))==before


@pytest.mark.parametrize(('limit','succeeds'),((3,False),(4,True)))
def test_generation_publication_reserves_readable_directory_headroom(
        tmp_path,monkeypatch,limit,succeeds):
    order=tmp_path/'orders.sqlite3'
    (tmp_path/'ordinary-a').write_bytes(b'a')
    (tmp_path/'ordinary-b').write_bytes(b'b')
    # Exercise the shared descriptorless accounting independent of the native
    # Windows lease marker; production scans count that marker automatically.
    monkeypatch.setattr(intent,'_pin_directory',lambda _directory:None)
    monkeypatch.setattr(intent,'MAX_DIRECTORY_ENTRIES',limit)
    monkeypatch.setattr(intent,'MAX_GENERATIONS',1)

    if succeeds:
        intent.persist(order)
        assert len(intent.generation_snapshot(order))==1
    else:
        with pytest.raises(OSError,match='EMERGENCY_INTENT_DIRECTORY_LIMIT'):
            intent.persist(order)
        assert intent.generation_snapshot(order)==()
        assert intent.path(order).read_bytes()==intent.RECORD

    assert intent.requested(order)
    intent.clear(order)
    assert not intent.requested(order)


def test_concurrent_generation_publications_reserve_all_remaining_slots(
        tmp_path,monkeypatch):
    order=tmp_path/'orders.sqlite3';(tmp_path/'ordinary').write_bytes(b'x')
    monkeypatch.setattr(intent,'_pin_directory',lambda _directory:None)
    monkeypatch.setattr(intent,'MAX_DIRECTORY_ENTRIES',3)
    monkeypatch.setattr(intent,'MAX_GENERATIONS',2)
    original=intent._generation_names;barrier=threading.Barrier(2)

    def simultaneous(*args,**kwargs):
        result=original(*args,**kwargs)
        if (kwargs.get('reserve_entries') or
                kwargs.get('reserve_generation_slots')):
            barrier.wait(timeout=5)
        return result

    monkeypatch.setattr(intent,'_generation_names',simultaneous)
    errors=[]
    def persist():
        try:intent.persist(order)
        except OSError as error:errors.append(str(error))

    workers=[threading.Thread(target=persist) for _ in range(2)]
    for worker in workers:worker.start()
    for worker in workers:worker.join(timeout=10)

    assert not any(worker.is_alive() for worker in workers)
    assert len(errors)==2
    assert all('EMERGENCY_INTENT_DIRECTORY_LIMIT' in error for error in errors)
    assert intent.generation_snapshot(order)==()
    assert intent.requested(order)
    intent.clear(order)
    assert not intent.requested(order)


def test_generation_review_rejects_well_shaped_slot_outside_allocator_range(
        tmp_path,monkeypatch):
    order=tmp_path/'orders.sqlite3'
    monkeypatch.setattr(intent,'MAX_GENERATIONS',2)
    marker=tmp_path/(intent.GENERATION_PREFIX+'0002')
    marker.write_bytes(intent.RECORD)

    with pytest.raises(OSError,match='EMERGENCY_INTENT_GENERATION_MALFORMED'):
        intent.generation_snapshot(order)
    assert marker.read_bytes()==intent.RECORD
    assert intent.requested(order)


def test_cut_at_intent_clear_boundary_wins_reset_and_repersists(control,monkeypatch):
    c,g,r,*_=control
    c.post('/api/simulate/halt');original=intent.clear_if_generation
    def interrupted(order,expected):
        original(order,expected)
        # Same boundary as an async cut arriving while reset owns trading control.
        with api._cut_lock:
            api._cut_epoch+=1
            r.request_cut()
    monkeypatch.setattr(intent,'clear_if_generation',interrupted)
    reply=c.post('/api/simulate/halt/reset',json={'confirm_reset':True})
    assert reply.status_code==409 and api._halted and r.status()['cut_requested']
    assert g.recovery_report()['halted']
    c.post('/api/simulate/halt')
    assert intent.requested(g._path()) and api._recover_emergency_cut()==(True,True)


def test_standalone_cut_after_durable_reset_cannot_be_cleared_by_portal_reset(
        control,monkeypatch):
    c,g,r,*_=control
    assert c.post('/api/simulate/halt').status_code==200
    original_reset=g.reset

    def reset_then_standalone_cut():
        result=original_reset()
        # The standalone command is a separate process: it cannot advance the
        # Portal's process-local cut epoch or share its Python locks.
        intent.persist(g._path())
        DurableOrderGateway(g._path()).emergency_halt()
        return result

    monkeypatch.setattr(g,'reset',reset_then_standalone_cut)
    reply=c.post('/api/simulate/halt/reset',json={'confirm_reset':True})
    assert reply.status_code==409
    assert reply.json()['detail']=='RESET_INTERRUPTED_BY_EMERGENCY_CUT'
    assert api._halted and r.status()['cut_requested']
    assert intent.requested(g._path()) and g.recovery_report()['halted']


def test_standalone_latch_generation_alone_prevents_transient_clear(
        control,monkeypatch):
    c,g,r,*_=control
    assert c.post('/api/simulate/halt').status_code==200
    original_reset=g.reset

    def reset_then_publish_standalone_generation():
        result=original_reset()
        intent.persist(g._path())
        return result

    monkeypatch.setattr(g,'reset',reset_then_publish_standalone_generation)
    reply=c.post('/api/simulate/halt/reset',json={'confirm_reset':True})
    assert reply.status_code==409
    assert reply.json()['detail']=='RESET_INTERRUPTED_BY_EMERGENCY_CUT'
    assert api._halted and r.status()['cut_requested']
    assert intent.requested(g._path()) and g.recovery_report()['halted']


def test_standalone_generation_after_clear_cannot_receive_reset_acknowledgement(
        control,monkeypatch):
    c,g,r,*_=control
    assert c.post('/api/simulate/halt').status_code==200
    original_clear=intent.clear_if_generation
    actions=[]

    def clear_then_publish_standalone_generation(order,expected):
        cleared=original_clear(order,expected)
        assert cleared
        # This process-external request cannot advance the Portal's epoch.
        intent.persist(order)
        return cleared

    monkeypatch.setattr(intent,'clear_if_generation',
        clear_then_publish_standalone_generation)
    monkeypatch.setattr(api,'audit',actions.append)

    reply=c.post('/api/simulate/halt/reset',json={'confirm_reset':True})

    assert reply.status_code==409
    assert reply.json()['detail']=='RESET_INTERRUPTED_BY_EMERGENCY_CUT'
    assert 'emergency_halt_reset_disengaged' not in actions
    assert api._halted and r.status()['cut_requested']
    assert intent.requested(g._path()) and g.recovery_report()['halted']


def test_reset_clears_only_the_exact_observed_cut_generations(tmp_path):
    order=tmp_path/'orders.sqlite3'
    intent.persist(order)
    observed=intent.generation_snapshot(order)
    assert len(observed)==1
    intent.persist(order)
    current=intent.generation_snapshot(order)
    assert set(observed)<set(current) and len(current)==2
    assert not intent.clear_if_generation(order,observed)
    assert intent.requested(order) and intent.generation_snapshot(order)==current
    intent.clear(order)
    assert not intent.requested(order) and intent.generation_snapshot(order)==()


def test_generation_slots_are_bounded_before_an_excess_file_is_created(
        tmp_path,monkeypatch):
    order=tmp_path/'orders.sqlite3'
    monkeypatch.setattr(intent,'MAX_GENERATIONS',1)
    intent.persist(order)
    before=intent.generation_snapshot(order)
    with pytest.raises(OSError,match='EMERGENCY_INTENT_GENERATION_LIMIT'):
        intent.persist(order)
    assert intent.generation_snapshot(order)==before
    assert len(tuple(tmp_path.glob(intent.GENERATION_PREFIX+'*')))==1
    assert not intent.clear_if_generation(order,before)
    assert intent.requested(order)


def test_same_name_generation_replacement_cannot_be_cleared(tmp_path):
    order=tmp_path/'orders.sqlite3';intent.persist(order)
    observed=intent.generation_snapshot(order);name=observed[0][0]
    marker=tmp_path/name
    # Keep no marker handle open: Windows denies replacing a file opened
    # without delete sharing, while the captured identity is all this test uses.
    replacement=tmp_path/'replacement'
    replacement.write_bytes(intent.RECORD)
    os.replace(replacement,marker)
    current=intent.generation_snapshot(order)
    assert current!=observed and current[0][0]==name
    assert not intent.clear_if_generation(order,observed)
    assert intent.requested(order) and intent.generation_snapshot(order)==current


def test_replacement_at_generation_retirement_boundary_remains_a_cut(
        tmp_path,monkeypatch):
    order=tmp_path/'orders.sqlite3';intent.persist(order)
    observed=intent.generation_snapshot(order)
    marker=tmp_path/observed[0][0];original=intent.os.rename;replaced=False

    def replace_before_retirement(source,retired,*args,**kwargs):
        nonlocal replaced
        if Path(source).name==marker.name and not replaced:
            replacement=tmp_path/'replacement'
            replacement.write_bytes(intent.RECORD)
            os.replace(replacement,marker);replaced=True
        return original(source,retired,*args,**kwargs)

    monkeypatch.setattr(intent.os,'rename',replace_before_retirement)
    assert not intent.clear_if_generation(order,observed)
    assert replaced and intent.requested(order)
    assert intent.path(order).read_bytes()==intent.RECORD


@pytest.mark.parametrize('present',[True,False])
def test_windows_create_permission_error_only_accepts_existing_latch(tmp_path,monkeypatch,present):
    order=tmp_path/'orders.sqlite3';target=intent.path(order)
    if present:target.mkdir()
    original=intent.os.open
    def windows_open(path,*args,**kwargs):
        if path in (target,target.name):raise PermissionError('simulated Windows EACCES')
        return original(path,*args,**kwargs)
    monkeypatch.setattr(intent.os,'open',windows_open)
    if present:
        intent.persist(order)
        assert target.is_dir() and intent.requested(order)
        with pytest.raises(OSError):intent.clear(order)
    else:
        with pytest.raises(PermissionError):intent.persist(order)
        assert not target.exists()


@pytest.mark.skipif(os.name=='nt',reason='POSIX directory descriptor contract')
def test_persist_never_acknowledges_latch_in_replaced_parent(tmp_path,monkeypatch):
    root=tmp_path/'state';order=root/'orders.sqlite3';retired=tmp_path/'retired'
    original=intent.os.fsync;swapped=False
    def swap_after_file_sync(fd):
        nonlocal swapped
        if stat.S_ISREG(os.fstat(fd).st_mode) and not swapped:
            swapped=True;root.rename(retired);root.mkdir()
        return original(fd)
    monkeypatch.setattr(intent.os,'fsync',swap_after_file_sync)
    with pytest.raises(OSError,match='EMERGENCY_INTENT_DIRECTORY_CHANGED'):
        intent.persist(order)
    assert swapped and (retired/'emergency_cut.intent').read_bytes()==intent.RECORD
    assert not intent.requested(order)
    monkeypatch.setattr(intent.os,'fsync',original)
    intent.persist(order)
    assert intent.requested(order)


@pytest.mark.skipif(os.name=='nt',reason='POSIX directory descriptor contract')
def test_clear_never_acknowledges_replaced_parent(tmp_path,monkeypatch):
    root=tmp_path/'state';order=root/'orders.sqlite3';retired=tmp_path/'retired'
    intent.persist(order);original=intent.os.fsync;swapped=False
    def swap_before_directory_sync(fd):
        nonlocal swapped
        if stat.S_ISDIR(os.fstat(fd).st_mode) and not swapped:
            swapped=True;root.rename(retired);root.mkdir()
            intent.path(order).write_bytes(intent.RECORD)
        return original(fd)
    monkeypatch.setattr(intent.os,'fsync',swap_before_directory_sync)
    with pytest.raises(OSError,match='EMERGENCY_INTENT_DIRECTORY_CHANGED'):
        intent.clear(order)
    assert swapped and intent.requested(order)
    assert not (retired/'emergency_cut.intent').exists()


def test_descriptorless_persist_never_acknowledges_replaced_parent(
        tmp_path,monkeypatch):
    root=tmp_path/'state';order=root/'orders.sqlite3';retired=tmp_path/'retired'
    root.mkdir();original=intent.os.fsync;rename_attempted=False
    monkeypatch.setattr(intent,'_pin_directory',lambda _directory:None)
    def swap_after_file_sync(fd):
        nonlocal rename_attempted
        if stat.S_ISREG(os.fstat(fd).st_mode) and not rename_attempted:
            rename_attempted=True;root.rename(retired);root.mkdir()
        return original(fd)
    monkeypatch.setattr(intent.os,'fsync',swap_after_file_sync)
    if os.name=='nt':
        # Even without the directory lease, the still-open latch file denies
        # this parent rename on Windows. That is a conservative failure, not a
        # sampled-identity error, and the durable latch remains observable.
        with pytest.raises(PermissionError):intent.persist(order)
        assert rename_attempted and root.is_dir() and not retired.exists()
        assert intent.path(order).read_bytes()==intent.RECORD
        return
    with pytest.raises(OSError,match='EMERGENCY_INTENT_DIRECTORY_CHANGED'):
        intent.persist(order)
    assert rename_attempted and (retired/'emergency_cut.intent').read_bytes()==intent.RECORD
    assert not intent.requested(order)


def test_descriptorless_clear_never_acknowledges_replaced_parent(
        tmp_path,monkeypatch):
    root=tmp_path/'state';order=root/'orders.sqlite3';retired=tmp_path/'retired'
    intent.persist(order);original=intent.os.unlink;swapped=False
    monkeypatch.setattr(intent,'_pin_directory',lambda _directory:None)
    def unlink_then_replace(selected,*args,**kwargs):
        nonlocal swapped
        result=original(selected,*args,**kwargs)
        if Path(selected)==intent.path(order) and not swapped:
            swapped=True;root.rename(retired);root.mkdir()
            intent.path(order).write_bytes(intent.RECORD)
        return result
    monkeypatch.setattr(intent.os,'unlink',unlink_then_replace)
    with pytest.raises(OSError,match='EMERGENCY_INTENT_DIRECTORY_CHANGED'):
        intent.clear(order)
    assert swapped and intent.requested(order)
    assert not (retired/'emergency_cut.intent').exists()


def test_descriptorless_missing_clear_rechecks_parent_before_acknowledgement(
        tmp_path,monkeypatch):
    root=tmp_path/'state';order=root/'orders.sqlite3';retired=tmp_path/'retired'
    intent.persist(order);original=intent.os.unlink;swapped=False
    monkeypatch.setattr(intent,'_pin_directory',lambda _directory:None)
    def replace_before_missing_unlink(selected,*args,**kwargs):
        nonlocal swapped
        if Path(selected)==intent.path(order) and not swapped:
            swapped=True;root.rename(retired);root.mkdir()
        return original(selected,*args,**kwargs)
    monkeypatch.setattr(intent.os,'unlink',replace_before_missing_unlink)
    with pytest.raises(OSError,match='EMERGENCY_INTENT_DIRECTORY_CHANGED'):
        intent.clear(order)
    assert swapped and not intent.requested(order)
    assert (retired/'emergency_cut.intent').read_bytes()==intent.RECORD
