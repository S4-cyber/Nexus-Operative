# Windows Cold-Recovery Portability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the v0.340.448 cold-start recovery evidence deterministic on Windows without weakening fail-closed admission.

**Architecture:** Explicitly close the real WAL fixture connection and use the repository's established native-vs-injected identity-failure test pattern for an open SQLite file. Keep production admission unchanged except for fixture resource ownership.

**Tech Stack:** Python 3.11, sqlite3, pytest, GitHub Actions Windows runners.

**Spec:** `docs/superpowers/specs/2026-12-02-windows-cold-recovery-portability-design.md`

## Global Constraints

- Keep engagement and optional AI OFF by default.
- Preserve limits, account checks, reducing exits, fail-closed behavior, and independent emergency-stop authority.
- Do not add dependencies, provider access, credentials, funds movement, live trading, cloud deployment, or release authority.
- Keep the version below 1.0 and progress at 38% weighted with 0/9 accepted stages unless independent evidence changes.
- Publish only through an exact-head non-force lease after complete verification.

## Review Focus

- A returned disposable crossing trial must leave no open SQLite connection.
- Windows open-file replacement denial must still prove fail-closed publication.
- POSIX must retain the real final-leaf replacement race.
- WAL mode and SQLite sidecars must remain rejected.
- Cleanup failures must remain visible rather than being ignored or retried.

---

### Task 1: Close the Windows WAL fixture and retain portable leaf-race evidence

**Files:**
- Modify: `nexus/recovery_drill.py`
- Modify: `tests/test_recovery_drill.py`
- Modify: `tests/test_emergency_intent.py`

**Interfaces:**
- Consumes: `_cold_observation_crossings(root: Path) -> dict`
- Produces: the same exact public crossing report schema with deterministic resource cleanup.

- [ ] **Step 1: Add a failing real-connection lifecycle regression**

Add `test_cold_observation_crossings_closes_wal_connection` that captures the
real cross-WAL sqlite3 connection and proves `execute('SELECT 1')` raises
`sqlite3.ProgrammingError` after the trial returns.

- [ ] **Step 2: Verify RED**

Run: `pytest -q tests/test_recovery_drill.py::test_cold_observation_crossings_closes_wal_connection`

Expected: FAIL because the captured WAL connection remains usable.

- [ ] **Step 3: Implement deterministic connection ownership**

Wrap the WAL connection in `contextlib.closing` and retain the nested SQLite
transaction context used to set `PRAGMA journal_mode=WAL`.

- [ ] **Step 4: Make the existing final-leaf race portable**

Retain real replacement on non-Windows hosts. On Windows, inject
`ValueError('ORDER_HISTORY_CHANGED')` at the same fourth final-image boundary;
assert only consumer-visible fail-closed state, not an OS-specific file result.

- [ ] **Step 5: Verify GREEN and affected coverage**

Run: `pytest -q tests/test_recovery_drill.py tests/test_emergency_intent.py`

Expected: PASS, with only declared platform skips.

### Task 2: Synchronize and verify the v0.340.449 release candidate

**Files:**
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `ROADMAP.md`
- Modify: `VERSIONING.md`
- Modify: `nexus/app.py`
- Modify: `nexus/release_roadmap.py`
- Modify: `pyproject.toml`
- Modify: `installer/NexusOperative.iss`
- Create: `validation/release_trials_0_340_449.json`

**Interfaces:**
- Consumes: the green portable recovery tests from Task 1.
- Produces: one synchronized, source-fingerprinted, pre-1.0 release candidate.

- [ ] **Step 1: Synchronize version and durable documentation**

Set app/package/installer/roadmap version to `0.340.449` and document only the
observed Windows portability fix and unchanged authority boundaries.

- [ ] **Step 2: Run full verification**

Run the complete pytest suite, focused Windows/package/browser/workflow tests,
compileall, dependency integrity, wheel inspection, saved-evidence generation
and verification, diff check, and available secret/history scans.

- [ ] **Step 3: Review and publish**

Obtain independent read-only review. Re-read PR #141's head immediately before
publication; publish the exact verified tree with `force=false` and that SHA as
the expected lease. Update GRI-11 but keep it In Review.
