# Recovery post-commit read-control evidence plan

1. Add failing consumer-owned matrix and release checks for permission loss and
   permission/clock callback failure after a `FOUND` lookup result commits.
2. Exercise the production recovery coordinator with disposable request,
   account-pacing and provider-budget journals plus three injected responses.
3. Prove the committed snapshot remains terminal and immutable while both read
   reservations remain pending under `ORIGINAL_ID_RECOVERY`; cold replay must
   match and a fresh attempt must be provider-silent and byte-stable.
4. Keep process-control exceptions observable, diagnostics private-safe and
   every injected response consumed and closed.
5. Synchronize the prerelease version, installer, read-only roadmap and durable
   release evidence only after focused red/green verification.

This is synthetic local reconciliation/evidence work. It grants no provider,
account, order, funds, live, cloud, production-feed or release authority.
