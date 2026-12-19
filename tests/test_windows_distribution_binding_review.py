import errno
import json
import os
import hashlib
from types import SimpleNamespace

import pytest

from nexus.artifact_manifest import manifest
from tools import windows_distribution_binding_review as review


VERSION = "0.340.535"
SOURCE = "a" * 40
PRIOR_VERSION = "0.340.252"
PRIOR_SOURCE = "b" * 40
PRIOR_TREE = "c" * 40
PRIOR_INSTALLER_SHA256 = "d" * 64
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


def fixture(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    installer = tmp_path / f"NexusOperative-Setup-{VERSION}.exe"
    installer.write_bytes(b"installer distribution fixture")
    standalone = tmp_path / "NexusOperative.exe"
    standalone.write_bytes(b"standalone executable fixture")
    standalone_digest = hashlib.sha256(standalone.read_bytes()).hexdigest()
    size, digest = review._installer(installer)
    phase = {
        "mode": "VERIFIED_INSTALLER_PHASE_EVIDENCE", "passed": True,
        "phases_verified": 15, "records_verified": 30, "version": VERSION,
        "source_commit": SOURCE, "installer_sha256": digest,
        "prior_version": PRIOR_VERSION, "prior_source_commit": PRIOR_SOURCE,
        "prior_installer_sha256": PRIOR_INSTALLER_SHA256,
        "session_id": "12345678-1234-4234-8234-123456789abc",
        "raw_phase_bytes": 456, "raw_phase_sha256": "e" * 64,
        "exact_source_bound": True, "installer_digest_bound": True, "single_session_bound": True,
        "sequence_complete": True, "timeouts_respected": True,
        "maximum_root_process_timeout_seconds": 300, "output_drain_timeout_seconds": 10,
        "maximum_observed_duration_seconds": 1, "native_windows_acceptance": False,
        "actual_broker_acceptance": False, "live_orders_enabled": False,
        "money_movement_enabled": False, "release_approved": False,
        "limitations": review.PHASE_LIMITATIONS,
    }
    phase_path = tmp_path / review.PHASE_REVIEW_NAME
    phase_path.write_text(json.dumps(phase, sort_keys=True), encoding="utf-8")
    phase_raw = phase_path.read_bytes()
    result_review = {
        "mode": "VERIFIED_INSTALLER_RESULT_EVIDENCE", "version": VERSION,
        "source_commit": SOURCE, "installer_sha256": digest,
        "standalone_executable_sha256": standalone_digest,
        "installed_executable_sha256": standalone_digest,
        "reinstalled_executable_sha256": standalone_digest,
        "upgraded_executable_sha256": standalone_digest,
        "prior_version": PRIOR_VERSION, "prior_source_commit": PRIOR_SOURCE,
        "prior_installer_sha256": PRIOR_INSTALLER_SHA256,
        "session_id": phase["session_id"], "raw_result_bytes": 123,
        "raw_result_sha256": "c" * 64, "maximum_root_process_timeout_seconds": 300,
        "phase_review_bytes": len(phase_raw),
        "phase_review_sha256": hashlib.sha256(phase_raw).hexdigest(),
        "raw_phase_bytes": phase["raw_phase_bytes"],
        "raw_phase_sha256": phase["raw_phase_sha256"],
        "output_drain_timeout_seconds": 10,
        "limitations": review.RESULT_LIMITATIONS,
        **{key: True for key in review.RESULT_TRUE},
        **{key: False for key in review.RESULT_FALSE},
    }
    result_path = tmp_path / review.INSTALLER_RESULT_REVIEW_NAME
    result_path.write_text(json.dumps(result_review, sort_keys=True), encoding="utf-8")
    result_raw = result_path.read_bytes()
    release_evidence = tmp_path / "release-trial-evidence.json"
    probe_tool = tmp_path / "windows-owner-profile-probe.ps1"
    reviewer_tool = tmp_path / "windows-owner-profile-review.py"
    release_evidence.write_text(json.dumps({
        "source_fingerprint": SOURCE_FINGERPRINT,
    }, sort_keys=True), encoding="utf-8")
    release_raw = release_evidence.read_bytes()
    release_info = (len(release_raw), hashlib.sha256(release_raw).hexdigest())
    verification_receipt = tmp_path / "release-evidence-verification.json"
    receipt = {
        "mode": "VERIFIED_OFFLINE_EVIDENCE_ONLY", "version": VERSION, "passed": True,
        "source_fingerprint": dict(SOURCE_FINGERPRINT),
        "profiles_verified": 16, "report_sha256": release_info[1],
        **{key: False for key in RECEIPT_FLAGS},
        "limitations": RECEIPT_LIMITATIONS,
    }
    verification_receipt.write_text(json.dumps(receipt, sort_keys=True), encoding="utf-8")
    probe_tool.write_bytes(b"probe tool fixture")
    reviewer_tool.write_bytes(b"review tool fixture")
    prior_build_receipt = tmp_path / "prior-build-receipt.json"
    prior_receipt = {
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
    }
    prior_build_receipt.write_text(
        json.dumps(prior_receipt, sort_keys=True), encoding="utf-8")
    artifact = manifest([
        installer, standalone, release_evidence, verification_receipt, phase_path, result_path,
        probe_tool, reviewer_tool, prior_build_receipt,
    ], VERSION, SOURCE)
    receipt_info = (len(verification_receipt.read_bytes()),
                    hashlib.sha256(verification_receipt.read_bytes()).hexdigest())
    prior_receipt_raw = prior_build_receipt.read_bytes()
    return (installer, size, digest, phase, result_review, result_raw, artifact,
            release_evidence, release_info, receipt, verification_receipt, receipt_info,
            prior_receipt, prior_receipt_raw)


def verify(installer, size, digest, phase, result_review, result_raw, artifact,
           release_evidence, release_info, receipt, verification_receipt, receipt_info,
           prior_receipt, prior_receipt_raw):
    phase_raw = json.dumps(phase, sort_keys=True).encode()
    return review.verify(phase, result_review, artifact,
        phase_review_bytes=len(phase_raw),
        phase_review_sha256=hashlib.sha256(phase_raw).hexdigest(),
        installer_result_bytes=len(result_raw),
        installer_result_sha256=hashlib.sha256(result_raw).hexdigest(),
        release_trial_evidence_bytes=release_info[0],
        release_trial_evidence_sha256=release_info[1],
        release_trial_evidence_source_fingerprint=SOURCE_FINGERPRINT,
        release_evidence_verification=receipt,
        release_evidence_verification_raw=verification_receipt.read_bytes(),
        release_evidence_verification_bytes=receipt_info[0],
        release_evidence_verification_sha256=receipt_info[1],
        prior_build_receipt=prior_receipt,
        prior_build_receipt_raw=prior_receipt_raw,
        prior_build_receipt_bytes=len(prior_receipt_raw),
        prior_build_receipt_sha256=hashlib.sha256(prior_receipt_raw).hexdigest(),
        expected_version=VERSION, expected_source_commit=SOURCE,
        installer_name=installer.name, installer_bytes=size, installer_sha256=digest)


def test_exact_phase_installer_and_manifest_binding_passes(tmp_path):
    assert "external_process_output_drains_bounded" in review.RESULT_TRUE
    assert "cross_version_upgrade_verified" in review.RESULT_TRUE
    assert "prior_version_saved_setup_survived_upgrade" in review.RESULT_TRUE
    assert "process_tree_containment_verified" in review.RESULT_TRUE
    assert "all_external_processes_bounded" not in review.RESULT_KEYS
    assert "assigned-job process-tree shutdown" in review.RESULT_LIMITATIONS
    parts = fixture(tmp_path)
    result = verify(*parts)
    assert result["passed"] and result["phase_evidence_bound"] and result["artifact_manifest_bound"]
    assert result["final_installer_rehashed"] and result["installer_sha256"] == parts[2]
    assert result["installer_result_review_bound"] and result["installer_result_semantics_bound"]
    assert result["standalone_executable_sha256"] == parts[4]["standalone_executable_sha256"]
    assert result["standalone_executable_manifest_bound"] is True
    assert result["installed_executable_manifest_bound"] is True
    assert result["reinstalled_executable_manifest_bound"] is True
    assert result["complete_artifact_manifest_bound"] is True
    assert result["release_trial_evidence_manifest_bound"] is True
    assert result["release_trial_evidence_bytes"] == parts[8][0]
    assert result["release_trial_evidence_sha256"] == parts[8][1]
    assert result["release_trial_evidence_file_bound"] is True
    assert result["release_evidence_verification_semantics_bound"] is True
    assert result["release_evidence_verification_manifest_bound"] is True
    assert result["release_evidence_verification_file_bound"] is True
    assert result["release_evidence_verification_bytes"] == parts[11][0]
    assert result["release_evidence_verification_sha256"] == parts[11][1]
    assert result["probe_tool_manifest_bound"] is True
    assert result["review_tool_manifest_bound"] is True
    assert result["prior_source_tree"] == PRIOR_TREE
    assert result["prior_build_receipt_semantics_bound"] is True
    assert result["prior_build_receipt_manifest_bound"] is True
    assert result["prior_build_environment_isolated"] is True
    assert result["prior_build_receipt_bytes"] == len(parts[13])
    assert result["prior_build_receipt_sha256"] == hashlib.sha256(parts[13]).hexdigest()
    assert result["installer_result_session_id"] == parts[3]["session_id"]
    assert result["phase_review_manifest_bound"] is True
    assert result["phase_review_bytes"] == parts[4]["phase_review_bytes"]
    assert result["phase_review_sha256"] == parts[4]["phase_review_sha256"]
    assert all(result[key] is False for key in (
        "native_windows_acceptance", "actual_broker_acceptance", "live_orders_enabled",
        "money_movement_enabled", "release_approved"))


def test_distribution_rejects_non_prior_upgrade_version(tmp_path):
    parts = list(fixture(tmp_path))
    parts[3]["prior_version"] = "0.999.0"
    parts[4]["prior_version"] = "0.999.0"
    with pytest.raises(review.DistributionBindingError, match="phase binding"):
        verify(*parts)


@pytest.mark.parametrize(("key", "value"), (
    ("prior_source_tree", "not-a-tree"),
    ("prior_installer_sha256", "e" * 64),
    ("isolated_venv", False),
    ("current_editable_source_visible", True),
    ("tracked_source_clean_post_build", False),
    ("pyinstaller_version", "7.0.0"),
    ("dependency_lock_entries", 0),
    ("dependency_lock_sha256", "not-a-digest"),
))
def test_prior_build_receipt_must_bind_exact_isolated_installer(tmp_path, key, value):
    parts = list(fixture(tmp_path))
    parts[12][key] = value
    parts[13] = json.dumps(parts[12], sort_keys=True).encode("utf-8")
    entry = next(row for row in parts[6]["artifacts"]
        if row["name"] == review.PRIOR_BUILD_RECEIPT_NAME)
    entry["bytes"] = len(parts[13])
    entry["sha256"] = hashlib.sha256(parts[13]).hexdigest()
    with pytest.raises(review.DistributionBindingError, match="prior build receipt"):
        verify(*parts)


def test_release_evidence_verification_receipt_must_match_report_and_keep_authority_false(tmp_path):
    parts = list(fixture(tmp_path))
    parts[9]["report_sha256"] = "b" * 64
    parts[10].write_text(json.dumps(parts[9], sort_keys=True), encoding="utf-8")
    parts[11] = (len(parts[10].read_bytes()), hashlib.sha256(parts[10].read_bytes()).hexdigest())
    with pytest.raises(review.DistributionBindingError, match="verification receipt binding"):
        verify(*parts)


def test_release_evidence_verification_receipt_must_match_report_source_fingerprint(tmp_path):
    parts = list(fixture(tmp_path))
    parts[9]["source_fingerprint"] = {"files": 445, "sha256": "e" * 64}
    parts[10].write_text(json.dumps(parts[9], sort_keys=True), encoding="utf-8")
    parts[11] = (len(parts[10].read_bytes()), hashlib.sha256(parts[10].read_bytes()).hexdigest())
    with pytest.raises(review.DistributionBindingError, match="verification receipt binding"):
        verify(*parts)

    parts = list(fixture(tmp_path / "authority"))
    parts[9]["actual_broker_acceptance"] = True
    parts[10].write_text(json.dumps(parts[9], sort_keys=True), encoding="utf-8")
    parts[11] = (len(parts[10].read_bytes()), hashlib.sha256(parts[10].read_bytes()).hexdigest())
    with pytest.raises(review.DistributionBindingError, match="verification receipt binding"):
        verify(*parts)


def test_release_evidence_verification_parsed_value_must_match_retained_bytes(tmp_path):
    parts = list(fixture(tmp_path))
    parts[9]["source_fingerprint"]["files"] += 1
    with pytest.raises(review.DistributionBindingError,
            match="verification receipt bytes"):
        verify(*parts)

def test_substituted_phase_review_is_rejected_against_result_binding(tmp_path):
    parts = list(fixture(tmp_path))
    parts[3]["maximum_observed_duration_seconds"] = 314
    with pytest.raises(review.DistributionBindingError, match="phase review binding"):
        verify(*parts)


def test_missing_or_changed_phase_review_manifest_entry_is_rejected(tmp_path):
    parts = fixture(tmp_path)
    parts[6]["artifacts"] = [entry for entry in parts[6]["artifacts"]
        if entry["name"] != review.PHASE_REVIEW_NAME]
    with pytest.raises(review.DistributionBindingError, match="phase review manifest binding"):
        verify(*parts)


@pytest.mark.parametrize("mutation", (
    lambda phase, result, artifact: phase.update(version="0.340.46"),
    lambda phase, result, artifact: phase.update(source_commit="b" * 40),
    lambda phase, result, artifact: phase.update(installer_sha256="b" * 64),
    lambda phase, result, artifact: phase.update(session_id="not-a-session"),
    lambda phase, result, artifact: phase.update(passed=False),
    lambda phase, result, artifact: phase.update(phases_verified=10.0),
    lambda phase, result, artifact: phase.update(records_verified=20.0),
    lambda phase, result, artifact: phase.update(maximum_root_process_timeout_seconds=300.0),
    lambda phase, result, artifact: phase.update(output_drain_timeout_seconds=10.0),
    lambda phase, result, artifact: phase.update(release_approved=True),
    lambda phase, result, artifact: result.update(version="0.340.46"),
    lambda phase, result, artifact: result.update(source_commit="b" * 40),
    lambda phase, result, artifact: result.update(installer_sha256="b" * 64),
    lambda phase, result, artifact: result.update(installed_executable_sha256="b" * 64),
    lambda phase, result, artifact: result.update(reinstalled_executable_sha256="b" * 64),
    lambda phase, result, artifact: result.update(session_id="not-a-session"),
    lambda phase, result, artifact: result.update(first_run_paper_defaults=False),
    lambda phase, result, artifact: result.update(release_approved=True),
    lambda phase, result, artifact: artifact.update(version="0.340.46"),
    lambda phase, result, artifact: artifact.update(source_commit="b" * 40),
    lambda phase, result, artifact: artifact.update(release_approved=True),
    lambda phase, result, artifact: artifact["artifacts"][0].update(bytes=1),
    lambda phase, result, artifact: artifact["artifacts"][0].update(sha256="b" * 64),
    lambda phase, result, artifact: artifact["artifacts"].append({"name": "../escape", "bytes": 1, "sha256": "b" * 64}),
))
def test_stale_or_promoted_phase_and_manifest_are_rejected(tmp_path, mutation):
    parts = fixture(tmp_path)
    mutation(parts[3], parts[4], parts[6])
    with pytest.raises(review.DistributionBindingError):
        verify(*parts)


def test_missing_or_changed_result_review_manifest_entry_is_rejected(tmp_path):
    parts = fixture(tmp_path)
    parts[6]["artifacts"] = [entry for entry in parts[6]["artifacts"]
        if entry["name"] != review.INSTALLER_RESULT_REVIEW_NAME]
    with pytest.raises(review.DistributionBindingError, match="result review manifest binding"):
        verify(*parts)


def test_missing_or_changed_standalone_manifest_entry_is_rejected(tmp_path):
    parts = fixture(tmp_path)
    parts[6]["artifacts"] = [entry for entry in parts[6]["artifacts"]
        if entry["name"] != "NexusOperative.exe"]
    with pytest.raises(review.DistributionBindingError,
            match="standalone manifest binding"):
        verify(*parts)

    parts = fixture(tmp_path / "changed-standalone")
    entry = next(row for row in parts[6]["artifacts"]
        if row["name"] == "NexusOperative.exe")
    entry["sha256"] = "e" * 64
    with pytest.raises(review.DistributionBindingError,
            match="standalone manifest binding"):
        verify(*parts)

    parts = fixture(tmp_path / "changed")
    entry = next(row for row in parts[6]["artifacts"]
        if row["name"] == review.INSTALLER_RESULT_REVIEW_NAME)
    entry["sha256"] = "d" * 64
    with pytest.raises(review.DistributionBindingError, match="result review manifest binding"):
        verify(*parts)


@pytest.mark.parametrize("name", (
    "release-trial-evidence.json",
    "windows-owner-profile-probe.ps1",
    "windows-owner-profile-review.py",
))
def test_complete_distribution_manifest_rejects_missing_release_artifact(tmp_path, name):
    parts = fixture(tmp_path)
    parts[6]["artifacts"] = [
        entry for entry in parts[6]["artifacts"] if entry["name"] != name
    ]
    with pytest.raises(review.DistributionBindingError, match="artifact manifest membership"):
        verify(*parts)


def test_complete_distribution_manifest_rejects_unexpected_artifact(tmp_path):
    parts = fixture(tmp_path)
    parts[6]["artifacts"].append({
        "name": "unexpected.txt", "bytes": 1, "sha256": "f" * 64,
    })
    with pytest.raises(review.DistributionBindingError, match="artifact manifest membership"):
        verify(*parts)


def test_complete_distribution_manifest_rejects_wrong_name_at_same_count(tmp_path):
    parts = fixture(tmp_path)
    for entry in parts[6]["artifacts"]:
        if entry["name"] == "release-trial-evidence.json":
            entry["name"] = "unexpected.txt"
            break
    with pytest.raises(review.DistributionBindingError, match="artifact manifest membership"):
        verify(*parts)


def test_release_evidence_manifest_row_must_match_observed_bytes(tmp_path):
    parts = fixture(tmp_path)
    entry = next(row for row in parts[6]["artifacts"]
        if row["name"] == review.RELEASE_TRIAL_EVIDENCE_NAME)
    entry["sha256"] = "d" * 64
    with pytest.raises(review.DistributionBindingError,
            match="release evidence manifest binding"):
        verify(*parts)


def test_release_evidence_reader_returns_exact_fingerprint_and_rejects_duplicates(tmp_path):
    target = tmp_path / review.RELEASE_TRIAL_EVIDENCE_NAME
    target.write_text(json.dumps({"source_fingerprint": SOURCE_FINGERPRINT}), encoding="utf-8")
    size, digest, fingerprint = review._release_evidence(target)
    assert size == len(target.read_bytes())
    assert digest == hashlib.sha256(target.read_bytes()).hexdigest()
    assert fingerprint == SOURCE_FINGERPRINT

    target.write_text(
        '{"source_fingerprint":{"files":445,"sha256":"' + "f" * 64
        + '"},"source_fingerprint":{"files":445,"sha256":"' + "e" * 64 + '"}}',
        encoding="utf-8",
    )
    with pytest.raises(review.DistributionBindingError, match="release evidence json"):
        review._release_evidence(target)


@pytest.mark.parametrize("kind", ("empty", "symlink", "hardlink", "oversized"))
def test_release_evidence_reader_rejects_unsafe_files(tmp_path, kind):
    target = tmp_path / review.RELEASE_TRIAL_EVIDENCE_NAME
    if kind == "empty":
        target.write_bytes(b"")
    elif kind == "symlink":
        real = tmp_path / "real-evidence.json"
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
        os.link(target, tmp_path / "retained-evidence-alias.json")
    else:
        target.write_bytes(b"x" * (review.MAX_RELEASE_EVIDENCE_BYTES + 1))
    with pytest.raises(review.DistributionBindingError,
            match="release evidence file"):
        review._release_evidence(target)


def test_release_evidence_reader_rejects_path_rebinding(tmp_path, monkeypatch):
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
    with pytest.raises(review.DistributionBindingError,
            match="release evidence changed"):
        review._release_evidence(target)


@pytest.mark.parametrize("kind", ("empty", "symlink", "hardlink", "oversized", "duplicate"))
def test_verification_receipt_reader_rejects_unsafe_or_ambiguous_files(tmp_path, kind):
    target = tmp_path / review.RELEASE_EVIDENCE_VERIFICATION_NAME
    if kind == "empty":
        target.write_bytes(b"")
    elif kind == "symlink":
        real = tmp_path / "real-verification.json"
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
        os.link(target, tmp_path / "retained-verification-alias.json")
    elif kind == "oversized":
        target.write_bytes(b"x" * (review.MAX_JSON_BYTES + 1))
    else:
        target.write_bytes(b'{"passed":true,"passed":false}')
    with pytest.raises(review.DistributionBindingError,
            match="verification receipt (file|json)"):
        review._release_evidence_verification(target)


def test_verification_receipt_reader_rejects_path_rebinding(tmp_path, monkeypatch):
    target = tmp_path / review.RELEASE_EVIDENCE_VERIFICATION_NAME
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
    with pytest.raises(review.DistributionBindingError,
            match="verification receipt changed"):
        review._release_evidence_verification(target)


def test_cli_rehashes_final_installer_and_refuses_output_overwrite(tmp_path, monkeypatch):
    parts = fixture(tmp_path)
    (installer, _, digest, phase, result_review, result_raw, artifact,
     release_evidence, _, _, verification_receipt, _) = parts[:12]
    prior_build_receipt = tmp_path / review.PRIOR_BUILD_RECEIPT_NAME
    phase_path = tmp_path / review.PHASE_REVIEW_NAME
    result_path = tmp_path / review.INSTALLER_RESULT_REVIEW_NAME
    manifest_path = tmp_path / "manifest.json"
    output = tmp_path / "binding.json"
    phase_path.write_text(json.dumps(phase, sort_keys=True))
    result_path.write_bytes(result_raw)
    manifest_path.write_text(json.dumps(artifact))
    monkeypatch.setattr("sys.argv", ["binding-review", "--phase-review", str(phase_path),
        "--installer-result-review", str(result_path),
        "--artifact-manifest", str(manifest_path),
        "--release-trial-evidence", str(release_evidence),
        "--release-evidence-verification", str(verification_receipt),
        "--prior-build-receipt", str(prior_build_receipt),
        "--installer", str(installer),
        "--expected-version", VERSION, "--expected-source-commit", SOURCE, "--output", str(output)])
    assert review.main() == 0
    written = json.loads(output.read_text())
    assert written["installer_sha256"] == digest
    assert written["release_trial_evidence_sha256"] == hashlib.sha256(
        release_evidence.read_bytes()).hexdigest()
    assert review.main() == 1

    installer.write_bytes(b"changed after smoke")
    output.unlink()
    assert review.main() == 1


def test_cli_requires_release_trial_evidence_argument(tmp_path, monkeypatch):
    parts = fixture(tmp_path)
    (installer, _, _, phase, _, result_raw, artifact, _, _, _, verification_receipt, _) = parts[:12]
    phase_path = tmp_path / review.PHASE_REVIEW_NAME
    result_path = tmp_path / review.INSTALLER_RESULT_REVIEW_NAME
    manifest_path = tmp_path / "manifest.json"
    phase_path.write_text(json.dumps(phase, sort_keys=True))
    result_path.write_bytes(result_raw)
    manifest_path.write_text(json.dumps(artifact))
    monkeypatch.setattr("sys.argv", ["binding-review", "--phase-review", str(phase_path),
        "--installer-result-review", str(result_path),
        "--artifact-manifest", str(manifest_path),
        "--release-evidence-verification", str(verification_receipt),
        "--installer", str(installer),
        "--expected-version", VERSION, "--expected-source-commit", SOURCE,
        "--output", str(tmp_path / "binding.json")])
    with pytest.raises(SystemExit) as exc:
        review.main()
    assert exc.value.code == 2


def test_cli_requires_release_evidence_verification_argument(tmp_path, monkeypatch):
    parts = fixture(tmp_path)
    (installer, _, _, phase, _, result_raw, artifact, release_evidence, _, _, _, _) = parts[:12]
    phase_path = tmp_path / review.PHASE_REVIEW_NAME
    result_path = tmp_path / review.INSTALLER_RESULT_REVIEW_NAME
    manifest_path = tmp_path / "manifest.json"
    phase_path.write_text(json.dumps(phase, sort_keys=True))
    result_path.write_bytes(result_raw)
    manifest_path.write_text(json.dumps(artifact))
    monkeypatch.setattr("sys.argv", ["binding-review", "--phase-review", str(phase_path),
        "--installer-result-review", str(result_path),
        "--artifact-manifest", str(manifest_path),
        "--release-trial-evidence", str(release_evidence), "--installer", str(installer),
        "--expected-version", VERSION, "--expected-source-commit", SOURCE,
        "--output", str(tmp_path / "binding.json")])
    with pytest.raises(SystemExit) as exc:
        review.main()
    assert exc.value.code == 2


def test_final_installer_rehash_rejects_hardlinked_alias(tmp_path):
    installer=tmp_path/'installer.exe';installer.write_bytes(b'installer fixture')
    os.link(installer,tmp_path/'retained-alias.exe')
    with pytest.raises(review.DistributionBindingError,match='installer file'):
        review._installer(installer)


@pytest.mark.parametrize('name',[
    'phase-review.json', review.INSTALLER_RESULT_REVIEW_NAME, 'artifact-manifest.json'])
def test_binding_json_hardlink_is_rejected(tmp_path,name):
    path=tmp_path/name;path.write_text('{}');os.link(path,tmp_path/('alias-'+name))
    with pytest.raises(review.DistributionBindingError,match='json file'):
        review._read_json(path)


@pytest.mark.parametrize(('reader','name','expected'),[
    (review._read_json_raw,'review.json','json changed'),
    (review._installer,'installer.exe','installer changed'),
])
@pytest.mark.skipif(os.name == "nt", reason="Windows denies renaming the open parent")
def test_binding_input_parent_replacement_during_read_is_rejected(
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
    with pytest.raises(review.DistributionBindingError,match=expected):reader(path)
    assert path.read_bytes()==b'unreviewed replacement'


@pytest.mark.parametrize(("reader", "name", "expected"), [
    (review._read_json_raw, "review.json", "json changed"),
    (review._installer, "installer.exe", "installer changed"),
])
def test_binding_input_final_public_identity_change_is_rejected(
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
    with pytest.raises(review.DistributionBindingError, match=expected):
        reader(path)


@pytest.mark.parametrize(("reader", "name", "expected"), [
    (review._read_json_raw, "review.json", "^json file$"),
    (review._installer, "installer.exe", "^installer file$"),
])
def test_binding_input_open_uses_host_safe_flags(
        tmp_path, monkeypatch, reader, name, expected):
    path = tmp_path / name
    path.write_bytes(b"reviewed evidence")
    captured = []

    def fail_open(_path, flags):
        captured.append(flags)
        raise OSError("simulated open failure")

    monkeypatch.setattr(review.os, "open", fail_open)
    with pytest.raises(review.DistributionBindingError, match=expected):
        reader(path)
    assert captured == [review._read_flags()]


def test_binding_input_open_flags_are_windows_compatible_and_posix_bounded():
    portable = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    assert review._read_flags("nt") == portable
    posix = review._read_flags("posix")
    assert posix == (portable | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
