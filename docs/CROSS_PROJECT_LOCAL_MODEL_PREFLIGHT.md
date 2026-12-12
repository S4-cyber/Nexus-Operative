# Cross-project local model preflight — review candidate

Base: Operative v0.340.462, 111dbb802ddb61549c9b04117a8235052fccdbca (PR #148).
Read-only design reference: Exchange f13818a0724db887f31477c19fb32d2f0abd36d7,
nexus_exchange/model_pack.py and docs/LOCAL_ADVISORY_CONTRACT.md. No shared
operational data, credentials, upstream code or weights are imported. The
Operative implementation is an independent, narrower reasoning-only contract.

## Scope and evidence
nexus/local_model_pack.py checks an owner-pinned bounded UTF-8 JSON manifest
and reads the exact listed GGUF-named files under an owner-controlled directory.
The schema is nexus-operative-local-model-v1, revision is an owner-selected
nonzero SHA-256 identifier (not a verified repository revision), and files
contains name, bytes, sha256. The caller must supply the independently retained
manifest SHA-256, explicit approval, a trusted halt callback returning exactly
False, and finite byte/time budgets. Maximum 16 files, 128 GiB and 30 minutes.
Reads are bounded, read-only and identity/digest checked. Linked files,
reparse points, unsafe names and unexpected fields are rejected.

A successful immutable receipt is an integrity observation only: all model
validation, execution authority, paper and live order flags remain false.
The check does not establish publisher authenticity, GGUF format validity,
license, capability, profitability, loaded bytes, hostile filesystem safety,
hard cancellation of blocking I/O or OS isolation. The root and ancestors
must be owner-controlled; repeat admission at actual load. Extra directory
entries are not inspected or approved. No caller or GUI is wired yet.

Focused local Python pytest: 18 passed using synthetic files, no actual model
weights. Full checkout DNS unavailable; exact-head hosted CI and independent
review remain required. No runtime packages, provider traffic, new paid
resources, version bump, or broker changes. Keep the existing hourly stack
intact and review separately; no release gate promoted.

## Next gates
1. Independently inspect model licensing, architecture and owner hardware.
2. Add exact-scope reference-only council requests and bounded response parser.
3. Establish supervised local process with hard deadline and durable attempt
   accounting, verify actual loaded weights, preserve halt and drain behavior.
4. Add encrypted, separately scoped local research memory; no cross-project
   financial or commercial records by default.
5. Benchmark synthetic and held-out research against deterministic baselines,
   then add optional disabled-by-default Portal controls. No model output
   confers order authority.
