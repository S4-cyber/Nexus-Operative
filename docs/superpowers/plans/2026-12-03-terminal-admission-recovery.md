# Terminal Admission Recovery Ordering Plan

1. Add failing active-recovery tests for exact-before, equality, equivalent
   timezone offsets, after, and legacy untimed evidence. Assert rejection leaves
   both journals and the review latch unchanged.
2. Implement a shared exact timestamp/admission predicate and enforce it in the
   locked active-recovery proof.
3. Add failing historical-review coverage and enforce the same predicate when
   classifying retained recoveries. Extend aggregate-only fixture evidence and
   strict schemas/matrices.
4. Run focused tests, the full regression suite, required release profiles,
   saved-evidence verification, version/roadmap consistency, packaging checks,
   and secret scanning.
5. Bump all synchronized public versions to 0.340.456, record the bounded M8
   progress without changing the 38%/0-of-9 acceptance baseline, commit on the
   isolated branch, independently review, verify the expected remote head, and
   publish with a lease only if hosted state remains compatible.
