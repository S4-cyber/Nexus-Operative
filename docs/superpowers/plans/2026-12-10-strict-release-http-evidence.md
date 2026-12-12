# Strict Release HTTP Evidence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every JSON response consumed by the real-loopback release profile pass one bounded, duplicate-free, finite, UTF-8, depth-limited and no-store admission boundary before it can contribute saved evidence.

**Architecture:** Add a release-consumer-owned decoder in `nexus/release_trials.py` and route the existing API GET and POST response paths through it. Keep producer schemas and endpoint-specific assertions independent, while converting malformed response bytes to fixed privacy-safe release codes.

**Tech Stack:** Python 3.10+, standard-library `json` and `urllib`, pytest, existing deterministic release-evidence tooling.

**Spec:** `ROADMAP.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`, and `docs/DERIVATIVE_EVENT_INTELLIGENCE.md`.

## Global Constraints

- Keep runtime engagement, credentials, provider access, orders, wagers and funds movement OFF.
- Add no provider request, dependency, cloud resource, credential access, UI control or modifiable parameter.
- Preserve exactly 16 bounded release profiles, exact weighted progress 38%, the 30–45% uncertainty range and 0/9 accepted stages.
- Keep the version below 1.0 and synchronize package, application, installer, durable roadmap and saved evidence only after complete verification.
- The decoder must not trust producer-side parsing or validation helpers.

## Review Focus

- A response one byte above 2 MiB must be rejected even when a reader honors the requested size.
- Duplicate object keys must be rejected at every nesting level.
- `NaN`, `Infinity` and `-Infinity` must not enter saved evidence.
- Invalid UTF-8 and nesting deeper than 64 containers must fail with fixed codes that expose no body bytes.
- API JSON responses must be `application/json` and `Cache-Control: no-store`; non-API HTML remains outside this decoder.

---

### Task 1: Strict response decoder

**Files:**
- Modify: `nexus/release_trials.py`
- Test: `tests/test_release_trials.py`

**Interfaces:**
- Consumes: one urllib-compatible response with `headers` and `read(size)`.
- Produces: `_http_trial_json_response(response) -> object`, or a fixed `ReleaseTrialError` code.

- [ ] **Step 1: Write focused tests for valid JSON and each bounded rejection.**
- [ ] **Step 2: Run the tests and observe failure because the decoder does not exist.**
- [ ] **Step 3: Implement the minimal independent decoder and route API GET/POST consumers through it.**
- [ ] **Step 4: Run focused tests and the real-loopback HTTP profile green.**

### Task 2: Prerelease evidence synchronization

**Files:**
- Modify: `pyproject.toml`, `installer/NexusOperative.iss`, `nexus/app.py`, `nexus/release_roadmap.py`, `AGENTS.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`, `docs/DERIVATIVE_EVENT_INTELLIGENCE.md`, and version assertions.
- Generate: `ROADMAP.md`, `validation/release_trials_0_340_490.json`

**Interfaces:**
- Consumes: verified strict response admission and unchanged action-authority boundaries.
- Produces: one synchronized v0.340.490 prerelease tree with independently verified exact-source evidence.

- [ ] **Step 1: Update version and durable scope statements without changing accepted gates or progress.**
- [ ] **Step 2: Regenerate all 16 bounded profiles and independently verify saved evidence.**
- [ ] **Step 3: Run complete regression, release checks, packaging, browser/installer inventories and secret scans.**
- [ ] **Step 4: Publish only after the exact parent PR CI is successful, using an expected-head lease.**
