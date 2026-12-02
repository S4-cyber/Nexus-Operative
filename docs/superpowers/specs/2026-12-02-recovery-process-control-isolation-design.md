# Recovery process-control isolation design

## Problem

The resolved-unknown recovery boundary catches `BaseException` so it can cold
replay a lost durable acknowledgement. That also collapses `KeyboardInterrupt`
and `SystemExit` into ordinary uncertainty. A bare `SystemExit` escaping the
CLI can terminate with status zero. The release fixture additionally replaces
methods on a process-global class, so concurrent evidence generation can
restore another worker's wrapper or retain a wrapper after completion.

## Design

- Re-raise both process-control signals before either broad recovery catch.
- Convert either signal to the fixed nonzero failure at the CLI boundary.
- Keep the public `recover` function bound to `PaperProviderPostBudget`.
- Move fixture injection behind a private helper and use per-call subclasses;
  never mutate the process-global production class.
- Make both exceptional treatments mandatory release-profile fields.
- Exercise bounded concurrent fixture generation and require global method
  identities to remain unchanged.

## Safety boundary

The change adds no transport, credential, account, retry, routing, funding,
live, cloud or release authority. A completed recovery stays appended and the
original request remains permanently non-resubmittable even when the caller is
interrupted after commit.
