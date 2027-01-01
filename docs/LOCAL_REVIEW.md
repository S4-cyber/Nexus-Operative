# Local second opinion for the paper Council

## In the offline review bundle

In **AI → Local second opinion**, choose **Show checklist** to see the
Council's rules, or run **Ask Gemma 4** or **Ask DeepSeek** once. Expand
**Adjust this paper example** to change the sample. Editing it discards
the previous answer. No account changes, live signals or trades are involved.

The existing local paper Council endpoint accepts a single optional
`X-Nexus-Local-Review` header with value `gemma` or `deepseek` from the
local portal. Without it the response remains rules-only. A stop or client
disconnect invalidates the running review.

Both projects share one sibling `Nexus-models` directory. Keep the whole
bundle together in a local writable directory. No service, API key or
separate model setup is needed in this edition. The models stay unloaded
until requested. Use **Stop review** to cancel. A model can highlight one
existing check or abstain. Rules determine the order and every review has
`execution_authorized=false`. All holds stay in place.

The source-only download includes the rules and integration code. It omits
weights and native engines. To build a store from source see the optional
installation below. Run the commands from this project's root with Python
3.10 or later.

## Portable Windows x64 edition

Extract the complete archive to a writable local folder and open
`Start Operative.cmd`. The included Python, libraries and CPU workers require
no installer. The two workers are alternatives for baseline x64 and
AVX2-capable machines. Only one process loads a model at a time.
The launcher also accepts `--check` to exercise both local models with
disposable examples. This is optional. No network fetch occurs in the check.

The check also holds the shared store lock during a competing request.
On Windows, both apps use the same nonblocking byte-range lock. Only a
lock conflict is reported as busy. Other file errors still block model
work. The checklist stays available. Wait for the active review to finish
or cancel it in the app that started it. Leave the lock file in place.

The paper portal prints the actual loopback URL when another process
holds the default port. Weight verification checks in-process cancellation
and the shared stop file on each read. It checks durable external cut
intent every 100 ms during hashing and again at the end. All pre-launch,
worker polling and final authority checks remain in force.

The build recipe in `tools/windows_review/prepare.py` uses Python 3.12 on
a Linux x64 build host, verifies public build inputs and cross-compiles
the two workers. It verifies the binary hashes and permits only four
Windows system DLL imports. The Windows test workflow stages public weights
separately before running the offline check. Never commit downloaded assets.
Native validation requires a successful Windows run for the exact source.
Compatibility-layer runs count only as local development evidence.

### What happens when a Windows review stops

Windows 10 and 11 x64 must allow a private Job Object for each review.
The app starts the selected worker suspended in that job, verifies that
it is the only member and checks stop, memory and time again before it
can run. The worker inherits the reply pipe and the null device. The job
handle stays in the app. Windows limits the job to one process and ends
it when the last job handle closes, including after an app crash.

If Windows denies the job, keep the checklist and finish manually.
Do not disable device management or endpoint protection. No alternative
engine or remote service starts. After a crash, reopen the app, review
the halt state and request a new opinion only when safe. A previous
request is never replayed. The operating system may take time to release
memory.

These controls bound the lifetime of the pinned Windows reviewer. The
worker still has the user's file and network permissions. Linux source
runs retain direct child supervision while the parent is alive. They do
not have the Windows crash guarantee.

## Generate a checklist

```sh
python -m tools.local_review --example --markdown
python -m tools.local_review --benchmark
```

Use the exact fields of a local paper evidence record. The tool recomputes
`council` and `audit_evidence` and checks their matching evidence digests.
An emergency halt keeps the original halt task and prevents inference.
Try an owned fixture through the same input path.

```sh
python -c "import json; from nexus.safety_benchmark import baseline; print(json.dumps(baseline()))" | python -m tools.local_review --markdown
```

Without `--example` the tool reads a single UTF-8 JSON input from standard
input, capped at 64 KiB. Omit `--markdown` for JSON. Redirect the printable
checklist only to a private file you intend to create. Review a fresh input
after a change. The tool has no live connection to the application's stop state.

## Optional install

Use a private local directory outside both repositories. Both checkouts
can point to the same store on one machine. Choose one model initially.
The first command only lists the planned artifacts. The second downloads
public pinned files and license notices using HTTPS. It requires free space
for the weight plus at least 128 MiB and a filesystem supporting hard links.

```sh
python -m tools.install_review --model gemma --store ../Nexus-models
python -m tools.install_review --model gemma --store ../Nexus-models --download
```

The installer verifies SHA-256 and sizes, keeps existing matching files
and stops on a mismatch. Use a fresh owned directory for a damaged store.
The directory and all ancestors must be trustworthy. Runtime components
come from [llama.cpp b13842](https://github.com/ggml-org/llama.cpp/releases/tag/b13842)
under the MIT license. The two Q4_K_M text conversions come from Unsloth.

| Option | Pinned source and disk bytes | Original model |
| --- | --- | --- |
| `deepseek` | [1,117,321,312](https://huggingface.co/unsloth/DeepSeek-R1-Distill-Qwen-1.5B-GGUF/tree/3cb4d15544a2a5e07439592b9a0965b6445fbd34) | [DeepSeek R1 Distill Qwen 1.5B](https://huggingface.co/deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B), MIT and Qwen base terms |
| `gemma` | [3,106,738,272](https://huggingface.co/unsloth/gemma-4-E2B-it-GGUF/tree/0314792d7f1f7e229411f620751375812bb9faf2) | [Google Gemma 4 E2B IT](https://huggingface.co/google/gemma-4-E2B-it), Apache 2.0 |

The installer accepts `--model both`. Inference always uses one model.
The optional source installer uses upstream llama.cpp binaries.
Its Windows archive has different runtime dependencies from the bundled
static workers. No GPU build, projector, speculative model, server or
RPC backend is installed.

## Run only when local research is permitted and unhalted

```sh
python -m tools.local_review --example --model gemma --store ../Nexus-models --confirm-unhalted --markdown
python -m tools.local_review --benchmark --model gemma --store ../Nexus-models --confirm-unhalted
```

Replace `--example` with standard input for owner work. Only fixed reason
codes and app-defined choices reach the worker. They can be visible in the
local process list. The benchmark instead uses the existing 12 fictional
first-check cases in `tools/reasoning_eval.py` with their original labels.
These are two different tasks. Small synthetic scores do not establish
production reliability. The grammar permits only one label and excludes
free-form reasoning. Existing Ollama and advisory contracts stay separate.

The review command requires explicit opt-in. Create an empty file named
`STOP` in the store to prevent another review or interrupt active inference.
Clear that file only after a human has resolved the stop. File verification
checks the stop between reads. Blocking OS calls can delay cancellation.
During inference the parent checks every 200 ms and enforces a 90-second
worker deadline. An invalid, unavailable or blocked review leaves the
checklist intact and exits with code 2. An abstention is a valid response.
The benchmark stops on worker or verification failure.

One advisory job holds the store lock across both apps. The worker uses
CPU memory mapping, no weight repacking, two threads, a 2,048-token context,
128/64 token batches and at most 24 generated tokens. It exits after each
check. Startup verifies the selected weight with `nexus/local_model_pack.py` and pins
the entire CPU engine directory. Both before and after verification the selected
weight must fit in available memory with 2,304 MiB to spare. During inference
the parent checks for at least 1 GiB of available memory at each poll. If
memory falls below that floor, the parent stops the worker and keeps the
original checks. Close unused programs before trying again. The floor is
a sampling safeguard. It cannot reserve RAM or predict every OS allocation.

The parent reads at most 129 response bytes. Byte 129 rejects the entire
reply, even if the worker is still writing. A successful exit still requires
an on-time result, no stop request and complete output from a closed pipe. The child runs as the same
user, with a restricted environment. The tool cannot isolate a hostile
filesystem or replace OS sandboxing.

## Maintenance

Keep the corresponding `gguf_windows.py` files identical. Each must use a
single creation-time job list and a separate handle list. Exercise
`tests/test_gguf_runtime.py` on native Windows, including child creation
denial, stop before resume and forced owner exit followed by a new review.
Use an isolated store and a synthetic child for these tests. Exchange
checks separate source hashes for the process owner and the CPU reviewer.

Keep `nexus/gguf_runtime.py` byte-identical to its counterpart in the
other project. Exchange checks its reviewed source digest before allowing
the CPU worker in the release scan. Review changes to its process boundary
before updating the pin. Keep `tools/install_review.py` in sync apart from
package imports. App-specific inspection, policy and task projection live
in `nexus/local_review.py`. Run both suites when changing the contract.
Never add weights, downloaded engines or private checklists to Git.

## Review reply validation

Before the portal shows a model pick, the API matches the worker's selected
model, status, highlight and exact ordered checklist to the request. An
unrecognized field, reordered task, mismatched reason, altered instruction
or claimed execution authority yields `invalid_reply` with no pick. The
original Council result remains available. A stop or disconnect still takes
precedence over delivery. Run `tests/test_integrated_review.py` and
`node tools/local_review_smoke.cjs` for regression coverage.

Keep `nexus/review_contract.py` byte-identical to the Exchange counterpart.
The validation code is packaged in each application so neither application
needs the other checkout or its private data.
