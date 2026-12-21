# Operative development and local reasoning

## What changed

The paper Council endpoint includes an ordered `research_queue` and the AI tab's Council diagnostic shows the first check. An emergency stop takes priority over reconciliation. Risk, quote freshness, holdout quality and costs follow. A nominal caller-supplied quote still needs independent provenance. The application's deterministic decision and audit remain authoritative. The diagnostic never sends account data to a model.

## Reproduce a change

Use a disposable checkout with no private data. From its root, try these commands.

```sh
python -m tools.find_tests paper execution
python -m pytest -q tests/test_research_queue.py tests/test_reasoning_eval.py
node tools/workspace_tabs_smoke.cjs
python -m tools.reasoning_eval
```

For fee changes, try equality at the conservative edge threshold, one unit on either side, a halt with an unreconciled account and a stale quote with a thin sample. Run the complete regression, browser and release evidence checks before acceptance. Release and live authority remain separate.

## Run parallel checks from a clean Git checkout

Use a separate, activated development environment with Python 3.11 or 3.12. Start with two workers on a laptop. Raise the count only when there is spare memory and CPU. The plan command checks the Windows worker count without running the suite.

```sh
git status --short --branch
git diff --check
python -m pip install -e ".[dev]"
python -m pip install "pytest>=8,<10" "pytest-split==0.11.0"
python -m tools.parallel_checks --workers 8 --plan
python -m tools.parallel_checks --workers 2
```

[pytest-split](https://github.com/jerry-git/pytest-split) 0.11.0 (MIT) assigns the timed units with `least_duration`. The wrapper checks each assignment against the native scheduler and rejects missing, extra, empty, repeated or moved units. Untimed cases keep the existing stable fallback. All workers must finish successfully. Operative keeps the four expensive shared fixtures on one worker per fixture. Other parameterized cases use a stable identifier in the timing table so the table does not contain their arguments. Each worker collects the suite and runs its own subset. A simultaneous pytest-split CLI filter and Nexus shard filter is an error.

The pull request feedback job uses the Linux Python 3.12 lock in `tools/split.txt`. Keep the adapter and lock together when updating the plugin. The release workflow consumes the same placement hints without requiring the plugin. Local checks never substitute for Windows validation or review.

### Refresh the hints

Start from a complete green [Windows run](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50733779151). Use the 25 slowest phase records per worker. Sum setup, call and teardown by `ops.shard_costs.schedule_key(nodeid)` and round seconds. Update existing hints and add a new key at 14 seconds or more. Retain earlier estimates below the reporting cutoff. Treat these incomplete timings as relative weights. Compare the slowest worker and total pass, skip and failure counts across complete runs before attributing a speed change to the schedule. Never commit raw duration caches or test arguments.

## Next product checks

1. Extend M3 and M4 with independently labeled timing, duplicate fill, fee, stale quote and conflicting account cases. Preserve every stop and amount limit. Keep uncertain outcomes pending reconciliation.
2. For M6, lock a time-separated evaluation set before selecting a model. Compare after-cost results with fixed baselines. Report drawdown, sample size, fill assumptions and latency alongside error counts. Never interpret a label match as profitability.
3. Before any local advisory pilot, require source provenance, bounded attempts, an independent stop, reproducible evidence, verified worker shutdown and an owner-controlled review. Follow the [existing model contract](LOCAL_COUNCIL_ADVISORY_CONTRACT.md). No live order, account or money permission changes.

## Find tests quickly

The finder indexes file and test names in memory using [SQLite FTS5](https://sqlite.org/fts5.html). It uses a word match fallback on builds without FTS5. Enter two or three words from the code. It prints up to five suggested commands. Try fewer words if no file matches all terms. It never imports test code, stores an index or runs a suggested command. Search can miss indirect dependencies.

## Measure a model before trusting it

The default benchmark tests twelve fixed synthetic decisions against independently specified expected labels. No network or model is needed. For a local comparison use [Ollama](https://github.com/ollama/ollama/releases/tag/v0.40.23) with cloud features disabled, bound to loopback. The following explicit downloads require disk and bandwidth. Skip any already installed tag with the correct digest.

```sh
ollama pull qwen3:4b
python -m tools.reasoning_eval --ollama qwen3:4b
ollama pull qwen3:14b
python -m tools.reasoning_eval --ollama qwen3:14b
```

- [4B](https://ollama.com/library/qwen3:4b) is about 2.5 GB. [14B](https://ollama.com/library/qwen3:14b) is about 9.3 GB. Allow additional working memory. A 4 GB graphics card needs CPU or system memory for the larger model. Measure on the target machine before choosing a default.
- Exact manifest pins are in [the evaluator](../tools/reasoning_eval.py). It checks the local inventory before and after each request and accepts one [structured label](https://docs.ollama.com/capabilities/structured-outputs). Do not replace pins just to pass a check. A local server can misreport its identity. A new tag or protocol needs a separate review.
- Compare `model_correct`, abstentions, individual mistakes, cold first request and total milliseconds on the same hardware. Seed and temperature are fixed. Timing includes inventory calls. Completed runs can have wrong answers. A malformed reply or failed pin stops evaluation. Only the tool sees predictions. No model chooses commands, files or application actions.
- These cases are public development examples. Retain new, unseen test cases for independent acceptance. Compare the same hardware and runtime, include conflicting evidence and review every missed hold before expanding model use.

## Free compute and coding tools

The [comparison workflow](../.github/workflows/local-reasoning.yml) runs only for selected changes on same-repository public pull requests. It uses two temporary [standard GitHub runners](https://docs.github.com/en/billing/concepts/product-billing/github-actions), read-only checkout, a SHA-256 checked MIT-licensed Ollama build and independently pinned Qwen3 manifests. Each job pulls one local model, checks the downloaded manifest and prints scores. The jobs retain no model cache or benchmark artifacts. No paid API, persistent cloud machine or [metered Codespace](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces) is needed. The application has no new dependency.

Optional coding experiment for a separate, disposable development environment with [Aider](https://aider.chat/docs/llms/ollama.html) installed and configured for local Ollama only. Use an isolated profile without credentials or automatic cloud fallback. Start with one small public test file, no repository map, and [ask mode](https://aider.chat/docs/usage/modes.html).

```sh
aider --model ollama_chat/qwen3:4b --chat-mode ask --map-tokens 0 --no-auto-commits --no-analytics --no-check-update tests/test_research_queue.py
```

Ask for a missing boundary test, the exact input, and the outcome that should remain blocked. Review proposed code before applying it. Require a failing test before the fix and run the full suite after it. Measure accepted tests and review time before trying [Qwen3 Coder 30B](https://ollama.com/library/qwen3-coder:30b), a roughly 19 GB download. Neither Aider nor the coding model is installed by these workflows.

See [boundary tests and the optional coding model](BOUNDARY_LAB.md) for reproducible synthetic cases, solver checks and interpretation.

See [source history checks](SOURCE_REPLAY.md) for the independent SQL replay and offline fixtures.
