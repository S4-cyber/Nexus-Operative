# Durable Ordering Guards Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prevent ordinary control-lock contention and pre-submission retained activity from producing misleading emergency or broker-paper evidence.

**Architecture:** Persist the existing independent intent before the existing ordinary control lock, then retain serialization for the SQLite halt and cleanup. Preserve the request journal's already validated submission marker in the detached review projection and compare its UTC wall-clock lower bound with canonical activity instants.

**Tech Stack:** Python 3.10+, FastAPI, SQLite, pytest.

**Spec:** `docs/superpowers/specs/2026-12-03-durable-ordering-guards-design.md`

## Global Constraints

- Keep engagement and optional AI OFF by default.
- Add no credential, provider, retry, order, funds, live, cloud, or release authority.
- Preserve reducing exits, account checks, limits, fail-closed behavior, the independent stop, seven tabs, and black/bright-purple bottom-right hover help.
- Keep the version below 1.0 and the progress baseline unchanged unless independently accepted scope changes.

## Review Focus

- Intent persistence must occur while another thread owns the ordinary trading lock.
- Intent failure must not skip the serialized SQLite halt or forward stop.
- A newer cut racing a reset must remain durable and dominant.
- Fractional canonical activity timestamps at the admission boundary must compare exactly.
- Legacy untimed requests must remain readable without receiving invented timing credit.

---

### Task 1: Emergency intent independence

**Files:**
- Modify: `tests/test_emergency_lane.py`
- Modify: `nexus/app.py`

**Interfaces:**
- Consumes: `_trading_control_lock`, `emergency_intent.persist`, `_complete_emergency_cut`.
- Produces: intent persistence independent of ordinary trading-control-lock acquisition.

- [ ] Write a regression that holds `_trading_control_lock`, launches the cut worker, and requires the retained intent before releasing the lock.
- [ ] Run the exact test and observe the pre-fix timeout failure.
- [ ] Move only path resolution and intent persistence before the lock; keep halt, stop, and audit serialized and preserve cleanup on persistence failure.
- [ ] Run the emergency-lane and reset-race suites.

### Task 2: Submission-admission lower-bound reconciliation

**Files:**
- Modify: `tests/test_broker_request_activity_review.py`
- Modify: `tests/test_paper_request_activity_acceptance.py`
- Modify: `nexus/broker_request_activity_review.py`
- Modify: `nexus/paper_request_activity_acceptance.py`

**Interfaces:**
- Consumes: validated request `submission_admission.evaluated_at`, canonical `occurred_at` and `updated_at` activity instants.
- Produces: `FILL_BEFORE_SUBMISSION_ADMISSION` and `ORDER_SNAPSHOT_BEFORE_SUBMISSION_ADMISSION` blockers plus mandatory aggregate fixture proof.

- [ ] Write direct fill/snapshot ordering regressions and complete-composition regression.
- [ ] Run them and observe false agreement on the pre-fix implementation.
- [ ] Preserve the detached submission marker, convert its bounded epoch to canonical UTC, and add exact lower-bound comparisons without changing legacy untimed behavior.
- [ ] Add a private negative fixture and strict public boolean validation.
- [ ] Run the broker request/activity and accepted-history suites.

### Task 3: Version, roadmap, evidence, and publication

**Files:**
- Modify synchronized version declarations and continuity documents.
- Regenerate: `ROADMAP.md`
- Create: `validation/release_trials_0_340_455.json`

**Interfaces:**
- Produces: one pre-1.0 review increment with exact saved evidence and no authority expansion.

- [ ] Bump all synchronized version declarations to `0.340.455` and document both guards without changing the progress estimate or gate denominator.
- [ ] Regenerate the roadmap from its read-only source.
- [ ] Run focused and complete regression, all required release profiles, independent saved-evidence verification, compilation, dependency checks, package build, artifact audit, and high-confidence secret scan.
- [ ] Obtain an independent review, fix material findings, verify the exact diff, commit atomically, and publish only with an exact expected-head lease.
