# Local Advisory Acceptance Design

## Intent

Bind the isolated local-model preflight and reference-only Council contract to
one mandatory bounded offline release-profile fixture without loading a model,
adding inference, or granting order authority.

## Goals

- Inspect one disposable synthetic GGUF-named byte fixture against an exact
  owner-style manifest digest.
- Exercise every fixed specialist role at attempts 1, 2, and 3.
- Prove attempt 4, replay across each response binding, halted operation,
  missing consent, and non-abstaining source-hold responses fail closed at the
  request and response-review boundaries.
- Bind every accepted advisory response to the exact model manifest, request
  digest, current evidence-reference scope, role, attempt, and fixed clock.
- Make the composed checks mandatory inside the existing `operations` release
  profile while retaining exactly 16 release profiles.
- Keep all model, advisory, broker, paper/live-order, release, and independent
  verification authority false.

## Non-goals

- No model download, model load, inference, subprocess, network, credentials,
  durable memory, retry execution, broker request, account access, or funds.
- No claim about model format, publisher, license, weights, quality, latency,
  profitability, or suitability.
- No runtime or Portal wiring and no new button or modifiable parameter.
- No change to the nine accepted-stage denominator or 38% weighted baseline.

## Approach

Create `nexus/local_advisory_acceptance.py` as a deterministic disposable
fixture composer. It calls the existing two independently owned primitives and
publishes only fixed booleans, counts, limitations, and false authority flags.
`nexus.release_trials` attaches that fixture to `operations` and validates an
independently pinned exact schema, checks, counts, limitations, and authority;
producer-owned constants cannot relax the release consumer. This keeps the
existing release-profile denominator stable and prevents isolated focused tests
from being mistaken for integrated release evidence.

Alternatives rejected: adding a seventeenth release profile would change a
long-standing evidence denominator; wiring a runtime caller would outrun the
missing supervision/encrypted-memory gates; editing the active #149/#150 files
would overlap their sprint ownership.

## Verification

Use red/green tests for the direct fixture, release-profile inclusion, every
mandatory check, every false authority flag, exact schema, role/attempt counts,
response replay/late-denial cases, and exact disposable-directory preservation.
Then run the affected release suites, all 16 profiles,
strict saved-evidence verification, the complete regression, packaging and
repository privacy checks.
