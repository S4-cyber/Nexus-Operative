# Owner Finalization Process-Control Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Preserve exact process-control exceptions when provider-budget owner finalization simultaneously fails, and bind that composed treatment into mandatory release evidence.

**Architecture:** A small shared exception-precedence helper keeps Python 3.10 compatibility and is called only after `_PostOwnership` completes validation and cleanup. Actual interruption and recovery paths supply behavioral evidence; release fixtures and the uncertainty matrix publish only exact booleans.

**Tech Stack:** Python 3.10+, SQLite-backed local journals, pytest, deterministic JSON release evidence.

**Spec:** `docs/superpowers/specs/2026-12-02-owner-finalization-process-control-design.md`

## Global Constraints

- No provider, credential, account, funds, live, cloud, paid, or release action.
- Preserve OFF defaults, risk/account gates, reducing exits, independent emergency stop, seven beginner tabs, and black/bright-purple bottom-right help.
- Keep version below 1.0 and progress at exact 38% weighted (30–45%, low confidence), 0/9 accepted stages.
- Keep Python 3.10 import compatibility and condition native group evidence on Python 3.11+.
- Publish no private identity, path, exception text, or retained market evidence.

## Review Focus

- Bare `KeyboardInterrupt` plus owner replacement must preserve exact object identity and conservative journal state.
- `SystemExit(0)` plus owner replacement must not become an apparent successful exit.
- Nested mixed `BaseExceptionGroup` plus owner replacement must preserve the exact group iteratively.
- An ordinary body exception plus owner replacement must still report the owner-integrity denial.
- Validation, descriptor close, and process-owner release must all be attempted exactly once even when one fails.

---

### Task 1: Shared owner-finalization precedence

**Files:**
- Modify: `nexus/process_control.py`
- Modify: `nexus/paper_provider_post_budget.py`
- Test: `tests/test_paper_provider_post_budget.py`

**Interfaces:**
- Produces: `preserve_process_control_after_finalization_failure(active_error, finalization_error) -> bool`; true makes `__exit__` return false so Python propagates the exact active traceback.
- Consumes: existing `contains_process_control(error)` and `_PostOwnership.__exit__` arguments.

- [ ] Write direct ownership tests for bare, zero-status exit, nested grouped process control, and ordinary failure precedence.
- [ ] Run the new tests and observe owner replacement incorrectly masks process control.
- [ ] Add the shared helper and make `_PostOwnership.__exit__` collect cleanup failures before applying precedence.
- [ ] Run the direct ownership tests and the complete provider-budget module green.

### Task 2: Actual interruption and recovery composition

**Files:**
- Modify: `nexus/paper_provider_post_interruption.py`
- Modify: `nexus/paper_provider_post_recovery.py`
- Test: `tests/test_paper_provider_post_interruption.py`
- Test: `tests/test_paper_provider_post_recovery.py`

**Interfaces:**
- Consumes: corrected `_PostOwnership` behavior from Task 1.
- Produces: fixture booleans for owner-finalization process-control preservation in both command paths.

- [ ] Write command-level tests that inject owner corruption with bare and grouped process control at a receipt boundary.
- [ ] Run the tests and observe the original process-control object is replaced.
- [ ] Add isolated per-call fixture subclasses that exercise the same composed boundary without global method replacement.
- [ ] Run interruption, recovery, process-control, and concurrency fixture tests green.

### Task 3: Mandatory evidence, version, and durable roadmap

**Files:**
- Modify: `nexus/paper_transport_uncertainty_matrix.py`
- Modify: `nexus/release_trials.py`
- Modify: `tests/test_paper_transport_uncertainty_matrix.py`
- Modify: `tests/test_release_trials.py`
- Modify: `pyproject.toml`, `nexus/app.py`, `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`, `AGENTS.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`, `ROADMAP.md`
- Create: `validation/release_trials_0_340_438.json`

**Interfaces:**
- Consumes: exact interruption/recovery fixture booleans from Task 2.
- Produces: versioned 16-profile saved evidence and an exact-schema uncertainty-matrix check.

- [ ] Write schema and negative-mutation tests for false, non-boolean, missing, unknown, and runtime-group mismatch cases.
- [ ] Run the new release/matrix tests and observe the absent fields fail.
- [ ] Thread the exact booleans through fixtures, validators, matrix checks, and all prerelease version surfaces.
- [ ] Regenerate `ROADMAP.md` and `validation/release_trials_0_340_438.json`; independently verify the saved report against the final source.
- [ ] Run affected modules, complete deterministic regression, compile/dependency/smoke/CI-inventory checks, wheel build, and public-repository/secret scans.
- [ ] Obtain independent whole-branch review, fix any blocker, commit the coherent versioned increment, publish with an exact expected-head lease, and inspect hosted CI.
