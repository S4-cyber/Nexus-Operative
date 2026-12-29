# Nexus Operative 1.0 checkpoint

## Last Passed Task

M2.3 offline implementation at `8b7c69047354beec7a90d9f9d9e6561c06f6c40e` on `codex/v1-release-sprint`
from `dd1070ca`. The owner selected rolling retention with durable per-product
replay protection. This supersedes the decision request on `bdfe0fd6`.
See [storage and upgrade limits](docs/market_data_policy.md).

## Verification

Python 3.12.14, `python -m pytest -q tests/test_tick_history.py`, 9 passed.
Includes 20,000-row legacy migration, conflicting timestamps, outage,
independent process restart, damage and SQLite contention. Synthetic only.

## Next Task

M2.4 requires independently witnessed genuine feed evidence and source permissions.
Keep records private. No change to trading authority or milestone acceptance.
Review this branch before repeating M2.3. Do not relabel earlier Windows artifacts.

## M3.3 recovery drill integration

The repeated-interruption drill now requires the first post-gap quote to be
vetoed before the next fresh quote can produce a simulated reduction. The
regression verifies START, VETO, SELL, STOP and a separate START from the
saved ledger. Both abrupt exits (77 and 78) and review holds remain required.
All 24 cases in tests/test_forward_drill.py passed locally on Python 3.12.14.

## Offline Activity SSE emergency stop

Synthetic evidence runs in a private data directory beneath the fixture's
private temporary directory. On POSIX the stop requires both directories to
be owner-controlled. Using a shared temporary parent directly caused a valid
refusal. Keep the production checks in place. The local acceptance evidence,
emergency cut and installed wheel suites passed 102 tests together.

## Release test inputs

The HTTP emergency cross-check uses the same private-parent rule as the
Activity SSE fixtures. The saved 0.340.545 report predates the missing-cycle
coverage contract. Preserve that historical artifact. The test-only forward
profile in tests/fixtures/forward_coverage.json was produced by
`nexus.forward_drill.run(20)` and checked by
`nexus.release_trials._validate('forward', profile)` on Python 3.12.14.
Regenerate only from a verified synthetic run when the contract changes.
Composite test data cannot establish execution or release acceptance.
The local HTTP and cut checks passed 95 tests. The evidence, roadmap
and forward validation checks passed 60 tests.
