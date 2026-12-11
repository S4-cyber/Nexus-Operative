"""Reference-only local Council contract. No model, broker or network calls.

Only trusted owner code supplies current scope, manifest pin, attempt, consent,
clock and separately retained request digest. Hashes are associations, not proof
of source truth, loaded weights or a durable reservation.
"""
import hashlib
import json
import re

TTL = 300
MAX_BYTES = 16384
MAX_TIME = 253402300799
REQUEST = 'nexus-operative-local-advisory-request-v1'
RESPONSE = 'nexus-operative-local-advisory-response-v1'
REVIEW = 'nexus-operative-local-advisory-review-v1'
FIELDS = {
    'market_regime': ('closed_bars', 'liquidity', 'source_freshness'),
    'strategy_research': ('holdout_results', 'strategy_definition', 'transaction_costs'),
    'execution_quality': ('executable_quotes', 'fill_evidence', 'transaction_costs'),
    'portfolio_risk': ('drawdown', 'exposure', 'stress_results'),
    'adversarial_review': ('counterevidence', 'leakage_checks', 'source_provenance'),
}
REASONS = {'PRESENT': 'REQUIRES_VERIFICATION', 'MISSING': 'MISSING_EVIDENCE',
           'STALE': 'STALE_EVIDENCE'}
FLAGS = ('independently_verified', 'execution_authority', 'paper_orders_enabled',
         'live_orders_enabled')


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
                      ensure_ascii=True, allow_nan=False).encode('ascii')


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _pin(value):
    if (type(value) is not str or not re.fullmatch('[0-9a-f]{64}', value)
            or value == '0' * 64):
        raise ValueError('invalid digest')
    return value


def _time(value):
    if type(value) is not int or not 0 <= value <= MAX_TIME:
        raise ValueError('invalid clock')
    return value


def _fresh(then, now):
    if not 0 <= _time(now) - _time(then) <= TTL:
        raise ValueError('stale or future scope')


def _permit(approved, halted):
    if approved is not True or halted is not False:
        raise PermissionError('explicit consent and known unhalted state required')


def _keys(value, keys):
    if type(value) is not dict or set(value) != set(keys):
        raise ValueError('unexpected or missing fields')


def _pairs(items):
    out = {}
    for key, value in items:
        if key in out:
            raise ValueError('duplicate JSON member')
        out[key] = value
    return out


def _constant(_value):
    raise ValueError('nonstandard JSON value')


def _decode(raw):
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
        raise ValueError('invalid message size')
    try:
        return json.loads(raw.decode('utf-8'), object_pairs_hook=_pairs,
                          parse_constant=_constant)
    except (ValueError, RecursionError) as exc:
        raise ValueError('invalid advisory JSON') from exc


def build_request(snapshot, *, role, model_manifest_sha256, attempt, now,
                  approved, halted):
    """Project fixed evidence references; no raw data or user instructions."""
    _permit(approved, halted)
    if type(role) is not str or role not in FIELDS:
        raise ValueError('invalid specialist')
    if type(attempt) is not int or not 1 <= attempt <= 3:
        raise ValueError('invalid attempt')
    _pin(model_manifest_sha256)
    _keys(snapshot, ('observed_at', 'source_hold', 'fields'))
    _fresh(snapshot['observed_at'], now)
    if type(snapshot['source_hold']) is not bool:
        raise ValueError('invalid source hold')
    _keys(snapshot['fields'], FIELDS[role])
    fields = []
    for name in sorted(FIELDS[role]):
        entry = snapshot['fields'][name]
        _keys(entry, ('state', 'sha256'))
        state, ref = entry['state'], entry['sha256']
        if type(state) is not str or state not in REASONS:
            raise ValueError('invalid evidence state')
        if state == 'MISSING':
            if ref is not None:
                raise ValueError('missing evidence cannot carry a digest')
        else:
            _pin(ref)
        fields.append({'field': name, 'state': state, 'sha256': ref})
    return _encode({'schema': REQUEST, 'role': role, 'attempt': attempt,
                    'model_manifest_sha256': model_manifest_sha256, 'issued_at': now,
                    'observed_at': snapshot['observed_at'], 'source_hold': snapshot['source_hold'],
                    'fields': fields, **dict.fromkeys(FLAGS, False)})


def review_response(raw, request, snapshot, *, role, model_manifest_sha256,
                    attempt, request_sha256, now, approved, halted):
    """Reconstruct exact current request and accept only fixed advisory findings."""
    _permit(approved, halted)
    req = _decode(request)
    if _hash(request) != _pin(request_sha256) or type(req) is not dict:
        raise ValueError('request pin mismatch')
    _fresh(req.get('issued_at'), now)
    _keys(snapshot, ('observed_at', 'source_hold', 'fields'))
    _fresh(snapshot['observed_at'], now)
    expected = build_request(snapshot, role=role, model_manifest_sha256=model_manifest_sha256,
                             attempt=attempt, now=req['issued_at'], approved=approved, halted=halted)
    if request != expected:
        raise ValueError('current scope differs from pinned request')
    value = _decode(raw)
    _keys(value, ('schema', 'role', 'request_sha256', 'model_manifest_sha256', 'verdict', 'findings'))
    if (value['schema'] != RESPONSE or value['role'] != role
            or value['request_sha256'] != request_sha256
            or value['model_manifest_sha256'] != model_manifest_sha256
            or value['verdict'] not in ('ABSTAIN', 'CAUTION', 'FURTHER_RESEARCH')
            or (req['source_hold'] and value['verdict'] != 'ABSTAIN')):
        raise ValueError('response identity or verdict mismatch')
    fields = {row['field']: row for row in req['fields']}
    findings, seen = value['findings'], set()
    if type(findings) is not list or len(findings) > len(fields):
        raise ValueError('invalid findings count')
    for row in findings:
        _keys(row, ('field', 'reason', 'sha256'))
        name = row['field']
        if type(name) is not str or name not in fields or name in seen:
            raise ValueError('unknown or repeated finding')
        if row['reason'] != REASONS[fields[name]['state']] or row['sha256'] != fields[name]['sha256']:
            raise ValueError('finding conflicts with scope')
        seen.add(name)
    return {'schema': REVIEW, 'role': role, 'request_sha256': request_sha256,
            'model_manifest_sha256': model_manifest_sha256, 'response_sha256': _hash(raw),
            'attempt': attempt, 'verdict': value['verdict'], 'source_hold': req['source_hold'],
            'findings': sorted(findings, key=lambda row: row['field']),
            'unresolved_fields': sorted(name for name, row in fields.items() if row['state'] != 'PRESENT'),
            **dict.fromkeys(FLAGS, False)}
