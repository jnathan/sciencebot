# Transport security audit

Reviewed 2026-12-12 at `32b4335`. **Hold live authenticated integrations and
unrestricted URL retrieval** until the three high-priority controls below
are in place. Findings are open. This review changes no runtime behavior.

## Scope and evidence

Reviewed all seven Python modules in [transport](../src/sciencebot/transport/),
the [tests](../tests/transport/), and relevant installed backend settings
against the [privacy requirements](decisions.md#network-privacy-and-performance).
Assume trusted application code and configuration, potentially sensitive
requests, and untrusted published links, redirect targets and responses.
Severity reflects potential impact under those conditions. No production
exposure or compromise is established.

Python 3.14.4, curl_cffi 0.17.1, libcurl 8.23.0-IMPERSONATE.
`PYTHONPATH=src .venv/bin/python -B -m unittest discover -s tests/transport -t tests`
passed 39 tests, including 23 local socket tests. Supplemental checks below
used synthetic markers and a mocked backend or clock. They establish Python
dispatch decisions, not receipt on the wire. No live provider, public proxy,
VPN, native library internals or dependency advisory inventory was audited.

## High priority

### H1. Cross-origin redirects can carry private request data

[client.py lines 187–210](../src/sciencebot/transport/client.py#L187)
rebuilds every hop with the original caller and profile headers. A 307 or
308 also preserves the body. Other method-preserving redirects can do the
same. A provider redirecting a submission to another allowed HTTPS origin
can disclose document text, prompts or custom tokens. The profile constructor
accepts even the sensitive fields rejected for callers
([profiles.py lines 16–24](../src/sciencebot/transport/profiles.py#L16),
[credentials.py lines 19–29](../src/sciencebot/transport/credentials.py#L19)).
A mocked 307 between two HTTPS origins retained the POST body and a synthetic
profile Cookie in the second backend call. The existing GET test verifies
only that the first origin's stored Authorization is absent.

Default to same-origin redirects for submissions. Require explicit permission
for a new recipient before replaying a body. For cross-origin retrieval,
rebuild headers from a small safe set. Apply the same validation to profiles
and caller headers, reserve routing and framing fields for the backend, and
drop entity headers when dropping a body. Test all five redirect codes,
including same-origin preservation and a cross-origin hop after a same-origin
hop. See [RFC 9110 §15.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4).

### H2. Every source can invoke every stored credential

[client.py lines 89–104](../src/sciencebot/transport/client.py#L89) separates
sessions, but [lines 187–193](../src/sciencebot/transport/client.py#L187)
consult one global [origin map](../src/sciencebot/transport/credentials.py#L45).
The same mock confirmed that the second hop acquired the destination's
Authorization even though the initial origin had no credential. A retrieval
source, including preflight, can therefore initiate an authenticated request
to a provider through an untrusted link. The provider receives its own key.
The risk is unintended account activity, cost or privileged data entering
a retrieval workflow. Impact depends on provider permissions and request shape.

Make credentials opt-in per source and operation as well as exact origin.
Keep discovery and preflight anonymous by default. Require explicit approval
in policy before adding authentication after an origin change. Test that an
anonymous source stays anonymous on direct and redirected requests to a
configured provider while the authorized adapter still authenticates.

### H3. Private destination filtering ends before DNS resolution

[policy.py lines 105–144](../src/sciencebot/transport/policy.py#L105)
checks literal addresses and a few local names. Other names pass without
checking the address used for connection. This limitation is acknowledged
in code and applies to direct routes too. A hostname resolving to a private
service can cause internal connections despite the default policy. TLS
verification still constrains successful HTTPS exchanges. This is a design
gap established by inspection. No internal service was contacted.

Enforce destination restrictions where addresses are selected. For direct
connections, validate all candidate addresses and bind the connection to
approved addresses while retaining hostname verification. For remote DNS,
require a filtering proxy or equivalent egress control and verify it before
accepting arbitrary destinations. Keep destination DNS at the proxy. Use
approved origins and ports for fixed integrations. Test mixed address sets,
address changes, noncanonical literals and redirect hops with controlled
resolvers. See [OWASP SSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html).

## Medium priority

### M1. Queue waits consume time without reducing the dispatch budget

[client.py lines 182–193](../src/sciencebot/transport/client.py#L182)
computes remaining time before [unbounded semaphore acquisition and pacing](../src/sciencebot/transport/ratelimit.py#L44).
With a simulated two-second wait and a one-second deadline the backend
still received one second and the request returned success. Sleeping
requests also occupy global slots. The installed backend truncates seconds
to integer milliseconds (requests/utils.py lines 804–806). A positive
remainder below one millisecond becomes [zero, disabling the total timeout](https://curl.se/libcurl/c/CURLOPT_TIMEOUT_MS.html).

Pass an absolute deadline into admission, bound each wait, recheck before
dispatch and reject sub-millisecond budgets. Test contention and pacing
with a fake clock and assert zero backend calls after expiration. Check
late completion separately so callers know a submission may have occurred.

### M2. Per-request byte limits do not bound transfer or buffering

[client.py lines 137–144](../src/sciencebot/transport/client.py#L137)
sets the session maximum, 200 MiB by default. [Lines 174–215](../src/sciencebot/transport/client.py#L174)
apply a smaller request limit only after buffering the final body. Mocked
redirect content above that smaller limit was ignored. Zero selects the
default. Four concurrent transfers at default settings could hold 800 MiB
of body data before copies or parsing. The session cap is meaningful.
[libcurl documents decompression enforcement since 8.20](https://curl.se/libcurl/c/CURLOPT_MAXFILESIZE_LARGE.html).

Validate positive overrides, count decoded bytes during each transfer,
bound or discard redirect bodies early and define a chain budget. Avoid
mutating shared session options during concurrent calls. Test compressed,
chunked and redirected responses and measure bytes accepted before abort.

### M3. Diagnostic representations can disclose secrets

[Route](../src/sciencebot/transport/policy.py#L22) includes the proxy URL
in its generated representation. A synthetic proxy password appeared in
`repr(policy)` despite safe `Route.describe()`. [Response](../src/sciencebot/transport/client.py#L56)
includes URL, headers and body, and profiles include header values. This
requires logging or displaying those objects. Normal events omit bodies and
queries. [Chained backend errors](../src/sciencebot/transport/client.py#L253)
also deserve review before logging full tracebacks.

Exclude sensitive fields from representations, use sanitized error summaries,
and assert markers are absent from nested representations, events and
formatted failures. Treat source and profile names as public labels.

## Additional hardening

- **Malformed input and error handling.** A mocked redirect with an invalid
  port raised ValueError outside the TransportError hierarchy. Validate
  authority and port before dispatch, including proxy configuration.
  [origin_of](../src/sciencebot/transport/policy.py#L147) treats explicit
  zero as the default port. Reject it. Normalize parsing failures to safe
  policy errors and ensure blocked-event formatting cannot mask them.
  Validate finite timeouts and nonnegative per-origin intervals.
- **Profile identity and state.** The cache key uses only source and profile
  name. Reject inconsistent definitions under one name, synchronize cache
  creation, and verify cookie isolation with actual cookies. Bound or expire
  unused sessions and origin pacing records for long-running workers.
- **Preflight assurance.** A final 200 alone satisfies the default check.
  Use a controlled endpoint, verify expected route evidence, restrict
  redirects and gate live jobs on success. The transport does not enforce
  that callers invoke preflight. Local tests do not establish remote source
  IP, DNS confidentiality across all proxy types or HTTPS tunneling.
- **TLS trust configuration.** The installed backend reads REQUESTS_CA_BUNDLE
  and CURL_CA_BUNDLE even with trust_env disabled (requests/session.py
  lines 315–321 and requests/utils.py lines 890–907). Validation remains
  enabled. Document the trusted process environment or explicitly select
  the CA bundle and test the intended behavior.

## Controls to preserve

Explicit direct-route permission, one configured route, environment proxy
override, disabled backend redirects, scheme and downgrade checks, TLS
verification, exact-origin credential lookup and minimized normal events
are valuable controls. Preserve the existing local tests and add the
negative cases above before repeating the [integration checks](session-handoff.md).

## Follow-up verification

The [Claude Code patch handoff](transport-patch-handoff.md) records the
subsequent loopback checks for all six findings, including actual receipt
of synthetic markers over HTTP, and distinguishes the remaining deployment
assumptions.

## Remediation status

Updated 2026-12-12 after six rounds of fixes on `design-0.1`. Each round is
described in the [audit response](transport-audit-response.md):
- round two answers the [response review](transport-audit-response-review.md)
  ([revision](transport-audit-response.md#revision-after-review));
- round three answers the [re-review](transport-audit-revision-review.md)
  ([second revision](transport-audit-response.md#revision-after-second-review));
- round four answers the [third review](transport-audit-third-review.md)
  ([third revision](transport-audit-response.md#revision-after-third-review)),
  committed as `2c5b204`;
- round five answers the [fourth review](transport-audit-fourth-review.md)
  ([fourth revision](transport-audit-response.md#revision-after-fourth-review)),
  committed as `d597e31`;
- round six answers the [fifth review](transport-audit-fifth-review.md)
  ([fifth revision](transport-audit-response.md#revision-after-fifth-review)),
  uncommitted on top of `d597e31`.

Round six: 162 tests pass, with 0 skips. 14 mutations were all detected.
81 sensitive test methods passed 10 sequential runs. No threads, test
sockets or unawaited-coroutine warnings remain.

Statuses:
- **confirmed:** verified by the fifth review;
- **fixed:** implemented in round six, pending independent re-review;
- **characterized:** backend behaviour pinned by tests, not changed;
- **risk:** accepted residual risk;
- **open:** not addressed.

```
Finding   Status        Notes
H1        confirmed     Public-header and cross-origin replay controls.
                        Default same-origin 307/308 replay is deliberate.
H2        open          Credentials selected by destination origin only.
H3        open          High. Resolved-address enforcement outstanding.
M1        fixed         Round 6: preflight validation fully guarded;
                        sent=True can no longer be lost to an invalid
                        result. Normal path confirmed.
Redirect  fixed         Round 6: single_attempt removed. refuse_replay
                        refuses method/body-resending redirects on any
                        origin (confirmed for submissions in round 5);
                        follow_redirects=False returns 3xx unfollowed
                        (one request per call). GET/HEAD redirects are
                        still followed under refuse_replay, even to the
                        same URL.
Reuse     fixed         Round 6: any request with a body uses a fresh
                        connection; refuse_replay/force_http1 make every
                        hop fresh.
                        Characterized: on a reused HTTP/2 connection,
                        covering GOAWAY, GOAWAY below, or a plain close
                        all led libcurl to resend a bodyless GET or
                        OPTIONS (wire trace; branch not identified).
Decision  fixed         Round 6, operator decision B: force_http1 is
B                       refused for impersonating profiles; no exception
                        path exists.
Retrans.  risk          Accepted, documented, for requests without the
                        controls, and for browser profiles:
                        - default same-origin 307/308 resends the body;
                        - bodyless GET/HEAD/OPTIONS resent after a reused
                          connection fails (possible duplicate processing
                          if the stream was covered);
                        - fresh HTTP/2 REFUSED_STREAM / GOAWAY-below
                          resends (RFC 9113: not processed). These remain
                          for browser profiles under decision B;
                        - GET/HEAD redirect hops are separate requests
                          and may be separately billed;
                        - a server ignoring RFC 9113 semantics, HTTP/3 and
                          0-RTT (untested), intermediary retries,
                          ambiguous outcomes (sent=True, no response),
                          h2-only services refusing force_http1.
                        417: Expect is blanked, so one transmission (tripwire
                        test). Duplicate processing needs provider
                        idempotency (prevention) and reconciliation
                        (detection); decisions A and C pending.
M2        confirmed     Per-hop decoded limit; chain arithmetic.
M3        confirmed     Listed repr fields. Exception chains not audited.
Ports     confirmed     Malformed authorities and ports.
Profiles  confirmed     Case-duplicate header names refused.
Preflight fixed         Round 6: whole post-response step guarded; exact
                        coroutine check (no __class__); partials of async
                        instances and async-generator __call__ rejected
                        early. Sync wrappers fail after dispatch; nested
                        coroutines stay with the caller.
Evidence  fixed         Round 6: positive REQUEST_SIZE tripwire after
                        receipt, and an Expect tripwire. Pinned backend
                        path confirmed in round 5.
CA env    confirmed     File selection. CAPATH and 0-RTT not verified.
Policy    confirmed     Public reassignment guard.
Limiter   confirmed     Expiry and idle eviction; scheduling trade-offs.
Fixture   fixed         Round 6: unknown actions and handler failures
                        raise from close(); GOAWAY last-stream-id from
                        processing history; "close" action. Sequential
                        HTTP/2 only.
```

Not done from the handoff: a per-chain total byte budget, operation-scoped
grants, separate authenticated cookie sessions, and expiry of idle sessions.
