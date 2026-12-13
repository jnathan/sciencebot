# Sixth independent transport review

2026-12-13 · design-0.1 · `f342be73c9dee20e2f038dc5cf567ff46747177d`

**Partial acceptance.** The three controls behaved as specified with
Boolean inputs and unchanged sessions. The earlier POST replay and
preflight truthiness defects stayed fixed. Qualify decision B, preflight
delivery reporting, fixture failure reporting and the billing guidance
before closing those rows. Keep H2 (credential authorization) and H3
(resolved-address enforcement) open. Retain the holds on authenticated
live integrations and unrestricted retrieval.

Reviewed the [fifth review](transport-audit-fifth-review.md), [response
items 1–10](transport-audit-response.md#revision-after-fifth-review),
[status table](transport-security-audit.md#remediation-status) and
[decisions](decisions.md#shared-transport-backend). Lines refer to f342be7
unless explicitly identified as installed code.

## Verification record

Started with a clean checkout. HEAD and the local origin/design-0.1 ref
matched f342be7. Compared `git diff d597e31 f342be7 -- src tests` across
four files. Both `git diff --check` and the committed-range whitespace
check passed.

| Run | Methods | Failures | Errors | Skips | Seconds |
|---|---:|---:|---:|---:|---:|
| Full suite | 162 | 0 | 0 | 0 | 93.725 |
| Sensitive selection 1 | 83 | 0 | 0 | 0 | 56.995 |
| Sensitive selection 2 | 83 | 0 | 0 | 0 | 57.020 |

Ran `.venv/bin/python -B -m unittest discover -s tests -t . -v`, then
the second through fifth review classes, RateLimiterTests and direct
tests matching tls, ca_, deadline, timeout or concurrent twice.
**No overlap** between runs or independent probes. Both repeats ended
with only MainThread and no socket descriptors before and after garbage
collection. My selection was broader than the reported 81. I did not
independently repeat the historical pre-fix, mutation or ten-run results.

All additional checks used synthetic markers, inert test doubles,
loopback servers, a local forwarding proxy and temporary self-signed
certificates. No live providers, external proxies, real credentials,
fingerprint measurements or billable operations. Python 3.14 and
curl_cffi 0.17.1 with libcurl 8.23.0-IMPERSONATE.

## Findings in priority order

### 1. Medium — decision B checks mutable state and evaluates one input twice

**Verified with a mocked backend, no network.** The public session.profile
can be reassigned after constructing the curl session. The backend retained
its original impersonation setting while the policy check saw a different
profile. With this inconsistent state, an HTTP/1.1 override reached the
mocked request. Separately, a synthetic non-Boolean control whose truth
value changed between reads produced the same mismatch. The latter is
outside the annotated API. Neither case involved a remote actor.

[client.py lines 368–386](../src/sciencebot/transport/client.py#L368)
configure the backend once. [Lines 469–473](../src/sciencebot/transport/client.py#L469)
check the current public profile and then convert control values again.
Make session identity read-only and use the same immutable configuration
for validation and dispatch. Require actual booleans for all three controls
before any policy check. This also avoids treating the string "false" as
permission to follow redirects. No supported Boolean exception switch
was found.

### 2. Medium — billed retrieval guidance conflates different controls

**Verified on loopback.** With follow_redirects=False alone, warmed
HTTP/2 GETs still transmitted twice after a covering GOAWAY, lower GOAWAY
or plain close. With both follow_redirects=False and refuse_replay=True,
fresh GETs still transmitted twice after REFUSED_STREAM or GOAWAY below
the stream on both profiles. The caller saw one 200. No duplicate
processing or charges were demonstrated.

The response's item 1 says to use either control for billed retrievals.
They solve different problems. Use the combination in item 8 and
[decisions.md](decisions.md#shared-transport-backend). The limit is one
application hop, not one wire transmission. The Retrans. row should
explicitly include API requests using both flags without force_http1.
A chain price bound must cover every potentially chargeable execution,
including upstream attempts where applicable. If that bound cannot be
verified, the existing budget rule leaves the step pending.

### 3. Medium for reporting, unusual trigger — metaclass diagnostics can still lose sent=True

**Verified with a mocked 200 and synthetic predicate objects.** A predicate
exception whose metaclass raised TransportError during type-name lookup
escaped as sent=False. A result whose metaclass supplied an object that
raised during formatting also escaped as sent=False. No invalid result
was accepted. Ordinary exceptions and a direct failure reading a result
type's name were wrapped correctly.

[client.py lines 309–324](../src/sciencebot/transport/client.py#L309)
still constructs diagnostics using application-controlled type names
inside the exception handler and formats the invalid result name outside
the guard. Prefer constant failure messages with sent=True and preserve
the cause. The sink exception-name lookup at line 354 has the same
structural exposure by inspection. No provider-controlled path to these
objects was established.

### 4. Lower — async detection is not wholly static

**Observed with synthetic descriptors.** A callable's __code__ property
was read twice before its normal predicate call. An instance __class__
property raising RuntimeError aborted before dispatch. A descriptor on
__call__ was not bound during static lookup. When invoked after the mocked
response, its exception was correctly wrapped with sent=True.

[client.py lines 140–152](../src/sciencebot/transport/client.py#L140)
uses getattr_static for __call__, but first passes the original object to
inspect helpers. Installed Python's inspect._has_code_flag and
_signature_is_functionlike perform dynamic checks and attribute reads.
Restrict inspection helpers to known concrete function and method types
and inspect other callables through static class attributes. Keep exact
Boolean result checks as the final decision. These probes used inert
sentinels only, no application adapters or actual async work.

### 5. Lower — fixture callback OSError is silently treated as a disconnect

**Verified in both fixtures.** A synthetic RuntimeError from the responder
surfaced as AssertionError at close. A synthetic OSError from the same
callback did not. [servers.py lines 442–451](../tests/transport/servers.py#L442)
and [lines 590–616](../tests/transport/servers.py#L590) catch socket errors
around callback execution as well. This can make a broken fixture look
like an intentional close. Translate callback exceptions to FixtureError
at the callback boundary. Keep genuine socket shutdown errors separate.
The unknown-action and non-byte reply protections are useful.

## Verdicts on response items 1–10

### 1. Reuse and fresh connections — confirmed within tested scope

For API and Chrome, warmed a session with GET on connection 0, stream 1.
The following results are observed traces for the second operation.

| Request | GOAWAY below | Covering GOAWAY | Plain close |
|---|---|---|---|
| Bodyless GET, HEAD or OPTIONS | Resent, 200 | Resent, 200 | Resent, 200 |
| GET with empty bytes or nonempty bytes | Resent, 200 | One, sent=True error | One, sent=True error |
| OPTIONS with bytes or JSON | Resent, 200 | One, sent=True error | One, sent=True error |
| POST without content | Resent, 200 | One, sent=True error | One, sent=True error |
| GET with refuse_replay and no redirect following | Resent, 200 | One, sent=True error | One, sent=True error |

The first row reused stream 3 on connection 0, then opened connection 1,
stream 1. The others opened connection 1 immediately, then connection 2
only when resent. A zero-length bytes argument is conservatively treated
as a body. [client.py lines 630–636](../src/sciencebot/transport/client.py#L630)
checks supplied content, including serialized JSON. The old reused OPTIONS
body example no longer occurs under normal dispatch. This is distinct
from a fresh HTTP/2 retry. The wire trace cannot identify the internal
retry branch or establish that a server processed a request.

### 2. Redirect and billing controls — confirmed for valid inputs

A corrected independent HTTP matrix covered **1,280 combinations** with
zero mismatches in status, refusal state, request count and permitted
follow-up method/body. It crossed all eight Boolean flag combinations,
two profiles, direct and proxied routes, 301/302/303/307/308 and POST,
PUT, PATCH, OPTIONS, DELETE, HEAD and GET with and without a body. Results
were 348 final 200s, 480 unfollowed redirects, 320 pre-dispatch refusals
and 132 sent=True refusals. An initial scratch handler assumed origin-form
targets and misread absolute proxy targets. I discarded that run and
repeated the entire matrix after normalizing its request path.

In separate A → B → A checks on both profiles and routes, POST → 303 →
GET → 308 → GET preserved neither body nor caller marker on either GET.
Cross-origin 307 stopped after the POST. An actual same-URL GET or HEAD
307 produced two identical paths with refuse_replay alone, one with
following disabled. The repository's same-URL test at
[test_acceptance.py:1399](../tests/transport/test_acceptance.py#L1399)
actually redirects to /ok. Use a first-request-only scripted redirect to
exercise the claimed case.

**Should refuse_replay stop a 303? No.** A bodyless retrieval is consistent
with that control. For consequential submissions explicitly set
follow_redirects=False, preserve the original response and request ID,
then separately authorize the result retrieval, including its recipient,
credentials, cookies and cost. A failed GET cannot establish a failed POST.

### 3. Decision B — confirmed normally, partial as an invariant

On dual-protocol TLS fixtures directly and through a local CONNECT proxy,
all four combinations of refuse_replay and follow_redirects selected h2
for Chrome. Adding force_http1 was refused before dispatch. API selected
HTTP/1.1 only with that flag. The removed single_attempt parameter raises
TypeError. These results establish local protocol selection only. They
cannot establish an unchanged browser fingerprint. Finding 1 qualifies
the unconditional enforcement claim.

### 4. Guarded preflight — partially confirmed

The prior disguised coroutine and result __class__ cases are fixed.
The synthetic result's truth, class and close hooks were untouched.
Exact result identity prevents truthy-object success. Finding 3 shows
why the stronger guarantee about all post-response failures is premature.

### 5. Async predicates — partially confirmed

A partial of an async instance failed before dispatch. A synchronous
functools.wraps wrapper returned a coroutine after dispatch and failed
with sent=True. No async body ran or unawaited warning appeared in those
probes. The named tests cover async-generator callables and caller-owned
nested cleanup. Accept the documented ownership boundary. Finding 4
disputes the assertion that no descriptor executes during inspection.

### 6. Fixtures — partially confirmed

FixtureError and _raise_failures correctly surfaced invalid actions and
ordinary responder failures. Finding 5 remains. The per-connection
answered maximum in [servers.py lines 634–680](../tests/transport/servers.py#L634)
correctly tracked sequential completed 200s. In a separate TLS frame
check I skipped from stream 1 to stream 7. The GOAWAY received on the
wire contained last ID 1 and NO_ERROR, matching the fixture log. The old
subtraction would have yielded 5. This is a faithful sequential fixture
model, not a general measure of processing on multiplexed servers.
No thread or socket leak was observed.

### 7. Backend tripwires — confirmed

The new positive test and existing refusal test cover measured positive
and zero sizes. Independent complete four-byte POSTs followed by non-HTTP
replies produced code 1, sent=True, a populated request and sizes 167
(API) and 810 (Chrome). The installed synchronous error path reads
REQUEST_SIZE before attaching request. Retain the version-specific guard.

The Expect test checks one 1,100,000-byte POST without Expect. It uses a
successful endpoint, so it does not itself test explicit caller Expect
or a 417 response. The earlier 417 observation and installed
requests/utils.py:751 support the narrow conclusion. Add an explicit
417 regression if using that result as a release criterion.

### 8. Budget and decisions — confirmed with qualifications

The amended [transport text](decisions.md#shared-transport-backend)
matches the saved hold-or-release selection in the
[budget rules](decisions.md#budget-and-recovery-rules). Neither choice
authorizes replay. Preserve the separate rule for a saved result with
missing usage. Reuse it and retain the pending reservation. A replacement
requires its own ID and reservation. Automatic replacement also requires
explicit plan authorization, allowance and sufficient remaining funds.

- **A remains open.** Support all three recommended settings for compatible
  API submissions and both recommended retrieval settings together. For
  separately billed hops, prefer separate authorization and reservation.
  Apply finding 2 before relying on any upper bound. Do not force HTTP/1.1
  on impersonating profiles.
- **C remains open.** Prefer stable provider-backed idempotency within its
  verified window plus reconciliation for every billed attempt. Recover by
  request ID and pause if unresolved without a guarantee. Reconciliation
  alone detects attributable duplicates after the fact. No provider
  behavior was verified or operator choice made here.

### 9. Documentation accuracy — partial

The corrected fifth-round history and residual-risk distinctions improve
the record. The new diff adds 27 test method names and removes eight,
consistent with 19 net additions and eight renames, rather than the seven
reported. The response, status and handoff still describe round six as
uncommitted. The same-URL test and billing advice need the corrections
above. The ten historical repeats and mutation counts remain author reports.

### 10. Retained controls — confirmed in tested scope

The complete suite retained the earlier header, CA, policy, limiter, late
result, size, repr and ordinary diagnostics checks. The new probes do not
establish behavior for HTTP/3, TLS early data, remote proxies, compiled
CA directories or provider settlement.

## Status-table disposition

| Row | Verdict | Scope |
|---|---|---|
| H1 | Confirmed | Cross-origin replay and header rules. Default same-origin replay remains. |
| H2 | Not fixed | Agree open. Credential lookup remains origin-only. |
| H3 | Not fixed | Agree high and open. Resolved addresses still require enforcement. |
| M1 | Partial | Normal reporting holds. Metaclass diagnostic failures can lose sent=True. |
| Redirect | Confirmed | One application hop when disabled, not one wire attempt. |
| Reuse | Confirmed | Content forces fresh connections. Fresh HTTP/2 resends remain possible. |
| Decision B | Partial | Standard Boolean calls pass. Bind the guard to immutable backend configuration. |
| Retrans. | Mostly accurate | Explicitly include residual fresh HTTP/2 retries on controlled API retrievals. Do not present either retrieval control alone as sufficient. |
| M2 | Confirmed | Decoded per-hop limit and chain arithmetic. |
| M3 | Confirmed | Listed repr fields only. |
| Ports | Confirmed | Existing invalid authorities and port cases. |
| Profiles | Partial | Duplicate-name tests pass. Session profile reassignment can desynchronize the backend. |
| Preflight | Partial | Exact Boolean and direct cleanup fixed. Static inspection and diagnostics have exceptions. |
| Evidence | Confirmed | Positive and zero measurement on the pinned path. Expect test scope as above. |
| CA env | Confirmed | Tested CA selection only. |
| Policy | Confirmed | Public transport policy and CA properties remain read-only. |
| Limiter | Confirmed | Eviction and admission regressions passed. Deferred scheduling limits stand. |
| Fixture | Partial | Sequential history, cleanup and ordinary failure reporting work. Callback OSError is hidden. |
