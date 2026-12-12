# Windows Distribution Manifest Membership Design

## Intent

Make both Windows distribution reviewers fail closed unless the inner artifact
manifest names the complete release set produced by the existing workflow. A
four- or six-entry subset must not be able to imply a complete distribution.

## Scope and non-goals

The required inner set is exactly:

- `NexusOperative.exe`;
- the versioned `NexusOperative-Setup-<version>.exe`;
- `release-trial-evidence.json`;
- `installer-phase-review.json`;
- `installer-result-review.json`;
- `windows-owner-profile-probe.ps1`;
- `windows-owner-profile-review.py`.

The distribution reviewer continues to bind installer, executable, phase and
result-review content as it does today. It additionally proves exact manifest
membership and records that the release evidence and both owner-profile tools
are named by that verified manifest. The later owner-profile reviewer requires
the same exact set and the new binding flags before it can accept owner-operated
evidence.

This does not reimplement release-evidence semantic validation: the workflow's
existing `nexus.release_evidence` step performs that check before manifest
creation, and `nexus.artifact_manifest verify` binds the resulting bytes. It
does not execute Windows, attest GitHub, approve release, or grant broker,
funding, live, cloud, or money-movement authority.

## Approaches considered

1. **Exact seven-name membership in both reviewers (selected).** This closes
   omissions and additions at the two acceptance boundaries while reusing the
   existing semantic validators and checksum verifier.
2. Validate only in the distribution reviewer. This leaves older or fabricated
   binding records able to reach the owner-profile reviewer without a direct
   manifest-set check.
3. Parse release-trial evidence again in both reviewers. This duplicates the
   dedicated strict validator and widens the change without adding provenance.

## Safety and compatibility

- Strict schemas gain only explicit true binding fields; every authority field
  remains required false.
- No dependency, workflow command, Portal control, or modifiable parameter is
  added.
- Engagement and optional AI remain OFF by default.
- Limits, account checks, reducing exits, fail-closed behavior, and the
  independent emergency stop remain unchanged.
- Version and durable roadmap records remain below 1.0 and preserve the exact
  38% weighted / 0-of-9 accepted baseline.
