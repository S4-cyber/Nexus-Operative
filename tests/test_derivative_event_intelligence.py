from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from nexus.app import app
from nexus.derivative_intelligence import (
    review_council_bundle,
    review_observation,
    source_status,
)


NOW = "2026-12-10T20:00:00Z"
TERMS = "a" * 64


def observation(**changes):
    value = {
        "schema": "nexus.derivative-event-observation.v1",
        "source": "DERIBIT_PUBLIC",
        "source_record_id": "BTC-PERPETUAL@2026-12-10T19:58:00Z",
        "market_kind": "DERIVATIVE",
        "instrument_type": "PERPETUAL",
        "instrument_id": "BTC-PERPETUAL",
        "event_id": None,
        "underlying": "BTC",
        "expiry_at": None,
        "settlement_terms_sha256": TERMS,
        "quote_at": "2026-12-10T19:58:00Z",
        "ingested_at": "2026-12-10T19:58:10Z",
        "release_at": None,
        "report_as_of_at": None,
        "revision": "INITIAL",
        "metrics": {
            "bid": "100000",
            "ask": "100020",
            "last": "100010",
            "volume": "1250",
            "liquidity_usd": "5000000",
            "open_interest": "250000000",
            "basis_bps": "4.2",
            "funding_rate": "0.0001",
            "implied_volatility": None,
            "metric_value": None,
            "metric_unit": None,
        },
        "provenance_url": "https://docs.deribit.com/",
    }
    value.update(changes)
    return value


def event(source="KALSHI_PUBLIC", **changes):
    value = observation(
        source=source,
        source_record_id=f"{source}-FED-DECISION",
        market_kind="EVENT_CONTRACT",
        instrument_type="EVENT_CONTRACT",
        instrument_id="FED-DECISION-YES",
        event_id="FED-DECISION-2026-12",
        underlying="FED_POLICY",
        expiry_at="2026-12-17T19:00:00Z",
        metrics={
            "bid": "0.41",
            "ask": "0.44",
            "last": "0.43",
            "volume": "40000",
            "liquidity_usd": "25000",
            "open_interest": "50000",
            "basis_bps": None,
            "funding_rate": None,
            "implied_volatility": None,
            "metric_value": None,
            "metric_unit": None,
        },
        provenance_url=(
            "https://docs.kalshi.com/" if source == "KALSHI_PUBLIC"
            else "https://docs.polymarket.com/"
        ),
    )
    value.update(changes)
    return value


def test_source_registry_is_explicit_unavailable_and_has_no_authority():
    result = source_status()
    assert result["mode"] == "READ_ONLY_DERIVATIVE_EVENT_SOURCE_STATUS"
    assert {row["source"] for row in result["sources"]} == {
        "CFTC_COT", "CFTC_SWAPS", "CBOE_OPTIONS", "CME_FUTURES",
        "CME_RATE_EXPECTATIONS", "DERIBIT_PUBLIC", "KALSHI_PUBLIC",
        "POLYMARKET_PUBLIC",
    }
    assert all(row["status"] == "UNAVAILABLE" for row in result["sources"])
    assert all(row["last_observed_at"] is None for row in result["sources"])
    assert result["continuous_feed"] is False
    assert result["provider_requests_performed"] == 0
    assert result["paper_orders_enabled"] is False
    assert result["live_orders_enabled"] is False
    assert result["event_wagering_enabled"] is False


def test_current_perpetual_observation_is_normalized_but_never_authorizes_orders():
    result = review_observation(observation(), now=NOW)
    assert result["status"] == "CURRENT"
    assert result["accepted_for_council_review"] is True
    assert result["identity"] == {
        "market_kind": "DERIVATIVE",
        "instrument_type": "PERPETUAL",
        "instrument_id": "BTC-PERPETUAL",
        "event_id": None,
        "underlying": "BTC",
    }
    assert result["quote_age_seconds"] == 120
    assert result["expiry_at"] is None
    assert result["metrics"]["volume"] == "1250"
    assert result["metrics"]["liquidity_usd"] == "5000000"
    assert result["metrics"]["open_interest"] == "250000000"
    assert result["metrics"]["basis_bps"] == "4.2"
    assert result["spread_bps"] == "1.999800019998000199980001999800019998000"
    assert result["funding_rate"] == "0.0001"
    assert result["historical_result_is_future_profit_prediction"] is False
    assert result["operator_signal_enabled"] is False
    assert result["paper_orders_enabled"] is False
    assert result["live_orders_enabled"] is False


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (lambda row: row.update(quote_at="2026-12-10T19:00:00Z"), "STALE_QUOTE"),
        (lambda row: row.update(quote_at="2026-12-10T20:00:01Z"), "QUOTE_FROM_FUTURE"),
        (lambda row: row["metrics"].update(bid="100100", ask="100000"), "CROSSED_MARKET"),
        (lambda row: row["metrics"].update(ask="102500"), "SPREAD_TOO_WIDE"),
        (lambda row: row["metrics"].update(liquidity_usd="0"), "ILLIQUID_OBSERVATION"),
        (lambda row: row["metrics"].update(volume="NaN"), "INVALID_NUMERIC_VALUE"),
        (lambda row: row["metrics"].update(bid="1e9999999"), "INVALID_NUMERIC_VALUE"),
        (lambda row: row.update(ingested_at="2026-12-10T19:57:59Z"), "INGESTION_PRECEDES_QUOTE"),
        (lambda row: row.update(settlement_terms_sha256="not-a-digest"), "INVALID_SETTLEMENT_TERMS"),
        (lambda row: row.update(schema="unreviewed.schema.v9"), "INVALID_OBSERVATION_SCHEMA"),
    ],
)
def test_untrusted_market_observations_fail_closed(mutate, reason):
    row = observation()
    mutate(row)
    result = review_observation(row, now=NOW)
    assert result["status"] == "REJECTED"
    assert reason in result["reasons"]
    assert result["accepted_for_council_review"] is False
    assert result["operator_signal_enabled"] is False


def test_instrument_specific_metrics_and_expiry_are_required():
    option = observation(
        source="CBOE_OPTIONS",
        instrument_type="OPTION",
        instrument_id="SPX-20261218-5000-C",
        underlying="SPX",
        expiry_at="2026-12-18T21:00:00Z",
        metrics={**observation()["metrics"], "funding_rate": None, "implied_volatility": "0.23"},
        provenance_url="https://www.cboe.com/us/options/market_statistics/",
    )
    assert review_observation(option, now=NOW)["status"] == "CURRENT"
    missing_iv = deepcopy(option)
    missing_iv["metrics"]["implied_volatility"] = None
    assert "MISSING_IMPLIED_VOLATILITY" in review_observation(missing_iv, now=NOW)["reasons"]

    future = observation(
        source="CME_FUTURES", instrument_type="FUTURE",
        instrument_id="ESZ6", underlying="SPX",
        expiry_at="2026-12-18T21:00:00Z",
        metrics={**observation()["metrics"], "funding_rate": None},
        provenance_url="https://www.cmegroup.com/market-data.html",
    )
    assert review_observation(future, now=NOW)["status"] == "CURRENT"
    no_expiry = {**future, "expiry_at": None}
    assert "MISSING_EXPIRY" in review_observation(no_expiry, now=NOW)["reasons"]
    expired_after_quote = {**future, "expiry_at": "2026-12-10T19:59:00Z"}
    assert "EXPIRED_INSTRUMENT" in review_observation(expired_after_quote, now=NOW)["reasons"]


def test_release_aware_aggregate_report_is_separate_from_quotes():
    report = observation(
        source="CFTC_COT",
        instrument_type="POSITION_REPORT",
        instrument_id="CFTC-LEGACY-FUTURES-ONLY-BTC",
        underlying="BTC",
        expiry_at=None,
        quote_at="2026-12-10T19:50:00Z",
        ingested_at="2026-12-10T19:55:00Z",
        release_at="2026-12-10T19:45:00Z",
        report_as_of_at="2026-12-03T21:00:00Z",
        metrics={
            "bid": None, "ask": None, "last": None, "volume": None,
            "liquidity_usd": None, "open_interest": "17890",
            "basis_bps": None, "funding_rate": None,
            "implied_volatility": None, "metric_value": "1420",
            "metric_unit": "NET_NONCOMMERCIAL_CONTRACTS",
        },
        provenance_url="https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm",
    )
    result = review_observation(report, now=NOW, max_age_seconds=86400)
    assert result["status"] == "CURRENT"
    assert result["observation_class"] == "AGGREGATE_DERIVATIVE_REPORT"
    assert result["spread_bps"] is None
    assert result["metrics"]["open_interest"] == "17890"
    assert result["metrics"]["metric_value"] == "1420"
    assert result["metrics"]["metric_unit"] == "NET_NONCOMMERCIAL_CONTRACTS"
    assert result["release_at"] == "2026-12-10T19:45:00Z"
    assert result["report_as_of_at"] == "2026-12-03T21:00:00Z"

    missing_as_of = {**report, "report_as_of_at": None}
    assert "MISSING_REPORT_AS_OF_TIME" in review_observation(
        missing_as_of, now=NOW, max_age_seconds=86400)["reasons"]
    lookahead_as_of = {**report, "report_as_of_at": "2026-12-10T19:46:00Z"}
    assert "REPORT_AS_OF_AFTER_RELEASE" in review_observation(
        lookahead_as_of, now=NOW, max_age_seconds=86400)["reasons"]

    quote_with_as_of = observation(report_as_of_at="2026-12-03T21:00:00Z")
    assert "UNEXPECTED_REPORT_AS_OF_TIME" in review_observation(
        quote_with_as_of, now=NOW)["reasons"]


def test_event_contract_price_is_sentiment_not_probability_or_wager_authority():
    result = review_observation(event(), now=NOW)
    assert result["status"] == "CURRENT"
    assert result["observation_class"] == "EVENT_CONTRACT_SENTIMENT"
    assert result["expiry_at"] == "2026-12-17T19:00:00Z"
    assert result["metrics"]["volume"] == "40000"
    assert result["price_is_calibrated_probability"] is False
    assert result["event_wagering_enabled"] is False
    assert result["operator_signal_enabled"] is False

    bad_price = event(metrics={**event()["metrics"], "ask": "1.01"})
    assert "EVENT_PRICE_OUT_OF_RANGE" in review_observation(bad_price, now=NOW)["reasons"]
    missing_terms = event(settlement_terms_sha256=None)
    assert "INVALID_SETTLEMENT_TERMS" in review_observation(missing_terms, now=NOW)["reasons"]


def test_council_requires_comparable_terms_independence_and_correlated_exposure_review():
    first = event()
    second = event("POLYMARKET_PUBLIC")
    result = review_council_bundle(
        [first, second],
        now=NOW,
        resolution_terms_comparable=True,
        sources_independent=True,
        revisions_checked=True,
        correlated_exposure_reviewed=True,
        confidence="0.62",
    )
    assert result["status"] == "VALIDATED_RESEARCH_ONLY"
    assert result["validated_research_signal"] is True
    assert result["price_is_calibrated_probability"] is False
    assert result["operator_signal_enabled"] is False
    assert result["paper_orders_enabled"] is False
    assert result["live_orders_enabled"] is False
    assert result["event_wagering_enabled"] is False

    same_source = review_council_bundle(
        [first, first], now=NOW, resolution_terms_comparable=True,
        sources_independent=True, revisions_checked=True,
        correlated_exposure_reviewed=True, confidence="0.62",
    )
    assert same_source["status"] == "REVIEW_REQUIRED"
    assert "SOURCES_NOT_INDEPENDENT" in same_source["reasons"]

    mismatch = deepcopy(second)
    mismatch["settlement_terms_sha256"] = "b" * 64
    rejected = review_council_bundle(
        [first, mismatch], now=NOW, resolution_terms_comparable=True,
        sources_independent=True, revisions_checked=True,
        correlated_exposure_reviewed=False, confidence="0.62",
    )
    assert set(rejected["reasons"]) >= {
        "SETTLEMENT_TERMS_MISMATCH", "CORRELATED_EXPOSURE_REVIEW_REQUIRED"
    }

    forged_receipt = review_observation(first, now=NOW)
    forged = review_council_bundle(
        [forged_receipt, forged_receipt], now=NOW,
        resolution_terms_comparable=True, sources_independent=True,
        revisions_checked=True, correlated_exposure_reviewed=True,
        confidence="0.62",
    )
    assert forged["status"] == "REVIEW_REQUIRED"
    assert "UNACCEPTED_OBSERVATION" in forged["reasons"]

    stale = review_council_bundle(
        [first, second], now="2026-12-10T21:00:00Z",
        resolution_terms_comparable=True, sources_independent=True,
        revisions_checked=True, correlated_exposure_reviewed=True,
        confidence="0.62",
    )
    assert stale["status"] == "REVIEW_REQUIRED"
    assert "UNACCEPTED_OBSERVATION" in stale["reasons"]


def test_read_only_api_and_research_drilldown_are_present():
    client = TestClient(app)
    status = client.get("/api/research/derivatives/sources")
    assert status.status_code == 200
    assert status.headers["cache-control"] == "no-store"
    assert status.json()["provider_requests_performed"] == 0
    reviewed = client.post(
        "/api/research/derivatives/review",
        json={"observation": observation(), "now": NOW},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "CURRENT"
    extreme = observation()
    extreme["metrics"]["bid"] = "1e9999999"
    rejected = client.post(
        "/api/research/derivatives/review",
        json={"observation": extreme, "now": NOW},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"
    html = client.get("/portal").text
    assert 'id="derivatives-load"' in html
    assert "Derivative &amp; Event-Market Intelligence" in html
    assert "byId('derivatives-load').onclick" in html
    assert 'id="derivatives-load" data-help=' in html
