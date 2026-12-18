# Release Evidence Verification Receipt Design

## Intent

Retain the strict offline release-evidence verifier result as a shipped Windows
distribution artifact. Both later review boundaries must independently validate
that receipt and bind it to the exact saved report bytes instead of relying on a
PowerShell object held only during one workflow step.

## Goals

- Write `release-evidence-verification.json` from the exact successful verifier
  stdout without rerunning or weakening the verifier.
- Include the receipt in the exact inner artifact manifest.
- Require both distribution and owner-profile review to read the receipt through
  bounded, no-follow, regular-single-link, path-stable handling.
- Validate the exact receipt schema, false authority flags, version, profile
  count, source fingerprint and fixed limitations.
- Require `report_sha256` to match the independently rehashed
  `release-trial-evidence.json` and require `source_fingerprint` to equal the
  independently parsed report value.
- Publish only aggregate binding booleans and receipt byte/digest metadata.

## Non-goals

- No signature, CI attestation, workflow-execution proof or provenance claim.
- No broker, account, source, market, funds, cloud or native-Windows acceptance.
- No new dependency, Portal control, modifiable parameter or authority.
- No change to release-stage denominator or weighted progress.

## Constraints

The application and installer remain below 1.0. Engagement and optional AI
remain OFF by default. Existing limits, account checks, reducing exits,
fail-closed behavior, independent emergency stop, seven tabs and bottom-right
black/bright-purple hover help remain unchanged. Receipt validation must reject
duplicate keys, links/reparse points, rebinding, oversized input, malformed
fields, promoted authority and digest disagreement.

## Approaches

1. **Keep the receipt only in workflow memory.** Smallest change, but leaves no
   durable artifact for the owner boundary and preserves the current gap.
2. **Ship the receipt but validate only its digest.** Binds bytes without proving
   that the retained artifact still says the bounded report passed with all
   authority false.
3. **Ship and independently validate the receipt at both boundaries.** Adds one
   exact manifest member and duplicates the small security-critical schema check
   in standalone reviewers. This is selected because the shipped owner reviewer
   must remain self-contained and independently fail closed.

## Architecture

The Windows workflow redirects the verifier's native stdout bytes into the
bounded JSON artifact, parses that same file, and includes it in the inner
manifest. The distribution reviewer reads and validates the receipt, compares
its report digest and source fingerprint with the separately read saved
evidence, and records the receipt tuple. The owner reviewer repeats the read and
semantic validation, requires equality with both manifest and distribution-
binding tuples, and repeats the report-digest and source-fingerprint matches.

## Acceptance

Malformed, duplicated, missing, linked, rebound, oversized, substituted,
authority-promoting or digest-mismatched receipts fail before review success.
Valid synthetic fixtures pass with every external authority false. Progress
remains 38% exact weighted (roughly 40%, 30–45% uncertainty), 0/9 accepted.
