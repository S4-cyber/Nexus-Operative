# Cold Emergency-halt Independence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a fresh Portal confirm an exact durable order-journal halt without depending on the linked portfolio, while retaining full fail-closed reconciliation before CLEAR.

**Architecture:** Make startup recovery use one identity-guarded read-only journal replay; return immediately for a halt, otherwise reconcile the linked portfolio against that same replay before CLEAR. Bind real fresh-process corrupt-portfolio controls into the mandatory recovery profile.

**Tech Stack:** Python 3.12, SQLite, pytest, existing subprocess-based offline recovery evidence.

**Spec:** `docs/superpowers/specs/2026-12-02-cold-emergency-halt-independence-design.md`

## Global Constraints

- No provider or credential access, order routing, money movement, paid service, or live action.
- Engagement and optional AI remain OFF by default; limits, account checks, exits and independent emergency stop remain unchanged.
- No UI control or modifiable parameter is added.
- Journal-only recovery may confirm HALTED but may never confirm CLEAR.
- Version stays below 1.0; progress stays 38% weighted (30–45%, low confidence) and 0/9 accepted stages.
- Raw/private evidence, identifiers, amounts, paths and exception text never enter public evidence.

## Review Focus

- An exact halted journal must avoid linked-portfolio inspection.
- A clear journal must reconcile its linked portfolio while the same guarded journal replay remains active; the opened SQLite transaction must match a bounded image hash captured from the caller's initially sampled inode before replay, and any denial or identity drift must return halted and unconfirmed.
- Missing, unsafe and unreadable order history must keep their existing fail-closed behavior.
- Fresh-process fixtures must be read-only after setup and compare all retained bytes.
- Release evidence must reject missing, false, non-boolean or extra public fields.

---

### Task 1: Add cold-start regression tests and journal-first recovery

**Files:**
- Modify: `tests/test_emergency_intent.py`
- Modify: `tests/test_emergency_storage.py`
- Modify: `nexus/durable_orders.py`
- Modify: `nexus/app.py`

- [ ] Add a focused positive test that forbids full recovery after exact journal halt replay.
- [ ] Add a negative test proving clear journal replay still requires linked reconciliation and fails closed on denial.
- [ ] Add a replacement-window regression proving startup does not split its decision across two journal replays.
- [ ] Add a boundary regression proving the inner read-only connection matches the caller's initially sampled journal identity.
- [ ] Add a resolution-retarget regression proving a substituted SQLite database image is rejected before replay.
- [ ] Observe the positive test fail against current production code.
- [ ] Implement one guarded startup replay with conditional linked reconciliation without changing exception or runner-signal behavior.
- [ ] Run focused emergency intent/storage suites and commit the behavioral increment.

### Task 2: Bind fresh-process controls into release evidence

**Files:**
- Modify: `nexus/recovery_drill.py`
- Modify: `nexus/release_trials.py`
- Modify: `tests/test_recovery_drill.py`
- Modify: `tests/test_release_trials.py`

- [ ] Add isolated positive and negative corrupt-portfolio startup fixtures.
- [ ] Require verified halt independence, unconfirmed clear denial, byte stability and all authority flags false.
- [ ] Add exact-schema and value mutation tests.
- [ ] Run focused recovery and release-evidence tests and commit the evidence increment.

### Task 3: Synchronize release artifacts and verify

**Files:**
- Modify: `pyproject.toml`, `nexus/app.py`, `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`, `ROADMAP.md`, `AGENTS.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`
- Create: `validation/release_trials_0_340_447.json`

- [ ] Synchronize v0.340.447 metadata and durable roadmap text without changing progress or acceptance.
- [ ] Generate and independently verify all 16 saved profiles.
- [ ] Run focused, complete split, package, audit and secret-scan verification.
- [ ] Recheck exact remote head and hosted CI, publish with an expected-head lease, and request independent review.
