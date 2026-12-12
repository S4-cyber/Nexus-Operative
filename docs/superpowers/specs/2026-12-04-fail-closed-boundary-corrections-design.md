# v0.340.476 fail-closed boundary corrections design

## Intent

Close three independently reproduced fail-open review/safety gaps without adding
provider access, credentials, retries, routing, funds movement, UI controls or
release authority.

## Selected approach

Use the existing narrow boundaries rather than adding new abstractions:

1. Treat an exact zero-filled order snapshot as the empty cumulative-fill
   prefix, so its timestamp can be checked against one unique first greater
   fill. Keep average-price comparison disabled for zero quantity and keep
   duplicate successor boundaries unevaluated.
2. Require exact built-in strings for every portable paper-observation key and
   string scalar before equality, membership, parsing, hashing or
   serialization. Reject equality/hash-forging subclasses before retained
   arithmetic.
3. Split packaged emergency root selection from ordinary desktop
   configuration. The emergency launcher selects the requested pathname
   without creating it; `emergency_cut_tool.activate()` remains the sole owner
   of the existing absent-root identity, priority, pinning and creation path.

Alternatives rejected: treating zero snapshots as permanently unevaluable
would preserve a known chronology bypass; normalizing polymorphic strings
would copy unallowlisted private text across the public boundary; deleting a
launcher-created root before activation would introduce a new destructive
race rather than preserving the established emergency boundary.

## Safety and acceptance

- Drive every correction from a real-behavior test that fails on v0.340.475.
- Preserve byte-identical read-only journals during broker review.
- Preserve strict comparisons at equal timestamps and conservative ambiguity
  when a successor cumulative boundary is duplicated.
- Preserve OFF-by-default engagement, bounded limits, account checks,
  reducing exits, fail-closed behavior and independent emergency stop.
- Add no button or modifiable parameter, so the seven-tab and black/bright-
  purple bottom-right hover-help contract is unchanged.
- This is offline M4/M7/M8/M9 hardening only. It is not broker/account/source,
  fee/hold/funds, sustained-market, native-Windows, cloud, performance,
  profitability, release or owner acceptance.
- Keep the weighted baseline at 38% exact (about 40%, 30--45% low confidence)
  and 0/9 independently accepted stages.

## Verification

Observe each regression fail first, implement the smallest correction, then
run focused broker/observation/emergency suites, mandatory bounded release
profiles with saved-evidence verification, Windows/installer/browser contract
tests, full regression shards, packaging, dependency and secret/artifact
checks. Publish only from the exact reviewed tree with an expected-head lease.
