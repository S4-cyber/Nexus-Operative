# Durable Ordering Guards Design

## Intent

Close two offline acceptance gaps where a valid local event could be retained in
an impossible order: an emergency cut whose durable intent waits behind an
ordinary trading-control lock, and broker activity whose fill or order snapshot
predates the durable submission-admission marker.

## Goals

- Persist the independent emergency intent before acquiring the ordinary
  trading-control lock.
- Keep the SQLite emergency halt, paper-forward stop, and audit boundary
  serialized under the existing control lock.
- Reject retained fills and order snapshots earlier than an available exact
  submission-admission wall-clock marker.
- Propagate the broker ordering denial through the complete accepted-history
  composition and mandatory disposable release evidence.
- Preserve OFF defaults, bounded risk, account checks, reducing exits,
  fail-closed behavior, independent stop semantics, and every existing UI/help
  convention.

## Non-goals

- No broker or credential access, provider I/O, automatic retry, order route,
  funds movement, live trading, cloud deployment, or release approval.
- No timestamp inference for legacy request attempts that lack a durable
  submission-admission marker.
- No claim of physical-power-loss durability, broker source authenticity, or
  native Windows acceptance.

## Constraints

- The process-local cut remains latched before any durable work starts.
- Intent persistence failure must still run the SQLite halt and forward-stop
  cleanup before reporting an unconfirmed cut.
- A concurrent reset remains subordinate to the newer cut through the existing
  cut epoch/pending checks and interrupted-reset re-persistence path.
- Public results expose fixed reason codes and aggregate booleans only.

## Approaches

1. **Recommended: narrow ordering guards at the existing boundaries.** Move only
   emergency-intent persistence outside the ordinary lock, and preserve the
   already validated submission marker in the detached request review before
   comparing canonical UTC instants. This is the smallest behavior change and
   reuses existing journals and fixed result structures.
2. Add a second emergency-only lock and a new broker timing journal. This would
   expand synchronization and storage state without improving the two required
   proofs.
3. Treat both gaps as documentation-only external acceptance items. Rejected:
   both contradictions are deterministically testable offline and currently can
   produce misleading local evidence.

The owner authorized autonomous implementation and asked for the largest safe,
verified offline batch, so approach 1 is selected.

## Verification

- Red/green direct emergency-lock regression.
- Red/green direct request/activity timing regressions for fills and snapshots.
- Complete accepted-history composition regression and mandatory fixture flag.
- Focused emergency, broker, release, version, roadmap, and Windows workflow
  tests; then the complete regression suite, all required release profiles,
  saved-evidence verification, package build, artifact/secret scans, and exact-
  head hosted CI inspection.
