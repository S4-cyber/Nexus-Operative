# GET Permission Revocation Matrix Implementation Plan

> **For agentic workers:** Execute each task in order with red/green tests and independent verification before publication.

**Goal:** Bind a real local Alpaca GET permission-revocation boundary into the release transport uncertainty matrix, proving that a revoked read remains durably pending, cold-replays exactly and cannot retry provider I/O automatically.

**Architecture:** Add one disposable, injected GET fixture to `nexus.paper_transport_uncertainty_matrix`. The fixture runs the production `collect_activities` path against local synthetic responses and temporary pacing/provider-budget journals, revokes permission after the second response opens, then independently inspects cold state and attempts a fresh blocked retry. The matrix and release consumer validate exact, independent schemas and expose only compact booleans.

**Tech Stack:** Python 3.10+, standard-library temporary files and JSON, pytest, existing paper-read pacing/provider-budget journals and release-evidence tooling.

**Spec:** `ROADMAP.md` M8.2, `LAUNCH_DRIVE.md`, `VERSIONING.md`, and existing paper-only authority boundaries.

## Global Constraints

- Keep provider access, credentials, runtime engagement, orders, wagers and funds movement OFF.
- Use only fixed synthetic account/activity values, an injected opener and temporary local journals.
- Preserve exactly 16 bounded release profiles, exact weighted progress 38%, the 30–45% uncertainty range and 0/9 accepted stages.
- Keep the version below 1.0 and synchronize package, app, installer, roadmap and saved evidence only after complete verification.
- Add no dependency, cloud resource, UI control or modifiable parameter.
- Keep release-consumer validation independent of producer constants.

## Review Focus

- Revocation must be observed after the second GET response opens and before a third request is possible.
- Both responses must close, while pacing and provider-budget reservations remain durably pending.
- Cold journal heads and pending tokens must match the original process view.
- A fresh collection attempt must fail before provider I/O and must not rearm or automatically retry.
- No account number, credential, retained market evidence or provider-derived data may enter the report.

---

### Task 1: Red-first revocation fixture contract

**Files:**
- Modify: `tests/test_paper_transport_uncertainty_matrix.py`
- Modify: `tests/test_release_trials.py`

**Interfaces:**
- Consumes: a new disposable GET revocation fixture report.
- Produces: exact-schema matrix and release-consumer failures until implementation exists.

- [ ] Add exact success, pending-state, cold-replay, no-retry and denied-authority assertions.
- [ ] Add missing, extra, type-confused, forged-source and promoted-authority rejection cases.
- [ ] Add a release-consumer-owned assertion for the new matrix check.
- [ ] Run focused tests and record the expected failure.

### Task 2: Production GET revocation fixture and matrix binding

**Files:**
- Modify: `nexus/paper_transport_uncertainty_matrix.py`
- Modify: `nexus/release_trials.py`

**Interfaces:**
- Consumes: production `collect_activities`, temporary read journals and injected local responses.
- Produces: a compact exact-schema report with no raw evidence and one new matrix treatment check.

- [ ] Implement the minimal disposable fixture and exact schema.
- [ ] Bind it to matrix review and fixture composition without changing the three surface count.
- [ ] Hard-code the new check in the independent release consumer.
- [ ] Run focused matrix, collection and reconciliation release tests green.

### Task 3: Prerelease evidence synchronization

**Files:**
- Modify: `pyproject.toml`, `installer/NexusOperative.iss`, `nexus/app.py`, `nexus/release_roadmap.py`, `AGENTS.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`, and version assertions.
- Generate: `ROADMAP.md`, `validation/release_trials_0_340_491.json`

**Interfaces:**
- Consumes: verified GET revocation matrix evidence and unchanged action-authority boundaries.
- Produces: one synchronized v0.340.491 prerelease tree with independently verified exact-source evidence.

- [ ] Update version and durable scope statements without changing accepted gates or progress.
- [ ] Regenerate all 16 bounded profiles and independently verify saved evidence.
- [ ] Run complete regression shards, release checks, packaging, browser/installer inventories and secret scans.
- [ ] Publish a stacked review commit only after exact-parent and expected-head checks succeed.
