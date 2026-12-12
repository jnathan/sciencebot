"""Routing and destination policy for the shared transport.

The policy has exactly one route. There is no fallback: if the configured
route fails, the request fails. A direct route is only valid when the policy
explicitly allows direct connections.
"""

from __future__ import annotations

import ipaddress
import math
import os
import ssl
from dataclasses import dataclass, field
from urllib.parse import SplitResult, urlsplit

from .errors import PolicyViolation

PROXY_SCHEMES_REMOTE_DNS = frozenset({"socks5h", "socks4a", "http", "https"})
PROXY_SCHEMES_LOCAL_DNS = frozenset({"socks5", "socks4"})
SUPPORTED_SCHEMES = frozenset({"http", "https"})
DEFAULT_PORTS = {"http": 80, "https": 443}
LOCAL_HOSTNAMES = frozenset({"localhost", "localhost.localdomain"})
# libcurl takes whole milliseconds and treats 0 as "no limit", so every time
# budget handed to it must be at least this long.
MIN_TIME_BUDGET = 0.001


def parse_url(url: str) -> SplitResult:
    """Split a URL, raising PolicyViolation (not ValueError) when malformed.

    Rejects a missing host and an explicit port 0. Error messages never
    include the URL itself.
    """
    try:
        parts = urlsplit(url)
        port = parts.port
    except (ValueError, TypeError):
        raise PolicyViolation("malformed URL") from None
    if not parts.hostname:
        raise PolicyViolation("URL has no host")
    if port == 0:
        raise PolicyViolation("port 0 is not allowed")
    return parts


@dataclass(frozen=True)
class Route:
    """Where requests go: directly, or through one proxy."""

    kind: str  # "direct" or "proxy"
    # Excluded from repr: a proxy URL can embed a username and password.
    proxy_url: str | None = field(default=None, repr=False)

    @classmethod
    def direct(cls) -> Route:
        return cls("direct")

    @classmethod
    def proxy(cls, url: str) -> Route:
        return cls("proxy", url)

    @property
    def proxy_scheme(self) -> str | None:
        if self.proxy_url is None:
            return None
        try:
            return urlsplit(self.proxy_url).scheme.lower()
        except ValueError:
            return None

    def describe(self) -> str:
        """A log-safe description (no proxy credentials)."""
        if self.kind == "direct":
            return "direct"
        try:
            parts = urlsplit(self.proxy_url or "")
            return f"proxy:{parts.scheme}://{parts.hostname}:{parts.port}"
        except ValueError:
            return "proxy:<invalid>"


def default_ca_bundle() -> str:
    """The CA file used when the policy names none.

    The OpenSSL compiled-in CA file if it exists, otherwise the bundle
    packaged with certifi (a curl_cffi dependency). Never an environment
    variable: `ssl.get_default_verify_paths().cafile` follows SSL_CERT_FILE,
    so it is deliberately not consulted. The chosen file is passed to libcurl
    as CAINFO and PROXY_CAINFO for every request, which replaces the
    backend's own environment-derived default.
    """
    compiled = ssl.get_default_verify_paths().openssl_cafile
    if compiled and os.path.isfile(compiled):
        return compiled
    import certifi

    return certifi.where()


@dataclass(frozen=True)
class TransportPolicy:
    """Privacy and safety policy applied to every request and redirect hop."""

    route: Route
    allow_direct: bool = False
    # socks5:// and socks4:// resolve destination names locally, which leaks
    # DNS outside the proxy. Refuse them unless explicitly allowed.
    allow_local_dns_with_proxy: bool = False
    allowed_schemes: frozenset[str] = field(default_factory=lambda: frozenset({"https"}))
    allow_https_downgrade: bool = False
    # Refuse loopback, private, link-local and similar destinations (by IP
    # literal or well-known local name). Tests enable this for local servers.
    # Names are NOT resolved here; see docs/transport-security-audit.md (H3).
    allow_private_destinations: bool = False
    max_redirects: int = 5
    connect_timeout: float = 30.0
    # Abort when a connection makes no progress for this many seconds.
    read_inactivity_timeout: float = 60.0
    # Budget for one request including every redirect hop and time spent
    # waiting for the rate limiter. What it bounds: no hop is dispatched once
    # it has expired, and each hop's libcurl transfer (connect, send, receive)
    # is limited to the time remaining. What it does not bound: Python-side
    # work between and after transfers, such as event callbacks, header
    # processing and the final body copy. A request that completes is
    # returned even if that work made it late (Response.late is then True);
    # converting it to an error could not undo a delivered submission.
    deadline: float = 300.0
    max_response_bytes: int = 200 * 1024 * 1024
    # CA file for TLS verification. None selects default_ca_bundle().
    ca_bundle: str | None = None

    def validate(self) -> None:
        """Raise PolicyViolation if the policy itself is unsafe or inconsistent."""
        if self.route.kind == "direct":
            if not self.allow_direct:
                raise PolicyViolation("direct route configured but allow_direct is False")
        elif self.route.kind == "proxy":
            # Parse (guarded) before reading any URL component.
            try:
                scheme = parse_url(self.route.proxy_url or "").scheme.lower()
            except PolicyViolation as exc:
                raise PolicyViolation(f"invalid proxy URL: {exc}") from None
            if scheme in PROXY_SCHEMES_LOCAL_DNS:
                if not self.allow_local_dns_with_proxy:
                    raise PolicyViolation(
                        f"proxy scheme {scheme!r} resolves DNS locally; "
                        "use socks5h:// or set allow_local_dns_with_proxy"
                    )
            elif scheme not in PROXY_SCHEMES_REMOTE_DNS:
                raise PolicyViolation(f"unsupported proxy scheme {scheme!r}")
        else:
            raise PolicyViolation(f"unknown route kind {self.route.kind!r}")
        unknown = self.allowed_schemes - SUPPORTED_SCHEMES
        if unknown:
            raise PolicyViolation(f"unsupported URL schemes {sorted(unknown)}")
        if not self.allowed_schemes:
            raise PolicyViolation("no URL schemes allowed")
        if self.max_redirects < 0:
            raise PolicyViolation("max_redirects must be >= 0")
        for name in ("connect_timeout", "read_inactivity_timeout", "deadline"):
            value = getattr(self, name)
            if not math.isfinite(value) or value < MIN_TIME_BUDGET:
                raise PolicyViolation(f"{name} must be finite and at least {MIN_TIME_BUDGET}s")
        if self.max_response_bytes <= 0:
            raise PolicyViolation("max_response_bytes must be positive")
        if self.ca_bundle is not None and not os.path.isfile(self.ca_bundle):
            raise PolicyViolation("ca_bundle does not name a file")

    def resolved_ca_bundle(self) -> str:
        return self.ca_bundle or default_ca_bundle()

    def check_destination(self, url: str, previous_url: str | None = None) -> None:
        """Raise PolicyViolation unless the URL may be requested.

        Applied to the initial URL and to every redirect target before any
        request is sent to it.
        """
        parts = parse_url(url)
        scheme = parts.scheme.lower()
        if scheme not in self.allowed_schemes:
            raise PolicyViolation(f"scheme {scheme!r} not allowed")
        if parts.username or parts.password:
            raise PolicyViolation("credentials embedded in URL are not allowed")
        if previous_url is not None and not self.allow_https_downgrade:
            if urlsplit(previous_url).scheme.lower() == "https" and scheme == "http":
                raise PolicyViolation("redirect from https to http not allowed")
        if not self.allow_private_destinations and _is_local_destination(parts.hostname):
            raise PolicyViolation("private or local destination not allowed")


def _is_local_destination(host: str) -> bool:
    host = host.strip("[]").lower().rstrip(".")
    if host in LOCAL_HOSTNAMES or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        # A name. With proxy-side DNS the address is never resolved locally,
        # so names other than well-known local ones cannot be checked here.
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def origin_of(url: str) -> str:
    """Normalized origin: scheme://host:port with the default port made explicit.

    Raises PolicyViolation for malformed URLs, a missing host or port 0.
    """
    parts = parse_url(url)
    scheme = parts.scheme.lower()
    host = parts.hostname.lower()
    port = parts.port or DEFAULT_PORTS.get(scheme)
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    return f"{scheme}://{host}:{port}"


def safe_origin(url: str) -> str:
    """origin_of for logging: never raises."""
    try:
        return origin_of(url)
    except PolicyViolation:
        return "<invalid>"
