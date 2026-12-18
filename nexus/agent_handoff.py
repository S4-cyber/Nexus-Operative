"""Read-only structured agent coordination; never grants external authority.

Coordination concepts adapted from msitarzewski/agency-agents (MIT), pinned at
8ae6164602c95ca78828b148b9052460ee426885. Upstream prompts are untrusted
design references, not privileged instructions or a validated runtime.
"""
from dataclasses import dataclass
from enum import Enum
import hashlib
import json
import re

MAX_ATTEMPTS = 3
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
_SOURCE_COMMIT = re.compile(r"[0-9a-f]{40}\Z")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_ALLOWED_VERDICTS = frozenset({"PASS", "FAIL"})
_RECEIPT_KEYS = {"criterion_id", "artifact_ref", "artifact_sha256", "source_commit", "verifier_id"}
_ATTESTATION_KEYS = _RECEIPT_KEYS | {"handoff_sha256"}
_ATTEMPT_KEYS = {"handoff", "handoff_sha256", "verdict", "reviewer_id"}


def _nonblank(value: object, limit: int = 2048) -> str:
    if (type(value) is not str or not 0 < len(value) <= limit
            or value != value.strip()):
        raise ValueError("expected bounded nonblank string")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("control characters forbidden")
    return value


def _items(value: object, *, limit: int = 16) -> tuple[str, ...]:
    if type(value) not in (tuple, list) or not 1 <= len(value) <= limit:
        raise ValueError("expected nonempty bounded sequence")
    result = tuple(_nonblank(v, 512) for v in value)
    if len(set(result)) != len(result):
        raise ValueError("duplicated sequence members")
    return result


def _principal(value: object) -> str:
    principal = _nonblank(value, 128)
    if not _ID.fullmatch(principal):
        raise ValueError("invalid principal identifier")
    return principal


@dataclass(frozen=True, slots=True)
class AgentHandoff:
    task_id: str
    from_role: str
    to_role: str
    objective: str
    acceptance_criteria: tuple[str, ...]
    source_references: tuple[str, ...]
    constraints: tuple[str, ...]
    attempt: int
    prior_attempt_sha256: str | None = None


def _validate_handoff(handoff: object) -> AgentHandoff:
    if type(handoff) is not AgentHandoff:
        raise ValueError("invalid handoff")
    if (not _ID.fullmatch(_nonblank(handoff.task_id, 128))
            or type(handoff.attempt) is not int
            or not 1 <= handoff.attempt <= MAX_ATTEMPTS):
        raise ValueError("invalid handoff identity or attempt")
    from_role = _principal(handoff.from_role)
    to_role = _principal(handoff.to_role)
    if from_role == to_role:
        raise ValueError("sender and receiver must differ")
    _nonblank(handoff.objective)
    if (type(handoff.acceptance_criteria) is not tuple
            or type(handoff.source_references) is not tuple
            or type(handoff.constraints) is not tuple):
        raise ValueError("handoff sequences must be immutable tuples")
    criteria = _items(handoff.acceptance_criteria)
    if any(not _ID.fullmatch(criterion) for criterion in criteria):
        raise ValueError("invalid acceptance criterion identifier")
    _items(handoff.source_references)
    _items(handoff.constraints)
    if handoff.attempt == 1:
        if handoff.prior_attempt_sha256 is not None:
            raise ValueError("first attempt cannot have lineage")
    elif (type(handoff.prior_attempt_sha256) is not str
          or not _SHA256.fullmatch(handoff.prior_attempt_sha256)):
        raise ValueError("retry attempt requires prior digest")
    return handoff


def parse_handoff(raw: object) -> AgentHandoff:
    required = {"task_id", "from_role", "to_role", "objective",
                "acceptance_criteria", "source_references", "constraints", "attempt"}
    if (type(raw) is not dict or len(raw) not in (8, 9)
            or any(type(key) is not str for key in raw)
            or not required <= set(raw)
            or set(raw) - required not in (set(), {"prior_attempt_sha256"})):
        raise ValueError("invalid handoff schema")
    task_id = _nonblank(raw["task_id"], 128)
    if not _ID.fullmatch(task_id):
        raise ValueError("invalid task identifier")
    attempt = raw["attempt"]
    if type(attempt) is not int or not 1 <= attempt <= MAX_ATTEMPTS:
        raise ValueError("attempt must be an integer from 1 to 3")
    handoff = AgentHandoff(task_id, _principal(raw["from_role"]),
                           _principal(raw["to_role"]), _nonblank(raw["objective"]),
                           _items(raw["acceptance_criteria"]), _items(raw["source_references"]),
                           _items(raw["constraints"]), attempt, raw.get("prior_attempt_sha256"))
    return _validate_handoff(handoff)


def handoff_sha256(handoff: AgentHandoff) -> str:
    """Return a stable lineage digest after revalidating the complete handoff."""
    handoff = _validate_handoff(handoff)
    payload = {
        "task_id": handoff.task_id,
        "from_role": handoff.from_role,
        "to_role": handoff.to_role,
        "objective": handoff.objective,
        "acceptance_criteria": list(handoff.acceptance_criteria),
        "source_references": list(handoff.source_references),
        "constraints": list(handoff.constraints),
        "attempt": handoff.attempt,
        "prior_attempt_sha256": handoff.prior_attempt_sha256,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=True).encode("ascii")
    return hashlib.sha256(raw).hexdigest()


def _same_work(left: AgentHandoff, right: AgentHandoff) -> bool:
    return (
        left.task_id,
        left.from_role,
        left.to_role,
        left.objective,
        left.acceptance_criteria,
        left.source_references,
        left.constraints,
    ) == (
        right.task_id,
        right.from_role,
        right.to_role,
        right.objective,
        right.acceptance_criteria,
        right.source_references,
        right.constraints,
    )


def _reviewer(value: object, handoff: AgentHandoff) -> str | None:
    try:
        reviewer = _principal(value)
    except ValueError:
        return None
    if reviewer in (handoff.from_role, handoff.to_role):
        return None
    return reviewer


def _verified_lineage(handoff: AgentHandoff, inventory: object) -> bool:
    if type(inventory) is not tuple or len(inventory) > MAX_ATTEMPTS - 1:
        raise ValueError("invalid verified attempt inventory")
    records = []
    for raw in inventory:
        if (type(raw) is not dict or len(raw) != len(_ATTEMPT_KEYS)
                or any(type(key) is not str for key in raw)
                or set(raw) != _ATTEMPT_KEYS):
            raise ValueError("invalid verified attempt record")
        prior = _validate_handoff(raw["handoff"])
        digest = _nonblank(raw["handoff_sha256"], 64)
        if not _SHA256.fullmatch(digest) or digest != handoff_sha256(prior):
            raise ValueError("invalid verified attempt digest")
        if (type(raw["verdict"]) is not str or raw["verdict"] != "FAIL"
                or _reviewer(raw["reviewer_id"], prior) is None):
            raise ValueError("prior attempt was not independently failed")
        records.append((prior, digest))
    if handoff.attempt == 1:
        return not records
    if len(records) != handoff.attempt - 1:
        return False
    records.sort(key=lambda item: item[0].attempt)
    if [item[0].attempt for item in records] != list(range(1, handoff.attempt)):
        return False
    if any(not _same_work(item[0], handoff) for item in records):
        return False
    for index, (attempt, _digest) in enumerate(records):
        expected_prior = None if index == 0 else records[index - 1][1]
        if attempt.prior_attempt_sha256 != expected_prior:
            return False
    return handoff.prior_attempt_sha256 == records[-1][1]


def _verified_attestations(handoff: AgentHandoff, inventory: object,
                           *, reviewer: str, source_commit: str) -> set[tuple[str, ...]] | None:
    if type(inventory) is not tuple or not 1 <= len(inventory) <= 32:
        return None
    handoff_digest = handoff_sha256(handoff)
    verified = set()
    for raw in inventory:
        if (type(raw) is not dict or len(raw) != len(_ATTESTATION_KEYS)
                or any(type(key) is not str for key in raw)
                or set(raw) != _ATTESTATION_KEYS):
            return None
        try:
            values = {key: _nonblank(raw[key], 512) for key in _ATTESTATION_KEYS}
        except ValueError:
            return None
        if (values["handoff_sha256"] != handoff_digest
                or not _SHA256.fullmatch(values["handoff_sha256"])
                or values["criterion_id"] not in handoff.acceptance_criteria
                or values["artifact_ref"] not in handoff.source_references
                or not _SHA256.fullmatch(values["artifact_sha256"])
                or values["source_commit"] != source_commit
                or values["verifier_id"] != reviewer):
            return None
        receipt = tuple(values[key] for key in sorted(_RECEIPT_KEYS))
        if receipt in verified:
            return None
        verified.add(receipt)
    return verified


class NextStep(str, Enum):
    ADVANCE = "ADVANCE"
    NEEDS_EVIDENCE = "NEEDS_EVIDENCE"
    RETRY = "RETRY"
    ESCALATE = "ESCALATE"


def review_handoff(handoff: AgentHandoff, *, verdict: str, evidence: object,
                   reviewer_id: str | None = None,
                   expected_source_commit: str | None = None,
                   verified_artifacts: object = None,
                   verified_attempts: object = ()) -> NextStep:
    handoff = _validate_handoff(handoff)
    if type(verdict) is not str or verdict not in _ALLOWED_VERDICTS:
        raise ValueError("invalid handoff or verdict")
    if type(evidence) not in (list, tuple):
        raise ValueError("invalid evidence collection")
    if len(evidence) > 32:
        raise ValueError("too many evidence references")
    reviewer = _reviewer(reviewer_id, handoff)
    if reviewer is None:
        return NextStep.NEEDS_EVIDENCE
    if not _verified_lineage(handoff, verified_attempts):
        return NextStep.NEEDS_EVIDENCE
    if verdict == "PASS":
        if not evidence or any(type(item) is not dict for item in evidence):
            return NextStep.NEEDS_EVIDENCE
        if (type(expected_source_commit) is not str
                or not _SOURCE_COMMIT.fullmatch(expected_source_commit)):
            raise ValueError("invalid expected source commit")
        verified = _verified_attestations(
            handoff, verified_artifacts, reviewer=reviewer,
            source_commit=expected_source_commit,
        )
        if verified is None:
            return NextStep.NEEDS_EVIDENCE
        criteria = []
        supplied = set()
        for receipt in evidence:
            if (len(receipt) != len(_RECEIPT_KEYS)
                    or any(type(key) is not str for key in receipt)
                    or set(receipt) != _RECEIPT_KEYS):
                return NextStep.NEEDS_EVIDENCE
            try:
                values = {key: _nonblank(receipt[key], 512) for key in _RECEIPT_KEYS}
            except ValueError:
                return NextStep.NEEDS_EVIDENCE
            candidate = tuple(values[key] for key in sorted(_RECEIPT_KEYS))
            if candidate not in verified:
                return NextStep.NEEDS_EVIDENCE
            criteria.append(values["criterion_id"])
            supplied.add(candidate)
        if (len(criteria) != len(set(criteria))
                or set(criteria) != set(handoff.acceptance_criteria)
                or supplied != verified):
            return NextStep.NEEDS_EVIDENCE
        return NextStep.ADVANCE
    return NextStep.ESCALATE if handoff.attempt == MAX_ATTEMPTS else NextStep.RETRY


def action_authorized_by_handoff(action: object) -> bool:
    _nonblank(action, 128)
    return False
