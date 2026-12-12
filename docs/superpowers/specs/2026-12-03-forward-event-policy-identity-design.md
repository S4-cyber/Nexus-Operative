# Forward event policy identity

## Intent

Prevent a structurally valid, rehashed intermediate forward event from being
counted as part of a clean session or retained coverage window when its
product, policy identifier, or policy digest does not match the exact policy
admitted for that session. This closes an offline M7.2 observational-coverage
gap; it does not attest a feed, broker, account, market, or strategy.

## Constraints

- Check every retained durable event kind, including START, outcomes,
  scheduler records, pauses, vetoes, and the terminal event.
- Compare the exact `(product, policy_id, policy_sha256)` tuple with the
  already parsed and fingerprint-verified session policy.
- Keep structural event-chain validation separate from semantic policy
  binding so a self-consistent local rewrite cannot pass as the admitted
  policy.
- Preserve legacy quote and admission handling, terminal diagnostic priority,
  read-only review, journal bytes, OFF defaults, limits, exits, and the
  independent emergency stop.
- Add no dependency, control, modifiable parameter, provider request,
  credential access, trading authority, or release authority.

## Approaches

1. Check only the terminal event. Rejected: this is the current gap; a clean
   terminal event can conceal an earlier policy drift.
2. Check intermediate events only inside the coverage reviewer. Rejected:
   direct per-session evidence review would still describe the same retained
   event chain as locally consistent.
3. Add one pure exact-tuple comparator and reuse it at both review layers.
   Selected: one definition covers every event kind while each caller keeps
   its existing public failure semantics.

## Result

`forward_sessions` exposes a pure event-policy binding check. Per-session
reconciliation adds a fixed content-free
`DURABLE_EVENT_POLICY_DISAGREEMENT`, marks the event trace incomplete, seals
the refusal into the existing review receipt, and withholds local consistency.
The retained trial reviewer applies the same check before interval or bundle
credit and returns its existing fixed review failure for a mismatching event,
matching its treatment of quote-policy and terminal-policy disagreement.

Tests must rewrite an interior event and rebuild its complete hash chain so
structural integrity remains true. Wrong product, wrong policy ID, and a
different valid-shaped policy digest must all be rejected while the source
journal remains byte-identical during review. A disposable aggregate release
fixture must prove the negative treatment without publishing event contents.

The app, package, installer, roadmap source, generated roadmap, launch drive,
version history, and saved evidence advance together below 1.0. Weighted
implementation remains 38% (about 40%, 30–45% low confidence) with 0/9
accepted stages because this is local synthetic evidence, not independent
acceptance.
