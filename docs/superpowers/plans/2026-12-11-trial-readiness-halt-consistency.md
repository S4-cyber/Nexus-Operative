# Trial Readiness Halt Consistency Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fail closed when a trial-readiness order recovery snapshot disagrees about halt, ordinary command capacity, or new/lifecycle intent authority.

**Architecture:** Extend the existing exact-schema validation in `trial_readiness.build()` to consume the authoritative halted and new-intent booleans and recompute their required values from primitive capacity fields.  Keep the public readiness schema and runtime order gateway unchanged.

**Tech Stack:** Python 3.11/3.12, pytest, existing Nexus durable-order and release-evidence tooling.

**Spec:** `docs/superpowers/specs/2026-12-11-trial-readiness-halt-consistency-design.md`

## Global Constraints

- No provider access, credential access, trading, wagers, funds movement, paid infrastructure, or automatic retry.
- Engagement and money movement remain OFF by default.
- No new button or modifiable parameter; existing tabs and hover help remain unchanged.
- Version remains below 1.0 and the roadmap baseline remains 38% exact weighted with 0/9 accepted stages.

## Review Focus

- `halted=True` paired with lifecycle intake: reject before any readiness room is published.
- `halted=False` paired with disabled lifecycle intake despite ordinary room: reject as an inconsistent snapshot.
- New-intent authority inconsistent with ordinary intent room: reject.
- Non-boolean authority fields: reject rather than applying truthiness.
- A real halted gateway: retain read-only behavior and report no immediate or sustained room.

---

### Task 1: Pin the inconsistent snapshot boundary

**Files:**
- Modify: `tests/test_trial_readiness.py`
- Modify: `nexus/trial_readiness.py`

**Interfaces:**
- Consumes: `DurableOrderGateway.recovery_report() -> dict`
- Produces: existing `trial_readiness.build(...) -> dict` or `TRIAL_READINESS_ORDER_CAPACITY_INVALID`

- [x] Add parameterized tests for inconsistent and non-boolean halt/new-intent/lifecycle fields.
- [x] Run the focused tests and observe false acceptance or the wrong failure before production changes.
- [x] Extract and validate exact booleans in `build()` and require the two derived capacity contracts.
- [x] Update controlled fixture reports to mirror the complete production schema.
- [x] Run the focused readiness and execution-capacity modules.

### Task 2: Synchronize prerelease evidence

**Files:**
- Modify: `pyproject.toml`
- Modify: `nexus/__init__.py`
- Modify: `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`
- Regenerate: `ROADMAP.md`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Modify: version/evidence tests and `validation/release_trials_0_340_505.json`

**Interfaces:**
- Produces: version `0.340.505` and source-fingerprinted saved evidence.

- [x] Synchronize version and durable roadmap text without changing the progress estimate.
- [x] Generate all required bounded release profiles and independently verify saved evidence.
- [x] Run focused version, roadmap, release, Windows/installer/browser, security, and full regression profiles.
- [x] Audit the candidate tree and wheel, then commit only after fresh evidence is green.
