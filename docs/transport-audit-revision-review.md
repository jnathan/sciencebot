# Transport remediation re-review

2026-12-12 · design-0.1 · uncommitted working tree over `32b4335`

**Partial acceptance.** The six original reproductions now behave as requested.
Keep H2 and H3 open. Reopen the delivery-reporting part of M1 and the
all-layer header claim in H1. Track profile identity and limiter cleanup
separately. Keep the holds on live authenticated integrations and unrestricted
retrieval. No production traffic or compromise was observed or investigated.

Reviewed the [revision](transport-audit-response.md#revision-after-review),
[previous review](transport-audit-response-review.md), [status table](transport-security-audit.md#remediation-status)
and [decisions](decisions.md#shared-transport-backend). Source references below
are relative to src/sciencebot/transport, test references to tests/transport.

## Evidence and scope

- Compared `git diff 32b4335 -- src tests` with the current files. Diff SHA-256
  was `1c039674b9233227532f1f54438fa3acfe247d40cd44ba7662f5ed7eae39570b`.
- Ran `.venv/bin/python -B -m unittest discover -s tests -t . -v`.
  **89 passed in 51.316 s**, including the named tests below. Python 3.14,
  curl_cffi 0.17.1, libcurl 8.23.0-IMPERSONATE. The prior mutation runs
  were not independently replayed.
- Supplemental evidence uses loopback HTTP and TLS fixtures, synthetic
  fields, an injected clock and mocked backend errors. No live proxy,
  provider or external endpoint was used. Recommendations and possible
  consequences below are inferences unless an observation is stated.

## New or remaining discrepancies in priority order

### 1. High — code 1 can report an already received POST as unsent

**Observed on loopback.** A local HTTP handler read all four synthetic
POST bytes and returned plain text without an HTTP status line. The backend
reported code 1. The caller got PolicyViolation with sent=False. The request
was accepted by the transport and delivered. Retrying on that signal could
duplicate a non-idempotent action. The advisory warning in errors.py is
appropriate, but its guarantee for False is contradicted by this result.

[client.py lines 79–91](../src/sciencebot/transport/client.py#L79) treats
1, 5, 6, 7, 35, 60 and 97 as proof of no write. Lines 418–423 and 436–437
apply this to the terminal error. Injecting each code on the first call
confirmed False for all seven. Codes 23, 28, 56 and 63 returned True.
The refused-connection test and independent certificate rejection support
False in those specific cases. Mocked errors establish classification only.
I did not establish that the other codes always prove non-delivery across
all connection reuse or retry paths.

**Recommendation.** Remove 1 from the no-write set and distinguish a
backend response failure from a local policy refusal. Keep False for proven
pre-dispatch refusals. Default ambiguous backend outcomes to True unless
there is reliable evidence covering the whole transfer. Add the local
post-receipt regression alongside the existing refused-connection test.

### 2. Medium — preflight and event callbacks lose delivery information

**Observed.** After a 200 with a rejecting predicate, preflight raised
RouteUnavailable with sent=False. With a 100-byte response and a 32-byte
policy cap, it wrapped a sent=True error as sent=False. A synthetic
on_event callback raising TransportError on the first POST response also
surfaced False after the fixture recorded the POST.

[client.py lines 173–180](../src/sciencebot/transport/client.py#L173)
constructs fresh exceptions. In _run_chain, dispatched becomes True only
after _send returns, and _send emits events before returning or raising
(lines 308–316, 363–366, 422–425). Preserve cause.sent on wrapping, mark
post-response failures True, and prevent event failures from masking
delivery state or the primary error. Ordinary exceptions from user callbacks
also fall outside the TransportError contract.

### 3. Medium — body fields can return through the credential layer

**Observed.** With synthetic Content-Type and Digest in an origin-bound
Credential, a same-origin POST → 303 → GET delivered both fields on the
empty GET. Credential accepts these fields. [client.py lines 293–299](../src/sciencebot/transport/client.py#L293)
filters public fields before merging credentials. The test named
`test_body_headers_removed_from_every_layer_when_body_dropped` exercises
caller and profile layers only. This is a configuration-dependent metadata
error. No cross-origin replay of the original body was observed.

Filter the merged fields after a rewrite or reject entity fields in
credentials. Cover a same-origin credential and an approved profile entity
field through a subsequent redirect. Keep this distinct from H2.

### 4. Lower — admission can consume a turn after expiration

**Observed.** With interval 1 s and sleeps overshooting by 1 s, admissions
were 0, 2, 4, 6. With deadline 7.5, the next slot yielded at 8 and recorded
9 as the next start. [ratelimit.py lines 65–78](../src/sciencebot/transport/ratelimit.py#L65)
checks the planned start only. The client rechecks remaining time inside
the slot (client.py:303–307), so this does not establish a late network
dispatch. Recheck after sleep before recording or yielding. Keep the
limiter and transport on the same monotonic clock when injecting time.

**Lock review.** No ordinary lock cycle found by inspection. Acquisition
goes from global permit to a brief registry lookup to one origin lock.
The registry lock is released before waiting on that origin. The origin
lock is released before I/O. The permit and origin lock have finally paths.
A held origin lock exhausted a 30 ms deadline and a subsequent admission
succeeded with a single permit. The registry mutex itself has no timeout.
Holding permits during pacing and origin contention can delay unrelated
sources. The concurrency test passed but does not assert three successful
admissions or bound thread joins. Add bounded joins and a count assertion.

**Growth verified.** One timed-out origin and 1,000 distinct successful
synthetic origins left 1,001 locks and 1,000 pacing records, even with
zero interval. No eviction exists. Track this for long-lived workers.
Eviction must preserve active holders, waiters and unexpired intervals.

### 5. Lower — profile equality can disagree with effective fields

**Observed.** Two profiles under one source and name with Accept=A and
accept=B inserted in opposite orders compared equal and reused the same
session. Merging each independently yielded B versus A. Mapping equality
ignores order while merge_headers uses the last case-insensitive value.
This requires ambiguous configuration. Reject duplicate case-insensitive
names at profile construction or canonicalize before comparison and use.

## Revision items 1–9

1. **Confirmed — CA fallback.** Both `test_default_ca_never_follows_environment`
   and `test_default_ca_uses_compiled_file_when_present` passed. Independently
   set SSL_CERT_FILE to the loopback server certificate and simulated only
   the missing compiled path. Python's cafile reflected the environment,
   policy.py:83–98 selected certifi, and the TLS request failed with code 60.
   Explicit CA and environment tests passed. The installed backend sets
   CAINFO and PROXY_CAINFO for the path. A compiled CAPATH remains unchecked.
2. **Partially — sent and deadlines.** Repeated the POST with a same-origin
   303, 0.5 s deadline and 2 s interval. Only the POST arrived and
   DeadlineExceeded.sent was True. The four named sent tests at
   test_acceptance.py:347–389 and the inactivity test passed. The earlier-hop
   fix works. Findings 1–2 disprove the broader guarantee. See below for
   successful completion.
3. **Partially — profile and entity fields.** Repeated the cross-origin
   303 with profile Content-Type and X-Context and a caller marker. B got an
   empty GET without those fields. Its own Authorization remained. The five
   named tests for every-layer removal, explicit forwarding, same-origin
   rewrite, Chrome and undeclared names passed (test_acceptance.py:302–343,
   test_policy.py:210). profiles.py:39–54 freezes approved names, normalizes
   case and requires declaration. A mocked A→B→A chain with a caller override
   forwarded only the approved profile value on both later hops. The caller
   value, private field and explicitly approved Digest stayed absent after
   rewrite. The sticky flags work. Finding 3 limits the all-layer claim.
4. **Confirmed — reassignment.** Both independent assignments raised
   AttributeError, matching `test_policy_and_ca_bundle_cannot_be_replaced`
   and client.py:138–144. This guards public reassignment only.
5. **Confirmed — specified smaller corrections.** The bracketed invalid
   proxy produced PolicyViolation and proxy_scheme returned None. The named
   malformed-host test and port tests passed. The response annotations and
   per-source decision wording are present. Finding 5 qualifies identity.
6. **Partially — pacing.** The earlier oversleep spacing bug is fixed.
   Both named spacing and concurrent admission tests passed. Finding 4
   covers the separate expiration, throughput and retention issues.
7. **Confirmed disposition — H3 not fixed.** High and open is appropriate.
   The local SOCKS fixture maps a permitted name to loopback. Literal
   blocking tests pass. No resolved-address enforcement exists. The
   installed OPENSOCKETFUNCTION constant exists (20163). Callback support
   and deployment filtering were not tested. No direct-route fix is claimed.
8. **Confirmed — M2.** Six hops at 200 MiB equal 1,200 MiB of accepted
   decoded body data. The per-call receiver checks before appending
   (client.py:389–398). Boundary, chunked, gzip, redirect, concurrency and
   invalid override tests passed. This excludes copies, headers, rejected
   chunks and simultaneous transfers. No additional chain cap is claimed.
9. **Confirmed disposition — H2 not fixed.** B's stored synthetic
   Authorization arrived on the redirected GET and on preflight. Origin-only
   lookup remains at client.py:299. No source grants or anonymous preflight
   are implemented. Destination cookies and target data remain separate
   concerns. The conditional acceptance of POST-to-GET is reasonable only
   with these controls understood.

## Declined final deadline check

**Accept returning a completed result. Dispute the timing guarantee.** A
local successful request with a 100 ms budget and a synthetic 200 ms
response-event delay returned success with elapsed about 201 ms. This
demonstrates late client completion, not a late wire response. The timeout
does not cover all Python processing, callbacks or final copying. The
current approach avoids disguising a completed submission as a failed one.
Document a dispatch and transfer budget, record late completion separately
and retain the result. If a strict end-to-end deadline is required, bound
callbacks and processing as well. A final exception alone cannot undo a POST.

## Remediation table disposition

| Row | Verdict | Scope |
|---|---|---|
| H1 | Partially | Replay and public forwarding confirmed. Credential entity fields remain. |
| H2 | Not fixed | Agree with open status. |
| H3 | Not fixed | Agree with high and open. |
| M1 | Partially | Queue checks and previous hops work. Delivery false negatives and oversleep remain. |
| M2 | Confirmed | Decoded per-hop limit and cumulative arithmetic. |
| M3 | Confirmed | Listed repr fields only. Chained backend diagnostics remain unaudited. |
| Ports | Confirmed | Tested malformed authorities, ports and bracketed proxy. No exhaustive URL grammar claim. |
| Profiles | Partially | Normal conflicts rejected per source. Case-duplicate ambiguity remains. |
| Preflight | Confirmed | Required expect predicate only. Delivery reporting and H2 remain open. |
| CA env | Confirmed | Tested CA file selection, subject to stated CAPATH scope. |
| Policy | Confirmed | Read-only public properties. |

Next priority is correcting false unsent reports before enabling retry
decisions. Preserve the existing integration holds while H2 and H3 remain open.
