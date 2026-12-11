# Exact-Head CI Inventory Binding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Require the hosted CI-inventory self-review job and prove post-commit credential-loss behavior in original-ID recovery.

**Architecture:** Extend the consumer-owned exact job set and preserve exact-set comparison. Add a bounded post-commit credential-control treatment to the established recovery and uncertainty-matrix seams. Synchronize the human contract, prerelease version surfaces, durable roadmap notes, and regenerated bounded evidence without changing hosted workflow behavior.

**Tech Stack:** Python 3.12, pytest/unittest, YAML source-contract tests, GitHub Actions metadata, JSON saved evidence.

**Spec:** `docs/superpowers/specs/2026-12-11-exact-head-ci-inventory-binding-design.md`

## Global Constraints

- Keep all engagement and money-movement permissions OFF.
- Do not add provider access, credentials, retries, orders, funds movement, paid services, cloud resources, buttons, or modifiable parameters.
- Preserve exact-set fail-closed behavior and every false authority/acceptance flag.
- Keep the version below 1.0 and leave accepted stages at their evidenced value.

## Review Focus

- Missing `offline-ci-inventory-review` must fail with the existing job-mismatch denial.
- An extra unknown research job must still fail under exact set equality.
- The complete inventory must report nine jobs and no release authority.
- Workflow job spelling must match the hosted YAML exactly.
- Version and saved evidence must bind the final source, not an intermediate tree.
- Post-commit credential failure must preserve the terminal lookup observation while suppressing result authority and provider retry.

---

### Task 1: Bind the CI inventory self-review job

**Files:**
- Modify: `ops/test_exact_head_ci_gate.py`
- Modify: `ops/exact_head_ci_gate.py`
- Modify: `ops/README.md`

**Interfaces:**
- Consumes: exact hosted job name `offline-ci-inventory-review` from `.github/workflows/research-safety-windows.yml`.
- Produces: `REQUIRED["Nexus research safety regression"]["jobs"]` containing seven exact research jobs and a nine-job complete review result.

- [ ] **Step 1: Write failing expectations for the exact research set and total job count**
- [ ] **Step 2: Run `python -m pytest -q ops/test_exact_head_ci_gate.py` and observe the expected set/count failures**
- [ ] **Step 3: Add the missing exact job to the consumer-owned set and update the documented schema**
- [ ] **Step 4: Run the focused gate and workflow source-contract tests green**
- [ ] **Step 5: Commit the behavioral increment**

### Task 2: Prove post-commit recovery credential loss

**Files:**
- Modify: `tests/test_broker_paper_recovery.py`
- Modify: `tests/test_paper_transport_uncertainty_matrix.py`
- Modify: `nexus/broker_paper_recovery.py`
- Modify: `nexus/paper_transport_uncertainty_matrix.py`

**Interfaces:**
- Consumes: existing original-ID recovery fault seam and fixed credential denial.
- Produces: a post-commit credential callback treatment that retains durable FOUND state, suppresses the result, performs no second provider request, and is independently required by the uncertainty matrix.

- [ ] **Step 1: Write focused recovery and matrix tests for post-commit credential callback failure**
- [ ] **Step 2: Run the focused tests and observe the missing treatment fail**
- [ ] **Step 3: Implement the smallest bounded treatment without adding retry or authority**
- [ ] **Step 4: Run the recovery/matrix/release consumer scope green**
- [ ] **Step 5: Commit the broker-paper evidence increment**

### Task 3: Synchronize prerelease evidence and durable state

**Files:**
- Modify: version markers identified by `VERSIONING.md`
- Modify: `AGENTS.md`, `ROADMAP.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`
- Create: `validation/release_trials_0_340_508.json`

**Interfaces:**
- Consumes: final Task 1 and Task 2 source tree and existing deterministic roadmap generator.
- Produces: v0.340.508 source-fingerprinted saved evidence and synchronized package/installer/application documentation.

- [ ] **Step 1: Update exact prerelease version surfaces and durable notes without changing progress or accepted stages**
- [ ] **Step 2: Regenerate all bounded offline profiles and independently verify the saved report**
- [ ] **Step 3: Run release, exact-head, Windows/installer/browser, package, roadmap, security, and full regression verification**
- [ ] **Step 4: Obtain independent whole-branch review, address any important finding test-first, and commit the final increment**
