# Nexus Operative 1.0 checkpoint

## Last Passed Task

M1.5 offline audit of the 0.340.545 distribution at 0603ce07795d. [GitHub artifact 17412175084](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50733779126/artifacts/17412175084) is the exact input. Save it unchanged as ../.sync/dist.zip to repeat the command.

## Commit SHA

`8e2d1557c3ba550bba7dfd6a2c7c8dead2cad781` on `review/nexus-1-0-sequential`, based on [`7d67384bdd87`](https://github.com/S4-cyber/Nexus-Operative/commit/7d67384bdd87824be7231bc1b9f73da2b0ecaf16).

## Verification

`python -m ops.audit_windows_0_340_545 ../.sync/dist.zip`

PASS for SHA-256, exact file set, JSON home-path/private-key checks, byte-for-byte manifest regeneration, and installed/reinstalled EXE hashes on Python 3.12.16.

## Next Task

M2.1 — Specify source rights and timestamp policy. Document venues, revisions, allowed uses and event/arrival clocks. Recheck the remote head and CI before editing.

## Known Notes

The wheel was built and installed in the same-source Windows CI test, not shipped in the ZIP. No wheel hash is claimed. The private data check is scoped to file names and report markers. It cannot certify binary contents. No Windows executable was run here. Native acceptance remains open. The original [M1.4 record](docs/release_stack_0_340_545.md), M7.2 at bd9068adf2e2 and M3.3 owner option 2 at f33547428ff0 remain in history. All milestones remain subject to independent review. No account access, broker calls, funding, live orders or release authorized. No change to acceptance counts or progress estimates.
