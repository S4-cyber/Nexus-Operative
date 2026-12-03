# Windows Release-Evidence Byte Binding Design

## Context

The v0.340.458 Windows distribution review requires an exact seven-entry inner
artifact manifest, including `release-trial-evidence.json`.  That proves the
name is present, but neither standalone review boundary currently reads the
file itself.  A caller could therefore supply a manifest row for one byte
sequence while presenting different release-evidence bytes beside the
distribution.

This increment is an offline M1.4/M1.5 and M9.1 evidence-integrity hardening
candidate.  It does not establish native Windows, ordinary-user, broker-paper,
market-realism, sustained-trial, cloud, funding, live-order, profitability, or
release acceptance.

## Selected approach

Both boundaries independently read the shipped release-evidence file through a
bounded, no-follow, regular-single-link reader and compare its exact byte count
and SHA-256 digest with the inner artifact manifest.

The distribution-binding reviewer receives `--release-trial-evidence`, binds
the observed tuple into its strict output, and emits
`release_trial_evidence_file_bound: true`.  The owner-profile reviewer also
receives `--release-trial-evidence`, reads the file independently, and requires
its observed tuple to match both the manifest row and the distribution-binding
record.  It emits the same explicit file-bound fact while retaining every
authority denial.

The reviewers do not parse or semantically revalidate the release-trial JSON.
`nexus.release_evidence` remains the semantic authority.  This change binds the
bytes that already passed that workflow step without duplicating its schema or
dependencies inside the standalone Windows tools.

## Interfaces

- `tools/windows_distribution_binding_review.py`
  - add `MAX_RELEASE_EVIDENCE_BYTES = 16 * 1024 * 1024`;
  - add `_release_evidence(path) -> tuple[int, str]` using no-follow,
    regular-file, single-link, stable-metadata checks;
  - extend `verify(...)` with `release_trial_evidence_bytes: int` and
    `release_trial_evidence_sha256: str`;
  - require the exact manifest row and emit both observed values plus
    `release_trial_evidence_file_bound: true`;
  - require `--release-trial-evidence` in `main()`.
- `tools/windows_owner_profile_review.py`
  - add `MAX_RELEASE_EVIDENCE_BYTES = 16 * 1024 * 1024`;
  - extend the strict distribution-binding schema with the two observed values
    and `release_trial_evidence_file_bound`;
  - extend `verify(...)` with
    `release_trial_evidence: tuple[int, str]` and require equality with both the
    binding record and exact manifest row;
  - require `--release-trial-evidence` and independently hash it with the
    existing stable byte reader;
  - emit `release_trial_evidence_file_bound: true`.
- `.github/workflows/windows-release.yml` passes the exact shipped
  `release/release-trial-evidence.json` into the distribution reviewer.
- `WINDOWS_ACCEPTANCE.md` passes the same file into the owner command.

## Failure and safety behavior

- Missing, empty, oversized, symlinked, hardlinked, changed-during-read, or
  digest/size-mismatched release evidence fails closed.
- Unknown or missing strict binding fields fail closed.
- The evidence bytes are never copied into review output; only length and
  SHA-256 are retained.
- No private broker/account/market evidence is introduced.  The checked-in
  saved release evidence remains aggregate synthetic/offline evidence.
- No UI control or modifiable parameter changes, so the seven beginner tabs and
  black/bright-purple bottom-right hover-help contract are unchanged.
- Engagement, optional AI, broker and live permissions remain OFF by default;
  limits, account checks, fail-closed exits, and emergency-stop independence
  are unchanged.

## Acceptance

The increment is complete only when focused tests demonstrate the red/green
transition, the complete regression is green, all 16 required release profiles
and saved-evidence verification pass against the exact source tree, package and
version surfaces are synchronized at a version below 1.0, current-tree and
changed-line secret checks are clean, and an independent whole-branch review
has no unresolved Critical or Important finding.

The read-only roadmap baseline remains weighted implementation 38% (30–45%,
low confidence) with 0/9 independently accepted stages.  This work alone does
not change that estimate or any release/trading permission.
