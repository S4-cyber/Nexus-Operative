"""Offline review contract for supplied derivative and event-market evidence.

This module performs no network, credential, account, order or storage work.
Provider names identify expected public-data schemas; they are not source
attestation.  Only caller-supplied observations are normalized and screened.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import json
import re
from urllib.parse import urlsplit


SCHEMA = "nexus.derivative-event-observation.v1"
COUNCIL_RECEIPT_SCHEMA = "nexus.derivative-event-council-receipt.v1"
COUNCIL_EVIDENCE_SCHEMA = "nexus.derivative-event-council-evidence.v1"
# Consumer-owned verification contract. Keep literal and independent of the
# Council producer so a producer-approved extension cannot verify itself.
_VERIFIER_COUNCIL_RECEIPT_KEYS = frozenset({
    "schema", "mode", "status", "reasons", "source_count", "source_ids",
    "observation_count", "reviewed_at", "confidence", "evidence_sha256",
    "validated_research_signal", "price_is_calibrated_probability",
    "historical_result_is_future_profit_prediction", "limitations",
    "operator_signal_enabled", "paper_orders_enabled", "live_orders_enabled",
    "event_wagering_enabled", "money_movement_enabled", "execution_authority",
    "release_approved",
})
_DIGEST = re.compile(r"[0-9a-f]{64}")
_INSTANT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_COMMON = {
    "schema", "source", "source_record_id", "market_kind",
    "instrument_type", "instrument_id", "event_id", "underlying",
    "expiry_at", "settlement_terms_sha256", "quote_at", "ingested_at",
    "release_at", "report_as_of_at", "revision", "metrics", "provenance_url",
}
_METRICS = {
    "bid", "ask", "last", "volume", "liquidity_usd", "open_interest",
    "basis_bps", "funding_rate", "implied_volatility", "metric_value",
    "metric_unit",
}
_QUOTED = frozenset({"OPTION", "FUTURE", "PERPETUAL", "EVENT_CONTRACT"})
_REPORTS = frozenset({"POSITION_REPORT", "OPTIONS_ACTIVITY", "RATE_EXPECTATION"})


_SOURCES = (
    dict(source="CFTC_COT", family="AGGREGATE_DERIVATIVES",
         allowed=("POSITION_REPORT",), cadence="WEEKLY_RELEASE_AWARE",
         official_url="https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm",
         hosts=("www.cftc.gov", "publicreporting.cftc.gov"),
         limitations="Aggregate reported positions; revisions and release lag require review."),
    dict(source="CFTC_SWAPS", family="AGGREGATE_DERIVATIVES",
         allowed=("POSITION_REPORT",), cadence="WEEKLY_RELEASE_AWARE",
         official_url="https://www.cftc.gov/MarketReports/SwapsReports/index.htm",
         hosts=("www.cftc.gov", "publicreporting.cftc.gov"),
         limitations="Aggregate swaps reporting; not an executable quote or complete venue view."),
    dict(source="CBOE_OPTIONS", family="OPTIONS",
         allowed=("OPTION", "OPTIONS_ACTIVITY"), cadence="SOURCE_SPECIFIC",
         official_url="https://www.cboe.com/us/options/market_statistics/",
         hosts=("www.cboe.com", "cdn.cboe.com"),
         limitations="Public statistics and quotes require timestamp, liquidity and contract checks."),
    dict(source="CME_FUTURES", family="FUTURES",
         allowed=("FUTURE",), cadence="SOURCE_SPECIFIC",
         official_url="https://www.cmegroup.com/market-data.html",
         hosts=("www.cmegroup.com",),
         limitations="Public availability and redistribution terms vary by dataset and page."),
    dict(source="CME_RATE_EXPECTATIONS", family="RATE_EXPECTATIONS",
         allowed=("RATE_EXPECTATION",), cadence="SOURCE_SPECIFIC",
         official_url="https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool.html",
         hosts=("www.cmegroup.com",),
         limitations="Model-derived rate expectations are research context, not calibrated forecasts."),
    dict(source="DERIBIT_PUBLIC", family="CRYPTO_DERIVATIVES",
         allowed=("OPTION", "FUTURE", "PERPETUAL"), cadence="BOUNDED_POLLING_ONLY",
         official_url="https://docs.deribit.com/",
         hosts=("docs.deribit.com", "www.deribit.com", "test.deribit.com"),
         limitations="Public venue data; jurisdiction, counterparty and liquidation risks remain."),
    dict(source="KALSHI_PUBLIC", family="EVENT_MARKETS",
         allowed=("EVENT_CONTRACT",), cadence="BOUNDED_POLLING_ONLY",
         official_url="https://docs.kalshi.com/",
         hosts=("docs.kalshi.com", "api.elections.kalshi.com", "api.kalshi.com"),
         limitations="Resolution terms and eligibility require independent review; no wagering."),
    dict(source="POLYMARKET_PUBLIC", family="EVENT_MARKETS",
         allowed=("EVENT_CONTRACT",), cadence="BOUNDED_POLLING_ONLY",
         official_url="https://docs.polymarket.com/",
         hosts=("docs.polymarket.com", "gamma-api.polymarket.com", "clob.polymarket.com"),
         limitations="Prices are noisy sentiment, not calibrated probabilities; no wagering."),
)
_BY_SOURCE = {row["source"]: row for row in _SOURCES}


def _authority_false():
    return dict(
        operator_signal_enabled=False,
        paper_orders_enabled=False,
        live_orders_enabled=False,
        event_wagering_enabled=False,
        money_movement_enabled=False,
        execution_authority=False,
        release_approved=False,
    )


def source_status():
    """Return static capability status; never probes a provider."""
    return {
        "mode": "READ_ONLY_DERIVATIVE_EVENT_SOURCE_STATUS",
        "sources": [
            {
                "source": row["source"],
                "family": row["family"],
                "status": "UNAVAILABLE",
                "freshness": "UNAVAILABLE",
                "last_observed_at": None,
                "cadence": row["cadence"],
                "provenance_url": row["official_url"],
                "limitations": row["limitations"],
            }
            for row in _SOURCES
        ],
        "continuous_feed": False,
        "provider_requests_performed": 0,
        "development_cadence_is_production_feed_cadence": False,
        "notice": (
            "No provider has been queried. Source rows are unavailable until "
            "a separately authorized adapter supplies fresh reviewable evidence."
        ),
        **_authority_false(),
    }


def _text(value, *, maximum=256, optional=False):
    if value is None and optional:
        return None
    if type(value) is not str or not value or len(value) > maximum:
        raise ValueError("INVALID_TEXT")
    if value != value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError("INVALID_TEXT")
    return value


def _time(value, reason, *, optional=False):
    if value is None and optional:
        return None
    if type(value) is not str or not _INSTANT.fullmatch(value):
        raise ValueError(reason)
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError(reason) from exc


def _number(value, reasons, *, optional=False):
    if value is None and optional:
        return None
    if type(value) is not str or not value or len(value) > 64:
        reasons.add("INVALID_NUMERIC_VALUE")
        return None
    try:
        result = Decimal(value)
    except (InvalidOperation, ValueError):
        reasons.add("INVALID_NUMERIC_VALUE")
        return None
    if not result.is_finite():
        reasons.add("INVALID_NUMERIC_VALUE")
        return None
    digits = result.as_tuple().digits
    if (len(digits) > 40 or result.as_tuple().exponent < -18 or
            (result != 0 and not -18 <= result.adjusted() <= 30)):
        reasons.add("INVALID_NUMERIC_VALUE")
        return None
    return result


def _official_url(source, value, reasons):
    try:
        value = _text(value, maximum=512)
        parsed = urlsplit(value)
    except (ValueError, TypeError):
        reasons.add("INVALID_PROVENANCE")
        return None
    if (parsed.scheme != "https" or parsed.username is not None or parsed.password is not None
            or parsed.hostname not in _BY_SOURCE[source]["hosts"] or parsed.fragment):
        reasons.add("INVALID_PROVENANCE")
        return None
    return value


def _rejected(reasons, *, source=None, identity=None, settlement=None,
              expiry_at=None, quote_at=None, ingested_at=None, release_at=None,
              report_as_of_at=None, provenance=None):
    return {
        "mode": "DERIVATIVE_EVENT_OBSERVATION_REVIEW",
        "schema": SCHEMA,
        "status": "REJECTED",
        "reasons": sorted(reasons or {"INVALID_OBSERVATION"}),
        "source": source,
        "identity": identity,
        "settlement_terms_sha256": settlement,
        "expiry_at": expiry_at,
        "quote_at": quote_at,
        "ingested_at": ingested_at,
        "release_at": release_at,
        "report_as_of_at": report_as_of_at,
        "provenance_url": provenance,
        "observation_class": None,
        "quote_age_seconds": None,
        "spread_bps": None,
        "funding_rate": None,
        "metrics": None,
        "accepted_for_council_review": False,
        "validated_research_signal": False,
        "price_is_calibrated_probability": False,
        "historical_result_is_future_profit_prediction": False,
        **_authority_false(),
    }


def review_observation(raw, *, now, max_age_seconds=900):
    """Validate one supplied record and return a sanitized research receipt."""
    reasons = set()
    if (type(raw) is not dict or any(type(key) is not str for key in raw)
            or set(raw) != _COMMON):
        return _rejected({"INVALID_OBSERVATION_SCHEMA"})
    if raw.get("schema") != SCHEMA:
        return _rejected({"INVALID_OBSERVATION_SCHEMA"})
    if type(max_age_seconds) is not int or isinstance(max_age_seconds, bool) or not 1 <= max_age_seconds <= 604800:
        return _rejected({"INVALID_FRESHNESS_POLICY"})

    source = raw.get("source")
    if type(source) is not str or source not in _BY_SOURCE:
        return _rejected({"UNSUPPORTED_SOURCE"})
    source_policy = _BY_SOURCE[source]
    instrument_type = raw.get("instrument_type")
    if type(instrument_type) is not str or instrument_type not in source_policy["allowed"]:
        reasons.add("SOURCE_INSTRUMENT_MISMATCH")
    market_kind = raw.get("market_kind")
    expected_market = "EVENT_CONTRACT" if instrument_type == "EVENT_CONTRACT" else "DERIVATIVE"
    if market_kind != expected_market:
        reasons.add("MARKET_KIND_MISMATCH")

    try:
        source_record_id = _text(raw.get("source_record_id"), maximum=256)
        instrument_id = _text(raw.get("instrument_id"), maximum=128)
        underlying = _text(raw.get("underlying"), maximum=64)
    except ValueError:
        source_record_id = instrument_id = underlying = None
        reasons.add("INVALID_IDENTITY")
    event_id = raw.get("event_id")
    if instrument_type == "EVENT_CONTRACT":
        try:
            event_id = _text(event_id, maximum=128)
        except ValueError:
            event_id = None
            reasons.add("INVALID_EVENT_ID")
    elif event_id is not None:
        reasons.add("UNEXPECTED_EVENT_ID")

    identity = {
        "market_kind": market_kind,
        "instrument_type": instrument_type,
        "instrument_id": instrument_id,
        "event_id": event_id,
        "underlying": underlying,
    }

    settlement = raw.get("settlement_terms_sha256")
    if type(settlement) is not str or not _DIGEST.fullmatch(settlement):
        reasons.add("INVALID_SETTLEMENT_TERMS")
        settlement = None

    try:
        quote = _time(raw.get("quote_at"), "INVALID_QUOTE_TIME")
    except ValueError as exc:
        reasons.add(str(exc)); quote = None
    try:
        ingested = _time(raw.get("ingested_at"), "INVALID_INGESTION_TIME")
    except ValueError as exc:
        reasons.add(str(exc)); ingested = None
    try:
        release = _time(raw.get("release_at"), "INVALID_RELEASE_TIME", optional=True)
    except ValueError as exc:
        reasons.add(str(exc)); release = None
    try:
        report_as_of = _time(
            raw.get("report_as_of_at"), "INVALID_REPORT_AS_OF_TIME",
            optional=True)
    except ValueError as exc:
        reasons.add(str(exc)); report_as_of = None
    try:
        current = _time(now, "INVALID_REVIEW_TIME")
    except ValueError as exc:
        reasons.add(str(exc)); current = None

    age = None
    if quote is not None and current is not None:
        age = int((current - quote).total_seconds())
        if age < 0:
            reasons.add("QUOTE_FROM_FUTURE")
        elif age > max_age_seconds:
            reasons.add("STALE_QUOTE")
    if quote is not None and ingested is not None and ingested < quote:
        reasons.add("INGESTION_PRECEDES_QUOTE")
    if current is not None and ingested is not None and ingested > current:
        reasons.add("INGESTION_FROM_FUTURE")
    if release is not None and quote is not None and release > quote:
        reasons.add("LOOKAHEAD_RELEASE_TIME")
    if instrument_type in _REPORTS and release is None:
        reasons.add("MISSING_RELEASE_TIME")
    if instrument_type in _REPORTS:
        if report_as_of is None:
            reasons.add("MISSING_REPORT_AS_OF_TIME")
        elif release is not None and report_as_of > release:
            reasons.add("REPORT_AS_OF_AFTER_RELEASE")
    elif report_as_of is not None:
        reasons.add("UNEXPECTED_REPORT_AS_OF_TIME")

    expiry = raw.get("expiry_at")
    if instrument_type in {"OPTION", "FUTURE", "EVENT_CONTRACT"}:
        try:
            expiry_value = _time(expiry, "MISSING_EXPIRY")
            if current is not None and expiry_value <= current:
                reasons.add("EXPIRED_INSTRUMENT")
        except ValueError:
            reasons.add("MISSING_EXPIRY")
    elif expiry is not None:
        reasons.add("UNEXPECTED_EXPIRY")

    revision = raw.get("revision")
    if type(revision) is not str or revision not in {"INITIAL", "CORRECTED", "REVISED"}:
        reasons.add("INVALID_REVISION")
    provenance = _official_url(source, raw.get("provenance_url"), reasons)

    metrics = raw.get("metrics")
    if (type(metrics) is not dict or any(type(key) is not str for key in metrics)
            or set(metrics) != _METRICS):
        reasons.add("INVALID_METRICS_SCHEMA")
        metrics = {key: None for key in _METRICS}

    spread = funding = None
    normalized_metrics = {key: None for key in _METRICS}
    observation_class = None
    if instrument_type in _QUOTED:
        bid = _number(metrics.get("bid"), reasons)
        ask = _number(metrics.get("ask"), reasons)
        last = _number(metrics.get("last"), reasons)
        volume = _number(metrics.get("volume"), reasons)
        liquidity = _number(metrics.get("liquidity_usd"), reasons)
        open_interest = _number(metrics.get("open_interest"), reasons)
        if any(value is not None and value < 0 for value in (bid, ask, last, volume, liquidity, open_interest)):
            reasons.add("NEGATIVE_MARKET_METRIC")
        for name, parsed in (("bid", bid), ("ask", ask), ("last", last),
                             ("volume", volume), ("liquidity_usd", liquidity),
                             ("open_interest", open_interest)):
            normalized_metrics[name] = None if parsed is None else str(parsed)
        if volume is not None and liquidity is not None and (volume <= 0 or liquidity < 1000):
            reasons.add("ILLIQUID_OBSERVATION")
        if None not in (bid, ask, last):
            if bid > ask:
                reasons.add("CROSSED_MARKET")
            elif not bid <= last <= ask:
                reasons.add("LAST_OUTSIDE_MARKET")
            elif bid + ask <= 0:
                reasons.add("INVALID_MARKET_MID")
            else:
                with localcontext() as context:
                    context.prec = 40
                    spread = (ask - bid) * Decimal(20000) / (ask + bid)
                maximum = Decimal(1000 if instrument_type == "EVENT_CONTRACT" else 100)
                if spread > maximum:
                    reasons.add("SPREAD_TOO_WIDE")
        if instrument_type == "EVENT_CONTRACT":
            observation_class = "EVENT_CONTRACT_SENTIMENT"
            if any(value is not None and not Decimal(0) <= value <= Decimal(1) for value in (bid, ask, last)):
                reasons.add("EVENT_PRICE_OUT_OF_RANGE")
            if any(metrics.get(name) is not None for name in ("basis_bps", "funding_rate", "implied_volatility", "metric_value", "metric_unit")):
                reasons.add("EVENT_DERIVATIVE_METRICS_FORBIDDEN")
        else:
            observation_class = "DERIVATIVE_QUOTE"
            basis = _number(metrics.get("basis_bps"), reasons, optional=True)
            funding = _number(metrics.get("funding_rate"), reasons, optional=True)
            implied = _number(metrics.get("implied_volatility"), reasons, optional=True)
            normalized_metrics["basis_bps"] = None if basis is None else str(basis)
            normalized_metrics["funding_rate"] = None if funding is None else str(funding)
            normalized_metrics["implied_volatility"] = None if implied is None else str(implied)
            if instrument_type == "OPTION" and (implied is None or implied <= 0 or implied > 10):
                reasons.add("MISSING_IMPLIED_VOLATILITY")
            if instrument_type == "FUTURE" and basis is None:
                reasons.add("MISSING_FUTURES_BASIS")
            if instrument_type == "PERPETUAL" and funding is None:
                reasons.add("MISSING_FUNDING_RATE")
            if instrument_type != "PERPETUAL" and metrics.get("funding_rate") is not None:
                reasons.add("UNEXPECTED_FUNDING_RATE")
    elif instrument_type in _REPORTS:
        observation_class = "AGGREGATE_DERIVATIVE_REPORT"
        forbidden = ("bid", "ask", "last", "volume", "liquidity_usd",
                     "basis_bps", "funding_rate", "implied_volatility")
        if any(metrics.get(name) is not None for name in forbidden):
            reasons.add("REPORT_QUOTE_METRICS_FORBIDDEN")
        open_interest = _number(metrics.get("open_interest"), reasons)
        metric_value = _number(metrics.get("metric_value"), reasons)
        try:
            metric_unit = _text(metrics.get("metric_unit"), maximum=64)
        except ValueError:
            metric_unit = None
            reasons.add("INVALID_METRIC_UNIT")
        normalized_metrics["open_interest"] = None if open_interest is None else str(open_interest)
        normalized_metrics["metric_value"] = None if metric_value is None else str(metric_value)
        normalized_metrics["metric_unit"] = metric_unit
        if open_interest is not None and open_interest <= 0:
            reasons.add("ILLIQUID_OBSERVATION")
        if metric_value is None:
            reasons.add("MISSING_REPORT_METRIC")
    else:
        reasons.add("UNSUPPORTED_INSTRUMENT_TYPE")

    if reasons:
        return _rejected(
            reasons, source=source, identity=identity, settlement=settlement,
            expiry_at=raw.get("expiry_at"),
            quote_at=raw.get("quote_at"), ingested_at=raw.get("ingested_at"),
            release_at=raw.get("release_at"),
            report_as_of_at=raw.get("report_as_of_at"), provenance=provenance,
        )
    return {
        "mode": "DERIVATIVE_EVENT_OBSERVATION_REVIEW",
        "schema": SCHEMA,
        "status": "CURRENT",
        "reasons": [],
        "source": source,
        "source_record_id": source_record_id,
        "identity": identity,
        "settlement_terms_sha256": settlement,
        "expiry_at": raw["expiry_at"],
        "quote_at": raw["quote_at"],
        "ingested_at": raw["ingested_at"],
        "release_at": raw["release_at"],
        "report_as_of_at": raw["report_as_of_at"],
        "revision": revision,
        "provenance_url": provenance,
        "observation_class": observation_class,
        "quote_age_seconds": age,
        "spread_bps": None if spread is None else str(spread),
        "funding_rate": None if funding is None else str(funding),
        "metrics": normalized_metrics,
        "accepted_for_council_review": True,
        "validated_research_signal": False,
        "price_is_calibrated_probability": False,
        "historical_result_is_future_profit_prediction": False,
        "limitations": (
            "Supplied public-data evidence only. Local validation does not attest "
            "source completeness, legal eligibility, resolution, liquidity, fills, "
            "performance, profitability or future outcomes."
        ),
        **_authority_false(),
    }


def review_council_bundle(observations, *, now, resolution_terms_comparable,
                          sources_independent, revisions_checked,
                          correlated_exposure_reviewed, confidence,
                          max_age_seconds=900):
    """Re-review raw evidence for Council; a verdict never grants an action."""
    reasons = set()
    if (type(observations) not in (list, tuple) or
            not 2 <= len(observations) <= 8):
        reasons.add("INVALID_BUNDLE_SIZE")
        observations = ()
    valid = []
    for observation in observations:
        receipt = review_observation(
            observation, now=now, max_age_seconds=max_age_seconds)
        if (receipt.get("status") != "CURRENT" or
                receipt.get("accepted_for_council_review") is not True):
            reasons.add("UNACCEPTED_OBSERVATION")
        else:
            valid.append(receipt)
    sources = {row.get("source") for row in valid}
    if len(sources) != len(valid) or len(sources) < 2:
        reasons.add("SOURCES_NOT_INDEPENDENT")
    if sources_independent is not True:
        reasons.add("SOURCE_INDEPENDENCE_REVIEW_REQUIRED")
    if resolution_terms_comparable is not True:
        reasons.add("RESOLUTION_COMPARABILITY_REVIEW_REQUIRED")
    if revisions_checked is not True:
        reasons.add("REVISION_REVIEW_REQUIRED")
    if correlated_exposure_reviewed is not True:
        reasons.add("CORRELATED_EXPOSURE_REVIEW_REQUIRED")
    terms = {row.get("settlement_terms_sha256") for row in valid}
    if len(terms) != 1:
        reasons.add("SETTLEMENT_TERMS_MISMATCH")
    scopes = {
        (
            (row.get("identity") or {}).get("market_kind"),
            (row.get("identity") or {}).get("instrument_type"),
            (row.get("identity") or {}).get("instrument_id"),
            (row.get("identity") or {}).get("event_id"),
            (row.get("identity") or {}).get("underlying"),
            row.get("expiry_at"),
        )
        for row in valid
    }
    if len(scopes) != 1:
        reasons.add("OBSERVATION_SCOPE_MISMATCH")
    if (len(valid) >= 2 and len(terms) == 1 and len(scopes) == 1 and
            all((row.get("identity") or {}).get("instrument_type") in _QUOTED
                for row in valid)):
        bids = [Decimal(row["metrics"]["bid"]) for row in valid]
        asks = [Decimal(row["metrics"]["ask"]) for row in valid]
        if max(bids) > min(asks):
            reasons.add("CONTRADICTORY_QUOTE_INTERVALS")
    parsed_confidence = _number(confidence, reasons)
    if parsed_confidence is None or not Decimal(0) <= parsed_confidence <= Decimal(1):
        reasons.add("INVALID_CONFIDENCE")
    passed = not reasons
    source_ids = sorted(sources)
    evidence_sha256 = None
    if passed:
        normalized = sorted(
            valid,
            key=lambda row: json.dumps(
                row, sort_keys=True, separators=(",", ":"), ensure_ascii=True),
        )
        evidence = {
            "schema": COUNCIL_EVIDENCE_SCHEMA,
            "observations": normalized,
            "review_policy": {
                "reviewed_at": now,
                "max_age_seconds": max_age_seconds,
                "resolution_terms_comparable": resolution_terms_comparable,
                "sources_independent": sources_independent,
                "revisions_checked": revisions_checked,
                "correlated_exposure_reviewed": correlated_exposure_reviewed,
                "confidence": str(parsed_confidence),
            },
        }
        evidence_sha256 = hashlib.sha256(json.dumps(
            evidence, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")).hexdigest()
    return {
        "schema": COUNCIL_RECEIPT_SCHEMA,
        "mode": "DERIVATIVE_EVENT_COUNCIL_REVIEW",
        "status": "VALIDATED_RESEARCH_ONLY" if passed else "REVIEW_REQUIRED",
        "reasons": sorted(reasons),
        "source_count": len(sources),
        "source_ids": source_ids,
        "observation_count": len(valid),
        "reviewed_at": now,
        "confidence": None if parsed_confidence is None else str(parsed_confidence),
        "evidence_sha256": evidence_sha256,
        "validated_research_signal": passed,
        "price_is_calibrated_probability": False,
        "historical_result_is_future_profit_prediction": False,
        "limitations": (
            "Comparable supplied observations remain research context. A Council "
            "review cannot authorize an order, wager, funds movement or release."
        ),
        **_authority_false(),
    }


def verify_council_receipt(receipt, observations, *, now,
                           resolution_terms_comparable,
                           sources_independent, revisions_checked,
                           correlated_exposure_reviewed, confidence,
                           max_age_seconds=900):
    """Reconstruct one Council receipt; verification never grants authority."""
    expected = review_council_bundle(
        observations, now=now,
        resolution_terms_comparable=resolution_terms_comparable,
        sources_independent=sources_independent,
        revisions_checked=revisions_checked,
        correlated_exposure_reviewed=correlated_exposure_reviewed,
        confidence=confidence, max_age_seconds=max_age_seconds,
    )
    if (type(receipt) is not dict or
            set(receipt) != _VERIFIER_COUNCIL_RECEIPT_KEYS or
            type(expected) is not dict or
            set(expected) != _VERIFIER_COUNCIL_RECEIPT_KEYS):
        reasons = ["UNEXPECTED_COUNCIL_RECEIPT_SCHEMA"]
    elif expected["status"] != "VALIDATED_RESEARCH_ONLY":
        reasons = ["UNVALIDATED_COUNCIL_RECEIPT"]
    elif receipt != expected:
        reasons = ["COUNCIL_RECEIPT_MISMATCH"]
    else:
        reasons = []
    passed = not reasons
    receipt_sha256 = None
    if passed:
        receipt_sha256 = hashlib.sha256(json.dumps(
            receipt, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True,
        ).encode("ascii")).hexdigest()
    return {
        "schema": "nexus.derivative-event-council-verification.v1",
        "mode": "DERIVATIVE_EVENT_COUNCIL_RECEIPT_VERIFICATION",
        "status": "VERIFIED_RESEARCH_ONLY" if passed else "REJECTED",
        "reasons": reasons,
        "council_receipt_verified": passed,
        "evidence_sha256": expected["evidence_sha256"] if passed else None,
        "receipt_sha256": receipt_sha256,
        "validated_research_signal": passed,
        "limitations": (
            "Exact local reconstruction only. Verification does not attest a "
            "provider, source completeness, legal eligibility, performance, "
            "profitability or future outcomes and grants no action authority."
        ),
        **_authority_false(),
    }


def review_replay_window(observations, *, split_at, reviewed_at,
                         max_observations=1000):
    """Revalidate raw observations for a bounded, ingestion-time replay split.

    Historical rows are reviewed at their recorded ingestion time so later
    source revisions cannot be backfilled into the training window.  This is
    admission evidence only; it computes no return, probability or order.
    """
    reasons = set()
    if (type(max_observations) is not int or isinstance(max_observations, bool)
            or not 2 <= max_observations <= 10000):
        reasons.add("INVALID_REPLAY_BOUND")
        maximum = 0
    else:
        maximum = max_observations
    if type(observations) not in (list, tuple):
        reasons.add("INVALID_REPLAY_OBSERVATIONS")
        rows = ()
    else:
        rows = observations
        if not 2 <= len(rows) <= maximum:
            reasons.add("INVALID_REPLAY_SIZE")

    try:
        split = _time(split_at, "INVALID_SPLIT_TIME")
    except ValueError as exc:
        reasons.add(str(exc))
        split = None
    try:
        reviewed = _time(reviewed_at, "INVALID_REVIEW_TIME")
    except ValueError as exc:
        reasons.add(str(exc))
        reviewed = None
    if split is not None and reviewed is not None and split >= reviewed:
        reasons.add("INVALID_TIME_SPLIT")

    # Envelope and policy failures must bound work before any per-row parsing.
    # FastAPI has already parsed the JSON body, but no untrusted element is
    # normalized until the caller-provided cap and clocks are coherent.
    if reasons:
        rows = ()

    receipts = []
    ingestion_times = []
    availability_versions = {}
    observed_records = set()
    for row in rows:
        sequence_identity = None
        revision = row.get("revision") if type(row) is dict else None
        if (type(row) is dict and
                all(type(key) is str for key in row) and
                set(row) == _COMMON and type(revision) is str and
                revision in ("INITIAL", "CORRECTED", "REVISED")):
            source = row.get("source")
            try:
                source_record_id = _text(
                    row.get("source_record_id"), maximum=256)
            except ValueError:
                pass
            else:
                if type(source) is str and source in _BY_SOURCE:
                    sequence_identity = (source, source_record_id)
        ingestion_value = row.get("ingested_at") if type(row) is dict else None
        try:
            ingestion = _time(ingestion_value, "INVALID_INGESTION_TIME")
        except ValueError:
            ingestion = None
        if ingestion is not None:
            if ingestion_times and ingestion < ingestion_times[-1]:
                reasons.add("NON_MONOTONIC_INGESTION")
            ingestion_times.append(ingestion)
            if reviewed is not None and ingestion > reviewed:
                reasons.add("OBSERVATION_AFTER_REVIEW")

        receipt = review_observation(
            row,
            now=ingestion_value,
        )
        if sequence_identity is not None:
            if (revision == "INITIAL" and
                    sequence_identity in observed_records):
                reasons.add("INVALID_REVISION_SEQUENCE")
            elif (revision != "INITIAL" and
                    sequence_identity not in observed_records):
                reasons.add("INVALID_REVISION_SEQUENCE")
        if (receipt.get("status") != "CURRENT" or
                receipt.get("accepted_for_council_review") is not True):
            reasons.add("UNACCEPTED_OBSERVATION")
            continue
        receipts.append(receipt)
        record_identity = (receipt["source"], receipt["source_record_id"])
        observed_records.add(record_identity)
        availability_identity = (
            receipt["source"], receipt["source_record_id"],
            receipt["ingested_at"],
        )
        previous = availability_versions.get(availability_identity)
        if previous is not None:
            reasons.add(
                "DUPLICATE_OBSERVATION" if previous == receipt
                else "CONFLICTING_OBSERVATION_VERSION")
        else:
            availability_versions[availability_identity] = receipt

    training_count = evaluation_count = 0
    if split is not None:
        for receipt in receipts:
            ingestion = _time(receipt["ingested_at"], "INVALID_INGESTION_TIME")
            if ingestion <= split:
                training_count += 1
            else:
                evaluation_count += 1
        if training_count == 0:
            reasons.add("EMPTY_TRAINING_WINDOW")
        if evaluation_count == 0:
            reasons.add("EMPTY_EVALUATION_WINDOW")

    passed = not reasons
    digest = None
    if passed:
        serialized = json.dumps(
            receipts, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
        digest = hashlib.sha256(serialized).hexdigest()
    quote_times = [receipt["quote_at"] for receipt in receipts]
    return {
        "mode": "DERIVATIVE_EVENT_OFFLINE_REPLAY_REVIEW",
        "status": "ACCEPTED_OFFLINE_REPLAY" if passed else "REJECTED",
        "reasons": sorted(reasons),
        "split_at": split_at if split is not None else None,
        "reviewed_at": reviewed_at if reviewed is not None else None,
        "split_basis": "INGESTED_AT",
        "observation_count": len(receipts),
        "training_count": training_count,
        "evaluation_count": evaluation_count,
        "source_count": len({receipt["source"] for receipt in receipts}),
        "earliest_quote_at": min(quote_times) if quote_times else None,
        "latest_quote_at": max(quote_times) if quote_times else None,
        "dataset_sha256": digest,
        "accepted_for_research_replay": passed,
        "validated_research_signal": False,
        "provider_requests_performed": 0,
        "continuous_feed": False,
        "price_is_calibrated_probability": False,
        "historical_result_is_future_profit_prediction": False,
        "limitations": (
            "Offline supplied-data admission only. The digest does not attest "
            "provider source, completeness, legal eligibility, fills, edge, "
            "performance, profitability or future outcomes."
        ),
        **_authority_false(),
    }
