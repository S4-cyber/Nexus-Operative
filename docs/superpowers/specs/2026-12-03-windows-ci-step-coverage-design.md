# Windows CI Step Coverage Design

## Scope

Make the offline CI inventory reviewer reject a green-looking Windows release
summary unless it includes three already-mandatory workflow boundaries: exact
source binding, the standalone private paper-tools smoke, and final exact
installer upload-set validation.

This reviews an untrusted exported summary only. It does not attest GitHub,
execute Windows, validate an installer, approve release, or grant broker,
funding, live, cloud, or money-movement authority.

## Decision

Extend the existing ordered `test-and-build` step contract with the exact names
already present in `.github/workflows/windows-release.yml`:

- `Bind evidence to an exact reviewed source commit` after checkout;
- `Verify standalone private paper tools without desktop startup` after EXE
  packaging and before desktop startup;
- `Validate exact installer upload set` after manifest construction and before
  distribution upload.

The reviewer continues to require each mandatory step exactly once, completed,
successful, and in order. Tests cover omission, skip, duplication, and late
validation without weakening the strict job or step schemas.

## Compatibility and safety

- No workflow behavior, dependency, Portal control, or editable parameter
  changes.
- Engagement and optional AI remain OFF by default.
- Account checks, limits, reducing exits, fail-closed behavior, and independent
  emergency stop remain unchanged.
- The result remains supplemental inventory evidence with every authority flag
  false.
