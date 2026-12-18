# Bounded GET permission-callback failure plan

## Goal

Prevent an untrusted permission callback from exposing private exception text
or being mistaken for an ordinary response failure at any bounded GET
checkpoint.

## Constraints

- Preserve explicit false-return revocation and process-control behavior.
- Keep activity account/provider reservations pending for explicit review.
- Perform no automatic retry, vault access or provider request after failure.
- Add no Portal control or modifiable parameter.
- Keep engagement OFF, risk/account gates fail closed and the independent
  emergency stop unchanged.

## Steps

- [x] Reproduce the private diagnostic escape with a failing direct regression.
- [x] Add one fixed permission-callback boundary shared by bounded GET sessions.
- [x] Prove continuation blocking, response closure and lock release.
- [x] Extend durable uncertainty evidence for both ordinary and inspection
  callback exceptions and derive privacy from actual caught diagnostics.
- [x] Require the treatment in the independent saved-release consumer.
- [ ] Synchronize prerelease evidence and publish only from the exact verified
  v0.340.494 parent.
