# Command reserve and emergency reset linearization

## Goal

Close two independent local false-positive boundaries without adding provider,
account, trading, funds, cloud or UI authority.

## Acceptance

1. A Trial Readiness recovery snapshot must report ordinary command capacity as
   exactly the non-control portion of total remaining commands.
2. An inconsistent snapshot fails with
   `TRIAL_READINESS_ORDER_CAPACITY_INVALID` and creates no storage.
3. A standalone emergency generation published after exact generation clear
   but before Portal reset acknowledgement produces
   `RESET_INTERRUPTED_BY_EMERGENCY_CUT`, no disengaged audit, and a restored
   process plus durable halt.
4. Versions, generated roadmap and saved bounded evidence remain synchronized
   below 1.0; all authority flags stay false.

## Verification

- Observe both regressions fail before their production changes.
- Run the affected emergency, readiness, release, roadmap and version suites.
- Run the exact four-way complete-collection regression partition.
- Regenerate all bounded offline profiles and independently verify saved
  evidence against the final source tree.
- Build and inspect the wheel, compile source, verify dependencies, Portal
  controllers/help contracts, CI inventory, roadmap determinism and public
  artifact/secret checks.
