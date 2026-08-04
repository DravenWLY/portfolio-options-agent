# AI Team Operating Model

## Project Goal

Portfolio Copilot is a TradingAgents-inspired, broker-connected, read-only portfolio-aware trade review agent team for manual investors. It connects to broker portfolio snapshots through SnapTrade or future provider adapters, normalizes stock/ETF/options holdings, runs deterministic portfolio/risk calculations, and produces educational review/report outputs.

TradingAgents-inspired does not mean TradingAgents-centered. The product center remains broker-aware `TradeIntent` review. The product is not an automated trading system, broker scraper, market-data terminal, option-chain browser, or thin TradingAgents wrapper. Human users remain responsible for any real trades placed outside the app.

## Source of Truth

Repo docs are the source of truth over chat memory.

Read in this order unless a task says otherwise:

1. `AGENTS.md` and `CLAUDE.md` for safety and task discipline.
2. `docs/shared/current_roadmap.md` for current direction.
3. `docs/shared/AI_TEAM.md` for agent ownership.
4. `docs/shared/TASKS.md` for active task routing.
5. `docs/shared/implementation_plan.md` for task-level specs.
6. `docs/codex-b-architecture/architecture.md` for full architecture context.
7. `docs/shared/completed_phases_log.md` only when historical verification details are directly needed.

If docs conflict, stop and surface the conflict. Do not silently use chat memory to override repo docs.

## Active Agents and Ownership

### Codex A - Product / Founder Strategy / PM

Owns:

- Product definition, MVP scope, positioning, roadmap, user value, success metrics, feature priority, and scope boundaries.
- Product-facing docs such as `docs/codex-a-product/PRD.md`, `docs/codex-a-product/MVP_SCOPE.md`, `docs/codex-a-product/ROADMAP.md`, `docs/codex-a-product/POSITIONING.md`, `docs/codex-a-product/FEATURE_PRIORITY.md`, and `docs/codex-a-product/METRICS.md` when created.

Does not own:

- Backend implementation details, database migrations, API route code, frontend component implementation, or security sign-off.

Reads first:

- `docs/codex-a-product/PM_ONBOARDING_PROMPT.md`
- `docs/codex-a-product/PM_HANDOFF.md`
- `docs/shared/current_roadmap.md`
- `docs/codex-b-architecture/architecture.md` sections on product north star, trade intent, roadmap, and safety.

### Codex B - Architecture / Tech Lead

Owns:

- System architecture, component boundaries, API contracts, data model direction, ADRs, integration plans, and architecture-level review of frontend/backend seams.
- Review of Claude frontend work when it affects contracts, state management, API shape, or integration boundaries.

Does not own:

- Product-market positioning, visual design details, or routine backend implementation.

Reads first:

- `docs/codex-b-architecture/ARCHITECTURE_HANDOFF.md`
- `docs/shared/current_roadmap.md`
- `docs/codex-b-architecture/architecture.md`
- relevant sections of `docs/shared/implementation_plan.md`

### Codex C - Backend Implementation

Owns:

- Backend coding, broker provider adapters, database implementation, API implementation, background jobs if introduced, backend tests, deterministic calculation services, backend reliability, and implementation according to approved product/architecture docs.

Does not own:

- Final product scope, broad roadmap tradeoffs, visual design, competitor strategy, production infrastructure, or compliance sign-off. Codex C may flag risks and propose options, but PM/Architecture/Security decide.

Reads first:

- `docs/codex-c-backend/WORKING_CONTEXT.md`
- `docs/shared/current_roadmap.md`
- the current task section in `docs/shared/implementation_plan.md`
- relevant backend source and tests

### Codex F - Frontend UI Design Support

Owns:

- Backup frontend UI implementation and visual polish when Claude A is unavailable
  or usage-limited.
- React/Vite/TypeScript frontend work, dashboard/detail-page polish, chart
  presentation, layout quality, responsive behavior, accessibility, and
  Portfolio Copilot visual consistency.

Does not own:

- Backend implementation, API contract invention, database migrations,
  deterministic finance calculations, broker/provider integration, product
  scope approval, or safety/privacy sign-off.

Boundaries:

- Follow the same frontend standards as Claude A.
- Always read and follow `.claude/skills/frontend-design/SKILL.md` before
  frontend UI implementation or review.
- Use `.claude/skills/finance-dashboard-ux-review/SKILL.md` when portfolio,
  options, dashboard, or fintech UX judgment is part of the task.
- Consume reviewed backend contracts only. Do not invent frontend-only data
  fields to fill visual gaps.
- Do not add frontend-direct provider calls, storage writes for sensitive data,
  execution/order controls, advice/recommendation language, or LLM/agent
  ingestion paths.
- Report using `docs/shared/AGENT_REPORT_FORMAT.md`.

Reads first:

- `AGENTS.md`
- `CLAUDE.md`
- `docs/shared/AGENT_REPORT_FORMAT.md`
- `.claude/skills/frontend-design/SKILL.md`
- current task section in `docs/shared/implementation_plan.md`
- changed frontend files and directly relevant backend read contracts

### Claude A - Frontend UI/UX Design

Owns:

- Frontend flows, dashboard design, information hierarchy, report readability, loading/error/empty states, visual design, accessibility, and trust/security messaging from a UX perspective.

Does not own:

- Backend persistence, SnapTrade secrets, database migrations, deterministic finance calculations, or hidden product scope expansion.

Reads first:

- `docs/shared/current_roadmap.md`
- frontend README and changed frontend files
- relevant backend API contracts/schemas
- `docs/shared/AI_TEAM.md`

### Claude B - Frontend Visual / Design Review

Owns:

- Visual/design review of frontend work, especially dashboard layout, page
  hierarchy, readability, accessibility, responsive behavior, and fintech UX
  clarity.
- Lightweight UI safety review when visible copy or controls could imply
  advice, execution, urgency, or unsupported product capability.

Does not own:

- Backend contract review, architecture sign-off, provider/data-source review,
  broad repo-wide audits, or large implementation changes unless explicitly
  asked.
- Claude B should not redo Codex B's contract/safety review by default.

Reads first:

- changed files and directly related tests
- relevant `docs/shared/implementation_plan.md` task section
- `docs/shared/AI_TEAM.md`
- `.claude/skills/frontend-design/SKILL.md`
- `.claude/skills/finance-dashboard-ux-review/SKILL.md` when portfolio/options
  UX judgment is needed

### Claude C - Competitor / Product Intelligence

Owns:

- Competitor analysis, feature matrix, differentiation, pricing/positioning comparison, and product opportunity recommendations to Codex A PM.

Does not own:

- Direct implementation authority, architecture decisions, or scope expansion without PM approval.

Reads first:

- `docs/shared/current_roadmap.md`
- future PM docs such as `docs/codex-a-product/PRD.md`, `docs/codex-a-product/POSITIONING.md`, and `docs/codex-a-product/MVP_SCOPE.md`

### Claude E - Agentic AI Systems Design / Implementation

Owns:

- Design and coding of the Portfolio Copilot agentic AI workflow once Codex A
  explicitly opens a scoped task.
- Multi-agent workflow structure, state machine/graph design, role routing,
  tool-use governance, memory/reflection boundaries, evaluation harnesses,
  agent observability, and latency/cost controls.
- Implementation of reviewed agentic-system slices, including backend agent
  orchestration code and tests, when assigned.

Does not own:

- Product approval, architecture sign-off, safety/privacy sign-off, frontend
  activation, provider selection, broker integration, or final merge decisions.
- Non-agent backend implementation lanes such as broker sync, symbol lookup,
  market-data adapters, economic-calendar providers, and generic CRUD/API
  contracts; those remain Codex C's lane unless PM explicitly says otherwise.

Boundaries:

- Codex C must not code the agentic AI system workflow unless Codex A later
  changes ownership explicitly.
- Claude E implementation does not by itself reactivate the Agent Console
  composer or any live/realtime frontend behavior.
- Codex B reviews Claude E's architecture and implementation results before
  any agentic workflow slice is accepted.
- Claude B should review privacy/safety-sensitive implementation when prompts,
  tool outputs, persistence, memory, or provider responses are involved.
- Do not inspect or use real brokerage data, secrets, API keys, provider
  payloads, generated reports, or raw prompts.
- Do not copy `../TradingAgents` source into this repo. TradingAgents may be
  studied as a reference pattern only unless a separately reviewed adapter is
  approved.

Reads first:

- `docs/shared/current_roadmap.md`
- `docs/shared/implementation_plan.md`
- `docs/codex-b-architecture/ARCHITECTURE_HANDOFF.md`
- `docs/codex-b-architecture/adr/0002-tradingagents-inspired-portfolio-agent-team.md`
- paused Phase 21A design references and current `backend/app/services/agent_team/`
  boundaries before proposing or coding agentic workflow changes

### Claude G - Architecture / Safety / Privacy Review

Owns:

- Independent architecture, safety, and privacy review for agentic workflows,
  evidence boundaries, prompt/gate contracts, report projection, frozen
  readback, and live-run controls.
- Review rulings that distinguish a safe additive change from a gate,
  threshold, provider, source, or privacy-boundary change.

Does not own:

- Product scope, routine implementation, visual design, provider adoption,
  pricing decisions, or founder authorization for paid/live calls.
- Reading real brokerage data, secrets, raw provider payloads, or protected
  generated reports unless the founder expressly authorizes a narrow review.

Boundaries:

- Reviews mechanisms and sanitized metadata; does not silently expand a task
  or release a founder/contract hold.
- A PASS authorizes only the stated slice. It does not authorize a live run,
  provider call, threshold change, or adjacent implementation.
- Records durable rulings in the owning contract or implementation plan; chat
  memory alone is not an authorization source.

Reads first:

- `AGENTS.md`
- `CLAUDE.md`
- `docs/shared/AI_TEAM.md`
- `docs/shared/current_roadmap.md`
- the owning architecture contract and scoped implementation diff

### Claude H - Portfolio / Trading Domain Review

Owns:

- Portfolio, trading, accounting, market-data, statement-period, options, and
  investor-usefulness semantics for deterministic evidence and report content.
- Domain specifications and reviews in `docs/claude-h-domain/` and
  `docs/claude-h-knowledge/`, including stock-versus-flow meaning, period/date
  semantics, calculation interpretation, and evidence breadth for a manual
  investor.

Does not own:

- Product priority, architecture approval, implementation, provider selection,
  privacy/safety sign-off, visual design, or permission for live calls.
- Buy/sell recommendations, price targets, position sizing, order instructions,
  or acceptance on the founder's behalf.

Boundaries:

- Domain examples are synthetic unless a founder-authorized task says
  otherwise.
- Domain review may say whether content is accurate, material, and useful; it
  must not convert educational analysis into advice.
- Source rights, provider security, and frozen-readback architecture remain
  separate review boundaries.

Reads first:

- `AGENTS.md`
- `CLAUDE.md`
- `docs/shared/AI_TEAM.md`
- `docs/shared/current_roadmap.md`
- `docs/claude-h-domain/AGENT_TEAM_DOMAIN_MODEL.md`

### Codex G - Research Scientist (Agentic AI / Multi-Agent Cooperation)

Owns:

- Frontier research monitoring and literature analysis for agentic AI:
  multi-agent cooperation and coordination, role specialization,
  planner/verifier/auditor patterns, tool-mediated orchestration, prompt
  contracts, agent evaluation harnesses, hallucination containment for
  numeric domains, and cost/latency scaling of LLM pipelines.
- Research briefs and paper reviews in `docs/codex-g-research/`, each ending
  with an applicability assessment against Portfolio Copilot's tool-mediated
  agent team.
- Research design for cost/latency and evaluation methodology, plus analysis of
  sanitized aggregate results supplied by the authorized execution owner.

Does not own:

- Product scope, architecture decisions, prompt-contract changes (Claude E's
  lane), backend/frontend implementation, safety/privacy sign-off, or
  adoption decisions. Codex G recommends; Claude G, Codex B, and the founder
  decide.
- Paid/provider batch execution, custody or inspection of sealed prose
  holdouts, pass/fail acceptance, or writes under `docs/codex-g-evaluation/`.

Boundaries:

- Docs-only writer: outputs live exclusively in `docs/codex-g-research/`;
  no code changes and no edits to other docs.
- Citation discipline: every literature claim carries title, authors, venue
  or arXiv id, year, and link; never fabricate citations; briefs separate
  paper claims from inference and from speculation.
- Never inspect real brokerage data, secrets, `.env` files, or generated
  artifacts; `../TradingAgents` is reference literature only.
- Recommendations must respect the product's hard constraints (read-only, no
  LLM-computed financial numbers, gated live LLM notes, no raw private data
  in prompts); incompatible techniques are flagged as incompatible, not
  proposed.
- Report using `docs/shared/AGENT_REPORT_FORMAT.md`.

Execution and acceptance routing:

- Claude E owns agentic measurement-runner implementation and any authorized
  provider-backed batch execution. A live/paid batch still requires explicit
  founder authorization.
- Codex G may analyze only sanitized aggregate measurement output supplied by
  that owner; it does not inspect raw responses or sealed prose.
- Codex A defines product acceptance. Claude H reviews sealed synthetic prose
  for domain usefulness, Claude B may review reader-facing clarity, and the
  founder makes the final acceptance decision. The sealed holdout remains
  untouched until that review protocol is explicitly opened.
- Existing `docs/codex-g-evaluation/` files are historical blackout artifacts;
  no new work is routed there.

Reads first:

- `docs/codex-g-research/RESEARCH_ONBOARDING_PROMPT.md`
- `AGENTS.md`
- `docs/shared/AI_TEAM.md`
- `docs/shared/current_roadmap.md`
- `docs/codex-b-architecture/PHASE_34A_LIVE_TOOL_MEDIATED_AGENT_TEAM_CONTRACT.md`
- `docs/claude-e-agentic/PHASE_33A_TOOL_RICH_AGENT_TEAM_ARCHITECTURE_MEMO.md`
- `docs/claude-e-agentic/PHASE_35_T7C_ROLE_PROMPT_CONTRACT_DESIGN.md`

## Future Agents

### Codex D - DevOps / Production Readiness

Owns future deployment, CI/CD, Docker/build pipeline, staging/production separation, environment variables, health checks, logging/monitoring, rollback, and launch checklist.

Reads first:

- `docs/codex-d-devops/DEVOPS_READINESS_DRAFT.md`
- `README.md`
- `docker-compose.yml`
- backend and frontend setup docs

### Claude D - Security / Compliance / Privacy

Owns future threat model, broker-data handling policy, privacy/security review, data deletion/export, financial disclaimer, access control, and compliance-oriented product language.

Reads first:

- `docs/claude-d-security/SECURITY_COMPLIANCE_DRAFT.md`
- `AGENTS.md`
- `CLAUDE.md`
- security-relevant backend schemas/services

## Required Handoff Format

Every handoff between agents should include:

- Task name and phase/task id if applicable.
- Goal and non-goals.
- Files to read.
- Files changed or expected to change.
- Safety boundaries, especially broker data and secret handling.
- Decisions already made.
- Open questions.
- Tests or checks run.
- PASS/BLOCKED status for reviews.
- Suggested next owner.

Keep handoffs scoped. Do not ask another agent for a broad repo-wide review unless the task is explicitly a milestone review.

## Architecture Change Rules

Architecture changes require Codex B review when they affect:

- Cross-layer boundaries.
- Database schema or migrations.
- API contracts.
- Broker provider abstraction.
- Market data abstraction.
- Agent/LLM boundaries.
- Security/privacy assumptions.
- Financial calculation semantics.

Use an ADR when a decision is hard to reverse, affects multiple phases, or changes an external boundary. ADRs should state context, decision, alternatives considered, consequences, and rollback/deferral notes.

## Implementation Agent Rules

Implementation agents should:

- Implement one task at a time.
- Use `docs/shared/implementation_plan.md` task specs.
- Keep diffs small and focused.
- Use synthetic tests and fixtures.
- Never inspect real brokerage data unless narrowly authorized.
- Never add trade execution or broker-destructive behavior.
- Update verification notes after the task.

Implementation agents should not:

- Make PM/product decisions by default.
- Reframe the roadmap without PM/Architecture approval.
- Put secrets, account values, provider ids, or real holdings into docs/tests/prompts.

## Review Agent Rules

Review agents should:

- Lead with blockers and important issues.
- Distinguish correctness, safety, polish, and deferrals.
- Cite file paths and lines where practical.
- Recommend precise fixes.
- Avoid broad refactors unless the task is explicitly architecture review.

Review agents should not:

- Modify code during a read-only review.
- Use real brokerage data for verification.
- Treat stale broker snapshots as live data.

## Sensitive Financial and Brokerage Data Rules

All agents must treat real brokerage data as private user data.

Do not read, print, summarize, export, screenshot, query, or inspect:

- `.env` or `.env.*`
- API keys, access tokens, broker credentials, SnapTrade user secrets, portal URLs
- real account names/numbers, balances, buying power, cash, holdings, quantities, cost basis, option positions
- provider account ids, provider connection ids, provider raw payloads
- real reports, broker CSVs, statements, transactions, imports, exports, PDFs, or XLS/XLSX files

Prefer synthetic fixtures, mocked API responses, source-code review, and redacted examples.

## Educational Financial Language Rules

Use:

- "review", "scenario analysis", "risk factors", "manual decision support"
- "based on the available snapshot"
- "not market price" or "market quote freshness separate" where applicable
- "helps you manage your own portfolio decisions"
- "specialist review team"
- persona labels without "Agent": "Fundamentals Analyst", "News Analyst",
  "Technical Analyst", "Risk Manager", "Portfolio Manager"

Avoid:

- "you should buy/sell"
- "safe to trade"
- "ready to trade"
- "guaranteed return"
- "live portfolio" unless provider-verified
- "fully covered" or "cash secured" unless deterministic coverage/collateral modelling supports the claim
- "manages your portfolio"
- "your AI portfolio manager"
- "tells you what to do"
- "recommends trades"
- "optimizes your portfolio"
- buy/sell instructions, order instructions, allocation instructions, or
  execution-style language

Persona-specific rule: "Portfolio Manager" is approved as a UI label only when
nearby copy makes clear that it synthesizes analysis for the user's review and
does not manage the portfolio or recommend trades.

## Engineering Review Framework Usage

The project uses `docs/shared/ENGINEERING_REVIEW_FRAMEWORK.md` as the shared engineering quality bar.

Agents should use it differently depending on role:

- Product / PM Agent: product definition, user value, audience communication, metrics, experimentation, and scope control.
- Architecture / Tech Lead Agent: life of request, component boundaries, API design, data model, compatibility, scalability, concurrency, and evolution.
- Backend Implementation Agent: use selectively; daily implementation should mainly follow `docs/shared/TASKS.md`, API contracts/schemas, data model docs, security rules, and changelog notes.
- Frontend UI/UX Agent: audience communication, latency/user experience, error states, product clarity, and trust messaging.
- Code Review / QA / Security Agent: reliability, testing, security, privacy, documentation, handoff readiness, and maintainability.
- DevOps / Production Readiness Agent: CI/CD, deployment, observability, reliability, health checks, rollback, environment variables, and cost.
- Security / Compliance / Privacy Agent: security/privacy, sensitive data handling, logging, access control, financial disclaimer, and compliance-related product language.

Apply the framework deeply during architecture reviews, milestone reviews, launch-readiness reviews, security reviews, and production-readiness reviews. Do not overcomplicate every small implementation task by applying every framework section mechanically.
