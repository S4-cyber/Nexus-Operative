# Final Emergency-Cut Cross-Check Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prevent a same-inode reset from producing a stale `VERIFIED` standalone emergency-cut result.

**Architecture:** Add one final crossed read-only guard that binds a bounded, sidecar-free journal fingerprint around the exact durable-halt replay and closing canonical-latch sample, while the existing data-root lease remains pinned. Bind the behavior into the saved HTTP evidence profile without adding any mutation or authority.

**Tech Stack:** Python 3.10+, SQLite, pytest, existing release-trial JSON evidence.

**Spec:** `docs/superpowers/specs/2026-12-02-final-emergency-cut-cross-check-design.md`

## Global Constraints

- Keep engagement, optional AI, live actions, money movement, and cloud actions OFF by default.
- Do not add a halt retry, reset, broker request, credential read, account access, or external authority.
- Preserve the existing maximum of three read-only observations for transient replay faults.
- Keep the version below 1.0 and retain 0/9 accepted stages unless independent acceptance evidence changes.
- Add no Portal control or editable parameter.

## Review Focus

- Same-inode reset and latch clear before the final semantic replay must be unconfirmed.
- Same-inode reset and latch clear after the final semantic replay but before its closing latch sample must be unconfirmed.
- Same-inode reset and latch clear after the closing latch sample but before
  fingerprint validation must clear the public latch field as well as the
  durable-halt field.
- Ordinary directory-resolution loops during closing identity observation
  must return failed-closed evidence without swallowing process control.
- A healthy cut must still verify with exactly one halt mutation.
- Transient final replay faults must remain bounded to three read-only observations.
- Saved evidence must reject schema drift or any external-authority claim.

---

### Task 1: Final crossed emergency-cut observation

**Files:**
- Modify: `tests/test_emergency_cut_tool.py`
- Modify: `nexus/emergency_cut_tool.py`

**Interfaces:**
- Consumes: `_halt_replayed_bounded(path, warm_result, identity) -> bool`, `_same_intent(path, identity) -> bool`, `_same_data_root(root, identity) -> bool`
- Produces: `_final_cut_observed_bounded(order_path, halt_result, order_identity, intent_identity, intent_confirmed) -> tuple[bool, bool]`

- [ ] **Step 1: Write failing reset interleaving tests**

Add tests that perform the real `DurableOrderGateway.reset()` plus
`emergency_intent.clear()` during the last `_same_order` sample, immediately
after the final semantic replay, and between the closing latch and fingerprint
validation. Assert `passed=False`, `UNCONFIRMED`, no stale durable halt, no
stale latch, one halt mutation followed by one reset, and cold state
`halted=False`. Cover ordinary resolution loops as failed identity samples.

- [ ] **Step 2: Run the focused tests and verify the stale `VERIFIED` result**

Run: `pytest -q tests/test_emergency_cut_tool.py -k 'same_inode_reset_during_final_cross_check or same_inode_reset_after_final_replay'`

Expected: FAIL because the current identity-only final check returns stale positive fields.

- [ ] **Step 3: Implement the minimal crossed read-only guard**

Implement `_final_cut_observed_bounded(...) -> tuple[bool, bool]` and use it in
the final activation observation. Bind a bounded journal fingerprint around
the durable replay and closing latch sample, and bracket the call with the
existing root identity. Clear positive public fields when the corresponding
final component fails.

- [ ] **Step 4: Run emergency-stop regression tests**

Run: `pytest -q tests/test_emergency_cut_tool.py`

Expected: PASS.

### Task 2: Saved exact-schema evidence

**Files:**
- Modify: `nexus/emergency_cut_tool.py`
- Modify: `nexus/release_trials.py`
- Modify: `tests/test_release_trials.py`
- Modify: `tests/test_release_evidence.py`

**Interfaces:**
- Produces: `final_cut_cross_check_fixture() -> dict` with a fixed public schema, required checks true, and all authority flags false.
- Consumes: the fixture as `profiles.http.emergency_final_cross_check`.

- [ ] **Step 1: Write failing fixture and validation tests**

Assert exact schema, healthy cold halt/latch agreement, no reset or second halt,
and false external authority. Mutated saved evidence must fail validation.

- [ ] **Step 2: Run the focused evidence tests and verify failure**

Run: `pytest -q tests/test_release_trials.py tests/test_release_evidence.py -k 'emergency_final_cross_check'`

Expected: FAIL because the fixture/profile field is absent.

- [ ] **Step 3: Implement and bind the disposable fixture**

Generate the fixture in a temporary data root, include it in the HTTP profile,
and validate its exact schema and false authority flags.

- [ ] **Step 4: Run focused evidence regression tests**

Run: `pytest -q tests/test_release_trials.py tests/test_release_evidence.py -k 'emergency_final_cross_check'`

Expected: PASS.

### Task 3: Version, durable roadmap, and verification

**Files:**
- Modify: `pyproject.toml`
- Modify: `nexus/app.py`
- Modify: `portable/desktop.py`
- Modify: `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`
- Modify: `AGENTS.md`
- Modify: `ROADMAP.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Create: `validation/release_trials_0_340_442.json`

**Interfaces:**
- Produces: synchronized version `0.340.442` and saved evidence bound to the exact source fingerprint.

- [ ] **Step 1: Synchronize version and durable scope text**

State the bounded local truthfulness gain, unchanged 38% weighted estimate,
0/9 accepted stages, no trading permission, and unchanged UI/defaults.

- [ ] **Step 2: Run focused and complete regression suites**

Run the project-required release profiles, saved-evidence verifier, full test
suite, packaging checks, and secret scan. Record exact observed results only.

- [ ] **Step 3: Commit one coherent reviewed increment**

Commit implementation, tests, evidence, version, and durable roadmap together.

## Self-review

The plan covers both reset interleavings, healthy behavior, bounded transient
reads, evidence schema/authority, version synchronization, and complete
verification. It deliberately excludes the separate GET recovery durability
gap, broker acceptance, UI work, and any external action.
