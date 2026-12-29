# Nexus Operative 1.0 checkpoint

## Last Passed Task

M4.1 offline journal recovery. A lost commit acknowledgement after partial fill, cancellation or expiry retains the fill on reopen. Duplicate attempts and observations leave the journal unchanged. Expiry does not confirm cancellation.

## Commit SHA

`fc2b47f4e7f47f059044a9ffdbb6291c2004cc42` on `review/m4-1-terminal-replay`, based on M8.2 checkpoint [`b0faafbb20f4`](https://github.com/S4-cyber/Nexus-Operative/commit/b0faafbb20f43941b0759faf876a6330198902be).

## Verification

`python -m pytest -q tests/test_broker_request_journal.py -k "process_death or lost_commit_ack or uncertain_request or partial_pending_cancel or concurrent_repeated_attempt or exact_observation_receipt"`

9 passed, 30 deselected on Python 3.12.16. One existing Starlette TestClient deprecation warning.

## Next Task

M4.2 is the next offline candidate. Review fee, hold and balance conservation with fixture-backed partial fills, reservations, fees, cash and positions. Recheck the remote head and CI before editing.

## Known Notes

M4.1 and M8.2 remain REVIEW_REQUIRED. M8.1 and M8.3–M8.5 require external account evidence or independent review. This checkpoint authorizes no account access, broker calls, funding, live orders or release. No change to acceptance counts or progress estimates.
