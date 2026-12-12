"""Disposable integration evidence for local model/advisory contracts.

Synthetic bytes and fixed reference digests only. No model is loaded and no
result grants inference, broker, order, funds, release, or verification authority.
"""
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import stat
import tempfile

from nexus.local_advisory_contract import (
    FIELDS, FLAGS as ADVISORY_FLAGS, RESPONSE, build_request, review_response)
from nexus.local_model_pack import SCHEMA as MODEL_SCHEMA, inspect

CHECKS = (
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
FLAGS = (
    'model_validated',
    'independently_verified',
    'execution_authority',
    'paper_orders_enabled',
    'live_orders_enabled',
    'broker_connected',
    'release_approved',
)
PUBLIC_KEYS = frozenset((
    'source', 'passed', 'specialist_roles', 'accepted_reviews',
    'maximum_attempt', 'synthetic_weight_files', 'limitations', *CHECKS, *FLAGS))
LIMITATIONS = (
    'Disposable synthetic bytes and fixed reference digests only; no actual '
    'model format, publisher, license, weights, load, inference, supervision, '
    'durable retry reservation, encrypted memory, provider, broker, account, '
    'funds, performance, profitability, deployment, or release acceptance.'
)
NOW = 1000
MODEL_REVISION = '1' * 64
EVIDENCE_REFERENCE = '2' * 64
WEIGHT = b'nexus-operative-synthetic-non-model-weight-fixture'


def _encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
        ensure_ascii=True, allow_nan=False).encode('ascii')


def _scope(role, *, hold=False):
    return {'observed_at': NOW, 'source_hold': hold, 'fields': {
        name: {'state': 'PRESENT', 'sha256': EVIDENCE_REFERENCE}
        for name in FIELDS[role]}}


def _response(request, *, verdict='ABSTAIN'):
    value = json.loads(request)
    return _encoded({
        'schema': RESPONSE,
        'role': value['role'],
        'request_sha256': sha256(request).hexdigest(),
        'model_manifest_sha256': value['model_manifest_sha256'],
        'verdict': verdict,
        'findings': [],
    })


def _raises(error, operation):
    try:
        operation()
    except error:
        return True
    return False


def _inventory(root):
    """Bind exact disposable entries without treating access time as stable."""
    rows = []
    for path in sorted(root.iterdir(), key=lambda candidate: candidate.name):
        info = path.lstat()
        regular = stat.S_ISREG(info.st_mode)
        digest = sha256(path.read_bytes()).hexdigest() if regular else None
        rows.append((path.name, info.st_dev, info.st_ino, info.st_mode,
            info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns,
            digest))
    return tuple(rows)


def fixture_report():
    """Run one bounded read-only composition over disposable synthetic data."""
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        weight = root / 'fixture.gguf'
        weight.write_bytes(WEIGHT)
        manifest = _encoded({'schema': MODEL_SCHEMA, 'revision': MODEL_REVISION,
            'files': [{'name': weight.name, 'bytes': len(WEIGHT),
                'sha256': sha256(WEIGHT).hexdigest()}]})
        manifest_sha = sha256(manifest).hexdigest()
        initial_inventory = _inventory(root)
        receipt = asdict(inspect(root, manifest, manifest_sha, approved=True,
            halt_check=lambda: False, byte_budget=len(WEIGHT), timeout_seconds=60))

        reviews = []
        request_pins = []
        for role in sorted(FIELDS):
            scope = _scope(role)
            for attempt in (1, 2, 3):
                request = build_request(scope, role=role,
                    model_manifest_sha256=manifest_sha, attempt=attempt,
                    now=NOW, approved=True, halted=False)
                request_sha = sha256(request).hexdigest()
                review = review_response(_response(request), request, scope,
                    role=role, model_manifest_sha256=manifest_sha,
                    attempt=attempt, request_sha256=request_sha, now=NOW,
                    approved=True, halted=False)
                reviews.append(review)
                request_pins.append(review['request_sha256'] == request_sha)

        sample_role = sorted(FIELDS)[0]
        sample_scope = _scope(sample_role)
        sample_request = build_request(sample_scope, role=sample_role,
            model_manifest_sha256=manifest_sha, attempt=1, now=NOW,
            approved=True, halted=False)
        sample_sha = sha256(sample_request).hexdigest()
        sample_response = _response(sample_request)
        changed_scope = _scope(sample_role)
        first_field = sorted(changed_scope['fields'])[0]
        changed_scope['fields'][first_field]['sha256'] = '3' * 64
        other_role = next(role for role in sorted(FIELDS) if role != sample_role)
        response_replay_rejected = all((
            _raises(ValueError, lambda: review_response(sample_response,
                sample_request, sample_scope, role=sample_role,
                model_manifest_sha256=manifest_sha, attempt=1,
                request_sha256='3' * 64, now=NOW, approved=True,
                halted=False)),
            _raises(ValueError, lambda: review_response(sample_response,
                sample_request, sample_scope, role=sample_role,
                model_manifest_sha256='3' * 64, attempt=1,
                request_sha256=sample_sha, now=NOW, approved=True,
                halted=False)),
            _raises(ValueError, lambda: review_response(sample_response,
                sample_request, sample_scope, role=other_role,
                model_manifest_sha256=manifest_sha, attempt=1,
                request_sha256=sample_sha, now=NOW, approved=True,
                halted=False)),
            _raises(ValueError, lambda: review_response(sample_response,
                sample_request, changed_scope, role=sample_role,
                model_manifest_sha256=manifest_sha, attempt=1,
                request_sha256=sample_sha, now=NOW, approved=True,
                halted=False)),
            _raises(ValueError, lambda: review_response(sample_response,
                sample_request, sample_scope, role=sample_role,
                model_manifest_sha256=manifest_sha, attempt=2,
                request_sha256=sample_sha, now=NOW, approved=True,
                halted=False)),
            _raises(ValueError, lambda: review_response(sample_response,
                sample_request, sample_scope, role=sample_role,
                model_manifest_sha256=manifest_sha, attempt=1,
                request_sha256=sample_sha, now=NOW + 301, approved=True,
                halted=False)),
        ))
        attempt_four_rejected = _raises(ValueError, lambda: build_request(
            sample_scope, role=sample_role, model_manifest_sha256=manifest_sha,
            attempt=4, now=NOW, approved=True, halted=False))
        review_attempt_four_rejected = _raises(ValueError, lambda:
            review_response(sample_response, sample_request, sample_scope,
                role=sample_role, model_manifest_sha256=manifest_sha,
                attempt=4, request_sha256=sample_sha, now=NOW,
                approved=True, halted=False))
        halt_denied = (
            _raises(PermissionError, lambda: inspect(root, manifest, manifest_sha,
                approved=True, halt_check=lambda: True,
                byte_budget=len(WEIGHT), timeout_seconds=60)) and
            _raises(PermissionError, lambda: build_request(sample_scope,
                role=sample_role, model_manifest_sha256=manifest_sha,
                attempt=1, now=NOW, approved=True, halted=True)))
        review_halt_denied = _raises(PermissionError, lambda:
            review_response(sample_response, sample_request, sample_scope,
                role=sample_role, model_manifest_sha256=manifest_sha,
                attempt=1, request_sha256=sample_sha, now=NOW,
                approved=True, halted=True))
        consent_denied = (
            _raises(PermissionError, lambda: inspect(root, manifest, manifest_sha,
                approved=False, halt_check=lambda: False,
                byte_budget=len(WEIGHT), timeout_seconds=60)) and
            _raises(PermissionError, lambda: build_request(sample_scope,
                role=sample_role, model_manifest_sha256=manifest_sha,
                attempt=1, now=NOW, approved=False, halted=False)))
        review_consent_denied = _raises(PermissionError, lambda:
            review_response(sample_response, sample_request, sample_scope,
                role=sample_role, model_manifest_sha256=manifest_sha,
                attempt=1, request_sha256=sample_sha, now=NOW,
                approved=False, halted=False))

        hold_scope = _scope(sample_role, hold=True)
        hold_request = build_request(hold_scope, role=sample_role,
            model_manifest_sha256=manifest_sha, attempt=1, now=NOW,
            approved=True, halted=False)
        hold_sha = sha256(hold_request).hexdigest()
        hold_rejected = _raises(ValueError, lambda: review_response(
            _response(hold_request, verdict='FURTHER_RESEARCH'),
            hold_request, hold_scope, role=sample_role,
            model_manifest_sha256=manifest_sha, attempt=1,
            request_sha256=hold_sha, now=NOW, approved=True, halted=False))
        hold_review = review_response(_response(hold_request), hold_request,
            hold_scope, role=sample_role, model_manifest_sha256=manifest_sha,
            attempt=1, request_sha256=hold_sha, now=NOW, approved=True,
            halted=False)

        checks = {
            'model_manifest_pinned': (
                receipt['manifest_sha256'] == manifest_sha and
                receipt['revision'] == MODEL_REVISION and
                receipt['file_count'] == 1 and
                receipt['total_bytes'] == len(WEIGHT)),
            'model_receipt_zero_authority': all(receipt[name] is False for name in
                ('model_validated', 'execution_authority',
                 'paper_orders_enabled', 'live_orders_enabled')),
            'all_specialist_roles_reviewed': (
                sorted({review['role'] for review in reviews}) == sorted(FIELDS)),
            'attempts_one_through_three_reviewed': (
                sorted({review['attempt'] for review in reviews}) == [1, 2, 3]),
            'request_scope_digest_bound': all(request_pins),
            'response_replay_rejected': response_replay_rejected,
            'attempt_four_rejected': attempt_four_rejected,
            'review_attempt_four_rejected': review_attempt_four_rejected,
            'halt_denied': halt_denied,
            'review_halt_denied': review_halt_denied,
            'consent_denied': consent_denied,
            'review_consent_denied': review_consent_denied,
            'source_hold_requires_abstain': (
                hold_rejected and hold_review['source_hold'] is True and
                hold_review['verdict'] == 'ABSTAIN'),
            'responses_zero_authority': all(
                review[name] is False
                for review in [*reviews, hold_review]
                for name in ADVISORY_FLAGS),
            'disposable_directory_unchanged': (
                _inventory(root) == initial_inventory and
                weight.read_bytes() == WEIGHT),
        }
        result = dict(source='DISPOSABLE_LOCAL_ADVISORY_ACCEPTANCE_FIXTURE',
            passed=all(checks.values()), specialist_roles=len(FIELDS),
            accepted_reviews=len(reviews), maximum_attempt=3,
            synthetic_weight_files=1, limitations=LIMITATIONS, **checks,
            **dict.fromkeys(FLAGS, False))
        return result
