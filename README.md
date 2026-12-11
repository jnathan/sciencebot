# Sciencebot

Sciencebot is a project to build a research assistant on a reusable agentic
framework for scientific literature. Its goal is to help researchers discover,
retrieve, process, and analyze papers, then produce findings linked to their
supporting evidence.

## Project status

Sciencebot is ready to begin application implementation in Python. The repository
contains design documents and research prototypes. The application workflow,
source adapters, and citation verification still await implementation.

The first study will measure, for each company, what proportion of AI-related
papers and white papers released by OpenAI or Anthropic from January 1, 2021
through the study cutoff appeared with verifiable peer review in journals or
in the general research tracks of conferences. A separate, broader rate also
counts other peer-reviewed conference tracks, such as ACL Findings. Workshops
count toward neither rate.
The protocol is complete and defines discovery sources, version matching, and
how to report unresolved cases. Study execution is pending. [Study protocol](docs/decisions.md#first-research-objective)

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
