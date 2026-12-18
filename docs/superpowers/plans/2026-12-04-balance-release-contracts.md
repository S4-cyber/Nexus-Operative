# Balance Release Contracts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the bounded balance release profile own the exact balance, timestamp, negative-control, and review contracts instead of trusting producer-owned constants.

**Architecture:** Keep every producer and runtime path unchanged. Replace only release-consumer imports with fixed current schemas, required checks, false authorities, and the existing limitations string; retain all current semantic accounting checks and exact diagnostics.

**Tech Stack:** Python 3.12, pytest, deterministic offline release evidence, Git worktrees.

**Spec:** `AGENTS.md`, `ROADMAP.md`, `LAUNCH_DRIVE.md`, and `VERSIONING.md` at v0.340.470.

## Global Constraints

- Preserve the 16-profile release denominator and all D1–D9 acceptance rules.
- Add no provider I/O, credential/account access, order/funds action, dependency, UI control, or authority.
- Preserve OFF-by-default engagement/AI, limits, account checks, reducing exits, fail-closed behavior, the independent emergency stop, seven tabs, and hover-help conventions.
- Keep progress at 38% exact weighted, roughly 40% with 30–45% uncertainty, and 0/9 accepted stages.

## Review Focus

- Producer public-key growth must not authorize an additional balance field.
- Producer check-list shrinkage must not authorize a missing timestamp or negative fence.
- Producer authority-list shrinkage must not authorize a promoted review or timestamp authority.
- Producer limitations mutation must not broaden supplied sequential evidence into spendable-funds authority.
- All fixed consumer contracts must exactly match the current producers before publication.

---

### Task 1: Demonstrate producer-authorized drift

**Files:**
- Modify: `tests/test_release_trials.py`

**Interfaces:**
- Consumes: `trials._execute('balance')` and `trials._validate('balance', result)`.
- Produces: fixed balance schema, scope, fence, and authority diagnostics under producer mutation.

- [x] **Step 1:** Add negative controls for producer-approved root/review/timestamp extension or shrinkage, negative-check shrinkage, authority promotion, and limitations promotion.
- [x] **Step 2:** Run only those cases and confirm they fail because the consumer still trusts producer constants.

### Task 2: Pin consumer-owned balance contracts

**Files:**
- Modify: `nexus/release_trials.py`
- Test: `tests/test_release_trials.py`

**Interfaces:**
- Consumes: the current 7-field balance envelope, 25-field review, 15-field timestamp report, three negative checks, four timestamp checks, nine timestamp authorities, eleven review authorities, and fixed limitations text.
- Produces: the same public behavior with producer drift unable to relax release validation.

- [x] **Step 1:** Replace producer schema/check/authority/scope imports with fixed consumer tuples and sets.
- [x] **Step 2:** Run the new controls and existing balance/release tests; confirm exact diagnostics and accounting replay remain green.

### Task 3: Synchronize and verify the prerelease increment

**Files:**
- Modify: `pyproject.toml`
- Modify: `nexus/app.py`
- Modify: `nexus/release_roadmap.py`
- Modify: `ROADMAP.md`
- Modify: `installer/NexusOperative.iss`
- Modify: `tests/test_release_versioning.py`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Create: `validation/release_trials_0_340_471.json`

**Interfaces:**
- Produces: synchronized prerelease v0.340.471, deterministic roadmap, and exact-source 16-profile evidence.

- [x] **Step 1:** Synchronize version surfaces and durable documentation without revising progress or accepted stages.
- [ ] **Step 2:** Regenerate and independently verify saved evidence from the final source.
- [ ] **Step 3:** Run focused tests, complete regression, packaging, audits, and independent review.
- [ ] **Step 4:** Publish only from the exact PR #158 hosted head after rechecking its lease and CI state.
