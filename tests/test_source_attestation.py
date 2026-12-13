import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "source_attestation.py"


def _git(repository, *arguments):
    return subprocess.run(
        ["git", *arguments],
        cwd=repository,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _repository(tmp_path):
    repository = tmp_path / "source"
    repository.mkdir()
    _git(repository, "init")
    _git(repository, "config", "user.email", "test@example.invalid")
    _git(repository, "config", "user.name", "Nexus Test")
    (repository / "tracked.txt").write_text("reviewed\n", encoding="utf-8")
    _git(repository, "add", "tracked.txt")
    _git(repository, "commit", "-m", "reviewed source")
    return repository, _git(repository, "rev-parse", "HEAD")


def _attest(repository, expected_commit, phase="pre-package", workflow_sha=None):
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--repository",
            str(repository),
            "--expected-commit",
            expected_commit,
            "--workflow-ref",
            "S4-cyber/Nexus-Operative/.github/workflows/windows-release.yml@refs/heads/review",
            "--workflow-sha",
            workflow_sha or expected_commit,
            "--phase",
            phase,
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def test_source_attestation_reports_clean_exact_head_and_tree(tmp_path):
    repository, expected_commit = _repository(tmp_path)

    completed = _attest(repository, expected_commit)

    assert completed.returncode == 0, completed.stderr
    receipt = json.loads(completed.stdout)
    assert receipt == {
        "mode": "NEXUS_CLEAN_SOURCE_ATTESTATION",
        "passed": True,
        "phase": "pre-package",
        "source_commit": expected_commit,
        "source_tree": _git(repository, "rev-parse", "HEAD^{tree}"),
        "tracked_source_clean": True,
        "workflow_ref": "S4-cyber/Nexus-Operative/.github/workflows/windows-release.yml@refs/heads/review",
        "workflow_sha": expected_commit,
    }


def test_source_attestation_rejects_unstaged_tracked_change(tmp_path):
    repository, expected_commit = _repository(tmp_path)
    (repository / "tracked.txt").write_text("changed\n", encoding="utf-8")

    completed = _attest(repository, expected_commit)

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.strip() == "source attestation failed: tracked source is not clean"


def test_source_attestation_rejects_staged_tracked_change(tmp_path):
    repository, expected_commit = _repository(tmp_path)
    (repository / "tracked.txt").write_text("changed\n", encoding="utf-8")
    _git(repository, "add", "tracked.txt")

    completed = _attest(repository, expected_commit)

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.strip() == "source attestation failed: tracked source is not clean"


def test_source_attestation_rejects_wrong_head(tmp_path):
    repository, _ = _repository(tmp_path)

    completed = _attest(repository, "a" * 40)

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.strip() == "source attestation failed: checked-out source commit mismatch"


def test_source_attestation_rejects_workflow_from_different_commit(tmp_path):
    repository, expected_commit = _repository(tmp_path)

    completed = _attest(repository, expected_commit, workflow_sha="b" * 40)

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.strip() == "source attestation failed: workflow commit mismatch"


@pytest.mark.parametrize(
    "workflow_ref",
    (
        "S4-cyber/Nexus-Operative/.github/workflows/public-repo-security.yml@refs/heads/review",
        "fork/Nexus-Operative/.github/workflows/windows-release.yml@refs/heads/review",
        "S4-cyber/Nexus-Operative/.github/workflows/windows-release.yml@refs/tags/review",
        "S4-cyber/Nexus-Operative/.github/workflows/windows-release.yml@refs/heads/review..shadow",
    ),
)
def test_source_attestation_rejects_untrusted_workflow_identity(
        tmp_path, workflow_ref):
    repository, expected_commit = _repository(tmp_path)

    completed = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--repository",
            str(repository),
            "--expected-commit",
            expected_commit,
            "--workflow-ref",
            workflow_ref,
            "--workflow-sha",
            expected_commit,
            "--phase",
            "pre-package",
        ],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.strip() == (
        "source attestation failed: invalid workflow reference")


@pytest.mark.parametrize("index_flag", ("--assume-unchanged", "--skip-worktree"))
def test_source_attestation_rejects_hidden_tracked_change(tmp_path, index_flag):
    repository, expected_commit = _repository(tmp_path)
    _git(repository, "update-index", index_flag, "tracked.txt")
    (repository / "tracked.txt").write_text("hidden change\n", encoding="utf-8")
    assert _git(repository, "status", "--porcelain=v1", "--untracked-files=no") == ""

    completed = _attest(repository, expected_commit)

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.strip() == (
        "source attestation failed: tracked index flags are not allowed")
