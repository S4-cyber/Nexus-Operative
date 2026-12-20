import hashlib
import json
import os

import pytest

from tools import windows_installer_result_review as review
from tools import windows_distribution_binding_review as distribution_review
from tools import windows_owner_profile_review as owner_review


VERSION = "0.340.364"
SOURCE = "a" * 40
DIGEST = "b" * 64
EXECUTABLE_DIGEST = "d" * 64
PRIOR_VERSION = "0.340.252"
PRIOR_SOURCE = "5660ec19d66af6401d3bd4e6c271b6e8dc2bf461"
PRIOR_INSTALLER_DIGEST = "f" * 64
SESSION = "12345678-1234-4234-8234-123456789abc"


def fixture():
    result = {
        "mode": "INSTALLER_SMOKE_RESULT", "version": VERSION, "source_commit": SOURCE,
        "installer_sha256": DIGEST, "session_id": SESSION,
        "prior_version": PRIOR_VERSION, "prior_source_commit": PRIOR_SOURCE,
        "prior_installer_sha256": PRIOR_INSTALLER_DIGEST,
        "standalone_executable_sha256": EXECUTABLE_DIGEST,
        "installed_executable_sha256": EXECUTABLE_DIGEST,
        "reinstalled_executable_sha256": EXECUTABLE_DIGEST,
        "upgraded_executable_sha256": EXECUTABLE_DIGEST,
        "maximum_root_process_timeout_seconds": 300, "output_drain_timeout_seconds": 10,
        "limitations": review.RESULT_LIMITATIONS,
        **{key: True for key in review.SEMANTIC_TRUE},
        **{key: False for key in review.SEMANTIC_FALSE},
    }
    phase = {
        "mode": "VERIFIED_INSTALLER_PHASE_EVIDENCE", "passed": True,
        "phases_verified": 15, "records_verified": 30, "version": VERSION,
        "source_commit": SOURCE, "installer_sha256": DIGEST, "session_id": SESSION,
        "prior_version": PRIOR_VERSION, "prior_source_commit": PRIOR_SOURCE,
        "prior_installer_sha256": PRIOR_INSTALLER_DIGEST,
        "raw_phase_bytes": 456, "raw_phase_sha256": "e" * 64,
        "exact_source_bound": True, "installer_digest_bound": True,
        "single_session_bound": True, "sequence_complete": True, "timeouts_respected": True,
        "maximum_root_process_timeout_seconds": 300, "output_drain_timeout_seconds": 10,
        "maximum_observed_duration_seconds": 1.25,
        "native_windows_acceptance": False, "actual_broker_acceptance": False,
        "live_orders_enabled": False, "money_movement_enabled": False,
        "release_approved": False, "limitations": review.PHASE_LIMITATIONS,
    }
    return result, phase


def verify(result, phase, phase_raw=None):
    raw = json.dumps(result, sort_keys=True).encode()
    phase_raw = phase_raw or json.dumps(phase, sort_keys=True).encode()
    return review.verify(result, phase, raw_result_bytes=len(raw),
        raw_result_sha256=hashlib.sha256(raw).hexdigest(),
        phase_review_bytes=len(phase_raw),
        phase_review_sha256=hashlib.sha256(phase_raw).hexdigest(),
        expected_version=VERSION, expected_source_commit=SOURCE)


def test_exact_semantic_result_is_bound_to_phase_without_authority():
    assert "external_process_output_drains_bounded" in review.SEMANTIC_TRUE
    assert "cross_version_upgrade_verified" in review.SEMANTIC_TRUE
    assert "prior_version_saved_setup_survived_upgrade" in review.SEMANTIC_TRUE
    assert "prior_version_data_survived_upgrade" in review.SEMANTIC_TRUE
    assert "upgraded_executable_matches_standalone" in review.SEMANTIC_TRUE
    assert "process_tree_containment_verified" in review.SEMANTIC_TRUE
    assert "all_external_processes_bounded" not in review.RAW_KEYS
    assert "assigned-job process-tree shutdown" in review.RESULT_LIMITATIONS
    result = verify(*fixture())
    assert result["passed"] and result["phase_evidence_bound"]
    assert result["exact_source_bound"] and result["installer_digest_bound"]
    assert result["single_session_bound"] and result["session_id"] == SESSION
    assert result["standalone_executable_sha256"] == EXECUTABLE_DIGEST
    assert result["installed_executable_sha256"] == EXECUTABLE_DIGEST
    assert result["reinstalled_executable_sha256"] == EXECUTABLE_DIGEST
    assert result["upgraded_executable_sha256"] == EXECUTABLE_DIGEST
    assert result["prior_version"] == PRIOR_VERSION
    assert result["prior_source_commit"] == PRIOR_SOURCE
    assert result["prior_installer_sha256"] == PRIOR_INSTALLER_DIGEST
    assert result["phase_review_bytes"] > 0
    assert len(result["phase_review_sha256"]) == 64
    assert result["raw_phase_bytes"] == fixture()[1]["raw_phase_bytes"]
    assert result["raw_phase_sha256"] == fixture()[1]["raw_phase_sha256"]
    assert result["installed_executable_matches_standalone"] is True
    assert result["reinstalled_executable_matches_standalone"] is True
    assert all(result[key] is True for key in review.SEMANTIC_TRUE)
    assert all(result[key] is False for key in review.SEMANTIC_FALSE)


def test_process_tree_claim_keeps_one_exact_limited_scope_across_reviewers():
    assert review.RESULT_LIMITATIONS == distribution_review.RESULT_LIMITATIONS
    assert review.RESULT_LIMITATIONS == owner_review.INSTALLER_RESULT_LIMITATIONS
    assert "creation is not suspended" in review.RESULT_LIMITATIONS
    assert "privileged breakaway" in review.RESULT_LIMITATIONS
    assert "native-window" in review.RESULT_LIMITATIONS


def test_equal_semantics_different_phase_review_bytes_change_binding():
    result, phase = fixture()
    compact = json.dumps(phase, sort_keys=True, separators=(",", ":")).encode()
    indented = (json.dumps(phase, sort_keys=True, indent=2) + "\n").encode()
    first = verify(result, phase, compact)
    second = verify(result, phase, indented)
    assert first["phase_review_sha256"] != second["phase_review_sha256"]
    assert first["phase_review_bytes"] != second["phase_review_bytes"]


@pytest.mark.parametrize("key", sorted(review.SEMANTIC_TRUE))
def test_every_required_true_semantic_is_enforced(key):
    result, phase = fixture()
    result[key] = False
    with pytest.raises(review.InstallerResultReviewError, match="result binding"):
        verify(result, phase)


@pytest.mark.parametrize("key", sorted(review.SEMANTIC_FALSE))
def test_every_required_false_semantic_is_enforced(key):
    result, phase = fixture()
    result[key] = True
    with pytest.raises(review.InstallerResultReviewError, match="result binding"):
        verify(result, phase)


@pytest.mark.parametrize(("target", "key", "value"), (
    ("result", "version", "0.340.1"), ("result", "source_commit", "c" * 40),
    ("result", "installer_sha256", "c" * 64), ("result", "session_id", "not-a-session"),
    ("result", "prior_version", "0.340.251"),
    ("result", "prior_version", "0.999.0"),
    ("result", "prior_source_commit", "c" * 40),
    ("result", "prior_installer_sha256", "c" * 64),
    ("result", "standalone_executable_sha256", "c" * 64),
    ("result", "installed_executable_sha256", "c" * 64),
    ("result", "reinstalled_executable_sha256", "c" * 64),
    ("result", "upgraded_executable_sha256", "c" * 64),
    ("result", "maximum_root_process_timeout_seconds", True),
    ("result", "output_drain_timeout_seconds", True), ("result", "limitations", "promoted"),
    ("phase", "version", "0.340.1"), ("phase", "source_commit", "c" * 40),
    ("phase", "installer_sha256", "c" * 64),
    ("phase", "prior_version", "0.340.251"),
    ("phase", "prior_source_commit", "c" * 40),
    ("phase", "prior_installer_sha256", "c" * 64),
    ("phase", "session_id", "87654321-4321-4321-8321-cba987654321"),
    ("phase", "sequence_complete", False), ("phase", "release_approved", True),
    ("phase", "phases_verified", 15.0),
    ("phase", "records_verified", 30.0),
    ("phase", "maximum_root_process_timeout_seconds", 300.0),
    ("phase", "output_drain_timeout_seconds", 10.0),
    ("phase", "maximum_observed_duration_seconds", True),
    ("phase", "maximum_observed_duration_seconds", float("nan")),
    ("phase", "limitations", ""),
))
def test_stale_mismatched_or_promoted_result_and_phase_are_rejected(target, key, value):
    result, phase = fixture()
    {"result": result, "phase": phase}[target][key] = value
    with pytest.raises(review.InstallerResultReviewError):
        verify(result, phase)


def test_result_and_phase_shapes_are_closed():
    result, phase = fixture()
    result["private_path"] = "C:/private"
    with pytest.raises(review.InstallerResultReviewError, match="result shape"):
        verify(result, phase)
    result, phase = fixture()
    del phase["limitations"]
    with pytest.raises(review.InstallerResultReviewError, match="phase shape"):
        verify(result, phase)


def test_cli_binds_raw_bytes_rejects_duplicate_json_and_output_overwrite(tmp_path, monkeypatch, capsys):
    result, phase = fixture()
    result_path = tmp_path / "installer-result.json"
    phase_path = tmp_path / "installer-phase-review.json"
    output = tmp_path / "installer-result-review.json"
    result_path.write_text(json.dumps(result), encoding="utf-8")
    phase_path.write_text(json.dumps(phase), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["result-review", "--input", str(result_path),
        "--phase-review", str(phase_path), "--expected-version", VERSION,
        "--expected-source-commit", SOURCE, "--output", str(output)])
    assert review.main() == 0
    parsed = json.loads(output.read_text())
    assert parsed["raw_result_bytes"] == len(result_path.read_bytes())
    assert parsed["raw_result_sha256"] == hashlib.sha256(result_path.read_bytes()).hexdigest()
    assert review.main() == 1
    assert "INSTALLER_RESULT_REVIEW_FAILED" in capsys.readouterr().out

    output.unlink()
    result_path.write_bytes(b'{"mode":1,"mode":2}')
    assert review.main() == 1 and not output.exists()


@pytest.mark.parametrize("name", ["installer-result.json", "installer-phase-review.json"])
def test_input_hardlinks_are_rejected(tmp_path, name):
    path = tmp_path / name
    path.write_text("{}")
    os.link(path, tmp_path / ("alias-" + name))
    with pytest.raises(review.InstallerResultReviewError, match="file"):
        review._load_json_raw(path)


@pytest.mark.skipif(os.name == "nt", reason="Windows denies renaming the open parent")
def test_input_parent_replacement_during_read_is_rejected(tmp_path,monkeypatch):
    root=tmp_path/'public';root.mkdir();path=root/'installer-result.json'
    path.write_bytes(b'{}')
    retired=tmp_path/'retired';real_fstat=review.os.fstat;swapped=False
    def replace_parent(descriptor):
        nonlocal swapped
        observed=real_fstat(descriptor)
        if not swapped:
            swapped=True;root.rename(retired);root.mkdir()
            path.write_bytes(b'{"replacement":true}')
        return observed
    monkeypatch.setattr(review.os,'fstat',replace_parent)
    with pytest.raises(review.InstallerResultReviewError,match='file changed'):
        review._read_bytes(path)
    assert path.read_bytes()==b'{"replacement":true}'


def test_input_final_public_identity_change_is_rejected(tmp_path, monkeypatch):
    path = tmp_path / "installer-result.json"
    path.write_bytes(b"{}")
    real_lstat = type(path).lstat
    calls = 0

    class ChangedStat:
        def __init__(self, original):
            self.original = original

        def __getattr__(self, name):
            if name == "st_ino":
                return self.original.st_ino + 1
            return getattr(self.original, name)

    def changed_final_identity(self):
        nonlocal calls
        observed = real_lstat(self)
        calls += 1
        return ChangedStat(observed) if calls == 2 else observed

    monkeypatch.setattr(type(path), "lstat", changed_final_identity)
    with pytest.raises(review.InstallerResultReviewError, match="file changed"):
        review._read_bytes(path)


def test_input_open_uses_host_safe_flags(tmp_path, monkeypatch):
    path = tmp_path / "installer-result.json"
    path.write_bytes(b"{}")
    captured = []

    def fail_open(_path, flags):
        captured.append(flags)
        raise OSError("simulated open failure")

    monkeypatch.setattr(review.os, "open", fail_open)
    with pytest.raises(review.InstallerResultReviewError, match="^file$"):
        review._read_bytes(path)
    assert captured == [review._read_flags()]


def test_input_open_flags_are_windows_compatible_and_posix_bounded():
    portable = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    assert review._read_flags("nt") == portable
    posix = review._read_flags("posix")
    assert posix == (portable | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
