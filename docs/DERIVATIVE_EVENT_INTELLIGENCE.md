# Derivative and event-market intelligence

Status: offline read-only foundation, reviewed 2026-12-12. No production feed
or provider adapter is enabled.

## Saved release-evidence binding

Before any endpoint-specific derivative evidence is reviewed, the
real-loopback release consumer admits the HTTP response through its own strict
boundary: at most 2 MiB declared and streamed, `application/json`, no-store,
strict UTF-8, unique object keys, finite numbers, no more than 64 container
levels and one complete JSON value. This is consumer integrity for local saved
evidence, not provider/source freshness or schema acceptance.

The real-loopback HTTP release profile reads the static source registry and
submits one fixed synthetic Kalshi/Polymarket observation bundle through the
Council and independent verification routes. Its consumer-owned contract
requires exact response schemas, all eight source rows unavailable, zero
provider requests, no raw observations in the Council receipt, fixed evidence
and receipt digests, and every action/release authority false. Mutating any of
those properties invalidates release evidence.

This profile proves local routing and deterministic handoff only. It performs
no provider freshness or schema probe and does not convert scheduled
development checks into a production feed cadence.

## Deterministic Council receipt verification

A successful `review_council_bundle` receipt includes a deterministic SHA-256
over the complete normalized observation set and the explicit review policy:
review time, freshness bound, resolution comparability, source independence,
revision review, correlated-exposure review and confidence. Normalized rows are
sorted before hashing so equivalent source sets remain order-stable. Changing
any evidence or policy input changes the reference. Raw observations are not
returned in the compact receipt.

`verify_council_receipt` and
`POST /api/research/derivatives/council/verify` reconstruct the complete
receipt from caller-supplied raw evidence and require exact equality. Altered,
extended or originally unvalidated receipts are rejected. Verification proves
only deterministic local reconstruction; it does not attest a provider,
source completeness, legal eligibility, performance or future outcomes and it
grants no Operator, order, wagering, funds, execution or release authority.

## Bounded offline replay admission

`review_replay_window` and `POST /api/research/derivatives/replay` accept only
caller-supplied raw observations. The API rejects a non-JSON, invalid,
duplicate-key or larger-than-2-MiB body while streaming, before JSON decoding
or any per-row review. Every row is revalidated at its recorded
ingestion time, the input must remain in monotonic availability order, exact
observations cannot repeat, and no observation may arrive after the declared
review clock. The training/evaluation boundary uses `ingested_at`, not
`quote_at`, so a late observation or revision cannot be backfilled into the
training window. Once a source and source-record ID has been accepted, a later
row for that identity cannot restart its revision history as `INITIAL`; that
sequence is rejected even when it crosses the split. The first admitted row for
every exact source and source-record identity must itself be `INITIAL`;
`CORRECTED` or `REVISED` without that admitted baseline is rejected even when
another observation check also fails. Both windows must contain accepted
records.

An accepted result exposes bounded counts, time bounds, source count and a
deterministic dataset digest. It does not return raw rows or compute returns,
probabilities, fills, rankings, strategy validation or performance. Provider
requests remain zero and all Operator, order, wagering, funds and release
authority remains false. The digest binds supplied normalized content but does
not attest a source, completeness, legal eligibility or future outcomes.

## Implemented boundary

`nexus.derivative_intelligence` validates caller-supplied, synthetic or
separately retained observations. It performs no HTTP, websocket, credential,
account, storage, order, wager or funds operation. Exact source and instrument
allowlists separate derivative quotes, aggregate derivative reports and event
contracts. The reviewer binds normalized identity, expiry, settlement-terms
digest, quote/ingestion/release times, aggregate-report as-of time, revision,
provenance and applicable volume, liquidity, spread, open interest, basis,
funding and volatility. Aggregate reports require
`report_as_of_at <= release_at <= quote_at <= ingested_at <= review time`;
quoted instruments forbid a report-as-of clock.

Stale/future clocks, crossed or wide markets, missing expiry/settlement terms,
invalid numeric values, illiquidity and type-incompatible fields fail closed.
Event-contract prices are always labelled noisy sentiment rather than
calibrated probabilities. Council comparison requires distinct sources,
matching settlement terms and explicit resolution, revision, independence,
confidence and correlated-exposure review. A passing Council result remains
research-only and cannot enable Operator, paper/live orders, wagering or funds.

The Research tab shows a compact unavailable-by-default registry. The status
button performs one local GET and no provider request or polling loop. Current,
stale and unavailable are evidence states; the initial build reports every
source unavailable because no adapter or retained provider observation exists.

## Provider discovery and availability decisions

The following official pages were inspected without account credentials or
paid access. URLs are provenance references, not permission to scrape or
redistribute data.

| Source | Official discovery | Decision in this build |
| --- | --- | --- |
| CFTC COT | https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm and its 2026 release schedule | Registry only. Release time and reporting-period time must stay separate; weekly publication can be holiday-delayed. |
| CFTC swaps | https://www.cftc.gov/MarketReports/SwapsReports/ReleaseSchedule/index.htm | Registry only. Weekly aggregate report has a material reporting lag and may be interrupted/revised. |
| Cboe options | https://www.cboe.com/us/options/market_statistics/market/ | Registry only. Public statistics can be delayed; volume does not establish a liquid executable contract. |
| CME futures | https://www.cmegroup.com/market-data.html | Registry only. Public access, delayed display and non-display/data-licensing terms require source-specific review before an adapter. |
| CME rate expectations | https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool.html | Registry only. The public tool is model-derived; the documented FedWatch API is paid, so it is not used. |
| Deribit | https://docs.deribit.com/ | Registry/schema only. Public documentation exposes derivative identity and market fields, but jurisdiction, venue, liquidation and rate-limit review remain open. |
| Kalshi | https://docs.kalshi.com/api-reference/events/get-multivariate-events | Registry/schema only. Public event records include bid/ask, volume, liquidity, open interest, expiry and rules; resolution comparability and eligibility remain independent blockers. |
| Polymarket | https://docs.polymarket.com/ | Registry only. Current discovery did not establish a reviewed adapter schema/terms bundle, so the source remains unavailable. |

No paid CME API, metered browser research, provider account or geographic
workaround was used. Future adapters must independently pin current official
documentation and terms, implement source-specific budgets/backoff, retain
quote time separately from ingestion time, use the implemented offline replay
admission boundary, and add source-specific rate-limit/failure fixtures before
a network path can be reviewed.

## Clean-room architecture reconnaissance

Only public architecture and license metadata were inspected; no upstream code
was copied and no dependency was added.

| Candidate revision | License observed | Selective concept / decision |
| --- | --- | --- |
| NautilusTrader `564dea0f164bc8498d634ac328267a5f23fbbd19` | LGPL-3.0 | Venue-order identity and reconciliation ordering reinforce explicit normalized identity. No dependency or copied implementation. |
| QuantConnect LEAN `58c3d0e53eae4e39b51afab36c58bba6a5fdd680` | Apache-2.0 | Brokerage-model rejection before unsupported time-in-force transport reinforces fail-closed source/instrument admission. No dependency. |
| Hummingbot `3351adad0a09f6a57a202219d3e52fe794672421` | Apache-2.0 | Connector separation and venue-specific normalization remain future design references. No dependency. |
| Temporal Python SDK `19b04a0ae10bfb45e9133ba542dd8244cac22739` | MIT | Idempotent append/offset concepts remain relevant if durable ingestion is later authorized. No runtime introduced. |
| Pydantic AI `0eb140ef99d834a2373469d070b99fc2fa52e393` | MIT | Structured handoff ideas remain reference-only; deterministic stdlib validation is sufficient here. |
| agency-agents `8ae6164602c95ca78828b148b9052460ee426885` | MIT | Pinned owner-reviewed revision remains an untrusted design reference. Evidence references and bounded escalation cannot authorize actions. |

The current slice adds no transitive dependencies, license notices or service
cost. If a later proposal imports or copies upstream implementation, it needs a
separate exact-revision dependency, security, compatibility and license review.
