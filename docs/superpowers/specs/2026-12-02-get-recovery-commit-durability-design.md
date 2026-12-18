# GET Recovery Commit-Durability Design

## Problem

The provider-wide and account-scoped GET recovery wrappers deliberately cold
replay a committed recovery when the in-process acknowledgement is lost.  They
currently treat every exception from the recovery append as a possible lost
acknowledgement.  That includes the exact
`PAPER_PROVIDER_READ_BUDGET_COMMIT_DURABILITY_UNCERTAIN` and
`PAPER_READ_PACING_COMMIT_DURABILITY_UNCERTAIN` diagnostics raised when the
SQLite commit is visible but its durability barrier failed.

A readable page after a failed `fsync` is not proof that the recovery will
survive a power failure.  Publishing a successful cold-replay acknowledgement
in that state overstates durability and may clear an operator review block on
evidence that the storage layer explicitly declared uncertain.

## Decision

Both recovery wrappers must classify the two exact built-in durability
diagnostics as non-recoverable acknowledgement failures.  They must re-raise
the original exception immediately, before fingerprint capture, receipt reads,
or a success result.  The existing shared process-control classifier will own
the exact allowlist so the rule is consistent with POST recovery paths.

Ordinary opaque acknowledgement loss remains cold-replayable.  The classifier
uses exact built-in `ValueError` type and exact diagnostic equality, so
subclasses, lookalike messages, and unrelated storage errors cannot gain this
special treatment.  No retry, rollback, capacity reclaim, cooldown change, or
authority transition is introduced.

At the operator boundary, both CLIs must convert reviewed ordinary failures and
bare or native nested process-control signals to a fixed, content-free status-2
failure. This prevents `SystemExit(0)` from turning an internal recovery failure
into apparent command success. Unrelated `BaseException` values remain raised.

Saved pacing evidence for each recovery scope must be an exact built-in
dictionary whose keys equal its reviewed public schema. Extra fields, missing
fields, and dictionary subclasses are rejected before any per-field access.

## Verification

Regression tests inject a real main-file `fsync` failure during each recovery
append and require:

- the exact durability-uncertain diagnostic;
- zero recovery-receipt reads and therefore no successful acknowledgement;
- one attempted append at most, with no retry or rollback;
- the CLI's existing fixed failure output and exit status;
- fixed status 2 for zero/nonzero `SystemExit`, `KeyboardInterrupt`, and a
  native nested process-control group, while an unrelated base failure raises;
- exact-schema rejection for extra, missing, and subclassed saved components;
- unchanged successful cold replay for an ordinary lost acknowledgement.

The saved offline evidence will include the two exact fail-closed durability
checks.  All broker, genuine-market, live-order, money-movement, cloud,
Windows, installer, and release authority flags remain false.
