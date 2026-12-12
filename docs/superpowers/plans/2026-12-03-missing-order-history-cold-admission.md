# Missing Order-History Cold Admission Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fail closed when an absent primary order journal is contradicted by retained sidecars, an unfinished rotation, or a journal appearing during the final intent sample.

**Architecture:** Add one read-only absent-history predicate to the durable gateway and apply it on both sides of the missing-journal branch's second emergency-intent read. Extend the existing cold-halt release fixture with a mandatory artifact-preservation check, then synchronize and verify v0.340.451.

**Tech Stack:** Python 3.11, pathlib, sqlite3, pytest, JSON release evidence, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-03-missing-order-history-cold-admission-design.md`

## Global Constraints

- Keep engagement and optional AI OFF by default.
- Preserve limits, account checks, reducing exits, fail-closed behavior, and independent emergency-stop authority.
- Perform no journal creation, repair, deletion, broker connection, credential access, funds movement, live trading, cloud deployment, or release approval.
- Keep the version below 1.0 and progress at 38% weighted with 0/9 accepted stages unless independent evidence changes.
- Publish only through an exact-head non-force lease after the active prior hosted run completes and full verification passes.

## Review Focus

- A stable genuinely empty first launch must remain clear and must not create its root.
- Every supported SQLite sidecar beside an absent primary journal must be preserved and rejected.
- An unfinished rotation marker beside an absent primary journal must be preserved and rejected.
- A primary journal appearing during the second intent read must be rejected before publication.
- Root retargeting or non-`FileNotFoundError` leaf sampling must remain fail closed.

---

### Task 1: Fence missing order history before cold publication

**Files:**
- Modify: `nexus/durable_orders.py`
- Modify: `tests/test_durable_orders.py`
- Modify: `tests/test_emergency_intent.py`

**Interfaces:**
- Consumes: `_OrderRootIdentity.require_current()`, `_require_rotation_clear(path)`, and `_require_startup_sidecars_absent(path)`.
- Produces: `DurableOrderGateway._require_stable_startup_absence(path: Path, root_guard: _OrderRootIdentity) -> None` and a missing-journal startup branch that publishes only after two complete absence samples.

- [ ] **Step 1: Add failing direct-gateway regressions**

Add parameterized tests proving each absent-primary sidecar and the rotation
marker raise their established error, retain exact bytes, and create no
primary journal. Add a real late-journal test that installs a prepared halted
journal during the second intent sample and expects `ORDER_HISTORY_CHANGED`.

- [ ] **Step 2: Verify RED**

Run the new focused durable-order tests and confirm current production code
returns a clear missing-journal report or publishes across the late journal.

- [ ] **Step 3: Implement the stable-absence helper and bracket**

Implement `_require_stable_startup_absence(path, root_guard)` with root,
rotation, sidecar, missing-primary, and final-root checks. Call it before and
after the missing branch's second `emergency_intent.requested()` sample.

- [ ] **Step 4: Add application fail-closed regressions**

For each retained artifact, assert `_recover_emergency_cut()` returns
`(True, False)`, requests the runner cut, preserves bytes, and creates no
primary journal. Retain the existing stable-empty control.

- [ ] **Step 5: Verify GREEN and affected recovery coverage**

Run: `pytest -q tests/test_durable_orders.py tests/test_emergency_intent.py`

Expected: PASS.

### Task 2: Make the boundary mandatory release evidence

**Files:**
- Modify: `nexus/recovery_drill.py`
- Modify: `tests/test_recovery_drill.py`
- Modify: `tests/test_release_trials.py`

**Interfaces:**
- Consumes: the hardened `startup_recovery_report()` missing-history branch.
- Produces: `missing_history_artifacts_rejected=True` in the exact cold-halt public schema and mandatory release-trial validation.

- [ ] **Step 1: Add a failing release-fixture schema regression**

Require the cold observation crossing report to contain
`missing_history_artifacts_rejected=True`; mutate it false and prove saved
release verification rejects the evidence.

- [ ] **Step 2: Verify RED**

Run the focused recovery-drill and release-trial tests and confirm the new key
is absent.

- [ ] **Step 3: Implement the disposable artifact crossing**

Exercise `-journal`, `-wal`, `-shm`, and the rotation marker in isolated
directories. Require the established errors, unchanged retained bytes, and no
primary journal, then expose only the aggregate boolean.

- [ ] **Step 4: Verify GREEN**

Run: `pytest -q tests/test_recovery_drill.py tests/test_release_trials.py`

Expected: PASS.

### Task 3: Synchronize and verify v0.340.451

**Files:**
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `ROADMAP.md`
- Modify: `VERSIONING.md`
- Modify: `nexus/app.py`
- Modify: `nexus/release_roadmap.py`
- Modify: `pyproject.toml`
- Modify: `installer/NexusOperative.iss`
- Create: `validation/release_trials_0_340_451.json`

**Interfaces:**
- Consumes: green production and release-evidence tests from Tasks 1 and 2.
- Produces: one synchronized, source-fingerprinted, pre-1.0 release candidate.

- [ ] **Step 1: Synchronize version and durable roadmap documentation**

Set app, package, installer, and roadmap version to `0.340.451`; document only
the observed cold-admission fix and unchanged authority boundaries.

- [ ] **Step 2: Generate and verify saved evidence**

Generate `validation/release_trials_0_340_451.json` with the repository's
supported command and verify it from disk using the independent saved-evidence
path.

- [ ] **Step 3: Run the complete release profile**

Run the complete pytest suite, focused release/package/browser/workflow tests,
compileall, dependency integrity, roadmap equality, wheel inspection,
reachable-history audit, and available secret scans.

- [ ] **Step 4: Review and publish**

Obtain independent read-only review. Re-read PR #141's head immediately before
publication; publish the exact verified tree with `force=false` and that SHA as
the expected lease. Update GRI-11 but keep it In Review, and observe exact-head
hosted security and research CI without claiming pending results.
