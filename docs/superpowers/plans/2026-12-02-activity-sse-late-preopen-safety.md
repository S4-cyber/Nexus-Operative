# Activity SSE Late Pre-Open Safety Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make late permission, emergency-stop, and credential changes network-silent at the one-attempt paper Activity SSE pre-open boundary.

**Architecture:** Refresh all transport safety controls and clocks inside the existing cursor ownership lease, then execute the existing crossed durable pre-open proof immediately before the fixed GET opener. Carry a mandatory synthetic treatment through the offline release evidence validator without adding authority.

**Tech Stack:** Python 3.10+, pytest, stdlib context managers, existing release-trial fixtures.

**Spec:** `docs/superpowers/specs/2026-12-02-activity-sse-late-preopen-safety-design.md`

## Global Constraints

- No provider write, retry, reconnect loop, credential storage, order route, funding, live, cloud, or release authority.
- Preserve OFF-by-default engagement, limits, account checks, fail-closed exits, independent emergency stop, seven tabs, and current hover help.
- No new dependency or UI/modifiable parameter.
- Version remains below 1.0 and progress remains 38% weighted, 30-45% uncertainty, 0/9 accepted.

## Review Focus

- Permission revoked during guard acquisition must perform zero GETs.
- Independent stop asserted during guard acquisition must perform zero GETs.
- Credentials changed during guard acquisition must perform zero GETs.
- Late veto must retain one nonretryable review attempt and leave the cursor unchanged.
- Release evidence must reject a missing or false late-pre-open treatment.

---

### Task 1: Close the transport acquisition window

**Files:**
- Modify: `tests/test_alpaca_activity_sse_transport.py`
- Modify: `nexus/alpaca_activity_sse_transport.py`

**Interfaces:**
- Consumes: `_collect_once(..., pre_open_guard, pre_open_check)`
- Produces: the same public result and fixed diagnostics, with a fresh in-guard timeout and safety checkpoint.

- [ ] Write a parameterized failing test whose guard entry revokes permission, asserts the stop, or changes credentials and that asserts zero opener requests.
- [ ] Run the exact test and verify it fails because one GET occurs.
- [ ] Move one `timeout = checkpoint()` inside the entered guard before `pre_open_check` and keep the durable proof last.
- [ ] Run the direct transport suite and verify it passes.

### Task 2: Prove coordinator retained-state behavior

**Files:**
- Modify: `tests/test_alpaca_activity_sse_reconnect_budget.py`

**Interfaces:**
- Consumes: `coordinate_once(...)`, the real cursor ownership context, and existing retained budget inspection.
- Produces: regression proof only; no production API change.

- [ ] Write a parameterized failing integration test that flips each control on real cursor-lease entry.
- [ ] Verify the test fails with one injected GET on the unmodified transport.
- [ ] Run it after Task 1 and require zero GETs, unchanged cursor, and one `REVIEW_REQUIRED` / `NONRETRYABLE_FAILURE` attempt.

### Task 3: Make the treatment mandatory release evidence

**Files:**
- Modify: `nexus/alpaca_activity_sse_transport.py`
- Modify: `nexus/release_trials.py`
- Modify: `tests/test_release_trials.py`

**Interfaces:**
- Produces: `late_pre_open_safety_vetoes_network_silent: bool` in the existing synthetic transport fixture.

- [ ] Add a failing release-validator mutation test for the missing/false field.
- [ ] Add the three injected fixture treatments and require the exact boolean in the validator.
- [ ] Run focused fixture and release-validation tests.

### Task 4: Synchronize version, continuity, roadmap, and evidence

**Files:**
- Modify: `pyproject.toml`
- Modify: `nexus/__init__.py`
- Modify: `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Regenerate: `ROADMAP.md`
- Regenerate: `validation/release_trials_0_340_435.json`
- Modify relevant version/roadmap/evidence tests as required.

**Interfaces:**
- Produces: synchronized version `0.340.435`, deterministic roadmap text, and exact-source saved evidence.

- [ ] Update version and continuity text without changing progress or acceptance.
- [ ] Regenerate `ROADMAP.md` from `nexus.release_roadmap`.
- [ ] Run all 16 offline release profiles and verify the saved report independently.
- [ ] Run focused tests, compilation, version/roadmap contracts, controller smokes, secret scans, and the complete deterministic regression.
- [ ] Commit only after exact-tree verification and independent review.

