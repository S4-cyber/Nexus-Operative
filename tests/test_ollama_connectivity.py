import copy
import hashlib
import json

import pytest

from nexus import ollama_inventory as inventory
from nexus.local_advisory_contract import FIELDS, RESPONSE
from nexus.ollama_advisory_wire import (prepare_generate, require_inventory_pin,
                                        review_capture)

MODEL = 'qwen3:4b'
PACK = 'a' * 64
SERVER = 'b' * 64
ROLE = 'market_regime'
NOW = 1000


def enc(obj):
    return json.dumps(obj).encode()


def pin(raw):
    return hashlib.sha256(raw).hexdigest()


def tags(**change):
    row = dict(name=MODEL, model=MODEL, digest=SERVER)
    row.update(change)
    return enc({'models': [row]})


def scope(role=ROLE):
    return {'observed_at': NOW, 'source_hold': False, 'fields': {
        f: {'state': 'PRESENT', 'sha256': 'c' * 64} for f in FIELDS[role]}}


def setup(role=ROLE):
    state = scope(role)
    args = dict(role=role, model=MODEL, model_manifest_sha256=PACK,
                inventory_sha256=SERVER, attempt=1, now=NOW, approved=True, halted=False)
    req, body = prepare_generate(state, **args)
    args.update(request_sha256=pin(req), body_sha256=pin(body),
                inventory_before=tags(), inventory_after=tags())
    inner = dict(schema=RESPONSE, role=role, request_sha256=pin(req),
                 model_manifest_sha256=PACK, verdict='ABSTAIN', findings=[])
    raw = dict(model=MODEL, done=True, done_reason='stop', response=json.dumps(inner))
    return state, req, body, args, raw


@pytest.mark.parametrize('role', FIELDS)
def test_exact_wire_and_council_review(role):
    state, req, body, args, raw = setup(role)
    wire = json.loads(body)
    assert wire['stream'] is False and wire['think'] is False and wire['keep_alive'] == 0
    assert wire['options'] == {'temperature': 0, 'num_predict': 2048}
    assert PACK in wire['prompt'] and SERVER in wire['prompt'] and pin(req) in wire['prompt']
    result = review_capture(enc(raw), req, body, state, **args)
    assert result['council_review']['role'] == role
    assert result['council_review']['model_manifest_sha256'] == PACK
    assert result['server_inventory_sha256'] == SERVER
    for key in ('server_authenticated', 'weights_attested', 'inference_verified',
                'execution_authority', 'paper_orders_enabled', 'live_orders_enabled'):
        assert result[key] is False


@pytest.mark.parametrize('change', [dict(digest='c' * 64), dict(name='other'), dict(model='other')])
def test_inventory_alias_or_digest_mismatch(change):
    with pytest.raises(ValueError):
        require_inventory_pin(tags(**change), model=MODEL, inventory_sha256=SERVER)


def test_inventory_duplicates_and_limits():
    row = json.loads(tags())['models'][0]
    for raw in (enc({'models': [row, row]}), b'{"models":[],"models":[]}',
                b' ' * 65537, b'{"models":[{"name":"qwen3:4b","model":"qwen3:4b","digest":1e999}]}'):
        with pytest.raises(ValueError):
            require_inventory_pin(raw, model=MODEL, inventory_sha256=SERVER)


@pytest.mark.parametrize('change', [dict(done=False), dict(done=1), dict(done_reason='length'),
    dict(model='qwen3:14b'), dict(thinking='hidden'), dict(tool_calls=[]), dict(eval_count=2049),
    dict(eval_count=True), dict(response='x' * 16385)])
def test_invalid_wire_reply(change):
    state, req, body, args, raw = setup()
    raw.update(change)
    with pytest.raises(ValueError):
        review_capture(enc(raw), req, body, state, **args)


@pytest.mark.parametrize('change', [dict(inventory_after=tags(digest='c' * 64)),
    dict(inventory_before=tags(digest='c' * 64)), dict(inventory_sha256='c' * 64),
    dict(model_manifest_sha256='c' * 64), dict(body_sha256='c' * 64), dict(now=1301),
    dict(attempt=2), dict(model='qwen3:14b')])
def test_cross_scope_and_inventory_replay(change):
    state, req, body, args, raw = setup()
    args.update(change)
    with pytest.raises(ValueError):
        review_capture(enc(raw), req, body, state, **args)


def test_resealed_body_and_changed_scope_rejected():
    state, req, body, args, raw = setup()
    altered = json.loads(body)
    altered['options']['num_predict'] = 99999
    altered = enc(altered)
    with pytest.raises(ValueError):
        review_capture(enc(raw), req, altered, state, **{**args, 'body_sha256': pin(altered)})
    changed = copy.deepcopy(state)
    changed['fields']['liquidity']['sha256'] = 'd' * 64
    with pytest.raises(ValueError):
        review_capture(enc(raw), req, body, changed, **args)


def test_inner_response_cannot_grant_authority_or_forge_evidence():
    state, req, body, args, raw = setup()
    inner = json.loads(raw['response'])
    for change in (dict(order=None), dict(verdict='BUY'), dict(findings=[{
            'field': 'liquidity', 'reason': 'REQUIRES_VERIFICATION', 'sha256': 'd' * 64}])):
        with pytest.raises(ValueError):
            review_capture(enc({**raw, 'response': json.dumps({**inner, **change})}), req, body, state, **args)


@pytest.mark.parametrize('change', [dict(approved=1), dict(halted=True), dict(halted=None)])
def test_prepare_and_review_require_consent(change):
    state, req, body, args, raw = setup()
    prepare_args = {k: args[k] for k in ('role', 'model', 'model_manifest_sha256', 'inventory_sha256',
                                         'attempt', 'now', 'approved', 'halted')}
    with pytest.raises(PermissionError):
        prepare_generate(state, **{**prepare_args, **change})
    with pytest.raises(PermissionError):
        review_capture(enc(raw), req, body, state, **{**args, **change})


def http(body, status=b'200 OK', extra=b'', declared=None):
    return (b'HTTP/1.1 ' + status + b'\r\nContent-Type: application/json\r\nContent-Length: '
            + str(len(body) if declared is None else declared).encode() + b'\r\n' + extra + b'\r\n' + body)


class Stream:
    def __init__(self, data, peer=('127.0.0.1', 11434)):
        self.data = data
        self.peer = peer
        self.closed = False
        self.sent = []
        self.address = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.closed = True

    def settimeout(self, seconds):
        assert 0 < seconds <= 0.2

    def connect(self, address):
        self.address = address

    def getpeername(self):
        return self.peer

    def sendall(self, raw):
        self.sent.append(raw)

    def recv(self, amount):
        n = min(amount, 17)
        raw, self.data = self.data[:n], self.data[n:]
        return raw


def inspect(**kw):
    args = dict(model=MODEL, inventory_sha256=SERVER, approved=True, halt_check=lambda: False)
    return inventory.inspect_loopback(**{**args, **kw})


def test_fixed_loopback_inventory_request(monkeypatch):
    stream = Stream(http(tags()))
    def factory(family, kind, protocol):
        assert family == inventory.socket.AF_INET and kind == inventory.socket.SOCK_STREAM
        assert protocol == inventory.socket.IPPROTO_TCP
        return stream
    monkeypatch.setattr(inventory.socket, 'socket', factory)
    result = inspect()
    assert stream.address == ('127.0.0.1', 11434) and stream.closed
    assert len(stream.sent) == 1 and stream.sent[0].startswith(b'GET /api/tags HTTP/1.1\r\n')
    assert result['inventory_pin_matched'] and not result['execution_authority']
    assert not result['weights_attested']


@pytest.mark.parametrize('wire', [http(tags(), status=b'302 Found'),
    http(tags(), extra=b'Content-Length: 10\r\n'), http(tags(), extra=b'Transfer-Encoding: chunked\r\n'),
    http(tags(), extra=b'Content-Encoding: gzip\r\n'), http(tags(), extra=b'Location: /elsewhere\r\n'),
    http(tags(), declared=65537), http(tags(), declared=1), http(tags(), declared=10000),
    http(tags()) + b'x', http(tags(digest='c' * 64)), b'x' * 8192])
def test_inventory_rejects_bad_framing_and_pins(monkeypatch, wire):
    stream = Stream(wire)
    monkeypatch.setattr(inventory.socket, 'socket', lambda *_: stream)
    with pytest.raises(ValueError):
        inspect()
    assert stream.closed and len(stream.sent) == 1


def test_no_socket_before_consent_and_halt(monkeypatch):
    monkeypatch.setattr(inventory.socket, 'socket', lambda *_: pytest.fail('unexpected socket'))
    for change in (dict(approved=False), dict(approved=1), dict(halt_check=lambda: None),
                   dict(halt_check=lambda: True)):
        with pytest.raises(PermissionError):
            inspect(**change)
    with pytest.raises(ValueError):
        inspect(model='unapproved:latest')


def test_peer_rejection_and_mid_read_halt(monkeypatch):
    stream = Stream(http(tags()), ('192.0.2.1', 11434))
    monkeypatch.setattr(inventory.socket, 'socket', lambda *_: stream)
    with pytest.raises(PermissionError):
        inspect()
    assert stream.closed and not stream.sent
    stream = Stream(http(tags()))
    states = iter([False] * 7 + [True])
    with pytest.raises(PermissionError):
        inspect(halt_check=lambda: next(states))
    assert stream.closed


def test_absolute_deadline_before_socket(monkeypatch):
    ticks = iter([0, 6])
    monkeypatch.setattr(inventory.time, 'monotonic', lambda: next(ticks))
    monkeypatch.setattr(inventory.socket, 'socket', lambda *_: pytest.fail('unexpected socket'))
    with pytest.raises(TimeoutError):
        inspect()
