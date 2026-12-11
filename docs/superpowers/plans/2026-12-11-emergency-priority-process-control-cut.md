# Emergency Priority Process-Control Cut Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ensure priority-originated process control cannot escape the standalone emergency command before the independent intent latch and durable order halt are attempted.

**Architecture:** Preserve the existing priority-before-storage call order. Capture only process-control signals at that boundary, continue through the existing cut with conservative priority metadata, then re-raise the identical signal after the final cross-check. Extend the disposable final-cut release fixture to prove the CLI failure still leaves cold halt and latch evidence.

**Tech Stack:** Python 3.11/3.12, pytest, existing Nexus emergency-intent, durable-order, CLI, and release-evidence tooling.

**Spec:** `docs/superpowers/specs/2026-12-11-emergency-priority-process-control-cut-design.md`

## Global Constraints

- No provider access, credential access, trading, wagers, funds movement, paid infrastructure, automatic retry, or reset.
- Engagement and money movement remain OFF by default.
- No new button or modifiable parameter; existing tabs and black/bright-purple bottom-right hover help remain unchanged.
- Version remains below 1.0 and the roadmap baseline remains 38% exact weighted with 0/9 accepted stages.

## Review Focus

- `KeyboardInterrupt` from priority request: exact object propagates only after both stop barriers.
- `SystemExit(0)` from priority request: cannot be mistaken for success; cold halt and latch remain.
- Nested process-control group: exact group propagates after the cut on Python 3.11+.
- Unrelated `GeneratorExit`: still propagates before creating storage.
- Ordinary priority failure or malformed result: existing conservative normal-result behavior is unchanged.

---

### Task 1: Pin and close the priority process-control seam

**Files:**
- Modify: `tests/test_emergency_cut_tool.py`
- Modify: `nexus/emergency_cut_tool.py`

**Interfaces:**
- Consumes: `emergency_priority.request() -> dict` or exception
- Produces: existing `activate(...) -> dict`, or the identical deferred process-control object after the cut sequence

- [ ] Add direct activation and CLI tests for `KeyboardInterrupt`, `SystemExit`, nested process-control groups, and unrelated `GeneratorExit`.
- [ ] Run the focused tests and observe missing cold halt/latch evidence before production changes.
- [ ] Add one fresh conservative priority fallback and defer only process-control signals at the existing priority boundary.
- [ ] Execute the unchanged cut sequence, then re-raise the exact deferred signal after final observation.
- [ ] Run the focused emergency-cut module and related emergency/runner tests.

### Task 2: Bind the behavior into prerelease evidence

**Files:**
- Modify: `nexus/emergency_cut_tool.py`
- Modify: `nexus/release_trials.py` only if the existing exact fixture schema requires it
- Modify: `tests/test_release_trials.py`
- Modify: version, roadmap, durable history, and saved-evidence artifacts

**Interfaces:**
- Produces: version `0.340.506` and source-fingerprinted saved evidence proving fixed CLI failure plus cold local stop barriers.

- [ ] Extend the disposable final-cut fixture with priority-originated keyboard-interrupt and system-exit treatments.
- [ ] Require the new checks through the existing exact saved-evidence schema and mutation tests.
- [ ] Synchronize prerelease version and durable roadmap text without changing progress or acceptance.
- [ ] Generate all bounded release profiles and independently verify the final saved evidence.
- [ ] Run full regression, Windows/installer/browser source contracts, package checks, and secret/public-artifact audits before publication.
