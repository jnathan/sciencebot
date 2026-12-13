"""The shared HTTP transport.

Every outbound application request goes through a Transport. It applies one
TransportPolicy to every request and redirect hop:

- One configured route, with no fallback. Environment proxy settings and
  NO_PROXY bypasses are ignored.
- Redirects are followed by this module, not by libcurl, so each target is
  checked against policy before anything is sent to it.
- A redirect to another origin never re-sends a request body, and the
  caller's headers do not follow it; only profile headers approved for
  forwarding do. When a redirect drops the body, body-describing headers are
  removed from every layer.
- Every error reports `sent`, which covers earlier hops of the same request.
- Credentials are attached per hop, only to their bound origin.
- TLS certificate validation is always on, against an explicitly chosen CA
  file that environment variables cannot replace.
- One overall deadline covers rate-limit waits and the whole redirect chain.
- Response size limits are enforced while data arrives, on every hop.
- Event records carry origins only, never paths, queries, headers or bodies.
"""

from __future__ import annotations

import functools
import inspect
import json as jsonlib
import math
import threading
import time
import types
import warnings
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping
from urllib.parse import urljoin

from curl_cffi import CurlOpt
from curl_cffi.const import CurlHttpVersion
from curl_cffi import requests as curl_requests
from curl_cffi.curl import CURL_WRITEFUNC_ERROR, CurlError

from .credentials import CredentialStore, merge_headers, validate_public_headers
from .errors import (
    DeadlineExceeded,
    PolicyViolation,
    RedirectLimitExceeded,
    ResponseTooLarge,
    RouteUnavailable,
    TransportError,
    UpstreamError,
)
from .policy import MIN_TIME_BUDGET, TransportPolicy, origin_of, safe_origin
from .profiles import API, TransportProfile
from .ratelimit import RateLimiter

REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
# A redirect hop with one of these methods and no body does not repeat the
# submission. Any other hop does, and is refused when it crosses origins or
# when the request uses refuse_replay.
REPLAY_FREE_METHODS = frozenset({"GET", "HEAD"})
# Headers describing a request body (RFC 9110 §15.4). Removed from every
# header layer once a redirect drops the body.
ENTITY_HEADERS = frozenset(
    {
        "content-type",
        "content-encoding",
        "content-language",
        "content-location",
        "content-length",
        "content-digest",
        "digest",
        "last-modified",
    }
)

# libcurl (8.23.0-IMPERSONATE) re-sends a request on its own in these
# observed cases (wire traces on loopback; the internal branch taken is not
# identified), and has no option to disable them:
#   1. a reused connection fails before any response arrives. Observed for
#      HTTP/1.1 keep-alive and for HTTP/2, where the server sent a GOAWAY
#      covering the stream, a GOAWAY below it, or simply closed;
#   2. on a fresh HTTP/2 connection: REFUSED_STREAM (RFC 9113 §8.7, "not
#      processed") or a GOAWAY whose last-stream-id is below the stream
#      (§6.8, "not processed"). A covering GOAWAY or a plain close on a fresh
#      connection was not resent.
# Only requests with one of these methods and no body may reuse a connection;
# every other request gets a fresh one, which removes case 1. refuse_replay
# makes every hop fresh. Only force_http1 removes case 2.
RECONNECT_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# libcurl error codes (CURLcode).
_E_COULDNT_RESOLVE_PROXY = 5
_E_COULDNT_RESOLVE_HOST = 6
_E_COULDNT_CONNECT = 7
_E_OPERATION_TIMEDOUT = 28
_E_SSL_CONNECT_ERROR = 35
_E_PEER_FAILED_VERIFICATION = 60
_E_FILESIZE_EXCEEDED = 63
_E_PROXY = 97
# Codes for failures that occur before an HTTP request is written: name
# resolution, TCP connect, the proxy handshake, or the TLS handshake. A code
# alone is not proof (libcurl can retry internally, and a reused connection
# skips these steps), so sent=False also requires libcurl to report zero
# request bytes for the transfer. Code 1 is excluded: libcurl also returns it
# for a non-HTTP reply after the request was written.
_FAILS_BEFORE_REQUEST = frozenset(
    {
        _E_COULDNT_RESOLVE_PROXY,
        _E_COULDNT_RESOLVE_HOST,
        _E_COULDNT_CONNECT,
        _E_SSL_CONNECT_ERROR,
        _E_PEER_FAILED_VERIFICATION,
        _E_PROXY,
    }
)


def _proven_unsent(exc: CurlError) -> bool:
    """True only with positive evidence that libcurl wrote no bytes of the
    destination request for this transfer.

    Evidence is a pre-request failure code plus a REQUEST_SIZE of exactly
    integer 0 on a response that curl_cffi populated from libcurl. In
    curl_cffi 0.17.1 the error path parses the response with getinfo and then
    sets `response.request`; a bare Response defaults request_size to 0, so
    without `request` a zero was never measured. This says nothing about
    proxy traffic: a proxy may have received CONNECT or a SOCKS request naming
    the destination.
    """
    code = int(getattr(exc, "code", 0) or 0)
    if code not in _FAILS_BEFORE_REQUEST:
        return False
    response = getattr(exc, "response", None)
    if getattr(response, "request", None) is None:
        return False
    size = getattr(response, "request_size", None)
    return type(size) is int and size == 0


def _is_async_callable(target: Any) -> bool:
    """Whether calling `target` returns a coroutine or async generator,
    judged statically. Unwraps functools.partial; reads __call__ with
    inspect.getattr_static so no application descriptor runs."""
    while type(target) is functools.partial:
        target = target.func
    if inspect.iscoroutinefunction(target) or inspect.isasyncgenfunction(target):
        return True
    if inspect.isfunction(target) or inspect.ismethod(target):
        return False
    call = inspect.getattr_static(type(target), "__call__", None)
    return inspect.iscoroutinefunction(call) or inspect.isasyncgenfunction(call)


def _require_sync_predicate(expect: Any) -> None:
    """Refuse, before dispatch, a predicate that cannot return a bool now.

    Detected statically: async functions, async generator functions, objects
    whose __call__ is either, and functools.partial chains around any of
    these. Not detected: synchronous wrappers (for example functools.wraps
    decorators) around async code, since a wrapper may legitimately convert
    the result; their coroutine result fails the bool check after dispatch.
    """
    if not callable(expect):
        raise TypeError("preflight expect must be a callable returning bool")
    if _is_async_callable(expect):
        raise TypeError("preflight expect must be synchronous; the transport does not await")


def _discard_awaitable(result: Any) -> None:
    """Close a directly returned native coroutine, so its body never runs and
    Python does not warn about it. Uses an exact type check, so an object
    merely claiming to be a coroutine (via __class__) is left alone. Nothing
    else is inspected: coroutines nested in containers or custom awaitables
    belong to the caller, and may be reported by Python as never awaited."""
    if type(result) is types.CoroutineType:
        result.close()


def _prepare_handle(curl_session: Any, fresh: bool) -> None:
    """Set the per-request connection policy on curl_cffi's per-thread handle.

    Relies on curl_cffi 0.17.1 internals: non-streaming requests run on the
    thread-local `Session.curl` handle; set_curl_options does not touch
    FRESH_CONNECT; the handle is reset after each request. Recheck on upgrade.
    """
    curl_session.curl.setopt(CurlOpt.FRESH_CONNECT, 1 if fresh else 0)

@dataclass(frozen=True)
class _Controls:
    """Per-request transmission controls; see TransportSession.request."""

    refuse_replay: bool = False
    force_http1: bool = False
    follow_redirects: bool = True


EventSink = Callable[[dict[str, Any]], None]


@dataclass
class Response:
    # url, headers and content are excluded from repr: they can carry
    # tokens, personal data or document text.
    url: str = field(repr=False)
    status: int
    headers: dict[str, str] = field(repr=False)
    content: bytes = field(repr=False)
    redirect_origins: list[str] = field(default_factory=list)
    elapsed: float = 0.0
    # True when the whole request, including Python-side processing and
    # event callbacks, took longer than the policy deadline. The result is
    # complete and kept; see TransportPolicy.deadline for what is bounded.
    late: bool = False

    def text(self, encoding: str = "utf-8") -> str:
        return self.content.decode(encoding, errors="replace")

    def json(self) -> Any:
        return jsonlib.loads(self.content)


class Transport:
    """Owns the policy, credentials and sessions. Create one per application.

    The policy and CA file are fixed for the transport's lifetime: they are
    read-only properties, and sessions bake policy values into libcurl
    options at creation. To change policy, create a new Transport.
    """

    def __init__(
        self,
        policy: TransportPolicy,
        credentials: CredentialStore | None = None,
        rate_limiter: RateLimiter | None = None,
        on_event: EventSink | None = None,
    ) -> None:
        policy.validate()
        rate_limiter = rate_limiter or RateLimiter()
        # Deadlines are computed on time.monotonic and libcurl timeouts run on
        # real time, so the limiter must measure the same clock.
        if rate_limiter.clock is not time.monotonic:
            raise ValueError("a Transport's rate limiter must use time.monotonic")
        self._policy = policy
        self._ca_bundle = policy.resolved_ca_bundle()
        self._credentials = credentials or CredentialStore()
        self._rate_limiter = rate_limiter
        self._on_event = on_event
        # Events lost because the sink raised (see _emit).
        self.dropped_events = 0
        self._sessions: dict[tuple[str, str], TransportSession] = {}
        self._lock = threading.Lock()

    @property
    def policy(self) -> TransportPolicy:
        return self._policy

    @property
    def ca_bundle(self) -> str:
        return self._ca_bundle

    def session(self, source: str, profile: TransportProfile = API) -> TransportSession:
        """Sessions (and their cookies) are isolated per source and profile.

        A profile name identifies one definition: asking for a session with a
        different profile under the same name is refused.
        """
        key = (source, profile.name)
        with self._lock:
            existing = self._sessions.get(key)
            if existing is None:
                existing = self._sessions[key] = TransportSession(self, source, profile)
            elif existing.profile != profile:
                raise PolicyViolation(f"profile {profile.name!r} redefined for source {source!r}")
            return existing

    def preflight(
        self,
        check_url: str,
        expect: Callable[[Response], bool],
        profile: TransportProfile = API,
    ) -> Response:
        """Verify the route works before starting work. Fails closed.

        `expect` must confirm route-specific evidence (for example the exit
        address reported by an operator-controlled endpoint). A 200 alone
        proves only reachability. It must be a synchronous callable returning
        a bool: a non-callable or an async function raises TypeError before
        anything is sent, and any other result fails closed.
        """
        _require_sync_predicate(expect)
        try:
            response = self.session("preflight", profile).get(check_url)
        except PolicyViolation:
            raise
        except TransportError as exc:
            error = RouteUnavailable(f"preflight failed: {type(exc).__name__}")
            error.sent = exc.sent
            raise error from exc
        # From here a response has arrived, so the request was delivered:
        # every failure reports sent=True. The whole post-response step
        # (calling the predicate, inspecting its result, closing a returned
        # coroutine) is guarded, so no exception from it can surface with a
        # default sent=False. Only `result is True` passes: the result is
        # never truth-tested and its __class__ is never consulted (type() and
        # `is` read the real type). Process-control exceptions
        # (KeyboardInterrupt, SystemExit) propagate.
        passed = False
        if response.status == 200:
            invalid: str | None = None
            try:
                result = expect(response)
                if type(result) is not bool:
                    invalid = type(result).__name__
                    _discard_awaitable(result)
                passed = result is True
            except Exception as exc:  # noqa: BLE001 - any predicate failure fails closed
                error = RouteUnavailable(f"preflight check raised {type(exc).__name__}")
                error.sent = True
                raise error from exc
            if invalid is not None:
                error = RouteUnavailable(f"preflight check returned {invalid}, not bool")
                error.sent = True
                raise error
        if not passed:
            error = RouteUnavailable(f"preflight check failed (status {response.status})")
            error.sent = True
            raise error
        return response

    def close(self) -> None:
        with self._lock:
            for session in self._sessions.values():
                session.close()
            self._sessions.clear()

    def _emit(self, record: dict[str, Any]) -> None:
        """Deliver an event on a best-effort basis.

        Events are diagnostics, not a ledger. A failing sink must not change
        the request's outcome: it could discard a completed result or replace
        the primary error and its delivery state. So a sink failure is
        counted in `dropped_events` and reported as a RuntimeWarning naming
        only the exception type. The warning is issued outside the except
        block, so it carries no chained sink exception, and any failure of
        the warning machinery itself (filters set to "error", a failing
        showwarning hook) is ignored. Process-control exceptions propagate.
        """
        if self._on_event is None:
            return
        failed: str | None = None
        try:
            self._on_event(record)
        except Exception as exc:  # noqa: BLE001 - diagnostics must not alter outcomes
            failed = type(exc).__name__
        if failed is None:
            return
        with self._lock:
            self.dropped_events += 1
        try:
            warnings.warn(
                f"transport event sink raised {failed}; event dropped",
                RuntimeWarning,
                stacklevel=2,
            )
        except Exception:  # noqa: BLE001 - see docstring
            pass


class TransportSession:
    def __init__(self, transport: Transport, source: str, profile: TransportProfile) -> None:
        self._transport = transport
        self.source = source
        self.profile = profile
        policy = transport.policy
        # Fixed per-session libcurl options. curl_cffi applies these after its
        # own per-request settings, so they cannot be overridden by a request.
        # verify is a path, so the backend does not consult CA environment
        # variables; TLS verification stays on.
        self._curl = curl_requests.Session(
            trust_env=False,
            verify=transport.ca_bundle,
            allow_redirects=False,
            max_redirects=0,
            impersonate=profile.impersonate,
            curl_options={
                CurlOpt.LOW_SPEED_LIMIT: 1,
                CurlOpt.LOW_SPEED_TIME: max(1, math.ceil(policy.read_inactivity_timeout)),
                CurlOpt.MAXFILESIZE_LARGE: policy.max_response_bytes,
                CurlOpt.PROTOCOLS_STR: "http,https",
                CurlOpt.REDIR_PROTOCOLS_STR: "http,https",
                CurlOpt.FOLLOWLOCATION: 0,
            },
        )

    def close(self) -> None:
        self._curl.close()

    def get(self, url: str, **kwargs: Any) -> Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> Response:
        return self.request("POST", url, **kwargs)

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        content: bytes | None = None,
        json: Any = None,
        max_response_bytes: int | None = None,
        refuse_replay: bool = False,
        force_http1: bool = False,
        follow_redirects: bool = True,
    ) -> Response:
        """Send a request, following redirects under policy.

        `max_response_bytes` lowers the policy limit for this call; it applies
        to every hop's body as it arrives.

        Three independent controls limit repeated transmission. None of them
        makes delivery or processing exactly-once, and none bounds charges for
        separately billable hops on its own:

        `refuse_replay` (submission replay). A redirect is followed only if
        the next hop is GET or HEAD without a body: a 303, a 301/302 after
        POST, or a redirect of a GET/HEAD. A redirect that would resend the
        method or body (307/308, or 301/302 for methods other than POST)
        raises PolicyViolation with sent=True, even on the same origin. Every
        hop also uses a fresh connection, which removes libcurl's resend on a
        failed reused connection. The HTTP version is unchanged, so it can
        be used with any profile. It does not limit the number of requests:
        a GET may still be redirected, even to its own URL.

        `force_http1` (connection protocol). Every hop uses a fresh HTTP/1.1
        connection, which also removes libcurl's HTTP/2 resends after
        REFUSED_STREAM or a GOAWAY below the stream. It changes the ALPN offer
        and so the TLS fingerprint. By operator decision B it is refused
        (PolicyViolation, nothing sent) for impersonating profiles. A service
        that accepts only HTTP/2 may refuse the request.

        `follow_redirects=False` returns the first response, a 3xx included,
        unfollowed: one transport request per call. For operations where
        every hop must be separately authorized and reserved, such as billed
        retrievals.

        By default same-origin 307/308 redirects are followed with the body.
        That is an application-followed redirect, not a libcurl retry, and it
        transmits the body once per hop.
        """
        transport = self._transport
        policy = transport.policy
        caller_headers = dict(headers or {})
        validate_public_headers(caller_headers)
        if json is not None:
            if content is not None:
                raise ValueError("pass either content or json, not both")
            content = jsonlib.dumps(json).encode()
            caller_headers = merge_headers(caller_headers, {"Content-Type": "application/json"})
        if max_response_bytes is not None and (
            isinstance(max_response_bytes, bool)
            or not isinstance(max_response_bytes, int)
            or max_response_bytes <= 0
        ):
            raise ValueError("max_response_bytes must be a positive integer")
        limit = min(max_response_bytes or policy.max_response_bytes, policy.max_response_bytes)

        if force_http1 and self.profile.impersonate is not None:
            raise PolicyViolation(
                "force_http1 would change the browser profile's TLS fingerprint (decision B)"
            )
        controls = _Controls(bool(refuse_replay), bool(force_http1), bool(follow_redirects))

        started = time.monotonic()
        deadline_at = started + policy.deadline
        policy.check_destination(url)
        return self._run_chain(
            method.upper(), url, caller_headers, content, limit, started, deadline_at, controls
        )

    def _run_chain(
        self,
        method: str,
        url: str,
        caller_headers: dict[str, str],
        content: bytes | None,
        limit: int,
        started: float,
        deadline_at: float,
        controls: _Controls,
    ) -> Response:
        transport = self._transport
        policy = transport.policy
        current = url
        redirect_origins: list[str] = []
        dispatched = False
        # Caller headers go only to the origin the caller addressed. Once the
        # chain leaves it they are not sent again, even on a return, and of
        # the profile's headers only those approved for forwarding continue.
        left_origin = False
        # Once a redirect drops the body, body-describing headers are removed
        # from every layer: profile, caller and credential.
        body_dropped = False

        try:
            for hop in range(policy.max_redirects + 1):
                if left_origin:
                    public = self.profile.cross_origin_headers()
                else:
                    public = merge_headers(self.profile.headers, caller_headers)
                hop_headers = merge_headers(public, transport._credentials.headers_for(current))
                if body_dropped:
                    hop_headers = {
                        k: v for k, v in hop_headers.items() if k.lower() not in ENTITY_HEADERS
                    }

                sending = False
                try:
                    with transport._rate_limiter.slot(current, deadline=deadline_at):
                        # Recompute after any wait for the rate limiter.
                        remaining = deadline_at - time.monotonic()
                        if remaining < MIN_TIME_BUDGET:
                            raise DeadlineExceeded("deadline elapsed before request was sent")
                        sending = True
                        raw, body = self._send(
                            method, current, hop_headers, content, remaining, limit, hop,
                            started, controls,
                        )
                except DeadlineExceeded:
                    if not sending:  # _send logs its own failures
                        self._event("error", method, current, hop, started, error="DeadlineExceeded")
                    raise
                dispatched = True

                location = raw.headers.get("location")
                if controls.follow_redirects and raw.status_code in REDIRECT_STATUSES and location:
                    if hop == policy.max_redirects:
                        self._event(
                            "error", method, current, hop, started, error="RedirectLimitExceeded"
                        )
                        raise RedirectLimitExceeded(f"more than {policy.max_redirects} redirects")
                    target = location
                    try:
                        target = urljoin(current, location)
                        policy.check_destination(target, previous_url=current)
                        next_method, next_content = method, content
                        rewrite = (raw.status_code == 303 and method != "HEAD") or (
                            raw.status_code in (301, 302) and method == "POST"
                        )
                        if rewrite:
                            next_method, next_content = "GET", None
                        # The next hop repeats the submission if it keeps a
                        # body or a method other than GET/HEAD.
                        replays = next_content is not None or next_method not in REPLAY_FREE_METHODS
                        cross_origin = origin_of(target) != origin_of(current)
                        if cross_origin and replays:
                            raise PolicyViolation(
                                "cross-origin redirect would resend the request method or body"
                            )
                        if controls.refuse_replay and replays:
                            raise PolicyViolation(
                                "refuse_replay: redirect would resend the request method or body"
                            )
                    except (PolicyViolation, ValueError) as exc:
                        self._event("blocked_redirect", method, target, hop + 1, started)
                        if isinstance(exc, PolicyViolation):
                            raise
                        raise PolicyViolation("malformed redirect target") from None
                    left_origin = left_origin or cross_origin
                    body_dropped = body_dropped or rewrite
                    method, content = next_method, next_content
                    redirect_origins.append(origin_of(target))
                    current = target
                    continue

                elapsed = time.monotonic() - started
                return Response(
                    url=current,
                    status=raw.status_code,
                    headers={k.lower(): v for k, v in raw.headers.items()},
                    content=body,
                    redirect_origins=redirect_origins,
                    elapsed=elapsed,
                    late=elapsed > policy.deadline,
                )
            raise RedirectLimitExceeded(f"more than {policy.max_redirects} redirects")
        except TransportError as exc:
            if dispatched:
                exc.sent = True
            raise

    def _send(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        content: bytes | None,
        remaining: float,
        limit: int,
        hop: int,
        started: float,
        controls: _Controls | None = None,
    ) -> tuple[Any, bytes]:
        policy = self._transport.policy
        route = policy.route
        # (connect, rest): libcurl gets CONNECTTIMEOUT=connect and an overall
        # TIMEOUT=connect+rest, which equals the remaining deadline. Both are
        # at least MIN_TIME_BUDGET, so neither truncates to libcurl's "no limit".
        connect = min(policy.connect_timeout, remaining)
        timeout = (connect, max(0.0, remaining - connect))

        # A fresh bounded receiver per call: the body is never buffered past
        # the limit, and shared session options are not mutated.
        body = bytearray()
        overflow = False

        def receive(chunk: bytes) -> int:
            nonlocal overflow
            if len(chunk) > limit - len(body):
                overflow = True
                return CURL_WRITEFUNC_ERROR
            body.extend(chunk)
            return len(chunk)

        # Connection policy for this request (see _prepare_handle). A setup
        # failure happens before libcurl performs anything, so this hop sent
        # nothing; earlier hops are accounted for by _run_chain.
        try:
            controls = controls or _Controls()
            fresh = (
                controls.refuse_replay
                or controls.force_http1
                or content is not None
                or method not in RECONNECT_SAFE_METHODS
            )
            _prepare_handle(self._curl, fresh)
        except CurlError as exc:
            error = UpstreamError("transport handle setup failed", int(getattr(exc, "code", 0) or 0))
            error.sent = False
            self._event("error", method, url, hop, started, error="UpstreamError")
            raise error from exc
        hop_started = time.monotonic()
        try:
            raw = self._curl.request(
                method,
                url,
                headers=headers,
                data=content,
                proxy=route.proxy_url if route.kind == "proxy" else None,
                timeout=timeout,
                allow_redirects=False,
                verify=self._transport.ca_bundle,
                content_callback=receive,
                http_version=CurlHttpVersion.V1_1 if controls.force_http1 else None,
            )
        except CurlError as exc:
            if overflow:
                error: TransportError = ResponseTooLarge(f"response exceeded {limit} bytes")
            else:
                error = self._classify(exc, remaining, time.monotonic() - hop_started)
            # Conservative: the server may have received the request unless
            # there is positive evidence that nothing was written.
            error.sent = overflow or not _proven_unsent(exc)
            self._event("error", method, url, hop, started, error=type(error).__name__)
            raise error from exc
        self._event("response", method, url, hop, started, status=raw.status_code, bytes=len(body))
        return raw, bytes(body)

    def _classify(self, exc: CurlError, remaining: float, hop_elapsed: float) -> TransportError:
        code = int(getattr(exc, "code", 0) or 0)
        via_proxy = self._transport.policy.route.kind == "proxy"
        if code == _E_FILESIZE_EXCEEDED:
            return ResponseTooLarge("response exceeded size limit")
        if code == _E_OPERATION_TIMEDOUT:
            if hop_elapsed >= remaining - 0.05:
                return DeadlineExceeded("deadline elapsed during request", sent=True)
            return UpstreamError("connect or inactivity timeout", code)
        # Code 1 is not treated as a policy refusal: schemes are checked before
        # libcurl runs, and libcurl also returns 1 for a non-HTTP reply.
        if via_proxy and (
            code in (_E_COULDNT_RESOLVE_PROXY, _E_COULDNT_CONNECT, _E_PROXY)
            or isinstance(exc, curl_requests.exceptions.ProxyError)
        ):
            return RouteUnavailable(f"proxy route failed (curl code {code})")
        return UpstreamError(f"request failed (curl code {code})", code)

    def _event(
        self, kind: str, method: str, url: str, hop: int, started: float, **extra: Any
    ) -> None:
        self._transport._emit(
            {
                "event": kind,
                "source": self.source,
                "profile": self.profile.name,
                "route": self._transport.policy.route.describe(),
                "method": method,
                "origin": safe_origin(url),
                "hop": hop,
                "elapsed_ms": int((time.monotonic() - started) * 1000),
                **extra,
            }
        )
