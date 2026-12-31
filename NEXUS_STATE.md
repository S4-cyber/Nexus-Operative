# Nexus Operative 1.0 checkpoint

## M2.3–M2.4 and M3.1 review candidate

Base [a1c2a80e](https://github.com/S4-cyber/Nexus-Operative/commit/a1c2a80ef42e1ab525f197318b599a37f3712aef).
The [Tick History review](docs/market_data_policy.md#checking-a-saved-window-before-independent-review)
distinguishes supplied inputs, the default reader and older receipts,
and detects local clock reversals. No genuine feed collection or source
attestation occurred. Keep M2.4 open.

The order-offload diagnostic and the parent process in the packaged tool
smoke now scope their tier switch to disposable settings. Each pytest case
also gets its own default profile. Supplying a separate order database alone
does not redirect the tier settings. The regression covers child processes.

Run the following checks from a development environment with Node and the
project dependencies. Use the Windows jobs and owner review for native evidence.

```sh
python -m pytest -q tests/test_tick_history.py tests/test_quote_intake.py tests/test_safety_benchmark.py
python -m pytest -q tests/test_isolated_settings.py tests/test_exit_intent_reserve.py tests/test_order_offload.py tests/test_packaged_paper_tools.py
node tools/feed_efficiency_smoke.cjs
```

## Council review freshness

The portal discards an answer when the budget reloads with a different
value, stop status changes or becomes unavailable, or the owner changes
inputs. It validates the entire response before displaying any task.
Run `node tools/local_review_smoke.cjs` to replay stale responses and
invalid highlights. Both apps test Windows lock cleanup after an unlock
error. These checks add no trading authority.

## Windows offline review

[Portable x64 checks](docs/LOCAL_REVIEW.md) now cover private Python, static
CPU workers, automatic AVX2 selection and two real model requests. Validate
the exact candidate on Windows before marking native acceptance. Keep the
model advisory and leave all release gates unchanged.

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

## Market receipt review and capacity check

M2.3 follow-up covers interrupted migration with a clean retry, capture after
transport, legacy clock handling and explicit freshness in PORTAL. See
[review semantics](docs/market_data_policy.md). The emergency lane now keeps
its pending fence and returns a fixed 503 when no completion worker is present.

M3.2/M5.4 local diagnostic on Linux, Python 3.12.14, 30 cycles with the
existing durable benchmark. Linked checkpoint treatment recorded 21.844
commands/s and 105.457 ms p95 across 240 command samples. The 30-request
burst admitted eight, expired seven before execution, rejected 22 at capacity
and completed one. The atomic fixture completed two. Accounting checks passed.
These are disposable synthetic workloads. No sustained throughput or market
latency target was validated. Keep the 250 ms queue expiry and emergency reserve.

## M3.2, M5 and M7.3 local follow-up

The emergency sweep now reuses the path prefix, checks all 1,024 fixed names
on a clear scan with fresh no-follow lookups, then rechecks the canonical cut.
A deterministic test reproduced the missed publication before this change.
On this Linux host the 30-cycle linked checkpoint benchmark moved from
19.983 to 38.332 commands/s and from 133.638 to 62.228 ms p95. Both updated
burst treatments completed two of 30 offers, expired six and rejected 22
at capacity. All accounting checks passed. This single comparison makes
no sustained-rate claim. Keep the bounded queue and emergency reserve.

PORTAL and the local readiness API now report the conservative span and
which resources bind first. See [the trial calculation](FORWARD_RUNBOOK.md#how-much-of-another-trial-fits).
Do not repeat the retention decision or count a forecast as a trial.
Long-run storage, independently witnessed feed and 72-hour evidence remain open.

## M5.1 and M7.3 retained trial review

PORTAL now distinguishes missing admission outcomes, legacy quotes without
admission records and unbound simulated executions. The latter two cases have
SQLite-to-controller regressions in `tests/test_trial_readiness.py`. Selecting
another window clears the forecast. The controller checks the UTC span,
retained review policy, incident flags and limiting resources before rendering.
Keep the 20,000-tick rolling policy and durable per-product replay protection.
No sustained trial, storage extension or release gate was accepted.

Consumer mutation tests now use the real in-memory pacing report once per
pytest process and deep-copy it per test. Retain the separate producer and
release runs. No timing or shard configuration changed.

## Optional paper research checklist

[Local review](docs/LOCAL_REVIEW.md) is wired into the AI tab and printable
CLI. The paper Council accepts a one-shot request for Gemma 4 or DeepSeek.
It verifies the shared GGUF and CPU worker and discards stale responses. The default stays rules-only.
Do not promote these synthetic trials into an M-stage acceptance or connect
model output to paper or live orders. Native Windows review remains open.
