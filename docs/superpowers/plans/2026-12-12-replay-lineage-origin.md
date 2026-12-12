# Replay Lineage Origin Implementation Plan

**Goal:** Reject an offline derivative/event replay when the first admitted observation for an exact source-record identity is `CORRECTED` or `REVISED`, without weakening valid later revisions.

**Architecture:** Extend the bounded replay chronology check to extract exact built-in identity and revision fields before ordinary observation admission. The first accepted occurrence must be `INITIAL`; invalid lineage contributes the existing fixed `INVALID_REVISION_SEQUENCE` reason even when another admission check fails. Bind one disposable real-loopback negative treatment into the existing 16-profile saved-evidence report.

**Constraints:** No provider request, credential/account access, order, wager, funds movement, dependency, cloud resource, UI control or modifiable parameter. Engagement remains OFF by default. Keep the 9-stage denominator and 38% exact weighted progress baseline unchanged.

### Task 1: Fail-closed replay lineage

**Files:** `tests/test_derivative_event_intelligence.py`, `nexus/derivative_intelligence.py`

- [ ] Add parameterized first-seen `CORRECTED`/`REVISED` tests asserting `INVALID_REVISION_SEQUENCE`, no dataset digest and no replay/action authority.
- [ ] Add an otherwise-unaccepted orphan revision case proving chronology denial is not masked.
- [ ] Run the focused tests and observe the expected red acceptance.
- [ ] Extract exact identity/revision before general admission, require `INITIAL` for an unseen identity, and retain later valid-revision behavior.
- [ ] Run the focused chronology matrix green.

### Task 2: Real-loopback and saved-evidence ownership

**Files:** `tests/test_release_trials.py`, `nexus/release_trials.py`

- [ ] Add red assertions for a new consumer-owned missing-initial denial receipt and authority/schema mutations.
- [ ] Add the bounded local HTTP replay treatment with zero provider requests and all authorities false.
- [ ] Extend the independent release consumer with an exact schema and fixed synthetic values.
- [ ] Run the release-trial tests green.

### Task 3: Prerelease synchronization and verification

**Files:** `pyproject.toml`, `nexus/app.py`, `installer/NexusOperative.iss`, `nexus/release_roadmap.py`, `ROADMAP.md`, `AGENTS.md`, `LAUNCH_DRIVE.md`, `VERSIONING.md`, `docs/DERIVATIVE_EVENT_INTELLIGENCE.md`, generated validation evidence and version/release tests as required.

- [ ] Synchronize prerelease version `0.340.520` and durable scope/non-claims.
- [ ] Regenerate all 16 bounded offline profiles and verify the saved evidence against the final source fingerprint.
- [ ] Run focused, full deterministic, packaging, roadmap, CI-inventory, artifact and secret checks.
- [ ] Obtain independent code review and fix every Critical/Important finding.
- [ ] Publish one stacked draft PR from the exact PR #207 head using a non-forced expected-head lease, then observe hosted CI without canceling or blind reruns.
