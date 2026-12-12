# Recovery Result Head Binding Design

## Intent

Prevent original-client-ID paper recovery from publishing a terminal journal
result unless the result is independently replayed from the exact request
journal head committed by the checked lookup-result write. The guard closes a
local time-of-check/time-of-use gap between the durable lookup commit and the
final credential/read-control checks.

## Constraints

- Preserve explicit read-only paper authorization and every existing account,
  credential, permission, clock, pacing and provider-budget fence.
- Add no provider request, retry, submission, order, funds movement, automatic
  repair, cloud resource, dependency, button or modifiable parameter.
- Keep every engagement, money, routing, broker, live and release authority
  false.
- A concurrent request-journal head advance or forged write return must fail
  closed while retaining the real terminal observation and pending read-budget
  evidence for review.
- Process-control signals remain observable and are never collapsed into an
  ordinary diagnostic.

## Approaches

1. **Unlocked final replay.** Re-read the journal after the terminal write and
   compare the result. This is small but leaves another race between replay and
   publication, so it is rejected.
2. **Exact committed head plus locked snapshot.** Return the committed lookup
   head from the checked journal write, enter the existing bounded
   writer-exclusion snapshot at that exact head, compare the complete result to
   the independently replayed request, and hold the guard through final
   credential/checkpoint/result-projection work. This is selected because it
   reuses the established local composition boundary and gives a clear
   linearization point without widening provider authority.
3. **Hold the request-journal lock across provider I/O.** This would eliminate
   the gap but would keep a local write lock over bounded network reads and
   create unnecessary contention/failure coupling, so it is rejected.

## Design

`BrokerRequestJournal._lookup_write` will include the exact current committed
head in both ordinary and exact-duplicate lookup returns. `recover_original`
will require that head, enter `locked_request_snapshot`, and compare an exact
consumer-owned result shape against the replayed request summary, lookup token
and fixed hypothetical GET description. The existing post-commit credential
sample, read-session checkpoint and result projection will run inside that
guard. Context exit rechecks pathname identity and bounded content before
writer exclusion is released.

The uncertainty matrix and release consumer will own fixed checks for two
negative treatments: a real post-commit head advance and a forged writer
return. Both must retain the genuine terminal observation, preserve the read
budgets, deny a fresh provider attempt before I/O and expose no private data.

## Acceptance boundary

This is injected same-host durability/reconciliation evidence only. It does not
attest a provider, authenticate an account, establish broker-wide locking,
prove physical durability or market realism, accept sustained trials, grant
trading permission, or approve release.
