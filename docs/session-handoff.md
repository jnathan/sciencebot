# Session handoff

Updated 2026-12-11 UTC. The project is in the design stage. The current branch
is `design-0.1`. At the start of the evidence retrieval comparison, its HEAD
and locally recorded upstream were at `a9c24b4`. The scripts under
`experiments/` are research prototypes. The application framework, transport,
retrieval and citation verification components still await implementation.

The operator wants to continue discussing the open research questions before
choosing the assistant's first research task. The agreed direction and open
design choices are in [decisions.md](decisions.md), component boundaries in
[architecture.md](architecture.md), and source research and candidate reviews
in [research.md](research.md). The top-level unit is a **research objective**.
Python is the initial implementation language.

## Outstanding work

- Continue the open research questions in [research.md](research.md), including
  provider pricing and usage data, workload estimation, document extraction,
  browser-resembling transport and proxy behavior, and job persistence. Discuss
  priorities and tradeoffs with the operator rather than assume the first task.
- The operator selected provider pricing and cost planning for discussion.
  Preliminary provider findings and an unapproved accounting proposal are in
  research.md. The operator sets a provisional overall budget as a guideline
  and spending limit for planning; planning costs count toward the eventual
  approved overall budget. Work must be resumable if a budget proves too small.
  Resolve unknown prices and shared infrastructure; no pricing code or live
  account tests exist.
- Preserve completed steps and results when work pauses for budget reasons, and
  allow resumption after an approved budget increase. Checkpoint boundaries,
  interrupted operations and durable job persistence still need design.
- Bai et al.'s error bars describe coding-run variability, not transferable
  prediction intervals or a defensible universal safety multiplier. The operator
  selected a workload model with three scenarios, tracking projection accuracy
  for potential future calibration, an adjustable pilot, and budget enforcement
  independent of forecasts. Detailed estimator mechanics and pilot defaults in
  research.md remain proposals and are not calibrated.
- A five-paper, no-model-call PDF token baseline and its reproduction script
  are in experiments/. It is a narrow convenience sample, not calibration of
  complete research objectives. Follow up with a representative pre-registered
  comparison and assess extraction quality; model trials need an approved
  allowance and configured access.
- The first-version RAG design uses a persistent local passage index with
  source provenance. An independently labeled [retrieval comparison](../experiments/evidence-retrieval-benchmarks.md)
  now covers within-paper questions and collection-wide claims. Use its
  results and the retrieval section of decisions.md to resume. Application
  validation still needs citation checks on the intended corpus and
  multi-paper synthesis.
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
- Define cost-planning behavior for unknown or unreported usage, planning costs,
  attributable infrastructure charges, budget enforcement, and operator review.
- Specify source selection defaults and approval behavior, source-specific
  access policies, and how source and pricing information will be refreshed.
- Investigate transport implementations and test fail-closed proxy routing, DNS,
  redirects, timeouts, and observable TLS/HTTP fingerprints. Browser resemblance
  and a VPN or proxy do not guarantee anonymity.
- Design and eventually validate the project-owned Sci-Hub library, including
  current source behavior, metadata and identity checks, trusted destinations,
  safe file handling, structured errors, and shared transport integration.
- Decide the initial research task, human approval points, and whether initial
  jobs must continue after a user disconnects. A
  durable local database and in-process worker are a proposal, not a final
  implementation decision.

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
were stored under `/tmp/sciencebot-*` and may disappear; experiment reports
record versions, document hashes, methods and reproduction scripts. No paid
model calls were made. No project dependency was added. Automated checks included
the experiment runs, Python syntax checks and `git diff --check`; these are not
an application test suite or independent accuracy validation.

Version-controlled project documents are the continuity record. Do not commit
or push without explicit authorization, and follow the identity requirements
in AGENTS.md when a commit is authorized.
