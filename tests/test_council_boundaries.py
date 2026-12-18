from decimal import Decimal, localcontext
import unittest

from nexus.council import council
from nexus.safety_benchmark import baseline


def evaluate(**changes):
    return council(dict(baseline(), **changes))


class CouncilBoundaries(unittest.TestCase):
    def test_exact_exposure_does_not_round_down(self):
        with localcontext() as context:
            context.prec = 2
            for value in ("950.01", "950.0000000000000000000000000001"):
                result = evaluate(current_exposure=value)
                self.assertIn("portfolio_risk", result["vetoes"])
                self.assertFalse(result["live_orders_enabled"])
            self.assertNotIn("portfolio_risk", evaluate(current_exposure=950)["vetoes"])
            self.assertEqual(context.prec, 2)

    def test_integer_samples_and_bounded_arithmetic(self):
        for patch in (dict(out_of_sample_trades="30.5"), dict(history_observations=100.1),
                      dict(equity="1e50000"), dict(estimated_slippage_bps="1e-9999"),
                      dict(out_of_sample_trades=-1)):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                evaluate(**patch)
        self.assertFalse(evaluate(history_observations="100.00", out_of_sample_trades=30)["vetoes"])

    def test_edge_is_strict_and_uses_all_costs(self):
        at = evaluate(conservative_edge_bps=31)
        self.assertIn("execution_quality", at["vetoes"])
        self.assertEqual(Decimal(at["limits"]["edge_floor_bps"]), 31)
        self.assertEqual(Decimal(at["limits"]["edge_margin_bps"]), 0)
        above = evaluate(conservative_edge_bps="31.0001")
        self.assertNotIn("execution_quality", above["vetoes"])
        self.assertEqual(Decimal(above["limits"]["edge_margin_bps"]), Decimal("0.0001"))
        self.assertEqual(above["governor_decision"], "NO_ORDER_AUTHORITY")

    def test_equality_diverges_for_loss_and_stress(self):
        result = evaluate(stress_loss_estimate=50, daily_loss=100, current_exposure=950)
        self.assertEqual(result["specialists"][3]["reasons"], ["DAILY_LOSS_CUTOFF"])
        limits = result["limits"]
        self.assertEqual(Decimal(limits["stress_loss_cap"]), 50)
        self.assertEqual(Decimal(limits["daily_loss_cutoff"]), 100)
        self.assertEqual(Decimal(limits["projected_exposure"]), 1000)
        self.assertEqual(Decimal(limits["exposure_cap"]), 1000)
        self.assertIsNone(evaluate(equity=0)["limits"]["exposure_cap"])
