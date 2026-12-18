# Windows Distribution Manifest Membership Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Require the exact seven-file inner Windows distribution manifest at both automated review boundaries.

**Architecture:** Centralize the required static artifact names in each standalone reviewer, combine them with the versioned installer name, and compare exact manifest key membership. Carry explicit completeness/release-evidence/tool binding booleans through the strict distribution record into owner-profile review.

**Tech Stack:** Python 3, pytest, strict JSON evidence schemas, deterministic Markdown roadmap generation.

**Spec:** `docs/superpowers/specs/2026-12-03-windows-distribution-manifest-membership-design.md`

## Global Constraints

- Keep engagement and optional AI OFF by default.
- Preserve limits, account checks, reducing exits, fail-closed behavior, and independent emergency-stop operation.
- Add no dependency, external service, workflow command, Portal control, or modifiable parameter.
- Keep version below 1.0 and progress at exact 38% weighted with 0/9 stages accepted.
- Treat local/synthetic/hosted evidence as non-authoritative for broker, market, Windows-owner, cloud, profitability, trading, or release acceptance.

## Review Focus

- A manifest missing `release-trial-evidence.json` must fail both review boundaries.
- A manifest missing either owner-profile tool must fail distribution review before it can imply a complete bundle.
- An otherwise valid manifest with an unexpected extra file must fail exact membership.
- A distribution record omitting or falsifying a new completeness flag must fail strict owner-profile schema/binding validation.
- The exact seven-file positive fixture must retain all false authority fields and existing content bindings.

---

### Task 1: Fail closed on incomplete distribution manifests

**Files:**
- Modify: `tests/test_windows_distribution_binding_review.py`
- Modify: `tools/windows_distribution_binding_review.py`

**Interfaces:**
- Consumes: the existing strict artifact-manifest dictionary and versioned installer name.
- Produces: `EXPECTED_STATIC_ARTIFACT_NAMES`; distribution output booleans `complete_artifact_manifest_bound`, `release_trial_evidence_manifest_bound`, `probe_tool_manifest_bound`, and `review_tool_manifest_bound`.

- [ ] **Step 1: Write failing tests**

Update the positive fixture to seven artifacts. Add parameterized omissions for release evidence and both tools plus an unexpected-extra case, asserting `DistributionBindingError("artifact manifest membership")`. Assert all four new output fields are true.

- [ ] **Step 2: Run the focused tests and verify RED**

Run: `PYTHONPATH=. <venv-python> -m pytest -q tests/test_windows_distribution_binding_review.py`

Expected: new exact-membership and output-field assertions fail against v0.340.457.

- [ ] **Step 3: Implement exact membership**

Add the static-name constant, compare `set(entries)` to the static set plus `installer_name` after existing content bindings, and publish the four true binding fields.

- [ ] **Step 4: Run the focused tests and verify GREEN**

Run the command from Step 2. Expected: all tests pass.

### Task 2: Carry completeness into owner-profile review

**Files:**
- Modify: `tests/test_windows_owner_profile_review.py`
- Modify: `tools/windows_owner_profile_review.py`

**Interfaces:**
- Consumes: the four new strict distribution-binding booleans and exact seven-entry inner manifest.
- Produces: owner review booleans `complete_artifact_manifest_bound` and `release_trial_evidence_manifest_bound` while retaining existing tool-specific output fields.

- [ ] **Step 1: Write failing owner-review tests**

Expand the fixture to include release evidence, add the new binding fields, assert the positive output, and add omission/extra membership plus false-binding regressions.

- [ ] **Step 2: Run the owner-review tests and verify RED**

Run: `PYTHONPATH=. <venv-python> -m pytest -q tests/test_windows_owner_profile_review.py`

Expected: exact membership/output assertions fail before implementation.

- [ ] **Step 3: Implement strict propagation**

Extend `BINDING_KEYS`, require all new booleans true, require exact seven-name manifest membership, and publish the two completeness fields without changing false authority checks.

- [ ] **Step 4: Run both reviewer suites and verify GREEN**

Run: `PYTHONPATH=. <venv-python> -m pytest -q tests/test_windows_distribution_binding_review.py tests/test_windows_owner_profile_review.py`

Expected: all tests pass.

### Task 3: Synchronize durable release evidence and verify the candidate

**Files:**
- Modify: `pyproject.toml`
- Modify: `nexus/app.py`
- Modify: `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`
- Regenerate: `ROADMAP.md`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Create: `validation/release_trials_0_340_458.json`

**Interfaces:**
- Consumes: exact v0.340.458 source tree.
- Produces: synchronized prerelease version, deterministic roadmap, and source-bound false-authority evidence.

- [ ] **Step 1: Bump all version surfaces to 0.340.458 and record M1/M9 evidence**
- [ ] **Step 2: Regenerate `ROADMAP.md` and 16 bounded release profiles**
- [ ] **Step 3: Revalidate saved evidence against the exact source**
- [ ] **Step 4: Run focused Windows/release tests, complete regression, packaging, compilation, dependency, diff, artifact and secret checks**
- [ ] **Step 5: Obtain independent review, commit atomically, recheck the remote parent lease, and publish a stacked draft only if the expected head is unchanged**
