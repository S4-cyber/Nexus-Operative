# Offline exact-checkout CI inventory reviewer

Run from a trusted local checkout: `python ops/exact_head_ci_gate.py /path/to/sanitized-ci-bundle.json`.

The input is a manually constructed, UTF-8 JSON file no larger than 512 KiB. It must be a regular single-link file and is read through a stable no-follow descriptor. Each run uses this exact schema:

```json
{
  "expected_commit": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "runs": [
    {
      "run": {
        "id": 1001,
        "name": "Public repository security",
        "workflow_path": ".github/workflows/public-repo-security.yml",
        "event": "pull_request",
        "head_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "checked_out_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "status": "completed",
        "conclusion": "success",
        "run_attempt": 1
      },
      "jobs": [
        {
          "id": 2001,
          "run_id": 1001,
          "run_attempt": 1,
          "name": "reachable-history-and-secrets",
          "status": "completed",
          "conclusion": "success"
        }
      ]
    }
  ]
}
```

Add the remaining two required workflows with their exact workflow paths, run/job identities, attempts and checked-out SHA:

- `Nexus research safety regression` requires all eight `offline-regression-0-of-8` through `offline-regression-7-of-8` jobs, plus `offline-release-evidence`, `offline-ci-inventory-review` and `portal-browser-help`.
- `Windows simulated-research build` requires all eight `installer-regression-0-of-8` through `installer-regression-7-of-8` jobs before the green dependent `test-and-build` job. Both Python 3.11 research and Python 3.12 installer regressions remain mandatory.

The three required workflows now comprise 21 jobs. The additional read-only
Ruff check on PR changes is separate from this evidence format.

The example above is intentionally incomplete and returns `CI_GATE_REVIEW_REQUIRED` (exit 2). A complete internally consistent inventory returns an allowlisted `EXACT_CHECKOUT_CI_INVENTORY_ONLY` response with all approval and acceptance flags false. Unknown fields, workflows, jobs, paths, events, duplicated identifiers, cross-run jobs, changed input files and non-green state fail closed.

Ordinary push and pull-request inventories require both the event head and verified checkout to equal `expected_commit`. An exact-review `workflow_dispatch` of the Windows distribution lane may have a different event head only when its retained checkout-binding step proves `checked_out_sha` equals the expected immutable commit. The reviewer does not establish that proof itself: the exported JSON remains untrusted, and the checkout step, ancestry, source manifest and retained artifacts still require separate inspection.

This helper does not fetch GitHub data, read credentials, operate a broker, approve software or authorize trading. Use only sanitized run/job status fields; never place market/account records, credentials or private artifacts in the bundle.

Local scope test: `cd ops && python -m unittest -v test_exact_head_ci_gate`.


## Fast local feedback

Use `git worktree add --detach ../operative-check HEAD` to isolate a task from
the current checkout. From that directory, use `python -m ops.package_preflight`
to check assets and the prior installer mapping without building an EXE.
Then run `python -m pytest -q tests/test_windows_installer_workflow.py` for
a focused change or `python -m pytest -q --lf --lfnf=none` for previous failures.
A targeted run cannot stand in for complete regression.

To reproduce group 3, use
`python -m pytest -q -p ops.pytest_shard --nexus-shard-index 3 --nexus-shard-count 8 --durations=25`.
On failure the plugin prints up to ten local commands without parameter data.
The pull request also runs checksum-pinned Ruff 0.17.8 on changed Python files
with no writes, model calls or new runtime dependencies.

The scheduler assigns the longest measured tests first to the lightest group.
It uses one source-controlled timing map on every worker, independent of
collection order and previous runs on that machine. Every other node ID,
including new tests, uses the original deterministic hash fallback.
Review the 25 slowest durations in each Windows job when recalibrating.
Use a full set of runs from one commit and exclude raw parameters from
the repository. Timings affect placement only. Neither shorter runs nor
successful CI approve a release.
