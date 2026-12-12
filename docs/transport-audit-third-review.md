# Third independent transport remediation review

2026-12-12 · design-0.1 · working tree over `32b4335`

**Partial acceptance.** Close the credential header, pacing expiry, idle
eviction, duplicate profile and late-result findings within their stated
scope. Keep M1 and preflight delivery reporting open alongside H2 and H3.
The HTTP/1.1 keep-alive repair works. A fresh connection does not prevent
all POST retransmission. Keep the holds on authenticated live integrations
and unrestricted retrieval.

Reviewed the [third response](transport-audit-response.md#revision-after-second-review),
[previous findings](transport-audit-revision-review.md), [status table](transport-security-audit.md#remediation-status)
and [transport decisions](decisions.md#shared-transport-backend).
Source references below are relative to src/sciencebot/transport, test
references to tests/transport.

## Verification record

- Compared `git diff 32b4335 -- src tests`. SHA-256 before and after probes
  was `4e65b91c5a493a0b5d67ef3623f84449a7532e1919d98f4ec043912bb0fd6acd`.
- `.venv/bin/python -B -m unittest discover -s tests -t . -v` passed
  **111 tests in 61.484 seconds**. `git diff --check` passed. Python 3.14,
  curl_cffi 0.17.1, libcurl 8.23.0-IMPERSONATE. The prior pre-fix and
  mutation runs were not independently replayed.
- Additional checks used synthetic bytes, loopback HTTP/1.1, a temporary
  self-signed TLS fixture with HTTP/2 ALPN, a loopback CONNECT responder,
  injected clocks and threads. No external traffic or real credentials.
  The HTTP/2 fixture exchanged frames and recorded DATA. It was not a full
  application server. Receipt is distinct from processing or billing.

## Findings in priority order

### 1. High — HTTP/2 can transmit the same POST body twice (A2)

**Observed.** On a fresh Chrome-profile TLS connection the local HTTP/2
fixture read four POST body bytes through END_STREAM. A plain close gave
code 56, request size 725, sent=True and one observed body. In separate
runs it returned RST_STREAM with REFUSED_STREAM (7) after reading the
first body, either closing the connection or leaving it available. In
both cases the fixture observed two copies of the four bytes and the
caller got one 200 after the second stream was answered successfully.
When the fixture stopped listening before the reset, the reconnect failed
with code 7, size 725 and sent=True. No lost byte count in that case.

**Interpretation.** REFUSED_STREAM signals that the peer did not process
the stream. The fixture recorded bytes and did not execute an operation.
This disproves the no-resend wording in errors.py and the M1 table.
It does not demonstrate duplicate application effects at a compliant
server. The severity reflects reliance on a single-transmission guarantee
for submissions. The observed mechanism differs from stale HTTP/1.1 reuse.

**Action.** Retain the HTTP/1.1 fix. Narrow the contract to that mechanism,
add local HTTP/2 regression coverage, and require provider idempotency or
reconciliation for consequential submissions. If single transmission is
required, select and verify a backend/protocol configuration that enforces
it before enabling such calls. A response event cannot count wire attempts.

### 2. High — warning policy can still discard a completed result (B)

**Observed.** A sink raising TransportError under ordinary warning handling
preserved a POST 200 and a separate ResponseTooLarge(sent=True). With
RuntimeWarning promoted to an exception, both calls instead raised
RuntimeWarning without delivery information. [client.py lines 220–233](../src/sciencebot/transport/client.py#L220)
catches the sink exception but calls warnings.warn inside the handler.
This can also expose the original exception through exception chaining.

**Action.** Best-effort diagnostics are appropriate for optional telemetry.
Protect the reporting path itself against ordinary exceptions, including
warning filters and custom warning hooks. Keep the type-only message and
test both success and failure under warnings-as-errors. Do not suppress
process-control exceptions. A blocking sink can still consume the next
hop's budget. Do not use these events as a mandatory settlement ledger.

### 3. Medium — raised preflight predicates still misreport delivery (B)

**Observed.** Returning False after a 200 now produces RouteUnavailable
with sent=True. Wrapping a 100-byte response over a 32-byte limit preserved
True. The existing refused-port test preserved False. However, a predicate
raising TransportError after a 200 escaped with its default sent=False.
The predicate runs outside the guard at [client.py lines 200–212](../src/sciencebot/transport/client.py#L200).

**Action.** Handle predicate exceptions separately after receipt. Preserve
the cause and report a delivered preflight check failure. Test a raising
predicate alongside a false return. The required predicate itself works.

### 4. Medium — zero request size has a narrower meaning than documented (A)

**Observed.** A loopback HTTP proxy recorded CONNECT, returned 200 and
closed before TLS completed. The transport reported code 35, request
size 0 and sent=False. No destination POST was observed. Thus False cannot
mean no server received any HTTP request. It can describe the destination
operation while proxy traffic and disclosure of the target authority have
already occurred. The HTTP/2 failures in finding 1 did retain positive sizes.

**Assessment.** Keep 5/6/7/35/60/97 plus a measured zero as conservative
evidence for the destination operation in the tested configuration.
No tested case delivered a destination body and then returned False under
that rule. Code 1 must stay excluded. Codes 28 and other ambiguous failures
should remain True even with zero. No additional code was shown safe to
add. The mocked matrix tests classification, not every backend failure
path. No explicit TLS early-data opt-in was found in the transport or
request setup. A resumed 0-RTT exchange was not exercised, so the evidence
does not cover early data or every backend/proxy combination.

**Action.** Define sent in terms of the destination application request.
Keep it advisory. In [client.py lines 103–109](../src/sciencebot/transport/client.py#L103)
a synthetic request_size=False also counted as integer zero. Use a strict
integer check. The pinned response model initializes request_size to zero,
then session.py:448 fills it from getinfo. A default-constructed response
alone is not proof of measurement. No such unpopulated response was seen
on the pinned normal transfer-error path.

### 5. Lower — fixture assertions and cleanup need tightening

[ScriptedServer](../tests/transport/servers.py#L312) handles each accepted
socket on a separate thread. This permits a fresh POST while the warmed
connection is idle. Scripts follow accept order. In the fixed POST test,
the POST normally goes to connection 1, which replies successfully. The
close-after-read action on connection 0 is consequently skipped. The test
checks the count but neither the connection nor the exact body. The safe
GET test checks only 200 and could pass with reuse disabled.

The reader supports sequential Content-Length requests. It can record a
truncated body after early EOF and retains surplus bytes as body data.
Extra unscripted connections close without recording. close() joins only
the accept thread. Handler threads may outlive assertions or cleanup.
These are inspection findings. No deadlock or truncated read was observed
in the suite. Assert request sequence, connection indices and full bodies,
make the first POST close regardless of socket, record unexpected accepts,
and stop and join handlers before taking a final snapshot.

## Item-by-item verdicts and named test checks

### A — Partially confirmed

The original code 1 defect is fixed. An independent ScriptedServer read
the complete four-byte POST and sent a non-HTTP reply. Result was
UpstreamError, code 1, size 167 and sent=True. Size varies with headers.
SecondReviewTests covers code 1 and refusal after earlier success.
DeliveryClassificationTests covers proven unsent, positive bytes, missing
evidence and ambiguous codes. All passed. The code 1 test itself checks
the exception class and flag but does not assert the numeric code.
Finding 4 limits the broader evidence claim.

### A2 — Partially confirmed

**Independent HTTP/1.1 reproduction.** A separate threaded HTTP server
warmed a persistent connection with GET, read the first POST completely
on whichever socket it arrived on, closed without replying, and would
answer a second POST. Direct pinned curl_cffi without the fix delivered
two identical bodies from different client ports and returned 200. Both
API and Chrome transport profiles delivered exactly one body each and
reported code 52 with sent=True. The named silent-resend and safe-reconnect
tests passed. Finding 1 disputes universal prevention.

**Backend inspection.** In the installed requests/session.py, thread-local
handles default on (510, 593–605). Non-streaming _request_once uses
self.curl (917–925), performs the transfer and resets afterward
(1014–1037). The option builder in requests/utils.py does not reset the
handle or set FRESH_CONNECT. Default wrapper retries are zero. The explicit
per-request setting in client.py:446–452 is consistent with those internals
and the observed wire behavior. Recheck on dependency changes, streaming
or async adoption. The setopt call itself is outside the CurlError guard.
A setup failure could escape without transport delivery metadata. This
last point is inferred from control flow.

Allowing reconnect for GET, HEAD and OPTIONS is reasonable for genuinely
safe operations. Do not promise one physical attempt, exact per-attempt
pacing, or no incremental charges. Restrict replay-sensitive operations
independently of method. The suite exercises GET, not all three methods.

### B — Partially confirmed

The four SecondReviewTests for predicate rejection, wrapping, sink success
and primary errors passed. Independent checks confirmed the ordinary cases.
Findings 2 and 3 remain open.

### C — Confirmed

The credential rewrite and approved-profile later-hop tests passed. An
independent same-origin POST → 303 → GET retained synthetic Authorization
and removed Content-Type and Digest. The GET was empty. The filter now
runs after merging all layers (client.py:335–343). This closes the earlier
H1 exception. H2 remains separate.

### D — Confirmed for expiry and idle eviction

The named overrun, idle, unexpired, held/waiting, busy-origin sweep, clock
and concurrent admission tests passed. Independently reproduced admissions
0, 2, 4, 6. Deadline 7.5 refused at 8 with sent=False. The next admission
was immediate at 8. After 1,000 zero-interval origins, 40 records remained.
With a frozen clock and 100-second intervals all 1,000 were retained.
After advancing 101 seconds and adding a new origin, one remained.

**Concurrency evidence.** Eight threads made 4,000 admissions including
160 to one shared origin, interleaved with 3,840 distinct origins. All
joined without errors. Minimum spacing between shared state updates was
2.053 ms for a 2 ms interval. This measures admission bookkeeping and does
not prove wire spacing or absence of every race.

**Inspection.** [ratelimit.py lines 80–147](../src/sciencebot/transport/ratelimit.py#L80)
serializes lookup, insertion, user counts and sweep under the registry
lock. A waiter is counted before waiting. The origin lock is released
before dropping the count. A sweep skips users and future starts. No
ordinary lock cycle or lost interval was found. The origin lock protects
admission, not the whole transfer. Permit and origin waits use remaining
time. Registry acquisition and sweeps are untimed. The client rechecks
before sending. A sub-millisecond remainder can still consume an admission
before the client refuses dispatch.

**Deferred trade-off accepted for now.** Holding permits during waits
can starve unrelated sources until a permit frees or a deadline expires.
Measure queue delay before adding scheduling complexity. The sweep is
triggered on new origins at 64 or more existing entries. It is neither
periodic nor a hard bound. Repeated full scans over unexpired entries
can cost quadratic total work during high churn. Consider amortized
cleanup if worker scale warrants it. No new correctness blocker observed.

### E — Confirmed

Both insertion orders of Accept and accept were independently rejected
with PolicyViolation. The duplicate-name test also covers caller validation
and credentials. The shared validator rejects case duplicates before
merging (credentials.py:79–90). Single-spelling differences may still
produce conservative profile redefinition errors.

### F — Confirmed within the documented scope

The late-completion test retained a 200 after a 0.3 s callback on a 0.2 s
budget and checked a normal on-time response. client.py:398–406 samples
elapsed time after the callback and body copy, before final response
construction. Returning the result with late=True is preferable to turning
a completed submission into a retry candidate. Treat this as a sampled
client completion indicator. The pre-dispatch check precedes backend setup
and cannot guarantee a precise wall-clock instant for the first wire byte.

## Remediation status table disposition

| Row | Verdict | Scope |
|---|---|---|
| H1 | Confirmed | Body rewrite and forwarding protections, including credential entity fields. |
| H2 | Not fixed | Agree open. Credentials remain keyed by origin and available to preflight and redirected hops. |
| H3 | Not fixed | Agree high and open. Address enforcement remains a deployment dependency. |
| M1 | Partially | Stale HTTP/1.1 reuse fixed. HTTP/2 retransmission, callback failures and delivery wording remain. |
| M2 | Confirmed | Existing decoded per-hop and chain arithmetic findings stand. |
| M3 | Confirmed | Listed repr fields only. Chained exception diagnostics remain unaudited. |
| Ports | Confirmed | Previously tested invalid ports and bracketed authorities. |
| Profiles | Confirmed | Case-duplicate gap closed. |
| Preflight | Partially | Required predicate, false return and wrapping fixed. Raised predicate remains. |
| CA env | Confirmed | Tested file selection. Compiled CAPATH and early data remain outside verification. |
| Policy | Confirmed | Public reassignment guard remains. |
| Limiter | Confirmed | Post-wait expiry and safe idle eviction. No hard cardinality bound. |

Prioritize correcting the submission guarantee and preserving outcomes under
strict warning policies before using these signals in workflow retry logic.
