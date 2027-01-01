# Review a stopped paper trial on Windows

This offline review contributes evidence to M4 and M7. It leaves the
paper sessions, orders, decisions, account state and release gates unchanged.

1. Stop the paper session. Close Operative, including the server console.
   Keep the complete portable folder on a trusted local drive. Make a
   [verified backup](OFFLINE_RESTORE.md) before moving any data.
2. Double-click **Review Paper Trial.cmd** in the top-level Nexus folder.
   Confirm closure by typing `CLOSED`. Pick 1, 24, 72 or 168 hours ending
   now. The shorter windows help diagnose gaps. They cannot satisfy the
   72-hour coverage requirement.
3. Choose **1** for history alone. This ignores any reconciliation file
   present. Modeled buys and sells appear as unmatched.
4. Choose **2** only if you already have the original, independently
   recorded SHA-256 and the canonical stopped-session bundle from
   `nexus.forward_trial_reconciliation.build`. The expected location is
   `Review data/Operative/trial-reconciliation.json`. Use a separate copy
   of the closed data folder if you need to stage an existing bundle.
   Keep the file private, preserve its exact bytes and never replace
   another file. Enter the recorded 64 hexadecimal characters when asked.

The portable command does not produce its own evidence. If you have no
bundle or independent record of its digest, use option 1. The browser
continues to review history alone and accepts no local evidence paths.

## Read the result

A match links a modeled event to the local records for its session.
Read the remaining review reasons even when every event matches.
Coverage gaps, source limitations, incomplete traces and emergency
controls are independent. Estimated room for a future window reserves
no storage. A clean local report cannot attest to the market, reconcile
a broker account, approve a sustained trial or authorize trading.

A missing, linked, changed, oversized or incorrect selected file, unavailable
owner lock or inconsistent history stops the review. Check the original files
and ensure the application is closed. Never remove an owner marker or
journal sidecar to force a result. A failed selection never silently retries
without the file. The checks cover a cooperating local process and sampled
file identities. They cannot protect against an administrator changing the
machine or a fabricated set of local records.

## Regression checks

`Review Paper Trial.cmd --check` exercises missing evidence in an empty
temporary folder. `tests/test_portable_trial.py` uses a synthetic SQLite
history with a modeled BUY, an explicit detached match, rejection before
JSON parsing with a wrong digest, and a competing owner. These checks run
with the private Python runtime in Windows CI. The same fixtures support
the retained-history and readiness tests.
