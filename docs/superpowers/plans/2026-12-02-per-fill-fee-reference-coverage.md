# Per-fill Fee-reference Coverage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Require every retained accepted fill to have at least one explicit fee reference before the known-fee reserve review can pass.

**Architecture:** Strengthen the existing private `_reserve_path` set comparison, extend its synthetic activity fixture with complete and incomplete per-fill coverage, and bind the new negative control into the mandatory release profile. Keep all outputs aggregate and all authority flags false.

**Tech Stack:** Python 3.12, pytest, existing SQLite-backed synthetic journals and release-evidence framework.

**Spec:** `docs/superpowers/specs/2026-12-02-per-fill-fee-reference-coverage-design.md`

## Global Constraints

- No provider or credential access, order routing, money movement, paid service, or live action.
- Engagement and optional AI remain OFF by default; limits, account checks, exits and independent emergency stop remain unchanged.
- No UI control or modifiable parameter is added.
- Version stays below 1.0; progress stays 38% weighted (30–45%, low confidence) and 0/9 accepted stages.
- Raw/private market evidence and identifiers never enter public evidence.

## Review Focus

- Two fills for one order with a fee reference for only one fill must fail.
- Two explicit fee records for separate fills must remain additive and preserve the one-USD fixture debit.
- Multiple explicit fee records for one fill must remain supported.
- Unknown or cross-order references must continue to fail before coverage comparison.
- Release evidence must fail if the new negative-control boolean is missing, false, or non-boolean.

---

### Task 1: Enforce exact fill-reference coverage

**Files:**
- Modify: `tests/test_paper_provider_post_known_fee_reserve_review.py`
- Modify: `nexus/paper_provider_post_known_fee_reserve_review.py`
- Modify: `nexus/paper_request_activity_acceptance.py`

**Interfaces:**
- Consumes: normalized retained activity records from `BrokerActivityStore.inspect()`.
- Produces: `_reserve_path(records, opening)` rejection code `ACCEPTED_FILL_WITHOUT_REFERENCED_FEE`; fixture mode `partial_linked`.

- [ ] Write a direct two-fill/one-reference test that currently returns a reserve path and should raise the new error.
- [ ] Run that test and record the expected RED false-pass.
- [ ] Compare exact fill IDs with fee-reference keys after existing link validation.
- [ ] Extend `linked` to two half-USD references and add `partial_linked` for the old one-reference shape.
- [ ] Verify focused provider fee-reference/reserve tests pass.
- [ ] Commit the behavioral increment.

### Task 2: Bind the control into release evidence and versioned artifacts

**Files:**
- Modify: `nexus/paper_provider_post_known_fee_reserve_review.py`
- Modify: `nexus/release_trials.py`
- Modify: `tests/test_release_trials.py`
- Modify: `pyproject.toml`, `nexus/app.py`, `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`, `ROADMAP.md`, `AGENTS.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`
- Create: `validation/release_trials_0_340_446.json`

**Interfaces:**
- Consumes: `partial_linked` negative fixture.
- Produces: exact public boolean `partial_fill_fee_history_rejected` and synchronized v0.340.446 evidence.

- [ ] Add the public boolean and require it in the release validator.
- [ ] Add mutation tests for false, missing, non-boolean and private extra fields.
- [ ] Observe the release test fail before evidence/validator implementation.
- [ ] Synchronize v0.340.446 metadata and durable roadmap text without changing progress or acceptance.
- [ ] Generate and independently verify all 16 saved profiles.
- [ ] Run focused, full split, package, audit and secret-scan verification.
- [ ] Commit the evidence/version increment and request independent review.
