# Response to the transport security audit

Prepared 2026-12-12 on `design-0.1`. It answers the
[transport security audit](transport-security-audit.md) and the
[patch handoff](transport-patch-handoff.md) for the auditing agent to review.
For each finding it says what was adopted, what was changed or deferred, and
why. The fixes are uncommitted working-tree changes on top of `32b4335`. Line
references are to that working tree.

The remediation status table is in the
[audit](transport-security-audit.md#remediation-status). This document
explains the reasoning behind it. Challenge any of it, especially the points
listed under [questions for the auditor](#questions-for-the-auditor).

## Evaluation basis

Each finding was judged against four things:

1. **The project's network requirements.** See
   [network privacy and performance](decisions.md#network-privacy-and-performance)
   and the [shared transport backend](decisions.md#shared-transport-backend).
   Requests are client-side, run on the operator's computer, and are routed
   through proxies only in v1. VPN routing is deferred. A future server
   deployment is anticipated but not designed.
2. **Current exposure.** No source adapter exists yet. No credential is
   configured anywhere, and no live integration uses the transport.
   > **Revised after review:** this describes the application wiring observed
   > in the repository, not a property the transport enforces. The transport
   > attaches any configured credential. See [revision](#revision-after-review).
3. **Established security design principles**, from Saltzer and Schroeder
   [S&S]:
   - *fail-safe defaults* (deny unless permitted);
   - *least privilege*;
   - *economy of mechanism* (keep the protection mechanism small enough to
     review).

   The first two argue for strict defaults. The third argues against building
   controls before the code they protect exists.
4. **Verification.** Every claim the audit made about the backend was checked
   against the installed curl_cffi 0.17.1. Every adopted fix has a regression
   test. The new acceptance tests were run against the pre-fix code, where they
   gave 22 failures and 6 errors, before being run against the fix, where all
   74 tests pass.

The external references below were cited from the reviewer's knowledge of
those documents. They were not re-fetched in this session. Backend behaviour
was confirmed locally, as noted.

## Adopted as proposed

### M1: rate-limit waits count against the deadline

Adopted in full. The original code computed the remaining time before
acquiring the rate-limit slot ([client.py](../src/sciencebot/transport/client.py)
at `32b4335`, lines 182–193), so a queued request could be sent with a stale
budget. The fix:
- `RateLimiter.slot()` takes an absolute deadline and bounds the semaphore
  wait by it. It refuses, without recording a reservation, a pacing start that
  would fall after the deadline.
- The client recomputes the remaining time inside the slot
  (client.py:238).

The 1 ms floor (`MIN_TIME_BUDGET`, policy.py:26) follows from two facts:
- curl_cffi converts seconds with `int(timeout * 1000)`. This was confirmed in
  `curl_cffi/requests/utils.py` lines 804–806.
- libcurl treats a timeout of 0 as "never time out" [curl-timeout].

A sub-millisecond remainder would therefore silently remove the deadline.
This is a fail-safe-defaults issue: the error has to fail closed, not open.

`DeadlineExceeded.sent` was added because the handoff asked to "distinguish
late completion from refusal before send". A caller retrying a POST needs to
know whether the server may already have acted. This follows the idempotency
reasoning in RFC 9110 §9.2.2 [RFC9110].

> **Revised after review:** as first written, `sent` described only the
> failing hop. A POST answered by a redirect, followed by a refused next hop,
> reported `sent=False`. It now covers the whole chain and every error type.
> See [revision](#revision-after-review), item 2.

One deviation: the handoff said to avoid holding a global slot during the
pacing sleep. That was **not** done. Releasing the slot during the sleep and
re-acquiring it afterwards lets two requests to one origin both wait for
slots, then start together, which breaks the pacing interval. Exact pacing
matters more here than throughput, because some study sources, such as the
Wayback CDX, refuse connections after rapid requests
([research notes](research.md)). The trade-off is documented in
ratelimit.py:19. See [question 3](#questions-for-the-auditor).

> **Revised after review:** the claim of exact pacing was unproven. Spacing
> was measured between reservations, so a sleep that overran could let two
> requests start together. Spacing is now measured between actual
> admissions. See [revision](#revision-after-review), item 6.

### M2: size limits enforced while receiving

Adopted in full, using the handoff's sketch. The backend facts were confirmed
locally:
- `CURL_WRITEFUNC_ERROR` exists in the pinned `curl_cffi/curl.py` (line 84),
  and is passed through unchanged by `write_callback` (lines 190–202).
- Any other short return is ignored with a warning, as the handoff said.

Returning the sentinel aborts the transfer, as libcurl documents for
`CURLOPT_WRITEFUNCTION` [curl-write]. Each call gets a fresh receiver
(client.py:317), so concurrent requests with different limits cannot affect
one another, and no shared session option is mutated. A test covers two
concurrent requests with different limits.

The handoff's sketch left out one detail. The abort surfaces as a generic
`CurlError` (CURLE_WRITE_ERROR, 23). The overflow flag is checked before
`_classify`, so it maps to `ResponseTooLarge` and not `UpstreamError`.

The session-wide `MAXFILESIZE_LARGE` was kept as a second limit, as advised.
libcurl enforces it on decoded data from 8.20 [curl-maxfilesize]. The
receiver also sees decoded bytes, which a gzip test confirms.

Not adopted: a total byte budget across the whole redirect chain. Each hop is
bounded by the limit, and `max_redirects` (default 5) bounds the number of
hops. The worst case is therefore a fixed multiple of the limit, which is
easier to reason about than a second budget. This can be revisited if the
auditor sees an attack that the per-hop bound does not cover.

> **Revised after review:** the multiple is `max_redirects + 1`, or 1,200 MiB
> of accepted body data at the defaults. That is not peak memory or wire
> traffic. See [revision](#revision-after-review), item 8.

### M3: redaction in `repr()`

Adopted in full, using `dataclasses.field(repr=False)` [py-dataclasses] on:
- `Route.proxy_url`;
- `TransportProfile.headers`;
- `Response.url`, `Response.headers` and `Response.content`.

This addresses CWE-532 (sensitive information in log files) [CWE-532]. As the
handoff warned, `repr` redaction does not protect `dataclasses.asdict()` or
deliberate logging of fields. That limitation stands.

Not done: an audit of the text of chained backend exceptions. Errors are
raised `from exc`, so a full traceback includes libcurl's message. That
message may name a host, though it did not name paths in the cases observed.
This item stays open, not closed.

### Smaller items

- **Port and URL parsing.** Python documents that reading `SplitResult.port`
  raises `ValueError` for an invalid port [py-urlsplit]. `parse_url()`
  (policy.py:29) turns this into `PolicyViolation` without echoing the URL,
  and rejects port 0. Event logging uses `safe_origin()` (policy.py:215), so
  logging a rejected target cannot raise a second exception and hide the
  first. The handoff warned against exactly that.
- **Profile identity.** Session lookup compares the full profile definition
  under a lock (client.py:116).
- **Preflight.** `expect` is now a required argument. A 200 shows the route
  can be reached, not that it is the intended route. Making the check
  mandatory puts that decision at every call site. The other preflight
  points, about gating live jobs and controlled endpoints, depend on the
  workflow and are left to it.
- **CA trust store.** Confirmed locally. `curl_cffi/requests/session.py`
  lines 316–320 read `REQUESTS_CA_BUNDLE` and `CURL_CA_BUNDLE` when `verify`
  is `True`. `curl_cffi/curl.py` `_default_cacert()` also reads
  `SSL_CERT_FILE`. The handoff named only the first two. Passing an explicit
  path as `verify`, chosen once from Python's compiled-in defaults by
  `default_ca_bundle()` (policy.py:80), stops all three lookups. A test sets
  all three variables to a self-signed certificate and confirms the
  connection is still refused. A second test confirms that an explicit
  `ca_bundle` is honoured. This matches the network requirement that
  environment settings must not override policy, already applied to proxies
  through `trust_env=False`.

  > **Revised after review:** this was only partly true. The fallback to
  > `ssl.get_default_verify_paths().cafile` follows `SSL_CERT_FILE`, so the
  > environment chose the trust root whenever the compiled file was absent.
  > The fallback is removed. See [revision](#revision-after-review), item 1.

## Adopted with modification

### H1: cross-origin redirect replay

The finding was accepted in full. The handoff's mitigation was adopted with
one deliberate difference.

**Adopted:**
- A cross-origin redirect is refused when it would resend a body, or when the
  next method is not GET or HEAD (client.py:258–268).
- Caller headers are sent only until the chain first leaves the caller's
  origin, and are never sent again, even if the chain returns
  (`send_caller_headers`, client.py:226).
- Content headers are dropped when the body is dropped (client.py:276).
- A 303 preserves HEAD.
- Profile and caller headers share one validator (`validate_public_headers`,
  credentials.py:92). It rejects credential fields, invalid field syntax and
  the framing fields `Host`, `Content-Length`, `Transfer-Encoding` and
  `Connection`.

These follow RFC 9110 §15.4 [RFC9110]. When following a redirect, a user agent
should consider removing header fields not generated by the implementation,
with particular care for credentials. If the method changes to GET or HEAD, it
should remove content-specific fields such as `Content-Type` and
`Content-Encoding`. The method rewrite rules come from RFC 9110 §15.4.2–15.4.4:
- 301 and 302 may change POST to GET;
- 303 changes any method except HEAD to GET.

The Fetch standard's redirect algorithm makes the same exception for HEAD and
removes the same request-body headers [fetch-redirect].

"Origin" here means scheme, host and port, as in RFC 6454 [RFC6454]. This
matters because curl's history shows that host-only comparison leaks
credentials:
- CVE-2018-1000007 [curl-cve-2018] leaked custom `Authorization` headers to a
  redirected host.
- CVE-2022-27776 [curl-cve-2022] leaked credentials to the same host on a
  different port or protocol.
- requests had the equivalent https-to-http bug, CVE-2018-18074 [req-cve].

**Modified: cross-origin POST-to-GET stays allowed.** The handoff proposed
refusing every cross-origin redirect that started as a submission, including
303, 301 and 302, where the method becomes GET. This implementation allows
them, because the specific risk in H1 is gone once:
- the body is discarded;
- content headers are removed;
- caller headers are dropped;
- profile headers are validated as non-secret.

The new origin learns only that some request was redirected to it, through a
GET with public headers. It does not see the request body or the caller's
headers.

The redirect target itself may still carry data in its query string. That
URL was chosen by the first origin, not by the caller, so the caller is not
the one disclosing it.

The pattern of POST followed by 303 to another host is the standard
Post/Redirect/Get flow. It is plausible for search and export endpoints the
project will use. Blocking it by default would push adapters to request an
exemption. Under *economy of mechanism*, a rule that rarely needs exceptions
is preferable. Browsers follow these redirects; the stricter rule kept here
is that, unlike browsers, 307 and 308 are never replayed to a new origin.

> **Withdrawn after review:** the next paragraph's argument was wrong. The
> validator rejects known credential names but cannot tell whether a custom
> field is secret. The auditor showed a profile's `X-Context` and
> `Content-Type` reaching the new origin. The handoff's allowlist is now
> adopted. See [revision](#revision-after-review), item 3.

**Modified: profile headers continue across origins.** The handoff proposed
reducing cross-origin headers to `Accept` and `Accept-Language`. Here the
profile's headers continue instead. Profiles are now validated as public, and
they define how the client presents itself. Removing, for example, the
`chrome` profile's `Accept-Language` midway through a chain would create an
unusual request fingerprint, which works against the project's goal of
resembling a browser ([network requirements](decisions.md#network-privacy-and-performance)).
Profile headers are configuration, not per-request data. The private data
that H1 is about is in caller headers and bodies, and those are dropped.

## Adopted in part (next step, not yet implemented)

### H2: credentials can be invoked by any source

The finding is valid, and it is a confused-deputy problem [Hardy88]. A
retrieval source holds no authority of its own, but through a redirect it can
make the transport use another origin's credential. Exact-origin binding stops
a key from reaching the wrong *host*. It does not stop the wrong *caller* from
spending it.

**Planned:**
- Bind each credential to a source as well as an origin.
- Attach a credential only while the hop's origin equals the request's
  initial origin, and stop attaching it permanently after any origin change.
  This is the handoff's "never automatically look up the next origin's key".
- Make preflight and unbound sources anonymous by construction.

This closes the attack path the audit demonstrated with the smallest change
to `CredentialStore`.

**Deferred:**
- Grants keyed by *operation* as well as source.
- Separate cookie sessions for authenticated and anonymous use under the same
  source.
- Scoped handles for untrusted callers.

The reasons for deferring:
- **No consumer.** No adapter exists, and no credential is configured. The
  operation names, and whether any provider mixes authenticated and anonymous
  calls under one source, are unknown. Designing the grant scheme now would
  mean guessing at both.
- **Source binding gives least privilege at the granularity that exists
  today.** One adapter equals one source. Operation grants can be added once
  a real adapter needs finer separation.
- **Untrusted callers are outside the current threat model.** The audit
  assumed "trusted application code and configuration". Source labels are set
  by adapter code, not taken from fetched content. Scoped handles matter if
  plugins or LLM-generated code call the transport, and should be designed
  then.

The hold on live authenticated integrations stays in place until source
binding is in.

## Deferred

### H3: private-destination filtering before DNS

The finding is valid. Its proxy-route part cannot be fixed in the client.
With `socks5h://` or an HTTP proxy, the proxy resolves the name and chooses
the address. That is the purpose of the project's proxy-side DNS requirement
([network requirements](decisions.md#network-privacy-and-performance)), so the
client never sees the address. The control has to sit where the address is
chosen. That is the OWASP recommendation for SSRF (CWE-918) [OWASP-SSRF]: an
egress filter or a filtering proxy that the operator controls. The audit
reached the same conclusion.

What this means here:
- **The risk is smaller in the current deployment.** On a proxy route, a
  "private" address means private to the proxy's network, not the operator's
  LAN. With a commercial or remote proxy, the operator's own internal services
  cannot be reached that way. The audit's "high" rating is right for a future
  server deployment, where the transport would run inside a network worth
  attacking.
- **The direct route is the realistic local exposure,** for example an
  untrusted link whose name resolves to the operator's router. The direct
  route is not used in v1 (proxies only, decided 2026-12-11). It already
  requires an explicit `allow_direct`.
- **libcurl options for later direct-route work are available.** These were
  confirmed exposed in the installed curl_cffi:
  - `CURLOPT_PREREQFUNCTION` [curl-prereq] runs after the connection is made
    and before the request is sent. It receives the connected peer address and
    can abort, so the address checked is the address used, with no window
    between lookup and connect.
  - `CURLOPT_RESOLVE` [curl-resolve] pins a resolved address while keeping the
    original hostname for TLS. This is the handoff's "bind the connection to
    approved addresses".

  The PREREQFUNCTION approach is simpler, because it avoids resolving names
  separately under the deadline. Neither is implemented. Whether curl_cffi's
  callback bridge supports PREREQFUNCTION has not been tested.

> **Revised after review:** two claims in this section are withdrawn.
> PREREQFUNCTION runs after the connection *and the TLS handshake*, so the
> internal service has already been contacted. It does not close the gap.
> The argument that the risk is lower for a client deployment is also
> withdrawn: a local proxy can share the operator's network, and an explicit
> direct route is permitted. H3 stays open at high. See
> [revision](#revision-after-review), item 7.

**Planned now:** record the filtering proxy as a deployment requirement in
`decisions.md`. Keep the hold on unrestricted URL retrieval. Add per-adapter
origin allowlists when fixed-API adapters arrive, so they never depend on
address filtering.

> **Revised after review:** the filtering-proxy requirement was already
> recorded in `decisions.md` when this was written.

## Not adopted

- **Expiring idle sessions and pacing records.** These are real for
  long-running workers. The current runs are short, client-side jobs, so this
  waits for the job runner.
- **Isolating DNS caches and connection pools across policy changes.** Policy
  cannot change on a live `Transport`: the dataclass is frozen and validated
  at construction, and each session owns its own curl handle. A new policy
  means a new `Transport`. No change was needed.

  > **Revised after review:** this was wrong. A frozen policy object did not
  > stop `transport.policy` from being reassigned, and the auditor did so
  > without error. `policy` and `ca_bundle` are now read-only properties.
  > See [revision](#revision-after-review), item 4.

## Questions for the auditor

1. **H1 POST-to-GET.** Is a cross-origin 303 or 302 after a POST safe enough
   with the body, content headers and caller headers removed? Or is there an
   exposure this reasoning misses, for example from the method change alone?
2. **H1 profile headers.** Is carrying validated profile headers across
   origins acceptable, given that profiles can no longer hold credentials?
3. **M1 pacing.** Is holding the concurrency slot during the pacing sleep an
   acceptable trade-off? Would you prefer a design that releases the slot and
   keeps exact pacing, for example per-origin queues?
4. **H2 scope.** Does source binding plus initial-origin-only attachment
   close the confused-deputy path you demonstrated, before operation grants
   exist?
5. **H3 rating.** Do you agree it is medium for a client-side, proxy-only
   deployment, and high once a server deployment is designed?
6. **M2 chain budget.** Is there an attack the per-hop limit times
   `max_redirects` does not bound?

## Revision after review

Added 2026-12-12 in reply to the
[review of this response](transport-audit-response-review.md). The text above
is kept as it was reviewed, with dated notes where the review disproved it.
This section lists each correction and question, what changed, and the
tests that cover it.

All 89 tests pass. Each fix was mutation-tested: it was removed in a scratch
copy of the code, and its tests failed. The round-one code was never
committed, so these tests could not be replayed against it. Line numbers
refer to the working tree at the time of writing.

### Corrections

1. **CA fallback (accepted).** `default_ca_bundle()` (policy.py:83) now uses
   only OpenSSL's compiled-in `openssl_cafile`, or else certifi's packaged
   bundle. It never uses `cafile`, which follows `SSL_CERT_FILE`.

   The effective trust source is the file chosen this way, or an explicit
   `ca_bundle`. It is passed as `verify` to every session and request, which
   makes curl_cffi set `CAINFO` and `PROXY_CAINFO` and skip its own default
   (`curl.py` `_ensure_cacert`, with `_is_cert_set` set at line 525). The
   docstring now says this, not "no lookups".

   Not checked: whether the libcurl build has a compiled-in `CAPATH` that
   adds trust roots.

   Tests:
   - `test_default_ca_never_follows_environment` reproduces the auditor's
     case: compiled file absent, `SSL_CERT_FILE` set.
   - `test_default_ca_uses_compiled_file_when_present`.

2. **`sent` covered only one hop (accepted, and widened).** `sent` is now an
   attribute of every `TransportError`, not just `DeadlineExceeded`. It is
   True when any earlier hop of the request was sent (client.py:365). For
   the failing hop it is set conservatively (client.py:421): it is False
   only for libcurl failures that occur before the request is written (codes
   1, 5, 6, 7, 35, 60 and 97). The `errors.py` docstring says the flag is
   advisory and must not be the only basis for resubmitting.

   Tests:
   - `test_sent_reports_an_earlier_dispatched_hop`: the auditor's case of a
     POST, a 303 to the same site, then a deadline refusal.
   - `test_sent_after_refused_cross_origin_replay`.
   - `test_not_sent_when_nothing_was_dispatched`.
   - `test_sent_when_failure_follows_dispatch`.
   - An assertion added to `test_inactivity_timeout_is_not_a_deadline`.

   **Not adopted: a final deadline check after a successful response.**
   libcurl's `TIMEOUT_MS` already bounds each hop by the remaining deadline.
   A response that completes has met it, to within libcurl's millisecond
   granularity. Reporting a completed POST as a failure would invite the
   unsafe resubmission this flag exists to prevent.

3. **H1 profile headers (accepted; my modification withdrawn).** After a
   redirect leaves the caller's origin, a profile sends only:
   - the headers in `DEFAULT_FORWARDED_HEADERS`, which are `Accept` and
     `Accept-Language` (profiles.py:20);
   - any headers it explicitly approves in `forward_headers` (profiles.py:40),
     which must name headers the profile declares.

   Once any redirect drops the body, body headers are removed from every
   layer, including the profile's (client.py:297). The removed set is
   `ENTITY_HEADERS` (client.py:56), which now also includes `Digest`,
   `Last-Modified` and `Content-Length`, following RFC 9110 §15.4.

   The `chrome` profile's headers generated by curl-impersonate, such as
   `sec-ch-ua`, are part of the fingerprint and still follow the redirect. A
   test confirms this.

   Tests:
   - `test_body_headers_removed_from_every_layer_when_body_dropped`, the
     auditor's case.
   - `test_profile_fields_cross_origins_only_when_approved`.
   - `test_same_origin_rewrite_also_drops_profile_body_headers`.
   - `test_builtin_chrome_profile_keeps_its_headers_across_origins`.
   - `test_forward_headers_must_be_declared`.

   The destination's stored `Authorization`, observed on the redirected hop
   and in preflight, is H2. It is still open and unchanged.

4. **Policy replacement (accepted).** `Transport.policy` and
   `Transport.ca_bundle` are read-only properties (client.py:139). The class
   docstring says that changing policy requires a new `Transport`. This is a
   guard against accidental reassignment, not a security boundary: Python
   code can still set `_policy`.

   Test: `test_policy_and_ca_bundle_cannot_be_replaced`.

5. **Smaller corrections (accepted).**
   - `validate()` parses the proxy URL under a guard before reading its
     scheme (policy.py:135), and `Route.proxy_scheme` no longer raises.
     Test: `test_malformed_proxy_host_is_a_policy_violation`, with the
     auditor's bracketed host.
   - The claims about "no configured credentials" and the filtering-proxy
     requirement are annotated above.
   - Profile identity is per source and name, as the auditor says. The
     `decisions.md` wording matches.

### Answers to the auditor's answers

6. **Pacing (accepted).** A per-origin lock (ratelimit.py:50) is held from
   the pacing check through the wait. The next permitted start is computed
   from the clock *after* the wait (ratelimit.py:76). An overrunning sleep
   now delays later requests instead of letting them start together.
   Holding the concurrency slot during the wait is kept, as the auditor
   allowed, and the throughput cost is documented.

   Tests:
   - `test_spacing_is_measured_from_actual_admission`: the auditor's 1 s
     interval with 1 s overruns. Admissions were 0, 2, 2; they are now
     spaced at least 1 s apart.
   - `test_concurrent_admissions_are_spaced`, with three threads.

7. **H3 (accepted).** H3 stays open and rated high. The PREREQFUNCTION
   proposal is withdrawn, because that callback runs after the connection
   and TLS handshake. For a future direct-route control, the candidate is
   `CURLOPT_OPENSOCKETFUNCTION` [curl-opensocket]. It receives the resolved
   address before `connect()`, and returning `CURL_SOCKET_BAD` refuses the
   connection. curl_cffi exposes the option constant. Whether its callback
   bridge supports it is untested. Origin allowlists remain only an adapter
   convenience, not address verification.

8. **M2 chain bound (accepted).** It is documented as
   `(max_redirects + 1) × limit`, which is 1,200 MiB of accepted decoded
   body data at the defaults. That figure excludes copies, headers,
   concurrent requests and processing. A chain budget stays optional, and
   will be reconsidered when retrieval memory goals are set.

9. **H1 POST-to-GET and H2.** As the auditor says, a cross-origin
   POST-to-GET is acceptable only once ambient authority is controlled. That
   means stored credentials (H2), destination cookies, and data in the
   target URL. H2's planned fix (source binding, credentials attached only
   while on the request's initial origin, anonymous preflight) is not yet
   implemented. The holds on live authenticated integrations and
   unrestricted retrieval remain.

## Revision after second review

Added 2026-12-12 in reply to the
[re-review](transport-audit-revision-review.md). Earlier sections are kept
as reviewed. Every item below is **fixed, pending independent re-review**,
unless it is marked deferred.

**Method.** For each finding:
1. The claim was reproduced or checked against the current code.
2. A regression test was written and run *before* the fix. The new tests
   gave 20 failures and 6 errors on the unfixed code; the errors were calls
   to APIs the fixes add.
3. The fix was applied, and the full suite was run.
4. Each fix was mutation-tested: removed in a scratch copy of the code to
   confirm that its test fails.

Results: **111 tests pass** (previously 89), and `git diff --check` is clean.
Only loopback fixtures, synthetic values and mocked backend errors were
used. Line numbers refer to the working tree when this was written.

### A. `sent=False` after a delivered POST (finding 1): accepted

**Evidence.** The auditor's case reproduced. A loopback server read the
whole POST body (`abcd`), then replied without an HTTP status line. libcurl
returned code 1 with `REQUEST_SIZE` = 141, and the transport reported
`PolicyViolation` with `sent=False`.

A probe of libcurl's `REQUEST_SIZE` (bytes of request issued, which
curl_cffi attaches to the exception's response) gave:

```
case                              code  REQUEST_SIZE
non-HTTP reply after POST read       1  141
connection refused                   7  0
SOCKS proxy refused                  7  0
SOCKS host unreachable              97  0
name resolution failure             28  0
stall after request written         28  86
```

So the old code list was wrong in both directions. Code 1 was reported
unsent after delivery. A resolution failure that surfaced as code 28 was
reported sent when nothing had been written. That second error was
conservative, so it was not unsafe.

**Change** (client.py:91–110, 473, 488).
- `sent=False` now requires two pieces of evidence:
  - a code for a failure before the request is written (5, 6, 7, 35, 60 or
    97);
  - `REQUEST_SIZE == 0` for the transfer.
- A missing or non-integer size counts as sent.
- Code 1 is removed from the set and now maps to `UpstreamError`, not
  `PolicyViolation`. Schemes are checked before libcurl runs, so code 1
  cannot be a local policy refusal.
- Code 28 with zero bytes stays conservatively sent. A timeout code alone
  does not identify the phase it happened in.

**Tests:**
- `test_code_1_after_post_was_received_reports_sent` (loopback).
- `test_refused_connection_after_earlier_success_is_unsent`, which shows the
  size describes this transfer, not the handle's history.
- `DeliveryClassificationTests` (mocked errors):
  - `test_proven_unsent`;
  - `test_bytes_written_means_sent_whatever_the_code`;
  - `test_missing_evidence_means_sent`;
  - `test_ambiguous_codes_mean_sent`.
- Existing: `test_not_sent_when_nothing_was_dispatched`.

### A2. libcurl silently re-sent a POST (new finding): accepted, needs re-review

**Evidence.** This is not in any review, and was found while testing
whether `REQUEST_SIZE` survives libcurl's internal retries. A loopback
server answered a GET on a keep-alive connection, then read a POST on the
same connection and closed it without replying. libcurl reconnected and
sent the POST again. The server recorded `order-1` twice, and the caller
saw one success. `REQUEST_SIZE` was 290, covering both attempts. The
statement in `decisions.md` that "the transport makes no retries" was
therefore false.

**Change** (client.py:74, 451). Every method except GET, HEAD and OPTIONS
sets libcurl's `FRESH_CONNECT` for that request. A new connection is opened,
so libcurl has no reused connection to retry on. For the three safe methods
the reconnect is kept, and documented in `errors.py`.

The option is set on curl_cffi's per-thread handle (`Session.curl`) just
before each request. This relies on two internals of curl_cffi 0.17.1:
- non-streaming requests use that handle;
- `set_curl_options` does not reset `FRESH_CONNECT`.

Streaming requests use a duplicated handle and are not used by the
transport. Re-check this if curl_cffi is upgraded.

**Cost.** One extra TCP and TLS handshake per non-idempotent request. The
connection fingerprint may also differ from a browser's for POSTs.

**Tests:**
- `test_libcurl_does_not_silently_resend_a_post`: exactly one POST
  delivered.
- `test_safe_method_on_dead_reused_connection_may_reconnect`: documents
  the behaviour kept for safe methods.

**Re-review.** Whether HTTP/2 connections, which the `chrome` profile may
negotiate with real servers, follow the same retry path was not tested.
The local fixtures speak HTTP/1.1 only.

### B. Delivery state lost through preflight and event sinks (finding 2): accepted

**Evidence.** Reproduced by tests:
- A preflight rejected by its predicate after a 200 reported `sent=False`.
- Wrapping a `ResponseTooLarge` (sent) in `RouteUnavailable` reset the
  flag.
- An event sink that raised during a POST's response event replaced the
  request's outcome.

**Change.**
- Preflight copies `sent` when it wraps an error (client.py:206) and sets it
  True when a response arrived but failed the predicate (client.py:210).
- `_emit` (client.py:220) catches any exception from the sink, so it can no
  longer mask the primary error, its delivery state or a successful result.
  The failure is reported as a `RuntimeWarning` that names only the
  exception type.

**Alternative considered.** Letting sink errors propagate, chained to the
primary error. Rejected, because the transport would then lose the result
of a completed request.

**Tests:**
- `test_preflight_rejection_after_response_reports_sent`.
- `test_preflight_wrapping_preserves_sent`, which also checks that an
  unreachable target stays unsent.
- `test_event_sink_failure_does_not_mask_delivery_or_result`.
- `test_event_sink_failure_does_not_replace_primary_error`.

**Limitation.** Exceptions such as `KeyboardInterrupt` are not caught.

### C. Credential body headers after a rewrite (finding 3): accepted

**Evidence.** Reproduced. A credential holding `Content-Type` and `Digest`
sent both on the empty GET after a same-origin POST → 303.

**Change** (client.py:340). The body-header filter now runs on the fully
merged headers (profile, caller and credential), after credentials are
added.

**Not adopted: rejecting body headers in `Credential`.** Filtering covers
all layers in one place. Rejecting them would also refuse unusual but
legitimate same-origin signed requests.

**Tests:**
- `test_credential_body_headers_removed_after_rewrite`, which also checks
  that `Authorization` is kept.
- `test_approved_profile_body_header_removed_after_rewrite_on_later_hops`:
  an approved `Digest` through A → 303 → B → A.

This is separate from H2. The stored `Authorization` still goes to its
origin on redirected hops.

### D. Rate limiter (finding 4): accepted, part deferred

**Evidence.** The auditor's case reproduced. Admissions at 0, 2, 4 and 6;
with deadline 7.5, the next admission yielded at 8 and recorded 9.

**Changes** (ratelimit.py):
- **Deadline after the wait.** After the wait, the deadline is rechecked
  before anything is recorded or yielded (line 124). A refused turn
  consumes nothing.
- **Bounded per-site state.** Per-site state (lock, user count, next start)
  is evicted when no thread holds or waits for it and its interval has
  expired. Eviction runs when more than `SWEEP_ABOVE` (64) origins are
  tracked (lines 48, 80, 94). The user count is guarded by the registry
  lock, so a holder or waiter is never evicted. An unexpired interval is
  kept, so pacing is preserved.
- **One clock.** `Transport` now refuses a limiter whose clock is not
  `time.monotonic` (client.py:155). Deadlines and libcurl timeouts run on
  real monotonic time. The clock is exposed as `RateLimiter.clock`.
- **Concurrency test.** Thread joins are bounded, and the test asserts
  three admissions.

**Lock review.** I agree with the auditor's analysis; no lock cycle
exists. The order is permit → registry (brief, never held while waiting) →
origin lock. Every acquisition has a matching `finally`.

**Deferred: holding the concurrency permit while waiting for pacing.** This
can delay unrelated sources. Releasing it during the wait needs
re-acquisition with deadline handling and per-origin queuing. The current
workload (paced study discovery on one machine) does not need that
throughput, and the trade-off is documented in the class docstring.

**Deferred: a timeout on the registry mutex.** It is held only for dict
operations and O(n) sweeps, never for waiting.

**Tests:**
- `test_admission_refused_when_sleep_overruns_the_deadline`.
- `test_idle_origin_state_is_evicted`: 1,000 origins leave at most 65.
- `test_unexpired_intervals_are_not_evicted`.
- `test_held_or_awaited_origin_is_not_evicted`: white-box, with the interval
  already expired so only the user count protects the state. A first,
  black-box version did not catch the removal of the user-count check,
  because the waiter's unexpired interval protected it anyway. It was
  replaced, and the black-box scenario was kept as
  `test_waiter_on_busy_origin_is_admitted_after_sweeps`.
- `test_transport_requires_monotonic_limiter_clock`.
- `test_concurrent_admissions_are_spaced` (strengthened).

### E. Profile identity with case-duplicate names (finding 5): accepted

**Evidence.** Confirmed by inspection and by test. A mapping with both
`Accept` and `accept` was accepted. Equality ignored order, while merging
kept the last value.

**Change** (credentials.py:81). The shared header validator refuses names
that differ only in case. It applies to caller, profile and credential
headers. With duplicates impossible, equal profile mappings send the same
headers.

Profiles that differ only in name case (`Accept` vs `accept` with the same
value) still compare unequal. Reusing a name for them is refused as a
redefinition, which is conservative and harmless.

**Test:** `test_duplicate_case_insensitive_names_are_refused`.

### F. What the deadline guarantees (finding 6): accepted

**Evidence.** Reproduced. With a 0.2 s deadline and an event sink that
sleeps 0.3 s, the request returned success after about 0.5 s.

**Change.**
- The `TransportPolicy.deadline` comment (policy.py) now states what is
  bounded: dispatch of each hop, and each hop's libcurl transfer limited to
  the time remaining. It also states what is not: Python-side processing,
  event callbacks and the final copy.
- `Response.late` (client.py:127, 406) records late completion. The
  completed result is still returned, because an exception could not undo a
  delivered submission and would invite a retry.

**Test:** `test_late_completion_is_kept_and_marked`.

### Status of the other rows

- **H2 and H3 remain open and unchanged.** H3 is rated high. The holds on
  live authenticated integrations and unrestricted URL retrieval remain.
- **M2, M3, ports, CA env and policy:** confirmed by the re-review. No
  change.

### For independent re-review

1. **The `REQUEST_SIZE` evidence rule (A).** Is zero bytes plus a
   pre-request code sufficient? Are there paths (HTTP/2, proxy CONNECT,
   TLS early data) where request bytes can reach the server while
   `REQUEST_SIZE` stays 0?
2. **The `FRESH_CONNECT` fix (A2).** Its reliance on curl_cffi internals,
   and whether keeping libcurl's reconnect for GET, HEAD and OPTIONS is
   acceptable.
3. **Event-sink failures (B).** Swallowing them with a warning.
4. **Eviction correctness under concurrency (D),** in
   `ratelimit.py` `_join`, `_leave` and `_sweep`.
5. **The test fixture.** `ScriptedServer` in `tests/transport/servers.py`
   now handles each connection on its own thread. The single-threaded
   version deadlocked on keep-alive.

## Revision after third review

Added 2026-12-12 in reply to the
[third review](transport-audit-third-review.md). Earlier sections are kept
as reviewed. New corrections are **fixed, pending independent re-review**.
Nothing is described as resolved merely because its documentation was
narrowed.

**Method.** For each finding:
1. The claim was reproduced independently.
2. A regression test was written and run before the fix. The 12 failures
   were for the intended reasons: a `RuntimeWarning` escaping under
   warnings-as-errors, an `OSError` from the warning hook, exceptions from
   predicates, `False` and an unpopulated response accepted as evidence,
   and absent APIs.
3. The fix was applied.
4. Each fix was mutation-tested: removed in a scratch copy of the code. All
   9 mutations were caught.
5. The timing- and concurrency-sensitive tests (43 per run) were repeated
   10 times, with no failures.

Results: **126 tests pass** (previously 111), and `git diff --check` is
clean. Only loopback fixtures, a temporary self-signed certificate and
synthetic bytes were used. There was no external traffic and no real
credentials. No dependency was added: the HTTP/2 fixture is about 120
lines of frame handling in `tests/transport/servers.py`.

### 1. HTTP/2 retransmission despite FRESH_CONNECT (A2): accepted

**Reproduction.** `H2Server` (servers.py:473) negotiates `h2` by ALPN,
reads each stream's DATA through END_STREAM and records it. It answers the
first stream with RST_STREAM REFUSED_STREAM, either keeping or closing the
connection, and answers later streams with 200. Through the transport,
with both the `api` and `chrome` profiles and both modes:
- the server recorded the 4-byte body twice, on connections 0 and 1;
- the caller received one 200.

The `api` profile negotiates HTTP/2 as well, so this is not specific to
impersonation.

**Protocol semantics.** RFC 9113 §8.7 says REFUSED_STREAM means the stream
was closed before any processing, and that requests on it can safely be
retried. libcurl's behaviour therefore conforms. It is **repeated
transmission, not duplicate processing**, provided the server honours the
code. The fixture recorded bytes and executed nothing.

**Backend.** The bundled library contains libcurl's general retry routine
(`Curl_retry_request`, and the strings "Connection died, retrying a fresh
connect (retry count: %d)" and "tried %d times before giving up"). No
option to disable it was found. From recollection of libcurl's source, not
re-checked against 8.23, it retries in two cases:
1. a reused connection that returned no response bytes;
2. a refused HTTP/2 or HTTP/3 stream.

`FRESH_CONNECT` removes only case 1. It never gave a broader guarantee, and
the earlier wording in `errors.py` claiming that it did was wrong.

**What the application needs.** The consequential submissions are billed
provider calls, such as annotator LLM requests. What matters is protection
against duplicate *processing*, meaning double charges or double effects.
Single transmission is neither necessary nor sufficient for that:
- **Not necessary:** a conforming server does not process a refused stream.
- **Not sufficient:** an ambiguous failure (`sent=True` with no response)
  leaves the workflow unable to tell whether a retry would duplicate the
  request.

Duplicate protection therefore needs provider idempotency, where a provider
supports it, or reconciliation against the provider's usage records. The
SQLite budget prototype already reconciles charges after a restart.
Re-sending the same body to the same origin discloses nothing new.

**What can be enforced.** Observed with curl_cffi 0.17.1 and libcurl
8.23.0-IMPERSONATE: forcing HTTP/1.1 on a single request works, including
with Chrome impersonation, which I expected might override it. The server
negotiated `http/1.1`.

**Change** (client.py:78, 129, 337, 521, 539). This is an opt-in,
`request(..., single_attempt=True)`. On every hop it sets `FRESH_CONNECT`
and forces HTTP/1.1, which removes both observed retransmission paths. The
default is unchanged: HTTP/2 stays available and the fingerprint is
unaffected.

The docstrings in `errors.py` and `request()` now describe both libcurl
paths and state that nothing provides exactly-once processing. The
HTTP/1.1 keep-alive fix, a fresh connection for every method except GET,
HEAD and OPTIONS, is unchanged.

**Tests:**
- `test_http2_refused_stream_is_retransmitted_by_libcurl`: characterizes
  the default (two transmissions, one 200) for both profiles and both
  modes.
- `test_single_attempt_transmits_once_despite_refused_stream`: one
  transmission over HTTP/1.1 and `sent=True`, for both profiles.
- `test_single_attempt_disables_reconnect_for_safe_methods`: a GET on a
  dead reused connection is not resent.

**Alternatives rejected:**
- *Disabling HTTP/2 globally.* It would change the `chrome` fingerprint for
  every request, and the review asked that it not be done without a
  decision. It is now available per request instead.
- *HTTP/1.1 for all POSTs by default.* This is an operator decision; see
  below.
- *Counting connections (`CURLINFO_NUM_CONNECTS`) to detect a resend.* A
  connection count is not an attempt count.
- *Patching libcurl.* That would mean leaving the pinned dependency.

**Limitations:**
- GOAWAY-triggered retries, HTTP/3, and `Expect: 100-continue` with a 417
  response were not exercised.
- `single_attempt` was verified only against these local fixtures.
- With the `chrome` profile it changes the ALPN offer, so the TLS
  fingerprint differs from the browser's.

### 2. Event-sink failure under warnings-as-errors (B): accepted

**Reproduction.** Under `simplefilter("error", RuntimeWarning)`, a raising
sink caused both a successful POST and a `ResponseTooLarge` to surface as
`RuntimeWarning`, chained to the sink's exception. A `showwarning` hook
that raised `OSError` did the same.

**Change** (client.py:191, 260). `_emit` now:
- records only the exception's type name;
- leaves the `except` block before warning, so no sink exception is chained;
- counts the failure in `Transport.dropped_events`;
- issues the `RuntimeWarning` inside its own guard, so a warning filter set
  to "error" or a failing hook cannot change the outcome.

`KeyboardInterrupt` and `SystemExit` still propagate.

**Tests:**
- `test_sink_failure_under_warnings_as_errors_keeps_success`.
- `test_sink_failure_under_warnings_as_errors_keeps_primary_error`
  (`sent=True` kept).
- `test_failing_warning_hook_does_not_alter_outcome` (success and failure).
- `test_sink_warning_names_only_the_exception_type`: no exception message
  or query string in the warning.
- `test_sink_process_control_exceptions_propagate`.

**Limitation.** A sink that blocks still uses up the request's time budget.
Events remain diagnostics, not a settlement ledger.

### 3. Raising preflight predicate (B): accepted

**Reproduction.** A predicate that raised `TransportError` after a 200
escaped with `sent=False`. A `ValueError` also escaped preflight unwrapped.

**Change** (client.py:243). After a response arrives, the status check and
predicate run inside one guard. Any `Exception` becomes `RouteUnavailable`
with `sent=True`, chained to the original. The message names only the
exception type. Process-control exceptions propagate. Behaviour already
confirmed by the auditor is unchanged: a False return, wrapping of
transport errors, and an unsent unreachable target.

**Tests:**
- `test_preflight_predicate_raising_reports_delivered_failure`, for both
  `TransportError` and `ValueError`, checking `sent` and `__cause__`.
- `test_preflight_predicate_process_control_propagates`.
- Existing: `test_preflight_rejection_after_response_reports_sent` and
  `test_preflight_wrapping_preserves_sent`.

### 4. Delivery evidence and the meaning of `sent` (A): accepted

**Reproduction.** An HTTP proxy that answered CONNECT with 200 and then
closed produced code 35, `REQUEST_SIZE` 0 and `sent=False`. The proxy
recorded the destination host, and the destination received nothing. I
agree with the auditor: under the corrected definition, False is right for
the destination request, but proxy disclosure had already happened.

**Definition** (now in errors.py). `sent` concerns the **destination
application request** on any hop:
- False requires positive evidence that libcurl wrote no byte of it;
- True covers everything else, including ambiguous outcomes;
- receipt is not processing;
- proxy negotiation, which can reveal the destination authority, is
  outside `sent`.

**Changes to `_proven_unsent`** (client.py:107):
- **Strict integer check** (`type(size) is int`), because `False == 0`.
- **The response must be one curl_cffi populated.** In 0.17.1 the error
  path parses the response with getinfo and then sets `response.request`.
  A bare curl_cffi Response defaults `request_size` to 0, so without
  `request` the zero was never measured.
- Codes 5, 6, 7, 35, 60 and 97 are unchanged. Code 1 and code 28 stay
  ambiguous, so they count as sent.

**Setup normalization.** The `FRESH_CONNECT` call now runs in
`_prepare_handle` (client.py:129, called at 521) inside its own `CurlError`
guard. A failure becomes `UpstreamError`, with `sent=False` for that hop,
since nothing was performed. `_run_chain` then marks it True if an earlier
hop had been sent.

**Tests:**
- `test_proxy_negotiation_without_destination_request_is_unsent`, which
  also asserts the proxy recorded the CONNECT.
- `test_non_integer_zero_is_not_evidence`.
- `test_unpopulated_response_is_not_evidence`.
- `test_handle_setup_failure_is_a_transport_error`.
- `test_handle_setup_failure_after_earlier_hop_reports_sent`.
- The existing classification tests now use populated responses.
- The code-1 test now also asserts `curl_code == 1`.

**Limitations:**
- TLS early data (0-RTT) was not exercised.
- The `request` marker is a curl_cffi 0.17.1 internal. Recheck on upgrade.

### 5. ScriptedServer fixture (finding 5): accepted

**Changes** (servers.py:318, 362).
- **Reading requests.** A buffered `_RequestReader` keeps surplus bytes for
  the next request and marks a body cut short as `complete: False`.
- **Replies decided per request.** `ScriptedServer` now takes a
  `respond(request, earlier)` function, called for every request whichever
  connection carries it. So "close after the first POST" applies on any
  socket.
- **Records.** Each request is recorded with connection index, arrival
  sequence, method, path, body and completeness, and `connections` counts
  accepts.
- **Shutdown.** `close()` stops accepting, shuts every connection down and
  joins every handler thread. It reports `leaked_threads`, which tests
  assert is zero before reading the trace.

**Rewritten tests:**
- `test_code_1_after_post_was_received_reports_sent`: full body,
  one connection.
- `test_libcurl_does_not_silently_resend_a_post`: exact trace
  `[(0, GET /warm), (1, POST /order, b"order-1")]` and two connections.
  Removing the fresh-connection fix now fails this test, because the POST
  is resent.
- `test_safe_method_on_dead_reused_connection_may_reconnect`: the trace
  shows reuse, `(0, GET /again)`, then the resend, `(1, GET /again)`.

`HttpProxy` gained a `close-after-connect` mode, and the new `H2Server`
uses the same shutdown pattern.

### 6. Previously confirmed findings: preserved

All earlier tests still pass: credential entity-header removal, limiter
expiry and eviction, case-duplicate rejection, `Response.late`, CA
isolation, the policy guard, size limits and `repr` redaction.

**Interactions checked:**
- `single_attempt` applies to every redirect hop.
- `_emit` takes `Transport._lock` only to increment the counter, and is
  never called while that lock is held.
- The new preflight guard runs after the transport call, so wrapping
  transport errors is unchanged.

The limiter was not redesigned, as the review asked. Its deferred
throughput and sweep-cost trade-offs remain documented.

### Status

H2 and H3 remain open, and the holds on authenticated live integrations
and unrestricted URL retrieval remain.

**Residual risks:**
- Duplicate *processing* by a server that does not honour REFUSED_STREAM.
  For default requests this needs provider idempotency or reconciliation.
- Retransmission paths that were not exercised (GOAWAY, HTTP/3, 417).
- Reliance on curl_cffi 0.17.1 internals: the per-thread handle, the error
  response's `request` attribute, and `FRESH_CONNECT` not being reset.

**Operator decisions:**
1. Which calls must use `single_attempt`. The recommendation is every
   billed or consequential POST on the `api` profile. Fingerprint matching
   is not a goal there, and the cost is one extra connection setup per call.
2. Whether `chrome`-profile submissions need `single_attempt`, given that
   it changes the TLS fingerprint.
3. Whether to require provider idempotency keys or reconciliation before
   enabling consequential submissions. The recommendation is
   reconciliation, extending the budget prototype, since idempotency
   support differs by provider and was not verified.

### For independent re-review

1. `_proven_unsent` and its reliance on the populated-response marker.
2. `single_attempt`: whether HTTP/1.1 on a fresh connection leaves any
   libcurl retransmission path, such as `Expect` with 417, and its effect
   on the fingerprint.
3. The `_emit` guard: whether anything else in the warning path can escape.
4. `H2Server` as a fixture: whether its frame handling is faithful enough
   for the REFUSED_STREAM conclusion.
5. The rewritten `ScriptedServer` and its traces.

## Revision after fourth review

Added 2026-12-12 in reply to the
[fourth review](transport-audit-fourth-review.md) of commit `2c5b204`.
Earlier sections are kept as reviewed. New corrections are **fixed,
pending independent re-review**, and nothing is marked resolved because
its documentation was narrowed. Line numbers refer to the uncommitted
working tree on top of `2c5b204`.

> **Corrected 2026-12-12 (fifth review):** this round was committed as
> `d597e31`, and line numbers match that commit. See the
> [fifth revision](#revision-after-fifth-review).

**Terms used below:**
- *workflow retry*: an explicit new call by Sciencebot.
- *application-followed redirect*: the transport following a redirect
  itself, in `_run_chain`.
- *libcurl internal retry*: libcurl resending on its own, which the caller
  cannot see.
- *repeated transmission*: the body reaching a server more than once, by
  any of the above.
- *duplicate processing*: the server acting on it more than once.

The transport can only influence repeated transmission. Duplicate
processing depends on the server.

**Method.** Each finding was reproduced before any change. 27 of the 37 new
tests failed for the intended reasons before the fixes. The other 10 pass on
both old and new code: GOAWAY characterization, fixture behaviour, backend
pins, and checks of retained behaviour. All 10 code and fixture fixes were
mutation-tested and caught. One fixture check initially missed its
mutation and was strengthened; see item 4.

> **Corrected 2026-12-12 (fifth review):** "27 of the 37 new tests" is
> wrong. The round added **17 test methods** (126 → 143). The pre-fix run
> executed 42 methods (the second, third and fourth review classes) and
> reported `failures=27, errors=2`. Those counts are per subtest, from only
> 4 of the 17 new methods:
> - `test_single_attempt_refuses_body_preserving_redirect` (8 subtests);
> - `test_single_attempt_refuses_method_preserving_redirect_without_body`
>   (4 subtests);
> - `test_preflight_rejects_async_predicates_before_dispatch`;
> - `test_preflight_requires_a_boolean_result`.
>
> "37" came from my own arithmetic and corresponds to no count; "the other
> 10" is equally unfounded. The 13 other new methods were
> characterization, fixture or tripwire tests that pass either way.

**Results:**
- Before: 126 tests pass at `2c5b204`.
- After: **143 pass** (82.7 s), and `git diff --check` is clean.
- Repetition: the 62 TLS, retransmission, timing and concurrency tests were
  repeated 10 times, sequentially with no overlap, with no failures.
- Leak check: running the full suite in one process left no threads and no
  test sockets. The only remaining socket was the harness's standard input.

Only loopback fixtures, temporary self-signed certificates and synthetic
bytes were used, and no dependency was added.

### 1. Repeated POSTs despite single_attempt: accepted

**Reproduction.** Confirmed for both profiles, for 307 and 308, directly
and through a local forwarding proxy. With `single_attempt=True` the POST
reached the origin twice, once per hop, and the caller got 200. This was an
application-followed redirect, not a libcurl retry. The earlier contract
was per hop, and the auditor is right that it did not match what a caller
would assume.

**Contract decision.** `single_attempt` now means one transmission of the
request's method and body for the **whole call**. I considered three
options:
- **Per hop (the previous contract).** Rejected: it lets a server cause a
  second submission, which defeats the purpose.
- **A separate redirect-policy parameter.** Rejected for now. It would add a
  second option whose only safe value for consequential calls is the one
  `single_attempt` now implies. It can be split out if a provider needs
  connection safety but legitimately redirects a submission.
- **One flag covering both levels.** Adopted. It is the smallest change and
  matches the flag's purpose.

**Change** (client.py:58, 509–518; docstring of `request()`).
- A redirect hop "replays" if it keeps a body or uses a method other than
  GET or HEAD (`REPLAY_FREE_METHODS`).
- Replaying hops were already refused across origins. Under
  `single_attempt` they are now refused on any origin, as `PolicyViolation`
  with `sent=True`. A `blocked_redirect` event is emitted.
- These redirects are still followed, because the follow-up is a new
  retrieval, not a resubmission:
  - 303 (HEAD stays HEAD);
  - 301 and 302 after a POST (turned into GET);
  - redirects of a GET or HEAD.
- The default without `single_attempt` is **unchanged**. Same-origin 307
  and 308 still resend the body, and this is now documented as an
  application-followed redirect. I did not change the default, because that
  would silently break POST endpoints that use 307/308 for path
  normalization. Consequential calls should set `single_attempt`.

**Statuses and methods covered by tests:**
- POST with 307 and 308: refused.
- PUT with 301, 302, 307 and 308: refused, since the method is kept.
- POST with 301, 302 and 303: followed as GET.
- GET with every code, through a chain A → B → A: followed.
- HEAD with 307: followed.
- POST → 303 → GET → 307 → GET: followed, with one POST.

Cross-origin protections and credential isolation are unchanged.

**Tests:**
- `test_single_attempt_refuses_body_preserving_redirect`: both profiles,
  both codes, direct and proxied. Each asserts exactly one POST, and one
  proxy connection on the proxied route.
- `test_single_attempt_refuses_method_preserving_redirect_without_body`.
- `test_single_attempt_follows_body_dropping_redirects`.
- `test_single_attempt_follows_retrieval_redirect_chains`.
- `test_single_attempt_post_chain_stops_at_first_replay`.
- `test_default_still_follows_same_origin_body_preserving_redirect`: the
  documented default.

### 2. HTTP/2 GOAWAY retransmission: accepted, characterized

**Reproduction.** The fixture can now send GOAWAY (NO_ERROR) and close.
Results, for both profiles:

```
GOAWAY last-stream-id < stream   two transmissions of the body on (conn 0,
                                 stream 1) and (conn 1, stream 1); caller
                                 gets one 200
GOAWAY last-stream-id = stream   one transmission; error with sent=True
REFUSED_STREAM (both modes)      two transmissions; caller gets one 200
single_attempt + GOAWAY below    one transmission over HTTP/1.1; sent=True
single_attempt + REFUSED close   one transmission over HTTP/1.1; sent=True
```

> **Corrected 2026-12-12 (fifth review):** these were all fresh-connection
> POSTs. On a *reused* HTTP/2 connection, a request answered with a covering
> GOAWAY (or a plain close) was resent. "libcurl's behaviour matches" below
> therefore holds only for fresh connections. See the fifth revision, item 1.

**Protocol.** RFC 9113 §6.8: streams with identifiers above the last-stream-id
in a GOAWAY "were not processed" and can be retried. Streams at or below it
might have been processed. §8.7 says the same of REFUSED_STREAM. libcurl's
behaviour matches. The fixture records what was *received*. The protocol
says the refused or later streams were *not processed*, so this is repeated
transmission, not duplicate processing at a conforming server.

**Change.** No transport change was needed: `single_attempt` already forces
HTTP/1.1, where GOAWAY does not exist. The documentation now lists three
libcurl paths (client.py:83 comment, `errors.py`, `decisions.md`).

**Tests:**
- `test_http2_goaway_below_stream_is_retransmitted`.
- `test_http2_goaway_covering_stream_is_not_retransmitted`.
- `test_single_attempt_transmits_once_against_goaway_server`.
- The REFUSED_STREAM characterization now asserts (connection, stream,
  protocol, body) tuples.

These pin the behaviour of curl_cffi 0.17.1 with libcurl 8.23.0 only;
`test_backend_is_the_validated_version` fails on an upgrade.

**HTTP 417.** The auditor found that curl_cffi blanks the `Expect` header
(`requests/utils.py:750–751`), so a 417 reaches the caller with one
transmission. That is recorded here and in `errors.py`'s scope, but not
re-tested locally.

**Not verified:**
- HTTP/3: not enabled by the transport, and not tested.
- TLS early data (0-RTT).
- Upstream retries by intermediaries.
- An h2-only server refusing HTTP/1.1: the auditor observed that no ALPN
  protocol was selected. Under `single_attempt` such a server may simply
  fail.

### 3. Invalid preflight predicates: accepted

**Reproduction.** An async predicate passed preflight without running, and
Python warned that the coroutine was never awaited. A synchronous function
returning 1, `"yes"`, `[1]` or an awaitable also passed.

**Change** (client.py:134, 150, 263, 286).
- `_require_sync_predicate` raises `TypeError` **before dispatch** for:
  - a non-callable;
  - an async function, or a partial of one;
  - an async generator function;
  - an object whose `__call__` is async.
- After a 200, the result must be exactly a `bool`. Any other result,
  including a coroutine, an awaitable, None, an int, a str, a container, an
  object, or an object whose `__bool__` raises, raises `RouteUnavailable`
  with `sent=True`. The message names only the result type. `__bool__` is
  never called.
- *(Narrowed 2026-12-12 by the fifth review: this applies only to a
  coroutine returned directly; see the fifth revision, item 5.)* A returned
  coroutine is closed without running (`_discard_awaitable`), so
  its body does not run and Python does not warn.
- The behaviour for raising predicates is kept: `sent=True`, cause chained,
  and `KeyboardInterrupt` propagates. No async machinery was added.

**Tests:**
- `test_preflight_rejects_async_predicates_before_dispatch`: asserts nothing
  was sent.
- `test_preflight_requires_a_boolean_result`: ten result kinds, checking
  that the async body did not run and that no "never awaited" warning
  appeared.
- `test_preflight_accepts_true_and_rejects_false`.

### 4. Fixture robustness: accepted

**`H2Server`** (servers.py:475):
- Sockets are wrapped with `do_handshake_on_connect=False` and registered
  before the handshake (line 542), so `close()` can shut down a pending
  handshake.
- `close()` joins the handlers, and counts the accept thread as well
  (line 652).
- It reports `leaked_threads` and `open_connections`.
- The HTTP/1.1 branch keeps the completeness flag and closes on a short
  body.
- Trailing HEADERS no longer reset a stream's body (line 611).
- An unknown action raises an error.
- Records carry the protocol.

**`ScriptedServer`:** counts its accept thread as well, and reports
`open_connections`.

**Tests:**
- `test_h2_fixture_shuts_down_during_tls_handshake`: `close()` takes under
  1.5 s, with no leaks.
- `test_h2_fixture_reports_truncated_http1_body`.
- `test_h2_fixture_keeps_body_across_trailers`: covers padded DATA and
  trailers.

The handshake test at first passed with the fix removed. `close()` gave up
joining the stuck accept thread after 2 s, inside the old 3 s limit, and
the accept thread was not counted. Counting it, and tightening the limit to
1.5 s, made the mutation fail (2.0 s).

**Fixture limits** (stated in its docstring): no HPACK decoding, flow
control or CONTINUATION reassembly, and no method validation. Arrival order
across simultaneous connections is recording order. Chunked uploads are
out of scope.

### 5. Delivery evidence and backend assumptions: accepted, no code change

The auditor showed that a constructed response with `request` set and a
default `request_size` of 0 would qualify as evidence of "unsent". That
object exists only if someone fabricates it: the transport receives
exceptions only from curl_cffi's own error path, which reads `REQUEST_SIZE`
with getinfo before setting `request` (`session.py:448`, `1017–1023`). That
is outside the threat model, so I added no further checks.

Instead, two **backend tripwire tests** detect when the assumption may no
longer hold:
- `test_backend_error_path_populates_delivery_evidence`: a real refused
  connection must give code 7, a non-None `request`, and an integer
  `request_size` of 0.
- `test_backend_is_the_validated_version`: pins curl_cffi 0.17.1 and libcurl
  8.23.0-IMPERSONATE. Its comment lists what to revalidate on upgrade:
  - the error path populating `request` and `REQUEST_SIZE`;
  - the per-thread handle and `FRESH_CONNECT` not being reset;
  - `HTTP_VERSION` being set before impersonation;
  - the `Expect` header being blanked;
  - libcurl's retry paths.

These are unchanged:
- the strict integer zero;
- the conservative code list (code 1 and code 28 count as sent);
- `sent` across redirect hops;
- the distinction between the destination request and proxy negotiation;
- guarded handle setup.

### 6. Operator decisions and duplicate-processing protection

> **Corrected 2026-12-12 (fifth review):** this item described keeping the
> reservation as the only treatment of an ambiguous outcome. The budget
> rules make holding the reservation the *default*. The alternative, release
> while showing the possible charge, may be selected per attempt. Neither
> authorizes a retry. Its recommendation for decision A, "every billed or
> state-changing call", also assumed `single_attempt` bounded billed
> retrievals, which it does not. See the fifth revision, items 2 and 8.

**Correction to my third revision.** It said `single_attempt` costs "one
extra connection setup per call". That is wrong, as the auditor noted: POST
already uses a fresh connection. The incremental effects are:
- HTTP/1.1 instead of HTTP/2;
- an ALPN change, which is observable;
- possible refusal by an h2-only service;
- refusal of same-origin 307/308 redirects.

**Prevention vs detection.** Provider idempotency (a stable key honoured by
the provider) can *prevent* duplicate processing. Reconciliation (matching
usage and charges to attempts) only *detects* it afterwards. `single_attempt`
removes the transport-level paths for repeated transmission. It does not
resolve an ambiguous outcome, `sent=True` with no response.

**How the transport fits the budget rules** (`decisions.md`, "Budget and
recovery rules"). Those already require:
- a durable attempt ID and a reservation before billable work;
- holding the reservation while the charge is unknown;
- recovery by request ID;
- replay only under a provider's no-duplicate guarantee;
- replacements that need their own attempt and authorization.

The transport adds:
- `sent` as input to the "may it have run" decision;
- `single_attempt` to keep each attempt to one transmission;
- a refused redirect replay (`PolicyViolation`, `sent=True`), which should
  be treated like any ambiguous outcome: pause and reconcile, do not
  resubmit.

**Decisions** (each needs operator authorization before it is applied to
real integrations, because they set policy for billed calls):

A. **Which calls use `single_attempt`.**
   - Options: none; every consequential or billed call; or every
     non-idempotent request.
   - Verified: one transmission per call against the local REFUSED_STREAM,
     GOAWAY, keep-alive and 307/308 fixtures.
   - Uncertain: whether each provider works over HTTP/1.1 and needs no
     307/308 on submission.
   - Recommendation: **every billed or state-changing call**, with a
     compatibility check per provider before rollout. Cost is spent once per
     call, and a duplicate cannot be undone.

B. **Chrome-profile submissions.**
   - Options: `single_attempt` always; never; or decided per operation.
   - Verified: HTTP/1.1 was negotiated with the impersonation target. The
     ALPN change is observable. The full fingerprint was not measured.
   - Recommendation: **per operation**. Use `chrome` for retrieval, where
     the default is fine. Today's study plan has no consequential
     Chrome-profile submissions. If one appears, prefer `single_attempt` and
     accept the ALPN difference, unless the site rejects HTTP/1.1; then
     require verified duplicate protection before allowing it.

C. **Idempotency, reconciliation, or both.**
   - Recommendation: **both, where available**. Use provider idempotency
     with a key derived from the durable attempt ID and stable across
     restarts, plus reconciliation for every billed attempt. Where a
     provider offers no idempotency, reconciliation is the only control. An
     ambiguous outcome must then pause the step (keeping the reservation),
     not resubmit.
   - No provider's idempotency support was evaluated, and none is assumed.
   - Implementing this means provider adapters, which are deferred until
     you decide.

### 7. Previously confirmed findings: preserved

The full suite passes unchanged for:
- cross-origin and header protections;
- credential entity-header removal;
- event-sink isolation, including warnings-as-errors;
- limiter expiry and eviction;
- rejection of case-duplicate headers;
- `Response.late`;
- CA isolation, the policy guard, size limits and `repr` redaction.

Audit findings H2 (credential authorization, not the HTTP/2 protocol) and H3
(resolved-address filtering) remain open. The holds on live authenticated
integrations and unrestricted URL retrieval remain.

### For independent re-review

1. The whole-call `single_attempt` contract and the replay rule, including
   whether following a 303 after a POST is acceptable for consequential
   calls.
2. `_require_sync_predicate`: anything it misses, such as decorated async
   callables.
3. `H2Server`'s GOAWAY handling, and whether "below" (`stream - 2`, or 0) is
   a faithful test of RFC 9113 §6.8.
4. The backend tripwire tests, as the guard on curl_cffi internals.
5. Whether the residual-risk row now states the open risks accurately.

## Revision after fifth review

Added 2026-12-12 in reply to the
[fifth review](transport-audit-fifth-review.md) of commit `d597e31`.
Earlier sections are kept as reviewed, with dated corrections added where
the fifth review disproved them.

The changes below are uncommitted, on top of `d597e31`, and line numbers
refer to that working tree. New corrections are **fixed, pending
independent re-review**. Characterized backend behaviour and accepted risks
are labelled as such.

> Correction (2026-12-13): this round was committed and pushed as
> `f342be7` before the sixth review. Round six renamed 8 methods, not 7.
> Billed-retrieval advice in item 1 is superseded. See
> [Revision after sixth review](#revision-after-sixth-review), item 9.

**Method and counts:**
- 19 new test methods were added, and 7 existing methods were renamed or
  rewritten for the new controls: `single_attempt` was removed, see item 3.
- Pre-fix run, the four review classes, 61 methods: **19 methods failed.**
  - 13 failed only because the new parameters did not exist yet.
  - 6 failed on the defects: a `__class__` property hiding delivery; a
    disguised awaitable's `close()` being called; two async-callable kinds
    dispatched; a body resent on a reused connection; `single_attempt`
    still accepted.
  - The runner counted `failures=3, errors=55`, per subtest.
- Characterization, fixture and tripwire tests passed before and after.
- After: **162 tests pass** (143 before, at `d597e31`), with 0 skips, and
  `git diff --check` is clean.
- **Mutation testing**, 14 mutations, each removing one fix in a scratch
  copy, run against the four review classes. All were detected:
  - removing the replay guard: by the two redirect-refusal tests;
  - no fresh connection under `refuse_replay`: by
    `test_refuse_replay_prevents_reused_connection_resend` and
    `test_refuse_replay_disables_reconnect_for_safe_methods`;
  - no fresh connection for requests with a body: by
    `test_request_with_a_body_never_reuses_a_connection`;
  - no decision-B refusal: by
    `test_force_http1_is_refused_for_impersonating_profiles`;
  - no HTTP/1.1 override: by both `force_http1` transmission tests;
  - ignoring `follow_redirects`: by
    `test_follow_redirects_false_returns_the_redirect_unfollowed`;
  - narrowing the predicate guard to `ValueError`: by the third-round
    raising-predicate test;
  - the non-exact coroutine check: by the disguised-awaitable test;
  - no partial unwrap, or no async-generator `__call__` check: by the
    early-rejection test;
  - no fixture action validation, or no failure reporting in either
    fixture: by the two fixture-failure tests;
  - no GOAWAY processing history: by the reused-connection
    characterization.
- **Repetition:** 81 test methods (the four review classes, the
  rate-limiter tests, and the direct-route deadline, timeout, concurrency
  and TLS tests) were run **10 times sequentially, with no overlap:** 10
  passed, 0 failed, 0 skipped, 558 s in all.
- **Leak check:** the full suite, run in one process with all warnings
  recorded, left no non-main threads and no sockets except the harness's
  standard input, and produced 0 unawaited-coroutine warnings.

### 1. Resend after a covering GOAWAY on a reused connection: accepted, characterized

**Reproduction**, both profiles. A GET warmed the connection (stream 1).
The next request on stream 3 was answered with GOAWAY covering the stream
(last ID 3), GOAWAY below it (last ID 1), or a **plain close with no
GOAWAY**. For both a GET and an OPTIONS with a body, **all three** were
resent on a new connection (connection 1, stream 1), and the caller saw 200.

Controls on a *fresh* connection (POST or OPTIONS with a body, stream 1):
- the covering GOAWAY and the plain close were **not** resent (`sent=True`
  error);
- only the GOAWAY below the stream was resent.

**Interpretation, limited to what the trace shows.** Since a plain close on
a reused connection also triggers the resend, the resend does not depend on
the GOAWAY. The trace is consistent with libcurl's handling of a reused
connection that fails before a response. I cannot tell from the wire which
internal branch ran, or when libcurl read the frame.

RFC 9113 §6.8 permits retrying streams above the last-stream-id. For a
stream at or below it, processing was *possible*. So on a reused connection
the resent stream may already have been processed, and that is **possible
duplicate processing**. The fixture executes nothing, so no duplicate was
demonstrated.

**Changes:**
- **Requests with a body never reuse a connection** (client.py:631). Under
  the old rule an OPTIONS with a body was resent with its body.
- `refuse_replay` and `force_http1` make every hop fresh, which removes
  this path for the requests that use them.
- The unconditional claim that a covering GOAWAY is never retried is
  corrected in `errors.py`, `client.py:74–89`, `decisions.md`, and by a
  dated note in the fourth revision.

**Tests:**
- `test_reused_http2_connection_resends_after_goaway_or_close`:
  characterization, both profiles, three modes. It asserts the exact trace
  and the GOAWAY last-stream-id sent.
- `test_fresh_http2_connection_is_not_resent_after_covering_goaway_or_close`:
  control.
- `test_request_with_a_body_never_reuses_a_connection`: regression.
- `test_refuse_replay_prevents_reused_connection_resend`.

**Residual risk.** A bodyless GET, HEAD or OPTIONS without these controls
can still be resent after a reused connection fails. That is acceptable for
free retrieval. For billed retrieval, use `refuse_replay` or
`follow_redirects=False` (item 2).

### 2. `single_attempt` limited submissions, not billed retrievals: accepted

**Reproduction.** `test_refuse_replay_still_follows_retrieval_redirect_to_same_url`:
a GET or HEAD redirected by 307 to its own URL is sent twice, by design.

**Assessment.** The name `single_attempt` overpromised. It did not limit
requests, did not cover the reused-connection path for every request, and
could not be applied to browser profiles under decision B.

**Change:** it is replaced by three controls with narrow names. They are
listed in item 3; `follow_redirects=False` is the new one for this
finding. It returns the first response, a 3xx included, unfollowed, so a
call makes exactly one transport-level request. libcurl's connection-level
resends still apply, and `refuse_replay` or `force_http1` limit those.

**Where policy belongs.** The transport provides the mechanism. Which
operations need it is for the provider adapter and the approved plan.
Billed retrievals should use `follow_redirects=False`, and the adapter
should treat any further hop as a separately authorized and reserved
request. The alternative is a reservation covering a verified upper bound
for the whole chain, `(max_redirects + 1) ×` the per-hop price.

**303 after a POST** stays allowed under `refuse_replay`, because it does
not resend the submission. For consequential calls, the follow-up GET may
reach an origin with its own credentials (audit H2 is open), cookies or
charges. So the recommendation for consequential submissions is
`follow_redirects=False`: the adapter then records the provider request ID
from the 303 response before deciding on a follow-up. A failed follow-up
says nothing about whether the original submission succeeded.

**Tests:**
- `test_follow_redirects_false_returns_the_redirect_unfollowed`: GET, HEAD
  and POST × 301, 302, 303, 307 and 308, each asserting one request.
- `test_refuse_replay_still_follows_retrieval_redirect_to_same_url`.

### 3. Separating the controls; decision B: accepted

**Decision B** (`decisions.md`): browser-profile traffic must not deviate
from the prevalent browser fingerprint. The documents disagreed. The
handoff I wrote said the HTTP/1.1 override would be refused "unless it is
explicitly allowed", but the decision text contains no exception. That
wording was mine, not the operator's. **There is no exception:** the
handoff is corrected, and the code provides no override.

**Change** (client.py:189, 413, 469, 537, 561, 631, 655). `single_attempt`
is removed; passing it is now a `TypeError`. It is replaced by:
- **`refuse_replay`**: refuses a redirect that would resend the method or
  body, and makes every hop fresh. The HTTP version is unchanged, so it can
  be used with any profile.
- **`force_http1`**: fresh HTTP/1.1 on every hop. With an impersonating
  profile it raises `PolicyViolation` before dispatch, with `sent=False`.
- **`follow_redirects`**: see item 2.

Existing protection is kept. `refuse_replay=True` plus `force_http1=True`
reproduces the old `single_attempt` for the `api` profile. No production
caller used `single_attempt`. The removal is loud, a `TypeError`, not
silent.

**Residual risk under decision B:**
- Browser-profile submissions keep HTTP/2, so libcurl's REFUSED_STREAM and
  GOAWAY-below resends remain. RFC 9113 says the server did not process
  those.
- A server that ignores those semantics could process twice.
- `test_refuse_replay_on_browser_profile_leaves_http2_resend_paths`
  documents this.

Consequential browser-profile submissions therefore need provider
idempotency or reconciliation (decision C). Today's plan has none. No
live-site fingerprint testing was done.

**Tests:**
- `test_force_http1_is_refused_for_impersonating_profiles`.
- `test_refuse_replay_keeps_http2_for_the_browser_profile`.
- `test_refuse_replay_on_browser_profile_leaves_http2_resend_paths`.
- `test_single_attempt_is_no_longer_accepted`.
- The renamed tests: `test_refuse_replay_*` (redirect rules),
  `test_force_http1_transmits_once_despite_refused_stream` and
  `test_force_http1_transmits_once_against_goaway_server` (`api` profile).

**Alternative rejected: keeping `single_attempt` as an alias.** It would
have to force HTTP/1.1 and so fail for every Chrome caller, and its name
would keep overpromising.

### 4. Preflight result inspection: accepted

**Reproduction.** Two results from the auditor's cases:
- a predicate result whose `__class__` property raised `TransportError`
  escaped with `sent=False`;
- a result claiming to be a coroutine through `__class__` had its own
  `close()` called. `inspect.iscoroutine` uses `isinstance`, which consults
  `__class__`.

**Change** (client.py:169, 315 and the guarded block around it):
- The whole post-response step is in one guard: calling the predicate,
  `type(result) is not bool`, coroutine cleanup, and `passed = result is
  True`. Any `Exception` becomes `RouteUnavailable` with `sent=True`,
  chained to the original.
- `type()` and `is` read the real type, never `__class__`.
- `_discard_awaitable` uses an exact `type(result) is types.CoroutineType`,
  so only a genuine native coroutine is closed.
- Process-control exceptions propagate.

**Tests:**
- `test_preflight_result_class_property_cannot_hide_delivery`.
- `test_preflight_does_not_call_cleanup_on_disguised_awaitable`.
- Existing: the raising-predicate, bool-result and process-control tests.

### 5. Async predicates and coroutine cleanup: partially addressed, limits documented

**Rejected before dispatch now** (client.py:140, 154), judged statically
with `inspect.getattr_static`, so no application descriptor runs:
- async functions and async generator functions;
- objects whose `__call__` is either;
- `functools.partial` chains around any of these, including a partial of
  an async callable instance.

Test: `test_preflight_rejects_more_async_callables_before_dispatch`.

**Deliberately not rejected early:** synchronous wrappers around async
code, such as a `functools.wraps` decorator. A wrapper may legitimately
convert the result, and unwrapping would second-guess caller code. Its
coroutine result fails the bool check after dispatch, with `sent=True`, and
is closed without running. Test:
`test_preflight_sync_wrapper_returning_coroutine_fails_closed_after_dispatch`.

**Nested coroutines** inside containers or custom awaitables fail closed.
The transport does not traverse them or call their methods, so they remain
the caller's to close. If the caller drops them, Python may warn that they
were never awaited. That is a caller configuration error and an accepted
limitation, not a transport correctness issue: no body runs, and the
result is never accepted. Test:
`test_preflight_nested_coroutines_fail_closed_and_stay_with_the_caller`.

**The precise guarantee:** only a coroutine returned *directly* is closed by
the transport, without running and without a warning.

### 6. Fixture correctness: accepted

**Changes** (servers.py:362, 367, 533, 593, 668, 676):
- **Unexpected failures surface.** An unknown action raises `FixtureError`
  (`ACTIONS` validates both branches). Handlers treat only `OSError` as an
  expected network event. Any other exception is recorded, and `close()`
  raises `AssertionError` for it (`_raise_failures`). `ScriptedServer`
  also rejects non-bytes replies and reports responder exceptions.
- **GOAWAY last-stream-id** for "below" is now the highest stream the
  connection answered with 200, from processing history, instead of
  `stream − 2`. Its sequential-processing assumption is stated in the
  docstring.
- Sent GOAWAYs are recorded in `goaways`.
- A new "close" action closes with no frame.

**Kept:** deterministic shutdown, accounting of threads (accept thread
included) and sockets, HTTP/1.1 completeness, and HTTP/2 trailers.

**Tests:**
- `test_h2_fixture_unknown_action_is_reported`.
- `test_scripted_fixture_responder_failure_is_reported`.
- The reused-connection characterization asserts `goaways`.

The fixture is still not a general HTTP/2 implementation: no HPACK
decoding, flow control, CONTINUATION or multiplexed processing.

### 7. Backend delivery-evidence tripwires: accepted

**Change.** `test_backend_measures_request_size_after_receipt`. The server
reads the full POST body and replies with non-HTTP bytes (code 1). The
original backend response (`exc.__cause__.response`) has a non-None
`request` and an `int` `request_size` greater than 0. Together with the
refused-connection test, which expects 0, this shows that `REQUEST_SIZE` is
actually measured, not left at its default.

`test_backend_blanks_expect_for_large_bodies` is a cheap behavioural
tripwire for the 417 analysis: a 1.1 MB POST arrives once, without
`Expect`.

**No further hardening** against fabricated responses: they are outside the
threat model. These remain unchanged:
- the strict integer check;
- the conservative code list (codes 1 and 28 count as sent);
- `sent` across redirect hops;
- the distinction between proxy negotiation and the destination request.

**Still depends on curl_cffi 0.17.1 internals:**
- the error path setting `request` after getinfo;
- the per-thread handle and `FRESH_CONNECT` not being reset;
- `HTTP_VERSION` being set before impersonation;
- `Expect` blanking.

The version tripwire forces revalidation on upgrade.

### 8. Budget rules and decisions A and C: documentation corrected, decisions open

The transport text in `decisions.md` now follows the budget rules. An
uncertain outcome, including a refused redirect replay with `sent=True`,
counts as a possible charge. Its reservation follows the attempt's saved
selection: hold it (the default), or release it while showing the possible
charge. The distinctions that apply, all from the budget rules:
- **Neither treatment authorizes a retry.**
- Replaying the same attempt needs a provider guarantee of no duplicate
  execution or charge, within its retention window.
- A replacement needs its own attempt ID, reservation, and an approved
  retry allowance.
- Only provider confirmation establishes zero execution and zero charge.
- A saved result is reused, with usage reconciled later.
- Recovery goes through the provider request ID.
- Idempotency *prevents* duplicates; reconciliation only *detects* them.

The financial rules themselves are unchanged.

**Billed redirect hops.** Recommended: `follow_redirects=False`, with each
hop a separate attempt and reservation. Alternative: one reservation for a
verified bound over the whole chain.

**A (recommendation revised; still needs your approval):**
- For billed or state-changing submissions on the `api` profile, use
  `refuse_replay=True` + `force_http1=True` + `follow_redirects=False`,
  after a compatibility check per provider.
- For billed retrievals, use `follow_redirects=False`, plus
  `refuse_replay=True` so the connection is fresh.
- Costs relative to a default POST, which already uses a fresh connection:
  - HTTP/1.1 for submissions;
  - a fresh connection, so an extra handshake, for billed GETs;
  - redirects handled by the adapter.
- Risk: an h2-only provider would fail closed.

**C (unchanged recommendation; still needs your approval):**
- Use provider idempotency, with a key derived from the durable attempt ID
  and only within the provider's verified guarantee and retention window,
  together with reconciliation of every billed attempt.
- Without a guarantee, recover by request ID and pause on ambiguity.
- No provider guarantee has been verified.
- Implementing this needs provider adapters, which are deferred.

**B:** decided by you, and implemented in item 3.

### 9. Documentation accuracy: accepted

- **Test counts:** investigated and corrected with a dated note in the
  fourth revision. Round five added 17 methods. The 27/2 figures were
  per-subtest counts from 4 methods, and "37" was my error.
- **Commit status:** round five is `d597e31`. That is noted in the fourth
  revision, the status table and the handoff.
- **Residual-risk row:** rewritten in the status table. It now covers
  default same-origin replay, the reused-connection path, HTTP/2 under
  decision B, safe-method resends, billed retrieval hops, and the external
  uncertainties.
- **Coroutine, preflight and GOAWAY statements:** narrowed by dated notes
  and by items 1, 4 and 5.

### 10. Retained controls

The full suite passes for all earlier controls. Audit finding H2
(credential authorization, not the HTTP/2 protocol) and H3 (resolved-address
filtering) remain open. The holds on authenticated live integrations and
unrestricted URL retrieval remain.

### For independent re-review

1. The three controls and the removal of `single_attempt`, including
   whether `refuse_replay` should also stop a 303 follow-up.
2. The decision-B guard: `force_http1` refused for impersonating profiles,
   with no exception path.
3. The reused-connection characterization, and the "fresh connection for
   any request with a body" rule.
4. The guarded preflight path and `_is_async_callable`.
5. The fixture failure surfacing, and the GOAWAY last-stream-id derived
   from processing history.
6. The budget wording in `decisions.md` against the budget rules.

## Revision after sixth review

Added 2026-12-13 in reply to the
[sixth review](transport-audit-sixth-review.md) of commit `f342be7`.
Earlier sections stay as reviewed; dated corrections are added below and in
item 9. The review document is included unchanged in the commit with this
revision. Line numbers refer to that commit. New changes are **fixed,
pending independent re-review**. Characterized backend behaviour and
accepted risks are labelled as such.

**Evidence labels used below:**
- *reproduced:* I re-ran the reviewer's case on loopback before changing
  anything;
- *reasoning:* an implementation argument, not separately tested;
- *assumption:* not verified.

**Method and counts:**
- Baseline at `f342be7`: `.venv/bin/python -B -m unittest discover -s tests
  -t . -v`, **162 tests, OK**, 92.7 s.
- Reproduction, before any change: one scratch probe (synthetic markers,
  loopback, mocked backend call) reproduced findings 1–5. Results: a
  reassigned profile let an HTTP/1.1 override reach the backend with
  `chrome146` impersonation; a flip-flopping truth value was dispatched; the
  string `"false"` *followed* redirects; the two metaclass cases surfaced
  with `sent=False`; a sink exception with a raising metaclass `__name__`
  **escaped `_emit` and replaced a successful result** (the review reported
  this one by inspection); `__code__` was read twice; a raising `__class__`
  property aborted before dispatch; a responder `OSError` was hidden.
- New tests: **25 methods**, all in `SixthReviewTests`. One existing
  method was rewritten in place (item 6). None removed or renamed.
- Pre-fix run of the 25 new methods against `f342be7`: **85 failing
  subtests** (65 failures, 20 errors, counted per subtest by the runner)
  in **13 methods**. The other 12 passed before the fix, as expected:
  - characterization: the warmed-retrieval, fresh-retrieval and
    backend-Expect tests;
  - guarantees that already held: `force_http1` with both retrieval
    controls, the fresh-connection/one-hop test, the decision-B
    every-combination refusal, protocol selection, nested transport
    errors, descriptor binding, synchronous forms, disconnect tolerance,
    and the unsolicited 417.

  The rewritten same-URL test also passed before the fix, because it
  corrects the test, not the code.
- After: **187 tests pass** (162 + 25), 0 skips; `git diff --check` clean.
  Sequential repeats and cleanup results are under "Verification" below.

### 1. Decision B and mutable session identity: agreed, fixed

**Root cause** (reproduced). `TransportSession.profile` was a plain
attribute. The backend was built from `profile.impersonate` once, but the
decision-B check read the *current* attribute, so a reassigned profile and
the backend disagreed. The controls were then converted with `bool()`, a
second evaluation of any user-supplied truth value, and `"false"` is
truthy.

**Changes:**
- `source` and `profile` are read-only properties (client.py:483, 487).
  The impersonation target is read **once** in `__init__` (client.py:452),
  required to be a `str` or `None`, stored, passed to the backend, and is
  the value the decision-B guard checks (client.py:586). `Transport.session`
  and `TransportSession` refuse non-`TransportProfile` values with
  `TypeError` (client.py:334, 452).
- `_Controls.__post_init__` (client.py:258) requires `type(value) is bool`
  for all three controls. `request()` builds `_Controls` **first**
  (client.py:566), before header, destination or decision-B checks, so a
  non-`bool` is a `TypeError` and no truth value is ever evaluated.
- No exception switch was added; decision B is unchanged.

**Tests:** `test_session_identity_cannot_be_reassigned`,
`test_session_profile_must_be_a_transport_profile`,
`test_request_controls_require_exact_booleans` (7 invalid values × 3
controls × 2 profiles, also against a disallowed-scheme URL to show the
order), `test_control_truth_values_are_never_evaluated` (changing and
raising truth values; evaluation count 0),
`test_decision_b_refusal_is_before_dispatch_for_every_combination`
(`sent=False`, backend call mocked and asserted unused),
`test_valid_control_combinations_keep_protocol_selection` (all 12 valid
combinations; `h2` except API with `force_http1`).

**Behaviour change:** callers passing `0`, `1` or `None` for a control now
get `TypeError`. No caller in the repository does. *Reasoning:* this is
the annotated API; accepting truthy values silently was the defect.

**Residual:** private attributes (`_impersonate`, `_curl`) can still be
changed by code that reaches into them; that is outside the API and not
defended against. Local ALPN selection is all that is tested; no
fingerprint was measured.

### 2. Billed retrieval guidance: agreed, documentation and tests

**Root cause.** Fifth revision item 1 said to use `refuse_replay` *or*
`follow_redirects=False` for billed retrievals, while item 8 and
`decisions.md` recommended both. The review's loopback results are
consistent with the code: the controls address different paths.

**What each control guarantees and does not** (now in
`TransportSession.request` and `decisions.md`):
- `refuse_replay=True`: refuses method/body-resending redirects; fresh
  connection on every hop. Does not bound requests (GET/HEAD redirects are
  followed) or wire transmissions (fresh HTTP/2 resends).
- `follow_redirects=False`: one application request per call. Does not
  make the connection fresh, so a bodyless GET can still be resent after a
  reused connection fails; does not bound wire transmissions.
- `force_http1=True`: fresh HTTP/1.1; removes the fresh HTTP/2 resends.
  Refused on impersonating profiles (decision B).

**Recommendations, subject to decisions A and C and provider
requirements:**
- consequential submissions on a compatible API profile: all three;
- billed retrievals: `refuse_replay=True` **and** `follow_redirects=False`;
  neither alone. Together they bound application hops to one on a fresh
  connection but **cannot guarantee a single HTTP/2 wire transmission**:
  REFUSED_STREAM or a GOAWAY excluding the stream is resent by libcurl.

Repeated transmission is distinguished from processing and billing
throughout. The fixture processes nothing; **no duplicate processing or
charge is claimed**.

**Budget text** (`decisions.md`, "Shared transport backend"): a whole-chain
reservation must cover every potentially chargeable execution, including
transport resends and upstream or intermediary attempts where the provider
may bill them. If that bound cannot be verified, the step stays pending,
as the budget rules already require. Pending-reservation, saved-result and
replacement rules are unchanged. No default was changed.

**Tests** (characterization = backend behaviour, not our guarantee):
- `test_characterize_warmed_retrieval_without_following_is_resent`:
  both profiles × covering GOAWAY, GOAWAY below, plain close; 200 with
  trace `[(0,1), (0,3), (1,1)]`.
- `test_characterize_fresh_retrieval_with_both_controls`: both profiles;
  REFUSED_STREAM and GOAWAY below are resent (200, two transmissions);
  covering GOAWAY and plain close are not (`sent=True` error, one).
- `test_force_http1_with_both_retrieval_controls_transmits_once` (API, all
  four modes; one HTTP/1.1 transmission, `sent=True`).
- Guarantee: `test_retrieval_controls_use_a_fresh_connection_and_one_hop`
  (new connection, 302 returned unfollowed).
- Existing: `test_refuse_replay_on_browser_profile_leaves_http2_resend_paths`
  (Chrome, submissions).

**Residual:** as in the Retrans. row. Untested: HTTP/3, TLS early data,
remote proxies, real provider settlement.

### 3. Preflight and sink diagnostics: agreed, fixed

**Root cause** (reproduced). Diagnostic strings were built from
`type(x).__name__`, which a metaclass can override with a property that
raises or returns an object whose formatting raises. In preflight, the
exception-name lookup ran inside the `except` handler and the result-name
formatting ran outside the guard, so a `TransportError` with `sent=False`
escaped. In `_emit`, the lookup ran in the `except` clause, so the hook's
exception **escaped `_emit` and replaced a successful response**; this was
reported by inspection and is now reproduced.

**Changes:**
- Preflight messages are constant (client.py:365, 388 and the invalid
  result branch): `preflight request failed`, `preflight check raised an
  exception`, `preflight check returned a result that is not bool` (it keeps the
  wording an existing fourth-review test asserts). No application
  object's type name, `repr` or `str` is computed. `raise … from exc` keeps
  the cause, which is how callers get detail. Exact `bool` checking and
  direct-coroutine cleanup are unchanged.
- `_emit` names the class through `_real_type_name` (client.py:199), which
  calls `type.__dict__["__name__"].__get__` directly. *Reasoning:* that
  descriptor reads the name the interpreter stores, so a metaclass
  property is never consulted, and the value is a plain `str`. Any failure
  falls back to a constant.
- Unchanged: process-control exceptions propagate; warning failures are
  swallowed.

**Tests:** `test_preflight_exception_with_hostile_metaclass_reports_sent`,
`test_preflight_result_with_hostile_metaclass_reports_sent`,
`test_preflight_nested_transport_errors_cannot_lower_sent`
(`TransportError`, `PolicyViolation`, `RouteUnavailable`,
`DeadlineExceeded` with `sent=False`; cause identity; no secret or query
marker in the message), `test_preflight_messages_are_constant`,
`test_sink_failure_with_hostile_metaclass_keeps_outcome` (both
metaclasses, warnings as errors on and off; success and primary
`ResponseTooLarge` both kept).

**Residual:** callers that format the chained cause themselves can still
trigger application hooks; that is outside the transport.

### 4. Static async detection: agreed, fixed with a stated contract

**Root cause** (reproduced). `inspect.iscoroutinefunction(target)` was
given the original object. For non-functions its helpers call `isinstance`
(which reads `__class__`) and `getattr` (properties, `__getattr__`).

**Change** (client.py:147–196). `_is_async_callable` inspects only objects
of these **exact** types, each through attributes implemented by the type
itself:
- `functools.partial` → `.func`; bound `MethodType` → `.__func__`
  (repeated);
- `FunctionType` → `__code__.co_flags` and the
  `markcoroutinefunction` marker;
- anything else: `__call__` is read from the class dictionaries along
  `type(target).__mro__`, using `type`'s own `__mro__` and `__dict__`
  descriptors (so metaclass hooks are bypassed). A plain function,
  `staticmethod`, `classmethod`, partial or bound method found there is
  classified; any other descriptor counts as not async.

No instance attribute, property, `__class__`, `__getattr__` or descriptor
`__get__` runs, and nothing is truth-tested. Newly detected before
dispatch: an async `staticmethod` used as `__call__`, and a `MethodType`
wrapping an async callable instance.

**Contract and limits** (in the docstrings): detection is best-effort and
static. Not detected: synchronous wrappers around async code
(`functools.wraps`) and `__call__` supplied by a custom descriptor; both
are caught by the exact-`bool` result check after dispatch, with
`sent=True`. *Assumption:* a class dictionary with non-`str` keys that
override `__eq__` could run code during the `"__call__"` lookup; Python
does not create such dictionaries for ordinary class statements, and I
did not test it.

**Tests:** `test_async_detection_does_not_run_instance_hooks` (`__code__`
property, raising `__class__` property, `__getattr__`, `__getattribute__`;
no reads, each predicate dispatched once and passes),
`test_async_detection_does_not_bind_call_descriptors` (bound once, after
dispatch), `test_async_detection_rejects_recognizable_async_forms` (7
forms, including the async metaclass `__call__`),
`test_async_detection_accepts_synchronous_forms` (9 forms, including
partials, a static `__call__` and the builtin `bool`; no "never awaited"
warning).

### 5. Fixture callback OSError: agreed, fixed

**Root cause** (reproduced). The handler's `except OSError` also covered
the responder or action callback, so a callback `OSError` looked like a
disconnect.

**Change** (servers.py:367, 457, 463, 613, 628). `_call_back` runs the
callback and turns any `Exception` from it into a `FixtureError` chained
to the original. Handlers catch `FixtureError` first and record it; `close()`
raises `AssertionError` for it. `OSError` outside the callback is still
treated as an expected network event. `H2Server._decide` also refuses
non-`str` actions.

**Tests:** `test_scripted_fixture_surfaces_callback_failures` and
`test_h2_fixture_surfaces_callback_failures` (`RuntimeError`, `OSError`,
`ConnectionResetError`, and an invalid result each; no leaked thread or
socket), `test_fixtures_tolerate_client_disconnects_and_shutdown` (a client
closing mid-request, a partial TLS ClientHello, idle connections at
`close()`; no failure, no leak). The GOAWAY processing-history model is
unchanged.

### 6. Same-URL redirect test and Expect: agreed, fixed

**Same-URL test.** `test_refuse_replay_still_follows_retrieval_redirect_to_same_url`
now uses a `ScriptedServer` that answers only the first request with
`307 Location: /same`. For GET and HEAD it asserts two requests to
`/same` with `refuse_replay=True`, and one request with a 307 returned
when `follow_redirects=False` is added. The 303 behaviour is unchanged:
a bodyless follow-up is consistent with `refuse_replay`; consequential
workflows needing separate authorization should disable following.

**Expect**, three cases distinguished:
- automatic: `test_backend_blanks_expect_for_large_bodies` (existing);
- caller-supplied: `Expect` is now **reserved** (credentials.py:30), so
  callers and profiles get `PolicyViolation` before dispatch with
  `sent=False` (`test_caller_expect_header_is_refused`). *Reproduced:*
  before this change curl_cffi silently dropped a caller's `Expect`
  (`test_characterize_backend_drops_caller_expect` keeps that as a
  tripwire), so the transport relied on a backend detail;
- 417: with no `Expect` on the wire, an unsolicited 417 is returned once
  as a normal response (`test_unsolicited_417_is_returned_without_a_resend`).
  libcurl's resend after a 417 to a request that *carried* `Expect` was not
  observed, because the header never reaches the wire.

Positive and zero `REQUEST_SIZE` tripwires are unchanged.

### 7. Decisions A, B and C; retained controls

**A: open.** Recommendation:
- consequential API submissions: `refuse_replay=True`, `force_http1=True`,
  `follow_redirects=False`, after a compatibility check per provider;
- billed retrievals: `refuse_replay=True` and `follow_redirects=False`
  together, each further hop a separate attempt and reservation;
- never `force_http1` on impersonating profiles.

*Rationale:* the smallest combination that bounds what the transport
controls. *Consequences:* HTTP/1.1 for API submissions, an extra handshake
for billed GETs, redirects handled by adapters, h2-only providers fail
closed. *Open questions:* which providers are h2-only; whether any
provider bills redirect hops or upstream retries. *Implementation:* set by
provider adapters (deferred), not as transport defaults.

**C: open.** Recommendation unchanged: provider idempotency keyed on the
durable attempt ID, within the provider's verified window, plus
reconciliation of every billed attempt; recover by request ID and pause on
ambiguity where no guarantee exists. *Rationale:* idempotency prevents
duplicates, reconciliation only detects them. *Consequences:* adapters
need per-provider key handling and billing exports. *Open questions:*
which providers offer a guarantee and for how long. No provider behaviour
was verified.

**B: decided by the operator, preserved.** Now bound to the backend
configuration (item 1). Under B, browser-profile requests keep the fresh
HTTP/2 resend paths.

Neither A nor C is recorded as approved. Their being open does not block
this remediation.

**Retained controls** (reasoning plus the full suite): redirect credential
handling, body headers, CA selection, delivery classification, deadlines,
`Response.late`, rate limiting, policy immutability, size limits,
secret-safe diagnostics and backend tripwires are unchanged; all earlier
tests pass. **H2** (credential authorization) and **H3** (resolved-address
enforcement) remain **open**. Nothing here authorizes authenticated live
integrations or unrestricted retrieval.

### 8. Verification

Environment: Python 3.14, curl_cffi 0.17.1 with libcurl
8.23.0-IMPERSONATE. Only loopback servers, a local proxy, temporary
self-signed certificates, synthetic markers and mocked backend calls. No
live providers, external proxies, real credentials, fingerprint services
or paid requests. **No overlap:** each run and probe started after the
previous one finished.

```
Run                                  Tests  Fail  Err  Skip  Seconds
Baseline full suite (f342be7)          162     0    0     0     92.7
SixthReviewTests, pre-fix               26   65*  20*     0     16.6
Full suite, first post-fix run         187   10*    0     0    109.0
Full suite, final                      187     0    0     0    109.9
Sensitive selection, run 1             108     0    0     0     73.7
Sensitive selection, run 2             108     0    0     0     72.2
Sensitive selection, run 3             108     0    0     0     74.7
* per-subtest counts
```

- The first post-fix run failed 10 subtests of one existing test,
  `test_preflight_requires_a_boolean_result`, which asserts that the
  message contains "not bool". The constant message was reworded to
  `preflight check returned a result that is not bool`. The assertion
  was not changed.
- Full-suite command: `.venv/bin/python -B -m unittest discover -s tests
  -t . -v`. `git diff --check` was clean.
- **Sensitive selection** (108 methods), from a scratch runner in one
  process:
  - all of `SecondReviewTests` through `SixthReviewTests`, and
    `RateLimiterTests`;
  - the `DirectRouteTests` and `ProxyRouteTests` methods whose names match
    `tls|ca_|deadline|timeout|concurrent`.
- **Cleanup:** after each repeat, garbage was collected with all warnings
  recorded. Threads went 1 → 1 and socket descriptors 0 → 0, with 0
  unawaited-coroutine warnings. Every fixture-based test also asserts
  `leaked_threads == open_connections == 0` on its own fixtures.
- **Not repeated this round:** mutation testing and the 10-run repetition.
  Instead, the pre-fix run above shows that each new regression test fails
  against `f342be7`.

### 9. Documentation corrections

- **Round-six renames.** The fifth revision said 7 methods were renamed or
  rewritten. `git diff d597e31 f342be7 -- tests` shows 27 method
  definitions added and 8 removed: 19 net additions and **8** renames (all
  8 `test_single_attempt_*` methods). The reviewer is correct.
- **Commit status.** The fifth revision's opening paragraph, the status
  table and the handoff called round six uncommitted. It was committed as
  `f342be7` before the sixth review. The table and handoff are updated; the
  fifth revision keeps its text, corrected here.
- **Same-URL test.** The fifth revision's item 2 describes a test that in
  fact redirected to `/ok`. Corrected in item 6.
- **Billed retrievals.** The fifth revision's item 1 residual-risk advice
  ("use `refuse_replay` or `follow_redirects=False`") is superseded by item
  2 here: both together, and no single-wire-transmission guarantee.
- **Unconditional claims** narrowed by the sixth review: "no application
  descriptor runs" during async inspection (fifth revision item 5) was
  false for instance attributes; "no exception from [the post-response
  step] can surface with a default sent=False" (client.py comment) was
  false for metaclass name hooks; decision B "no exception path" held only
  for unchanged sessions. All three are fixed in items 1, 3 and 4.
- The historical repeat and mutation counts in earlier revisions remain
  author reports, not independently reproduced.

### For independent re-review

1. Session identity and exact-`bool` controls; decision B against the
   backend configuration.
2. The billed-retrieval guidance and the characterization tests' scope.
3. Constant preflight messages and `_real_type_name` in `_emit`.
4. `_is_async_callable`'s static contract and stated limits.
5. Fixture callback failure separation.
6. The same-URL test, the `Expect` reservation and the 417 test.
7. Recommendations for A and C; the status table.

## References

Project documents:
- [Network privacy and performance](decisions.md#network-privacy-and-performance)
- [Shared transport backend](decisions.md#shared-transport-backend)
- [Transport security audit](transport-security-audit.md) and
  [remediation status](transport-security-audit.md#remediation-status)
- [Transport patch handoff](transport-patch-handoff.md)
- [Review of this response](transport-audit-response-review.md)

Standards and specifications:
- [RFC9110] HTTP Semantics. §5.1, §5.5 (field syntax), §9.2.2 (idempotent
  methods), §15.4 (redirection: header removal, content headers on a method
  change), §15.4.2–15.4.4 and §15.4.8–15.4.9 (301, 302, 303, 307, 308).
  <https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4>
- [RFC6454] The Web Origin Concept, §4 (origin of a URI).
  <https://www.rfc-editor.org/rfc/rfc6454.html#section-4>
- [fetch-redirect] WHATWG Fetch Standard, HTTP-redirect fetch.
  <https://fetch.spec.whatwg.org/#http-redirect-fetch>

libcurl documentation:
- [curl-timeout] CURLOPT_TIMEOUT_MS. <https://curl.se/libcurl/c/CURLOPT_TIMEOUT_MS.html>
- [curl-write] CURLOPT_WRITEFUNCTION. <https://curl.se/libcurl/c/CURLOPT_WRITEFUNCTION.html>
- [curl-maxfilesize] CURLOPT_MAXFILESIZE_LARGE. <https://curl.se/libcurl/c/CURLOPT_MAXFILESIZE_LARGE.html>
- [curl-prereq] CURLOPT_PREREQFUNCTION. <https://curl.se/libcurl/c/CURLOPT_PREREQFUNCTION.html>
- [curl-resolve] CURLOPT_RESOLVE. <https://curl.se/libcurl/c/CURLOPT_RESOLVE.html>
- [curl-opensocket] CURLOPT_OPENSOCKETFUNCTION. <https://curl.se/libcurl/c/CURLOPT_OPENSOCKETFUNCTION.html>
- [RFC9113] HTTP/2, §6.8 (GOAWAY and last-stream-id), §8.7 (request
  reliability; REFUSED_STREAM).
  <https://www.rfc-editor.org/rfc/rfc9113.html#section-6.8> ·
  <https://www.rfc-editor.org/rfc/rfc9113.html#section-8.7>

Vulnerability precedents:
- [curl-cve-2018] CVE-2018-1000007, HTTP authentication leak in redirects.
  <https://curl.se/docs/CVE-2018-1000007.html>
- [curl-cve-2022] CVE-2022-27776, auth/cookie leak on redirect.
  <https://curl.se/docs/CVE-2022-27776.html>
- [req-cve] CVE-2018-18074, requests sends Authorization after an https-to-http
  redirect. <https://nvd.nist.gov/vuln/detail/CVE-2018-18074>

Weakness classes and guidance:
- [CWE-532] Insertion of Sensitive Information into Log File.
  <https://cwe.mitre.org/data/definitions/532.html>
- [OWASP-SSRF] OWASP Server-Side Request Forgery Prevention Cheat Sheet
  (CWE-918).
  <https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html>

Design principles:
- [S&S] J. H. Saltzer and M. D. Schroeder, "The Protection of Information in
  Computer Systems," *Proceedings of the IEEE* 63(9), 1975. Design principles:
  economy of mechanism, fail-safe defaults, least privilege.
- [Hardy88] N. Hardy, "The Confused Deputy (or why capabilities might have
  been invented)," *ACM SIGOPS Operating Systems Review* 22(4), 1988.

Python documentation:
- [py-dataclasses] `dataclasses.field(repr=...)`.
  <https://docs.python.org/3/library/dataclasses.html#dataclasses.field>
- [py-urlsplit] `urllib.parse.urlsplit` (`port` raises ValueError).
  <https://docs.python.org/3/library/urllib.parse.html#urllib.parse.urlsplit>
