# Testing paper Council limits

The Council diagnostic now reports modeled round-trip cost, the exclusive edge threshold, the signed difference from that threshold, projected exposure and the stress and daily loss limits. These are the existing simulation rules. Passing them does not authenticate observations or clear any stop.

The sample in the AI tab has a four-basis-point spread, five basis points of fees and six basis points of slippage. The 15 basis points of modeled friction give an exclusive edge threshold of 32.5 basis points. With 10,000 units of virtual equity, exposure exactly at 1,000 and stress loss exactly at 50 are within these two rules. A daily loss of 100 triggers the cutoff. The evidence auditor and stop retain priority over any model output.

Inputs are finite, at most 128 characters and have decimal exponent and adjusted magnitude bounded to fit the local calculation. Use decimal strings for exact fractional values. JSON floating-point values may already be rounded by their caller. History and holdout counts must be nonnegative whole numbers. Thresholds are returned as decimal strings in `limits` and absent capital limits use null. The calculation uses its own 80-digit precision. The test suite deliberately lowers the surrounding precision to two digits.

## Developer loop

Start with `python -m tools.find_tests council boundaries` or `python -m pytest -q tests/test_council_boundaries.py`. Use [pytest's failure cache](https://docs.pytest.org/en/stable/how-to/cache.html) with `python -m pytest --ff -x` to put recent failures first. The hosted groups still run the complete suite.

The lab fixes paper equity at 10,000, exposure at 100, fees at 5 bps and slippage at 6 bps. It checks the real Council against independent integer comparisons for friction, edge, total exposure, daily loss and stress. Each case verifies the absence of live and automatic paper order permissions. Next extend the same pattern to the fee and partial-fill reconciliation cases in M4 and withheld outcomes in M8. Preserve the account journal, missing-evidence and emergency-stop requirements. No live-market accuracy, financial return or readiness follows from these tests.

## Fast checks and independent generators

```sh
python -m tools.boundary_lab
python -m unittest discover -s tests -p test_boundary_lab.py
```

These commands run offline with the standard library. In a disposable Linux x86-64 environment using CPython 3.12, run the additional checks with the following commands. The lock pins the exact wheels used by CI.

```sh
python -m pip install --only-binary=:all: --require-hashes -r tools/boundary-linux.txt
python -m tools.boundary_lab --generated
```

[Hypothesis](https://hypothesis.readthedocs.io/en/latest/quickstart.html) exercises up to 400 generated examples, shrinking failures to simpler examples. [Z3](https://github.com/Z3Prover/z3) constructs cases meeting each side and exact equality of the named comparisons. Both feed the actual application functions. A missing solver case fails the workflow. The coverage score counts distinct below, equal and above outcomes across the specified comparisons. It measures neither line coverage nor all interactions. Preserve each confirmed defect as a focused regression before changing the code.

## Optional AI test design

The separate developer experiment uses [Qwen2.5 Coder 7B](https://ollama.com/library/qwen2.5-coder:7b) and [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs). The 4.7 GB download needs additional working memory. On a 4 GB GPU, expect system RAM and CPU use. To reproduce locally with a trusted loopback Ollama service and cloud features off, use the following commands. Skip the pull if already installed.

```sh
ollama pull qwen2.5-coder:7b
python -m tools.boundary_lab --coder
```

This tool sends a fixed public exercise. Only three small integer records can enter the tests. It cannot load user data or run generated code. A pinned model reports its own identity locally. Hosted runs also check the downloaded manifest and the Ollama binary archive. Changed tags or invalid results stop the experiment. Preserve the checks when upgrading. Review the missed outcomes in the report. A valid test input can still miss important conditions. Keep the independent solver and reference cases in place.

## Cost and scope

The additional jobs use [standard GitHub-hosted runners for public repositories](https://docs.github.com/en/billing/concepts/product-billing/github-actions), limited to relevant same-repository PRs with read-only checkout. There is no paid API, new running cloud machine, model cache, credential or production dependency. The developer tools live outside the application packages. The existing model advisory contracts and application authority are unchanged.
