# Activity release contracts implementation plan

**Goal:** Make the collection, standalone activity-acceptance, and composed
activity profiles consumer-owned exact release contracts.

**Safety boundary:** This is disposable synthetic evidence validation only. It
adds no provider request, credentials, account access, order, funds, runtime
engagement, dependency, button, modifiable parameter, authority, or accepted
stage. Existing OFF defaults, limits, exits, account checks, fail-closed paths,
independent emergency stop, tabs, and hover help remain unchanged.

## Task 1: Demonstrate producer-authorized drift

**Files:**
- Modify: `tests/test_release_trials.py`

- Add negative controls for producer-approved extra and missing fields across
  the collection envelope and request-derived report, the standalone process-
  death acceptance report, and the activity profile's outer report, retained
  review, request/activity link, and accepted link.
- Add negative controls for producer-approved check/authority shrinkage and
  producer-approved scope promotion where scope is currently imported.
- Run only the new tests and retain the expected red failures.

## Task 2: Pin consumer-owned contracts

**Files:**
- Modify: `nexus/release_trials.py`

- Replace producer schema/check/authority/scope imports with fixed consumer
  contracts for all seven reviewed dictionaries.
- Preserve existing semantic checks and every authority denial.
- Run the new negative controls and existing activity/release tests green.

## Task 3: Synchronize and verify the prerelease increment

**Files:**
- Modify: `pyproject.toml`
- Modify: `nexus/app.py`
- Modify: `nexus/release_roadmap.py`
- Modify: `ROADMAP.md`
- Modify: `installer/NexusOperative.iss`
- Modify: `tests/test_release_versioning.py`
- Modify: `AGENTS.md`
- Modify: `LAUNCH_DRIVE.md`
- Modify: `VERSIONING.md`
- Create: `validation/release_trials_0_340_470.json`

- Keep progress at the read-only 38% weighted baseline, roughly 40% with a
  30–45% low-confidence range and 0/9 accepted stages.
- Run focused tests, all release profiles, saved-evidence verification, full
  regression, packaging, audits, and independent review before publication.
- Publish only from the exact v0.340.469 hosted head after rechecking its lease.
