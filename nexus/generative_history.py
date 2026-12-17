"""Bounded, read-only projection of recent paper-forward decision history.

This module intentionally does not train, promote, or execute a policy.  It
turns the existing 30-row diagnostic cache into a content-free summary that
can support later, independently reviewed research without exposing order
references, arbitrary exception text, credentials, or account data.
"""

from __future__ import annotations

import math
import re
from collections import Counter


_DECISIONS = frozenset({"START", "HOLD", "VETO", "BUY", "SELL", "PAUSED", "STOP"})
_SESSION = re.compile(r"^[a-f0-9]{16}$")
_DIGEST = re.compile(r"^[a-f0-9]{64}$")
_POLICY_ID = "btc_momentum_experiment_v1"
_TIERS = frozenset({"terrestrial", "solar", "universal"})
_MAX_WALL_CLOCK_SECONDS = 253_402_300_799
_LIMITATIONS = (
    "Recent diagnostic-cache counts only; not full-session evidence, an order "
    "ledger, reconciled performance, a training set, a policy promotion, "
    "market realism, profitability evidence, or release acceptance."
)


def _unavailable() -> dict:
    return {
        "mode": "READ_ONLY_RECENT_GENERATIVE_PAPER_HISTORY",
        "available": False,
        "source_scope": "RECENT_FORWARD_DIAGNOSTIC_CACHE_NOT_FULL_SESSION",
        "records_seen": None,
        "records_usable": None,
        "records_review_required": None,
        "decision_counts": None,
        "modeled_fill_evidence_records": None,
        "decisions_without_modeled_fill": None,
        "no_fill_evidence_records": None,
        "sessions_seen": None,
        "policies_seen": None,
        "policy_learning_ready": False,
        "policy_promotion_allowed": False,
        "performance_claim_allowed": False,
        "broker_connected": False,
        "live_orders_enabled": False,
        "release_approved": False,
        "limitations": _LIMITATIONS,
    }


def _digest(value) -> bool:
    return isinstance(value, str) and _DIGEST.fullmatch(value) is not None


def _safe_record(record) -> bool:
    if not isinstance(record, dict):
        return False
    at = record.get("at")
    cycle = record.get("cycle")
    reason = record.get("reason")
    if (
        type(at) not in (int, float)
        or not math.isfinite(at)
        or not 0 <= at < _MAX_WALL_CLOCK_SECONDS
    ):
        return False
    if type(cycle) is not int or cycle < 0:
        return False
    if type(record.get("clock_sample_valid")) is not bool:
        return False
    if not isinstance(record.get("session"), str) or not _SESSION.fullmatch(record["session"]):
        return False
    if record.get("decision") not in _DECISIONS:
        return False
    if not isinstance(reason, str) or not 1 <= len(reason) <= 128:
        return False
    if record.get("product") != "BTC-USD" or record.get("tier") not in _TIERS:
        return False
    if record.get("simulation_only") is not True:
        return False
    policy_id = record.get("policy_id")
    if policy_id != _POLICY_ID:
        return False
    if not _digest(record.get("policy_sha256")):
        return False
    for field in ("quote_evidence_sha256", "modeled_fill_sha256", "no_fill_attempt_sha256"):
        if field in record and record[field] is not None and not _digest(record[field]):
            return False
    if record.get("modeled_fill_sha256") is not None and (
        record["decision"] not in {"BUY", "SELL"}
        or record.get("strategy_validated") is not False
        or record.get("liquidity") != "ASSUMED_QUANTITY_NO_DEPTH"
    ):
        return False
    if record.get("no_fill_attempt_sha256") is not None and (
        record["decision"] != "VETO"
        or record["reason"] != "ORDER_EXPIRED_WITHOUT_FILL"
    ):
        return False
    return True


def summarize_recent_history(history) -> dict:
    """Return a bounded projection without copying arbitrary record content."""

    if not isinstance(history, list) or len(history) > 30:
        return _unavailable()

    counts: Counter[str] = Counter()
    sessions: set[str] = set()
    policies: set[tuple[str, str]] = set()
    usable = review_required = modeled_fills = missing_fill = no_fill = 0

    for record in history:
        if not _safe_record(record):
            review_required += 1
            continue
        usable += 1
        decision = record["decision"]
        counts[decision] += 1
        sessions.add(record["session"])
        policies.add((record["policy_id"], record["policy_sha256"]))
        modeled = _digest(record.get("modeled_fill_sha256"))
        if modeled:
            modeled_fills += 1
        elif decision in {"BUY", "SELL"}:
            missing_fill += 1
        if _digest(record.get("no_fill_attempt_sha256")):
            no_fill += 1

    return {
        "mode": "READ_ONLY_RECENT_GENERATIVE_PAPER_HISTORY",
        "available": True,
        "source_scope": "RECENT_FORWARD_DIAGNOSTIC_CACHE_NOT_FULL_SESSION",
        "records_seen": len(history),
        "records_usable": usable,
        "records_review_required": review_required,
        "decision_counts": dict(sorted(counts.items())),
        "modeled_fill_evidence_records": modeled_fills,
        "decisions_without_modeled_fill": missing_fill,
        "no_fill_evidence_records": no_fill,
        "sessions_seen": len(sessions),
        "policies_seen": len(policies),
        "policy_learning_ready": False,
        "policy_promotion_allowed": False,
        "performance_claim_allowed": False,
        "broker_connected": False,
        "live_orders_enabled": False,
        "release_approved": False,
        "limitations": _LIMITATIONS,
    }
