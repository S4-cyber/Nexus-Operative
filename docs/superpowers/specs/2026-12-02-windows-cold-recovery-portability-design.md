# Windows Cold-Recovery Portability Design

## Intent

Restore exact-head Windows regression and release-evidence execution for the
v0.340.448 cold-start observation controls without weakening the controls or
rerunning the known failure unchanged.

## Goals

- Close the disposable WAL fixture connection deterministically before its
  directory can be reviewed or deleted.
- Keep the final-leaf publication test meaningful on Windows, where the OS
  denies replacement of an open SQLite file.
- Preserve two matching observations, sidecar/WAL rejection, independent
  stable HALT, reconciled CLEAR, OFF-by-default permissions, and fail-closed
  publication.

## Non-goals and anti-goals

- Do not relax startup journal-mode, sidecar, identity, content, or portfolio
  checks.
- Do not add retries, ignore cleanup failures, or make temporary directories
  persistent.
- Do not alter Portal controls, broker connectivity, funding, live, cloud, or
  release authority.

## Approaches considered

1. **Explicitly close the real SQLite fixture and inject the equivalent late
   identity denial on Windows (selected).** This follows existing repository
   patterns, preserves native POSIX replacement coverage, and tests the same
   fail-closed application outcome on Windows.
2. Skip the affected Windows tests. Rejected because it removes the platform
   evidence required by the release workflow.
3. Copy the database or add cleanup retries. Rejected because it hides the
   leaked resource or changes the race being tested.

## Design

`_cold_observation_crossings` will own its WAL connection with both a closing
scope and SQLite transaction scope. A deterministic regression captures the
real connection used for the WAL fixture and proves it is unusable after the
trial returns.

The final-image publication test will retain real pathname replacement on
platforms that permit replacing an open SQLite file. On Windows it will inject
the same `ORDER_HISTORY_CHANGED` result at the final image boundary, following
the repository's established Windows identity-failure test pattern. Both paths
must leave the application halted and unconfirmed before publication.

The increment will be versioned below 1.0, regenerate saved evidence, run the
complete local suite and package/security checks, then publish only with an
exact-head non-force lease. Hosted Windows CI remains required evidence.

## Constraints

- Progress remains 38% weighted, 30–45% low-confidence, with 0/9 accepted
  stages unless independent acceptance evidence changes.
- No retained market/account data or credentials enter the repository.
- No real trading, funds movement, paid provisioning, cloud deployment, or
  release approval is authorized.
