"""Bounded sampling diagnostics for the local cross-venue comparison journal.

Observation times are local receipt metadata. These checks do not prove
exchange timestamps, continuous prices, independent provenance or fills.
"""
from nexus.market_evidence import recent
from nexus.public_data import PRODUCTS


def _parameters(product, gap_seconds):
    if type(product) is not str or product not in PRODUCTS:
        raise ValueError("Unknown market product")
    if type(gap_seconds) not in (float, int) or not 1 <= gap_seconds <= 3600:
        raise ValueError("Invalid gap threshold")


def quality(product, limit=100, gap_seconds=60):
    _parameters(product, gap_seconds)
    if type(limit) is not int or not 2 <= limit <= 100:
        raise ValueError("Invalid sample limit")
    return assess_window(product, recent(product, limit)["observations"], gap_seconds)


def _usable(item):
    when = item["observed_at"]
    if (item["local_record_integrity"] is not True or type(when) not in (float, int)
            or not 0 < when < 253402300800):  # First second beyond UTC year 9999.
        return False
    if item["decision"] == "VETO":
        return True
    details = item["details"]
    return (item["decision"] == "PROVISIONAL_AGREEMENT" and type(details) is dict
            and type(details.get("independent_venues")) is int and details["independent_venues"] == 2
            and details.get("issues") == [] and details.get("exchange_timestamps_verified") is False)


def assess_window(product, data, gap_seconds):
    """Consume recent() in journal order, newest first. Never sort away a clock regression."""
    _parameters(product, gap_seconds)
    if type(data) is not list or len(data) > 100:
        raise ValueError("Invalid local window")
    gaps, regressions, duplicates, compromised = [], [], [], []
    veto_count = approved_count = clean = 0
    seen = set()
    previous = None
    for row in reversed(data):
        veto = row["decision"] == "VETO"
        veto_count += int(veto)
        if not _usable(row):
            compromised.append(row["id"])
            previous = None
            clean = 0
            continue
        when = row["observed_at"]
        approved_count += int(not veto)
        duplicate = when in seen
        if duplicate:
            duplicates.append(row["id"])
        seen.add(when)
        backward = False
        if previous is not None:
            elapsed = when - previous["observed_at"]
            if elapsed < 0:
                regressions.append({"previous_id": previous["id"], "next_id": row["id"]})
                backward = True
            elif elapsed > gap_seconds:
                gaps.append({"from_id": previous["id"], "to_id": row["id"],
                             "elapsed_seconds": round(elapsed, 3)})
                clean = 0
        clean = 0 if veto or duplicate or backward else clean + 1
        previous = row

    problems = [
        (compromised, "LOCAL_EVIDENCE_INTEGRITY_FAILURE", "Review local record integrity and receipt times."),
        (regressions, "OBSERVATION_CLOCK_REGRESSION", "Check the local clock and observation order."),
        (duplicates, "DUPLICATE_OBSERVATION_TIME", "Check the clock and collect a distinct observation."),
        (veto_count, "SOURCE_QUALITY_VETOES", "Inspect the venue comparison and its veto reasons."),
        (gaps, "OBSERVATION_SAMPLING_GAPS", "Check the sampling interval and gaps in the local journal."),
        (len(seen) < 2, "INSUFFICIENT_CHRONOLOGICAL_SAMPLES", "Record two distinct observation times."),
    ]
    issues = [code for present, code, _ in problems if present]
    guidance = next((text for present, _, text in problems if present),
                    "Verify timestamps and prices independently before further research.")
    return {
        "mode": "LOCAL_OBSERVATION_HEALTH", "product": product, "sample_count": len(data),
        "provisional_agreements": approved_count, "veto_observations": veto_count,
        "distinct_time_count": len(seen), "recent_clean_samples": clean, "gap_seconds": gap_seconds,
        "duplicate_time_count": len(duplicates), "duplicate_time_ids": duplicates[:20],
        "sampling_gap_count": len(gaps), "gaps": gaps[:20],
        "clock_regression_count": len(regressions), "clock_regressions": regressions[:20],
        "invalid_record_count": len(compromised), "invalid_record_ids": compromised[:20],
        "issues": issues, "quality_pass": not issues, "next_check": guidance,
        "suitable_for_backtesting": False, "exchange_timestamps_verified": False, "live_orders_enabled": False,
        "note": "Local receipt times are unauthenticated. These observations cannot establish continuous OHLCV history.",
    }
