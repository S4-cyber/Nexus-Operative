# Interrupted POST Terminal Recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bind exact terminal original-ID evidence to interrupted paper POST reconciliation while preserving every fail-closed retry, capacity, cooldown, live-action, and release guard.

**Architecture:** Extend the existing append-only recovery event with an exact blocked-outcome discriminator. Propagate that discriminator through recovery, review, activity binding, the uncertainty matrix, and release trials; keep interruption itself and all provider IO unchanged.

**Tech Stack:** Python 3.11+, SQLite journals, pytest, existing Nexus release-evidence tooling.

**Spec:** `docs/superpowers/specs/2026-12-01-interrupted-post-terminal-recovery-design.md`

## Global Constraints

- Version remains below 1.0.
- No new dependency, service, credential, UI control, live order, or money movement.
- Recovery never retries, rearms, reclaims capacity, shortens cooldown, or rewrites history.
- Only exact terminal evidence for the original client ID can clear the review latch.
- Windows fixture portability must not weaken production identity or private-output checks.

## Review Focus

- Nonterminal request evidence must leave both journals byte-stable.
- A blocked-outcome mismatch must fail review and activity binding.
- A duplicate recovery must be rejected without changing capacity or history.
- Recovered interruption must not satisfy binding with missing or mismatched activity.
- Windows open-file replacement denial must be recognized as a stronger fail-closed fixture outcome.

---

### Task 1: Cross-platform interruption output tests

**Files:**
- Modify: `tests/test_paper_provider_post_interruption.py`

**Interfaces:**
- Consumes: `_write_private_output()` and its existing identity checks.
- Produces: portable assertions that still require private create-only output and fail-closed replacement handling.

- [ ] Make the two hosted Windows failures reproducible from their exact logs.
- [ ] Skip only the unsupported POSIX mode assertion and only a replacement mutation Windows denies.
- [ ] Run the focused interruption tests and confirm Linux behavior remains exercised.

### Task 2: Exact interrupted recovery boundary

**Files:**
- Modify: `nexus/paper_provider_post_budget.py`
- Modify: `nexus/paper_provider_post_recovery.py`
- Modify: `tests/test_paper_provider_post_recovery.py`

**Interfaces:**
- Consumes: `PaperProviderPostBudget.recover_resolved_unknown(...)` and locked request snapshots.
- Produces: append-only recovery records with `blocked_outcome` in `{OUTCOME_UNKNOWN, INTERRUPTED_UNKNOWN}` and a proof containing `submission_attempt_marked=True`.

- [ ] Add failing tests for terminal recovery, nonterminal denial, and no attempt-capacity reclaim.
- [ ] Run the focused tests and confirm the old source gate rejects interrupted state.
- [ ] Implement the minimal enumerated recovery extension and exact receipt replay.
- [ ] Run the focused tests to green.

### Task 3: Review and activity binding

**Files:**
- Modify: `nexus/paper_provider_post_review.py`
- Modify: `nexus/paper_provider_post_activity_review.py`
- Modify: `tests/test_paper_provider_post_review.py`
- Modify: `tests/test_paper_provider_post_activity_review.py`

**Interfaces:**
- Consumes: recovery history keyed by blocked attempt head and blocked outcome.
- Produces: exact recovered-interruption counts and complete status only for exact terminal activity agreement.

- [ ] Add failing exact-match, mismatch, duplicate, and unrecovered-interruption tests.
- [ ] Implement outcome-aware recovery indexing and binding.
- [ ] Run both focused review suites to green.

### Task 4: Acceptance surfaces and release evidence

**Files:**
- Modify: `nexus/paper_provider_post_interruption.py`
- Modify: `nexus/paper_transport_uncertainty_matrix.py`
- Modify: `nexus/release_trials.py`
- Modify: corresponding tests, version files, roadmap source, and durable release documents.

**Interfaces:**
- Consumes: exact recovered-interruption review and activity evidence.
- Produces: `post_interrupted_terminal_recovery_bound` with unchanged accepted-stage denominator.

- [ ] Add failing fixture, matrix-schema, and release-profile tests.
- [ ] Implement the actual replaced-owner/terminal/recovery fixture and new exact check.
- [ ] Bump all synchronized pre-1.0 version literals to `0.340.433` and regenerate `ROADMAP.md` from its source.
- [ ] Run focused, release-profile, evidence, packaging, security, and full regression verification.
- [ ] Review the final diff and publish only with an exact expected-head lease.
