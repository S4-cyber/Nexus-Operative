# Derivative and event-market observation contract plan

## Scope

Add one offline-first, read-only research slice on top of exact PR #172 commit
`8580b2d5b74ddf26edb18f5645cdd9dd26af37b3`. The slice normalizes supplied
public derivative and event-contract observations, fails closed on incomplete,
stale, contradictory or illiquid inputs, requires Council comparability and
independence evidence, and exposes a compact Research-tab source drilldown.

No provider transport, credential, account, wager, order, funds movement,
deployment, continuous feed, paid service, strategy promotion or execution
authority is in scope. Tests use synthetic fixtures only. Event prices remain
noisy sentiment observations and are never labelled calibrated probabilities.

## Task 1: specify the fail-closed contract with failing tests

- Add focused tests for the fixed public-source registry and unavailable-by-
  default source state.
- Add exact-schema fixtures for futures/options/perpetual and event contracts.
- Require source, instrument/event identity, expiry and settlement digest,
  quote and ingestion times, release and aggregate-report as-of times, volume,
  spread/liquidity and open interest where applicable.
- Reject stale clocks, future quotes, crossed markets, missing terms,
  non-finite values, excessive spreads, absent liquidity and type-incompatible
  derivatives/event fields.
- Require comparable resolution terms, source independence, revision state,
  confidence and correlated-exposure review before Council validation.
- Prove every public receipt retains paper/live/wager/funds authority false.

## Task 2: implement the bounded pure-Python review module

- Add a fixed provider registry for CFTC, Cboe, CME, Deribit, Kalshi and
  Polymarket with explicit cadence/availability/limitations metadata.
- Parse only exact built-in mappings and bounded strings/numbers.
- Return canonical, privacy-safe receipts with status, freshness, provenance,
  rejection reasons and explicit limitations.
- Add a Council bundle reviewer that revalidates raw observations at Council
  review time and accepts only current inputs with compatible settlement terms
  and independent-source evidence.

## Task 3: add read-only API and compact Research drilldown

- Add GET source-status and POST supplied-observation review endpoints.
- Add one Research card and one read-only button; it must use the existing
  black/bright-purple bottom-right practical hover-help contract.
- Render status/freshness/provenance with `textContent`; never render private
  evidence or create a polling loop.

## Task 4: version, evidence and verification

- Synchronize prerelease version 0.340.485 across application, package,
  installer, roadmap source and durable continuity documents.
- Regenerate deterministic ROADMAP.md and all sixteen offline release profiles,
  then independently verify saved evidence.
- Run focused tests, complete four-way regression, Portal JavaScript/controller
  checks, compilation/dependency integrity, packaging and public artifact/
  history scans available locally.
- Obtain independent read-only review, compare the remote expected head again,
  commit atomically, publish as a draft successor to PR #172 with a lease, and
  inspect exact-head hosted Windows/browser/evidence/security CI.
