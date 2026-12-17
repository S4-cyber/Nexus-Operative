# Engage-linked generative paper trial history (v0.340.535 prerelease)

Owner direction: 2026-12-16. Existing acceptance mapping: D2/D3, M2/M3/M4/M6.4/M6.5/M7.3/M7.4/M9. Linear GRI-12. The nine release stages and their acceptance rules remain unchanged.

Reviewed preview base: `3bf11f0200aea004d29c3beb66cdfa9e911b5638` (v0.340.533). The canonical PORTAL blob is `9d8a448e57df0ad6056e06e6b9d8ac209c17f0b5`. The projection remains present in the integrated v0.340.535 development candidate. It is not a release, installer, or authorization to run a session, and it must remain an exact fast-forward child of that reviewed base.

## First increment

Add a compact read-only Generative History panel to the existing PORTAL. Reuse the forward and Matrix polling responses; do not add a worker, network request, data writer, or execution control. Render retained START, HOLD, VETO, BUY, SELL, PAUSED, STOP records, session IDs, admitted policy IDs/digest prefixes, sampled and recorded times, and bounded reasons. Unknown records need review; never display arbitrary exception text or claim a fill solely from a decision counter. Reuse existing account observation net P/L as an explicitly whole-account virtual estimate, not session or realized-only P/L. Missing, stale, future, incomplete, malformed, changed-revision and inconsistent data remain unavailable. Previous values are historical, not current. All existing permission checks and exits remain unchanged.

The same existing forward diagnostics response now includes a content-free
`generative_history` projection. It counts only structurally valid paper
records from the bounded 30-row cache, separates modeled-fill evidence from
BUY/SELL decisions that lack a retained fill digest, and never returns order
references or arbitrary reason text. The PORTAL requires the projection to
agree field-for-field with the returned cache before displaying the panel,
including all records outside the 12-row visual slice. Any review-required
record fails the panel closed. Exact runtime policy identity, bounded clocks,
modeled-fill shape and no-fill VETO binding are required. The projection
hard-codes policy learning, policy promotion, performance claims, broker
connectivity, live orders and release approval to false. It performs no I/O.
The `/api/paper/forward` boundary independently requires the projection's
fixed identity and all six authority flags to remain false. A missing,
renamed, unbounded, authority-bearing, extra-field, history-mismatched or
review-required projection makes the entire diagnostic response unavailable
instead of returning a partial success. The boundary independently recomputes
the content-free projection from the bounded returned history.
The top-level diagnostics shape is also closed to exactly history, storage
capacity and Generative History. The runner status must retain its fixed paper
mode/product, boolean lifecycle state, OFF live/broker/validation/restart flags
and paper-only policy declaration before either mapping can be returned.

## Subsequent acceptance work

- M6.4: store predecision feature snapshots and policy/configuration digests causally, associate later outcomes and retain veto/no-fill explanations without private chain-of-thought or credentials. Record injected and genuine-forward provenance separately. Compare frozen candidates against baseline on chronological purged training and validation windows; use a research-only champion/challenger lane. No automatic promotion, adaptive risk increases or guarantee of return.
- M7.3/M7.4 and M4: derive per-session and cumulative realized/unrealized net P/L, fees, spread/slippage, modeled liquidity, drawdown, benchmark, partial/no-fill counts and data gaps from the reconciled durable order and portfolio ledgers. Never equate the account snapshot or recent decision cache with authoritative session profit. Review interrupted/replayed writes and reducing exits. Keep private evidence local; store only safe summaries and hashes in public review.
- Keep the existing explicit Engage and preflight, immediate first eligible observation, 5-second quote / 15-second ranking cadence, stop on unsafe data/storage, and cold restart OFF. Never force a trade when a policy says HOLD or VETO. Evaluate sustained genuine-feed coverage over the existing 72-hour window; the 95% diagnostic target alone is not acceptance. Ordinary-owner Windows, authenticated broker-paper, independent risk/security and final owner approval remain separate.
- Before acceptance: verify the synchronized canonical roadmap, version, package and installer; regenerate and revalidate saved evidence; then require exact-head regression, security, browser and Windows distribution checks. Preserve the successful v0.340.533 candidate as separate historical evidence until v0.340.535 independently passes those gates.

## Verification performed locally

The baseline PORTAL file was extracted from the verified v0.340.533 Windows
artifact and its Git blob SHA matched the current tree. The runner and Matrix
implementation files also matched exact GitHub blobs. The UI smoke tests first
failed on substituted decision counts and a hidden invalid 13th record, then
passed 15 assertions. Fifteen Python summary/integration tests were observed red
before implementation and green afterward; the final sixteen-test suite also
persists the reviewed safe-success boundary path. Coverage includes exact policy, clock,
modeled-fill and no-fill shapes plus the app-boundary authority fence. Complete
inline JavaScript syntax was checked. A
disposable real runner test used eight injected quotes, with network access
denied: START before fetch, six HOLD, one BUY, one SELL, STOP, ten retained
events, two modeled-fill evidence references, identical cold-reopened history
with runner OFF, successful local consistency review. The fixture uses only
virtual funds and does not prove profitability, real-world fills, timing,
market coverage or release acceptance.

The exact v0.340.533 source was reconstructed by reviewed Git blob SHA before
the patch was applied. Four independent complete-suite shards then passed
8,404 tests with 9 platform skips and 15 subtests. A monolithic same-process
run reached 8,403 passes with one unrelated order-dependent emergency-cut test;
that test passed alone and in the required isolated shards, and this change
does not touch emergency-cut code. Focused roadmap/emergency/Matrix/evidence
and projection coverage passed 282 tests; the release-trial test file passed
488 tests. These are local source results, not hosted CI or Windows acceptance.

Run `PYTHONPATH=. python -m unittest -v tests.test_generative_history`,
`node tools/generative_history_smoke.cjs` and
`PYTHONPATH=. python tools/generative_history_trial_fixture.py` from a full
compatible source environment. The latter uses temporary storage and injected
data only. Saved-evidence regeneration and exact-head browser, security and
Windows distribution CI remain mandatory for v0.340.535; no predecessor run
may be relabelled as acceptance for this source.
