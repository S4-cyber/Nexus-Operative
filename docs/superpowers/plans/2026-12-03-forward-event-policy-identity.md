# Forward Event Policy Identity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reject every retained durable forward event whose product or policy identity differs from its admitted session policy.

**Architecture:** Add one pure exact-tuple comparator to `forward_sessions`, then consume it from both per-session reconciliation and retained trial coverage review. Preserve the existing structural chain validator and public schemas except for one aggregate mandatory negative-evidence boolean.

**Tech Stack:** Python 3.10+, SQLite, pytest, existing deterministic release-evidence tooling.

**Spec:** `docs/superpowers/specs/2026-12-03-forward-event-policy-identity-design.md`

## Global Constraints

- Every production behavior change starts with a test that fails for the reproduced semantic gap.
- No dependency, UI control, editable parameter, provider call, credential access, trading authority, or release authority.
- Preserve OFF defaults, limits, account checks, reducing exits, fail-closed behavior, and independent emergency-stop semantics.
- Keep all public evidence aggregate and keep retained event contents out of the repository.
- Keep weighted progress at 38%, rough range 30–45%, and accepted stages at 0/9.

## Review Focus

- A complete rehashed event chain with one wrong product must fail semantic binding.
- A different valid policy ID must fail even when its digest and product look valid.
- A different 64-character hexadecimal digest must fail without being reduced to a schema error.
- START, scheduler/lifecycle, outcome, and terminal records must use the same exact check.
- Review denial must not mutate the retained journal or create external authority.

---

### Task 1: Pin semantic drift with red tests

**Files:**
- Modify: `tests/test_forward_trial_review.py`
- Modify: `tests/test_forward_evidence.py`

**Interfaces:**
- Consumes: existing canonical event-chain rewrite helpers and real SQLite fixtures.
- Produces: parameterized red tests for product, policy ID, and valid-shaped policy digest drift.

- [ ] **Step 1: Add a helper that rewrites one interior event and rebuilds its chain and head.**
- [ ] **Step 2: Add per-session review assertions for fixed policy disagreement, incomplete trace, dirty receipt, and unchanged bytes.**
- [ ] **Step 3: Add retained-window assertions for fixed review denial and unchanged bytes.**
- [ ] **Step 4: Run the two exact tests and confirm they fail because intermediate identity is not checked.**

### Task 2: Apply one exact identity boundary at both review layers

**Files:**
- Modify: `nexus/forward_sessions.py`
- Modify: `nexus/forward_reconciliation_review.py`
- Modify: `nexus/paper_forward.py`
- Modify: `nexus/forward_trial_review.py`

**Interfaces:**
- Consumes: parsed session policy dictionaries and parsed durable event records.
- Produces: `event_policy_binding_reasons(record, policy) -> list[str]` and fixed `DURABLE_EVENT_POLICY_DISAGREEMENT` handling.

- [ ] **Step 1: Implement the pure exact tuple comparison without inference or normalization.**
- [ ] **Step 2: Pass the admitted policy into per-session reconciliation and include the fixed reason in trace truthfulness.**
- [ ] **Step 3: Invoke the same comparator for every event in retained coverage review before coverage or bundle credit.**
- [ ] **Step 4: Run the red tests green, then run all forward session/trial/reconciliation tests.**

### Task 3: Make the negative control mandatory release evidence

**Files:**
- Modify: `nexus/forward_drill.py`
- Modify: `nexus/release_trials.py`
- Modify: `tests/test_release_trials.py`

**Interfaces:**
- Consumes: the retained synthetic forward database produced by the disposable drill.
- Produces: aggregate `intermediate_event_policy_identity_rejected: true` in the recovered forward evidence schema.

- [ ] **Step 1: Add a disposable copied-journal negative control with a rehashed interior policy mismatch.**
- [ ] **Step 2: Require fixed rejection, no source-journal mutation, no provider access, and no authority.**
- [ ] **Step 3: Add schema and false-value mutation tests.**
- [ ] **Step 4: Run forward drill, release validator, and saved-evidence tests green.**

### Task 4: Synchronize v0.340.453 and verify the exact tree

**Files:**
- Modify: `pyproject.toml`
- Modify: `nexus/app.py`
- Modify: `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Regenerate: `ROADMAP.md`
- Create: `validation/release_trials_0_340_453.json`

**Interfaces:**
- Consumes: the final implementation and mandatory evidence result.
- Produces: one synchronized prerelease tree and exact-source evidence.

- [ ] **Step 1: Synchronize all app/package/installer and durable roadmap version sources below 1.0.**
- [ ] **Step 2: Regenerate all 16 bounded offline profiles and independently verify saved evidence.**
- [ ] **Step 3: Run focused tests, complete pytest, compile, roadmap equality, dependency integrity, package inspection, and secret/artifact scans.**
- [ ] **Step 4: Obtain independent whole-branch review, address Critical/Important findings with red-green tests, and publish only with a fresh expected-head lease.**
