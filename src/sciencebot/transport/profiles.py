"""Transport profiles: how requests present themselves.

A profile sets TLS/HTTP characteristics and default headers, independently of
source adapters and workflow. Browser profiles use curl-impersonate targets.
Their observed JA3/JA4 fingerprints have not yet been validated against an
operator-controlled endpoint (see docs/research.md#shared-transport-verification).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping

from .credentials import validate_public_headers


# Profile headers that may follow a redirect to another origin without
# explicit approval. They cover the declared headers of both built-in profiles.
DEFAULT_FORWARDED_HEADERS = frozenset({"accept", "accept-language"})


@dataclass(frozen=True)
class TransportProfile:
    """How requests present themselves.

    Profile headers may not carry credentials (validated by name and syntax),
    but the validator cannot tell that an arbitrary custom field is secret.
    So after a redirect leaves the caller's origin, only the profile headers
    named in DEFAULT_FORWARDED_HEADERS or in `forward_headers` are sent.
    Headers the impersonation target generates itself (for example sec-ch-ua)
    are part of the TLS/HTTP fingerprint and are not affected.
    """

    name: str
    # curl_cffi impersonation target, e.g. "chrome146". None = plain libcurl.
    impersonate: str | None = None
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)
    # Further profile header names explicitly approved to cross origins.
    forward_headers: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        validate_public_headers(self.headers)
        object.__setattr__(self, "headers", MappingProxyType(dict(self.headers)))
        forward = frozenset(name.lower() for name in self.forward_headers)
        declared = {name.lower() for name in self.headers}
        if not forward <= declared:
            raise ValueError("forward_headers must name headers declared by the profile")
        object.__setattr__(self, "forward_headers", forward)

    def cross_origin_headers(self) -> dict[str, str]:
        """The profile headers approved to follow a cross-origin redirect."""
        allowed = DEFAULT_FORWARDED_HEADERS | self.forward_headers
        return {k: v for k, v in self.headers.items() if k.lower() in allowed}


# For APIs: no impersonation, and no headers that identify the application.
API = TransportProfile(name="api", headers={"Accept": "application/json"})

# Browser-resembling profile. curl-impersonate supplies the Chrome TLS and
# HTTP/2 fingerprint and Chrome's default navigation headers (Sec-Fetch-*,
# sec-ch-ua*, Upgrade-Insecure-Requests), which Meta's listings require.
CHROME = TransportProfile(
    name="chrome",
    impersonate="chrome146",
    headers={"Accept-Language": "en-US,en;q=0.9"},
)

PROFILES = {profile.name: profile for profile in (API, CHROME)}
