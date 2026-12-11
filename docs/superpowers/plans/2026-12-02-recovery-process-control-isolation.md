# v0.340.434 recovery process-control isolation plan

1. Reproduce swallowed process-control signals before/after the durable append,
   during receipt replay and at the command-line exit boundary.
2. Reproduce concurrent fixture corruption and retained global wrappers.
3. Preserve the public production factory, re-raise process-control signals,
   map the CLI to fixed failure and isolate fixture behavior per call.
4. Make both exceptional treatments mandatory saved evidence.
5. Run focused, complete, release-profile, packaging/version/roadmap, secret and
   exact-tree checks before publication under an expected-head lease.
