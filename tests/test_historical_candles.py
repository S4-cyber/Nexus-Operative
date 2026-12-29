import sqlite3
import json
import hashlib
from contextlib import closing
import pytest
import nexus.historical_candles as historical_candles
from fastapi.testclient import TestClient
from nexus.app import app
from nexus.historical_candles import collect,history,parse_candles,fetch_candles

def row(t,close=100):
    return [t,90,110,99,close,5]

def test_candle_parser_rejects_bad_prices_and_open_bars():
    assert len(parse_candles("BTC-USD",60,[row(960),row(1020)],now=1050))==1
    try:parse_candles("BTC-USD",60,[[960,120,110,99,100,5]],now=1050)
    except ValueError:pass
    else:assert False,"crossed OHLC was accepted"
    try:parse_candles("BTC-USD",60,[row(960),row(960)],now=1100)
    except ValueError:pass
    else:assert False,"duplicate OHLC was accepted"

def test_conflicting_duplicate_batch_cannot_mask_gap_or_erase_revision(tmp_path,monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA",str(tmp_path))
    def submit(rows):
        return collect("BTC-USD",60,now=1200,transport=lambda _:rows)
    submit([row(1080),row(960)])
    before=history("BTC-USD",60)
    assert "MISSING_BAR_INTERVAL" in before["issues"]
    with pytest.raises(ValueError,match="Duplicated candle timestamp"):
        submit([row(1020),row(960,101),row(960,102)])
    assert history("BTC-USD",60)==before
    assert submit([row(1020),row(960,101)])["revised"]==1
    assert submit([row(960)])["revised"]==1
    after=history("BTC-USD",60)
    assert "MISSING_BAR_INTERVAL" not in after["issues"] and "REVISED_BAR" in after["issues"]
    assert after["candles"][0]["revision_count"]==2
    assert not after["suitable_for_backtesting"] and not after["live_orders_enabled"]


def test_collect_gap_revision_and_integrity(tmp_path,monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA",str(tmp_path))
    data=[row(900),row(960),row(1080)]
    result=collect("BTC-USD",60,now=1200,transport=lambda _:data)
    assert result["inserted"]==3
    assert "MISSING_BAR_INTERVAL" in history("BTC-USD",60)["issues"]
    assert collect("BTC-USD",60,now=1200,transport=lambda _:data)["unchanged"]==3
    changed=[row(900),row(960,101),row(1080)]
    assert collect("BTC-USD",60,now=1200,transport=lambda _:changed)["revised"]==1
    assert "REVISED_BAR" in history("BTC-USD",60)["issues"]
    with sqlite3.connect(tmp_path/"research_candles.sqlite3") as db:
        db.execute("UPDATE candles SET payload='{}' WHERE starts_at=960")
    d=history("BTC-USD",60)
    assert "CORRUPTED_BAR" in d["issues"]
    assert d["suitable_for_backtesting"] is False

def test_api_is_research_only(tmp_path,monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA",str(tmp_path))
    client=TestClient(app)
    assert client.get("/api/historical-candles/BTC-USD").status_code==200
    assert client.get("/api/historical-candles/BTC-USD").json()["live_orders_enabled"] is False
    assert client.get("/api/historical-candles/BTC-USD?granularity=17").status_code==422
    assert client.post("/api/historical-candles/INVALID/collect").status_code==404
    assert client.get("/api/status").json()["live_orders_enabled"] is False


def test_fetch_rejects_invalid_observation_time_before_network():
    def no_network(_):
        raise AssertionError("Invalid timestamps must not reach transport")
    for invalid in (True, False, -1, 0, float("nan"), float("inf"), "1234", []):
        with pytest.raises(ValueError):
            fetch_candles("BTC-USD", 60, now=invalid, transport=no_network)


def test_corrupt_bar_does_not_hide_gap(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    collect("BTC-USD", 60, now=1200, transport=lambda _: [row(900), row(960), row(1080)])
    with sqlite3.connect(tmp_path / "research_candles.sqlite3") as db:
        db.execute("UPDATE candles SET payload=? WHERE starts_at=?", ("{}", 960))
    result = history("BTC-USD", 60)
    assert "CORRUPTED_BAR" in result["issues"]
    assert "MISSING_BAR_INTERVAL" in result["issues"]
    assert result["suitable_for_backtesting"] is False


def test_direct_parser_rejects_invalid_observation_times():
    for invalid in (True, False, "1200", [], {}, 0, -1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            parse_candles("BTC-USD", 60, [row(900)], now=invalid)


def test_digest_matching_but_invalid_ohlcv_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    collect("BTC-USD", 60, now=1200, transport=lambda _: [row(900), row(960)])
    with sqlite3.connect(tmp_path / "research_candles.sqlite3") as db:
        payload = json.loads(db.execute("SELECT payload FROM candles WHERE starts_at=960").fetchone()[0])
        payload["low"] = "120"
        serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(serialized.encode()).hexdigest()
        db.execute("UPDATE candles SET payload=?, digest=? WHERE starts_at=960", (serialized, digest))
    result = history("BTC-USD", 60)
    assert "CORRUPTED_BAR" in result["issues"]
    assert result["candles"][-1]["valid"] is False
    assert result["suitable_for_backtesting"] is False

def test_candle_writer_contention_is_bounded_redacted_and_recovers(tmp_path,monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA",str(tmp_path))
    monkeypatch.setattr(historical_candles,'DB_BUSY_TIMEOUT_MS',50)
    collect("BTC-USD",60,now=1200,transport=lambda _:[row(900),row(960)])
    path=tmp_path/'research_candles.sqlite3';before=path.read_bytes()
    with closing(sqlite3.connect(path)) as blocker:
        blocker.execute('BEGIN IMMEDIATE')
        with pytest.raises(ValueError,match='^HISTORICAL_CANDLES_DATABASE_BUSY$'):
            collect("BTC-USD",60,now=1200,transport=lambda _:[row(1020)])
        assert path.read_bytes()==before
    assert collect("BTC-USD",60,now=1200,transport=lambda _:[row(1020)])['inserted']==1

def test_candle_reader_blocked_commit_rolls_back_and_recovers(tmp_path,monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA",str(tmp_path))
    monkeypatch.setattr(historical_candles,'DB_BUSY_TIMEOUT_MS',50)
    collect("BTC-USD",60,now=1200,transport=lambda _:[row(900),row(960)])
    path=tmp_path/'research_candles.sqlite3';before=path.read_bytes()
    with closing(sqlite3.connect(path)) as blocker:
        blocker.execute('BEGIN')
        blocker.execute('SELECT count(*) FROM candles').fetchone()
        with pytest.raises(ValueError,match='^HISTORICAL_CANDLES_DATABASE_BUSY$'):
            collect("BTC-USD",60,now=1200,transport=lambda _:[row(1020)])
        assert path.read_bytes()==before
    assert collect("BTC-USD",60,now=1200,transport=lambda _:[row(1020)])['inserted']==1

def test_candle_exclusive_read_contention_is_bounded_and_recovers(tmp_path,monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA",str(tmp_path))
    monkeypatch.setattr(historical_candles,'DB_BUSY_TIMEOUT_MS',50)
    collect("BTC-USD",60,now=1200,transport=lambda _:[row(900),row(960)])
    path=tmp_path/'research_candles.sqlite3';expected=history('BTC-USD',60);before=path.read_bytes()
    with closing(sqlite3.connect(path)) as blocker:
        blocker.execute('BEGIN EXCLUSIVE')
        with pytest.raises(ValueError,match='^HISTORICAL_CANDLES_DATABASE_BUSY$'):
            history('BTC-USD',60)
        assert path.read_bytes()==before
    assert history('BTC-USD',60)==expected
