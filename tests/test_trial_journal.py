"""Closed paper trials checked against real local ledgers and synthetic quotes."""
from contextlib import redirect_stdout
from datetime import datetime, timezone
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
import unittest
from unittest.mock import patch

from nexus import emergency_intent, forward_trial_review as review, trial_readiness
from nexus.durable_orders import DurableOrderGateway
from nexus.forward_ownership import ForwardOwnership
from nexus.paper_forward import PaperForwardRunner
from nexus.tier_permissions import configure
from tools.windows_review import trial


class TrialJournalTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="Nexus paper & review ")
        self.addCleanup(temporary.cleanup)
        self.package = Path(temporary.name).resolve()
        self.data = self.package / "Review data" / "Operative"
        self.data.mkdir(parents=True)
        self.history = self.data / "paper_forward.sqlite3"
        self.journal = self.data / "order_lifecycle.sqlite3"
        self.now = int(time())
        network = patch("socket.socket.connect", side_effect=AssertionError("Unexpected network access"))
        self.addCleanup(network.stop)
        network.start()
        self.seed(self.data)

    def seed(self, data):
        start = self.now - 90
        tick, price = start, 100.0

        def synthetic(product):
            return dict(product=product, provider="coinbase_exchange_public", read_only=True,
                        orders_allowed=False, bid=price, ask=price+.01, last=price, received_at=tick,
                        exchange_time=datetime.fromtimestamp(tick, timezone.utc).isoformat())

        with patch.dict(os.environ, NEXUS_PORTABLE_DATA=str(data)):
            configure("terrestrial", True)
            gateway = DurableOrderGateway(data / self.journal.name)
            runner = PaperForwardRunner(gateway, synthetic, lambda: tick)
            runner.prepare("terrestrial")
            try:
                for n in range(7):
                    tick, price = start + 5*n, 100 + n*.1
                    decision = runner.single_cycle()["decision"]
                self.assertEqual(decision, "BUY")
                configure("terrestrial", False)
                tick, price = start + 35, 102
                self.assertEqual(runner.single_cycle()["decision"], "SELL")
            finally:
                runner.stop("MANUAL_STOP")
            gateway.emergency_halt()
            gateway.archive_terminal("journal_review")

    def files(self):
        return {p.name: p.read_bytes() for p in self.data.iterdir()}

    def compare(self, **kwargs):
        return trial_readiness.build(self.history, hours=1, now=self.now, compare_local_orders=True, **kwargs)

    def test_current_journal_matches_both_sides_with_no_environment_or_snapshot_writes(self):
        before = self.files()
        unrelated = self.package / "other"
        with patch.dict(os.environ, NEXUS_PORTABLE_DATA=str(unrelated)):
            result = self.compare()
        self.assertFalse(unrelated.exists())
        self.assertEqual(before, self.files())
        detail = result["review"]
        self.assertIsNone(detail["reconciliation_bundle_sha256"])
        self.assertEqual(detail["modeled_execution_events_in_window"], 2)
        self.assertEqual(detail["bundle_bound_modeled_execution_events_in_window"], 2)
        self.assertEqual(detail["unreconciled_modeled_execution_events_in_window"], 0)
        self.assertIn("INJECTED_OBSERVATIONS_IN_WINDOW", detail["review_reasons"])
        self.assertFalse(detail["incident_free_coverage_target_met"])
        for item in (result, detail):
            self.assertTrue(item["read_only"])
            for key in review.FLAGS:
                self.assertIs(item[key], False)

    def test_menu_is_explicit_and_never_loads_a_detached_bundle(self):
        (self.data / trial.BUNDLE).write_bytes(b"invalid detached file")
        before = self.files()
        for option, matched in (("1", 0), ("3", 2)):
            output = io.StringIO()
            with patch("builtins.input", side_effect=["CLOSED", "1", option]), redirect_stdout(output):
                status = trial.interactive(self.package, now=self.now)
            self.assertEqual(status, 0, output.getvalue())
            self.assertIn(f"2 modeled, {matched} matched, {2-matched} unmatched", output.getvalue())
            self.assertEqual("Compared with current local paper orders" in output.getvalue(), option == "3")
            self.assertNotIn(str(self.data), output.getvalue())
            self.assertEqual(self.files(), before)

    def test_invalid_modes_and_injected_gateways_are_rejected(self):
        for arguments in ({"order_gateway": DurableOrderGateway(self.journal)},
                          {"reconciliation_bundle": self.data / trial.BUNDLE},
                          {"expected_reconciliation_sha256": "0"*64}):
            with self.assertRaises(ValueError):
                self.compare(**arguments)
        with self.assertRaises(ValueError):
            trial_readiness.build(self.history, hours=1, now=self.now, compare_local_orders=1)

    def test_owner_must_be_idle(self):
        owner = ForwardOwnership(self.data)
        owner.acquire()
        try:
            with self.assertRaises(ValueError):
                self.compare()
        finally:
            owner.release()

    def test_missing_journal_is_never_recreated_or_treated_as_history_only(self):
        self.journal.rename(self.data / "moved")
        before = self.files()
        with self.assertRaises(ValueError):
            self.compare()
        self.assertEqual(before, self.files())

    def test_foreign_journal_cannot_match_by_fill_count(self):
        other = self.package / "second"
        other.mkdir()
        self.seed(other)
        # Equal quantities, times, prices and sides. Only the session identity differs.
        (other / "paper_forward.sqlite3").replace(self.history)
        before = self.files()
        with self.assertRaises(ValueError):
            self.compare()
        self.assertEqual(before, self.files())

    def test_cut_change_after_session_check_denies_credit(self):
        validate = review.forward_trial_reconciliation.validate

        def changed(*args):
            result = validate(*args)
            emergency_intent.persist(self.journal)
            return result

        with patch.object(review.forward_trial_reconciliation, "validate", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "EMERGENCY_CUT"):
                self.compare()

    def test_file_change_after_comparison_discards_the_report(self):
        original = DurableOrderGateway.recovery_report

        def changed(gateway):
            result = original(gateway)
            with self.journal.open("ab") as stream:
                stream.write(b"changed")
            return result

        with patch.object(DurableOrderGateway, "recovery_report", changed):
            with self.assertRaisesRegex(ValueError, "FILE_SET_CHANGED"):
                self.compare()

    def test_too_many_sessions_rejects_before_replaying_any_order(self):
        with patch.object(review, "MAX_JOURNAL_SESSIONS", 0), patch.object(
                DurableOrderGateway, "session_orders_snapshot", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                self.compare()

    def test_out_of_window_orders_do_not_get_credit(self):
        result = trial_readiness.build(self.history, hours=1, now=self.now+4000, compare_local_orders=True)
        self.assertEqual(result["review"]["bundle_bound_modeled_execution_events_in_window"], 0)
        self.assertIn("NO_OBSERVATIONS_IN_WINDOW", result["review"]["review_reasons"])

    def test_only_sell_exactly_on_window_boundary_gets_credit(self):
        before = self.files()
        detail = trial_readiness.build(self.history, hours=1, now=self.now+3545,
                                       compare_local_orders=True)["review"]
        self.assertEqual(detail["modeled_execution_events_in_window"], 1)
        self.assertEqual(detail["bundle_bound_modeled_execution_events_in_window"], 1)
        self.assertEqual(detail["unreconciled_modeled_execution_events_in_window"], 0)
        self.assertIn("INJECTED_OBSERVATIONS_IN_WINDOW", detail["review_reasons"])
        self.assertFalse(detail["incident_free_coverage_target_met"])
        self.assertEqual(before, self.files())
