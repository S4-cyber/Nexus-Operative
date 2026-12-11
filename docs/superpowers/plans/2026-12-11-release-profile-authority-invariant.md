# Release Profile Authority Invariant Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reject every nested promotion of an offline-only release authority before a profile or saved evidence can pass.

**Architecture:** Keep exact profile-schema validation unchanged, then run one iterative, cycle-safe traversal over exact dictionaries and lists. The release consumer owns the eleven denied field names independently of producer constants, while `release_evidence.verify` continues to reuse the stricter profile consumer.

**Tech Stack:** Python 3.12, pytest, JSON saved-evidence fixtures.

**Spec:** `docs/superpowers/specs/2026-12-11-release-profile-authority-invariant-design.md`

## Global Constraints

- Keep every engagement, live-order, funds, provider, account, release, retry, and reset permission OFF by default.
- Do not add network access, external dependencies, UI controls, or editable parameters.
- Keep version below 1.0 and retain the exact 38% weighted / 0-of-9 accepted roadmap baseline.
- Preserve fixed privacy-safe diagnostics and exact built-in container checks.

## Review Focus

- A nested authority value of `1` must fail because it is not the exact `False` singleton.
- A producer authority-list monkeypatch must not relax the consumer-owned invariant.
- A direct cyclic built-in container must terminate and reject a reachable promotion.
- A dictionary subclass must not execute overridden traversal methods.
- Saved JSON evidence must surface only the existing fixed profile-failure boundary.

---

### Task 1: Consumer-owned nested authority denial

**Files:**
- Modify: `tests/test_release_trials.py`
- Modify: `tests/test_release_evidence.py`
- Modify: `nexus/release_trials.py`

**Interfaces:**
- Consumes: `_validate(profile: str, result: dict) -> None`
- Produces: a final fixed-code denial for nested offline authority promotion.

- [x] **Step 1: Write the failing tests**

Add table-driven real-report mutations for all eleven authority names, a
producer-constant monkeypatch, a cyclic exact-container case, and saved report
verification.

- [x] **Step 2: Run tests to verify they fail**

Run: `python -m pytest -q tests/test_release_trials.py tests/test_release_evidence.py -k 'nested_authority or consumer_owned'`

Expected: the promotion cases reach validation without the required fixed-code rejection.

- [x] **Step 3: Implement the minimal final invariant**

Add an iterative exact-dict/list walker in `nexus/release_trials.py`, backed by
a private immutable field set, and invoke it after profile-specific validation.

- [x] **Step 4: Run focused and full verification**

Run the focused tests, complete release-trial/evidence modules, required saved
profiles, release profiles, packaging, security scans, and exact project suite.

- [ ] **Step 5: Commit**

Commit the verified coherent version/roadmap/evidence increment atomically.

### Task 2: Version, roadmap, and durable evidence synchronization

**Files:**
- Modify: `pyproject.toml`, `nexus/app.py`, `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`, `ROADMAP.md`
- Modify: `AGENTS.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`
- Create: `validation/release_trials_0_340_507.json`

**Interfaces:**
- Consumes: the green invariant and final source tree.
- Produces: version `0.340.507` plus independently verified saved evidence.

- [x] **Step 1: Update version and current-hardening source**

Synchronize prerelease version declarations and describe only the observed
bounded M9 evidence-integrity result; do not change roadmap weights or accepted stages.

- [x] **Step 2: Regenerate deterministic roadmap output**

Run the repository's roadmap generator and require byte equality with `ROADMAP.md`.

- [x] **Step 3: Generate and independently verify final saved evidence**

Run all sixteen bounded profiles against the final source fingerprint, then
verify the saved bytes with `nexus.release_evidence`.

- [ ] **Step 4: Verify package and publish with an expected-head lease**

Build/import the wheel, inspect installer/browser/Windows contracts, scan the
candidate, commit, confirm the remote parent is unchanged, then publish a new
stacked draft PR without modifying PR #194 or development.
