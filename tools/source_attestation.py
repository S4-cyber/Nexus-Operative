"""Fail closed when release tooling is not running from one clean Git tree."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


COMMIT = re.compile(r"[0-9a-f]{40}")
PHASES = frozenset(("pre-package", "pre-distribution", "pre-upload"))
WORKFLOW_REF_PREFIX = (
    "S4-cyber/Nexus-Operative/.github/workflows/"
    "windows-release.yml@refs/heads/"
)
WORKFLOW_BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,254}")
BASE_UNTRACKED_OUTPUTS = (".upgrade-source/", ".pytest_cache/")
POST_PACKAGE_UNTRACKED_OUTPUTS = ("build/", "dist/", "release/")


class SourceAttestationError(ValueError):
    pass


def _trusted_repository(repository: Path, git_directory: Path,
                        index_file: Path) -> tuple[Path, Path, Path]:
    try:
        repository_root = repository.resolve(strict=True)
    except OSError:
        raise SourceAttestationError("invalid source repository") from None
    if not repository_root.is_dir():
        raise SourceAttestationError("invalid source repository")
    expected_git_directory = repository_root / ".git"
    expected_index_file = expected_git_directory / "index"
    try:
        supplied_git_directory = git_directory.resolve(strict=True)
        supplied_index_file = index_file.resolve(strict=True)
        resolved_git_directory = expected_git_directory.resolve(strict=True)
        resolved_index_file = expected_index_file.resolve(strict=True)
    except OSError:
        raise SourceAttestationError("invalid source repository") from None
    if (expected_git_directory.is_symlink() or
            expected_index_file.is_symlink() or
            supplied_git_directory != resolved_git_directory or
            supplied_index_file != resolved_index_file or
            not resolved_git_directory.is_dir() or
            not resolved_index_file.is_file()):
        raise SourceAttestationError("invalid source repository")
    return repository_root, resolved_git_directory, resolved_index_file


def _trusted_git(repository: Path, executable: Path) -> Path:
    if not executable.is_absolute():
        raise SourceAttestationError("invalid git executable")
    try:
        resolved = executable.resolve(strict=True)
        repository_root = repository.resolve(strict=True)
    except OSError:
        raise SourceAttestationError("invalid git executable") from None
    if not resolved.is_file():
        raise SourceAttestationError("invalid git executable")
    try:
        resolved.relative_to(repository_root)
    except ValueError:
        return resolved
    raise SourceAttestationError("invalid git executable")


def _git_environment(index_file: Path) -> dict[str, str]:
    environment = {
        key: value for key, value in os.environ.items()
        if not key.upper().startswith("GIT_")
    }
    environment.update({
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_INDEX_FILE": str(index_file),
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_OPTIONAL_LOCKS": "0",
    })
    return environment


def _platform_autocrlf(host_name: str | None = None) -> str:
    """Match Git's native checkout conversion without trusting host config."""
    return "true" if (host_name or os.name) == "nt" else "false"


def _git_command(git_executable: Path, repository: Path,
                 git_directory: Path, *arguments: str) -> list[str]:
    return [
        str(git_executable),
        "--no-replace-objects",
        f"--git-dir={git_directory}",
        f"--work-tree={repository}",
        "-c", f"core.worktree={repository}",
        "-c", "core.bare=false",
        "-c", f"core.autocrlf={_platform_autocrlf()}",
        "-c", "core.fsmonitor=false",
        "-c", "core.untrackedCache=false",
        *arguments,
    ]


def _git(git_executable: Path, repository: Path, git_directory: Path,
         index_file: Path, *arguments: str) -> str:
    completed = subprocess.run(
        _git_command(
            git_executable, repository, git_directory, *arguments),
        check=False,
        capture_output=True,
        text=True,
        cwd=repository,
        env=_git_environment(index_file),
    )
    if completed.returncode != 0:
        raise SourceAttestationError("git source inspection failed")
    return completed.stdout.strip()


def _git_clean(git_executable: Path, repository: Path, git_directory: Path,
               index_file: Path,
               *arguments: str) -> bool:
    completed = subprocess.run(
        _git_command(
            git_executable, repository, git_directory, *arguments),
        check=False,
        capture_output=True,
        text=True,
        cwd=repository,
        env=_git_environment(index_file),
    )
    if completed.returncode not in (0, 1):
        raise SourceAttestationError("git source inspection failed")
    return completed.returncode == 0


def _git_paths(git_executable: Path, repository: Path, git_directory: Path,
               index_file: Path,
               *arguments: str) -> tuple[str, ...]:
    completed = subprocess.run(
        _git_command(
            git_executable, repository, git_directory, *arguments),
        check=False,
        capture_output=True,
        cwd=repository,
        env=_git_environment(index_file),
    )
    if completed.returncode != 0:
        raise SourceAttestationError("git source inspection failed")
    try:
        return tuple(
            path.decode("utf-8")
            for path in completed.stdout.split(b"\0")
            if path
        )
    except UnicodeDecodeError:
        raise SourceAttestationError("git source inspection failed") from None


def _untracked_output_allowed(path: str, phase: str) -> bool:
    prefixes = BASE_UNTRACKED_OUTPUTS
    if phase != "pre-package":
        prefixes += POST_PACKAGE_UNTRACKED_OUTPUTS
    return (
        any(path == prefix or path.startswith(prefix) for prefix in prefixes)
        or (phase != "pre-package" and path == "NexusOperative.spec")
    )


def attest(
    repository: Path,
    *,
    git_executable: Path,
    git_directory: Path,
    git_index_file: Path,
    expected_commit: str,
    expected_tree: str,
    workflow_ref: str,
    workflow_sha: str,
    phase: str,
) -> dict[str, object]:
    repository, git_directory, index_file = _trusted_repository(
        repository, git_directory, git_index_file)
    git_executable = _trusted_git(repository, git_executable)
    if COMMIT.fullmatch(expected_commit) is None:
        raise SourceAttestationError("invalid expected source commit")
    if COMMIT.fullmatch(expected_tree) is None:
        raise SourceAttestationError("invalid expected source tree")
    if COMMIT.fullmatch(workflow_sha) is None:
        raise SourceAttestationError("invalid workflow commit")
    if workflow_sha != expected_commit:
        raise SourceAttestationError("workflow commit mismatch")
    workflow_branch = (
        workflow_ref.removeprefix(WORKFLOW_REF_PREFIX)
        if workflow_ref.startswith(WORKFLOW_REF_PREFIX)
        else ""
    )
    if (WORKFLOW_BRANCH.fullmatch(workflow_branch) is None or
            ".." in workflow_branch or "//" in workflow_branch or
            workflow_branch.endswith(("/", ".", ".lock")) or
            not _git_clean(git_executable, repository, git_directory,
                           index_file, "check-ref-format",
                           f"refs/heads/{workflow_branch}")):
        raise SourceAttestationError("invalid workflow reference")
    if phase not in PHASES:
        raise SourceAttestationError("invalid attestation phase")
    if _git(
            git_executable, repository, git_directory, index_file,
            "for-each-ref", "--format=%(refname)", "refs/replace"):
        raise SourceAttestationError("git replacement refs are not allowed")

    actual_commit = _git(
        git_executable, repository, git_directory, index_file,
        "rev-parse", "--verify", "HEAD^{commit}")
    if actual_commit != expected_commit:
        raise SourceAttestationError("checked-out source commit mismatch")
    source_tree = _git(
        git_executable, repository, git_directory, index_file,
        "rev-parse", "--verify", "HEAD^{tree}")
    if COMMIT.fullmatch(source_tree) is None:
        raise SourceAttestationError("invalid source tree identity")
    if source_tree != expected_tree:
        raise SourceAttestationError("source tree mismatch")
    index_entries = _git(
        git_executable, repository, git_directory, index_file,
        "ls-files", "-v", "--").splitlines()
    if any(len(entry) < 3 or entry[:2] != "H " for entry in index_entries):
        raise SourceAttestationError("tracked index flags are not allowed")
    untracked = _git_paths(
        git_executable, repository, git_directory, index_file, "ls-files",
        "--others", "--directory", "--no-empty-directory", "-z", "--")
    if any(not _untracked_output_allowed(path, phase) for path in untracked):
        raise SourceAttestationError("untracked release input is not allowed")
    worktree_clean = _git_clean(
        git_executable, repository, git_directory, index_file, "diff-files",
        "--quiet", "--no-ext-diff", "--ignore-submodules=none", "--")
    index_clean = _git_clean(
        git_executable, repository, git_directory, index_file, "diff-index",
        "--cached", "--quiet", "--no-ext-diff", "HEAD", "--")
    if (not worktree_clean or not index_clean or
            _git(git_executable, repository, git_directory, index_file,
                 "status", "--porcelain=v1", "--untracked-files=no")):
        raise SourceAttestationError("tracked source is not clean")

    return {
        "mode": "NEXUS_CLEAN_SOURCE_ATTESTATION",
        "passed": True,
        "phase": phase,
        "source_commit": actual_commit,
        "source_tree": source_tree,
        "tracked_source_clean": True,
        "workflow_ref": workflow_ref,
        "workflow_sha": workflow_sha,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repository", type=Path, default=Path.cwd())
    parser.add_argument("--git-executable", type=Path, required=True)
    parser.add_argument("--git-directory", type=Path, required=True)
    parser.add_argument("--git-index-file", type=Path, required=True)
    parser.add_argument("--expected-commit", required=True)
    parser.add_argument("--expected-tree", required=True)
    parser.add_argument("--workflow-ref", required=True)
    parser.add_argument("--workflow-sha", required=True)
    parser.add_argument("--phase", required=True)
    arguments = parser.parse_args(argv)
    try:
        receipt = attest(
            arguments.repository,
            git_executable=arguments.git_executable,
            git_directory=arguments.git_directory,
            git_index_file=arguments.git_index_file,
            expected_commit=arguments.expected_commit,
            expected_tree=arguments.expected_tree,
            workflow_ref=arguments.workflow_ref,
            workflow_sha=arguments.workflow_sha,
            phase=arguments.phase,
        )
    except SourceAttestationError as error:
        print(f"source attestation failed: {error}", file=sys.stderr)
        return 2
    print(json.dumps(receipt, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
