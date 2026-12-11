"""Credentials bound to exact origins.

Credentials never travel with caller-supplied headers. The transport attaches
them per hop, only when the hop's origin matches the credential's origin, so
a redirect to another origin never receives them.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .errors import PolicyViolation
from .policy import origin_of

# Header names that carry credentials or session state. Callers may not pass
# them directly; they must be bound to an origin through a Credential.
SENSITIVE_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "x-api-key",
        "api-key",
        "x-auth-token",
        "x-goog-api-key",
    }
)


@dataclass(frozen=True)
class Credential:
    origin: str
    headers: Mapping[str, str]

    def __post_init__(self) -> None:
        object.__setattr__(self, "origin", origin_of(self.origin))
        object.__setattr__(self, "headers", MappingProxyType(dict(self.headers)))

    def __repr__(self) -> str:  # never print secret values
        return f"Credential(origin={self.origin!r}, headers=<{len(self.headers)} redacted>)"


class CredentialStore:
    def __init__(self, credentials: list[Credential] | None = None) -> None:
        self._by_origin: dict[str, dict[str, str]] = {}
        for credential in credentials or []:
            self.add(credential)

    def add(self, credential: Credential) -> None:
        if credential.origin in self._by_origin:
            raise PolicyViolation(f"duplicate credential for {credential.origin}")
        self._by_origin[credential.origin] = dict(credential.headers)

    def headers_for(self, url: str) -> dict[str, str]:
        return dict(self._by_origin.get(origin_of(url), {}))


def reject_sensitive_headers(headers: Mapping[str, str] | None) -> None:
    for name in headers or {}:
        if name.lower() in SENSITIVE_HEADERS:
            raise PolicyViolation(
                f"header {name!r} carries credentials; bind it to an origin with a Credential"
            )
