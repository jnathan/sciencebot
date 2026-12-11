# Architecture

## Purpose and scope

Sciencebot is intended to provide a reusable agentic framework for scientific
literature research and a working research assistant built on that framework.
The assistant will identify, retrieve, process, and analyze papers, producing
findings that can be traced to their evidence. The initial deployment is
expected to run on an operator's computer; its interfaces should not preclude
later server or distributed deployments.

## Research lifecycle

The top-level unit is provisionally called a **research objection**, following
the operator's terminology; whether “research objective” was intended remains
open. It contains an approved research question, plan, budget, jobs, outputs,
and provenance. A workflow specifies job dependencies and completion criteria.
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
- **Discovery and identification:** use replaceable adapters for interfaces
  such as arXiv, Semantic Scholar, and PubMed/Entrez; normalize identifiers and
  deduplicate results while preserving source records and uncertainty.
- **Resolution and retrieval:** separate full-text resolution from discovery.
  Intended sources include Unpaywall, Sci-Hub, and other configured sources.
  Record retrieval outcomes and provenance, including unsuccessful attempts.
- **Document processing and analysis:** extract text and, where supported,
  figures, tables, and references. Preserve context and expose extraction
  uncertainty. Store documents and intermediate results outside model context;
  retrieve relevant passages for focused analysis.
- **Workflow and jobs:** persist dependencies, state, outputs, errors, attempts,
  and attributable costs. Support interruption, cancellation, bounded retries,
  and operator input. A proposed initial implementation is a durable local
  database with an in-process worker; a separate queue service is not required
  initially.
- **Outbound networking:** route source adapters through a shared transport
  interface, with configurable direct or proxy routing, timeouts, rate limits,
  and reusable transport profiles. The interface should allow later backends.

Routine API calls, deduplication where rules are reliable, downloads, and
extraction should use deterministic software where practical. Model-assisted
roles can interpret questions, screen relevance, assess evidence, and
synthesize findings without requiring a continuously running agent for each
role. The coordinator manages workflow and budget.

## Progress and completion

Jobs may be pending, running, succeeded, failed, skipped, cancelled, or waiting
for operator input. The approved plan defines completion: for example, planned
searches have finished, selected papers have been processed or given a recorded
disposition, and synthesis and citation checks have finished. An objection can
complete with documented limitations. Completion does not imply exhaustive
coverage or correctness. Report stage counts and dispositions rather than rely
on a single percentage when discovery can dynamically add work.
