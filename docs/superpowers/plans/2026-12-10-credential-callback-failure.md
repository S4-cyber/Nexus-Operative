# Activity credential-callback failure plan

## Goal

Close the remaining pre-continuation credential boundary by converting an
exception from the captured credential-continuity callback into one fixed
fail-closed diagnostic before another provider GET.

## Constraints

- Keep both durable GET reservations pending for explicit review.
- Perform no automatic retry, credential-store access or provider request after
  the callback fails.
- Preserve OFF defaults, limits, account checks, exits and the independent
  emergency stop.
- Add no Portal control or modifiable parameter.
- Bind the treatment into the exact transport matrix and independent saved
  release consumer with every external authority false.

## Steps

- [x] Add a failing production-path regression for an exception after the first
  full activity page closes.
- [x] Introduce one fixed credential-check wrapper and use it at every activity
  collection credential checkpoint.
- [x] Extend the disposable matrix treatment and independent release schema.
- [x] Synchronize prerelease metadata and durable roadmap.
- [x] Run focused, complete, packaging, evidence and artifact verification.
- [ ] Publish only after the exact v0.340.493 parent is terminal and unchanged.
