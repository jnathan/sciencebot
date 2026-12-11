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

## First research objective

On 2026-12-11, the operator chose to **measure the proportion of AI-related
papers made public by OpenAI or Anthropic that have been published in
peer-reviewed journals**. The public-release window runs from **January 1, 2021
through the present day**, inclusive. As of this protocol update, the cutoff
is December 11, 2026. Record the cutoff date with the reported rate.

Include any AI-related document either organization made publicly available
that resembles a white paper or an academic paper. Academic-style features
include LaTeX-style formatting, figures, formulas, and citations. Assess the
document as a whole, including technical reports, preprints, and web publications
that read like either kind of paper. Every eligible paper belongs in the
denominator.

A paper available directly from a company website or a company-owned public
source-code repository counts as a release by that company. For a paper on a
third-party preprint server, record any evidence that the company made it public
and flag unclear cases for review. Record the release URL and date.

Count a work as peer reviewed only when it appears in a journal whose peer-review
process for that type of article can be confirmed. Open-access journals qualify
under the same rule. Save the journal article's URL or DOI and the evidence for
the journal's review process, such as its editorial policy or a published
review history. Mark the publication status unresolved when the review process
cannot be confirmed.

1. **Count public papers and measure peer-reviewed publication.** For each
   organization, count distinct eligible works in the release window. Report
   how many have a verified peer-reviewed journal article by the cutoff, both as
   a count and as a proportion of all eligible works. Report unresolved
   publication statuses alongside the rate.
2. **Trace publicly released papers to later peer-reviewed journal articles.**
   If the same paper appears in several places, retain each release source
   under one work.
   Look for later journal articles that report substantially the same research
   after revision, even when titles, author lists or results have changed.
   Record the journal version, its publication date, the evidence of peer
   review, and what was retained or changed from the earlier public version.
   A direct version link can support a match. Use title similarity, author
   overlap, the relative order of shared authors, and references to identify
   candidates. Compare the abstracts first, then check the full text when
   needed to establish whether the central contribution and distinctive
   methods, experiments or findings carry over. A journal article that
   preserves the original study and adds an experiment can count as a revised
   version. A follow-up that uses the earlier method to answer a new question
   leaves the original work's peer-reviewed count unchanged.
3. **Ask the operator to resolve ambiguous cases.** Apply this step whenever
   the available evidence leaves eligibility, journal peer review, or a
   version match unclear. Show the operator the paper, the relevant source
   links, and the specific question to resolve. Allow the operator to provide
   evidence, record a decision, or leave the case unresolved. Save the question
   and response with the paper record and resume the affected step from that
   record. Independent papers can continue while a case awaits input.

Report unresolved eligibility cases separately from the confirmed eligible
works. Keep confirmed eligible works with unresolved publication status in the
denominator.

Report the number of distinct public papers with a confirmed revised journal
version and the number with an uncertain match. A newly confirmed version adds one work to
the peer-reviewed count if that work was previously unresolved. A work
already counted as peer reviewed can also appear in the second step.
Count each work once in the overall rate and keep the original denominator.

The protocol still needs a threshold for confirming company release through a
third-party preprint server and for confirming a revised journal version in a
borderline case.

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

- Count all incremental charges the research objective causes against its cap.
  This includes planning, paid lookups, model and tool calls, retries, and
  metered compute or storage attributable to the objective. Report shared
  subscriptions and fixed infrastructure separately.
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
- During execution, track reported usage and update forecasts. If the approved
  scope is likely to exceed the cap, pause for operator review and show the
  projected shortfall. Check the available balance before each dispatch.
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

## Budget and recovery rules

**Available budget** = approved limit for the current phase − settled charges
− active reservations − funds still held for uncertain charges. The execution
limit includes planning spend. Carry existing charges and reservations forward
when the operator changes the limit.

Before starting billable work, save its objective, step, attempt ID and maximum
charge. Check the available balance and reserve that amount in one transaction
so concurrent workers cannot spend the same funds. A verified price and a bound
on quantity are required, including for metered compute and storage. If a bound
is missing or exceeds the available funds, leave that step pending. Report the
missing price or funding shortfall. Independent funded steps in an active
objective may proceed.

**If a request fails and its charge is unknown, what happens to the funds reserved for it?**

- **Keep the funds reserved until the charge is known** (default). A confirmed
  zero charge releases the entire reservation. A confirmed charge uses the
  amount billed and releases any remainder.
- **Make the funds available to spend again immediately**. Release the
  reservation and show the possible charge separately. A later bill still
  counts in full and can take the objective over budget.

Save the selected option with each attempt. A timeout, cancellation or
interrupted worker leaves billing uncertain if the request may have reached
the provider. If a result was saved but usage is missing, reuse the result
and keep its reservation pending reconciliation. In either case, match billing
evidence to the attempt and settle it once, releasing any remaining hold in
the same transaction. Use the attributable billed amount or the cost of
verified usage at the applicable rate. If a later invoice corrects the
amount, post only the difference once. Keep unmatched records visible for review.
Elapsed time alone does not establish a zero charge. Record an overrun in
full, show the shortfall and pause new billable work while the balance is negative.

**When may Sciencebot retry?** If the provider confirms the request never
ran and incurred no charge, release the reservation and retry within the
approved plan. If it may have run, try to recover the original result by
request ID. Replay the same attempt only while the provider guarantees that
the same key will produce no duplicate execution or charge.

If recovery fails, a separately billable replacement needs its own attempt ID
and reservation. It may run automatically only if the approved plan explicitly
allows that retry, its retry allowance has room, and the available balance
covers the maximum charge. Otherwise leave the lookup pending and show the
operator the possible original charge and replacement cost. The operator can
authorize a funded replacement or skip the lookup. Releasing reserved funds
does not itself authorize a retry.

For the publication-rate study, checkpoint each completed discovery page or
paper lookup. Save the result, provenance and completion marker together.
Advance the discovery cursor in the same transaction as the records it covers.
After a restart or an approved budget increase, reuse completed steps and
recover interrupted attempts before dispatching more work for the same step.
Keep a paper's publication status unresolved until there is evidence for it.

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

- Decide whether the initial deployment must continue server-side after the
  operator disconnects, and validate the proposed local job architecture.
- Specify source-specific access, routing, session retention, and retry policies.
