# Reviewing saved market observations

In Research, select a product under Read-only Quotes and choose Data Quality. The read uses up to 100 records already in the local journal. It makes no provider request. Keep the selected market visible while checking the result.

A repeated receipt time, including a nonadjacent repeat, now prevents a local pass. An unrecognized decision, an invalid local time or an agreement with fewer than two venues or unresolved issues also forces review. Earlier versions could report a pass for two observations at the same time. Reports retain full issue counts and at most twenty examples per issue. The check uses storage order so backward clock movement remains visible.

The recent count measures consecutive clean samples at the end. A veto, invalid row, backward step or repeated timestamp resets it. A gap **greater than** the limit starts a new sequence with the current sample. An invalid row breaks adjacency. A clean suffix never clears an earlier problem in the selected window. Local times are outside the payload digest, so even a pass cannot authenticate them or establish a current quote. This check cannot accept a backtest or place orders.

## Development

Run `python -m pytest -q tests/test_observation_window.py tests/test_data_quality.py`. The browser test uses an intercepted three-record duplicate fixture, with no live feeds or account interaction. The independent replay tests 512 synthetic windows of 1–100 observations. Its SQL uses lag, per-timestamp occurrence numbers and the last break in the sequence to derive ten expected fields per window. The reference uses a 60-second threshold.

A useful next check is an independent time source for simulated fills. Keep receipt clocks, venue clocks and execution times distinct when measuring latency.

## Reproduce the independent check

The [free-resources topic](https://github.com/topics/free-resources) led to the [data engineering guide](https://github.com/Ralpberry-Labs/how-to-learn-data-engineering) (README blob `f61a9f3446a2959d681ffd0306c773c5ecb6aa63`). It recommends local DuckDB and testing data quality and deduplication. [Developer testing resources](https://github.com/Sujon-Ahmed/free-developer-resources) (README blob `4bc0ec5bbb0742d82a127a867e2e94fe0fdb41f9`) also point to pytest and Playwright. The application and SQL checks were written for this repository. No code or prompts were copied from the catalogs.

In a temporary CPython 3.12 environment on Linux x86-64, run the following from the repository root.

```sh
python -m pip install --no-deps --only-binary=:all: --require-hashes -r tools/source-replay-linux.txt
python -B -m tools.source_replay
```

The tool uses [DuckDB 2.0.1](https://pypi.org/project/duckdb/2.0.1/) (MIT) as a development dependency. The lock pins one Linux wheel. The in-memory connection disables external access and disk spill. It sees only generated rows, accepts no SQL or paths from a caller and never opens application data. Seed 20261218 produces 25,328 rows. The job prints counts only. A mismatch exits with an error identifying a reproducible batch. The comparison checks agreement between implementations on those fixtures. It cannot guarantee correctness on real feeds.

The workflow runs on selected same-repository public pull requests using standard GitHub runners with read-only checkout. Changing visibility, host type or package version requires a fresh cost and dependency review. No paid API, hosted database or model account is needed.
