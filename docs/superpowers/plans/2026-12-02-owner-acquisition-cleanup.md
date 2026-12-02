# Owner Acquisition Cleanup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make all four broker-paper owner acquisitions close and release every acquired resource without masking original process control.

**Architecture:** A small shared helper performs ordered, attempt-all cleanup and returns the first cleanup failure. Each owner protects process-claim acquisition, applies the existing process-control precedence helper, and otherwise preserves fail-closed cleanup priority.

**Tech Stack:** Python 3.10+, local file descriptors and OS locks, pytest, deterministic JSON release evidence.

**Spec:** `docs/superpowers/specs/2026-12-02-owner-acquisition-cleanup-design.md`

## Global Constraints

- No provider, credential, account, funds, live, cloud, paid, or release action.
- Preserve OFF defaults, risk/account gates, reducing exits, independent emergency stop, seven beginner tabs, and black/bright-purple bottom-right help.
- Keep version below 1.0 and progress at exact 38% weighted (30–45%, low confidence), 0/9 accepted stages.
- Keep Python 3.10 import compatibility and condition native group evidence on Python 3.11+.
- Publish no private path, identity, exception text, or retained market evidence.

## Review Focus

- Claim acquisition publishes its key and then raises process control: the exact error escapes and the key is released.
- Validation raises nested process control while release raises after real release: the descriptor closes first and the exact group escapes.
- Descriptor close fails before real close: release is still attempted and the acquisition remains a hard failure.
- Both close and release fail: the first cleanup failure has priority without skipping the second action.
- Ordinary `OSError` acquisition failures retain each module's fixed busy/unavailable diagnostic when cleanup succeeds.

---

### Task 1: Shared ordered acquisition cleanup

**Files:**
- Modify: `nexus/local_owner_scope.py`
- Test: `tests/test_broker_owner_scope.py`

**Interfaces:**
- Produces: `close_owner_resources(descriptor, process_owner) -> BaseException | None`.
- Consumes: an optional opened descriptor and `ProcessOwnerClaim`.

- [ ] Write direct red tests for close/release attempt order and dual cleanup failure.
- [ ] Run the direct tests and observe the helper is absent.
- [ ] Implement the minimal attempt-all close-before-release helper.
- [ ] Run the direct tests green.

### Task 2: Four actual owner boundaries

**Files:**
- Modify: `nexus/paper_provider_post_budget.py`
- Modify: `nexus/paper_provider_read_budget.py`
- Modify: `nexus/paper_read_pacing.py`
- Modify: `nexus/alpaca_activity_sse_cursor_store.py`
- Test: `tests/test_owner_acquisition_cleanup.py`

**Interfaces:**
- Consumes: `close_owner_resources(...)` and `preserve_process_control_after_finalization_failure(...)`.
- Produces: identical cleanup and exception precedence at all four owner `__enter__` boundaries.

- [ ] Write red parametrized integration tests for acquire-after-publish and post-lock validation failures across all four owners.
- [ ] Run them and observe leaked claim/descriptor or masked process control.
- [ ] Protect claim acquisition and call the shared helper from each `except BaseException` path.
- [ ] Run the integration tests and all four owner modules green.

### Task 3: Mandatory evidence, version, and durable roadmap

**Files:**
- Create: `nexus/owner_acquisition_evidence.py`
- Modify: `nexus/release_trials.py`
- Modify: `tests/test_release_trials.py`
- Modify: `pyproject.toml`, `nexus/app.py`, `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`, `AGENTS.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`, `ROADMAP.md`
- Create: `validation/release_trials_0_340_440.json`

**Interfaces:**
- Consumes: the four corrected owner boundaries.
- Produces: an exact-schema authority-free ownership-acquisition fixture bound into the mandatory pacing profile.

- [ ] Write red schema, false-treatment, runtime-group, and authority-mutation tests.
- [ ] Implement isolated disposable evidence for all four owners with no provider or credential access.
- [ ] Synchronize version `0.340.440`, roadmap, durable docs, and saved 16-profile evidence.
- [ ] Run focused tests, both complete regression shards, evidence verification, packaging, secret scans, and applicable hosted CI inspection.
- [ ] Obtain independent review, commit, and publish only after the exact v0.340.439 parent lease and hosted predecessor status are rechecked.
