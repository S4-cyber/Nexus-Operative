# Windows distribution and acceptance evidence

## Compare two paper exports

M8 offline review now includes [two Accounts exports](docs/PAPER_OBSERVATIONS.md).
On Windows run `Compare Paper Observations.cmd --check` in the extracted
folder and run `tests/test_portable_observations.py` from the source folder.
The check uses synthetic samples and renders the result window. A supervised
paper run, independent statement and review of the operator flow remain open.

## Stopped paper orders

M4 and M7 include an [offline journal comparison](docs/PAPER_TRIAL_REVIEW.md).
Run `tests/test_trial_journal.py` with the portable Windows runtime. It
uses a stopped synthetic BUY and SELL, including a second history with
the same prices and a different session. Require exact matches, no
mutation, and rejection of owner contention, file changes and cut changes.
Independent evidence of sustained operation and broker acceptance remains open.

## Local paper Council worker lifetime

M1, M3 and M7 have an [offline worker test](docs/LOCAL_REVIEW.md#what-happens-when-a-windows-review-stops).
The portable Windows workflow exercises a suspended stop, a descendant
creation attempt, abrupt parent loss with a retained process handle
and reuse of the store. Require all three native tests without skips.
The paper route must preserve its original queue and Governor decision
on worker admission failure. This check covers local advisory processing.
Independent emergency-cut trials, installer acceptance and broker-paper
review remain open.

## Portable recovery before upgrades

The [offline restore procedure](docs/OFFLINE_RESTORE.md) covers M1 and M4.
The recovery drill and packaged upgrade smoke now retain a separate
manifest SHA-256, require it during restore and recheck the unused copy
before any process opens it. Keep the independent first-launch replay,
ordinary-owner profile review, power loss and prior-installer acceptance
requirements. The disposable check cannot grant release approval.

## Research regression gate before installer dispatch

Exact-head research run `50128985918` passed browser/help, CI inventory, saved
evidence and three full regression shards, but shard 3/4 failed before any
installer dispatch because the actual disposable cadence worker exceeded its
former 10-second verification join while completing a durable pause record.
The bounded verifier now allows 30 seconds, covering its SQLite contention and
production stop budgets plus headroom. Expiry still fails after one bounded
containment stop/join. This does not change production scheduling or accept
native Windows behavior. Require a fresh all-green exact-head research run
before dispatching the Windows distribution workflow.

## Verify the downloaded ZIP before extraction

Keep the artifact as a ZIP and copy the exact version, source commit and ZIP
SHA-256 from the reviewed GitHub Actions run. Use a separately reviewed
v0.340.536-or-newer source checkout containing the verifier, then run:

```powershell
python .\tools\windows_distribution_archive_review.py .\NexusOperative-Windows-Distribution.zip --expected-version 0.340.534 --expected-source-commit f4ed98fb7af72e92398ea5cec47598e041dcc0f5 --expected-archive-sha256 5480c6659ee3525666d1bc36ccb8c140f7d278f87114bfaf9a882bc830799fa8
```

Those literal values identify the verified v0.340.534 paper/simulated preview;
do not reuse them for a newer artifact. The reviewer reads the archive in
place, extracts nothing and executes nothing. It requires the independently
reported outer digest, exact root membership, both manifest layers, every
streamed member digest, the exact installer/version/source binding and false
broker, live, money, native-Windows and release authority. The historical
v0.340.534 contract has eleven members; current distributions must also carry
the source-pinned prior-build receipt.

A passing result proves that the downloaded bytes match that reviewed artifact
contract. It is not code signing, malware clearance, ordinary-owner install or
native-window acceptance. Continue with the isolated owner checklist below and
keep real-money permissions OFF.

## Exact source and workflow attestation

Run `50103120701` demonstrated that PyInstaller resolves relative data inputs
against the selected spec directory. The pinned prior-version build therefore
passes the absolute `dashboard` directory from the exact pinned checkout after
requiring it to exist. Its spec, work and output paths remain runner-temporary;
copying source assets into those paths is not an acceptable substitute. The
failed run produced no distribution and must not be cited as installer success.

For a manual Windows build, select the review branch containing the exact
requested source commit in GitHub's **Use workflow from** control, then pass
that same lowercase 40-character commit as `source_commit`. The workflow fails
before dependency installation when its own definition commit differs from the
checked-out source commit. It also verifies the exact HEAD and tracked-tree
cleanliness after the full regression/PORTAL checks, before distribution
binding, and immediately before upload. Before each check the workflow removes
local Python bytecode/build metadata. The attestor then rejects every untracked
path except the explicit phase-scoped prior-source and generated-output roots;
pre-package output directories are not permitted. The closed artifact manifest
continues to govern the allowed distribution membership and bytes.

Python and Git executable paths are bound outside the checkout before the test
step, together with the canonical repository, Git directory and index.
Immutable prior-step outputs carry those identities and the reviewed source,
while direct workflow context supplies the control identity; later steps cannot
replace them through the mutable job environment. Each attestation uses the
bound Python in isolated/no-site mode, removes inherited `GIT_*` controls,
neutralizes system/global Git configuration, supplies the exact Git
directory/worktree/index, disables and refuses replacement objects, and requires
the resolved tree to equal the exact tree bound before tests. It must then
return strict JSON matching every bound identity and phase. A checkout-local
`sitecustomize`, standard-library shadow module, `python.exe` or `git.exe`,
`core.worktree` redirect, replacement ref, or environment overwrite therefore
cannot forge the attestation receipt.

These checks prevent a dirty tracked checkout, an unreviewed packageable input
or a different workflow revision from being labeled as the requested source.
They are CI process evidence, not code signing, independent provenance,
clean-machine acceptance or release approval. Retain the run URL and
independently compare its workflow/source SHA with the manifest before
reviewing a distribution.

## Installer semantic-result evidence

The distribution now includes `release-trial-evidence.json`,
`installer-phase-review.json` and `installer-result-review.json` alongside
`artifact-manifest.json`, `distribution-binding-review.json`,
`windows-owner-profile-probe.ps1` and `windows-owner-profile-review.py`. The
inner manifest and distribution review bind the exact phase-review and
result-review bytes and digests, version, source commit, installer digest,
raw phase-log digest, phase session and required semantic assertions. Keep all
files from one exact distribution together; do not substitute either review
from another run.

After generating the private ordinary-user probe, run the bundled reviewer with
all shipped evidence inputs:

```powershell
$manifest = Get-Content -Raw .\artifact-manifest.json | ConvertFrom-Json
$expectedVersion = [string]$manifest.version
$expectedSourceCommit = [string]$manifest.source_commit
python .\windows-owner-profile-review.py --probe .\owner-profile-probe.json --distribution-binding .\distribution-binding-review.json --installer-result-review .\installer-result-review.json --phase-review .\installer-phase-review.json --artifact-manifest .\artifact-manifest.json --distribution-envelope .\distribution-envelope.json --release-trial-evidence .\release-trial-evidence.json --release-evidence-verification .\release-evidence-verification.json --probe-tool .\windows-owner-profile-probe.ps1 --review-tool .\windows-owner-profile-review.py --expected-version $expectedVersion --expected-source-commit $expectedSourceCommit --output .\owner-profile-review.json
```

This command validates a self-reported owner probe against the exact shipped
chain, including an independent hash of the shipped release-trial evidence.
Before running it, independently compare `$expectedSourceCommit` with
the intended GitHub Actions run and source review; the manifest is an identity
input, not independent source authentication. Do not type a remembered version
or commit from a different distribution. It does not establish clean-machine,
native-window, power-loss, broker, market, funds, live, cloud or release
acceptance.

## v0.340.50 owner ordinary-profile/ACL evidence candidate

The Windows distribution now includes `windows-owner-profile-probe.ps1`, `windows-owner-profile-review.py`, `artifact-manifest.json` and `distribution-binding-review.json`. The probe refuses elevation and non-default per-user LocalAppData install/data locations, exercises inherited-ACL create/read, exclusive lock, replace, rename/delete and cleanup behavior, and emits no username, SID or path. The reviewer binds that allowlisted probe to the exact CI-reviewed installer, installed executable, source/version and both manifest-shipped tools.

This is a prepared procedure, not a completed owner/private result. Even a passing receipt keeps `native_windows_acceptance`, broker, live, money-movement and release approval false because one self-reported effective-access session does not establish native-window rendering, clean-machine breadth, power-loss durability or independent acceptance. Exact v0.340.49 passed security 41025534634, research/browser/evidence 41025534637 and Windows 41025534656. Fresh v0.340.50 workflows and actual owner execution remain required.

## Verified test installer — v0.340.39 (2026-10-29)

[Download installer ZIP](https://github.com/S4-cyber/Nexus-Operative/actions/runs/40965603928/artifacts/12939305842), containing NexusOperative-Setup-0.340.39.exe; artifact expiry 2026-11-05T22:46:16Z. GitHub may require sign-in. The archive downloaded during this handoff matched the GitHub artifact SHA256 `2e3977de385763785eda29d81f98cf297b9c89e17913e5360e43962c679157fa`, passed ZIP integrity checking and contained exactly the expected setup EXE. Extracted setup SHA256: `3377e9d1863713da2874e0e2377ed0bdb9828572650f093a4b41e2c5a8f50e72` (28,687,028 bytes).

Exact source `4d6c90138bdb9d55813e17b75a4461d550ace70f` passed Windows EXE/installer/reinstall/uninstall run 40965603928, safety/browser/evidence run 40965604002 and public-security run 40965603983. Installer evidence artifact 12939046401 and distribution artifact 12938014299 remain separate records. v0.340.40 is a newer source candidate whose Windows build was still running at this check; it is not substituted for this tested binary.

Use [OWNER_PAPER_ACCEPTANCE.md](OWNER_PAPER_ACCEPTANCE.md) for the ordinary-user installation, research/Engage/stop/restart/Matrix checks and later 72-hour observation plan. The verified automated checkpoint does not close owner-profile/ACL, actual-account/broker, sustained-market, funds/live/cloud or independent acceptance. This is an experimental paper-only installer, not a 1.0 release. Preserve private backups and review compatibility before changing versions.

## v0.191.0 account-response normalization candidate

The installed/source tool catalogue adds `account-response-review`, a network-, vault- and write-silent private review of one exact retained ACCOUNT_INVENTORY session. Native acceptance must verify bounded regular private files, distinct/source-install-external paths, byte-exact response matching, production normalizer replay, portable-observation equality, exact-head/session fencing, unchanged input files, sanitized failures and standalone/installed parity. It must not contact a provider, create storage, retry, grant account/funds authority or start the Portal.

Exact parent v0.190.0 passed Windows regression/EXE/installer run 39550185572; its security and safety workflows also passed. Fresh v0.191.0 Windows execution is required. Local Linux/injected bodies do not establish provider identity, ordinary-user profile/ACL, private-volume, physical power-loss, actual account/fee/hold/funds or release acceptance.

## v0.190.0 account-pacing recovery candidate

The installed/source tool catalogue adds `account-recovery`, an explicit mutation of an existing private account pacing journal. Native acceptance must verify exact-head/account/ownership fencing, private path/profile/ACL behavior, interrupted full-day cooldown and review-block preservation, no journal creation on missing input, sanitized failures and packaged/installed parity. It must not open Windows Credential Manager, contact a provider, reclaim capacity, retry, resume, enable routing or change any Portal control/help behavior.

Exact parent v0.189.0 passed Windows regression/EXE/installer run 39545086363. Fresh v0.190.0 Windows execution is required; local Linux fixtures do not establish ordinary-user profile/ACL, private-volume, physical power-loss, actual broker or release acceptance.

## v0.189.0 provider-budget recovery candidate

The installed/source tool catalogue adds `provider-recovery`, an explicit mutation of an existing private provider-budget journal. Native acceptance must verify exact-head/account/ownership fencing, private path/profile/ACL behavior, interrupted full-day cooldown preservation, no journal creation on missing input, sanitized failures and packaged/installed parity. It must not open Windows Credential Manager, contact a provider, reclaim capacity, retry, resume, enable routing or change any Portal control/help behavior.

Exact parent v0.188.1 passed Windows regression/EXE/installer run 39539251929. Fresh v0.189.0 Windows execution is required; local Linux fixtures do not establish ordinary-user profile/ACL, private-volume, physical power-loss, actual broker or release acceptance.

Local Linux validation passed 3,483 tests with one expected non-Windows skip and one existing warning; sixteen offline profiles matched 349 files / `44fa33ed9fd5e9336013a4bc6f427628bcb3a8bfe796fb186916188193b7a43a`. The source packaged-tool smoke exercised all eleven allowlisted tools and 27 cross-platform child invocations; this does not validate the EXE, installer or Windows file-lock/ACL behavior.

## v0.188.1 portability correction

Exact v0.188.0 Windows run 39530812977 failed after 3,450 passes and 19 skips. One invariant-only Node controller child exceeded its 20-second loaded-suite allowance; a valid private retired-ID baseline was rejected before completeness review because Windows path and handle stat APIs disagreed on creation-time metadata. Packaging and installer stages were skipped. Independent safety run 39530812934 also exposed a shared-budget first-use creator race after 3,451 passes.

v0.188.1 retains the shared-budget O_EXCL creator role across transient SQLite contention, excludes only Windows creation-time equality from the baseline snapshot fence, and gives the invariant-only controller child a bounded 60-second aggregate-CI allowance. Identity, size, modification time, regular-file, single-link, final-path and content checks remain. No application deadline, UI, permission, broker or order behavior changed. Fresh Windows regression, standalone/installed tools, EXE startup, packaging, install/reinstall/uninstall and retained evidence remain mandatory.

Local Linux validation passed 3,472 tests with one expected non-Windows skip and one existing warning; all sixteen offline profiles matched 347 source files / `c18fc56ac6195c0fa9cfa919e6b1d6e98d3228e0d14c0c1e1b486a734412e345`. All fourteen controller smokes and extracted Portal syntax passed. This does not validate the Windows metadata behavior, EXE, installer, ordinary-user profile/ACL, private volume or physical power-loss behavior; fresh exact-source Windows execution remains mandatory.

## v0.188.0 candidate status

The full-envelope retained fee-date fence is platform-neutral and adds no Windows runtime or GUI behavior. Its cross-day private guarded CLI, packaged-tool smoke, public-summary privacy, full regression, standalone executable and installer require fresh exact-source Windows validation. No native result is claimed from local Linux fixtures; ordinary-user profile/ACL, private-volume and physical power-loss acceptance remain separate.

Local Linux validation passed 3,470 tests with one expected non-Windows skip and one existing warning; all sixteen offline profiles matched 347 source files / `c23fe2103249e828d3b415050b036aba0154e21b7b0c20948efa8c02c387eeb9`. Fresh exact-source Windows execution remains mandatory.

## v0.187.0 candidate status

The retained fee-date overlap fence is platform-neutral and adds no Windows runtime or GUI behavior. Its private guarded CLI, packaged-tool smoke, public-summary privacy, full regression, standalone executable and installer still require fresh exact-source Windows validation. Local Linux validation passed 3,469 tests with one expected non-Windows skip and one existing warning; all sixteen offline profiles matched 347 source files / `1fdea54fed126da914eb9918b61d91a14b55d9f91692a98144e64d9ee2b23a29`. No native result is claimed from these fixtures; ordinary-user profile/ACL, private-volume and physical power-loss acceptance remain separate.

## v0.186.0 candidate status

The guarded account-evidence composition adds no Windows-specific runtime or GUI behavior, but its paired plaintext/encrypted CLI paths, current-head path, public-summary privacy and public-artifact rejection require exact-source Windows regression, standalone EXE/tool smoke, packaging and installer validation. No native result is claimed from local Linux validation. Ordinary-user profile/ACL, private-volume and physical power-loss acceptance remain separate.

## v0.185.0 portability correction

Exact v0.184.0 commit `e78a4cf59721d0b7eeb0791ae5dc6675fbc8fd5c` passed public-security run 39510620112 and every safety/evidence/browser job in run 39510620109. Windows run 39510620199 reached the full regression but failed two private reviewed-baseline assertions after 3,433 passes, 19 skips and one existing warning. The retained log shows Windows rejecting `O_NONBLOCK` in the baseline `os.open` call, so packaging and installer stages did not run.

v0.185.0 selects only read/binary descriptor flags on Windows and retains `O_NOFOLLOW` plus `O_NONBLOCK` on POSIX. The existing lstat/fstat/final identity, regular-file, single-link and byte-bound checks remain. A host-specific regression verifies the exact flag sets. This is a portability correction, not native ordinary-user profile/ACL, private-volume or physical power-loss acceptance; fresh exact-source Windows regression, EXE/tool smoke, packaging and installer evidence are mandatory.

## v0.184.0 candidate status

Exact v0.183.1 commit `8f271c1eac88bbde9ad491026808f4415017dda2` passed public-security run 39501375299, all safety/evidence/browser jobs in run 39501375274, and Windows regression/EXE/installer run 39501375258. v0.184.0 adds a platform-neutral private reviewed-baseline migration path for older rotated order journals; the current candidate still requires fresh exact-source Windows regression, standalone/installed tool, packaging and installer results. The review remains operator-confirmed and unattested by discarded source history. Native ordinary-user private-volume/profile/ACL and physical power-loss behavior remain independent gates.

Local v0.184.0 validation passed 3,453 tests with one expected non-Windows skip and one existing warning; all sixteen profiles and saved-evidence verification matched 347 source files / `0b1a18198805a3a90d55b4834b65023cf2e343c17d7941820ab08f0a1715c505`, and the report SHA256 is `507a044545c4ac25f23e4f3df5f8749863733f8ce0f1a09e962f5f637af72c81`. This Linux result sets `native_windows_acceptance: false`; fresh exact-source Windows execution is mandatory.

## v0.183.1 accepted exact-source workflow baseline

Exact v0.183.0 commit `42023862874c0b91249b83e8c90821e59c272291` passed public-security run 39494341943, all safety/evidence/browser jobs in run 39494340579, and Windows regression/EXE/installer run 39494340749. v0.183.1 replaces the deliberate Windows directory-sync no-op at order-rotation publication boundaries with native `MoveFileExW` write-through moves. A Windows-only regression executes both publish and replace cases; the full rotation fixture also exercises marker and live pair publication. Fresh exact-source Windows results remain required, and passing disposable CI is not physical power-loss/private-volume/profile/ACL acceptance.

Local v0.183.1 validation passed 3,445 tests with one expected non-Windows skip and one existing warning; all sixteen profiles and saved-evidence verification matched 347 source files / `7dfe0b4640c4fe33cdf202bb12799c835dd2cec881433be48f9febbbf44aaf9a`, and the report SHA256 is `2319f00b5b1e029be494d2477b9479b2d8c018641a525dc6b0a730ca52bdfff0`. This Linux result sets `native_windows_acceptance: false`; fresh exact-source Windows execution is mandatory.

## v0.183.0 accepted exact-source workflow baseline

Exact v0.183.0 commit `42023862874c0b91249b83e8c90821e59c272291` passed public-security run 39494341943, all safety/evidence/browser jobs in run 39494340579, and Windows regression/EXE/installer run 39494340749, including regression, Portal syntax, standalone/installed private tools, EXE startup, install/reinstall/uninstall, checksums and retained evidence. Native ordinary-user private-volume/profile/ACL and physical power-loss behavior at every pair-replacement boundary remain independent gates.

Local v0.183.0 evidence passed all sixteen profiles and saved-evidence verification against 347 source files / `b997a5a54d634202be661f7f8f2d83c7d05885745308b62e9756c97da45ab001`; report SHA256 is `3741cba13a1b83e6eb9698b01825281e29f2c4a06ca723b985b692ea547d9960`. Its exact-source workflows subsequently passed as recorded above.

Exact v0.182.1 commit `cdd8633e8c55ad619d7df5c105edce8877e179fe` passed public security 39477022644 and Windows regression/packaging/installer 39477022746. Safety run 39477022684 passed release evidence and rendered browser help, while its complete Windows regression failed after 3,409 passes and 19 skips when a disposable foreign-origin credential POST was aborted before urllib exposed its 403 (`WinError 10053`).

v0.182.2 permits only that pre-credential, foreign-origin release fixture to issue one bodyless same-route/same-Origin re-probe after an abort/reset. The probe must independently return the exact 403/no-store denial; ordinary, same-origin and credential-bearing traffic never follows this path. Production middleware, credentials, Portal behavior and authority are unchanged. Fresh exact-source regression/evidence/browser and packaging/installer runs are mandatory; ordinary-user profile/ACL, private-volume and power-loss behavior at every pair-replacement boundary remain independent gates.

Final local evidence passed 3,435 tests and all sixteen profiles; the saved report matches 347 source files / `850bf55bfcd70fd33151fc1dc6fafac2d875b702bc3ed66317bb9ae09029ae3c` with SHA256 `98bf4c04d0e0b810ef62fd2a22b82c8d0f74b64229e5ee7384ef14d6c42bad48`. This remains Linux/local evidence until fresh exact-source Windows workflows complete.

## v0.182.1 candidate status

Exact v0.182.0 commit `c21b989380bb0eb2052c2f97f0d60be06bf0cdeb` passed public security 39467696168, all safety/browser/evidence jobs in 39467694519 and Windows regression/packaging/installer run 39467694560. v0.182.1 separates overload-fixture setup tolerance from the unchanged two-second Emergency Stop/status assertions after a local aggregate-load scheduler stall. Fresh exact-source Windows regression, packaged tools, EXE and installer lifecycle remain required; ordinary-user profile/ACL, private-volume and power-loss behavior at every pair-replacement boundary remain independent gates.

The final local corrected run passed 3,429 tests with one existing warning; all sixteen offline profiles and saved evidence matched 347 source files / `6e5857f9890eaebe819b946c93da22c4814b3d3403a229737811f15a8bdb3e18`. This is Linux/local evidence, not native Windows acceptance.

Local focused durability/order-offload/packaging/version/roadmap validation passed 76 tests and all sixteen saved-evidence profiles matched 347 source files / `352f7cdfaf9abfe3f194f3d2a5ab47773426a133b16a46647202a15230f96984`. This is not native Windows acceptance.

## v0.181.0 candidate status

v0.181.0 adds a replay-bound replacement generation record and v2 candidate/install manifests while retaining v1 candidate, recovery and interrupted-install marker compatibility. The packaged-tools harness retains a 30-second ordinary child bound and permits a bounded 60 seconds only for the expensive encrypted-evidence self-tests (observation crypto and sealed quote evidence); application crypto and runtime behavior are unchanged. The preceding v0.180.0 head `a5c10881429f946621f6bb4d93b62781afb75593` passed public security (39426790639), but its safety run (39426790798) failed regression and release evidence while browser help passed, and Windows run 39426790658 failed install/test before packaging. Public annotations expose only exit code 1, so this local timeout correction is not proof that every remote failure is resolved. Local successive-rotation tests do not establish native Windows power-loss durability, private-volume/profile ACL behavior or sustained multi-epoch pressure. Exact-source Windows regression, standalone/installed command smoke, EXE startup and installer lifecycle remain required.

Local v0.181.0 validation passed 3,426 tests before one collection-time roadmap mismatch caused by regenerating the generated roadmap after import; the frozen-tree roadmap rerun passed 7/7, the final focused set passed 75 tests, and all sixteen saved-evidence profiles matched 347 source files / `d3a47f7e2a034672643ba121afd26c51169d140a756e3ec0d16fa122c030beb4`. This is Linux/local evidence with `native_windows_acceptance: false`, not an uninterrupted green complete-suite claim or a substitute for the exact-source Windows run.

## v0.180.0 candidate status

Exact v0.179.0 commit `1e3cc62a031470b874bc9c4301e9f4dcd745b240` passed Windows 39415934810, all safety/browser/evidence jobs in 39415934794 and security 39415934750. v0.180.0 extends the installed order-offload smoke through verified halted candidate installation, retained recovery-copy verification and explicit rollback. Fresh exact-source Windows regression, standalone/installed command smoke, EXE startup, installer, install/reinstall/uninstall and evidence retention are required. The local marker/recovery fixtures do not establish Windows power-loss boundaries, ordinary-user private-volume/ACL or actual broker/market acceptance.

Local v0.180.0 validation passed 3,416 Python tests, the 173-test focused set, all sixteen source-fingerprinted profiles, saved-evidence verification, fourteen Node controllers, Portal syntax, compilation, dependency consistency and roadmap equality. This is Linux/local evidence with `native_windows_acceptance: false`; it cannot replace the exact-source Windows run.

## Verified installer checkpoint — v0.172.3 (2026-10-19 UTC)

[Download the Windows test installer](https://github.com/S4-cyber/Nexus-Operative/actions/runs/39269412789/artifacts/12196145555) (ZIP containing the setup EXE; expires 2026-10-26T14:49:40Z). The [distribution bundle](https://github.com/S4-cyber/Nexus-Operative/actions/runs/39269412789/artifacts/12196145544) includes source-bound checksums, standalone EXE and offline evidence; expires 2026-11-18T14:49:36Z. GitHub may require sign-in.

Verified source: `a16b2178dc1cb22e5ab177a4e99416edb4bd90d3`. Windows39269412789, split safety/browser39269412866 and security39269412781 all report success for that exact source. Installer evidence12194874557 expires 2026-11-18T14:49:39Z; standalone12194334570 expires 2026-11-18T14:45:06Z. All artifact metadata was rechecked as unexpired during v0.174 development.

This test checkpoint includes the independent packaged emergency command, held-writer/CPU-pressure acceptance and separately budgeted safety gates. It excludes v0.172.4+ native read-only-storage fault and origin-OS changes, v0.173 normalized provider/result receipts and the v0.174 provider-results command; those require their own exact-source CI. New receipt profiles can be unreadable to older binaries. Preserve private backups and halt trading before reviewing an upgrade or downgrade. Automated installer/browser checks do not establish ordinary-owner profile/ACL, actual broker-paper, sustained-market, funds/live/cloud or production acceptance. This is an experimental paper-only installer, not a 1.0 release.

## Previous verified installer checkpoint — v0.166.3 (2026-10-19 UTC)

[Download the Windows installer artifact](https://github.com/S4-cyber/Nexus-Operative/actions/runs/39189832242/artifacts/12160041702) (ZIP containing the setup EXE; expires 2026-10-26T02:42:39Z). The [distribution bundle](https://github.com/S4-cyber/Nexus-Operative/actions/runs/39189832242/artifacts/12159802457) includes source-bound checksums, standalone EXE and offline evidence; expires 2026-11-18T02:42:35Z. GitHub may require sign-in to download.

Verified source: `79068059513052a09f0d338f3507f9482f7b03b7`. Windows39189832242, safety/browser39189832249 and security39189832236 completed successfully. Installer evidence artifact12159677711 expires 2026-11-18T02:42:38Z; standalone artifact12160231173 expires 2026-11-18T02:37:43Z.

This checkpoint includes typed activity-purpose acceptance, original-lease completion, exact nanosecond original-order snapshot ordering and every earlier safeguard. It excludes v0.167.0 through v0.169.0 receipt and consumer checks, which require their own exact-source native checks. This older binary may refuse new v3 pacing rows; preserve private backups and review version compatibility. Automated disposable installer/browser acceptance does not close ordinary-owner profile/ACL, native-window, actual broker, sustained-market or release gates. Keep trading halted during upgrade review and preserve private data/backups.


## Previous verified installer checkpoint — v0.166 (2026-10-19 UTC)

[Download the Windows installer artifact](https://github.com/S4-cyber/Nexus-Operative/actions/runs/39182505029/artifacts/12156813547) (ZIP containing the setup EXE; expires 2026-10-26T01:11:27Z). The [distribution bundle](https://github.com/S4-cyber/Nexus-Operative/actions/runs/39182505029/artifacts/12157391527) expires 2026-11-18T01:11:23Z.

Verified source: `732cd7db2aad56ec38576f675bcd660a7caf0736`. Windows39182505029, safety/browser39182504957 and security39182504988 completed successfully. This binary excludes the v0.166.1 through v0.166.3 changes.


## Previous verified installer checkpoint — v0.165.3 (2026-10-19 UTC)

[Download the Windows installer artifact](https://github.com/S4-cyber/Nexus-Operative/actions/runs/39180194396/artifacts/12156108702) (ZIP containing the setup EXE; expires 2026-10-26T00:38:34Z). The [distribution bundle](https://github.com/S4-cyber/Nexus-Operative/actions/runs/39180194396/artifacts/12156173370) includes source-bound checksums, standalone EXE and offline evidence; expires 2026-11-18T00:38:30Z. GitHub may require sign-in to download.

Verified source: `3036e83d15fffa2d09ce973d5f0be0e7450cfad9`. Windows39180194396, safety/browser39180194482 and security39180194394 completed successfully. Exact-source artifact metadata is unexpired and matches that commit. Installer evidence artifact12156272764 expires 2026-11-18T00:38:33Z; standalone artifact12156063336 expires 2026-11-18T00:33:59Z.

This checkpoint includes the shared path safeguards, retained admission samples, supplied projection precision refusal and scoped Windows denial-harness fix through v0.165.3. It excludes v0.166 exact snapshot ordering and the v0.166.1 PORTAL contract correction. Automated disposable installer/browser acceptance does not close ordinary-owner profile/ACL, native-window, actual broker, sustained-market or release gates. Keep trading halted during upgrade review and preserve private data/backups.


## Previous verified installer checkpoint — v0.164 (CI completed 2026-10-19 UTC)

[Download the Windows installer artifact](https://github.com/S4-cyber/Nexus-Operative/actions/runs/39177466868/artifacts/12155865656) (ZIP containing the setup EXE; artifact expires 2026-10-26T00:05:42Z). The longer-retained [distribution bundle](https://github.com/S4-cyber/Nexus-Operative/actions/runs/39177466868/artifacts/12155481695) includes the standalone EXE, source-bound checksum manifest and offline report; expires 2026-11-18T00:05:37Z. GitHub may require sign-in to download Actions artifacts.

Verified source: `458f2a212b2246c1991d172e2915ecf6564d86c5`. Windows run39177466868, safety/browser run39177466863 and security run39177466881 completed successfully. The Windows workflow passed standalone private-tool checks, EXE startup, installer creation, installed/reinstalled execution, preserved-data uninstall and distribution evidence/checksums. Installer acceptance evidence artifact12155516670 expires 2026-11-18T00:05:41Z; standalone artifact12155193315 expires 2026-11-18T00:01:00Z. Artifact metadata matches this exact source commit and is not expired at this check.

This checkpoint includes eight paper tools, encrypted full-chain quote evidence, the related-path quote-capture fix and declared read-purpose sequences. It does not include v0.165 admission samples, v0.165.1 precision fixes or v0.165.2 shared path preflight. It is available for desktop/install testing; newer diagnostic changes require their own exact-source native acceptance. Keep trading halted during upgrade review and preserve private data/backups. Automated disposable Windows/browser acceptance does not close ordinary-user profile/ACL, native-window, actual broker, sustained-market or production release gates.



## Previous verified installer checkpoint — v0.160 (2026-10-18)

[Download the Windows installer artifact](https://github.com/S4-cyber/Nexus-Operative/actions/runs/39174322289/artifacts/12154332632) (ZIP containing the setup EXE; artifact expires2026-10-25T23:18:00Z). The longer-retained [distribution bundle](https://github.com/S4-cyber/Nexus-Operative/actions/runs/39174322289/artifacts/12154745518) also includes the standalone EXE, source-bound checksum manifest and offline report; expires2026-11-17T23:17:56Z. GitHub may require your sign-in to download Actions artifacts.

Verified source: `26c8cdd36f91a4e467f1caa09e21c7b775655011`. Windows build39174322289, safety/browser39174322293 and security39174322314 all completed successfully. The Windows job passed standalone private-tool checks, EXE startup, installer creation, installed/reinstalled execution, preserved-data uninstall and distribution evidence/checksums. This is disposable automated acceptance, not an ordinary-owner-profile/ACL, native-window, actual broker or production signoff.

This checkpoint supports the six paper tools through v0.160. New quote-capture requires v0.162+; encrypted full-chain quote-evidence requires v0.163+. Source development and the newest unverified installer must not be presented as this tested checkpoint. Keep installed trading halted while reviewing upgrades and preserve private data/backups.

The `Windows simulated-research build` workflow builds a standalone EXE and Inno installer. The `NexusOperative-Windows-Distribution` artifact contains both plus `artifact-manifest.json`: source commit, development version, byte lengths and SHA256 checksums. Verify the extracted distribution in the source Python environment:

```powershell
python -m nexus.artifact_manifest verify artifact-manifest.json .
```

This checks file integrity against that manifest. It is not code signing, a malware assessment, independent source authentication or release authorization. Keep the manifest and source commit in the review record; downloading an altered manifest with altered binaries defeats this check.

## Automated coverage

CI uses a disposable install directory and explicit disposable data directory. It checks silent installation, installed backend version, bundled PORTAL, default paused/stopped state, no broker/live authority, a durable emergency halt, same-version reinstall, recovery of that halt, and silent uninstall. It compares the data journal before/after reinstall and uninstall and preserves a separate sentinel. It attempts descendant cleanup between launches, but successful root waits do not prove process-tree containment; exact result evidence therefore keeps containment unverified. Installer logs, startup logs and result JSON are uploaded as `NexusOperative-Installer-Smoke-Evidence`, including available logs on failure.

This is a Windows CI runner test using browser mode and a data-path override. It does not verify the native WebView window, default user data location, cross-version migrations, ordinary-user installer interaction or every clean-machine configuration. Passing status must come from the workflow for the exact source commit; source-process Linux smoke results do not establish installed Windows behavior.

## Manual acceptance still required before 1.0

Record machine/Windows version, account privileges, exact artifact digest/source commit, test time, steps, expected/actual results and reviewer for each case:

| Case | Required evidence |
| --- | --- |
| Fresh ordinary-user install | Default per-user install succeeds without elevation; shortcuts launch native PORTAL; application version matches manifest. |
| Data location and permissions | Default data lives outside the install directory, remains writable by the intended user, and is not bundled with artifacts. |
| Cross-version upgrade | On a backup copy of a prior supported version's paper data, upgrade retains IDs, priced fills, accounting, policy evidence and halt; reconciliation passes and forward work remains stopped. |
| Halt/process interruption | Halt survives full process termination and restart; duplicate delivery does not duplicate fills; reconciliation errors block operation. |
| Uninstall/reinstall | Uninstall removes executables/shortcuts, preserves user data, and reinstall recovers that data without resuming forward work. |
| Recovery from backup | With application closed, restore a complete data-directory copy, check journal/ledger and quote evidence; retain original backup unchanged. |
| Native window dependencies | Test available/missing WebView2 behavior and browser fallback; verify visible PORTAL and controls. |

Do not run destructive acceptance steps on the only copy of user data. Do not infer successful migration from a same-version reinstall. M1 stays partial until the missing acceptance evidence is recorded and reviewed. See FORWARD_RUNBOOK.md for paper-session evidence and ROADMAP.md for the full release gates.

Offline backup and new-directory restore commands are documented in FORWARD_RUNBOOK.md (`python -m nexus.recovery_bundle`). They require Nexus to be closed and do not select a runtime data path automatically.

Both v0.62 Windows workflows passed for commit `35239e562c72078a0d7ea32e240518c35a57e247`, including installed startup, same-version reinstall, halt recovery, data-preserving uninstall and checksum generation. This closes that automated component; manual native-window/default-path and cross-version acceptance remains open.

## Restored data through the installed EXE

The installer workflow now creates a disposable linked paper fixture with injected BUY/SELL quotes, a halted/archived account and retained session evidence. It makes a verified offline backup, restores to a new directory and launches the installed executable against that copy. The smoke reads the installed API to compare exact account and archived order fingerprints, quote-chain head/count, policy fingerprint, modeled BUY/SELL counts and stopped/halted state. It verifies the retained backup again afterward. Fixture baseline, process logs and recovery results are included with installer evidence.

`python tools/packaged_recovery_smoke.py --exe <installed-exe> --version <expected-version> --evidence <new-evidence-folder>` runs this same disposable exercise. It uses source Python to create and verify the fixture, and the selected executable to serve restored data. Only CI results for the exact commit establish Windows packaged behavior. A source launcher can exercise the HTTP harness locally but cannot establish PyInstaller/installer correctness. This remains same-source recovery, not cross-version migration, native-window or real-feed acceptance.

## Pinned prior-version data recovery

Windows CI additionally checks out reviewed v0.340.252 commit `5660ec19d66af6401d3bd4e6c271b6e8dc2bf461` into a separate source directory. This fixture predates the target while retaining the terminal-clock evidence required by current fail-closed recovery review. A child Python process uses that source to create its own linked/archived paper fixture. The helper verifies the checkout's exact HEAD and rejects tracked changes. It records prior version and source commit in the baseline, backs up/restores a copy, then checks it through the new installed EXE's API using the same exact account/order/quote/policy comparisons. The original backup is reverified. Results live under the installer evidence artifact's `cross-version` directory.

This checks migration of one pinned prior source's generated data. It does not install the old Windows version or test replacing an old installation, default paths, native-window behavior or every historical schema. It uses current installed Python dependencies for fixture creation, not a reconstruction of the old runtime environment. Those broader acceptance cases remain open. Passing evidence must be from the new workflow's exact commit.

The source helper accepts `--fixture-source <reviewed-checkout>` and `--fixture-commit <exact-sha>` together. The fixture version must precede the target. Use reviewed local source only; this option executes its fixture code in a child process with a disposable data directory. No broker or public feed is used.

Push builds now check out and assert the triggering commit SHA rather than the moving branch tip. For older queued workflows, consult the distribution manifest source commit before attributing a packaged result to the workflow event commit.

Exact-source component evidence: [v0.70 Windows run](https://github.com/S4-cyber/Nexus-Operative/actions/runs/38995983189) for commit `8fa247aa2236fa97bf440dfc93a8e9d40cc43d21` passed triggering-SHA binding, installed application/reinstall/uninstall (including same-source and pinned v0.64 data recovery), distribution checksum creation and distribution upload. At this review the remaining evidence upload/job cleanup was still running. This closes those automated components for that source; it does not establish manual native-window, default-path or prior-installer replacement acceptance.

## Default Windows data-layout smoke

The installed smoke can now omit `NEXUS_PORTABLE_DATA` and use a disposable child-only `LOCALAPPDATA` root. CI launches the installed EXE twice in this mode, requires it to create `NexusOperative/storage/order_lifecycle.sqlite3`, checks halt recovery on restart, and confirms uninstall preserves that journal. It rejects accidental storage under the installation directory. Inherited audit/reserve/strategy-memory path overrides are removed from smoke child environments so the test cannot write to unrelated data paths.

Use `python tools/installed_smoke.py --exe <installed-exe> --default-data-root <disposable-appdata-root> --version <version> --output <report.json>` on Windows. This mode tests the frozen Windows path-selection rule using an isolated AppData root; it does not replace ordinary-user ACL, actual profile, native-window or clean-machine acceptance. Test output records which layout was used. The existing `--data` option continues to test explicit portable paths, and the two options are mutually exclusive.

Default-layout automated evidence: both workflows for commit `ad59507feafec4db2489fd05bc3f91cd9ee4c9a2` completed successfully, including child-only default AppData layout, restart halt recovery and uninstall preservation. Ordinary-user profile/ACL, native-window and clean-machine prior-installer replacement acceptance remain open.

## v0.174.1 provider-result manifest identity portability

Exact v0.172.5 security run 39283670255, Windows run 39283670294 and safety/browser/evidence run 39283670478 passed. Exact v0.174.0 security 39286221444 and safety/browser/evidence 39286221429 also passed. Its Windows run 39286221494 deterministically failed eleven provider-result manifest cases after 3,348 passes and 19 skips, before packaging: Windows path and descriptor stat calls can expose different `ctime` representations immediately after a file rewrite, so the reader rejected the manifest before the intended consistency/path-alias assertions.

v0.174.1 uses `os.path.samestat` for platform file identity, binds the initial and final path samples by identity and size to the opened descriptor, and requires descriptor size/mtime stability through the read. Regular-file, single-link, bounded-size, no-follow where available, exact read length and the second full manifest read remain. A regression injects path/descriptor `ctime` disagreement for the same file. Only a green exact-source Windows run can accept this repair; local Linux tests cannot establish installed EXE/installer behavior, ordinary-user profile/ACL, native rendering or clean-machine acceptance.

Local source validation passed 3,379 tests plus the 228-test focused release set and all sixteen saved-evidence profiles. That evidence has `native_windows_acceptance: false`; it is not an installed Windows result. Exact-source v0.174.1 packaging and installed smoke remain the next acceptance gate.

## v0.174.2 pacing-gate diagnostics and regression budget

Exact v0.174.1 Windows run 39292524827 reached 3,359 passes and 19 skips but failed one aggregate typed-read release invariant; all packaging and installed-smoke steps were skipped. Security 39292524872 passed. Browser/help and release-evidence jobs in 39292524821 passed, while the independent full regression exhausted its 25-minute limit. Exact-source failed-job reruns were requested and remain diagnostic only.

The release validator now maps each fixed typed-read boolean to a fixed content-free failure code, preserving the complete invariant set and suppressing all values/private evidence. The full-regression job gets a 35-minute independent budget; the other separately bounded jobs are unchanged. Exact-source v0.174.2 must pass regression, packaging and installed smoke before this component is accepted. Ordinary-user profile/ACL, clean-machine, provider and market acceptance remain independent.

Local v0.174.2 validation passed 3,379 Python tests, the 232-test focused set, all sixteen source-fingerprinted profiles, saved-evidence verification, fourteen Node controller smokes, Portal syntax, compileall, dependency and roadmap checks. The report matches 345 source files / `8c0fc047d966530bdf2270e36b340a806755534dbdd31a1ded6109a45d6b9e50` and has SHA256 `c6a1be0a4e5986af9ba5ddf1dd8b860a485ac0374a52515d0c81c6b31b7cea00`. The 478-path proposed snapshot passed public-artifact audit. This remains non-Windows evidence with `native_windows_acceptance: false`.


## v0.135 packaged setup and saved-choice acceptance

The installed-process smoke tool now offers explicit disposable `--setup-check first-run` and `--setup-check saved` profiles. First-run requires absent settings/accounting before launching, checks the native API’s $10,000/50-35-15/Terrestrial-only preset and every checkbox purpose, deliberately saves a $2,500 virtual budget and turns Terrestrial OFF, then confirms reload without any engine/order/provider start. Saved mode is read-only for configuration and verifies those exact fixture choices on the next process. Keep these fixed test modes restricted to separate disposable data directories, never retained recovery fixtures or personal data. Existing production UI and execution policy are unchanged.

Windows installer smoke now runs these profiles for both the explicit portable directory and default LOCALAPPDATA layout. It checks the settings database SHA-256 before/after same-version reinstall and before/after uninstall, in addition to existing order-journal/sentinel preservation. Record booleans only after the underlying assertions pass. Prior-version data recovery, native-window rendering, clean ordinary-user ACL/profile and full cross-version installer acceptance remain independent. A local source-process shim passing these checks is not evidence that the Windows EXE or PowerShell installer treatment ran here. Negative tests reject wrong budgets/tiers, empty or missing-purpose checklists, automatic start, promoted funds and reselection of an OFF switch; saved mode must perform no PUT.

Verified preceding checkpoint: v0.134 exact source84542b862aae5c840d46d4fd2d5c336b091ee61e passed Windows39141177457, safety/browser39141177351 and security39141177346. Installer12142365471 expires2026-10-25T15:44:30Z: https://github.com/S4-cyber/Nexus-Operative/actions/runs/39141177457/artifacts/12142365471 . Extract the downloaded ZIP and run NexusOperative-Setup-0.134.0.exe. Distribution12141991743 expires2026-11-17T15:44:27Z. This checkpoint predates the0.135 smoke extensions. All actual broker, sustained-market, funds, live, cloud, independent review and owner1.0 gates remain open.

## Denied-origin loopback close behavior

Exact v0.163.1 Windows build39176820299 passed, while safety/browser39176820200 reached 2,712 passing tests and failed one real-loopback test when Windows raised `WinError10054` after the server had already returned a403/no-store foreign-origin denial. Exact v0.164 safety39177466863 later passed the same test. v0.165.3 scopes reset tolerance to draining the unused response body after that precise pre-credential denial; success and every credential-bearing or other response still require a complete body. Exact-source Windows/safety CI must pass before this harness correction is accepted. This is CI portability, not native-profile, provider or release acceptance.
## v0.175.0 candidate status

Exact v0.174.2 commit `69631229444cd141889c25508affadcaea6746c6` passed Windows run 39301830393, safety/browser/evidence run 39301830361 and public-security run 39301830418. The Windows job passed regression, Portal syntax, standalone packaging, private paper-tool smoke, EXE startup, installer creation, install/reinstall/default-layout/cross-version recovery, data-preserving uninstall and artifact/checksum steps.

v0.175.0 adds retained local request-event binding to private execution-quality review. Local source validation passed 3,386 Python tests, the 185-test focused set, sixteen source-fingerprinted offline profiles, saved-evidence verification, fourteen Node controllers, Portal syntax, compile/dependency and roadmap checks. This local evidence has `native_windows_acceptance: false`; exact-source v0.175.0 Windows packaging, installed tool smoke, rendered-browser/safety and security workflows remain required. It does not establish ordinary-user profile/ACL, native-window, actual provider/account, sustained-market, funding/live/cloud or release acceptance.

## v0.175.1 candidate status

Exact v0.175.0 security run 39311553891 and all three safety/browser/evidence jobs in run 39311553832 passed. Windows run 39311553897 reached 3,365 passes and 19 skips but failed one emergency race assertion and one 35-second aggregate child timeout, so Portal syntax, standalone EXE, installer and installed-smoke steps were skipped. This is not a native packaging pass.

v0.175.1 allows only the two exact fail-closed decision/reason pairs possible at the independent cut-latch/stopped-runner boundary, while retaining every durable no-fill and reconciliation assertion. It expands only the full loopback-plus-tool child process budget to 120 seconds; individual operations and evidence checks remain bounded and unchanged. Exact-source v0.175.1 Windows CI must pass regression, packaging, private tool smoke, startup, install/reinstall/default-layout/cross-version recovery and data-preserving uninstall before this candidate gains automated native evidence.

Local v0.175.1 source validation passed 3,386 tests plus the 124-test focused set and all sixteen source-fingerprinted profiles. This has `native_windows_acceptance: false` and cannot replace the required exact-source Windows run.

## v0.176.0 candidate status

Exact v0.175.1 commit `fd42efa0ee296a1cc9f0abfa0f1b9e6eba5133b6` passed security run 39315209592, all three safety/browser/evidence jobs in run 39315209583 and Windows run 39315209635. The Windows run passed regression, Portal syntax, standalone packaging, private tool smoke, startup, installer creation, install/reinstall/default-layout and pinned recovery checks, data-preserving uninstall, checksums and evidence uploads.

v0.176.0 changes the read-only Paper Trial Readiness DTO and existing Portal rendering to include session and durable order-command/ID capacity. Its conservative full-window bound is not an expected trade count or permission. Exact-source v0.176.0 Windows packaging/installed smoke, rendered-browser/help, release-evidence and security workflows remain mandatory; ordinary-user profile/ACL, clean native window, sustained real feeds, physical long-run offload and actual broker-paper acceptance remain separate.

Local v0.176.0 validation passed 3,387 tests, the 89-test focused set, all sixteen source-fingerprinted profiles, saved-evidence verification, fourteen Node controllers, Portal syntax, compileall and dependency consistency. This is Linux/local evidence with `native_windows_acceptance: false`; it cannot replace the exact-source Windows run.

## v0.177.0 candidate status

Exact v0.176.0 commit `6f6eeaa44439d49e697597397c3678b409f1a974` passed public-security run 39327666704, all three safety/browser/evidence jobs in run 39327666689 and Windows/installer run 39327666522. That Windows job covered the prior standalone/installed tool catalogue and recovery contract.

v0.177.0 adds `--paper-tool order-offload create|verify`. The common packaging smoke now builds a disposable stopped, flat, reconciled and logically archived order/portfolio pair, invokes create and verify through the source/standalone/installed command prefix, requires full replay/hash/integrity agreement and verifies that source history remains unchanged with no capacity or authority claim. Exact-source v0.177.0 must pass native regression, Portal syntax, standalone packaging, ten-tool private smoke, startup, installer creation, install/reinstall/default-layout/pinned recovery, data-preserving uninstall, checksums and evidence upload before this installed path is accepted.

Local source success cannot establish private-volume ACLs, ordinary-user profile behavior, atomic publication under native faults, multi-epoch compaction/rotation or long-run storage acceptance. No Portal control, provider/account access, order route, funding/live/cloud operation or release authority is added.

Local v0.177.0 validation passed 3,398 tests, the 125-test focused set, all sixteen source-fingerprinted profiles, saved-evidence verification, fourteen Node controllers, Portal syntax, compileall, dependency consistency and roadmap equality. This evidence has `native_windows_acceptance: false`; the exact-source Windows workflow remains the acceptance gate for the packaged command.

## v0.177.2 candidate status

Exact v0.177.1 public-security run 39385781709 and safety/browser/evidence run 39385781778 passed. Windows run 39385781816 reached 3,379 passes and 19 skips, then failed `test_concurrent_instances_never_over_admit` before packaging: 30 simultaneous budget clients produced 8 durable admissions rather than consuming all 12 available slots. The safety bound held, but writer lock timeout failures caused conservative under-admission.

v0.177.2 retries only SQLite BUSY/LOCKED outcomes for a bounded 30-second monotonic window, closing each attempt. Continued contention remains fail closed under a fixed code, while exhaustion and all non-lock failures are never retried. The native contract now distinguishes the 12 expected successes from 18 exact quota denials. No UI, request cap, provider connection, account, execution or release authority changed. Exact-source Windows regression and the complete packaging/installer lifecycle remain mandatory.

Exact v0.177.2 subsequently passed public-security run 39393111840, all three safety/browser/evidence jobs in run 39393111890 and Windows packaging/installer run 39393111795.

## v0.178.1 candidate status

Exact v0.178.0 security run 39401619194 and every safety/browser/evidence job in run 39401619134 passed. Windows run 39401619265 reached 3,386 passes and 19 skips but stopped in `Install and test` with `RELEASE_TRIAL_TYPED_READ_OPERATIONS_ENVELOPE`; no EXE or installer acceptance can be claimed from that run. The same exact-source typed fixture passed in the separately budgeted regression and release-evidence jobs.

v0.178.1 checks the fixed typed-reader source envelope first, all 25 allowlisted invariants second, and the derived summary last. An intermittent false invariant now produces its precise fixed diagnostic without private values or paths. No retry, acceptance relaxation, runtime change, UI change, authority or broker access was added. Exact-source Windows regression, EXE/startup, installed command smoke, install/reinstall/uninstall and retained evidence are required.

Local validation passed 3,407 tests, the 189-test focused set, all sixteen source-bound profiles and saved-evidence verification. This is not a native Windows pass; exact-source workflow execution remains required.

## v0.178.0 candidate status

The installed `order-offload rotation-plan` command now verifies that a private offline copy still exactly matches the explicitly application-closed live order journal and linked portfolio, then rechecks both sides. The Windows source/standalone/installed operator smoke invokes it after create and verify, bringing the cross-platform command-prefix count to 21 plus the native read-only-journal emergency fault.

The new command writes nothing and cannot compact, delete, reclaim capacity, resume, contact a provider or grant authority. Exact-source Windows regression, EXE/startup, installed command, installer lifecycle and retained evidence are required before this candidate is accepted. Ordinary-user private-volume/profile/ACL and capacity-reclaiming multi-epoch recovery remain separate open gates.

## v0.177.1 candidate status

Exact v0.177.0 security run 39335584198 and the browser-help job in safety run 39335584233 passed, but that run's release-evidence job failed in the operations child. The offload integrity pass used SQLite connection context managers, which finalize transactions but do not close connections. Linux permitted the staged files to be moved and removed with those handles open; Windows correctly retained file locks. v0.177.1 explicitly closes both read-only integrity handles before replay, publication and cleanup, and adds a platform-neutral regression that blocks rename while any tracked integrity handle remains open.

No order, portfolio, permission, risk, UI, provider, account, funding, live, cloud or release behavior changes. Exact-source v0.177.1 regression, release evidence, standalone/installed command smoke, packaging, install/reinstall/uninstall and security remain mandatory.

Local v0.177.1 validation passed 3,399 tests, the 152-test focused set and all sixteen source-fingerprinted profiles. A direct descriptor audit found zero leaked offload handles, but this Linux result is not native Windows acceptance; the exact-source workflows remain mandatory.
