# Terminal Admission Recovery Ordering Design

## Scope

Prevent an ambiguous provider POST review block from being cleared by a retained
terminal order snapshot whose supplied update time is earlier than the durable
checked submission-admission marker. Apply the same rule when replaying retained
recovery history.

This is a local evidence-integrity boundary only. It performs no provider I/O,
does not prove clock synchronization, broker acceptance, fills, funds, or
profitability, and grants no routing or release authority.

## Decision

Add one shared exact-ordering predicate for a request-journal row:

- If the row has no durable submission-admission marker, preserve legacy
  readability and return "not known to predate submission."
- If both a marker and snapshot exist, compare the snapshot's exact RFC3339
  nanosecond order value with the marker's exact decimal epoch seconds.
- Reject only a strictly earlier snapshot. Equality is admissible; it is not
  latency or synchronization proof.
- Invalid retained structures continue to fail through the existing journal and
  contract validators; the helper does not weaken their validation.

The active recovery path checks this predicate while the request writer is
excluded and before the POST-budget recovery transaction. A rejection therefore
preserves both journal bytes, the review latch, cooldown, attempt count, and
unknown-outcome history.

The read-only historical review excludes an impossible recovery from its exact
recovery count and reports the existing fixed
`POST_RECOVERY_REQUEST_HISTORY_DISAGREEMENT` reason. Public fixture output adds
only aggregate booleans; no order IDs, accounts, timestamps, or retained market
evidence are exposed.

## Compatibility and safety

- Timed journals fail closed on impossible evidence.
- Legacy untimed journals remain readable but receive no new timing credit.
- No automatic retry, resubmission, live action, money movement, or authority
  flag is introduced.
- UI behavior is unchanged; this batch adds no control or modifiable parameter.
