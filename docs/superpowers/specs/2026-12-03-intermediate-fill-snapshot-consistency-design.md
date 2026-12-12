# Intermediate fill snapshot consistency

## Intent

Prevent a correct terminal order average from concealing an earlier retained
snapshot whose cumulative average contradicts the explicit fills retained up
to that same quantity boundary. This is read-only local evidence hardening for
M4/M8; it does not attest source coverage or authorize routing.

## Constraints

- Compare a snapshot only when retained fills form an exact zero-origin,
  contiguous cumulative chain ending at its reported filled quantity.
- Do not infer a missing historical prefix, execution price, event order, fee,
  or broker state.
- Preserve existing equal-time, quantity-regression, terminal-revision and
  normalizer diagnostic precedence.
- A proven contradiction blocks merged normalization and downstream
  request/activity agreement without writing either journal.
- Keep every broker, funds, live, retry and release authority false. No UI or
  dependency changes.

## Approaches

1. Check only the terminal snapshot in the existing normalizer. Rejected: this
   is the defect; an offsetting later fill can make the terminal average agree.
2. Compare every snapshot at an exact explicit cumulative-fill boundary.
   Selected: it proves only what retained fills actually establish and remains
   deterministic across receipt arrival order.
3. Derive a missing prefix from a snapshot average. Rejected: that invents
   execution evidence and could create false acceptance.

## Result

For each unambiguous order timeline, build the explicit fill chain once. At
each snapshot whose positive filled quantity is reached by a complete
zero-origin prefix, compare exact prefix notional with snapshot quantity times
reported average. Add the fixed public reason
`SNAPSHOT_CUMULATIVE_FILL_AVERAGE_DISAGREEMENT`, identify the order as a
snapshot revision, and withhold normalization on mismatch. Snapshots without a
proven boundary remain reviewable under existing coverage limitations and are
not called contradictory.

The disposable release fixture must include a contradictory intermediate
snapshot followed by a correct terminal snapshot, require rejection through
both the activity review and original-request agreement, and preserve all
journal bytes.
