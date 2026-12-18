"""Fail fast on missing source assets and regressions in the prior EXE recipe."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check(root: Path, workflow: str) -> None:
    for relative in ("pyproject.toml", "dashboard/portal_preview.html", "portable/desktop.py",
                     "installer/NexusOperative.iss", "tools/windows_installer_smoke.ps1"):
        item = root / relative
        if item.is_symlink() or not item.is_file() or not item.stat().st_size:
            raise ValueError(f"Missing packaging input {relative}")
    # The historical build uses --specpath outside the checkout. A relative
    # --add-data source silently resolves against that temporary directory.
    prior = workflow.partition("      - name: Build pinned prior-version upgrade installer\n")[2]
    prior = prior.split("\n      - name:", 1)[0]
    commands = [line.strip() for line in prior.splitlines()
                if line.strip().startswith("& $priorPython -I -m PyInstaller ")]
    if (len(commands) != 1 or '--add-data "$priorDashboard;dashboard"' not in commands[0]
            or commands[0].count("--add-data") != 1
            or "$priorSourceRoot = (Resolve-Path -LiteralPath '.upgrade-source').Path" not in prior
            or "$priorDashboard = Join-Path $priorSourceRoot 'dashboard'" not in prior
            or "Test-Path -LiteralPath $priorDashboard -PathType Container" not in prior):
        raise ValueError("Check pinned prior dashboard path before starting regression")


if __name__ == "__main__":
    check(ROOT, (ROOT / ".github/workflows/windows-release.yml").read_text(encoding="utf-8"))
    print("Packaging preflight passed. Native build and install checks remain required.")
