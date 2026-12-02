"""Explicit single-attempt paper Activity SSE transport.

The callable in this module opens only the fixed Alpaca paper Activity SSE
``since_id`` target and returns the aggregate result of the existing strict
wire review.  It never retries, reconnects, advances a cursor, stores a
credential, applies a ledger entry, or submits an order.
"""
from contextlib import contextmanager, nullcontext
import math
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import UUID

from nexus import alpaca_activity_sse_wire_review as wire
from nexus.broker_lookup_policy import retry_after_seconds


POLICY = 'nexus.explicit-alpaca-paper-activity-sse-transport.v1'
REQUEST_TIMEOUT = 4
TOTAL_SECONDS = 20
READ_SIZE = 64 * 1024
MIN_DATA_FRAMES = 2
_CREDENTIAL = re.compile(r'[A-Za-z0-9_-]{16,256}')
LIMITATIONS = ('Supplied finite response bytes and metadata only. No socket, '
    'TLS, DNS, authentication, credential, provider, heartbeat clock, stream '
    'entitlement, reconnect, backoff, cursor write, source attestation, '
    'complete delivery, fee coverage, holds, settlement, spendable funds, '
    'ledger, routing, live trading or release approval. A slow-consumer or '
    'internal-error comment requires separate reconnect review and can never '
    'authorize a cursor checkpoint. The transport performed one explicitly '
    'authorized bounded GET; it did not retry, reconnect, back off, write a '
    'cursor or grant trading, funding, routing or release authority.')


class ActivitySSETransportError(ValueError):
    """Fixed diagnostics only; never echo credentials or response bytes."""

    def __init__(self, code, *, provider_retry_after_seconds=0):
        super().__init__('ALPACA_ACTIVITY_SSE_TRANSPORT_' + code)
        self.code = code
        self.provider_retry_after_seconds = provider_retry_after_seconds


def _fail(code, *, provider_retry_after_seconds=0):
    raise ActivitySSETransportError(code,
        provider_retry_after_seconds=provider_retry_after_seconds) from None


def _close_unentered_response(response):
    """Close one opened response that never entered its normal scope.

    Ordinary cleanup detail must not replace the fixed failure that prevented
    response admission. Process-control signals remain independently visible.
    """
    try:
        closer = getattr(response, 'close', None)
        if callable(closer):
            closer()
            return
        exit_response = getattr(response, '__exit__', None)
        if callable(exit_response):
            exit_response(None, None, None)
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception:
        pass


@contextmanager
def _response_context(response):
    """Preserve response context semantics and clean up failed admission."""
    try:
        response.__enter__()
    except BaseException:
        _close_unentered_response(response)
        raise
    try:
        yield response
    except BaseException as error:
        try:
            response.__exit__(type(error), error, error.__traceback__)
        except (KeyboardInterrupt, SystemExit):
            raise
        except Exception:
            pass
        # A response implementation must not suppress or replace the fixed
        # safety failure that ended the bounded read.  Suppression here could
        # otherwise continue with partially initialized review state, while
        # an ordinary cleanup exception could disclose private provider
        # detail.  Process-control signals from cleanup remain visible.
        raise
    else:
        response.__exit__(None, None, None)


def _retry_after(headers):
    """Return one bounded header value without retaining or echoing it."""
    try:
        values = (headers.get_all('Retry-After')
            if hasattr(headers, 'get_all') else [headers.get('Retry-After')])
    except (AttributeError, TypeError):
        _fail('HTTP_STATUS_REVIEW')
    if len(values) != 1 or values[0] is None:
        _fail('HTTP_STATUS_REVIEW')
    value = values[0]
    if (type(value) is not str or len(value) > 128 or not value.isascii() or
            '\r' in value or '\n' in value):
        _fail('HTTP_STATUS_REVIEW')
    return value


def _http_failure(status, headers, response_url, target, evaluated_at):
    """Classify exact provider-directed 429/503 delays as retryable."""
    if response_url != target or type(status) is not int:
        _fail('HTTP_STATUS_REVIEW')
    if status not in (429, 503):
        _fail('HTTP_STATUS_REVIEW')
    try:
        delay = retry_after_seconds(_retry_after(headers),
            evaluated_at=evaluated_at)
    except (ValueError, TypeError, OverflowError, OSError):
        _fail('HTTP_STATUS_REVIEW')
    if type(delay) is not int or delay <= 0:
        _fail('HTTP_STATUS_REVIEW')
    _fail('RATE_LIMITED' if status == 429 else 'SERVICE_UNAVAILABLE',
        provider_retry_after_seconds=delay)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A redirect response is already open but is never admitted to normal
        # response scope. Cleanup must not replace the fixed denial or expose
        # private response detail. Process-control signals remain visible.
        _close_unentered_response(fp)
        _fail('REDIRECT_DENIED')


def _complete_segment(body, content_length):
    if content_length is not None:
        return len(body) == content_length
    normalized = bytes(body).replace(b'\r\n', b'\n')
    if not normalized.endswith(b'\n\n'):
        return False
    return sum(line.startswith(b'data:') for line in normalized.splitlines()) >= MIN_DATA_FRAMES


def _headers(response):
    try:
        content_type = response.headers.get('Content-Type', '')
        encoding = response.headers.get('Content-Encoding', 'identity')
        length = response.headers.get('Content-Length')
    except (AttributeError, TypeError):
        _fail('HEADERS_INVALID')
    if type(content_type) is not str or type(encoding) is not str:
        _fail('HEADERS_INVALID')
    parsed_length = None
    if length is not None:
        if type(length) is not str or re.fullmatch(r'[0-9]{1,8}', length) is None:
            _fail('CONTENT_LENGTH_INVALID')
        parsed_length = int(length)
        if not 1 <= parsed_length <= wire.MAX_BYTES:
            _fail('BODY_CAP')
    return {
        'Content-Type': content_type,
        'Content-Encoding': encoding,
    }, parsed_length


def _account_id(value):
    if type(value) is not str or len(value) != 36:
        _fail('ACCOUNT_ID_INVALID')
    try:
        normalized = str(UUID(value))
    except ValueError:
        _fail('ACCOUNT_ID_INVALID')
    if normalized != value:
        _fail('ACCOUNT_ID_INVALID')
    return normalized


def _collect_once(api_key, api_secret, *, expected_account_id, since_id,
        confirm_read_only_paper=False, opener=None, wall_clock=time.time,
        elapsed_clock=time.monotonic, permission_check=None,
        emergency_stop_check=None, credential_check=None,
        private_events=False, pre_open_check=None, pre_open_guard=None):
    """Read one bounded finite segment for aggregate or private composition.

    ``opener`` is an injected test seam.  Without it, proxies are disabled and
    redirects are denied.  The independent checks are sampled before and after
    opening, each read, and the final review.  Any non-``True`` permission or
    credential result, or any non-``False`` emergency-stop result, fails closed.
    """
    if confirm_read_only_paper is not True:
        _fail('EXPLICIT_AUTHORIZATION_REQUIRED')
    if any(type(value) is not str or _CREDENTIAL.fullmatch(value) is None
            for value in (api_key, api_secret)):
        _fail('CREDENTIAL_FORMAT_INVALID')
    account_id = _account_id(expected_account_id)
    target = wire.activity_url(since_id)
    if not all(callable(item) for item in (wall_clock, elapsed_clock,
            permission_check, emergency_stop_check, credential_check)):
        _fail('CHECK_INVALID')
    if pre_open_check is not None and not callable(pre_open_check):
        _fail('CHECK_INVALID')
    if pre_open_guard is not None and not callable(pre_open_guard):
        _fail('CHECK_INVALID')
    injected = opener is not None
    reader = opener or build_opener(ProxyHandler({}), _NoRedirect())
    started = previous = None

    def checkpoint():
        nonlocal started, previous
        try:
            if permission_check() is not True:
                _fail('PERMISSION_REVOKED')
            if emergency_stop_check() is not False:
                _fail('EMERGENCY_STOP_ACTIVE')
            if credential_check() is not True:
                _fail('CREDENTIALS_CHANGED')
            current = (wall_clock(), elapsed_clock())
        except ActivitySSETransportError:
            raise
        except Exception:
            _fail('CHECK_FAILED')
        if any(type(value) not in (int, float) or not math.isfinite(value) or
                not 0 <= value <= 1e12 for value in current):
            _fail('CLOCK_INVALID')
        if started is None:
            started = current
        if previous is not None and any(now < prior
                for now, prior in zip(current, previous)):
            _fail('CLOCK_REGRESSION')
        if abs((current[0] - started[0]) -
                (current[1] - started[1])) > 2:
            _fail('CLOCK_DISCONTINUITY')
        elapsed = current[1] - started[1]
        if elapsed >= TOTAL_SECONDS:
            _fail('TIME_BUDGET')
        previous = current
        return max(0.001, min(REQUEST_TIMEOUT, TOTAL_SECONDS - elapsed))

    timeout = checkpoint()
    chunks = []
    response = None
    try:
        try:
            guard = (nullcontext() if pre_open_guard is None else
                pre_open_guard())
            with guard:
                # Guard acquisition and its ownership proof may block while
                # permission, the independent stop or credentials change.
                # Refresh every control and the bounded request timeout while
                # the lease is held, then leave the caller's crossed durable
                # proof as the last local decision before provider IO.
                if pre_open_guard is not None:
                    timeout = checkpoint()
                # Keep the caller's bounded ownership lease across both the
                # final durable proof and the actual provider-open call.
                # Cooperating cursor writers use the same lease and cannot
                # commit in the former sample-to-open interval.
                if pre_open_check is not None:
                    try:
                        if pre_open_check() is not True:
                            _fail('PRE_OPEN_REVOKED')
                    except ActivitySSETransportError:
                        raise
                    except Exception:
                        _fail('PRE_OPEN_CHECK_FAILED')
                request = Request(target, method='GET', headers={
                    'APCA-API-KEY-ID': api_key,
                    'APCA-API-SECRET-KEY': api_secret,
                    'Accept': 'text/event-stream',
                    'Accept-Encoding': 'identity',
                    'Cache-Control': 'no-cache',
                    'User-Agent': 'NexusOperativePaperActivitySSE/0.x',
                })
                response = reader.open(request, timeout=timeout)
        except BaseException:
            # ``open`` can succeed before a guard's exit proof fails. Close
            # that unentered response deterministically so a failed ownership
            # release cannot leak the bounded connection. Preserve process
            # control signals from cleanup; suppress only ordinary close
            # detail in favor of the original fixed public diagnostic.
            if response is not None:
                _close_unentered_response(response)
            raise
        with _response_context(response):
            # The lease is intentionally released once the single request has
            # opened. Later cursor changes are still caught by the existing
            # post-IO exact-head and checkpoint admission proofs.
            checkpoint()
            if response.geturl() != target:
                _fail('RESPONSE_URL_CHANGED')
            if type(response.status) is not int or response.status != 200:
                _http_failure(response.status, response.headers,
                    response.geturl(), target, previous[0])
            response_headers, content_length = _headers(response)
            # Reuse the strict metadata grammar before reading any body bytes.
            try:
                wire._headers(response_headers)
            except wire.ActivitySSEWireReviewError:
                _fail('RESPONSE_METADATA_INVALID')
            read = getattr(response, 'read1', None)
            if not callable(read):
                read = getattr(response, 'read', None)
            if not callable(read):
                _fail('BODY_INVALID')
            total = 0
            body = bytearray()
            while not _complete_segment(body, content_length):
                if len(chunks) >= wire.MAX_CHUNKS:
                    _fail('CHUNK_CAP')
                checkpoint()
                chunk = read(min(READ_SIZE, wire.MAX_BYTES + 1 - total))
                checkpoint()
                if type(chunk) is not bytes:
                    _fail('BODY_INVALID')
                if not chunk:
                    _fail('SEGMENT_INCOMPLETE')
                total += len(chunk)
                if total > wire.MAX_BYTES:
                    _fail('BODY_CAP')
                chunks.append(chunk)
                body.extend(chunk)
            if content_length is not None and total != content_length:
                _fail('CONTENT_LENGTH_CHANGED')
            checkpoint()
            review_call = wire._review_private if private_events else wire.review
            reviewed = review_call(chunks, expected_account_id=account_id,
                since_id=since_id, response_url=response.geturl(),
                response_status=response.status,
                response_headers=response_headers)
            events = None
            if private_events:
                reviewed, events = reviewed
            checkpoint()
    except ActivitySSETransportError:
        raise
    except wire.ActivitySSEWireReviewError:
        _fail('WIRE_REVIEW_FAILED')
    except ValueError as error:
        # The coordinator's ownership implementation is intentionally hidden
        # behind a callable seam. Its fixed local-store diagnostics must not
        # become a retryable provider failure or expose implementation detail.
        if str(error).startswith(
                'ALPACA_ACTIVITY_SSE_CURSOR_STORE_OWNER_'):
            _fail('PRE_OPEN_GUARD_FAILED')
        _fail('TRANSPORT_FAILED')
    except HTTPError as error:
        try:
            checkpoint()
            _http_failure(error.code, error.headers, error.geturl(), target,
                previous[0])
        finally:
            # ``HTTPError`` is also the unentered response. Its cleanup must
            # not replace the fixed status classification or discard a
            # provider-directed bounded delay. Process-control signals remain
            # independently visible through the shared cleanup helper.
            _close_unentered_response(error)
    except (TimeoutError, URLError, OSError):
        _fail('TRANSPORT_UNAVAILABLE')
    except Exception:
        _fail('TRANSPORT_FAILED')
    result = dict(reviewed, mode='EXPLICIT_ALPACA_ACTIVITY_SSE_TRANSPORT',
        transport_policy=POLICY,
        source='INJECTED_UNATTESTED' if injected else 'PAPER_HTTPS_READS',
        explicit_authorization=True, single_get_attempt=True,
        bounded_segment_complete=True, stream_opened=True,
        actual_provider_access=not injected,
        actual_stream_connection=not injected,
        actual_vault_access=False, automatic_retry=False,
        automatic_reconnect_performed=False, cursor_written=False,
        ledger_applied=False, ready_for_routing=False,
        live_orders_enabled=False, money_movement_enabled=False,
        release_approved=False,
        limitations=LIMITATIONS)
    return (result, events) if private_events else result


def collect_once(api_key, api_secret, *, expected_account_id, since_id,
        confirm_read_only_paper=False, opener=None, wall_clock=time.time,
        elapsed_clock=time.monotonic, permission_check=None,
        emergency_stop_check=None, credential_check=None):
    """Read one bounded finite segment and return aggregate review evidence."""
    return _collect_once(api_key, api_secret,
        expected_account_id=expected_account_id, since_id=since_id,
        confirm_read_only_paper=confirm_read_only_paper, opener=opener,
        wall_clock=wall_clock, elapsed_clock=elapsed_clock,
        permission_check=permission_check,
        emergency_stop_check=emergency_stop_check,
        credential_check=credential_check)


def _collect_once_private(api_key, api_secret, **options):
    """Internal transport seam returning raw events for private composition."""
    return _collect_once(api_key, api_secret, private_events=True, **options)


def fixture_report():
    """Injected aggregate-only transport fixture with zero provider access."""
    import io
    import json
    from email.message import Message
    from nexus.alpaca_activity_sse_review import _event
    from nexus.alpaca_paper_contract import canonical

    account = '01234567-89ab-cdef-0123-456789abcdef'
    cursor = '01K00000000000000000000001'
    rows = [
        _event(cursor, '11111111-1111-1111-1111-111111111111', 'TRD'),
        _event('01K00000000000000000000002',
            '22222222-2222-2222-2222-222222222222', 'FEE'),
    ]
    raw = (':heartbeat\n\n' + ''.join('data: ' + canonical(row) + '\n\n'
        for row in rows)).encode()

    class Response:
        status = 200
        headers = {'Content-Type': 'text/event-stream; charset=utf-8'}
        def __init__(self, target):
            self.target = target
            self.body = io.BytesIO(raw)
            self.closed = False
        def __enter__(self): return self
        def __exit__(self, *args): self.closed = True
        def geturl(self): return self.target
        def read(self, size): return self.body.read(min(size, 73))

    class Opener:
        def __init__(self): self.requests = []; self.response = None
        def open(self, request, timeout):
            self.requests.append((request, timeout))
            self.response = Response(request.full_url)
            return self.response

    opener = Opener()
    result = collect_once('fixture_key_only_123', 'fixture_secret_only_123',
        expected_account_id=account, since_id=cursor,
        confirm_read_only_paper=True, opener=opener,
        wall_clock=lambda: 1000, elapsed_clock=lambda: 50,
        permission_check=lambda: True,
        emergency_stop_check=lambda: False,
        credential_check=lambda: True)
    class SuppressingFailureResponse(Response):
        status = 204
        def __exit__(self, *args):
            self.closed = True
            return True
    class SuppressingFailureOpener(Opener):
        def open(self, request, timeout):
            self.requests.append((request, timeout))
            self.response = SuppressingFailureResponse(request.full_url)
            return self.response
    suppressing_opener = SuppressingFailureOpener()
    suppressing_code = None
    try:
        collect_once('fixture_key_only_123', 'fixture_secret_only_123',
            expected_account_id=account, since_id=cursor,
            confirm_read_only_paper=True, opener=suppressing_opener,
            wall_clock=lambda: 1000, elapsed_clock=lambda: 50,
            permission_check=lambda: True,
            emergency_stop_check=lambda: False,
            credential_check=lambda: True)
    except ActivitySSETransportError as error:
        suppressing_code = str(error)
    class EntryFailureResponse(Response):
        def __enter__(self):
            raise RuntimeError('private response admission detail')
        def close(self):
            self.closed = True
    class EntryFailureOpener(Opener):
        def open(self, request, timeout):
            self.requests.append((request, timeout))
            self.response = EntryFailureResponse(request.full_url)
            return self.response
    entry_opener = EntryFailureOpener()
    entry_code = None
    try:
        collect_once('fixture_key_only_123', 'fixture_secret_only_123',
            expected_account_id=account, since_id=cursor,
            confirm_read_only_paper=True, opener=entry_opener,
            wall_clock=lambda: 1000, elapsed_clock=lambda: 50,
            permission_check=lambda: True,
            emergency_stop_check=lambda: False,
            credential_check=lambda: True)
    except ActivitySSETransportError as error:
        entry_code = str(error)
    class CloseFailureHTTPError(HTTPError):
        closed = False
        def close(self):
            self.closed = True
            raise RuntimeError('private HTTP cleanup detail')
    class HTTPFailureOpener(Opener):
        def open(self, request, timeout):
            self.requests.append((request, timeout))
            headers = Message()
            headers['Retry-After'] = '120'
            self.response = CloseFailureHTTPError(request.full_url, 429,
                'private HTTP reason', headers, None)
            raise self.response
    http_opener = HTTPFailureOpener()
    http_code = None
    http_delay = None
    try:
        collect_once('fixture_key_only_123', 'fixture_secret_only_123',
            expected_account_id=account, since_id=cursor,
            confirm_read_only_paper=True, opener=http_opener,
            wall_clock=lambda: 1000, elapsed_clock=lambda: 50,
            permission_check=lambda: True,
            emergency_stop_check=lambda: False,
            credential_check=lambda: True)
    except ActivitySSETransportError as error:
        http_code = str(error)
        http_delay = error.provider_retry_after_seconds
    class RedirectCloseFailure:
        closed = False
        def close(self):
            self.closed = True
            raise RuntimeError('private redirect cleanup detail')
    redirect_response = RedirectCloseFailure()
    redirect_code = None
    try:
        _NoRedirect().redirect_request(None, redirect_response, 302,
            'private redirect reason', {}, 'https://example.invalid')
    except ActivitySSETransportError as error:
        redirect_code = str(error)

    def late_pre_open_veto_is_network_silent(failure, expected_code):
        late_opener = Opener()
        state = {'permission': True, 'stop': False, 'credential': True}

        @contextmanager
        def acquire_guard_then_revoke():
            state[failure] = failure == 'stop'
            yield

        observed_code = None
        try:
            _collect_once('fixture_key_only_123',
                'fixture_secret_only_123', expected_account_id=account,
                since_id=cursor, confirm_read_only_paper=True,
                opener=late_opener, wall_clock=lambda: 1000,
                elapsed_clock=lambda: 50,
                permission_check=lambda: state['permission'],
                emergency_stop_check=lambda: state['stop'],
                credential_check=lambda: state['credential'],
                pre_open_guard=acquire_guard_then_revoke,
                pre_open_check=lambda: True)
        except ActivitySSETransportError as error:
            observed_code = str(error)
        return (observed_code ==
            'ALPACA_ACTIVITY_SSE_TRANSPORT_' + expected_code and
            not late_opener.requests)

    def late_pre_open_time_budget_is_network_silent():
        late_opener = Opener()
        wall_values = iter((1000, 1020))
        elapsed_values = iter((50, 70))

        @contextmanager
        def acquire_guard_after_budget_expires():
            yield

        observed_code = None
        try:
            _collect_once('fixture_key_only_123',
                'fixture_secret_only_123', expected_account_id=account,
                since_id=cursor, confirm_read_only_paper=True,
                opener=late_opener, wall_clock=lambda: next(wall_values),
                elapsed_clock=lambda: next(elapsed_values),
                permission_check=lambda: True,
                emergency_stop_check=lambda: False,
                credential_check=lambda: True,
                pre_open_guard=acquire_guard_after_budget_expires,
                pre_open_check=lambda: True)
        except ActivitySSETransportError as error:
            observed_code = str(error)
        return (observed_code ==
            'ALPACA_ACTIVITY_SSE_TRANSPORT_TIME_BUDGET' and
            not late_opener.requests)

    request, timeout = opener.requests[0]
    encoded = json.dumps(result, sort_keys=True)
    checks = dict(
        exact_single_get=request.get_method() == 'GET' and request.data is None
            and len(opener.requests) == 1,
        fixed_activity_target=request.full_url == wire.activity_url(cursor),
        fixed_stream_headers=request.get_header('Accept') == 'text/event-stream'
            and request.get_header('Accept-encoding') == 'identity',
        bounded_segment_reviewed=result['bounded_segment_complete']
            and result['events_reviewed'] == 2 and 0 < timeout <= REQUEST_TIMEOUT,
        injected_response_closed=opener.response.closed,
        failed_scope_cleanup_preserves_failure=suppressing_code ==
            'ALPACA_ACTIVITY_SSE_TRANSPORT_HTTP_STATUS_REVIEW'
            and len(suppressing_opener.requests) == 1
            and suppressing_opener.response.closed
            and suppressing_opener.response.body.tell() == 0,
        failed_entry_response_closed=entry_code ==
            'ALPACA_ACTIVITY_SSE_TRANSPORT_TRANSPORT_FAILED'
            and len(entry_opener.requests) == 1
            and entry_opener.response.closed
            and entry_opener.response.body.tell() == 0,
        failed_http_cleanup_preserves_backoff=http_code ==
            'ALPACA_ACTIVITY_SSE_TRANSPORT_RATE_LIMITED'
            and http_delay == 120
            and len(http_opener.requests) == 1
            and http_opener.response.closed,
        failed_redirect_cleanup_preserves_denial=redirect_code ==
            'ALPACA_ACTIVITY_SSE_TRANSPORT_REDIRECT_DENIED'
            and redirect_response.closed,
        late_pre_open_safety_vetoes_network_silent=all(
            late_pre_open_veto_is_network_silent(failure, expected)
            for failure, expected in (
                ('permission', 'PERMISSION_REVOKED'),
                ('stop', 'EMERGENCY_STOP_ACTIVE'),
                ('credential', 'CREDENTIALS_CHANGED'))),
        late_pre_open_time_budget_network_silent=
            late_pre_open_time_budget_is_network_silent(),
        no_identifier_or_credential_echo=all(token not in encoded for token in
            (account, cursor, 'fixture_key_only_123', 'fixture_secret_only_123',
             '11111111', '22222222')),
        no_automatic_continuation=not result['automatic_retry']
            and not result['automatic_reconnect_performed']
            and not result['cursor_written'],
        output_never_authoritative=all(result[key] is False for key in
            ('actual_provider_access', 'actual_vault_access', 'ledger_applied',
             'ready_for_routing', 'live_orders_enabled',
             'money_movement_enabled', 'release_approved')),
    )
    return dict(source='SYNTHETIC_INJECTED_ACTIVITY_SSE_TRANSPORT_FIXTURE',
        passed=all(checks.values()), **checks,
        injected_get_requests=len(opener.requests),
        actual_provider_access=False, actual_vault_access=False,
        actual_stream_connection=False,
        ready_for_routing=False, live_orders_enabled=False,
        money_movement_enabled=False, release_approved=False)
