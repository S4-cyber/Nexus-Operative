import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest

from tools import windows_distribution_archive_review as review


VERSION = "0.340.535"
SOURCE = "a" * 40
PRIOR_VERSION = "0.340.252"
PRIOR_SOURCE = "5660ec19d66af6401d3bd4e6c271b6e8dc2bf461"
PRIOR_TREE = "c" * 40
PRIOR_INSTALLER_SHA256 = "d" * 64


def _entry(name, body):
    return {"name": name, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}


def _write_distribution_zip(
    path,
    *,
    version=VERSION,
    source=SOURCE,
    include_prior_receipt=None,
    extra_members=None,
    archive_payload_overrides=None,
    binding_overrides=None,
    compression=zipfile.ZIP_DEFLATED,
    envelope_override=None,
    raw_envelope_name_suffix=None,
    prior_receipt_overrides=None,
    envelope_extra=b"",
):
    installer_name = f"NexusOperative-Setup-{version}.exe"
    payloads = {
        "NexusOperative.exe": b"standalone-executable",
        installer_name: b"windows-installer",
        "installer-phase-review.json": b"{\"passed\":true}\n",
        "installer-result-review.json": b"{\"passed\":true}\n",
        "release-evidence-verification.json": b"{\"passed\":true}\n",
        "release-trial-evidence.json": b"{\"profiles\":16}\n",
        "windows-owner-profile-probe.ps1": b"Write-Output 'offline probe'\n",
        "windows-owner-profile-review.py": b"print('offline review')\n",
    }
    if include_prior_receipt is None:
        include_prior_receipt = version != "0.340.534"
    if include_prior_receipt:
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
        prior_receipt.update(prior_receipt_overrides or {})
        payloads["prior-build-receipt.json"] = (
            json.dumps(prior_receipt, sort_keys=True, separators=(",", ":")) + "\n"
        ).encode()
    manifest = {
        "schema": "nexus.artifacts.v1",
        "version": version,
        "source_commit": source,
        "signed": False,
        "release_approved": False,
        "artifacts": [_entry(name, body) for name, body in payloads.items()],
    }
    manifest_raw = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
    binding = {
        "mode": "VERIFIED_INSTALLER_DISTRIBUTION_BINDING",
        "passed": True,
        "version": version,
        "source_commit": source,
        "installer_name": installer_name,
        "installer_bytes": len(payloads[installer_name]),
        "installer_sha256": hashlib.sha256(payloads[installer_name]).hexdigest(),
        "artifact_manifest_bound": True,
        "complete_artifact_manifest_bound": True,
        "native_windows_acceptance": False,
        "actual_broker_acceptance": False,
        "live_orders_enabled": False,
        "money_movement_enabled": False,
        "release_approved": False,
    }
    if include_prior_receipt:
        prior_raw = payloads["prior-build-receipt.json"]
        binding.update({
            "prior_version": prior_receipt["prior_version"],
            "prior_source_commit": prior_receipt["prior_source_commit"],
            "prior_source_tree": prior_receipt["prior_source_tree"],
            "prior_installer_sha256": prior_receipt["prior_installer_sha256"],
            "prior_build_receipt_bytes": len(prior_raw),
            "prior_build_receipt_sha256": hashlib.sha256(prior_raw).hexdigest(),
            "prior_build_receipt_semantics_bound": True,
            "prior_build_receipt_manifest_bound": True,
            "prior_build_environment_isolated": True,
        })
    binding.update(binding_overrides or {})
    binding_raw = (json.dumps(binding, sort_keys=True, indent=2) + "\n").encode()
    envelope = {
        "schema": "nexus.artifacts.v1",
        "version": version,
        "source_commit": source,
        "signed": False,
        "release_approved": False,
        "artifacts": [
            _entry("artifact-manifest.json", manifest_raw),
            _entry("distribution-binding-review.json", binding_raw),
        ],
    }
    envelope_raw = envelope_override or (
        json.dumps(envelope, sort_keys=True, indent=2) + "\n"
    ).encode()
    envelope_name = "distribution-envelope.json" + (raw_envelope_name_suffix or "")
    with zipfile.ZipFile(path, "w", compression=compression) as archive:
        if envelope_extra:
            envelope_info = zipfile.ZipInfo(envelope_name)
            envelope_info.compress_type = compression
            envelope_info.extra = envelope_extra
            archive.writestr(envelope_info, envelope_raw)
        else:
            archive.writestr(envelope_name, envelope_raw)
        archive.writestr("artifact-manifest.json", manifest_raw)
        archive.writestr("distribution-binding-review.json", binding_raw)
        archive_payloads = dict(payloads)
        archive_payloads.update(archive_payload_overrides or {})
        for name, body in archive_payloads.items():
            archive.writestr(name, body)
        for name, body in (extra_members or {}).items():
            archive.writestr(name, body)
    if raw_envelope_name_suffix is not None:
        replacement = b"distribution-envelope.json\x00evil"
        original = envelope_name.encode()
        assert len(original) == len(replacement)
        raw = path.read_bytes()
        assert raw.count(original) == 2
        path.write_bytes(raw.replace(original, replacement))
    return payloads


def test_cli_verifies_downloaded_zip_without_extracting_or_executing(tmp_path):
    archive = tmp_path / "NexusOperative-Windows-Distribution.zip"
    payloads = _write_distribution_zip(archive)
    expected_archive_sha256 = hashlib.sha256(archive.read_bytes()).hexdigest()

    completed = subprocess.run(
        [
            sys.executable,
            "tools/windows_distribution_archive_review.py",
            str(archive),
            "--expected-version",
            VERSION,
            "--expected-source-commit",
            SOURCE,
            "--expected-archive-sha256",
            expected_archive_sha256,
        ],
        cwd=Path(__file__).parents[1],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    result = json.loads(completed.stdout)
    assert result == {
        "archive_bytes": archive.stat().st_size,
        "archive_member_count": 12,
        "archive_sha256": expected_archive_sha256,
        "actual_broker_acceptance": False,
        "artifact_integrity_ok": True,
        "extracted": False,
        "installer_bytes": len(payloads[f"NexusOperative-Setup-{VERSION}.exe"]),
        "installer_name": f"NexusOperative-Setup-{VERSION}.exe",
        "installer_sha256": hashlib.sha256(
            payloads[f"NexusOperative-Setup-{VERSION}.exe"]
        ).hexdigest(),
        "live_orders_enabled": False,
        "member_bodies_streamed": True,
        "money_movement_enabled": False,
        "native_windows_acceptance": False,
        "release_approved": False,
        "signed": False,
        "source_commit": SOURCE,
        "version": VERSION,
    }


def _run_cli(archive, *, version=VERSION, source=SOURCE, digest=None):
    return subprocess.run(
        [
            sys.executable,
            "tools/windows_distribution_archive_review.py",
            str(archive),
            "--expected-version",
            version,
            "--expected-source-commit",
            source,
            "--expected-archive-sha256",
            digest or hashlib.sha256(archive.read_bytes()).hexdigest(),
        ],
        cwd=Path(__file__).parents[1],
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_accepts_exact_legacy_0_340_534_distribution_contract(tmp_path):
    archive = tmp_path / "legacy-preview.zip"
    _write_distribution_zip(archive, version="0.340.534")

    completed = _run_cli(archive, version="0.340.534")

    assert completed.returncode == 0, completed.stdout + completed.stderr
    result = json.loads(completed.stdout)
    assert result["archive_member_count"] == 11
    assert result["version"] == "0.340.534"
    assert result["release_approved"] is False


def test_cli_rejects_archive_digest_not_supplied_by_distribution_source(tmp_path):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(archive)

    completed = _run_cli(archive, digest="0" * 64)

    assert completed.returncode == 1
    assert completed.stdout == "WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED\n"
    assert completed.stderr == ""


def test_cli_rejects_self_consistent_current_archive_without_prior_receipt(tmp_path):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(archive, include_prior_receipt=False)

    completed = _run_cli(archive)

    assert completed.returncode == 1
    assert completed.stdout == "WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED\n"


def test_cli_rejects_extra_or_case_ambiguous_archive_member(tmp_path):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(
        archive,
        extra_members={"Artifact-Manifest.json": b"ambiguous"},
    )

    completed = _run_cli(archive)

    assert completed.returncode == 1
    assert completed.stdout == "WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED\n"


def test_cli_rejects_payload_bytes_that_disagree_with_inner_manifest(tmp_path):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(
        archive,
        archive_payload_overrides={"NexusOperative.exe": b"substituted-executable"},
    )

    completed = _run_cli(archive)

    assert completed.returncode == 1
    assert completed.stdout == "WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED\n"


def test_cli_rejects_binding_that_promotes_release_authority(tmp_path):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(archive, binding_overrides={"release_approved": True})

    completed = _run_cli(archive)

    assert completed.returncode == 1
    assert completed.stdout == "WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED\n"


def test_cli_rejects_numeric_false_in_boolean_binding_field(tmp_path):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(archive, binding_overrides={"release_approved": 0})

    completed = _run_cli(archive)

    assert completed.returncode == 1
    assert completed.stdout == "WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED\n"


def test_cli_rejects_prior_receipt_binding_digest_disagreement(tmp_path):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(archive, binding_overrides={"prior_build_receipt_bytes": 1})

    completed = _run_cli(archive)

    assert completed.returncode == 1
    assert completed.stdout == "WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED\n"


def test_cli_rejects_prior_source_equal_to_current_source(tmp_path):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(archive, source=PRIOR_SOURCE)

    completed = _run_cli(archive, source=PRIOR_SOURCE)

    assert completed.returncode == 1
    assert completed.stdout == "WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED\n"


def test_cli_rejects_prior_installer_digest_equal_to_current_installer(tmp_path):
    archive = tmp_path / "distribution.zip"
    current_installer_sha256 = hashlib.sha256(b"windows-installer").hexdigest()
    _write_distribution_zip(
        archive,
        prior_receipt_overrides={
            "prior_installer_sha256": current_installer_sha256,
        },
    )

    completed = _run_cli(archive)

    assert completed.returncode == 1
    assert completed.stdout == "WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED\n"


def test_cli_rejects_raw_member_name_hidden_after_nul(tmp_path):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(archive, raw_envelope_name_suffix="XXXXX")

    completed = _run_cli(archive)

    assert completed.returncode == 1
    assert completed.stdout == "WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED\n"


def test_cli_rejects_member_extra_fields_that_can_change_extraction_identity(tmp_path):
    archive = tmp_path / "distribution.zip"
    unsupported_extra = struct.pack("<HH", 0xCAFE, 1) + b"x"
    _write_distribution_zip(archive, envelope_extra=unsupported_extra)

    completed = _run_cli(archive)

    assert completed.returncode == 1
    assert completed.stdout == "WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED\n"


@pytest.mark.parametrize("compression", (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA))
def test_cli_rejects_nonportable_compression_methods(tmp_path, compression):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(archive, compression=compression)

    completed = _run_cli(archive)

    assert completed.returncode == 1
    assert completed.stdout == "WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED\n"


def test_oversized_json_member_is_rejected_before_body_open(tmp_path, monkeypatch):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(
        archive,
        envelope_override=b" " * (review.MAX_JSON_BYTES + 1),
    )
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    original_open = review.zipfile.ZipFile.open

    def guarded_open(self, member, *args, **kwargs):
        info = self.getinfo(member) if isinstance(member, str) else member
        if info.filename == review.ENVELOPE_NAME:
            raise AssertionError("oversized JSON body was opened")
        return original_open(self, member, *args, **kwargs)

    monkeypatch.setattr(review.zipfile.ZipFile, "open", guarded_open)

    with pytest.raises(review.DistributionArchiveError, match="INVALID_JSON_SIZE"):
        review.review(
            archive,
            expected_version=VERSION,
            expected_source_commit=SOURCE,
            expected_archive_sha256=digest,
        )


def test_member_count_is_rejected_before_zipfile_central_directory_parse(
    tmp_path, monkeypatch
):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(
        archive,
        extra_members={f"extra-{index}.txt": b"x" for index in range(5)},
    )
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()

    def forbidden_zipfile(*_args, **_kwargs):
        raise AssertionError("ZipFile parsed an over-count central directory")

    monkeypatch.setattr(review.zipfile, "ZipFile", forbidden_zipfile)

    with pytest.raises(review.DistributionArchiveError, match="ARCHIVE_MEMBER_COUNT"):
        review.review(
            archive,
            expected_version=VERSION,
            expected_source_commit=SOURCE,
            expected_archive_sha256=digest,
        )


def test_zip64_locator_is_rejected_before_zipfile_parse(tmp_path, monkeypatch):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(archive)
    raw = archive.read_bytes()
    eocd = raw.rfind(b"PK\x05\x06")
    assert eocd > 0
    locator = struct.pack("<4sLQL", b"PK\x06\x07", 0, 0, 1)
    archive.write_bytes(raw[:eocd] + locator + raw[eocd:])
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()

    def forbidden_zipfile(*_args, **_kwargs):
        raise AssertionError("ZipFile parsed a ZIP64 locator")

    monkeypatch.setattr(review.zipfile, "ZipFile", forbidden_zipfile)

    with pytest.raises(review.DistributionArchiveError, match="ZIP64_NOT_SUPPORTED"):
        review.review(
            archive,
            expected_version=VERSION,
            expected_source_commit=SOURCE,
            expected_archive_sha256=digest,
        )


def _stat_sample(sample, *, descriptor, created_by_identity):
    identity = sample.st_dev, sample.st_ino
    created = getattr(sample, "st_birthtime_ns", None)
    if type(created) is not int:
        created = created_by_identity.setdefault(identity, sample.st_ctime_ns)
    else:
        created_by_identity.setdefault(identity, created)
    values = {
        "st_dev": sample.st_dev,
        "st_ino": sample.st_ino,
        "st_size": sample.st_size,
        "st_mtime_ns": sample.st_mtime_ns,
        "st_ctime_ns": created + int(descriptor),
        "st_birthtime_ns": created,
        "st_nlink": sample.st_nlink,
        "st_mode": sample.st_mode,
    }
    if hasattr(sample, "st_file_attributes"):
        values["st_file_attributes"] = sample.st_file_attributes
    return SimpleNamespace(**values)


def test_windows_path_descriptor_ctime_difference_does_not_reject_archive(
    tmp_path, monkeypatch
):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(archive)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    path_type = type(archive)
    original_lstat = path_type.lstat
    original_fstat = review.os.fstat
    created_by_identity = {}

    monkeypatch.setattr(review, "_WINDOWS_STAT_COMPAT", True, raising=False)
    monkeypatch.setattr(
        path_type,
        "lstat",
        lambda self: _stat_sample(
            original_lstat(self),
            descriptor=False,
            created_by_identity=created_by_identity,
        ),
    )
    monkeypatch.setattr(
        review.os,
        "fstat",
        lambda descriptor: _stat_sample(
            original_fstat(descriptor),
            descriptor=True,
            created_by_identity=created_by_identity,
        ),
    )

    result = review.review(
        archive,
        expected_version=VERSION,
        expected_source_commit=SOURCE,
        expected_archive_sha256=digest,
    )

    assert result["artifact_integrity_ok"] is True


def test_cli_normalizes_corrupted_compressed_member_failure(tmp_path):
    archive = tmp_path / "distribution.zip"
    _write_distribution_zip(archive)
    with zipfile.ZipFile(archive) as opened:
        info = opened.getinfo("NexusOperative.exe")
    raw = bytearray(archive.read_bytes())
    fields = struct.unpack_from("<4s5H3L2H", raw, info.header_offset)
    data_offset = info.header_offset + 30 + fields[-2] + fields[-1]
    raw[data_offset] ^= 0xFF
    archive.write_bytes(raw)

    completed = _run_cli(archive)

    assert completed.returncode == 1
    assert completed.stdout == "WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED\n"
    assert completed.stderr == ""
