# Trial Readiness Halt Consistency Design

## Intent

Prevent the read-only sustained-paper readiness diagnostic from publishing
capacity derived from an internally inconsistent durable-order recovery
snapshot.  The diagnostic must bind the journal's authoritative halted state
to the capacity report's new-intent and lifecycle-intake booleans before it
can report immediate or requested-window room.

## Goals

- Require exact booleans for `halted`, `new_intents_allowed`, and
  `lifecycle_intake_allowed`.
- Require both capacity booleans to equal the values implied by halted state,
  ordinary command room, and ordinary intent room.
- Fail closed with the existing privacy-safe
  `TRIAL_READINESS_ORDER_CAPACITY_INVALID` boundary.
- Keep the diagnostic read-only and preserve every OFF-by-default authority.

## Non-goals

- Do not change order-journal admission, paper-runner behavior, trading
  permissions, trial acceptance, or emergency-stop implementation.
- Do not add a UI control, provider call, credential path, dependency, or
  production feed.
- Do not promote the 72-hour/95% diagnostic to accepted evidence.

## Approaches

1. Trust `DurableOrderGateway.recovery_report()` because its current producer
   is consistent.  Rejected: a cross-component release diagnostic should not
   silently accept a future producer regression or malformed injected report.
2. Recompute the two public capacity booleans from the already reported
   primitive counts and authoritative halted state, then reject disagreement.
   Selected: small, deterministic, provider-silent, and aligned with the
   existing exact-schema capacity checks.
3. Remove the injectable gateway parameter.  Rejected: it would reduce test
   isolation without strengthening the production boundary.

## Constraints

- Tests must demonstrate the current false acceptance before implementation.
- Process-control exceptions retain exact identity.
- Application, package, installer, roadmap, and saved evidence remain version
  synchronized below 1.0.
- The read-only roadmap baseline remains 38% exact weighted, roughly 40% with
  30–45% uncertainty, and 0/9 accepted stages.
