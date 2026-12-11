# Design decisions

These decisions capture the discussion to date; implementation choices marked
as proposals remain open to validation.

## Product and framework

- Build a working research assistant on a reusable framework, rather than a
  framework without an end-to-end application. Scientific-paper discovery,
  retrieval, processing, and analysis are in scope.
- Separate discovery from full-text retrieval and use replaceable source
  adapters. Preserve source provenance, evidence links, and limitations.
- Minimize token use by favoring deterministic operations where appropriate,
  using focused model calls, storing intermediate results outside model context,
  and reusing valid prior work. Cache reuse must account for dependencies such as
  the question, document version, model, and instructions.

## Interactive cost planning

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
- Planning itself may incur costs. A proposed approach is an operator-set
  planning allowance or approval before billable planning calls. During
  execution, track reported usage, update forecasts, reserve for calls, and
  pause when the approved cap is likely to be exceeded. Exact enforcement and
  treatment of unobservable charges require further design.

## Workflow and completion

- Model the top-level research unit, jobs, and their workflow separately. Use
  persistent job state and explicit completion criteria, including recorded
  dispositions for unsuccessful or skipped work. Report completed work and
  limitations separately from claims of exhaustive coverage.
- Proposal: start with a local durable database and in-process worker, keeping
  the interface open to future queue backends and distributed workers. Design
  retry and recovery to avoid duplicate work and model charges where possible.

## Network privacy and performance

- Do not make local execution depend on direct networking. Provide a shared
  outbound interface that can support HTTP or SOCKS proxies and system VPNs,
  with configurable routing for discovery, retrieval, and model calls.
- Support a policy that requires the configured proxy and fails closed when it
  cannot be used. DNS, redirects, and applicable traffic must be considered and
  tested, not assumed to follow the desired route.
- Design reusable browser-resembling transport profiles, including relevant
  TLS and HTTP characteristics, independently of source adapters and workflow.
  Validate observed JA3/JA4 behavior against an endpoint under the operator's
  control; do not promise a fixed fingerprint or anonymity.
- Bound concurrency and request rates; use backoff and retry limits. Isolate
  cookies or sessions as appropriate, minimize sensitive logs, and provide a
  network preflight. Proxy routing and transport choices may affect latency.

## Open decisions

- Confirm whether the top-level unit should be called “research objection” or
  “research objective.” The former is the operator's current wording.
- Determine the initial research task and the desired human approval points.
- Determine whether the first cost model includes attributable storage and
  compute as well as API charges, and how it handles unreported usage.
- Decide whether the initial deployment must continue server-side after the
  operator disconnects, and validate the proposed local job architecture.
- Specify source-specific access, routing, session retention, and retry policies.
