# Cash/Buying-Power Stability Fence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prevent the four-observation paper reconciliation stability guard from producing positive local stability evidence when supplied cash and non-marginable buying power diverge.

**Architecture:** Extend the existing detached portable-observation guard with one early, fixed-category fail-closed check across all four observations. Bind the negative fixture into the independent release consumer while keeping every authority flag false and every journal unchanged.

**Tech Stack:** Python 3.10+, pytest, deterministic JSON release evidence.

**Spec:** `ROADMAP.md` M4/M8/M9 and D4 remaining acceptance boundaries.

## Global Constraints

- No provider, credential, account, order, fee, funds, cloud or live-trading access.
- Engagement and optional AI remain OFF by default.
- Keep limits, account checks, reducing exits, fail-closed behavior and the independent emergency stop intact.
- Keep the release below 1.0 and preserve the 38% / 30–45% / 0-of-9 baseline.
- Add no UI control or modifiable parameter.

## Review Focus

- One divergent observation among three equal observations must fail closed.
- Four mutually equal but divergent cash/buying-power observations must fail closed.
- The ambiguity check must precede window and inner arithmetic errors.
- Rejection must leave all selected journals byte-identical.
- Release evidence must require the exact negative result without granting authority.

---

### Task 1: Guard cash/buying-power ambiguity

**Files:**
- Modify: `nexus/paper_observation_review.py`
- Modify: `nexus/paper_reconciliation_acceptance.py`
- Test: `tests/test_paper_reconciliation_acceptance.py`

**Interfaces:**
- Consumes: validated portable observations with `cash` and `non_marginable_buying_power` strings.
- Produces: fixed `PAPER_RECONCILIATION_ACCEPTANCE_GUARD_CASH_BUYING_POWER_DIVERGENCE` rejection and fixture field `cash_buying_power_divergence_rejected=True`.

- [x] Write real-observation tests for all-four and one-of-four divergence, precedence, and byte-stable journals.
- [x] Run the focused tests and confirm they fail because the guard is missing.
- [x] Add a fixture-only buying-power override and the minimal early guard.
- [x] Bind the negative fixture to `FIXTURE_CHECKS` and the independent release consumer.
- [x] Run the focused tests and complete regression suite.

### Task 2: Synchronize prerelease evidence

**Files:**
- Modify: `nexus/release_roadmap.py`
- Modify: `ROADMAP.md`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Modify: `pyproject.toml`
- Modify: `nexus/app.py`
- Modify: `installer/NexusOperative.iss`
- Modify: `tests/test_release_version.py`
- Modify: `validation/release_trials_0_340_483.json`

**Interfaces:**
- Consumes: the verified v0.340.483 source tree.
- Produces: synchronized prerelease version, deterministic roadmap, and independently verifiable saved evidence.

- [x] Bump every version surface to `0.340.483` and update M4/M8/M9 plus D4 evidence without changing acceptance status.
- [x] Regenerate `ROADMAP.md` and all 16 bounded offline profiles.
- [ ] Verify saved evidence, package metadata, Portal/browser contracts, public-repository audit and secret-sensitive history delta.
- [ ] Commit only after exact-head CI for v0.340.482 is terminal; publish with an expected-head lease and `force=false`.

## Self-Review

- Spec coverage: M4/M8/M9 local reconciliation integrity and D4 are covered; actual-account acceptance remains explicitly out of scope.
- Type consistency: the fixture override remains an optional canonical amount string and does not enter runtime provider code.
- Mutation check: removing the early guard, checking only one observation, moving it after windows, or omitting the release field fails a named test.
- Proportion: two independently reviewable tasks; no new subsystem or dependency.
