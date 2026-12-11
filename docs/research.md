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
