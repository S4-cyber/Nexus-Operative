"""Review a privacy-safe ordinary-user Windows profile/ACL probe.

The probe is owner-operated and self-reported.  This reviewer binds it to the
exact installer, installer semantic result, installed executable and
manifest-shipped probe/reviewer tools without promoting it to independent
native, broker or release acceptance.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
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
MAX_TOOL_BYTES = 1024 * 1024
MAX_RELEASE_EVIDENCE_BYTES = 16 * 1024 * 1024
SOURCE = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")
VERSION = re.compile(r"0\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
WINDOWS_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){1,3}")
ARCHITECTURES = {"X64", "Arm64", "X86"}
PROBE_PROFILE = "nexus.windows-owner-profile-probe.v1"
PROBE_NAME = "windows-owner-profile-probe.ps1"
REVIEWER_NAME = "windows-owner-profile-review.py"
ARTIFACT_MANIFEST_NAME = "artifact-manifest.json"
DISTRIBUTION_BINDING_NAME = "distribution-binding-review.json"
INSTALLER_RESULT_REVIEW_NAME = "installer-result-review.json"
PHASE_REVIEW_NAME = "installer-phase-review.json"
RELEASE_TRIAL_EVIDENCE_NAME = "release-trial-evidence.json"
RELEASE_EVIDENCE_VERIFICATION_NAME = "release-evidence-verification.json"
PRIOR_BUILD_RECEIPT_NAME = "prior-build-receipt.json"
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
INSTALLER_RESULT_LIMITATIONS = (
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
INSTALLER_RESULT_TRUE = {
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
INSTALLER_RESULT_FALSE = {
    "native_window_verified", "native_windows_acceptance",
    "actual_broker_acceptance", "live_orders_enabled", "money_movement_enabled", "release_approved",
}
INSTALLER_RESULT_KEYS = {
    "mode", "version", "source_commit", "installer_sha256", "session_id",
    "standalone_executable_sha256", "installed_executable_sha256",
    "reinstalled_executable_sha256", "upgraded_executable_sha256",
    "prior_version", "prior_source_commit", "prior_installer_sha256",
    "raw_result_bytes", "raw_result_sha256", "maximum_root_process_timeout_seconds",
    "phase_review_bytes", "phase_review_sha256", "raw_phase_bytes", "raw_phase_sha256",
    "output_drain_timeout_seconds", "limitations",
} | INSTALLER_RESULT_TRUE | INSTALLER_RESULT_FALSE
PROBE_LIMITATIONS = (
    "Owner-operated single-profile effective-access probe only; no usernames, SIDs, paths, account data or "
    "credentials retained. Self-reported machine evidence is not independent attestation, native-window, "
    "power-loss, broker, market, funds, full-machine or release acceptance."
)
PROBE_KEYS = {
    "profile", "version", "source_commit", "installer_sha256", "installed_executable_sha256",
    "probe_script_sha256", "session_id", "timestamp_utc", "windows_version", "architecture",
    "ordinary_user_token", "local_appdata_install", "local_appdata_data",
    "current_identity_owns_probe", "directory_acl_inheritance_enabled",
    "file_acl_inheritance_enabled", "create_write_read_verified", "exclusive_lock_verified",
    "replace_verified", "rename_delete_verified", "cleanup_verified", "private_paths_retained",
    "actual_broker_acceptance", "live_orders_enabled", "money_movement_enabled", "release_approved",
    "limitations",
}
PROBE_TRUE = {
    "ordinary_user_token", "local_appdata_install", "local_appdata_data", "current_identity_owns_probe",
    "directory_acl_inheritance_enabled", "file_acl_inheritance_enabled", "create_write_read_verified",
    "exclusive_lock_verified", "replace_verified", "rename_delete_verified", "cleanup_verified",
}
PROBE_FALSE = {
    "private_paths_retained", "actual_broker_acceptance", "live_orders_enabled",
    "money_movement_enabled", "release_approved",
}
BINDING_KEYS = {
    "mode", "passed", "version", "source_commit", "installer_name", "installer_bytes",
    "installer_sha256", "prior_version", "prior_source_commit", "prior_installer_sha256",
    "upgraded_executable_sha256", "installer_result_session_id", "installer_result_review_bytes",
    "installer_result_review_sha256", "phase_evidence_bound", "installer_result_review_bound",
    "phase_review_bytes", "phase_review_sha256", "raw_phase_bytes", "raw_phase_sha256",
    "phase_review_bound", "phase_review_manifest_bound", "raw_phase_evidence_bound",
    "installer_result_semantics_bound", "artifact_manifest_bound", "final_installer_rehashed",
    "standalone_executable_sha256", "standalone_executable_manifest_bound",
    "installed_executable_manifest_bound", "reinstalled_executable_manifest_bound",
    "complete_artifact_manifest_bound", "release_trial_evidence_manifest_bound",
    "release_trial_evidence_bytes", "release_trial_evidence_sha256",
    "release_trial_evidence_file_bound",
    "release_evidence_verification_bytes", "release_evidence_verification_sha256",
    "release_evidence_verification_semantics_bound",
    "release_evidence_verification_manifest_bound",
    "release_evidence_verification_file_bound",
    "prior_source_tree", "prior_build_receipt_bytes", "prior_build_receipt_sha256",
    "prior_build_receipt_semantics_bound", "prior_build_receipt_manifest_bound",
    "prior_build_environment_isolated",
    "probe_tool_manifest_bound", "review_tool_manifest_bound",
    "native_windows_acceptance", "actual_broker_acceptance", "live_orders_enabled",
    "money_movement_enabled", "release_approved", "limitations",
}
PHASE_KEYS = {
    "mode", "passed", "phases_verified", "records_verified", "version", "source_commit",
    "installer_sha256", "session_id", "raw_phase_bytes", "raw_phase_sha256",
    "prior_version", "prior_source_commit", "prior_installer_sha256",
    "exact_source_bound", "installer_digest_bound", "single_session_bound",
    "sequence_complete", "timeouts_respected", "maximum_root_process_timeout_seconds",
    "output_drain_timeout_seconds", "maximum_observed_duration_seconds",
    "native_windows_acceptance", "actual_broker_acceptance", "live_orders_enabled",
    "money_movement_enabled", "release_approved", "limitations",
}
MANIFEST_KEYS = {"schema", "version", "source_commit", "signed", "release_approved", "artifacts"}
ENTRY_KEYS = {"name", "bytes", "sha256"}


class OwnerProfileReviewError(ValueError):
    pass


def _version_tuple(value):
    return tuple(int(part) for part in value.split("."))


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise OwnerProfileReviewError("duplicate key")
        result[key] = value
    return result


def _finite_float(value):
    if len(value) > 64:
        raise OwnerProfileReviewError("number")
    parsed = float(value)
    if not math.isfinite(parsed):
        raise OwnerProfileReviewError("number")
    return parsed


def _read_bytes(path, limit):
    path = Path(path)
    try:
        observed = path.lstat()
    except OSError:
        raise OwnerProfileReviewError("file") from None
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if (stat.S_ISLNK(observed.st_mode)
            or bool(getattr(observed, "st_file_attributes", 0) & reparse_flag)
            or not stat.S_ISREG(observed.st_mode) or observed.st_nlink != 1
            or not 1 <= observed.st_size <= limit):
        raise OwnerProfileReviewError("file")
    flags = (os.O_RDONLY | getattr(os, "O_BINARY", 0)
             | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    descriptor_validated = False
    try:
        with os.fdopen(os.open(path, flags), "rb") as stream:
            before = os.fstat(stream.fileno())
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                    or (observed.st_dev, observed.st_ino) != (before.st_dev, before.st_ino)
                    or not 1 <= before.st_size <= limit):
                raise OwnerProfileReviewError("file")
            descriptor_validated = True
            raw = stream.read(limit + 1)
            after = os.fstat(stream.fileno())
            final = path.lstat()
    except OwnerProfileReviewError:
        raise
    except (OSError, TypeError, ValueError):
        message = "file changed" if descriptor_validated else "file"
        raise OwnerProfileReviewError(message) from None
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns", "st_nlink")
    if (len(raw) != before.st_size
            or not stat.S_ISREG(final.st_mode) or final.st_nlink != 1
            or bool(getattr(final, "st_file_attributes", 0) & reparse_flag)
            or any(getattr(before, key) != getattr(after, key) for key in fields)
            or any(getattr(observed, key) != getattr(final, key) for key in fields)
            or (final.st_dev, final.st_ino) != (after.st_dev, after.st_ino)):
        raise OwnerProfileReviewError("file changed")
    return raw


def _load_json_raw(path):
    try:
        raw = _read_bytes(path, MAX_JSON_BYTES)
        value = json.loads(
            raw.decode("utf-8-sig"), object_pairs_hook=_pairs,
            parse_float=_finite_float,
            parse_constant=lambda _: (_ for _ in ()).throw(OwnerProfileReviewError("number")),
        )
        return value, raw
    except (UnicodeError, json.JSONDecodeError, OwnerProfileReviewError, RecursionError):
        raise OwnerProfileReviewError("json") from None


def _load_json(path):
    return _load_json_raw(path)[0]


def _tool(path, expected_name=None):
    path = Path(path)
    if expected_name is not None and path.name != expected_name:
        raise OwnerProfileReviewError("tool name")
    raw = _read_bytes(path, MAX_TOOL_BYTES)
    return len(raw), hashlib.sha256(raw).hexdigest()


def _release_evidence(path):
    path = Path(path)
    if path.name != RELEASE_TRIAL_EVIDENCE_NAME:
        raise OwnerProfileReviewError("release evidence name")
    raw = _read_bytes(path, MAX_RELEASE_EVIDENCE_BYTES)
    try:
        report = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_pairs, parse_float=_finite_float,
            parse_constant=lambda _: (_ for _ in ()).throw(OwnerProfileReviewError("number")),
        )
    except (UnicodeError, json.JSONDecodeError, OwnerProfileReviewError, RecursionError):
        raise OwnerProfileReviewError("release evidence json") from None
    if type(report) is not dict:
        raise OwnerProfileReviewError("release evidence fingerprint")
    fingerprint = report.get("source_fingerprint")
    if (type(fingerprint) is not dict or set(fingerprint) != {"files", "sha256"}
            or type(fingerprint["files"]) is not int or fingerprint["files"] <= 0
            or type(fingerprint["sha256"]) is not str
            or SHA256.fullmatch(fingerprint["sha256"]) is None):
        raise OwnerProfileReviewError("release evidence fingerprint")
    return (len(raw), hashlib.sha256(raw).hexdigest()), fingerprint


def _release_evidence_verification(path):
    path = Path(path)
    if path.name != RELEASE_EVIDENCE_VERIFICATION_NAME:
        raise OwnerProfileReviewError("verification receipt file")
    try:
        raw = _read_bytes(path, MAX_JSON_BYTES)
    except OwnerProfileReviewError:
        raise OwnerProfileReviewError("verification receipt file") from None
    try:
        value = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_pairs,
            parse_float=_finite_float,
            parse_constant=lambda _: (_ for _ in ()).throw(OwnerProfileReviewError("number")),
        )
    except (UnicodeError, json.JSONDecodeError, OwnerProfileReviewError, RecursionError):
        raise OwnerProfileReviewError("verification receipt json") from None
    return value, raw, (len(raw), hashlib.sha256(raw).hexdigest())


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
        raise OwnerProfileReviewError("verification receipt binding")
    fingerprint = receipt["source_fingerprint"]
    if (type(fingerprint) is not dict or set(fingerprint) != {"files", "sha256"}
            or type(fingerprint["files"]) is not int or fingerprint["files"] <= 0
            or type(fingerprint["sha256"]) is not str
            or SHA256.fullmatch(fingerprint["sha256"]) is None):
        raise OwnerProfileReviewError("verification receipt binding")


def _utc(value):
    if type(value) is not str or not 20 <= len(value) <= 40:
        raise OwnerProfileReviewError("timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise OwnerProfileReviewError("timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise OwnerProfileReviewError("timestamp")
    return value


def _session(value):
    try:
        parsed = uuid.UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise OwnerProfileReviewError("session") from None
    if parsed.version != 4 or str(parsed) != value:
        raise OwnerProfileReviewError("session")
    return value


def _manifest_entries(manifest, *, version, source_commit):
    if (type(manifest) is not dict or set(manifest) != MANIFEST_KEYS
            or manifest["schema"] != "nexus.artifacts.v1" or manifest["version"] != version
            or manifest["source_commit"] != source_commit or manifest["signed"] is not False
            or manifest["release_approved"] is not False or type(manifest["artifacts"]) is not list
            or not 1 <= len(manifest["artifacts"]) <= 16):
        raise OwnerProfileReviewError("manifest")
    result = {}
    for entry in manifest["artifacts"]:
        if (type(entry) is not dict or set(entry) != ENTRY_KEYS or type(entry["name"]) is not str
                or entry["name"] in result or entry["name"] in (".", "..")
                or any(char in entry["name"] for char in "/\\:")
                or type(entry["bytes"]) is not int or entry["bytes"] < 1
                or type(entry["sha256"]) is not str or SHA256.fullmatch(entry["sha256"]) is None):
            raise OwnerProfileReviewError("manifest entry")
        result[entry["name"]] = (entry["bytes"], entry["sha256"])
    return result


def _distribution_envelope(envelope, *, version, source_commit,
                           artifact_manifest_raw, distribution_binding_raw):
    entries = _manifest_entries(envelope, version=version, source_commit=source_commit)
    expected = {
        ARTIFACT_MANIFEST_NAME: (
            len(artifact_manifest_raw), hashlib.sha256(artifact_manifest_raw).hexdigest()),
        DISTRIBUTION_BINDING_NAME: (
            len(distribution_binding_raw), hashlib.sha256(distribution_binding_raw).hexdigest()),
    }
    if entries != expected:
        raise OwnerProfileReviewError("distribution envelope")
    return entries


def verify(probe, binding, installer_result, phase_review, manifest, envelope, *, artifact_manifest_raw,
           distribution_binding_raw, installer_result_raw, phase_review_raw,
           expected_version, expected_source_commit,
           probe_tool, reviewer_tool, executing_reviewer_tool,
           release_trial_evidence, release_trial_evidence_source_fingerprint,
           release_evidence_verification,
           release_evidence_verification_raw,
           release_evidence_verification_info):
    if type(expected_version) is not str or VERSION.fullmatch(expected_version) is None:
        raise OwnerProfileReviewError("expected version")
    if type(expected_source_commit) is not str or SOURCE.fullmatch(expected_source_commit) is None:
        raise OwnerProfileReviewError("expected source")
    for value in (probe_tool, reviewer_tool, executing_reviewer_tool):
        if (type(value) is not tuple or len(value) != 2 or type(value[0]) is not int or value[0] < 1
                or type(value[1]) is not str or SHA256.fullmatch(value[1]) is None):
            raise OwnerProfileReviewError("tool binding")
    if (type(release_trial_evidence) is not tuple or len(release_trial_evidence) != 2
            or type(release_trial_evidence[0]) is not int
            or not 1 <= release_trial_evidence[0] <= MAX_RELEASE_EVIDENCE_BYTES
            or type(release_trial_evidence[1]) is not str
            or SHA256.fullmatch(release_trial_evidence[1]) is None):
        raise OwnerProfileReviewError("release evidence binding")
    if (type(release_trial_evidence_source_fingerprint) is not dict
            or set(release_trial_evidence_source_fingerprint) != {"files", "sha256"}
            or type(release_trial_evidence_source_fingerprint["files"]) is not int
            or release_trial_evidence_source_fingerprint["files"] <= 0
            or type(release_trial_evidence_source_fingerprint["sha256"]) is not str
            or SHA256.fullmatch(release_trial_evidence_source_fingerprint["sha256"]) is None):
        raise OwnerProfileReviewError("release evidence fingerprint")
    if (type(release_evidence_verification_info) is not tuple
            or len(release_evidence_verification_info) != 2
            or type(release_evidence_verification_info[0]) is not int
            or not 1 <= release_evidence_verification_info[0] <= MAX_JSON_BYTES
            or type(release_evidence_verification_info[1]) is not str
            or SHA256.fullmatch(release_evidence_verification_info[1]) is None):
        raise OwnerProfileReviewError("verification receipt tuple")
    if (type(release_evidence_verification_raw) is not bytes
            or len(release_evidence_verification_raw) != release_evidence_verification_info[0]
            or hashlib.sha256(release_evidence_verification_raw).hexdigest()
                != release_evidence_verification_info[1]):
        raise OwnerProfileReviewError("verification receipt bytes")
    try:
        retained_receipt = json.loads(
            release_evidence_verification_raw.decode("utf-8"), object_pairs_hook=_pairs,
            parse_float=_finite_float,
            parse_constant=lambda _: (_ for _ in ()).throw(OwnerProfileReviewError("number")))
    except (UnicodeError, json.JSONDecodeError, OwnerProfileReviewError, RecursionError):
        raise OwnerProfileReviewError("verification receipt bytes") from None
    if retained_receipt != release_evidence_verification:
        raise OwnerProfileReviewError("verification receipt bytes")
    _validate_release_evidence_verification(release_evidence_verification,
        expected_version=expected_version, report_sha256=release_trial_evidence[1],
        report_source_fingerprint=release_trial_evidence_source_fingerprint)
    if executing_reviewer_tool != reviewer_tool:
        raise OwnerProfileReviewError("executing reviewer binding")
    if type(probe) is not dict or set(probe) != PROBE_KEYS:
        raise OwnerProfileReviewError("probe shape")
    if type(binding) is not dict or set(binding) != BINDING_KEYS:
        raise OwnerProfileReviewError("binding shape")
    if type(installer_result) is not dict or set(installer_result) != INSTALLER_RESULT_KEYS:
        raise OwnerProfileReviewError("installer result shape")
    if type(phase_review) is not dict or set(phase_review) != PHASE_KEYS:
        raise OwnerProfileReviewError("phase review shape")
    if (type(artifact_manifest_raw) is not bytes or type(distribution_binding_raw) is not bytes
            or type(installer_result_raw) is not bytes or type(phase_review_raw) is not bytes):
        raise OwnerProfileReviewError("distribution bytes")
    if (binding["mode"] != "VERIFIED_INSTALLER_DISTRIBUTION_BINDING" or binding["passed"] is not True
            or binding["version"] != expected_version or binding["source_commit"] != expected_source_commit
            or binding["installer_name"] != f"NexusOperative-Setup-{expected_version}.exe"
            or type(binding["installer_bytes"]) is not int or binding["installer_bytes"] < 1
            or type(binding["installer_sha256"]) is not str or SHA256.fullmatch(binding["installer_sha256"]) is None
            or _session(binding["installer_result_session_id"]) != binding["installer_result_session_id"]
            or type(binding["installer_result_review_bytes"]) is not int
            or binding["installer_result_review_bytes"] < 1
            or type(binding["installer_result_review_sha256"]) is not str
            or SHA256.fullmatch(binding["installer_result_review_sha256"]) is None
            or type(binding["phase_review_bytes"]) is not int or binding["phase_review_bytes"] < 1
            or type(binding["phase_review_sha256"]) is not str
            or SHA256.fullmatch(binding["phase_review_sha256"]) is None
            or type(binding["raw_phase_bytes"]) is not int or binding["raw_phase_bytes"] < 1
            or type(binding["raw_phase_sha256"]) is not str
            or SHA256.fullmatch(binding["raw_phase_sha256"]) is None
            or type(binding["standalone_executable_sha256"]) is not str
            or SHA256.fullmatch(binding["standalone_executable_sha256"]) is None
            or type(binding["release_trial_evidence_bytes"]) is not int
            or not 1 <= binding["release_trial_evidence_bytes"] <= MAX_RELEASE_EVIDENCE_BYTES
            or type(binding["release_trial_evidence_sha256"]) is not str
            or SHA256.fullmatch(binding["release_trial_evidence_sha256"]) is None
            or binding["release_evidence_verification_bytes"] != release_evidence_verification_info[0]
            or binding["release_evidence_verification_sha256"] != release_evidence_verification_info[1]
            or type(binding["prior_source_tree"]) is not str
            or SOURCE.fullmatch(binding["prior_source_tree"]) is None
            or type(binding["prior_build_receipt_bytes"]) is not int
            or not 1 <= binding["prior_build_receipt_bytes"] <= MAX_JSON_BYTES
            or type(binding["prior_build_receipt_sha256"]) is not str
            or SHA256.fullmatch(binding["prior_build_receipt_sha256"]) is None
            or any(binding[key] is not True for key in (
                "phase_evidence_bound", "installer_result_review_bound",
                "phase_review_bound", "phase_review_manifest_bound",
                "raw_phase_evidence_bound",
                "installer_result_semantics_bound", "artifact_manifest_bound",
                "final_installer_rehashed", "standalone_executable_manifest_bound",
                "installed_executable_manifest_bound", "reinstalled_executable_manifest_bound",
                "complete_artifact_manifest_bound", "release_trial_evidence_manifest_bound",
                "release_trial_evidence_file_bound",
                "release_evidence_verification_semantics_bound",
                "release_evidence_verification_manifest_bound",
                "release_evidence_verification_file_bound",
                "prior_build_receipt_semantics_bound",
                "prior_build_receipt_manifest_bound",
                "prior_build_environment_isolated",
                "probe_tool_manifest_bound", "review_tool_manifest_bound"))
            or any(binding[key] is not False for key in (
                "native_windows_acceptance", "actual_broker_acceptance", "live_orders_enabled",
                "money_movement_enabled", "release_approved"))
            or type(binding["limitations"]) is not str or not binding["limitations"]):
        raise OwnerProfileReviewError("binding")
    if (installer_result["mode"] != "VERIFIED_INSTALLER_RESULT_EVIDENCE"
            or installer_result["version"] != expected_version
            or installer_result["source_commit"] != expected_source_commit
            or installer_result["installer_sha256"] != binding["installer_sha256"]
            or installer_result["prior_version"] != binding["prior_version"]
            or type(binding["prior_version"]) is not str
            or VERSION.fullmatch(binding["prior_version"]) is None
            or _version_tuple(binding["prior_version"]) >= _version_tuple(expected_version)
            or installer_result["prior_source_commit"] != binding["prior_source_commit"]
            or installer_result["prior_installer_sha256"] != binding["prior_installer_sha256"]
            or installer_result["standalone_executable_sha256"] != binding["standalone_executable_sha256"]
            or installer_result["installed_executable_sha256"] != binding["standalone_executable_sha256"]
            or installer_result["reinstalled_executable_sha256"] != binding["standalone_executable_sha256"]
            or installer_result["upgraded_executable_sha256"] != binding["upgraded_executable_sha256"]
            or binding["upgraded_executable_sha256"] != binding["standalone_executable_sha256"]
            or installer_result["session_id"] != binding["installer_result_session_id"]
            or installer_result["phase_review_bytes"] != binding["phase_review_bytes"]
            or installer_result["phase_review_sha256"] != binding["phase_review_sha256"]
            or installer_result["raw_phase_bytes"] != binding["raw_phase_bytes"]
            or installer_result["raw_phase_sha256"] != binding["raw_phase_sha256"]
            or _session(installer_result["session_id"]) != installer_result["session_id"]
            or type(installer_result["raw_result_bytes"]) is not int
            or installer_result["raw_result_bytes"] < 1
            or type(installer_result["raw_result_sha256"]) is not str
            or SHA256.fullmatch(installer_result["raw_result_sha256"]) is None
            or type(installer_result["maximum_root_process_timeout_seconds"]) is not int
            or installer_result["maximum_root_process_timeout_seconds"] != 300
            or type(installer_result["output_drain_timeout_seconds"]) is not int
            or installer_result["output_drain_timeout_seconds"] != 10
            or installer_result["limitations"] != INSTALLER_RESULT_LIMITATIONS
            or any(installer_result[key] is not True for key in INSTALLER_RESULT_TRUE)
            or any(installer_result[key] is not False for key in INSTALLER_RESULT_FALSE)):
        raise OwnerProfileReviewError("installer result")
    installer_result_info = (
        len(installer_result_raw), hashlib.sha256(installer_result_raw).hexdigest())
    if installer_result_info != (
            binding["installer_result_review_bytes"], binding["installer_result_review_sha256"]):
        raise OwnerProfileReviewError("installer result binding")
    phase_review_info = (
        len(phase_review_raw), hashlib.sha256(phase_review_raw).hexdigest())
    if (phase_review_info != (binding["phase_review_bytes"], binding["phase_review_sha256"])
            or phase_review["mode"] != "VERIFIED_INSTALLER_PHASE_EVIDENCE"
            or phase_review["passed"] is not True
            or phase_review["version"] != expected_version
            or phase_review["source_commit"] != expected_source_commit
            or phase_review["installer_sha256"] != binding["installer_sha256"]
            or phase_review["prior_version"] != binding["prior_version"]
            or phase_review["prior_source_commit"] != binding["prior_source_commit"]
            or phase_review["prior_installer_sha256"] != binding["prior_installer_sha256"]
            or phase_review["session_id"] != binding["installer_result_session_id"]
            or phase_review["raw_phase_bytes"] != binding["raw_phase_bytes"]
            or phase_review["raw_phase_sha256"] != binding["raw_phase_sha256"]
            or type(phase_review["phases_verified"]) is not int
            or phase_review["phases_verified"] != 15
            or type(phase_review["records_verified"]) is not int
            or phase_review["records_verified"] != 30
            or type(phase_review["maximum_root_process_timeout_seconds"]) is not int
            or phase_review["maximum_root_process_timeout_seconds"] != 300
            or type(phase_review["output_drain_timeout_seconds"]) is not int
            or phase_review["output_drain_timeout_seconds"] != 10
            or type(phase_review["maximum_observed_duration_seconds"]) not in (int, float)
            or not math.isfinite(phase_review["maximum_observed_duration_seconds"])
            or not 0 <= phase_review["maximum_observed_duration_seconds"] <= 315
            or phase_review["limitations"] != PHASE_LIMITATIONS
            or any(phase_review[key] is not True for key in (
                "exact_source_bound", "installer_digest_bound", "single_session_bound",
                "sequence_complete", "timeouts_respected"))
            or any(phase_review[key] is not False for key in (
                "native_windows_acceptance", "actual_broker_acceptance", "live_orders_enabled",
                "money_movement_enabled", "release_approved"))):
        raise OwnerProfileReviewError("phase review binding")
    _distribution_envelope(envelope, version=expected_version,
        source_commit=expected_source_commit,
        artifact_manifest_raw=artifact_manifest_raw,
        distribution_binding_raw=distribution_binding_raw)
    entries = _manifest_entries(manifest, version=expected_version, source_commit=expected_source_commit)
    required_entries = {
        binding["installer_name"]: (binding["installer_bytes"], binding["installer_sha256"]),
        INSTALLER_RESULT_REVIEW_NAME: installer_result_info,
        PHASE_REVIEW_NAME: phase_review_info,
        "NexusOperative.exe": None,
        PROBE_NAME: probe_tool,
        REVIEWER_NAME: reviewer_tool,
        PRIOR_BUILD_RECEIPT_NAME: (
            binding["prior_build_receipt_bytes"], binding["prior_build_receipt_sha256"]),
    }
    for name, expected in required_entries.items():
        if name not in entries or (expected is not None and entries[name] != expected):
            raise OwnerProfileReviewError("manifest tool binding")
    if set(entries) != set(required_entries) | {
            RELEASE_TRIAL_EVIDENCE_NAME, RELEASE_EVIDENCE_VERIFICATION_NAME}:
        raise OwnerProfileReviewError("manifest membership")
    if (entries[RELEASE_TRIAL_EVIDENCE_NAME] != release_trial_evidence
            or release_trial_evidence != (
                binding["release_trial_evidence_bytes"],
                binding["release_trial_evidence_sha256"])):
        raise OwnerProfileReviewError("release evidence binding")
    if entries[RELEASE_EVIDENCE_VERIFICATION_NAME] != release_evidence_verification_info:
        raise OwnerProfileReviewError("verification receipt binding")
    executable_bytes, executable_sha256 = entries["NexusOperative.exe"]
    if executable_bytes < 1 or executable_sha256 != binding["standalone_executable_sha256"]:
        raise OwnerProfileReviewError("executable")
    if (probe["profile"] != PROBE_PROFILE or probe["version"] != expected_version
            or probe["source_commit"] != expected_source_commit
            or probe["installer_sha256"] != binding["installer_sha256"]
            or probe["installed_executable_sha256"] != executable_sha256
            or probe["probe_script_sha256"] != probe_tool[1]
            or type(probe["windows_version"]) is not str
            or WINDOWS_VERSION.fullmatch(probe["windows_version"]) is None
            or type(probe["architecture"]) is not str or probe["architecture"] not in ARCHITECTURES
            or probe["limitations"] != PROBE_LIMITATIONS
            or any(probe[key] is not True for key in PROBE_TRUE)
            or any(probe[key] is not False for key in PROBE_FALSE)):
        raise OwnerProfileReviewError("probe")
    session_id = _session(probe["session_id"])
    timestamp = _utc(probe["timestamp_utc"])
    return {
        "mode": "VERIFIED_OWNER_WINDOWS_PROFILE_REVIEW",
        "passed": True,
        "version": expected_version,
        "source_commit": expected_source_commit,
        "installer_sha256": binding["installer_sha256"],
        "installed_executable_sha256": executable_sha256,
        "session_id": session_id,
        "timestamp_utc": timestamp,
        "windows_version": probe["windows_version"],
        "architecture": probe["architecture"],
        "exact_distribution_bound": True,
        "distribution_envelope_bound": True,
        "artifact_manifest_file_bound": True,
        "distribution_binding_file_bound": True,
        "installer_result_review_bound": True,
        "installer_result_semantics_bound": True,
        "installed_executable_bound": True,
        "installer_execution_identity_chain_bound": True,
        "phase_review_artifact_bound": True,
        "raw_phase_evidence_bound": True,
        "complete_artifact_manifest_bound": True,
        "release_trial_evidence_manifest_bound": True,
        "release_trial_evidence_file_bound": True,
        "release_evidence_verification_semantics_bound": True,
        "release_evidence_verification_manifest_bound": True,
        "release_evidence_verification_file_bound": True,
        "prior_source_tree": binding["prior_source_tree"],
        "prior_build_receipt_sha256": binding["prior_build_receipt_sha256"],
        "prior_build_receipt_semantics_bound": True,
        "prior_build_receipt_manifest_bound": True,
        "prior_build_environment_isolated": True,
        "probe_tool_manifest_bound": True,
        "review_tool_manifest_bound": True,
        "executing_reviewer_bound": True,
        "ordinary_user_profile_checked": True,
        "effective_acl_operations_checked": True,
        "private_paths_retained": False,
        "native_windows_acceptance": False,
        "actual_broker_acceptance": False,
        "live_orders_enabled": False,
        "money_movement_enabled": False,
        "release_approved": False,
        "limitations": PROBE_LIMITATIONS,
    }


def _write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        raise OwnerProfileReviewError("output exists")
    raw = (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".owner-profile-review-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            raise OwnerProfileReviewError("output exists") from None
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
        self.exit(2, "OWNER_WINDOWS_PROFILE_REVIEW_USAGE_ERROR\n")


def main():
    parser = _Parser(description=__doc__)
    parser.add_argument("--probe", required=True)
    parser.add_argument("--distribution-binding", required=True)
    parser.add_argument("--installer-result-review", required=True)
    parser.add_argument("--phase-review", required=True)
    parser.add_argument("--artifact-manifest", required=True)
    parser.add_argument("--distribution-envelope", required=True)
    parser.add_argument("--release-trial-evidence", required=True)
    parser.add_argument("--release-evidence-verification", required=True)
    parser.add_argument("--probe-tool", required=True)
    parser.add_argument("--review-tool", required=True)
    parser.add_argument("--expected-version", required=True)
    parser.add_argument("--expected-source-commit", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        probe_tool = _tool(args.probe_tool, PROBE_NAME)
        reviewer_tool = _tool(args.review_tool, REVIEWER_NAME)
        # The source module uses underscores while the shipped copy uses the
        # public hyphenated artifact name. Bind executing bytes independently
        # of that packaging rename; --review-tool still enforces artifact name.
        executing_reviewer_tool = _tool(Path(__file__).resolve())
        release_trial_evidence, release_trial_evidence_source_fingerprint = (
            _release_evidence(args.release_trial_evidence))
        release_evidence_verification, release_evidence_verification_raw, release_evidence_verification_info = (
            _release_evidence_verification(args.release_evidence_verification))
        binding, binding_raw = _load_json_raw(args.distribution_binding)
        installer_result, installer_result_raw = _load_json_raw(args.installer_result_review)
        phase_review, phase_review_raw = _load_json_raw(args.phase_review)
        artifact_manifest, artifact_manifest_raw = _load_json_raw(args.artifact_manifest)
        result = verify(
            _load_json(args.probe), binding, installer_result, phase_review, artifact_manifest,
            _load_json(args.distribution_envelope),
            artifact_manifest_raw=artifact_manifest_raw,
            distribution_binding_raw=binding_raw, installer_result_raw=installer_result_raw,
            phase_review_raw=phase_review_raw,
            expected_version=args.expected_version,
            expected_source_commit=args.expected_source_commit, probe_tool=probe_tool,
            reviewer_tool=reviewer_tool, executing_reviewer_tool=executing_reviewer_tool,
            release_trial_evidence=release_trial_evidence,
            release_trial_evidence_source_fingerprint=release_trial_evidence_source_fingerprint,
            release_evidence_verification=release_evidence_verification,
            release_evidence_verification_raw=release_evidence_verification_raw,
            release_evidence_verification_info=release_evidence_verification_info,
        )
        _write(args.output, result)
    except (OSError, OwnerProfileReviewError, MemoryError, RecursionError):
        print("OWNER_WINDOWS_PROFILE_REVIEW_FAILED")
        return 1
    print(json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
