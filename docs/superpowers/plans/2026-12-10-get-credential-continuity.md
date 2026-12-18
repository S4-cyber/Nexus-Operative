# GET Credential Continuity Implementation Plan

**Goal:** Prevent a saved activity-collection credential change from allowing a later pagination or final-account GET, while retaining the existing conservative pending-review recovery state.

**Architecture:** Sample the captured credential-continuity callback immediately before any continuation-page GET. A change observed after the preceding response closes is therefore refused before the next request, without adding repeated vault reads to unrelated generic account-read checkpoints. The existing final and retention checks remain defense in depth. Release evidence will exercise the production collector with injected responses and disposable journals only.

## Constraints

- No provider, vault, account, order, wager, funds, cloud or paid-service access.
- No automatic retry or reservation release after uncertainty.
- Preserve OFF defaults, bounded limits, account checks, independent emergency stop and all Portal conventions.
- Preserve 16 release profiles, weighted progress 38% (30–45%, low confidence), and 0/9 accepted stages.
- Keep the version below 1.0 and publish only after exact-source evidence, packaging and regression verification.

## Tasks

1. Add red-first collector coverage proving a credential change after the first activity response closes blocks the continuation GET.
2. Add the collector's pre-continuation credential checkpoint without changing the generic read-session contract; run focused green tests.
3. Extend the disposable GET credential fixture and independent matrix/release-consumer schema with the pre-next-request boundary.
4. Synchronize v0.340.493 version, roadmap, launch record and saved evidence without changing acceptance claims.
5. Run complete regression shards, release profiles, evidence verification, packaging, artifact/secret checks and independent review; publish with an expected-head lease only if all available gates pass.
