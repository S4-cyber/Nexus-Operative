"""Exact, ambient-context-independent submission evidence ordering."""
from decimal import localcontext

from nexus.submission_activity_order import (
    snapshot_precedes_submission,
    terminal_snapshot_precedes_submission)


def request(updated_at, admitted_at):
    return dict(submission_admission=dict(evaluated_at=admitted_at),
        snapshot=dict(terminal=True, updated_at=updated_at))


def test_one_nanosecond_before_fractional_admission_is_context_independent():
    row=request('1970-01-01T00:16:40Z',1000.000000001)
    assert terminal_snapshot_precedes_submission(row) is True
    with localcontext() as context:
        context.prec=3
        assert terminal_snapshot_precedes_submission(row) is True


def test_fractional_equality_and_later_time_are_not_before_submission():
    assert terminal_snapshot_precedes_submission(request(
        '1970-01-01T00:16:40.000000001Z',1000.000000001)) is False
    assert terminal_snapshot_precedes_submission(request(
        '1970-01-01T01:16:40.000000002+01:00',1000.000000001)) is False


def test_legacy_untimed_or_nonterminal_evidence_receives_no_timing_claim():
    assert terminal_snapshot_precedes_submission(dict(
        submission_admission=None,
        snapshot=dict(terminal=True,updated_at='1970-01-01T00:00:00Z'))) is False
    assert terminal_snapshot_precedes_submission(dict(
        submission_admission=dict(evaluated_at=1000),
        snapshot=dict(terminal=False,updated_at='1970-01-01T00:00:00Z'))) is False


def test_nonterminal_snapshot_one_nanosecond_before_submission_is_detected():
    row = dict(submission_admission=dict(evaluated_at=1000),
        snapshot=dict(terminal=False,
            updated_at='1970-01-01T00:16:39.999999999Z'))
    assert snapshot_precedes_submission(row) is True
    assert terminal_snapshot_precedes_submission(row) is False


def test_nonterminal_snapshot_at_or_after_submission_is_admissible():
    for updated_at in ('1970-01-01T00:16:40Z',
            '1970-01-01T00:16:40.000000001Z'):
        assert snapshot_precedes_submission(dict(
            submission_admission=dict(evaluated_at=1000),
            snapshot=dict(terminal=False,updated_at=updated_at))) is False
