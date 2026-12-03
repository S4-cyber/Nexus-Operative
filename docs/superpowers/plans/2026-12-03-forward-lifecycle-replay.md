# Forward Lifecycle Replay Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reject retained forward histories whose lifecycle or event-clock progression could not have been produced by the paper runner.

**Architecture:** Add one pure sequence validator to `forward_sessions`, then consume it from per-session reconciliation and retained trial review. Bind a disposable rehashed intermediate-STOP negative control into mandatory release evidence while preserving existing raw diagnostic coverage and all denied authority.

**Tech Stack:** Python 3.10+, SQLite, pytest, existing deterministic release-evidence tooling.

**Spec:** `docs/superpowers/specs/2026-12-03-forward-lifecycle-replay-design.md`

## Global Constraints

- Production behavior changes start with real failing tests and proceed red to green.
- No dependency, provider request, credential access, trading authority, release authority, UI control or editable parameter.
- Preserve engagement and optional AI OFF by default, bounded limits, account checks, reducing exits, fail-closed behavior and independent emergency-stop operation.
- Keep retained market/account evidence private and publish aggregate fixture results only.
- Keep progress at 38% weighted, roughly 40% with 30–45% low-confidence uncertainty, and 0/9 accepted stages.

## Review Focus

- A coherently rehashed STOP followed by HOLD must be structurally valid but semantically incomplete.
- A duplicate later START must not reset one retained session.
- PAUSED followed by STOP or ordinary work must fail, while repeated PAUSED acknowledgements remain valid.
- An intermediate false `clock_sample_valid` must remain visible even if the final event clock is trusted.
- Raw coverage may remain diagnostic, but incident-free trial credit and local consistency must be withheld.

---

### Task 1: Pin impossible retained lifecycle sequences

**Files:**
- Modify: `tests/test_forward_evidence.py`
- Modify: `tests/test_forward_trial_review.py`

**Interfaces:**
- Consumes: real retained SQLite fixtures and canonical event-chain rewrite helpers.
- Produces: red per-session and retained-window regressions for lifecycle and clock progression.

- [x] **Step 1: Add a test helper that inserts or changes an interior event and rebuilds the complete canonical chain and head.**
- [x] **Step 2: Add per-session tests for intermediate STOP then HOLD, duplicate START and an intermediate untrusted clock; assert fixed reasons, incomplete trace, false receipt/local consistency and unchanged bytes.**
- [x] **Step 3: Add retained-window tests proving the same histories cannot receive incident-free credit and remain byte-identical.**
- [x] **Step 4: Run the exact new tests and confirm they fail because lifecycle replay is absent.**

### Task 2: Share one lifecycle validator across both reviews

**Files:**
- Modify: `nexus/forward_sessions.py`
- Modify: `nexus/forward_reconciliation_review.py`
- Modify: `nexus/forward_trial_review.py`

**Interfaces:**
- Consumes: event points, exact session `started_at`, and final session state.
- Produces: `event_lifecycle_review(points, started_at, state) -> dict` with sorted `reasons` and `invalid_sequences`.

- [x] **Step 1: Implement the pure validator for exactly one first cycle-zero quote-free START, terminal-state progression, and trusted clocks.**
- [x] **Step 2: Add its fixed reasons to per-session reconciliation and trace truthfulness.**
- [x] **Step 3: Mark retained-window traces incomplete and count in-window invalid sequences as event incidents without removing raw diagnostic coverage.**
- [x] **Step 4: Run the new tests green, then run all forward event/reconciliation/trial tests.**

### Task 3: Bind mandatory evidence and synchronize v0.340.454

**Files:**
- Modify: `nexus/forward_drill.py`
- Modify: `nexus/release_trials.py`
- Modify: `tests/test_forward_drill.py`
- Modify: `tests/test_release_trials.py`
- Modify: `pyproject.toml`
- Modify: `nexus/app.py`
- Modify: `installer/NexusOperative.iss`
- Modify: `nexus/release_roadmap.py`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Regenerate: `ROADMAP.md`
- Create: `validation/release_trials_0_340_454.json`

**Interfaces:**
- Consumes: the shared validator and disposable forward-drill database.
- Produces: aggregate `intermediate_event_lifecycle_rejected: true`, synchronized prerelease metadata, and exact-source saved evidence.

- [x] **Step 1: Write failing drill/release-schema tests requiring the aggregate lifecycle negative control.**
- [x] **Step 2: Implement a private-copy intermediate-STOP fixture that rebuilds the chain, proves structural validity, requires both review denials and verifies unchanged bytes.**
- [x] **Step 3: Synchronize version and durable roadmap sources to 0.340.454 and regenerate the deterministic roadmap.**
- [x] **Step 4: Regenerate and independently verify all 16 bounded release profiles.**
- [x] **Step 5: Run focused tests, complete pytest, compile, dependency integrity, roadmap equality, package inspection, secret scan and reachable-history artifact audit.**
- [x] **Step 6: Obtain independent whole-branch review and address Critical/Important findings with red-green regressions before publication.**
