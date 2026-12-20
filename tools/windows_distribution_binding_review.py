"""Bind reviewed installer phases and semantic results to the distribution."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import tempfile
import uuid


MAX_JSON_BYTES = 256 * 1024
MAX_RELEASE_EVIDENCE_BYTES = 16 * 1024 * 1024
MAX_INSTALLER_BYTES = 1024 * 1024 * 1024
SOURCE_COMMIT = re.compile(r"[0-9a-f]{40}")
VERSION = re.compile(r"0\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
SHA256 = re.compile(r"[0-9a-f]{64}")
INSTALLER_RESULT_REVIEW_NAME = "installer-result-review.json"
PHASE_REVIEW_NAME = "installer-phase-review.json"
RELEASE_TRIAL_EVIDENCE_NAME = "release-trial-evidence.json"
RELEASE_EVIDENCE_VERIFICATION_NAME = "release-evidence-verification.json"
PROBE_TOOL_NAME = "windows-owner-profile-probe.ps1"
REVIEW_TOOL_NAME = "windows-owner-profile-review.py"
PRIOR_BUILD_RECEIPT_NAME = "prior-build-receipt.json"
EXPECTED_STATIC_ARTIFACT_NAMES = frozenset({
    "NexusOperative.exe",
    RELEASE_TRIAL_EVIDENCE_NAME,
    RELEASE_EVIDENCE_VERIFICATION_NAME,
    PHASE_REVIEW_NAME,
    INSTALLER_RESULT_REVIEW_NAME,
    PROBE_TOOL_NAME,
    REVIEW_TOOL_NAME,
    PRIOR_BUILD_RECEIPT_NAME,
})
PRIOR_BUILD_RECEIPT_KEYS = {
    "mode", "prior_version", "prior_source_commit", "prior_source_tree",
    "prior_installer_sha256", "isolated_venv", "import_origin_bound",
    "current_editable_source_visible", "pyinstaller_interpreter_isolated",
    "tracked_source_clean_post_build",
    "pyinstaller_version", "dependency_lock_entries", "dependency_lock_sha256",
}
RELEASE_EVIDENCE_VERIFICATION_FLAGS = {
    "production_release_ready", "release_approved", "real_market_realism_authenticated",
    "actual_broker_acceptance", "sustained_forward_acceptance", "native_windows_acceptance",
    "live_orders_enabled", "money_movement_enabled",
}
RELEASE_EVIDENCE_VERIFICATION_KEYS = {
    "mode", "version", "passed", "source_fingerprint", "profiles_verified",
    "report_sha256", "limitations",
} | RELEASE_EVIDENCE_VERIFICATION_FLAGS
RELEASE_EVIDENCE_VERIFICATION_LIMITATIONS = (
    "Supplied report consistency and current-source match only. Hashes do not attest execution, "
    "CI identity or authenticity. No tests rerun, provider/Windows/market acceptance, funds, "
    "deployment or release approval. Independent evidence and owner approval remain required."
)
RESULT_LIMITATIONS = (
    "Successful CI installer semantic checks include one pinned prior-installer in-place upgrade, "
    "bounded redirected-output drainage and assigned-job process-tree shutdown. The claim is limited "
    "to ordinary same-host descendants assigned after root start; creation is not suspended and "
    "privileged breakaway, hostile-process, clean-machine, native-window, ordinary-user, ACL, "
    "power-loss, broker, market, funds and release acceptance remain unverified."
)
PHASE_LIMITATIONS = (
    "Successful CI phase-sequence review only. Timestamps and process results are runner-generated "
    "evidence, not clean-machine, native-window, ordinary-user, broker, market, funds or release acceptance."
)
RESULT_TRUE = {
    "passed", "first_run_paper_defaults", "saved_setup_survived_reinstall",
    "saved_setup_survived_restart", "setup_preserved_on_uninstall",
    "default_windows_data_recovery", "default_data_preserved_on_uninstall",
    "prior_version_data_recovery", "packaged_backup_recovery", "same_version_reinstall",
    "halt_recovered", "uninstall_preserved_data", "external_process_output_drains_bounded",
    "phase_evidence_recorded", "phase_evidence_bound", "exact_source_bound",
    "installer_digest_bound", "single_session_bound", "installed_executable_matches_standalone",
    "reinstalled_executable_matches_standalone", "cross_version_upgrade_verified",
    "prior_version_saved_setup_survived_upgrade", "prior_version_data_survived_upgrade",
    "upgraded_executable_matches_standalone", "process_tree_containment_verified",
}
RESULT_FALSE = {
    "native_window_verified", "native_windows_acceptance",
    "actual_broker_acceptance", "live_orders_enabled", "money_movement_enabled", "release_approved",
}
RESULT_KEYS = {
    "mode", "version", "source_commit", "installer_sha256", "session_id",
    "standalone_executable_sha256", "installed_executable_sha256",
    "reinstalled_executable_sha256", "upgraded_executable_sha256",
    "prior_version", "prior_source_commit", "prior_installer_sha256",
    "raw_result_bytes", "raw_result_sha256", "maximum_root_process_timeout_seconds",
    "phase_review_bytes", "phase_review_sha256", "raw_phase_bytes", "raw_phase_sha256",
    "output_drain_timeout_seconds", "limitations",
} | RESULT_TRUE | RESULT_FALSE
PHASE_KEYS = {
    "mode", "passed", "phases_verified", "records_verified", "version", "source_commit",
    "installer_sha256", "session_id", "exact_source_bound", "installer_digest_bound",
    "prior_version", "prior_source_commit", "prior_installer_sha256",
    "raw_phase_bytes", "raw_phase_sha256",
    "single_session_bound", "sequence_complete", "timeouts_respected",
    "maximum_root_process_timeout_seconds", "output_drain_timeout_seconds",
    "maximum_observed_duration_seconds", "native_windows_acceptance", "actual_broker_acceptance",
    "live_orders_enabled", "money_movement_enabled", "release_approved", "limitations",
}
MANIFEST_KEYS = {"schema", "version", "source_commit", "signed", "release_approved", "artifacts"}
ENTRY_KEYS = {"name", "bytes", "sha256"}


class DistributionBindingError(ValueError):
    pass


def _version_tuple(value):
    return tuple(int(part) for part in value.split("."))


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise DistributionBindingError("duplicate key")
        result[key] = value
    return result


def _read_flags(host=None):
    host = os.name if host is None else host
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    if host != "nt":
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    return flags


def _read_json_raw(path):
    path = Path(path)
    try:
        observed = path.lstat()
    except OSError:
        raise DistributionBindingError("json file") from None
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if (stat.S_ISLNK(observed.st_mode)
            or bool(getattr(observed, "st_file_attributes", 0) & reparse_flag)
            or not stat.S_ISREG(observed.st_mode) or observed.st_nlink != 1
            or not 1 <= observed.st_size <= MAX_JSON_BYTES):
        raise DistributionBindingError("json file")
    flags = _read_flags()
    descriptor_validated = False
    try:
        with os.fdopen(os.open(path, flags), "rb") as stream:
            before = os.fstat(stream.fileno())
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                    or (observed.st_dev, observed.st_ino) != (before.st_dev, before.st_ino)
                    or not 1 <= before.st_size <= MAX_JSON_BYTES):
                raise DistributionBindingError("json file")
            descriptor_validated = True
            raw = stream.read(MAX_JSON_BYTES + 1)
            after = os.fstat(stream.fileno())
            final = path.lstat()
    except DistributionBindingError:
        raise
    except (OSError, TypeError, ValueError):
        message = "json changed" if descriptor_validated else "json file"
        raise DistributionBindingError(message) from None
    fields = ("st_dev", "st_ino", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")
    if (len(raw) != before.st_size
            or not stat.S_ISREG(final.st_mode) or final.st_nlink != 1
            or bool(getattr(final, "st_file_attributes", 0) & reparse_flag)
            or any(getattr(before, field) != getattr(after, field) for field in fields)
            or any(getattr(observed, field) != getattr(final, field) for field in fields)
            or (final.st_dev, final.st_ino) != (after.st_dev, after.st_ino)):
        raise DistributionBindingError("json changed")
    try:
        value = json.loads(
            raw.decode("utf-8-sig"), object_pairs_hook=_pairs,
            parse_constant=lambda _: (_ for _ in ()).throw(DistributionBindingError("number")),
        )
        return value, raw
    except (UnicodeError, json.JSONDecodeError, DistributionBindingError, RecursionError):
        raise DistributionBindingError("json") from None


def _read_json(path):
    return _read_json_raw(path)[0]


def _installer(path):
    path = Path(path)
    try:
        observed = path.lstat()
    except OSError:
        raise DistributionBindingError("installer file") from None
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if (stat.S_ISLNK(observed.st_mode)
            or bool(getattr(observed, "st_file_attributes", 0) & reparse_flag)
            or not stat.S_ISREG(observed.st_mode) or observed.st_nlink != 1
            or not 1 <= observed.st_size <= MAX_INSTALLER_BYTES):
        raise DistributionBindingError("installer file")
    flags = _read_flags()
    digest = hashlib.sha256()
    total = 0
    descriptor_validated = False
    try:
        with os.fdopen(os.open(path, flags), "rb") as stream:
            before = os.fstat(stream.fileno())
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or
                    (observed.st_dev,observed.st_ino)!=(before.st_dev,before.st_ino) or
                    not 1 <= before.st_size <= MAX_INSTALLER_BYTES):
                raise DistributionBindingError("installer file")
            descriptor_validated = True
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_INSTALLER_BYTES:
                    raise DistributionBindingError("installer size")
                digest.update(chunk)
            after = os.fstat(stream.fileno())
            final = path.lstat()
    except DistributionBindingError:
        raise
    except (OSError, TypeError, ValueError):
        message = "installer changed" if descriptor_validated else "installer file"
        raise DistributionBindingError(message) from None
    fields = ("st_dev", "st_ino", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")
    if (total != before.st_size
            or not stat.S_ISREG(final.st_mode) or final.st_nlink != 1
            or bool(getattr(final, "st_file_attributes", 0) & reparse_flag)
            or any(getattr(before, field) != getattr(after, field) for field in fields)
            or any(getattr(observed, field) != getattr(final, field) for field in fields)
            or (final.st_dev, final.st_ino) != (after.st_dev, after.st_ino)):
        raise DistributionBindingError("installer changed")
    return total, digest.hexdigest()


def _release_evidence(path):
    path = Path(path)
    if path.name != RELEASE_TRIAL_EVIDENCE_NAME:
        raise DistributionBindingError("release evidence file")
    try:
        observed = path.lstat()
    except OSError:
        raise DistributionBindingError("release evidence file") from None
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if (stat.S_ISLNK(observed.st_mode)
            or bool(getattr(observed, "st_file_attributes", 0) & reparse_flag)
            or not stat.S_ISREG(observed.st_mode) or observed.st_nlink != 1
            or not 1 <= observed.st_size <= MAX_RELEASE_EVIDENCE_BYTES):
        raise DistributionBindingError("release evidence file")
    flags = (os.O_RDONLY | getattr(os, "O_BINARY", 0)
             | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    digest = hashlib.sha256()
    raw = bytearray()
    total = 0
    descriptor_validated = False
    try:
        with os.fdopen(os.open(path, flags), "rb") as stream:
            before = os.fstat(stream.fileno())
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                    or (observed.st_dev, observed.st_ino) != (before.st_dev, before.st_ino)
                    or not 1 <= before.st_size <= MAX_RELEASE_EVIDENCE_BYTES):
                raise DistributionBindingError("release evidence file")
            descriptor_validated = True
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_RELEASE_EVIDENCE_BYTES:
                    raise DistributionBindingError("release evidence size")
                digest.update(chunk)
                raw.extend(chunk)
            after = os.fstat(stream.fileno())
            final = path.lstat()
    except DistributionBindingError:
        raise
    except (OSError, TypeError, ValueError):
        message = "release evidence changed" if descriptor_validated else "release evidence file"
        raise DistributionBindingError(message) from None
    fields = ("st_dev", "st_ino", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")
    if (total != before.st_size
            or not stat.S_ISREG(final.st_mode) or final.st_nlink != 1
            or bool(getattr(final, "st_file_attributes", 0) & reparse_flag)
            or any(getattr(before, field) != getattr(after, field) for field in fields)
            or any(getattr(observed, field) != getattr(final, field) for field in fields)
            or (final.st_dev, final.st_ino) != (after.st_dev, after.st_ino)):
        raise DistributionBindingError("release evidence changed")
    try:
        report = json.loads(
            bytes(raw).decode("utf-8"), object_pairs_hook=_pairs,
            parse_constant=lambda _: (_ for _ in ()).throw(DistributionBindingError("number")),
        )
    except (UnicodeError, json.JSONDecodeError, DistributionBindingError, RecursionError):
        raise DistributionBindingError("release evidence json") from None
    if type(report) is not dict:
        raise DistributionBindingError("release evidence fingerprint")
    fingerprint = report.get("source_fingerprint")
    if (type(fingerprint) is not dict or set(fingerprint) != {"files", "sha256"}
            or type(fingerprint["files"]) is not int or fingerprint["files"] <= 0
            or type(fingerprint["sha256"]) is not str
            or SHA256.fullmatch(fingerprint["sha256"]) is None):
        raise DistributionBindingError("release evidence fingerprint")
    return total, digest.hexdigest(), fingerprint


def _release_evidence_verification(path):
    path = Path(path)
    if path.name != RELEASE_EVIDENCE_VERIFICATION_NAME:
        raise DistributionBindingError("verification receipt file")
    try:
        observed = path.lstat()
    except OSError:
        raise DistributionBindingError("verification receipt file") from None
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if (stat.S_ISLNK(observed.st_mode)
            or bool(getattr(observed, "st_file_attributes", 0) & reparse_flag)
            or not stat.S_ISREG(observed.st_mode) or observed.st_nlink != 1
            or not 1 <= observed.st_size <= MAX_JSON_BYTES):
        raise DistributionBindingError("verification receipt file")
    flags = (os.O_RDONLY | getattr(os, "O_BINARY", 0)
             | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    descriptor_validated = False
    try:
        with os.fdopen(os.open(path, flags), "rb") as stream:
            before = os.fstat(stream.fileno())
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                    or (observed.st_dev, observed.st_ino) != (before.st_dev, before.st_ino)
                    or not 1 <= before.st_size <= MAX_JSON_BYTES):
                raise DistributionBindingError("verification receipt file")
            descriptor_validated = True
            raw = stream.read(MAX_JSON_BYTES + 1)
            after = os.fstat(stream.fileno())
            final = path.lstat()
    except DistributionBindingError:
        raise
    except (OSError, TypeError, ValueError):
        message = "verification receipt changed" if descriptor_validated else "verification receipt file"
        raise DistributionBindingError(message) from None
    fields = ("st_dev", "st_ino", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")
    if (len(raw) != before.st_size
            or not stat.S_ISREG(final.st_mode) or final.st_nlink != 1
            or bool(getattr(final, "st_file_attributes", 0) & reparse_flag)
            or any(getattr(before, field) != getattr(after, field) for field in fields)
            or any(getattr(observed, field) != getattr(final, field) for field in fields)
            or (final.st_dev, final.st_ino) != (after.st_dev, after.st_ino)):
        raise DistributionBindingError("verification receipt changed")
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs,
            parse_constant=lambda _: (_ for _ in ()).throw(DistributionBindingError("number")))
    except (UnicodeError, json.JSONDecodeError, DistributionBindingError, RecursionError):
        raise DistributionBindingError("verification receipt json") from None
    return value, raw, len(raw), hashlib.sha256(raw).hexdigest()


def _validate_release_evidence_verification(receipt, *, expected_version, report_sha256,
                                            report_source_fingerprint):
    if (type(receipt) is not dict or set(receipt) != RELEASE_EVIDENCE_VERIFICATION_KEYS
            or receipt["mode"] != "VERIFIED_OFFLINE_EVIDENCE_ONLY"
            or receipt["version"] != expected_version or receipt["passed"] is not True
            or type(receipt["profiles_verified"]) is not int
            or receipt["profiles_verified"] != 16
            or receipt["report_sha256"] != report_sha256
            or receipt["source_fingerprint"] != report_source_fingerprint
            or receipt["limitations"] != RELEASE_EVIDENCE_VERIFICATION_LIMITATIONS
            or any(receipt[key] is not False for key in RELEASE_EVIDENCE_VERIFICATION_FLAGS)):
        raise DistributionBindingError("verification receipt binding")
    fingerprint = receipt["source_fingerprint"]
    if (type(fingerprint) is not dict or set(fingerprint) != {"files", "sha256"}
            or type(fingerprint["files"]) is not int or fingerprint["files"] <= 0
            or type(fingerprint["sha256"]) is not str
            or SHA256.fullmatch(fingerprint["sha256"]) is None):
        raise DistributionBindingError("verification receipt binding")


def verify(phase, installer_result, manifest, *, phase_review_bytes, phase_review_sha256,
           installer_result_bytes, installer_result_sha256,
           release_trial_evidence_bytes, release_trial_evidence_sha256,
           release_trial_evidence_source_fingerprint,
           release_evidence_verification, release_evidence_verification_raw,
           release_evidence_verification_bytes,
           release_evidence_verification_sha256,
           prior_build_receipt, prior_build_receipt_raw,
           prior_build_receipt_bytes, prior_build_receipt_sha256,
           expected_version, expected_source_commit, installer_name, installer_bytes, installer_sha256):
    if type(expected_version) is not str or VERSION.fullmatch(expected_version) is None:
        raise DistributionBindingError("expected version")
    if type(expected_source_commit) is not str or SOURCE_COMMIT.fullmatch(expected_source_commit) is None:
        raise DistributionBindingError("expected source")
    if type(installer_name) is not str or installer_name != f"NexusOperative-Setup-{expected_version}.exe":
        raise DistributionBindingError("installer name")
    if type(installer_bytes) is not int or installer_bytes < 1:
        raise DistributionBindingError("installer bytes")
    if type(installer_sha256) is not str or SHA256.fullmatch(installer_sha256) is None:
        raise DistributionBindingError("installer digest")
    if type(installer_result_bytes) is not int or installer_result_bytes < 1:
        raise DistributionBindingError("result review bytes")
    if type(installer_result_sha256) is not str or SHA256.fullmatch(installer_result_sha256) is None:
        raise DistributionBindingError("result review digest")
    if type(phase_review_bytes) is not int or phase_review_bytes < 1:
        raise DistributionBindingError("phase review bytes")
    if type(phase_review_sha256) is not str or SHA256.fullmatch(phase_review_sha256) is None:
        raise DistributionBindingError("phase review digest")
    if (type(release_trial_evidence_bytes) is not int
            or not 1 <= release_trial_evidence_bytes <= MAX_RELEASE_EVIDENCE_BYTES):
        raise DistributionBindingError("release evidence bytes")
    if (type(release_trial_evidence_sha256) is not str
            or SHA256.fullmatch(release_trial_evidence_sha256) is None):
        raise DistributionBindingError("release evidence digest")
    if (type(release_trial_evidence_source_fingerprint) is not dict
            or set(release_trial_evidence_source_fingerprint) != {"files", "sha256"}
            or type(release_trial_evidence_source_fingerprint["files"]) is not int
            or release_trial_evidence_source_fingerprint["files"] <= 0
            or type(release_trial_evidence_source_fingerprint["sha256"]) is not str
            or SHA256.fullmatch(release_trial_evidence_source_fingerprint["sha256"]) is None):
        raise DistributionBindingError("release evidence fingerprint")
    if (type(release_evidence_verification_bytes) is not int
            or not 1 <= release_evidence_verification_bytes <= MAX_JSON_BYTES
            or type(release_evidence_verification_sha256) is not str
            or SHA256.fullmatch(release_evidence_verification_sha256) is None):
        raise DistributionBindingError("verification receipt tuple")
    if (type(release_evidence_verification_raw) is not bytes
            or len(release_evidence_verification_raw) != release_evidence_verification_bytes
            or hashlib.sha256(release_evidence_verification_raw).hexdigest()
                != release_evidence_verification_sha256):
        raise DistributionBindingError("verification receipt bytes")
    try:
        retained_receipt = json.loads(
            release_evidence_verification_raw.decode("utf-8"), object_pairs_hook=_pairs,
            parse_constant=lambda _: (_ for _ in ()).throw(DistributionBindingError("number")))
    except (UnicodeError, json.JSONDecodeError, DistributionBindingError, RecursionError):
        raise DistributionBindingError("verification receipt bytes") from None
    if retained_receipt != release_evidence_verification:
        raise DistributionBindingError("verification receipt bytes")
    _validate_release_evidence_verification(release_evidence_verification,
        expected_version=expected_version, report_sha256=release_trial_evidence_sha256,
        report_source_fingerprint=release_trial_evidence_source_fingerprint)
    if (type(prior_build_receipt_bytes) is not int
            or not 1 <= prior_build_receipt_bytes <= MAX_JSON_BYTES
            or type(prior_build_receipt_sha256) is not str
            or SHA256.fullmatch(prior_build_receipt_sha256) is None
            or type(prior_build_receipt_raw) is not bytes
            or len(prior_build_receipt_raw) != prior_build_receipt_bytes
            or hashlib.sha256(prior_build_receipt_raw).hexdigest() != prior_build_receipt_sha256):
        raise DistributionBindingError("prior build receipt bytes")
    try:
        retained_prior_receipt = json.loads(
            prior_build_receipt_raw.decode("utf-8"), object_pairs_hook=_pairs,
            parse_constant=lambda _: (_ for _ in ()).throw(DistributionBindingError("number")))
    except (UnicodeError, json.JSONDecodeError, DistributionBindingError, RecursionError):
        raise DistributionBindingError("prior build receipt bytes") from None
    if retained_prior_receipt != prior_build_receipt:
        raise DistributionBindingError("prior build receipt bytes")
    if type(phase) is not dict or set(phase) != PHASE_KEYS:
        raise DistributionBindingError("phase shape")
    if type(installer_result) is not dict or set(installer_result) != RESULT_KEYS:
        raise DistributionBindingError("result review shape")
    if type(manifest) is not dict or set(manifest) != MANIFEST_KEYS:
        raise DistributionBindingError("manifest shape")
    required_true = (
        "passed", "exact_source_bound", "installer_digest_bound", "single_session_bound",
        "sequence_complete", "timeouts_respected",
    )
    required_false = (
        "native_windows_acceptance", "actual_broker_acceptance", "live_orders_enabled",
        "money_movement_enabled", "release_approved",
    )
    try:
        session = uuid.UUID(phase["session_id"])
    except (ValueError, TypeError, AttributeError):
        raise DistributionBindingError("phase session") from None
    if (phase["mode"] != "VERIFIED_INSTALLER_PHASE_EVIDENCE"
            or phase["version"] != expected_version
            or phase["source_commit"] != expected_source_commit
            or phase["installer_sha256"] != installer_sha256
            or type(phase["prior_version"]) is not str
            or VERSION.fullmatch(phase["prior_version"]) is None
            or _version_tuple(phase["prior_version"]) >= _version_tuple(expected_version)
            or type(phase["prior_source_commit"]) is not str
            or SOURCE_COMMIT.fullmatch(phase["prior_source_commit"]) is None
            or phase["prior_source_commit"] == expected_source_commit
            or type(phase["prior_installer_sha256"]) is not str
            or SHA256.fullmatch(phase["prior_installer_sha256"]) is None
            or phase["prior_installer_sha256"] == installer_sha256
            or type(phase["raw_phase_bytes"]) is not int or phase["raw_phase_bytes"] < 1
            or type(phase["raw_phase_sha256"]) is not str
            or SHA256.fullmatch(phase["raw_phase_sha256"]) is None
            or type(phase["phases_verified"]) is not int or phase["phases_verified"] != 15
            or type(phase["records_verified"]) is not int or phase["records_verified"] != 30
            or type(phase["maximum_root_process_timeout_seconds"]) is not int
            or phase["maximum_root_process_timeout_seconds"] != 300
            or type(phase["output_drain_timeout_seconds"]) is not int
            or phase["output_drain_timeout_seconds"] != 10
            or type(phase["maximum_observed_duration_seconds"]) not in (int, float)
            or not math.isfinite(phase["maximum_observed_duration_seconds"])
            or not 0 <= phase["maximum_observed_duration_seconds"] <= 315
            or session.version != 4 or str(session) != phase["session_id"]
            or phase["limitations"] != PHASE_LIMITATIONS
            or any(phase[key] is not True for key in required_true)
            or any(phase[key] is not False for key in required_false)):
        raise DistributionBindingError("phase binding")
    try:
        result_session = uuid.UUID(installer_result["session_id"])
    except (ValueError, TypeError, AttributeError):
        raise DistributionBindingError("result review session") from None
    if (installer_result["phase_review_bytes"] != phase_review_bytes
            or installer_result["phase_review_sha256"] != phase_review_sha256):
        raise DistributionBindingError("phase review binding")
    if (installer_result["mode"] != "VERIFIED_INSTALLER_RESULT_EVIDENCE"
            or installer_result["version"] != expected_version
            or installer_result["source_commit"] != expected_source_commit
            or installer_result["installer_sha256"] != installer_sha256
            or installer_result["prior_version"] != phase["prior_version"]
            or installer_result["prior_source_commit"] != phase["prior_source_commit"]
            or installer_result["prior_installer_sha256"] != phase["prior_installer_sha256"]
            or type(installer_result["standalone_executable_sha256"]) is not str
            or SHA256.fullmatch(installer_result["standalone_executable_sha256"]) is None
            or installer_result["installed_executable_sha256"] != installer_result["standalone_executable_sha256"]
            or installer_result["reinstalled_executable_sha256"] != installer_result["standalone_executable_sha256"]
            or installer_result["upgraded_executable_sha256"] != installer_result["standalone_executable_sha256"]
            or installer_result["session_id"] != phase["session_id"]
            or installer_result["raw_phase_bytes"] != phase["raw_phase_bytes"]
            or installer_result["raw_phase_sha256"] != phase["raw_phase_sha256"]
            or result_session.version != 4 or str(result_session) != installer_result["session_id"]
            or type(installer_result["raw_result_bytes"]) is not int
            or installer_result["raw_result_bytes"] < 1
            or type(installer_result["raw_result_sha256"]) is not str
            or SHA256.fullmatch(installer_result["raw_result_sha256"]) is None
            or type(installer_result["maximum_root_process_timeout_seconds"]) is not int
            or installer_result["maximum_root_process_timeout_seconds"] != 300
            or type(installer_result["output_drain_timeout_seconds"]) is not int
            or installer_result["output_drain_timeout_seconds"] != 10
            or installer_result["limitations"] != RESULT_LIMITATIONS
            or any(installer_result[key] is not True for key in RESULT_TRUE)
            or any(installer_result[key] is not False for key in RESULT_FALSE)):
        raise DistributionBindingError("result review binding")
    if (type(prior_build_receipt) is not dict
            or set(prior_build_receipt) != PRIOR_BUILD_RECEIPT_KEYS
            or prior_build_receipt["mode"] != "NEXUS_PINNED_PRIOR_BUILD_RECEIPT"
            or prior_build_receipt["prior_version"] != installer_result["prior_version"]
            or prior_build_receipt["prior_source_commit"] != installer_result["prior_source_commit"]
            or type(prior_build_receipt["prior_source_tree"]) is not str
            or SOURCE_COMMIT.fullmatch(prior_build_receipt["prior_source_tree"]) is None
            or prior_build_receipt["prior_installer_sha256"]
                != installer_result["prior_installer_sha256"]
            or prior_build_receipt["isolated_venv"] is not True
            or prior_build_receipt["import_origin_bound"] is not True
            or prior_build_receipt["current_editable_source_visible"] is not False
            or prior_build_receipt["pyinstaller_interpreter_isolated"] is not True
            or prior_build_receipt["tracked_source_clean_post_build"] is not True
            or type(prior_build_receipt["pyinstaller_version"]) is not str
            or not prior_build_receipt["pyinstaller_version"].startswith("6.")
            or not 3 <= len(prior_build_receipt["pyinstaller_version"]) <= 64
            or any(character.isspace() for character in prior_build_receipt["pyinstaller_version"])
            or type(prior_build_receipt["dependency_lock_entries"]) is not int
            or not 1 <= prior_build_receipt["dependency_lock_entries"] <= 4096
            or type(prior_build_receipt["dependency_lock_sha256"]) is not str
            or SHA256.fullmatch(prior_build_receipt["dependency_lock_sha256"]) is None):
        raise DistributionBindingError("prior build receipt binding")
    if (manifest["schema"] != "nexus.artifacts.v1"
            or manifest["version"] != expected_version
            or manifest["source_commit"] != expected_source_commit
            or manifest["signed"] is not False
            or manifest["release_approved"] is not False
            or type(manifest["artifacts"]) is not list
            or not 1 <= len(manifest["artifacts"]) <= 16):
        raise DistributionBindingError("manifest binding")
    entries = {}
    names = set()
    for entry in manifest["artifacts"]:
        if (type(entry) is not dict or set(entry) != ENTRY_KEYS
                or type(entry["name"]) is not str or entry["name"] in names
                or entry["name"] in (".", "..") or any(char in entry["name"] for char in "/\\:")
                or type(entry["bytes"]) is not int or entry["bytes"] < 1
                or type(entry["sha256"]) is not str or SHA256.fullmatch(entry["sha256"]) is None):
            raise DistributionBindingError("artifact entry")
        names.add(entry["name"])
        entries[entry["name"]] = entry
    if entries.get(installer_name) != {
            "name": installer_name, "bytes": installer_bytes, "sha256": installer_sha256}:
        raise DistributionBindingError("installer manifest binding")
    if entries.get(INSTALLER_RESULT_REVIEW_NAME) != {
            "name": INSTALLER_RESULT_REVIEW_NAME, "bytes": installer_result_bytes,
            "sha256": installer_result_sha256}:
        raise DistributionBindingError("result review manifest binding")
    if entries.get(PHASE_REVIEW_NAME) != {
            "name": PHASE_REVIEW_NAME, "bytes": phase_review_bytes,
            "sha256": phase_review_sha256}:
        raise DistributionBindingError("phase review manifest binding")
    standalone_entry = entries.get("NexusOperative.exe")
    if (standalone_entry is None
            or standalone_entry["sha256"] != installer_result["standalone_executable_sha256"]):
        raise DistributionBindingError("standalone manifest binding")
    if set(entries) != EXPECTED_STATIC_ARTIFACT_NAMES | {installer_name}:
        raise DistributionBindingError("artifact manifest membership")
    if entries[RELEASE_TRIAL_EVIDENCE_NAME] != {
            "name": RELEASE_TRIAL_EVIDENCE_NAME,
            "bytes": release_trial_evidence_bytes,
            "sha256": release_trial_evidence_sha256}:
        raise DistributionBindingError("release evidence manifest binding")
    if entries[RELEASE_EVIDENCE_VERIFICATION_NAME] != {
            "name": RELEASE_EVIDENCE_VERIFICATION_NAME,
            "bytes": release_evidence_verification_bytes,
            "sha256": release_evidence_verification_sha256}:
        raise DistributionBindingError("verification receipt manifest binding")
    if entries[PRIOR_BUILD_RECEIPT_NAME] != {
            "name": PRIOR_BUILD_RECEIPT_NAME,
            "bytes": prior_build_receipt_bytes,
            "sha256": prior_build_receipt_sha256}:
        raise DistributionBindingError("prior build receipt manifest binding")
    return {
        "mode": "VERIFIED_INSTALLER_DISTRIBUTION_BINDING",
        "passed": True,
        "version": expected_version,
        "source_commit": expected_source_commit,
        "installer_name": installer_name,
        "installer_bytes": installer_bytes,
        "installer_sha256": installer_sha256,
        "prior_version": installer_result["prior_version"],
        "prior_source_commit": installer_result["prior_source_commit"],
        "prior_installer_sha256": installer_result["prior_installer_sha256"],
        "prior_source_tree": prior_build_receipt["prior_source_tree"],
        "prior_build_receipt_bytes": prior_build_receipt_bytes,
        "prior_build_receipt_sha256": prior_build_receipt_sha256,
        "prior_build_receipt_semantics_bound": True,
        "prior_build_receipt_manifest_bound": True,
        "prior_build_environment_isolated": True,
        "installer_result_session_id": installer_result["session_id"],
        "installer_result_review_bytes": installer_result_bytes,
        "installer_result_review_sha256": installer_result_sha256,
        "phase_review_bytes": phase_review_bytes,
        "phase_review_sha256": phase_review_sha256,
        "raw_phase_bytes": phase["raw_phase_bytes"],
        "raw_phase_sha256": phase["raw_phase_sha256"],
        "standalone_executable_sha256": installer_result["standalone_executable_sha256"],
        "upgraded_executable_sha256": installer_result["upgraded_executable_sha256"],
        "phase_evidence_bound": True,
        "phase_review_bound": True,
        "phase_review_manifest_bound": True,
        "raw_phase_evidence_bound": True,
        "installer_result_review_bound": True,
        "installer_result_semantics_bound": True,
        "artifact_manifest_bound": True,
        "standalone_executable_manifest_bound": True,
        "installed_executable_manifest_bound": True,
        "reinstalled_executable_manifest_bound": True,
        "complete_artifact_manifest_bound": True,
        "release_trial_evidence_manifest_bound": True,
        "release_trial_evidence_bytes": release_trial_evidence_bytes,
        "release_trial_evidence_sha256": release_trial_evidence_sha256,
        "release_trial_evidence_file_bound": True,
        "release_evidence_verification_bytes": release_evidence_verification_bytes,
        "release_evidence_verification_sha256": release_evidence_verification_sha256,
        "release_evidence_verification_semantics_bound": True,
        "release_evidence_verification_manifest_bound": True,
        "release_evidence_verification_file_bound": True,
        "probe_tool_manifest_bound": True,
        "review_tool_manifest_bound": True,
        "final_installer_rehashed": True,
        "native_windows_acceptance": False,
        "actual_broker_acceptance": False,
        "live_orders_enabled": False,
        "money_movement_enabled": False,
        "release_approved": False,
        "limitations": (
            "Exact CI installer-to-manifest binding only; not clean-machine, native-window, ordinary-user, "
            "broker, market, funds or release acceptance."
        ),
    }


def _write(path, result):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        raise DistributionBindingError("output exists")
    encoded = (json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".distribution-binding-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            raise DistributionBindingError("output exists") from None
        temporary.unlink()
        temporary = None
    finally:
        if temporary is not None:
            try:
                temporary.unlink()
            except OSError:
                pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "INSTALLER_DISTRIBUTION_BINDING_USAGE_ERROR\n")


def main():
    parser = _Parser(description=__doc__)
    parser.add_argument("--phase-review", required=True)
    parser.add_argument("--installer-result-review", required=True)
    parser.add_argument("--artifact-manifest", required=True)
    parser.add_argument("--release-trial-evidence", required=True)
    parser.add_argument("--release-evidence-verification", required=True)
    parser.add_argument("--prior-build-receipt", required=True)
    parser.add_argument("--installer", required=True)
    parser.add_argument("--expected-version", required=True)
    parser.add_argument("--expected-source-commit", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        installer = Path(args.installer)
        size, digest = _installer(installer)
        release_evidence_size, release_evidence_digest, release_evidence_fingerprint = (
            _release_evidence(args.release_trial_evidence))
        release_evidence_verification, verification_raw, verification_size, verification_digest = (
            _release_evidence_verification(args.release_evidence_verification))
        phase, phase_raw = _read_json_raw(args.phase_review)
        installer_result, installer_result_raw = _read_json_raw(args.installer_result_review)
        prior_build_receipt, prior_build_receipt_raw = _read_json_raw(args.prior_build_receipt)
        result = verify(
            phase, installer_result, _read_json(args.artifact_manifest),
            phase_review_bytes=len(phase_raw),
            phase_review_sha256=hashlib.sha256(phase_raw).hexdigest(),
            installer_result_bytes=len(installer_result_raw),
            installer_result_sha256=hashlib.sha256(installer_result_raw).hexdigest(),
            release_trial_evidence_bytes=release_evidence_size,
            release_trial_evidence_sha256=release_evidence_digest,
            release_trial_evidence_source_fingerprint=release_evidence_fingerprint,
            release_evidence_verification=release_evidence_verification,
            release_evidence_verification_raw=verification_raw,
            release_evidence_verification_bytes=verification_size,
            release_evidence_verification_sha256=verification_digest,
            prior_build_receipt=prior_build_receipt,
            prior_build_receipt_raw=prior_build_receipt_raw,
            prior_build_receipt_bytes=len(prior_build_receipt_raw),
            prior_build_receipt_sha256=hashlib.sha256(prior_build_receipt_raw).hexdigest(),
            expected_version=args.expected_version, expected_source_commit=args.expected_source_commit,
            installer_name=installer.name, installer_bytes=size, installer_sha256=digest,
        )
        _write(args.output, result)
    except (OSError, DistributionBindingError, MemoryError, RecursionError):
        print("INSTALLER_DISTRIBUTION_BINDING_FAILED")
        return 1
    print(json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
