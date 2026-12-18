# Activity SSE Late Pre-Open Safety Design

## Intent

Prevent the explicit one-attempt paper Activity SSE coordinator from opening
its provider GET when paper-read permission, credentials, or the independent
emergency stop changes while the cursor ownership lease and durable pre-open
proof are being acquired.

## Goals

- Re-sample permission, emergency stop, credentials, and the bounded transport
  clocks while the cursor ownership lease is held.
- Perform the existing crossed durable cursor/reconnect-budget proof after
  those foreign callbacks and immediately before `opener.open`.
- Prove with injected, network-silent tests that each late veto produces zero
  GETs and retains the existing conservative `REVIEW_REQUIRED` /
  `NONRETRYABLE_FAILURE` attempt outcome.
- Require the new treatment in bounded offline release evidence.

## Non-goals and anti-goals

- No automatic reconnect, retry, credential storage, provider write, order
  route, funding, live trading, cloud deployment, or release authority.
- No Portal control or modifiable parameter changes.
- No claim of broker identity, account entitlement, provider delivery,
  sustained-market realism, native Windows acceptance, or profitability.
- Do not move the independent emergency stop behind cursor or budget storage.

## Constraints

- Python remains `>=3.10`; no dependency is added.
- Existing fixed public diagnostics and one-attempt result classification stay
  unchanged.
- The current cursor ownership lease remains the only cooperating-process
  exclusion boundary; this is not distributed or broker-wide coordination.
- Engagement and optional AI remain OFF by default, and every authority flag
  remains false.

## Approaches considered

1. **Refresh safety inside the existing cursor lease, then run the durable
   pre-open proof (selected).** This closes the observed acquisition window,
   preserves the one-GET architecture, and leaves the durable proof as the last
   local admission decision before opening.
2. Hold the cursor lease through the entire response. This would widen local
   contention and change the established cursor/checkpoint lifecycle without
   improving provider or distributed guarantees.
3. Add a new shared lock for permissions and credentials. That would introduce
   a second coordination protocol and still could not make provider state
   atomic with local controls.

## Design

`alpaca_activity_sse_transport._collect_once` keeps its initial checkpoint for
fast fail-closed rejection. After entering `pre_open_guard`, it runs another
`checkpoint()` and replaces the request timeout with that fresh bounded value.
It then runs the existing `pre_open_check`, constructs the fixed GET, and calls
the opener. In the reconnect coordinator, each safety callback already
re-proves the exact pending reservation after it returns; the final pre-open
callback then performs two crossed cursor/budget samples under the held cursor
lease.

Direct transport tests mutate one control from the guard's real context entry
and require zero opener calls. Coordinator tests wrap the real cursor ownership
context, apply the same three late vetoes, and require an unchanged cursor plus
one retained nonretryable review attempt. The synthetic transport fixture and
release validator expose exact booleans proving all three network-silent
control vetoes and under-lease time-budget expiry
treatments.

## Acceptance

- Each new test is observed failing before production changes.
- Focused transport, checkpoint, reconnect-budget, release-trial, and transport
  matrix suites pass.
- All 16 bounded offline profiles regenerate and validate against the exact
  source fingerprint.
- Complete deterministic regression and applicable hosted security/browser/
  Windows workflows remain separate observed gates.

