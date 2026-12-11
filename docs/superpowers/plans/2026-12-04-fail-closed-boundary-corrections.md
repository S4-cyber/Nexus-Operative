# Fail-Closed Boundary Corrections Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prevent impossible zero-prefix fill chronology, polymorphic portable-observation strings, and packaged absent-root creation from bypassing existing fail-closed boundaries.

**Architecture:** Make three minimal changes at their current validation/launcher boundaries. Reuse all existing review reasons, emergency activation semantics, and public authority denials; introduce no dependency or UI surface.

**Tech Stack:** Python 3.11+, pytest, SQLite-backed retained fixtures, portable launcher.

**Spec:** `docs/superpowers/specs/2026-12-04-fail-closed-boundary-corrections-design.md`

## Global Constraints

- Engagement and optional AI remain OFF by default; preserve limits, account checks, reducing exits, fail-closed behavior and independent emergency stop.
- Add no button or modifiable parameter; preserve seven tabs and black/bright-purple bottom-right hover help.
- Grant no provider, broker, account, funds, live, cloud, release or owner authority.
- Keep progress at 38% exact weighted and 0/9 accepted stages.

## Review Focus

- Zero snapshot after a unique first fill must block normalization and composed agreement.
- Zero snapshot at or before the first fill must remain admissible.
- Duplicate first cumulative boundaries must remain unevaluated rather than guessed.
- Equality/hash-forging string keys and scalar values must fail before serialization or arithmetic.
- Packaged emergency launch with an absent selected root must reach priority before root creation.

---

### Task 1: Zero-prefix fill chronology

**Files:**
- Modify: `tests/test_broker_activity_review.py`
- Modify: `tests/test_broker_request_activity_review.py`
- Modify: `nexus/broker_activity_review.py`

**Interfaces:**
- Consumes: `_snapshot_fill_boundary(order, fills)` retained review helper.
- Produces: the existing `SNAPSHOT_CUMULATIVE_FILL_TIME_DISAGREEMENT` blocker for an impossible zero-origin snapshot.

- [x] Add direct and composed tests for a zero-filled snapshot strictly after the unique first greater cumulative fill, plus equal/earlier and duplicate-successor controls.
- [x] Run the new tests and confirm the impossible-order cases fail while controls pass.
- [x] Admit zero quantity as an empty exact prefix when average price is absent; keep average comparison disabled for zero quantity.
- [x] Run both broker review files and confirm all pass with byte-identical journals.

### Task 2: Exact portable observation strings

**Files:**
- Modify: `tests/test_portable_paper_observation.py`
- Modify: `tests/test_paper_observation_review.py`
- Modify: `nexus/portable_paper_observation.py`

**Interfaces:**
- Consumes: `validate(value) -> dict` and `PAPER_OBSERVATION_INVALID`.
- Produces: exact built-in-key/scalar validation before equality, parsing, hashing and serialization.

- [x] Add unit regressions for equality/hash-forging keys and source/digest/amount strings, plus a retained-review integration rejection.
- [x] Run the new tests and confirm the forged inputs are accepted on the baseline.
- [x] Require exact built-in string types for mapping keys and every consumed string scalar before use.
- [x] Run both portable observation suites and confirm all pass.

### Task 3: Packaged absent-root emergency activation

**Files:**
- Modify: `tests/test_emergency_cut_tool.py`
- Modify: `portable/desktop.py`

**Interfaces:**
- Consumes: `desktop.main(["--emergency-stop"])` and `emergency_cut_tool.main([data_root])`.
- Produces: non-mutating emergency root selection; ordinary desktop configuration remains unchanged.

- [x] Add a launcher regression that records root existence when emergency priority is requested and requires it to be absent.
- [x] Run the new test and confirm it fails because ordinary `configure()` creates the root first.
- [x] Select/resolve the emergency root without creating it and bypass ordinary configuration only for `--emergency-stop`.
- [x] Run emergency/portable launcher tests; the complete packaged-paper-tools source smoke remains blocked before emergency dispatch by the pre-existing quote-evidence self-test and requires hosted EXE coverage.

### Task 4: Release evidence, versioning and publication

**Files:**
- Modify: all existing app/package/installer version surfaces.
- Modify: `AGENTS.md`, `ROADMAP.md`, `VERSIONING.md`, `LAUNCH_DRIVE.md`, `nexus/release_roadmap.py`.
- Create: `validation/release_trials_0_340_476.json` through the existing evidence generator.

**Interfaces:**
- Consumes: the repository's exact version/evidence scripts and hosted expected-head publication boundary.
- Produces: one reviewable v0.340.476 commit/tree and exact-source CI runs.

- [x] Update consumer-owned fixture/release schemas only where a mandatory report changes; otherwise leave schemas unchanged.
- [x] Synchronize 0.340.476 version surfaces and durable roadmap without changing accepted-stage/progress claims.
- [x] Run focused suites, full regression shards, all bounded profiles, saved-evidence verification, local Windows/installer/browser contracts, build and dependency checks; retain hosted native Windows, installer, Gitleaks and browser evidence as explicit publication gates.
- [x] Independently review the exact diff and verify the remote development head still matches the recorded lease.
- [ ] Commit atomically and publish a review branch/PR without force push or development-branch overwrite.
