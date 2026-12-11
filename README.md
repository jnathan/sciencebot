# Sciencebot

Sciencebot is a project to build a research assistant on a reusable agentic
framework for scientific literature. Its goal is to help researchers discover,
retrieve, process, and analyze papers, then produce findings linked to their
supporting evidence.

**Status:** Early design. The framework and assistant have not yet been
implemented; the capabilities below describe the intended direction.

The [first research objective](docs/decisions.md#first-research-objective)
measures how often AI-related works released by OpenAI or Anthropic appeared
in journals with a verified peer-review process. It covers works resembling
white papers or academic papers that either company made public from
January 1, 2021 through the present day, inclusive.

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
- **Privacy and network control:** Plan for configurable proxies, fail-closed
  routing when required, and reusable browser-resembling transport profiles.
  These controls do not by themselves guarantee anonymity.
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
