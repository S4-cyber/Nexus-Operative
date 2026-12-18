# Release Profile Authority Invariant Design

## Problem

The bounded offline release consumer validates every profile-specific schema,
but 54 nested offline-only authority declarations in the saved `activity`,
`balance`, `retained_balance`, and `observation_review` profiles can currently
be promoted from exact `false` to `true` without invalidating the profile. A
forged saved report with one of those promotions therefore also reaches the
independent evidence verifier.

## Decision

After all profile-specific checks, `nexus.release_trials` will walk only exact
built-in dictionaries and lists, without invoking polymorphic mapping methods,
and require a consumer-owned set of eleven offline authority field names to be
the exact singleton `False` wherever they occur. The walk is iterative and
identity-bounded so direct in-process callers cannot create an unbounded cycle;
JSON reports remain naturally acyclic.

The invariant is intentionally owned by the release consumer rather than by
producer flag constants. Producer schema checks remain responsible for exact
membership and profile semantics; the final invariant is a defense-in-depth
denial that cannot grant authority and does not infer acceptance from a field's
absence.

## Safety and scope

The change performs no I/O and adds no provider, credential, account, order,
funds, retry, reset, cloud, feed, UI, or release authority. It changes no
button or editable parameter, so the seven beginner tabs and black/bright-
purple bottom-right hover help remain unchanged. It is M9 saved-evidence
integrity only, not broker-paper, sustained-market, native-Windows, production-
feed, release, trading, profitability, or launch acceptance.

## Verification

Tests will first prove representative nested promotions are accepted, then
require all eleven field classes to fail with the fixed
`RELEASE_TRIAL_UNEXPECTED_NESTED_AUTHORITY` code. Separate tests will prove a
producer flag constant cannot relax the consumer invariant, the saved-evidence
verifier fails closed, and exact non-built-in mappings are not traversed.
