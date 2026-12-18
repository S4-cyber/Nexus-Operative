# Recovery process-control groups design

## Intent

The resolved-unknown paper POST recovery must never reinterpret operator or
runtime process control as ordinary durable-state uncertainty.  v0.340.434
protects bare `KeyboardInterrupt` and `SystemExit`, but Python 3.11+
`BaseExceptionGroup` instances can nest either signal and currently fall into
the broad lost-acknowledgement recovery catches.

## Constraints

- Preserve Python 3.10 import and runtime compatibility; exception groups do
  not exist there.
- Detect process control iteratively through nested `BaseExceptionGroup`
  leaves without inspecting or publishing exception text.
- Re-raise the original group at both broad recovery boundaries, before and
  after the durable append, including either cold receipt read.
- At the command-line boundary, convert a process-control-bearing group to the
  same fixed nonzero failure used for bare process control.
- Continue treating ordinary `ExceptionGroup` failures as ordinary uncertain
  acknowledgements, so exact cold durable replay still decides success.
- Add mandatory disposable release evidence on Python 3.11+ without provider,
  credential, account or funds access.
- Add no dependency and no UI control.  Engagement, limits, account checks,
  reducing exits, fail-closed behavior and the independent emergency stop are
  unchanged and remain OFF by default where applicable.

## Approach

Use one private iterative predicate in `paper_provider_post_recovery.py`.  It
recognizes bare `KeyboardInterrupt`/`SystemExit`, then conditionally recognizes
the built-in `BaseExceptionGroup` through `builtins` so Python 3.10 never
resolves a missing global.  Both broad catches call the predicate and re-raise
the original object when any nested leaf is process control.  The CLI catches
`BaseException` once, maps only the existing ordinary allowlist or a positive
predicate result to the fixed failure, and re-raises every other base
exception.

The disposable fixture exercises mixed, nested groups after the durable write
and during both receipt reads.  On Python 3.10 it reports group support as
false and the group-preservation field as not applicable; on Python 3.11+ the
release validator requires both support and preservation.  Saved release
evidence is generated on the supported 3.11+ acceptance runtime.

## Rejected approaches

- Catch every `BaseExceptionGroup` as process control: this would disable the
  existing exact cold-replay path for ordinary grouped storage failures.
- Use `except*`: it is a Python 3.11 syntax feature and would break the
  declared Python 3.10 floor.
- Add the `exceptiongroup` backport: no dependency is needed because Python
  3.10 cannot originate native grouped base exceptions through this boundary.

## Acceptance

Direct tests must observe the exact original nested group before commit, after
commit and from each cold receipt call; ordinary grouped exceptions must still
cold-replay the durable result; CLI output must remain exactly
`PAPER_PROVIDER_POST_RECOVERY_FAILED` with status 2; mandatory saved evidence
must reject a false group-preservation claim.  All authority flags remain
false, and roadmap acceptance remains 0/9.
