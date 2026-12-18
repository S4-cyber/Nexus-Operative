import unittest
from dataclasses import replace

from nexus import agent_handoff as handoffs
from nexus.agent_handoff import (AgentHandoff, NextStep, action_authorized_by_handoff,
                                 parse_handoff, review_handoff)


SOURCE = "a" * 40
DIGEST = "b" * 64


class TextSubclass(str):
    pass


def case(**changes):
    value = dict(
        task_id="TASK.13",
        from_role="Scout",
        to_role="Council",
        objective="Review an evidence-backed candidate",
        acceptance_criteria=["identity", "source"],
        source_references=["artifact:fixture"],
        constraints=["no external actions"],
        attempt=1,
    )
    value.update(changes)
    return value


def receipt(criterion, **changes):
    value = {
        "criterion_id": criterion,
        "artifact_ref": "artifact:fixture",
        "artifact_sha256": DIGEST,
        "source_commit": SOURCE,
        "verifier_id": "QA.1",
    }
    value.update(changes)
    return value


def attestations(handoff):
    digest = handoffs.handoff_sha256(handoff)
    return tuple(dict(receipt(criterion), handoff_sha256=digest)
                 for criterion in handoff.acceptance_criteria)


def attempt_record(handoff, **changes):
    value = {
        "handoff": handoff,
        "handoff_sha256": handoffs.handoff_sha256(handoff),
        "verdict": "FAIL",
        "reviewer_id": "QA.1",
    }
    value.update(changes)
    return value


class HandoffTests(unittest.TestCase):
    def test_count_only_evidence_cannot_advance(self):
        handoff = parse_handoff(case())
        self.assertIs(
            review_handoff(
                handoff,
                verdict="PASS",
                evidence=["unverified one", "unverified two"],
            ),
            NextStep.NEEDS_EVIDENCE,
        )

    def test_first_attempt_exposes_empty_lineage(self):
        handoff = parse_handoff(case())
        self.assertTrue(hasattr(handoff, "prior_attempt_sha256"))
        self.assertIsNone(handoff.prior_attempt_sha256)

    def test_exact_verified_receipts_advance_review_only(self):
        handoff = parse_handoff(case())
        evidence = [receipt("identity"), receipt("source")]
        try:
            step = review_handoff(
                handoff,
                verdict="PASS",
                evidence=evidence,
                reviewer_id="QA.1",
                expected_source_commit=SOURCE,
                verified_artifacts=attestations(handoff),
                verified_attempts=(),
            )
        except TypeError as exc:
            self.fail(f"structured verification API missing: {exc}")
        self.assertIs(step, NextStep.ADVANCE)

    def test_direct_constructor_cannot_bypass_attempt_ceiling(self):
        handoff = replace(parse_handoff(case()), attempt=99)
        with self.assertRaises(ValueError):
            review_handoff(handoff, verdict="FAIL", evidence=[])

    def test_retry_attempt_requires_prior_digest(self):
        with self.assertRaises(ValueError):
            parse_handoff(case(attempt=2))
        prior = "c" * 64
        handoff = parse_handoff(case(attempt=2, prior_attempt_sha256=prior))
        self.assertEqual(handoff.prior_attempt_sha256, prior)

    def test_retry_and_escalation_require_verified_lineage(self):
        first = parse_handoff(case())
        first_digest = handoffs.handoff_sha256(first)
        second = parse_handoff(case(attempt=2, prior_attempt_sha256=first_digest))
        self.assertIs(
            review_handoff(second, verdict="FAIL", evidence=[], reviewer_id="QA.1",
                           verified_attempts=()),
            NextStep.NEEDS_EVIDENCE,
        )
        self.assertIs(
            review_handoff(second, verdict="FAIL", evidence=[], reviewer_id="QA.1",
                           verified_attempts=(attempt_record(first),)),
            NextStep.RETRY,
        )
        third = parse_handoff(case(attempt=3, prior_attempt_sha256=handoffs.handoff_sha256(second)))
        self.assertIs(
            review_handoff(third, verdict="FAIL", evidence=[], reviewer_id="QA.1",
                           verified_attempts=(attempt_record(first), attempt_record(second))),
            NextStep.ESCALATE,
        )

    def test_unrelated_verified_digest_cannot_satisfy_lineage(self):
        unrelated = parse_handoff(case(task_id="OTHER.1"))
        digest = handoffs.handoff_sha256(unrelated)
        second = parse_handoff(case(attempt=2, prior_attempt_sha256=digest))
        self.assertIs(
            review_handoff(second, verdict="FAIL", evidence=[], reviewer_id="QA.1",
                           verified_attempts=(attempt_record(unrelated),)),
            NextStep.NEEDS_EVIDENCE,
        )

    def test_lineage_rejects_skipped_or_successful_predecessor(self):
        first = parse_handoff(case())
        second = parse_handoff(case(
            attempt=2,
            prior_attempt_sha256=handoffs.handoff_sha256(first),
        ))
        third = parse_handoff(case(
            attempt=3,
            prior_attempt_sha256=handoffs.handoff_sha256(second),
        ))
        self.assertIs(
            review_handoff(third, verdict="FAIL", evidence=[], reviewer_id="QA.1",
                           verified_attempts=(attempt_record(second),)),
            NextStep.NEEDS_EVIDENCE,
        )
        with self.assertRaises(ValueError):
            review_handoff(
                second,
                verdict="FAIL",
                evidence=[],
                reviewer_id="QA.1",
                verified_attempts=(attempt_record(first, verdict="PASS"),),
            )

    def test_digest_only_inventory_cannot_attest_criterion(self):
        handoff = parse_handoff(case())
        evidence = [
            {"criterion_id": "identity", "artifact_ref": "artifact:fixture",
             "artifact_sha256": DIGEST, "source_commit": SOURCE, "verifier_id": "QA.1"},
            {"criterion_id": "source", "artifact_ref": "artifact:fixture",
             "artifact_sha256": DIGEST, "source_commit": SOURCE, "verifier_id": "QA.1"},
        ]
        self.assertIs(
            review_handoff(
                handoff,
                verdict="PASS",
                evidence=evidence,
                reviewer_id="QA.1",
                expected_source_commit=SOURCE,
                verified_artifacts={"artifact:fixture": DIGEST},
            ),
            NextStep.NEEDS_EVIDENCE,
        )

    def test_direct_constructor_rejects_mutable_sequences(self):
        parsed = parse_handoff(case())
        mutable = AgentHandoff(
            parsed.task_id, parsed.from_role, parsed.to_role, parsed.objective,
            list(parsed.acceptance_criteria), parsed.source_references,
            parsed.constraints, parsed.attempt,
        )
        with self.assertRaises(ValueError):
            review_handoff(mutable, verdict="FAIL", evidence=[])

    def test_failure_review_requires_independent_reviewer(self):
        handoff = parse_handoff(case())
        self.assertIs(
            review_handoff(handoff, verdict="FAIL", evidence=[]),
            NextStep.NEEDS_EVIDENCE,
        )
        self.assertIs(
            review_handoff(handoff, verdict="FAIL", evidence=[], reviewer_id="Scout"),
            NextStep.NEEDS_EVIDENCE,
        )
        self.assertIs(
            review_handoff(handoff, verdict="FAIL", evidence=[], reviewer_id="QA.1 "),
            NextStep.NEEDS_EVIDENCE,
        )

    def test_handoff_digest_is_canonical_and_revalidates_input(self):
        self.assertTrue(hasattr(handoffs, "handoff_sha256"))
        handoff = parse_handoff(case())
        self.assertEqual(
            handoffs.handoff_sha256(handoff),
            "d6aa5caea9205caf8b4113e1ce59a93d53104f6a9ba5d593eea4a379f80b7898",
        )
        with self.assertRaises(ValueError):
            handoffs.handoff_sha256(replace(handoff, attempt=0))

    def test_mismatched_or_self_reviewed_receipts_never_advance(self):
        handoff = parse_handoff(case())
        good = [receipt("identity"), receipt("source")]
        cases = []
        for key, value in (
            ("criterion_id", "other"),
            ("artifact_ref", "artifact:other"),
            ("artifact_sha256", "d" * 64),
            ("source_commit", "e" * 40),
            ("verifier_id", "QA.2"),
        ):
            changed = [dict(item) for item in good]
            changed[0][key] = value
            cases.append((changed, "QA.1"))
        duplicate = [dict(good[0]), dict(good[0])]
        cases.extend(((duplicate, "QA.1"), (good, "Scout")))
        for evidence, reviewer in cases:
            with self.subTest(evidence=evidence, reviewer=reviewer):
                self.assertIs(
                    review_handoff(
                        handoff,
                        verdict="PASS",
                        evidence=evidence,
                        reviewer_id=reviewer,
                        expected_source_commit=SOURCE,
                        verified_artifacts=attestations(handoff),
                    ),
                    NextStep.NEEDS_EVIDENCE,
                )

    def test_invalid_schema_and_reviews_fail_closed(self):
        for raw in (
            case(extra=True),
            case(attempt=0),
            case(attempt=True),
            case(from_role="x\nINJECT"),
            case(from_role="Scout role"),
            case(from_role="Scøut"),
            case(to_role="Scout"),
            case(acceptance_criteria=[]),
            case(acceptance_criteria=["same", "same"]),
            case(acceptance_criteria=["bad criterion"]),
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_handoff(raw)
        handoff = parse_handoff(case())
        with self.assertRaises(ValueError):
            review_handoff(handoff, verdict="APPROVE", evidence=[])
        with self.assertRaises(ValueError):
            review_handoff(handoff, verdict="FAIL", evidence=[], reviewer_id="QA.1",
                           verified_attempts=[])
        alias_key = case()
        alias_key[TextSubclass("task_id")] = alias_key.pop("task_id")
        with self.assertRaises(ValueError):
            parse_handoff(alias_key)

    def test_handoff_never_authorizes_actions(self):
        for action in ("execute_trade", "send_email", "transfer_funds", "read_public_data"):
            self.assertFalse(action_authorized_by_handoff(action))
        with self.assertRaises(ValueError):
            action_authorized_by_handoff(1)

    def test_prior_failure_verdict_requires_exact_string(self):
        first = parse_handoff(case())
        second = parse_handoff(case(
            attempt=2,
            prior_attempt_sha256=handoffs.handoff_sha256(first),
        ))
        with self.assertRaises(ValueError):
            review_handoff(
                second,
                verdict="FAIL",
                evidence=[],
                reviewer_id="QA.1",
                verified_attempts=(attempt_record(first, verdict=TextSubclass("FAIL")),),
            )


if __name__ == "__main__":
    unittest.main()
