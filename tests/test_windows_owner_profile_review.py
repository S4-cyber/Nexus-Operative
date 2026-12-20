import errno
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from nexus.artifact_manifest import manifest
from tools import windows_owner_profile_review as review


ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.340.535"
SOURCE = "a" * 40
PRIOR_VERSION = "0.340.252"
PRIOR_SOURCE = "b" * 40
PRIOR_TREE = "c" * 40
PRIOR_INSTALLER_SHA256 = "d" * 64
SESSION = "12345678-1234-4234-8234-123456789abc"
RECEIPT_LIMITATIONS = (
    "Supplied report consistency and current-source match only. Hashes do not attest execution, "
    "CI identity or authenticity. No tests rerun, provider/Windows/market acceptance, funds, "
    "deployment or release approval. Independent evidence and owner approval remain required."
)
RECEIPT_FLAGS = (
    "production_release_ready", "release_approved", "real_market_realism_authenticated",
    "actual_broker_acceptance", "sustained_forward_acceptance", "native_windows_acceptance",
    "live_orders_enabled", "money_movement_enabled",
)
SOURCE_FINGERPRINT = {"files": 445, "sha256": "f" * 64}


def _sha(path):
    raw = path.read_bytes()
    return len(raw), hashlib.sha256(raw).hexdigest()


def fixture(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    installer = tmp_path / f"NexusOperative-Setup-{VERSION}.exe"
    executable = tmp_path / "NexusOperative.exe"
    probe_tool = tmp_path / review.PROBE_NAME
    reviewer_tool = tmp_path / review.REVIEWER_NAME
    release_evidence = tmp_path / "release-trial-evidence.json"
    installer.write_bytes(b"installer")
    executable.write_bytes(b"installed executable")
    probe_tool.write_bytes((ROOT / "tools/windows_owner_profile_probe.ps1").read_bytes())
    reviewer_tool.write_bytes((ROOT / "tools/windows_owner_profile_review.py").read_bytes())
    release_evidence.write_text(json.dumps({
        "source_fingerprint": SOURCE_FINGERPRINT,
    }, sort_keys=True), encoding="utf-8")
    installer_info, executable_info = _sha(installer), _sha(executable)
    probe_info, reviewer_info = _sha(probe_tool), _sha(reviewer_tool)
    release_info = _sha(release_evidence)
    verification_receipt = tmp_path / "release-evidence-verification.json"
    receipt = {
        "mode": "VERIFIED_OFFLINE_EVIDENCE_ONLY", "version": VERSION, "passed": True,
        "source_fingerprint": dict(SOURCE_FINGERPRINT),
        "profiles_verified": 16, "report_sha256": release_info[1],
        **{key: False for key in RECEIPT_FLAGS},
        "limitations": RECEIPT_LIMITATIONS,
    }
    verification_receipt.write_text(json.dumps(receipt, sort_keys=True), encoding="utf-8")
    receipt_info = _sha(verification_receipt)
    prior_build_receipt = tmp_path / review.PRIOR_BUILD_RECEIPT_NAME
    prior_build_receipt.write_text(json.dumps({
        "mode": "NEXUS_PINNED_PRIOR_BUILD_RECEIPT",
        "prior_version": PRIOR_VERSION,
        "prior_source_commit": PRIOR_SOURCE,
        "prior_source_tree": PRIOR_TREE,
        "prior_installer_sha256": PRIOR_INSTALLER_SHA256,
        "isolated_venv": True,
        "import_origin_bound": True,
        "current_editable_source_visible": False,
        "pyinstaller_interpreter_isolated": True,
        "tracked_source_clean_post_build": True,
        "pyinstaller_version": "6.17.0",
        "dependency_lock_entries": 42,
        "dependency_lock_sha256": "9" * 64,
    }, sort_keys=True), encoding="utf-8")
    prior_receipt_info = _sha(prior_build_receipt)
    phase_review = {
        "mode": "VERIFIED_INSTALLER_PHASE_EVIDENCE", "passed": True,
        "phases_verified": 15, "records_verified": 30, "version": VERSION,
        "source_commit": SOURCE, "installer_sha256": installer_info[1],
        "prior_version": PRIOR_VERSION, "prior_source_commit": PRIOR_SOURCE,
        "prior_installer_sha256": PRIOR_INSTALLER_SHA256,
        "session_id": SESSION, "raw_phase_bytes": 456, "raw_phase_sha256": "e" * 64,
        "exact_source_bound": True, "installer_digest_bound": True,
        "single_session_bound": True, "sequence_complete": True,
        "timeouts_respected": True, "maximum_root_process_timeout_seconds": 300,
        "output_drain_timeout_seconds": 10, "maximum_observed_duration_seconds": 1.25,
        "native_windows_acceptance": False, "actual_broker_acceptance": False,
        "live_orders_enabled": False, "money_movement_enabled": False,
        "release_approved": False, "limitations": review.PHASE_LIMITATIONS,
    }
    phase_review_path = tmp_path / review.PHASE_REVIEW_NAME
    phase_review_path.write_text(json.dumps(phase_review, sort_keys=True), encoding="utf-8")
    phase_review_raw = phase_review_path.read_bytes()
    phase_review_info = (len(phase_review_raw), hashlib.sha256(phase_review_raw).hexdigest())
    installer_result = {
        "mode": "VERIFIED_INSTALLER_RESULT_EVIDENCE", "version": VERSION,
        "source_commit": SOURCE, "installer_sha256": installer_info[1],
        "standalone_executable_sha256": executable_info[1],
        "installed_executable_sha256": executable_info[1],
        "reinstalled_executable_sha256": executable_info[1],
        "upgraded_executable_sha256": executable_info[1],
        "prior_version": PRIOR_VERSION, "prior_source_commit": PRIOR_SOURCE,
        "prior_installer_sha256": PRIOR_INSTALLER_SHA256,
        "session_id": SESSION, "raw_result_bytes": 123,
        "raw_result_sha256": "c" * 64, "maximum_root_process_timeout_seconds": 300,
        "phase_review_bytes": phase_review_info[0],
        "phase_review_sha256": phase_review_info[1],
        "raw_phase_bytes": phase_review["raw_phase_bytes"],
        "raw_phase_sha256": phase_review["raw_phase_sha256"],
        "output_drain_timeout_seconds": 10,
        "limitations": review.INSTALLER_RESULT_LIMITATIONS,
        **{key: True for key in review.INSTALLER_RESULT_TRUE},
        **{key: False for key in review.INSTALLER_RESULT_FALSE},
    }
    installer_result_path = tmp_path / review.INSTALLER_RESULT_REVIEW_NAME
    installer_result_path.write_text(json.dumps(installer_result, sort_keys=True), encoding="utf-8")
    installer_result_raw = installer_result_path.read_bytes()
    installer_result_info = (len(installer_result_raw), hashlib.sha256(installer_result_raw).hexdigest())
    binding = {
        "mode": "VERIFIED_INSTALLER_DISTRIBUTION_BINDING", "passed": True,
        "version": VERSION, "source_commit": SOURCE, "installer_name": installer.name,
        "installer_bytes": installer_info[0], "installer_sha256": installer_info[1],
        "prior_version": PRIOR_VERSION, "prior_source_commit": PRIOR_SOURCE,
        "prior_installer_sha256": PRIOR_INSTALLER_SHA256,
        "prior_source_tree": PRIOR_TREE,
        "prior_build_receipt_bytes": prior_receipt_info[0],
        "prior_build_receipt_sha256": prior_receipt_info[1],
        "prior_build_receipt_semantics_bound": True,
        "prior_build_receipt_manifest_bound": True,
        "prior_build_environment_isolated": True,
        "upgraded_executable_sha256": executable_info[1],
        "installer_result_session_id": SESSION,
        "installer_result_review_bytes": installer_result_info[0],
        "installer_result_review_sha256": installer_result_info[1],
        "phase_review_bytes": phase_review_info[0],
        "phase_review_sha256": phase_review_info[1],
        "raw_phase_bytes": phase_review["raw_phase_bytes"],
        "raw_phase_sha256": phase_review["raw_phase_sha256"],
        "phase_review_bound": True, "phase_review_manifest_bound": True,
        "raw_phase_evidence_bound": True,
        "standalone_executable_sha256": executable_info[1],
        "phase_evidence_bound": True, "installer_result_review_bound": True,
        "installer_result_semantics_bound": True, "artifact_manifest_bound": True,
        "standalone_executable_manifest_bound": True,
        "installed_executable_manifest_bound": True,
        "reinstalled_executable_manifest_bound": True,
        "complete_artifact_manifest_bound": True,
        "release_trial_evidence_manifest_bound": True,
        "release_trial_evidence_bytes": release_info[0],
        "release_trial_evidence_sha256": release_info[1],
        "release_trial_evidence_file_bound": True,
        "release_evidence_verification_bytes": receipt_info[0],
        "release_evidence_verification_sha256": receipt_info[1],
        "release_evidence_verification_semantics_bound": True,
        "release_evidence_verification_manifest_bound": True,
        "release_evidence_verification_file_bound": True,
        "probe_tool_manifest_bound": True,
        "review_tool_manifest_bound": True,
        "final_installer_rehashed": True, "native_windows_acceptance": False,
        "actual_broker_acceptance": False, "live_orders_enabled": False,
        "money_movement_enabled": False, "release_approved": False, "limitations": "fixture",
    }
    artifact = manifest(
        [installer, executable, release_evidence, verification_receipt,
         probe_tool, reviewer_tool, phase_review_path,
         installer_result_path, prior_build_receipt], VERSION, SOURCE)
    artifact_raw = json.dumps(artifact, sort_keys=True).encode("utf-8")
    binding_raw = json.dumps(binding, sort_keys=True).encode("utf-8")
    envelope = {
        "schema": "nexus.artifacts.v1", "version": VERSION, "source_commit": SOURCE,
        "signed": False, "release_approved": False, "artifacts": [
            {"name": review.ARTIFACT_MANIFEST_NAME, "bytes": len(artifact_raw),
             "sha256": hashlib.sha256(artifact_raw).hexdigest()},
            {"name": review.DISTRIBUTION_BINDING_NAME, "bytes": len(binding_raw),
             "sha256": hashlib.sha256(binding_raw).hexdigest()},
        ],
    }
    probe = {
        "profile": review.PROBE_PROFILE, "version": VERSION, "source_commit": SOURCE,
        "installer_sha256": installer_info[1], "installed_executable_sha256": executable_info[1],
        "probe_script_sha256": probe_info[1], "session_id": SESSION,
        "timestamp_utc": "2026-10-30T12:34:56.1234567Z", "windows_version": "10.0.26100.1",
        "architecture": "X64", "ordinary_user_token": True, "local_appdata_install": True,
        "local_appdata_data": True, "current_identity_owns_probe": True,
        "directory_acl_inheritance_enabled": True, "file_acl_inheritance_enabled": True,
        "create_write_read_verified": True, "exclusive_lock_verified": True,
        "replace_verified": True, "rename_delete_verified": True, "cleanup_verified": True,
        "private_paths_retained": False, "actual_broker_acceptance": False,
        "live_orders_enabled": False, "money_movement_enabled": False, "release_approved": False,
        "limitations": review.PROBE_LIMITATIONS,
    }
    return (probe, binding, artifact, probe_info, reviewer_info, probe_tool, reviewer_tool,
            envelope, artifact_raw, binding_raw, installer_result, installer_result_raw,
            phase_review, phase_review_raw, phase_review_path,
            release_evidence, release_info, receipt, verification_receipt, receipt_info)


def verify(parts):
    (probe, binding, artifact, probe_info, reviewer_info, _, _, envelope,
     artifact_raw, binding_raw, installer_result, installer_result_raw,
     phase_review, phase_review_raw, _, _, release_info,
     receipt, _, receipt_info) = parts
    return review.verify(probe, binding, installer_result, phase_review, artifact, envelope,
        artifact_manifest_raw=artifact_raw, distribution_binding_raw=binding_raw,
        installer_result_raw=installer_result_raw, phase_review_raw=phase_review_raw,
        expected_version=VERSION, expected_source_commit=SOURCE,
        probe_tool=probe_info, reviewer_tool=reviewer_info,
        executing_reviewer_tool=reviewer_info,
        release_trial_evidence=release_info,
        release_trial_evidence_source_fingerprint=SOURCE_FINGERPRINT,
        release_evidence_verification=receipt,
        release_evidence_verification_raw=parts[18].read_bytes(),
        release_evidence_verification_info=receipt_info)


def test_exact_owner_profile_probe_is_bound_without_promoting_authority(tmp_path):
    assert "external_process_output_drains_bounded" in review.INSTALLER_RESULT_TRUE
    assert "cross_version_upgrade_verified" in review.INSTALLER_RESULT_TRUE
    assert "prior_version_saved_setup_survived_upgrade" in review.INSTALLER_RESULT_TRUE
    assert "process_tree_containment_verified" in review.INSTALLER_RESULT_TRUE
    assert "all_external_processes_bounded" not in review.INSTALLER_RESULT_KEYS
    assert "assigned-job process-tree shutdown" in review.INSTALLER_RESULT_LIMITATIONS
    parts = fixture(tmp_path)
    result = verify(parts)
    assert result["passed"] and result["ordinary_user_profile_checked"]
    assert result["effective_acl_operations_checked"] and result["exact_distribution_bound"]
    assert result["distribution_envelope_bound"] and result["artifact_manifest_file_bound"]
    assert result["distribution_binding_file_bound"]
    assert result["installer_result_review_bound"] and result["installer_result_semantics_bound"]
    assert result["installed_executable_bound"] and result["probe_tool_manifest_bound"]
    assert result["installer_execution_identity_chain_bound"] is True
    assert result["phase_review_artifact_bound"] is True
    assert result["raw_phase_evidence_bound"] is True
    assert result["review_tool_manifest_bound"] and result["executing_reviewer_bound"]
    assert result["complete_artifact_manifest_bound"] is True
    assert result["release_trial_evidence_manifest_bound"] is True
    assert result["release_trial_evidence_file_bound"] is True
    assert result["release_evidence_verification_semantics_bound"] is True
    assert result["release_evidence_verification_manifest_bound"] is True
    assert result["release_evidence_verification_file_bound"] is True
    assert result["prior_source_tree"] == PRIOR_TREE
    assert result["prior_build_receipt_sha256"] == parts[1]["prior_build_receipt_sha256"]
    assert result["prior_build_receipt_semantics_bound"] is True
    assert result["prior_build_receipt_manifest_bound"] is True
    assert result["prior_build_environment_isolated"] is True
    assert result["private_paths_retained"] is False
    assert all(result[key] is False for key in (
        "native_windows_acceptance", "actual_broker_acceptance", "live_orders_enabled",
        "money_movement_enabled", "release_approved"))


def test_owner_rejects_non_prior_upgrade_version(tmp_path):
    parts = list(fixture(tmp_path))
    parts[1]["prior_version"] = "0.999.0"
    parts[10]["prior_version"] = "0.999.0"
    parts[12]["prior_version"] = "0.999.0"
    with pytest.raises(review.OwnerProfileReviewError, match="installer result"):
        verify(parts)


def test_owner_rejects_receipt_report_disagreement_or_promoted_authority(tmp_path):
    parts = list(fixture(tmp_path))
    parts[17]["report_sha256"] = "b" * 64
    parts[18].write_text(json.dumps(parts[17], sort_keys=True), encoding="utf-8")
    parts[19] = _sha(parts[18])
    with pytest.raises(review.OwnerProfileReviewError, match="verification receipt binding"):
        verify(parts)


def test_owner_rejects_receipt_source_fingerprint_disagreement(tmp_path):
    parts = list(fixture(tmp_path))
    parts[17]["source_fingerprint"] = {"files": 445, "sha256": "e" * 64}
    parts[18].write_text(json.dumps(parts[17], sort_keys=True), encoding="utf-8")
    parts[19] = _sha(parts[18])
    with pytest.raises(review.OwnerProfileReviewError, match="verification receipt binding"):
        verify(parts)

    parts = list(fixture(tmp_path / "authority"))
    parts[17]["release_approved"] = True
    parts[18].write_text(json.dumps(parts[17], sort_keys=True), encoding="utf-8")
    parts[19] = _sha(parts[18])
    with pytest.raises(review.OwnerProfileReviewError, match="verification receipt binding"):
        verify(parts)


def test_owner_receipt_parsed_value_must_match_retained_bytes(tmp_path):
    parts = list(fixture(tmp_path))
    parts[17]["source_fingerprint"]["files"] += 1
    with pytest.raises(review.OwnerProfileReviewError,
            match="verification receipt bytes"):
        verify(parts)

def test_owner_requires_manifest_bound_phase_review(tmp_path):
    parts = fixture(tmp_path)
    parts[2]["artifacts"] = [entry for entry in parts[2]["artifacts"]
        if entry["name"] != review.PHASE_REVIEW_NAME]
    with pytest.raises(review.OwnerProfileReviewError, match="manifest tool binding"):
        verify(parts)


@pytest.mark.parametrize("duration", (float("nan"), float("inf"), float("-inf")))
def test_owner_rejects_nonfinite_phase_duration(tmp_path, duration):
    parts = fixture(tmp_path)
    parts[12]["maximum_observed_duration_seconds"] = duration
    with pytest.raises(review.OwnerProfileReviewError, match="phase review binding"):
        verify(parts)


def test_owner_json_loader_rejects_overflow_float(tmp_path):
    path = tmp_path / "overflow.json"
    path.write_text('{"duration":1e999}', encoding="utf-8")
    with pytest.raises(review.OwnerProfileReviewError, match="json"):
        review._load_json_raw(path)


@pytest.mark.parametrize(("target", "key", "value"), (
    ("probe", "ordinary_user_token", False),
    ("probe", "private_paths_retained", True),
    ("probe", "source_commit", "b" * 40),
    ("probe", "installer_sha256", "b" * 64),
    ("probe", "installed_executable_sha256", "b" * 64),
    ("probe", "probe_script_sha256", "b" * 64),
    ("probe", "architecture", "Unknown"),
    ("probe", "windows_version", "private"),
    ("probe", "limitations", "promoted"),
    ("binding", "passed", False),
    ("binding", "installer_result_semantics_bound", False),
    ("binding", "installer_result_review_sha256", "b" * 64),
    ("binding", "release_approved", True),
    ("binding", "installer_sha256", "b" * 64),
    ("binding", "standalone_executable_sha256", "b" * 64),
    ("binding", "installed_executable_manifest_bound", False),
    ("binding", "complete_artifact_manifest_bound", False),
    ("binding", "release_trial_evidence_manifest_bound", False),
    ("binding", "release_trial_evidence_file_bound", False),
    ("binding", "probe_tool_manifest_bound", False),
    ("binding", "review_tool_manifest_bound", False),
    ("manifest", "release_approved", True),
    ("manifest", "source_commit", "b" * 40),
))
def test_stale_private_or_promoted_evidence_is_rejected(tmp_path, target, key, value):
    parts = fixture(tmp_path)
    subject = {"probe": parts[0], "binding": parts[1], "manifest": parts[2]}[target]
    subject[key] = value
    with pytest.raises(review.OwnerProfileReviewError):
        verify(parts)


@pytest.mark.parametrize("key", (
    "complete_artifact_manifest_bound",
    "release_trial_evidence_manifest_bound",
    "release_trial_evidence_file_bound",
    "release_trial_evidence_bytes",
    "release_trial_evidence_sha256",
    "prior_source_tree",
    "prior_build_receipt_bytes",
    "prior_build_receipt_sha256",
    "prior_build_receipt_semantics_bound",
    "prior_build_receipt_manifest_bound",
    "prior_build_environment_isolated",
    "probe_tool_manifest_bound",
    "review_tool_manifest_bound",
))
def test_distribution_binding_requires_explicit_completeness_fields(tmp_path, key):
    parts = fixture(tmp_path)
    del parts[1][key]
    with pytest.raises(review.OwnerProfileReviewError, match="binding shape"):
        verify(parts)


def test_missing_or_changed_manifest_tools_are_rejected(tmp_path):
    parts = fixture(tmp_path)
    parts[2]["artifacts"] = [row for row in parts[2]["artifacts"] if row["name"] != review.PROBE_NAME]
    with pytest.raises(review.OwnerProfileReviewError):
        verify(parts)

    parts = fixture(tmp_path / "second")
    changed = list(parts[3])
    changed[1] = "b" * 64
    with pytest.raises(review.OwnerProfileReviewError):
        review.verify(parts[0], parts[1], parts[10], parts[12], parts[2], parts[7],
            artifact_manifest_raw=parts[8], distribution_binding_raw=parts[9],
            installer_result_raw=parts[11], phase_review_raw=parts[13],
            expected_version=VERSION, expected_source_commit=SOURCE,
            probe_tool=tuple(changed), reviewer_tool=parts[4],
            executing_reviewer_tool=parts[4],
            release_trial_evidence=parts[16],
            release_trial_evidence_source_fingerprint=SOURCE_FINGERPRINT,
            release_evidence_verification=parts[17],
            release_evidence_verification_raw=parts[18].read_bytes(),
            release_evidence_verification_info=parts[19])


def test_owner_review_requires_exact_complete_inner_manifest(tmp_path):
    parts = fixture(tmp_path)
    parts[2]["artifacts"] = [
        row for row in parts[2]["artifacts"]
        if row["name"] != "release-trial-evidence.json"
    ]
    with pytest.raises(review.OwnerProfileReviewError, match="manifest membership"):
        verify(parts)

    parts = fixture(tmp_path / "wrong-name")
    for row in parts[2]["artifacts"]:
        if row["name"] == "release-trial-evidence.json":
            row["name"] = "unexpected.txt"
            break
    with pytest.raises(review.OwnerProfileReviewError, match="manifest membership"):
        verify(parts)


def test_owner_rejects_changed_prior_build_receipt_manifest_entry(tmp_path):
    parts = fixture(tmp_path)
    row = next(entry for entry in parts[2]["artifacts"]
        if entry["name"] == review.PRIOR_BUILD_RECEIPT_NAME)
    row["sha256"] = "8" * 64
    with pytest.raises(review.OwnerProfileReviewError, match="manifest tool binding"):
        verify(parts)

    parts = fixture(tmp_path / "unexpected")
    parts[2]["artifacts"].append({
        "name": "unexpected.txt", "bytes": 1, "sha256": "f" * 64,
    })
    with pytest.raises(review.OwnerProfileReviewError, match="manifest membership"):
        verify(parts)


def test_installer_result_semantics_and_manifest_binding_are_required(tmp_path):
    parts = fixture(tmp_path)
    parts[10]["first_run_paper_defaults"] = False
    with pytest.raises(review.OwnerProfileReviewError, match="installer result"):
        verify(parts)

    parts = fixture(tmp_path / "digest-mismatch")
    parts[10]["reinstalled_executable_sha256"] = "b" * 64
    with pytest.raises(review.OwnerProfileReviewError, match="installer result"):
        verify(parts)

    parts = fixture(tmp_path / "promoted")
    parts[10]["release_approved"] = True
    with pytest.raises(review.OwnerProfileReviewError, match="installer result"):
        verify(parts)

    parts = fixture(tmp_path / "missing")
    parts[2]["artifacts"] = [entry for entry in parts[2]["artifacts"]
        if entry["name"] != review.INSTALLER_RESULT_REVIEW_NAME]
    with pytest.raises(review.OwnerProfileReviewError, match="manifest tool binding"):
        verify(parts)

    parts = list(fixture(tmp_path / "changed-bytes"))
    parts[11] = parts[11] + b"\n"
    with pytest.raises(review.OwnerProfileReviewError, match="installer result binding"):
        verify(tuple(parts))


def test_executing_reviewer_must_match_manifest_bound_shipped_reviewer(tmp_path):
    parts=fixture(tmp_path)
    changed=(parts[4][0]+1,'b'*64)
    with pytest.raises(review.OwnerProfileReviewError,match='executing reviewer binding'):
        review.verify(parts[0],parts[1],parts[10],parts[12],parts[2],parts[7],
            artifact_manifest_raw=parts[8],distribution_binding_raw=parts[9],
            installer_result_raw=parts[11],phase_review_raw=parts[13],
            expected_version=VERSION,expected_source_commit=SOURCE,
            probe_tool=parts[3],reviewer_tool=parts[4],
            executing_reviewer_tool=changed,
            release_trial_evidence=parts[16],
            release_trial_evidence_source_fingerprint=SOURCE_FINGERPRINT,
            release_evidence_verification=parts[17],
            release_evidence_verification_raw=parts[18].read_bytes(),
            release_evidence_verification_info=parts[19])


def test_owner_rejects_release_evidence_not_matching_binding_or_manifest(tmp_path):
    parts = fixture(tmp_path)
    changed = (parts[16][0], "b" * 64)
    with pytest.raises(review.OwnerProfileReviewError,
            match="verification receipt binding"):
        review.verify(parts[0], parts[1], parts[10], parts[12], parts[2], parts[7],
            artifact_manifest_raw=parts[8], distribution_binding_raw=parts[9],
            installer_result_raw=parts[11], phase_review_raw=parts[13],
            expected_version=VERSION, expected_source_commit=SOURCE,
            probe_tool=parts[3], reviewer_tool=parts[4],
            executing_reviewer_tool=parts[4], release_trial_evidence=changed,
            release_trial_evidence_source_fingerprint=SOURCE_FINGERPRINT,
            release_evidence_verification=parts[17],
            release_evidence_verification_raw=parts[18].read_bytes(),
            release_evidence_verification_info=parts[19])

    parts = fixture(tmp_path / "binding")
    parts[1]["release_trial_evidence_sha256"] = "b" * 64
    with pytest.raises(review.OwnerProfileReviewError,
            match="release evidence binding"):
        verify(parts)


def test_owner_release_evidence_reader_returns_exact_fingerprint_and_rejects_duplicates(tmp_path):
    target = tmp_path / review.RELEASE_TRIAL_EVIDENCE_NAME
    target.write_text(json.dumps({"source_fingerprint": SOURCE_FINGERPRINT}), encoding="utf-8")
    info, fingerprint = review._release_evidence(target)
    assert info == _sha(target)
    assert fingerprint == SOURCE_FINGERPRINT

    target.write_text(
        '{"source_fingerprint":{"files":445,"sha256":"' + "f" * 64
        + '"},"source_fingerprint":{"files":445,"sha256":"' + "e" * 64 + '"}}',
        encoding="utf-8",
    )
    with pytest.raises(review.OwnerProfileReviewError, match="release evidence json"):
        review._release_evidence(target)

    parts = fixture(tmp_path / "manifest")
    row = next(entry for entry in parts[2]["artifacts"]
        if entry["name"] == review.RELEASE_TRIAL_EVIDENCE_NAME)
    row["bytes"] += 1
    with pytest.raises(review.OwnerProfileReviewError,
            match="release evidence binding"):
        verify(parts)


@pytest.mark.parametrize("kind", ("empty", "symlink", "hardlink", "oversized"))
def test_owner_release_evidence_reader_rejects_unsafe_files(tmp_path, kind):
    target = tmp_path / review.RELEASE_TRIAL_EVIDENCE_NAME
    if kind == "empty":
        target.write_bytes(b"")
    elif kind == "symlink":
        real = tmp_path / "real-release-evidence.json"
        real.write_bytes(b"{}")
        try:
            target.symlink_to(real)
        except OSError as exc:
            if (exc.errno in {errno.EPERM, errno.EACCES, errno.ENOTSUP}
                    or getattr(exc, "winerror", None) == 1314):
                pytest.skip("symlink creation is unavailable")
            raise
    elif kind == "hardlink":
        target.write_bytes(b"{}")
        os.link(target, tmp_path / "release-evidence-alias.json")
    else:
        target.write_bytes(b"x" * (review.MAX_RELEASE_EVIDENCE_BYTES + 1))
    with pytest.raises(review.OwnerProfileReviewError, match="file"):
        review._read_bytes(target, review.MAX_RELEASE_EVIDENCE_BYTES)


def test_owner_reader_rejects_path_rebinding(tmp_path, monkeypatch):
    target = tmp_path / review.RELEASE_TRIAL_EVIDENCE_NAME
    target.write_bytes(b"{}")
    original_lstat = review.Path.lstat
    samples = 0

    def rebound_lstat(path):
        nonlocal samples
        observed = original_lstat(path)
        if path == target:
            samples += 1
            if samples > 1:
                return SimpleNamespace(
                    st_mode=observed.st_mode, st_dev=observed.st_dev,
                    st_ino=observed.st_ino + 1, st_nlink=observed.st_nlink,
                    st_size=observed.st_size, st_mtime_ns=observed.st_mtime_ns,
                    st_ctime_ns=observed.st_ctime_ns,
                    st_file_attributes=getattr(observed, "st_file_attributes", 0),
                )
        return observed

    monkeypatch.setattr(review.Path, "lstat", rebound_lstat)
    with pytest.raises(review.OwnerProfileReviewError, match="file changed"):
        review._read_bytes(target, review.MAX_RELEASE_EVIDENCE_BYTES)


def test_owner_reader_rejects_fifo_before_open(tmp_path, monkeypatch):
    if not hasattr(os, "mkfifo"):
        pytest.skip("FIFO fixture requires POSIX")
    target = tmp_path / review.RELEASE_TRIAL_EVIDENCE_NAME
    os.mkfifo(target)

    def must_not_open(*_args, **_kwargs):
        raise AssertionError("non-regular input reached open")

    monkeypatch.setattr(review.os, "open", must_not_open)
    with pytest.raises(review.OwnerProfileReviewError, match="file"):
        review._read_bytes(target, review.MAX_RELEASE_EVIDENCE_BYTES)


@pytest.mark.parametrize("kind", ("wrong-name", "duplicate", "hardlink", "oversized"))
def test_owner_verification_receipt_reader_is_named_bounded_and_unambiguous(tmp_path, kind):
    name = "unexpected.json" if kind == "wrong-name" else review.RELEASE_EVIDENCE_VERIFICATION_NAME
    target = tmp_path / name
    if kind == "duplicate":
        target.write_bytes(b'{"passed":true,"passed":false}')
    elif kind == "hardlink":
        target.write_bytes(b"{}")
        os.link(target, tmp_path / "receipt-alias.json")
    elif kind == "oversized":
        target.write_bytes(b"x" * (review.MAX_JSON_BYTES + 1))
    else:
        target.write_bytes(b"{}")
    with pytest.raises(review.OwnerProfileReviewError,
            match="verification receipt (file|json)"):
        review._release_evidence_verification(target)


@pytest.mark.parametrize("target", ["binding", "manifest"])
def test_semantically_equivalent_inner_file_substitution_breaks_outer_envelope(tmp_path, target):
    parts = fixture(tmp_path)
    changed = list(parts)
    index = 9 if target == "binding" else 8
    changed[index] = json.dumps(parts[1 if target == "binding" else 2],
        sort_keys=True, indent=2).encode("utf-8")
    assert json.loads(changed[index]) == (parts[1] if target == "binding" else parts[2])
    with pytest.raises(review.OwnerProfileReviewError, match="distribution envelope"):
        verify(tuple(changed))


def test_probe_timestamp_session_and_exact_shape_are_strict(tmp_path):
    for key, value in (("timestamp_utc", "2026-10-30T13:34:56+01:00"),
                       ("session_id", "not-a-session")):
        parts = fixture(tmp_path / key)
        parts[0][key] = value
        with pytest.raises(review.OwnerProfileReviewError):
            verify(parts)
    parts = fixture(tmp_path / "extra")
    parts[0]["private_path"] = "C:/private"
    with pytest.raises(review.OwnerProfileReviewError):
        verify(parts)


def test_cli_refuses_duplicate_json_and_output_overwrite(tmp_path, monkeypatch, capsys):
    parts = fixture(tmp_path)
    (probe, binding, artifact, _, _, probe_tool, reviewer_tool, envelope,
     artifact_raw, binding_raw, installer_result, installer_result_raw,
     phase_review, phase_review_raw, phase_review_path,
     release_evidence, _, _, verification_receipt, _) = parts
    probe_path = tmp_path / "probe.json"
    binding_path = tmp_path / "binding.json"
    manifest_path = tmp_path / "manifest.json"
    envelope_path = tmp_path / "distribution-envelope.json"
    installer_result_path = tmp_path / review.INSTALLER_RESULT_REVIEW_NAME
    output = tmp_path / "review.json"
    probe_path.write_text(json.dumps(probe), encoding="utf-8")
    binding_path.write_bytes(binding_raw)
    manifest_path.write_bytes(artifact_raw)
    envelope_path.write_text(json.dumps(envelope), encoding="utf-8")
    installer_result_path.write_bytes(installer_result_raw)
    phase_review_path.write_bytes(phase_review_raw)
    monkeypatch.setattr("sys.argv", ["owner-review", "--probe", str(probe_path),
        "--distribution-binding", str(binding_path), "--artifact-manifest", str(manifest_path),
        "--installer-result-review", str(installer_result_path),
        "--phase-review", str(phase_review_path),
        "--distribution-envelope", str(envelope_path),
        "--release-trial-evidence", str(release_evidence),
        "--release-evidence-verification", str(verification_receipt),
        "--probe-tool", str(probe_tool), "--review-tool", str(reviewer_tool), "--expected-version", VERSION,
        "--expected-source-commit", SOURCE, "--output", str(output)])
    assert review.main() == 0
    assert json.loads(output.read_text())["mode"] == "VERIFIED_OWNER_WINDOWS_PROFILE_REVIEW"
    assert review.main() == 1
    assert "OWNER_WINDOWS_PROFILE_REVIEW_FAILED" in capsys.readouterr().out

    output.unlink()
    probe_path.write_bytes(b'{"profile":1,"profile":2}')
    assert review.main() == 1


@pytest.mark.parametrize("missing", ("release-trial-evidence", "release-evidence-verification"))
def test_cli_requires_release_evidence_arguments(tmp_path, monkeypatch, missing):
    parts = fixture(tmp_path)
    (probe, _, _, _, _, probe_tool, reviewer_tool, envelope,
     artifact_raw, binding_raw, _, installer_result_raw,
     _, phase_review_raw, phase_review_path, release_evidence, _, _, verification_receipt, _) = parts
    probe_path = tmp_path / "probe.json"
    binding_path = tmp_path / "binding.json"
    manifest_path = tmp_path / "manifest.json"
    envelope_path = tmp_path / "distribution-envelope.json"
    installer_result_path = tmp_path / review.INSTALLER_RESULT_REVIEW_NAME
    probe_path.write_text(json.dumps(probe), encoding="utf-8")
    binding_path.write_bytes(binding_raw)
    manifest_path.write_bytes(artifact_raw)
    envelope_path.write_text(json.dumps(envelope), encoding="utf-8")
    installer_result_path.write_bytes(installer_result_raw)
    phase_review_path.write_bytes(phase_review_raw)
    argv = ["owner-review", "--probe", str(probe_path),
        "--distribution-binding", str(binding_path), "--artifact-manifest", str(manifest_path),
        "--installer-result-review", str(installer_result_path),
        "--phase-review", str(phase_review_path),
        "--distribution-envelope", str(envelope_path),
        "--probe-tool", str(probe_tool), "--review-tool", str(reviewer_tool),
        "--expected-version", VERSION, "--expected-source-commit", SOURCE,
        "--output", str(tmp_path / "review.json")]
    if missing != "release-trial-evidence":
        argv.extend(["--release-trial-evidence", str(release_evidence)])
    if missing != "release-evidence-verification":
        argv.extend(["--release-evidence-verification", str(verification_receipt)])
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as exc:
        review.main()
    assert exc.value.code == 2


def test_cli_rejects_different_executing_reviewer_copy(tmp_path,monkeypatch,capsys):
    parts=fixture(tmp_path)
    (probe,binding,artifact,_,_,probe_tool,reviewer_tool,envelope,artifact_raw,binding_raw,
     installer_result,installer_result_raw,phase_review,phase_review_raw,phase_review_path,
     release_evidence,_,_,verification_receipt,_)=parts
    probe_path=tmp_path/'probe.json';probe_path.write_text(json.dumps(probe),encoding='utf-8')
    binding_path=tmp_path/'binding.json';binding_path.write_bytes(binding_raw)
    manifest_path=tmp_path/'manifest.json';manifest_path.write_bytes(artifact_raw)
    envelope_path=tmp_path/'distribution-envelope.json';envelope_path.write_text(json.dumps(envelope),encoding='utf-8')
    installer_result_path=tmp_path/review.INSTALLER_RESULT_REVIEW_NAME
    installer_result_path.write_bytes(installer_result_raw)
    phase_review_path.write_bytes(phase_review_raw)
    modified_dir=tmp_path/'executing';modified_dir.mkdir()
    modified=modified_dir/review.REVIEWER_NAME
    modified.write_bytes(reviewer_tool.read_bytes()+b'\n# different executing reviewer\n')
    output=tmp_path/'review.json'
    monkeypatch.setattr(review,'__file__',str(modified))
    monkeypatch.setattr('sys.argv',['owner-review','--probe',str(probe_path),
        '--distribution-binding',str(binding_path),'--artifact-manifest',str(manifest_path),
        '--installer-result-review',str(installer_result_path),
        '--phase-review',str(phase_review_path),
        '--distribution-envelope',str(envelope_path),
        '--release-trial-evidence',str(release_evidence),
        '--release-evidence-verification',str(verification_receipt),
        '--probe-tool',str(probe_tool),
        '--review-tool',str(reviewer_tool),'--expected-version',VERSION,
        '--expected-source-commit',SOURCE,'--output',str(output)])
    assert review.main()==1 and not output.exists()
    assert 'OWNER_WINDOWS_PROFILE_REVIEW_FAILED' in capsys.readouterr().out


def test_powershell_probe_retains_no_identity_or_path_fields():
    script = (ROOT / "tools/windows_owner_profile_probe.ps1").read_text(encoding="utf-8")
    assert "IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)" in script
    assert "AreAccessRulesProtected" in script
    assert "[IO.File]::Replace" in script and "[IO.FileShare]::None" in script
    assert "Remove-Item -LiteralPath $probeRoot -Recurse -Force" in script
    assert "private_paths_retained = $false" in script
    assert "actual_broker_acceptance = $false" in script
    assert "live_orders_enabled = $false" in script
    assert "money_movement_enabled = $false" in script
    assert "release_approved = $false" in script
    record = script[script.index("$record = [ordered]@{"):]
    assert "identity.Name" not in record and "identity.User.Value" not in record
    assert "installer_path =" not in record and "executable_path =" not in record and "data_path =" not in record
