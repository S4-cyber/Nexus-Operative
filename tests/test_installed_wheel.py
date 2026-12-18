"""Exercise the actual wheel, outside the source checkout and without network."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def test_installed_wheel_serves_the_exact_portal_asset(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    for name in ("nexus", "dashboard"):
        shutil.copytree(ROOT / name, source / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(ROOT / "pyproject.toml", source)
    dist = tmp_path / "dist"
    installed = tmp_path / "installed"
    private_home = tmp_path / "private-home"
    private_home.mkdir()
    env = dict(os.environ, HOME=str(private_home), USERPROFILE=str(private_home),
               APPDATA=str(private_home), LOCALAPPDATA=str(private_home),
               XDG_DATA_HOME=str(private_home / "data"),
               NEXUS_PORTABLE_DATA=str(private_home / "nexus-data"))
    for key in ("PYTHONPATH", "PYTHONHOME"):
        env.pop(key, None)

    def run(*args):
        result = subprocess.run([sys.executable, *args], cwd=tmp_path,
                                env=env, capture_output=True, text=True,
                                timeout=120)
        assert result.returncode == 0, result.stderr

    run("-m", "pip", "wheel", "--no-index", "--no-deps",
        "--no-build-isolation", "--no-cache-dir", "--wheel-dir", str(dist),
        str(source))
    wheel, = dist.glob("*.whl")
    with zipfile.ZipFile(wheel) as archive:
        html = (ROOT / "dashboard" / "portal_preview.html").read_bytes()
        assert "nexus/dashboard/portal_preview.html" in archive.namelist()
        assert archive.read("nexus/dashboard/portal_preview.html") == html
    run("-m", "pip", "install", "--no-index", "--no-deps", "--no-cache-dir",
        "--target", str(installed), str(wheel))
    run("-I", "-c", """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from fastapi.testclient import TestClient
from nexus.app import app, portal_html_path, status
assert portal_html_path().resolve().is_relative_to(Path(sys.argv[1]).resolve())
client = TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000))
response = client.get('/portal')
assert response.status_code == 200, response.status_code
assert response.content == Path(sys.argv[2]).read_text(encoding='utf-8').encode('utf-8')
state = status()
assert all(state[key] is False for key in ('broker_connected', 'bank_connected',
    'live_orders_enabled', 'money_movement_enabled'))
unrelated = Path(sys.argv[1]) / 'dashboard' / 'portal_preview.html'
unrelated.parent.mkdir()
unrelated.write_text('UNRELATED DASHBOARD', encoding='utf-8')
(Path(sys.argv[1]) / 'pyproject.toml').write_text('[project]\\nname="unrelated"\\n', encoding='utf-8')
assert client.get('/portal').content == response.content
portal_html_path().unlink()
assert client.get('/portal').status_code == 503
""", str(installed), str(ROOT / "dashboard" / "portal_preview.html"))


def test_frozen_application_keeps_the_explicit_bundle_path(tmp_path, monkeypatch):
    from nexus.app import portal_html_path

    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert portal_html_path() == tmp_path / "dashboard" / "portal_preview.html"
