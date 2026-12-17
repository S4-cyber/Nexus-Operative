"""Verify a downloaded Windows distribution ZIP without extracting or executing it."""
from __future__ import annotations

import argparse
import binascii
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys
import zipfile
import zlib


MAX_ARCHIVE_BYTES = 1024 * 1024 * 1024
MAX_MEMBER_BYTES = 1024 * 1024 * 1024
MAX_TOTAL_MEMBER_BYTES = 2 * 1024 * 1024 * 1024
MAX_JSON_BYTES = 256 * 1024
MAX_MEMBERS = 16
MAX_CENTRAL_DIRECTORY_BYTES = 256 * 1024
VERSION = re.compile(r"0\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
SOURCE_COMMIT = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")
MANIFEST_KEYS = {"schema", "version", "source_commit", "signed", "release_approved", "artifacts"}
ENTRY_KEYS = {"name", "bytes", "sha256"}
ENVELOPE_NAME = "distribution-envelope.json"
MANIFEST_NAME = "artifact-manifest.json"
BINDING_NAME = "distribution-binding-review.json"
CURRENT_STATIC_PAYLOADS = {
    "NexusOperative.exe",
    "installer-phase-review.json",
    "installer-result-review.json",
    "release-evidence-verification.json",
    "release-trial-evidence.json",
    "windows-owner-profile-probe.ps1",
    "windows-owner-profile-review.py",
    "prior-build-receipt.json",
}
PRIOR_VERSION = "0.340.252"
PRIOR_SOURCE_COMMIT = "5660ec19d66af6401d3bd4e6c271b6e8dc2bf461"
PRIOR_RECEIPT_KEYS = {
    "mode",
    "prior_version",
    "prior_source_commit",
    "prior_source_tree",
    "prior_installer_sha256",
    "isolated_venv",
    "import_origin_bound",
    "current_editable_source_visible",
    "pyinstaller_interpreter_isolated",
    "tracked_source_clean_post_build",
    "pyinstaller_version",
    "dependency_lock_entries",
    "dependency_lock_sha256",
}
_WINDOWS_STAT_COMPAT = os.name == "nt"
_MISSING_STAT_FIELD = object()


class DistributionArchiveError(ValueError):
    pass


def _fail(code):
    raise DistributionArchiveError(code)


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            _fail("DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def _read_json(raw):
    if not 1 <= len(raw) <= MAX_JSON_BYTES:
        _fail("INVALID_JSON_SIZE")
    try:
        return json.loads(
            raw.decode("utf-8-sig"),
            object_pairs_hook=_pairs,
            parse_float=lambda _value: _fail("INVALID_JSON_NUMBER"),
            parse_constant=lambda _value: _fail("INVALID_JSON_NUMBER"),
        )
    except DistributionArchiveError:
        raise
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError):
        _fail("INVALID_JSON")


def _valid_name(name):
    if type(name) is not str or name in ("", ".", ".."):
        return False
    try:
        encoded = name.encode("utf-8")
    except UnicodeError:
        return False
    return (
        len(encoded) <= 255
        and not any(character in name for character in "/\\:")
        and not any(ord(character) < 32 for character in name)
    )


def _manifest_entries(document, *, version, source_commit, expected_names):
    if (
        type(document) is not dict
        or set(document) != MANIFEST_KEYS
        or document["schema"] != "nexus.artifacts.v1"
        or document["version"] != version
        or document["source_commit"] != source_commit
        or document["signed"] is not False
        or document["release_approved"] is not False
        or type(document["artifacts"]) is not list
        or not 1 <= len(document["artifacts"]) <= MAX_MEMBERS
    ):
        _fail("INVALID_MANIFEST")
    entries = {}
    for entry in document["artifacts"]:
        if (
            type(entry) is not dict
            or set(entry) != ENTRY_KEYS
            or not _valid_name(entry.get("name"))
            or entry["name"] in entries
            or type(entry.get("bytes")) is not int
            or not 1 <= entry["bytes"] <= MAX_MEMBER_BYTES
            or type(entry.get("sha256")) is not str
            or SHA256.fullmatch(entry["sha256"]) is None
        ):
            _fail("INVALID_MANIFEST_ENTRY")
        entries[entry["name"]] = entry
    if set(entries) != expected_names:
        _fail("MANIFEST_MEMBERSHIP")
    return entries


def _same_file(first, second):
    return all(
        getattr(first, field) == getattr(second, field)
        for field in ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns", "st_nlink")
    )


def _same_path_and_open_file(path_sample, open_sample):
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_nlink")
    if not all(getattr(path_sample, field) == getattr(open_sample, field) for field in fields):
        return False
    if not _WINDOWS_STAT_COMPAT:
        return path_sample.st_ctime_ns == open_sample.st_ctime_ns
    path_birth = getattr(path_sample, "st_birthtime_ns", _MISSING_STAT_FIELD)
    open_birth = getattr(open_sample, "st_birthtime_ns", _MISSING_STAT_FIELD)
    if path_birth is not _MISSING_STAT_FIELD and type(path_birth) is not int:
        return False
    if open_birth is not _MISSING_STAT_FIELD and type(open_birth) is not int:
        return False
    if path_birth is _MISSING_STAT_FIELD or open_birth is _MISSING_STAT_FIELD:
        return True
    return path_birth == open_birth


def _preflight_zip(stream, archive_bytes):
    tail_size = min(archive_bytes, 22 + 65535)
    stream.seek(-tail_size, os.SEEK_END)
    tail = stream.read(tail_size)
    offset = tail.rfind(b"PK\x05\x06")
    if offset < 0 or len(tail) - offset < 22:
        _fail("INVALID_ARCHIVE_DIRECTORY")
    (
        signature,
        disk_number,
        directory_disk,
        disk_entries,
        total_entries,
        directory_bytes,
        directory_offset,
        comment_bytes,
    ) = struct.unpack_from("<4s4H2LH", tail, offset)
    eocd_offset = archive_bytes - tail_size + offset
    if eocd_offset >= 20:
        stream.seek(eocd_offset - 20)
        if stream.read(4) == b"PK\x06\x07":
            _fail("ZIP64_NOT_SUPPORTED")
    if (
        signature != b"PK\x05\x06"
        or disk_number != 0
        or directory_disk != 0
        or disk_entries != total_entries
        or total_entries in (0, 0xFFFF)
        or not 1 <= total_entries <= MAX_MEMBERS
        or directory_bytes in (0, 0xFFFFFFFF)
        or not 1 <= directory_bytes <= MAX_CENTRAL_DIRECTORY_BYTES
        or directory_offset == 0xFFFFFFFF
        or directory_offset + directory_bytes != eocd_offset
        or comment_bytes != 0
        or offset + 22 != len(tail)
    ):
        if total_entries > MAX_MEMBERS:
            _fail("ARCHIVE_MEMBER_COUNT")
        _fail("INVALID_ARCHIVE_DIRECTORY")
    return total_entries, directory_offset


def _stream_exact_members(stream, members, directory_offset):
    actual_entries = {}
    retained_json = {}
    ordered = sorted(members, key=lambda item: item.header_offset)
    expected_offset = 0

    for index, info in enumerate(ordered):
        if info.header_offset != expected_offset:
            _fail("ARCHIVE_MEMBER_EXTENT")
        stream.seek(info.header_offset)
        header = stream.read(30)
        if len(header) != 30:
            _fail("INVALID_LOCAL_HEADER")
        (
            signature,
            _extract_version,
            local_flags,
            local_compression,
            _modification_time,
            _modification_date,
            local_crc,
            local_compressed_bytes,
            local_uncompressed_bytes,
            name_bytes,
            extra_bytes,
        ) = struct.unpack("<4s5H3L2H", header)
        if (
            signature != b"PK\x03\x04"
            or local_flags != info.flag_bits
            or local_compression != info.compress_type
            or not 1 <= name_bytes <= 255
            or extra_bytes != 0
        ):
            _fail("INVALID_LOCAL_HEADER")
        raw_name = stream.read(name_bytes)
        raw_extra = stream.read(extra_bytes)
        if len(raw_name) != name_bytes or len(raw_extra) != extra_bytes:
            _fail("INVALID_LOCAL_HEADER")
        try:
            expected_raw_name = info.filename.encode("ascii")
        except UnicodeError:
            _fail("INVALID_LOCAL_HEADER")
        if raw_name != expected_raw_name:
            _fail("INVALID_LOCAL_HEADER")
        if not (info.flag_bits & 0x8) and (
            local_crc != info.CRC
            or local_compressed_bytes != info.compress_size
            or local_uncompressed_bytes != info.file_size
        ):
            _fail("LOCAL_HEADER_DISAGREEMENT")
        compressed_remaining = info.compress_size
        digest = hashlib.sha256()
        crc = 0
        total = 0
        retain = info.filename in {
            ENVELOPE_NAME,
            MANIFEST_NAME,
            BINDING_NAME,
            "prior-build-receipt.json",
        }
        body = bytearray() if retain else None

        def consume(decoded):
            nonlocal crc, total
            if not decoded:
                return
            total += len(decoded)
            if total > info.file_size or total > MAX_MEMBER_BYTES:
                _fail("ARCHIVE_MEMBER_BYTE_CAP")
            digest.update(decoded)
            crc = binascii.crc32(decoded, crc)
            if body is not None:
                body.extend(decoded)

        if info.compress_type == zipfile.ZIP_STORED:
            if info.compress_size != info.file_size:
                _fail("ARCHIVE_MEMBER_EXTENT")
            while compressed_remaining:
                block = stream.read(min(1024 * 1024, compressed_remaining))
                if not block:
                    _fail("ARCHIVE_MEMBER_EXTENT")
                compressed_remaining -= len(block)
                consume(block)
        else:
            decoder = zlib.decompressobj(-15)
            while compressed_remaining:
                block = stream.read(min(1024 * 1024, compressed_remaining))
                if not block:
                    _fail("ARCHIVE_MEMBER_EXTENT")
                compressed_remaining -= len(block)
                pending = block
                while pending:
                    decoded = decoder.decompress(pending, 1024 * 1024)
                    consume(decoded)
                    pending = decoder.unconsumed_tail
                    if decoder.unused_data or (decoder.eof and (pending or compressed_remaining)):
                        _fail("ARCHIVE_MEMBER_EXTENT")
            consume(decoder.flush())
            if not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
                _fail("ARCHIVE_MEMBER_EXTENT")
        if total != info.file_size or (crc & 0xFFFFFFFF) != info.CRC:
            _fail("ARCHIVE_MEMBER_SIZE")

        if info.flag_bits & 0x8:
            descriptor_prefix = stream.read(4)
            if descriptor_prefix == b"PK\x07\x08":
                descriptor = stream.read(12)
            else:
                descriptor = descriptor_prefix + stream.read(8)
            if len(descriptor) != 12:
                _fail("INVALID_DATA_DESCRIPTOR")
            descriptor_crc, descriptor_compressed, descriptor_uncompressed = struct.unpack(
                "<3L", descriptor
            )
            if (
                descriptor_crc != info.CRC
                or descriptor_compressed != info.compress_size
                or descriptor_uncompressed != info.file_size
            ):
                _fail("INVALID_DATA_DESCRIPTOR")
        expected_offset = stream.tell()
        next_offset = ordered[index + 1].header_offset if index + 1 < len(ordered) else directory_offset
        if expected_offset != next_offset:
            _fail("ARCHIVE_MEMBER_EXTENT")
        actual_entries[info.filename] = {
            "name": info.filename,
            "bytes": total,
            "sha256": digest.hexdigest(),
        }
        if body is not None:
            retained_json[info.filename] = bytes(body)
    return actual_entries, retained_json


def review(path, *, expected_version, expected_source_commit, expected_archive_sha256):
    if (
        type(expected_version) is not str
        or VERSION.fullmatch(expected_version) is None
        or type(expected_source_commit) is not str
        or SOURCE_COMMIT.fullmatch(expected_source_commit) is None
        or type(expected_archive_sha256) is not str
        or SHA256.fullmatch(expected_archive_sha256) is None
    ):
        _fail("INVALID_EXPECTATION")
    path = Path(path)
    try:
        observed = path.lstat()
    except OSError:
        _fail("INVALID_ARCHIVE_FILE")
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if (
        stat.S_ISLNK(observed.st_mode)
        or bool(getattr(observed, "st_file_attributes", 0) & reparse_flag)
        or not stat.S_ISREG(observed.st_mode)
        or observed.st_nlink != 1
        or not 1 <= observed.st_size <= MAX_ARCHIVE_BYTES
    ):
        _fail("INVALID_ARCHIVE_FILE")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    retained_json = {}
    actual_entries = {}
    try:
        with os.fdopen(os.open(path, flags), "rb") as stream:
            opened = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(opened.st_mode)
                or opened.st_nlink != 1
                or not _same_path_and_open_file(observed, opened)
            ):
                _fail("INVALID_ARCHIVE_FILE")
            archive_digest = hashlib.sha256()
            archive_bytes = 0
            while True:
                block = stream.read(1024 * 1024)
                if not block:
                    break
                archive_bytes += len(block)
                if archive_bytes > MAX_ARCHIVE_BYTES:
                    _fail("ARCHIVE_BYTE_CAP")
                archive_digest.update(block)
            if archive_bytes != opened.st_size:
                _fail("ARCHIVE_CHANGED_DURING_READ")
            archive_sha256 = archive_digest.hexdigest()
            if archive_sha256 != expected_archive_sha256:
                _fail("ARCHIVE_DIGEST_DISAGREEMENT")
            expected_member_count, directory_offset = _preflight_zip(stream, archive_bytes)
            stream.seek(0)
            try:
                with zipfile.ZipFile(stream) as archive:
                    members = archive.infolist()
                    if len(members) != expected_member_count:
                        _fail("ARCHIVE_MEMBER_COUNT")
                    names = set()
                    folded_names = set()
                    total_uncompressed = 0
                    for info in members:
                        folded = info.filename.casefold()
                        unix_mode = info.external_attr >> 16
                        file_type = stat.S_IFMT(unix_mode)
                        if (
                            not _valid_name(info.filename)
                            or info.orig_filename != info.filename
                            or info.filename in names
                            or folded in folded_names
                            or info.is_dir()
                            or bool(info.flag_bits & 0x1)
                            or bool(info.flag_bits & ~0x0808)
                            or bool(info.external_attr & 0x10)
                            or info.extra != b""
                            or info.comment != b""
                            or file_type not in (0, stat.S_IFREG)
                            or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                            or not 1 <= info.file_size <= MAX_MEMBER_BYTES
                            or not 1 <= info.compress_size <= MAX_ARCHIVE_BYTES
                        ):
                            _fail("INVALID_ARCHIVE_MEMBER")
                        if (
                            info.filename in {ENVELOPE_NAME, MANIFEST_NAME, BINDING_NAME, "prior-build-receipt.json"}
                            and info.file_size > MAX_JSON_BYTES
                        ):
                            _fail("INVALID_JSON_SIZE")
                        names.add(info.filename)
                        folded_names.add(folded)
                        total_uncompressed += info.file_size
                        if total_uncompressed > MAX_TOTAL_MEMBER_BYTES:
                            _fail("ARCHIVE_MEMBER_BYTE_CAP")
                    actual_entries, retained_json = _stream_exact_members(
                        stream, members, directory_offset
                    )
            except DistributionArchiveError:
                raise
            except (
                EOFError,
                OSError,
                RuntimeError,
                ValueError,
                zipfile.BadZipFile,
                zipfile.LargeZipFile,
                zlib.error,
            ):
                _fail("INVALID_ARCHIVE")
            after = os.fstat(stream.fileno())
        final = path.lstat()
    except DistributionArchiveError:
        raise
    except (OSError, TypeError, ValueError):
        _fail("ARCHIVE_CHANGED_DURING_READ")
    if (
        not _same_file(opened, after)
        or not stat.S_ISREG(final.st_mode)
        or final.st_nlink != 1
        or bool(getattr(final, "st_file_attributes", 0) & reparse_flag)
        or not _same_file(observed, final)
        or not _same_path_and_open_file(final, after)
    ):
        _fail("ARCHIVE_CHANGED_DURING_READ")

    installer_name = f"NexusOperative-Setup-{expected_version}.exe"
    payload_names = set(CURRENT_STATIC_PAYLOADS)
    if expected_version == "0.340.534":
        payload_names.remove("prior-build-receipt.json")
    payload_names.add(installer_name)
    expected_archive_names = {ENVELOPE_NAME, MANIFEST_NAME, BINDING_NAME} | payload_names
    if set(actual_entries) != expected_archive_names:
        _fail("ARCHIVE_MEMBERSHIP")
    envelope_entries = _manifest_entries(
        _read_json(retained_json[ENVELOPE_NAME]),
        version=expected_version,
        source_commit=expected_source_commit,
        expected_names={MANIFEST_NAME, BINDING_NAME},
    )
    manifest_entries = _manifest_entries(
        _read_json(retained_json[MANIFEST_NAME]),
        version=expected_version,
        source_commit=expected_source_commit,
        expected_names=payload_names,
    )
    if any(actual_entries[name] != entry for name, entry in envelope_entries.items()):
        _fail("ENVELOPE_DIGEST_DISAGREEMENT")
    if any(actual_entries[name] != entry for name, entry in manifest_entries.items()):
        _fail("PAYLOAD_DIGEST_DISAGREEMENT")
    binding = _read_json(retained_json[BINDING_NAME])
    required_binding = {
        "mode": "VERIFIED_INSTALLER_DISTRIBUTION_BINDING",
        "passed": True,
        "version": expected_version,
        "source_commit": expected_source_commit,
        "installer_name": installer_name,
        "installer_bytes": actual_entries[installer_name]["bytes"],
        "installer_sha256": actual_entries[installer_name]["sha256"],
        "artifact_manifest_bound": True,
        "complete_artifact_manifest_bound": True,
        "native_windows_acceptance": False,
        "actual_broker_acceptance": False,
        "live_orders_enabled": False,
        "money_movement_enabled": False,
        "release_approved": False,
    }
    if expected_version != "0.340.534":
        receipt_raw = retained_json["prior-build-receipt.json"]
        receipt = _read_json(receipt_raw)
        if (
            type(receipt) is not dict
            or set(receipt) != PRIOR_RECEIPT_KEYS
            or receipt["mode"] != "NEXUS_PINNED_PRIOR_BUILD_RECEIPT"
            or receipt["prior_version"] != PRIOR_VERSION
            or receipt["prior_version"] == expected_version
            or receipt["prior_source_commit"] != PRIOR_SOURCE_COMMIT
            or receipt["prior_source_commit"] == expected_source_commit
            or type(receipt["prior_source_tree"]) is not str
            or SOURCE_COMMIT.fullmatch(receipt["prior_source_tree"]) is None
            or type(receipt["prior_installer_sha256"]) is not str
            or SHA256.fullmatch(receipt["prior_installer_sha256"]) is None
            or receipt["prior_installer_sha256"] == actual_entries[installer_name]["sha256"]
            or receipt["isolated_venv"] is not True
            or receipt["import_origin_bound"] is not True
            or receipt["current_editable_source_visible"] is not False
            or receipt["pyinstaller_interpreter_isolated"] is not True
            or receipt["tracked_source_clean_post_build"] is not True
            or type(receipt["pyinstaller_version"]) is not str
            or not receipt["pyinstaller_version"].startswith("6.")
            or not 3 <= len(receipt["pyinstaller_version"]) <= 64
            or any(character.isspace() for character in receipt["pyinstaller_version"])
            or type(receipt["dependency_lock_entries"]) is not int
            or not 1 <= receipt["dependency_lock_entries"] <= 4096
            or type(receipt["dependency_lock_sha256"]) is not str
            or SHA256.fullmatch(receipt["dependency_lock_sha256"]) is None
        ):
            _fail("PRIOR_BUILD_RECEIPT_DISAGREEMENT")
        required_binding.update({
            "prior_version": receipt["prior_version"],
            "prior_source_commit": receipt["prior_source_commit"],
            "prior_source_tree": receipt["prior_source_tree"],
            "prior_installer_sha256": receipt["prior_installer_sha256"],
            "prior_build_receipt_bytes": len(receipt_raw),
            "prior_build_receipt_sha256": hashlib.sha256(receipt_raw).hexdigest(),
            "prior_build_receipt_semantics_bound": True,
            "prior_build_receipt_manifest_bound": True,
            "prior_build_environment_isolated": True,
        })
    if type(binding) is not dict or any(
        key not in binding
        or type(binding[key]) is not type(value)
        or binding[key] != value
        for key, value in required_binding.items()
    ):
        _fail("DISTRIBUTION_BINDING_DISAGREEMENT")
    return {
        "archive_bytes": archive_bytes,
        "archive_member_count": len(actual_entries),
        "archive_sha256": archive_sha256,
        "actual_broker_acceptance": False,
        "artifact_integrity_ok": True,
        "extracted": False,
        "installer_bytes": actual_entries[installer_name]["bytes"],
        "installer_name": installer_name,
        "installer_sha256": actual_entries[installer_name]["sha256"],
        "live_orders_enabled": False,
        "member_bodies_streamed": True,
        "money_movement_enabled": False,
        "native_windows_acceptance": False,
        "release_approved": False,
        "signed": False,
        "source_commit": expected_source_commit,
        "version": expected_version,
    }


class _Parser(argparse.ArgumentParser):
    def error(self, _message):
        self.exit(2, "WINDOWS_DISTRIBUTION_ARCHIVE_USAGE_ERROR\n")


def main():
    parser = _Parser(description=__doc__)
    parser.add_argument("archive", help="Downloaded NexusOperative-Windows-Distribution ZIP")
    parser.add_argument("--expected-version", required=True, help="Exact 0.x version printed by the reviewed run")
    parser.add_argument("--expected-source-commit", required=True, help="Exact 40-character reviewed source commit")
    parser.add_argument("--expected-archive-sha256", required=True, help="Exact SHA-256 reported independently by GitHub")
    args = parser.parse_args()
    try:
        result = review(
            args.archive,
            expected_version=args.expected_version,
            expected_source_commit=args.expected_source_commit,
            expected_archive_sha256=args.expected_archive_sha256,
        )
    except (
        DistributionArchiveError,
        EOFError,
        MemoryError,
        OSError,
        RecursionError,
        RuntimeError,
        ValueError,
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        zlib.error,
    ):
        print("WINDOWS_DISTRIBUTION_ARCHIVE_REVIEW_FAILED")
        return 1
    print(json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
