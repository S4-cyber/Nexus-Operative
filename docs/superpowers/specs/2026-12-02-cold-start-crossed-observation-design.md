# Cold-start crossed emergency observation design

## Intent

Cold startup must never publish `CLEAR` or `VERIFIED` from a journal that was
hidden by a storage-root retarget or changed semantically after its guarded
replay.  The change is local recovery hardening only; it adds no broker,
network, credential, funding, live, cloud, UI, or release authority.

## Constraints

- Pin the configured storage-root identity before sampling the independent cut
  intent or deciding that the journal is absent.
- Treat a missing journal as a bounded observation, not as permission inferred
  outside the root guard.
- Require two matching recovery observations of the same root, journal leaf,
  bounded journal image and replayed semantics before startup may report either
  `CLEAR` or `VERIFIED`.
- Preserve portfolio-independent confirmation for a durable halt.  A clear
  linked journal must still reconcile its portfolio on both observations.
- Any drift, unreadable state, mismatch, or unsupported image verification
  remains halted and unconfirmed and requests the runner cut.
- Require sidecar-free DELETE mode so a WAL commit cannot cross the retained
  read transaction and guarded process-local publication.
- Preserve OFF defaults, limits, account checks, exits, seven tabs and existing
  bottom-right hover help.  No control or editable parameter is added.

## Approaches considered

1. **Keep the caller's final inode-only check.** Rejected: same-inode SQLite
   appends do not change inode identity, and the configured parent can be
   retargeted before a missing-leaf decision.
2. **Hold an OS lock across application initialization.** Rejected: the current
   cross-platform reader has no portable external-process lease that both
   blocks every SQLite mutation and preserves the independent emergency path.
3. **Use two identity-bound observations (selected).** The gateway owns root,
   intent, leaf, image and semantic sampling. It returns an opaque private
   binding from the first observation; the second requires that exact binding,
   revalidates the public leaf after the final image read and invokes the
   process-local publication callback before releasing its read transaction.
   This catches root retargets, leaf replacements and same-inode content
   changes without leaving an app-level verification-to-publication seam.

## Acceptance

- Retargeting the storage parent to an empty directory while intent is sampled
  produces `(halted=True, confirmed=False)` and requests the runner cut.
- A clear journal halted between observations never produces `CLEAR`.
- A halted journal reset between observations never produces `VERIFIED`.
- Stable halted and stable clear histories preserve existing behavior.
- The roadmap remains exactly 38% weighted with 0/9 accepted stages.
