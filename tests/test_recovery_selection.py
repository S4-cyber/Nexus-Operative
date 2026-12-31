"""An intact but different snapshot must never satisfy an earlier selection."""
import hashlib
import json
import os
import subprocess
import sys

import pytest

from nexus import recovery_bundle as bundle


def make_backup(root, text="saved settings"):
    source = root / "original"
    source.mkdir(parents=True)
    (source / "settings.txt").write_text(text)
    dest = root / "backup"
    result = bundle.backup(source, dest, application_closed=True)
    return dest, result


def test_swapped_valid_backup_is_refused_even_without_explicit_pin(tmp_path, monkeypatch):
    first, _ = make_backup(tmp_path / "a")
    other, _ = make_backup(tmp_path / "b", "different settings")
    original = bundle.verify

    def switch_after_check(path, **options):
        verified = original(path, **options)
        if path == first and other.exists():
            first.rename(tmp_path / "keep")
            other.rename(first)
        return verified

    monkeypatch.setattr(bundle, "verify", switch_after_check)
    target = tmp_path / "destination"
    with pytest.raises(ValueError, match="CHANGED|MISMATCH|DISAGREEMENT"):
        bundle.restore(first, target, application_closed=True)
    assert not target.exists()
    assert not list(tmp_path.glob("nexus-recovery-*"))


def test_restored_copy_is_bound_to_a_separate_pin_and_checked_before_use(tmp_path):
    source, receipt = make_backup(tmp_path / "original")
    other, _ = make_backup(tmp_path / "other", "other settings")
    pin = hashlib.sha256((source / bundle.MANIFEST).read_bytes()).hexdigest()
    assert pin == receipt["manifest_sha256"]
    target = tmp_path / "restored"
    options = dict(application_closed=True, expected_manifest_sha256=pin)
    with pytest.raises(ValueError, match="MISMATCH"):
        bundle.restore(other, target, **options)
    assert not target.exists()
    result = bundle.restore(source, target, **options)
    assert result["backup_manifest_sha256"] == pin
    assert result["automatic_resume"] is False
    with pytest.raises(ValueError):
        bundle.verify_restored_state(source, target, application_closed=True)
    with pytest.raises(ValueError):
        bundle.verify_restored_state(source, source, **options)
    with pytest.raises(ValueError):
        bundle.verify_restored_state(source, target, expected_manifest_sha256=pin)
    checked = bundle.verify_restored_state(source, target, **options)
    assert checked["exact_restored_state_verified"] is True
    assert checked["verified_restored_files"] == 1
    assert checked["automatic_resume"] is False
    for name in ("extra", bundle.MANIFEST, "settings.txt"):
        path = target / name
        path.write_text("altered")
        with pytest.raises(ValueError):
            bundle.verify_restored_state(source, target, **options)
        assert path.read_text() == "altered"
        path.unlink()


def test_manifest_drift_during_database_check_is_detected(tmp_path, monkeypatch):
    snapshot, _ = make_backup(tmp_path)
    manifest = snapshot / bundle.MANIFEST
    monkeypatch.setattr(bundle, "check_sqlite", lambda *_: manifest.write_bytes(b"{}"))
    with pytest.raises(ValueError, match="CHANGED|MISMATCH"):
        bundle.verify(snapshot)


@pytest.mark.parametrize("change", ["duplicate", "extra", "bool_size", "no_confirmation", "large"])
def test_ambiguous_manifest_is_rejected(tmp_path, change):
    snapshot, _ = make_backup(tmp_path, "x")
    manifest = snapshot / bundle.MANIFEST
    doc = json.loads(manifest.read_bytes())
    if change == "duplicate":
        manifest.write_text('{"files": [],' + json.dumps(doc)[1:])
    elif change == "large":
        manifest.write_bytes(json.dumps(doc).encode() + b" " * (4 * 1024**2))
    else:
        if change == "extra":
            doc["approved"] = True
        elif change == "bool_size":
            doc["files"][0]["bytes"] = True
        else:
            doc["application_closed_confirmation"] = False
        manifest.write_text(json.dumps(doc))
    with pytest.raises(ValueError):
        bundle.verify(snapshot)


def test_unreadable_subtree_is_not_silently_omitted(tmp_path, monkeypatch):
    source = tmp_path / "source"
    sub = source / "closed"
    sub.mkdir(parents=True)
    (source / "file").write_text("retained")
    (sub / "other").write_text("not optional")
    scan = os.scandir

    def blocked(path):
        if path == sub or path == str(sub):
            raise PermissionError("unavailable subtree")
        return scan(path)

    monkeypatch.setattr(os, "scandir", blocked)
    with pytest.raises((OSError, ValueError)):
        bundle.backup(source, tmp_path / "backup", application_closed=True)
    assert not (tmp_path / "backup").exists()


def test_cli_round_trip_rejects_a_different_pin(tmp_path):
    backup, receipt = make_backup(tmp_path)
    target = tmp_path / "restored"
    pin = receipt["manifest_sha256"]
    cli = [sys.executable, "-m", "nexus.recovery_bundle"]
    for action, dirs in (("verify", []), ("restore", [str(target)]),
                         ("verify-restored", [str(target)])):
        args = [*cli, action, str(backup), *dirs]
        if dirs:
            args.append("--confirm-application-closed")
        wrong = subprocess.run([*args, "--expected-manifest-sha256", "0"*64],
                               capture_output=True, text=True)
        assert wrong.returncode == 1 and "MISMATCH" in wrong.stderr
        ok = subprocess.run([*args, "--expected-manifest-sha256", pin],
                            capture_output=True, text=True, check=True)
        assert json.loads(ok.stdout)["verified"] is True


def test_final_source_recheck_catches_change_during_destination_validation(tmp_path, monkeypatch):
    snapshot, receipt = make_backup(tmp_path)
    target = tmp_path / "restored"
    options = dict(application_closed=True, expected_manifest_sha256=receipt["manifest_sha256"])
    bundle.restore(snapshot, target, **options)
    check = bundle.check_sqlite

    def mutate(root, files):
        check(root, files)
        if root == target:
            (snapshot / "settings.txt").write_text("different bytes")

    monkeypatch.setattr(bundle, "check_sqlite", mutate)
    with pytest.raises(ValueError, match="DISAGREEMENT"):
        bundle.verify_restored_state(snapshot, target, **options)
    assert (target / "settings.txt").read_text() == "saved settings"


def test_legacy_windows_manifest_selects_its_original_crlf_bytes(tmp_path):
    snapshot, _ = make_backup(tmp_path)
    manifest = snapshot / bundle.MANIFEST
    raw = manifest.read_bytes().replace(b"\n", b"\r\n")
    manifest.write_bytes(raw)
    expected = hashlib.sha256(raw).hexdigest()
    target = tmp_path / "restored"
    result = bundle.restore(snapshot, target, application_closed=True, expected_manifest_sha256=expected)
    assert result["backup_manifest_sha256"] == expected
    assert manifest.read_bytes() == raw
