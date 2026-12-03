# SSE Cursor Durability Diagnostic Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Preserve the exact cursor commit-durability diagnostic without post-failure replay or budget mutation.

**Architecture:** Add one narrow diagnostic predicate at the reconnect coordinator's exception boundary, after existing store-binding validation and before clock/cursor recovery. Extend the existing disposable fixture and exact release/matrix schemas so the invariant is mandatory evidence.

**Tech Stack:** Python 3.11+, SQLite, pytest, existing deterministic release fixtures.

**Spec:** `docs/superpowers/specs/2026-12-02-sse-cursor-durability-diagnostic-design.md`

## Global Constraints

- Preserve OFF-by-default permissions, account checks, fail-closed behavior, risk limits, and independent emergency-stop behavior.
- Perform no real broker access, trading, funds movement, credential access, paid provisioning, or cloud deployment.
- Keep the application version below 1.0 and do not change the accepted 0/9 stage denominator.
- Add no dependency and no UI control or modifiable parameter.
- Do not claim the committed cursor is physically durable, reconciled, or accepted.

## Review Focus

- A text-identical built-in or lookalike exception must not enter the exact durability branch.
- A different fixed or private `ValueError` must retain ordinary exception handling.
- Existing store-binding drift must continue to take precedence.
- Ordinary post-commit lost acknowledgement must retain explicit no-network recovery.
- The durability branch must not sample the outcome clock, replay a checkpoint binding, or finish the budget.

---

### Task 1: Exact cursor durability boundary and mandatory evidence

**Files:**
- Modify: `tests/test_alpaca_activity_sse_reconnect_budget.py`
- Modify: `nexus/alpaca_activity_sse_reconnect_budget.py`
- Modify: `nexus/release_trials.py`
- Modify: `nexus/paper_transport_uncertainty_matrix.py`
- Modify: `tests/test_release_trials.py`
- Modify: `tests/test_paper_transport_uncertainty_matrix.py`

**Interfaces:**
- Consumes: the existing fixed cursor-store diagnostic and reconnect fixture report.
- Produces: `cursor_commit_durability_diagnostic_preserved` in the exact reconnect fixture schema.

- [ ] **Step 1: Write the failing real-fsync coordinator regression**

Add `test_cursor_commit_flush_failure_preserves_exact_diagnostic_without_recovery_reads` and assert the exact dedicated `ActivitySSECursorCommitDurabilityError`, fixed diagnostic text, one GET, zero outcome-clock calls, zero checkpoint-binding reads, zero budget `finish` calls, attempt one, pending token, no outcome, and a cache-visible advanced cursor.

- [ ] **Step 2: Run the regression and verify RED**

Run: `pytest -q tests/test_alpaca_activity_sse_reconnect_budget.py::test_cursor_commit_flush_failure_preserves_exact_diagnostic_without_recovery_reads`

Expected: FAIL because HEAD reports reconnect-budget `CHECKPOINT_ACKNOWLEDGEMENT_LOST` and performs post-failure callbacks/reads.

- [ ] **Step 3: Implement the minimal exact predicate and early re-raise**

Add a dedicated `ActivitySSECursorCommitDurabilityError`, plus a private predicate with signature `_cursor_commit_durability_uncertain(error: BaseException) -> bool`, and call it after existing binding/state checks but before `_outcome_time`. Match only the exact error type and complete fixed diagnostic; a text-identical built-in `ValueError` must follow ordinary result closure.

- [ ] **Step 4: Run focused positive and negative controls**

Run the new regression plus the existing valid-clock and uncertain-clock lost-acknowledgement tests and store-binding drift cases.

Expected: PASS; ordinary lost acknowledgement remains reconnect-budget typed and explicitly recoverable without a second GET.

- [ ] **Step 5: Extend the disposable fixture and exact evidence schemas**

Inject the same exact cursor-main `os.fsync` failure in `fixture_report`, publish `cursor_commit_durability_diagnostic_preserved`, and require it in release trials and the uncertainty matrix. Add false-treatment/schema regressions in the release and matrix tests.

- [ ] **Step 6: Run evidence tests**

Run: `pytest -q tests/test_alpaca_activity_sse_reconnect_budget.py tests/test_release_trials.py tests/test_paper_transport_uncertainty_matrix.py`

Expected: PASS.

- [ ] **Step 7: Synchronize version, roadmap, and saved evidence**

Advance all documented package/app/installer version surfaces to `0.340.450`, record the bounded M8/D4 improvement without accepting a stage, regenerate saved release evidence, and verify it from disk.

- [ ] **Step 8: Run required verification and commit**

Run affected tests, the complete suite, release profiles, saved-evidence verification, package/wheel checks, browser/Windows workflow checks, and secret/history scans required by repository instructions. Commit one coherent verified increment only if every required local gate passes.
