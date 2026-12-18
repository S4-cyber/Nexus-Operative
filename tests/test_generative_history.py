from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from nexus.generative_history import summarize_recent_history


def _event(**overrides):
    event = {
        "at": 1_000.0,
        "clock_sample_valid": True,
        "session": "0123456789abcdef",
        "cycle": 7,
        "quote_evidence_sha256": "a" * 64,
        "decision": "HOLD",
        "reason": "EXPERIMENTAL_ENTRY_THRESHOLD_NOT_MET",
        "product": "BTC-USD",
        "tier": "terrestrial",
        "simulation_only": True,
        "policy_id": "btc_momentum_experiment_v1",
        "policy_sha256": "b" * 64,
    }
    event.update(overrides)
    return event


class GenerativeHistorySummaryTests(unittest.TestCase):
    def test_summary_counts_only_structurally_safe_paper_records(self):
        summary = summarize_recent_history([
        _event(decision="START", cycle=0, quote_evidence_sha256=None),
        _event(decision="HOLD"),
        _event(
            decision="BUY",
            modeled_fill_sha256="c" * 64,
            strategy_validated=False,
            liquidity="ASSUMED_QUANTITY_NO_DEPTH",
            order_id="private-order-reference-must-not-be-returned",
        ),
        ])

        self.assertEqual(summary["mode"], "READ_ONLY_RECENT_GENERATIVE_PAPER_HISTORY")
        self.assertEqual(summary["source_scope"], "RECENT_FORWARD_DIAGNOSTIC_CACHE_NOT_FULL_SESSION")
        self.assertEqual(summary["records_seen"], 3)
        self.assertEqual(summary["records_usable"], 3)
        self.assertEqual(summary["records_review_required"], 0)
        self.assertEqual(summary["decision_counts"], {"BUY": 1, "HOLD": 1, "START": 1})
        self.assertEqual(summary["modeled_fill_evidence_records"], 1)
        self.assertEqual(summary["decisions_without_modeled_fill"], 0)
        self.assertEqual(summary["sessions_seen"], 1)
        self.assertEqual(summary["policies_seen"], 1)
        self.assertNotIn("private-order-reference-must-not-be-returned", repr(summary))


    def test_summary_fails_closed_for_unknown_live_or_malformed_records(self):
        summary = summarize_recent_history([
        _event(decision="MYSTERY"),
        _event(simulation_only=False),
        _event(session="../private"),
        _event(policy_sha256="not-a-digest"),
        "not-a-record",
        ])

        self.assertEqual(summary["records_seen"], 5)
        self.assertEqual(summary["records_usable"], 0)
        self.assertEqual(summary["records_review_required"], 5)
        self.assertEqual(summary["decision_counts"], {})
        self.assertIs(summary["policy_learning_ready"], False)
        self.assertIs(summary["policy_promotion_allowed"], False)
        self.assertIs(summary["broker_connected"], False)
        self.assertIs(summary["live_orders_enabled"], False)


    def test_decision_is_not_presented_as_a_fill_without_fill_evidence(self):
        summary = summarize_recent_history([
        _event(decision="BUY"),
        _event(
            decision="SELL",
            modeled_fill_sha256="d" * 64,
            strategy_validated=False,
            liquidity="ASSUMED_QUANTITY_NO_DEPTH",
        ),
        _event(
            decision="VETO",
            reason="ORDER_EXPIRED_WITHOUT_FILL",
            no_fill_attempt_sha256="e" * 64,
        ),
        ])

        self.assertEqual(summary["decision_counts"], {"BUY": 1, "SELL": 1, "VETO": 1})
        self.assertEqual(summary["modeled_fill_evidence_records"], 1)
        self.assertEqual(summary["decisions_without_modeled_fill"], 1)
        self.assertEqual(summary["no_fill_evidence_records"], 1)
        self.assertIs(summary["performance_claim_allowed"], False)

    def test_fill_digest_requires_modeled_paper_fill_shape(self):
        summary = summarize_recent_history([
            _event(decision="HOLD", modeled_fill_sha256="c" * 64),
            _event(
                decision="BUY",
                modeled_fill_sha256="d" * 64,
                strategy_validated=True,
                liquidity="ASSUMED_QUANTITY_NO_DEPTH",
            ),
            _event(
                decision="SELL",
                modeled_fill_sha256="e" * 64,
                strategy_validated=False,
                liquidity="ASSUMED_QUANTITY_NO_DEPTH",
            ),
        ])

        self.assertEqual(summary["records_seen"], 3)
        self.assertEqual(summary["records_usable"], 1)
        self.assertEqual(summary["records_review_required"], 2)
        self.assertEqual(summary["decision_counts"], {"SELL": 1})
        self.assertEqual(summary["modeled_fill_evidence_records"], 1)

    def test_runtime_policy_clock_and_no_fill_shapes_are_exact(self):
        summary = summarize_recent_history([
            _event(policy_id="another_safe_policy"),
            _event(at=-1.0),
            _event(at=253_402_300_799.0),
            _event(decision="HOLD", no_fill_attempt_sha256="f" * 64),
            _event(
                decision="VETO",
                reason="ORDER_EXPIRED_WITHOUT_FILL",
                no_fill_attempt_sha256="e" * 64,
            ),
        ])

        self.assertEqual(summary["records_seen"], 5)
        self.assertEqual(summary["records_usable"], 1)
        self.assertEqual(summary["records_review_required"], 4)
        self.assertEqual(summary["decision_counts"], {"VETO": 1})
        self.assertEqual(summary["no_fill_evidence_records"], 1)


    def test_non_list_history_is_unavailable_not_empty_success(self):
        summary = summarize_recent_history({"history": []})

        self.assertIs(summary["available"], False)
        self.assertIsNone(summary["records_seen"])
        self.assertIsNone(summary["records_usable"])
        self.assertIsNone(summary["records_review_required"])
        self.assertIsNone(summary["decision_counts"])
        self.assertIs(summary["policy_learning_ready"], False)
        self.assertTrue(summary["limitations"])

    def test_runner_diagnostics_exposes_same_read_only_projection(self):
        from nexus.durable_orders import DurableOrderGateway
        from nexus.paper_forward import PaperForwardRunner

        with TemporaryDirectory(prefix="nexus-generative-diagnostics-") as temporary:
            runner = PaperForwardRunner(
                DurableOrderGateway(Path(temporary) / "orders.sqlite3"),
                fetcher=lambda _product: None,
                clock=lambda: 1_000.0,
            )
            diagnostics = runner.diagnostics()

        self.assertEqual(diagnostics["history"], [])
        self.assertEqual(
            diagnostics["generative_history"]["mode"],
            "READ_ONLY_RECENT_GENERATIVE_PAPER_HISTORY",
        )
        self.assertEqual(diagnostics["generative_history"]["records_seen"], 0)
        self.assertIs(diagnostics["generative_history"]["policy_learning_ready"], False)
        self.assertIs(diagnostics["generative_history"]["policy_promotion_allowed"], False)
        self.assertIs(diagnostics["generative_history"]["live_orders_enabled"], False)


class GenerativeHistoryAppBoundaryTests(unittest.TestCase):
    @staticmethod
    def _safe_status():
        return {
            "mode": "EXPERIMENTAL_PUBLIC_QUOTE_PAPER_FORWARD",
            "enabled": False,
            "cut_requested": False,
            "worker_alive": False,
            "ownership_held": False,
            "product": "BTC-USD",
            "live_orders_enabled": False,
            "broker_connected": False,
            "strategy_validated": False,
            "automatic_restart": False,
            "policy": {
                "paper_only": True,
                "live_authority": False,
                "strategy_validated": False,
            },
        }

    def _call_with_diagnostics(self, diagnostics, status=None):
        import nexus.app as app_module

        returned_status = self._safe_status() if status is None else status
        returned_diagnostics = dict(diagnostics)
        if (
            "generative_history" in returned_diagnostics
            and "storage_capacity" not in returned_diagnostics
        ):
            returned_diagnostics["storage_capacity"] = {}

        class BoundaryRunner:
            @staticmethod
            def status():
                return returned_status

            @staticmethod
            def diagnostics():
                return returned_diagnostics

        original = app_module.paper_forward_runner
        app_module.paper_forward_runner = BoundaryRunner()
        try:
            return app_module.paper_forward_status()
        finally:
            app_module.paper_forward_runner = original

    def test_forward_endpoint_rejects_missing_generative_history_projection(self):
        from fastapi import HTTPException

        with self.assertRaises(HTTPException) as raised:
            self._call_with_diagnostics({"history": []})

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail, "FORWARD_DIAGNOSTICS_UNAVAILABLE")

    def test_forward_endpoint_rejects_authority_bearing_history_projection(self):
        from fastapi import HTTPException

        unsafe_cases = {
            "policy_learning_ready": True,
            "policy_promotion_allowed": True,
            "performance_claim_allowed": True,
            "broker_connected": True,
            "live_orders_enabled": True,
            "release_approved": True,
            "mode": "UNREVIEWED_MODE",
            "source_scope": "UNBOUNDED_SOURCE",
        }
        for field, unsafe_value in unsafe_cases.items():
            with self.subTest(field=field):
                unsafe = summarize_recent_history([])
                unsafe[field] = unsafe_value
                with self.assertRaises(HTTPException) as raised:
                    self._call_with_diagnostics(
                        {"history": [], "generative_history": unsafe}
                    )
                self.assertEqual(raised.exception.status_code, 503)
                self.assertEqual(
                    raised.exception.detail,
                    "FORWARD_DIAGNOSTICS_UNAVAILABLE",
                )

    def test_forward_endpoint_rejects_unreviewed_projection_fields(self):
        from fastapi import HTTPException

        unsafe = summarize_recent_history([])
        unsafe["private_order_id"] = "must-not-cross-the-app-boundary"

        with self.assertRaises(HTTPException) as raised:
            self._call_with_diagnostics(
                {"history": [], "generative_history": unsafe}
            )

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail, "FORWARD_DIAGNOSTICS_UNAVAILABLE")

    def test_forward_endpoint_returns_reviewed_projection_schema(self):
        safe = summarize_recent_history([])

        response = self._call_with_diagnostics(
            {"history": [], "generative_history": safe}
        )

        self.assertIs(response["enabled"], False)
        self.assertEqual(response["generative_history"], safe)
        self.assertEqual(response["generative_history"]["records_seen"], 0)
        self.assertTrue(
            all(
                response["generative_history"][field] is False
                for field in (
                    "policy_learning_ready",
                    "policy_promotion_allowed",
                    "performance_claim_allowed",
                    "broker_connected",
                    "live_orders_enabled",
                    "release_approved",
                )
            )
        )

    def test_forward_endpoint_rejects_projection_history_mismatch(self):
        from fastapi import HTTPException

        inconsistent = summarize_recent_history([])
        inconsistent["records_seen"] = 1

        with self.assertRaises(HTTPException) as raised:
            self._call_with_diagnostics(
                {"history": [], "generative_history": inconsistent}
            )

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail, "FORWARD_DIAGNOSTICS_UNAVAILABLE")

    def test_forward_endpoint_rejects_review_required_history(self):
        from fastapi import HTTPException

        history = [_event(decision="MYSTERY")]
        review_required = summarize_recent_history(history)

        with self.assertRaises(HTTPException) as raised:
            self._call_with_diagnostics(
                {"history": history, "generative_history": review_required}
            )

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail, "FORWARD_DIAGNOSTICS_UNAVAILABLE")

    def test_forward_endpoint_rejects_unreviewed_top_level_diagnostics(self):
        from fastapi import HTTPException

        diagnostics = {
            "history": [],
            "storage_capacity": {},
            "generative_history": summarize_recent_history([]),
            "private_storage_path": "/must/not/cross/the/boundary",
        }

        with self.assertRaises(HTTPException) as raised:
            self._call_with_diagnostics(diagnostics)

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail, "FORWARD_DIAGNOSTICS_UNAVAILABLE")

    def test_forward_endpoint_rejects_authority_bearing_runner_status(self):
        from fastapi import HTTPException

        cases = (
            ("live_orders_enabled", True),
            ("broker_connected", True),
            ("strategy_validated", True),
            ("automatic_restart", True),
        )
        for field, value in cases:
            with self.subTest(field=field):
                unsafe_status = self._safe_status()
                unsafe_status[field] = value
                with self.assertRaises(HTTPException) as raised:
                    self._call_with_diagnostics(
                        {
                            "history": [],
                            "storage_capacity": {},
                            "generative_history": summarize_recent_history([]),
                        },
                        status=unsafe_status,
                    )
                self.assertEqual(raised.exception.status_code, 503)
                self.assertEqual(
                    raised.exception.detail,
                    "FORWARD_DIAGNOSTICS_UNAVAILABLE",
                )

        policy_cases = (
            ("paper_only", False),
            ("live_authority", True),
            ("strategy_validated", True),
        )
        for field, value in policy_cases:
            with self.subTest(policy_field=field):
                unsafe_status = self._safe_status()
                unsafe_status["policy"][field] = value
                with self.assertRaises(HTTPException) as raised:
                    self._call_with_diagnostics(
                        {
                            "history": [],
                            "storage_capacity": {},
                            "generative_history": summarize_recent_history([]),
                        },
                        status=unsafe_status,
                    )
                self.assertEqual(raised.exception.status_code, 503)
                self.assertEqual(
                    raised.exception.detail,
                    "FORWARD_DIAGNOSTICS_UNAVAILABLE",
                )

    def test_forward_endpoint_rejects_malformed_runner_status(self):
        from fastapi import HTTPException

        with self.assertRaises(HTTPException) as raised:
            self._call_with_diagnostics(
                {
                    "history": [],
                    "storage_capacity": {},
                    "generative_history": summarize_recent_history([]),
                },
                status=["not", "a", "mapping"],
            )

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail, "FORWARD_DIAGNOSTICS_UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
