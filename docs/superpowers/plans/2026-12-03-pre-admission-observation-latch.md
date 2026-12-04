# Pre-Admission Observation Latch Implementation Plan

**Goal:** Prevent any earlier impossible broker observation from being hidden
by a later terminal snapshot.

- [x] Reproduce the masked-history recovery defect on the exact parent.
- [x] Add exact generic snapshot/admission ordering tests.
- [x] Latch the aggregate condition during durable replay and cold reopen.
- [x] Deny new provider-POST recovery without mutating either journal.
- [x] Deny retained legacy recovery evidence after upgrade.
- [x] Deny request/activity agreement and forward-intent reconciliation.
- [x] Extend offline release fixtures and exact component schemas.
- [x] Synchronize version, installer, roadmap and launch documentation.
- [ ] Generate and strictly verify v0.340.460 saved release evidence.
- [ ] Run focused and complete regression, packaging and security checks.
- [ ] Obtain independent review, repair findings and publish with an exact-head
  lease as a draft PR stacked on the verified v0.340.459 parent.

No task authorizes provider access, real trading, funds movement, credentials,
paid provisioning, release approval or main-branch mutation.
