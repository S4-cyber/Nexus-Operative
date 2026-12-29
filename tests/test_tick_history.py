import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from fastapi.testclient import TestClient
import pytest
import nexus.tick_history as tick_history
from nexus.app import app
from nexus.tick_history import capture_tick,dataset

def quote(at=1000,last=100):
    stamp=datetime.fromtimestamp(at,timezone.utc).isoformat()
    return {"product":"BTC-USD","provider":"coinbase_exchange_public","exchange_time":stamp,
            "received_at":at+1,"bid":last-.1,"ask":last+.1,"last":last,
            "read_only":True,"orders_allowed":False}

def test_chronological_and_duplicate_timestamps(tmp_path,monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA",str(tmp_path))
    assert capture_tick("BTC-USD",reader=lambda _:quote(1000),clock=lambda:1001)["stored"]
    assert not capture_tick("BTC-USD",reader=lambda _:quote(1000),clock=lambda:1002)["stored"]
    assert capture_tick("BTC-USD",reader=lambda _:quote(1030),clock=lambda:1031)["stored"]
    result=dataset("BTC-USD",gap_seconds=60)
    assert result["sample_count"]==2
    assert result["issues"]==[]
    assert result["suitable_for_backtesting"] is False
    assert result["ticks"][0]["exchange_at"]<result["ticks"][1]["exchange_at"]

def test_gap_and_altered_payload(tmp_path,monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA",str(tmp_path))
    capture_tick("BTC-USD",reader=lambda _:quote(1000),clock=lambda:1001)
    capture_tick("BTC-USD",reader=lambda _:quote(1200),clock=lambda:1201)
    assert "MISSING_SAMPLE_INTERVAL" in dataset("BTC-USD",gap_seconds=60)["issues"]
    with sqlite3.connect(tmp_path/"chronological_quotes.sqlite3") as db:
        db.execute("UPDATE ticks SET payload='{}' WHERE id=2")
    result=dataset("BTC-USD")
    assert "TICK_INTEGRITY_ERROR" in result["issues"]
    assert result["ticks"][-1]["valid"] is False

def test_invalid_quote_and_api_remain_read_only(tmp_path,monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA",str(tmp_path))
    bad=quote(1000);bad["exchange_time"]="invalid"
    try:
        capture_tick("BTC-USD",reader=lambda _:bad,clock=lambda:1001)
        assert False,"invalid timestamp accepted"
    except ValueError:pass
    c=TestClient(app)
    assert c.post("/api/research-ticks/INVALID/capture").status_code==404
    assert c.get("/api/research-ticks/BTC-USD?limit=1").status_code==422
    assert c.get("/api/research-ticks/BTC-USD").json()["live_orders_enabled"] is False

def test_tick_writer_contention_is_bounded_redacted_and_recovers(tmp_path,monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA",str(tmp_path))
    monkeypatch.setattr(tick_history,'DB_BUSY_TIMEOUT_MS',50)
    capture_tick("BTC-USD",reader=lambda _:quote(1000),clock=lambda:1001)
    path=tmp_path/'chronological_quotes.sqlite3';before=path.read_bytes()
    with closing(sqlite3.connect(path)) as blocker:
        blocker.execute('BEGIN IMMEDIATE')
        with pytest.raises(ValueError,match='^TICK_HISTORY_DATABASE_BUSY$'):
            capture_tick("BTC-USD",reader=lambda _:quote(1030),clock=lambda:1031)
        assert path.read_bytes()==before
    assert capture_tick("BTC-USD",reader=lambda _:quote(1030),clock=lambda:1031)['stored']

def test_tick_reader_blocked_commit_rolls_back_and_recovers(tmp_path,monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA",str(tmp_path))
    monkeypatch.setattr(tick_history,'DB_BUSY_TIMEOUT_MS',50)
    capture_tick("BTC-USD",reader=lambda _:quote(1000),clock=lambda:1001)
    path=tmp_path/'chronological_quotes.sqlite3';before=path.read_bytes()
    with closing(sqlite3.connect(path)) as blocker:
        blocker.execute('BEGIN')
        blocker.execute('SELECT count(*) FROM ticks').fetchone()
        with pytest.raises(ValueError,match='^TICK_HISTORY_DATABASE_BUSY$'):
            capture_tick("BTC-USD",reader=lambda _:quote(1030),clock=lambda:1031)
        assert path.read_bytes()==before
    assert capture_tick("BTC-USD",reader=lambda _:quote(1030),clock=lambda:1031)['stored']

def test_tick_exclusive_read_contention_is_bounded_and_recovers(tmp_path,monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA",str(tmp_path))
    monkeypatch.setattr(tick_history,'DB_BUSY_TIMEOUT_MS',50)
    capture_tick("BTC-USD",reader=lambda _:quote(1000),clock=lambda:1001)
    path=tmp_path/'chronological_quotes.sqlite3';expected=dataset('BTC-USD');before=path.read_bytes()
    with closing(sqlite3.connect(path)) as blocker:
        blocker.execute('BEGIN EXCLUSIVE')
        with pytest.raises(ValueError,match='^TICK_HISTORY_DATABASE_BUSY$'):
            dataset('BTC-USD')
        assert path.read_bytes()==before
    assert dataset('BTC-USD')==expected


def test_evicted_product_replay_after_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    monkeypatch.setattr(tick_history, "MAX_TICKS", 2)

    def save(product, stamp, price=100):
        return capture_tick(product, lambda p: dict(quote(stamp, price), product=p),
                            lambda: stamp + 1)

    save("BTC-USD", 1000)
    save("ETH-USD", 1001)
    save("ETH-USD", 1002)
    assert dataset("BTC-USD")["sample_count"] == 0
    for stamp, price in [(1000, 100), (1000, 200), (999, 100)]:
        assert not save("BTC-USD", stamp, price)["stored"]
    assert save("BTC-USD", 2000)["stored"]
    assert "HISTORY_EXPIRED" in dataset("BTC-USD")["issues"]
    with closing(sqlite3.connect(tmp_path / "chronological_quotes.sqlite3")) as db:
        with db:
            db.execute("UPDATE tick_heads SET digest='bad' WHERE product='BTC-USD'")
    with pytest.raises(ValueError, match="TICK_INTEGRITY_ERROR"):
        save("BTC-USD", 2001)
    assert "TICK_INTEGRITY_ERROR" in dataset("BTC-USD")["issues"]


def test_migrate_full_legacy_window_before_eviction(tmp_path, monkeypatch):
    import hashlib
    import json

    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    def legacy_rows():
        for stamp in range(1000, 1000 + tick_history.MAX_TICKS):
            product = "BTC-USD" if stamp == 1000 else "ETH-USD"
            data = tick_history.normalize(product, dict(quote(stamp), product=product), stamp + 1)
            body = json.dumps(data, sort_keys=True, separators=(",", ":"))
            yield product, stamp, stamp + 1, body, hashlib.sha256(body.encode()).hexdigest()

    with closing(tick_history._db()) as db, db:
        db.executemany("INSERT INTO ticks(product,exchange_at,captured_at,payload,digest) "
                       "VALUES(?,?,?,?,?)", legacy_rows())
    assert capture_tick("SOL-USD", lambda p: dict(quote(22000), product=p), lambda: 22001)["stored"]
    assert not capture_tick("BTC-USD", lambda _: quote(1000), lambda: 1001)["stored"]
    assert "HISTORY_EXPIRED" in dataset("BTC-USD")["issues"]
    with closing(tick_history._db()) as db, db:
        assert db.execute("SELECT count(*) FROM ticks").fetchone() == (20000,)
        db.execute("DELETE FROM tick_heads WHERE product='BTC-USD'")
    with pytest.raises(ValueError, match="TICK_INTEGRITY_ERROR"):
        capture_tick("BTC-USD", lambda _: quote(1000), lambda: 1001)


def test_outage_and_process_restart_preserve_evicted_head(tmp_path, monkeypatch):
    import subprocess
    import sys

    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    monkeypatch.setattr(tick_history, "MAX_TICKS", 1)
    capture_tick("BTC-USD", lambda _: quote(), lambda: 1001)
    capture_tick("SOL-USD", lambda p: dict(quote(1001), product=p), lambda: 1002)

    def unavailable(_):
        raise TimeoutError("synthetic outage")

    with pytest.raises(TimeoutError):
        capture_tick("BTC-USD", unavailable, lambda: 1003)
    subprocess.run([sys.executable, "-c", """
from nexus.tick_history import capture_tick, dataset

def read(product):
    return dict(product=product, provider='coinbase_exchange_public',
                exchange_time='1970-01-01T00:16:40+00:00', bid=9, ask=11,
                last=10, read_only=True, orders_allowed=False)

result = capture_tick('BTC-USD', read, lambda: 1004)
assert result['decision'] == 'DUPLICATE_OR_OUT_OF_ORDER'
assert dataset('BTC-USD')['sample_count'] == 0
"""], check=True, timeout=30)
    assert capture_tick("BTC-USD", lambda _: quote(2000), lambda: 2001)["stored"]
