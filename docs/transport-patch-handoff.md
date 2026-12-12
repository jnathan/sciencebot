# Sciencebot transport patch suggestions for Claude Code

Load from the repository root with `@docs/transport-patch-handoff.md`.
Reviewed 2026-12-12 on `design-0.1` at `32b4335`. These are proposed edits,
not an applied diff. Check current code and AGENTS.md before editing.
Preserve existing work. Do not commit or push without explicit authorization.

## Baseline and scope

All paths below are relative to `src/sciencebot/transport/` unless specified.
Use [the policy decisions](decisions.md#network-privacy-and-performance)
and [original audit](transport-security-audit.md) for context. The original
39 tests passed. Reverification used Python 3.14.4, curl_cffi 0.17.1 and
libcurl 8.23.0-IMPERSONATE. The six findings below were observed with
synthetic data. No live accounts or third-party targets were involved.

Reproduce with `tests/transport/servers.py`. Start two OriginServer instances
named a and b and a Socks5Proxy mapping origin-a.test and origin-b.test to
127.0.0.1. Build URLs with each server's url method and corresponding host.
Use Route.proxy(proxy.url), explicitly enable HTTP alongside HTTPS for this
fixture, leave allow_private_destinations false, and use RateLimiter(0)
except for M1. Close all resources with addCleanup. The two origins differ
in host and port. This exercises real HTTP sockets, not production TLS.
The redirect and credential logic is shared with HTTPS. The DNS observation
is specific to this proxy. No production proxy, compromise, billing impact,
or external data loss was established.

Add regression tests first in tests/transport/test_acceptance.py and
tests/transport/test_policy.py. Run from the root with loopback access.

```sh
PYTHONPATH=src .venv/bin/python -B -m unittest discover -s tests/transport -t tests
```

## 1. H1 — constrain cross-origin replay (high)

**Verified.** For each of 307 and 308, POST a marker to A's /redirect
with B's /ok as the target. B recorded the original body, a caller
X-Context marker and a profile Cookie. The cookie came from a profile
header. This does not establish a cookie-jar isolation failure.

**Suggested edits.** In credentials.py factor a shared validator for
caller and profile headers. Call it from profiles.py TransportProfile
construction and client.py request after copying the caller mapping.
Reject sensitive names case-insensitively, invalid field syntax, control
characters and caller overrides of Host, Content-Length and Transfer-Encoding.
Keep Credential as the only path for explicit origin secrets. Validate
credential field syntax too, without rejecting its intended auth fields.

In client.py request (lines 187–210), maintain a separate per-chain set
of public headers, including profile defaults. Build each hop from that
set plus authorized credentials. After validating the target, decide
whether replay is permitted **before** the next dispatch. Suggested
conservative default for the original hop before method rewriting:

```python
if origin_of(current) != origin_of(target):
    if method not in {"GET", "HEAD"} or content is not None:
        raise PolicyViolation("cross-origin submission redirect refused")
    public_headers = {
        k: v for k, v in public_headers.items()
        if k.lower() in {"accept", "accept-language"}
    }
```

Do not remerge original profile or caller headers on later hops. Strip
entity headers when rewriting a submission to GET. Preserve HEAD on 303.
This proposal intentionally blocks cross-origin POST-to-GET redirects too.
If a provider requires one, authorize that transition explicitly with no
body or private fields. Test 301/302/303/307/308, same-origin replay,
multi-hop filtering, profile rejection and zero B requests on refusal.

## 2. H2 — scope authentication to intended operations (high)

**Verified.** With only B in CredentialStore, A received no Authorization.
B received its own Authorization on the redirected discovery POST and on
Transport.preflight(B). The exact-origin check worked. The missing control
is who can initiate an authenticated operation. This matters when a single
Transport serves both discovery and privileged adapters.

**Suggested edits.** In credentials.py introduce grants keyed by source,
operation and normalized origin. In client.py add an optional operation
argument to request, defaulting to anonymous. Permit a credential only for
an explicitly granted initial origin and operation. Clear auth eligibility
permanently on any origin change. Never automatically look up the next
origin's key. Keep preflight anonymous with its own isolated, disposable
cookie state. Separate authenticated and anonymous cookie sessions even
for the same source and profile. Treat source labels as trusted adapter
configuration, never input from fetched content. For untrusted callers,
give adapters scoped handles instead of letting them choose grant names.

Migrate existing authenticated tests to explicit grants. Do not silently
grant all sources access for backwards compatibility. Retain a positive
test for authorized A and a negative test for B even when B also has a
stored key. Test direct discovery, preflight, A→B→A and anonymous calls
after authenticated cookies were set.

## 3. H3 — enforce destination policy at connection time (high)

**Verified.** With private destinations disabled, the SOCKS fixture received
domain names, mapped them to loopback and successfully served B. This is
also implicit in the existing proxy-side DNS acceptance test. The client
cannot see the proxy's chosen address. The direct-route hostname gap was
confirmed by source inspection only (policy.py lines 127–136).

**Suggested edits.** Separate fixed-service origin allowlists from network
address enforcement. In policy.py make the supported enforcement mode
explicit and validate it at startup. Check allowed origins on every hop.
For remote DNS, require an operator-controlled filtering proxy or equivalent
egress boundary for unrestricted URLs. Deny arbitrary retrieval until that
control is configured and tested. Never resolve remote-DNS targets locally.
An allowlist or a successful preflight alone cannot establish address safety.

For direct and local-DNS modes, either enforce equivalent filtering at
egress or resolve under the deadline, validate all candidate addresses,
and bind the actual connection to approved addresses while preserving the
original TLS hostname. Isolate connection pools and DNS caches across
policy changes. Do not rely on a separate lookup followed by ordinary
hostname dispatch. Reject ambiguous numeric hosts and non-public addresses.
Keep the fixture's permissive proxy explicitly test-only. Add a filtering
fixture and assert that a denied mapping reaches no origin on initial and
redirected requests. Cover mixed IPv4/IPv6 answers and changed mappings.
Record the deployment dependency separately from Python test results.

## 4. M1 — include admission in deadlines (medium)

**Verified.** With min_interval=0.65 and deadline=0.25, two consecutive
GETs to A succeeded. The second took 0.650 seconds. The prior fake-clock
check also showed dispatch with the stale full timeout.

**Suggested edits.** In ratelimit.py slot accept an absolute monotonic
deadline. Under the pacing lock refuse reservations that cannot start
before it. Bound semaphore acquisition by time left, release in finally,
and recheck pacing after contention. Avoid holding a global slot during
sleep. Use one clock across limiter and client. In client.py lines 182–193
recompute immediately inside the acquired slot:

```python
remaining = deadline_at - time.monotonic()
if remaining < 0.001:
    raise DeadlineExceeded("insufficient time before dispatch")
```

The installed requests/utils.py truncates to milliseconds. Zero disables
the total timeout. Validate finite policy values and reject sub-millisecond
connect budgets too. Distinguish late completion from refusal before send
to avoid unsafe resubmission. Test deterministic pacing, saturated slots,
deadline exhaustion on redirects and no dispatch on expiration.

## 5. M2 — enforce request limits while receiving data (medium)

**Verified.** For /big and /bigchunked with n=65536 and a 32-byte override,
the response event reported 65,536 bytes before ResponseTooLarge. A zero
override accepted 128 bytes. The policy-wide transfer cap remains active.

**Suggested edits.** In client.py request distinguish None from zero,
reject nonpositive limits, and pass the smaller limit to _send for every
hop. Keep MAXFILESIZE_LARGE. Use a fresh bounded receiver for each call
via content_callback, without mutating shared session options. Sketch:

```python
from curl_cffi.curl import CURL_WRITEFUNC_ERROR

body = bytearray()
overflow = False

def receive(chunk: bytes) -> int:
    nonlocal overflow
    if len(chunk) > limit - len(body):
        overflow = True
        return CURL_WRITEFUNC_ERROR
    body.extend(chunk)
    return len(chunk)
```

In the pinned curl_cffi/curl.py lines 191–202 a short numeric return can
be ignored. Use the explicit error sentinel. Map a callback abort with
overflow set to ResponseTooLarge before generic CurlError classification.
Use the collected body for events and Response instead of raw.content.
Test exact boundary, compressed, chunked and redirect bodies, concurrent
different caps, and a subsequent successful request. Verify bounded
retention in the receiver itself. This sketch has not been applied or run.

## 6. M3 — redact diagnostic output (medium)

**Verified.** Synthetic values appeared in repr(TransportPolicy) via Route,
repr(TransportProfile) and repr(Response). Normal event logging was not
shown to leak these values.

**Suggested edits.** Use dataclasses.field(repr=False) for Response.url,
headers and content. Preserve defaults with field(default=None, repr=False)
for Route.proxy_url and field(default_factory=dict, repr=False) for
TransportProfile.headers. Retain safe status and byte-count diagnostics.
Check nested repr and formatted exception output with synthetic markers.
Do not assume repr redaction protects asdict or explicit object logging.
Backend traceback leakage remains unverified.

## Additional confirmed behavior

- Invalid redirect ports raised ValueError. Explicit port zero normalized
  to the default origin. In policy.py centralize parsing, reject zero,
  validate proxy ports at construction, and wrap parsing and urljoin
  failures in sanitized PolicyViolation. Never parse a rejected target
  again to log it. Test malformed targets with an event sink enabled.
- Two different profiles with the same name returned the same cached
  session. In client.py session compare full profile definitions under a
  lock and reject conflicting reuse. Test real cookie isolation separately.
- The good /ok fixture passed preflight without an identity predicate.
  Require a configured expected response for route-sensitive workflows.
  A 200 proves reachability only.
- With a synthetic REQUESTS_CA_BUNDLE, the backend selected that path
  despite trust_env=False. This establishes trust-store selection only.
  Document trusted deployment environment variables or configure an
  explicit CA path for both session and request. Retain certificate and
  hostname checks. Test using a controlled test CA.

Before closing, rerun the suite, document intentional API changes, update
the audit status with evidence, and leave any unverified deployment controls
open. No patch in this handoff has been applied.
