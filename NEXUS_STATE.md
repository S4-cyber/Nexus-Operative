# Nexus Operative 1.0 checkpoint

## Last Passed Task

M3.2 mixed queue expiry and overload measurements. Local 30-request burst, 8 admitted, 22 overflow rejections, 7 expired, 1 completed, 11 commands, 2 order IDs and 1,001 control commands reserved. Queue wait p50/p95/p99 across eight dequeues was 460.555/460.558/460.558 ms. The sole completed durable roundtrip took 460.531 ms, so all three reported roundtrip percentiles equal that one value. No reliable tail estimate or performance acceptance. The controlled clock test verifies three completions and five expirations separately.

## Commit SHA

`a0ee1c6dd05dd763b0fda7e7661a36b06a0ee9e2` on `review/m3-2-burst-evidence`, based on [`0028c7afd352`](https://github.com/S4-cyber/Nexus-Operative/commit/0028c7afd352fc2b561ef6ae0d18c405675b83c3).

## Verification

`python -m pytest -q tests/test_durable_burst.py --junitxml=../.sync/burst.xml -o junit_family=legacy`

11 passed on Python 3.12.16. One existing Starlette TestClient deprecation warning.

## Next Task

M3.3 is the next offline candidate. Exercise stale, discontinuous, overloaded and missing feeds and bad clocks. Recheck the remote head and CI before editing.

## Known Notes

Create the local ../.sync directory before collecting the optional JUnit report. M3.2 needs representative timing evidence before a performance claim. No market or broker timing was measured. All milestones remain subject to independent review. No account access, broker calls, funding, live orders or release authorized. No change to acceptance counts or progress estimates.
