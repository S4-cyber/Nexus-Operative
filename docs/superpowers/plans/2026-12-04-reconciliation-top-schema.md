# Reconciliation Top-Level Release Schema Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the `reconciliation_acceptance` release consumer own the exact top-level synthetic fixture schema instead of trusting the producer's `PUBLIC_FIXTURE_KEYS`.

**Architecture:** Keep the existing producer and all runtime behavior unchanged. Define the 53 built-in top-level keys as consumer-owned fixed check and authority tuples inside `nexus/release_trials.py`, compose them with the existing 20 consumer-owned component keys, and continue validating every value under the existing replay/binding/stability/authority checks.

**Tech Stack:** Python 3.12, pytest, deterministic offline release evidence, Git worktrees.

**Spec:** `AGENTS.md`, `ROADMAP.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`, and the v0.340.468 independent-review gap recorded in PR #156.

## Global constraints

- Preserve the 16-profile denominator and every existing release criterion.
- Add no provider I/O, credential/account access, order or funds action, dependency, UI control, or authority.
- Preserve OFF-by-default engagement and optional AI, limits, account checks, reducing exits, fail-closed behavior, independent emergency stop, seven tabs, and hover-help conventions.
- Keep progress at 38% exact weighted, roughly 40% with 30–45% uncertainty, and 0/9 accepted stages.

## Review focus

- Producer `PUBLIC_FIXTURE_KEYS` growth must not authorize an extra top-level field.
- Producer key and authority-list shrinkage must not authorize a missing top-level field.
- Every consumer-owned key must exactly match the current producer contract at implementation time.
- The top-level object must remain a plain dictionary.
- Existing value and non-authority checks must remain independently enforced.

### Task 1: Red regression for producer schema drift

**Files:**
- Modify: `tests/test_release_trials.py`

**Interfaces:**
- Consumes: the existing module-scoped `activity_sse_release_result` fixture.
- Produces: exact failure code `RELEASE_TRIAL_RECONCILIATION_ACCEPTANCE_SCHEMA` for producer-authorized extra and missing top-level keys.

- [ ] **Step 1:** Add a parameterized test that mutates `paper_reconciliation_acceptance.PUBLIC_FIXTURE_KEYS` together with the result and proves extra and missing fields still reject.
- [ ] **Step 2:** Run only the new test and confirm two expected failures caused by the current producer-owned schema import.

### Task 2: Consumer-owned top-level schema

**Files:**
- Modify: `nexus/release_trials.py`

**Interfaces:**
- Fixed checks: all 40 current `FIXTURE_CHECKS` names, including `passed`.
- Fixed authorities: all 12 current `FIXTURE_AUTHORITY_FLAGS` names.
- Fixed components: the existing 20 `reconciliation_component_keys`.

- [ ] **Step 1:** Remove the producer key import from the release validator and add consumer-owned tuples for checks and authorities.
- [ ] **Step 2:** Require the exact union of `source`, fixed checks, fixed authorities, and component keys.
- [ ] **Step 3:** Run the new regression and the existing reconciliation release-contract tests; confirm green.

### Task 3: Version, durable roadmap, evidence, and verification

**Files:**
- Modify: `pyproject.toml`, `nexus/app.py`, `nexus/release_roadmap.py`, `installer/NexusOperative.iss`, `tests/test_release_versioning.py`
- Modify: `AGENTS.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`
- Generate: `ROADMAP.md`, `validation/release_trials_0_340_469.json`

**Interfaces:**
- Produces synchronized prerelease version `0.340.469` and source-fingerprinted 16-profile offline evidence.

- [ ] **Step 1:** Add the failing synchronized-version expectation, then update all version surfaces.
- [ ] **Step 2:** Record the bounded M4/M8/M9 evidence-integrity change without revising progress or accepted stages.
- [ ] **Step 3:** Regenerate the deterministic roadmap and saved evidence; reverify saved evidence against the final source.
- [ ] **Step 4:** Run the complete regression, compile/dependency/controller checks, build and inspect the wheel, and scan the candidate/history delta for sensitive artifacts.
- [ ] **Step 5:** Obtain independent read-only review, commit the exact verified tree, and publish a stacked draft PR only after rechecking the PR #156 head lease.
