# Interrupted POST terminal recovery design

## Intent

Allow an `INTERRUPTED_UNKNOWN` paper-provider POST to clear only its shared-local review latch after the retained request journal proves a terminal observation for the exact original client order ID. This closes a durable reconciliation dead end without permitting a retry, reclaiming attempt capacity, shortening cooldown, or enabling live or money-moving actions.

## Constraints

- Paper-only behavior; all engagement, live-routing, and money-moving permissions remain off.
- One exact account, payload, client-order digest, blocked attempt head, blocked outcome, request-resolution head, and active owner must bind the recovery.
- The request proof must say the submission attempt was marked, the terminal observation is retained, and lookup by the original ID is no longer required.
- Recovery history is append-only. It must retain the blocked outcome and never rewrite the interrupted attempt.
- A recovered interruption may satisfy review/activity binding only when the recovery record and accepted terminal activity agree exactly.
- Windows tests must accept the platform's stronger denial of open-file replacement and must not assert unsupported POSIX mode bits.
- No new dependency, service, credential, UI control, or external API.

## Approaches considered

1. Treat every interrupted attempt as permanently unrecoverable. This is maximally conservative but leaves an owner-replacement interruption blocked even after exact terminal evidence exists, so it prevents durable reconciliation.
2. Reuse the existing exact unknown-outcome recovery boundary for a narrowly enumerated second blocked outcome. This preserves one proof format, one append-only budget, and all existing fail-closed checks. Chosen.
3. Add a separate interruption-recovery journal and command. This duplicates ownership and proof logic, creates cross-journal atomicity risk, and is unnecessary for two states with the same terminal-evidence requirements.

## Result

The existing recovery command accepts only `OUTCOME_UNKNOWN` and `INTERRUPTED_UNKNOWN`. It records the exact blocked outcome, requires the stronger request proof, and exposes recovered-interruption counts to review, activity review, the uncertainty matrix, and release trials. Unrecovered interruptions remain blockers. The version stays below 1.0 and no release stage is accepted by this implementation alone.
