"""Validate installer semantic results and bind them to reviewed native phases."""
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
SOURCE_COMMIT = re.compile(r"[0-9a-f]{40}")
VERSION = re.compile(r"0\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
SHA256 = re.compile(r"[0-9a-f]{64}")


def _version_tuple(value):
    return tuple(int(part) for part in value.split("."))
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
SEMANTIC_TRUE = {
    "first_run_paper_defaults", "saved_setup_survived_reinstall",
    "saved_setup_survived_restart", "setup_preserved_on_uninstall",
    "default_windows_data_recovery", "default_data_preserved_on_uninstall",
    "prior_version_data_recovery", "packaged_backup_recovery",
    "same_version_reinstall", "halt_recovered", "uninstall_preserved_data",
    "external_process_output_drains_bounded", "phase_evidence_recorded",
    "installed_executable_matches_standalone", "reinstalled_executable_matches_standalone",
    "cross_version_upgrade_verified", "prior_version_saved_setup_survived_upgrade",
    "prior_version_data_survived_upgrade", "upgraded_executable_matches_standalone",
    "process_tree_containment_verified",
}
SEMANTIC_FALSE = {
    "native_window_verified", "native_windows_acceptance", "actual_broker_acceptance", "live_orders_enabled",
    "money_movement_enabled", "release_approved",
}
RAW_KEYS = {
    "mode", "version", "source_commit", "installer_sha256", "session_id",
    "standalone_executable_sha256", "installed_executable_sha256",
    "reinstalled_executable_sha256", "upgraded_executable_sha256",
    "prior_version", "prior_source_commit", "prior_installer_sha256",
    "maximum_root_process_timeout_seconds", "output_drain_timeout_seconds", "limitations",
} | SEMANTIC_TRUE | SEMANTIC_FALSE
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
REVIEW_KEYS = {
    "mode", "passed", "version", "source_commit", "installer_sha256", "session_id",
    "standalone_executable_sha256", "installed_executable_sha256",
    "reinstalled_executable_sha256", "upgraded_executable_sha256",
    "prior_version", "prior_source_commit", "prior_installer_sha256",
    "raw_result_bytes", "raw_result_sha256", "maximum_root_process_timeout_seconds",
    "phase_review_bytes", "phase_review_sha256", "raw_phase_bytes", "raw_phase_sha256",
    "output_drain_timeout_seconds",
    "phase_evidence_bound", "exact_source_bound", "installer_digest_bound",
    "single_session_bound", "limitations",
} | SEMANTIC_TRUE | SEMANTIC_FALSE


class InstallerResultReviewError(ValueError):
    pass


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise InstallerResultReviewError("duplicate key")
        result[key] = value
    return result


def _read_flags(host=None):
    host = os.name if host is None else host
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    if host != "nt":
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    return flags


def _read_bytes(path):
    path = Path(path)
    try:
        observed = path.lstat()
    except OSError:
        raise InstallerResultReviewError("file") from None
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if (stat.S_ISLNK(observed.st_mode)
            or bool(getattr(observed, "st_file_attributes", 0) & reparse_flag)
            or not stat.S_ISREG(observed.st_mode) or observed.st_nlink != 1
            or not 1 <= observed.st_size <= MAX_JSON_BYTES):
        raise InstallerResultReviewError("file")
    flags = _read_flags()
    descriptor_validated = False
    try:
        with os.fdopen(os.open(path, flags), "rb") as stream:
            before = os.fstat(stream.fileno())
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                    or (observed.st_dev, observed.st_ino) != (before.st_dev, before.st_ino)
                    or not 1 <= before.st_size <= MAX_JSON_BYTES):
                raise InstallerResultReviewError("file")
            descriptor_validated = True
            raw = stream.read(MAX_JSON_BYTES + 1)
            after = os.fstat(stream.fileno())
            final = path.lstat()
    except InstallerResultReviewError:
        raise
    except (OSError, TypeError, ValueError):
        message = "file changed" if descriptor_validated else "file"
        raise InstallerResultReviewError(message) from None
    fields = ("st_dev", "st_ino", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")
    if (len(raw) != before.st_size
            or not stat.S_ISREG(final.st_mode) or final.st_nlink != 1
            or bool(getattr(final, "st_file_attributes", 0) & reparse_flag)
            or any(getattr(before, key) != getattr(after, key) for key in fields)
            or any(getattr(observed, key) != getattr(final, key) for key in fields)
            or (final.st_dev, final.st_ino) != (after.st_dev, after.st_ino)):
        raise InstallerResultReviewError("file changed")
    return raw


def _load_json_raw(path):
    raw = _read_bytes(path)
    try:
        value = json.loads(
            raw.decode("utf-8-sig"), object_pairs_hook=_pairs,
            parse_constant=lambda _: (_ for _ in ()).throw(InstallerResultReviewError("number")),
        )
    except (UnicodeError, json.JSONDecodeError, InstallerResultReviewError, RecursionError):
        raise InstallerResultReviewError("json") from None
    return value, raw


def _session(value):
    try:
        parsed = uuid.UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise InstallerResultReviewError("session") from None
    if parsed.version != 4 or str(parsed) != value:
        raise InstallerResultReviewError("session")
    return value


def verify(result, phase, *, raw_result_bytes, raw_result_sha256,
           phase_review_bytes, phase_review_sha256,
           expected_version, expected_source_commit):
    if type(expected_version) is not str or VERSION.fullmatch(expected_version) is None:
        raise InstallerResultReviewError("expected version")
    if type(expected_source_commit) is not str or SOURCE_COMMIT.fullmatch(expected_source_commit) is None:
        raise InstallerResultReviewError("expected source")
    if type(raw_result_bytes) is not int or raw_result_bytes < 1:
        raise InstallerResultReviewError("result bytes")
    if type(raw_result_sha256) is not str or SHA256.fullmatch(raw_result_sha256) is None:
        raise InstallerResultReviewError("result digest")
    if type(phase_review_bytes) is not int or phase_review_bytes < 1:
        raise InstallerResultReviewError("phase review bytes")
    if type(phase_review_sha256) is not str or SHA256.fullmatch(phase_review_sha256) is None:
        raise InstallerResultReviewError("phase review digest")
    if type(result) is not dict or set(result) != RAW_KEYS:
        raise InstallerResultReviewError("result shape")
    if type(phase) is not dict or set(phase) != PHASE_KEYS:
        raise InstallerResultReviewError("phase shape")
    session_id = _session(result["session_id"])
    phase_session_id = _session(phase["session_id"])
    if (result["mode"] != "INSTALLER_SMOKE_RESULT"
            or result["version"] != expected_version
            or result["source_commit"] != expected_source_commit
            or type(result["installer_sha256"]) is not str
            or SHA256.fullmatch(result["installer_sha256"]) is None
            or type(result["standalone_executable_sha256"]) is not str
            or SHA256.fullmatch(result["standalone_executable_sha256"]) is None
            or result["installed_executable_sha256"] != result["standalone_executable_sha256"]
            or result["reinstalled_executable_sha256"] != result["standalone_executable_sha256"]
            or result["upgraded_executable_sha256"] != result["standalone_executable_sha256"]
            or type(result["prior_version"]) is not str
            or VERSION.fullmatch(result["prior_version"]) is None
            or _version_tuple(result["prior_version"]) >= _version_tuple(expected_version)
            or type(result["prior_source_commit"]) is not str
            or SOURCE_COMMIT.fullmatch(result["prior_source_commit"]) is None
            or result["prior_source_commit"] == expected_source_commit
            or type(result["prior_installer_sha256"]) is not str
            or SHA256.fullmatch(result["prior_installer_sha256"]) is None
            or result["prior_installer_sha256"] == result["installer_sha256"]
            or result["maximum_root_process_timeout_seconds"] != 300
            or type(result["maximum_root_process_timeout_seconds"]) is not int
            or result["output_drain_timeout_seconds"] != 10
            or type(result["output_drain_timeout_seconds"]) is not int
            or result["limitations"] != RESULT_LIMITATIONS
            or any(result[key] is not True for key in SEMANTIC_TRUE)
            or any(result[key] is not False for key in SEMANTIC_FALSE)):
        raise InstallerResultReviewError("result binding")
    if (phase["mode"] != "VERIFIED_INSTALLER_PHASE_EVIDENCE"
            or phase["passed"] is not True
            or phase["version"] != expected_version
            or phase["source_commit"] != expected_source_commit
            or phase["installer_sha256"] != result["installer_sha256"]
            or phase["prior_version"] != result["prior_version"]
            or phase["prior_source_commit"] != result["prior_source_commit"]
            or phase["prior_installer_sha256"] != result["prior_installer_sha256"]
            or phase_session_id != session_id
            or type(phase["raw_phase_bytes"]) is not int or phase["raw_phase_bytes"] < 1
            or type(phase["raw_phase_sha256"]) is not str
            or SHA256.fullmatch(phase["raw_phase_sha256"]) is None
            or type(phase["phases_verified"]) is not int
            or phase["phases_verified"] != 15
            or type(phase["records_verified"]) is not int
            or phase["records_verified"] != 30
            or type(phase["maximum_root_process_timeout_seconds"]) is not int
            or phase["maximum_root_process_timeout_seconds"] != 300
            or type(phase["output_drain_timeout_seconds"]) is not int
            or phase["output_drain_timeout_seconds"] != 10
            or type(phase["maximum_observed_duration_seconds"]) not in (int, float)
            or not math.isfinite(phase["maximum_observed_duration_seconds"])
            or not 0 <= phase["maximum_observed_duration_seconds"] <= 315
            or phase["limitations"] != PHASE_LIMITATIONS
            or any(phase[key] is not True for key in (
                "exact_source_bound", "installer_digest_bound", "single_session_bound",
                "sequence_complete", "timeouts_respected"))
            or any(phase[key] is not False for key in (
                "native_windows_acceptance", "actual_broker_acceptance", "live_orders_enabled",
                "money_movement_enabled", "release_approved"))):
        raise InstallerResultReviewError("phase binding")
    return {
        "mode": "VERIFIED_INSTALLER_RESULT_EVIDENCE",
        "passed": True,
        "version": expected_version,
        "source_commit": expected_source_commit,
        "installer_sha256": result["installer_sha256"],
        "prior_version": result["prior_version"],
        "prior_source_commit": result["prior_source_commit"],
        "prior_installer_sha256": result["prior_installer_sha256"],
        "standalone_executable_sha256": result["standalone_executable_sha256"],
        "installed_executable_sha256": result["installed_executable_sha256"],
        "reinstalled_executable_sha256": result["reinstalled_executable_sha256"],
        "upgraded_executable_sha256": result["upgraded_executable_sha256"],
        "session_id": session_id,
        "raw_result_bytes": raw_result_bytes,
        "raw_result_sha256": raw_result_sha256,
        "phase_review_bytes": phase_review_bytes,
        "phase_review_sha256": phase_review_sha256,
        "raw_phase_bytes": phase["raw_phase_bytes"],
        "raw_phase_sha256": phase["raw_phase_sha256"],
        "maximum_root_process_timeout_seconds": 300,
        "output_drain_timeout_seconds": 10,
        **{key: True for key in sorted(SEMANTIC_TRUE)},
        **{key: False for key in sorted(SEMANTIC_FALSE)},
        "phase_evidence_bound": True,
        "exact_source_bound": True,
        "installer_digest_bound": True,
        "single_session_bound": True,
        "limitations": RESULT_LIMITATIONS,
    }


def _write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        raise InstallerResultReviewError("output exists")
    raw = (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".installer-result-review-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            raise InstallerResultReviewError("output exists") from None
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
        self.exit(2, "INSTALLER_RESULT_REVIEW_USAGE_ERROR\n")


def main():
    parser = _Parser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--phase-review", required=True)
    parser.add_argument("--expected-version", required=True)
    parser.add_argument("--expected-source-commit", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        result, raw = _load_json_raw(args.input)
        phase, phase_raw = _load_json_raw(args.phase_review)
        review = verify(
            result, phase, raw_result_bytes=len(raw),
            raw_result_sha256=hashlib.sha256(raw).hexdigest(),
            phase_review_bytes=len(phase_raw),
            phase_review_sha256=hashlib.sha256(phase_raw).hexdigest(),
            expected_version=args.expected_version,
            expected_source_commit=args.expected_source_commit,
        )
        _write(args.output, review)
    except (OSError, InstallerResultReviewError, MemoryError, RecursionError):
        print("INSTALLER_RESULT_REVIEW_FAILED")
        return 1
    print(json.dumps(review, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
