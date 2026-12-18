# POST terminal commit-durability boundary design

## Intent

Prevent the explicit single-attempt paper submission path from reporting a
successful locally reconciled POST when the terminal provider-budget append
raised its exact SQLite commit-durability uncertainty. Cache-visible pages are
not durable acknowledgement after a failed main-file flush.

## Goals

- Propagate the exact built-in
  `PAPER_PROVIDER_POST_BUDGET_COMMIT_DURABILITY_UNCERTAIN` failure from
  `PaperProviderPostBudget.finish(..., outcome='RESPONSE_OBSERVED')`.
- Stop before `_post_budget_completion_head` cold receipt replay.
- Preserve the already-issued single provider POST and the retained response;
  do not retry, roll back, re-arm, reclaim capacity, or issue another write.
- Preserve ordinary opaque lost-acknowledgement cold replay.
- Bind the fail-closed treatment into mandatory disposable release evidence
  with every external authority false.

## Non-goals and anti-goals

- No real provider, credential, account, market, funds, cloud, or Windows
  access.
- No change to live permissions, paper engagement defaults, limits, exits,
  emergency-stop independence, UI controls, tabs, or hover help.
- No claim of physical-power-loss durability, broker acceptance, sustained
  trial realism, profitability, release approval, or trading permission.
- Do not broaden the change to unrelated fee-projection consistency or the
  response-observation safety-closure path in this increment.

## Approaches considered

1. **Treat every terminal completion exception as fatal.** Rejected because an
   ordinary post-commit lost acknowledgement is safely recoverable through the
   existing exact cold receipt and must remain supported.
2. **Recognize the exact durability diagnostic before cold replay.** Selected.
   It reuses the existing allowlisted classifier already applied to reservation
   and request-marker commits, changes only the unsafe exception branch, and
   preserves one-attempt behavior.
3. **Attempt a second finish or repair transaction.** Rejected because it
   invents durability and capacity authority after an uncertain commit.

## Design

The terminal `finish` handler catches its existing ordinary exception as a
named value and calls `raise_if_nonrecoverable_acknowledgement(error)` before
the existing lost-acknowledgement path. An exact allowlisted durability
failure is re-raised unchanged. Other ordinary exceptions continue to the
unchanged `_post_budget_completion_head` proof.

A regression injects a real main-file `fsync` failure only during the terminal
`RESPONSE_OBSERVED` append. It proves the exact denial is raised, the completion
receipt is never read, exactly one POST occurred, and the cache-visible
terminal row plus normalized response remain retained for explicit review.
The existing ordinary lost-ack test remains the positive recovery control.

Mandatory synthetic evidence records that terminal completion durability
uncertainty stops before cold replay and grants no authority. Version, app,
installer, generated roadmap, launch drive, and versioning remain synchronized
at pre-1.0 `0.340.444`; the weighted estimate remains 38% (30–45%, low
confidence) and 0/9 stages accepted.

