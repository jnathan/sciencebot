# Research notes

## Requirements and assumptions from the design discussion

The following are project goals and proposals from the operator and design
discussion, not externally verified findings or claims about current services.
Verified source documentation is recorded separately below.

- The assistant should discover literature through sources including arXiv,
  Semantic Scholar, and PubMed/Entrez; identify DOIs or retrieval URLs; and
  retrieve full text through configured sources including Unpaywall and Sci-Hub.
- The operator initially has an OpenAI workspace account and a paid Vercel
  account. These facts alone do not establish API access, entitlements, rates,
  or the cost of a particular research task.
- Token and monetary budgets are important constraints. The assistant should
  use operator dialogue, environmental configuration, and current external
  information to estimate costs and help refine scope before execution.
- The operator clarified that the top-level research unit is a research
  objective.
- Source selection should be configurable, with assistant guidance and a
  possible mode that suggests sources based on the question.
- Future operators may wish to route queries through a local proxy or VPN.
  Browser-resembling networking and reusable JA3/JA4-related transport
  profiles are requested; the actual observable fingerprints and privacy
  properties depend on the implementation and environment and require testing.

## Discovery and retrieval interfaces

Documentation reviewed 2026-12-10. These are documented capabilities and
policies, not live integration tests; availability and terms can change. Do not
interpret a missing price below as proof that all related costs are zero.

### arXiv

The [API manual](https://info.arxiv.org/help/api/user-manual.html) describes
searches and identifier lookups with paginated Atom results, including abstracts,
PDF links, and DOI information when supplied. Its [API terms](https://info.arxiv.org/help/api/tou.html)
describe the APIs as free and limit legacy API use to one request every three
seconds and one connection at a time across machines under the user's control.
The terms also address permitted content use and redistribution. Preserve arXiv
version identifiers and do not assume a DOI is always present.

### Semantic Scholar

The [Academic Graph API](https://api.semanticscholar.org/api-docs/) supports
paper and author data; the [official tutorial](https://webflow.semanticscholar.org/product/api/tutorial)
documents keyword and bulk searches, filters, field selection, pagination,
batch lookups, and citation-related fields. Its
[API overview](https://webflow.semanticscholar.org/product/api) states most
endpoints can be used without authentication but share an unauthenticated pool
and may be throttled; some require a key. The introductory key limit is one
request per second across endpoints. Keys use the `x-api-key` header. The
overview describes the APIs and datasets as free resources; confirm applicable
terms and any account-specific limits before implementation.

### PubMed, Entrez, and PMC

[NCBI E-utilities](https://www.ncbi.nlm.nih.gov/home/develop/api/) provide
search, linking, and retrieval across Entrez databases including PubMed and PMC.
NCBI's [usage guidance](https://eutilities.github.io/site/API_Key/usageandkey/)
specifies up to three requests per second without a key and ten per second by
default with a key, with batching and off-peak scheduling guidance for large
jobs. PMC's [developer documentation](https://pmc.ncbi.nlm.nih.gov/tools/developers/)
describes identifier conversion and full-text interfaces. The
[OAI-PMH service](https://pmc.ncbi.nlm.nih.gov/tools/oai/) provides metadata
and full-text XML for eligible articles, with its own limits and article-level
license conditions. PMC documents that its
[2026 distribution transition](https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/)
is complete: legacy dataset files were removed, and its updated cloud datasets
are accessible without login or retrieval charge. Do not design around the
retired legacy OA Web Service. Preserve article-level rights information and
use the documented automated-access methods.

### Unpaywall

The [REST API documentation](https://unpaywall.org/products/api) describes a
free DOI lookup returning open-access status and bibliographic information; an
email parameter is required and the documented limit is 100,000 calls per day.
It reports that its search endpoint was retired on 2026-09-18, so treat this
interface as DOI resolution, not general discovery. The required email is a
privacy consideration for routing and logging. The response identifies
locations; it does not guarantee that a subsequent full-text retrieval succeeds.

### Sci-Hub

The desired retrieval source is the scholarly-paper service Sci-Hub, not the
unrelated Copernicus satellite-data service with a similar name. This review
did not establish an official, stable, documented programmatic API, current
rate limits, or service terms. An [unofficial client](https://github.com/zaytoun/scihub.py)
is evidence of a third-party integration, not evidence of an official contract
or current availability. Keep the adapter boundary and failure handling
flexible; verify behavior and applicable conditions before implementation.

#### Third-party implementations

Search reviewed 2026-12-10. The following descriptions are project claims;
none has been installed, security-audited, or tested against the live service.
Repository activity and package releases are distinct from evidence of current
functionality. These are unofficial integrations, not a service API contract.

| Project | Interface and reported features | Evaluation notes |
| --- | --- | --- |
| [SciDownl](https://github.com/Tishacy/SciDownl) / [PyPI](https://pypi.org/project/scidownl/) | Python API and CLI; DOI, PMID, title, configurable domains and proxy support. | Closest match for an adapter evaluation; test proxy and failure behavior. GitHub topic listing reports an update in February 2024. |
| [pyscihub](https://pypi.org/project/pyscihub/) | Python API and CLI for single and file-based queries. | PyPI's latest release is 0.1.2 from October 2020; MIT license is listed. |
| [scihub.py](https://github.com/zaytoun/scihub.py) | Python API and CLI; DOI, PMID or URL; includes batch and search functionality. | README identifies CAPTCHA as a limitation. Current functionality and release history not established. |
| [scihub-paper-downloader](https://github.com/aukaukauk/scihub-paper-downloader) | Standalone Python script reporting a PDF URL from a DOI; describes mirror retries and distinct result states. | Not presented as a packaged library; inspect license, destinations, and code before reuse. Its claimed current flow is unverified. |
| [SciHub-Scraper](https://github.com/OpenByteDev/SciHub-Scraper) | Rust project for extracting PDF URLs. | GitHub's topic listing reports an update in July 2026; assess integration surface and license before reuse. |
| [zotero-scihub](https://github.com/ethanwillis/zotero-scihub) and [zotero-scipdf](https://github.com/syt2/zotero-scipdf) | Zotero plugins; the latter configures Zotero's PDF resolver. | Useful integration references, not standalone framework libraries. A third-party [plugin review](https://www.zoteroplugins.org/p/zotero-scihub) reports an additional network destination in a reviewed release; verify the exact version and traffic independently. |

The separately named [PyPI `scihub` package](https://pypi.org/project/scihub/)
has a 2018 latest release and conflicting license descriptions on its package
page; resolve license and provenance before considering it. Names of similarly
named packages should not be assumed to identify the same project.

For any candidate, evaluate maintenance, license, transitive dependencies,
network destinations, proxy and fail-closed behavior, error reporting, PDF
validation, and compatibility with the framework's shared transport and job
model. A small isolated adapter may prove easier to maintain, but that is a
hypothesis until candidates and current behavior are tested.

#### License and code review

Reviewed 2026-12-10. Source checkouts were placed under
`/tmp/sciencebot-scihub-evaluation/` (temporary, not part of this repository).
This is a static review, not a security audit or live retrieval test.

- **SciDownl:** [repository](https://github.com/Tishacy/SciDownl) and
  [PyPI](https://pypi.org/project/scidownl/) identify MIT; latest PyPI release
  listed is 1.0.2 from 2023-04-02.
- **pyscihub:** [PyPI](https://pypi.org/project/pyscihub/) identifies the
  2020 release 0.1.2 as MIT. The reviewed repository HEAD
  [`e96fd6b`](https://github.com/markkvdb/pyscihub/tree/e96fd6b) declares
  version 0.2.0 but contains no tracked license file or license declaration
  in its `pyproject.toml`; do not assume the PyPI release's license resolves
  permissions for this different revision. Confirm with the maintainer.
- **zaytoun/scihub.py:** reviewed repository HEAD
  [`82532fc`](https://github.com/zaytoun/scihub.py/tree/82532fc) has an MIT
  license file. It is distinct from the separately named PyPI `scihub`.
- **PyPI `scihub`:** its [package page](https://pypi.org/project/scihub/)
  describes MIT in the project text but lists GPLv3 in metadata. License remains
  unresolved; inspect the exact distribution and obtain clarification.
- **PyPI `sci-hub`:** its [package page](https://pypi.org/project/sci-hub/)
  displays MIT and BSD designations; resolve the conflict for the exact release.
- **SciHub-Scraper:** the [repository](https://github.com/OpenByteDev/SciHub-Scraper)
  identifies MIT. The two Zotero plugins
  ([zotero-scihub](https://github.com/ethanwillis/zotero-scihub),
  [zotero-scipdf](https://github.com/syt2/zotero-scipdf)) identify AGPL-3.0.
  The `scihub-paper-downloader` license was not established in this review.

MIT typically requires retaining its copyright and permission notices when
redistributing substantial portions; the AGPL has different conditions that
require review for the intended use. These observations do not establish rights
to the papers themselves or assess third-party dependencies.

**pyscihub HEAD:** `download` converts a string to `list(queries)`, splitting
it into individual characters; the CLI's single-query path supplies a string.
The parser requests BeautifulSoup's `lxml` backend, but `lxml` is not declared
in `pyproject.toml`. PDF downloads use module-level `requests.get` rather than
the configured session, without explicit timeout, PDF validation, or streaming.
The HTML parser assumes specific elements exist; a bare exception handler logs
generic errors, and some failures are not preserved as structured results. The
code writes a CSV and uses a progress bar, coupling the library to its CLI and
local storage. Its tests cover query parsing, cache behavior, and CLI basics,
but do not cover the single-string bug or mock the retrieval path. An attempted
test run could not start because `pytest` was not installed; no dependencies
were installed. See [implementation](https://github.com/markkvdb/pyscihub/blob/e96fd6b/src/pyscihub/pyscihub.py),
[CLI](https://github.com/markkvdb/pyscihub/blob/e96fd6b/src/pyscihub/cli.py),
and [dependencies](https://github.com/markkvdb/pyscihub/blob/e96fd6b/pyproject.toml).

**scihub.py HEAD:** construction performs a module-level network request for
mirror discovery before `set_proxy` can be called; therefore its proxy setting
cannot guarantee fail-closed routing for that request. Retrieval disables TLS
verification and the module disables urllib3 warnings globally. Requests have
no explicit timeouts. Mirror exhaustion can index an empty list after deletion;
a connection error can leave `fetch` returning `None`, which callers do not
handle. PDF detection relies on an exact Content-Type value and parsing assumes
an iframe, making changes and alternate responses brittle. Dependencies are
unpinned and the checkout has no test suite. See
[implementation](https://github.com/zaytoun/scihub.py/blob/82532fc/scihub/scihub.py)
and [requirements](https://github.com/zaytoun/scihub.py/blob/82532fc/requirements.txt).

**Assessment:** neither reviewed HEAD is suitable as an unmodified dependency
for the project's routing, safety, and reliable-job requirements. Evaluate
SciDownl separately before selecting a library; its license and documented
proxy option do not establish code quality or a fail-closed guarantee. Any
adapter should receive the framework's configured transport before its first
network operation and return structured results.

**SciHub-Scraper review:** checked out at
`/tmp/sciencebot-scihub-evaluation/SciHub-Scraper`, revision
[`a852b4b`](https://github.com/OpenByteDev/SciHub-Scraper/tree/a852b4bc77f0b5cf0eccfa0ef0e7b7780781fda4)
(2026-07-26), crate version 0.6.1. Its tracked license file and Cargo manifest
both identify MIT. This is a Rust library, not a Python package; Python use
would require a binding, separate process, or another integration boundary.

The library provides an injectable `reqwest::Client` with manually supplied
base URLs, typed errors, and a weighted mirror pool; it returns paper metadata
and a PDF URL, not the PDF itself. These are useful building blocks for an
adapter. It does not itself enforce a proxy or the framework's network policy:
the automatic-discovery constructor creates its own client, although the
separate `fetch_base_urls` function accepts a client and can be combined with
the injectable constructor. Automatic discovery sends requests to Wikipedia and
Brave and accepts any discovered hostname containing `scihub` or `sci-hub`;
that substring is not proof of a trusted mirror. Mirror approval and redirect,
scheme, DNS, and destination policies therefore require separate enforcement.

Its HTML request path does not check HTTP status before parsing, distinguish
CAPTCHA/not-found/rate-limit responses, or bound response size. It extracts a
PDF URL from a specific `onclick` format and resolves protocol-relative URLs
but not general relative paths. It does not validate the returned PDF or
confirm that the page DOI matches the requested identifier. The DOI is joined
as a URL reference without explicit DOI validation, so untrusted input could
select a different path or host; validate inputs and destinations at the
adapter boundary. The mirror pool retries every error and exposes only the last
one; its ordering compares weights while equality compares URLs, which is an
inconsistent ordering contract. Review any retry and accounting policy before
reuse. No browser-fingerprint or fail-closed guarantee is established by client
injection alone.

The two checked-in tests make live external requests; no offline parser, proxy,
failure, or pool tests were found. Tests were not run: `cargo` is unavailable
in the environment, and the existing tests require network access. No live
retrieval or security audit was performed. Overall it is a more composable
starting point than the two Python projects reviewed, but it is not ready as an
unmodified dependency for the documented privacy and reliability requirements.
See [scraper implementation](https://github.com/OpenByteDev/SciHub-Scraper/blob/a852b4bc77f0b5cf0eccfa0ef0e7b7780781fda4/src/scraper.rs),
[mirror pool](https://github.com/OpenByteDev/SciHub-Scraper/blob/a852b4bc77f0b5cf0eccfa0ef0e7b7780781fda4/src/url_pool.rs),
and [tests](https://github.com/OpenByteDev/SciHub-Scraper/blob/a852b4bc77f0b5cf0eccfa0ef0e7b7780781fda4/tests/basic.rs).

Following these reviews, the operator chose a project-owned Sci-Hub library
instead of adopting the reviewed candidates. The requirements are documented in
the architecture and decisions; no implementation or live behavior is verified.
Open research includes current page formats, available metadata, trustworthy
mirror configuration, timeout semantics across transport backends, and how to
validate identity and artifacts without exposing sensitive queries in logs.

## Questions for subsequent investigation

### Provider pricing and cost planning

Documentation checked 2026-12-10; no account access or live API calls were
tested. OpenAI documents an [organization costs endpoint](https://developers.openai.com/api/reference/resources/admin/subresources/organization/subresources/usage/methods/costs)
with daily buckets and grouping options, and its [CLI documentation](https://developers.openai.com/api/reference/cli)
states that admin endpoints use a separate admin API key. Vercel documents a
[billing charges API](https://vercel.com/changelog/access-billing-usage-cost-data-api)
with daily granularity. These aggregate records can help reconcile costs, but
their existence alone does not establish account access, immediate reporting,
or attribution to an individual research objective. The available evidence
for request-level billing, price discovery and metered infrastructure attribution
still needs verification for each provider and account.

Further documentation reviewed 2026-12-10:

- OpenAI's [usage guidance](https://help.openai.com/en/articles/10478918-reviewing-api-usage-and-costs)
  documents per-response usage fields; reporting varies by endpoint and recent
  dashboard activity can be delayed. [Pricing](https://platform.openai.com/pricing/)
  depends on the selected model and usage category; some tools have separate
  charges. [Prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching)
  can change input costs, but cache hits should not be presumed. Its
  [Batch API](https://developers.openai.com/api/docs/guides/batch) offers lower
  prices for eligible asynchronous requests with a 24-hour turnaround.
- Vercel's [AI Gateway pricing](https://vercel.com/docs/ai-gateway/pricing)
  directs users to its model catalog for current rates, with pricing dependent
  on the provider and model. Its [training material](https://vercel.com/academy/ai-gateway/ai-gateway-pricing)
  describes a per-response cost field for its illustrated SDK integration;
  verify field availability and meaning for the chosen interface and billing
  arrangement. Account-specific rates, credits, fees, and entitlements remain
  unverified. A paid Vercel account does not determine which route is used.
- OpenAI documents optional [hard limits](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform)
  at project and organization level, with enforcement delays, and separate
  key limits. Vercel [Spend Management](https://vercel.com/docs/spend-management)
  covers specified team-wide metered usage and requires an enabled action to
  pause projects; it excludes certain charges. These controls differ from an
  objective budget and cannot guarantee an exact ceiling for all charges.

#### Proposed planning and accounting model

The operator chose a phased approach: set a provisional overall budget as a
guideline and spending limit for planning, use planning to suggest the actual
overall budget, and preserve completed work for resumption if the budget needs
to grow. Planning expenditure counts toward the approved overall budget. See
decisions.md for the decision.
The estimation details below remain proposals. The
[budget and recovery rules](decisions.md#budget-and-recovery-rules) define
how to account for reserved funds and actual charges.
For each research stage, estimate the number of operations and input,
output, cached or other relevant units, and multiply by the applicable price
for the actual provider, model, service tier and route. Add known tool fees,
retries and attributable infrastructure; separately identify shared charges,
taxes, credits, and other items that cannot be attributed reliably. Present a
range of scenarios with explicit assumptions, not a statistical confidence
interval unless supported by measurements. An unknown price or quantity remains
unknown and prevents claiming a complete upper bound.

For illustration only, 100 calls using 10,000 input and 1,000 output tokens each,
at hypothetical prices of $2 per million input and $8 per million output,
cost $2.80 in model tokens: `(1,000,000 * 2 + 100,000 * 8) / 1,000,000`.
This excludes caching, tool calls, retries, taxes, infrastructure, and other
fees; it is not a quote or a current provider price.

Record price source, retrieval time, currency, unit, effective date if known,
model, route, tier, and scope; distinguish a public list rate from an
operator-supplied contractual rate. Refresh before approval and when material
settings or rates change. If no reliable machine-readable pricing source is
established, support operator-supplied prices and preserve provenance rather
than rely on unverified scraping. Discovery of a supported OpenAI price catalog
API and Vercel's model-catalog API remains to be researched.

For provider integration, retain measured usage, billing route and request
identifiers without storing sensitive prompts. Match gateway and upstream
records for the same charge to avoid double counting. Attribute incremental
compute or storage using the objective's metered quantities and the applicable
rate. Keep unattributed amounts visible when the provider exposes only a shared
aggregate. Verification against actual account records remains outstanding.

#### Budget and recovery acceptance cases

These examples specify expected results for the functional test. Start
each row with a $10 total cap, $2 in settled planning charges, a separate $3
active reservation and a $1 reservation for a request that just timed out.

| Event | Keep the funds reserved (default) | Make the funds available immediately |
| --- | --- | --- |
| The timeout leaves billing unknown. | $4 available, $1 held. | $5 available, $1 still awaiting billing evidence. |
| The provider confirms a zero charge. | $5 available. | $5 available. |
| The provider bills $0.60, then repeats the same billing record. | $4.40 available after either delivery. | $4.40 available after either delivery. |
| Two new $3 requests compete for funds before settlement. | One can reserve, leaving $1 available. | One can reserve, leaving $2 available. |
| The operator raises the cap to $12 before settlement. | $6 available. | $7 available. |

With immediate release, if the remaining $5 is spent before the $0.60 bill
arrives, the balance becomes −$0.60. New paid work pauses. Restarting with
the same ledger preserves that balance. Raising the total cap to $12 leaves
$1.40 available and preserves completed lookups.

Other acceptance cases cover a saved lookup with missing usage (reuse the
result and hold its reservation), a crash before saving a discovery page
(recover from its last committed cursor), and an unknown price (leave the
paid step pending). With $4 available and the original result unrecoverable,
a $3 replacement can reserve funds once if the plan permits one paid retry.
A restart must find that attempt before issuing another. With the same $4
available but no authorized paid retry, leave the lookup pending for review.

#### Objective 4 functional validation

On December 11, 2026, the [SQLite budget prototype](../experiments/budget_recovery.py)
passed 15 [functional tests](../experiments/test_budget_recovery.py). They cover
both reservation policies, concurrent requests, duplicate and corrected charges,
a late charge that exceeds the cap, resumption after a cap increase, saved results
with missing usage, and recovery after a process exited during a page checkpoint.
They also check missing prices and approved and unapproved paid replacements.

The [Vercel smoke test](../experiments/cost_vercel_validation.py) made one
GPT-4o mini request at 06:20 UTC using a synthetic excerpt. It saved a base
forecast of $0.000012 and reserved $0.0192192 under a $0.05 cap before dispatch.
After restarting the runner, it recovered the saved result and looked up the
charge using the generation ID. Vercel debited $0.0000048 for 24 input tokens
and two output tokens, consistent with the catalog rates. The ledger released
the hold and showed $0.0499952 available. A repeated read-only lookup left the
balance unchanged. [Vercel generation lookup](https://vercel.com/docs/ai-gateway/sdks-and-apis/rest-api#look-up-a-generation)

The local tests simulate uncertain bills and paid retries. The Vercel test
validates a single metered lookup and settlement. Application integration,
the earlier direct OpenAI attempts, and a cost comparison across a complete
metered research objective remain open.

```sh
python3 -B -m unittest discover -s experiments -p test_budget_recovery.py -v
python3 -B experiments/cost_vercel_validation.py dispatch "$NEW_RUN_DIR"
python3 -B experiments/cost_vercel_validation.py reconcile "$NEW_RUN_DIR"
```

#### Established estimation practice and agent research

Sources reviewed 2026-12-10. The [FinOps Foundation's planning and estimating
framework](https://www.finops.org/framework/capabilities/planning-estimating/),
[forecasting playbook](https://www.finops.org/wg/cloud-cost-forecasting/), and
[generative-AI cost tracker guidance](https://www.finops.org/wg/how-to-build-a-generative-ai-cost-and-usage-tracker/)
offer practitioner guidance on estimating workload drivers, measuring unit
costs, and comparing forecasts with actual spend. The [GAO cost estimating
guide](https://www.gao.gov/assets/gao-20-195g.pdf) describes documenting
assumptions and modeling uncertainty and correlations; its capital-program
context is different from a small research job. These are established guides,
not evidence of a universal, validated prediction formula for agents.

[Bai et al., 2026](https://arxiv.org/abs/2604.22750), a research preprint on
coding agents, reports high run-to-run variability and underestimation when
models predict their own token use. Its findings do not establish an error rate
for scientific literature research. [TokenCast](https://arxiv.org/abs/2609.35760)
investigates updating estimates during execution and reports an offline replay
evaluation; it is research evidence, not a proven production solution for this
project. Neither study supplies calibrated uncertainty for Sciencebot.

Implication to investigate: begin with stage-level drivers and transparent
scenarios; run a separately budgeted pilot when useful, compare estimates with
observed usage and outcomes, and revise forecasts during execution. Preserve
the pilot's selection method and sample size: a small or unrepresentative sample
may miss expensive papers and does not justify a statistical confidence claim.
Track cost alongside coverage and quality, including incomplete objectives.
Future calibration needs data from comparable tasks and must be revisited when
models, prices, sources, prompts, or workflow change.

#### Numerical evidence for a first estimator

Reviewed 2026-12-10: [Bai et al. v3](https://arxiv.org/html/2604.22750v3)
uses eight coding models and four runs per SWE-bench problem for its variability
analysis. Figure 2 displays per-instance mean plus or minus one standard
deviation and reports the per-model average of each problem's largest/smallest
run ratio, approximately 2 across four runs. The abstract reports extreme
differences up to 30 times. These are run variability statistics, not forecast
error intervals: neither a 2x nor a 30x multiplier provides a known coverage
level for a new Sciencebot estimate. For prediction, it reports up to 0.39
Pearson correlation, consistent underestimation, and prediction overhead that
varies by model (GPT-5.2 below 6%; some models more than twice execution cost).
Those are not transferable cost weights or error bars. Its code and data are
linked from the paper; no analysis of the raw data was performed here.

[TokenCast v2](https://arxiv.org/html/2609.35760v2), Table 3, reports that
nominal 90% task-start intervals covered 82.0% of its anchor-task outcomes,
versus 52.7% for self-reported intervals. This is coverage in its particular
evaluation, not a correction factor for Sciencebot; its later budget-control
results are an offline replay. Its observation that prior context can be
re-read in later calls supports counting input per call, rather than counting
each document once.

#### Concrete v1 estimator design

The operator chose workload-based projections, three scenarios, measurement of
forecast quality, an adjustable bounded pilot, and enforcement of the approved
budget independently of forecasts. The following implementation details remain
proposals, not an empirically calibrated standard:

1. Represent each stage as quantities with explicit low/base/high scenarios:
   candidate count, selected fraction, full-text availability, calls per item,
   input and output per call, retries, and per-unit prices. For each scenario,
   calculate calls times tokens per call times the corresponding rates, plus
   known per-call and infrastructure charges. Make scenarios internally
   consistent (for example, high candidate counts can raise later workload);
   do not add separate stage percentiles and call the sum a 90% interval.
2. Before local data exists, derive quantities from explicit scope limits,
   known input sizes and operator inputs; expose unknowns, including remaining
   workload or prices, rather than silently replace them with zero. No default
   multiplier has a justified probability of covering the actual cost. A
   configurable stress scenario can be shown, but its multiplier is an operator
   assumption, not Bai's statistical result or a guaranteed upper bound.
3. Offer a separately budgeted pilot. A provisional default is up to 10 papers,
   with the operator able to select more for a deeper pilot, bounded by the
   approved allowance and available candidates. Select papers using
   a recorded method that includes varied lengths and sources where possible.
   This is an engineering starting point, not a statistically validated sample
   size. Record refusals, failures, incomplete cases and selection bias as well
   as actual token usage, per-stage calls, price and document characteristics.
   Do not claim a probability of coverage from this small sample.
4. After a pilot or stage completes, retain actual costs and update the
   remaining workload and per-unit scenarios, including planning and retries.
   Compare forecast versus actual for completed and interrupted work; preserve
   versioned assumptions and plan changes. Stratify comparable runs by stage,
   model, provider, extraction method and workflow. The sample must be relevant
   to future use; re-evaluate on configuration changes.
5. Separate the estimated total from the approved cap. Reserve a conservative
   per-call bound based on known input, permitted maximum output, applicable
   rates and other bounded charges, before dispatch. Include all in-flight
   reservations and any funds held for uncertain charges when calculating the
   available budget. A call with a missing price or maximum cost stays pending.
   Already submitted calls can settle above the amount reserved.

Only consider empirical prediction intervals after enough comparable,
independently evaluated objectives are available. Measure actual coverage and
the effect of incomplete runs and workflow changes on held-out data; do not
label scenario ranges as confidence intervals. A numerical minimum for a
credible Sciencebot interval has not been established.

An initial no-model-call experiment on five convenience-sampled arXiv PDFs is
recorded in [paper-lengths](../experiments/2026-12-10-paper-lengths.md), with a
reproduction script. Extracted full-text token counts varied roughly 6.2-fold;
the sample is neither representative nor a forecast-accuracy evaluation, and
PDF extraction quality was not systematically assessed.

The [cost estimate replay](../experiments/cost-estimate-replay.md) tested pilot
forecasts on 542 published AstaBench cost records for paper finding, literature
QA, and table synthesis. Across 100 re-splits, mean absolute error on held-out
total model cost was 14.8% for ten pilot runs and 10.7% for twenty. In the
primary split the ten-run ScholarQA pilot underestimated the 80 held-out runs by
$62.93. Two LitQA2 records had a zero cost field and no usage. Excluding them
changed the base error from −0.08% to +9.0% for that task.

On a separate QASPER input-text replay, estimating with the known number of
questions per paper reduced mean absolute total error across splits from 14.4%
to 6.9%. This measures one fixed retrieval stage. The historical dollar replay
measures other agents' model costs. Sciencebot still needs forecast and usage
records from its own complete objectives before selecting calibrated defaults.

The [prospective local validation](../experiments/cost-estimate-replay.md#prospective-local-validation)
saved a forecast before processing 121 held-out papers and measured indexing,
retrieval, request preparation, and report output. It underestimated assembled
request text by 11.4%. The approved live validation uses direct OpenAI with a
$0.05 cap. The public model rates and API metering fields were checked, and a
runner is ready to compare its pre-dispatch forecast with returned usage. Live
account rates, reported usage, and billing reconciliation remain pending.

An exploratory [keyword versus hybrid retrieval smoke test](../experiments/2026-12-10-retrieval-smoke.md)
ran locally over the same five papers. Both found the designated paper for all
five deliberately paper-specific queries in the top five; this is not a test
of evidence recall or citation correctness. An evaluation design is recorded
in [retrieval-evaluation-plan.md](../experiments/retrieval-evaluation-plan.md).
The follow-up [labeled-passage comparison](../experiments/2026-12-10-retrieval-evaluation.md)
found mixed rank changes and uncovered valid unmarked alternative passages;
its small, incompletely labeled corpus cannot decide whether embeddings improve
evidence quality or justify costs.

A [PDF-to-Markdown pilot](../experiments/2026-12-10-pdf-markdown.md) found
improved reading order on selected two-column pages but also misordered
headings and a split numeric table cell. Page-level retrieval checks are too
coarse to establish an evidence-retrieval improvement. Keep extraction and
retrieval quality as separate variables in future evaluations.

Conclusion of the five-paper pilot: prototype a replaceable local layout-aware extractor
with original PDF and provenance retained, using PyMuPDF 2.2 as a provisional
candidate, not a validated production choice. Use keyword retrieval as the
initial baseline and leave embeddings optional pending stronger evidence. The
pilot does not justify a numeric quality or cost advantage. For broader
extraction testing, [olmOCR-bench](https://github.com/allenai/olmocr/tree/main/olmocr/bench)
provides machine-checkable reading-order, table and math tests; suitability and
licensing for this project still need review. See decisions.md for the chosen
prototype boundaries and remaining release checks.

### Independently annotated evidence retrieval

On 2026-12-11 UTC, the project compared local BM25 with BM25 plus BGE-small
on two published development sets. QASPER tests locating paragraphs within
a known NLP paper. SciFact tests locating supporting and contradicting
sentences across a collection of scientific abstracts. Search scope, source
units, inclusion rules and the comparison were fixed before inspecting
rankings for each dataset. The [benchmark report](../experiments/evidence-retrieval-benchmarks.md)
records the task-specific scores, resource measurements, examples of relevant
unmarked evidence, data sources, limitations and reproduction commands.

### Citations checked against original PDFs

The [PDF-to-citation experiment](../experiments/2026-12-11-pdf-citations.md)
reopened hash-verified originals and checked the retrieved regions visually.
All six initial questions reached the reference page within five results.
Three returned enough evidence in the region itself. Adding a nearby visual
object recovered the missing table, formula and plot. In a follow-up pair,
both questions retrieved the same panel of a two-panel figure, so one claim
still required manual selection.

The subsequent [caption-to-panel test](../experiments/2026-12-11-caption-panels.md)
used five previously untested PDFs. Both methods found all five numbered
captions. Nearest-picture selection isolated 0/10 requested panels. Using
printed labels and layout isolated 4/10, with two clipped crops and four
unresolved queries. A missing-panel control exposed an axis variable mistaken
for a label. One clipped legend passed the area threshold and failed visual
review. These results informed the decision to defer
[automatic panel citations](decisions.md#using-retrieved-evidence) to a future version.

## Publication study release examples

### Anthropic discovery

Anthropic's [research index](https://www.anthropic.com/research) is the first
discovery source for Anthropic. It lists dated entries and offers a “See more”
control. A spot check on December 11, 2026 found several full-text routes.

- [Can coding agents accelerate social science?](https://www.anthropic.com/research/social-science-rct)
  links to an [Anthropic-hosted working-paper PDF](https://www.anthropic.com/research/working-papers/2026-03/coding-agents-in-the-social-sciences.pdf).
- [Alignment faking in large language models](https://www.anthropic.com/research/alignment-faking)
  links to an [arXiv preprint](https://arxiv.org/abs/2412.14093). The release
  page records when Anthropic updated its links to point to arXiv.
- [A Mathematical Framework for Transformer Circuits](https://www.anthropic.com/research/a-mathematical-framework-for-transformer-circuits)
  links to the [full paper in HTML](https://transformer-circuits.pub/2021/framework/index.html).

### OpenAI discovery

OpenAI's [publication index](https://openai.com/research/index/publication/) is
the starting point for OpenAI. On December 11, 2026, the index displayed dated
entries with several category labels and a “Load more” control. The [LifeVal
release](https://openai.com/index/lifeval/) appeared in the index and linked
to the [full preprint on arXiv](https://arxiv.org/abs/2611.06687).

### Google and Meta discovery sources

The study [expanded to Google and Meta](decisions.md#companies-and-attribution)
on 2026-12-11. That day, unauthenticated HTTP requests to each listing in the
[discovery protocol](decisions.md#discovery-sources-and-stopping-rules) returned
HTTP 200. The former DeepMind blog URL (`deepmind.google/discover/blog/`) now
redirects to `deepmind.google/blog/`. These checks confirmed only that each
page responded. They did not examine page contents, pagination, or how far
back the listings reach.

The public GitHub API reported the following for the organizations:

| Organization | Verified | Public repositories | Linked site |
| --- | --- | --- | --- |
| `google` | yes | 2,964 | opensource.google |
| `google-research` | no | 377 | research.google |
| `google-deepmind` | no | 472 | deepmind.com |
| `deepmind` | no | 0 | github.com/google-deepmind |
| `facebookresearch` | yes | 1,498 | opensource.fb.com |
| `meta-llama` | no | 12 | llama.meta.com |

The `deepmind` organization has no public repositories and points to
`google-deepmind`. The `google` organization mostly holds software unrelated
to research. The operator chose central publication repositories over GitHub
enumeration for Google and Meta.

A follow-up check of the central listings on 2026-12-11 fetched them with
`curl`. It did not use the application transport.

- **Google Research publications.** The page reported "1 - 15 of 11912
  publications". Its year filter listed 1,028 entries for 2021, 886 for 2022,
  829 for 2023, 713 for 2024, 671 for 2025, 698 for 2026, and 11 already for
  2027. The first page included a privacy paper and a robotics survey as well
  as ML papers. Entries showed venues such as "Proceedings on Privacy
  Enhancing Technologies (2027)", "(to appear)", and "Under review with …".
  Several entries had only a year, with no venue.
- **Google DeepMind publications.** Server-rendered pages under
  `/research/publications/page/N/` hold 30 dated entries each. Page 10 held
  two entries dated 1 August 2023, and page 11 was empty. Page 2 jumped from
  15 February 2026 to 26 April 2025, which suggests a curated selection rather
  than a complete record. Entries mixed research papers with essays such as
  "Economic Policy for AGI" and "Visual General Intelligence: A White Paper".
- **Meta AI research publications.** Both a minimal and a browser-like
  `User-Agent` received a 1.5 KB "Error" page. The listing was not examined.

The operator then chose three sources per company, and each was fetched with
a browser-like `User-Agent`:

- `https://ai.google/research/` returned HTTP 200. It is a showcase page
  linking to `blog.google` and `deepmind.google/blog` posts, with no dated
  publication list.
- `https://research.meta.ai/` returned HTTP 200. It showed dated Meta
  Superintelligence Labs posts from October 2 to December 11, 2026, such as
  "PSIVal: Measuring Personal Superintelligence Over Long Horizons". Its
  "Publications" link points to
  `https://ai.meta.com/results/?content_types[0]=publication`.
  `research.meta.ai/publications` returned 404.
- Three URLs returned an HTTP 400 page titled "Error":
  `https://research.facebook.com/publications/research-area/facebook-ai-research/?s`,
  `https://ai.meta.com/global_search/`, and the `ai.meta.com/results`
  publications URL. They need checking in a browser.

The operator confirmed that the three Meta URLs work in a browser. Repeating
the requests with Chrome 131's full navigation headers (`Accept`,
`Accept-Language`, `Sec-Fetch-*`, `sec-ch-ua*`, `Upgrade-Insecure-Requests`),
a cookie jar, and HTTP/2 returned HTTP 200 for all three. The block is
therefore header-based. The shared transport's browser-resembling profiles
should handle it, and no JavaScript rendering was needed.

- `ai.meta.com/results/?content_types[0]=publication` is server-paginated
  (`?page=N`) at 12 entries per page. The first page began at November 12,
  2026. Page 100 spanned August 6, 2017 to November 30, 2018, and page 200 had
  no entries. Dates within page 100 were not in descending order.
- `ai.meta.com/global_search/` reported "2915 results", mixing publications
  and blog posts, and paginates with `?page=N`.
- The `research.facebook.com` FAIR research-area page has year filters from
  2015 to 2026 and paginates under `/page/N/`. The newest dates on its first
  page were from August 2023.

These counts come from one fetch of each page. The check did not establish
whether the Google Research database includes DeepMind papers, how its year
is assigned, or whether earlier DeepMind and Google Brain listings survive in
archives.

### Google pre-merger coverage

On 2026-12-11, known papers were searched for in the Google Research
publications database. The site's search parameter is `search`, not `q`
(the `q` parameter was ignored); this was found in
`/gr/static/js/googleresearch.js`. A nonsense control query returned 0
results.

- **DeepMind, 0 of 8 found:** *Training Compute-Optimal Large Language
  Models*, *Highly accurate protein structure prediction with AlphaFold*,
  *Competition-level code generation with AlphaCode*, *A Generalist Agent*,
  *Scaling Language Models: Methods, Analysis & Insights from Training
  Gopher*, *Improving language models by retrieving from trillions of
  tokens*, *Flamingo*, and *Discovering faster matrix multiplication
  algorithms with reinforcement learning*. Shorter queries ("AlphaFold",
  "Gopher", "Flamingo") also returned 0. The query "DeepMind" matched only
  one ophthalmology paper. *Gemini: A Family of Highly Capable Multimodal
  Models*, from the merged Google DeepMind, was also absent.
- **Google Brain, 5 of 7 found:** PaLM, FLAN ("ICLR (2022)"), *Emergent
  Abilities of Large Language Models* ("TMLR (2022)"), LaMDA, and
  Self-Consistency were present. The chain-of-thought prompting paper and
  Imagen were absent, including under shorter queries.

The Wayback Machine CDX index showed monthly HTTP 200 snapshots for these
legacy listings: `deepmind.com/research` (39 months, 2020-02 to 2023-09),
`www.deepmind.com/research/publications` (17 months, 2022-04 to 2023-09),
`deepmind.com/blog` (44 months, 2020-01 to 2023-10),
`research.google/teams/brain/` (45 months, 2020-01 to 2023-09),
`ai.googleblog.com` (44 months, 2020-01 to 2023-08), `ai.facebook.com/research/`
(36 months, 2020-03 to 2023-07), and `ai.facebook.com/blog/` (38 months,
2020-02 to 2023-07). `ai.facebook.com/research/publications/` itself had no
snapshots, but per-paper pages under that prefix are archived.
`research.google/teams/brain/pubs/` had none.

The October 2022 snapshot of `www.deepmind.com/research/publications` held
per-paper links (`/publications/<slug>`), tag and venue filters, and Webflow
pagination (`?a9786241_page=2`). The June 2021 `deepmind.com/research` and
June 2022 Brain team snapshots showed no dated entries in their static HTML.
Their entries may have been rendered by JavaScript, so their usefulness as
listings is unverified. After about 25 requests in quick succession,
`web.archive.org` refused connections, so archive extraction needs
throttling and backoff. Not yet checked: how many listing pages were
archived, and whether the 2021 DeepMind listing can be recovered.

### Other release and version examples

- The July 22, 2025 Anthropic release of *Subliminal Learning* links to the
  preprint. *Nature* published a revised article with a different title and
  an expanded author list on April 15, 2026. Both texts describe the numeric
  sequence experiment on animal preferences and the separate MNIST classifier
  experiment. The journal adds experiments to the MNIST analysis and includes
  an article-level peer-review statement. This spot check exercises the content
  match and peer-review rules. [Anthropic release](https://alignment.anthropic.com/2025/subliminal-learning/) ·
  [arXiv v1](https://arxiv.org/html/2507.14805v1) ·
  [Nature article](https://www.nature.com/articles/s41586-026-10319-8.pdf) ·
  [Peer-review statement](https://www.nature.com/articles/s41586-026-10319-8.pdf#page=16)
- OpenAI released the *GPT-4 Technical Report*. arXiv lists six dated versions
  from March 2023 through March 2024, with links to the earlier versions.
  These are candidates for one work record with separate version records.
  [OpenAI release page](https://openai.com/index/gpt-4-research/) ·
  [OpenAI-hosted report](https://cdn.openai.com/papers/gpt-4.pdf) ·
  [arXiv submission history](https://arxiv.org/abs/2303.08774#submission-history)
- On August 27, 2025, the companies released separate reports on their
  coordinated evaluation of one another's models. The reports describe
  different evaluations carried out by the two teams.
  [OpenAI report](https://openai.com/index/openai-anthropic-safety-evaluation/) ·
  [Anthropic report](https://alignment.anthropic.com/2025/openai-findings/)
- On December 5, 2026, OpenAI posted a statement attributed to both companies
  about recent cryptography findings. The statement reports independent
  discoveries and says the companies withheld the research methods. It falls
  outside the study's white-paper or academic-paper scope.
  [Joint statement](https://openai.com/index/joint-statement-recent-advances-cryptography/)

This targeted check did not establish that both companies released the same
eligible paper. The study's discovery phase is still pending.

## Jobs after client disconnect

Closing a terminal or browser, logging out of the worker host, and losing the
worker host are separate cases. The deployment choice sets which cases the
first version can cover.

| Worker location | Behavior after disconnect |
| --- | --- |
| Inside the client process | Checkpoints allow resumption when the client starts again. |
| Separate worker on the same host | Jobs can continue after the client closes while the host and worker stay up. Running through account logout depends on how the worker service is managed. |
| Worker on an always-on host | Jobs can continue when the client machine is asleep or offline. The worker host needs its own network access, credentials, and persistent data. |

The agreed v1 guarantee is continuation after client exit and resumption after
worker restart. Validate it with the local worker and SQLite queue.
[V1 job lifecycle](decisions.md#v1-job-lifecycle)

- Close the client during a running job and reconnect by objective ID. Check
  that the worker advanced and that progress, spend, and results are available.
- Restart the worker during a discovery checkpoint. Verify that it resumes from
  the last committed cursor and processes each page's records once.
- Interrupt a request after dispatch and before the result is saved. Verify
  that the worker recovers the original attempt and its reservation before
  considering a replacement. Check settlement and replay of billing evidence.
- Restart while a step waits for operator approval or the operator has paused
  the job. Verify that the wait or pause is preserved and that explicit approval
  or resumption advances the work.

Continuing through account logout is a deployment follow-up. For example,
systemd user lingering can keep a user service manager around after logout.
[systemd loginctl reference](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html)

A disposable local check on December 11, 2026 used the SQLite checkpoint
prototype and a Python subprocess in a separate session. The worker saved
page one while the launcher was running, then saved page two after the
launcher exited. This check covers client process exit. The end-to-end worker
restart tests above remain pending.
[Python subprocess documentation](https://docs.python.org/3/library/subprocess.html#subprocess.Popen)

### SQLite locking observations

The local Python runtime reported SQLite 3.46.1. The budget prototype used
rollback journaling (`journal_mode=delete`) with a 5,000 ms busy timeout. A
separate two-connection check used a 250 ms timeout. Connection A began a read
transaction, then connection B used `BEGIN IMMEDIATE` and updated a row. A's
attempt to upgrade to a writer returned `SQLITE_BUSY` immediately. B's first
commit hit the busy timeout. Its second commit succeeded after A rolled back.
Use short read transactions for status polling and `BEGIN IMMEDIATE` for
read-then-write operations. The local test suite covers competing reservations
and checkpoint recovery. If evaluating WAL, first verify that the runtime
includes the WAL-reset fix. [Budget prototype](../experiments/budget_recovery.py) ·
[SQLite busy-handler behavior](https://www.sqlite.org/c3ref/busy_handler.html) ·
[SQLite WAL-reset fix](https://www.sqlite.org/wal.html#the_wal_reset_bug)

## Shared transport verification

The repository audit found direct `http.client.HTTPSConnection` calls in the
standalone OpenAI and Vercel cost runners. The runs established facts about
forecasting, usage, and settlement. Shared transport routing, DNS behavior,
and fail-closed coverage still require implementation and testing. The
Sci-Hub library will receive its transport from the application.
[OpenAI runner](../experiments/cost_openai_validation.py) ·
[Vercel runner](../experiments/cost_vercel_validation.py) ·
[Sci-Hub library boundary](architecture.md#sci-hub-library-boundary)

Backend selection must account for destination DNS and environment proxy
bypasses. For example, libcurl distinguishes local SOCKS5 name resolution
from proxy-side name resolution, and `NO_PROXY` can bypass a configured proxy
unless the client sets an explicit override. HTTP redirect handling also needs
destination checks and credential scoping. [libcurl proxy modes](https://curl.se/libcurl/c/CURLOPT_PROXYTYPE.html) ·
[libcurl proxy bypass](https://curl.se/libcurl/c/CURLOPT_NOPROXY.html) ·
[HTTP redirect guidance](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4)

For the first acceptance run, record the observed source IP and destination DNS
path using controlled endpoints and a controlled proxy. Exercise search,
metadata, and retrieval paths, including the Sci-Hub adapter, through the same
transport. Repeat with a cross-origin redirect, a proxy bypass environment
setting, and a required proxy or VPN failure during a request and its retry.
Verify that the direct path sees no traffic and that the redirected origin
receives only credentials authorized for it. The backend is
[curl_cffi](decisions.md#shared-transport-backend); VPN routing is deferred. Authenticated services can still identify
the account. [Network privacy policy](decisions.md#network-privacy-and-performance) ·
[Account identification with routed traffic](https://support.torproject.org/tor-browser/security/using-tb-safely/)

### Transport acceptance tests

On 2026-12-11, `tests/transport/` exercised the
[transport](decisions.md#shared-transport-backend) against controlled local
endpoints: origin servers, a recording SOCKS5 proxy, a recording HTTP proxy,
and a self-signed HTTPS server. Names under the reserved `.test` domain
cannot be resolved locally, so a request to one succeeds only if the proxy
resolves it. All 39 tests passed. They verified that:
- the SOCKS5 proxy received destination names (`socks5h`), not addresses,
  and an HTTP proxy received names in its requests;
- environment `HTTP(S)_PROXY`/`ALL_PROXY` settings are ignored, and
  `NO_PROXY=*` does not bypass a configured proxy;
- an unreachable proxy, and a proxy that drops the connection after its
  handshake, fail with no direct connection and no retry;
- redirects stay on the proxy route, and redirects to `ftp:`, `file:`, or a
  private address are refused before anything is sent;
- credentials bound to one origin are not sent to another origin after a
  redirect, and callers cannot pass `Authorization` directly;
- a self-signed certificate is rejected before any request is sent;
- the redirect limit holds, and a 303 changes POST to GET;
- the deadline spans the redirect chain, and inactivity is distinguished
  from the deadline;
- the size limit holds with and without `Content-Length`;
- event records omit paths and query strings;
- the `chrome` profile sends Chrome navigation headers and the `api` profile
  does not.

A live check that day fetched the Meta AI publications listing directly.
The `api` profile received HTTP 200 with a 44 KB page that contained no
listings. The `chrome` profile received the full 278 KB listing.

**Not yet verified:**
- routing through a remote proxy under the operator's control, including the
  observed source IP;
- JA3/JA4 fingerprints, checked against an operator-controlled endpoint;
- HTTPS through an HTTP proxy (CONNECT) end to end;
- streaming large downloads to disk;
- the provisional 300-second deadline on slow links;
- VPN routing, which is deferred.

The experiment runners still use direct HTTPS and have not been moved to the
transport.

## Remaining research questions

- What source-specific terms, account entitlements, and endpoint-level quotas
  apply to the intended deployment, and how do live integrations behave?
- Which provider pricing and usage data can be obtained programmatically, and
  which costs require operator input? How should unknown or changing prices be
  represented in a projection?
- How accurately can small discovery samples predict literature size,
  full-text availability, processing work, and eventual model usage?
- Which document extraction methods preserve evidence locations, tables, and
  context adequately for the intended research tasks?
- Which transport implementations can provide coherent, testable TLS and HTTP
  profiles across the intended platforms and proxy configurations? How do DNS,
  redirects, and proxy failures affect the fail-closed guarantee?
- What local persistence and recovery approach best supports reliable job
  retries, budget accounting, and a future distributed deployment?

Record evidence, source URLs and access dates alongside future verified
findings. Keep hypotheses and unsuccessful experiments distinct from facts.
