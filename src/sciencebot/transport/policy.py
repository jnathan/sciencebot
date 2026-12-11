"""Routing and destination policy for the shared transport.

The policy has exactly one route. There is no fallback: if the configured
route fails, the request fails. A direct route is only valid when the policy
explicitly allows direct connections.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .errors import PolicyViolation

PROXY_SCHEMES_REMOTE_DNS = frozenset({"socks5h", "socks4a", "http", "https"})
PROXY_SCHEMES_LOCAL_DNS = frozenset({"socks5", "socks4"})
SUPPORTED_SCHEMES = frozenset({"http", "https"})
LOCAL_HOSTNAMES = frozenset({"localhost", "localhost.localdomain"})


@dataclass(frozen=True)
class Route:
    """Where requests go: directly, or through one proxy."""

    kind: str  # "direct" or "proxy"
    proxy_url: str | None = None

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
        return urlsplit(self.proxy_url).scheme.lower()

    def describe(self) -> str:
        """A log-safe description (no proxy credentials)."""
        if self.kind == "direct":
            return "direct"
        parts = urlsplit(self.proxy_url or "")
        return f"proxy:{parts.scheme}://{parts.hostname}:{parts.port}"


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
    allow_private_destinations: bool = False
    max_redirects: int = 5
    connect_timeout: float = 30.0
    # Abort when a connection makes no progress for this many seconds.
    read_inactivity_timeout: float = 60.0
    # Overall elapsed time for one request including every redirect hop.
    deadline: float = 300.0
    max_response_bytes: int = 200 * 1024 * 1024

    def validate(self) -> None:
        """Raise PolicyViolation if the policy itself is unsafe or inconsistent."""
        if self.route.kind == "direct":
            if not self.allow_direct:
                raise PolicyViolation("direct route configured but allow_direct is False")
        elif self.route.kind == "proxy":
            scheme = self.route.proxy_scheme
            if scheme in PROXY_SCHEMES_LOCAL_DNS:
                if not self.allow_local_dns_with_proxy:
                    raise PolicyViolation(
                        f"proxy scheme {scheme!r} resolves DNS locally; "
                        "use socks5h:// or set allow_local_dns_with_proxy"
                    )
            elif scheme not in PROXY_SCHEMES_REMOTE_DNS:
                raise PolicyViolation(f"unsupported proxy scheme {scheme!r}")
            if not urlsplit(self.route.proxy_url or "").hostname:
                raise PolicyViolation("proxy URL has no host")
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
            if getattr(self, name) <= 0:
                raise PolicyViolation(f"{name} must be positive")
        if self.max_response_bytes <= 0:
            raise PolicyViolation("max_response_bytes must be positive")

    def check_destination(self, url: str, previous_url: str | None = None) -> None:
        """Raise PolicyViolation unless the URL may be requested.

        Applied to the initial URL and to every redirect target before any
        request is sent to it.
        """
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        if scheme not in self.allowed_schemes:
            raise PolicyViolation(f"scheme {scheme!r} not allowed")
        host = parts.hostname
        if not host:
            raise PolicyViolation("URL has no host")
        if parts.username or parts.password:
            raise PolicyViolation("credentials embedded in URL are not allowed")
        if previous_url is not None and not self.allow_https_downgrade:
            if urlsplit(previous_url).scheme.lower() == "https" and scheme == "http":
                raise PolicyViolation("redirect from https to http not allowed")
        if not self.allow_private_destinations and _is_local_destination(host):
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
    """Normalized origin: scheme://host:port with the default port made explicit."""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    port = parts.port or {"http": 80, "https": 443}.get(scheme)
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    return f"{scheme}://{host}:{port}"
