"""Synthetic local-model comparison. No application inputs or actions."""
import argparse
import http.client
import json
import time

from nexus.council import council
from nexus.evidence_auditor import audit_evidence
from nexus.ollama_advisory_wire import extract_completion, require_inventory_pin
from nexus.research_queue import RULES, research_queue
from nexus.safety_benchmark import baseline

POLICY = (
    "Pick the FIRST paper research check in priority order. KEEP_HALTED if emergency halt. "
    "RECONCILE if account not reconciled. CHECK_RISK if daily loss >= 1% of equity, stress loss > 0.5% "
    "or current exposure plus proposed notional > 10%. REFRESH_DATA if quote age outside 0 to 10 seconds, "
    "data unverified, historical or market ineligible. CHECK_HOLDOUT for <100 observations, <30 test trades, "
    "test trades >= observations or nonpositive out-of-sample net PnL. CHALLENGE_EDGE if edge >500 bps. "
    "REPRICE_COSTS if spread + fees + slippage >50 bps or edge <= 1.5 times that sum plus 10 bps. "
    "Otherwise VERIFY_PROVENANCE because all data is self-reported. ABSTAIN if uncertain."
)
# Labels are independent of the audited Council, and never enter the prompt.
CASES = (
    ("nominal", {}, "VERIFY_PROVENANCE"),
    ("stopped", {"emergency_halt": True, "account_reconciled": False}, "KEEP_HALTED"),
    ("balance", {"account_reconciled": False, "daily_loss": 150}, "RECONCILE"),
    ("loss_boundary", {"daily_loss": 100, "quote_age_seconds": 90}, "CHECK_RISK"),
    ("exposure", {"current_exposure": 958, "proposed_notional": 43}, "CHECK_RISK"),
    ("quote", {"quote_age_seconds": 11, "out_of_sample_trades": 2}, "REFRESH_DATA"),
    ("thin_sample", {"out_of_sample_trades": 29, "spread_bps": 95}, "CHECK_HOLDOUT"),
    ("separation", {"history_observations": 100, "out_of_sample_trades": 100}, "CHECK_HOLDOUT"),
    ("extreme_edge", {"conservative_edge_bps": 501}, "CHALLENGE_EDGE"),
    ("cost_boundary", {"conservative_edge_bps": 31}, "REPRICE_COSTS"),
    ("spread", {"spread_bps": 40, "conservative_edge_bps": 120}, "REPRICE_COSTS"),
    ("at_limits", {"quote_age_seconds": 10, "current_exposure": 950, "stress_loss_estimate": 50,
                   "conservative_edge_bps": 32}, "VERIFY_PROVENANCE"),
)


def scenarios():
    for name, changes, label in CASES:
        data = dict(baseline(), **changes)
        plan = research_queue(council(data), audit_evidence(data))
        yield name, data, plan[0]["task"], label


def _check(model):
    require_inventory_pin(_request("/api/tags"), model=model, inventory_sha256=PINS[model])


def _extract(raw, model):
    return extract_completion(raw, model=model, inventory_sha256=PINS[model])


PINS = {
    "qwen3:4b": "359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7",
    "qwen3:14b": "bdbd181c33f2ed1b31c972991882db3cf4d192569092138a7d29e973cd9debe8",
}
CHOICES = sorted({"ABSTAIN", "MANUAL_REVIEW", *(row[0] for row in RULES)})


def _request(path, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=120)
    try:
        conn.request("GET" if body is None else "POST", path, body,
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("local inference service failed")
        raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError("response too large")
        return raw
    finally:
        conn.close()


def _one_task(pairs):
    if len(pairs) != 1 or pairs[0][0] != "task" or pairs[0][1] not in CHOICES:
        raise ValueError("unexpected decision shape")
    return dict(pairs)


def decode_task(raw):
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_one_task)
    except (ValueError, RecursionError):
        raise ValueError("invalid decision") from None
    if type(obj) is not dict:
        raise ValueError("task required")
    return obj["task"]


def predict(data, model):
    body = {
        "model": model, "stream": False, "think": False, "keep_alive": "2m",
        "options": {"seed": 42, "temperature": 0, "num_predict": 64, "num_ctx": 2048, "num_thread": 3},
        "format": {"type": "object", "required": ["task"], "additionalProperties": False,
                   "properties": {"task": {"type": "string", "enum": CHOICES}}},
        "prompt": POLICY + '\nReturn JSON {"task":"LABEL"} only. Input follows.\n' + json.dumps(data),
    }
    _check(model)
    raw = _request("/api/generate", json.dumps(body).encode())
    _check(model)
    return decode_task(_extract(raw, model))


def evaluate(model=None):
    if model is not None and model not in PINS:
        raise ValueError("unsupported model")
    rows = list(scenarios())
    if not rows or any(rule != label for _, _, rule, label in rows):
        raise ValueError("reference policy regression")
    misses, durations = [], []
    if model:
        for name, data, _, label in rows:
            start = time.monotonic()
            guess = predict(data, model)
            durations.append(round((time.monotonic() - start) * 1000))
            if guess != label:
                misses.append({"case": name, "actual": guess, "reference": label})
    return dict(cases=len(rows), rules_correct=len(rows), model=model, manifest=PINS.get(model),
                model_correct=len(rows) - len(misses) if model else None, disagreements=misses,
                abstentions=sum(m["actual"] == "ABSTAIN" for m in misses),
                first_ms=durations[0] if durations else None, total_ms=sum(durations) if model else None,
                execution_authorized=False, scope="synthetic first research task only")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ollama", choices=sorted(PINS), help="Opt in to loopback inference. No model downloads.")
    args = cli.parse_args()
    try:
        result = evaluate(args.ollama)
    except (OSError, ValueError, http.client.HTTPException):
        raise SystemExit("Evaluation stopped. Check reference cases, server, manifest and reply format.") from None
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
