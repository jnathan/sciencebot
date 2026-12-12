"""Transport error types.

Callers can distinguish policy decisions from route and upstream failures.

Retransmission. The transport itself never retries; the workflow owns
retries. libcurl, however, re-sends a request on its own in two observed
cases and cannot be configured not to:
- a reused keep-alive connection dies before any response arrives. Only GET,
  HEAD and OPTIONS reuse connections, so only they can be re-sent this way;
- an HTTP/2 server refuses the stream (REFUSED_STREAM). RFC 9113 §8.7 says
  the server did not process it, but the body is transmitted again. This
  applies to every method, POST included, and the caller sees one result.
`request(..., single_attempt=True)` removes both cases (fresh connection,
HTTP/1.1). Nothing here provides exactly-once processing. Preventing
duplicate effects needs provider idempotency or reconciliation.

`sent`. Every error carries `sent`. It concerns the destination
application request: the HTTP request for the URL being fetched, on any hop
of the redirect chain. It does not cover proxy traffic. A proxy may have
received CONNECT or a SOCKS request naming the destination even when `sent`
is False.

- False: positive evidence that libcurl wrote no byte of the destination
  request on any hop. Either every hop was refused before dispatch, or the
  failing hop failed in name resolution, connect, proxy negotiation or TLS
  handshake, and libcurl measured zero request bytes for it.
- True: anything else, including ambiguous outcomes. The destination may
  have received the request; receipt does not mean it processed it.

`sent` is advisory. It is never, on its own, authorization to resubmit a
non-idempotent request.
"""


class TransportError(Exception):
    """Base class for all transport failures."""

    sent: bool = False


class PolicyViolation(TransportError):
    """The request or a redirect hop was refused by policy before being sent.

    `sent` may still be True when an earlier hop was dispatched.
    """


class RouteUnavailable(TransportError):
    """The required route (for example a proxy) failed. No fallback was made."""


class DeadlineExceeded(TransportError):
    """The overall deadline for the request, including redirects, elapsed."""

    def __init__(self, message: str, sent: bool = False) -> None:
        super().__init__(message)
        self.sent = sent


class ResponseTooLarge(TransportError):
    """The response body exceeded the configured size limit."""


class RedirectLimitExceeded(TransportError):
    """The redirect chain exceeded the configured maximum."""


class UpstreamError(TransportError):
    """Any other network or protocol failure reaching the destination."""

    def __init__(self, message: str, curl_code: int = 0) -> None:
        super().__init__(message)
        self.curl_code = curl_code
