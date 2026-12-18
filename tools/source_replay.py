"""Cross-check the real observation diagnostic against independent SQL on synthetic time series."""
import json
from random import Random

from nexus.data_quality import assess_window

SEED = 20261218
FIELDS = ("sample_count", "distinct_time_count", "duplicate_time_count", "clock_regression_count",
          "sampling_gap_count", "invalid_record_count", "veto_observations", "provisional_agreements",
          "recent_clean_samples", "quality_pass")

# Row order is acquisition order. A null time keeps a break in the window.
# The most recent reset gives the length of the clean suffix without a Python loop.
QUERY = """
WITH samples AS (
    SELECT unnest(?) AS batch, unnest(?) AS pos, unnest(?) AS stamp, unnest(?) AS veto
), distances AS (
    SELECT *, stamp - lag(stamp) OVER (PARTITION BY batch ORDER BY pos) AS delta,
           row_number() OVER (PARTITION BY batch, stamp ORDER BY pos) AS occurrence
    FROM samples
), results AS (
    SELECT batch, count(*) AS n, count(DISTINCT stamp) AS unique_times,
           count(stamp) - count(DISTINCT stamp) AS repeats,
           count(*) FILTER (delta < 0) AS backwards,
           count(*) FILTER (delta > 60) AS gaps,
           count(*) - count(stamp) AS invalid,
           count(*) FILTER (veto) AS vetoes, count(stamp) FILTER (NOT veto) AS provisional,
           count(*) - max(CASE WHEN stamp IS NULL OR veto OR occurrence > 1 OR delta < 0 THEN pos
                               WHEN delta > 60 THEN pos - 1 ELSE 0 END) AS suffix
    FROM distances GROUP BY batch
)
SELECT *, n >= 2 AND n = unique_times AND backwards + gaps + vetoes = 0 AS accepted
FROM results ORDER BY batch
"""


def histories():
    rng = Random(SEED)
    for batch in range(512):
        when = 10000
        rows = []
        for pos in range(1, 2 + batch % 100):
            when += rng.choice((1, 5, 60) if batch % 4 == 0 else (-10, 0, 1, 5, 60, 61, 180))
            kind = rng.randrange(15) if batch % 3 else 14
            veto = kind == 0
            valid = kind != 1
            details = dict(independent_venues=1 if kind == 2 else 2, issues=[],
                           exchange_timestamps_verified=False)
            row = dict(id=pos, observed_at=when, local_record_integrity=valid, details=details,
                       decision="VETO" if veto else "PROVISIONAL_AGREEMENT")
            rows.append((row, (batch, pos, None if kind in (1, 2) else when, veto)))
        yield batch, rows


def compare(db):
    actual, records = {}, []
    for batch, rows in histories():
        report = assess_window("BTC-USD", [r for r, _ in reversed(rows)], 60)
        if any(report[k] is not False for k in
               ("live_orders_enabled", "suitable_for_backtesting", "exchange_timestamps_verified")):
            raise AssertionError(f"authority changed in batch {batch}")
        actual[batch] = tuple(report[k] for k in FIELDS)
        records.extend(item for _, item in rows)
    expected = {batch: tuple(values) for batch, *values in db.execute(QUERY, list(zip(*records))).fetchall()}
    if not actual or actual.keys() != expected.keys():
        raise AssertionError("missing observation windows")
    for batch, values in actual.items():
        if values != expected[batch]:
            raise AssertionError(f"batch {batch} seed {SEED}: {values} vs {expected[batch]}")
    return dict(seed=SEED, windows=len(actual), records=len(records), checks_per_window=len(FIELDS),
                review_windows=sum(not values[-1] for values in actual.values()), execution_authorized=False)


def main():
    import duckdb
    if duckdb.__version__ != "2.0.1":
        raise SystemExit("Use the DuckDB version in tools/source-replay-linux.txt")
    config = dict(enable_external_access=False, threads=1, memory_limit="128MB", max_temp_directory_size="0B")
    with duckdb.connect(":memory:", config=config) as db:
        print(json.dumps(compare(db), sort_keys=True))


if __name__ == "__main__":
    main()
