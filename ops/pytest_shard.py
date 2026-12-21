"""Deterministic exact-once pytest collection sharding for hosted CI.

Each shard still performs the complete collection. Only execution is divided,
so a collection/import failure remains visible in every shard. This plugin is
an execution-time optimization, not permission to omit tests or release.
"""
from functools import lru_cache
from hashlib import sha256
import re

import pytest


# Relative time estimates. A static table keeps all workers on the same
# schedule even when a platform-specific collector reports different cases.
from ops.shard_costs import SLOW_CASES, schedule_key


def balanced_slots(costs, count):
    """Place long cases first and use test ID as the stable tie breaker."""
    shard_options(0, count)
    if any(type(value) is not int or value <= 0 for value in costs.values()):
        raise ValueError("PYTEST_SHARD_COST_INVALID")
    slots = {}
    loads = [0] * count
    for nodeid in sorted(costs, key=lambda key: (-costs[key], key)):
        index = loads.index(min(loads))
        slots[nodeid] = index
        loads[index] += costs[nodeid]
    return slots


@lru_cache(maxsize=15)
def _schedule(count, use_split):
    native = balanced_slots(SLOW_CASES, count)
    if use_split:
        from tools.parallel_checks import split_plan
        return split_plan(SLOW_CASES, count, native)
    return native


def shard_number(nodeid, count, *, use_split=False):
    """Return the sole stable shard assigned to one exact pytest node id."""
    if (type(nodeid) is not str or not nodeid or
            type(count) is not int or not 2 <= count <= 16):
        raise ValueError("PYTEST_SHARD_ARGUMENT_INVALID")
    measured = _schedule(count, use_split).get(schedule_key(nodeid))
    if measured is not None:
        return measured
    return int.from_bytes(sha256(nodeid.encode("utf-8")).digest()[:8], "big") % count


def shard_options(index, count):
    if (type(index) is not int or type(count) is not int or
            not 2 <= count <= 16 or not 0 <= index < count):
        raise ValueError("PYTEST_SHARD_ARGUMENT_INVALID")
    return index, count


def pytest_addoption(parser):
    group = parser.getgroup("nexus-ci-shard")
    group.addoption("--nexus-use-pytest-split", action="store_true")
    group.addoption("--nexus-shard-index", type=int, default=None)
    group.addoption("--nexus-shard-count", type=int, default=None)


def pytest_collection_modifyitems(config, items):
    index = config.getoption("--nexus-shard-index")
    count = config.getoption("--nexus-shard-count")
    use_split = config.getoption("--nexus-use-pytest-split")
    if index is None and count is None and not use_split:
        return
    if config.getoption("splits", default=None) is not None:
        raise pytest.UsageError("PYTEST_SHARD_CONFLICT")
    try:
        index, count = shard_options(index, count)
    except ValueError as error:
        raise pytest.UsageError(str(error)) from error
    assigned = [(item, shard_number(item.nodeid, count, use_split=use_split)) for item in items]
    selected = [item for item, shard in assigned if shard == index]
    deselected = [item for item, shard in assigned if shard != index]
    if not selected:
        raise pytest.UsageError("PYTEST_SHARD_EMPTY")
    config.hook.pytest_deselected(items=deselected)
    items[:] = selected


def rerun_commands(nodeids):
    """Give focused reproduction commands without including parameter values."""
    commands = []
    for nodeid in nodeids:
        test = nodeid.partition("[")[0]
        if not re.fullmatch(r"(?:ops|tests)/test_[A-Za-z0-9_]+\.py(?:::[A-Za-z0-9_]+)*", test):
            continue
        command = f"python -m pytest -q {test}"
        if command not in commands:
            commands.append(command)
        if len(commands) == 10:
            break
    return commands


def pytest_terminal_summary(terminalreporter):
    failed = (report.nodeid for category in ("error", "failed")
              for report in terminalreporter.stats.get(category, ()))
    commands = rerun_commands(failed)
    if commands:
        terminalreporter.write_sep("=", "Focused reproduction (full regression still required)")
        for command in commands:
            terminalreporter.write_line(command)
