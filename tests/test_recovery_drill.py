import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
import pytest
from nexus import recovery_drill as drill


def test_cold_observation_crossings_closes_wal_connection(tmp_path,monkeypatch):
    original=sqlite3.connect;captured=[]
    def capture(database,*args,**kwargs):
        connection=original(database,*args,**kwargs)
        if Path(database).parent.name=='cross-wal':captured.append(connection)
        return connection
    monkeypatch.setattr(sqlite3,'connect',capture)

    report=drill._cold_observation_crossings(tmp_path)

    assert report['wal_mode_rejected'] and captured
    for connection in captured:
        with pytest.raises(sqlite3.ProgrammingError,match='closed'):
            connection.execute('SELECT 1')


def test_disposable_drill_preserves_caller_data_and_environment(tmp_path,monkeypatch):
    sentinel=tmp_path/'user-data';sentinel.mkdir();(sentinel/'keep.txt').write_text('untouched')
    monkeypatch.setenv('NEXUS_PORTABLE_DATA',str(sentinel))
    before=dict(os.environ)
    report=drill.run()
    assert dict(os.environ)==before
    assert list(sentinel.iterdir())==[sentinel/'keep.txt']
    assert report['passed'] and not report['release_approved']
    recovered=report['recovered']
    assert recovered['halted'] and recovered['portfolio_reconciled'] and recovered['forward_stopped']
    assert recovered['archived_session_orders']==2
    assert recovered['modeled_buy_orders']==recovered['modeled_sell_orders']==1
    assert recovered['quote_observations']==8
    assert recovered['source_modes']==['INJECTED_TRANSPORT_UNATTESTED']
    assert recovered['cut_binding_verified'] is True
    cold=report['cold_halt_independence']
    assert cold['passed'] and cold['verified_halt_without_portfolio']
    assert cold['clear_requires_portfolio_reconciliation']
    assert cold['positive_files_unchanged'] and cold['negative_files_unchanged']
    assert cold['root_retarget_crossing_rejected']
    assert cold['clear_to_halt_crossing_rejected']
    assert cold['halt_to_clear_crossing_rejected']
    assert cold['wal_mode_rejected']
    assert cold['missing_history_artifacts_rejected']
    assert not cold['automatic_start'] and not cold['automatic_repair']


@pytest.mark.parametrize('kind',['missing','ledger','quote'])
def test_fresh_process_review_rejects_cross_database_damage(tmp_path,kind):
    baseline=drill._child(tmp_path)
    if kind=='missing':(tmp_path/'paper_portfolio.sqlite3').unlink()
    elif kind=='ledger':
        with sqlite3.connect(tmp_path/'paper_portfolio.sqlite3') as db:
            db.execute("UPDATE meta SET value='1' WHERE key='cash'")
    else:
        with sqlite3.connect(tmp_path/'paper_forward.sqlite3') as db:
            db.execute("UPDATE forward_quote_heads SET head='corrupt'")
    with pytest.raises(ValueError,match='RECOVERY_DRILL_CHILD_FAILED'):
        drill._child(tmp_path,baseline['session'])


def test_drill_rejects_restored_fingerprint_mismatch(monkeypatch):
    original=drill._child
    def altered(path,session=None):
        report=original(path,session)
        if session:report['order_sha256']='wrong'
        return report
    monkeypatch.setattr(drill,'_child',altered)
    with pytest.raises(ValueError,match='RESTORED_STATE_DISAGREEMENT'):drill.run()


def test_drill_rejects_failed_cold_halt_independence(monkeypatch):
    original=drill._cold_halt_independence_trial
    def failed(root):
        report=original(root)
        report['passed']=False
        report['verified_halt_without_portfolio']=False
        return report
    monkeypatch.setattr(drill,'_cold_halt_independence_trial',failed)
    with pytest.raises(ValueError,match='COLD_HALT_INDEPENDENCE_FAILED'):
        drill.run()


def test_recovery_drill_cli():
    result=subprocess.run([sys.executable,'-m','nexus.recovery_drill'],capture_output=True,text=True,
                          timeout=drill.CHILD_TIMEOUT_SECONDS)
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout)['passed']


def test_recovery_child_uses_bounded_windows_ci_allowance(tmp_path,monkeypatch):
    captured={}
    def run(*args,**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(returncode=0,stdout='{}',stderr='')
    monkeypatch.setattr(drill.subprocess,'run',run)
    assert drill._child(tmp_path)=={}
    assert captured['timeout']==drill.CHILD_TIMEOUT_SECONDS==180
