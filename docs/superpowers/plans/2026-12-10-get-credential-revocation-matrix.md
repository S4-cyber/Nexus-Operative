# GET Credential Revocation Matrix Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bind final credential-revocation behavior for the production activity-collection GET path into the exact offline uncertainty matrix and saved release evidence.

**Architecture:** Extend the existing disposable transport-matrix fixture with a second real `collect_activities` treatment. The treatment uses only synthetic responses and temporary pacing/provider journals, revokes the injected credential callback after the final account response, and proves both reservations remain pending and provider-silent across a fresh retry and cold replay. The independent release consumer owns the exact public schema and authority denials.

**Tech Stack:** Python 3.11, pytest, SQLite-backed paper pacing/provider journals, existing release-trial and roadmap generators.

**Spec:** `ROADMAP.md` M8/M9 and `LAUNCH_DRIVE.md` Next sequence items 2–4, 12 and 24.

## Global Constraints

- Keep every broker, account, routing, funds, live-order, wager and release authority false.
- Use synthetic responses and temporary journals only; do not access a credential store, provider, account, retained market evidence or paid service.
- Preserve OFF-by-default engagement, limits, account checks, reducing exits and the independent emergency stop.
- Add no UI control or modifiable parameter; the seven tabs and black/bright-purple bottom-right hover-help contract remain unchanged.
- Keep the version below 1.0 and retain the read-only 38% weighted baseline with 0/9 accepted stages.
- Publish only after exact-head local verification, saved-evidence regeneration, artifact/privacy review and expected-head comparison.

## Review Focus

- Credential revocation after the final response must not be mistaken for a successful collection.
- Both account and provider reservations must remain pending with exact `ACTIVITY_COLLECTION` bindings.
- A fresh retry must fail before injected opener I/O and must not mutate either journal.
- Fixture output must not expose the synthetic account identifier, key or secret.
- Release validation must reject missing checks, schema extensions, type confusion and promoted authority independently of producer constants.

---

### Task 1: Credential-revocation continuity and release binding

**Files:**
- Modify: `nexus/paper_transport_uncertainty_matrix.py`
- Modify: `tests/test_paper_transport_uncertainty_matrix.py`
- Modify: `nexus/release_trials.py`
- Modify: `tests/test_release_trials.py`
- Modify: `pyproject.toml`
- Modify: `nexus/app.py`
- Modify: `installer/NexusOperative.iss`
- Modify: `tests/test_release_versioning.py`
- Modify: `nexus/release_roadmap.py`
- Regenerate: `ROADMAP.md`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Create: `validation/release_trials_0_340_492.json`

**Interfaces:**
- Consumes: `alpaca_activity_collection.collect_activities(...)`, `PaperReadPacing.inspect()`, and `PaperProviderReadBudget.inspect()`.
- Produces: `get_credential_revocation_fixture_report() -> dict`, one exact matrix component, and one independently validated release check.

- [x] **Step 1: Write the failing behavior tests**

Add tests requiring a credential-revocation fixture that closes all three responses, retains both pending reservations and exact operation bindings, cold-replays exact heads/tokens, denies a fresh retry before provider I/O, preserves both journals after denial, emits no fixture identifier/credential, and cannot promote any external authority.

- [x] **Step 2: Run the focused tests and verify RED**

Run: `python -m pytest -q tests/test_paper_transport_uncertainty_matrix.py tests/test_release_trials.py`

Expected: FAIL because the new credential-revocation component/function and independent release requirement do not exist.

- [x] **Step 3: Implement the minimal real-path fixture and exact matrix schema**

Exercise the real production collector with complete synthetic account/activity/final-account responses. Revoke only through the final credential callback, then replay both temporary journals and perform one fresh provider-silent retry. Return only fixed booleans and false authority flags.

- [x] **Step 4: Bind the consumer independently and verify GREEN**

Update the release validator with literal schemas/check names rather than trusting producer constants. Re-run the focused tests and confirm zero failures.

- [x] **Step 5: Synchronize prerelease metadata and durable roadmap**

Set package, app, installer and tests to `0.340.492`; update source roadmap hardening, generated `ROADMAP.md`, launch/version continuity and preserve the exact progress baseline.

- [x] **Step 6: Regenerate and verify evidence**

Run the bounded release profiles, save `validation/release_trials_0_340_492.json`, validate it against the exact source, build/install the wheel in isolation, run compilation, dependency, UI/workflow and privacy/security checks, then run the complete four-way regression.

- [ ] **Step 7: Commit and publish with an expected-head lease**

Commit one coherent increment, confirm the candidate parent remains hosted commit `f4918b1ed8111399131cee70ca74d4192a970e76`, create a reviewable draft PR without force-push, and report only observed CI.
