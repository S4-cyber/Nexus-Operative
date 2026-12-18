from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from nexus.app import DERIVATIVE_REPLAY_MAX_BODY, app
from nexus import derivative_intelligence
from nexus.derivative_intelligence import (
    review_council_bundle,
    review_observation,
    review_replay_window,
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


def replay_rows():
    return [
        observation(
            source_record_id=record_id,
            quote_at=quote_at,
            ingested_at=ingested_at,
        )
        for record_id, quote_at, ingested_at in (
            ("BTC-PERPETUAL-TRAIN-1", "2026-12-10T19:55:00Z", "2026-12-10T19:55:10Z"),
            ("BTC-PERPETUAL-TRAIN-2", "2026-12-10T19:58:00Z", "2026-12-10T19:58:10Z"),
            ("BTC-PERPETUAL-EVAL-1", "2026-12-10T20:01:00Z", "2026-12-10T20:01:10Z"),
            ("BTC-PERPETUAL-EVAL-2", "2026-12-10T20:04:00Z", "2026-12-10T20:04:10Z"),
        )
    ]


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


@pytest.mark.parametrize(
    "change",
    [
        {"instrument_id": "FED-DECISION-NO"},
        {"underlying": "US_MONETARY_POLICY"},
        {"expiry_at": "2026-12-18T19:00:00Z"},
    ],
)
def test_council_rejects_same_event_id_with_different_contract_scope(change):
    first = event()
    second = event("POLYMARKET_PUBLIC", **change)

    result = review_council_bundle(
        [first, second],
        now=NOW,
        resolution_terms_comparable=True,
        sources_independent=True,
        revisions_checked=True,
        correlated_exposure_reviewed=True,
        confidence="0.62",
    )

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["validated_research_signal"] is False
    assert "OBSERVATION_SCOPE_MISMATCH" in result["reasons"]
    assert result["evidence_sha256"] is None
    assert result["operator_signal_enabled"] is False
    assert result["event_wagering_enabled"] is False


def test_council_rejects_nonoverlapping_quote_intervals_as_contradictory():
    first = event()
    second = event(
        "POLYMARKET_PUBLIC",
        metrics={
            **event("POLYMARKET_PUBLIC")["metrics"],
            "bid": "0.61",
            "ask": "0.64",
            "last": "0.63",
        },
    )

    result = review_council_bundle(
        [first, second],
        now=NOW,
        resolution_terms_comparable=True,
        sources_independent=True,
        revisions_checked=True,
        correlated_exposure_reviewed=True,
        confidence="0.62",
    )

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["reasons"] == ["CONTRADICTORY_QUOTE_INTERVALS"]
    assert result["evidence_sha256"] is None
    assert result["validated_research_signal"] is False
    assert result["operator_signal_enabled"] is False
    assert result["paper_orders_enabled"] is False
    assert result["event_wagering_enabled"] is False


def test_council_receipt_binds_exact_evidence_and_review_policy_without_order_noise():
    first = event()
    second = event("POLYMARKET_PUBLIC")
    policy = {
        "now": NOW,
        "resolution_terms_comparable": True,
        "sources_independent": True,
        "revisions_checked": True,
        "correlated_exposure_reviewed": True,
        "confidence": "0.62",
    }

    receipt = review_council_bundle([first, second], **policy)
    repeated = review_council_bundle([first, second], **policy)
    reordered = review_council_bundle([second, first], **policy)
    changed_evidence = review_council_bundle(
        [first, {**second, "source_record_id": "evt-fed-2026-12-17-v2"}],
        **policy,
    )
    changed_policy = review_council_bundle(
        [first, second], **{**policy, "confidence": "0.63"})

    assert receipt["schema"] == "nexus.derivative-event-council-receipt.v1"
    assert receipt["reviewed_at"] == NOW
    assert receipt["observation_count"] == 2
    assert receipt["source_ids"] == ["KALSHI_PUBLIC", "POLYMARKET_PUBLIC"]
    assert len(receipt["evidence_sha256"]) == 64
    assert repeated["evidence_sha256"] == receipt["evidence_sha256"]
    assert reordered["evidence_sha256"] == receipt["evidence_sha256"]
    assert changed_evidence["evidence_sha256"] != receipt["evidence_sha256"]
    assert changed_policy["evidence_sha256"] != receipt["evidence_sha256"]
    assert "observations" not in receipt
    assert "provenance_url" not in receipt


@pytest.mark.parametrize("change", [
    {"now": "2026-12-10T20:00:01Z"},
    {"max_age_seconds": 901},
    {"confidence": "0.63"},
])
def test_council_evidence_digest_binds_each_successful_variable_policy(change):
    observations = [event(), event("POLYMARKET_PUBLIC")]
    policy = {
        "now": NOW,
        "resolution_terms_comparable": True,
        "sources_independent": True,
        "revisions_checked": True,
        "correlated_exposure_reviewed": True,
        "confidence": "0.62",
    }
    baseline = review_council_bundle(observations, **policy)
    changed = review_council_bundle(observations, **{**policy, **change})
    assert baseline["status"] == changed["status"] == "VALIDATED_RESEARCH_ONLY"
    assert baseline["evidence_sha256"] != changed["evidence_sha256"]


@pytest.mark.parametrize(("field", "reason"), [
    ("resolution_terms_comparable", "RESOLUTION_COMPARABILITY_REVIEW_REQUIRED"),
    ("sources_independent", "SOURCE_INDEPENDENCE_REVIEW_REQUIRED"),
    ("revisions_checked", "REVISION_REVIEW_REQUIRED"),
    ("correlated_exposure_reviewed", "CORRELATED_EXPOSURE_REVIEW_REQUIRED"),
])
def test_council_evidence_reference_requires_every_boolean_policy_gate(
        field, reason):
    policy = {
        "now": NOW,
        "resolution_terms_comparable": True,
        "sources_independent": True,
        "revisions_checked": True,
        "correlated_exposure_reviewed": True,
        "confidence": "0.62",
    }
    result = review_council_bundle(
        [event(), event("POLYMARKET_PUBLIC")],
        **{**policy, field: False},
    )
    assert result["status"] == "REVIEW_REQUIRED"
    assert reason in result["reasons"]
    assert result["evidence_sha256"] is None


def test_council_receipt_verification_fails_closed_on_receipt_or_evidence_change(
        monkeypatch):
    observations = [event(), event("POLYMARKET_PUBLIC")]
    policy = {
        "now": NOW,
        "resolution_terms_comparable": True,
        "sources_independent": True,
        "revisions_checked": True,
        "correlated_exposure_reviewed": True,
        "confidence": "0.62",
    }
    receipt = review_council_bundle(observations, **policy)

    verified = derivative_intelligence.verify_council_receipt(
        receipt, observations, **policy)
    assert verified["status"] == "VERIFIED_RESEARCH_ONLY"
    assert verified["council_receipt_verified"] is True
    assert verified["evidence_sha256"] == receipt["evidence_sha256"]
    assert len(verified["receipt_sha256"]) == 64
    assert verified["operator_signal_enabled"] is False
    assert verified["paper_orders_enabled"] is False
    assert verified["live_orders_enabled"] is False
    assert verified["event_wagering_enabled"] is False
    assert verified["money_movement_enabled"] is False
    assert verified["release_approved"] is False

    changed_receipt = {**receipt, "confidence": "0.63"}
    receipt_mismatch = derivative_intelligence.verify_council_receipt(
        changed_receipt, observations, **policy)
    assert receipt_mismatch["status"] == "REJECTED"
    assert receipt_mismatch["reasons"] == ["COUNCIL_RECEIPT_MISMATCH"]
    assert receipt_mismatch["council_receipt_verified"] is False
    assert receipt_mismatch["receipt_sha256"] is None

    changed_observations = [
        observations[0],
        {**observations[1], "source_record_id": "evt-fed-2026-12-17-v2"},
    ]
    evidence_mismatch = derivative_intelligence.verify_council_receipt(
        receipt, changed_observations, **policy)
    assert evidence_mismatch["reasons"] == ["COUNCIL_RECEIPT_MISMATCH"]

    invalid_receipt = review_council_bundle(
        [observations[0], observations[0]], **policy)
    invalid = derivative_intelligence.verify_council_receipt(
        invalid_receipt, [observations[0], observations[0]], **policy)
    assert invalid["status"] == "REJECTED"
    assert invalid["reasons"] == ["UNVALIDATED_COUNCIL_RECEIPT"]
    assert invalid["council_receipt_verified"] is False

    original_review = derivative_intelligence.review_council_bundle

    def extended_review(*args, **kwargs):
        return {**original_review(*args, **kwargs), "producer_extension": True}

    monkeypatch.setattr(
        derivative_intelligence, "review_council_bundle", extended_review)
    extended_receipt = extended_review(observations, **policy)
    producer_drift = derivative_intelligence.verify_council_receipt(
        extended_receipt, observations, **policy)
    assert producer_drift["status"] == "REJECTED"
    assert producer_drift["reasons"] == ["UNEXPECTED_COUNCIL_RECEIPT_SCHEMA"]
    assert producer_drift["council_receipt_verified"] is False


def test_offline_replay_uses_ingestion_time_for_a_bounded_time_split():
    rows = replay_rows()
    rows[2]["quote_at"] = "2026-12-10T19:59:00Z"
    rows[2]["ingested_at"] = "2026-12-10T20:00:30Z"

    result = review_replay_window(
        rows,
        split_at="2026-12-10T20:00:00Z",
        reviewed_at="2026-12-10T20:05:00Z",
    )

    assert result["status"] == "ACCEPTED_OFFLINE_REPLAY"
    assert result["split_basis"] == "INGESTED_AT"
    assert result["observation_count"] == 4
    assert result["training_count"] == 2
    assert result["evaluation_count"] == 2
    assert result["provider_requests_performed"] == 0
    assert len(result["dataset_sha256"]) == 64
    assert result["historical_result_is_future_profit_prediction"] is False
    assert result["operator_signal_enabled"] is False
    assert result["paper_orders_enabled"] is False
    assert result["live_orders_enabled"] is False
    assert result["event_wagering_enabled"] is False


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (lambda rows: rows.append(deepcopy(rows[-1])), "DUPLICATE_OBSERVATION"),
        (lambda rows: rows.__setitem__(slice(0, 2), [rows[1], rows[0]]), "NON_MONOTONIC_INGESTION"),
        (lambda rows: rows[-1].update(ingested_at="2026-12-10T20:06:00Z"), "OBSERVATION_AFTER_REVIEW"),
        (
            lambda rows: (
                rows[2].update(
                    quote_at="2026-12-10T19:58:20Z",
                    ingested_at="2026-12-10T19:58:30Z",
                ),
                rows[3].update(
                    quote_at="2026-12-10T19:59:20Z",
                    ingested_at="2026-12-10T19:59:30Z",
                ),
            ),
            "EMPTY_EVALUATION_WINDOW",
        ),
    ],
)
def test_offline_replay_rejects_duplicate_disordered_future_or_empty_windows(mutate, reason):
    rows = replay_rows()
    mutate(rows)
    result = review_replay_window(
        rows,
        split_at="2026-12-10T20:00:00Z",
        reviewed_at="2026-12-10T20:05:00Z",
    )
    assert result["status"] == "REJECTED"
    assert reason in result["reasons"]
    assert result["dataset_sha256"] is None
    assert result["validated_research_signal"] is False
    assert result["execution_authority"] is False


def test_offline_replay_revalidates_raw_records_at_their_availability_time():
    rows = replay_rows()
    rows[0]["quote_at"] = "2026-12-01T19:55:00Z"
    result = review_replay_window(
        rows,
        split_at="2026-12-10T20:00:00Z",
        reviewed_at="2026-12-10T20:05:00Z",
    )
    assert result["status"] == "REJECTED"
    assert "UNACCEPTED_OBSERVATION" in result["reasons"]


def test_offline_replay_does_not_relax_quoted_market_freshness():
    rows = replay_rows()
    rows[0]["quote_at"] = "2026-12-10T19:30:00Z"

    result = review_replay_window(
        rows,
        split_at="2026-12-10T20:00:00Z",
        reviewed_at="2026-12-10T20:05:00Z",
    )

    assert result["status"] == "REJECTED"
    assert "UNACCEPTED_OBSERVATION" in result["reasons"]
    assert result["dataset_sha256"] is None
    assert result["accepted_for_research_replay"] is False
    assert result["execution_authority"] is False


@pytest.mark.parametrize(
    ("rows", "maximum", "reason"),
    [
        (replay_rows(), 1, "INVALID_REPLAY_BOUND"),
        (replay_rows(), 10001, "INVALID_REPLAY_BOUND"),
        (replay_rows() * 251, 1000, "INVALID_REPLAY_SIZE"),
    ],
)
def test_invalid_or_oversized_replay_is_rejected_before_per_row_validation(
        monkeypatch, rows, maximum, reason):
    calls = []

    def unexpected_review(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("per-row validation must not run")

    monkeypatch.setattr(
        derivative_intelligence, "review_observation", unexpected_review)
    result = review_replay_window(
        rows,
        split_at="2026-12-10T20:00:00Z",
        reviewed_at="2026-12-10T20:05:00Z",
        max_observations=maximum,
    )
    assert result["status"] == "REJECTED"
    assert reason in result["reasons"]
    assert calls == []


def test_simultaneous_conflicting_revision_is_not_counted_twice():
    rows = replay_rows()
    conflict = deepcopy(rows[1])
    conflict["revision"] = "REVISED"
    conflict["metrics"]["last"] = "100011"
    rows.insert(2, conflict)

    result = review_replay_window(
        rows,
        split_at="2026-12-10T20:00:00Z",
        reviewed_at="2026-12-10T20:05:00Z",
    )

    assert result["status"] == "REJECTED"
    assert "CONFLICTING_OBSERVATION_VERSION" in result["reasons"]
    assert result["dataset_sha256"] is None


def test_later_initial_rewrite_of_same_source_record_is_rejected():
    rows = replay_rows()
    rewrite = deepcopy(rows[1])
    rewrite["ingested_at"] = "2026-12-10T20:01:10Z"
    rows.insert(2, rewrite)

    result = review_replay_window(
        rows,
        split_at="2026-12-10T20:00:00Z",
        reviewed_at="2026-12-10T20:05:00Z",
    )

    assert result["status"] == "REJECTED"
    assert "INVALID_REVISION_SEQUENCE" in result["reasons"]
    assert result["dataset_sha256"] is None
    assert result["accepted_for_research_replay"] is False
    assert result["execution_authority"] is False


def test_unaccepted_later_initial_rewrite_retains_revision_sequence_denial():
    rows = replay_rows()
    rewrite = deepcopy(rows[1])
    rewrite["quote_at"] = "2026-12-10T19:30:00Z"
    rewrite["ingested_at"] = "2026-12-10T20:01:10Z"
    rows.insert(2, rewrite)

    result = review_replay_window(
        rows,
        split_at="2026-12-10T20:00:00Z",
        reviewed_at="2026-12-10T20:05:00Z",
    )

    assert result["status"] == "REJECTED"
    assert "UNACCEPTED_OBSERVATION" in result["reasons"]
    assert "INVALID_REVISION_SEQUENCE" in result["reasons"]
    assert result["dataset_sha256"] is None
    assert result["accepted_for_research_replay"] is False


@pytest.mark.parametrize("revision", ["CORRECTED", "REVISED"])
def test_first_seen_explicit_revision_requires_initial_history(revision):
    rows = replay_rows()
    rows[0]["revision"] = revision

    result = review_replay_window(
        rows,
        split_at="2026-12-10T20:00:00Z",
        reviewed_at="2026-12-10T20:05:00Z",
    )

    assert result["status"] == "REJECTED"
    assert result["reasons"] == ["INVALID_REVISION_SEQUENCE"]
    assert result["dataset_sha256"] is None
    assert result["accepted_for_research_replay"] is False
    assert result["validated_research_signal"] is False
    assert result["execution_authority"] is False
    assert result["release_approved"] is False


def test_unaccepted_first_seen_revision_retains_revision_sequence_denial():
    rows = replay_rows()
    rows[0]["revision"] = "CORRECTED"
    rows[0]["quote_at"] = "2026-12-10T19:30:00Z"

    result = review_replay_window(
        rows,
        split_at="2026-12-10T20:00:00Z",
        reviewed_at="2026-12-10T20:05:00Z",
    )

    assert result["status"] == "REJECTED"
    assert result["reasons"] == [
        "INVALID_REVISION_SEQUENCE", "UNACCEPTED_OBSERVATION"]
    assert result["dataset_sha256"] is None
    assert result["accepted_for_research_replay"] is False


@pytest.mark.parametrize("revision", ["CORRECTED", "REVISED"])
@pytest.mark.parametrize(
    ("quote_at", "ingested_at"),
    [
        ("2026-12-10T19:59:00Z", "2026-12-10T19:59:10Z"),
        ("2026-12-10T20:00:20Z", "2026-12-10T20:00:30Z"),
    ],
)
def test_later_explicit_revision_of_source_record_remains_admissible(
        revision, quote_at, ingested_at):
    rows = replay_rows()
    correction = deepcopy(rows[1])
    correction.update(
        revision=revision,
        quote_at=quote_at,
        ingested_at=ingested_at,
    )
    rows.insert(2, correction)

    result = review_replay_window(
        rows,
        split_at="2026-12-10T20:00:00Z",
        reviewed_at="2026-12-10T20:05:00Z",
    )

    assert result["status"] == "ACCEPTED_OFFLINE_REPLAY"
    assert result["reasons"] == []
    assert result["observation_count"] == 5
    assert result["training_count"] in (2, 3)
    assert result["evaluation_count"] in (2, 3)
    assert result["training_count"] + result["evaluation_count"] == 5
    assert len(result["dataset_sha256"]) == 64
    assert result["execution_authority"] is False


@pytest.mark.parametrize(
    ("split_at", "reviewed_at", "reason"),
    [
        ("not-a-time", "2026-12-10T20:05:00Z", "INVALID_SPLIT_TIME"),
        ("2026-12-10T20:00:00Z", "not-a-time", "INVALID_REVIEW_TIME"),
        ("2026-12-10T20:05:00Z", "2026-12-10T20:05:00Z", "INVALID_TIME_SPLIT"),
    ],
)
def test_invalid_replay_clocks_fail_before_dataset_review(split_at, reviewed_at, reason):
    result = review_replay_window(
        replay_rows(), split_at=split_at, reviewed_at=reviewed_at)
    assert result["status"] == "REJECTED"
    assert reason in result["reasons"]
    assert result["observation_count"] == 0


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
    replayed = client.post(
        "/api/research/derivatives/replay",
        json={
            "observations": replay_rows(),
            "split_at": "2026-12-10T20:00:00Z",
            "reviewed_at": "2026-12-10T20:05:00Z",
        },
    )
    assert replayed.status_code == 200
    assert replayed.headers["cache-control"] == "no-store"
    assert replayed.json()["status"] == "ACCEPTED_OFFLINE_REPLAY"
    assert replayed.json()["paper_orders_enabled"] is False
    council = client.post(
        "/api/research/derivatives/council",
        json={
            "observations": [event(), event("POLYMARKET_PUBLIC")],
            "now": NOW,
            "resolution_terms_comparable": True,
            "sources_independent": True,
            "revisions_checked": True,
            "correlated_exposure_reviewed": True,
            "confidence": "0.62",
        },
    )
    assert council.status_code == 200
    assert council.headers["cache-control"] == "no-store"
    assert council.json()["status"] == "VALIDATED_RESEARCH_ONLY"
    assert council.json()["validated_research_signal"] is True
    for authority in (
            "operator_signal_enabled", "paper_orders_enabled",
            "live_orders_enabled", "event_wagering_enabled",
            "money_movement_enabled", "release_approved"):
        assert council.json()[authority] is False
    verified = client.post(
        "/api/research/derivatives/council/verify",
        json={
            "receipt": council.json(),
            "observations": [event(), event("POLYMARKET_PUBLIC")],
            "now": NOW,
            "resolution_terms_comparable": True,
            "sources_independent": True,
            "revisions_checked": True,
            "correlated_exposure_reviewed": True,
            "confidence": "0.62",
        },
    )
    assert verified.status_code == 200
    assert verified.headers["cache-control"] == "no-store"
    assert verified.json()["status"] == "VERIFIED_RESEARCH_ONLY"
    assert verified.json()["council_receipt_verified"] is True
    assert verified.json()["evidence_sha256"] == council.json()["evidence_sha256"]
    assert verified.json()["operator_signal_enabled"] is False
    assert verified.json()["release_approved"] is False
    malformed = client.post(
        "/api/research/derivatives/replay",
        json={
            "observations": replay_rows(),
            "split_at": "2026-12-10T20:00:00Z",
            "reviewed_at": "2026-12-10T20:05:00Z",
            "private_extension": True,
        },
    )
    assert malformed.status_code == 422
    html = client.get("/portal").text
    assert 'id="derivatives-load"' in html
    assert "Derivative &amp; Event-Market Intelligence" in html
    assert "byId('derivatives-load').onclick" in html
    assert 'id="derivatives-load" data-help=' in html


def test_replay_api_rejects_declared_oversize_before_dataset_review(monkeypatch):
    calls = []

    def unexpected_review(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("oversize request must not reach dataset review")

    monkeypatch.setattr(
        "nexus.app.review_derivative_replay_window", unexpected_review)
    response = TestClient(app).post(
        "/api/research/derivatives/replay",
        content=b"{" + b" " * DERIVATIVE_REPLAY_MAX_BODY + b"}",
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "INVALID_DERIVATIVE_REPLAY_REQUEST"
    assert calls == []


def test_replay_api_rejects_streamed_oversize_before_dataset_review(monkeypatch):
    calls = []

    def unexpected_review(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("oversize stream must not reach dataset review")

    monkeypatch.setattr(
        "nexus.app.review_derivative_replay_window", unexpected_review)

    def chunks():
        yield b"{\"observations\":[\""
        yield b"x" * DERIVATIVE_REPLAY_MAX_BODY
        yield b"\"]}"

    response = TestClient(app).post(
        "/api/research/derivatives/replay",
        content=chunks(),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "INVALID_DERIVATIVE_REPLAY_REQUEST"
    assert calls == []


@pytest.mark.parametrize("streamed", [False, True])
def test_observation_api_rejects_oversize_before_observation_review(
        monkeypatch, streamed):
    calls = []

    def unexpected_review(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("oversize request must not reach observation review")

    monkeypatch.setattr("nexus.app.review_derivative_observation", unexpected_review)
    if streamed:
        def content():
            yield b'{"observation":{"padding":"'
            yield b"x" * DERIVATIVE_REPLAY_MAX_BODY
            yield b'"},"now":"2026-12-10T20:00:00Z"}'
    else:
        content = b"{" + b" " * DERIVATIVE_REPLAY_MAX_BODY + b"}"
    response = TestClient(app).post(
        "/api/research/derivatives/review",
        content=content() if streamed else content,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "INVALID_DERIVATIVE_REVIEW_REQUEST"
    assert calls == []


@pytest.mark.parametrize("body", [
    b'{"observations":[],"observations":[],"now":"2026-12-10T20:00:00Z",'
    b'"resolution_terms_comparable":true,"sources_independent":true,'
    b'"revisions_checked":true,"correlated_exposure_reviewed":true,'
    b'"confidence":"0.5"}',
    b'{"observations":[],"now":"2026-12-10T20:00:00Z",'
    b'"resolution_terms_comparable":true,"sources_independent":true,'
    b'"revisions_checked":true,"correlated_exposure_reviewed":true,'
    b'"confidence":"0.5","private_extension":true}',
    b'{"observations":[{"source":"KALSHI_PUBLIC","source":"POLYMARKET_PUBLIC"}],'
    b'"now":"2026-12-10T20:00:00Z","resolution_terms_comparable":true,'
    b'"sources_independent":true,"revisions_checked":true,'
    b'"correlated_exposure_reviewed":true,"confidence":"0.5"}',
])
def test_council_api_rejects_ambiguous_or_extended_requests_before_review(
        monkeypatch, body):
    calls = []

    def unexpected_review(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("invalid request must not reach Council review")

    monkeypatch.setattr("nexus.app.review_derivative_council_bundle", unexpected_review)
    response = TestClient(app).post(
        "/api/research/derivatives/council", content=body,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "INVALID_DERIVATIVE_COUNCIL_REQUEST"
    assert calls == []


def test_council_api_rejects_oversize_before_council_review(monkeypatch):
    calls = []

    def unexpected_review(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("oversize request must not reach Council review")

    monkeypatch.setattr("nexus.app.review_derivative_council_bundle", unexpected_review)
    response = TestClient(app).post(
        "/api/research/derivatives/council",
        content=b"{" + b" " * DERIVATIVE_REPLAY_MAX_BODY + b"}",
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "INVALID_DERIVATIVE_COUNCIL_REQUEST"
    assert calls == []


def test_council_verification_api_rejects_extended_request_before_review(monkeypatch):
    calls = []

    def unexpected_verification(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("extended request must not reach receipt verification")

    monkeypatch.setattr(
        "nexus.app.verify_derivative_council_receipt", unexpected_verification,
        raising=False)
    response = TestClient(app).post(
        "/api/research/derivatives/council/verify",
        json={
            "receipt": {},
            "observations": [],
            "now": NOW,
            "resolution_terms_comparable": True,
            "sources_independent": True,
            "revisions_checked": True,
            "correlated_exposure_reviewed": True,
            "confidence": "0.62",
            "private_extension": True,
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "INVALID_DERIVATIVE_COUNCIL_VERIFY_REQUEST"
    assert calls == []


def test_derivative_api_rejects_wrong_content_type_and_excessive_depth_before_review(
        monkeypatch):
    calls = []

    def unexpected_review(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("invalid request must not reach observation review")

    monkeypatch.setattr("nexus.app.review_derivative_observation", unexpected_review)
    wrong_type = TestClient(app).post(
        "/api/research/derivatives/review", content=b"{}",
        headers={"content-type": "text/plain"},
    )
    assert wrong_type.status_code == 422
    deep_value = b"[" * 65 + b"0" + b"]" * 65
    deep = TestClient(app).post(
        "/api/research/derivatives/review",
        content=b'{"observation":' + deep_value + b',"now":"' + NOW.encode() + b'"}',
        headers={"content-type": "application/json"},
    )
    assert deep.status_code == 422
    assert calls == []


@pytest.mark.parametrize("body", [
    b'{"observation":NaN,"now":"2026-12-10T20:00:00Z"}',
    '{"observation":{},"now":"2026-12-10T20:00:00Z"}'.encode("utf-16"),
])
def test_derivative_api_requires_standard_utf8_json_before_review(monkeypatch, body):
    calls = []

    def unexpected_review(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("nonstandard JSON must not reach observation review")

    monkeypatch.setattr("nexus.app.review_derivative_observation", unexpected_review)
    response = TestClient(app).post(
        "/api/research/derivatives/review", content=body,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "INVALID_DERIVATIVE_REVIEW_REQUEST"
    assert calls == []


@pytest.mark.parametrize("count", [1, 9])
def test_council_bundle_bounds_fail_before_per_observation_review(monkeypatch, count):
    calls = []

    def unexpected_review(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("invalid bundle size must fail before row review")

    monkeypatch.setattr(derivative_intelligence, "review_observation", unexpected_review)
    result = review_council_bundle(
        [event() for _ in range(count)], now=NOW,
        resolution_terms_comparable=True, sources_independent=True,
        revisions_checked=True, correlated_exposure_reviewed=True,
        confidence="0.5",
    )
    assert result["status"] == "REVIEW_REQUIRED"
    assert "INVALID_BUNDLE_SIZE" in result["reasons"]
    assert calls == []
