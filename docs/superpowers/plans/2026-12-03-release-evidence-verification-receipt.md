# Release Evidence Verification Receipt Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persist and independently bind the strict release-evidence verifier receipt through both Windows distribution review boundaries.

**Architecture:** Add one exact inner-manifest artifact. Each standalone reviewer reads it with bounded path-stable handling, validates its complete schema and false authority, and requires its report digest and source fingerprint to equal the independently read saved evidence.

**Tech Stack:** Python 3, pytest, PowerShell 7, GitHub Actions, JSON/SHA-256 artifact manifests.

**Spec:** `docs/superpowers/specs/2026-12-03-release-evidence-verification-receipt-design.md`

## Global Constraints

- Keep every application/package/installer version below 1.0.
- Preserve OFF-by-default engagement and optional AI, limits, account checks, fail-closed exits and independent emergency stop.
- Add no dependency, network access, credentials, funds movement or release authority.
- Keep progress at 38% exact weighted, roughly 40% with 30–45% uncertainty, and 0/9 accepted stages.
- Treat all generated evidence as synthetic/offline consistency evidence only.

## Review Focus

- Receipt bytes can be valid JSON while a duplicate key hides promoted authority; duplicate keys must reject.
- Receipt path can be rebound after open; final public-path identity must still match the retained descriptor.
- Receipt and report can each match their manifest rows while disagreeing with each other; the report digest and source fingerprint must match.
- An authority flag can be truthy but not exactly `true`; every authority field must be exactly `false`.
- The owner review can receive a self-consistent substituted receipt and binding; the independently read manifest and report tuple must prevent acceptance.

---

### Task 1: Distribution receipt boundary

**Files:**
- Modify: `tests/test_windows_distribution_binding_review.py`
- Modify: `tools/windows_distribution_binding_review.py`

**Interfaces:**
- Consumes: receipt JSON emitted by `nexus.release_evidence` and saved-report byte/digest tuple.
- Produces: strict `_release_evidence_verification(path)` reader and receipt binding fields in `verify(...)` output.

- [ ] **Step 1: Write failing tests** for valid semantics plus malformed, duplicate, linked, rebound, oversized, promoted-authority, manifest-tuple and report-digest mismatch cases.
- [ ] **Step 2: Run the focused tests and verify failures identify the missing receipt boundary.**
- [ ] **Step 3: Implement bounded receipt reading, strict semantic validation and manifest/report binding.**
- [ ] **Step 4: Run the distribution-review tests and verify they pass.**

### Task 2: Owner receipt boundary

**Files:**
- Modify: `tests/test_windows_owner_profile_review.py`
- Modify: `tools/windows_owner_profile_review.py`

**Interfaces:**
- Consumes: independently read receipt, inner manifest, distribution binding and independently rehashed report tuple.
- Produces: owner review success only when every receipt tuple and semantic field agrees.

- [ ] **Step 1: Write failing tests** for owner semantic, tuple, digest, substitution, file-safety and missing-argument cases.
- [ ] **Step 2: Run focused owner tests and verify expected failures.**
- [ ] **Step 3: Implement independent receipt validation and aggregate result fields.**
- [ ] **Step 4: Run both reviewer suites and verify they pass.**

### Task 3: Windows workflow integration

**Files:**
- Modify: `tests/test_windows_installer_workflow.py`
- Modify: `.github/workflows/windows-release.yml`

**Interfaces:**
- Consumes: exact verifier stdout from one successful invocation.
- Produces: UTF-8 `release/release-evidence-verification.json`, exact manifest membership and both reviewer CLI arguments.

- [ ] **Step 1: Write failing workflow-contract tests** for durable receipt creation, same-file parsing, exact manifest inclusion, both reviewer arguments, final verification and upload.
- [ ] **Step 2: Run the workflow-contract tests and verify they fail.**
- [ ] **Step 3: Implement the bounded workflow handoff without rerunning the verifier.**
- [ ] **Step 4: Run workflow and reviewer tests and verify they pass.**

### Task 4: Version, roadmap and release evidence

**Files:**
- Modify: `pyproject.toml`
- Modify: `nexus/app.py`
- Modify: `installer/NexusOperative.iss`
- Modify: `tests/test_release_versioning.py`
- Modify: `nexus/release_roadmap.py`
- Generate: `ROADMAP.md`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Generate: `validation/release_trials_0_340_461.json`

**Interfaces:**
- Consumes: verified v0.340.461 source tree.
- Produces: synchronized pre-1.0 version and deterministic saved offline evidence.

- [ ] **Step 1: Write the failing version synchronization expectation for `0.340.461`.**
- [ ] **Step 2: Update version and durable roadmap surfaces without changing progress or accepted stages.**
- [ ] **Step 3: Regenerate ROADMAP and all 16 bounded offline profiles.**
- [ ] **Step 4: Strictly reverify saved evidence against the final source fingerprint.**

### Task 5: Whole-tree verification and publication

**Files:**
- Verify: entire repository

**Interfaces:**
- Consumes: exact final source tree.
- Produces: one atomic commit and reviewable stacked PR published with an expected-head lease.

- [ ] **Step 1: Run focused reviewer/workflow tests, full pytest, controller smokes, compile and dependency checks.**
- [ ] **Step 2: Build and inspect the wheel; run changed-line and committed-history secret/artifact scans.**
- [ ] **Step 3: Obtain independent whole-branch review and fix every Critical/Important finding with regression coverage.**
- [ ] **Step 4: Commit only the verified tree and publish from exact PR #146 head without moving shared branches.**
