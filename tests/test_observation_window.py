"""Offline market observation checks, including the persisted HTTP read path."""
import sqlite3
import pytest
from fastapi.testclient import TestClient

from nexus.app import app
from nexus import data_quality as dq
from nexus.market_evidence import _write, recent


def item(identifier, when, decision="PROVISIONAL_AGREEMENT", valid=True, venues=2):
    return dict(id=identifier, observed_at=when, decision=decision, local_record_integrity=valid,
                details=dict(independent_venues=venues, issues=[], exchange_timestamps_verified=False))


def window(*rows):
    return dq.assess_window("BTC-USD", list(reversed(rows)), 60)


def test_distinct_clock_times_required_even_when_prices_agree():
    report = window(item(1, 120), item(2, 120))
    assert not report["quality_pass"]
    assert report["duplicate_time_count"] == 1
    assert report["distinct_time_count"] == 1
    assert report["recent_clean_samples"] == 0
    assert "DUPLICATE_OBSERVATION_TIME" in report["issues"]
    assert "clock" in report["next_check"]


def test_repeated_time_after_clock_regression_and_recovery():
    report = window(*(item(i, at) for i, at in enumerate([100, 130, 100, 160, 220, 281, 282], 1)))
    assert report["duplicate_time_count"] == 1
    assert report["clock_regression_count"] == report["sampling_gap_count"] == 1
    assert report["recent_clean_samples"] == 2
    assert not report["quality_pass"]


def test_exact_gap_and_interrupted_window():
    assert window(item(1, 60), item(2, 120))["quality_pass"]
    result = window(item(1, 10), item(2, 20, valid=False), item(3, 300))
    assert not result["quality_pass"] and result["sampling_gap_count"] == 0
    assert result["recent_clean_samples"] == 1
    assert result["invalid_record_ids"] == [2]
    assert "integrity" in result["next_check"]


@pytest.mark.parametrize("bad", [0, -1, float("inf"), "bad", True, None, 1e300])
def test_unusable_time_cannot_be_first_clean_sample(bad):
    report = window(item(1, bad), item(2, 100))
    assert not report["quality_pass"] and report["distinct_time_count"] == 1
    assert report["invalid_record_ids"] == [1]


def test_one_venue_unknown_decision_or_conflicting_issues_do_not_count_as_clean():
    conflict = item(3, 30)
    conflict["details"]["issues"].append("TEST")
    report = window(item(1, 10, venues=1), item(2, 20, "UNKNOWN"), conflict, item(4, 40))
    assert report["provisional_agreements"] == 1
    assert report["invalid_record_ids"] == [1, 2, 3]
    assert report["recent_clean_samples"] == 1
    assert not report["quality_pass"]


def test_history_retains_veto_but_shows_recent_clean_run():
    result = window(item(1, 100), item(2, 110, "VETO"), item(3, 120), item(4, 130))
    assert result["recent_clean_samples"] == 2 and result["veto_observations"] == 1
    assert not result["quality_pass"] and not result["live_orders_enabled"]
    assert not result["suitable_for_backtesting"]


def test_persisted_duplicate_and_invalid_time_stay_review_only(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_PORTABLE_DATA", str(tmp_path))
    for stamp in [1000, 1000]:
        _write("BTC-USD", dict(decision="PROVISIONAL_AGREEMENT", independent_venues=2), stamp)
    client = TestClient(app)
    path = "/api/market-evidence/BTC-USD/quality"
    report = client.get(path).json()
    assert report["quality_pass"] is False and report["duplicate_time_count"] == 1
    with sqlite3.connect(tmp_path / "market_evidence.sqlite3") as db:
        db.execute("UPDATE observations SET observed_at='not a time' WHERE id=1")
    report = client.get(path).json()
    assert report["invalid_record_ids"] == [1] and not report["quality_pass"]
    assert recent("BTC-USD")["observations"][1]["observed_at"] == "not a time"


def test_full_count_survives_bounded_examples():
    report = window(*(item(i, 200 - i) for i in range(1, 101)))
    assert report["clock_regression_count"] == 99 and len(report["clock_regressions"]) == 20
    assert report["recent_clean_samples"] == 0
