# Local Ollama connectivity — review candidate

Base: Operative v0.340.484, f0cac55a101e42449a27c929ac919d2ce8b5fba9 (PR #171).
Read-only design reference: Exchange PR #120, b75ebb782eb4a725a3a56ffd29bb22501cdbaeb9,
nexus_exchange/ollama_request.py, ollama_advisory_wire.py, ollama_loopback.py and
ollama_connected_inventory.py. Independently adapted to Operative's existing
five-role reference-only Council contract (blob 2f61b83f536a4ccaeb9d8241cf08c40093cd1b24).
No Exchange private data, credentials, code dependency or service provisioning.

## Implemented
* nexus/ollama_advisory_wire.py: prepare fixed non-streaming JSON request
  bytes for qwen3:4b or qwen3:14b; require explicit consent and a known
  unhalted state. Bind exact scope, independently retained request and body
  SHA-256, inspected local model-pack manifest and separately pinned
  server-reported inventory digest. Captured before/after inventory records
  must match the selected name/model/digest. Admit only bounded complete
  non-thinking replies and re-run the existing current-scope Council review.
* nexus/ollama_inventory.py: opt-in, one fixed read-only GET /api/tags at
  127.0.0.1:11434. No DNS, proxy, arbitrary host, POST, retries, redirects or
  compression. Require bounded Content-Length HTTP/1.0 or HTTP/1.1 200 JSON,
  EOF, owner consent and a trusted halt callback. Maximum 8 KiB header,
  64 KiB body and five-second cooperative deadline. Chunked responses are
  deliberately unsupported until separately tested. Only a pin-match receipt
  is returned; captured raw inventory for the review contract is a separate
  trusted coordinator responsibility. No raw inventory in the public receipt.
* tests/test_ollama_connectivity.py: 46 focused local tests passed on Python
  3.13.5 against exact base Council source bytes. One additional real TCP
  loopback synthetic HTTP fixture passed. No actual Ollama service or model
  was used. Full local clone remains DNS blocked; hosted regression and
  independent review remain required.

## Boundaries and next gates
These are library-level primitives, not application/UI integration. No
automatic invocation, generation transport, worker lifecycle, durable attempt
reservation, process isolation, server cancellation/drain, source-data
retrieval, encrypted memory or release acceptance. A local server can lie:
matching /api/tags is not authentication or proof of loaded weights, inference,
consent or fresh captures. All execution and trading flags remain false.
The caller supplies trusted pins, exact capture associations, clock and halt
state. Token count is a requested/reported constraint, not server enforcement.

Next: review actual supported Ollama versions and response framing; implement
a supervised, owner-owned generation transport with persistent attempt
accounting and hard deadline, verified drain/recovery and exact captured
inventory/response association; recheck loaded model identity; test using
disposable synthetic fixtures before any real-model pilot. Keep AI optional
and disabled by default; broker/governor controls unchanged. Preserve existing
hourly release work; no version or accepted release-gate promotion.

USAspending source registry and revision-aware ingestion remain separate
priorities; Exchange history/transaction/vault modules are candidates for a
later bounded data adapter review. No new dependency, cloud charge, trading,
funds movement, installation, model download or commercial action.
