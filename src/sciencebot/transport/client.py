"""The shared HTTP transport.

Every outbound application request goes through a Transport. It applies one
TransportPolicy to every request and redirect hop:

- One configured route, with no fallback. Environment proxy settings and
  NO_PROXY bypasses are ignored.
- Redirects are followed by this module, not by libcurl, so each target is
  checked against policy before anything is sent to it.
- Credentials are attached per hop, only to their bound origin.
- TLS certificate validation is always on.
- One overall deadline covers the whole redirect chain.
- Event records carry origins only, never paths, queries, headers or bodies.
"""

from __future__ import annotations

import json as jsonlib
import math
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping
from urllib.parse import urljoin

from curl_cffi import CurlOpt
from curl_cffi import requests as curl_requests
from curl_cffi.curl import CurlError

from .credentials import CredentialStore, reject_sensitive_headers
from .errors import (
    DeadlineExceeded,
    PolicyViolation,
    RedirectLimitExceeded,
    ResponseTooLarge,
    RouteUnavailable,
    TransportError,
    UpstreamError,
)
from .policy import TransportPolicy, origin_of
from .profiles import API, TransportProfile
from .ratelimit import RateLimiter

REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})

# libcurl error codes (CURLcode).
_E_UNSUPPORTED_PROTOCOL = 1
_E_COULDNT_RESOLVE_PROXY = 5
_E_COULDNT_CONNECT = 7
_E_OPERATION_TIMEDOUT = 28
_E_FILESIZE_EXCEEDED = 63
_E_PROXY = 97

EventSink = Callable[[dict[str, Any]], None]


@dataclass
class Response:
    url: str
    status: int
    headers: dict[str, str]
    content: bytes
    redirect_origins: list[str] = field(default_factory=list)
    elapsed: float = 0.0

    def text(self, encoding: str = "utf-8") -> str:
        return self.content.decode(encoding, errors="replace")

    def json(self) -> Any:
        return jsonlib.loads(self.content)


class Transport:
    """Owns the policy, credentials and sessions. Create one per application."""

    def __init__(
        self,
        policy: TransportPolicy,
        credentials: CredentialStore | None = None,
        rate_limiter: RateLimiter | None = None,
        on_event: EventSink | None = None,
    ) -> None:
        policy.validate()
        self.policy = policy
        self._credentials = credentials or CredentialStore()
        self._rate_limiter = rate_limiter or RateLimiter()
        self._on_event = on_event
        self._sessions: dict[tuple[str, str], TransportSession] = {}

    def session(self, source: str, profile: TransportProfile = API) -> TransportSession:
        """Sessions (and their cookies) are isolated per source and profile."""
        key = (source, profile.name)
        if key not in self._sessions:
            self._sessions[key] = TransportSession(self, source, profile)
        return self._sessions[key]

    def preflight(
        self,
        check_url: str,
        expect: Callable[[Response], bool] | None = None,
        profile: TransportProfile = API,
    ) -> Response:
        """Verify the route works before starting work. Fails closed."""
        try:
            response = self.session("preflight", profile).get(check_url)
        except PolicyViolation:
            raise
        except TransportError as exc:
            raise RouteUnavailable(f"preflight failed: {type(exc).__name__}") from exc
        if response.status != 200 or (expect is not None and not expect(response)):
            raise RouteUnavailable(f"preflight check failed (status {response.status})")
        return response

    def close(self) -> None:
        for session in self._sessions.values():
            session.close()
        self._sessions.clear()

    def _emit(self, record: dict[str, Any]) -> None:
        if self._on_event is not None:
            self._on_event(record)


class TransportSession:
    def __init__(self, transport: Transport, source: str, profile: TransportProfile) -> None:
        self._transport = transport
        self.source = source
        self.profile = profile
        policy = transport.policy
        # Fixed per-session libcurl options. curl_cffi applies these after its
        # own per-request settings, so they cannot be overridden by a request.
        self._curl = curl_requests.Session(
            trust_env=False,
            verify=True,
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
    ) -> Response:
        transport = self._transport
        policy = transport.policy
        reject_sensitive_headers(headers)
        if json is not None:
            if content is not None:
                raise ValueError("pass either content or json, not both")
            content = jsonlib.dumps(json).encode()
            headers = {**(headers or {}), "Content-Type": "application/json"}
        limit = min(max_response_bytes or policy.max_response_bytes, policy.max_response_bytes)

        started = time.monotonic()
        deadline_at = started + policy.deadline
        policy.check_destination(url)
        current, method = url, method.upper()
        redirect_origins: list[str] = []

        for hop in range(policy.max_redirects + 1):
            remaining = deadline_at - time.monotonic()
            if remaining <= 0:
                self._event("error", method, current, hop, started, error="DeadlineExceeded")
                raise DeadlineExceeded("deadline elapsed before request was sent")
            hop_headers = {
                **dict(self.profile.headers),
                **dict(headers or {}),
                **transport._credentials.headers_for(current),
            }
            with transport._rate_limiter.slot(current):
                raw = self._send(method, current, hop_headers, content, remaining, hop, started)

            location = raw.headers.get("location")
            if raw.status_code in REDIRECT_STATUSES and location:
                if hop == policy.max_redirects:
                    self._event("error", method, current, hop, started, error="RedirectLimitExceeded")
                    raise RedirectLimitExceeded(f"more than {policy.max_redirects} redirects")
                target = urljoin(current, location)
                try:
                    policy.check_destination(target, previous_url=current)
                except PolicyViolation:
                    self._event("blocked_redirect", method, target, hop + 1, started)
                    raise
                if raw.status_code == 303 or (raw.status_code in (301, 302) and method == "POST"):
                    method, content = "GET", None
                redirect_origins.append(origin_of(target))
                current = target
                continue

            body = raw.content
            if len(body) > limit:
                raise ResponseTooLarge(f"response exceeded {limit} bytes")
            return Response(
                url=current,
                status=raw.status_code,
                headers={k.lower(): v for k, v in raw.headers.items()},
                content=body,
                redirect_origins=redirect_origins,
                elapsed=time.monotonic() - started,
            )
        raise RedirectLimitExceeded(f"more than {policy.max_redirects} redirects")

    def _send(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        content: bytes | None,
        remaining: float,
        hop: int,
        started: float,
    ) -> Any:
        policy = self._transport.policy
        route = policy.route
        # (connect, rest): libcurl gets CONNECTTIMEOUT=connect and an overall
        # TIMEOUT=connect+rest, which equals the remaining deadline.
        connect = min(policy.connect_timeout, remaining)
        timeout = (connect, max(0.0, remaining - connect))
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
                verify=True,
            )
        except CurlError as exc:
            error = self._classify(exc, remaining, time.monotonic() - hop_started)
            self._event("error", method, url, hop, started, error=type(error).__name__)
            raise error from exc
        self._event(
            "response", method, url, hop, started, status=raw.status_code, bytes=len(raw.content)
        )
        return raw

    def _classify(self, exc: CurlError, remaining: float, hop_elapsed: float) -> TransportError:
        code = int(getattr(exc, "code", 0) or 0)
        via_proxy = self._transport.policy.route.kind == "proxy"
        if code == _E_FILESIZE_EXCEEDED:
            return ResponseTooLarge("response exceeded size limit")
        if code == _E_OPERATION_TIMEDOUT:
            if hop_elapsed >= remaining - 0.05:
                return DeadlineExceeded("deadline elapsed during request")
            return UpstreamError("connect or inactivity timeout", code)
        if code == _E_UNSUPPORTED_PROTOCOL:
            return PolicyViolation("protocol refused by transport")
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
                "origin": origin_of(url),
                "hop": hop,
                "elapsed_ms": int((time.monotonic() - started) * 1000),
                **extra,
            }
        )
