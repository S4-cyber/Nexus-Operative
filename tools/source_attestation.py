"""Fail closed when release tooling is not running from one clean Git tree."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys


COMMIT = re.compile(r"[0-9a-f]{40}")
PHASE = re.compile(r"[a-z][a-z0-9-]{0,63}")
WORKFLOW_REF_PREFIX = (
    "S4-cyber/Nexus-Operative/.github/workflows/"
    "windows-release.yml@refs/heads/"
)
WORKFLOW_BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,254}")


class SourceAttestationError(ValueError):
    pass


def _git(repository: Path, *arguments: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise SourceAttestationError("git source inspection failed")
    return completed.stdout.strip()


def _git_clean(repository: Path, *arguments: str) -> bool:
    completed = subprocess.run(
        ["git", "-C", str(repository), *arguments],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode not in (0, 1):
        raise SourceAttestationError("git source inspection failed")
    return completed.returncode == 0


def attest(
    repository: Path,
    *,
    expected_commit: str,
    workflow_ref: str,
    workflow_sha: str,
    phase: str,
) -> dict[str, object]:
    if COMMIT.fullmatch(expected_commit) is None:
        raise SourceAttestationError("invalid expected source commit")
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
            workflow_branch.endswith(("/", ".", ".lock"))):
        raise SourceAttestationError("invalid workflow reference")
    if PHASE.fullmatch(phase) is None:
        raise SourceAttestationError("invalid attestation phase")

    actual_commit = _git(repository, "rev-parse", "--verify", "HEAD^{commit}")
    if actual_commit != expected_commit:
        raise SourceAttestationError("checked-out source commit mismatch")
    source_tree = _git(repository, "rev-parse", "--verify", "HEAD^{tree}")
    if COMMIT.fullmatch(source_tree) is None:
        raise SourceAttestationError("invalid source tree identity")
    index_entries = _git(repository, "ls-files", "-v", "--").splitlines()
    if any(len(entry) < 3 or entry[:2] != "H " for entry in index_entries):
        raise SourceAttestationError("tracked index flags are not allowed")
    worktree_clean = _git_clean(
        repository, "diff-files", "--quiet", "--ignore-submodules=none", "--")
    index_clean = _git_clean(
        repository, "diff-index", "--cached", "--quiet", "HEAD", "--")
    if (not worktree_clean or not index_clean or
            _git(repository, "status", "--porcelain=v1", "--untracked-files=no")):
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
    parser.add_argument("--expected-commit", required=True)
    parser.add_argument("--workflow-ref", required=True)
    parser.add_argument("--workflow-sha", required=True)
    parser.add_argument("--phase", required=True)
    arguments = parser.parse_args(argv)
    try:
        receipt = attest(
            arguments.repository,
            expected_commit=arguments.expected_commit,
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
