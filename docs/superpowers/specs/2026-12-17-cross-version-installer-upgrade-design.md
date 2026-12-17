# Cross-Version Installer Upgrade Design

## Intent

Close the automated part of the D1/M1 prior-installer upgrade gap without
claiming ordinary-owner Windows acceptance. The hosted Windows lane must prove
that a pinned, checksum-identifiable 0.340.252 installer can be upgraded in
place by the current prerelease installer while saved OFF choices and durable
halt data remain byte-identical.

## Goals

- Build the pinned 0.340.252 executable and installer from the already checked
  out historical source in the exact-source Windows job.
- Build it with a fresh runner-temporary virtual environment after validating
  the fixed commit, Git tree, clean checkout and isolated import origin.
- Exercise a disposable prior install, prior first start, current in-place
  upgrade, upgraded restart and uninstall.
- Bind the prior commit, version and installer SHA-256 into strict reviewed
  evidence and carry the verified upgrade result into distribution review.
- Keep the historical installer out of the uploaded distribution.

## Non-goals and anti-goals

- This is not clean-machine, ordinary-owner, native-window, ACL, power-loss or
  owner acceptance.
- It must not loosen OFF defaults, account checks, risk limits, emergency stop,
  release gates or any broker/live/funds authority.
- It must not publish the historical installer or infer success from a build
  alone.

## Approach

Use the existing pinned checkout and Inno Setup installation identity. Build
the historical one-file executable with a new runner-temporary virtual
environment and never reuse the interpreter containing current editable
source. Before PyInstaller, verify the exact prior commit and Git tree, require
a clean nested checkout and prove the isolated interpreter imports `nexus`
from that checkout. Retain a content-free receipt without paths. Compile the
installer inside the pinned checkout using Python isolated mode, rechecking
tracked source after dependency setup and completed construction. Then create the receipt with the exact
installer, source-tree and resolved-dependency digests. Bind it through the
artifact manifest, distribution review and owner review before upload, and
pass that exact installer plus its commit/version to the existing smoke script.
A separate disposable install and data directory prevents the upgrade rehearsal from weakening the current
fresh-install/reinstall/uninstall sequence. Strict phase/result/distribution
reviewers accept only the fixed provenance and boolean contract.

The isolated PyInstaller spec directory must not change the meaning of source
asset paths. Resolve the historical dashboard directory from the verified
pinned checkout, require that absolute path to be a directory, and pass it as
the data source. Keep the spec, work and dist directories runner-temporary;
never populate them with copied source assets to make a relative lookup pass.

Alternatives rejected: source-only data migration repeats existing recovery
coverage and is not an installer upgrade; downloading an old artifact creates
expiry and provenance dependencies; publishing both installers would enlarge
and confuse the owner preview.

## Constraints

- Version remains below 1.0 and is synchronized across package, application,
  installer, roadmap and saved evidence.
- All new authority flags remain false.
- The current successful 0.340.533 preview remains separately valid evidence;
  the new source requires fresh exact-head hosted verification.
