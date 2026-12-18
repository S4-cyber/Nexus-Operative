# Observation and Retained-Balance Release Contracts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the observation-review and retained-balance release consumers reject producer-approved schema, authority, and scope drift while preserving their existing synthetic accounting checks and all false authority results.

**Architecture:** `nexus.release_trials` will own literal schemas, authority-denial sets, policies, limitations, and scope strings for the two existing profiles. The producers still create the evidence, but their exported constants can no longer redefine what the release boundary accepts. Tests mutate both evidence and producer constants to prove the consumer remains fail-closed.

**Tech Stack:** Python 3.12, pytest, existing bounded release-trial and saved-evidence tooling.

**Spec:** `AGENTS.md`, `ROADMAP.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`, and the existing `observation_review` / `retained_balance` profile contracts in `nexus/release_trials.py`.

## Global Constraints

- Keep engagement and optional AI OFF by default; do not add provider requests, credentials, account access, orders, funds movement, retries, dependencies, UI controls, or modifiable parameters.
- Preserve bounded limits, account checks, fail-closed exits, independent emergency stop behavior, seven beginner-friendly tabs, and black/bright-purple bottom-right hover help.
- Keep the version below 1.0 and preserve the exact 38% weighted progress baseline, about 40% rough estimate, 30–45% low-confidence range, and 0/9 accepted stages.
- Use synthetic fixtures only; do not claim broker, account, source, fee, hold, funds, market-realism, Windows, cloud, release, profitability, or trading acceptance.
- Publish only from the exact PR #159 reviewed tree with an expected-head lease; never overwrite another contributor's branch.

## Review Focus

- Producer adds or removes an aggregate, review, gross, activity, window, count, or sample field: the release consumer rejects the evidence with its fixed schema diagnostic.
- Producer removes a check or authority flag after evidence promotes it: the release consumer still rejects the promoted evidence.
- Producer changes policy, limitations, observation change scope, or gross arithmetic/time/fee scope: the release consumer still requires the fixed consumer-owned text.
- A retained activity review promotes `ready_for_routing` after the producer drops that flag: both release profiles still deny it.
- Existing replay, hash, head, arithmetic, timestamp, boundary, and account bindings remain mandatory after contract ownership moves.

---

### Task 1: Pin observation and retained-balance release contracts

**Files:**
- Modify: `tests/test_release_trials.py`
- Modify: `nexus/release_trials.py`

**Interfaces:**
- Consumes: existing `paper_observation_review.fixture_report()`, `retained_balance_review.fixture_report()`, and `broker_activity_review` nested reports.
- Produces: consumer-owned literal release schemas, false-authority sets, policies, limitations, and scope strings used by `_validate(profile, result)`.

- [x] **Step 1: Write failing producer-drift regressions**

Add table-driven tests for aggregate and nested extra/missing fields, window/count/sample shrinkage, authority-list shrinkage with promoted evidence, and mutated policy/limitations/scope constants. Derive expected diagnostics as literals without importing the producer constant being tested.

- [x] **Step 2: Run the focused tests and verify the expected failures**

Run: `python -m pytest -q tests/test_release_trials.py -k 'observation_review or retained_balance'`

Expected: the new drift cases fail because `_validate` still trusts producer exports.

- [x] **Step 3: Add literal consumer-owned contracts and replace producer-owned validation inputs**

Define release-only constants in `nexus/release_trials.py`; retain producer imports only for executable replay helpers and unrelated fixture construction. Keep the existing fixed diagnostics and all value-level checks.

- [x] **Step 4: Run the focused tests and verify green**

Run: `python -m pytest -q tests/test_release_trials.py -k 'observation_review or retained_balance'`

Expected: all selected tests pass with only the two documented dependency warnings.

### Task 1A: Preserve cold-start journal identity under inode reuse

**Files:**
- Modify: `nexus/durable_orders.py`
- Modify: `tests/test_emergency_intent.py`

**Interfaces:**
- Consumes: the two existing cold-start journal observations and their private `_StartupRecoveryBinding` values.
- Produces: the existing halted/unconfirmed result when a journal leaf is replaced and the captured stable metadata differs, including a byte-identical replacement on a recycled device/inode observed with changed metadata.

- [x] **Step 1: Reproduce the fail-closed gap on the candidate and untouched base**

Run the existing replacement-journal identity case alone against both trees. Confirm that rapid device/inode reuse makes the old device/inode-only lease compare equal.

- [x] **Step 2: Bind stable metadata and add a deterministic recycled-inode regression**

Require matching mode, link count, size, modification time, and change time in addition to `samestat`, content, intent, and root/leaf identity. Prove a synthetic recycled device/inode with changed metadata is rejected; do not claim matching samples prove physical continuity on every filesystem.

- [x] **Step 3: Verify the emergency-stop cluster**

Run the emergency intent, storage, and independent-lane suites with an explicit private temp root outside the checkout.

### Task 2: Synchronize release identity and durable evidence

**Files:**
- Modify: `pyproject.toml`
- Modify: `nexus/app.py`
- Modify: `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`
- Modify: `tests/test_release_versioning.py`
- Modify: `AGENTS.md`
- Modify: `ROADMAP.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Create: `validation/release_trials_0_340_472.json`

**Interfaces:**
- Consumes: the green release-profile implementation from Task 1.
- Produces: synchronized v0.340.472 app/package/installer metadata, deterministic roadmap output, and verified saved evidence.

- [x] **Step 1: Update version and current-hardening prose without changing progress or acceptance**

Set every active version surface to `0.340.472`; document only the verified consumer-boundary change and unchanged limitations.

- [x] **Step 2: Regenerate and verify all sixteen bounded offline profiles**

Run the repository's saved-evidence generation and strict verification commands from `VERSIONING.md`; require 16/16 profiles and exact source/report digests.

- [x] **Step 3: Run complete regression and release checks**

Run the complete pytest suite, required release profiles, controller smokes, roadmap equality, compile/dependency checks, Windows/installer/browser source tests, wheel inspection, and public-history secret/artifact audit. Record exact observed results; do not infer unavailable native Windows or hosted outcomes.

- [ ] **Step 4: Commit and request independent review**

Commit one coherent reviewed increment, compare exact base/head SHAs, and fix every blocking or material review finding before publication.

- [ ] **Step 5: Publish with an exact expected-head lease**

Create a draft stacked PR only if PR #159 still has the expected head and no overlapping work appeared. Observe hosted CI without rerunning known failures or claiming success while jobs remain incomplete.
