# Nexus Operative

For the complete Windows x64 review archive, extract everything and open
`Start Operative.cmd`. See [local AI and offline verification](docs/LOCAL_REVIEW.md).
The Git checkout excludes model files and executable dependencies.
On Windows x64, [closing the app ends its AI worker](docs/LOCAL_REVIEW.md#what-happens-when-a-windows-review-stops).
If the worker cannot start safely, the checklist remains available.

Before upgrading, halt and close the app. Open `Recovery Operative.cmd`
in the portable folder to [back up your data and test a restore](docs/OFFLINE_RESTORE.md).
Keep the original until you have checked the restored copy.

After stopping a paper session and closing the app, use
[Review Paper Trial.cmd](docs/PAPER_TRIAL_REVIEW.md) to inspect coverage
and compare modeled executions with the current local paper order journal
or a separately pinned reconciliation file. This review cannot start a session.

To inspect changes between two saved Accounts exports offline, open
[Compare Paper Observations.cmd](docs/PAPER_OBSERVATIONS.md). It needs only
the expected paper account UUID and the two private JSON files.

Local market research and supervised paper simulations. See the
[1.0 roadmap](ROADMAP.md) and [current checkpoint](NEXUS_STATE.md).

For a printable paper Council checklist, run
`python -m tools.local_review --example --markdown` from source.
In the offline review edition, open **AI → Local second opinion** for a
[paper checklist with optional Gemma 4 or DeepSeek](docs/LOCAL_REVIEW.md).
The trading Governor retains all authority.
