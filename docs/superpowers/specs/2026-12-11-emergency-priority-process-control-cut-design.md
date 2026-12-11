# Emergency Priority Process-Control Cut Design

## Intent

Prevent a process-control signal raised by the standalone emergency command's
best-effort priority request from escaping before either independent local stop
barrier is attempted. The emergency intent latch and durable order halt must
run before the exact signal is returned to the CLI boundary.

## Goals

- Preserve the existing priority-before-storage ordering.
- Defer an exact `KeyboardInterrupt`, `SystemExit`, or process-control exception
  group only long enough to run the existing latch/halt/final-latch sequence.
- Re-raise the identical signal object after the cut sequence, so the CLI keeps
  its fixed nonzero failure boundary without treating the priority request as a
  successful command.
- Bind the treatment into saved release evidence using disposable local state.

## Non-goals

- Do not swallow process control, retry the priority request, or grant priority
  confirmation from a failed request.
- Do not change reset behavior, provider access, trading permissions, funding,
  live orders, cloud deployment, or release authority.
- Do not add a UI control, modifiable parameter, dependency, or production
  feed.

## Approaches

1. Move the priority request after the intent latch. Rejected: this breaks the
   existing security contract that a new data root is not created before the
   optional priority request.
2. Convert priority-originated process control into an ordinary fallback and
   return a normal result. Rejected: it hides an operator/runtime signal and
   changes CLI semantics.
3. Capture only process-control signals, use the existing conservative priority
   fallback, execute the existing cut sequence, and re-raise the exact object.
   Selected: it preserves ordering, signal identity, privacy-safe CLI output,
   and both independent stop attempts.

## Constraints

- Tests must observe the current missing latch/halt before implementation.
- Unrelated `BaseException` subclasses must still propagate before storage.
- Saved evidence must use disposable local storage and retain no account or
  market data.
- Application, package, installer, roadmap, and evidence versions remain
  synchronized below 1.0.
- The read-only roadmap baseline remains 38% exact weighted, roughly 40% with
  30–45% uncertainty, and 0/9 accepted stages.
