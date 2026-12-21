"""Exact-once and fail-closed tests for the hosted pytest shard policy."""
import pytest

from ops.pytest_shard import shard_number, shard_options


def test_each_node_has_exactly_one_stable_shard():
    nodeids = [
        f"tests/test_module_{module}.py::TestGroup::test_case[{case}]"
        for module in range(17) for case in range(23)
    ]
    for count in (2, 3, 7, 16):
        first = {nodeid: shard_number(nodeid, count) for nodeid in nodeids}
        second = {nodeid: shard_number(nodeid, count) for nodeid in reversed(nodeids)}
        assert first == second
        assert all(0 <= value < count for value in first.values())
        assert sum(sum(value == index for index in range(count))
            for value in first.values()) == len(nodeids)
        assert set(first.values()) == set(range(count))


@pytest.mark.parametrize("nodeid,count", (
    (None, 2), ("", 2), ("test_x", True), ("test_x", 1),
    ("test_x", 17), ("test_x", "2")))
def test_node_assignment_rejects_malformed_scope(nodeid, count):
    with pytest.raises(ValueError, match="PYTEST_SHARD_ARGUMENT_INVALID"):
        shard_number(nodeid, count)


@pytest.mark.parametrize("index,count", (
    (None, None), (0, None), (None, 2), (-1, 2), (2, 2),
    (0, 1), (0, 17), (False, 2), (0, True)))
def test_shard_options_require_one_bounded_complete_pair(index, count):
    with pytest.raises(ValueError, match="PYTEST_SHARD_ARGUMENT_INVALID"):
        shard_options(index, count)


def test_shard_options_preserve_exact_integer_pair():
    assert shard_options(0, 2) == (0, 2)
    assert shard_options(15, 16) == (15, 16)


def test_durations_balance_hot_cases_without_depending_on_collection_order():
    from ops.pytest_shard import balanced_slots
    costs = {"a": 100, "b": 50, "c": 40, "d": 60, "e": 50}
    slots = balanced_slots(costs, 3)
    assert slots == balanced_slots(dict(reversed(list(costs.items()))), 3)
    assert set(slots) == set(costs)
    for index in range(3):
        assert sum(costs[k] for k in costs if slots[k] == index) == 100
    for bad in (0, True, -1, 1.2):
        with pytest.raises(ValueError):
            balanced_slots({"case": bad}, 2)


def test_slow_cases_and_new_cases_keep_unique_stable_assignments():
    from ops.pytest_shard import SLOW_CASES, balanced_slots
    assert len(SLOW_CASES) >= 8
    for count in (4, 8):
        plan = balanced_slots(SLOW_CASES, count)
        assert set(plan.values()) == set(range(count))
        assert all(shard_number(k, count) == plan[k] for k in SLOW_CASES)
        assert 0 <= shard_number("tests/new.py::new_case", count) < count


def test_failure_guidance_uses_only_safe_non_parameterized_case_names():
    from ops.pytest_shard import rerun_commands
    assert rerun_commands([
        "tests/test_council.py::Run::test_review[private example]",
        "tests/test_council.py::Run::test_review[another]",
        "tests/test_other.py::test_second",
        "tests/test_bad.py::test_bad;command",
        "tests/../escape.py::test_escape",
        "other/host.py::test_bad",
    ]) == [
        "python -m pytest -q tests/test_council.py::Run::test_review",
        "python -m pytest -q tests/test_other.py::test_second",
    ]


def test_parameterized_failures_are_capped_and_do_not_echo_parameters():
    from ops.pytest_shard import rerun_commands
    commands = rerun_commands(f"tests/test_s.py::test_{i}[detail]" for i in range(40))
    assert len(commands) == 10
    assert all("detail" not in command for command in commands)


def test_real_expensive_fixture_consumers_share_one_group_per_fixture():
    import ast
    from pathlib import Path
    from ops.shard_costs import TRIALS
    tree = ast.parse(Path(__file__).with_name("test_release_trials.py").read_text(encoding="utf8"))
    for fixture in ("pacing_sample", "operations_sample", "activity_sse_release_result"):
        names = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)
                 and any(arg.arg == fixture for arg in node.args.args)]
        assert len(names) > 1
        indices = {shard_number(TRIALS + name + param, 8)
                   for name in names for param in ("", "[extra]")}
        assert len(indices) == 1


def test_mixing_two_shard_selectors_cannot_silently_drop_tests():
    from ops.pytest_shard import pytest_collection_modifyitems
    from types import SimpleNamespace
    options = {"--nexus-shard-index": 0, "--nexus-shard-count": 2, "splits": 2}
    with pytest.raises(pytest.UsageError, match="PYTEST_SHARD_CONFLICT"):
        pytest_collection_modifyitems(SimpleNamespace(getoption=lambda name, default=None: options.get(name, default)), [])


def test_timing_keys_keep_parameter_values_out_of_the_table():
    from ops.shard_costs import SLOW_CASES, schedule_key
    one = schedule_key("tests/test_a.py::test_x[private value]")
    two = schedule_key("tests/test_a.py::test_x[other]")
    assert one != two and "private" not in one
    assert all("[" not in key for key in SLOW_CASES)
