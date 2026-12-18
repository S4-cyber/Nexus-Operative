# Replaced-owner interruption process-control groups

## Intent

Preserve operator process control and explicit durability denial through the
paper POST reservation/recovery/interruption lost-acknowledgement boundaries. A
`KeyboardInterrupt` or `SystemExit`, either bare or nested in a native Python
3.11+ `BaseExceptionGroup`, must remain the original observable object instead
of being converted into an ordinary durable-state failure. The CLI must still
return its fixed nonzero failure without exposing exception detail.

## Goals

- Detect process-control leaves iteratively, including nesting deeper than the
  interpreter recursion limit.
- Preserve the original object before/after the irreversible interruption
  append and during either cold receipt read.
- Retain exact cold acknowledgement replay for ordinary `ExceptionGroup`
  failures after a committed append.
- Never reinterpret a fixed `*_COMMIT_DURABILITY_UNCERTAIN` result as an
  opaque acknowledgement loss. Before POST it must stop with zero provider
  writes; recovery/interruption must report the fixed durability denial.
- Keep Python 3.10 import-compatible without exception-group syntax.
- Bind the behavior into the mandatory synthetic interruption fixture,
  uncertainty matrix, and release-evidence verifier.

## Non-goals and anti-goals

- No provider request, credential access, broker acceptance, automatic retry,
  owner repair, budget re-arm, capacity reclaim, routing, funding, live,
  cloud, or release authority.
- No UI button or modifiable parameter.
- No inference of sustained-trial realism or profitability from injected
  failure evidence.
- Never treat an agent or fixture verdict as authority for a real action.

## Constraints

- Engagement and every external authority remain OFF by default and fail
  closed.
- The original interruption remains permanent and review-required after a
  committed append.
- Output stays content-free and private; exception text is never published.
- Versions remain below 1.0 and the 0/9 accepted-stage denominator is fixed.

## Approaches considered

1. **Shared iterative classifier (selected).** Move the already-reviewed
   classifier into a small Python-3.10-safe internal module and use it from
   both recovery and interruption. This prevents the two adjacent durability
   boundaries from drifting while preserving the proven recovery behavior.
2. **Duplicate the classifier in interruption.** Smaller immediate diff, but
   leaves two security-sensitive implementations that can diverge.
3. **Rely on ordinary `Exception` classification.** Insufficient because the
   interruption boundary intentionally catches every `BaseException` and the
   CLI can otherwise allow a nested or zero-code exit to escape incorrectly.

## Behavior

The write and receipt recovery catches first re-raise bare process-control
signals. For any other `BaseException`, the iterative classifier walks native
group members without recursion; a matching group is re-raised unchanged.
Ordinary opaque errors remain private lost-acknowledgement candidates and
continue through exact cold receipt proof. Fixed commit-durability uncertainty
codes are not opaque: they are re-raised before cold proof can grant progress.
The CLI maps supported ordinary failures and
any process-control-containing object to
`PAPER_PROVIDER_POST_INTERRUPTION_FAILED` with status 2.

The synthetic fixture records native group support, write-group preservation,
receipt-group preservation, and a fail-closed boundary-safe result. Python
3.10 records unsupported group-specific fields as false while the boundary
check remains true.

## Acceptance

- Red tests demonstrate current swallowing of bare/grouped process control and
  the zero-code CLI escape.
- Green tests preserve object identity at every boundary and keep ordinary
  grouped lost acknowledgements replayable.
- Exact release fixture schemas reject mutation of the new fields.
- Full regression, release profiles, saved-evidence verification, packaging,
  roadmap equality, browser/controller checks, and secret scans are observed
  on the final tree before publication.
