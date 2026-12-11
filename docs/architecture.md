# Architecture

## Purpose and scope

Sciencebot is intended to provide a reusable agentic framework for scientific
literature research and a working research assistant built on that framework.
The assistant will identify, retrieve, process, and analyze papers, producing
findings that can be traced to their evidence. The initial deployment is
expected to run on an operator's computer; its interfaces should not preclude
later server or distributed deployments.

## Research lifecycle

The top-level unit is a **research objective**. It contains an approved research
question, plan, budget, jobs, outputs, and provenance. A workflow specifies job
dependencies and completion criteria.
Jobs represent units such as searching a source, retrieving a paper, extracting
text, or analyzing passages.

The intended lifecycle is interactive planning, discovery and identification,
full-text resolution and retrieval, extraction, evidence assessment, synthesis,
and citation checks. A paper may remain useful at the metadata or abstract
level when full text is unavailable; the assistant should identify that limit.
Preserve identifiers, source metadata, retrieval provenance, and links between
claims and supporting passages, including page references where available.

## Components

- **Planning and cost estimation:** gather the question and scope through
  operator dialogue, inspect configured services and limits, consult current
  pricing and other useful external information, and produce a reviewable plan
  with cost ranges, assumptions, exclusions, and a proposed spending cap.
  Model workload drivers explicitly and present low, base, and high scenarios.
  Offer a bounded pilot with an operator-adjustable number of papers, subject
  to an approved allowance. Preserve forecast snapshots, assumptions, scope
  changes, actual usage and costs, and outcomes to assess projection quality
  and support future calibration.
- **Discovery and identification:** use replaceable adapters for interfaces
  such as arXiv, Semantic Scholar, and PubMed/Entrez; normalize identifiers and
  deduplicate results while preserving source records and uncertainty. Use
  the operator's research objective to choose sources, build queries, and
  screen possible papers. Source selection is configurable, and the assistant
  can suggest sources for the operator to consider.
- **Resolution and retrieval:** separate full-text resolution from discovery.
  Intended sources include Unpaywall, Sci-Hub, and other configured sources.
  Record retrieval outcomes and provenance, including unsuccessful attempts.
  Set the connection timeout and per-attempt deadline in the research plan.
  The workflow tracks retries against the plan's limit. See the
  [full-text retrieval limits](decisions.md#full-text-retrieval-limits).
  A project-owned Sci-Hub library will use the shared browser-resembling
  transport, accept an explicit proxy policy, extract available paper metadata,
  and return structured outcomes to the workflow. It should not initiate
  network requests before its transport and routing policy are configured.
- **Document processing and analysis:** extract text and, where supported,
  figures, tables, and references. Preserve context and expose extraction
  uncertainty. Store documents and intermediate results outside model context;
  retrieve relevant passages for focused analysis. A persistent local passage
  index supports retrieval-augmented generation; retain source version and
  available section/page locations and allow expansion to surrounding context.
  A question about a named paper searches that version. A collection question
  searches the papers selected for the objective. Record the scope with the
  results so a search limited to one paper cannot imply a collection-wide finding.
  Keep generated analyses separate from the source index. A retrieval result
  identifies the exact indexed passage, the extraction version and any
  available page or section locator. Expand
  neighboring text or table headers when needed to interpret a passage and
  count the expanded text against the context budget.
  An initial local layout-aware PDF adapter should retain the original PDF,
  extraction version and configuration, page and finer provenance when
  available, and a structured representation alongside a Markdown view.
  Index context-aware passages; record extraction gaps and preserve the source
  for verification of tables, figures, equations and numerical claims.
  Before citing a finding, reopen its source location and check that the
  passage supports the claim as written, including its subject, conditions
  and direction. Preserve contrary findings with their own sources. If the
  retrieved material is insufficient, record the gap and the search scope.
- **Workflow and jobs:** persist dependencies, state, outputs, errors, attempts,
  and attributable costs in a durable local SQLite queue. Run the worker in a
  process separate from the client. Approved work continues after client exit
  while the worker runs, and the worker resumes active jobs from their last
  committed checkpoints when it restarts. See the
  [v1 job lifecycle](decisions.md#v1-job-lifecycle).
  Reserve funds before dispatch, retain attempt IDs across restarts, and apply
  each settlement once. The objective's setting controls whether a failed
  request with an unknown charge keeps its reservation. See the
  [budget and recovery rules](decisions.md#budget-and-recovery-rules).
- **Outbound networking:** route source adapters through a shared transport
  interface, with configurable direct or proxy routing, timeouts, rate limits,
  and reusable transport profiles. The interface should allow later backends.

## Sci-Hub library boundary

The library accepts a paper identifier, configured source and transport policy,
and a caller-selected output location. It returns available metadata, source
and document provenance, and a local artifact on success, or a structured error
with enough context for the caller to decide whether to retry, stop, or request
operator input. Metadata extracted from source pages is untrusted and must be
reconciled against discovery records; absent fields and uncertain matches remain
explicit. Never assume a returned document is the requested paper solely from
the retrieval URL.

Use the shared transport for all requests, redirects, and downloads, with
configurable connection and read/inactivity timeouts and an overall deadline.
When a proxy is required, failures must not trigger a direct fallback. Validate
identifiers and network destinations, including redirects, under the configured
policy. Automatic mirror discovery is not required; any future discovery must
respect the same transport and trust policy.

Treat remote filenames and metadata as untrusted. Confine output to the
caller-selected directory, avoid path traversal and unsafe overwrites, and
write downloads to a temporary file before validating and atomically publishing
the result where supported. Bound download size, verify that the response is a
plausible PDF, and clean up incomplete files. PDF validation alone does not
establish identity or safety. Preserve existing artifacts unless the caller
explicitly chooses a replacement policy.

Routine API calls, deduplication where rules are reliable, downloads, and
extraction should use deterministic software where practical. Model-assisted
roles can interpret questions, screen relevance, assess evidence, and
synthesize findings without requiring a continuously running agent for each
role. The coordinator manages workflow and budget.

## Progress and completion

Jobs may be pending, running, paused, succeeded, failed, skipped, cancelled, or
waiting for operator input. When the study needs an operator decision, save the
question and its evidence with the waiting step. Save the response with the
paper record so processing can resume from that decision. The approved plan
defines when planned searches, paper processing, synthesis, and citation checks
are complete.
Record a disposition for any selected paper whose processing cannot finish.
An objective can complete with documented limitations. Completion does not imply
exhaustive coverage or correctness. Report stage counts and dispositions rather
than rely on a single percentage when discovery can dynamically add work.
