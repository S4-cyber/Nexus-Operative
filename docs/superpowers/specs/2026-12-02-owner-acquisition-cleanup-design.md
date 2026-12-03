# Owner Acquisition Cleanup Design

## Intent

Close a shared broker-paper ownership gap where acquisition can publish the
process-local claim and take the OS lock, then lose the original failure while
skipping descriptor or claim cleanup. The affected owners protect provider
POST pacing, provider GET pacing, account read pacing, and the Activity SSE
cursor journal.

## Root cause

All four `__enter__` methods call `ProcessOwnerClaim.acquire()` outside their
protected acquisition block. Their failure handlers release the process claim
before closing the descriptor, and neither cleanup action is protected from
the other. A process-control-bearing acquisition failure can therefore be
masked by cleanup, while a cleanup failure can leave a descriptor, OS lock, or
process-local claim behind.

## Approaches

1. Duplicate nested cleanup in each owner. This is small per file but leaves
   four subtly different precedence policies.
2. Add one dependency-free cleanup primitive in `local_owner_scope` and use it
   from all four owners. It attempts descriptor close before claim release,
   retains the first cleanup failure as cause, and lets each caller preserve
   the correct acquisition-error precedence. **Selected.**
3. Replace the four owners with a shared base class. This would reduce more
   duplication but is a much broader behavior and Windows-risk change.

## Required behavior

- Protect claim acquisition itself so a claim published immediately before an
  exception is still released.
- After a descriptor exists, always attempt descriptor close before releasing
  the process-local claim, even when either cleanup action raises.
- Preserve the exact bare or nested `KeyboardInterrupt` / `SystemExit` object
  and traceback; attach the first cleanup failure only as explicit cause.
- An ordinary acquisition error still yields to the first cleanup failure;
  existing fixed `OWNER_BUSY_OR_UNAVAILABLE` normalization remains for an OS
  acquisition failure when cleanup succeeds.
- Never retry close/release, repair/unlink a store, or reclaim capacity after
  uncertain cleanup.
- Exercise each actual owner with isolated temporary stores and bind compact,
  exact-schema, authority-free evidence into the mandatory pacing profile.

## Non-goals and constraints

- No provider request, credential/account access, funds movement, retry,
  journal repair, live route, cloud deployment, or release authority.
- No UI control or editable parameter. Engagement remains OFF by default;
  limits, account checks, reducing exits, independent emergency stop, seven
  beginner tabs, and black/bright-purple bottom-right help remain unchanged.
- Keep Python 3.10 import compatibility; grouped evidence is conditional on
  Python 3.11+.
- Keep the version below 1.0 and the roadmap at exact 38% weighted (30–45%,
  low confidence), with 0/9 stages independently accepted.

## Acceptance boundary

Success proves local cooperative acquisition cleanup under injected failures.
It is not physical process-death proof, native Windows acceptance, distributed
ownership, broker/account/source acceptance, sustained-market evidence,
funding readiness, trading permission, or release approval.
