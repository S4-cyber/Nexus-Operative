# Windows Release-Evidence Byte Binding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bind the actual shipped `release-trial-evidence.json` bytes at both standalone Windows review boundaries.

**Architecture:** The distribution reviewer independently hashes one bounded stable file and records its byte tuple after matching the exact manifest row. The owner reviewer independently repeats the read and requires equality across its local observation, the manifest, and the strict distribution-binding record. Semantic release-evidence validation remains in the existing release-evidence workflow.

**Tech Stack:** Python 3.10+, argparse, pathlib/os/stat, SHA-256, pytest, GitHub Actions YAML, deterministic roadmap generator.

**Spec:** `docs/superpowers/specs/2026-12-03-windows-release-evidence-byte-binding-design.md`

## Global Constraints

- Version must remain below 1.0 and synchronize application, package, installer, roadmap, and saved-evidence surfaces at `0.340.459`.
- Preserve every false broker, native-Windows, market, funds, live, cloud, and release authority field.
- Do not parse or duplicate the release-trial evidence schema in the standalone reviewers.
- Do not add dependencies, provider calls, credentials, private retained evidence, UI controls, or editable parameters.
- Preserve OFF-by-default engagement, limits, account checks, fail-closed exits, independent emergency stop, seven beginner tabs, and black/bright-purple bottom-right hover help.
- Keep roadmap progress at weighted 38% (30–45%, low confidence) and 0/9 accepted stages.

## Review Focus

- File grows or changes metadata during hashing: the reader rejects the observation rather than publishing a partial digest.
- File is a symlink or has a second hard link: both reviewers reject it before granting file-bound evidence.
- Manifest row is valid but names bytes different from the local file: both reviewers reject the mismatch.
- Distribution record is internally valid but names bytes different from the owner's local file: owner review rejects the mismatch.
- Oversized evidence attempts memory or output amplification: the fixed 16 MiB bound rejects it without including file contents.

---

### Task 1: Distribution reviewer binds release-evidence bytes

**Files:**
- Modify: `tests/test_windows_distribution_binding_review.py`
- Modify: `tools/windows_distribution_binding_review.py`

**Interfaces:**
- Consumes: exact manifest entries from the existing `nexus.artifact_manifest` contract.
- Produces: strict distribution-binding fields `release_trial_evidence_bytes: int`, `release_trial_evidence_sha256: str`, and `release_trial_evidence_file_bound: bool`.

- [ ] **Step 1: Write failing distribution tests**

Add positive tuple/output assertions; manifest/file digest mismatch; symlink,
hardlink, empty and oversized file rejection; changed-during-read rejection where
portable; and CLI-required argument/forwarding coverage.

- [ ] **Step 2: Verify RED**

Run: `python -m pytest -q tests/test_windows_distribution_binding_review.py`

Expected: failures because `verify()` and `main()` do not accept or emit the new release-evidence byte binding.

- [ ] **Step 3: Implement the bounded distribution binding**

Add `MAX_RELEASE_EVIDENCE_BYTES`, `_release_evidence(path) -> tuple[int, str]`,
the two strict `verify()` inputs, exact manifest comparison, three result fields,
and required CLI argument.

- [ ] **Step 4: Verify GREEN**

Run: `python -m pytest -q tests/test_windows_distribution_binding_review.py`

Expected: all distribution-review tests pass.

- [ ] **Step 5: Commit**

Commit the tested distribution-review increment.

### Task 2: Owner reviewer independently rehashes release evidence

**Files:**
- Modify: `tests/test_windows_owner_profile_review.py`
- Modify: `tools/windows_owner_profile_review.py`

**Interfaces:**
- Consumes: Task 1's three strict distribution-binding fields and an independently observed `tuple[int, str]`.
- Produces: owner result field `release_trial_evidence_file_bound: bool` after local/binding/manifest equality.

- [ ] **Step 1: Write failing owner tests**

Extend the fixture and direct verifier call; assert positive file binding; reject
missing/false strict binding fields, changed local bytes, changed binding tuple,
changed manifest tuple, hardlink/symlink/empty/oversized files, and a CLI call
without or with the exact argument as appropriate.

- [ ] **Step 2: Verify RED**

Run: `python -m pytest -q tests/test_windows_owner_profile_review.py`

Expected: failures because the owner verifier does not accept the observed tuple or require the new strict fields.

- [ ] **Step 3: Implement owner-side independent binding**

Add the size bound, strict fields, `release_trial_evidence: tuple[int, str]`
validation and equality checks, output flag, required CLI argument, and independent
stable `_read_bytes` hashing.

- [ ] **Step 4: Verify GREEN**

Run: `python -m pytest -q tests/test_windows_owner_profile_review.py`

Expected: all owner-profile review tests pass.

- [ ] **Step 5: Commit**

Commit the tested owner-review increment.

### Task 3: Wire workflow/docs and synchronize v0.340.459 evidence

**Files:**
- Modify: `tests/test_windows_installer_workflow.py`
- Modify: `.github/workflows/windows-release.yml`
- Modify: `WINDOWS_ACCEPTANCE.md`
- Modify: `OWNER_PAPER_ACCEPTANCE.md`
- Modify: `pyproject.toml`
- Modify: `nexus/app.py`
- Modify: `installer/nexus.iss`
- Modify: `nexus/release_roadmap.py`
- Modify: `ROADMAP.md`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Create: `validation/release_trials_0_340_459.json`

**Interfaces:**
- Consumes: required CLI arguments from Tasks 1 and 2.
- Produces: exact workflow/manual command wiring, synchronized prerelease metadata, deterministic roadmap, and source-bound saved offline evidence.

- [ ] **Step 1: Write failing workflow/doc/version tests**

Require the workflow distribution command and documented owner command to pass
the exact release-evidence path; extend version/evidence expectations for
`0.340.459`.

- [ ] **Step 2: Verify RED**

Run: `python -m pytest -q tests/test_windows_installer_workflow.py tests/test_release_roadmap.py tests/test_version_sync.py`

Expected: workflow/doc/version assertions fail before wiring and synchronization.

- [ ] **Step 3: Wire commands and synchronize durable records**

Update the workflow and manual command, bump all canonical version surfaces,
record the bounded evidence-integrity change without changing progress or stage
acceptance, regenerate `ROADMAP.md`, then generate and verify the exact saved
release evidence.

- [ ] **Step 4: Verify the task contract**

Run: `python -m pytest -q tests/test_windows_distribution_binding_review.py tests/test_windows_owner_profile_review.py tests/test_windows_installer_workflow.py tests/test_release_roadmap.py tests/test_version_sync.py tests/test_release_evidence.py`

Expected: all selected tests pass with only documented platform skips/warnings.

- [ ] **Step 5: Commit**

Commit workflow, documentation, version, roadmap, and saved evidence together.

### Task 4: Exact-tree release verification and review

**Files:**
- Verify only; modify production/tests only for TDD-covered Critical or Important review findings.

**Interfaces:**
- Consumes: Tasks 1–3 complete tree.
- Produces: complete regression, release profiles, package/static/security evidence, and independent review findings.

- [ ] **Step 1: Run the complete Python regression**

Run the repository's complete pytest command and record exact pass/skip/failure counts.

- [ ] **Step 2: Run required release checks**

Run all 16 bounded release profiles, saved-evidence verification, deterministic
roadmap equality, compileall, dependency integrity, Portal JavaScript/controller
checks, CI inventory review, wheel build/metadata inspection, artifact audit, and
changed-file high-confidence secret scan.

- [ ] **Step 3: Request independent whole-branch review**

Review the exact diff from `113e7b8ed6ab3c9eed89d8e976865bb951538a0d`
against the spec, plan, safety boundaries, and Review Focus list.

- [ ] **Step 4: Resolve material findings with TDD and reverify**

Fix every Critical or Important finding in one red/green pass, rerun the complete
suite and required release checks, and record any deferred Minor finding.

- [ ] **Step 5: Commit final verified tree**

Create one coherent final local commit only after fresh verification evidence.
