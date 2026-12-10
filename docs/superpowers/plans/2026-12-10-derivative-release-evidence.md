# Derivative Release Evidence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bind the unavailable-by-default derivative source registry and deterministic Council receipt verification into the existing real-loopback HTTP release profile without increasing the 16-profile or 9-stage denominators.

**Architecture:** The existing HTTP profile will issue only local GET/POST requests against the disposable ASGI process. It will retain compact source-status, Council, and verification receipts, while the independent release consumer pins exact schemas, fixed synthetic hashes, authority denials, and no-provider behavior.

**Tech Stack:** Python 3.12, FastAPI/Uvicorn loopback trial, pytest, standard-library JSON/SHA-256.

**Spec:** `docs/DERIVATIVE_EVENT_INTELLIGENCE.md`

## Global Constraints

- Keep version below 1.0 and preserve the 38% weighted estimate and 0/9 accepted stages.
- Perform no provider request, credential access, account access, order, wager, funds movement, storage, cloud write, or continuous polling.
- Preserve OFF-by-default engagement, account/limit checks, reducing exits, fail-closed behavior, and independent emergency-stop access.
- Do not add a button or modifiable UI parameter; existing tab and hover-help conventions remain unchanged.
- Keep the release profile denominator at 16 and record only synthetic local evidence.

## Review Focus

- Producer-approved source-status schema growth must fail the independent consumer.
- A Council receipt authority promotion must fail even when all hashes remain well formed.
- Altered evidence or receipt hashes must fail with a fixed release-trial category.
- The local trial must prove all eight sources remain unavailable and no provider request occurred.
- Raw observations must not be retained in the saved release evidence.

---

### Task 1: Real-loopback derivative evidence receipt

**Files:**
- Modify: `tests/test_release_trials.py`
- Modify: `nexus/release_trials.py`

**Interfaces:**
- Consumes: `GET /api/research/derivatives/sources`, `POST /api/research/derivatives/council`, and `POST /api/research/derivatives/council/verify`.
- Produces: HTTP-profile fields `derivative_source_status`, `derivative_council_receipt`, and `derivative_council_verification`.

- [ ] **Step 1: Write the failing real-loopback test**

Extend `test_real_http_process_starts_stopped_without_data_credentials_or_external_io` to require the three compact fields, exact fixed hashes, eight unavailable sources, no raw observations, and all action/release authority false.

- [ ] **Step 2: Run the focused test and verify RED**

Run: `python -m pytest -q tests/test_release_trials.py::test_real_http_process_starts_stopped_without_data_credentials_or_external_io`

Expected: FAIL because the HTTP profile does not yet emit derivative evidence fields.

- [ ] **Step 3: Implement the bounded local trial**

Add fixed synthetic event observations and one local JSON POST helper in `nexus/release_trials.py`; fetch source status, create a Council receipt, verify it, enforce `Cache-Control: no-store`, and retain only compact receipts.

- [ ] **Step 4: Run the focused test and verify GREEN**

Run the same focused pytest command. Expected: PASS.

### Task 2: Consumer-owned release contract and prerelease synchronization

**Files:**
- Modify: `tests/test_release_trials.py`
- Modify: `nexus/release_trials.py`
- Modify: `pyproject.toml`
- Modify: `installer/NexusOperative.iss`
- Modify: `nexus/app.py`
- Modify: `nexus/release_roadmap.py`
- Modify: `ROADMAP.md`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Modify: `docs/DERIVATIVE_EVENT_INTELLIGENCE.md`
- Create: `validation/release_trials_0_340_489.json`

**Interfaces:**
- Consumes: the three Task 1 HTTP-profile fields.
- Produces: verifier-owned exact key sets and fixed receipt hashes enforced by `_validate("http", result)`.

- [ ] **Step 1: Write failing consumer-drift tests**

Add mutations for extra/missing source fields, source availability promotion, receipt hash changes, receipt authority promotion, verifier schema growth, and retained raw observations. Each must fail with a fixed derivative release-trial category.

- [ ] **Step 2: Run the mutation tests and verify RED**

Expected: FAIL because the release consumer does not yet bind these fields.

- [ ] **Step 3: Implement independent exact contracts**

Define literal consumer-owned key sets, fixed expected source identities and hashes, exact authority denials, and scope/limitations checks in `nexus/release_trials.py` without importing producer contract constants.

- [ ] **Step 4: Synchronize v0.340.489 and regenerate evidence**

Update application/package/installer/roadmap documentation, generate all 16 bounded profiles, and independently verify the saved report against the final source fingerprint.

- [ ] **Step 5: Run complete verification and publish with a lease**

Run the four complete pytest shards, compile/dependency/roadmap/Portal checks, isolated wheel build, candidate and history secret scans, then publish one stacked draft PR only if PR #176 still has exact head `5bf6dca599dc77ff02cd6c820baca8b01ac7226a`.
