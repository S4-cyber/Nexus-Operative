"""Release-gate topology for the Windows safety workflow."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "research-safety-windows.yml"


def _job_block(text: str, name: str, following: str | None) -> str:
    start = text.index(f"  {name}:\n")
    end = text.index(f"  {following}:\n", start) if following else len(text)
    return text[start:end]


def test_long_running_safety_gates_have_independent_windows_job_budgets():
    text = WORKFLOW.read_text(encoding="utf-8")
    regression = _job_block(text, "offline-regression", "offline-release-evidence")
    evidence = _job_block(text, "offline-release-evidence", "offline-ci-inventory-review")
    inventory = _job_block(text, "offline-ci-inventory-review", "portal-browser-help")
    browser = _job_block(text, "portal-browser-help", None)

    assert "timeout-minutes: 120" in regression
    assert "name: offline-regression-${{ matrix.shard }}-of-8" in regression
    assert "-of-2" not in regression
    assert "fail-fast: false" in regression
    assert "shard: [0, 1, 2, 3, 4, 5, 6, 7]" in regression
    assert "python -m pytest -q -p ops.pytest_shard" in regression
    assert "--nexus-shard-index ${{ matrix.shard }}" in regression
    assert "--nexus-shard-count 8" in regression
    assert "--nexus-shard-count 2" not in regression
    assert "nexus.release_trials" not in regression
    assert "portal_browser_smoke.py" not in regression

    assert "timeout-minutes: 45" in evidence
    assert "python -m nexus.release_trials" in evidence
    assert "python -m nexus.release_evidence" in evidence
    assert evidence.count("$version = python -c") == 2
    assert "python -m nexus.release_trials --expected-version $version --output release-trial-evidence/report.json" in evidence
    assert "python -m nexus.release_evidence release-trial-evidence/report.json --expected-version $version" in evidence
    assert "if: always()" in evidence
    assert "python -m pytest -q" not in evidence

    assert "timeout-minutes: 10" in inventory
    assert "node --test ops/test_ci_step_inventory.mjs" in inventory
    assert "actions/setup-python@" not in inventory
    assert "python -m pytest -q" not in inventory

    assert "timeout-minutes: 15" in browser
    assert "python -m playwright install chromium --only-shell" in browser
    assert "python tools/portal_browser_smoke.py" in browser
    assert '--source-commit "${{ github.event.pull_request.head.sha || github.sha }}"' in browser
    assert "if: always()" in browser
    assert "python -m pytest -q" not in browser


def test_each_safety_job_uses_pinned_actions_and_nonpersistent_checkout_auth():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert text.count("actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5") == 4
    assert text.count("actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065") == 3
    assert text.count("persist-credentials: false") == 4
    assert text.count("cache-dependency-path: pyproject.toml") == 3
    assert text.count("ref: ${{ github.event.pull_request.head.sha || github.sha }}") == 4
    assert text.count("name: Bind job to exact source commit") == 4
    assert text.count("EXPECTED_SOURCE_COMMIT: ${{ github.event.pull_request.head.sha || github.sha }}") == 4
    assert text.count("$actual = (git rev-parse HEAD).Trim()") == 4
    assert text.count("$actual -cne $env:EXPECTED_SOURCE_COMMIT") == 4
    assert "python -m compileall -q nexus tests ops" in text


def test_browser_source_commit_validation_is_exact_and_fail_closed():
    from tools.portal_browser_smoke import require_source_commit

    source = "a" * 40
    assert require_source_commit(source) == source
    for invalid in (None, "", "A" * 40, "a" * 39, "a" * 41, "g" * 40):
        try:
            require_source_commit(invalid)
        except ValueError as error:
            assert str(error) == "BROWSER_SOURCE_COMMIT_INVALID"
        else:
            raise AssertionError("invalid browser evidence source was accepted")


def test_browser_trial_readiness_fixture_matches_portal_safety_schema():
    from tools.portal_browser_smoke import fixtures

    report = fixtures("/api/paper/forward/trial-readiness?hours=72")
    orders = report["order_capacity"]
    assert report["independent_emergency_cut"] == {
        "status": "CLEAR", "requested": False, "stable": True,
        "canonical": False, "record_sha256": None, "read_only": True,
    }
    assert orders["lifecycle_intake_allowed"] is True
    assert orders["ordinary_intents_remaining"] + orders["exit_intents_remaining"] == orders["intents_remaining"]
    assert orders["exit_intents_remaining"] == int(
        orders["exit_intent_reserve_active"] and orders["intents_remaining"] > 0
    )
