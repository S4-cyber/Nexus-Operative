# Intermediate Fill Chronology Design

## Intent

Prevent a correct terminal broker order snapshot from hiding an earlier
intermediate snapshot whose reported cumulative quantity is impossible relative
to the retained explicit fill times. This is private supplied-history
consistency evidence for M4/M8, not broker, source, coverage, fee, hold, funds,
routing or release acceptance.

## Goals

- Reject an exact-prefix snapshot when a fill inside that claimed prefix is
  strictly later than the snapshot.
- Reject an exact-prefix snapshot when the next greater cumulative fill is
  strictly earlier than the snapshot.
- Keep equal fill/snapshot instants admissible because retained timestamps do
  not establish an order within an equal instant.
- Withhold merged normalization and downstream original-request agreement on a
  proven chronology contradiction.
- Expose only one fixed aggregate reason and fixture boolean; never expose
  order identities, quantities, prices or timestamps.
- Preserve both journals byte-for-byte and every false authority field.

## Non-goals and anti-goals

- Do not infer missing fills, cumulative boundaries, coverage or source truth.
- Do not reject a snapshot whose quantity has no exact zero-origin explicit
  fill prefix.
- Do not change provider I/O, retry, credentials, accounts, permissions,
  limits, emergency stop behavior or UI.
- Do not treat equality as proof of order or acceptance.
- Do not increase the 38% weighted estimate or the 0/9 accepted-stage count.

## Approaches considered

1. **Exact-prefix chronology fence (selected).** Reuse the already normalized,
   bounded fills for an order. Only after proving the same zero-origin exact
   cumulative boundary used by the notional check, require all prefix fills to
   occur no later than the snapshot and the first greater cumulative fill to
   occur no earlier. This closes the reproduced hole without inventing a
   prefix.
2. **Reject every snapshot/fill time disagreement.** Simpler but unsafe:
   missing or non-prefix retained history would become invented coverage.
3. **Check only the selected terminal snapshot.** Smaller, but a valid terminal
   snapshot is precisely what currently masks the contradictory intermediate
   snapshot.

## Design

The retained activity reviewer builds one cumulative-quantity-ordered fill
timeline per order. A helper first proves a unique, contiguous zero-origin
prefix ending at the snapshot's exact quantity. If no exact prefix exists,
chronology remains unevaluated for that snapshot. For an exact prefix:

- any prefix fill with `occurred_at > updated_at` is contradictory;
- the first greater cumulative fill with `occurred_at < updated_at` is
  contradictory;
- equality on either boundary remains admissible.

A contradiction adds
`SNAPSHOT_CUMULATIVE_FILL_TIME_DISAGREEMENT`, marks that order revised and
prevents normalization. The existing request/activity composition propagates
that fixed blocker and remains read-only. Its policy identity advances from
`nexus.request-activity-review.v3` to `v4` so parent receipts cannot reuse
the old semantic identity for the same journal heads.

Both disposable fixtures gain
`intermediate_snapshot_fill_time_rejected=True`. The release trial validator
already requires the exact fixture-key sets and every declared check to be
true, so the new field becomes mandatory without adding a second validation
path.

## Verification

Tests cover strict underclaim, strict overclaim, equal-time admission,
non-prefix preservation, duplicate-boundary preservation, downstream blocker
propagation, policy v4 identity, fixture mutation denial, byte-stable journals,
full regression, all release profiles, saved-evidence verification, packaging
version sync and repository-secret/artifact audits.
