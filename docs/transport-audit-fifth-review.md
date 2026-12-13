# Fifth independent transport review

2026-12-12 · design-0.1 · `d597e3157d75609f3aeb1399a7a394e0327217f0`

**Verdict — accept the submission replay fix. Narrow the guarantees for
retrieval, GOAWAY and preflight.** I reproduced no second POST under
`single_attempt=True`. I did reproduce retransmission after a covering
GOAWAY on a reused connection, and a false unsent error from preflight
result inspection. Keep H2 (credential authorization) and H3 (resolved
destination filtering) open. Retain the existing holds on authenticated
live integrations and unrestricted retrieval.

Reviewed the [fourth review](transport-audit-fourth-review.md), [response
items 1–7](transport-audit-response.md#revision-after-fourth-review),
[status table](transport-security-audit.md#remediation-status) and
[budget and recovery rules](decisions.md#budget-and-recovery-rules).
File line numbers refer to d597e31 unless identified as installed code.

## Verification record

- Started clean at the requested commit, also identified by the local
  origin/design-0.1 tracking ref. Compared
  `git diff 2c5b204 d597e31 -- src tests` across four files. Both
  `git diff --check` and the range whitespace check passed.
- Ran `.venv/bin/python -B -m unittest discover -s tests -t . -v`.
  **143 passed in 81.146 seconds.** Then ran a 64-test selection twice
  sequentially, **64 passed in 46.425 s and 64 passed in 46.422 s**.
  It included SecondReviewTests, ThirdReviewTests, FourthReviewTests,
  RateLimiterTests and the direct-route TLS, CA, deadline, timeout and
  concurrency cases. No suite, repeat or supplemental probe overlapped
  another. Fixture threads ran concurrently within individual tests.
- After each repeat, the process had only MainThread and zero socket
  descriptors in /proc/self/fd, both before and after explicit garbage
  collection. The standalone full-suite process exited normally. I did
  not instrument its descriptor table before exit.
- Supplemental checks used loopback HTTP, a local forwarding proxy,
  temporary synthetic certificates, synthetic markers and the repository
  fixtures. Python 3.14, curl_cffi 0.17.1, libcurl 8.23.0-IMPERSONATE.
  No external services, real credentials or paid operations. I did not
  independently replay the author's pre-fix or mutation runs.

## New findings in priority order

### 1. Medium — a covering GOAWAY did not prevent a resend on a reused connection

**Observed with both API and Chrome.** Warm the default session with a
successful GET. Have H2Server answer the second completed stream with
goaway-equal, then answer any subsequent stream with 200. A second GET
was repeated. Repeating the experiment with an OPTIONS body gave this
trace for both goaway-equal and goaway-below.

| Connection | Stream | Body | Fixture action |
|---|---|---|---|
| 0 | 1 | empty | Warm-up 200 |
| 0 | 3 | marker | GOAWAY NO_ERROR, last ID 3 or 1, then close |
| 1 | 1 | marker | 200 |

The caller saw one success. This contradicts the unconditional statement
that a GOAWAY covering the stream is not retried in
[errors.py](../src/sciencebot/transport/errors.py#L16) and
[decisions.md](decisions.md#shared-transport-backend). The fresh POST
control on stream 1 did **not** repeat after equal GOAWAY. No duplicate
processing or double billing was demonstrated.

**Inference.** Reuse and connection closure are plausible contributors.
The trace establishes that the fixture sent a covering GOAWAY and received
another request. It cannot identify the internal retry branch or prove
when the client consumed the frame. Do not attribute this to GOAWAY alone.
Add a warmed stream-3 regression with a distinguishable body and limit
the no-retry statement to the observed fresh POST configuration. Do not
infer non-processing for streams at or below the advertised last ID.

### 2. Medium — single_attempt limits submissions, not billed retrievals

**Observed.** A ScriptedServer returned 307 to the identical /same URL,
then 200. With single_attempt=True, both GET and HEAD separately produced
two identical bodyless requests on connections 0 and 1. The implementation
intentionally permits that. A recommendation covering *every billed call*
must account for retrieval endpoints that charge per request. A nominally
safe method does not establish a single charge.

**Action.** Describe the guarantee as blocking redirect replay of a
submission and the tested backend retry paths. If any retrieval hop is
billable, authorize and bound the chain's cost before dispatch or disable
automatic redirects for that operation. A final 200 alone cannot establish
the billable attempt count. This finding does not reopen the original
same-origin POST replay defect.

### 3. Medium, unusual caller configuration — invalid result inspection can lose sent=True

**Observed on loopback.** A predicate returned a proxy object whose
__class__ property raised TransportError. The origin recorded the GET.
Preflight surfaced that exception with **sent=False**, instead of the
promised RouteUnavailable with sent=True. A second synthetic awaitable
advertised CoroutineType via __class__. Its own close method was invoked.
Neither result passed preflight.

[client.py lines 150–157](../src/sciencebot/transport/client.py#L150)
calls inspect.iscoroutine outside the close guard. On the installed Python
it uses isinstance, which may consult __class__. The guard around the
predicate call ends before this cleanup at
[lines 277–294](../src/sciencebot/transport/client.py#L277). Use an exact
native coroutine type check and protect post-response validation and
cleanup as well as predicate invocation. Keep process-control exceptions
propagating. This requires unusual application objects. No untrusted
response alone was shown to trigger it.

### 4. Lower — coroutine cleanup and early rejection have limits

A synchronous decorator using functools.wraps around an async function,
a partial of an async callable instance and an object with async-generator
__call__ each reached the fixture once, then failed with sent=True.
A custom awaitable holding an inner native coroutine and a list containing
a coroutine also failed closed, but each emitted a never-awaited warning
when collected. No coroutine body, custom __await__ or __bool__ marker
ran. Directly returned native coroutines closed without warnings.

Limit the warning-free claim to direct native coroutine results. Consider
checking partial targets and identifiable wrappers early. Wrappers may
intentionally convert results, so exact Boolean validation remains
essential. Avoid traversing arbitrary containers or executing user cleanup
to find hidden coroutines. Ownership of nested asynchronous resources
belongs to the caller.

### 5. Documentation and fixture accuracy

- The response says 37 new tests and 27 pre-fix failures. The committed
  diff adds 17 test methods and removes none, matching 126 → 143. Subtests
  or a separate scratch suite might explain the counts, but the response
  does not identify them. The table, handoff and response still call this
  round uncommitted. The reviewed commit is d597e31.
- The response says an unknown fixture action raises an error.
  [servers.py lines 561–575 and 628–636](../tests/transport/servers.py#L561)
  catches the ValueError raised by the HTTP/2 action branch. A typo can
  look like an intentional disconnect. The HTTP/1.1 branch also closes on
  any non-ok action. Validate actions and surface unexpected handler
  failures to the test thread. This is an inspection finding.

## Revision items and evidence

### 1. Whole-call redirect control — confirmed for submissions

Using a separate HTTP handler, I ran POST × 307/308 × API/Chrome ×
direct/local proxy with the flag both on and off. In all eight opt-in
cases the origin received exactly one four-byte body and the caller got
PolicyViolation with sent=True. In all eight default controls it received
two copies and the caller got 200. The six redirect tests in
[test_acceptance.py](../tests/transport/test_acceptance.py#L1016)
also passed.

Other direct opt-in probes used A → B → A, with a 308 on B and a private
caller marker on the initial request. PATCH with a body, OPTIONS and
DELETE without bodies, and GET with a body all stopped at A on 301, 302,
307 and 308. A 303 changed each to an empty GET. HEAD stayed HEAD for
all five statuses. Bodyless POST rewrote on 301/302/303 and stopped on
307/308. POST with a body → 303 → GET → 307 → GET returned to A without
restoring the original body or caller marker. This matches the rewrite
before replay check in [client.py lines 495–529](../src/sciencebot/transport/client.py#L495).

**303 after consequential POST.** Accept it for an approved result retrieval
whose destination, credentials, cookies and potential charges are within
the operation's policy. It does not repeat the POST. A later retrieval
failure cannot establish that the original action failed. Preserve the
provider request ID and original attempt for recovery. Do not authorize
arbitrary authenticated follow-ups while H2 is open. The same caution
applies to POST rewrites on 301 and 302.

### 2. HTTP/2 characterization — partially confirmed

I independently drove H2Server through all 16 combinations of two profiles,
two flag settings and four actions. Both profiles produced the following
fresh POST results with four synthetic bytes.

| First fixture action | Default | single_attempt=True |
|---|---|---|
| GOAWAY below, last ID 0 | Two bodies, 200 | One body, sent=True error |
| GOAWAY equal, last ID 1 | One body, sent=True error | One body, sent=True error |
| REFUSED_STREAM, keep open | Two bodies, 200 | One body, sent=True error |
| REFUSED_STREAM, close | Two bodies, 200 | One body, sent=True error |

Default repeats were stream 1 on two connections. Opt-in used HTTP/1.1
and the fixture closed without replying. No HTTP/2 frame was exchanged
in that branch. This tests protocol selection and failure on close.
Finding 1 supplies the reused-connection counterexample.

**Assessment of RFC 9113 §6.8 using the repository's cited semantics.**
The fixture encodes GOAWAY on stream 0 with a last-stream ID and NO_ERROR.
For stream 1, zero correctly models no client stream having been processed.
For the sequential stream-3 probe, one correctly covers the successful
warm-up. The arithmetic max(0, stream − 2) works for these ordered odd
IDs. It does not track the highest stream the server might have acted on.
It would be misleading with skipped IDs or out-of-order processing, in
particular if a higher stream had already been processed. A general fixture
would need processing history. The equal case means processing was possible,
not certain. Receiving bytes proves neither processing nor its absence.
The fixture's limited framing is adequate for the stated sequential cases.

### 3. Preflight — partially confirmed

The three named tests at test_acceptance.py:1163–1228 passed. Independent
checks rejected a direct async function, a partial of that function and
an async callable instance before any GET. The exact Boolean comparison
blocked all tested invalid values without truth testing them. No invalid
result was accepted. Findings 3–4 qualify early detection, cleanup and
delivery metadata. The previous truthy-coroutine success bug is fixed.

### 4. Fixture lifecycle — confirmed for tested shutdown paths

Both fixtures register sockets and count accept and handler threads.
H2Server wraps with automatic handshake disabled before registering and
starting its worker. Four simultaneous pending TLS handshakes and,
separately, four idle ScriptedServer connections shut down in about
84 ms per fixture with zero reported threads and open sockets. All 16
TLS probes also reported zero for both counters. No new socket descriptors
or non-main threads remained after the independent probes.

The named fixture tests at test_acceptance.py:1229–1276 confirmed truncated
HTTP/1.1 bodies retain complete=False and padded DATA followed by trailing
HEADERS retains the four body bytes. The trailer test uses placeholder
header blocks. It checks framing, not valid HPACK or full HTTP/2 behavior.
Bounded joins detect leaks and cannot guarantee arbitrary callbacks exit.

### 5. Backend evidence — confirmed within the pinned path

The version and refused-port tests at test_acceptance.py:1277–1301 passed.
The pinned backend reports code 7, a request object and integer zero for
a refused connection. Installed curl_cffi requests/session.py:448 reads
REQUEST_SIZE before assigning request at 1017–1023 on the synchronous
error path. The existing classification tests retain the strict integer
check, missing evidence and ambiguous-code behavior.

Accept leaving _proven_unsent unchanged for the trusted backend. A
fabricated response is outside the stated boundary. The version check and
refusal probe are useful alarms, not proofs. A zero-default field could
still satisfy the refusal test if measurement disappeared. Add a positive
byte-count assertion on the existing post-receipt code-1 fixture, preferably
checking the original backend response. Preserve the reuse, ALPN and
redirect behavioral tests. Version strings alone do not test option
ordering or Expect suppression. The latter remains a prior observation
and an installed-source check at requests/utils.py:750–751.

### 6. Operator decisions A–C — support with budget qualifications

The reviewed commit treats all three as pending. During this review,
separate uncommitted edits to docs/decisions.md and docs/session-handoff.md
recorded B as decided, with implementation pending. A and C remain open.
Those edits are outside the reviewed commit and were left untouched.

- **A.** Prefer single_attempt for billed and state-changing submissions
  after compatibility checks. Require a separate cost and redirect bound
  for billed retrievals. The initial POST already uses a fresh connection.
  Follow-up GETs may incur extra handshakes. Reject the assertion that cost
  is necessarily incurred once per call.
- **B.** The commit's per-operation recommendation is superseded by the
  working-tree decision to preserve browser-profile negotiation. The current
  combined flag forces HTTP/1.1 on Chrome, so it cannot meet that decision
  and block redirect replay together. Keep consequential use on hold until
  those controls are separated and HTTP/2 resend risk is covered by verified
  provider protections. The handoff mentions an explicit exception absent
  from the decision text. Resolve that discrepancy before allowing one.
  No fingerprint or provider compatibility was established here.
- **C.** Prefer provider-backed idempotency plus reconciliation. Keep the
  same durable attempt and key across recovery only within the provider's
  verified guarantee and retention window. Reconciliation detects charges
  to the extent the records support attribution. It cannot prevent execution.
  Without a guarantee, recover by request ID and pause on ambiguity.

[decisions.md lines 649–689](decisions.md#budget-and-recovery-rules) require
an attempt ID, bounded price and quantity, and an atomic reservation before
dispatch. Holding uncertain funds is the default. The recorded alternative
releases funds while showing the possible charge. The response and transport
section describe the default as unconditional. Honor the saved selection
unless the operator adopts a stricter rule. Release alone never authorizes
replay. Reuse saved results and reconcile settlement once. A replacement
needs a new attempt and reservation and may run automatically only within
an explicitly approved retry allowance and available funds. A refused
redirect with sent=True is evidence to investigate, not a zero-charge result.

### 7. Retained controls — confirmed in tested scope

No regression observed in the existing cross-origin, entity-header, sink,
limiter, duplicate-header, late-result, CA, policy, size or repr tests.
No provider billing guarantee, HTTP/3, TLS early data, compiled CA directory
or intermediary retry behavior was verified in this round.

## Status-table disposition

| Row | Verdict | Scope |
|---|---|---|
| H1 | Confirmed | Public-header and submission replay controls. Default same-origin replay is deliberate. |
| H2 | Not fixed | Agree open. Credentials are still selected by destination origin. |
| H3 | Not fixed | Agree high and open. Resolved-address enforcement remains outstanding. |
| M1 | Partially | Normal path holds. Exceptional result inspection can still report false unsent. |
| Redirect | Confirmed for submissions | Bodyless GET/HEAD follow-ups may repeat, even at the same URL. |
| Retrans. | Partially complete | Add covering GOAWAY on reused connections, safe-method reconnects, default same-origin replay and separately billable retrieval hops. Retain the listed external uncertainties. |
| M2 | Confirmed | Decoded per-hop limits and cumulative arithmetic. |
| M3 | Confirmed | Listed repr fields only. Chained exceptions remain outside scope. |
| Ports | Confirmed | Existing malformed authority and port cases. |
| Profiles | Confirmed | Duplicate case-insensitive fields rejected. |
| Preflight | Partially | Exact Boolean decision enforced. Qualify detection, nested cleanup and sent metadata. |
| Evidence | Confirmed | Pinned synchronous backend only. Strengthen the positive measurement test. |
| CA env | Confirmed | Tested file selection, subject to stated exclusions. |
| Policy | Confirmed | Public reassignment guard. |
| Limiter | Confirmed | Expiry and idle eviction within documented scheduling limits. |
| Fixture | Confirmed within scope | Shutdown, body completeness and sequential frame handling. Surface invalid actions. |
