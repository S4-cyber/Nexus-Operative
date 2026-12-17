# Cross-Version Installer Upgrade Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce strict exact-source evidence for a pinned prior-installer in-place upgrade while retaining every external authority as false.

**Architecture:** The Windows workflow builds a pinned historical installer into runner-temporary/private paths. The installer smoke uses a separate disposable upgrade profile, and existing strict reviewers bind the prior commit/version/hash and upgrade preservation results through the public distribution evidence.

**Tech Stack:** Python 3.12, pytest, PowerShell 7, PyInstaller 6, Inno Setup 6, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-17-cross-version-installer-upgrade-design.md`

## Global Constraints

- Keep all engagement, broker, live, funds, cloud and release authority OFF/false.
- Do not upload or manifest the historical installer.
- Preserve existing current-version fresh install, reinstall, recovery and uninstall checks.
- Keep every phase and child timeout finite; do not add retries.
- Keep the nine-stage denominator and 38% weighted progress baseline unchanged.

## Review Focus

- Historical build accidentally imports current source: require pinned version/commit and installed old version before upgrade.
- Upgrade succeeds but saved choices change: require exact settings and journal hashes across the current install.
- Current install leaves the old executable: require upgraded executable hash equals the current standalone hash.
- Historical installer leaks into release: exact upload-set tests must exclude it.
- Upgrade evidence is self-consistent but not source-bound: strict downstream reviewers must bind prior commit/version/installer hash.

---

### Task 1: Define failing upgrade contracts

**Files:**
- Modify: `tests/test_windows_installer_workflow.py`
- Modify: `tests/test_windows_installer_result_review.py`
- Modify: `tests/test_windows_distribution_binding_review.py`
- Modify: `tests/test_windows_owner_profile_review.py`

**Interfaces:**
- Consumes: current strict phase/result/distribution schemas.
- Produces: fixed prior provenance and cross-version upgrade assertions.

- [ ] Add behavior assertions for the historical build, five upgrade phases, exact preservation booleans and prior provenance.
- [ ] Run the focused tests and observe failures caused by missing upgrade behavior.

### Task 2: Implement historical build and upgrade rehearsal

**Files:**
- Modify: `.github/workflows/windows-release.yml`
- Modify: `tools/windows_installer_smoke.ps1`

**Interfaces:**
- Consumes: pinned source `5660ec19d66af6401d3bd4e6c271b6e8dc2bf461`, prior version `0.340.252`.
- Produces: strict installer result fields and phase evidence.

- [ ] Build the pinned executable/installer only in private runner paths.
- [ ] Run prior install/start, current upgrade/upgraded start and upgrade uninstall in separate disposable directories.
- [ ] Require exact settings/journal preservation and current executable identity.
- [ ] Run the focused workflow tests to green.

### Task 3: Bind strict reviewed evidence

**Files:**
- Modify: `tools/windows_installer_phase_review.py`
- Modify: `tools/windows_installer_result_review.py`
- Modify: `tools/windows_distribution_binding_review.py`
- Modify: `tools/windows_owner_profile_review.py`

**Interfaces:**
- Consumes: Task 2 result and phase fields.
- Produces: reviewed cross-version upgrade evidence with no external authority.

- [ ] Extend exact schemas and provenance checks without accepting unknown fields.
- [ ] Run reviewer tests to green, including altered commit/version/hash and false preservation cases.

### Task 4: Synchronize prerelease evidence and documentation

**Files:**
- Modify: `pyproject.toml`, `nexus/__init__.py`, `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`, `ROADMAP.md`, `AGENTS.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`
- Create: `validation/release_trials_0_340_535.json`

**Interfaces:**
- Consumes: completed upgrade implementation.
- Produces: synchronized 0.340.535 source and saved evidence.

- [ ] Bump to 0.340.535 and describe the limited D1/M1 evidence accurately.
- [ ] Regenerate deterministic roadmap and all release profiles.
- [ ] Run focused tests, full local regression, compilation, JS syntax, dependency consistency, saved-evidence verification and secret scan.

### Task 5: Publish with expected-head lease

**Files:** exact verified patch only.

**Interfaces:**
- Consumes: exact remote head `f4ed98fb7af72e92398ea5cec47598e041dcc0f5`.
- Produces: one reviewable commit on PR #209's branch.

- [ ] Independently review the final diff and verification evidence.
- [ ] Recheck remote head, create commit/tree and advance the branch only with an expected-head lease.
- [ ] Observe exact-head hosted CI; leave long Windows work running if necessary and record the precise handoff.
