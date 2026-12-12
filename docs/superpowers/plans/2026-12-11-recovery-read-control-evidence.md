# v0.340.498 recovery read-control evidence

## Scope

Close the remaining durable evidence gap for original-ID recovery permission,
wall-clock and elapsed-clock callback failures. Preserve all existing
fail-closed runtime behavior and external-authority denials.

## Test-first implementation

1. Require recovery-specific permission and clock treatments from the exact
   POST/GET/SSE matrix and independent saved-evidence consumer.
2. Arm each callback only after the third injected recovery response opens.
3. Exercise ordinary and callback-originated inspection exceptions, fixed
   private-safe diagnostics, closed responses and pending lookup/no snapshot.
4. Exercise `KeyboardInterrupt` and `SystemExit` to keep process-control
   signals observable.
5. Reopen request, account-pacing and provider-budget journals; require exact
   `ORIGINAL_ID_RECOVERY` bindings and matching cold evidence.
6. Attempt one fresh recovery and require provider-silent pending-review
   denial with byte-stable journals and unchanged retained heads/tokens.
7. Synchronize prerelease version, roadmap and saved evidence; run complete
   release verification before publication.

## Non-goals

No provider, vault, account, order, retry, funds, wager, retained market data,
dependency, cloud, UI or production-feed change. No gate acceptance, progress
increase, trading permission, profitability statement or launch prediction.
