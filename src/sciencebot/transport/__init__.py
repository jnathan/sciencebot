"""Shared HTTP transport. All application HTTP goes through this package.

See docs/decisions.md#network-privacy-and-performance.
"""

from .client import Response, Transport, TransportSession
from .credentials import Credential, CredentialStore
from .errors import (
    DeadlineExceeded,
    PolicyViolation,
    RedirectLimitExceeded,
    ResponseTooLarge,
    RouteUnavailable,
    TransportError,
    UpstreamError,
)
from .policy import Route, TransportPolicy, origin_of
from .profiles import API, CHROME, PROFILES, TransportProfile
from .ratelimit import RateLimiter

__all__ = [
    "API",
    "CHROME",
    "PROFILES",
    "Credential",
    "CredentialStore",
    "DeadlineExceeded",
    "PolicyViolation",
    "RateLimiter",
    "RedirectLimitExceeded",
    "Response",
    "ResponseTooLarge",
    "Route",
    "RouteUnavailable",
    "Transport",
    "TransportError",
    "TransportPolicy",
    "TransportProfile",
    "TransportSession",
    "UpstreamError",
    "origin_of",
]
