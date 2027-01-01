"""The existing local advisory route keeps its deterministic decision."""
import asyncio
import threading
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import nexus.app as api
from nexus import gguf_runtime as rt
from nexus import local_review
from nexus.safety_benchmark import baseline

URL = "/api/paper/council"
HEADERS = {"Origin": "http://127.0.0.1", "X-Nexus-Local-Review": "gemma"}


def test_absent_header_never_launches_and_bad_selector_or_origin_denied():
    client = TestClient(api.app)
    with patch.object(rt, "classify", side_effect=AssertionError):
        default = client.post(URL, json=baseline())
        assert default.status_code == 200 and "local_review" not in default.json()
        assert client.post(URL, json=baseline(), headers={"X-Nexus-Local-Review":"gemma"}).status_code == 403
        for value in ("auto", "gemma ", "/tmp/model.gguf", "gemma,deepseek"):
            assert client.post(URL, json=baseline(), headers={**HEADERS, "X-Nexus-Local-Review":value}).status_code == 422


@pytest.mark.parametrize("model", ["deepseek","gemma"])
def test_integrated_advice_only_fixed_codes_and_fresh_queue(monkeypatch,model):
    monkeypatch.setattr(api, "_execution_halted", lambda: False)
    payload = dict(baseline(),symbol="PRIVATE-99",daily_loss=100)
    client = TestClient(api.app)
    original = client.post(URL, json=payload).json()
    with patch.object(rt,"classify", return_value="VERIFY_PROVENANCE") as inference:
        result = client.post(URL, json=payload, headers={**HEADERS,"X-Nexus-Local-Review":model}).json()
    store, actual, text, _ = inference.call_args.args
    assert store == rt.bundled_store() and actual == model
    assert "PRIVATE" not in text and "10000" not in text and "DAILY_LOSS_CUTOFF" in text
    advice = result.pop("local_review")
    assert advice == {"model": model, "status":"disagrees", "highlight":"VERIFY_PROVENANCE",
                      "execution_authorized":False}
    assert result == original and result["governor_decision"] == "NO_ORDER_AUTHORITY"


def test_halt_epoch_and_blocked_evidence_are_always_respected(monkeypatch):
    client = TestClient(api.app)
    monkeypatch.setattr(api, "_execution_halted", lambda: True)
    with patch.object(rt,"classify",side_effect=AssertionError):
        assert client.post(URL,json=baseline(),headers=HEADERS).json()["local_review"]["status"] == "blocked"
        monkeypatch.setattr(api, "_execution_halted", lambda: False)
        stopped = client.post(URL,json=dict(baseline(),emergency_halt=True),headers=HEADERS).json()
        assert stopped["research_queue"][0]["task"]=="KEEP_HALTED"
        assert stopped["local_review"]["status"]=="blocked"
    def intervening_cut(*_args,**kwargs):
        monkeypatch.setattr(api, "_cut_epoch", api._cut_epoch+1)
        assert kwargs["halt_check"]()
        return "VERIFY_PROVENANCE"
    with patch.object(rt,"classify",side_effect=intervening_cut):
        result=client.post(URL,json=baseline(),headers=HEADERS).json()
    assert result["local_review"]["status"]=="blocked" and result["local_review"]["highlight"] is None


def test_disconnect_drains_worker_and_allows_next_review():
    done=threading.Event()
    class Closed:
        async def is_disconnected(self):
            return True
    def work(stopped):
        while not stopped():
            done.wait(.01)
        done.set()
        return "private"
    assert asyncio.run(local_review.until_disconnect(Closed(), work)) is None
    assert done.is_set()


def test_large_weight_read_checks_stop_without_sweeping_1024_paths_per_megabyte(tmp_path):
    from unittest.mock import Mock

    immediate = Mock(return_value=False)
    full = Mock(return_value=False)
    clock = Mock(return_value=0.0)
    check = local_review.inspection_guard(tmp_path, immediate, full, clock=clock)
    for _ in range(3000):
        assert check() is False
    assert full.call_count == 1 and immediate.call_count == 3000
    clock.return_value = 0.11
    full.return_value = True
    assert check() is True
    assert full.call_count == 2


@pytest.mark.parametrize("reason", ["halt", "file", "unknown"])
def test_inspection_guard_never_delays_local_cancellation(tmp_path, reason):
    stopped: bool | None = False
    check = local_review.inspection_guard(tmp_path, lambda: stopped, lambda: False, clock=lambda: 0)
    assert check() is False
    if reason == "file":
        (tmp_path / "STOP").touch()
    else:
        stopped = True if reason == "halt" else None
    assert check() is True


def test_portal_drops_outdated_model_responses():
    import shutil
    import subprocess
    from pathlib import Path
    from unittest import SkipTest

    node = shutil.which("node")
    if not node:
        raise SkipTest("Node needed for the portal controller test")
    script = Path(__file__).resolve().parents[1] / "tools/local_review_smoke.cjs"
    result = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert "Local review freshness" in result.stdout


@pytest.mark.parametrize("fault", [
    "model", "status", "selection", "missing", "extra", "permission", "instruction", "reasons", "queue",
])
def test_unverified_advice_keeps_the_original_council_and_releases_slot(monkeypatch, fault):
    import copy

    monkeypatch.setattr(api, "_execution_halted", lambda: False)
    payload = dict(baseline(), daily_loss=100)
    client = TestClient(api.app)
    original = client.post(URL, json=payload).json()
    tasks = copy.deepcopy(original["research_queue"])
    card = dict(tasks=tasks, model="gemma", execution_authorized=False,
                highlight=tasks[0]["task"], status="agrees")
    if fault == "model":
        card["model"] = "deepseek"
    elif fault == "status":
        card["status"] = "disagrees"
    elif fault == "selection":
        card["highlight"] = "UNLISTED"
    elif fault == "missing":
        del card["highlight"]
    elif fault == "extra":
        card["prose"] = "ignored worker text"
    elif fault == "permission":
        card["execution_authorized"] = 0
    elif fault == "instruction":
        tasks[0]["instruction"] = "edited"
    elif fault == "reasons":
        tasks[0]["reasons"].clear()
    else:
        tasks.reverse()
    with patch.object(local_review, "review", return_value=card):
        response = client.post(URL, json=payload, headers=HEADERS)
    assert response.status_code == 200
    result = response.json()
    assert result.pop("local_review") == {
        "model": "gemma", "status": "invalid_reply", "highlight": None, "execution_authorized": False,
    }
    assert result == original
    with patch.object(rt, "classify", return_value="ABSTAIN"):
        assert client.post(URL, json=payload, headers=HEADERS).json()["local_review"]["status"] == "abstained"


def test_worker_admission_failure_keeps_governor_and_permits_fresh_review(monkeypatch, tmp_path):
    monkeypatch.setattr(api, "_execution_halted", lambda: False)
    payload = dict(baseline(), daily_loss=100)
    client = TestClient(api.app)
    original = client.post(URL, json=payload).json()
    weights = tmp_path / "weights"
    weights.mkdir()
    (weights / rt.MODELS["gemma"].filename).touch()
    with (patch.object(rt, "bundled_store", return_value=tmp_path),
          patch.object(rt, "available_memory", return_value=10**10),
          patch.object(rt, "engine_verified", return_value=True),
          patch.object(local_review, "inspect_weights"),
          patch.object(rt, "_launch", side_effect=OSError("private job diagnostic")) as launch):
        result = client.post(URL, json=payload, headers=HEADERS).json()
    launch.assert_called_once()
    assert result.pop("local_review") == {
        "model": "gemma", "status": "unavailable", "highlight": None, "execution_authorized": False,
    }
    assert result == original and result["governor_decision"] == "NO_ORDER_AUTHORITY"
    with rt.exclusive(tmp_path), patch.object(rt, "classify", return_value="ABSTAIN"):
        fresh = client.post(URL, json=payload, headers=HEADERS).json()
    assert fresh.pop("local_review")["status"] == "abstained"
    assert fresh == original
