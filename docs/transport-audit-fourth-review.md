# Fourth independent transport review

Reviewed 2026-12-12 on a clean design-0.1 checkout at
`2c5b2047a330077327feceeafa6713f3e54d0c0d`. All line references below
refer to that commit, except references to the installed backend.

**Verdict — accept the targeted fixes, with limits on the guarantees.**
The fourth round addresses the third review's concrete reproductions.
Keep the retransmission risk open. Correct the residual-risk description
and guard preflight against invalid predicate results before relying on
it for unattended jobs. H2 and H3 remain open. Retain the holds on
authenticated live integrations and unrestricted URL retrieval.

Reviewed the [response](transport-audit-response.md#revision-after-third-review),
[status table](transport-security-audit.md#remediation-status),
[third review](transport-audit-third-review.md) and
[decisions](decisions.md#shared-transport-backend).

## Verification record

- Compared `git diff 32b4335 2c5b204 -- src tests` across nine files.
  Diff SHA-256 was `a70d885fb9af304f359704b461c918aaceefac58f7a4ac0d65392c8af4c83a65`.
- Ran `.venv/bin/python -B -m unittest discover -s tests -t . -v` three
  times, repeating all timing-sensitive tests. **126 passed each time**
  in 66.028, 66.605 and 68.066 seconds. Runs overlapped. No failures or
  skips were reported. Both `git diff --check` and the committed-range
  whitespace check for src and tests passed. The author's earlier
  mutation and pre-fix runs were not independently replayed.
- Python 3.14.4, curl_cffi 0.17.1 and libcurl 8.23.0-IMPERSONATE.
  Supplemental probes used loopback sockets, temporary synthetic TLS
  certificates, synthetic bytes and mocked responses. No live providers,
  external proxies, actual credentials or paid requests. Results below
  distinguish wire observations, source inspection and recommendations.

## Findings in priority order

### 1. High for consequential operations — one call can still send multiple POSTs

**Observed.** With single_attempt=True, both API and Chrome sent a POST
body twice when the first endpoint returned a same-origin 307 or 308 to
a second path. Both direct HTTP and a local forwarding proxy showed the
same result. Each hop used a different connection and the final status
was 200. This was the manual redirect loop at
[client.py lines 402–466](../src/sciencebot/transport/client.py#L402),
not a hidden libcurl retry. It is consistent with the documented per-hop
contract. A caller assuming one submission per invocation would be wrong.

**Additional default HTTP/2 path verified.** In a separate TLS frame
responder, Chrome sent four bytes on stream 1. After END_STREAM the server
sent GOAWAY with NO_ERROR and last-stream ID 0, then closed. The new
connection received the same body and the caller saw one 200. The control
with last-stream ID 1 saw one body and UpstreamError, code 56, size 725,
sent=True. REFUSED_STREAM followed by close also yielded two transmissions
and one 200. The fixture executed no application action. Neither trace
establishes duplicate processing. The lower last-stream ID and refusal
both signal that the peer did not process the first request.

**Disposition.** Keep this as an open operational risk. For billed or
state-changing requests, disable automatic body-preserving redirects
unless the operation explicitly authorizes them. A per-request redirect
policy would be more useful here than assuming single_attempt governs the
whole chain. Require an operation-level duplicate protection strategy.
Update the two-path account in errors.py and decisions.md and the risk
row to include the observed GOAWAY case and deliberate redirect replay.

### 2. Medium — a misconfigured asynchronous preflight can pass without checking the route

**Observed with a mocked successful response.** An async predicate whose
body recorded a call and returned False was never executed. Preflight
returned 200, the call record was empty and Python warned about an unawaited
coroutine. [client.py line 243](../src/sciencebot/transport/client.py#L243)
uses bool(expect(response)), so a coroutine object is truthy. The caller
violated the declared synchronous Boolean contract. This is a configuration
hazard, not a failure of the new exception wrapper or an externally
demonstrated route bypass.

**Recommendation.** Reject asynchronous predicates before dispatch where
detectable. After dispatch require an actual Boolean result and fail closed
on unexpected types, including awaitables, with sent=True. Add tests for
an async function and a synchronous wrapper returning an awaitable. Ensure
created coroutine objects are handled without unawaited-coroutine warnings.

### 3. Lower — fixture boundaries and delivery evidence need explicit scope

**Inspection.** H2Server is adequate for the small controlled traces below.
It is not a general HTTP/2 compliance test. Its TLS handlers register
connections after the handshake, so close() can miss a pending handshake.
A five-second socket timeout exceeds the two-second join, and the fixture
does not assert that every handler stopped. Its HTTP/1.1 branch also records
a short body without retaining the reader's completeness flag. Check handler
termination and completeness if extending the fixture to adverse shutdowns.
No such failure was observed in these runs.

The backend's response.request is a useful version-specific signal. It
is not evidence by construction for arbitrary exception objects. Details
are under item 4. No false unsent classification was observed on the
pinned transport error path.

## Verdicts on the six revision items

### 1. Confirmed for the stated per-hop mitigation

**Tests.** ThirdReviewTests at
[test_acceptance.py lines 796–843](../tests/transport/test_acceptance.py#L796)
exercised REFUSED_STREAM with both profiles and both close modes, the
single-attempt HTTP/1.1 branch, and a fresh GET after warming a session.
The HTTP/1.1 branch closes without replying. It cannot literally receive
an HTTP/2 reset. This is a protocol-selection test.

**Independent HTTP/1.1 challenges.**

| Scenario | Observed result |
|---|---|
| Explicit Expect 100-continue with 1,100,000-byte POST, then 417 | Origin saw no Expect field, one full body and HTTP/1.1. Caller received 417. Both profiles, direct and proxied. |
| 421 after body receipt | One POST and 421 for both profiles, direct and proxied. |
| 401, 407 with Basic proxy challenge, 408, 425 and 503 | One connection and one four-byte POST per status with Chrome, direct and via a local responding proxy. No challenge credentials supplied. |
| Same-origin 307 and 308 | Two POSTs on separate fresh connections as described in finding 1. |

The installed requests/utils.py:750–751 replaces Expect with an empty
header before dispatch. The 417 result therefore covers the actual
transport path, not libcurl operating with an active Expect exchange.
No transparent resend on a fresh HTTP/1.1 hop was observed. This does
not exclude other authentication modes, intermediaries retrying upstream,
future backend versions, HTTP/3 or TLS early data.

**Chrome and ALPN.** With a dual-protocol TLS server, successive default,
single-attempt and default POSTs in one Chrome session selected h2,
http/1.1, h2. A local HTTP CONNECT tunnel gave the same sequence. With
a server advertising only h2 or no ALPN, the single-attempt connection
selected **no ALPN protocol** and the permissive fixture read HTTP/1.1.
Thus HTTP/1.1 was used in the observed opt-in cases. Explicit negotiation
or acceptance by a strict h2-only service is not guaranteed. The tests
observe protocol selection, not a full browser fingerprint.

**Backend inspection.** [client.py lines 129–137](../src/sciencebot/transport/client.py#L129)
sets FRESH_CONNECT on the thread-local handle for every single-attempt
hop. Lines 520–540 pass V1_1 per request. In the installed requests/session.py
510, 593–605, 917–925 and 1014–1037 the synchronous non-streaming path
uses that handle and resets it after performing. requests/utils.py:925–937
sets HTTP_VERSION before impersonation and does not reset FRESH_CONNECT.
The observed ALPN sequence validates this ordering for the pinned build.
Retest on backend, impersonation or streaming changes.

**H2Server review.** [servers.py lines 473–610](../tests/transport/servers.py#L473)
checks the preface, sends SETTINGS, acknowledges SETTINGS and PING,
tracks bodies by stream, handles DATA padding and END_STREAM, and emits
a four-byte error 7 on RST_STREAM. Its 200 uses indexed status 200 and
DATA with END_STREAM. This suffices to count these tiny, single-header-block
bodies. It does not decode HPACK, validate methods, enforce flow control
or implement continuation handling. A trailing HEADERS frame resets the
stored body. The action callback receives a list including the current
record. Assert stream and connection IDs as well as bytes for stronger
evidence. The independent GOAWAY responder used separate frame handling.

### 2. Confirmed — ordinary diagnostic exceptions are isolated

The five sink tests at test_acceptance.py:850–893 passed, including
sanitization and process-control propagation. Independently, with
RuntimeWarning promoted to error and separately with a showwarning hook
raising OSError, a failing sink preserved a successful POST and an
oversized-response error with sent=True in both modes. dropped_events
increased by four. [client.py lines 260–290](../src/sciencebot/transport/client.py#L260)
calls user code outside the counter lock and guards warning emission.
Accept best-effort reporting. Exceptions derived directly from BaseException
remain outside this protection by design. A slow or reentrant sink still
runs synchronously while a permit may be held, so it can exhaust the next
hop's budget. Do not use it as the record of a charge.

### 3. Confirmed for raising predicates, partial for general fail-closed behavior

ThirdReviewTests at test_acceptance.py:895–914 and SecondReviewTests at
670–684 passed. On loopback, a TransportError from the predicate, a
false result and a result whose Boolean conversion raised ValueError all
produced RouteUnavailable with sent=True. The named tests verify the
original cause and KeyboardInterrupt propagation. Pre-response wrapping
still copies sent. A chained exception may include predicate details in
a full traceback. Finding 2 covers the separate invalid-result case.

### 4. Confirmed on the pinned normal error path

A local proxy recorded CONNECT for the synthetic destination and closed
after accepting the tunnel. The resulting TLS failure had code 35, size
0 and sent=False. This matches the revised destination-request meaning.
The proxy learned the authority. The code 1 regression verifies a received
POST reports UpstreamError and True. The two handle setup tests verify
False before any dispatch and True after a prior hop.

All six DeliveryClassificationTests passed for the code list, nonzero
bytes, missing data, Boolean/float zero, an unpopulated object and ambiguous
codes. In [client.py lines 107–126](../src/sciencebot/transport/client.py#L107)
only codes 5, 6, 7, 35, 60 and 97 with a non-None request and an exact
integer zero qualify. In curl_cffi requests/session.py:448 and 1017–1023
the pinned error path reads REQUEST_SIZE, assigns the request and constructs
the exception. requests/models.py:108–134 also permits passing a request
to a newly constructed response with default zero. Independently, that
synthetic unmeasured object qualified, while a bare response and Boolean
zero did not. Do not treat the marker as universal provenance. There is no
evidence the normal path fabricates such an object. Retain the conservative
code list and keep sent advisory.

### 5. Confirmed — ScriptedServer for sequential Content-Length traffic

The rewritten tests at test_acceptance.py:606–659 verify complete body
receipt after code 1, fresh POST on connection 1 after GET on 0, and GET
reuse on 0 followed by resend on 1. The responder now keys on prior
requests, independent of socket. The fixture records accepts, joins
handlers and checks leaks. An independent socket-pair probe supplied two
requests in one write. The reader returned the first byte as a complete
body and the remaining two bytes of the second as incomplete against a
declared length of four. This checks surplus buffering and early EOF.
Sequence numbers reflect recording order after reading, not first-byte
arrival order across simultaneous connections. Chunked uploads are out
of scope.

### 6. Confirmed — retained controls

The full repeated suite preserved the earlier header, limiter, timing,
CA, policy, size and repr checks. The redirect loop passes single_attempt
on every hop. The previous deferred limits on permit occupancy, sweep cost,
session growth and chained diagnostics still apply. H2 and H3 remain open.

## Operator decisions

1. **Billed API calls.** Enable single_attempt for consequential submissions
   on compatible endpoints. Also restrict body-preserving redirects.
   The claimed extra handshake per POST is not an incremental cost over
   this commit's default POST, which already uses FRESH_CONNECT. The main
   incremental change is HTTP/1.1 selection. Reassess compatibility and
   latency before rollout.
2. **Chrome submissions.** Decide by operation risk. Keep default browser
   behavior for ordinary retrieval. Prefer submission safeguards for
   consequential operations. If an endpoint requires browser-like HTTP/2,
   verify duplicate protection before allowing an exception. ALPN changes
   are observable. No complete fingerprint was measured.
3. **Idempotency and reconciliation.** Require a verified duplicate-handling
   plan before enabling consequential submission. Prefer provider-supported
   idempotency with a stable operation key across restarts. Reconcile
   outcomes and charges as well. Reconciliation can detect a duplicate
   after the fact and cannot by itself prevent one. If an ambiguous outcome
   cannot be resolved, pause instead of automatically resubmitting. No
   provider guarantees were evaluated here.

## Status-table disposition

| Row | Verdict | Scope |
|---|---|---|
| H1 | Confirmed | Cross-origin body refusal, forwarding rules and entity filtering. Same-origin replay remains deliberate. |
| H2 | Not fixed | Agree open. Stored credentials still attach by origin. |
| H3 | Not fixed | Agree high and open. Resolved destination enforcement remains outstanding. |
| M1 | Confirmed within scope | Per-hop mitigation, ordinary sink failures, setup handling and destination sent semantics. No single-call uniqueness guarantee. |
| Retrans. | Partially accurate | Keep open. GOAWAY and 417 now exercised. Add same-origin redirect replay, ambiguous outcomes and intermediary risk. HTTP/3 untested. |
| M2 | Confirmed | Decoded per-hop limits and chain arithmetic. |
| M3 | Confirmed | Listed repr fields only. Exception chains remain outside scope. |
| Ports | Confirmed | Previously tested malformed authorities and ports. |
| Profiles | Confirmed | Duplicate case-insensitive fields refused. |
| Preflight | Partially | Raising-predicate fix confirmed. Truthy invalid results can skip verification. |
| CA env | Confirmed | File selection in tested configuration. CAPATH and early data unverified. |
| Policy | Confirmed | Public reassignment guard. |
| Limiter | Confirmed | Expiry and eviction tests passed. Deferred scheduling costs stand. |
| Fixture | Confirmed | ScriptedServer within declared HTTP/1.1 scope. H2Server limitations above. |
