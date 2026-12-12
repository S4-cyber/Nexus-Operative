# Intermediate Fill Chronology Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deny exact-prefix intermediate order snapshots whose cumulative
quantity contradicts retained explicit fill chronology.

**Architecture:** Extend the read-only merged activity reviewer with one
exact-prefix chronology fence and propagate its fixed aggregate blocker through
the existing request/activity composition. Version the composed policy identity
and make both negative fixtures mandatory release-profile evidence.

**Tech Stack:** Python 3, SQLite synthetic fixtures, pytest, deterministic JSON
release evidence.

**Spec:** `docs/superpowers/specs/2026-12-03-intermediate-fill-chronology-design.md`

## Global Constraints

- Keep every application/package/installer version below 1.0.
- Preserve OFF-by-default engagement and optional AI, limits, account checks,
  reducing exits, fail-closed behavior and the independent emergency stop.
- Add no provider I/O, dependency, credentials, funds movement, cloud resource
  or release authority.
- Preserve the seven beginner-friendly tabs and black/bright-purple
  bottom-right hover help; add no control or modifiable parameter.
- Keep progress at 38% exact weighted, roughly 40% with 30–45% uncertainty,
  and 0/9 accepted stages.

## Review Focus

- A later cumulative fill strictly before an intermediate snapshot must not be
  hidden by a valid terminal snapshot.
- A prefix fill strictly after the snapshot must not be credited as already
  observed.
- Equal instants must remain admissible and must not invent ordering.
- A missing or duplicate cumulative boundary must remain unbound rather than
  become inferred coverage.
- The downstream policy digest must change with the new blocker semantics.

---

### Task 1: Activity chronology fence

**Files:**
- Modify: `tests/test_broker_activity_review.py`
- Modify: `nexus/broker_activity_review.py`

**Interfaces:**
- Consumes: retained normalized fills and order snapshots.
- Produces: fixed
  `SNAPSHOT_CUMULATIVE_FILL_TIME_DISAGREEMENT` review reason.

- [ ] **Step 1: Write failing strict-before, strict-after and equal-time tests**
  using literal nanosecond fixtures and byte-stability assertions.
- [ ] **Step 2: Run the focused tests and verify the two contradiction tests
  fail while the equality/non-prefix controls pass.**
- [ ] **Step 3: Implement the minimal exact-prefix chronology helper and call
  it for every unambiguous snapshot.**
- [ ] **Step 4: Run the activity-review suite and verify it passes.**

### Task 2: Downstream agreement and mandatory evidence

**Files:**
- Modify: `tests/test_broker_request_activity_review.py`
- Modify: `tests/test_release_trials.py`
- Modify: `nexus/broker_request_activity_review.py`
- Modify: `nexus/broker_activity_review.py`

**Interfaces:**
- Consumes: the fixed activity-review reason.
- Produces: policy `nexus.request-activity-review.v4` and mandatory
  `intermediate_snapshot_fill_time_rejected` fixture checks.

- [ ] **Step 1: Write failing downstream, policy-version and release-profile
  mutation tests.**
- [ ] **Step 2: Run them and verify failure is caused by missing chronology
  evidence and the old policy identity.**
- [ ] **Step 3: Add the aggregate fixture cases, propagate through the existing
  blocker set and advance the policy to v4.**
- [ ] **Step 4: Run both reviewer suites and release-profile tests.**

### Task 3: Version, roadmap and saved evidence

**Files:**
- Modify: `pyproject.toml`
- Modify: `nexus/app.py`
- Modify: `installer/NexusOperative.iss`
- Modify: `tests/test_release_versioning.py`
- Modify: `nexus/release_roadmap.py`
- Generate: `ROADMAP.md`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Generate: `validation/release_trials_0_340_462.json`

**Interfaces:**
- Consumes: the green v0.340.462 source tree.
- Produces: synchronized prerelease metadata and strict offline evidence.

- [ ] **Step 1: Write the failing version synchronization expectation.**
- [ ] **Step 2: Run it and verify v0.340.461 is rejected.**
- [ ] **Step 3: Synchronize v0.340.462 metadata and describe the bounded M4/M8
  change without changing progress or authority.**
- [ ] **Step 4: Regenerate ROADMAP.md and all 16 offline profiles, then run
  strict saved-evidence verification.**

### Task 4: Whole-tree verification and publication

**Files:** All changed files.

**Interfaces:**
- Consumes: exact committed source.
- Produces: one reviewable stacked commit based on PR #147.

- [ ] **Step 1: Run focused tests, all controller smokes, full pytest,
  compileall, dependency integrity and deterministic roadmap equality.**
- [ ] **Step 2: Build and inspect the wheel; run changed-tree and reachable
  history credential/artifact audits.**
- [ ] **Step 3: Request independent code review and resolve every
  Critical/Important finding.**
- [ ] **Step 4: Commit only the verified tree, recheck PR #147 exact head and
  terminal CI, then publish with an expected-head/absent-branch lease.**
