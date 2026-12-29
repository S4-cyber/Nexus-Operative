"""Legitimate local HTTP defaults for in-process clients, never a runtime bypass."""
import pytest
from starlette.testclient import TestClient


@pytest.fixture(autouse=True)
def local_test_transport(monkeypatch):
    original=TestClient.__init__
    def initialize(self,*args,**kwargs):
        kwargs.setdefault('base_url','http://127.0.0.1')
        kwargs.setdefault('client',('127.0.0.1',50000))
        original(self,*args,**kwargs)
    monkeypatch.setattr(TestClient,'__init__',initialize)


@pytest.fixture
def synthetic_forward_profile():
    """A fresh copy per consumer. Never relabel the historical release archive."""
    import json
    from pathlib import Path

    path = Path(__file__).parent / "fixtures" / "forward_coverage.json"
    return json.loads(path.read_text(encoding="utf-8"))
