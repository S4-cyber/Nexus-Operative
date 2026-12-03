# Missing Order-History Cold Admission Design

## Intent

Prevent cold startup from publishing a clear emergency-cut state when the
primary order journal is absent but retained SQLite sidecars, an unfinished
rotation marker, or a newly appeared journal make that absence ambiguous.

## Verified defect

`DurableOrderGateway.startup_recovery_report()` currently samples the
emergency intent twice when the primary journal is missing, but it does not
sample the rotation marker or SQLite sidecars and does not re-sample the
primary leaf after the second intent read. Production code therefore returned
`journal_present=False`, `commands=0`, and `halted=False` for each retained
`-journal`, `-wal`, `-shm`, and `nexus-order-rotation.intent` fixture. A journal
can also appear during the final intent read and cross the published decision.

## Goals

- Preserve a genuine first launch when the root is stable and the primary
  journal, all SQLite sidecars, the rotation marker, and emergency intent are
  consistently absent.
- Reject ambiguous missing-history observations without creating, repairing,
  truncating, deleting, or otherwise changing any retained file.
- Re-sample the missing primary leaf around the final emergency-intent read so
  a late journal cannot be described as absent.
- Make the application request the independent runner cut and report an
  unconfirmed emergency-cut state for every rejected observation.
- Add the new missing-history boundary to mandatory saved release evidence.

## Non-goals and anti-goals

- Do not infer a flat account, settled broker state, or absence of external
  positions from missing local history.
- Do not initialize a journal, clear a rotation marker, remove sidecars, or
  perform automatic recovery.
- Do not grant broker, live-order, funding, cloud, release, or trading
  authority.
- Do not change Portal controls or add user-modifiable parameters.

## Approaches considered

1. **Exact missing-leaf admission fence (selected).** Reuse the existing root,
   rotation, and sidecar validators, require the primary leaf to remain absent
   before and after the second intent read, and publish only after the final
   sample. This is small, read-only, and preserves established error handling.
2. Treat a sidecar or rotation marker as a valid journal and replay it.
   Rejected because neither is independently authoritative and doing so would
   introduce repair semantics.
3. Rely on the application's two outer startup observations. Rejected because
   both observations currently repeat the same incomplete predicate and can
   agree on a false clear result.

## Design

Add a private durable-order helper that validates one stable absent-history
sample. It will require the storage-root identity to remain current, reject an
unfinished rotation, reject all supported SQLite sidecars, require `lstat()`
of the primary journal to return `FileNotFoundError`, and require the root
identity to remain current again. Any other primary-leaf result becomes
`ORDER_HISTORY_CHANGED`; existing marker and sidecar errors remain unchanged.

The missing-journal branch will call this helper immediately after its first
missing-leaf observation and again after the second emergency-intent read.
The second call occurs before binding comparison and publication. A stable
first launch therefore remains clear, while retained artifacts and a journal
that appears during the intent sample become fail-closed errors.

Regression coverage will prove each sidecar and the rotation marker are
preserved byte-for-byte, no primary journal is created, a late real journal is
rejected, and the application requests the independent cut. The disposable
cold-halt evidence fixture will exercise all missing-history artifacts and
publish one new mandatory boolean without exposing private paths or bytes.

## Release and safety constraints

- Version remains below 1.0 and becomes `0.340.451` only after green tests and
  synchronized evidence.
- Progress remains 38% weighted, 30–45% low-confidence, with 0/9 accepted
  stages unless independent acceptance evidence changes.
- Engagement permissions remain OFF by default; limits, account checks,
  reducing exits, and independent emergency-stop behavior remain unchanged.
- No private keys, account data, or retained market evidence enter the public
  repository.
- Publish only through an exact-head non-force lease after the active
  v0.340.450 hosted run completes and the complete v0.340.451 profile passes.
