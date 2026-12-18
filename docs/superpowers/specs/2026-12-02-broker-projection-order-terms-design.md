# Broker Projection Order-Term Consistency Design

## Intent

The disconnected fee projection currently checks aggregate execution quantity
and weighted average against an order snapshot, but it can accept internally
contradictory supplied evidence: a `filled` snapshot below requested quantity,
a `partially_filled` snapshot at requested quantity, or one execution beyond
the order limit when another execution hides it in a compliant average. This
can overstate local evidence consistency even though the projection grants no
broker or routing authority.

## Decision

Direct fee-projection admission requires the normalized `requested_quantity`
and `limit_price` terms already emitted by the paper-order contract. The shared
REST activity normalizer must retain its explicit legacy replay mode: older
snapshots without either term remain readable but cannot enter the strict fee
projection as locally consistent evidence. At the strict record boundary,
cumulative fill may not exceed requested quantity, `filled` requires
exact requested quantity, `partially_filled` requires a strict positive
remainder, and a nonzero average must respect the side-specific limit.

During reconciliation, every linked execution must independently respect the
order limit. A violating execution is not admitted into balances, notional, or
fee coverage and adds the fixed review reason
`EXECUTION_LIMIT_PRICE_DISAGREEMENT`. Missing order terms and snapshot
quantity/status contradictions fail closed as malformed supplied evidence.

## Constraints

- No provider, credential, account, network, order, funds, ledger, or cloud IO.
- No retry, inferred execution, synthetic correction, or authority transition.
- Preserve exact built-in container, identifier, number, timestamp, cap, and
  duplicate-conflict boundaries.
- Preserve v0.340.406 legacy missing-term snapshot replay readability while
  preventing that compatibility path from weakening direct projection.
- Preserve all OFF-by-default permissions, risk limits, exits, the independent
  emergency stop, seven tabs, and existing hover-help conventions.
- This is supplied-data consistency only, not broker, market, performance,
  funding, Windows, release, or trading acceptance.

## Approaches considered

1. **Strict normalized terms (selected):** require both order terms and enforce
   snapshot plus per-execution consistency. This matches the existing Alpaca
   normalization contract and fails closed when evidence is incomplete.
2. Add review reasons only when optional terms happen to exist. This preserves
   older partial inputs but can still call evidence consistent when the exact
   terms needed for the checks are absent.
3. Trust the aggregate weighted average. Rejected because offsetting execution
   prices can hide an individual limit violation.

## Verification

Red/green tests cover missing terms, cumulative overfill, filled below request,
partial at request, side-specific average violations, and side-specific
individual execution limit violations hidden by a compliant average. Existing
fixture, cash-path, retained-balance, release-evidence and full split suites
must remain green.
