# Local Advisory Acceptance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the local-model preflight and reference-only Council contract a mandatory, zero-authority part of the existing bounded offline release evidence.

**Architecture:** Add one disposable integration fixture that composes the existing primitives over synthetic bytes and fixed reference digests. Attach its exact public result to the existing `operations` profile and fail closed on any missing check, changed count, schema drift, or authority promotion.

**Tech Stack:** Python 3, pytest, temporary files, deterministic JSON release evidence.

**Spec:** `docs/superpowers/specs/2026-12-03-local-advisory-acceptance-design.md`

## Global Constraints

- Preserve exactly 16 bounded release profiles and 0/9 accepted stages.
- Keep every package/application/installer version below 1.0.
- Add no model, dependency, network, provider I/O, credential, account, funds,
  cloud resource, runtime permission, or release authority.
- Preserve OFF-by-default engagement/AI, limits, account checks, reducing exits,
  fail-closed behavior, emergency-stop independence, seven tabs, and existing
  black/bright-purple bottom-right hover help.
- Do not modify the actively owned #149/#150 implementation files.

## Review Focus

- Attempt 4 must fail rather than wrap or reset.
- A source hold must require `ABSTAIN` even with otherwise valid pins.
- A halt or missing consent at either primitive must fail closed.
- The synthetic weight and exact fixture inventory/identity/stable metadata
  must remain unchanged.
- A response for one role, attempt, model, request, or scope must not replay as another.

---

### Task 1: Disposable composed acceptance fixture

**Files:**
- Create: `tests/test_local_advisory_acceptance.py`
- Create: `nexus/local_advisory_acceptance.py`

**Interfaces:**
- Consumes: `local_model_pack.inspect`, `local_advisory_contract.build_request`, and `review_response`.
- Produces: `fixture_report()`, `CHECKS`, `FLAGS`, `PUBLIC_KEYS`, and fixed count/limitation constants.

- [ ] **Step 1:** Write direct fixture tests for exact schema, all checks true,
  all authority false, 5 roles, 15 accepted reviews, 3 attempts, byte stability,
  attempt-4 denial, halt denial, and source-hold abstention.
- [ ] **Step 2:** Run the tests and verify RED because the composed module is absent.
- [ ] **Step 3:** Implement the minimal deterministic fixture composer.
- [ ] **Step 4:** Run the direct tests and verify GREEN.

### Task 2: Mandatory existing-profile integration

**Files:**
- Modify: `tests/test_release_trials.py`
- Modify: `nexus/release_trials.py`

**Interfaces:**
- Consumes: `fixture_report()` while independently pinning the exact release
  schema, checks, limitations, counts, and authority flags.
- Produces: `operations.local_advisory_acceptance` with strict validation.

- [ ] **Step 1:** Write profile inclusion plus missing/extra schema, false-check,
  count mutation, limitation mutation, and authority-promotion tests.
- [ ] **Step 2:** Run them and verify RED against the old operations profile.
- [ ] **Step 3:** Attach and strictly validate the composed fixture.
- [ ] **Step 4:** Run direct, operations, and release-trial suites GREEN.

### Task 3: Version, evidence, roadmap, and publication

**Files:**
- Modify: `pyproject.toml`, `nexus/app.py`, `installer/NexusOperative.iss`
- Modify: `tests/test_release_versioning.py`, `nexus/release_roadmap.py`
- Generate: `ROADMAP.md`, `validation/release_trials_0_340_463.json`
- Modify: `AGENTS.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`

**Interfaces:**
- Consumes: the green integrated source.
- Produces: synchronized prerelease v0.340.463 and strict saved evidence.

- [ ] **Step 1:** Change the version expectation first and verify RED.
- [ ] **Step 2:** Synchronize v0.340.463 surfaces and M6/M8/M9 documentation.
- [ ] **Step 3:** Regenerate all 16 profiles and strictly revalidate the saved report.
- [ ] **Step 4:** Run complete regression, controller smokes, packaging, privacy
  scans, independent review, exact-parent lease check, and stacked publication.
