# Per-fill retained fee-reference coverage design

## Intent

Close a local reconciliation false-pass: a retained order with multiple accepted
fills currently satisfies the known-fee reserve review when any one fill has a
referenced fee. The review must instead require every accepted fill in the
selected retained history to have at least one explicit fee reference before it
can compute a known-fee reserve path.

## Goals

- Reject a two-fill retained history when only one fill has a referenced fee.
- Keep multiple positive fee records for one fill valid and additive.
- Exercise a positive two-fill/two-reference fixture and a one-reference
  negative control in mandatory saved release evidence.
- Preserve the private, read-only, retrospective and non-authoritative scope.

## Non-goals and anti-goals

- Do not infer an absent fee as zero or claim fee-history completeness.
- Do not attest provider identity, execution-reference semantics, posting time,
  holds, settlement, spendable funds, or account reconciliation.
- Do not contact a provider, read credentials, mutate retained journals, retry a
  request, route an order, or change live/funding/release authority.
- Do not change the Portal, engagement defaults, limits, account checks,
  reducing exits, emergency-stop independence, accepted-stage denominator, or
  weighted progress estimate.

## Approaches considered

1. **Per-order coverage (current behavior).** Smallest implementation, but it
   lets an unreferenced execution hide behind another fill on the same order.
2. **Require exact fill-key coverage (selected).** Compare the set of fill IDs
   to the set of fee-reference keys after existing reference validation. This
   is deterministic, order-independent, and does not guess fee amounts.
3. **Require exactly one fee record per fill.** Rejected because a provider may
   retain multiple explicit fee obligations for one execution; the review must
   sum supplied records rather than invent cardinality.

## Design

`_reserve_path(records, opening)` keeps its existing normalized-record input.
After resolving every fee to its retained fill and order, it rejects unless
`set(fees_by_fill) == set(fills)`. The new error is
`PAPER_PROVIDER_POST_KNOWN_FEE_RESERVE_ACCEPTED_FILL_WITHOUT_REFERENCED_FEE`.
The existing per-order count remains reportable but is no longer the coverage
criterion.

The synthetic linked fixture retains two fills and two one-half-USD fee records,
preserving the existing total one-USD debit and closing balance. A separate
`partial_linked` fixture retains only the second fill's one-USD fee and must be
rejected. Public evidence adds the fixed boolean
`partial_fill_fee_history_rejected`; it publishes no identifiers, prices,
amounts, times, paths, or raw evidence.

## Verification and release truth

Observe the new negative test fail before production changes, then pass after
the exact-fill coverage check. Run affected provider/release tests, all 16
offline profiles, saved-evidence verification, complete split regression,
package/version/roadmap checks, package inspection, public-tree audit and
credential-pattern scans. Version remains pre-1.0 at `0.340.446`. Progress
remains 38% weighted (30–45%, low confidence) and 0/9 accepted stages.
