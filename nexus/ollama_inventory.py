"""Explicit fixed IPv4 Ollama inventory read, no generate or remote endpoint.

Conservative Content-Length-only HTTP subset. Caller owns the trusted halt
callback; loopback is not server authentication. No automatic invocation.
"""
import re
import socket
import time

from .ollama_advisory_wire import MAX_WIRE_BYTES, _model, require_inventory_pin

_REQUEST = (b'GET /api/tags HTTP/1.1\r\nHost: 127.0.0.1:11434\r\n'
            b'Accept: application/json\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n')
_MAX_HEADER = 8192
_TOKEN = re.compile(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_JSON = re.compile(rb'application/json(?:[ \t]*;[ \t]*charset[ \t]*=[ \t]*utf-8)?', re.I)


def _length(header):
    rows = header.split(b'\r\n')
    if not re.fullmatch(rb'HTTP/1\.[01] 200(?: [\x20-\x7e]*)?', rows[0]) or len(rows) > 65:
        raise ValueError('invalid inventory HTTP status or headers')
    fields = {}
    for row in rows[1:]:
        name, colon, value = row.partition(b':')
        name = name.lower()
        if (not colon or not _TOKEN.fullmatch(name) or name in fields
                or len(name) > 128 or len(value) > 1024
                or any(c != 9 and not 32 <= c <= 126 for c in value)):
            raise ValueError('invalid inventory HTTP header')
        fields[name] = value.strip(b' \t')
    if (set(fields) & {b'transfer-encoding', b'location', b'content-range', b'trailer', b'upgrade'}
            or fields.get(b'content-encoding', b'identity').lower() != b'identity'
            or not _JSON.fullmatch(fields.get(b'content-type', b''))):
        raise ValueError('unsupported inventory HTTP framing')
    length = fields.get(b'content-length', b'')
    if not re.fullmatch(rb'[1-9][0-9]{0,4}', length) or int(length) > MAX_WIRE_BYTES:
        raise ValueError('invalid inventory HTTP body length')
    return int(length)


def inspect_loopback(*, model, inventory_sha256, approved, halt_check, timeout_seconds=5):
    """One explicitly authorized GET; return only a bounded pin-match receipt."""
    if approved is not True:
        raise PermissionError('inventory consent required')
    _model(model, inventory_sha256)
    if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 5:
        raise ValueError('invalid inventory deadline')
    deadline = time.monotonic() + timeout_seconds

    def remaining():
        try:
            running = halt_check() is False
        except Exception:
            running = False
        left = deadline - time.monotonic()
        if not running:
            raise PermissionError('inventory halted or unknown')
        if left <= 0:
            raise TimeoutError('inventory deadline')
        return min(left, 0.2)

    remaining()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP) as stream:
        stream.settimeout(remaining())
        stream.connect(('127.0.0.1', 11434))
        remaining()
        if stream.getpeername() != ('127.0.0.1', 11434):
            raise PermissionError('unexpected inventory peer')
        stream.settimeout(remaining())
        stream.sendall(_REQUEST)
        remaining()

        def read(amount):
            while True:
                stream.settimeout(remaining())
                try:
                    block = stream.recv(amount)
                except TimeoutError:
                    continue
                remaining()
                if type(block) is not bytes or len(block) > amount:
                    raise ValueError('invalid inventory stream read')
                return block

        buf = bytearray()
        marker = b'\r\n\r\n'
        while marker not in buf:
            if len(buf) >= _MAX_HEADER:
                raise ValueError('inventory HTTP header budget')
            block = read(min(1024, _MAX_HEADER - len(buf)))
            if not block:
                raise ValueError('incomplete inventory HTTP header')
            buf.extend(block)
        header, _, initial = bytes(buf).partition(marker)
        length = _length(header)
        body = bytearray(initial)
        if len(body) > length:
            raise ValueError('inventory HTTP trailing data')
        while len(body) < length:
            block = read(min(8192, length - len(body)))
            if not block:
                raise ValueError('incomplete inventory HTTP body')
            body.extend(block)
        if read(1):
            raise ValueError('inventory HTTP trailing data')
        remaining()
        pin = require_inventory_pin(bytes(body), model=model, inventory_sha256=inventory_sha256)
        remaining()
    remaining()
    return {'schema': 'nexus-operative-loopback-inventory-v1', 'model': model,
            'server_inventory_sha256': pin, 'inventory_pin_matched': True,
            'server_authenticated': False, 'weights_attested': False,
            'inference_verified': False, 'execution_authority': False,
            'paper_orders_enabled': False, 'live_orders_enabled': False}
