# Final Emergency-Cut Cross-Check Design

## Problem

The standalone local-paper emergency cut performs a cold durable-halt replay,
samples the final latch, and then checks only the order-journal file identity.
A cooperating reset can rewrite the same SQLite inode and clear the latch during
that last identity-only observation. The command can therefore return
`VERIFIED` even though a fresh replay is no longer halted and the latch is
absent.

## Required behavior

The final public result must be based on a crossed, read-only observation of
the exact latch and the durable journal state:

1. require the final canonical latch identity;
2. capture a bounded, sidecar-free fingerprint of the exact journal;
3. replay the exact journal and confirm the original halt acknowledgement;
4. require the same canonical latch identity again;
5. require the journal fingerprint to remain unchanged; and
6. if that closing fingerprint rejects, re-sample the canonical latch before
   publishing its independent field; and
7. bracket those observations with the pinned data-root identity, treating
   ordinary resolution loops as failed identity observations.

The durable replay may retain the existing maximum of three observations for
transient read faults. It must not issue another halt, reset, retry a mutation,
start the desktop, use the network, read credentials, or grant broker, funding,
live, cloud, money-movement, or release authority.

If reset changes the journal or clears the latch during the final durable
replay, the result is `UNCONFIRMED`, `passed=False`, and cannot retain stale
positive latch or durable-halt fields. Historical evidence that the latch
preceded the first halt attempt may remain historical, but cannot authorize a
verified result. This remains a bounded sampled witness, not protection
against a later explicit reset after the final observation.

## Evidence and compatibility

Tests use disposable local stores and the real reset/clear operations to cover
interleavings around the final replay and immediately before closing
fingerprint validation. A saved exact-schema HTTP-profile fixture must prove
the healthy crossed observation, reject a reset/clear injected at that exact
boundary, and retain every external authority flag as false. No Portal button or editable parameter changes, so
the seven-tab beginner controls and black/bright-purple bottom-right help are
unchanged.

This is local emergency-stop truthfulness evidence only. It is not native
Windows, broker/account/source, sustained-market, cloud, funding, live, or
release acceptance and closes no accepted stage.
