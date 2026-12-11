# Replaced-owner interruption process-control groups plan

**Base:** `539101606fa31a9c25d97776954e2a1ccf1defdc`

**Goal:** Preserve bare/grouped operator process control and fixed durability
denials through paper POST lost-acknowledgement boundaries without changing
any trading authority.

## Task 1: Characterize the gap with failing tests

- Add direct tests for process control before and after the durable append and
  during both cold receipt reads.
- Add nested `BaseExceptionGroup` identity tests and an iterative deep-nesting
  classifier test when the runtime supports native groups.
- Add an ordinary `ExceptionGroup` lost-acknowledgement replay test.
- Add CLI tests for bare/grouped process control, including `SystemExit(0)`.
- Add red pre-POST tests proving provider-budget and request-marker commit
  durability failures currently reach one POST, plus recovery/interruption
  tests proving the same denial is currently treated as a lost acknowledgement.
- Run the focused interruption tests and record the expected failures.

## Task 2: Implement the shared classifier and interruption boundary

- Add a Python-3.10-safe iterative process-control classifier.
- Refactor resolved-unknown recovery to import the shared implementation with
  no behavior change.
- Re-raise original bare/grouped process-control objects from interruption
  write/receipt catches.
- Map supported CLI failures to the existing fixed status 2.
- Re-raise fixed commit-durability uncertainty before cold receipts can grant
  reservation, recovery, or interruption progress.
- Run the focused recovery and interruption suites.

## Task 3: Bind mandatory evidence

- Extend the single-attempt submission fixture with exact provider-budget and
  request-marker commit-durability denials, requiring zero POSTs plus the
  conservative retained reservation/marker state.
- Extend the interruption fixture with isolated per-call subclasses and
  content-free group-support/preservation fields.
- Extend exact release-trial and uncertainty-matrix schemas and negative
  mutation tests.
- Run focused fixture, release-trial, and matrix tests.

## Task 4: Synchronize the prerelease and durable roadmap

- Bump app, package, installer, and roadmap revision to `0.340.437`.
- Add current-hardening continuity to `AGENTS.md`, `LAUNCH_DRIVE.md`, and
  `VERSIONING.md`.
- Regenerate `ROADMAP.md` deterministically.
- Generate and independently verify exact-source saved evidence.

## Task 5: Verify and publish

- Run the complete deterministic regression, compile/dependency checks,
  roadmap comparison, controller/browser inventory checks, packaging, public
  artifact audit, and credential scan.
- Obtain independent read-only review and resolve Important findings with a
  red/green regression.
- Commit one coherent increment, verify the remote expected head is unchanged,
  publish a new stacked draft branch/PR without overwriting another branch,
  and observe exact-head hosted CI.

## Review focus

- Original object identity for nested process-control groups.
- No recursion-limit failure in classification.
- Ordinary grouped lost acknowledgements remain cold-replayable.
- CLI cannot report apparent success for `SystemExit(0)`.
- Python 3.10 importability and exact evidence-schema behavior.
- No authority, UI, privacy, or accepted-stage expansion.
