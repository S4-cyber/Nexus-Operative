# Recovery Result Head Binding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bind every published original-ID recovery result to the exact durable request-journal head and an independent locked replay.

**Architecture:** Extend the journal's checked lookup return with its exact committed head, then reuse the existing bounded writer-exclusion snapshot to compare the complete result before publication. Add adversarial matrix treatments and consumer-owned release checks without changing provider transport or authority.

**Tech Stack:** Python 3.12, SQLite journals, pytest, deterministic offline release profiles.

**Spec:** `docs/superpowers/specs/2026-12-11-recovery-result-head-binding-design.md`

## Global Constraints

- Keep every engagement, money-movement, routing, broker, live and release authority false.
- Add no provider request, retry, submission, order, funds movement, automatic repair, cloud resource, dependency, button or modifiable parameter.
- Preserve exact process-control propagation and private-safe ordinary diagnostics.
- Keep the version below 1.0 and accepted stages at their evidenced value.

## Review Focus

- A real journal head advance after the terminal write must fail before recovery publication.
- A forged terminal writer return must not override the independently replayed request.
- The genuine terminal observation and both read budgets must survive either denial.
- A fresh retry must fail before provider I/O and leave every retained file unchanged.
- Exact duplicate journal completion must report the current validated head without granting retry authority.

---

### Task 1: Return and consume the exact lookup-result head

**Files:**
- Modify: `tests/test_broker_request_journal.py`
- Modify: `tests/test_broker_paper_recovery.py`
- Modify: `nexus/broker_request_journal.py`
- Modify: `nexus/broker_paper_recovery.py`

**Interfaces:**
- Consumes: `BrokerRequestJournal.locked_request_snapshot(client_order_id, expected_head=...)`.
- Produces: lookup write results with `head_sha256`; exact replay denial before recovery publication.

- [ ] **Step 1: Add failing exact-head, concurrent-advance and forged-return tests**
- [ ] **Step 2: Run the focused tests and confirm each fails for the missing binding**
- [ ] **Step 3: Return the committed lookup head and add the minimal locked exact-result comparison**
- [ ] **Step 4: Run the focused journal/recovery scope green**
- [ ] **Step 5: Commit the behavioral increment**

### Task 2: Bind the negative treatments into release evidence

**Files:**
- Modify: `tests/test_paper_transport_uncertainty_matrix.py`
- Modify: `tests/test_release_trials.py`
- Modify: `nexus/paper_transport_uncertainty_matrix.py`
- Modify: `nexus/release_trials.py`

**Interfaces:**
- Consumes: the Task 1 fixed diagnostics and exact-head behavior.
- Produces: two exact matrix guarantees and one independent release-consumer check.

- [ ] **Step 1: Add failing matrix and release-consumer expectations with literal names**
- [ ] **Step 2: Run the focused tests and confirm the missing guarantees fail**
- [ ] **Step 3: Implement the two bounded provider-silent treatments and consumer-owned check**
- [ ] **Step 4: Run recovery, matrix and release-consumer scopes green**
- [ ] **Step 5: Commit the evidence increment**

### Task 3: Synchronize prerelease evidence and durable state

**Files:**
- Modify: version surfaces identified by `VERSIONING.md`
- Modify: `AGENTS.md`, `ROADMAP.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`
- Modify: `nexus/release_roadmap.py`
- Create: `validation/release_trials_0_340_509.json`

**Interfaces:**
- Consumes: final Task 1 and Task 2 source tree.
- Produces: synchronized v0.340.509 package/installer/application state and source-fingerprinted offline evidence.

- [ ] **Step 1: Update prerelease version surfaces and durable notes without changing progress or accepted stages**
- [ ] **Step 2: Regenerate all bounded offline profiles and independently verify the saved report**
- [ ] **Step 3: Run affected, full regression, package, Windows/browser/installer source-contract and security checks**
- [ ] **Step 4: Review the exact diff, commit the final increment and publish only with an expected-head lease**
