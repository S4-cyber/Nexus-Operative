# Windows Reconciliation Boundary Diagnostics Plan

**Goal:** Replace the generic hosted-Windows reconciliation child failure with
one fixed, privacy-safe component code while preserving fail-closed release
behavior and process-control propagation.

**Evidence:** PR #190's Windows `offline-release-evidence` job failed with
`RELEASE_TRIAL_RECONCILIATION_ACCEPTANCE_CHILD_FAILED`. Its exact parent passed
on the same runner family with the reconciliation profile taking 222.827s.
The current profile passes locally in about 43s, including when platform
selection reports Windows, so no runtime safety change is justified yet.

## Constraints

- No provider, credential, account, order, funds, cloud, UI, or live-feed access.
- Never expose child exception text, paths, or fixture payloads.
- `KeyboardInterrupt` and `SystemExit` must propagate unchanged.
- Engagement and money movement remain OFF; all authority flags remain false.
- Preserve the 38% / 30--45% / 0-of-9 acceptance baseline.

## Task 1: Test the diagnostic boundary

- [x] Add a red unit test proving an ordinary component exception becomes the
      exact fixed boundary code and leaks none of its private text.
- [x] Add a red unit test proving process-control exceptions retain exact object
      identity rather than being collapsed.

## Task 2: Add the minimal component wrapper

- [x] Add one release-trial-only helper that accepts a static code and callback.
- [x] Route every reconciliation-acceptance fixture invocation through a named
      static boundary; do not change fixture order, results, or validators.
- [x] Run focused and synchronized reconciliation/release tests.

## Task 3: Synchronize and verify the prerelease candidate

- [x] Synchronize the prerelease version, roadmap, launch/version documents,
      installer/app metadata, and saved evidence.
- [x] Run all required shards, release profiles, saved-evidence verification,
      Windows/installer/Portal contracts, security checks, package checks, and
      artifact/secret scans.
- [ ] Publish only from the exact PR #190 hosted head with a fast-forward
      expected-head lease. Use the resulting hosted Windows code to continue
      root-cause analysis; do not call diagnostics a release-gate fix.
