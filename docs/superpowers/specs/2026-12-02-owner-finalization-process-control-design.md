# Owner Finalization Process-Control Design

## Intent

Close the documented v0.340.437 secondary-fault gap where a provider POST
ownership-finalization error can replace an operator `KeyboardInterrupt`, a
`SystemExit` value, or a native nested process-control exception group.  The
operator signal must remain the exact observed object while the owner-file
failure remains available as chained diagnostic context.

## Goals

- Preserve the exact active process-control exception through provider-budget
  ownership finalization.
- Continue validating the exact owner marker and releasing every local claim
  and descriptor before any exception leaves the context.
- Keep an owner-integrity failure authoritative over an ordinary body error.
- Exercise the composed owner-corruption plus process-control case through the
  actual interruption and resolved-unknown recovery commands.
- Bind the composed treatment into mandatory synthetic release evidence.

## Non-goals and anti-goals

- No provider request, credential access, retry, request re-arm, capacity
  reclaim, live order, fund movement, cloud deployment, or release authority.
- No relaxation of owner-file, SQLite, request-journal, or final file-set
  checks.
- No broad rewrite of every context manager or exception boundary.
- No UI control or editable parameter.

## Constraints

- Python 3.10 must remain import-compatible; native exception-group evidence is
  conditional on Python 3.11+.
- Engagement and optional AI remain OFF by default. Existing limits, account
  checks, reducing exits, independent emergency stop, seven beginner tabs, and
  black/bright-purple bottom-right help remain unchanged.
- Fixed synthetic fixtures must publish no path, account, order, credential, or
  exception text.
- The exact roadmap estimate remains 38% weighted (displayed about 40%,
  30–45% low confidence) with 0/9 stages accepted.

## Approaches considered

1. **Patch interruption and recovery callers independently.** This keeps the
   ownership primitive unchanged but duplicates exception-precedence logic and
   leaves every other owner context exposed to the same masking bug.
2. **Make provider-budget ownership finalization process-control aware.** The
   context still validates and cleans up first, then preserves an active
   process-control object while chaining the secondary finalization error. This
   fixes the shared boundary with the smallest production change. **Selected.**
3. **Refactor all journal and file-set context managers around one universal
   finalizer.** This could cover more secondary-fault combinations, but it is a
   materially broader behavior change than the documented owner-file gap and
   would make review and Windows verification less bounded.

## Design

Add a Python-version-safe helper in `nexus/process_control.py` that accepts the
active exception and a completed finalization failure. If the active exception
contains process control, attach the finalization failure as its explicit cause
and return true; `__exit__` then returns false so the interpreter propagates the
same object and traceback without adding helper or finalizer frames. Otherwise
the helper returns false and `__exit__` raises the finalization failure,
preserving the existing fail-closed priority.

Update `_PostOwnership.__exit__` to collect owner validation, descriptor-close,
and process-claim-release failures without skipping cleanup. Call the helper
only when finalization failed; when finalization succeeds, return normally and
let Python propagate any active body exception unchanged.

Add direct ownership tests plus command-level interruption and recovery tests
that corrupt the owner marker at the same boundary that injects bare and nested
grouped process control. Tests must assert exact object identity, chained fixed
owner denial, conservative durable state, and continued ordinary-error
precedence.

Extend the interruption and recovery disposable reports with exact booleans for
the composed boundary. Thread those booleans through the uncertainty matrix,
release validator, negative mutation tests, saved evidence, and prerelease
version/roadmap records.

## Acceptance boundary

Success proves a bounded local synthetic exception-precedence and cleanup
boundary only. It is not broker/account/source acceptance, a genuine-market or
sustained trial, native Windows acceptance, cloud readiness, release approval,
trading permission, or a performance/profitability claim.
