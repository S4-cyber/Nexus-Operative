# Windows CI Step Coverage Plan

1. Add failing Node cases for omitted exact-source binding, skipped and
   duplicated standalone private-tool smoke, omitted final installer-set
   validation, and validation ordered after upload.
2. Add the three exact workflow step names to the existing ordered Windows
   inventory contract and confirm the focused suite becomes green.
3. Synchronize app, package, installer and read-only roadmap version at
   0.340.457 without changing the 38%/0-of-9 acceptance baseline.
4. Regenerate and independently revalidate all bounded release profiles, then
   run focused Windows/release checks, the complete regression suite, packaging,
   compilation, dependency integrity, deterministic roadmap, diff and secret
   scans.
5. Review the exact tree, recheck the remote parent head, commit atomically, and
   publish a stacked draft through an expected-head lease only if the parent
   remains compatible.
