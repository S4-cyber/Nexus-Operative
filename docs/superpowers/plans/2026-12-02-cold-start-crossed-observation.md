# Cold-start crossed emergency observation implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prevent storage-root retargets and same-inode journal changes from producing stale cold-start `CLEAR` or `VERIFIED` decisions.

**Architecture:** Move the complete root/intent/leaf/image observation into the durable gateway and return a private immutable binding.  The application requires two matching observations before adopting a stable state and otherwise preserves the existing halted/unconfirmed cut.

**Tech Stack:** Python 3.10+, SQLite, pytest.

**Spec:** `docs/superpowers/specs/2026-12-02-cold-start-crossed-observation-design.md`

## Global Constraints

- No external I/O, provider call, credential use, funds movement or authority expansion.
- Preserve halt independence from the linked portfolio.
- Preserve exact 38% weighted implementation and 0/9 accepted stages.
- Version stays below 1.0 and synchronizes app, package, installer, evidence and durable roadmap.

## Review Focus

- Parent rename plus symlink replacement during intent sampling must fail closed.
- Same-inode clear-to-halt transition between observations must fail closed.
- Same-inode halt-to-clear transition between observations must fail closed.
- Missing journal under a stable root must remain a stable clear observation.
- Corrupt linked portfolio must not downgrade a stable committed halt.

---

### Task 1: Red regressions

**Files:**
- Modify: `tests/test_emergency_intent.py`

**Interfaces:**
- Consumes: `api._recover_emergency_cut()` and `DurableOrderGateway`.
- Produces: three deterministic race regressions.

- [x] Add the parent-retarget, clear-to-halt and halt-to-clear tests.
- [x] Run the three tests and require the current stale-state assertions to fail.

### Task 2: Bound gateway observations

**Files:**
- Modify: `nexus/durable_orders.py`
- Modify: `nexus/app.py`

**Interfaces:**
- Produces: an opaque binding from the first startup observation and guarded
  process-local publication from the matching second observation.
- Preserves: `startup_recovery_report()` public dictionary behavior.

- [x] Implement one root-pinned intent/journal observation with an opaque binding.
- [x] Require a second observation to match the first root, leaf and bounded image.
- [x] Publish the matched state inside the retained sidecar-free DELETE-mode read transaction.
- [x] Run the focused tests and require green.

### Task 3: Release binding and verification

**Files:**
- Modify: `nexus/release_trials.py`, `nexus/recovery_drill.py`, tests and saved evidence.
- Modify: `nexus/release_roadmap.py`, generated `ROADMAP.md`, `AGENTS.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`, `pyproject.toml`, `installer/NexusOperative.iss`, `nexus/app.py`.

- [x] Bind exact positive and negative crossed-observation treatment into saved evidence.
- [x] Synchronize v0.340.448 without changing accepted stages or authority flags.
- [x] Run focused tests, complete regression, release profiles, saved-evidence verification, packaging and compile/dependency checks.
- [ ] Publish only after independent review through an exact-head non-force lease.
