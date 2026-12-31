import os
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


def test_capture_samples_clock_after_transport_and_preserves_receipt(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    clock = [1000]

    def fetch(_):
        clock[0] = 1006
        return quote(1004)

    capture_tick("BTC-USD", fetch, lambda: clock[0])
    tick = dataset("BTC-USD")["ticks"][0]
    assert (tick["received_at"], tick["captured_at"]) == (1005, 1006)
    with pytest.raises(ValueError):
        capture_tick("BTC-USD", lambda _: dict(quote(1006), received_at=1008), lambda: 1007)
    assert dataset("BTC-USD")["sample_count"] == 1


def test_failed_upgrade_rolls_back_before_retry(tmp_path, monkeypatch):
    import hashlib
    import json

    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    payload = tick_history.normalize("BTC-USD", quote(), 1001)
    payload.pop("received_at", None)  # legacy receipt lacks a transport clock
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    with closing(tick_history._db()) as db, db:
        db.execute("INSERT INTO ticks(product,exchange_at,captured_at,payload,digest) "
                   "VALUES('BTC-USD',1000,1001,?,?)", (raw, hashlib.sha256(raw.encode()).hexdigest()))
        db.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON ticks "
                   "BEGIN SELECT RAISE(ABORT,'interrupted'); END")
    with pytest.raises(sqlite3.IntegrityError, match="interrupted"):
        capture_tick("BTC-USD", lambda _: quote(1002), lambda: 1003)
    with closing(tick_history._db()) as db, db:
        assert db.execute("PRAGMA user_version").fetchone() == (0,)
        assert not db.execute("SELECT name FROM sqlite_master WHERE name='tick_heads'").fetchall()
        assert db.execute("SELECT payload FROM ticks").fetchall() == [(raw,)]
        db.execute("DROP TRIGGER fail_insert")
    assert capture_tick("BTC-USD", lambda _: quote(1002), lambda: 1003)["stored"]
    assert not capture_tick("BTC-USD", lambda _: quote(1002), lambda: 1003)["stored"]
    result = dataset("BTC-USD")
    assert result["sample_count"] == 2 and result["issues"] == []
    assert "received_at" not in result["ticks"][0]
    monkeypatch.setattr(tick_history, "_review_time", lambda: 1033)
    window = tick_history.review_dataset("BTC-USD")["window"]
    assert window["valid_count"] == 2 and window["latest_received_at"] == 1003
    assert window["latest_exchange_at"] == 1002 and window["age_seconds"] == 31
    assert window["recency"] == "STALE"


def test_portal_review_age_gaps_and_integrity(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    monkeypatch.setattr(tick_history, "_review_time", lambda: 1250)
    client = TestClient(app)
    url = "/api/research-ticks/BTC-USD?limit=3&gap_seconds=60"
    assert client.get(url).json()["window"]["recency"] == "EMPTY"
    for stamp in (900, 1000, 1060, 1200):
        capture_tick("BTC-USD", lambda _: quote(stamp), lambda: stamp + 1)
    result = client.get(url).json()
    assert result["window"] == dict(recency="STALE", age_seconds=50, latest_exchange_at=1200,
                                    latest_capture_at=1201, latest_received_at=1201, valid_count=3,
                                    gap_count=1, largest_interval_seconds=140, gap_seconds=60,
                                    older_samples_available=True, freshness_limit_seconds=30)
    assert result["issues"] == ["MISSING_SAMPLE_INTERVAL"]
    assert not result["live_orders_enabled"] and not result["suitable_for_backtesting"]
    monkeypatch.setattr(tick_history, "_review_time", lambda: 1230)
    assert client.get(url).json()["window"]["recency"] == "RECENT"
    monkeypatch.setattr(tick_history, "_review_time", lambda: 1199)
    assert client.get(url).json()["window"]["recency"] == "CLOCK_CONFLICT"
    with closing(tick_history._db()) as db, db:
        db.execute("UPDATE ticks SET digest='corrupt' WHERE id=3")
    held = client.get(url).json()["window"]
    assert held["recency"] == "REVIEW_REQUIRED" and held["valid_count"] == 2
    assert held["gap_count"] == 0 and held["largest_interval_seconds"] is None
    assert held["age_seconds"] is None


def test_rehashed_wrong_authority_cannot_become_valid_history(tmp_path, monkeypatch):
    import hashlib
    import json

    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    capture_tick("BTC-USD", lambda _: quote(), lambda: 1001)
    capture_tick("BTC-USD", lambda _: quote(1004), lambda: 1005)
    with closing(tick_history._db()) as db, db:
        payload = json.loads(db.execute("SELECT payload FROM ticks WHERE id=1").fetchone()[0])
        payload["trade_approval"] = True
        body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        db.execute("UPDATE ticks SET payload=?,digest=? WHERE id=1",
                   (body, hashlib.sha256(body.encode()).hexdigest()))
    result = dataset("BTC-USD")
    assert result["ticks"][0] == {"id": 1, "valid": False}
    assert "TICK_INTEGRITY_ERROR" in result["issues"]
    assert "INSUFFICIENT_DATA" in result["issues"]


def test_api_exposes_no_storage_details_or_authority(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    monkeypatch.setattr(tick_history, "read_ticker", lambda _: quote())
    monkeypatch.setattr(tick_history, "time", type("Clock", (), {"time": lambda: 1002}))
    client = TestClient(app)
    url = "/api/research-ticks/BTC-USD"
    assert client.post(url + "/capture").json()["stored"] is True
    assert client.post(url + "/capture").json()["stored"] is False
    assert client.get(url).json()["window"]["latest_received_at"] == 1001

    def denied(*, read_only=False):
        raise sqlite3.OperationalError("private storage detail")
    monkeypatch.setattr(tick_history, "_db", denied)
    for response in (client.get(url), client.post(url + "/capture")):
        assert response.status_code == 503
        assert "private" not in response.text


def test_history_get_never_creates_or_repairs_storage(tmp_path, monkeypatch):
    # Exercise URI escaping on both platforms. A literal '?' is not a valid
    # Windows filename, but the text '%3F' must survive without being decoded.
    root = tmp_path / ("quotes # %3F" if os.name == "nt" else "quotes ?# %3F")
    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(root))
    client = TestClient(app)
    url = "/api/research-ticks/BTC-USD"
    assert client.get(url).json()["window"]["recency"] == "EMPTY"
    assert not root.exists()

    capture_tick("BTC-USD", lambda _: quote(), lambda: 1001)
    path = root / "chronological_quotes.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP INDEX ticks_product_id")
    before = path.read_bytes()
    assert client.get(url).json()["sample_count"] == 1
    assert path.read_bytes() == before

    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TABLE ticks")
    before = path.read_bytes()
    response = client.get(url)
    assert response.status_code == 503 and "quotes" not in response.text
    assert path.read_bytes() == before


def test_review_distinguishes_default_supplied_and_legacy_receipts(tmp_path, monkeypatch):
    import hashlib
    import json

    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    legacy = tick_history.normalize("BTC-USD", quote(), 1001)
    legacy.pop("received_at")
    raw = json.dumps(legacy, sort_keys=True, separators=(",", ":"))
    with closing(tick_history._db()) as db, db:
        db.execute("INSERT INTO ticks(product,exchange_at,captured_at,payload,digest) "
                   "VALUES('BTC-USD',1000,1001,?,?)", (raw, hashlib.sha256(raw.encode()).hexdigest()))
    monkeypatch.setattr(tick_history, "read_ticker", lambda _: quote(1004))
    monkeypatch.setattr(tick_history, "time", type("Clock", (), {"time": lambda: 1007}))
    capture_tick("BTC-USD")
    monkeypatch.setattr(tick_history, "read_ticker", lambda _: quote(1006))
    capture_tick("BTC-USD", clock=lambda: 1008)
    capture_tick("BTC-USD", reader=lambda _: quote(1007), clock=lambda: 1010)
    report = TestClient(app).get("/api/research-ticks/BTC-USD").json()
    assert [t.get("capture_source") for t in report["ticks"]] == [
        None, "DEFAULT_READER", "SUPPLIED_INPUT", "SUPPLIED_INPUT"]
    assert report["provenance"] == dict(default_reader=1, supplied=2, unknown=1,
        missing_receipts=1, max_receipt_to_capture_seconds=2, clock_reversals=0,
        independently_witnessed=False)
    assert report["window"]["recency"] == "CLOCK_CONFLICT"
    assert dataset("BTC-USD", limit=2)["provenance"]["unknown"] == 0
    assert report["live_orders_enabled"] is False


@pytest.mark.parametrize("capture,receipt", [(1009, 1008), (1011, 1003)])
def test_new_exchange_stamp_cannot_hide_regression_in_local_clocks(tmp_path, monkeypatch, capture, receipt):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    capture_tick("BTC-USD", lambda _: dict(quote(), received_at=1004), lambda: 1010)
    capture_tick("BTC-USD", lambda _: dict(quote(1002), received_at=receipt), lambda: capture)
    monkeypatch.setattr(tick_history, "_review_time", lambda: 1012)
    report = tick_history.review_dataset("BTC-USD")
    assert report["window"]["recency"] == "CLOCK_CONFLICT"
    assert report["window"]["age_seconds"] is None
    assert report["provenance"]["clock_reversals"] == 1
    assert "LOCAL_CLOCK_REGRESSION" in report["issues"]


def test_rejected_history_rows_break_clock_comparisons_and_do_not_count(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    for stamp, capture in [(1000, 1010), (1001, 1020), (1002, 1004)]:
        capture_tick("BTC-USD", lambda _: quote(stamp), lambda: capture)
    with closing(tick_history._db()) as db, db:
        db.execute("UPDATE ticks SET payload='{}' WHERE id=2")
    report = tick_history.review_dataset("BTC-USD")
    assert report["window"]["recency"] == "REVIEW_REQUIRED"
    assert report["provenance"]["clock_reversals"] == 0
    assert report["provenance"]["supplied"] == 2
    assert report["provenance"]["max_receipt_to_capture_seconds"] == 9
