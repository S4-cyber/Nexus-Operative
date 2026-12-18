# Local Council advisory evidence contract (research-only)

Follow-up to PR #149 (ec4ddd3a932edf4892cf17ea1981140a428940cf).
Design reference: Nexus Exchange nexus_exchange/local_advisory.py,
f13818a0724db887f31477c19fb32d2f0abd36d7. Independently implemented; no
Exchange runtime dependencies or private data are transferred.

The module accepts only fixed research fields for five specialists.
It binds each canonical request to an owner-selected model manifest digest,
current reference-only evidence scope, attempt number and issue timestamp.
Review independently reconstructs the request, compares the separately retained
request SHA-256 and requires both the request and evidence scope to be fresh
(within 300 seconds). The trusted caller must supply explicit consent and a
known unhalted state at both boundaries. Unknown or duplicate JSON fields,
unrecognized findings, substituted digests and trade verdicts fail closed.
An advisory response cannot hide missing/stale evidence by omitting findings,
and an active source hold requires ABSTAIN.

All review authority flags are false. Evidence marked PRESENT is not thereby
verified. The model receives only reference IDs, state codes and fixed context,
not source contents, financial values, credentials or arbitrary prompts.
The manifest digest does not authenticate loaded model weights. Scope fields
are a synthetic projection contract, not an existing Council data adapter.
A trusted clock, actual halt-state checks, durable attempt reservations,
replay prevention across restarts, verified evidence retrieval, process
supervision, and encrypted storage remain separate integration requirements.
The attempt range is only a schema restriction, not a persistent retry limit.
No inference, network access, deployment, or order routing is added.

Verification: 34 isolated pytest cases passed locally; Git blob hashes must
match the locally tested files. Full checkout is blocked by DNS in this
environment; full hosted regression and independent review remain required.
No release-stage promotion, paid dependency, or release version change.
