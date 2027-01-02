"""Two portable exports are private samples, never broker evidence."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from nexus import paper_observation_review as review
from nexus import portable_paper_observation as portable
from nexus.alpaca_paper_contract import sha
from tools.windows_review import observations as ui

ACCOUNT = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
OTHER = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"


class ExportTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="Private & offline ")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.a, self.b = root / "first.json", root / "second.json"
        self.first = review._fixture_observation(ACCOUNT, "10.1", "1", 1, 2)
        self.last = review._fixture_observation(ACCOUNT, "7", "1.000000000000000001", 3, 4)
        self.write(self.a, self.first)
        self.write(self.b, self.last)
        network = patch("socket.socket.connect", side_effect=AssertionError("Unexpected connection"))
        self.addCleanup(network.stop)
        network.start()

    @staticmethod
    def write(path, value):
        path.write_text(json.dumps(value, indent=2), encoding="utf-8")

    def edit(self, **changes):
        item = {**self.last, **changes}
        item["reported_inventory_sha256"] = sha(item["observed_inventory"])
        scope = {k: item[k] for k in ("account_fields_sha256", "reported_inventory_sha256",
                                     "position_count", "open_order_count", "source")}
        item["observation_sha256"] = sha(dict(profile="nexus.paper-account-observation.v1", **scope,
            read_timing={k: json.loads(v) for k, v in item["read_timing"].items()}))
        item["manifest_sha256"] = sha({k: v for k, v in item.items() if k != "manifest_sha256"})
        self.write(self.b, portable.validate(item))

    def compare(self):
        return ui.compare_files(self.a, self.b, ACCOUNT)

    def test_exact_changes_and_privacy(self):
        before = {p: p.read_bytes() for p in self.a.parent.iterdir()}
        result = self.compare()
        self.assertEqual(result["changes"]["cash"], "-3.1")
        self.assertEqual(result["changes"]["btc_total"], "0.000000000000000001")
        self.assertTrue(result["read_only"])
        for key in review.REVIEW_AUTHORITY_FLAGS:
            self.assertIs(result[key], False)
        rendered = ui.summary(result)
        for word in ("-3.1", "INJECTED_UNATTESTED", "1970-01-01", "Unverified", "open orders"):
            self.assertIn(word, rendered)
        for word in (ACCOUNT, self.a.name, self.b.name, self.last["manifest_sha256"]):
            self.assertNotIn(word, str(result) + rendered)
        self.assertEqual(before, {p: p.read_bytes() for p in self.a.parent.iterdir()})

    def test_unknown_availability_and_holds_survive(self):
        self.edit(checks="REVIEW_REQUIRED", open_order_count=2,
                  observed_inventory=dict(self.last["observed_inventory"], btc_available=None,
                                          btc_unavailable_difference=None))
        result = self.compare()
        self.assertIsNone(result["changes"]["btc_available"])
        self.assertEqual(result["changes"]["cash"], "-3.1")
        text = ui.summary(result)
        for word in ("unknown", "2 open orders", "REVIEW_REQUIRED"):
            self.assertIn(word, text)

    def test_unsupported_inventory_blocks_comparison(self):
        self.edit(checks="REVIEW_REQUIRED", observed_inventory=dict(self.last["observed_inventory"],
            scope_supported=False, btc_total=None, btc_available=None, btc_unavailable_difference=None))
        with self.assertRaises(ValueError):
            self.compare()

    def test_same_mixed_or_wrong_account_is_denied(self):
        for expected in (OTHER, ""):
            with self.assertRaises(ValueError):
                ui.compare_files(self.a, self.b, expected)
        for edit in (dict(account_id=OTHER), dict(source="PAPER_HTTPS_READS")):
            self.edit(**edit)
            with self.assertRaises(ValueError):
                self.compare()
        with self.assertRaises(ValueError):
            ui.compare_files(self.a, self.a, ACCOUNT)

    def test_separation_future_and_exact_timing(self):
        for start, end in ((2, 3), (1.9, 4), (0, 1), (4000000000, 4000000001), (2.0000000001, 3)):
            self.write(self.b, review._fixture_observation(ACCOUNT, "9", "1", start, end))
            with self.assertRaises(ValueError):
                self.compare()
        self.write(self.b, review._fixture_observation(ACCOUNT, "9", "1", 2.000000001, 3))
        self.assertIn("00:00:02.000000001", ui.summary(self.compare()))

    def test_malformed_large_tampered_and_duplicate_input(self):
        raw = self.b.read_bytes()
        for data in (b"{}" + raw, raw + b" "*portable.MAX_BYTES, b'{"checks":null,' + raw[1:],
                     raw.replace(b'"cash": "7"', b'"cash": "9"'), b'{"secret": "never-print"}'):
            self.b.write_bytes(data)
            with self.assertRaises(ValueError) as error:
                self.compare()
            self.assertNotIn("never-print", str(error.exception))

    def test_local_file_boundary(self):
        for bad in (Path("relative.json"), Path("//host/share/input.json"),
                    self.a.parent, self.a.parent / ".." / self.a.parent.name / self.a.name):
            with self.assertRaises(ValueError):
                ui.compare_files(bad, self.b, ACCOUNT)
        if os.name != "nt":
            link = self.a.with_name("redirect.json")
            link.symlink_to(self.a)
            with self.assertRaises(ValueError):
                ui.compare_files(link, self.b, ACCOUNT)
        os.link(self.a, self.a.with_name("copy.json"))
        with self.assertRaises(ValueError):
            self.compare()

    def test_replaced_file_with_identical_content_discards_result(self):
        def replace(*args):
            replacement = self.a.with_name("replacement.json")
            replacement.write_bytes(self.a.read_bytes())
            os.replace(replacement, self.a)
            return original(*args)
        original = review._changes
        with patch.object(review, "_changes", side_effect=replace):
            with self.assertRaises(ValueError):
                self.compare()
