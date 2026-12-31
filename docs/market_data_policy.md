# Market data for offline and paper research

M2.1 review, 2026-12-28. This policy describes the source boundaries of the Operative prerelease. It grants no data license or trading authority. Use synthetic fixtures in CI and demonstrations. Keep genuine observations and derived reports private. Confirm current terms and the intended user, purpose and retention rights before collecting or reusing data. Leave uncertain uses disabled.

## Sources and permitted scope

| Source | Nexus scope | Exclusions and review |
| --- | --- | --- |
| Coinbase Exchange [ticker](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-ticker) and [candles](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles) | Personal or internal research where the [Market Data Terms](https://www.coinbase.com/legal/market_data) permit it. Public spot symbols are BTC-USD, ETH-USD and SOL-USD. The forward paper policy uses BTC-USD only. | The terms restrict third-party applications, redistribution of data and derived work, financial-product uses, and AI or automated-system development, validation and benchmarking. Require express written consent for restricted uses. Keep these data out of model training, agent memory and evaluation fixtures. |
| Kraken [spot REST ticker](https://docs.kraken.com/api-reference/market-data/get-ticker-information) | Provisional read-only comparison of XBTUSD, ETHUSD or SOLUSD with the corresponding Coinbase product. | The [API permission guidance](https://docs-legacy.kraken.com/api/docs/guides/global-intro/) calls for advance permission for non-personal commercial use of public data. No assumed redistribution, training or execution rights. |
| CFTC COT and swaps, Cboe options, CME futures and rate expectations, Deribit, Kalshi and Polymarket | The eight entries in `nexus/derivative_intelligence.py` describe supplied offline observations. Use synthetic records or inputs with documented rights for the particular use. | A catalog entry supplies no entitlement. No collection, execution or settlement authority follows from review. Check terms per source and instrument before adding an adapter. |

This is a review policy. The existing readers cannot establish the user's license. Source labels, a public URL and locally consistent hashes cannot establish permission, independent witnessing or authenticity.

## Clock domains

| Domain | Meaning and use |
| --- | --- |
| Event | Preserve the Coinbase ticker's timezone-aware `exchange_time` and convert to UTC for age and ordering. A snapshot has no separate event time for each side of the book. Kraken's adapter provides no exchange timestamp. Keep it unknown. A bar's `starts_at` is its UTC bucket start. The close cannot be available before start plus granularity. |
| Arrival | Transport completion is the earliest local opportunity to observe the response. The readers do not independently persist a wire-arrival time. Leave that field unknown when absent. Never infer one-way latency from the difference between unsynchronized clocks. |
| Receipt | `received_at` is local wall time in Unix seconds sampled by the adapter after retrieval. Cache hits preserve the original receipt. Fixture clocks and injected transports stay identified as supplied evidence. |
| Evaluation and publication | The paper runner checks exchange and receipt age against its local evaluation clock, with monotonic elapsed time guarding wall-clock continuity. Replay uses recorded `evaluated_at`. For supplied reports, separate the period described, quote, publication, ingestion and review. Use a revision only after both its release and local ingestion. Missing required availability evidence excludes the record from time-sensitive evaluation. |

## Acceptance and revisions

- `nexus/public_data.py` accepts ticker ages from −2 to 30 seconds at receipt. The paper runner separately requires receipt age from 0 to 2 seconds and exchange age from 0 to 10 seconds. Keep all provenance, spread, continuity, stop and account checks in force.
- A fresh exchange timestamp is consumed before price review. Duplicates and regressions cannot replace it. After more than 90 seconds without an accepted price, keep the first fresh observation ineligible. Require a second consecutive, strictly later observation in the same active session within 90 seconds and within 15% on each of bid, ask and last. Break the pair on rejection, missing data or restart. A pair restores ordinary checks only.
- Cross-venue comparison checks local receipt ages, capture skew, spreads and midpoint divergence. A second provider cannot convert an unknown event time into a verified timestamp or clear a paper veto.
- Use only closed bars. Coinbase can omit intervals with no ticks. Preserve the gap. The historical cache replaces changed content at the same product, granularity and start while incrementing `revision_count`. Exclude revised or corrupt rows from stable history. The hub deduplicates equivalent payloads and quarantines conflicting content. Never backdate a correction or count it as independent corroboration.
- Count only eligible adjacent public cycles in the same session within 10 seconds, clip to the review window and union overlaps. Skip both sides of missing or rejected observations. Injected observations earn zero public coverage. A coverage report cannot authorize a trial or release.

## M2.3 rolling public receipts

The owner selected rolling retention. The latest 20,000 observations across
products remain available in chronological_quotes.sqlite3. Under the same
SQLite write lock, each product keeps its last exchange timestamp, row ID,
receipt digest and expiry flag, with a checksum over all fields. The first
write upgrades the legacy database from the latest retained receipts before
pruning. It cannot reconstruct already lost observations. Back up the database
before upgrading and avoid mixing old and new writers.

An equal timestamp (including a price conflict) or earlier event returns
DUPLICATE_OR_OUT_OF_ORDER even after eviction or restart. HISTORY_EXPIRED
means at least one receipt for that product rolled out since migration.
A missing or inconsistent head blocks capture and reports TICK_INTEGRITY_ERROR
on inspection. Preserve the file and restore a known-good backup for review.
Local checksums detect damage, not deliberate rewriting. No archival guarantee,
gap filling, paper execution evidence or external authority is implied.

## Tick history in PORTAL

Research → Tick History reviews the last 100 stored samples for the selected
product without fetching another quote. The API response includes a `window`
summary. The review compares the exchange time to the server clock after the
read. RECENT includes ages through 30 seconds. STALE means older at review.
CLOCK_CONFLICT means a clock is ahead of the reviewer or cannot be checked.
EMPTY means no retained sample. REVIEW_REQUIRED withholds age and times on
integrity or ordering errors. A recent sample says nothing about continuity.

Capture time is sampled after retrieval. New payloads retain the adapter's
receipt time when supplied, including a cached receipt. Legacy receipts stay
unchanged. Only adjacent valid observations contribute to gap counts and the
longest interval. The default gap threshold is 60 seconds. Older retained rows
outside the query and expired history are separate conditions. No interval is
estimated through damaged data. Neither review nor a local checksum establishes
provider authenticity, independent witnessing or permission for orders.

### Checking a saved window before independent review

Opening Tick History uses a read-only SQLite snapshot. If there is no
database, the result is empty and no settings or quote directory is needed.
An unreadable database needs investigation. Preserve it before recovery.

The `provenance` section of the research ticks response counts valid rows
in the displayed window. Each new receipt includes its capture source in
the checksummed payload.

| Label | Meaning |
| --- | --- |
| Default reader | The caller used the built-in reader and clock. A cached observation can still appear here. |
| Supplied | The caller supplied a reader, a clock, or both. Keep these observations separate from genuine feed evidence. |
| Unknown origin | A legacy receipt carries no capture label. Leave the origin unknown. |

The longest receipt-to-capture interval includes local waiting and cache
time. Missing receipt times are counted separately. If either local clock
goes backwards between adjacent valid observations, PORTAL withholds the
age and shows a clock conflict even if the exchange timestamps increase.
A damaged row breaks the comparison. A later request or change of market
discards a pending display result. It does not cancel an already requested capture.

Back up the database before upgrading. Older clients that require the old
payload schema will reject new receipts. Use one writer version and restore
the pre-upgrade copy before rolling back. Keep all receipts and reports
private. Independent witnessing and source rights still require separate review.
