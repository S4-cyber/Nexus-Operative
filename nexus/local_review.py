"""Fixed checklist for an explicit offline second opinion. No external authority."""
import asyncio
import hashlib
import json
import time
from pathlib import Path
from threading import Event

from nexus import gguf_runtime as rt
from nexus.council import council
from nexus.evidence_auditor import audit_evidence
from nexus.local_model_pack import SCHEMA, inspect
from nexus.research_queue import RULES, research_queue
from nexus.safety_benchmark import baseline


def example():
    return dict(baseline(), daily_loss=100, quote_age_seconds=11)


def plan(data):
    if type(data) is not dict or data.keys() != baseline().keys():
        raise ValueError("expected one paper evidence record")
    for key in ("symbol", "data_source"):
        if type(data[key]) is not str or not 1 <= len(data[key]) <= 128:
            raise ValueError("invalid evidence")
    for key in ("emergency_halt", "market_eligible", "account_reconciled", "data_verified"):
        if type(data[key]) is not bool:
            raise ValueError("invalid flag")
    return research_queue(council(data), audit_evidence(data)), data["emergency_halt"] is False


def inspect_weights(directory, spec, halted):
    manifest = {
        "schema": SCHEMA,
        "revision": spec.digest,
        "files": [{"name": spec.filename, "bytes": spec.size, "sha256": spec.digest}],
    }
    raw = json.dumps(manifest, sort_keys=True).encode()
    inspect(
        directory,
        raw,
        hashlib.sha256(raw).hexdigest(),
        approved=True,
        byte_budget=spec.size,
        halt_check=halted,
        timeout_seconds=90,
    )


def permitted(approved, halt_check):
    try:
        return approved is True and rt.halt_state(halt_check) is False
    except PermissionError:
        return False


def inspection_guard(store, immediate, full, *, clock=time.monotonic):
    """Keep local cancellation per read and sample durable external intent every 100 ms.

    Only used during the read-only weight digest. Authority boundaries and
    every worker poll still perform the full external stop check.
    """
    root = Path(store)
    next_scan = 0.0

    def check():
        nonlocal next_scan
        if rt.stopped(root, immediate):
            return True
        now = clock()
        if now >= next_scan:
            if full() is not False:
                return True
            next_scan = now + 0.1
        return False

    return check


def review(data, *, model=None, store=None, approved=False, halt_check=None, immediate_stop=None):
    """Never replace, filter or reorder a deterministic task."""
    tasks, eligible = plan(data)
    result = {
        "tasks": tasks,
        "execution_authorized": False,
        "model": model,
        "highlight": None,
        "status": "rules_only",
    }
    if model is None:
        return result
    result["status"] = "blocked"
    if not eligible or not permitted(approved, halt_check) or model not in rt.MODELS or not store:
        return result
    reasons = {reason for row in tasks for reason in row["reasons"]}
    options = {name: instruction for name, instruction, _ in RULES}
    known = {code for _, _, codes in RULES for code in codes.split()}
    labels = sorted({row["task"] for row in tasks})
    if not reasons or reasons - known or set(labels) - options.keys():
        return result
    # Only allowlisted codes survive projection. No identifiers, prose or numbers from the owner.
    text = (
        "Pick the most important check for these unresolved holds. Return just its label. "
        "If uncertain return ABSTAIN.\n"
        + "\n".join(name + " = " + options[name] for name in labels)
        + "\nHolds: "
        + ", ".join(sorted(reasons))
    )

    def verify(directory, spec, halted):
        check = (halted if immediate_stop is None else
                 inspection_guard(store, immediate_stop, halted))
        inspect_weights(directory, spec, check)
        if immediate_stop is not None and halted() is not False:
            raise PermissionError("Stopped during weight verification")

    try:
        guess = rt.classify(
            store,
            model,
            text,
            ["ABSTAIN", *labels],
            approved=approved,
            halt_check=halt_check,
            inspect_weights=verify,
        )
    except (BlockingIOError, FileExistsError):
        result["status"] = "busy"
    except PermissionError:
        result["status"] = "blocked"
    except MemoryError:
        result["status"] = "low_memory"
    except TimeoutError:
        result["status"] = "timeout"
    except OSError:
        result["status"] = "unavailable"
    except (ValueError, RuntimeError):
        result["status"] = "verification_or_engine_error"
    else:
        if permitted(approved, halt_check):
            if guess in labels:
                result["highlight"] = guess
                result["status"] = "agrees" if guess == tasks[0]["task"] else "disagrees"
            else:
                result["status"] = "abstained" if guess == "ABSTAIN" else "invalid_reply"
    return result


def markdown(card):
    """Only print trusted task text. Never interpolate owner input or worker prose."""
    lines = [
        "# Nexus Operative · Paper Council checklist",
        "",
        "Work through the checks in order. No action is authorized.",
        "",
    ]
    for task in card["tasks"]:
        lines.append(f"- [ ] **{task['task']}** — {task['instruction']}")
    if card["model"]:
        lines.extend(["", "## Local second opinion", ""])
        if card["highlight"]:
            lines.append(
                f"The model {card['status']} with the first check. It highlighted `{card['highlight']}`."
            )
        else:
            lines.append(f"No item highlighted. Review status was `{card['status']}`.")
        lines.append("The rules determine the order. All holds still apply.")
    return "\n".join(lines)


async def until_disconnect(request, operation):
    """Let the CPU worker observe disconnects and cancellation, including mid-hash."""
    stop = Event()
    future = asyncio.get_running_loop().run_in_executor(None, operation, stop.is_set)
    try:
        while not future.done():
            if await request.is_disconnected():
                stop.set()
                break
            await asyncio.wait((future,), timeout=0.2)
        result = await asyncio.shield(future)
        return None if stop.is_set() or await request.is_disconnected() else result
    finally:
        stop.set()
        if not future.done():
            await asyncio.shield(future)
