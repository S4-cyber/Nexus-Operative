# Recovery Process-Control Groups Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Preserve nested `KeyboardInterrupt` and `SystemExit` leaves through the resolved-unknown POST recovery boundary and map them to a fixed CLI failure.

**Architecture:** Add a Python-3.10-compatible private iterative classifier for native exception groups, consult it at both broad recovery catches and the CLI boundary, and bind the behavior into the existing disposable recovery fixture and release validator. Ordinary grouped exceptions retain the existing cold-replay semantics.

**Tech Stack:** Python 3.10+, pytest, existing SQLite recovery fixture and release-trial framework.

**Spec:** `docs/superpowers/specs/2026-12-02-recovery-process-control-groups-design.md`

## Global Constraints

- No new dependency, provider access, credential access, account access, order routing, funds movement, cloud deployment or release authority.
- Preserve the Python `>=3.10` floor and use no Python 3.11-only syntax.
- No UI control or editable parameter changes.
- Keep all broker/live/funding/release authority flags false and roadmap acceptance at 0/9.

## Review Focus

- A nested mixed group containing ordinary errors plus `KeyboardInterrupt` must re-raise the original group before a recovery append.
- The same group after a durable append must remain observable while the append stays durable and non-rearmable.
- Either cold receipt read must preserve a nested `SystemExit` group.
- An ordinary `ExceptionGroup` after commit must still permit exact cold acknowledgement replay.
- Python 3.10 import and bare-signal behavior must remain unchanged.

---

### Task 1: Pin grouped process-control recovery semantics

**Files:**
- Modify: `tests/test_paper_provider_post_recovery.py`
- Modify: `nexus/paper_provider_post_recovery.py`

**Interfaces:**
- Produces: `_contains_process_control(error: BaseException) -> bool`
- Preserves: `recover(...)`, `_recover(...)`, `main()` public behavior and signatures

- [ ] **Step 1: Write failing direct tests**

Add Python-3.11+-guarded tests for nested mixed process-control groups before
commit, after commit, on receipt calls one and two, and at the CLI boundary.
Add an ordinary `ExceptionGroup` lost-acknowledgement case that must still
return the cold-replayed success result.

- [ ] **Step 2: Run the focused tests and verify RED**

Run: `.venv/bin/python -m pytest -q tests/test_paper_provider_post_recovery.py -k 'group'`

Expected: process-control group cases fail because the group is collapsed or
escapes the CLI; the ordinary group case documents current replay semantics.

- [ ] **Step 3: Implement the classifier and boundary handling**

Add `_contains_process_control(error: BaseException) -> bool` using a
conditional built-in group type and iterative leaf inspection.  Consult it in
both `except BaseException as error` recovery catches.  Refactor `main()` to
map only the existing ordinary failure allowlist or a positive classifier
result to the fixed status-2 failure, re-raising unrelated base exceptions.

- [ ] **Step 4: Run the direct recovery module**

Run: `.venv/bin/python -m pytest -q tests/test_paper_provider_post_recovery.py`

Expected: all tests pass.

### Task 2: Bind grouped process control into saved release evidence

**Files:**
- Modify: `nexus/paper_provider_post_recovery.py`
- Modify: `nexus/release_trials.py`
- Modify: `tests/test_release_trials.py`

**Interfaces:**
- Extends: `fixture_report()` with group-runtime and group-preservation fields
- Extends: pacing-profile `POST_RECOVERY_FENCES` validation

- [ ] **Step 1: Write failing release-validator tests**

Require supported Python 3.11+ pacing evidence to reject false grouped
process-control preservation while leaving every authority field false.

- [ ] **Step 2: Run focused release tests and verify RED**

Run: `.venv/bin/python -m pytest -q tests/test_release_trials.py -k 'post_recovery'`

Expected: failure because the fixture and validator do not yet expose the new
evidence.

- [ ] **Step 3: Extend the isolated fixture and validator**

Use per-call subclasses only.  Exercise nested mixed groups after the durable
write and during each receipt read, require the durable append exactly once,
and publish no exception text or private identity.  Require the new supported
runtime fields in `_validate('pacing', ...)`.

- [ ] **Step 4: Run affected recovery and release suites**

Run: `.venv/bin/python -m pytest -q tests/test_paper_provider_post_recovery.py tests/test_release_trials.py -k 'post_recovery or process_control'`

Expected: all selected tests pass.

### Task 3: Synchronize prerelease evidence and documentation

**Files:**
- Modify: `pyproject.toml`
- Modify: `nexus/app.py`
- Modify: `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Regenerate: `ROADMAP.md`
- Create: `validation/release_trials_0_340_436.json`

**Interfaces:**
- Produces: synchronized prerelease `0.340.436`
- Produces: source-fingerprinted 16-profile saved evidence

- [ ] **Step 1: Update version and durable roadmap history**

Describe only nested process-control preservation, its Python-runtime boundary,
and unchanged safety/acceptance authority.

- [ ] **Step 2: Run focused version, roadmap and release-profile tests**

Run the repository's version-sync, deterministic-roadmap, recovery, release
trial and saved-evidence checks.

- [ ] **Step 3: Generate and verify saved evidence**

Run `python -m nexus.release_trials --expected-version 0.340.436` and
`python -m nexus.release_evidence` against the resulting report.

- [ ] **Step 4: Run complete regression, packaging and security checks**

Run both deterministic pytest shards, compileall, dependency integrity,
roadmap equality, portal/controller smokes, CI inventory tests, wheel build and
changed-file secret/private-key scans.

- [ ] **Step 5: Commit and publish only with an unchanged expected parent**

Commit the coherent increment, independently review it, recheck the remote
head, then publish to a review branch with `force=false` or an exact-head lease.
