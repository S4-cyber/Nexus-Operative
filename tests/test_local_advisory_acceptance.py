import importlib


EXPECTED_CHECKS = (
    'model_manifest_pinned',
    'model_receipt_zero_authority',
    'all_specialist_roles_reviewed',
    'attempts_one_through_three_reviewed',
    'request_scope_digest_bound',
    'response_replay_rejected',
    'attempt_four_rejected',
    'review_attempt_four_rejected',
    'halt_denied',
    'review_halt_denied',
    'consent_denied',
    'review_consent_denied',
    'source_hold_requires_abstain',
    'responses_zero_authority',
    'disposable_directory_unchanged',
)
EXPECTED_FLAGS = (
    'model_validated',
    'independently_verified',
    'execution_authority',
    'paper_orders_enabled',
    'live_orders_enabled',
    'broker_connected',
    'release_approved',
)
EXPECTED_LIMITATIONS = (
    'Disposable synthetic bytes and fixed reference digests only; no actual '
    'model format, publisher, license, weights, load, inference, supervision, '
    'durable retry reservation, encrypted memory, provider, broker, account, '
    'funds, performance, profitability, deployment, or release acceptance.'
)


def module():
    return importlib.import_module('nexus.local_advisory_acceptance')


def test_disposable_local_advisory_acceptance_is_exact_and_zero_authority():
    acceptance = module()
    result = acceptance.fixture_report()

    required = frozenset(('source', 'passed', 'specialist_roles',
        'accepted_reviews', 'maximum_attempt', 'synthetic_weight_files',
        'limitations', *EXPECTED_CHECKS, *EXPECTED_FLAGS))
    assert acceptance.CHECKS == EXPECTED_CHECKS
    assert acceptance.FLAGS == EXPECTED_FLAGS
    assert acceptance.PUBLIC_KEYS == required
    assert type(result) is dict and frozenset(result) == required
    assert result['source'] == 'DISPOSABLE_LOCAL_ADVISORY_ACCEPTANCE_FIXTURE'
    assert result['passed'] is True
    assert all(result[key] is True for key in EXPECTED_CHECKS)
    assert all(result[key] is False for key in EXPECTED_FLAGS)
    assert result['specialist_roles'] == 5
    assert result['accepted_reviews'] == 15
    assert result['maximum_attempt'] == 3
    assert result['synthetic_weight_files'] == 1
    assert acceptance.LIMITATIONS == EXPECTED_LIMITATIONS
    assert result['limitations'] == EXPECTED_LIMITATIONS


def test_disposable_local_advisory_acceptance_is_deterministic():
    acceptance = module()
    first = acceptance.fixture_report()
    second = acceptance.fixture_report()

    assert first == second
