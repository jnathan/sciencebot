"""Transport error types.

Callers can distinguish policy decisions (nothing was sent) from route and
upstream failures. None of these errors is retried inside the transport; the
workflow owns retries.
"""


class TransportError(Exception):
    """Base class for all transport failures."""


class PolicyViolation(TransportError):
    """The request or a redirect was refused by policy before being sent."""


class RouteUnavailable(TransportError):
    """The required route (for example a proxy) failed. No fallback was made."""


class DeadlineExceeded(TransportError):
    """The overall deadline for the request, including redirects, elapsed."""


class ResponseTooLarge(TransportError):
    """The response body exceeded the configured size limit."""


class RedirectLimitExceeded(TransportError):
    """The redirect chain exceeded the configured maximum."""


class UpstreamError(TransportError):
    """Any other network or protocol failure reaching the destination."""

    def __init__(self, message: str, curl_code: int = 0) -> None:
        super().__init__(message)
        self.curl_code = curl_code
