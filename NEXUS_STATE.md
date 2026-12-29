# Nexus Operative 1.0 checkpoint

## Last Passed Task

M3.2 mixed queue expiry and overload measurements. Local 30-request burst, 8 admitted, 22 overflow rejections, 7 expired, 1 completed, 11 commands, 2 order IDs and 1,001 control commands reserved. Queue wait p50/p95/p99 across eight dequeues was 460.555/460.558/460.558 ms. The sole completed durable roundtrip took 460.531 ms, so all three reported roundtrip percentiles equal that one value. No reliable tail estimate or performance acceptance. The controlled clock test verifies three completions and five expirations separately.

## Commit SHA

`a0ee1c6dd05dd763b0fda7e7661a36b06a0ee9e2` on `review/m3-2-burst-evidence`, based on [`0028c7afd352`](https://github.com/S4-cyber/Nexus-Operative/commit/0028c7afd352fc2b561ef6ae0d18c405675b83c3).

## Verification

`python -m pytest -q tests/test_durable_burst.py --junitxml=../.sync/burst.xml -o junit_family=legacy`

11 passed on Python 3.12.16. One existing Starlette TestClient deprecation warning.

## Next Task

**[BLOCKED] M3.3 — Inject bad clocks, quotes and source loss.** Await the owner's decision on recovery after a gap. Resume from the last verified implementation and roadmap at [`d0ec1ee2f475`](https://github.com/S4-cyber/Nexus-Operative/commit/d0ec1ee2f4753733131ac0cc93137a470a2ee93b). Recheck the remote head and CI before editing.

### Failsafe checkpoint

Stopped during discovery. No M3.3 implementation, test run or runtime error occurred. There is no error output to quote. The exact M3.3 acceptance text is “Prove stale, discontinuous, overloaded and missing feeds fail closed.”

The likely cause is a missing recovery rule. In `nexus/feed_guard.py` lines 67–81, the jump check only compares successive observations up to MAX_GAP_SECONDS (90 seconds) apart. A longer gap can replace the baseline with the first otherwise valid observation. In `nexus/paper_forward.py` lines 785–787, the clock check compares wall and monotonic elapsed time. A gap can occur while both clocks advance together. These are separate conditions.

Both options would veto the first observation after a gap over 90 seconds. Neither would grant account access, clear an emergency stop or restart a stopped session.

1. Latch a per-product hold until the owner explicitly resets the baseline. Require another fresh quote after reset before normal checks resume.
2. Quarantine the first fresh quote as a comparison sample. In an already active session only, let a second fresh, strictly later quote within the gap and price bounds return to the normal checks. Keep the hold on stale, missing or conflicting evidence.

Record the owner's selection before editing. Cover exactly 90 seconds, just over 90 seconds, and recovery with synchronized clocks in the chosen implementation. The checkpoint branch is `wip/failsafe-m3-3-feed-gap`. It contains a state note only. No broken source or rescue changes exist.

## Known Notes

Create the local ../.sync directory before collecting the optional JUnit report. M3.2 needs representative timing evidence before a performance claim. No market or broker timing was measured. All milestones remain subject to independent review. No account access, broker calls, funding, live orders or release authorized. No change to acceptance counts or progress estimates.
