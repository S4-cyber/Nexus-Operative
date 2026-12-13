import json
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "source_attestation.py"
GIT = shutil.which("git")
assert GIT is not None

SPEC = importlib.util.spec_from_file_location("source_attestation", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
SOURCE_ATTESTATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SOURCE_ATTESTATION)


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


def _attest(repository, expected_commit, phase="pre-package", workflow_sha=None,
            environment=None, expected_tree=None):
    return subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            str(SCRIPT),
            "--repository",
            str(repository),
            "--git-executable",
            GIT,
            "--git-directory",
            str(repository / ".git"),
            "--git-index-file",
            str(repository / ".git" / "index"),
            "--expected-commit",
            expected_commit,
            "--expected-tree",
            expected_tree or _git(
                repository, "--no-replace-objects", "rev-parse", "HEAD^{tree}"),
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
        env=environment,
    )


@pytest.mark.parametrize(
    ("host_name", "expected"),
    (("nt", "true"), ("posix", "false")),
)
def test_source_attestation_pins_platform_checkout_line_endings(
        host_name, expected):
    assert SOURCE_ATTESTATION._platform_autocrlf(host_name) == expected


def test_source_attestation_applies_platform_checkout_line_endings(tmp_path):
    command = SOURCE_ATTESTATION._git_command(
        Path(GIT), tmp_path, tmp_path / ".git", "status")

    assert (
        "-c",
        f"core.autocrlf={SOURCE_ATTESTATION._platform_autocrlf()}",
    ) in tuple(zip(command, command[1:]))


def test_source_attestation_accepts_native_windows_crlf_checkout(
        tmp_path, monkeypatch):
    repository = tmp_path / "windows-source"
    repository.mkdir()
    _git(repository, "init")
    _git(repository, "config", "user.email", "test@example.invalid")
    _git(repository, "config", "user.name", "Nexus Test")
    _git(repository, "config", "core.autocrlf", "true")
    tracked = repository / "tracked.txt"
    tracked.write_bytes(b"reviewed\r\n")
    _git(repository, "add", "tracked.txt")
    _git(repository, "commit", "-m", "native Windows checkout")
    expected_commit = _git(repository, "rev-parse", "HEAD")
    expected_tree = _git(repository, "rev-parse", "HEAD^{tree}")
    _git(repository, "config", "core.autocrlf", "false")
    assert tracked.read_bytes() == b"reviewed\r\n"
    assert subprocess.run(
        [GIT, "show", "HEAD:tracked.txt"],
        cwd=repository,
        check=True,
        capture_output=True,
    ).stdout == b"reviewed\n"
    monkeypatch.setattr(
        SOURCE_ATTESTATION, "_platform_autocrlf", lambda host_name=None: "true")

    receipt = SOURCE_ATTESTATION.attest(
        repository,
        git_executable=Path(GIT).resolve(),
        git_directory=repository / ".git",
        git_index_file=repository / ".git" / "index",
        expected_commit=expected_commit,
        expected_tree=expected_tree,
        workflow_ref=(
            "S4-cyber/Nexus-Operative/.github/workflows/"
            "windows-release.yml@refs/heads/review"
        ),
        workflow_sha=expected_commit,
        phase="pre-package",
    )

    assert receipt["tracked_source_clean"] is True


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


def test_source_attestation_rejects_wrong_pretest_tree(tmp_path):
    repository, expected_commit = _repository(tmp_path)

    completed = _attest(
        repository, expected_commit, expected_tree="a" * 40)

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.strip() == (
        "source attestation failed: source tree mismatch")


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
            "-I",
            "-S",
            str(SCRIPT),
            "--repository",
            str(repository),
            "--git-executable",
            GIT,
            "--git-directory",
            str(repository / ".git"),
            "--git-index-file",
            str(repository / ".git" / "index"),
            "--expected-commit",
            expected_commit,
            "--expected-tree",
            _git(repository, "--no-replace-objects", "rev-parse", "HEAD^{tree}"),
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


@pytest.mark.parametrize(
    "workflow_ref",
    (
        "S4-cyber/Nexus-Operative/.github/workflows/windows-release.yml@refs/heads/review/.shadow",
        "S4-cyber/Nexus-Operative/.github/workflows/windows-release.yml@refs/heads/review/release.lock/next",
    ),
)
def test_source_attestation_rejects_git_invalid_branch_components(
        tmp_path, workflow_ref):
    repository, expected_commit = _repository(tmp_path)

    completed = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            str(SCRIPT),
            "--repository",
            str(repository),
            "--git-executable",
            GIT,
            "--git-directory",
            str(repository / ".git"),
            "--git-index-file",
            str(repository / ".git" / "index"),
            "--expected-commit",
            expected_commit,
            "--expected-tree",
            _git(repository, "--no-replace-objects", "rev-parse", "HEAD^{tree}"),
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


@pytest.mark.parametrize(
    "relative_path",
    (
        "nexus/injected.py",
        "nexus/__pycache__/injected.pyc",
        "dashboard/injected.js",
        "portable/injected.py",
        "sitecustomize.py",
    ),
)
def test_source_attestation_rejects_untracked_release_input(
        tmp_path, relative_path):
    repository, expected_commit = _repository(tmp_path)
    injected = repository / relative_path
    injected.parent.mkdir(parents=True, exist_ok=True)
    injected.write_bytes(b"unreviewed release input\n")

    completed = _attest(repository, expected_commit)

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.strip() == (
        "source attestation failed: untracked release input is not allowed")


@pytest.mark.parametrize("phase", ("pre-package", "pre-distribution", "pre-upload"))
def test_source_attestation_allows_only_phase_scoped_generated_outputs(
        tmp_path, phase):
    repository, expected_commit = _repository(tmp_path)
    allowed = [
        ".upgrade-source/prior.txt",
        ".pytest_cache/CACHEDIR.TAG",
    ]
    if phase != "pre-package":
        allowed.extend((
            "build/generated.bin",
            "dist/NexusOperative.exe",
            "release/generated.json",
            "NexusOperative.spec",
        ))
    for relative_path in allowed:
        generated = repository / relative_path
        generated.parent.mkdir(parents=True, exist_ok=True)
        generated.write_bytes(b"generated\n")

    completed = _attest(repository, expected_commit, phase=phase)

    assert completed.returncode == 0, completed.stderr


def test_source_attestation_rejects_build_output_before_packaging(tmp_path):
    repository, expected_commit = _repository(tmp_path)
    generated = repository / "dist" / "NexusOperative.exe"
    generated.parent.mkdir()
    generated.write_bytes(b"pre-existing\n")

    completed = _attest(repository, expected_commit, phase="pre-package")

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.strip() == (
        "source attestation failed: untracked release input is not allowed")


def test_source_attestation_rejects_unrecognized_phase(tmp_path):
    repository, expected_commit = _repository(tmp_path)

    completed = _attest(repository, expected_commit, phase="post-signing")

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.strip() == (
        "source attestation failed: invalid attestation phase")


def test_isolated_attestor_rejects_script_directory_import_shadow(tmp_path):
    repository, _ = _repository(tmp_path)
    tools = repository / "tools"
    tools.mkdir()
    copied_script = tools / "source_attestation.py"
    copied_script.write_bytes(SCRIPT.read_bytes())
    _git(repository, "add", "tools/source_attestation.py")
    _git(repository, "commit", "-m", "reviewed attestor")
    expected_commit = _git(repository, "rev-parse", "HEAD")
    (tools / "subprocess.py").write_text(
        "raise SystemExit(0)\n", encoding="utf-8")
    arguments = [
        str(copied_script),
        "--repository",
        str(repository),
        "--git-executable",
        GIT,
        "--git-directory",
        str(repository / ".git"),
        "--git-index-file",
        str(repository / ".git" / "index"),
        "--expected-commit",
        expected_commit,
        "--expected-tree",
        _git(repository, "--no-replace-objects", "rev-parse", "HEAD^{tree}"),
        "--workflow-ref",
        "S4-cyber/Nexus-Operative/.github/workflows/windows-release.yml@refs/heads/review",
        "--workflow-sha",
        expected_commit,
        "--phase",
        "pre-package",
    ]

    unsafe = subprocess.run(
        [sys.executable, *arguments],
        cwd=repository,
        check=False,
        capture_output=True,
        text=True,
    )
    isolated = subprocess.run(
        [sys.executable, "-I", "-S", *arguments],
        cwd=repository,
        check=False,
        capture_output=True,
        text=True,
    )

    assert unsafe.returncode == 0
    assert isolated.returncode == 2
    assert isolated.stdout == ""
    assert isolated.stderr.strip() == (
        "source attestation failed: untracked release input is not allowed")


def test_source_attestation_uses_explicit_git_outside_checkout(tmp_path):
    repository, expected_commit = _repository(tmp_path)
    (repository / "git.exe").write_bytes(b"untrusted executable\n")

    completed = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            str(SCRIPT),
            "--repository",
            str(repository),
            "--git-executable",
            GIT,
            "--git-directory",
            str(repository / ".git"),
            "--git-index-file",
            str(repository / ".git" / "index"),
            "--expected-commit",
            expected_commit,
            "--expected-tree",
            _git(repository, "--no-replace-objects", "rev-parse", "HEAD^{tree}"),
            "--workflow-ref",
            "S4-cyber/Nexus-Operative/.github/workflows/windows-release.yml@refs/heads/review",
            "--workflow-sha",
            expected_commit,
            "--phase",
            "pre-package",
        ],
        cwd=repository,
        check=False,
        capture_output=True,
        text=True,
    )

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.strip() == (
        "source attestation failed: untracked release input is not allowed")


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


@pytest.mark.parametrize("redirect", ("local-config", "environment"))
def test_source_attestation_binds_the_inspected_worktree(tmp_path, redirect):
    repository, expected_commit = _repository(tmp_path)
    clean_mirror = tmp_path / "clean-mirror"
    clean_mirror.mkdir()
    shutil.copy2(repository / "tracked.txt", clean_mirror / "tracked.txt")
    environment = None
    if redirect == "local-config":
        _git(repository, "config", "core.worktree", str(clean_mirror))
        _git(repository, "status", "--porcelain=v1", "--untracked-files=no")
    else:
        environment = os.environ.copy()
        environment["GIT_WORK_TREE"] = str(clean_mirror)
        subprocess.run(
            [GIT, "status", "--porcelain=v1", "--untracked-files=no"],
            cwd=repository,
            env=environment,
            check=True,
            capture_output=True,
            text=True,
        )
    injected = repository / "nexus" / "injected.py"
    injected.parent.mkdir()
    injected.write_text("UNREVIEWED = True\n", encoding="utf-8")

    completed = _attest(
        repository,
        expected_commit,
        environment=environment,
    )

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.strip() == (
        "source attestation failed: untracked release input is not allowed")


def test_source_attestation_rejects_git_replacement_tree(tmp_path):
    repository, expected_commit = _repository(tmp_path)
    expected_tree = _git(repository, "rev-parse", "HEAD^{tree}")
    injected = repository / "nexus" / "injected.py"
    injected.parent.mkdir()
    injected.write_text("UNREVIEWED = True\n", encoding="utf-8")
    _git(repository, "add", "nexus/injected.py")
    replacement_tree = _git(repository, "write-tree")
    replacement_commit = subprocess.run(
        [GIT, "commit-tree", replacement_tree],
        cwd=repository,
        input="replacement tree\n",
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    _git(repository, "replace", expected_commit, replacement_commit)

    completed = _attest(
        repository, expected_commit, expected_tree=expected_tree)

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.strip() == (
        "source attestation failed: git replacement refs are not allowed")
