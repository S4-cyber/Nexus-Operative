# POST Terminal Commit-Durability Boundary Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fail closed when the successful paper POST terminal budget append reports exact commit-durability uncertainty, without changing ordinary lost-ack recovery or issuing a second POST.

**Architecture:** Apply the existing exact nonrecoverable-acknowledgement classifier at the terminal provider-budget completion catch before its cold receipt. Prove the behavior with a real scoped SQLite flush fault, then bind it into strict saved evidence and synchronize the pre-1.0 release metadata.

**Tech Stack:** Python 3.10+, SQLite, pytest, existing release-evidence generator.

**Spec:** `docs/superpowers/specs/2026-12-02-post-terminal-commit-durability-design.md`

## Global Constraints

- Exactly one provider POST may occur; no provider retry, second finish, rollback, repair, capacity reclaim, request re-arm, or cooldown change.
- The exact built-in durability diagnostic must be preserved; private exception text and paths must not enter public evidence.
- Ordinary opaque lost acknowledgements must retain exact cold replay.
- All provider, credential, broker-account, funds, live, cloud, money-movement, and release authority remains false.
- No Portal control or editable parameter changes; preserve seven tabs and black/bright-purple bottom-right help.
- Version remains below 1.0; weighted implementation remains 38% (30–45%, low confidence), with 0/9 stages accepted.

## Review Focus

- Real main-file flush failure after cache-visible terminal append must not reach completion receipt replay.
- Ordinary RuntimeError after a durable terminal append must still cold replay successfully.
- Exactly one POST and one terminal append attempt must remain observable in both treatments.
- Retained normalized response and cache-visible terminal row must not be mistaken for durable acceptance.
- Saved evidence schema must reject a false or missing terminal-durability treatment and every authority flag must remain false.

---

### Task 1: Terminal completion denial

**Files:**
- Modify: `tests/test_alpaca_paper_submission.py`
- Modify: `nexus/alpaca_paper_submission.py`

**Interfaces:**
- Consumes: `raise_if_nonrecoverable_acknowledgement(error: BaseException) -> None`.
- Produces: unchanged `submit_once` API with exact terminal durability denial before `_post_budget_completion_head`.

- [ ] **Step 1: Write the failing regression**

Add `test_post_budget_terminal_commit_durability_never_cold_replays` using a
scoped real `os.fsync` failure during `finish(... RESPONSE_OBSERVED ...)`.
Require the exact diagnostic, zero completion-receipt reads, one finish attempt,
one POST, and retained cache-visible terminal/response state.

- [ ] **Step 2: Verify red**

Run the new test alone. Expected: it fails because `submit_once` returns success
and reaches `_post_budget_completion_head`.

- [ ] **Step 3: Implement the minimal boundary**

Name the caught terminal completion exception and call
`raise_if_nonrecoverable_acknowledgement` before the existing ordinary
lost-acknowledgement branch. Do not change any other control flow.

- [ ] **Step 4: Verify green and positive control**

Run the new regression together with
`test_lost_post_budget_completion_ack_cold_replays_without_second_post`, then
run the complete `tests/test_alpaca_paper_submission.py` module.

- [ ] **Step 5: Commit**

Commit the production change and regression as one atomic task.

### Task 2: Mandatory evidence, version, and durable roadmap

**Files:**
- Modify: `nexus/alpaca_paper_submission.py`
- Modify: `nexus/release_trials.py`
- Modify: `tests/test_release_trials.py`
- Modify: `AGENTS.md`
- Modify: `VERSIONING.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `nexus/release_roadmap.py`
- Regenerate: `ROADMAP.md`
- Modify version declarations discovered by the repository version-sync tests.

**Interfaces:**
- Consumes: Task 1's fail-closed terminal completion behavior.
- Produces: strict-schema saved evidence and synchronized pre-1.0 `0.340.444` metadata.

- [ ] **Step 1: Write failing evidence tests**

Require a boolean terminal-completion durability treatment in the disposable
POST fixture, reject false/missing schema forms, and require all existing
external authority flags false.

- [ ] **Step 2: Verify red**

Run the focused submission-evidence and release-trial tests. Expected: missing
treatment/schema failures.

- [ ] **Step 3: Implement minimal disposable evidence**

Inject the exact diagnostic only at terminal completion, count zero completion
receipt replay and one POST, and publish only the allowlisted boolean treatment.

- [ ] **Step 4: Synchronize release metadata**

Set every app/package/installer version to `0.340.444`, update durable launch
and version notes, update `CURRENT_HARDENING` without changing the progress
baseline or stage denominator, and regenerate `ROADMAP.md` deterministically.

- [ ] **Step 5: Verify focused and complete profiles**

Run the affected tests, full saved-evidence generation and independent saved
evidence verification, roadmap comparison, compilation, and version-sync tests.

- [ ] **Step 6: Commit**

Commit evidence and synchronized release metadata as one atomic task.

