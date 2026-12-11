# v0.340.496 read-control callback failure boundary

## Scope

Close two fail-closed privacy gaps in the already bounded paper GET path: wall
or elapsed clock callback exceptions, and the final original-ID recovery
credential callback exception. Preserve all existing invalid-value diagnostics,
durable uncertainty, process-control observability and OFF-by-default authority.

## Test-first implementation

1. Reproduce ordinary and callback-originated inspection exceptions for both
   clocks before network I/O and after a full activity page closes.
2. Require one fixed clock diagnostic with no private text, cause or context;
   prove lock release, closed responses and no continuation GET.
3. Reproduce both exception classes from recovery's credential callback after
   the bounded provider observations; require a fixed diagnostic, pending
   lookup and no committed snapshot.
4. Preserve `KeyboardInterrupt` and `SystemExit` across both boundaries.
5. Extend the exact transport uncertainty fixture across both clocks and both
   exception classes, retaining account/provider reservations, matching cold
   replay and provider-silent retry denial.
6. Require the new treatment from the independent release consumer, synchronize
   version/roadmap/evidence, and run complete release validation.

## Non-goals

No provider or account access, credential storage, order operation, retry,
funds movement, event-market action, cloud resource, dependency, UI control or
live authority. No progress, performance, profitability or acceptance claim.
