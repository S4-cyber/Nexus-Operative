"""Offline operator workflow using retained synthetic history, never a broker."""
from contextlib import redirect_stdout
import hashlib
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from forward_trial_fixture import START, rewrite_first_outcome_decision, write_history, write_reconciliation_bundle
from nexus import forward_trial_reconciliation, forward_trial_review, trial_readiness
from nexus.forward_ownership import ForwardOwnership
from tools.windows_review import trial


class PortableTrialTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="Nexus trial & test ")
        self.addCleanup(temporary.cleanup)
        self.package = Path(temporary.name).resolve()
        self.data = self.package / "Review data" / "Operative"
        self.data.mkdir(parents=True, mode=0o700)
        sessions = [([(0, True), (5, True)], forward_trial_review.PUBLIC, "STOPPED")]
        with patch.dict(os.environ, NEXUS_PORTABLE_DATA=str(self.data)):
            self.path = write_history(self.data, sessions, admissions=True)
        rewrite_first_outcome_decision(self.path, "BUY")
        self.bundle = self.data / "trial-reconciliation.json"
        write_reconciliation_bundle(self.path, self.bundle)
        self.pin = hashlib.sha256(self.bundle.read_bytes()).hexdigest()
        owner = ForwardOwnership(self.data)
        owner.acquire()
        owner.release()
        self.before = self.files()

    def files(self):
        return {p.name: p.read_bytes() for p in self.data.iterdir()}

    def prompts(self, *answers):
        stream = io.StringIO()
        with patch("builtins.input", side_effect=answers), redirect_stdout(stream):
            code = trial.interactive(self.package, now=START + 3600)
        self.assertNotIn(str(self.package), stream.getvalue())
        self.assertNotIn("fixture-unreconciled-order", stream.getvalue())
        return code, stream.getvalue()

    def test_exact_pin_binds_buy_and_preserves_coverage_holds_without_writes(self):
        code, output = self.prompts("CLOSED", "1", "2", self.pin.upper())
        self.assertEqual(code, 0)
        self.assertIn("1 modeled, 1 matched, 0 unmatched", output)
        self.assertIn("REQUESTED_WINDOW_SHORTER_THAN_72_HOURS", output)
        self.assertIn("COVERAGE_GAP_EXCEEDS_MAXIMUM", output)
        self.assertIn("No trading or release approval", output)
        self.assertEqual(self.files(), self.before)

    def test_without_selection_present_bundle_is_never_read(self):
        with patch.object(forward_trial_review, "_bundle_bytes", side_effect=AssertionError):
            code, output = self.prompts("CLOSED", "1", "1")
        self.assertEqual(code, 0)
        self.assertIn("1 modeled, 0 matched, 1 unmatched", output)
        self.assertIn("MODELED_EXECUTION_LOCAL_BUNDLE_NOT_BOUND", output)
        self.assertEqual(self.files(), self.before)

    def test_wrong_pin_rejected_before_json_parse_and_no_fallback(self):
        with patch.object(forward_trial_reconciliation, "loads", side_effect=AssertionError):
            code, output = self.prompts("CLOSED", "1", "2", "0"*64)
        self.assertEqual(code, 1)
        self.assertIn("SHA-256", output)
        self.assertNotIn("modeled,", output)
        self.assertEqual(self.files(), self.before)

    def test_active_owner_holds_review_even_with_explicit_pin(self):
        owner = ForwardOwnership(self.data)
        owner.acquire()
        try:
            code, output = self.prompts("CLOSED", "72", "2", self.pin)
            self.assertEqual(code, 1)
            self.assertNotIn("modeled,", output)
            owner.validate()
        finally:
            owner.release()
        self.assertEqual(self.files(), self.before)

    def test_cancel_bad_window_selection_and_blank_pin_never_open_evidence(self):
        with patch.object(trial_readiness, "build", side_effect=AssertionError):
            for args in (("no",), ("CLOSED", "0"), ("CLOSED", "24", "../outside"),
                         ("CLOSED", "72", "2", ""), ("CLOSED", "168", "2", "g"*64)):
                with self.subTest(args=args):
                    self.assertEqual(self.prompts(*args)[0], 1)

    def test_no_history_or_missing_explicit_bundle_cannot_grant_credit(self):
        self.bundle.rename(self.package / self.bundle.name)
        self.assertEqual(self.prompts("CLOSED", "24", "2", self.pin)[0], 1)
        self.data.rename(self.package / "other")
        code, output = self.prompts("CLOSED", "72", "1")
        self.assertEqual(code, 0)
        self.assertIn("No retained paper history", output)
        self.assertFalse(self.data.exists())

    def test_digest_alone_never_changes_ordinary_review(self):
        with self.assertRaises(ValueError):
            trial_readiness.build(self.path, hours=1, now=START+3600,
                                  expected_reconciliation_sha256=self.pin)

    def test_linked_bundle_rejected_even_if_its_bytes_match(self):
        clone = self.data / "other.json"
        self.bundle.rename(clone)
        os.link(clone, self.bundle)
        self.assertEqual(self.prompts("CLOSED", "24", "2", self.pin)[0], 1)
        self.assertEqual(self.bundle.read_bytes(), self.before[self.bundle.name])
