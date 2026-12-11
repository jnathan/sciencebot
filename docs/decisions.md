# Design decisions

These decisions capture the discussion to date; implementation choices marked
as proposals remain open to validation.

## Product and framework

- Use Python as the initial implementation language for Sciencebot. Revisit
  this choice if there is a strong reason to use another language.
- Build a working research assistant on a reusable framework, rather than a
  framework without an end-to-end application. Scientific-paper discovery,
  retrieval, processing, and analysis are in scope.
- Separate discovery from full-text retrieval and use replaceable source
  adapters. Preserve source provenance, evidence links, and limitations.
- Make source selection configurable, with an assistant-guided mode that can
  analyze the question and suggest sources. Approval behavior and defaults for
  that mode remain to be specified.
- Minimize token use by favoring deterministic operations where appropriate,
  using focused model calls, storing intermediate results outside model context,
  and reusing valid prior work. Cache reuse must account for dependencies such as
  the question, document version, model, and instructions.
- Include retrieval-augmented research in the first version: retain papers and
  searchable passages with provenance, retrieve relevant context, and link
  claims to source evidence. Start evaluation with local keyword retrieval and
  compare it with hybrid keyword and embedding retrieval; embedding model,
  index implementation, and inclusion as a default depend on evaluation.

## First-version document extraction

- Use a local, layout-aware PDF extraction adapter for the initial prototype.
  PyMuPDF 2.2's Markdown converter is the working prototype candidate because
  it improved the observed column-order problem, not because it has passed a
  representative accuracy evaluation. It has AGPL-3.0/commercial licensing;
  evaluate the intended distribution and dependencies before adopting it as a
  shipped dependency. Keep the adapter replaceable and evaluate alternatives.
- Preserve the original PDF and its version/hash as authoritative. Retain a
  structured representation with available page and location metadata and a
  human-readable Markdown view; do not treat Markdown as a faithful archive.
  Cache extraction by PDF content, converter version, configuration and model
  assets, and invalidate dependent indexes when those change.
- Use structure-aware passages and retain context and page provenance where
  available. Flag missing or uncertain extraction and do not infer that empty
  output means an empty paper. Treat tables, numeric values, equations, figures
  and uncertain reading order as requiring source verification; record failures
  or unsupported content rather than silently asserting fidelity.
- The first prototype can use local keyword retrieval as a baseline. Retain a
  replaceable interface for embeddings and hybrid retrieval, but do not claim
  they improve evidence retrieval until an independently labeled comparison
  supports it. The pilot did not measure citation correctness or recall.

## Using retrieved evidence

- Search the identified paper version when the question names a paper. For a
  question about the literature, search the objective's local collection and
  retain the set of papers searched. A finding about absence of evidence must
  state that scope.
- Retrieve passages with stable source locations. Give the reader access to
  the surrounding paragraph, section, table headers or caption when needed.
  Record the cited span separately from additional reading context. If a
  page or finer location is unavailable, use the locator actually verified.
- Automatic citations to individual figure panels are a future-version goal.
  For v1, cite the verified PDF page and figure number when available. Include
  a panel label only after checking the label and the evidence for the claim
  in the original figure. If the claim depends on a panel that cannot be
  verified, report the evidence gap.
- Check the source text against the proposed claim before citing it. Preserve
  the comparison group, units, direction and qualifications, and inspect the
  original PDF for uncertain extraction or visual and numerical evidence.
  For a cross-paper claim, check each contributing paper. Present supporting
  and conflicting findings with their own citations. When no adequate
  passage can be verified, report insufficient evidence in the searched
  material. A rank or similarity score alone cannot resolve that question.

## Interactive cost planning

- Before substantial research, the assistant should gather information from
  the operator and the environment, and consult current external information,
  to project task cost in dollars. Treat provider, access, account entitlements,
  and billing rates as distinct facts; do not infer a particular API price or
  entitlement solely from an account or subscription.
- Make planning interactive: present a projected range and workload, allow the
  operator to refine scope based on cost and coverage, and revise the estimate
  before the operator approves execution. Comparisons between alternative
  scopes should describe their research tradeoffs.
- Record the estimate as structured data: workload, assumptions, per-stage
  ranges, exclusions, pricing provenance and dates, and approved cap. Identify
  unknown prices and charges rather than assuming they are free.
- Use phases: the operator sets a provisional overall budget as a planning
  guideline and spending limit for planning. Planning informs the proposed
  scope and actual overall research budget, which the operator approves before
  execution. Planning expenditure counts toward that total; do not assume a
  fixed planning percentage or an established budget size. If the planning
  limit is insufficient, pause and preserve completed work for a possible
  operator-approved increase.
- During execution, track reported usage, update forecasts, reserve for calls,
  and pause when the approved cap is likely to be exceeded. Preserve completed
  steps and their results so the operator can increase the budget and resume
  from the last completed step. Exact checkpoint boundaries, recovery of
  interrupted steps, enforcement and treatment of unobservable charges require
  further design.
- Use a workload-based cost model with low, base, and high scenarios. Expose
  assumptions and make the workload drivers adjustable so projections can be
  refined. Scenarios set expectations; they are not calibrated probability
  intervals unless supported by evidence.
- Track projection quality by preserving forecasts, their assumptions and
  versions, actual costs and usage, and completion or interruption outcomes.
  Compare like with like and retain scope changes so future versions can use
  observations to improve projections. Automatic calibration is a future
  possibility, not a first-version requirement or an established accuracy claim.
- Offer a bounded pilot to inform estimates. Let the operator choose to examine
  more papers for a deeper pilot, with its cost and limits visible and accounted
  for in an approved allowance. Pilot size and selection affect what it can
  represent; a larger sample does not by itself guarantee accuracy.
- Enforce the approved budget separately from the forecast. Account for
  committed and uncertain costs and reserve for covered work before dispatch;
  pause when the next operation cannot be funded under the chosen policy.
  Specify coverage, behavior for unknown charges, and provider limitations
  rather than presenting an estimate as a spending guarantee.

## Workflow and completion

- Call the top-level research unit a **research objective**; the operator
  clarified that “research objection” was a mistake. Model objectives, jobs,
  and their workflow separately. Use
  persistent job state and explicit completion criteria, including recorded
  dispositions for unsuccessful or skipped work. Report completed work and
  limitations separately from claims of exhaustive coverage.
- Proposal: start with a local durable database and in-process worker, keeping
  the interface open to future queue backends and distributed workers. Design
  retry and recovery to avoid duplicate work and model charges where possible.

## Network privacy and performance

- Do not make local execution depend on direct networking. Provide a shared
  outbound interface that can support HTTP or SOCKS proxies and system VPNs,
  with configurable routing for discovery, retrieval, and model calls.
- Support a policy that requires the configured proxy and fails closed when it
  cannot be used. DNS, redirects, and applicable traffic must be considered and
  tested, not assumed to follow the desired route.
- Design reusable browser-resembling transport profiles, including relevant
  TLS and HTTP characteristics, independently of source adapters and workflow.
  Validate observed JA3/JA4 behavior against an endpoint under the operator's
  control; do not promise a fixed fingerprint or anonymity.
- Bound concurrency and request rates; use backoff and retry limits. Isolate
  cookies or sessions as appropriate, minimize sensitive logs, and provide a
  network preflight. Proxy routing and transport choices may affect latency.

## Sci-Hub library

- Build a project-owned library rather than adopt any of the Sci-Hub projects
  reviewed so far as a dependency. Reuse the framework's browser-resembling
  transport library and support explicitly configured proxy routing, including
  fail-closed operation when required.
- Extract available paper metadata for downstream processing and retain
  provenance and uncertainty. Provide structured, actionable errors to callers
  rather than swallowing failures or treating all failures as a missing paper.
- Support connection and read/inactivity timeouts and an overall deadline so
  stalled operations can terminate. Apply bounded retries through the workflow.
- Handle output paths and untrusted remote filenames carefully, prevent
  accidental overwrites, validate downloaded artifacts, and avoid leaving
  partial files as completed downloads. The library API remains open.

## Open decisions

- Determine the initial research task and the desired human approval points.
- Determine whether the first cost model includes attributable storage and
  compute as well as API charges, and how it handles unreported usage.
- Decide whether the initial deployment must continue server-side after the
  operator disconnects, and validate the proposed local job architecture.
- Specify source-specific access, routing, session retention, and retry policies.
