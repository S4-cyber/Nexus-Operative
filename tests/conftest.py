"""Disposable application profiles and local HTTP defaults for regression tests."""
from uuid import uuid4

import pytest
from starlette.testclient import TestClient


@pytest.fixture(autouse=True)
def disposable_profile(tmp_path_factory):
    # A gateway path alone does not redirect tier settings. Give every case
    # and its subprocesses a private default, even on a configured desktop.
    # Leave it absent until first use so passive reads remain testable.
    profile = tmp_path_factory.getbasetemp() / uuid4().hex
    with pytest.MonkeyPatch.context() as env:
        env.setenv("NEXUS_PORTABLE_DATA", str(profile))
        yield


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


@pytest.fixture(scope="session")
def _pacing_source():
    """One real, validated report per pytest process for consumer tests only."""
    from nexus import release_trials

    report = release_trials._execute("pacing")
    release_trials._validate("pacing", report)
    return report


@pytest.fixture
def pacing_sample(_pacing_source):
    """Isolate nested mutations without sharing disk state or provider calls."""
    import copy

    return copy.deepcopy(_pacing_source)
