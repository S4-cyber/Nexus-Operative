"""Pre-1.0 development release consistency and safety contract."""
import re
import tomllib
from pathlib import Path
from nexus.app import app, status
from nexus import release_roadmap

ROOT=Path(__file__).resolve().parents[1]

def test_release_versions_match_and_remain_prerelease():
    package=tomllib.loads((ROOT/"pyproject.toml").read_text(encoding="utf-8"))
    version=package["project"]["version"]
    assert version == "0.340.479"
    installer=(ROOT/"installer"/"NexusOperative.iss").read_text(encoding="utf-8")
    assert re.fullmatch(r"0\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)",version), "Production 1.x requires explicit launch approval"
    assert f'#define AppVersion "{version}"' in installer
    assert f'OutputBaseFilename=NexusOperative-Setup-{version}' in installer
    assert app.version==version
    assert status()["version"]==version
    assert release_roadmap.REVISION==version


def test_release_dependency_excludes_unreviewed_fastapi_native_telemetry():
    package=tomllib.loads((ROOT/"pyproject.toml").read_text(encoding="utf-8"))
    assert "fastapi>=0.110,<0.142" in package["project"]["dependencies"]

def test_development_release_never_claims_live_authority():
    s=status()
    assert s["live_orders_enabled"] is False
    assert s["money_movement_enabled"] is False
    assert s["broker_connected"] is False
