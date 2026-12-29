"""Recheck GitHub Actions artifact 17412175084 without executing its binaries."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from nexus.artifact_manifest import manifest, verify


VERSION = "0.340.545"
SOURCE = "0603ce07795ddb63906aa0534fa76d13187c0c78"
ARCHIVE_SHA256 = "f3676dc39b6a05a435ac3043f4e8514ed622d709d9c203dadf68e0c31058dd1c"
EXE = "NexusOperative.exe"
SETUP = f"NexusOperative-Setup-{VERSION}.exe"
FILES = {
    EXE, SETUP, "installer-phase-review.json", "installer-result-review.json",
    "prior-build-receipt.json", "release-evidence-verification.json",
    "release-trial-evidence.json", "windows-owner-profile-probe.ps1",
    "windows-owner-profile-review.py",
}
ENVELOPE = {"artifact-manifest.json", "distribution-binding-review.json"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def audit(path):
    with path.open("rb") as stream:
        raw = stream.read(56_792_804 + 1)
    require(sha256(raw).hexdigest() == ARCHIVE_SHA256, "ARCHIVE_DIGEST_MISMATCH")
    with ZipFile(BytesIO(raw)) as archive, TemporaryDirectory() as temp:
        root = Path(temp)
        expected = FILES | ENVELOPE | {"distribution-envelope.json"}
        require(sorted(archive.namelist()) == sorted(expected), "UNEXPECTED_DISTRIBUTION_FILES")
        for name in expected:
            data = archive.read(name)
            if name in (EXE, SETUP):
                require(data.startswith(b"MZ"), "INVALID_EXECUTABLE")
            if name.endswith(".json"):
                private = rb"(?i)(?:[a-z]:\\+users\\+|/home/|/users/|-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----)"
                require(not re.search(private, data), "PRIVATE_PATH_OR_KEY_IN_REPORT")
            (root / name).write_bytes(data)
        for name, members in (("artifact-manifest.json", FILES),
                              ("distribution-envelope.json", ENVELOPE)):
            document = json.loads(archive.read(name))
            verify(document, root)
            rebuilt = manifest([root / member for member in members], VERSION, SOURCE)
            encoded = (json.dumps(rebuilt, sort_keys=True, indent=2) + "\n").encode()
            require(encoded == archive.read(name), "MANIFEST_NOT_REPRODUCIBLE")
        binding = json.loads(archive.read("distribution-binding-review.json"))
        result = json.loads(archive.read("installer-result-review.json"))
        require(binding["version"] == result["version"] == VERSION and
                binding["source_commit"] == SOURCE and binding["installer_name"] == SETUP and
                binding["installer_sha256"] == sha256(archive.read(SETUP)).hexdigest(),
                "INSTALLER_IDENTITY_MISMATCH")
        require(result["installed_executable_sha256"] == result["reinstalled_executable_sha256"]
                == sha256(archive.read(EXE)).hexdigest(), "INSTALLED_EXE_MISMATCH")
        for report in (binding, result):
            require(all(report[k] is False for k in (
                "release_approved", "live_orders_enabled", "money_movement_enabled")),
                "UNEXPECTED_AUTHORITY")


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
    print("Verified 0.340.545 ZIP, 12 allowed files, two reproducible manifests and installer/EXE bindings.")
