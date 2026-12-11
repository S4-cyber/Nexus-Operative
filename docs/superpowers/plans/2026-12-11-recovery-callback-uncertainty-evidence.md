# v0.340.497 recovery callback uncertainty evidence

## Scope

Close the remaining evidence gap after the private-safe original-ID recovery
credential callback boundary: prove the same failure retains the broker lookup
and both durable GET reservations across cold replay, and that a fresh attempt
is denied without provider I/O or journal mutation.

## Test-first implementation

1. Require distinct exact-schema recovery fields from the credential component
   of the POST/GET/SSE uncertainty matrix.
2. Exercise both ordinary and callback-originated inspection exceptions through
   the production recovery coordinator with three disposable journals.
3. Require the fixed diagnostic, three closed responses, pending lookup with no
   snapshot and exact `ORIGINAL_ID_RECOVERY` bindings.
4. Reopen all journals, compare request/pacing/provider heads and tokens, and
   attempt one fresh recovery with an opener that must receive zero requests.
5. Require byte-identical journals after denial and make the release consumer
   own the new check independently of producer constants.
6. Synchronize prerelease version, roadmap and saved evidence; run complete
   release verification before publication.

## Non-goals

No provider, vault, account, order, retry, funds, wager, retained market data,
dependency, cloud, UI or production-feed change. No gate acceptance, progress
increase, trading permission, profitability statement or launch prediction.
