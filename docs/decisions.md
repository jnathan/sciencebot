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
- Use the operator's research objective to choose discovery sources, formulate
  queries, and screen papers for possible inclusion. Record the scope and
  inclusion criteria in the research plan. Make source selection configurable,
  with an assistant-guided mode that can suggest sources. Approval behavior
  and defaults for that mode remain to be specified.
- Minimize token use by favoring deterministic operations where appropriate,
  using focused model calls, storing intermediate results outside model context,
  and reusing valid prior work. Cache reuse must account for dependencies such as
  the question, document version, model, and instructions.
- Include retrieval-augmented research in the first version: retain papers and
  searchable passages with provenance, retrieve relevant context, and link
  claims to source evidence. Start evaluation with local keyword retrieval and
  compare it with hybrid keyword and embedding retrieval; embedding model,
  index implementation, and inclusion as a default depend on evaluation.

## Development agents

On 2026-12-11 the operator configured the LLM agents that write and review
Sciencebot's software. They are development tools, not part of the
application. The application's network policy and the study's decision log do
not govern them. Git history and code review record their work. The operator
reviews generated code, and the agents review it adversarially.

| Role | Model | Provider | Access | Effort |
| --- | --- | --- | --- | --- |
| Primary | Claude Opus 5.5 (`claude-opus-5-5`) | Anthropic | Claude Code | not recorded |
| Independent | `ergo-1.0` | Amazon | Vercel AI Gateway (`vercel-ai-gateway/amazon/ergo-1.0:high`) | high |
| Adjudicator | `kimi-k3.1-pro` | Moonshot AI | Vercel AI Gateway (`vercel-ai-gateway/moonshotai/kimi-k3.1-pro:high`) | high |

Anthropic is a studied company, and Amazon is a major investor in Anthropic.
The study report should disclose which agents built the software. The earlier
configuration of `gpt-6.2-astra` through Codex was withdrawn on 2026-12-11.

## First research objective

### Hypothesis

On 2026-12-11, the operator stated the hypothesis under test:

> Major AI companies (Anthropic, OpenAI, Meta, Google) produce AI-related
> papers (read to exclude system cards, policy papers, and economic reports)
> and very few of them are subject to peer review. Fewer yet share enough data
> to be reproducible.

The study therefore measures two outcomes for each company:

1. **Peer review.** The proportion of eligible papers published in
   peer-reviewed journals or the general research tracks of peer-reviewed
   conferences. This **primary publication rate** tests the first part of the
   hypothesis. A separately reported **broader publication rate** also counts
   other peer-reviewed conference tracks to stress-test that result; see
   [qualifying and secondary venues](#venue-lookups-and-version-matching).
2. **Reproducibility.** The proportion of eligible papers whose
   [research artifacts are fully available](#artifact-availability). This
   tests the second part.

The operator set these predictions on 2026-12-11:

- **P1.** Each company's primary publication rate is **below 15%**.
- **P2.** Each company's full-artifact-availability rate is lower than its
  primary publication rate.

Evaluate each prediction per company and per [release-year cohort](#release-year-cohorts).
Unresolved works make each rate a range. The lower bound counts every
unresolved work as not published (or not available), and the upper bound
counts every one as published (or available). P1 is **supported** for a
cohort when the upper bound is below 15%. It is **contradicted** when the
lower bound is 15% or more. Otherwise it is **inconclusive**. Apply the same
logic to P2 by comparing the two ranges.

Recent cohorts have had less time for review. Only cohorts followed for at
least **24 months after the end of their release year** count toward the
verdict on P1 and P2. With a December 2026 cutoff, these are the **2021 to
2024 cohorts**. Report later cohorts descriptively. The operator decided this
on 2026-12-11.

The public-release window runs from **January 1, 2021 through the study
cutoff**, inclusive. Fix the end date at the start of the study and record it
with the reported rates. The cutoff would be December 11, 2026 if the study
started on the date of this protocol update.

### Companies and attribution

The study covers four companies. Each includes its research divisions,
including names used during the release window:

- **Anthropic.**
- **OpenAI.**
- **Google**, including Google Research, Google DeepMind, and the former
  DeepMind and Google Brain.
- **Meta**, including FAIR, Meta AI, and Facebook AI.

Attribute a release to a company when the paper appears on its official
website or in a public Git repository clearly associated with the company.
An official release page that presents the work as company research and links
to the full paper establishes the release channel, including when the linked
copy is hosted elsewhere. Treat references in other work as discovery leads.
Record the release URL and date, plus evidence of the repository's corporate
association when needed. Use the earliest qualifying release date for each
company. If the available date evidence straddles a study boundary, leave
eligibility unresolved. Use third-party preprint records to help trace versions.
Attribute a work to more than one company only when there is a qualifying
release of the same work for each company.

### Eligibility

Include AI-related research papers that a covered company made publicly
available: documents that present research methods together with experiments,
analysis, or theoretical results. Academic-style features include LaTeX-style
formatting, figures, formulas, and citations. Assess the document as a whole,
including preprints, research technical reports, and web publications that
read like research papers. Every eligible paper belongs in the denominator.

Exclude **system cards and model cards, policy papers, and economic reports**,
following the hypothesis. Treat technical reports that accompany a model or
product launch, such as the GPT-4 Technical Report, as system cards and
exclude them. The operator decided this on 2026-12-11. Record each excluded
candidate with its release URL and the reason for exclusion, so the
exclusions can be audited. Send borderline cases to the operator.

### Artifact availability

Check whether artifacts are available. **Do not attempt to reproduce
results.** For each eligible work, assess every artifact that its main results
depend on:

- **Code**: training, inference, or analysis code.
- **Data**: datasets, or evaluation sets the authors created or modified.
- **Model**: trained weights, or access to the model the results depend on.

Rate each artifact as **available** (public, or obtainable through a
documented access process), **partial**, **not available**, or **not
applicable**. Record the link and access date for each available artifact. A
work has **full artifact availability** when every applicable artifact is
available. For the model, record whether the weights are downloadable or the
model can be reached only through an API. Report a stricter rate that
excludes API-only access, because hosted models can change or be withdrawn.

### Release-year cohorts

Peer review takes time, so recent releases have had less opportunity to be
published. Assign each eligible work to a **release-year cohort** by its
earliest qualifying release date for that company. Report every rate per
company and per cohort, with the follow-up time from the end of each cohort
to the cutoff. Compare companies within the same cohort, not across cohorts.
For each verified publication, record the interval between the company release
and the qualifying date, and report the distribution of these intervals by
cohort. A rate pooled over all years may accompany the cohort rates but must
not replace them.

### Discovery sources and stopping rules

Start discovery for each company at its primary listing:

| Company | Primary listing |
| --- | --- |
| Anthropic | [Research index](https://www.anthropic.com/research) |
| OpenAI | [Publication index](https://openai.com/research/index/publication/) |
| Google | [Google Research publications](https://research.google/pubs/), [Google DeepMind publications](https://deepmind.google/research/publications/), and [Google AI research](https://ai.google/research/) |
| Meta | [Facebook AI Research publications](https://research.facebook.com/publications/research-area/facebook-ai-research/?s), [Meta AI search](https://ai.meta.com/global_search/), and [Meta AI research](https://research.meta.ai/) |

Open each candidate's release page and follow links to the underlying paper
when present. Record the official release URL and the full-text URL separately.
If an entry has no separate paper link, assess the page itself under the same
eligibility criteria for paper-style web publications. Record every source
that surfaced each work.

1. **Cover the official listings.** Also screen these listings:
   - Anthropic: [newsroom](https://www.anthropic.com/news),
     [Alignment Science archive](https://alignment.anthropic.com/), and
     [Transformer Circuits archive](https://transformer-circuits.pub/).
   - OpenAI: [unfiltered research index](https://openai.com/research/index/)
     and [newsroom](https://openai.com/news/).
   - Google: [Google Research blog](https://research.google/blog/) and
     [Google DeepMind blog](https://deepmind.google/blog/).
   - Meta: [Meta AI blog](https://ai.meta.com/blog/).

   Follow official links to paper repositories and linked research archives.
   Follow pagination or “Load more” through the available items in the study
   window. Stop at the lower date bound only when the listing shows a reliable
   descending date order and the page being screened has crossed that bound.
   Otherwise continue to the end of the listing. Inspect pinned items
   separately.
2. **Cover official Git releases.** Enumerate the public repositories,
   including archived repositories, in the verified
   [anthropics](https://github.com/anthropics) and
   [openai](https://github.com/openai) GitHub organizations. For Google and
   Meta, do not enumerate GitHub organizations; their central publication
   repositories are the primary sources. Follow repository links from their
   release pages instead. Check each README
   and releases page, and look for names or paths containing `paper` or
   `report` in the default-branch file tree. Open candidate artifacts and links.
   Include other repositories linked as company repositories by official pages.
   Use release tags and public file history to date or recover candidates.
   Stop after the repository list and candidate-bearing release pages are
   exhausted, using the same date rule for dated listings.
3. **Check for gaps in the listings.** For each calendar year in scope, use
   the same web search engine to search each company domain (`anthropic.com`,
   `openai.com`, `research.google`, `deepmind.google`, `ai.google`,
   `ai.meta.com`, `research.facebook.com`, and `research.meta.ai`) with
   `"read the paper" OR "technical report" OR "working paper"`, and run a
   separate `filetype:pdf` query. Limit the searches to the year under review
   and screen up to the first 20 distinct results per query. Use dates found
   in release records to make eligibility decisions. Record source, query
   and filters, access date, coverage, and any failures or result limits.
   Pause or resume from the last completed listing page. Report any source or
   date range that remains unsearched or inaccessible as a coverage gap.

**Google and Meta sources.** The operator chose the three Google and three
Meta sources in the table on 2026-12-11. Screen every AI-related entry in
each source. Deduplicate entries within a company using the
[version-matching rules](#venue-lookups-and-version-matching), and record
every source that listed each work. A check that day found the following; see
[research notes](research.md#google-and-meta-discovery-sources).

- **Google Research publications** is a database of 11,912 entries covering
  every Google research area, not only AI. Its year filter shows 4,825
  entries for 2021 through 2026. Entries are dated by venue or publication
  year, not release date, so take each work's release date from its release
  record or earliest preprint. The database includes items marked "to appear"
  and "under review". It **does not cover DeepMind**, and it covers Google
  Brain only in part. A known-paper check on 2026-12-11 found none of eight
  2021 to 2022 DeepMind papers and five of seven Google Brain papers; see
  [research notes](research.md#google-pre-merger-coverage).
- **Google DeepMind publications** is a curated listing of about 270 entries.
  It reaches back only to August 2023.
- **Google AI research** is a showcase page that links to Google and DeepMind
  blog posts, not a dated publication list.
- **Meta AI research** (`research.meta.ai`) lists dated posts from October
  2026 onward. Its "Publications" link leads to
  `ai.meta.com/results/?content_types[0]=publication`.
- The **Facebook AI Research publications**, **Meta AI search**, and
  publications results pages return HTTP 400 to minimal clients. They return
  HTTP 200 to requests carrying Chrome's full navigation headers. The
  operator confirmed that all three work in a browser. The Meta AI
  publications results are server-paginated at 12 entries per page. Page 100
  was dated 2017 to 2018, so the listing reaches well before 2021. Dates
  within a page were not strictly descending, so screen this listing to its
  end. Meta AI search reported 2,915 results that mix publications and blog
  posts. The newest dated entries on the Facebook AI Research page were from
  August 2023.

**Listing bias.** A database that lists papers by their accepted venue
favors published work and would inflate a company's rate compared with the
OpenAI and Anthropic indexes, which mainly list company releases. Report rates
by discovery source as well as overall, and treat a difference between sources
as a possible sign of this bias.

### Venue lookups and version matching

A **qualifying venue** is a peer-reviewed journal or the general research
track of a peer-reviewed conference, and it must be
[independently indexed](#independent-indexing). The general research track
includes its long and short papers, whatever the presentation format (oral,
spotlight, or poster). Qualifying venues determine the primary publication rate.

A **secondary venue** is any other conference track that reviews full papers
and publishes accepted papers in the venue's official archival record, such as
the NeurIPS Datasets and Benchmarks track, ACL Findings, or an industry track.
Secondary venues must also be independently indexed. They count only toward
the broader publication rate, which also includes every primary-rate
publication.

<a id="independent-indexing"></a>A venue is **independently indexed** when a journal is listed in
[DOAJ](https://doaj.org/), Scopus, Web of Science, or MEDLINE, or when the
conference proceedings are indexed in [DBLP](https://dblp.org/) or the
[ACL Anthology](https://aclanthology.org/). This guards against predatory
venues. Send a venue that fails this check to the operator. The operator
adopted this requirement on 2026-12-11.

Neither rate counts workshop papers (with or without proceedings),
demonstrations, extended abstracts, tutorials, doctoral or student tracks, or
presentations without a reviewed paper. Record these appearances as context.
Ask the operator when a track's classification is unclear.

For each eligible work, inspect the company release, repository records, and
any preprint version history for links, venue references, and identifiers.
Look up DOI relations and search by title and first-author surname in
[Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/),
[Semantic Scholar](https://api.semanticscholar.org/api-docs/graph),
[DBLP](https://dblp.org/faq/How+to+use+the+dblp+search+API.html), and
[OpenReview](https://docs.openreview.net/) where the venue uses it. If either
the venue publication or later-revision outcome remains open, run web
searches for each known title with the first-author surname, then for a
distinctive term from the work with an author surname and `journal` or
`conference`. Use the
company name when individual authors are unavailable. Inspect up to 20
distinct results per ranked query and follow direct version links and candidate
DOIs found in the inspected records. Stop when the evidence verifies both the
venue publication and a later revised version, or when the planned lookups
and review of plausible candidates are complete. Log attempted queries and any
access or coverage gaps by work.

- **Explicit version link.** Accept a publisher or preprint record, DOI
  registry relation such as `is-preprint-of`, or an author statement in either
  text that explicitly identifies one version as a version of the other. Verify
  that the link identifies the candidate work and that the contents agree on
  the central contribution. Resolve contradictory evidence before counting it.
- **Content match.** In the absence of an explicit link, verify that the
  central contribution carries over and record at least two distinct,
  independently identifiable details from the texts, such as a distinctive
  method combined with a specific experiment, result, figure, or dataset setup.
  Title similarity, overlapping authors, author order, and references identify
  candidates. For borderline cases, examine the full text of both versions,
  record the sections that justify the match, and send unclear cases to the
  operator. A version can preserve the original study and add an experiment.
  A follow-up that applies the original method to a new question is a separate
  work.

### Peer-review verification and reporting

Verify that the paper appeared in a qualifying or secondary venue by the
cutoff. Record the venue name, the venue type (journal, conference general
track, or the named secondary track), the qualifying date, the article type,
the URL or DOI, and the evidence of peer review.

- **Journals.** The qualifying date is the online publication date. Accept an
  article-level review statement or a journal policy that clearly applies to
  that article type when the article was published.
- **Conferences.** The qualifying date is the earliest date on which an
  official venue record showing the paper's acceptance in that track became
  public. Such records include an OpenReview decision, an accepted-papers list,
  a program listing, or the proceedings. A paper accepted by the cutoff counts
  even if the conference or proceedings come later. Accept the venue's
  published review process or call for papers for that track together with such
  a record. Record the track's acceptance rate when the venue publishes one.

An acceptance claimed only by the authors, such as a preprint comment saying
"accepted at ICLR", is a discovery lead, not verification. Open-access venues
qualify under the same standard. A publication by the cutoff counts toward a
rate even if it predates the company release. Count toward the later-revision
result only when the venue version followed the company release and the
comparison establishes a revision of the same work.

1. **Count public papers and measure peer-reviewed publication.** For each
   company and [release-year cohort](#release-year-cohorts), count distinct
   eligible works. Report
   how many have a verified publication in a qualifying venue by the cutoff,
   as a count and as a proportion of all eligible works. This is the primary
   publication rate. Report the broader publication rate the same way, adding
   works whose only verified publication is in a secondary venue. Both rates
   use the same denominator. Report unresolved publication statuses alongside
   each rate.
2. **Trace publicly released papers to later peer-reviewed venue publications.**
   Check every paper for a version identifier or revision date. If multiple
   versions appear to exist, search for the most recent one using dated copies,
   preprint version histories, or public Git history. Select the most recent
   verifiable version available by the study cutoff for analysis and cite the
   exact copy used. Record each known version's URL, date, and identifier when
   available, and group confirmed versions and copies under one work. Retain
   the date of the original qualifying company release. Record evidence of
   unavailable versions, including any newer version than the one used, and
   leave uncertain matches open for review.
   Look for later journal or conference papers that report substantially the
   same research after revision, even when titles, author lists or results have
   changed. Record the published version and what was retained or changed from the
   earlier public version.
3. **Ask the operator to resolve ambiguous cases.** Apply this step whenever
   the available evidence leaves eligibility, venue peer review, track
   classification, or a version match unclear. Show the operator the paper, the relevant source
   links, and the specific question to resolve. Allow the operator to provide
   evidence, record a decision, or leave the case unresolved. Save the question
   and response with the paper record and resume the affected step from that
   record. Independent papers can continue while a case awaits input.

Report unresolved eligibility cases separately from the confirmed eligible
works. Keep confirmed eligible works with unresolved publication status in the
denominator. Give each eligible work one publication disposition:

- **Verified qualifying venue publication**: a confirmed match with verified
  review in a qualifying venue and a qualifying date by the cutoff. Counts
  toward both rates.
- **Verified secondary venue publication only**: the same verification, in a
  secondary venue only. Counts toward the broader rate only.
- **No peer-reviewed venue publication found**: the planned search is complete
  and every plausible candidate is resolved.
- **Unresolved**: a plausible candidate could not be verified, or a required
  lookup could not be completed.

If a work has a verified secondary-venue publication while a plausible
qualifying-venue candidate is still unverified, mark it **unresolved** for the
primary rate and count it toward the broader rate. Report these dispositions
and source coverage with each company's rates.

Break down the verified counts into journals, conference general tracks, and
each named secondary track. When a work has more than one verified
publication, count it once: under a qualifying venue rather than a secondary
venue, and then under the earliest qualifying date. List the work's other
publications with it. Report workshop and other non-counting appearances
separately. Count a work released by more than one company once per company
and once in a pooled rate if one is reported.

Report the number of distinct public papers with a confirmed revised published
version and the number with an uncertain match. Report them separately for
qualifying and secondary venues. Keep the denominator for both rates unchanged
as venue matches are resolved.

Finish the study when each planned search has reached its stopping rule or
has a documented access gap, every candidate has an eligibility disposition,
and every eligible work has a publication disposition. A pause with planned
work remaining yields a partial report with a saved checkpoint for resumption.

### Study integrity

- **Software review.** The operator reviews generated code and uses other
  LLMs adversarially to review it. Decided on 2026-12-11.
- **LLM disclosure.** Sciencebot uses LLMs through provider APIs and is meant
  to work with any inference engine, not only Claude. The report must disclose
  this. For each automated eligibility, matching, venue, or artifact decision,
  record the provider, model, and model version used. Decided on 2026-12-11.
  Claude is made by Anthropic, one of the studied companies, so also record
  when a decision about a company's work was made with that company's model.
- **Decision audit.** Code review checks the software, not the eligibility,
  matching, venue, and artifact decisions the software records. The
  [independent annotator](#annotators) re-codes a random sample and every
  positive, and search sensitivity is validated on
  works known to be published. The audit must rest on an **append-only
  decision log** that the code writes as it runs, not on summaries written
  afterward. Each record holds:
  - the work and the decision variable;
  - hashes, URLs, and access times of the inputs;
  - the codebook and prompt versions;
  - the provider, model, version, and parameters;
  - the raw model output and the parsed decision;
  - the timestamp;
  - any operator decision and the reason for it.

  Code computes the agreement statistics from this log. Decided on
  2026-12-11.
- **Scope statement.** The report must state that the study measures research
  the companies publicized through their own channels, not all research by
  their employees. Decided on 2026-12-11.
- **Archived listings.** This is a best-effort check, adopted on 2026-12-11.
  Because the Google Research database omits DeepMind and part of Google
  Brain, archived listings are the main Google source for releases before the
  merger, not only a check for removed items. Use these legacy listings,
  whose Wayback Machine coverage was confirmed on 2026-12-11:
  - DeepMind: `deepmind.com/research` (monthly snapshots February 2020 to
    September 2023), `www.deepmind.com/research/publications` (April 2022
    to September 2023, paginated with `?a9786241_page=N`), and
    `deepmind.com/blog` (January 2020 to October 2023).
  - Google Brain: `research.google/teams/brain/` (January 2020 to September
    2023) and the Google AI Blog, `ai.googleblog.com` (January 2020 to August
    2023).
  - Facebook AI: `ai.facebook.com/research/publications/` (archived per-paper
    pages), `ai.facebook.com/research/`, and `ai.facebook.com/blog/` (2020
    to July 2023). The current Meta listing already reaches 2017, so these
    serve mainly to find removed items.

  Throttle archive requests and back off on failure. The archive refused
  connections after about 25 requests made in quick succession.
  For each listing URL and each known legacy listing URL, use the Internet
  Archive's Wayback Machine index to fetch about one snapshot per quarter
  from 2021 through the cutoff. Extract the entries and compare them with the
  current listing. Treat entries missing from the current listing as
  candidates, flag them as removed from the listing, check whether their
  release pages still exist, and process them under the normal protocol.
  Archived pre-merger DeepMind and Google Brain listings can supply Google
  releases from before August 2023. Log every snapshot used, with its URL and
  timestamp, and the snapshots that could not be retrieved. The report must
  disclose the limitations:
  - snapshots are incomplete;
  - content behind "Load more" or JavaScript is often missing;
  - legacy URLs may be incomplete;
  - each snapshot shows only its capture date.

  Report the number of works found only through the archive.

### Annotators

**Annotators** are the LLMs that Sciencebot calls at runtime to apply the
[codebook](#study-codebook) to collected papers. They are distinct from the
[development agents](#development-agents) that build the software. The
protocol previously called annotators "coders"; that term is retired to avoid
confusion with software development.

- The **primary annotator** makes every eligibility, attribution, matching,
  venue, and artifact decision.
- The **independent annotator** re-codes a random sample, every positive,
  and the codebook pilot, without seeing the primary annotator's decisions.
- The **adjudicating annotator** resolves disagreements between the two. It
  receives both decisions and rationales, and its ruling is logged like any
  other decision. A case it cannot settle under the codebook goes to the
  operator.

The three annotators must come from different providers. The adjudicating
annotator's provider must be outside the four studied companies. Annotators
are reached directly through the AI gateway by the project-owned client, not
the shared transport (operator, 2026-12-14; see
[operator interface and annotator access](#operator-interface-and-annotator-access)),
and their calls fall under the [budget and recovery rules](#budget-and-recovery-rules). Record
each annotator's full configuration in the frozen codebook. Record the
provider, access route (including any gateway), and version string in every
decision-log record. Disclose any annotator supplied by, or financially tied
to, a studied company. **The annotators have not been chosen.**

### Open study decisions

Settle these before discovery starts. Commit the settled protocol so that its
timestamp predates data collection.

- **Annotator selection.** Choose the three [annotators](#annotators) and
  record their full configurations before the codebook pilot.
- **Codebook freeze.** Write the [study codebook](#study-codebook), pilot it,
  and freeze it.

### Study codebook

The eligibility and matching rules above still leave room for judgment. Before
discovery, write a codebook in `docs/` that gives, for each decision, a
definition, decision rules, and worked examples of inclusion, exclusion, and
borderline cases:

1. Whether a document is AI-related.
2. Research paper versus system card, model card, launch technical report,
   policy paper, or economic report.
3. Company attribution, including collaborations and corporate renames.
4. Release date when sources disagree.
5. Version matching and content matching.
6. Venue tier: a table of the conferences expected to appear, listing their
   general and secondary tracks by year, and the index that qualifies each.
7. Ratings for each artifact type.

Then pilot the codebook on a stratified set of about 30 candidates across the
four companies and several cohorts. Have the primary and independent
[annotators](#annotators) apply it independently, recording every decision in the decision log.
Code computes percent agreement and Cohen's kappa for each decision variable.
Revise the unclear rules and prompts, then repeat on a fresh sample until
every variable meets the agreement threshold. The threshold is a configurable
kappa value, defaulting to **0.8 or greater**; record the value used with the
results. The operator set this on 2026-12-11. Re-code the pilot works under
the frozen version, because they belong to the study population.

Model prompts are part of the codebook and are versioned with it. Freeze the
codebook, the prompts, the fixed cutoff date, and the software version in a
tagged commit, such as `study-1-protocol-v1`. Push it before main discovery.
After the freeze, record any change as a dated amendment with its rationale,
re-code the works it affects, and list every amendment in the report. An
external registration such as OSF is deferred to a future version.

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

### V1 job lifecycle

Run the worker in a separate local process with a durable SQLite queue. When
the client exits or disconnects, jobs continue while the host and worker are
running, within the approved plan and budget. The operator can reconnect by
objective ID to see progress, results, spend, and pending decisions. Pause,
resume, and cancellation are explicit controls.

On worker startup, resume active jobs from committed checkpoints. Preserve
operator pauses and pending approvals. Before dispatching a replacement,
recover interrupted paid attempts using the stored provider request ID when
available. Follow the [budget and recovery rules](#budget-and-recovery-rules).
Keep SQLite transactions short. Use `BEGIN IMMEDIATE` for operations that read
and then write. Handle lock contention by rolling back and retrying the database
transaction with a bounded wait. Commit before network calls or operator waits.

Account logout, automatic startup after host reboot, and continuation while
the user's machine is offline are deployment follow-ups. See the
[job lifecycle tests](research.md#jobs-after-client-disconnect).

### Operator interface and annotator access

Decided by the operator on 2026-12-14.

- **Runtime split.** The standalone worker does everything that is
  recorded: discovery, retrieval, annotator calls, the decision log and
  budget accounting. A coding-agent harness (Claude Code, Codex or similar)
  is optional and serves only as the operator's interface: planning
  dialogue, scope and cost refinement, status, and review of results and
  pending decisions.
  - The harness never makes recorded study decisions.
  - It does not fetch papers or search archives with its own web tools; it
    asks Sciencebot, so retrieval stays on the shared transport. Only
    instructions and harness permissions enforce this, so the CLI must cover
    everything the operator role legitimately needs.
  - Harness usage is a shared subscription, reported separately from the
    objective's charges ([cost planning](#interactive-cost-planning)). If a
    studied company's model helps draft queries or plans, disclose it under
    [study integrity](#study-integrity).
- **Command-line interface.** The operator interface is a CLI usable by a
  person or a harness: no prompts unless an operator approval needs one,
  `--json` output, stable exit codes and complete `--help`. No MCP server
  for now: no credentials are shared with the harness, and a CLI works with
  any harness or none. Revisit if structured tool access becomes necessary.
- **Approvals are the operator's alone.** Commands that approve or raise a
  budget, approve a scope change or authorize a replacement attempt act
  only from an interactive terminal and require the operator to type a
  confirmation, such as the cap amount. The worker records where each
  approval came from. A harness can propose but not approve. Harness
  permission rules denying these commands are optional extra protection,
  not the control.
- **Annotator calls go directly to the AI gateway, not through the shared
  transport.** The transport exists for retrieval privacy (routes, DNS,
  browser-resembling profiles). Annotator calls are authenticated with the
  project's key, so routing them through it hides nothing. An HTTP proxy
  for gateway calls may be added later as an explicit setting; environment
  proxy variables are never honoured implicitly.
- **Project-owned gateway client.** A small client on the Python standard
  library, following `experiments/cost_vercel_validation.py`, instead of a
  provider SDK or multi-provider library:
  - no automatic retries; the budget rules decide every retry;
  - an explicit connection timeout, idle timeout and overall deadline, set
    from the objective's settings;
  - the provider pinned on every request, so the gateway cannot switch
    provider or model (whether it retries upstream is unverified);
  - the key read from the environment or a secret store, never logged or
    written to SQLite or the decision log;
  - TLS validation preserved;
  - the generation ID stored for reconciliation through `/v1/generation`.

  *Rationale:* SDK defaults (automatic retries, long timeouts, implicit
  environment proxies) conflict with the budget rules and an unattended
  worker, reconciliation needs gateway-specific calls anyway, and the client
  adds no dependencies.
- **Annotation inputs and streaming.** Annotators receive the whole
  extracted paper by default. This favours recall (code and data statements
  are often in footnotes and appendices) and lets the codebook state exactly
  what the annotator saw. Annotators are expected to run at high reasoning
  effort, so calls may think for minutes before producing output.
  Annotation calls stream:
  - commit the generation ID as soon as it arrives, in its own short
    transaction (the one exception to committing before network calls);
  - apply an idle timeout and an overall deadline;
  - record a decision only from a complete response that ends normally and
    passes schema validation; partial output may be kept for diagnostics,
    marked as partial, never as a decision;
  - any other outcome is a failed attempt with an uncertain charge.
    Aborting a stream does not cancel billing. Reconcile by generation ID
    and retry only under the [budget and recovery rules](#budget-and-recovery-rules).

  A [capped live test](../experiments/2026-12-15-gateway-streaming.md) on
  2026-12-15 UTC (two OpenAI models, one run per case) found:
  - the generation ID arrives in the first chunk, before any reasoning;
  - usage and cost arrive in the last chunk and matched `/v1/generation`;
  - `/v1/generation` covers streamed and aborted calls but returns 404 at
    first (6 to 30 s here), so a 404 is not evidence of no charge;
  - an aborted call ran to completion and was billed in full, with its
    output lost. Set the idle timeout and deadline generously: aborting
    saves no money.

  Still unverified: silence during minutes of reasoning (5.8 s was the
  longest seen, with no keepalives), other providers' behaviour, upstream
  retries by the gateway, and idempotency support. Assume the pessimistic
  case for each.
- **No paid paper access.** Retrieval uses free sources and the
  [Sci-Hub library](#sci-hub-library). No shared-transport call is billed.

## Network privacy and performance

- Route every outbound HTTP(S) request made by the application through one
  shared transport and its configured privacy policy. This covers search,
  metadata lookups, data-availability checks, full-text retrieval, and all
  redirects and retries. Any SDK or helper that sends such requests must use
  that same configured transport. Exception (operator, 2026-12-14): annotator
  and other model calls go directly to the AI gateway through the
  project-owned client; see
  [operator interface and annotator access](#operator-interface-and-annotator-access).
- Support configurable HTTP and SOCKS proxies and routing through a system
  VPN. Select the route before dispatch. When the policy requires a particular
  route, fail closed if it is unavailable or cannot be verified, including
  after a redirect, retry, or tunnel failure. Destination DNS follows the
  policy. Use proxy-side DNS when required, and enforce required VPN routing
  at the operating-system boundary. Permit direct connections only when the
  configured policy explicitly allows them. Ignore environment proxy bypasses
  and SDK defaults that conflict with the policy.
- Check each redirect destination against the same policy before sending a
  request. Bind credentials to authorized origins, isolate sessions by source
  and transport profile, and minimize identifying request data and logs.
  Preserve TLS certificate validation. Authenticated endpoints can still
  associate requests with the account. [HTTP redirect and privacy guidance](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4) ·
  [Proxy-side DNS example](https://curl.se/libcurl/c/CURLOPT_PROXYTYPE.html)
- Design reusable browser-resembling transport profiles, including relevant
  TLS and HTTP characteristics, independently of source adapters and workflow.
  Validate observed JA3/JA4 behavior against an endpoint under the operator's
  control. Connection and request characteristics can still be correlated.
- Bound concurrency and request rates. Use backoff, retry limits, and a network
  preflight. Proxy routing and transport choices may affect latency.

Before enabling live integrations, use controlled endpoints to verify the
observed route and DNS path for search, metadata, and downloads, including the
Sci-Hub adapter. Test redirects across origins, retries, and a required proxy
or VPN becoming unavailable mid-request. Confirm that direct egress is blocked
when a required route fails and that credentials stay within authorized origins.

### Shared transport backend

On 2026-12-11 the operator chose **curl_cffi** (Python bindings to
curl-impersonate, MIT licence, pinned at 0.17.1 with libcurl 8.23) as the
transport backend. It was chosen over httpx and the standard library because
it provides:
- proxy-side DNS through `socks5h://`;
- an explicit override of environment proxies and `NO_PROXY`
  (`trust_env=False` sets libcurl's `PROXY` and `NOPROXY` to empty);
- HTTP/2;
- browser TLS and HTTP/2 impersonation.

**v1 supports proxies only.** Routing through a system VPN is deferred, and
the policy can choose between direct connections (when explicitly allowed)
and one HTTP or SOCKS proxy.

The implementation is in `src/sciencebot/transport/`:
- One route with no fallback. A direct route requires `allow_direct`.
  Proxies that resolve DNS locally (`socks5://`, `socks4://`) are refused
  unless explicitly allowed.
- The transport follows redirects itself, never libcurl, and checks every
  hop against the policy before sending: allowed schemes, no https-to-http
  downgrade, no embedded credentials, no private or local destinations.
  libcurl is also limited to http and https.
- A redirect to another origin never re-sends a body: a cross-origin 307 or
  308 with a body, or a cross-origin redirect of any method other than GET
  or HEAD, is refused. 301/302 (for POST) and 303 become GET and drop the
  body; 303 keeps HEAD. Once a body is dropped, body headers (`Content-*`,
  `Digest`, `Last-Modified`) are removed after all header layers (profile,
  caller and credential) are merged. Once a
  chain leaves the caller's origin, the caller's headers are not sent again.
  Of the profile's headers, only `Accept`, `Accept-Language` and any named
  in the profile's `forward_headers` continue. Header validation can reject
  known credential names but cannot tell that a custom field is secret, so
  forwarding needs explicit approval.
- Credentials are bound to exact origins and attached per hop. Callers and
  profiles cannot carry credential headers such as `Authorization` or
  `Cookie`. Header names and values are syntax-checked (no CR/LF), names
  that differ only in case are refused, and
  `Host`, `Content-Length`, `Transfer-Encoding`, `Connection` and `Expect`
  are reserved for the backend (`Expect` since 2026-12-13: it controls
  when a body is sent and can lead a client to resend after a 417). Credentials are not yet scoped by source, so a
  redirected hop or preflight can attach a stored credential for its origin
  (audit H2, open).
- TLS certificate validation is always on, against one CA file passed to
  libcurl for every request: `ca_bundle` if set, otherwise OpenSSL's
  compiled-in CA file, otherwise certifi's packaged bundle. Environment
  variables (`REQUESTS_CA_BUNDLE`, `CURL_CA_BUNDLE`, `SSL_CERT_FILE`) are
  never used to choose it.
- Timeouts: a connect timeout; a read-inactivity timeout; and one overall
  deadline. The deadline guarantees that no hop is dispatched after it
  expires (rate-limit waits included) and that each hop's libcurl transfer
  is limited to the time remaining. It does not bound Python-side work such
  as event callbacks or the final body copy. A request that completes late
  is still returned, with `Response.late` set, because an error could not
  undo a delivered submission. Time budgets must be finite and at least
  1 ms, because libcurl reads a truncated 0 ms as "no limit".
- Every transport error carries `sent`, which concerns the destination
  application request on any hop. Proxy negotiation is not covered: a
  proxy may have learned the destination even when `sent` is False. False
  requires positive evidence: refusal before dispatch, or a resolve,
  connect, proxy or TLS failure for which libcurl measured exactly zero
  request bytes. Ambiguous outcomes are True. Receipt does not mean
  processing. `sent` is advisory and must not be the only basis for
  resubmitting a non-idempotent request.
- Event sinks are best-effort diagnostics, not a ledger. A sink that raises
  cannot change a request's outcome, even with warnings promoted to errors
  or a failing warning hook. Such failures are counted in
  `Transport.dropped_events` and warned about by exception class name only,
  read so that a metaclass cannot run code. Preflight predicates that raise
  fail closed with `sent=True` and a constant message; the original
  exception is kept as the cause.
- Size limits are enforced while data arrives, on decoded bytes, for every
  hop including redirect bodies. A per-request `max_response_bytes` must be
  a positive integer and can only lower the policy limit. A whole chain can
  accept up to `(max_redirects + 1) × limit` (1,200 MiB at the defaults).
- Per-origin pacing, measured between actual request admissions under a
  per-origin lock, and a global concurrency bound. An admission whose wait
  ends after the deadline is refused and consumes no turn. Idle per-origin
  state with an expired interval is evicted. A request holds its
  concurrency slot while it waits for its pacing interval, which keeps the
  design simple at the cost of idle slots during long waits. A
  `Transport`'s limiter must use `time.monotonic`.
- The policy and CA file are fixed for a `Transport`'s lifetime (read-only
  properties). To change them, create a new `Transport`.
- A fail-closed preflight check. Its `expect` predicate is required, because a
  200 alone proves reachability only. It must be a synchronous callable
  returning a `bool`. A non-callable or recognizably async predicate is
  rejected before anything is sent; recognition reads only attributes
  implemented by Python's own function, method, partial and class types, so
  no application property, descriptor or truth test runs. Any other result
  (a coroutine, None, a number, a string, a container) fails closed with
  `sent=True`. The transport is synchronous and never awaits.
- Sessions and cookies are isolated per source and profile. Within a
  source, a profile name identifies one definition, so redefining it is
  refused. A session's `source` and `profile` are read-only; its
  impersonation target is read once and both configures the backend and
  is the value decision B is checked against.
- Malformed URLs, ports (including port 0) and proxy URLs raise
  `PolicyViolation`.
- `repr()` of policies, routes, profiles and responses omits proxy URLs,
  header values, response URLs and bodies.
- Destination filtering checks IP literals and local names only. With
  proxy-side DNS, a name that resolves to a private address cannot be
  detected by the client (audit H3, open, high). Unrestricted URL retrieval
  needs an operator-controlled filtering proxy. A direct-route control
  would have to check the address before connecting; `PREREQFUNCTION` runs
  too late.
- Event records carry origins only, never paths, queries, headers, or
  bodies.
- The transport makes no retries; the workflow owns retries. A request can
  still reach a server more than once in three other ways. These are
  repeated *transmission*, which is not the same as duplicate *processing*:
  1. **Application-followed redirects.** The transport follows a 307 or 308
     (and a 301 or 302 for methods other than POST) with the same method and
     body, once per hop. This is refused across origins. On the same origin
     it is the default, kept so that endpoints using 307/308 for path
     normalization still work. GET and HEAD redirects are separate requests,
     even to the same URL.
  2. **libcurl internal retries,** which libcurl makes on its own and which
     cannot be disabled. Observed on loopback with the pinned backend (wire
     traces; the internal branch taken is not identified):
     - **A reused connection fails before any response.** Seen on HTTP/1.1
       keep-alive, and on HTTP/2 when the server sent a GOAWAY *covering*
       the stream, a GOAWAY below it, or simply closed. A covered stream may
       have been processed, so this can mean duplicate processing. Only
       bodyless GET, HEAD and OPTIONS reuse connections; every request with
       a body or another method uses a fresh connection (`FRESH_CONNECT`).
     - **On a fresh HTTP/2 connection:** REFUSED_STREAM (RFC 9113 §8.7), or
       a GOAWAY whose last-stream-id is below the stream (§6.8). The protocol
       says the server did not process those. A covering GOAWAY or a plain
       close on a fresh connection was not resent in the tested cases.
  3. **Intermediaries** retrying upstream. The transport cannot control this.

  Three per-request controls limit these. Each must be an actual `bool`
  (anything else is a `TypeError` before any other check). None gives
  exactly-once delivery or processing, and each solves a different problem:
  - **`refuse_replay=True`** (submission replay). Guarantees: any redirect
    that would resend the method or body is refused (`PolicyViolation`,
    `sent=True`), even on the same origin, and every hop uses a fresh
    connection. Does not guarantee: a bounded number of requests (303, POST
    301/302 → GET, and GET/HEAD redirects are still followed, even to the
    same URL) or one wire transmission (fresh-connection HTTP/2 resends
    remain). The HTTP version is unchanged, so it works with any profile.
  - **`follow_redirects=False`** (application hops). Guarantees: the first
    response, a 3xx included, is returned unfollowed, so one application
    request per call. Does not guarantee: a fresh connection or one wire
    transmission (a bodyless GET may reuse a connection and be resent).
  - **`force_http1=True`** (connection protocol). Guarantees: a fresh
    HTTP/1.1 connection on every hop, which also removes the
    fresh-connection HTTP/2 resends. It changes the ALPN offer, and it is
    refused for impersonating profiles (decision B). An h2-only service may
    refuse it.

  Recommended combinations, subject to decisions A and C and provider
  requirements:
  - **Consequential submissions on a compatible `api` profile:** all three.
    On the tested paths this is the only combination that bounds wire
    transmissions as well as application hops.
  - **Billed retrievals:** `refuse_replay=True` together with
    `follow_redirects=False`. Neither alone is enough. Together they give one
    application hop on a fresh connection, but **cannot guarantee a single
    HTTP/2 wire transmission**: libcurl resends a fresh HTTP/2 request after
    REFUSED_STREAM or a GOAWAY excluding its stream, and the caller sees one
    response. Adding `force_http1` removes that on the `api` profile only.
  - Consequential submissions that need a 303 follow-up: disable following,
    keep the original response and request ID, then authorize the follow-up
    separately (recipient, credentials, cookies, cost). A failed follow-up
    says nothing about the original submission.

  Repeated transmission is not processing, and processing is not billing.
  The transport cannot observe either; no duplicate processing or charge
  has been demonstrated, only repeated transmission on loopback.

  The former `single_attempt` flag combined the first two; it was removed
  because its name overpromised and decision B rules out half of it.

  Nothing gives exactly-once processing. Provider idempotency can prevent
  duplicate processing; reconciliation can only detect it. Consequential
  submissions (billed or side-effecting) need a verified duplicate-handling
  plan before they are enabled.

  An ambiguous outcome (`sent=True` with no usable response, including a
  refused redirect replay) is an uncertain charge under the budget and
  recovery rules above:
  - its reservation follows the attempt's saved selection: hold it (the
    default), or release it while showing the possible charge;
  - neither treatment authorizes a retry;
  - replaying the same attempt needs a provider guarantee of no duplicate
    execution or charge, within its retention window;
  - a replacement needs its own attempt ID, reservation and approved retry
    allowance.

  Billed redirect hops should be separate attempts (`follow_redirects=False`),
  or covered by a reservation for a verified bound over the whole chain. Any
  such bound must cover every potentially chargeable execution, including
  transport-level resends and upstream or intermediary attempts where the
  provider may bill them. If that bound cannot be verified, the budget rule
  applies unchanged: the step stays pending.

  **Operator decisions:**

  *Scope change (2026-12-14):* model calls no longer use the shared
  transport, and no paper source is paid, so no planned transport call is
  billed. A and C are narrowed below; the guidance above stays as library
  behaviour for any future billed or consequential transport call.
  - **A. Which calls use which controls. Not needed for the current scope.**
    No planned transport call is billed or consequential, so no call needs
    these controls for billing reasons. Reopen before any is added (a paid
    source, an authenticated submission); the earlier recommendation, from
    the [sixth revision](transport-audit-response.md#revision-after-sixth-review),
    then applies:
    - billed or state-changing submissions on the `api` profile:
      `refuse_replay` + `force_http1` + `follow_redirects=False`, after a
      compatibility check per provider;
    - billed retrievals: `refuse_replay` and `follow_redirects=False`
      together (not either alone), with each further hop a separate attempt
      and reservation;
    - never `force_http1` on impersonating profiles.
  - **B. Decided by the operator (2026-12-12): browser-profile traffic must
    not deviate from the prevalent browser fingerprint.** The purpose of
    the browser-resembling profiles is to defeat or blend into JA3/JA4
    fingerprinting by matching the most common browser behaviour. Forcing
    HTTP/1.1 changes the ALPN offer, which is part of JA4, and an
    http/1.1-only offer from a "Chrome" client is distinctive.
    - Implemented: `force_http1` raises `PolicyViolation` for impersonating
      profiles. There is no exception path. Since 2026-12-13 the check uses
      the impersonation target the backend was built with, and a session's
      profile cannot be reassigned.
    - Browser-profile submissions may use `refuse_replay` and
      `follow_redirects`, which do not change the fingerprint.
    - They keep the fresh-connection HTTP/2 resends (REFUSED_STREAM,
      GOAWAY below the stream), so any consequential browser-profile
      submission also needs provider idempotency or reconciliation.
  - **C. Idempotency, reconciliation or both. Open, now a question for the
    gateway client**, since model calls are the only billed traffic.
    Recommended: reconcile every billed attempt through `/v1/generation`,
    and use idempotency only where the gateway or provider verifiably
    guarantees it, with a key derived from the durable attempt ID and only
    within its retention window. Where there is no guarantee, recover by
    generation ID and pause on ambiguity. No gateway or provider idempotency
    guarantee has been verified.
- Profiles: `api` (no impersonation) and `chrome` (curl-impersonate
  `chrome146`).

## Full-text retrieval limits

Expose the retry limit, connection timeout, and overall retrieval deadline as
settings in the research plan. Use these initial values for paper retrieval.

| Setting | Initial value | Scope |
| --- | --- | --- |
| Retry limit | 3 | Up to three additional attempts after the initial attempt for a retrieval job. |
| Connection timeout | 30 seconds | Time allowed to establish each connection. |
| Retrieval deadline | 300 seconds, provisional | Elapsed time for one complete attempt, including connections, redirects, and the download. Validate this value on slow links. |

The overall retrieval deadline continues across redirects. A read inactivity
timeout remains a separate setting for a connection that stops making progress.
The workflow owns the retry count, applies backoff and source rules, and follows
the [budget and recovery rules](#budget-and-recovery-rules) for billable retries.

## Sci-Hub library

- Build a project-owned library. Require the caller's configured shared
  transport, so every landing page request, metadata lookup, redirect, retry,
  and file download inherits the application's privacy policy. The library
  relies on that transport for all network access.
- Extract available paper metadata for downstream processing and retain
  provenance and uncertainty. Provide structured, actionable errors to callers
  rather than swallowing failures or treating all failures as a missing paper.
- Support connection and read/inactivity timeouts and an overall deadline so
  stalled operations can terminate. Apply bounded retries through the workflow.
- Handle output paths and untrusted remote filenames carefully, prevent
  accidental overwrites, validate downloaded artifacts, and avoid leaving
  partial files as completed downloads. The library API remains open.

## Open decisions

- Specify source-specific access, routing, session retention, and retry policies.
