# Nexus Operative 0.340.545 review stack

M1.4 offline record, 2026-12-28. The Windows build belongs to the merged development revision. Later review work needs its own build and evidence.

## GitHub ancestry and checks

| PR or push | Head | Disposition | CI runs |
| --- | --- | --- | --- |
| [#218](https://github.com/S4-cyber/Nexus-Operative/pull/218) | `bf8363c672a172310caca351ad490171aac17f12` | Closed unmerged | [Regression failure 50599503131](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50599503131), [Security failure 50599503101](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50599503101), [Feedback success 50599503166](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50599503166) |
| [#219](https://github.com/S4-cyber/Nexus-Operative/pull/219) | `c3fa75440d611c084bbaf7724903c00052b6ea29` | Closed unmerged | [Regression failure 50599727806](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50599727806), [Security failure 50599727799](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50599727799), [Feedback success 50599727812](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50599727812) |
| [#220](https://github.com/S4-cyber/Nexus-Operative/pull/220) | `1dfb1b1d3d0d9202c55d4cda0777890db5a02c41` | Merged | [Feedback success 50650325061](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50650325061), [Security success 50650324973](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50650324973), [Regression success 50650324986](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50650324986) |
| [#221](https://github.com/S4-cyber/Nexus-Operative/pull/221) | `d75c6405b15ab113aea8183c20eddf1105226361` | Open at review | [Feedback success 50907464937](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50907464937), [Security success 50907465005](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50907465005), [Regression success 50907464936](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50907464936) |
| Development push | `0603ce07795ddb63906aa0534fa76d13187c0c78` | Package source | [Security success 50733779194](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50733779194), [Windows build success 50733779126](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50733779126), [Regression success 50733779151](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50733779151) |

The [comparison from #217](https://github.com/S4-cyber/Nexus-Operative/compare/45fe2192708a30a234149f47ddf1d109d360a4e8...0603ce07795ddb63906aa0534fa76d13187c0c78) has six commits ahead and zero behind. #218 and #219 share tree `50db7b05813b6f79c1d33b82a894b908b24dd3af`. Neither supplied the distribution.

The merge parents are development `b9e4fab0342d7a896ba43ca8b09106193c7e237d` and the #220 head. The merge and #220 have identical tree `84ede6c4c4c7276da55052a6d4cdb0702b117f0f`. The sole parent of #221 is the merge. Its different tree `7418cf7a61d6d1f513e7dc3b2b3e6f56b16a176f` and the subsequent 1.0 review commits have no build credit from that merge.

## Artifact identities

[Windows run 50733779126](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50733779126) passed eight installer regression jobs and the build job. Both archives name the same merged source commit in GitHub metadata and contain identical distribution binding receipts.

| GitHub artifact | Archive SHA-256 |
| --- | --- |
| [NexusOperative-Windows-Distribution 17412175084](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50733779126/artifacts/17412175084) | `f3676dc39b6a05a435ac3043f4e8514ed622d709d9c203dadf68e0c31058dd1c` |
| [NexusOperative-Installer-Smoke-Evidence 17411432140](https://github.com/S4-cyber/Nexus-Operative/actions/runs/50733779126/artifacts/17411432140) | `c315cc4d975e208d43dfb750ba70f99dd4d6f63b64d7c6effee13794f9640f85` |

## Saved and packaged evidence

Both reports declare 0.340.545 and 16 offline profiles. Compare their 486-file source fingerprint `453d04ae76d7224b376ebff839e888c5299eb1cacb96a8c2c15b07767eaca276` separately from the report hashes. The reports include run-specific measurements.

| Report | SHA-256 of original bytes |
| --- | --- |
| [Saved release trials](https://github.com/S4-cyber/Nexus-Operative/blob/0603ce07795ddb63906aa0534fa76d13187c0c78/validation/release_trials_0_340_545.json) | `1e23cc1e8d1993648ff43984eb6a4a6b381b220dc151388ee45a1aad35e5a239` |
| Packaged release-trial-evidence.json | `f1400d6d0ffff7fb4a045502577bbd9d01a5891acc202872ad6eef0e529e0d5d` |

To recheck, compare GitHub parent and tree IDs, query the listed runs at their exact heads, and hash the downloaded ZIPs before opening them. Match the manifest, envelope and binding receipt to the merge and version. Hash the packaged report against release-evidence-verification.json, then compare both source fingerprints. This record grants no native acceptance, live authority or release approval.
