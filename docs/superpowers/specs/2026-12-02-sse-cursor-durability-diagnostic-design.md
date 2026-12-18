# SSE Cursor Durability Diagnostic Design

## Problem

`collect_and_checkpoint_due` currently catches the fixed
`ALPACA_ACTIVITY_SSE_CURSOR_STORE_COMMIT_DURABILITY_UNCERTAIN` fixed-text
built-in `ValueError` raised after a cursor SQLite commit whose explicit
main-file flush failed.
The coordinator then samples the outcome clock, replays the cursor binding,
and reports the less precise reconnect-budget
`CHECKPOINT_ACKNOWLEDGEMENT_LOST` diagnostic. That collapses a known durability
failure into an ordinary lost acknowledgement and performs post-failure reads
that cannot prove the failed flush durable.

## Decision

After the coordinator's existing cursor/budget pathname-binding checks, detect
only the exact cursor-store commit-durability error type whose text is the
fixed diagnostic. Re-raise that original exception immediately, before
sampling the outcome clock, inspecting/replaying the cursor, or finishing the
reconnect budget.

All other exceptions retain the existing behavior. In particular, an opaque
exception raised after a successfully flushed cursor commit still becomes the
fixed reconnect-budget `CHECKPOINT_ACKNOWLEDGEMENT_LOST` diagnostic and remains
eligible for explicit no-network checkpoint reconciliation.

## Retained State and Safety

- One explicitly injected paper-data GET and one cursor checkpoint attempt may
  already have occurred.
- The committed cursor bytes may be visible through the SQLite page cache, but
  this change does not describe them as durable or reconciled.
- The reconnect reservation remains pending with attempt count one and no
  result outcome. No retry, repair, replay, re-arm, budget finish, or second GET
  is performed.
- Existing OFF-by-default permissions, emergency-stop checks, credential
  checks, account binding, limits, and all financial-authority denials remain
  unchanged.
- No UI control or modifiable parameter is added.

## Evidence

A regression injects a real `os.fsync` failure only for the exact cursor main
file. It proves the exact cursor diagnostic escapes, the outcome clock and
checkpoint-binding replay are not called, the budget is not finished, exactly
one injected GET occurred, and the pending split state remains bounded.

The disposable reconnect-budget fixture publishes a new exact boolean for this
invariant. Release-trial and paper-transport uncertainty-matrix schemas require
that boolean, so saved evidence becomes stale until regenerated for the new
source and version.

## Non-goals

- No automatic recovery or retry of a durability-uncertain cursor.
- No assertion of physical power-loss durability.
- No change to explicit `reconcile_pending_checkpoint` behavior.
- No broker acceptance, live trading, funding, cloud, or release approval.
