# Sciencebot

Sciencebot is a project to build a research assistant on a reusable agentic
framework for scientific literature. Its goal is to help researchers discover,
retrieve, process, and analyze papers, then produce findings linked to their
supporting evidence.

## Project status

Sciencebot is in early implementation in Python. The repository contains design
documents, research prototypes, and the first application component: a shared
HTTP transport in `src/sciencebot/transport/`. It enforces the network privacy
policy and passed local acceptance tests. The application workflow, source
adapters, and citation verification still await implementation.

The first study tests the operator's hypothesis. It holds that Anthropic,
OpenAI, Meta, and Google produce AI-related papers, very few of them are
peer-reviewed, and fewer still share enough data to be reproducible. System
cards, policy papers, and economic reports are excluded. For each company and
release year from January 1, 2021 to the study cutoff, the study will measure
what share of papers appeared with verifiable peer review in journals or the
general research tracks of conferences. A separate, broader rate also counts
other peer-reviewed conference tracks, such as ACL Findings. Workshops count
toward neither rate. The study predicts that each company's peer-review rate
is below 15%, and that fewer papers make their code, data, and models fully
available. Artifact availability is checked only; no results are reproduced.
Only the 2021 to 2024 release years, each followed for at least two years,
count toward the verdict. Three LLM annotators from different providers will
classify the papers. A primary annotator decides every paper, an independent
annotator re-checks a sample and every positive, and an adjudicating
annotator settles disagreements. An append-only log records every decision.
Before discovery can start, the annotators must be chosen and the codebook
piloted and frozen.
[Study protocol](docs/decisions.md#first-research-objective)

The SQLite budget and recovery prototype passed all 15 tests. A live Vercel
AI Gateway charge was reconciled after restart, and repeating the lookup left
the balance unchanged. [Validation report](docs/research.md#objective-4-functional-validation)

## Intended workflow

A researcher defines a **research objective** with the assistant. Before
substantial work begins, the assistant gathers information about the question,
environment, and current service costs, then presents a projected cost range and
research plan. The researcher can refine the scope and approve a budget.

The planned workflow then discovers papers, resolves and retrieves full text,
extracts and assesses evidence, and produces a cited synthesis. Persistent jobs
will track progress, failures, costs, and completion criteria. The assistant
should report gaps and distinguish abstract-only findings from analysis of full
text.

## Design goals

- **Configurable sources:** Support discovery interfaces such as arXiv,
  Semantic Scholar, and PubMed/Entrez, and retrieval sources such as Unpaywall
  and Sci-Hub. An assistant-guided mode can suggest sources for a question.
- **Cost awareness:** Estimate dollar costs with documented assumptions, help
  operators adjust scope, and track usage against an approved budget.
- **Traceable evidence:** Preserve paper identifiers, source and retrieval
  provenance, and links between findings and supporting passages.
- **Efficient use of models:** Use deterministic software for routine work and
  focused model calls for tasks that benefit from interpretation or judgment.
- **Privacy and network control:** Route application HTTP requests through a
  shared transport with configurable proxies, fail-closed required routes, and
  reusable browser-resembling profiles. Search adapters and the project-owned
  Sci-Hub library inherit that policy.
- **Reliable retrieval:** Develop a project-owned Sci-Hub library with shared
  transport, timeouts, careful download handling, metadata extraction, and
  useful errors for callers.

The initial design targets a user's computer while keeping future server and
distributed deployment in mind.

## Documentation

- [Architecture](docs/architecture.md) — components and research lifecycle.
- [Design decisions](docs/decisions.md) — decisions, rationale, and open choices.
- [Research notes](docs/research.md) — source findings, references, and questions.
- [Session handoff](docs/session-handoff.md) — outstanding work and context for
  resuming the design.
