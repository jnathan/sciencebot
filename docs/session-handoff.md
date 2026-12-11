# Session handoff

Updated 2026-12-11 UTC. The project is in the design stage on `design-0.1`.
The scripts under `experiments/` are research prototypes. The application
framework, transport, retrieval and citation verification components still
await implementation.

The operator selected the [first research objective](decisions.md#first-research-objective)
on 2026-12-11. Include any AI-related work resembling a white paper or an
academic paper that OpenAI or Anthropic made public from January 1, 2021
through the present day, inclusive (December 11, 2026 as of this update).
Company websites and company-owned public source-code repositories count as
release channels. Report the total eligible works and the proportion published
in journals whose peer-review process can be verified, including open-access
journals. Look for later journal articles reporting substantially the same
research, record the evidence linking versions, and count each work once across
release channels and versions. The study has not started.
The agreed direction and open design choices are in [decisions.md](decisions.md),
component boundaries in
[architecture.md](architecture.md), and source research and candidate reviews
in [research.md](research.md). The top-level unit is a **research objective**.
Python is the initial implementation language.

**Objective 4 is complete at the design stage.** The
[budget and recovery rules](decisions.md#budget-and-recovery-rules) cover
which charges count, the operator's choice to hold or release funds after a
failed request, paid replacements, checkpoints and resumption. The
[acceptance cases](research.md#budget-and-recovery-acceptance-cases) give
expected balances for both settings. The functional test remains on hold.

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
  available OpenAI API credits. Billing reconciliation and a forecast
  comparison on a complete metered Sciencebot objective remain open.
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
- Investigate transport implementations and test fail-closed proxy routing, DNS,
  redirects, timeouts, and observable TLS/HTTP fingerprints. Browser resemblance
  and a VPN or proxy do not guarantee anonymity.
- Design and eventually validate the project-owned Sci-Hub library, including
  current source behavior, metadata and identity checks, trusted destinations,
  safe file handling, structured errors, and shared transport integration.
- Define what evidence confirms company release through a third-party preprint
  server and resolves borderline matches between public papers and later
  journal articles. The [study workflow](decisions.md#first-research-objective)
  records the agreed signals for version matching and prompts the operator
  when the evidence leaves a case ambiguous.
- Decide whether initial jobs must continue after a user disconnects. A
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
were stored under `/tmp/sciencebot-*` and may disappear. Experiment reports
record versions, document hashes, methods and reproduction scripts. The direct
OpenAI validation attempted three model requests, all of which returned HTTP
429. Their billed amounts remain unverified. No project dependency was added.
Automated checks covered the experiment runs, Python syntax and Git whitespace.
Application testing and independent accuracy validation remain open.

Version-controlled project documents are the continuity record. Do not commit
or push without explicit authorization, and follow the identity requirements
in AGENTS.md when a commit is authorized.
