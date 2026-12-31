"""Bounded, timestamped public Coinbase quote observations for research.

Stores server-acquired READ-ONLY ticks; no interpolation, candles or simulated
trades. Never passes as historical backtest provenance without further review.
"""
import hashlib
import json
import math
import os
import sqlite3
import threading
import time
from contextlib import closing,contextmanager
from datetime import datetime
from pathlib import Path
from nexus.public_data import MAX_AGE_SECONDS, PRODUCTS, read_ticker

_lock=threading.RLock()
MAX_TICKS=20000
DB_BUSY_TIMEOUT_MS=10_000


def _database_busy(error):
    code=getattr(error,'sqlite_errorcode',None)
    return (code in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED) or
        any(word in str(error).lower() for word in ('busy','locked')))


def _busy():raise ValueError('TICK_HISTORY_DATABASE_BUSY') from None


@contextmanager
def _transaction(db):
    """Normalize bounded statement/final-commit contention without retry."""
    try:
        with db:yield
    except sqlite3.OperationalError as error:
        if _database_busy(error):_busy()
        raise

def _db(*, read_only=False):
    folder=Path(os.environ.get("NEXUS_PORTABLE_DATA",str(Path.home()/".nexus-operative")))
    path = folder / "chronological_quotes.sqlite3"
    if read_only:
        try:
            path.lstat()
        except FileNotFoundError:
            return None
    else:
        folder.mkdir(parents=True,exist_ok=True)
    db=None
    try:
        target = path.absolute().as_uri() + "?mode=ro" if read_only else path
        db=sqlite3.connect(target, uri=read_only, timeout=DB_BUSY_TIMEOUT_MS/1000)
        db.execute(f'PRAGMA busy_timeout={DB_BUSY_TIMEOUT_MS}')
        if read_only:
            db.execute("PRAGMA query_only=ON")
            return db
        db.execute('PRAGMA synchronous=FULL')
        db.execute("""CREATE TABLE IF NOT EXISTS ticks(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          product TEXT NOT NULL, exchange_at REAL NOT NULL, captured_at REAL NOT NULL,
          payload TEXT NOT NULL, digest TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS ticks_product_id ON ticks(product,id)")
        return db
    except sqlite3.OperationalError as error:
        if db is not None:db.close()
        if _database_busy(error):_busy()
        raise
    except BaseException:
        if db is not None:db.close()
        raise

def _finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _valid_observation(data):
    """Apply the same read-only policy to new and retained observations."""
    required = {"product", "provider", "exchange_at", "captured_at", "bid", "ask",
                "last", "read_only", "trade_approval"}
    if type(data) is not dict or set(data) - {"received_at", "capture_source"} != required:
        return False
    if "capture_source" in data and data["capture_source"] not in ("DEFAULT_READER", "SUPPLIED_INPUT"):
        return False
    if (type(data["product"]) is not str or data["product"] not in PRODUCTS
            or data["provider"] != "coinbase_exchange_public"
            or data["read_only"] is not True or data["trade_approval"] is not False):
        return False
    event, capture = data["exchange_at"], data["captured_at"]
    if not (_finite(event) and _finite(capture) and -2 <= capture - event <= MAX_AGE_SECONDS):
        return False
    if "received_at" in data:
        receipt = data["received_at"]
        if not (_finite(receipt) and receipt <= capture and -2 <= receipt - event <= MAX_AGE_SECONDS):
            return False
    return (all(_finite(data[k]) and data[k] > 0 for k in ("bid", "ask", "last"))
            and data["bid"] <= data["ask"])


def normalize(product,q,now):
    if product not in PRODUCTS or not isinstance(q,dict) or q.get("product")!=product:
        raise ValueError("Unsupported or inconsistent quote")
    if q.get("provider")!="coinbase_exchange_public" or q.get("read_only") is not True or q.get("orders_allowed") is not False:
        raise ValueError("Invalid source attribution")
    dt=datetime.fromisoformat(str(q["exchange_time"]).replace("Z","+00:00"))
    if dt.tzinfo is None:raise ValueError("Exchange timestamp without timezone")
    stamp=dt.timestamp()
    data = dict(product=product, provider="coinbase_exchange_public",
                exchange_at=stamp, captured_at=now, read_only=True, trade_approval=False)
    if "received_at" in q:
        data["received_at"] = q["received_at"]
    for field in ("bid", "ask", "last"):
        if isinstance(q[field], bool):
            raise ValueError("Invalid price")
        data[field] = float(q[field])
    if not _valid_observation(data):
        raise ValueError("Invalid public tick or clock")
    return data


def _checksum(fields):
    raw = json.dumps(fields, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _save_head(db, product, identifier, stamp, receipt, expired):
    fields = (product, identifier, stamp, receipt, expired)
    db.execute("INSERT OR REPLACE INTO tick_heads VALUES(?,?,?,?,?,?)",
               (*fields, _checksum(fields)))


def _latest(db, product):
    row = db.execute("""SELECT id, exchange_at, captured_at, payload, digest
        FROM ticks WHERE product=? ORDER BY id DESC LIMIT 1""", (product,)).fetchone()
    if not row:
        return (0, None, None)
    identifier, stamp, captured, payload, receipt = row
    if not _verified(payload, receipt, product, stamp, captured):
        raise ValueError("TICK_INTEGRITY_ERROR")
    return identifier, stamp, receipt


def _verified(payload, receipt, product, stamp, captured):
    try:
        if (type(payload) is not str or len(payload) > 1024
                or hashlib.sha256(payload.encode()).hexdigest() != receipt):
            return None
        data = json.loads(payload)
        if (_valid_observation(data) and data["product"] == product
                and data["exchange_at"] == stamp and data["captured_at"] == captured
                and json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) == payload):
            return data
    except (ValueError, TypeError, RecursionError, OverflowError):
        pass
    return None


def _heads(db, *, migrate=False):
    # Read-only legacy access remains possible. Seed every product under the
    # writer lock before a different product can evict its last receipt.
    version = db.execute("PRAGMA user_version").fetchone()[0]
    present = db.execute("SELECT 1 FROM sqlite_master WHERE name='tick_heads'").fetchone()
    if version == 0 and not present:
        if not migrate:
            return {}
        db.execute("""CREATE TABLE tick_heads(
            product TEXT PRIMARY KEY, tick_id INTEGER NOT NULL, exchange_at REAL,
            receipt TEXT, expired INTEGER NOT NULL, digest TEXT NOT NULL)""")
        for product in PRODUCTS:
            identifier, stamp, receipt = _latest(db, product)
            _save_head(db, product, identifier, stamp, receipt, 0)
        db.execute("PRAGMA user_version=1")
    elif version != 1 or not present:
        raise ValueError("TICK_INTEGRITY_ERROR")
    rows = db.execute("SELECT * FROM tick_heads LIMIT ?", (len(PRODUCTS) + 1,)).fetchall()
    if len(rows) != len(PRODUCTS) or {r[0] for r in rows} != PRODUCTS:
        raise ValueError("TICK_INTEGRITY_ERROR")
    first = db.execute("SELECT min(id) FROM ticks").fetchone()[0]
    heads = {}
    for product, identifier, stamp, receipt, expired, digest in rows:
        if (type(identifier) is not int or identifier < 0
                or (identifier and (type(stamp) is not float or not math.isfinite(stamp)
                                    or type(receipt) is not str or len(receipt) != 64))
                or (not identifier and (stamp is not None or receipt is not None or expired))
                or type(expired) is not int or expired not in (0, 1)):
            raise ValueError("TICK_INTEGRITY_ERROR")
        latest = _latest(db, product)
        expected = (identifier, stamp, receipt)
        if identifier and first is not None and identifier < first and expired:
            expected = (0, None, None)
        if (latest != expected
                or _checksum((product, identifier, stamp, receipt, expired)) != digest):
            raise ValueError("TICK_INTEGRITY_ERROR")
        heads[product] = (identifier, stamp, receipt, expired)
    return heads


def _trim(db, heads):
    # AUTOINCREMENT can have holes. Count first, then seek only the overflow
    # instead of materializing the entire retained window on every capture.
    excess = db.execute("SELECT count(*) FROM ticks").fetchone()[0] - MAX_TICKS
    if excess <= 0:
        return
    cutoff = db.execute("SELECT id FROM ticks ORDER BY id LIMIT 1 OFFSET ?",
                        (excess - 1,)).fetchone()[0]
    for (product,) in db.execute("SELECT DISTINCT product FROM ticks WHERE id<=?", (cutoff,)):
        identifier, stamp, receipt, expired = heads[product]
        if not expired:
            _save_head(db, product, identifier, stamp, receipt, 1)
    db.execute("DELETE FROM ticks WHERE id<=?", (cutoff,))


def capture_tick(product,reader=None,clock=None):
    if product not in PRODUCTS:raise ValueError("Unsupported product")
    supplied = reader is not None or clock is not None
    if reader is None:
        reader = read_ticker
    quote = reader(product)
    now = time.time() if clock is None else clock()
    normalized = normalize(product, quote, now)
    normalized["capture_source"] = "SUPPLIED_INPUT" if supplied else "DEFAULT_READER"
    payload=json.dumps(normalized,sort_keys=True,separators=(",",":"),allow_nan=False)
    digest=hashlib.sha256(payload.encode()).hexdigest()
    with _lock,closing(_db()) as db:
        with _transaction(db):
            # Serialize the latest-timestamp decision across local processes.
            db.execute('BEGIN IMMEDIATE')
            heads = _heads(db, migrate=True)
            _, latest, _, expired = heads[product]
            if latest is not None and normalized["exchange_at"] <= latest:
                return {"decision":"DUPLICATE_OR_OUT_OF_ORDER","stored":False,
                        "product":product,"live_orders_enabled":False}
            cursor = db.execute("INSERT INTO ticks(product,exchange_at,captured_at,payload,digest) VALUES(?,?,?,?,?)",
                       (product,normalized["exchange_at"],now,payload,digest))
            heads[product] = (cursor.lastrowid, normalized["exchange_at"], digest, expired)
            _save_head(db, product, *heads[product])
            _trim(db, heads)
    return {"decision":"STORED_RESEARCH_TICK","stored":True,"product":product,
            "sha256":digest,"exchange_at":normalized["exchange_at"],
            "live_orders_enabled":False,"simulation_only":True}

class TickQueryError(ValueError):
    """Invalid public request parameters, safe to display to the caller."""


def _snapshot(product, limit, issues):
    with _lock:
        db = _db(read_only=True)
        if db is None:
            return []
        with closing(db), _transaction(db):
            db.execute('BEGIN')
            try:
                head = _heads(db).get(product)
                if head and head[-1]:
                    issues.append("HISTORY_EXPIRED")
            except ValueError:
                issues.append("TICK_INTEGRITY_ERROR")
            return db.execute("SELECT id,product,exchange_at,captured_at,payload,digest FROM ticks WHERE product=? ORDER BY id DESC LIMIT ?",(product,limit+1)).fetchall()


def _provenance(ticks):
    """Describe local observations without inferring wire timing or witness status."""
    counts = {"DEFAULT_READER": 0, "SUPPLIED_INPUT": 0, None: 0}
    previous = longest = None
    missing = reversals = 0
    for tick in ticks:
        if not tick["valid"]:
            previous = None
            continue
        counts[tick.get("capture_source")] += 1
        receipt = tick.get("received_at")
        if receipt is None:
            missing += 1
        else:
            longest = max(longest or 0, tick["captured_at"] - receipt)
        if previous and any(tick[k] < previous[k] for k in ("received_at", "captured_at")
                            if k in previous and k in tick):
            reversals += 1
        previous = tick
    return dict(default_reader=counts["DEFAULT_READER"], supplied=counts["SUPPLIED_INPUT"],
                unknown=counts[None], missing_receipts=missing, max_receipt_to_capture_seconds=longest,
                clock_reversals=reversals, independently_witnessed=False)


def dataset(product,limit=250,gap_seconds=60):
    if product not in PRODUCTS:raise TickQueryError("Unsupported product")
    if type(limit) is not int or not 2<=limit<=1000:raise TickQueryError("Invalid limit")
    if not _finite(gap_seconds) or not 1<=gap_seconds<=3600:
        raise TickQueryError("Invalid gap threshold")
    issues = []
    records = _snapshot(product, limit, issues)
    ticks=[]
    previous = None
    valid_count = gap_count = 0
    largest_interval = None
    for identifier,p,exchange_at,captured_at,payload,digest in reversed(records[:limit]):
        data = _verified(payload, digest, p, exchange_at, captured_at)
        if data is None:
            issues.append("TICK_INTEGRITY_ERROR")
            ticks.append({"id":identifier,"valid":False})
            previous = None  # Do not infer an interval across damaged rows.
            continue
        valid_count += 1
        if previous is not None:
            delta = exchange_at - previous
            if delta <= 0:
                issues.append("OUT_OF_ORDER_EXCHANGE_TIME")
            else:
                largest_interval = max(largest_interval or 0, delta)
                if delta > gap_seconds:
                    gap_count += 1
                    issues.append("MISSING_SAMPLE_INTERVAL")
        previous=exchange_at
        ticks.append({"id":identifier,**data,"valid":True})
    if valid_count<2:issues.append("INSUFFICIENT_DATA")
    provenance = _provenance(ticks)
    if provenance["clock_reversals"]:
        issues.append("LOCAL_CLOCK_REGRESSION")
    return {"mode":"SPARSE_PUBLIC_TICK_RESEARCH","product":product,
            "provenance":provenance,
            "window":dict(valid_count=valid_count, gap_count=gap_count, gap_seconds=gap_seconds,
                          largest_interval_seconds=largest_interval, older_samples_available=len(records)>limit),
            "sample_count":len(ticks),"issues":sorted(set(issues)),
            "ticks":ticks,"suitable_for_backtesting":False,
            "source_timestamp_verification":"SINGLE_EXCHANGE_TIMESTAMP_SANITY_ONLY",
            "live_orders_enabled":False,
            "note":"Coinbase event timestamp and local receipt time, not externally attested. This sparse sampled series lacks complete order-book and fill history."}

def _review_time():
    return time.time()


def review_dataset(product, limit=250, gap_seconds=60):
    """Add time-sensitive diagnostics after taking the retained snapshot."""
    result = dataset(product, limit, gap_seconds)
    window = result["window"]
    latest = result["ticks"][-1] if result["ticks"] else None
    window.update(recency="EMPTY", age_seconds=None, latest_exchange_at=None,
                  latest_capture_at=None, latest_received_at=None,
                  freshness_limit_seconds=MAX_AGE_SECONDS)
    if {"TICK_INTEGRITY_ERROR", "OUT_OF_ORDER_EXCHANGE_TIME"}.intersection(result["issues"]):
        window["recency"] = "REVIEW_REQUIRED"
    elif latest:
        now = _review_time()
        event = latest["exchange_at"]
        window.update(latest_exchange_at=event, latest_capture_at=latest["captured_at"],
                      latest_received_at=latest.get("received_at"))
        if ("LOCAL_CLOCK_REGRESSION" in result["issues"] or not _finite(now)
                or now < latest["captured_at"] or now < event):
            window["recency"] = "CLOCK_CONFLICT"
        else:
            age = now - event
            window.update(age_seconds=age, recency="STALE" if age > MAX_AGE_SECONDS else "RECENT")
    return result
