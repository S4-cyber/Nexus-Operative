# Nexus Operative 1.0 checkpoint

## Last Passed Task

M3.1 admission inventory. Duplicate mutating method and path registrations now fail closed. Verified tier and account requirements, disabled automatic startup and resumption, and no model promotion authority.

## Commit SHA

`8176deda32fffd12e607a0aeffabcc633fd65609` on `review/m3-1-admission-map`, based on [`5eaa00d47c10`](https://github.com/S4-cyber/Nexus-Operative/commit/5eaa00d47c10ef835455f28a2b48abf12ff1bc09).

## Verification

`python -m pytest -q tests/test_authority_inventory.py`

39 passed on Python 3.12.16. One existing Starlette TestClient deprecation warning.

## Next Task

M3.2 is the next offline candidate. Measure durable p50/p95/p99, overflow, command and ID bounds, expiry and emergency reserve under bursts. Recheck the remote head and CI before editing.

## Known Notes

Runtime inventory binds the observed routes. Independent operational and account review remain pending. All milestones remain subject to independent review. No account access, broker calls, funding, live orders or release authorized. No change to acceptance counts or progress estimates.
