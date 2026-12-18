import pytest
from fastapi.testclient import TestClient
from nexus.app import app
from nexus.council import council
from nexus.evidence_auditor import audit_evidence
from nexus.research_queue import research_queue
from nexus.safety_benchmark import baseline, CHALLENGES


def plan(**changes):
    evidence = dict(baseline(), **changes)
    return research_queue(council(evidence), audit_evidence(evidence))


def test_paper_api_orders_halt_and_account_before_research():
    evidence = dict(baseline(), emergency_halt=True, account_reconciled=False, spread_bps=99)
    response = TestClient(app).post("/api/paper/council", json=evidence)
    assert response.status_code == 200
    result = response.json()
    assert [row["task"] for row in result["research_queue"]][:2] == ["KEEP_HALTED", "RECONCILE"]
    assert result["consensus"] == "REJECT"
    assert result["live_orders_enabled"] is result["automatic_paper_orders_enabled"] is False


def test_nominal_input_still_needs_independent_evidence():
    assert [row["task"] for row in plan()] == ["VERIFY_PROVENANCE", "VERIFY_HOLDOUT"]


@pytest.mark.parametrize("name,change,role", CHALLENGES)
def test_full_challenge_set_retains_veto_reasons(name, change, role):
    evidence = dict(baseline(), **change)
    result = council(evidence)
    tasks = research_queue(result, audit_evidence(evidence))
    assert tasks[0]["task"] != "MANUAL_REVIEW"
    assert role in result["vetoes"]
    covered = {reason for step in tasks for reason in step["reasons"]}
    assert all(set(s["reasons"]) <= covered for s in result["specialists"])


def test_duplicate_and_unsupported_evidence_never_turn_into_execution():
    result = plan(spread_bps=110)
    assert len([s for s in result if s["task"] == "REPRICE_COSTS"]) == 1
    assert len(result[0]["reasons"]) == 2
    before = baseline()
    with pytest.raises(ValueError):
        research_queue(council(before), audit_evidence(dict(before, equity=1)))
    altered = council(before)
    altered["specialists"][0]["reasons"] = ["UNRECOGNIZED"]
    assert research_queue(altered, audit_evidence(before))[0]["task"] == "MANUAL_REVIEW"


def test_empty_sample_and_zero_capital_preserve_priority():
    assert plan(out_of_sample_trades=0)[0]["task"] == "CHECK_HOLDOUT"
    assert plan(equity=0, history_observations=0)[0]["task"] == "CHECK_RISK"
    assert plan(proposed_notional=0, account_reconciled=False)[0]["task"] == "RECONCILE"


def test_manual_review_never_preempts_halt_or_reconciliation():
    evidence = dict(baseline(), emergency_halt=True, account_reconciled=False)
    result = council(evidence)
    result["specialists"][0]["reasons"].append("UNRECOGNIZED")
    tasks = research_queue(result, audit_evidence(evidence))
    assert [row["task"] for row in tasks][:3] == [
        "KEEP_HALTED", "RECONCILE", "MANUAL_REVIEW",
    ]

