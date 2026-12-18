# Cold emergency-halt independence design

## Intent

Close a cold-start safety regression: the standalone emergency command can
durably halt the order journal without reading the linked portfolio, but a
fresh Portal currently performs full order/portfolio recovery before it will
recognize that same halt. A corrupt or exclusively locked portfolio therefore
downgrades an exact journal halt to `UNCONFIRMED` and can delay startup by the
SQLite busy timeout.

## Goals

- Recognize an exact durable order-journal halt before inspecting the linked
  portfolio during Portal startup.
- Preserve the existing fail-closed result when the journal is absent,
  unreadable, unsafe, or reports no halt and full reconciliation is unavailable.
- Exercise real fresh-process positive and negative controls in mandatory saved
  recovery evidence without publishing paths, order data, amounts, or errors.
- Keep startup read-only and prevent repair, reset, retry, automatic engagement,
  provider access, or authority changes.

## Non-goals and anti-goals

- Do not treat a halt as portfolio integrity, reconciliation, account, broker,
  funds, market, native-Windows, cloud, or release acceptance.
- Do not report `CLEAR` from the journal-only replay. A clear journal remains
  subject to the existing full portfolio-coupled recovery check.
- Do not change emergency reset semantics, durable mutation, UI controls,
  engagement defaults, risk limits, account checks, exits, accepted-stage
  denominator, or progress estimate.

## Approaches considered

1. **Always perform full recovery (current behavior).** Conservatively checks
   accounting, but incorrectly couples recognition of a committed safety latch
   to a separate database that the halt itself deliberately does not require.
2. **Trust journal-only recovery for both HALTED and CLEAR.** Fast, but unsafe:
   it could report CLEAR while linked accounting is corrupt or unavailable.
3. **One guarded journal replay with conditional linked reconciliation
   (selected).** An exact journal halt is sufficient to keep the application
   stopped. A non-halted result reconciles its linked portfolio while the same
   read-only journal connection and leaf-identity guard remain active; denial,
   disagreement or identity drift remains `UNCONFIRMED` and fail closed.

## Design

`nexus.app._recover_emergency_cut()` first retains the independent emergency
intent check and order-leaf identity checks. For an existing order journal it
calls `startup_recovery_report()` with the exact leaf identity sampled before
the call. The read-only connection guard must match that supplied identity
before replay, capture a bounded hash from that inode, close the descriptor
before SQLite acquires locks, and require the opened read transaction's
serialized database image to match before replay. If that replay is halted,
it returns immediately without opening the portfolio. Otherwise it verifies the
linked portfolio against that same replay before returning. This removes both
the replacement window between separate replays and the boundary window before
the inner connection opens. Non-regular paths are rejected before a nonblocking
open, and a runtime without SQLite serialization fails closed. Any value, OS, or SQLite failure still returns
`(True, False)` and signals the runner.

The disposable recovery fixture creates two isolated synthetic roots. The
positive root commits an order-journal halt, corrupts the linked portfolio, and
requires a fresh Portal process to report `VERIFIED` while leaving every file
byte-identical. The negative root has linked accounting but no committed halt,
then corrupts the portfolio; the fresh Portal must report `UNCONFIRMED`, remain
halted, and also leave every file unchanged. Public evidence exposes only fixed
booleans and authority flags.

## Verification and release truth

Observe the positive cold-start regression fail before production changes,
then pass after the journal-first branch. Run focused emergency/recovery tests,
all required offline profiles, independent saved-evidence verification,
complete regression shards, packaging checks, public-tree audit and available
credential/security scans. Version remains pre-1.0 at `0.340.447`. Progress
remains 38% weighted (30–45%, low confidence) and 0/9 accepted stages.
