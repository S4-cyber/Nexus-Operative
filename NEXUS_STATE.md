# Nexus Operative 1.0 checkpoint

## Last Passed Task

M4.2 partial-fill conservation. The synthetic two-sided execution fixture retains 954.945 USD and 0.499 BTC after a 0.001 BTC buy fee and a 0.055 USD sell fee. Open and pending-cancel orders still require review. Terminal states grant no spending or routing authority.

## Commit SHA

`7eab10a126a873cd35444d57f2b30ef82b2dd590` on `review/m4-2-fee-conservation`, based on [`cb00aca9d161`](https://github.com/S4-cyber/Nexus-Operative/commit/cb00aca9d1611e2a4e83389eb1a6e99bed11c51c).

## Verification

`python -m pytest -q tests/test_broker_cash_path.py -k "not fixture_cli and not fixture_api"`

27 passed, 2 API/CLI tests deselected on Python 3.12.16. One existing Starlette TestClient deprecation warning.

## Next Task

M4.5 is the next offline candidate. Exercise disagreement and safe recovery with no implicit retry, fund movement or trading authority. Recheck the remote head and CI before editing.

## Known Notes

M4.3 and M4.4 require authorized private broker evidence. M8.1 and M8.3–M8.5 remain external gates. All milestones remain subject to independent review. No account access, broker calls, funding, live orders or release authorized. No change to acceptance counts or progress estimates.
