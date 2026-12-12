# Windows Fixture Path-Independence Plan

**Goal:** Remove OS-sensitive pathname spelling from the paper-POST aggregate
fault injection while preserving the independently tested production safety
behavior.

## Evidence and constraints

- Exact-head PR #191 Windows release evidence named the transport-matrix fixture.
- All four shards reported the aggregate submission fixture false at
  `active_process_control_survives_safety_closure_failure`.
- The independent production-path test for the same process-control and closure
  collision passed on Windows.
- Runtime provider, account, store, stop, authority and UI behavior must not change.

## Tasks

- [x] Recover exact PR #191 and development heads without rewriting either ref.
- [x] Confirm Python 3.11 versus 3.12 is not the differentiator on Linux.
- [x] Make the serialized disposable fault injection path-independent.
- [x] Run focused production and aggregate cases on Python 3.12 and 3.11.
- [x] Run full regression shards, release profiles, saved-evidence verification,
      package, Windows/installer/browser contracts and security scans.
- [ ] Publish from the exact PR #191 head with a new expected-head lease and
      inspect fresh exact-head hosted Windows evidence.
