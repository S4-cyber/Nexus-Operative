from datetime import datetime, timedelta, timezone
import hashlib
import json
import os

import pytest

from tools import windows_installer_phase_review as review


def test_phase_jsonl_hardlink_is_rejected(tmp_path):
    path=tmp_path/'phase.jsonl';path.write_text('{}\n');os.link(path,tmp_path/'alias.jsonl')
    with pytest.raises(review.PhaseEvidenceError,match='file'):
        review._read(path)


VERSION = "0.340.535"
SOURCE_COMMIT = "a" * 40
INSTALLER_SHA256 = "b" * 64
PRIOR_VERSION = "0.340.252"
PRIOR_SOURCE_COMMIT = "5660ec19d66af6401d3bd4e6c271b6e8dc2bf461"
PRIOR_INSTALLER_SHA256 = "c" * 64
SESSION_ID = "12345678-1234-4234-8234-123456789abc"


def evidence(*, status="completed", duration=1, timeout_delta=0):
    current = datetime(2026, 10, 30, tzinfo=timezone.utc)
    records = []
    for label, timeout in review.EXPECTED_PHASES:
        records.append(dict(mode="INSTALLER_SMOKE_PHASE", label=label, status="started",
            timeout_seconds=timeout, output_drain_timeout_seconds=10,
            timestamp_utc=current.isoformat().replace("+00:00", "Z"),
            session_id=SESSION_ID, source_commit=SOURCE_COMMIT, version=VERSION,
            installer_sha256=INSTALLER_SHA256, prior_version=PRIOR_VERSION,
            prior_source_commit=PRIOR_SOURCE_COMMIT,
            prior_installer_sha256=PRIOR_INSTALLER_SHA256))
        current += timedelta(seconds=duration)
        records.append(dict(mode="INSTALLER_SMOKE_PHASE", label=label, status=status,
            timeout_seconds=timeout + timeout_delta, output_drain_timeout_seconds=10,
            timestamp_utc=current.isoformat().replace("+00:00", "Z"),
            session_id=SESSION_ID, source_commit=SOURCE_COMMIT, version=VERSION,
            installer_sha256=INSTALLER_SHA256, prior_version=PRIOR_VERSION,
            prior_source_commit=PRIOR_SOURCE_COMMIT,
            prior_installer_sha256=PRIOR_INSTALLER_SHA256))
        current += timedelta(seconds=1)
    return ("\n".join(json.dumps(row, separators=(",", ":")) for row in records) + "\n").encode()


def test_successful_phase_evidence_requires_exact_complete_sequence():
    raw = evidence()
    result = verify(raw)
    assert result["passed"] is result["sequence_complete"] is result["timeouts_respected"] is True
    assert result["phases_verified"] == 15 and result["records_verified"] == 30
    assert result["maximum_root_process_timeout_seconds"] == 300
    assert result["output_drain_timeout_seconds"] == 10
    assert result["maximum_observed_duration_seconds"] == 1
    assert result["version"] == VERSION and result["source_commit"] == SOURCE_COMMIT
    assert result["installer_sha256"] == INSTALLER_SHA256 and result["session_id"] == SESSION_ID
    assert result["prior_version"] == PRIOR_VERSION
    assert result["prior_source_commit"] == PRIOR_SOURCE_COMMIT
    assert result["prior_installer_sha256"] == PRIOR_INSTALLER_SHA256
    assert result["raw_phase_bytes"] == len(raw)
    assert result["raw_phase_sha256"] == hashlib.sha256(raw).hexdigest()
    assert result["exact_source_bound"] is result["installer_digest_bound"] is result["single_session_bound"] is True
    assert all(result[key] is False for key in (
        "native_windows_acceptance", "actual_broker_acceptance", "live_orders_enabled",
        "money_movement_enabled", "release_approved"))


def test_phase_evidence_requires_strictly_older_prior_version():
    with pytest.raises(review.PhaseEvidenceError, match="expected prior version"):
        review.verify(evidence(), expected_version=VERSION,
            expected_source_commit=SOURCE_COMMIT,
            expected_installer_sha256=INSTALLER_SHA256,
            expected_prior_version="0.999.0",
            expected_prior_source_commit=PRIOR_SOURCE_COMMIT,
            expected_prior_installer_sha256=PRIOR_INSTALLER_SHA256)


def test_phase_review_binds_exact_raw_jsonl_bytes():
    compact = evidence()
    rows = [json.loads(line) for line in compact.splitlines()]
    spaced = ("\n".join(json.dumps(row, sort_keys=True) for row in rows) + "\n").encode()
    compact_review = verify(compact)
    spaced_review = verify(spaced)
    assert compact_review["raw_phase_bytes"] == len(compact)
    assert spaced_review["raw_phase_bytes"] == len(spaced)
    assert compact_review["raw_phase_sha256"] != spaced_review["raw_phase_sha256"]


@pytest.mark.parametrize("mutation", (
    lambda rows: rows[:-1],
    lambda rows: rows + rows[-1:],
    lambda rows: [*rows[:3], rows[2], *rows[4:]],
    lambda rows: [{**rows[0], "label": "unknown"}, *rows[1:]],
    lambda rows: [rows[1], rows[0], *rows[2:]],
    lambda rows: [rows[0], {**rows[1], "status": "failed"}, *rows[2:]],
    lambda rows: [rows[0], {**rows[1], "timeout_seconds": 299}, *rows[2:]],
    lambda rows: [rows[0], {**rows[1], "output_drain_timeout_seconds": 9}, *rows[2:]],
    lambda rows: [{**rows[0], "extra": True}, *rows[1:]],
))
def test_phase_evidence_rejects_missing_duplicate_or_changed_records(mutation):
    rows = [json.loads(line) for line in evidence().splitlines()]
    raw = ("\n".join(json.dumps(row) for row in mutation(rows)) + "\n").encode()
    with pytest.raises(review.PhaseEvidenceError):
        verify(raw)


def verify(raw):
    return review.verify(raw, expected_version=VERSION, expected_source_commit=SOURCE_COMMIT,
        expected_installer_sha256=INSTALLER_SHA256, expected_prior_version=PRIOR_VERSION,
        expected_prior_source_commit=PRIOR_SOURCE_COMMIT,
        expected_prior_installer_sha256=PRIOR_INSTALLER_SHA256)


@pytest.mark.parametrize(("field", "value"), (
    ("version", "0.340.45"),
    ("source_commit", "c" * 40),
    ("installer_sha256", "d" * 64),
    ("prior_version", "0.340.251"),
    ("prior_source_commit", "d" * 40),
    ("prior_installer_sha256", "d" * 64),
    ("session_id", "22345678-1234-4234-8234-123456789abc"),
))
def test_phase_evidence_rejects_stale_source_version_installer_or_session(field, value):
    rows = [json.loads(line) for line in evidence().splitlines()]
    rows[-1][field] = value
    with pytest.raises(review.PhaseEvidenceError):
        verify(("\n".join(json.dumps(row) for row in rows) + "\n").encode())


def test_phase_evidence_rejects_non_utc_clock_regression_and_overrun():
    rows = [json.loads(line) for line in evidence().splitlines()]
    rows[0]["timestamp_utc"] = "2026-10-30T01:00:00+01:00"
    with pytest.raises(review.PhaseEvidenceError):
        verify(("\n".join(json.dumps(row) for row in rows) + "\n").encode())

    rows = [json.loads(line) for line in evidence().splitlines()]
    rows[1]["timestamp_utc"] = "2026-10-30T00:03:30Z"
    with pytest.raises(review.PhaseEvidenceError):
        verify(("\n".join(json.dumps(row) for row in rows) + "\n").encode())


def test_phase_review_cli_writes_only_verified_summary(tmp_path, capsys, monkeypatch):
    source = tmp_path / "phases.jsonl"
    installer = tmp_path / "installer.exe"
    prior_installer = tmp_path / "prior-installer.exe"
    output = tmp_path / "review.json"
    installer.write_bytes(b"installer fixture")
    prior_installer.write_bytes(b"prior installer fixture")
    digest = review._installer_digest(installer)
    prior_digest = review._installer_digest(prior_installer)
    raw = (evidence().replace(INSTALLER_SHA256.encode(), digest.encode())
           .replace(PRIOR_INSTALLER_SHA256.encode(), prior_digest.encode()))
    source.write_bytes(raw)
    monkeypatch.setattr("sys.argv", ["phase-review", "--input", str(source), "--installer", str(installer),
        "--prior-installer", str(prior_installer), "--expected-version", VERSION,
        "--expected-source-commit", SOURCE_COMMIT, "--expected-prior-version", PRIOR_VERSION,
        "--expected-prior-source-commit", PRIOR_SOURCE_COMMIT, "--output", str(output)])
    assert review.main() == 0
    assert json.loads(output.read_text())["mode"] == "VERIFIED_INSTALLER_PHASE_EVIDENCE"
    result = verify(evidence())
    with pytest.raises(review.PhaseEvidenceError):
        review._write(output, result)


def test_installer_digest_rejects_hardlinked_alias(tmp_path):
    installer=tmp_path/'installer.exe';installer.write_bytes(b'installer fixture')
    os.link(installer,tmp_path/'retained-alias.exe')
    with pytest.raises(review.PhaseEvidenceError,match='installer file'):
        review._installer_digest(installer)


@pytest.mark.parametrize(('reader','name','expected'),[
    (review._read,'phase.jsonl','file changed'),
    (review._installer_digest,'installer.exe','installer changed'),
])
@pytest.mark.skipif(os.name == "nt", reason="Windows denies renaming the open parent")
def test_phase_input_parent_replacement_during_read_is_rejected(
        tmp_path,monkeypatch,reader,name,expected):
    root=tmp_path/'public';root.mkdir();path=root/name
    path.write_bytes(b'reviewed evidence')
    retired=tmp_path/'retired';real_fstat=review.os.fstat;swapped=False
    def replace_parent(descriptor):
        nonlocal swapped
        observed=real_fstat(descriptor)
        if not swapped:
            swapped=True;root.rename(retired);root.mkdir()
            path.write_bytes(b'unreviewed replacement')
        return observed
    monkeypatch.setattr(review.os,'fstat',replace_parent)
    with pytest.raises(review.PhaseEvidenceError,match=expected):reader(path)
    assert path.read_bytes()==b'unreviewed replacement'


@pytest.mark.parametrize(("reader", "name", "expected"), [
    (review._read, "phase.jsonl", "file changed"),
    (review._installer_digest, "installer.exe", "installer changed"),
])
def test_phase_input_final_public_identity_change_is_rejected(
        tmp_path, monkeypatch, reader, name, expected):
    path = tmp_path / name
    path.write_bytes(b"reviewed evidence")
    real_lstat = type(path).lstat
    calls = 0

    class ChangedStat:
        def __init__(self, original):
            self.original = original

        def __getattr__(self, field):
            if field == "st_ino":
                return self.original.st_ino + 1
            return getattr(self.original, field)

    def changed_final_identity(self):
        nonlocal calls
        observed = real_lstat(self)
        calls += 1
        return ChangedStat(observed) if calls == 2 else observed

    monkeypatch.setattr(type(path), "lstat", changed_final_identity)
    with pytest.raises(review.PhaseEvidenceError, match=expected):
        reader(path)


@pytest.mark.parametrize(("reader", "name", "expected"), [
    (review._read, "phase.jsonl", "^file$"),
    (review._installer_digest, "installer.exe", "^installer file$"),
])
def test_phase_input_open_uses_host_safe_flags(
        tmp_path, monkeypatch, reader, name, expected):
    path = tmp_path / name
    path.write_bytes(b"reviewed evidence")
    captured = []

    def fail_open(_path, flags):
        captured.append(flags)
        raise OSError("simulated open failure")

    monkeypatch.setattr(review.os, "open", fail_open)
    with pytest.raises(review.PhaseEvidenceError, match=expected):
        reader(path)
    assert captured == [review._read_flags()]


def test_phase_input_open_flags_are_windows_compatible_and_posix_bounded():
    portable = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    assert review._read_flags("nt") == portable
    posix = review._read_flags("posix")
    assert posix == (portable | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
