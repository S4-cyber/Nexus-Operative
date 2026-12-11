# Pre-Admission Observation Latch Design

## Problem

The durable request summary retained only the latest broker snapshot. A
nonterminal observation timestamped before checked submission admission could
therefore be hidden by a later terminal observation. Recovery and activity
review saw only the later snapshot and could grant local evidence credit.

## Design

During deterministic request-journal replay, compare every normalized snapshot
with the durable admission marker using the existing exact nanosecond ordering.
Latch a monotonic `pre_submission_observation_detected` boolean. Never clear it,
including after later observations or cold reopen. Equality is admissible and a
legacy request without an admission marker does not gain a timing claim.

Consume the latch at three independent boundaries:

1. Ambiguous provider-POST recovery rejects before provider-budget mutation.
2. Retained provider-POST history review rejects recovery evidence, including
   evidence created by an older build.
3. Request/activity agreement emits a fixed blocker and cannot agree locally.

The forward-intent reader requires the new field to be exactly false. Public
views expose only the aggregate boolean, not retained timestamps or account
data.

## Safety and compatibility

The change adds no network, credential, broker, routing, funds, retry, release
or trading authority. OFF defaults, risk limits, account checks, exits and the
independent emergency stop are unchanged. Tests cover one-nanosecond ordering,
inclusive equality, masked later terminal state, cold replay, journal
immutability, and legacy unsafe recovery records.

