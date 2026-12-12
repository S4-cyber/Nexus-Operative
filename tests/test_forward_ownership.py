import subprocess
import sys
import threading
import os
import stat
import pytest
from nexus import forward_ownership as ownership
from nexus.forward_ownership import ForwardOwnership
from nexus.paper_forward import PaperForwardRunner
from test_paper_forward import setup


def lock_snapshot(path):
    """Compare owner-file identity without reading a Windows-locked byte."""
    info=path.lstat()
    return (info.st_dev,info.st_ino,info.st_nlink,info.st_size)


def test_second_runner_rejected_before_account_or_session_change(tmp_path,monkeypatch):
    r,g,c=setup(tmp_path,monkeypatch)
    second=PaperForwardRunner(g,c.quote,lambda:c.now)
    before=g.recovery_report();sessions=r.sessions()
    with pytest.raises(ValueError,match='OWNED_BY_ANOTHER_RUNNER'):second.prepare('terrestrial')
    assert g.recovery_report()==before and r.sessions()==sessions
    assert not second.status()['enabled']
    r.stop()
    assert not r.status()['ownership_held']
    assert second.prepare('terrestrial')['ownership_held']
    second.stop()


def test_process_death_releases_os_ownership(tmp_path):
    expression='from nexus.forward_ownership import ForwardOwnership; import sys; lock=ForwardOwnership(sys.argv[1]); lock.acquire(); print("ready",flush=True); sys.stdin.read()'
    process=subprocess.Popen([sys.executable,'-c',expression,str(tmp_path)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    try:
        assert process.stdout.readline().strip()=='ready'
        candidate=ForwardOwnership(tmp_path)
        with pytest.raises(ValueError,match='OWNED_BY_ANOTHER_RUNNER'):candidate.acquire()
        process.kill();process.wait(timeout=10)
        candidate.acquire();assert candidate.held;candidate.release()
    finally:
        if process.poll() is None:process.kill();process.wait(timeout=10)
        process.stdin.close();process.stdout.close()


def test_read_only_availability_probe_never_creates_or_reserves_lock(tmp_path):
    candidate=ForwardOwnership(tmp_path)
    assert candidate.available() and not candidate.path.exists() and not list(tmp_path.iterdir())
    candidate.acquire();candidate.release()


def test_existing_review_lease_never_creates_and_blocks_runner(tmp_path):
    candidate=ForwardOwnership(tmp_path)
    with pytest.raises(ValueError,match='PAPER_FORWARD_OWNER_STORE_UNAVAILABLE'):
        with candidate.existing_lease():pass
    assert not candidate.path.exists() and not list(tmp_path.iterdir())
    candidate.acquire();candidate.release();before=candidate.path.read_bytes()
    with candidate.existing_lease():
        assert candidate.held and not ForwardOwnership(tmp_path).available()
        os.lseek(candidate._fd,0,os.SEEK_SET)
        assert os.read(candidate._fd,2)==before
    assert not candidate.held and candidate.path.read_bytes()==before


def test_existing_review_lease_preserves_process_control_signal(tmp_path,monkeypatch):
    candidate=ForwardOwnership(tmp_path);candidate.acquire();candidate.release()
    review=ForwardOwnership(tmp_path)
    with pytest.raises(KeyboardInterrupt):
        with review.existing_lease():
            monkeypatch.setattr(review,'validate',lambda: (_ for _ in ()).throw(
                ValueError('PAPER_FORWARD_OWNER_STORE_CHANGED')))
            raise KeyboardInterrupt()
    assert not review.held
    before=candidate.path.read_bytes()
    assert candidate.available() and candidate.path.read_bytes()==before
    candidate.acquire();candidate.release()


def test_corrupt_owner_marker_is_never_accepted_or_repaired(tmp_path):
    candidate=ForwardOwnership(tmp_path);candidate.acquire();candidate.release()
    candidate.path.write_bytes(b'1');before=candidate.path.read_bytes()
    for operation in (candidate.available,candidate.acquire,candidate.acquire_existing):
        with pytest.raises(ValueError,match='^PAPER_FORWARD_OWNER_STORE_UNAVAILABLE$'):
            operation()
        assert not candidate.held and candidate.path.read_bytes()==before


def test_active_owner_detects_in_place_marker_corruption(tmp_path):
    candidate=ForwardOwnership(tmp_path);candidate.acquire()
    if os.name=='nt':
        os.lseek(candidate._fd,0,os.SEEK_SET)
        assert os.write(candidate._fd,b'1')==1
        os.fsync(candidate._fd)
    else:candidate.path.write_bytes(b'1')
    with pytest.raises(ValueError,match='^PAPER_FORWARD_OWNER_STORE_CHANGED$'):
        candidate.validate()
    with pytest.raises(ValueError,match='^PAPER_FORWARD_OWNER_STORE_CHANGED$'):
        candidate.release()
    assert not candidate.held and candidate.path.read_bytes()==b'1'


@pytest.mark.skipif(not hasattr(os,'pread'),
    reason='platform requires serialized marker-read fallback')
def test_concurrent_validation_never_touches_shared_marker_offset(
        tmp_path,monkeypatch):
    candidate=ForwardOwnership(tmp_path);candidate.acquire()
    start=threading.Barrier(2);errors=[]
    def shared_offset_used(*_args):
        raise AssertionError('validation used the shared descriptor offset')
    monkeypatch.setattr(ownership.os,'lseek',shared_offset_used)
    monkeypatch.setattr(ownership.os,'read',shared_offset_used)

    def validate():
        start.wait(timeout=2)
        try:candidate.validate()
        except BaseException as error:errors.append(error)

    workers=[threading.Thread(target=validate) for _ in range(2)]
    for worker in workers:worker.start()
    for worker in workers:worker.join(timeout=3)

    assert not any(worker.is_alive() for worker in workers)
    assert errors==[]
    assert candidate.path.read_bytes()==b'0'
    candidate.release()


def test_offset_marker_fallback_serializes_complete_transaction(
        tmp_path,monkeypatch):
    candidate=ForwardOwnership(tmp_path);candidate.acquire()
    gate=threading.Lock();counts=dict(enters=0,active=0,maximum=0)
    events=[]
    class Guard:
        def __enter__(self):
            gate.acquire();counts['enters']+=1;counts['active']+=1
            counts['maximum']=max(counts['maximum'],counts['active'])
        def __exit__(self,*_args):
            counts['active']-=1;gate.release()

    monkeypatch.setattr(ownership,'_POSITIONAL_READ',None,raising=False)
    monkeypatch.setattr(ownership,'_MARKER_CONTENT_LOCK',Guard())
    def seek(*_args):
        assert counts['active']==1
        events.append((threading.get_ident(),'seek'));return 0
    def read(*_args):
        assert counts['active']==1
        events.append((threading.get_ident(),'read'));return b'0'
    monkeypatch.setattr(ownership.os,'lseek',seek)
    monkeypatch.setattr(ownership.os,'read',read)
    start=threading.Barrier(2);errors=[]
    def validate():
        start.wait(timeout=2)
        try:candidate.validate()
        except BaseException as error:errors.append(error)

    workers=[threading.Thread(target=validate) for _ in range(2)]
    for worker in workers:worker.start()
    for worker in workers:worker.join(timeout=3)

    assert not any(worker.is_alive() for worker in workers)
    assert errors==[]
    assert counts==dict(enters=2,active=0,maximum=1)
    assert [event for _,event in events]==['seek','read','seek']*2
    assert events[0][0]==events[1][0]==events[2][0]
    assert events[3][0]==events[4][0]==events[5][0]
    candidate.release()


def test_acquire_rechecks_marker_after_lock(tmp_path,monkeypatch):
    candidate=ForwardOwnership(tmp_path);candidate.acquire();candidate.release()
    original=ownership._marker_content;calls=[0]
    def corrupt_after_first_check(fd,*,changed=False):
        calls[0]+=1;result=original(fd,changed=changed)
        if calls[0]==1:
            # Mutate through the owning descriptor. Windows correctly denies a
            # second handle while the mandatory byte-range lock is held.
            os.lseek(fd,0,os.SEEK_SET)
            assert os.write(fd,b'1')==1
            os.fsync(fd)
        return result
    monkeypatch.setattr(ownership,'_marker_content',corrupt_after_first_check)
    with pytest.raises(ValueError,match='^PAPER_FORWARD_OWNER_STORE_CHANGED$'):
        candidate.acquire_existing()
    assert calls[0]==2 and not candidate.held and candidate.path.read_bytes()==b'1'


@pytest.mark.skipif(os.name=='nt',reason='POSIX mode bits are not Windows ACL evidence')
def test_posix_owner_file_rejects_foreign_write_without_repair(tmp_path):
    candidate=ForwardOwnership(tmp_path);candidate.acquire();candidate.release()
    candidate.path.chmod(0o660);before=candidate.path.read_bytes()
    for operation in (candidate.available,candidate.acquire,candidate.acquire_existing):
        with pytest.raises(ValueError,match='^PAPER_FORWARD_OWNER_STORE_UNAVAILABLE$'):
            operation()
        assert not candidate.held and candidate.path.read_bytes()==before


@pytest.mark.skipif(os.name=='nt',reason='POSIX mode bits are not Windows ACL evidence')
def test_active_owner_detects_posix_mode_drift(tmp_path):
    candidate=ForwardOwnership(tmp_path);candidate.acquire();candidate.path.chmod(0o660)
    with pytest.raises(ValueError,match='^PAPER_FORWARD_OWNER_STORE_CHANGED$'):
        candidate.validate()
    with pytest.raises(ValueError,match='^PAPER_FORWARD_OWNER_STORE_CHANGED$'):
        candidate.release()
    assert not candidate.held and candidate.path.read_bytes()==b'0'


@pytest.mark.skipif(os.name=='nt',reason='POSIX mode bits are not Windows ACL evidence')
def test_posix_owner_directory_rejects_foreign_write_without_repair(tmp_path):
    root=tmp_path/'owner-root';root.mkdir();root.chmod(0o770)
    candidate=ForwardOwnership(root)
    for operation in (candidate.available,candidate.acquire,candidate.acquire_existing):
        with pytest.raises(ValueError,match='^PAPER_FORWARD_OWNER_STORE_UNAVAILABLE$'):
            operation()
        assert not candidate.held and not candidate.path.exists()


@pytest.mark.skipif(os.name=='nt',reason='POSIX mode bits are not Windows ACL evidence')
def test_active_owner_detects_posix_directory_mode_drift(tmp_path):
    root=tmp_path/'owner-root';candidate=ForwardOwnership(root);candidate.acquire()
    root.chmod(0o770)
    with pytest.raises(ValueError,match='^PAPER_FORWARD_OWNER_STORE_CHANGED$'):
        candidate.validate()
    with pytest.raises(ValueError,match='^PAPER_FORWARD_OWNER_STORE_CHANGED$'):
        candidate.release()
    assert not candidate.held and candidate.path.read_bytes()==b'0'
    root.chmod(0o700)


@pytest.mark.skipif(os.name=='nt',reason='POSIX mode bits are not Windows ACL evidence')
def test_created_posix_owner_directory_is_private(tmp_path):
    root=tmp_path/'new-owner-root';candidate=ForwardOwnership(root);candidate.acquire()
    assert stat.S_IMODE(root.stat().st_mode)&0o077==0
    candidate.release()


@pytest.mark.skipif(os.name=='nt',reason='POSIX ownership is not Windows ACL evidence')
def test_posix_foreign_owned_scope_is_rejected():
    foreign=type('ForeignStat',(),dict(st_uid=os.geteuid()+1,st_mode=0o40700))()
    with pytest.raises(ValueError,match='^PAPER_FORWARD_OWNER_STORE_UNAVAILABLE$'):
        ownership._posix_owner_scope(foreign,directory=True)


def test_availability_probe_detects_external_process_without_mutation(tmp_path):
    expression='from nexus.forward_ownership import ForwardOwnership; import sys; lock=ForwardOwnership(sys.argv[1]); lock.acquire(); print("ready",flush=True); sys.stdin.read()'
    process=subprocess.Popen([sys.executable,'-c',expression,str(tmp_path)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    try:
        assert process.stdout.readline().strip()=='ready';candidate=ForwardOwnership(tmp_path)
        before=lock_snapshot(candidate.path);assert not candidate.available()
        assert lock_snapshot(candidate.path)==before
        process.kill();process.wait(timeout=10)
        assert candidate.available() and lock_snapshot(candidate.path)==before
        assert candidate.path.read_bytes()==b'0'
    finally:
        if process.poll() is None:process.kill();process.wait(timeout=10)
        process.stdin.close();process.stdout.close()


@pytest.mark.parametrize('operation',['available','acquire','acquire_existing'])
def test_inherited_marker_is_checked_only_after_lock(tmp_path,monkeypatch,operation):
    candidate=ForwardOwnership(tmp_path);candidate.acquire();candidate.release()
    original_lock=ownership._lock;original_marker=ownership._marker_content
    locked=[False]
    def lock(fd):
        original_lock(fd);locked[0]=True
    def marker(fd,*,changed=False):
        assert locked[0]
        return original_marker(fd,changed=changed)
    monkeypatch.setattr(ownership,'_lock',lock)
    monkeypatch.setattr(ownership,'_marker_content',marker)
    result=getattr(candidate,operation)()
    if operation=='available':assert result is True
    else:assert candidate.held;candidate.release()


def test_busy_inherited_marker_is_never_read(tmp_path,monkeypatch):
    candidate=ForwardOwnership(tmp_path);candidate.acquire();candidate.release()
    def busy(fd):raise PermissionError('simulated byte-range owner')
    monkeypatch.setattr(ownership,'_lock',busy)
    monkeypatch.setattr(ownership,'_marker_content',lambda *a,**k:
        pytest.fail('busy marker was read before ownership'))
    assert candidate.available() is False
    for operation in (candidate.acquire,candidate.acquire_existing):
        with pytest.raises(ValueError,match='OWNED_BY_ANOTHER_RUNNER'):
            operation()


@pytest.mark.parametrize('kind',['symlink','hardlink','oversized'])
def test_unsafe_owner_store_is_rejected_without_touching_target(tmp_path,kind):
    candidate=ForwardOwnership(tmp_path);target=tmp_path/'private-target'
    target.write_bytes(b'PRIVATE')
    if kind=='symlink':
        try:candidate.path.symlink_to(target)
        except OSError:pytest.skip('file symlink unavailable')
    elif kind=='hardlink':
        try:os.link(target,candidate.path)
        except OSError:pytest.skip('hardlink unavailable')
    else:candidate.path.write_bytes(b'oversized')
    before=target.read_bytes()
    with pytest.raises(ValueError,match='PAPER_FORWARD_OWNER_STORE_UNAVAILABLE'):candidate.available()
    with pytest.raises(ValueError,match='PAPER_FORWARD_OWNER_STORE_UNAVAILABLE'):candidate.acquire()
    assert target.read_bytes()==before and not candidate.held


def test_unsafe_owner_directory_symlink_is_rejected_without_touching_target(tmp_path):
    target=tmp_path/'private-target';target.mkdir();root=tmp_path/'owner-root'
    try:root.symlink_to(target,target_is_directory=True)
    except OSError:pytest.skip('directory symlink unavailable')
    candidate=ForwardOwnership(root)
    with pytest.raises(ValueError,match='PAPER_FORWARD_OWNER_STORE_UNAVAILABLE'):
        candidate.available()
    with pytest.raises(ValueError,match='PAPER_FORWARD_OWNER_STORE_UNAVAILABLE'):
        candidate.acquire()
    assert not list(target.iterdir()) and not candidate.held


def test_release_rejects_late_owner_directory_replacement(tmp_path,monkeypatch):
    root=tmp_path/'owner-root';candidate=ForwardOwnership(root);candidate.acquire()
    if os.name=='nt':
        # Windows may deny moving a directory containing a mandatory-share
        # locked file. Inject the equivalent acquired-directory disagreement.
        candidate._directory_identity=(-1,-1)
    else:
        retired=tmp_path/'retired-owner-root';os.replace(root,retired);root.mkdir()
        # Preserve the same regular single-link lock inode and public lock path.
        # Only the containing storage-directory identity now disagrees.
        os.replace(retired/candidate.path.name,candidate.path)
        assert os.path.samestat(os.fstat(candidate._fd),candidate.path.lstat())
    with pytest.raises(ValueError,match='PAPER_FORWARD_OWNER_STORE_CHANGED'):
        candidate.validate()
    with pytest.raises(ValueError,match='PAPER_FORWARD_OWNER_STORE_CHANGED'):
        candidate.release()
    assert not candidate.held


def test_validate_rechecks_directory_after_lock_path_sample(tmp_path,monkeypatch):
    root=tmp_path/'owner-root';candidate=ForwardOwnership(root);candidate.acquire()
    original=ownership._directory_identity;calls=[0]
    if os.name=='nt':
        def replace_after_first_sample(path,before=None,*,changed=False):
            result=original(path,before,changed=changed);calls[0]+=int(changed)
            if calls[0]==2:raise ValueError('PAPER_FORWARD_OWNER_STORE_CHANGED')
            return result
    else:
        retired=tmp_path/'retired-owner-root'
        def replace_after_first_sample(path,before=None,*,changed=False):
            result=original(path,before,changed=changed)
            if changed and calls[0]==0:
                calls[0]+=1;os.replace(root,retired);root.mkdir()
                os.replace(retired/candidate.path.name,candidate.path)
                assert os.path.samestat(os.fstat(candidate._fd),candidate.path.lstat())
            return result
    monkeypatch.setattr(ownership,'_directory_identity',replace_after_first_sample)
    with pytest.raises(ValueError,match='PAPER_FORWARD_OWNER_STORE_CHANGED'):
        candidate.validate()
    try:candidate.release()
    except ValueError as error:assert str(error)=='PAPER_FORWARD_OWNER_STORE_CHANGED'
    assert not candidate.held


def test_release_rejects_late_owner_path_replacement(tmp_path,monkeypatch):
    candidate=ForwardOwnership(tmp_path);candidate.acquire()
    if os.name=='nt':
        # Windows correctly denies renaming the mandatory-share locked file;
        # inject the equivalent late identity disagreement for portable exit
        # error-priority coverage.
        monkeypatch.setattr(candidate,'validate',
            lambda: (_ for _ in ()).throw(ValueError('PAPER_FORWARD_OWNER_STORE_CHANGED')))
    else:
        retired=tmp_path/'retired-owner.lock';os.replace(candidate.path,retired)
        candidate.path.write_bytes(b'0')
        with pytest.raises(ValueError,match='PAPER_FORWARD_OWNER_STORE_CHANGED'):
            candidate.validate()
    with pytest.raises(ValueError,match='PAPER_FORWARD_OWNER_STORE_CHANGED'):
        candidate.release()
    assert not candidate.held


def test_runtime_owner_replacement_fails_before_quote_or_order_mutation(tmp_path,monkeypatch):
    r,g,c=setup(tmp_path,monkeypatch);before_history=r.history();before_orders=g.recovery_report()
    replacement=[None]
    def replace_during_fetch(product):
        if os.name=='nt':
            monkeypatch.setattr(r._ownership,'validate',
                lambda: (_ for _ in ()).throw(ValueError('PAPER_FORWARD_OWNER_STORE_CHANGED')))
        else:
            retired=tmp_path/'retired-forward-owner.lock'
            os.replace(r._ownership.path,retired);r._ownership.path.write_bytes(b'0')
            replacement[0]=ForwardOwnership(tmp_path);replacement[0].acquire()
        return c.quote(product)
    r.fetcher=replace_during_fetch
    with pytest.raises(ValueError,match='PAPER_FORWARD_OWNER_STORE_CHANGED'):
        r.single_cycle()
    assert not r.status()['enabled'] and not r.status()['ownership_held']
    assert r.history()==before_history and g.recovery_report()==before_orders
    # The process-independent cut signal never depends on the owner lock.
    r.request_cut();assert r.status()['cut_requested']
    if replacement[0] is not None:replacement[0].release()


def test_failed_preparation_releases_ownership(tmp_path,monkeypatch):
    r,g,c=setup(tmp_path,monkeypatch);r.stop()
    with pytest.raises(ValueError,match='POLICY_NOT_ADMITTED'):r.prepare('terrestrial','invalid')
    candidate=ForwardOwnership(tmp_path);candidate.acquire();candidate.release()


def test_stop_during_fetch_keeps_ownership_until_cycle_finishes(tmp_path,monkeypatch):
    r,g,c=setup(tmp_path,monkeypatch);entered=threading.Event();release=threading.Event()
    def fetch(product):
        entered.set();release.wait(timeout=10);return c.quote(product)
    r.fetcher=fetch
    cycle=threading.Thread(target=r.single_cycle);cycle.start()
    try:
        assert entered.wait(timeout=5)
        r.stop();assert r.status()['ownership_held']
        candidate=ForwardOwnership(tmp_path)
        with pytest.raises(ValueError,match='OWNED_BY_ANOTHER_RUNNER'):candidate.acquire()
    finally:
        release.set();cycle.join(timeout=10)
    assert not cycle.is_alive() and not r.status()['ownership_held']
    assert not g.recovery_report()['orders']
    candidate.acquire();candidate.release()


def test_failure_pause_releases_ownership(tmp_path,monkeypatch):
    r,g,c=setup(tmp_path,monkeypatch);r.fetcher=lambda product:None
    for _ in range(3):r.single_cycle()
    assert not r.status()['enabled'] and not r.status()['ownership_held']
    candidate=ForwardOwnership(tmp_path);candidate.acquire();candidate.release()


def test_worker_start_failure_releases_ownership(tmp_path,monkeypatch):
    r,g,c=setup(tmp_path,monkeypatch);r.stop()
    def fail_start(self):raise RuntimeError('cannot start worker')
    monkeypatch.setattr(threading.Thread,'start',fail_start)
    with pytest.raises(RuntimeError,match='cannot start worker'):r.start('terrestrial')
    assert not r.status()['ownership_held'] and not r.status()['enabled']
    candidate=ForwardOwnership(tmp_path);candidate.acquire();candidate.release()


@pytest.mark.parametrize('signal',[KeyboardInterrupt,SystemExit])
def test_terminal_stop_process_control_releases_ownership(
        tmp_path,monkeypatch,signal):
    runner,gateway,clock=setup(tmp_path,monkeypatch)
    runner.clock=lambda:(_ for _ in ()).throw(signal('CONTROL'))
    with pytest.raises(signal):runner.stop('PROCESS_CONTROL_TEST')
    status=runner.status()
    assert not status['enabled'] and not status['ownership_held']
    assert not gateway.recovery_report()['orders']
    candidate=ForwardOwnership(tmp_path);candidate.acquire();candidate.release()


@pytest.mark.parametrize('signal',[KeyboardInterrupt,SystemExit])
def test_worker_process_control_is_observable_and_releases_ownership(
        tmp_path,monkeypatch,signal):
    observed=[];raised=threading.Event();entered=threading.Event();release=threading.Event()
    def hook(arguments):
        observed.append(arguments.exc_type);raised.set()
    monkeypatch.setattr(threading,'excepthook',hook)
    runner,gateway,clock=setup(tmp_path,monkeypatch);runner.stop()
    def fail_fetch(_product):
        entered.set();assert release.wait(5);raise signal('CONTROL')
    runner.fetcher=fail_fetch
    started=runner.start('terrestrial')
    assert started['worker_alive'] and entered.wait(5)
    release.set();assert raised.wait(5)
    runner._thread.join(timeout=5)
    status=runner.status()
    assert observed==[signal] and not status['worker_alive']
    assert not status['enabled'] and not status['ownership_held']
    assert not gateway.recovery_report()['orders']
    candidate=ForwardOwnership(tmp_path);candidate.acquire();candidate.release()


def test_worker_stop_timeout_never_records_terminal_or_releases_live_owner(
        tmp_path,monkeypatch):
    runner,gateway,clock=setup(tmp_path,monkeypatch);runner.stop()
    entered=threading.Event();release=threading.Event()
    def blocked(_product):
        entered.set();assert release.wait(5);return clock.quote(_product)
    runner.fetcher=blocked
    monkeypatch.setattr('nexus.paper_forward.STOP_JOIN_TIMEOUT',.01)
    runner.start('terrestrial');assert entered.wait(5)
    try:
        with pytest.raises(ValueError,match='PAPER_FORWARD_STOP_QUIESCENCE_TIMEOUT'):
            runner.stop('APPLICATION_SHUTDOWN')
        status=runner.status()
        assert status['worker_alive'] and status['ownership_held']
        assert status['last_error']=='STOP_QUIESCENCE_TIMEOUT'
        session=runner.sessions()['sessions'][0]
        assert session['stored_state']=='RUNNING' and 'STOP' not in session['counts']
    finally:
        release.set();runner._thread.join(timeout=5)
    assert not runner.status()['worker_alive'] and not runner.status()['ownership_held']
    assert runner.sessions()['sessions'][0]['effective_state']=='STOPPED_WITHOUT_FINAL_RECORD'
    candidate=ForwardOwnership(tmp_path);candidate.acquire();candidate.release()
