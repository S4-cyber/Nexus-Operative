# Nexus Operative 1.0 checkpoint

## Last Passed Task

M2.2 synthetic incompatible feed, gap and revision checks. The Kraken reader now binds the returned pair to the requested product. A conflicting duplicate candle batch cannot hide a gap, and reversing a revision does not erase its history.

## Commit SHA

`e19f67b35fbda9dcb7a18b57c5edbe301f4855fc` on `review/nexus-1-0-sequential`, based on [`a68874e46537`](https://github.com/S4-cyber/Nexus-Operative/commit/a68874e465377b0eca66f9a2c22ac019ec89314d).

## Verification

`python -m pytest -q tests/test_cross_venue.py tests/test_paper_forward.py tests/test_historical_candles.py tests/test_feed_guard.py`

99 passed on the second run on Python 3.12.16. One existing Starlette TestClient deprecation warning.

## Next Task

**[BLOCKED] M2.3 — Retain immutable public-feed provenance.** Await the owner's decision on storage at capacity. Resume from the passing [review checkpoint](https://github.com/S4-cyber/Nexus-Operative/commit/dd1070ca78c7e50da0b64c2a085372349f8de2df) on `review/nexus-1-0-sequential`. GitHub security passed there. Recheck the remote head and CI before editing.

### Failsafe checkpoint

Stopped during discovery. No M2.3 code edits or verification attempts. No runtime or verification error output exists. The exact acceptance text is “Use bounded hash-verified receipts, deduplication and restart/outage coverage tests.”

The likely cause is an unspecified retention policy at capacity. `nexus/tick_history.py` caps sparse history at 20,000 rows and deletes the oldest across products. It checks the latest retained product timestamp for duplicates. `nexus/forward_evidence.py` refuses further admissions at its cap. The roadmap does not say whether a public tick receipt may expire or must remain available until archival. Automatic eviction can remove a product's last timestamp and evidence. Blocking writes instead interrupts collection.

1. Preserve the rolling 20,000-row window. Keep each receipt unchanged while retained and persist a bounded, hash-checked per-product timestamp so eviction or restart cannot readmit an old tick. Report that expired history is unavailable for audit.
2. Preserve receipts until explicit archival. At capacity, pause new public tick intake, expose the reason and require a verified local archive and explicit rotation before resuming. Carry the timestamp and digest forward. This retains the audit history at the cost of a possible gap.

For either choice, keep paper execution evidence, halt and restart controls independent. Test full capacity, duplicate and conflicting timestamps, damaged receipts, an outage and process restart with synthetic data. No private market records belong in GitHub.

The state-only branch is `wip/failsafe-m2-3-receipt-retention`. There is no broken attempt to rescue. The last passing code and roadmap remain unchanged.

## Known Notes

The first run expected internal parser messages at the public wrapper. Tests now check both error boundaries separately. The second run passed. Fixture-only evidence. See [source permissions](docs/market_data_policy.md). M3.3 owner option 2 is retained at f33547428ff0. All milestones remain subject to independent review. No account access, broker calls, funding, live orders or release authorized. No change to acceptance counts or progress estimates.
