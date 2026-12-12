# Review of the transport audit response

Reviewed 2026-12-12 against the uncommitted changes over `32b4335`.
**Partially accurate. Revise before accepting the remediation table.**
Keep the holds on live authenticated integrations and unrestricted URL retrieval.
This review supplements the [response](transport-audit-response.md) and
[status table](transport-security-audit.md#remediation-status). It applies no fixes.

## Independent verification

The current suite passed 74 tests with Python 3.14.4 and curl_cffi 0.17.1.
Running today's 43 acceptance tests with the original src tree extracted
from `32b4335` reproduced 22 failures and 6 errors. These counts support the
draft. They do not establish coverage of every claim. Additional checks
used local fixtures, synthetic markers and controlled simulations. No live
proxy, provider or operator credential was tested.

## Corrections in priority order

1. **CA environment isolation is partial.** [policy.py lines 80–93](../src/sciencebot/transport/policy.py#L80)
   tries paths.openssl_cafile and then paths.cafile. The latter can come
   from SSL_CERT_FILE. With SSL_CERT_FILE set to the existing test server's
   self-signed certificate, I simulated an absent compiled CA file by replacing
   only openssl_cafile in the actual default paths result. The transport
   selected the environment certificate and HTTPS returned 200. This is
   conditional on the compiled path being unavailable. Verification remained
   enabled with an unintended trust root. Remove the cafile fallback, use a
   trusted packaged bundle or fail closed, and test that branch. The backend
   also reads environment variables at import, so describe the effective
   trust source instead of claiming no lookups. See [Python's path definitions](https://docs.python.org/3/library/ssl.html#ssl.get_default_verify_paths).

2. **M1 fixes queue budgeting. Delivery reporting is hop-local.** A local
   server recorded a POST and returned 303 to its own /ok. With a 0.5 s
   deadline and 2 s pacing, the next hop was refused with sent=False.
   [errors.py](../src/sciencebot/transport/errors.py#L21) describes this
   accurately. The response and decisions overstate its value for retrying
   the original POST. Preserve whether any preceding hop was dispatched
   across [client.py lines 234–246](../src/sciencebot/transport/client.py#L234).
   Add a redirect regression and never infer safe resubmission from this
   flag alone. A successful backend return also has no final deadline check.

3. **H1 body and caller-header protections work. The public-only claim
   fails.** After a cross-origin 303, the second local server recorded GET
   with an empty body and no caller marker. It also recorded the profile's
   Content-Type and X-Context marker and the destination's stored Authorization.
   Preflight sent that Authorization as well. [client.py lines 228–233](../src/sciencebot/transport/client.py#L228)
   rebuilds headers every hop. [Lines 274–277](../src/sciencebot/transport/client.py#L274)
   filter only the caller layer and only selected fields. The validator
   rejects known names and invalid syntax. It cannot infer secrecy. Filter
   the merged entity fields on rewrites, including Digest and Last-Modified
   where applicable, and explicitly approve profile fields for forwarding.
   See [RFC 9110 §15.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4).
   H2 is correctly marked open. The planned fix is not present.

4. **Policy replacement is possible.** I assigned a new direct policy
   with allow_direct=False to an existing proxy transport without error.
   No network call was made for this check. [client.py lines 95–97](../src/sciencebot/transport/client.py#L95)
   validates only at construction. Existing sessions retain old options
   while dispatch reads the current policy. Freezing a policy object does
   not freeze its owner. This requires application code. Make policy and
   resolved CA configuration read-only or document replacement as unsupported
   and require a new transport. Do not claim enforcement by the dataclass.

5. **Smaller corrections.** A malformed bracketed proxy host raised ValueError
   in [Route.proxy_scheme](../src/sciencebot/transport/policy.py#L64)
   before parse_url ran. Parse once inside the guarded path. Profile identity
   is enforced per source and name. The draft's claim about no configured
   credentials should be confined to observed application wiring. The
   filtering-proxy requirement already appears in decisions.md.

## Answers to the six questions

1. **POST to GET** is reasonable for intended public redirects once the
   recipient and ambient authority are controlled. The method change itself
   is not the outstanding issue. Account for stored credentials, destination
   cookies, profile fields and data in the target URL.
2. **Profiles** can carry reviewed public defaults. Arbitrary custom fields
   need an explicit forwarding policy. The suggested Accept and Accept-Language
   list already preserves both built-in profiles' declared headers.
3. **Pacing** can hold a slot for simplicity if reduced throughput is acceptable.
   Exact spacing is unproven. With a one-second interval and an injected
   sleep overshooting by one second, slot entries occurred at 0, 2, 2.
   [ratelimit.py](../src/sciencebot/transport/ratelimit.py#L43) spaces
   reservations. Recheck actual admission times under a per-origin lock if
   strict spacing is required.
4. **Source and initial-origin binding** closes the demonstrated cross-source
   key use if source labels are trusted, preflight is excluded, and eligibility
   never returns after an origin change. It leaves same-source authenticated
   operations and cookies to address before mixing trust levels.
5. **H3** remains open. Rate risk by reachable services and enforced egress
   controls. Client deployment alone does not justify a downgrade. Local
   proxies can share the operator's network. [The decision](decisions.md#shared-transport-backend)
   permits explicit direct routing. An origin allowlist alone cannot verify
   resolved addresses. A [prerequisite callback](https://curl.se/libcurl/c/CURLOPT_PREREQFUNCTION.html)
   runs after connection and TLS setup, too late to prevent that contact.
6. **M2** is fixed for retained decoded body length per hop. The chain
   bound is (max_redirects + 1) times the limit, 1,200 MiB at defaults.
   That is cumulative accepted body data, not peak memory or wire traffic.
   Copies, headers, concurrent requests and processing costs are separate.
   A smaller chain budget is optional unless required by resource goals.

**M3** is accurate for the listed repr fields. The draft correctly leaves
chained exception text open. Mandatory preflight predicates and the new
profile comparison are present. Neither establishes deployment readiness.
