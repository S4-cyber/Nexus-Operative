# Forward lifecycle replay

## Intent

Make retained forward-session review enforce the same lifecycle progression
that the paper runner enforces while writing. A structurally valid, coherently
rehashed history must not receive a complete trace or incident-free trial
credit if it continues ordinary work after STOP or PAUSED, starts twice, or
contains an event whose runtime clock sample was untrusted.

## Current gap

The event-chain reader proves payload shape, hashes, table identity and order.
The reconciliation and retained-trial readers additionally prove counters,
time/cycle monotonicity, policy identity and endpoint agreement. Neither
reader replays the runtime lifecycle state machine. Consequently a retained
`START -> HOLD -> STOP -> HOLD -> STOP` sequence with matching counters and a
clean final tail can currently report a complete trace and incident-free
coverage even though `paper_forward._record` would never persist the second
HOLD.

## Goals

- Require the first retained event to be the only START, at cycle zero,
  without quote evidence, and at the session's exact `started_at` value.
- Treat PAUSED and STOP as terminal lifecycle decisions. After the first one,
  only another acknowledgement of that same terminal decision is admissible.
- Require every retained event to carry `clock_sample_valid is True`; a later
  clean terminal acknowledgement must not erase an earlier untrusted clock.
- Apply one pure validator in per-session reconciliation and retained-window
  review so the two evidence surfaces cannot drift.
- Preserve raw declared coverage as a diagnostic while withholding complete
  trace, local consistency, review receipt truth and incident-free credit.
- Add mandatory aggregate-only disposable negative evidence without retaining
  event contents or modifying the source journal.

## Non-goals

- No provider, account, credential, network, cloud, funds or routing work.
- No change to paper-runner write behavior, strategy, limits, account checks,
  reducing exits, emergency-stop independence or automatic engagement.
- No attempt to promote synthetic coverage to genuine-feed or broker-paper
  acceptance.
- No new Portal control or modifiable parameter.

## Approaches

1. Duplicate lifecycle checks in both readers. Rejected because the two
   acceptance surfaces would acquire separate state machines and could drift.
2. Reject lifecycle anomalies only in the low-level chain reader. Rejected
   because that layer intentionally proves structural integrity and lacks the
   authoritative session `started_at` and final state needed for semantics.
3. Add one pure validator in `forward_sessions` and consume it from both
   readers. Selected because the session metadata and complete event sequence
   are already present at both call sites, while structural and semantic
   evidence remain explicitly separate.

## Result contract

`forward_sessions.event_lifecycle_binding(points, started_at, state)` returns
fixed, content-free reasons and the invalid retained event sequences. The
validator never repairs, normalizes or writes evidence. It emits
`DURABLE_EVENT_LIFECYCLE_DISAGREEMENT` for impossible state progression and
`DURABLE_EVENT_CLOCK_UNTRUSTED` for any untrusted event clock sample.

Per-session reconciliation includes those reasons, marks the event trace and
receipt inconsistent, and retains all existing diagnostics. Retained-window
review marks the session trace incomplete and classifies in-window invalid
events as incidents. The raw unioned coverage diagnostic may remain visible,
but incident-free coverage must be false.

The mandatory release fixture inserts an intermediate STOP into a private
copy, rebuilds the exact chain and head, confirms structural integrity,
requires lifecycle rejection from both review layers, and proves the source
and reviewed copy stay byte-identical during review.

Version, package, installer, roadmap source, generated roadmap, durable
release notes and saved evidence advance together to a prerelease below 1.0.
Weighted progress remains 38% (about 40%, 30–45% low confidence) with 0/9
accepted stages because this is local synthetic M7.2 evidence only.
