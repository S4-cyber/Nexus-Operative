"""Saved-evidence binding for owner acquisition failure atomicity."""
import builtins
import copy

import pytest

from nexus import release_trials as trials


def test_owner_acquisition_fixture_is_exact_and_non_authoritative():
    from nexus.owner_acquisition_evidence import (
        CHECKS, FLAGS, PUBLIC_FIXTURE_KEYS, SOURCE, fixture_report)

    result = fixture_report()
    assert type(result) is dict
    assert frozenset(result) == PUBLIC_FIXTURE_KEYS
    assert result['source'] == SOURCE
    assert result['passed'] is True
    assert all(result[name] is True for name in CHECKS)
    supported = hasattr(builtins, 'BaseExceptionGroup')
    assert result['process_control_groups_supported'] is supported
    assert result['nested_process_control_cleanup_preserved'] is supported
    assert all(result[name] is False for name in FLAGS)


def test_pacing_profile_requires_owner_acquisition_cleanup_fences(pacing_sample):
    from nexus.owner_acquisition_evidence import CHECKS, FLAGS

    result = pacing_sample
    trials._validate('pacing', result)
    for field in CHECKS:
        changed = copy.deepcopy(result)
        changed['owner_acquisition_cleanup'][field] = False
        with pytest.raises(ValueError,
                match='PACING_OWNER_ACQUISITION_CLEANUP'):
            trials._validate('pacing', changed)
    for field in FLAGS:
        changed = copy.deepcopy(result)
        changed['owner_acquisition_cleanup'][field] = True
        with pytest.raises(ValueError,
                match='PACING_OWNER_ACQUISITION_AUTHORITY'):
            trials._validate('pacing', changed)


@pytest.mark.parametrize('mutation', ('extra', 'missing', 'subclass'))
def test_pacing_profile_requires_exact_owner_acquisition_schema(mutation, pacing_sample):
    result = pacing_sample
    component = copy.deepcopy(result['owner_acquisition_cleanup'])
    if mutation == 'extra':
        component['private_extension'] = True
    elif mutation == 'missing':
        component.pop('passed')
    else:
        class MappingSubclass(dict):
            pass
        component = MappingSubclass(component)
    result['owner_acquisition_cleanup'] = component
    with pytest.raises(ValueError, match='PACING_OWNER_ACQUISITION_SCHEMA'):
        trials._validate('pacing', result)


def test_pacing_profile_binds_owner_acquisition_group_support(pacing_sample):
    result = pacing_sample
    supported = hasattr(builtins, 'BaseExceptionGroup')
    assert result['owner_acquisition_cleanup'][
        'process_control_groups_supported'] is supported
    assert result['owner_acquisition_cleanup'][
        'nested_process_control_cleanup_preserved'] is supported
    changed = copy.deepcopy(result)
    changed['owner_acquisition_cleanup'][
        'process_control_groups_supported'] = not supported
    with pytest.raises(ValueError,
            match='PACING_OWNER_ACQUISITION_PROCESS_CONTROL'):
        trials._validate('pacing', changed)
