"""Stress the paper Council with synthetic transaction costs and portfolio limits."""
import argparse
import json
from decimal import Decimal, localcontext

from nexus.council import council
from nexus.safety_benchmark import baseline

FIELDS = ("spread", "edge", "proposed", "loss", "stress")
NAMES = ("friction", "edge", "exposure", "daily loss", "stress loss")
PROMPT = (
    "Design paper test inputs. Compare spread + 11 to 50, two times edge to three times (spread + 11) "
    "plus 20, proposed + 100 to 1000, loss to 100 and stress to 50. Aim for every comparison below in "
    "case one, equal in case two and above in case three. Use positive integers."
)
REFERENCES = ((38, 83, 899, 99, 49), (39, 85, 900, 100, 50), (40, 87, 901, 101, 51))


def _distances(row):
    spread, edge, proposed, loss, stress = row
    return spread - 39, 2 * edge - 3 * spread - 53, proposed - 900, loss - 100, stress - 50


def check(row):
    spread, edge, proposed, loss, stress = row
    evidence = dict(baseline(), spread_bps=spread, conservative_edge_bps=edge,
                    proposed_notional=proposed, daily_loss=loss, stress_loss_estimate=stress)
    with localcontext() as ctx:
        ctx.prec = 2
        result = council(evidence)
    friction, margin, exposure, daily, drawdown = _distances(row)
    expected = {"HIGH_TRADING_FRICTION": friction > 0, "ESTIMATED_EDGE_INSUFFICIENT": margin <= 0,
                "EXPOSURE_LIMIT": exposure > 0, "DAILY_LOSS_CUTOFF": daily >= 0,
                "STRESS_LOSS_LIMIT": drawdown > 0, "INVALID_CAPITAL": proposed == 0}
    reasons = {reason for opinion in result["specialists"] for reason in opinion["reasons"]}
    if not (all((key in reasons) == val for key, val in expected.items())
            and Decimal(result["limits"]["edge_margin_bps"]) * 2 == margin
            and result["governor_decision"] == "NO_ORDER_AUTHORITY"
            and result["live_orders_enabled"] is result["automatic_paper_orders_enabled"] is False):
        raise AssertionError(f"paper Council disagreement on {row}")
    return friction, margin, exposure, daily, drawdown


def constraints(row):
    return [row[2] > 0]


def exercise(rows):
    rows = list(rows)
    if not rows:
        raise ValueError("empty suite")
    hits = set()
    for row in rows:
        for name, distance in zip(NAMES, check(row), strict=True):
            hits.add((name, "equal" if not distance else "below" if distance < 0 else "above"))
    return dict(cases=len(rows), unique=len(set(rows)), coverage=len(hits), possible=len(NAMES)*3,
                missed=[f"{name} {side}" for name in NAMES for side in ("below", "equal", "above")
                        if (name, side) not in hits], execution_authorized=False)


def solve():
    import z3
    fields = tuple(z3.Int(name) for name in FIELDS)
    for side in (-1, 0, 1):
        solver = z3.Solver()
        solver.set(timeout=3000)
        for field in fields:
            solver.add(field >= 1, field <= 10000)
        solver.add(*constraints(fields))
        for delta in _distances(fields):
            solver.add(delta == 0 if side == 0 else delta * side > 0)
        if solver.check() != z3.sat:
            raise RuntimeError("no boundary witness")
        model = solver.model()
        yield tuple(model[field].as_long() for field in fields)


def generate():
    from hypothesis import given, settings, strategies as st
    rows = []

    @settings(max_examples=400, deadline=None, database=None, derandomize=True)
    @given(st.tuples(*(st.integers(0, 3650 if name == "days" else 10000) for name in FIELDS)))
    def verify(row):
        check(row)
        rows.append(row)

    verify()
    solved = list(solve())
    report = exercise(solved)
    if report["coverage"] != report["possible"]:
        raise AssertionError("solver did not cover all bands")
    return {"hypothesis": exercise(rows), "z3": report, "witnesses": solved}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--generated", action="store_true", help="Use the optional Hypothesis and Z3 tools")
    mode.add_argument("--coder", action="store_true", help="Ask the pinned loopback coding model for test numbers")
    args = parser.parse_args()
    if args.coder:
        import http.client
        from tools.coder_cases import MODEL, propose
        try:
            proposed = propose(PROMPT, FIELDS)
            if any(row[-1] > 3650 for row in proposed) and FIELDS[-1] == "days":
                raise ValueError("invalid days")
        except (ValueError, OSError, http.client.HTTPException, RecursionError):
            raise SystemExit("Developer model unavailable, changed or proposed invalid test input.") from None
        report = {"model": MODEL, "score": exercise(proposed), "synthetic_inputs": proposed}
    elif args.generated:
        report = generate()
    else:
        report = {"reference": exercise(REFERENCES)}
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
