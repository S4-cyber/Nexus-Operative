"""Review-only next steps from a freshly computed paper Council and evidence audit."""

RULES = (
    ("KEEP_HALTED", "Keep the halt in place and inspect the stop record.",
     "HALT_ASSERTED_OR_UNKNOWN"),
    ("RECONCILE", "Compare the paper account snapshot with the local journal.",
     "UNRECONCILED_ACCOUNT"),
    ("CHECK_RISK", "Review loss limits, stress tests and total exposure in simulation.",
     "DAILY_LOSS_CUTOFF STRESS_LOSS_LIMIT EXPOSURE_LIMIT INVALID_CAPITAL NONPOSITIVE_EQUITY NONPOSITIVE_PROPOSED_NOTIONAL"),
    ("REFRESH_DATA", "Check quote time, venue, eligibility and source history.",
     "STALE_QUOTE MARKET_ELIGIBILITY_UNVERIFIED NO_TRUSTED_DATA_PROVENANCE HISTORICAL_ONLY_NOT_LIVE"),
    ("CHECK_HOLDOUT", "Inspect sample separation and rerun the held-out period with costs included.",
     "INSUFFICIENT_PRICE_HISTORY INSUFFICIENT_HOLDOUT_TRADES NO_POSITIVE_HOLDOUT_EVIDENCE "
     "INSUFFICIENT_SEPARATION HOLDOUT_SAMPLE_INCONSISTENT NONPOSITIVE_HISTORY_OBSERVATIONS NONPOSITIVE_OUT_OF_SAMPLE_TRADES"),
    ("CHALLENGE_EDGE", "Check for leakage, outliers and unit conversion errors.",
     "IMPLAUSIBLE_EDGE_REQUIRES_REVIEW"),
    ("REPRICE_COSTS", "Recalculate spread, round-trip fees and slippage on the same observation.",
     "HIGH_TRADING_FRICTION ESTIMATED_EDGE_INSUFFICIENT"),
    ("VERIFY_PROVENANCE", "Obtain independent quote provenance and observation time.",
     "NO_INDEPENDENT_QUOTE_ATTESTATION QUOTE_PROVENANCE_MISMATCH QUOTE_SUPPLIED_BY_CALLER_NOT_ATTESTED "
     "SELF_ATTESTED_VERIFICATION_NOT_ACCEPTED"),
    ("VERIFY_HOLDOUT", "Verify holdout data and reproduction records independently.",
     "NO_INDEPENDENT_HOLDOUT_PROVENANCE"),
)


def research_queue(result, audit):
    """Only trusted in-process results. Never accept instructions or paths from a model."""
    if (not result.get("evidence_sha256") or result["evidence_sha256"] != audit.get("evidence_sha256")
            or result["governor_decision"] != "NO_ORDER_AUTHORITY"
            or result["automatic_paper_orders_enabled"] is not False
            or result["live_orders_enabled"] is not False or audit["live_orders_enabled"] is not False):
        raise ValueError("Council and audit scope mismatch")
    reasons = set(audit["reasons"])
    for specialist in result["specialists"]:
        reasons.update(specialist["reasons"])
    tasks = []
    for name, instruction, codes in RULES:
        matched = sorted(reasons.intersection(codes.split()))
        if matched:
            tasks.append(dict(task=name, instruction=instruction, reasons=matched))
            reasons.difference_update(matched)
    if reasons or not tasks:
        index = 0
        while index < len(tasks) and tasks[index]["task"] in ("KEEP_HALTED", "RECONCILE"):
            index += 1
        tasks.insert(index, dict(task="MANUAL_REVIEW", instruction="Review the evidence and unresolved checks.",
                                reasons=sorted(reasons)))
    return tasks

