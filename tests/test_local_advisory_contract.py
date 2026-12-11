import copy
import hashlib
import json

import pytest

from nexus.local_advisory_contract import FIELDS, FLAGS, RESPONSE, build_request, review_response

ROLE = 'market_regime'
MODEL = 'a' * 64
NOW = 1000


def fixture(role=ROLE):
    return {'observed_at': NOW, 'source_hold': False, 'fields': {
        name: {'state': 'PRESENT', 'sha256': 'b' * 64} for name in FIELDS[role]}}


def build(scope, **overrides):
    args = dict(role=ROLE, model_manifest_sha256=MODEL, attempt=1, now=NOW,
                approved=True, halted=False)
    args.update(overrides)
    return build_request(scope, **args)


def reply(request, **overrides):
    req = json.loads(request)
    value = dict(schema=RESPONSE, role=req['role'], request_sha256=hashlib.sha256(request).hexdigest(),
                 model_manifest_sha256=MODEL, verdict='ABSTAIN', findings=[])
    value.update(overrides)
    return json.dumps(value).encode()


def review(raw, request, scope, **overrides):
    args = dict(role=ROLE, model_manifest_sha256=MODEL, attempt=1, now=NOW,
                request_sha256=hashlib.sha256(request).hexdigest(), approved=True, halted=False)
    args.update(overrides)
    return review_response(raw, request, scope, **args)


@pytest.mark.parametrize('role', FIELDS)
def test_each_role_accepts_reference_only_abstention(role):
    scope = fixture(role)
    req = build(scope, role=role)
    result = review(reply(req), req, scope, role=role)
    assert result['role'] == role and result['verdict'] == 'ABSTAIN'
    assert all(result[key] is False for key in FLAGS)
    assert result['unresolved_fields'] == []


def test_omission_cannot_hide_missing_stale_or_hold():
    scope = fixture()
    scope['source_hold'] = True
    scope['fields']['liquidity'] = {'state': 'MISSING', 'sha256': None}
    scope['fields']['closed_bars']['state'] = 'STALE'
    req = build(scope)
    result = review(reply(req), req, scope)
    assert result['unresolved_fields'] == ['closed_bars', 'liquidity']
    assert result['source_hold'] is True
    with pytest.raises(ValueError):
        review(reply(req, verdict='FURTHER_RESEARCH'), req, scope)


@pytest.mark.parametrize('overrides', [dict(approved=1), dict(halted=None), dict(halted=0), dict(halted=True)])
def test_consent_and_halt_at_both_boundaries(overrides):
    scope = fixture()
    req = build(scope)
    with pytest.raises(PermissionError):
        build(scope, **overrides)
    with pytest.raises(PermissionError):
        review(reply(req), req, scope, **overrides)


@pytest.mark.parametrize('overrides', [dict(now=999), dict(now=1301), dict(attempt=2),
    dict(model_manifest_sha256='c' * 64), dict(request_sha256='d' * 64), dict(role='execution_quality')])
def test_reject_replay_wrong_pins_or_clock(overrides):
    scope = fixture()
    req = build(scope)
    with pytest.raises(ValueError):
        review(reply(req), req, scope, **overrides)


def test_expiry_boundary_and_current_scope_change():
    scope = fixture()
    req = build(scope)
    assert review(reply(req), req, scope, now=1300)['verdict'] == 'ABSTAIN'
    changed = copy.deepcopy(scope)
    changed['fields']['liquidity']['sha256'] = 'c' * 64
    with pytest.raises(ValueError):
        review(reply(req), req, changed)
    older = fixture()
    older['observed_at'] = 900
    req = build(older)
    with pytest.raises(ValueError):
        review(reply(req), req, older, now=1201)


@pytest.mark.parametrize('override', [dict(order=None), dict(execution_authority=False),
    dict(verdict='BUY'), dict(request_sha256='c' * 64), dict(role='portfolio_risk'),
    dict(model_manifest_sha256='c' * 64), dict(findings=[{'field': 'unknown', 'reason': 'MISSING_EVIDENCE', 'sha256': None}]),
    dict(findings=[{'field': 'liquidity', 'reason': 'REQUIRES_VERIFICATION', 'sha256': 'c' * 64}]),
    dict(findings=[{'field': 'liquidity', 'reason': 'MISSING_EVIDENCE', 'sha256': 'b' * 64}])])
def test_untrusted_response_cannot_invent_evidence_or_authority(override):
    scope = fixture()
    req = build(scope)
    with pytest.raises(ValueError):
        review(reply(req, **override), req, scope)


def test_valid_finding_and_duplicate_rejection():
    scope = fixture()
    req = build(scope)
    finding = {'field': 'liquidity', 'reason': 'REQUIRES_VERIFICATION', 'sha256': 'b' * 64}
    assert review(reply(req, findings=[finding]), req, scope)['findings'] == [finding]
    with pytest.raises(ValueError):
        review(reply(req, findings=[finding, finding]), req, scope)
    with pytest.raises(ValueError):
        review(b'{"schema":"x","schema":"y"}', req, scope)
    with pytest.raises(ValueError):
        review(b' ' * 16385, req, scope)


@pytest.mark.parametrize('mutate', [lambda s: s.update(source_hold=0), lambda s: s.update(observed_at=True),
    lambda s: s['fields'].pop('liquidity'), lambda s: s['fields']['liquidity'].update(state='MISSING'),
    lambda s: s.update(raw_data='secret'), lambda s: s['fields']['liquidity'].update(sha256='0' * 64)])
def test_scope_must_be_exact_and_reference_only(mutate):
    scope = fixture()
    mutate(scope)
    with pytest.raises(ValueError):
        build(scope)


def test_resealed_request_cannot_promote_authority():
    scope = fixture()
    value = json.loads(build(scope))
    value['execution_authority'] = True
    forged = json.dumps(value, sort_keys=True, separators=(',', ':')).encode()
    with pytest.raises(ValueError):
        review(reply(forged), forged, scope)
