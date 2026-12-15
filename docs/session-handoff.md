# Session handoff

Updated 2026-12-15 UTC. The project is ready for initial Python application
implementation on `design-0.1`. The scripts under `experiments/` are research
prototypes. The application framework, retrieval, and citation
verification components still await implementation.

The operator selected the [first research objective](decisions.md#first-research-objective)
on 2026-12-11 and stated its [hypothesis](decisions.md#hypothesis) the same
day. Anthropic, OpenAI, Meta, and Google produce AI-related papers. Very few
are peer-reviewed, and fewer still share enough data to be reproducible.
System cards, policy papers, and economic reports are
[excluded](decisions.md#eligibility). The study covers releases from January 1,
2021 through the cutoff fixed at its start. Official company websites and
associated public Git repositories count as release channels. The protocol
lists [discovery sources for all four companies](decisions.md#discovery-sources-and-stopping-rules).
Report rates per company and per [release-year cohort](decisions.md#release-year-cohorts),
so recent releases with little time for review are not compared with older ones.
The primary rate counts journals and conference general research tracks. A
broader rate also counts other peer-reviewed archival tracks. Workshops count
toward neither rate. A conference paper counts once an official record of its
acceptance is public by the cutoff. The protocol also specifies
[venue lookups and version matching](decisions.md#venue-lookups-and-version-matching)
and [publication status rules](decisions.md#peer-review-verification-and-reporting).
Predictions: each company's primary rate is below 15% (P1), and its rate of
full artifact availability is lower still (P2). Both are judged per cohort,
using bounds that cover unresolved works. Launch technical reports count as
system cards. Venues must be independently indexed. Artifact availability is
checked without reproduction. Only the 2021 to 2024 cohorts count toward the
verdict. The operator chose three central sources each for Google and Meta,
to be deduplicated; GitHub is enumerated only for OpenAI and Anthropic.
**Discovery is blocked on the
[open study decisions](decisions.md#open-study-decisions)**: choosing the
three runtime [annotators](decisions.md#annotators), and a pilot and freeze of the
[codebook](decisions.md#study-codebook) (kappa threshold configurable, default
0.8 or greater; OSF registration deferred). Internet Archive snapshots of the
listings are checked as a disclosed best-effort step. "Coders" in earlier
notes meant study annotators; the term is retired. The
[development agents](decisions.md#development-agents) (Claude Opus 5.5,
Ergo, Kimi) build and review the software and are separate from the
annotators. The Google Research
database omits DeepMind and part of Google Brain, so
[archived legacy listings](research.md#google-pre-merger-coverage) are the
main pre-merger Google source. Whether the 2021 DeepMind listing can be
recovered from the archive is unverified. The Meta sources need
Chrome's full navigation headers and reach back before 2021. Decision audits
rest on an append-only decision log written by the code.
The agreed direction and open design choices are in [decisions.md](decisions.md),
component boundaries in
[architecture.md](architecture.md), and source research and candidate reviews
in [research.md](research.md). The top-level unit is a **research objective**.
Python is the initial implementation language.

**Objective 4 passed functional validation.** The
[budget and recovery rules](decisions.md#budget-and-recovery-rules) were tested
with a SQLite prototype. All 15 tests passed. A metered Vercel request was
reconciled after restart for $0.0000048, and a repeated lookup left the balance
unchanged. The test and its scope are recorded in the
[validation report](research.md#objective-4-functional-validation). Integration
with the application workflow remains open.

## Implementation handoff

Begin with a local discovery workflow using saved listing pages from both
company indexes. Store candidates, release and full-text URLs, and provenance
in SQLite. Commit each page and its next cursor together. Use that workflow
to exercise the separately running worker, reconnection by objective ID, and
recovery after restart. The agreed lifecycle and acceptance cases specify how
to preserve pauses, pending approvals, and interrupted paid attempts.
[Discovery protocol](decisions.md#discovery-sources-and-stopping-rules) ·
[V1 job lifecycle](decisions.md#v1-job-lifecycle) ·
[Worker acceptance cases](research.md#jobs-after-client-disconnect)

Use the shared transport boundary when moving from saved pages to live HTTP.
Configure search, retrieval, and the Sci-Hub library through that boundary.
Model calls go directly to the AI gateway through a project-owned client
(operator, 2026-12-14). Validate required routes, destination DNS, and credential
scoping with controlled endpoints before live integrations. The transport
backend and deployment VPN enforcement still need to be selected.
[Network privacy policy](decisions.md#network-privacy-and-performance) ·
[Transport audit and acceptance cases](research.md#shared-transport-verification)

The first application package is the shared transport in
`src/sciencebot/transport/`. Set it up with `python3 -m venv .venv` and
`.venv/bin/pip install -e .`, then run its tests with
`.venv/bin/python -B -m unittest discover -s tests -t . -v`. The tests use only
local endpoints. See [transport acceptance](research.md#transport-acceptance-tests).
Run the experiment baseline from the repository root with
`python3 -B -m unittest discover -s experiments -p 'test_*.py' -v`. It exercises
the SQLite budget prototype and a simulated Gateway response. The Vercel
experiment report records the single live request, observed token counts, and
read-only reconciliation. The local test baseline runs without credentials.
[Objective 4 validation](research.md#objective-4-functional-validation)

## Outstanding work

- Continue the open research questions in [research.md](research.md), including
  provider pricing and usage data, workload estimation, document extraction,
  browser-resembling transport and proxy behavior, and job persistence.
- Verify pricing, usage fields and attributable metered infrastructure costs
  for the actual accounts and billing routes. Implementation and live account
  tests remain open.
- Bai et al.'s error bars describe coding-run variability, not transferable
  prediction intervals or a defensible universal safety multiplier. The operator
  selected a workload model with three scenarios, tracking projection accuracy
  for potential future calibration, an adjustable pilot, and budget enforcement
  independent of forecasts. Detailed estimator mechanics and pilot defaults in
  research.md remain proposals and are not calibrated.
- The [cost estimate replay](../experiments/cost-estimate-replay.md) tested
  3-, 5-, 10-, and 20-run pilots against 542 published literature-agent cost
  records. Across 100 splits, ten-run pilots missed held-out totals by 14.8%
  on average in absolute terms. Twenty-run pilots missed by 10.7% and roughly
  doubled pilot spend. For the local QASPER stage, counting planned question
  calls reduced mean absolute total input-token error from 14.4% to 6.9%.
  A [prospective local run](../experiments/cost-estimate-replay.md#prospective-local-validation)
  saved the forecast before processing 121 held-out papers and recorded each
  stage's workload. It made no API calls. The operator approved a $0.05 cap for
  a direct OpenAI validation. The runner passed simulated checks for forecast
  creation, the cap, interrupted requests, and missing usage. With the project
  key available and explicit approval for the public QASPER excerpts, OpenAI
  counted all three inputs. The saved maximum was $0.003726. The first model
  request returned HTTP 429. Two authorized retries returned
  `credit_balance_exhausted` on their first model requests, including after the
  operator raised the objective cap to $1.00. The run requires a project with
  available OpenAI API credits. Billing for those attempts and a forecast
  comparison on a complete metered Sciencebot objective remain open. The
  Vercel request in Objective 4 has its own reconciled charge.
- A five-paper, no-model-call PDF token baseline and its reproduction script
  are in experiments/. It is a narrow convenience sample, not calibration of
  complete research objectives. Follow up with a representative pre-registered
  comparison and assess extraction quality; model trials need an approved
  allowance and configured access.
- The first-version RAG design uses a persistent local passage index with
  source provenance. An independently labeled [retrieval comparison](../experiments/evidence-retrieval-benchmarks.md)
  covers within-paper questions and collection-wide claims. On SciFact, hybrid
  retrieval found a complete annotated set in the top five for 123/188 claims,
  compared with 104/188 using keywords. Application validation still needs
  citation checks on the intended corpus and tests of multi-paper synthesis.
- A follow-up ten-question labeled-passage comparison is documented in
  experiments/2026-12-10-retrieval-evaluation.md. Its labels are incomplete,
  and spot-checks found alternative evidence, so do not interpret exact-label
  counts as evidence recall or choose an embedding default from that pilot.
- PDF-to-Markdown pilot results are in experiments/2026-12-10-pdf-markdown.md:
  selected columns improved but headings and a table cell were wrong; page-level
  search hits are not evidence recall. PyMuPDF 2.2 is selected as a provisional
  local prototype candidate behind a replaceable adapter, subject to quality
  and AGPL/commercial licensing review before shipping. No application extractor
  has been implemented. The new retrieval benchmarks used dataset text and
  therefore do not validate PDF extraction or source-page coordinates.
- The [PDF-to-citation experiment](../experiments/2026-12-11-pdf-citations.md)
  checked original PDF regions on five papers. Three of six initial questions
  returned sufficient evidence within five results. Adding a table, formula or
  plot from the first result’s page recovered the other three. A follow-up
  query returned the wrong panel of the correct figure.
- The [unseen-PDF panel test](../experiments/2026-12-11-caption-panels.md)
  located 5/5 captions and isolated 4/10 requested panels using printed
  labels and geometry. Two crops were clipped and four requests remained
  unresolved. [Automatic panel citations are deferred to a future version](decisions.md#using-retrieved-evidence).
  When that work resumes, test crop boundaries against rendered figures and
  check printed labels against captions, including the false match to a variable.
- Structured extraction means records for document elements and relationships
  with source version and locations where available; Markdown is a readable
  derived view. The exact schema, coordinate reliability and converter output
  have not been selected or validated. Preserve the original PDF for checking.
- Specify source selection defaults and approval behavior, source-specific
  access policies, and how source and pricing information will be refreshed.
- The [2026-12-12 transport audit](transport-security-audit.md) at `32b4335`
  recommends addressing cross-origin request data, credential authorization
  by source and resolved destination filtering before live integrations.
  See the [verified findings and proposed patches](transport-patch-handoff.md).
  The [independent response review](transport-audit-response-review.md)
  reproduced 74 passing tests. M2 and repr redaction hold. Review CA fallback,
  redirect headers, retry reporting and policy replacement before closing
  remediation. H2 and H3 remain open. Keep the holds on authenticated live
  integrations and unrestricted retrieval. The filtering proxy requirement
  is recorded in decisions.md. The second-round fixes for those four points,
  and for pacing, are described in the
  [response revision](transport-audit-response.md#revision-after-review).
  The [re-review](transport-audit-revision-review.md) confirmed most of
  them, and reopened delivery reporting (`sent`), credential body headers,
  limiter expiry and state growth, case-duplicate profile headers, and the
  deadline's documented scope. All are fixed in the
  [second revision](transport-audit-response.md#revision-after-second-review)
  (111 tests pass), pending independent re-review. That round also found
  and fixed libcurl silently re-sending a POST on a dead keep-alive
  connection. The [third review](transport-audit-third-review.md)
  confirmed most of it. It showed that HTTP/2 REFUSED_STREAM still
  retransmits POST bodies, and that warnings-as-errors, raising preflight
  predicates and the proxy CONNECT case undermined delivery reporting. The
  [third revision](transport-audit-response.md#revision-after-third-review)
  (126 tests pass, pending re-review) fixes the reporting issues. It adds
  an opt-in `single_attempt` (fresh connection + HTTP/1.1) and a minimal
  HTTP/2 test fixture. **Operator decisions are needed** on which calls use
  `single_attempt`, and whether to rely on reconciliation or provider
  idempotency, before billed or consequential submissions are enabled.
  That round was committed as `2c5b204`. The
  [fourth review](transport-audit-fourth-review.md) confirmed most of it.
  It found that `single_attempt` still allowed same-origin 307/308
  redirects to resend a POST, that HTTP/2 GOAWAY also triggers a libcurl
  resend, and that an async or non-bool preflight predicate could pass
  without running. The
  [fourth revision](transport-audit-response.md#revision-after-fourth-review),
  committed as `d597e31` (143 tests), fixed those.

  The [fifth review](transport-audit-fifth-review.md) confirmed the
  submission replay fix. It found:
  - a resend on a *reused* HTTP/2 connection after a covering GOAWAY;
  - that `single_attempt` does not bound billed GET/HEAD chains;
  - a preflight path that lost `sent=True`;
  - limits on early async detection;
  - fixture errors that looked like disconnects;
  - documentation errors.

  The
  [fifth revision](transport-audit-response.md#revision-after-fifth-review),
  committed as `f342be7` (162 tests), answers all of these:
  - `single_attempt` is replaced by `refuse_replay`, `force_http1` and
    `follow_redirects`;
  - any request with a body uses a fresh connection;
  - preflight validation is fully guarded;
  - fixture failures surface;
  - there is a positive `REQUEST_SIZE` tripwire;
  - test counts are corrected.

  **Decision B** (browser-profile traffic must not deviate from the
  prevalent browser fingerprint) is implemented: `force_http1` is refused
  for impersonating profiles, **with no exception path**. An earlier
  version of this handoff said "unless explicitly allowed". That was an
  assistant drafting error, not part of the operator's decision, and has
  been removed.

  The [sixth review](transport-audit-sixth-review.md) gave partial
  acceptance: the controls held for Boolean inputs and unchanged sessions.
  It found that decision B was checked against a reassignable
  `session.profile` and re-evaluated non-Boolean controls; that billed
  retrieval advice treated `refuse_replay` and `follow_redirects` as
  alternatives; that metaclass type-name hooks could lose `sent=True` in
  preflight and escape the event sink; that async detection read instance
  attributes; that fixture callback `OSError`s looked like disconnects; and
  that the same-URL redirect test did not redirect to the same URL. The
  [sixth revision](transport-audit-response.md#revision-after-sixth-review)
  (187 tests pass, fixed pending independent re-review) addresses all of
  these: read-only session identity with decision B checked against the
  backend's impersonation target; exact-`bool` controls; constant preflight
  messages and a metaclass-proof sink name; static async detection limited to
  Python's own function, method and partial types; callback failures
  surfaced as `FixtureError`; a real same-URL test; `Expect` reserved; and
  corrected billing guidance. **Billed retrievals:** `refuse_replay=True`
  and `follow_redirects=False` together; they still cannot guarantee one
  HTTP/2 wire transmission.

  **Operator decisions A and C** (in `decisions.md`, "Shared transport
  backend") were narrowed on 2026-12-14: model calls left the transport and
  no paper source is paid, so A is not needed for the current scope and C
  (open) concerns the gateway client. The sixth revision's prompt for the
  seventh review predates this. H2 now concerns only credentials for paper
  sources. H2 (credential authorization) and H3
  (resolved-address enforcement) remain open, and the holds on
  authenticated live integrations and unrestricted retrieval stay. Next
  after re-review: source-bound credentials (H2).
- The [shared transport](decisions.md#shared-transport-backend) passed local
  acceptance tests for routes, proxy-side DNS, redirects, credential
  isolation, TLS validation, and fail-closed behavior. Before live
  integrations, several checks remain:
  - verify a remote proxy that the operator controls, and the observed source
    IP;
  - validate JA3/JA4 fingerprints against an operator-controlled endpoint;
  - test HTTPS through an HTTP proxy end to end;
  - add streaming downloads to disk.

  VPN routing is deferred. Use the transport for search, metadata and the
  Sci-Hub library. Annotator calls go directly to the gateway (operator,
  2026-12-14), as the standalone OpenAI and Vercel cost experiments already
  do. Test the
  provisional 300-second retrieval deadline on slow links.
  [Network privacy policy](decisions.md#network-privacy-and-performance) ·
  [Retrieval limits](decisions.md#full-text-retrieval-limits)
- **Operator interface and model access** (decided 2026-12-14, see
  [decisions](decisions.md#operator-interface-and-annotator-access)): the
  standalone worker does everything recorded; a harness is optional and only
  the operator's interface, through a CLI whose approvals need the operator
  at an interactive terminal. Annotators get whole papers at high reasoning
  effort through a project-owned, streaming, no-retry gateway client.
  The gateway's [streaming behaviour](../experiments/2026-12-15-gateway-streaming.md)
  was characterized for $0.0015: the generation ID arrives first, and an
  aborted call is still billed in full. Next: build the client. Repeat the
  probe on each annotator provider once the annotators are chosen.
- Design and eventually validate the project-owned Sci-Hub library, including
  current source behavior, metadata and identity checks, trusted destinations,
  safe file handling, structured errors, and shared transport integration.
- Settle the [open study decisions](decisions.md#open-study-decisions), then
  run the publication study under the [protocol](decisions.md#first-research-objective).
  Verify that the Google and Meta listings reach back to January 2021,
  including the former DeepMind, Google Brain, and Facebook AI. Start the discovery log with the cutoff, then collect release and venue
  evidence and record unresolved cases. The [release examples](research.md#publication-study-release-examples)
  document version histories, a preprint-to-journal match, and cases of
  cross-company collaboration. No conference case has been spot-checked yet.
  The first ones should test track classification (general versus secondary),
  the public acceptance date, and the DBLP and OpenReview lookups.
- Implement and validate the agreed v1 job guarantee. Jobs continue after
  client exit while the local worker is running, and active jobs resume from
  durable checkpoints on worker restart. A local prototype check covered
  launcher exit. End-to-end continuation and restart tests remain pending.
  Worker installation and supervision, account logout, and offline-host
  deployment remain open.
  [V1 job lifecycle](decisions.md#v1-job-lifecycle) ·
  [Acceptance cases](research.md#jobs-after-client-disconnect)

## Evidence and limitations

Source API documentation was reviewed on 2026-12-10; policies and prices may
change and should be checked again before implementation. The Sci-Hub
candidate reviews were static, not live retrieval tests or security audits.
The operator chose a project-owned library instead of adopting those candidates.
Temporary checkouts under `/tmp/sciencebot-scihub-evaluation/` may not survive
the session; exact revisions and review findings are recorded in research.md.
The `pyscihub` tests could not start because `pytest` was unavailable; the Rust
candidate's tests were not run because `cargo` was unavailable and its tests make
live requests. No dependencies were installed for those reviews.

PDFs, converted Markdown, downloaded models and experimental Python dependencies
were stored under `/tmp/sciencebot-*` and may disappear. Experiment reports
record versions, document hashes, methods and reproduction scripts. The direct
OpenAI validation attempted three model requests, all of which returned HTTP
429. Their billed amounts remain unverified. No project dependency was added.
Automated checks covered the experiment runs, Python syntax and Git whitespace.
Application testing and independent accuracy validation remain open.

Version-controlled project documents are the continuity record. Do not commit
or push without explicit authorization, and follow the identity requirements
in AGENTS.md when a commit is authorized.
