"""Transport error types.

Callers can distinguish policy decisions from route and upstream failures.

Repeated transmission. A request body can reach a server more than once in
four distinct ways. Only the first is a retry by the workflow:
- Workflow retry: an explicit new call. The transport never retries.
- Application-followed redirect: the transport follows a 307/308 (or a
  301/302 for methods other than POST) with the same method and body, once
  per hop. This is refused across origins, and on any origin when
  `single_attempt=True`.
- libcurl internal retry: libcurl resends on its own, cannot be configured
  not to, and the caller sees one result. Observed with the pinned backend:
  (a) a reused keep-alive connection dies before any response arrives (only
  GET, HEAD and OPTIONS reuse connections); (b) HTTP/2 REFUSED_STREAM; and
  (c) HTTP/2 GOAWAY whose last-stream-id is below the stream. For (b) and (c)
  RFC 9113 (§8.7 and §6.8) says the server did not process the request. A
  GOAWAY covering the stream is not retried.
- Intermediaries: a proxy or gateway may retry upstream; not controllable.
`single_attempt=True` removes the redirect replay and libcurl's (a) to (c) by
using a fresh HTTP/1.1 connection per hop. Repeated transmission is not
duplicate processing, and nothing here provides exactly-once processing:
preventing duplicate effects needs provider idempotency, and detecting them
needs reconciliation.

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
