# Emergency CLI Process-Control Implementation Plan

**Base:** v0.340.438 exact tree `d428dc8889a175c71ceb5ff90a00a28b2b629c3d`

**Goal:** Make both emergency-stop CLI boundaries fail closed with status 2
for ordinary and classified process-control failures without swallowing
unrelated `BaseException` values.

- [x] Add red direct tests for `KeyboardInterrupt`, `SystemExit(0)`, nonzero
  `SystemExit`, nested native process-control groups, fixed output privacy, and
  unrelated `BaseException` propagation at both boundaries.
- [x] Reuse the iterative process-control classifier in the emergency command
  and installed launcher; keep `activate` unchanged.
- [x] Add an exact-schema synthetic fixture and bind it into the mandatory HTTP
  release profile with every authority flag false.
- [x] Run affected tests, deterministic roadmap generation, saved-evidence
  generation/verification, complete regression shards, packaging, secret
  scans, and applicable browser/Windows workflow inspection.
- [x] Synchronize app/package/installer/docs at pre-1.0 version 0.340.439,
  independently review, and publish only with an exact-base lease.
