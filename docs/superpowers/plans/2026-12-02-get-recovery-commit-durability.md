# GET Recovery Commit-Durability Plan

1. Add failing provider-wide and account-scoped recovery tests using real
   disposable SQLite journals and injected main-file `fsync` failures.
2. Observe that the current wrappers incorrectly read receipts and return
   success.
3. Extend the exact shared non-recoverable acknowledgement allowlist and call
   it immediately after either recovery append raises.
4. Add CLI boundary tests for bare and nested process-control failures, then
   map them to fixed status 2 without swallowing unrelated base failures.
5. Add exact built-in-dictionary/key-set saved-evidence checks for both
   recovery scopes without adding external access or authority.
6. Run focused recovery and commit-sync suites, all required release profiles,
   saved-evidence verification, the full regression split, packaging,
   installer/browser workflow inspection, dependency and secret scans.
7. Synchronize the below-1.0 version and durable roadmap, independently review
   the coherent diff, then publish with an exact hosted-head lease.
