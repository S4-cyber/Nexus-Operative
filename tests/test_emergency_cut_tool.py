"""Standalone installed cut and running-loop latch acceptance; local paper only."""
import builtins
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from fastapi.testclient import TestClient
import pytest

from nexus import emergency_intent
from nexus import emergency_priority
from nexus.emergency_cut_tool import PUBLIC_KEYS
from nexus.durable_orders import DurableOrderGateway
from nexus.paper_forward import PaperForwardRunner
from nexus.tier_permissions import configure
from test_paper_forward import Clock,warmup

ROOT=Path(__file__).resolve().parents[1]


def test_emergency_cli_process_control_fixture_is_exact_non_authoritative():
    from nexus.emergency_cut_tool import (
        CLI_PROCESS_CONTROL_AUTHORITY_FLAGS,CLI_PROCESS_CONTROL_CHECKS,
        CLI_PROCESS_CONTROL_PUBLIC_KEYS,cli_process_control_fixture)
    report=cli_process_control_fixture()
    assert type(report) is dict and frozenset(report)==CLI_PROCESS_CONTROL_PUBLIC_KEYS
    assert report['source']=='TEMPORARY_EMERGENCY_CLI_PROCESS_CONTROL_FIXTURE'
    assert report['passed'] is True
    assert all(report[key] is True for key in CLI_PROCESS_CONTROL_CHECKS)
    supported=hasattr(builtins,'BaseExceptionGroup')
    assert report['process_control_groups_supported'] is supported
    assert report['emergency_cli_process_control_group_failed_closed'] is supported
    assert report['launcher_process_control_group_failed_closed'] is supported
    assert all(report[key] is False
        for key in CLI_PROCESS_CONTROL_AUTHORITY_FLAGS)


@pytest.mark.parametrize(('signal_type','code'),(
    (KeyboardInterrupt,None),(SystemExit,0),(SystemExit,7)))
def test_emergency_cli_process_control_is_fixed_nonzero_failure(
        monkeypatch,capsys,signal_type,code):
    from nexus import emergency_cut_tool
    raised=signal_type() if code is None else signal_type(code)
    def fail():raise raised
    monkeypatch.setattr(emergency_cut_tool,'activate',fail)
    assert emergency_cut_tool.main()==2
    captured=capsys.readouterr()
    assert captured.out=='NEXUS_EMERGENCY_STOP_FAILED\n'
    assert captured.err=='' and 'PRIVATE' not in captured.out


@pytest.mark.skipif(not hasattr(builtins,'BaseExceptionGroup'),
    reason='native exception groups require Python 3.11+')
def test_emergency_cli_nested_process_control_group_is_fixed_failure(
        monkeypatch,capsys):
    from nexus import emergency_cut_tool
    raised=builtins.BaseExceptionGroup('PRIVATE GROUP',[
        RuntimeError('PRIVATE MEMBER'),
        builtins.BaseExceptionGroup('PRIVATE NESTED',[SystemExit(0)])])
    monkeypatch.setattr(emergency_cut_tool,'activate',lambda:(_ for _ in ()).throw(raised))
    assert emergency_cut_tool.main()==2
    captured=capsys.readouterr()
    assert captured.out=='NEXUS_EMERGENCY_STOP_FAILED\n'
    assert captured.err=='' and 'PRIVATE' not in captured.out


def test_emergency_cli_does_not_swallow_unrelated_base_exception(
        monkeypatch,capsys):
    from nexus import emergency_cut_tool
    raised=GeneratorExit('PRIVATE GENERATOR EXIT')
    monkeypatch.setattr(emergency_cut_tool,'activate',lambda:(_ for _ in ()).throw(raised))
    with pytest.raises(GeneratorExit) as observed:emergency_cut_tool.main()
    assert observed.value is raised
    captured=capsys.readouterr();assert captured.out==captured.err==''


@pytest.mark.parametrize('signal',[KeyboardInterrupt('PRIVATE PRIORITY'),
    SystemExit(0)])
def test_priority_process_control_runs_cut_before_exact_signal_propagation(
        tmp_path,monkeypatch,signal):
    from nexus.emergency_cut_tool import activate
    monkeypatch.setattr(emergency_priority,'request',
        lambda:(_ for _ in ()).throw(signal))

    with pytest.raises(type(signal)) as observed:
        activate(tmp_path)

    assert observed.value is signal
    order_path=tmp_path/'order_lifecycle.sqlite3'
    assert emergency_intent.requested(order_path) is True
    assert DurableOrderGateway(order_path).halt_recovery_report()=={
        'journal_present':True,'commands':1,'halted':True}


def test_priority_system_exit_cli_failure_retains_cold_cut(
        tmp_path,monkeypatch,capsys):
    from nexus import emergency_cut_tool
    signal=SystemExit(0)
    monkeypatch.setattr(emergency_priority,'request',
        lambda:(_ for _ in ()).throw(signal))

    assert emergency_cut_tool._run_cli(lambda:emergency_cut_tool.activate(
        tmp_path))==2

    captured=capsys.readouterr()
    assert captured.out=='NEXUS_EMERGENCY_STOP_FAILED\n'
    assert captured.err==''
    order_path=tmp_path/'order_lifecycle.sqlite3'
    assert emergency_intent.requested(order_path) is True
    assert DurableOrderGateway(order_path).halt_recovery_report()=={
        'journal_present':True,'commands':1,'halted':True}


@pytest.mark.skipif(not hasattr(builtins,'BaseExceptionGroup'),
    reason='native exception groups require Python 3.11+')
def test_priority_process_control_group_runs_cut_before_exact_group_propagation(
        tmp_path,monkeypatch):
    from nexus.emergency_cut_tool import activate
    signal=builtins.BaseExceptionGroup('PRIVATE PRIORITY GROUP',[
        RuntimeError('PRIVATE ORDINARY MEMBER'),
        builtins.BaseExceptionGroup('PRIVATE NESTED',[KeyboardInterrupt()])])
    monkeypatch.setattr(emergency_priority,'request',
        lambda:(_ for _ in ()).throw(signal))

    with pytest.raises(builtins.BaseExceptionGroup) as observed:
        activate(tmp_path)

    assert observed.value is signal
    order_path=tmp_path/'order_lifecycle.sqlite3'
    assert emergency_intent.requested(order_path) is True
    assert DurableOrderGateway(order_path).halt_recovery_report()=={
        'journal_present':True,'commands':1,'halted':True}


def test_priority_unrelated_base_exception_propagates_before_storage(
        tmp_path,monkeypatch):
    from nexus.emergency_cut_tool import activate
    root=tmp_path/'unused';signal=GeneratorExit('PRIVATE PRIORITY EXIT')
    monkeypatch.setattr(emergency_priority,'request',
        lambda:(_ for _ in ()).throw(signal))

    with pytest.raises(GeneratorExit) as observed:
        activate(root)

    assert observed.value is signal
    assert not root.exists()


@pytest.mark.parametrize(('signal_type','code'),(
    (KeyboardInterrupt,None),(SystemExit,0),(SystemExit,7)))
def test_installed_emergency_launcher_process_control_is_fixed_failure(
        monkeypatch,capsys,signal_type,code):
    from portable import desktop
    raised=signal_type() if code is None else signal_type(code)
    monkeypatch.setattr(desktop,'_select_emergency_data_root',
        lambda:(_ for _ in ()).throw(raised))
    assert desktop.main(['--emergency-stop'])==2
    captured=capsys.readouterr()
    assert captured.out=='NEXUS_EMERGENCY_STOP_FAILED\n'
    assert captured.err=='' and 'PRIVATE' not in captured.out


@pytest.mark.skipif(not hasattr(builtins,'BaseExceptionGroup'),
    reason='native exception groups require Python 3.11+')
def test_installed_emergency_launcher_nested_process_control_group_is_fixed(
        monkeypatch,capsys):
    from portable import desktop
    raised=builtins.BaseExceptionGroup('PRIVATE GROUP',[
        RuntimeError('PRIVATE MEMBER'),
        builtins.BaseExceptionGroup('PRIVATE NESTED',[KeyboardInterrupt()])])
    monkeypatch.setattr(desktop,'_select_emergency_data_root',
        lambda:(_ for _ in ()).throw(raised))
    assert desktop.main(['--emergency-stop'])==2
    captured=capsys.readouterr()
    assert captured.out=='NEXUS_EMERGENCY_STOP_FAILED\n'
    assert captured.err=='' and 'PRIVATE' not in captured.out


def test_installed_emergency_launcher_reraises_unrelated_base_exception(
        monkeypatch,capsys):
    from portable import desktop
    raised=GeneratorExit('PRIVATE GENERATOR EXIT')
    monkeypatch.setattr(desktop,'_select_emergency_data_root',
        lambda:(_ for _ in ()).throw(raised))
    with pytest.raises(GeneratorExit) as observed:
        desktop.main(['--emergency-stop'])
    assert observed.value is raised
    captured=capsys.readouterr();assert captured.out==captured.err==''


def test_installed_emergency_launcher_import_failure_is_fixed_and_private(
        monkeypatch,capsys):
    from portable import desktop
    original_import=builtins.__import__
    def fail_emergency_import(name,*args,**kwargs):
        if name=='nexus.emergency_cut_tool':
            raise ImportError('PRIVATE BROKEN INSTALL PATH')
        return original_import(name,*args,**kwargs)
    monkeypatch.setattr(builtins,'__import__',fail_emergency_import)
    assert desktop._run_emergency_stop(lambda:None)==2
    captured=capsys.readouterr()
    assert captured.out=='NEXUS_EMERGENCY_STOP_FAILED\n'
    assert captured.err=='' and 'PRIVATE' not in captured.out


def command(data):
    return subprocess.run([sys.executable,str(ROOT/'portable/desktop.py'),'--emergency-stop'],
        cwd=ROOT,env={**os.environ,'NEXUS_PORTABLE_DATA':str(data)},capture_output=True,text=True,timeout=20)


def test_standalone_command_durably_cuts_without_starting_desktop_or_network(tmp_path):
    result=command(tmp_path)
    assert result.returncode==0 and not result.stderr
    report=json.loads(result.stdout)
    assert type(report) is dict and frozenset(report)==PUBLIC_KEYS
    assert report['passed'] and report['emergency_cut_state']=='VERIFIED'
    assert report['intent_preceded_durable_halt'] and report['emergency_intent_present']
    assert report['durable_order_halt_confirmed'] and report['halted']
    assert report['emergency_priority_attempted'] is (os.name=='nt')
    assert report['emergency_priority_confirmed'] is (os.name=='nt')
    assert report['emergency_priority_class']==('HIGH' if os.name=='nt' else 'STANDARD')
    assert report['data_root_path_pinned'] is True
    assert all(report[key] is False for key in ('desktop_started','network_requested',
        'credential_access_requested','broker_connected','live_orders_enabled',
        'money_movement_enabled','reset_available','automatic_restart'))
    assert emergency_intent.requested(tmp_path/'order_lifecycle.sqlite3')
    gateway=DurableOrderGateway(tmp_path/'order_lifecycle.sqlite3')
    assert gateway.recovery_report()['halted']
    with pytest.raises(ValueError,match='EMERGENCY_CUT_REQUESTED'):
        gateway.submit('after-cut','BTC-USD','BUY',1,tier='terrestrial')


def test_installed_emergency_launcher_leaves_absent_root_for_activation(
        tmp_path, monkeypatch, capsys):
    from portable import desktop
    root = tmp_path/'absent-root'
    observed = []
    monkeypatch.setenv('NEXUS_PORTABLE_DATA', str(root))
    def priority():
        observed.append(root.exists())
        return dict(
            attempted=False, confirmed=False, priority_class='STANDARD')
    monkeypatch.setattr(emergency_priority, 'request', priority)

    assert desktop.main(['--emergency-stop']) == 0

    report = json.loads(capsys.readouterr().out)
    assert observed == [False]
    assert report['passed'] and report['data_root_path_pinned']
    assert emergency_intent.requested(root/'order_lifecycle.sqlite3')
    assert DurableOrderGateway(
        root/'order_lifecycle.sqlite3').recovery_report()['halted']


def test_external_cut_vetoes_inflight_quote_before_submit(tmp_path,monkeypatch):
    monkeypatch.setenv('NEXUS_PORTABLE_DATA',str(tmp_path));configure('terrestrial',True)
    clock=Clock();gateway=DurableOrderGateway(tmp_path/'order_lifecycle.sqlite3')
    runner=PaperForwardRunner(gateway,clock.quote,lambda:clock.now);runner.prepare('terrestrial')
    warmup(runner,clock)
    before=[row['id'] for row in gateway.recovery_report()['orders']]
    entered=threading.Event();release=threading.Event();outcome=[]
    def blocked(product):
        entered.set();assert release.wait(10);return clock.quote(product)
    runner.fetcher=blocked;clock.now+=5;clock.price=102
    worker=threading.Thread(target=lambda:outcome.append(runner.single_cycle()))
    worker.start();assert entered.wait(5)
    stopped=command(tmp_path)
    assert stopped.returncode==0 and json.loads(stopped.stdout)['passed']
    assert runner.status()['cut_requested'] and not runner.status()['enabled']
    release.set();worker.join(5);assert not worker.is_alive()
    assert outcome[0]['reason']=='STOPPED_DURING_FETCH'
    after=gateway.recovery_report()
    assert after['halted'] and [row['id'] for row in after['orders']]==before
    # The still-running API adopts the external latch without an app/event-loop
    # restart and exposes the existing explicit, disengaged reset workflow.
    from nexus import app as api
    monkeypatch.setattr(api,'research_order_gateway',gateway)
    monkeypatch.setattr(api,'paper_forward_runner',runner)
    monkeypatch.setattr(api,'_halted',False);monkeypatch.setattr(api,'_cut_confirmed',False)
    monkeypatch.setattr(api,'_cut_pending',0);monkeypatch.setattr(api,'_paused',True)
    state=api.status()
    assert state['halted'] and state['emergency_cut_state']=='UNCONFIRMED'
    reset=TestClient(api.app).post('/api/simulate/halt/reset',json={'confirm_reset':True})
    assert reset.status_code==200 and reset.json()['emergency_cut_state']=='CLEAR'
    assert not emergency_intent.requested(gateway._path())
    assert not gateway.recovery_report()['halted'] and not runner.status()['enabled']


def test_unreadable_external_latch_check_fails_closed(tmp_path,monkeypatch):
    gateway=DurableOrderGateway(tmp_path/'order_lifecycle.sqlite3')
    runner=PaperForwardRunner(gateway)
    monkeypatch.setattr(emergency_intent,'requested',lambda *_:(_ for _ in ()).throw(PermissionError('PRIVATE')))
    assert runner.status()['cut_requested'] and not runner.status()['enabled']


def test_command_failure_does_not_echo_private_data_or_start_desktop(tmp_path):
    blocked=tmp_path/'PRIVATE_DATA_ROOT';blocked.write_text('not a directory')
    result=command(blocked)
    assert result.returncode==2 and result.stdout=='NEXUS_EMERGENCY_STOP_FAILED\n'
    assert not result.stderr and 'PRIVATE_DATA_ROOT' not in result.stdout


def test_priority_failure_never_prevents_latch_or_durable_halt(tmp_path,monkeypatch):
    monkeypatch.setattr(emergency_priority,'request',lambda:dict(
        attempted=True,confirmed=False,priority_class='STANDARD'))
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert report['passed'] and report['durable_order_halt_confirmed']
    assert report['emergency_priority_attempted'] and not report['emergency_priority_confirmed']
    assert emergency_intent.requested(tmp_path/'order_lifecycle.sqlite3')


@pytest.mark.skipif(os.name=='nt',reason='POSIX owner/mode policy is separate from Windows ACL acceptance')
def test_group_or_world_writable_root_during_priority_cannot_claim_verified_cut(
        tmp_path,monkeypatch):
    root=tmp_path/'state';root.mkdir(mode=0o700);root.chmod(0o700)
    def expose_root():
        root.chmod(0o777)
        return dict(attempted=False,confirmed=False,priority_class='STANDARD')
    monkeypatch.setattr(emergency_priority,'request',expose_root)
    from nexus.emergency_cut_tool import activate

    report=activate(root)

    assert not report['passed']
    assert report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['data_root_path_pinned']


@pytest.mark.skipif(os.name=='nt',
    reason='POSIX parent owner/mode policy is separate from Windows ACL acceptance')
def test_peer_writable_immediate_parent_cannot_claim_verified_cut(
        tmp_path,monkeypatch):
    parent=tmp_path/'selected';root=parent/'state'
    root.mkdir(parents=True,mode=0o700);root.chmod(0o700)
    def expose_parent():
        parent.chmod(0o770)
        return dict(attempted=False,confirmed=False,priority_class='STANDARD')
    monkeypatch.setattr(emergency_priority,'request',expose_parent)

    from nexus.emergency_cut_tool import activate
    report=activate(root)

    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['data_root_path_pinned']
    assert not (root/'order_lifecycle.sqlite3').exists()


def test_same_root_inode_moved_into_replacement_parent_cannot_claim_cut(
        tmp_path,monkeypatch):
    parent=tmp_path/'selected';retired=tmp_path/'retired';root=parent/'state'
    root.mkdir(parents=True)
    original_identity=root.stat()
    def replace_parent_but_restore_root_inode():
        parent.rename(retired);parent.mkdir()
        (retired/'state').rename(root)
        assert os.path.samestat(original_identity,root.stat())
        return dict(attempted=False,confirmed=False,priority_class='STANDARD')
    monkeypatch.setattr(emergency_priority,'request',
        replace_parent_but_restore_root_inode)

    from nexus.emergency_cut_tool import activate
    report=activate(root)

    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['data_root_path_pinned']
    assert not (root/'order_lifecycle.sqlite3').exists()


@pytest.mark.skipif(os.name=='nt',
    reason='POSIX parent owner/mode policy is separate from Windows ACL acceptance')
def test_absent_root_under_peer_writable_parent_is_not_created(
        tmp_path,monkeypatch):
    parent=tmp_path/'selected';parent.mkdir(mode=0o770);parent.chmod(0o770)
    root=parent/'state'
    monkeypatch.setattr(emergency_priority,'request',lambda:dict(
        attempted=False,confirmed=False,priority_class='STANDARD'))

    from nexus.emergency_cut_tool import activate
    with pytest.raises(ValueError,match='^DATA_ROOT_CHANGED$'):
        activate(root)

    assert not root.exists()


def test_standalone_cut_does_not_mutate_hardlinked_external_journal(tmp_path):
    external_root=tmp_path.parent/(tmp_path.name+'-external')
    external_root.mkdir()
    external=external_root/'order_lifecycle.sqlite3'
    external_gateway=DurableOrderGateway(external)
    external_gateway.submit('external','BTC-USD','BUY',25)
    before=external.read_bytes();report=external_gateway.recovery_report()
    order_path=tmp_path/'order_lifecycle.sqlite3'
    try:os.link(external,order_path)
    except (OSError,NotImplementedError):pytest.skip('Hardlinks unavailable')
    from nexus.emergency_cut_tool import activate
    result=activate(tmp_path)
    assert not result['passed']
    assert result['emergency_cut_state']=='UNCONFIRMED'
    assert emergency_intent.requested(order_path)
    assert external.read_bytes()==before
    order_path.unlink()
    assert DurableOrderGateway(external).recovery_report()==report


def test_symlinked_order_journal_cannot_suppress_independent_cut_latch(tmp_path):
    # Keep the external journal outside the selected data root, but give its
    # independent cut namespace a dedicated directory.  Pytest's shared
    # basetemp legitimately exceeds the bounded directory-entry review during
    # the complete suite; that conservative signal must not contaminate this
    # symlink-specific fixture before the cut under test is requested.
    external_root=tmp_path.parent/(tmp_path.name+'-symlink-target')
    external_root.mkdir()
    external=external_root/'order_lifecycle.sqlite3'
    external_gateway=DurableOrderGateway(external)
    external_gateway.submit('external-symlink','BTC-USD','BUY',25)
    before=external.read_bytes();report=external_gateway.recovery_report()
    order_path=tmp_path/'order_lifecycle.sqlite3'
    try:order_path.symlink_to(external)
    except (OSError,NotImplementedError):pytest.skip('Symlinks unavailable')
    from nexus.emergency_cut_tool import activate
    result=activate(tmp_path)
    assert not result['passed']
    assert result['emergency_cut_state']=='UNCONFIRMED'
    assert result['halted'] and result['emergency_intent_present']
    assert not result['durable_order_halt_confirmed']
    assert result['data_root_path_pinned'] is True
    assert emergency_intent.requested(order_path)
    assert external.read_bytes()==before
    order_path.unlink()
    assert DurableOrderGateway(external).recovery_report()==report


def test_symlink_leaf_during_inflight_fetch_still_stops_restored_runner(
        tmp_path,monkeypatch):
    monkeypatch.setenv('NEXUS_PORTABLE_DATA',str(tmp_path))
    configure('terrestrial',True)
    order_path=tmp_path/'order_lifecycle.sqlite3'
    gateway=DurableOrderGateway(order_path)
    clock=Clock();runner=PaperForwardRunner(gateway,clock.quote,lambda:clock.now)
    runner.prepare('terrestrial');warmup(runner,clock)
    before=[row['id'] for row in gateway.recovery_report()['orders']]
    entered=threading.Event();release=threading.Event();outcome=[]
    def blocked(product):
        entered.set();assert release.wait(10);return clock.quote(product)
    runner.fetcher=blocked;clock.now+=5;clock.price=102
    worker=threading.Thread(target=lambda:outcome.append(runner.single_cycle()))
    worker.start();assert entered.wait(5)
    parked=tmp_path/'parked-order-lifecycle.sqlite3'
    try:
        order_path.rename(parked);order_path.symlink_to(parked)
    except (OSError,NotImplementedError):
        release.set();worker.join(5)
        if parked.exists() and not order_path.exists():parked.rename(order_path)
        pytest.skip('Open-journal symlink fixture unavailable')
    from nexus.emergency_cut_tool import activate
    stopped=activate(tmp_path)
    order_path.unlink();parked.rename(order_path)
    assert stopped['halted'] and stopped['emergency_intent_present']
    assert not stopped['durable_order_halt_confirmed']
    assert runner.status()['cut_requested'] and not runner.status()['enabled']
    release.set();worker.join(5);assert not worker.is_alive()
    assert outcome[0]['reason']=='STOPPED_DURING_FETCH'
    assert [row['id'] for row in gateway.recovery_report()['orders']]==before


@pytest.mark.parametrize('failure',[RuntimeError('PRIORITY_API_FAILED'),None,
    {'attempted':True,'confirmed':True,'priority_class':'STANDARD'},
    {'attempted':False,'confirmed':False,'priority_class':'HIGH'},
    {'attempted':1,'confirmed':False,'priority_class':'STANDARD'}])
def test_unexpected_or_malformed_priority_result_never_prevents_cut(
        tmp_path,monkeypatch,failure):
    def broken_priority():
        if isinstance(failure,BaseException):raise failure
        return failure
    monkeypatch.setattr(emergency_priority,'request',broken_priority)
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert report['passed'] and report['durable_order_halt_confirmed']
    assert report['emergency_priority_attempted'] is (os.name=='nt')
    assert not report['emergency_priority_confirmed']
    assert report['emergency_priority_class']=='STANDARD'
    assert emergency_intent.requested(tmp_path/'order_lifecycle.sqlite3')


def test_data_root_leaf_symlink_is_rejected_before_priority_or_storage(tmp_path,monkeypatch):
    actual=tmp_path/'actual';actual.mkdir();alias=tmp_path/'alias'
    try:alias.symlink_to(actual,target_is_directory=True)
    except OSError:pytest.skip('directory symlink unavailable')
    monkeypatch.setattr(emergency_priority,'request',lambda:pytest.fail('priority requested'))
    from nexus.emergency_cut_tool import activate
    with pytest.raises(ValueError,match='DATA_ROOT_SYMLINK'):activate(alias)
    assert not list(actual.iterdir())


def test_parent_alias_is_pinned_before_priority_and_cut_storage(tmp_path,monkeypatch):
    first=tmp_path/'first';second=tmp_path/'second';first.mkdir();second.mkdir()
    alias=tmp_path/'alias'
    try:alias.symlink_to(first,target_is_directory=True)
    except OSError:pytest.skip('directory symlink unavailable')
    original=emergency_priority.request
    def retarget():
        alias.unlink();alias.symlink_to(second,target_is_directory=True)
        return original()
    monkeypatch.setattr(emergency_priority,'request',retarget)
    from nexus.emergency_cut_tool import activate
    report=activate(alias/'nested')
    assert report['passed'] and report['data_root_path_pinned'] is True
    assert emergency_intent.requested(first/'nested'/'order_lifecycle.sqlite3')
    assert DurableOrderGateway(first/'nested'/'order_lifecycle.sqlite3').recovery_report()['halted']
    assert not list(second.iterdir())


def test_new_data_root_is_not_created_until_after_priority_request(tmp_path,monkeypatch):
    root=tmp_path/'new-state';events=[]
    def priority():
        assert not root.exists();events.append('priority')
        return dict(attempted=False,confirmed=False,priority_class='STANDARD')
    monkeypatch.setattr(emergency_priority,'request',priority)
    from nexus.emergency_cut_tool import activate
    report=activate(root)
    assert events==['priority'] and report['passed']
    assert report['data_root_path_pinned'] is True and root.is_dir()


def test_directory_resolution_runtime_fault_is_failed_closed(tmp_path,monkeypatch):
    from nexus import emergency_cut_tool
    identity=tmp_path.stat();original=Path.resolve

    def fail_selected_directory(self,*args,**kwargs):
        if self==tmp_path:raise RuntimeError('PRIVATE_SYMLINK_LOOP')
        return original(self,*args,**kwargs)

    monkeypatch.setattr(Path,'resolve',fail_selected_directory)
    assert emergency_cut_tool._same_directory(tmp_path,identity) is False


def test_absent_data_root_ancestor_replacement_during_priority_prevents_creation(
        tmp_path,monkeypatch):
    parent=tmp_path/'selected';retired=tmp_path/'retired';parent.mkdir()
    root=parent/'nested'/'state'
    def priority():
        parent.rename(retired);parent.mkdir()
        return dict(attempted=False,confirmed=False,priority_class='STANDARD')
    monkeypatch.setattr(emergency_priority,'request',priority)
    from nexus.emergency_cut_tool import activate
    with pytest.raises(ValueError,match='DATA_ROOT_CHANGED'):activate(root)
    assert not root.exists() and not (retired/'nested'/'state').exists()


def test_absent_data_root_same_inode_ancestor_alias_prevents_creation(
        tmp_path,monkeypatch):
    parent=tmp_path/'selected';retired=tmp_path/'retired';parent.mkdir()
    root=parent/'nested'/'state'
    def priority():
        parent.rename(retired)
        try:parent.symlink_to(retired,target_is_directory=True)
        except (OSError,NotImplementedError):
            retired.rename(parent);pytest.skip('Directory symlinks unavailable')
        return dict(attempted=False,confirmed=False,priority_class='STANDARD')
    monkeypatch.setattr(emergency_priority,'request',priority)
    from nexus.emergency_cut_tool import activate
    with pytest.raises(ValueError,match='DATA_ROOT_CHANGED'):activate(root)
    assert parent.is_symlink()
    assert not (retired/'nested'/'state').exists()


def test_absent_root_tail_alias_during_ancestor_sample_prevents_creation(
        tmp_path,monkeypatch):
    parent=tmp_path/'selected';retired=tmp_path/'retired';parent.mkdir()
    root=parent/'nested'/'state';original=Path.resolve;calls=[]
    def alias_after_second_guard(self,*args,**kwargs):
        result=original(self,*args,**kwargs)
        if self==parent:
            calls.append(1)
            if len(calls)==3:
                parent.rename(retired)
                try:parent.symlink_to(retired,target_is_directory=True)
                except (OSError,NotImplementedError):
                    retired.rename(parent);pytest.skip('Directory symlinks unavailable')
        return result
    monkeypatch.setattr(Path,'resolve',alias_after_second_guard)
    from nexus.emergency_cut_tool import activate
    with pytest.raises(ValueError,match='DATA_ROOT_CHANGED'):activate(root)
    assert parent.is_symlink()
    assert not (retired/'nested').exists()


def test_absent_data_root_ancestor_replacement_after_parent_creation_is_rejected(
        tmp_path,monkeypatch):
    parent=tmp_path/'selected';retired=tmp_path/'retired';parent.mkdir()
    root=parent/'nested'/'state';original=Path.mkdir
    def replace_after_parent(self,*args,**kwargs):
        result=original(self,*args,**kwargs)
        if self==root.parent:
            parent.rename(retired);original(parent)
        return result
    monkeypatch.setattr(Path,'mkdir',replace_after_parent)
    from nexus.emergency_cut_tool import activate
    with pytest.raises(ValueError,match='DATA_ROOT_CHANGED'):activate(root)
    assert not root.exists() and not (retired/'nested'/'state').exists()


def test_absent_data_root_parent_replacement_after_root_creation_is_rejected(
        tmp_path,monkeypatch):
    parent=tmp_path/'selected';retired=tmp_path/'retired';parent.mkdir()
    root=parent/'nested'/'state';original=Path.mkdir
    def replace_after_root(self,*args,**kwargs):
        result=original(self,*args,**kwargs)
        if self==root:
            parent.rename(retired);original(parent)
        return result
    monkeypatch.setattr(Path,'mkdir',replace_after_root)
    from nexus.emergency_cut_tool import activate
    with pytest.raises(ValueError,match='DATA_ROOT_CHANGED'):activate(root)
    assert not root.exists()
    assert (retired/'nested'/'state').is_dir()
    assert not list((retired/'nested'/'state').iterdir())


def test_data_root_replacement_during_priority_cannot_claim_verified_cut(tmp_path,monkeypatch):
    root=tmp_path/'state';retired=tmp_path/'retired';root.mkdir()
    original=emergency_priority.request
    def replace_root():
        root.rename(retired);root.mkdir()
        return original()
    monkeypatch.setattr(emergency_priority,'request',replace_root)
    from nexus.emergency_cut_tool import activate
    report=activate(root)
    assert not report['passed'] and not report['halted']
    assert report['emergency_cut_state']=='UNCONFIRMED'
    assert report['data_root_path_pinned'] is False
    assert not list(root.iterdir()) and not list(retired.iterdir())


def test_same_inode_root_parent_alias_during_priority_cannot_claim_cut(
        tmp_path,monkeypatch):
    parent=tmp_path/'selected';retired=tmp_path/'retired';root=parent/'state'
    root.mkdir(parents=True)
    def priority():
        parent.rename(retired)
        try:parent.symlink_to(retired,target_is_directory=True)
        except (OSError,NotImplementedError):
            retired.rename(parent);pytest.skip('Directory symlinks unavailable')
        return dict(attempted=False,confirmed=False,priority_class='STANDARD')
    monkeypatch.setattr(emergency_priority,'request',priority)
    from nexus.emergency_cut_tool import activate
    report=activate(root)
    assert not report['passed'] and not report['halted']
    assert report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['data_root_path_pinned']
    assert parent.is_symlink()
    assert not list(root.iterdir()) and not list((retired/'state').iterdir())


def test_existing_root_tail_alias_during_initial_sample_prevents_storage(
        tmp_path,monkeypatch):
    parent=tmp_path/'selected';retired=tmp_path/'retired';root=parent/'state'
    root.mkdir(parents=True);original=Path.resolve;calls=[]
    def alias_after_second_guard(self,*args,**kwargs):
        result=original(self,*args,**kwargs)
        if self==root:
            calls.append(1)
            if len(calls)==3:
                parent.rename(retired)
                try:parent.symlink_to(retired,target_is_directory=True)
                except (OSError,NotImplementedError):
                    retired.rename(parent);pytest.skip('Directory symlinks unavailable')
        return result
    monkeypatch.setattr(Path,'resolve',alias_after_second_guard)
    from nexus.emergency_cut_tool import activate
    report=activate(root)
    assert not report['passed'] and not report['halted']
    assert report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['data_root_path_pinned']
    assert parent.is_symlink()
    assert not list((retired/'state').iterdir())


def test_data_root_replacement_after_intent_never_targets_replacement_store(tmp_path,monkeypatch):
    root=tmp_path/'state';retired=tmp_path/'retired';root.mkdir()
    original=emergency_intent.persist;calls=[]
    def replace_after_intent(order_path):
        original(order_path);calls.append(1)
        if len(calls)==1:
            root.rename(retired);root.mkdir()
    monkeypatch.setattr(emergency_intent,'persist',replace_after_intent)
    from nexus.emergency_cut_tool import activate
    report=activate(root)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert not report['emergency_intent_present']
    assert report['data_root_path_pinned'] is False
    assert emergency_intent.requested(retired/'order_lifecycle.sqlite3')
    assert not list(root.iterdir())


def test_same_inode_root_parent_alias_after_intent_prevents_sqlite_target(
        tmp_path,monkeypatch):
    parent=tmp_path/'selected';retired=tmp_path/'retired';root=parent/'state'
    root.mkdir(parents=True);original=emergency_intent.persist;calls=[]
    def alias_after_intent(order_path):
        original(order_path);calls.append(1)
        if len(calls)==1:
            parent.rename(retired)
            try:parent.symlink_to(retired,target_is_directory=True)
            except (OSError,NotImplementedError):
                parent.unlink();retired.rename(parent)
                pytest.skip('Directory symlinks unavailable')
    monkeypatch.setattr(emergency_intent,'persist',alias_after_intent)
    from nexus.emergency_cut_tool import activate
    report=activate(root)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert not report['emergency_intent_present']
    assert not report['data_root_path_pinned']
    assert emergency_intent.requested(retired/'state'/'order_lifecycle.sqlite3')
    assert not (retired/'state'/'order_lifecycle.sqlite3').exists()


def test_root_replacement_during_pre_halt_latch_sample_prevents_sqlite_target(
        tmp_path,monkeypatch):
    root=tmp_path/'state';retired=tmp_path/'retired';root.mkdir()
    from nexus import emergency_cut_tool
    original=emergency_cut_tool._same_intent;calls=[]
    def replace_after_sample(order_path,identity):
        result=original(order_path,identity);calls.append(1)
        if len(calls)==1:
            root.rename(retired);root.mkdir()
            (retired/'emergency_cut.intent').replace(root/'emergency_cut.intent')
        return result
    monkeypatch.setattr(emergency_cut_tool,'_same_intent',replace_after_sample)
    report=emergency_cut_tool.activate(root)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert not report['emergency_intent_present'] and not report['data_root_path_pinned']
    assert not (root/'order_lifecycle.sqlite3').exists()
    assert not (retired/'order_lifecycle.sqlite3').exists()


def test_root_replacement_during_final_latch_sample_cannot_keep_verified_claim(
        tmp_path,monkeypatch):
    root=tmp_path/'state';retired=tmp_path/'retired';root.mkdir()
    from nexus import emergency_cut_tool
    original=emergency_cut_tool._same_intent;calls=[]
    def replace_after_sample(order_path,identity):
        result=original(order_path,identity);calls.append(1)
        if len(calls)==2:
            root.rename(retired);root.mkdir()
            (retired/'emergency_cut.intent').replace(root/'emergency_cut.intent')
        return result
    monkeypatch.setattr(emergency_cut_tool,'_same_intent',replace_after_sample)
    report=emergency_cut_tool.activate(root)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert report['intent_preceded_durable_halt']
    assert report['durable_order_halt_confirmed'] and report['halted']
    assert not report['emergency_intent_present'] and not report['data_root_path_pinned']
    assert not (root/'order_lifecycle.sqlite3').exists()
    assert DurableOrderGateway(retired/'order_lifecycle.sqlite3').recovery_report()['halted']


def test_final_latch_sample_journal_replacement_cannot_remain_verified(
        tmp_path,monkeypatch):
    order_path=tmp_path/'order_lifecycle.sqlite3'
    replacement=tmp_path/'unhalted-replacement.sqlite3'
    DurableOrderGateway(replacement).reset()
    from nexus import emergency_cut_tool
    original=emergency_cut_tool._same_intent;calls=[]
    def replace_after_sample(path,identity):
        result=original(path,identity);calls.append(1)
        if len(calls)==2:os.replace(replacement,order_path)
        return result
    monkeypatch.setattr(emergency_cut_tool,'_same_intent',replace_after_sample)
    report=emergency_cut_tool.activate(tmp_path)
    assert calls==[1,1,1]
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert report['emergency_intent_present'] and report['halted']
    assert report['data_root_path_pinned']
    cold=DurableOrderGateway(order_path).recovery_report()
    assert cold['journal_present'] and cold['commands']==0 and not cold['halted']


def test_root_replacement_during_final_journal_sample_preserves_only_history(
        tmp_path,monkeypatch):
    root=tmp_path/'state';retired=tmp_path/'retired';root.mkdir()
    from nexus import emergency_cut_tool
    original_intent=emergency_cut_tool._same_intent
    original_order=emergency_cut_tool._same_order
    final_latch_sampled=False;displaced=False
    def sample_intent(order_path,identity):
        nonlocal final_latch_sampled
        result=original_intent(order_path,identity)
        if sample_intent.calls==1:final_latch_sampled=True
        sample_intent.calls+=1
        return result
    sample_intent.calls=0
    def displace_root_during_journal_sample(order_path,identity):
        nonlocal displaced
        if final_latch_sampled and not displaced:
            displaced=True
            root.rename(retired);root.mkdir()
            (retired/'order_lifecycle.sqlite3').replace(
                root/'order_lifecycle.sqlite3')
        return original_order(order_path,identity)
    monkeypatch.setattr(emergency_cut_tool,'_same_intent',sample_intent)
    monkeypatch.setattr(emergency_cut_tool,'_same_order',
        displace_root_during_journal_sample)
    report=emergency_cut_tool.activate(root)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert report['intent_preceded_durable_halt']
    assert report['durable_order_halt_confirmed'] and report['halted']
    assert not report['emergency_intent_present']
    assert not report['data_root_path_pinned']
    assert sample_intent.calls==3 and displaced
    assert emergency_intent.requested(retired/'order_lifecycle.sqlite3')
    assert DurableOrderGateway(
        root/'order_lifecycle.sqlite3').recovery_report()['halted']


def test_storage_failure_retains_cut_until_explicit_retry_finishes_cleanup(tmp_path,monkeypatch):
    gateway=DurableOrderGateway(tmp_path/'order_lifecycle.sqlite3')
    gateway.submit('storage-fault','BTC-USD','BUY',1,tier='terrestrial')
    original=DurableOrderGateway.emergency_halt
    monkeypatch.setattr(DurableOrderGateway,'emergency_halt',
        lambda self:(_ for _ in ()).throw(OSError('PRIVATE_STORAGE_FAULT')))
    from nexus.emergency_cut_tool import activate
    first=activate(tmp_path)
    assert not first['passed'] and first['halted']
    assert first['emergency_cut_state']=='UNCONFIRMED'
    assert first['intent_preceded_durable_halt'] and first['emergency_intent_present']
    assert not first['durable_order_halt_confirmed']
    with pytest.raises(ValueError,match='EMERGENCY_CUT_REQUESTED'):
        gateway.submit('post-fault','BTC-USD','BUY',1,tier='terrestrial')
    monkeypatch.setattr(DurableOrderGateway,'emergency_halt',original)
    before=gateway.recovery_report()
    assert not before['halted'] and before['orders'][0]['status']=='SIMULATED_ACK_ONLY'
    second=activate(tmp_path)
    assert second['passed'] and second['emergency_cut_state']=='VERIFIED'
    after=gateway.recovery_report()
    assert after['halted'] and after['orders'][0]['status']=='SIMULATED_CANCELLED'
    assert emergency_intent.requested(tmp_path/'order_lifecycle.sqlite3')


def test_unexpected_first_intent_fault_still_attempts_halt_and_final_latch(
        tmp_path,monkeypatch):
    original=emergency_intent.persist;calls=[]
    def fail_once(order_path):
        calls.append(1)
        if len(calls)==1:raise LookupError('UNEXPECTED_INTENT_HELPER_FAULT')
        return original(order_path)
    monkeypatch.setattr(emergency_intent,'persist',fail_once)
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['intent_preceded_durable_halt']
    assert report['durable_order_halt_confirmed'] and report['emergency_intent_present']
    assert report['halted'] and report['data_root_path_pinned']
    assert emergency_intent.requested(tmp_path/'order_lifecycle.sqlite3')


def test_silent_first_intent_write_cannot_claim_pre_halt_ordering(
        tmp_path,monkeypatch):
    original=emergency_intent.persist;calls=[]
    def silently_drop_once(order_path):
        calls.append(1)
        if len(calls)==1:return None
        return original(order_path)
    monkeypatch.setattr(emergency_intent,'persist',silently_drop_once)
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['intent_preceded_durable_halt']
    assert report['durable_order_halt_confirmed'] and report['emergency_intent_present']
    assert report['halted'] and report['data_root_path_pinned']
    assert emergency_intent.requested(tmp_path/'order_lifecycle.sqlite3')


@pytest.mark.parametrize('kind',['malformed','directory','symlink','hardlink'])
def test_existing_noncanonical_latch_blocks_but_cannot_claim_verified_cut(
        tmp_path,kind):
    order_path=tmp_path/'order_lifecycle.sqlite3'
    latch=emergency_intent.path(order_path)
    if kind=='malformed':latch.write_bytes(b'INCOMPLETE')
    elif kind=='directory':latch.mkdir()
    elif kind=='symlink':
        target=tmp_path/'foreign-latch';target.write_bytes(emergency_intent.RECORD)
        try:latch.symlink_to(target)
        except (OSError,NotImplementedError):pytest.skip('Symlinks unavailable')
    else:
        latch.write_bytes(emergency_intent.RECORD);alias=tmp_path/'latch-alias'
        try:alias.hardlink_to(latch)
        except (OSError,NotImplementedError):pytest.skip('Hardlinks unavailable')
    before=latch.lstat()
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['intent_preceded_durable_halt']
    assert report['durable_order_halt_confirmed'] and report['halted']
    assert not report['emergency_intent_present'] and report['data_root_path_pinned']
    after=latch.lstat()
    assert os.path.samestat(before,after)
    assert emergency_intent.requested(order_path)


def test_in_place_intent_mutation_before_halt_loses_ordering_and_final_proof(
        tmp_path,monkeypatch):
    from nexus import emergency_cut_tool
    original=emergency_cut_tool._intent_identity;calls=[]
    def corrupt_after_identity(order_path):
        identity=original(order_path);calls.append(1)
        if len(calls)==1:
            emergency_intent.path(order_path).write_bytes(b'MALFORMED')
        return identity
    monkeypatch.setattr(emergency_cut_tool,'_intent_identity',corrupt_after_identity)
    report=emergency_cut_tool.activate(tmp_path)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['intent_preceded_durable_halt']
    assert report['durable_order_halt_confirmed'] and report['halted']
    assert not report['emergency_intent_present'] and report['data_root_path_pinned']
    assert emergency_intent.path(tmp_path/'order_lifecycle.sqlite3').read_bytes()==b'MALFORMED'


def test_malformed_pre_halt_intent_read_cannot_claim_ordering(
        tmp_path,monkeypatch):
    original=emergency_intent.requested;calls=[]
    def malformed_once(order_path):
        calls.append(1)
        if len(calls)==1:return 1
        return original(order_path)
    monkeypatch.setattr(emergency_intent,'requested',malformed_once)
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['intent_preceded_durable_halt']
    assert report['durable_order_halt_confirmed'] and report['emergency_intent_present']
    assert report['halted'] and report['data_root_path_pinned']


def test_cleared_pre_halt_intent_cannot_claim_handoff_ordering(
        tmp_path,monkeypatch):
    original=emergency_intent.requested;calls=[]
    def clear_after_observation(order_path):
        calls.append(1)
        present=original(order_path)
        if len(calls)==1:emergency_intent.clear(order_path)
        return present
    monkeypatch.setattr(emergency_intent,'requested',clear_after_observation)
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['intent_preceded_durable_halt']
    assert report['durable_order_halt_confirmed'] and report['emergency_intent_present']
    assert report['halted'] and report['data_root_path_pinned']
    assert emergency_intent.requested(tmp_path/'order_lifecycle.sqlite3')


def test_cleared_final_intent_cannot_claim_presence_or_verified_cut(
        tmp_path,monkeypatch):
    from nexus import emergency_cut_tool
    original=emergency_cut_tool._intent_identity;calls=[]
    def clear_after_final_identity_sample(order_path):
        calls.append(1)
        identity=original(order_path)
        if len(calls)==2:emergency_intent.clear(order_path)
        return identity
    monkeypatch.setattr(emergency_cut_tool,'_intent_identity',
        clear_after_final_identity_sample)
    report=emergency_cut_tool.activate(tmp_path)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert report['intent_preceded_durable_halt']
    assert report['durable_order_halt_confirmed'] and report['halted']
    assert not report['emergency_intent_present']
    assert report['data_root_path_pinned'] and len(calls)==2
    assert not emergency_intent.requested(tmp_path/'order_lifecycle.sqlite3')


@pytest.mark.parametrize('outcome',[LookupError('UNEXPECTED_GATEWAY_FAULT'),None,
    {'halted':1}])
def test_unexpected_or_malformed_halt_acknowledgement_keeps_latch_unconfirmed(
        tmp_path,monkeypatch,outcome):
    def broken_halt(_self):
        if isinstance(outcome,BaseException):raise outcome
        return outcome
    monkeypatch.setattr(DurableOrderGateway,'emergency_halt',broken_halt)
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert report['emergency_intent_present'] and report['halted']
    assert report['data_root_path_pinned']
    assert emergency_intent.requested(tmp_path/'order_lifecycle.sqlite3')


def test_exact_warm_halt_ack_without_journal_commit_is_unconfirmed(
        tmp_path,monkeypatch):
    monkeypatch.setattr(DurableOrderGateway,'emergency_halt',
        lambda _self:{'halted':True})
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert report['emergency_intent_present'] and report['halted']
    cold=DurableOrderGateway(
        tmp_path/'order_lifecycle.sqlite3').recovery_report()
    assert not cold['journal_present'] and not cold['halted']


def test_journal_replacement_after_warm_halt_ack_is_unconfirmed(
        tmp_path,monkeypatch):
    order_path=tmp_path/'order_lifecycle.sqlite3'
    replacement=tmp_path/'unhalted-replacement.sqlite3'
    DurableOrderGateway(replacement).reset()
    original=DurableOrderGateway.emergency_halt
    def halt_then_replace(self):
        result=original(self)
        os.replace(replacement,order_path)
        return result
    monkeypatch.setattr(DurableOrderGateway,'emergency_halt',halt_then_replace)
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert report['emergency_intent_present'] and report['halted']
    cold=DurableOrderGateway(order_path).recovery_report()
    assert cold['journal_present'] and cold['commands']==0 and not cold['halted']


def test_same_inode_reset_after_first_replay_cannot_report_verified(
        tmp_path,monkeypatch):
    order_path=tmp_path/'order_lifecycle.sqlite3'
    original=emergency_intent.persist;persist_calls=[];same_inode=[]
    def reset_before_second_persist(path):
        persist_calls.append(1)
        if len(persist_calls)==2:
            before=order_path.stat()
            DurableOrderGateway(order_path).reset()
            after=order_path.stat()
            same_inode.append(os.path.samestat(before,after))
            emergency_intent.clear(order_path)
        return original(path)
    monkeypatch.setattr(emergency_intent,'persist',reset_before_second_persist)
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert persist_calls==[1,1] and same_inode==[True]
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert report['emergency_intent_present'] and report['halted']
    assert report['data_root_path_pinned']
    cold=DurableOrderGateway(order_path).recovery_report()
    assert cold['journal_present'] and not cold['halted']
    assert emergency_intent.requested(order_path)


def test_same_inode_reset_during_final_cross_check_cannot_report_verified(
        tmp_path,monkeypatch):
    order_path=tmp_path/'order_lifecycle.sqlite3'
    from nexus import emergency_cut_tool
    original=emergency_cut_tool._same_order;observations=[]

    def reset_after_final_identity_sample(path,identity):
        result=original(path,identity);observations.append(1)
        if len(observations)==5:
            before=path.stat()
            DurableOrderGateway(path).reset()
            after=path.stat()
            assert os.path.samestat(before,after)
            emergency_intent.clear(path)
        return result

    monkeypatch.setattr(emergency_cut_tool,'_same_order',
        reset_after_final_identity_sample)
    report=emergency_cut_tool.activate(tmp_path)
    cold=DurableOrderGateway(order_path).halt_recovery_report()

    assert len(observations)>=5
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert not report['emergency_intent_present']
    assert not report['halted'] and report['data_root_path_pinned']
    assert cold=={'journal_present':True,'commands':2,'halted':False}
    assert not emergency_intent.requested(order_path)


def test_same_inode_reset_without_latch_clear_preserves_only_latch_cut(
        tmp_path,monkeypatch):
    order_path=tmp_path/'order_lifecycle.sqlite3'
    from nexus import emergency_cut_tool
    original=emergency_cut_tool._same_order;observations=[]

    def reset_after_final_identity_sample(path,identity):
        result=original(path,identity);observations.append(1)
        if len(observations)==5:
            before=path.stat()
            DurableOrderGateway(path).reset()
            after=path.stat()
            assert os.path.samestat(before,after)
        return result

    monkeypatch.setattr(emergency_cut_tool,'_same_order',
        reset_after_final_identity_sample)
    report=emergency_cut_tool.activate(tmp_path)
    cold=DurableOrderGateway(order_path).halt_recovery_report()

    assert len(observations)>=5
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert report['emergency_intent_present']
    assert report['halted'] and report['data_root_path_pinned']
    assert cold=={'journal_present':True,'commands':2,'halted':False}
    assert emergency_intent.requested(order_path)


def test_same_inode_reset_after_final_latch_sample_requires_semantic_replay(
        tmp_path,monkeypatch):
    order_path=tmp_path/'order_lifecycle.sqlite3'
    from nexus import emergency_cut_tool
    original=emergency_cut_tool._same_intent;observations=[]

    def reset_after_final_latch_sample(path,identity):
        result=original(path,identity);observations.append(1)
        if len(observations)==2:
            before=path.stat()
            DurableOrderGateway(path).reset()
            after=path.stat()
            assert os.path.samestat(before,after)
            emergency_intent.clear(path)
        return result

    monkeypatch.setattr(emergency_cut_tool,'_same_intent',
        reset_after_final_latch_sample)
    report=emergency_cut_tool.activate(tmp_path)
    cold=DurableOrderGateway(order_path).halt_recovery_report()

    assert len(observations)>=2
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert not report['emergency_intent_present']
    assert not report['halted'] and report['data_root_path_pinned']
    assert cold=={'journal_present':True,'commands':2,'halted':False}
    assert not emergency_intent.requested(order_path)


def test_same_inode_reset_during_final_semantic_replay_is_unconfirmed(
        tmp_path,monkeypatch):
    order_path=tmp_path/'order_lifecycle.sqlite3'
    from nexus import emergency_cut_tool
    original=emergency_cut_tool._same_order;observations=[]

    def reset_after_replay_identity_sample(path,identity):
        result=original(path,identity);observations.append(1)
        if len(observations)==6:
            before=path.stat()
            DurableOrderGateway(path).reset()
            after=path.stat()
            assert os.path.samestat(before,after)
            emergency_intent.clear(path)
        return result

    monkeypatch.setattr(emergency_cut_tool,'_same_order',
        reset_after_replay_identity_sample)
    report=emergency_cut_tool.activate(tmp_path)
    cold=DurableOrderGateway(order_path).halt_recovery_report()

    assert len(observations)>=6
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['durable_order_halt_confirmed']
    assert not report['emergency_intent_present'] and not report['halted']
    assert cold=={'journal_present':True,'commands':2,'halted':False}


def test_same_inode_reset_after_closing_latch_resamples_public_latch(
        tmp_path,monkeypatch):
    order_path=tmp_path/'order_lifecycle.sqlite3'
    from nexus import emergency_cut_tool
    original=emergency_cut_tool.require_file_fingerprints;checks=[]

    def reset_clear_before_fingerprint_check(*args):
        checks.append(1)
        before=order_path.stat()
        DurableOrderGateway(order_path).reset()
        after=order_path.stat()
        assert os.path.samestat(before,after)
        emergency_intent.clear(order_path)
        return original(*args)

    monkeypatch.setattr(emergency_cut_tool,'require_file_fingerprints',
        reset_clear_before_fingerprint_check)
    report=emergency_cut_tool.activate(tmp_path)
    cold=DurableOrderGateway(order_path).halt_recovery_report()

    assert checks==[1]
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['durable_order_halt_confirmed']
    assert not report['emergency_intent_present'] and not report['halted']
    assert cold=={'journal_present':True,'commands':2,'halted':False}
    assert not emergency_intent.requested(order_path)


def test_final_cross_check_fixture_requires_closing_fingerprint_guard(monkeypatch):
    from nexus import emergency_cut_tool
    monkeypatch.setattr(emergency_cut_tool,'require_file_fingerprints',
        lambda *_:None)
    report=emergency_cut_tool.final_cut_cross_check_fixture()
    assert not report['passed']
    assert not report['stale_reset_clear_rejected']


def test_final_cross_check_fixture_binds_priority_process_control_cut():
    from nexus import emergency_cut_tool
    report=emergency_cut_tool.final_cut_cross_check_fixture()
    assert report['passed'] is True
    assert report['final_cross_check_verified'] is True
    assert report['priority_keyboard_interrupt_cut_preserved'] is True
    assert report['priority_system_exit_cut_preserved'] is True


def test_final_cross_check_ordinary_replay_fault_is_structured_unconfirmed(
        tmp_path,monkeypatch):
    from nexus import emergency_cut_tool
    original=emergency_cut_tool._halt_replayed_bounded;replays=[]

    def fail_final_replay(*args):
        replays.append(1)
        if len(replays)==3:
            raise ValueError('ORDER_ROTATION_RECOVERY_REQUIRED')
        return original(*args)

    monkeypatch.setattr(emergency_cut_tool,'_halt_replayed_bounded',
        fail_final_replay)
    report=emergency_cut_tool.activate(tmp_path)

    assert replays==[1,1,1]
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['durable_order_halt_confirmed']
    assert report['emergency_intent_present'] and report['halted']
    assert report['data_root_path_pinned']


def test_final_persist_fault_cannot_skip_second_replay(tmp_path,monkeypatch):
    order_path=tmp_path/'order_lifecycle.sqlite3'
    original=emergency_intent.persist;persist_calls=[]
    def persist_then_fault(path):
        persist_calls.append(1)
        original(path)
        if len(persist_calls)==2:raise OSError('PRIVATE_FINAL_PERSIST_FAULT')
    monkeypatch.setattr(emergency_intent,'persist',persist_then_fault)
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert persist_calls==[1,1]
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert report['emergency_intent_present'] and report['halted']
    assert report['data_root_path_pinned']
    assert emergency_intent.requested(order_path)
    assert DurableOrderGateway(order_path).recovery_report()['halted']


def test_halted_journal_replacement_between_replays_is_unconfirmed(
        tmp_path,monkeypatch):
    order_path=tmp_path/'order_lifecycle.sqlite3'
    replacement=tmp_path/'halted-replacement.sqlite3'
    DurableOrderGateway(replacement).emergency_halt()
    original=emergency_intent.persist;persist_calls=[];same_inode=[]
    def replace_before_second_persist(path):
        persist_calls.append(1)
        if len(persist_calls)==2:
            before=order_path.stat()
            os.replace(replacement,order_path)
            after=order_path.stat()
            same_inode.append(os.path.samestat(before,after))
        return original(path)
    monkeypatch.setattr(emergency_intent,'persist',replace_before_second_persist)
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert persist_calls==[1,1] and same_inode==[False]
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert report['emergency_intent_present'] and report['halted']
    assert report['data_root_path_pinned']
    assert DurableOrderGateway(order_path).recovery_report()['halted']


def test_unexpected_intent_status_fault_never_escapes_emergency_boundary(
        tmp_path,monkeypatch):
    monkeypatch.setattr(DurableOrderGateway,'emergency_halt',
        lambda _self:(_ for _ in ()).throw(LookupError('UNEXPECTED_GATEWAY_FAULT')))
    monkeypatch.setattr(emergency_intent,'requested',
        lambda *_:(_ for _ in ()).throw(LookupError('UNEXPECTED_STATUS_FAULT')))
    from nexus.emergency_cut_tool import activate
    report=activate(tmp_path)
    assert not report['passed'] and report['emergency_cut_state']=='UNCONFIRMED'
    assert not report['intent_preceded_durable_halt']
    assert not report['durable_order_halt_confirmed']
    assert not report['emergency_intent_present'] and not report['halted']
    assert report['data_root_path_pinned']


@pytest.mark.parametrize('outcome',[None,1,'present',{},[]])
def test_malformed_intent_status_cannot_confirm_or_change_boolean_schema(
        tmp_path,monkeypatch,outcome):
    from nexus import emergency_cut_tool
    halt_result={'halted':True};identity=object();halts=[];replays=[]
    # Isolate malformed status handling from the platform-specific latch
    # writer.  The real writer is covered separately; it may consult the
    # status reader after persisting and conservatively raise on malformed
    # data, which would make this schema-only fixture skip its final replay.
    monkeypatch.setattr(emergency_intent,'persist',lambda *_:None)
    monkeypatch.setattr(emergency_intent,'requested',lambda *_:outcome)
    monkeypatch.setattr(DurableOrderGateway,'emergency_halt',
        lambda self:halts.append(self.path) or halt_result)
    monkeypatch.setattr(emergency_cut_tool,'_order_identity_bounded',
        lambda path:identity)
    monkeypatch.setattr(emergency_cut_tool,'_halt_replayed_bounded',
        lambda path,result,observed:replays.append(
            (path,result,observed)) or True)
    # This schema-only fixture replaces the durable journal and replay with
    # exact synthetic success evidence, so keep the new final read-only
    # identity observation consistent with that isolated durable result.
    monkeypatch.setattr(emergency_cut_tool,'_same_order',
        lambda path,observed:observed is identity)
    fingerprint=object()
    monkeypatch.setattr(emergency_cut_tool,'capture_file_fingerprints',
        lambda *_:fingerprint)
    monkeypatch.setattr(emergency_cut_tool,'require_file_fingerprints',
        lambda *args:None if args[2] is fingerprint else (_ for _ in ()).throw(
            AssertionError('unexpected fingerprint')))
    report=emergency_cut_tool.activate(tmp_path)
    order_path=tmp_path/'order_lifecycle.sqlite3'
    assert halts==[order_path]
    assert replays==[(order_path,halt_result,identity)]*3
    assert not report['intent_preceded_durable_halt']
    assert report['durable_order_halt_confirmed']
    assert report['halted'] is True
    assert report['emergency_intent_present'] is False
    assert report['passed'] is False
    assert report['emergency_cut_state']=='UNCONFIRMED'
    assert all(type(report[key]) is bool for key in (
        'passed','halted','intent_preceded_durable_halt',
        'emergency_intent_present','durable_order_halt_confirmed',
        'data_root_path_pinned'))


def test_transient_final_replay_fault_is_bounded_and_read_only(
        tmp_path,monkeypatch):
    from nexus import emergency_cut_tool
    original=DurableOrderGateway.halt_recovery_report
    calls=[]
    def transient_second_replay(self):
        calls.append(1)
        if len(calls)==2:
            raise ValueError('ORDER_JOURNAL_DATABASE_BUSY')
        return original(self)
    monkeypatch.setattr(DurableOrderGateway,'halt_recovery_report',
        transient_second_replay)
    report=emergency_cut_tool.activate(tmp_path)
    assert calls==[1,1,1,1]
    assert report['passed'] and report['durable_order_halt_confirmed']
    recovery=DurableOrderGateway(
        tmp_path/'order_lifecycle.sqlite3').recovery_report()
    assert recovery['commands']==1 and recovery['halted']


def test_reset_between_initial_intent_sample_and_halt_cannot_verify(
        tmp_path,monkeypatch):
    from nexus import emergency_cut_tool
    original_halt=DurableOrderGateway.emergency_halt

    def reset_then_halt(self):
        emergency_intent.clear(self.path)
        return original_halt(self)

    monkeypatch.setattr(DurableOrderGateway,'emergency_halt',reset_then_halt)
    report=emergency_cut_tool.activate(tmp_path)

    assert report['halted'] and report['emergency_intent_present']
    assert not report['intent_preceded_durable_halt']
    assert not report['passed']
    assert report['emergency_cut_state']=='UNCONFIRMED'


def test_transient_order_identity_observation_is_retried_without_reissuing_halt(
        tmp_path,monkeypatch):
    from nexus import emergency_cut_tool
    order_path=tmp_path/'order_lifecycle.sqlite3'
    halt_result=DurableOrderGateway(order_path).emergency_halt()
    identity=order_path.stat();original=Path.lstat;observations=[]
    def transient_first_observation(self):
        if self==order_path:
            observations.append(1)
            if len(observations)==1:
                raise PermissionError('TRANSIENT_WINDOWS_STAT_DENIAL')
        return original(self)
    monkeypatch.setattr(Path,'lstat',transient_first_observation)
    assert emergency_cut_tool._halt_replayed_bounded(
        order_path,halt_result,identity)
    assert len(observations)>=3
    recovery=DurableOrderGateway(order_path).recovery_report()
    assert recovery['commands']==1 and recovery['halted']


def test_transient_initial_order_identity_capture_is_bounded_in_activation(
        tmp_path,monkeypatch):
    from nexus import emergency_cut_tool
    original=emergency_cut_tool._observed_order_identity;observations=[]
    def transient_first_capture(path):
        observations.append(1)
        if len(observations)==1:return None,None
        return original(path)
    monkeypatch.setattr(emergency_cut_tool,'_observed_order_identity',
        transient_first_capture)
    report=emergency_cut_tool.activate(tmp_path)
    assert report['passed'] and report['durable_order_halt_confirmed']
    assert len(observations)>=6
    recovery=DurableOrderGateway(
        tmp_path/'order_lifecycle.sqlite3').recovery_report()
    assert recovery['commands']==1 and recovery['halted']


def test_transient_identity_retry_yields_before_resampling_without_reissuing_halt(
        tmp_path,monkeypatch):
    from nexus import emergency_cut_tool
    order_path=tmp_path/'order_lifecycle.sqlite3'
    DurableOrderGateway(order_path).emergency_halt()
    original=emergency_cut_tool._observed_order_identity
    yielded=False;sleeps=[];observations=[]
    def unavailable_until_yield(path):
        observations.append(1)
        if not yielded:return None,None
        return original(path)
    def bounded_yield(duration):
        nonlocal yielded
        sleeps.append(duration);yielded=True
    monkeypatch.setattr(emergency_cut_tool,'_observed_order_identity',
        unavailable_until_yield)
    monkeypatch.setattr(emergency_cut_tool.time,'sleep',bounded_yield)
    identity=emergency_cut_tool._order_identity_bounded(order_path)
    assert identity is not None and len(observations)==2
    assert sleeps==[emergency_cut_tool.TRANSIENT_OBSERVATION_DELAYS[0]]
    recovery=DurableOrderGateway(order_path).recovery_report()
    assert recovery['commands']==1 and recovery['halted']


def test_transient_pre_final_replay_identity_sample_enters_bounded_observer(
        tmp_path,monkeypatch):
    from nexus import emergency_cut_tool
    original=emergency_cut_tool._same_order;observations=[]
    def transient_gate(path,identity):
        observations.append(1)
        if len(observations)==3:return None
        return original(path,identity)
    monkeypatch.setattr(emergency_cut_tool,'_same_order',transient_gate)
    report=emergency_cut_tool.activate(tmp_path)
    assert report['passed'] and report['durable_order_halt_confirmed']
    assert len(observations)>=5
    recovery=DurableOrderGateway(
        tmp_path/'order_lifecycle.sqlite3').recovery_report()
    assert recovery['commands']==1 and recovery['halted']


def test_replay_confirmation_retry_ceiling_and_definitive_negative(
        tmp_path,monkeypatch):
    from nexus import emergency_cut_tool
    monkeypatch.setattr(emergency_cut_tool,'_same_order',lambda *_:True)
    calls=[];sleeps=[]
    monkeypatch.setattr(emergency_cut_tool.time,'sleep',sleeps.append)
    def unavailable(*_):
        calls.append(1)
        raise ValueError('ORDER_JOURNAL_DATABASE_BUSY')
    monkeypatch.setattr(emergency_cut_tool,'emergency_halt_replayed',unavailable)
    assert not emergency_cut_tool._halt_replayed_bounded(
        tmp_path/'orders.sqlite3',{'halted':True},object())
    assert calls==[1,1,1]
    assert sleeps==list(emergency_cut_tool.TRANSIENT_OBSERVATION_DELAYS)
    calls.clear();sleeps.clear()
    monkeypatch.setattr(emergency_cut_tool,'emergency_halt_replayed',
        lambda *_:calls.append(1) and False)
    assert not emergency_cut_tool._halt_replayed_bounded(
        tmp_path/'orders.sqlite3',{'halted':True},object())
    assert calls==[1]
    assert sleeps==[]
    calls.clear()
    monkeypatch.setattr(emergency_cut_tool,'_same_order',lambda *_:False)
    monkeypatch.setattr(emergency_cut_tool,'emergency_halt_replayed',
        lambda *_:calls.append(1) and True)
    assert not emergency_cut_tool._halt_replayed_bounded(
        tmp_path/'orders.sqlite3',{'halted':True},object())
    assert calls==[] and sleeps==[]


def test_busy_replay_yields_once_then_confirms_without_reissuing_halt(
        tmp_path,monkeypatch):
    from nexus import emergency_cut_tool
    order_path=tmp_path/'order_lifecycle.sqlite3'
    result=DurableOrderGateway(order_path).emergency_halt()
    identity=order_path.stat();yielded=False;sleeps=[];calls=[]
    original=emergency_cut_tool.emergency_halt_replayed
    def busy_until_yield(path,warm_result):
        calls.append(1)
        if not yielded:raise ValueError('ORDER_JOURNAL_DATABASE_BUSY')
        return original(path,warm_result)
    def bounded_yield(duration):
        nonlocal yielded
        sleeps.append(duration);yielded=True
    monkeypatch.setattr(emergency_cut_tool,'emergency_halt_replayed',
        busy_until_yield)
    monkeypatch.setattr(emergency_cut_tool.time,'sleep',bounded_yield)
    assert emergency_cut_tool._halt_replayed_bounded(
        order_path,result,identity)
    assert calls==[1,1]
    assert sleeps==[emergency_cut_tool.TRANSIENT_OBSERVATION_DELAYS[0]]
    recovery=DurableOrderGateway(order_path).recovery_report()
    assert recovery['commands']==1 and recovery['halted']
