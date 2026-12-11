# Session handoff

Updated 2026-12-10. The project is in the design stage; no assistant, framework,
transport library, or retrieval code has been implemented. The current branch
is `design-0.1`. At the start of this handoff it tracked
`origin/design-0.1` at commit `1c5229c`; verify the repository state and remote
before relying on that historical snapshot.

The operator wants to continue discussing the open research questions before
choosing the assistant's first research task. The agreed direction and open
design choices are in [decisions.md](decisions.md), component boundaries in
[architecture.md](architecture.md), and source research and candidate reviews
in [research.md](research.md). The top-level unit is a **research objective**.

## Outstanding work

- Continue the open research questions in [research.md](research.md), including
  provider pricing and usage data, workload estimation, document extraction,
  browser-resembling transport and proxy behavior, and job persistence. Discuss
  priorities and tradeoffs with the operator rather than assume the first task.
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
- Decide the implementation language, initial research task, human approval
  points, and whether initial jobs must continue after a user disconnects. A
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

No memory service was available in this session; version-controlled project
documents are the continuity record. Do not commit or push without explicit
authorization, and follow the identity requirements in AGENTS.md when a commit
is authorized.
