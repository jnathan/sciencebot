# Research notes

## Requirements and assumptions from the design discussion

The following are project goals and proposals from the operator and design
discussion, not externally verified findings or claims about current services.
No external pricing, API availability, or access terms have yet been verified.

- The assistant should discover literature through sources including arXiv,
  Semantic Scholar, and PubMed/Entrez; identify DOIs or retrieval URLs; and
  retrieve full text through configured sources including Unpaywall and Sci-Hub.
- The operator initially has an OpenAI workspace account and a paid Vercel
  account. These facts alone do not establish API access, entitlements, rates,
  or the cost of a particular research task.
- Token and monetary budgets are important constraints. The assistant should
  use operator dialogue, environmental configuration, and current external
  information to estimate costs and help refine scope before execution.
- The operator clarified that the top-level research unit is a research
  objective.
- Future operators may wish to route queries through a local proxy or VPN.
  Browser-resembling networking and reusable JA3/JA4-related transport
  profiles are requested; the actual observable fingerprints and privacy
  properties depend on the implementation and environment and require testing.

## Questions for subsequent investigation

- What current APIs, authentication requirements, quotas, pricing, and
  permissible usage apply to each selected discovery and retrieval source?
- Which provider pricing and usage data can be obtained programmatically, and
  which costs require operator input? How should unknown or changing prices be
  represented in a projection?
- How accurately can small discovery samples predict literature size,
  full-text availability, processing work, and eventual model usage?
- Which document extraction methods preserve evidence locations, tables, and
  context adequately for the intended research tasks?
- Which transport implementations can provide coherent, testable TLS and HTTP
  profiles across the intended platforms and proxy configurations? How do DNS,
  redirects, and proxy failures affect the fail-closed guarantee?
- What local persistence and recovery approach best supports reliable job
  retries, budget accounting, and a future distributed deployment?

Record evidence, source URLs and access dates alongside future verified
findings. Keep hypotheses and unsuccessful experiments distinct from facts.
