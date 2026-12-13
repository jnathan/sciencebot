"""Credentials bound to exact origins.

Credentials never travel with caller-supplied headers. The transport attaches
them per hop, only when the hop's origin matches the credential's origin, so
a redirect to another origin never receives them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .errors import PolicyViolation
from .policy import origin_of

# RFC 9110 field-name token, and a field value with no control characters
# other than horizontal tab (rules out CR/LF header injection and NUL).
_FIELD_NAME = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+\Z")
_FIELD_VALUE = re.compile(r"[^\x00-\x08\x0a-\x1f\x7f]*\Z")

# Routing and framing fields belong to the backend. Expect is included
# because it changes when and whether a body is sent, and an HTTP client may
# answer a 417 by sending the request again without it. curl_cffi 0.17.1
# blanks a supplied Expect itself (characterized by a test, not relied on);
# libcurl's own 417 handling was not observed, since the header never
# reached the wire.
RESERVED_HEADERS = frozenset(
    {"host", "content-length", "transfer-encoding", "connection", "expect"}
)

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
        check_header_syntax(self.headers)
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


def check_header_syntax(headers: Mapping[str, str] | None) -> None:
    """Reject invalid field names and values, and reserved framing fields.

    Error messages name the field, never its value. Names that differ only in
    case are refused: which value is sent would depend on merge order, and
    mapping equality (used for profile identity) would disagree with it.
    """
    seen: set[str] = set()
    for name, value in (headers or {}).items():
        if isinstance(name, str):
            if name.lower() in seen:
                raise PolicyViolation(f"header {name!r} given more than once")
            seen.add(name.lower())
        if not isinstance(name, str) or not _FIELD_NAME.match(name):
            raise PolicyViolation("invalid header field name")
        if not isinstance(value, str) or not _FIELD_VALUE.match(value):
            raise PolicyViolation(f"invalid value for header {name!r}")
        if name.lower() in RESERVED_HEADERS:
            raise PolicyViolation(f"header {name!r} is set by the transport")


def reject_sensitive_headers(headers: Mapping[str, str] | None) -> None:
    for name in headers or {}:
        if name.lower() in SENSITIVE_HEADERS:
            raise PolicyViolation(
                f"header {name!r} carries credentials; bind it to an origin with a Credential"
            )


def validate_public_headers(headers: Mapping[str, str] | None) -> None:
    """Validation for caller and profile headers: syntax, reserved and
    credential-bearing fields. Credentials go through Credential only."""
    check_header_syntax(headers)
    reject_sensitive_headers(headers)


def merge_headers(*layers: Mapping[str, str] | None) -> dict[str, str]:
    """Merge header mappings; later layers replace earlier ones regardless of
    case, so one field is never sent twice under different spellings."""
    merged: dict[str, tuple[str, str]] = {}
    for layer in layers:
        for name, value in (layer or {}).items():
            merged[name.lower()] = (name, value)
    return dict(merged.values())
