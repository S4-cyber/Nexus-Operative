# Intermediate fill snapshot consistency plan

**Goal:** Reject a retained intermediate cumulative average that conflicts
with the exact explicit fill prefix even when the terminal average agrees.

**Architecture:** Add one pure prefix-consistency predicate to
`broker_activity_review`, invoke it while reviewing each unambiguous snapshot
timeline, and let the existing request/activity composition propagate the
fixed blocker. Extend the mandatory disposable fixture and release schema.

### Task 1: Pin the defect with red tests

**Files:** `tests/test_broker_activity_review.py`,
`tests/test_broker_request_activity_review.py`

- Add both receipt arrival orders for fills at 98 and 100, an intermediate
  quantity-one snapshot claiming average 97, and terminal quantity two average
  99.
- Require the fixed disagreement reason, no merged normalization, overall
  request/activity disagreement, unchanged journal bytes, and no authority.
- Add an incomplete-prefix control which remains unproven rather than being
  described as a contradiction.
- Run the focused tests and observe the contradiction tests fail on v0.340.451.

### Task 2: Implement exact-boundary comparison

**Files:** `nexus/broker_activity_review.py`

- Build normalized fills by order and cumulative quantity.
- Compare only a chain beginning at zero, advancing by each explicit quantity,
  and reaching the snapshot quantity exactly.
- On exact-notional disagreement, add
  `SNAPSHOT_CUMULATIVE_FILL_AVERAGE_DISAGREEMENT`, mark the order revised, and
  preserve existing normalization withholding.
- Run focused tests green in both receipt orders.

### Task 3: Make the release fixture mandatory

**Files:** `nexus/broker_activity_review.py`,
`nexus/broker_request_activity_review.py`, `nexus/release_trials.py`,
`tests/test_release_trials.py`

- Add aggregate booleans for intermediate-snapshot rejection and downstream
  request/activity rejection; expose no raw price, quantity, time or ID.
- Mutation tests must fail when either boolean is missing or false.
- Run the release-profile focus and saved-evidence verification.

### Task 4: Synchronize and verify v0.340.452

**Files:** package/app/installer version sources, generated roadmap,
`AGENTS.md`, `VERSIONING.md`, `LAUNCH_DRIVE.md`, saved validation evidence.

- Keep progress at 38% weighted, 30–45% uncertainty and 0/9 accepted stages.
- Run affected tests, complete regression, 16 release profiles, independent
  evidence verification, packaging, repository scans and independent review.

## Review focus

- Duplicate explicit fills must not double count.
- Equal-time conflicting snapshots must retain their existing higher-priority
  ambiguity result.
- A nonzero unknown fill prefix must never be inferred.
- Zero-filled snapshots with no average remain unchanged.
- Receipt arrival order must not alter the result.
