# Nexus Operative 1.0 checkpoint

## Last Passed Task

M2.2 synthetic incompatible feed, gap and revision checks. The Kraken reader now binds the returned pair to the requested product. A conflicting duplicate candle batch cannot hide a gap, and reversing a revision does not erase its history.

## Commit SHA

`e19f67b35fbda9dcb7a18b57c5edbe301f4855fc` on `review/nexus-1-0-sequential`, based on [`a68874e46537`](https://github.com/S4-cyber/Nexus-Operative/commit/a68874e465377b0eca66f9a2c22ac019ec89314d).

## Verification

`python -m pytest -q tests/test_cross_venue.py tests/test_paper_forward.py tests/test_historical_candles.py tests/test_feed_guard.py`

99 passed on the second run on Python 3.12.16. One existing Starlette TestClient deprecation warning.

## Next Task

M2.3 — Retain immutable public-feed provenance with bounded receipts, deduplication and restart/outage tests. Recheck the remote head and CI before editing.

## Known Notes

The first run expected internal parser messages at the public wrapper. Tests now check both error boundaries separately. The second run passed. Fixture-only evidence. See [source permissions](docs/market_data_policy.md). M3.3 owner option 2 is retained at f33547428ff0. All milestones remain subject to independent review. No account access, broker calls, funding, live orders or release authorized. No change to acceptance counts or progress estimates.
