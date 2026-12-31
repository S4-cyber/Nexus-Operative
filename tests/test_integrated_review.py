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
