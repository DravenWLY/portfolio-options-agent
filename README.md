# Portfolio Copilot

Portfolio Copilot is a full-stack, read-only, portfolio-aware trade-review desk
for manual investment decisions. It helps a user understand what a proposed
stock, ETF, or basic options trade could change in their portfolio before they
act manually outside the app.

The product's guiding question is:

> What might a user be overlooking before acting manually?

This repository is an internal validation prototype, not a public or commercial
beta.

## What It Does

The application combines:

- read-only portfolio and account context;
- manual or CSV portfolio input, with a SnapTrade read-only sync foundation;
- stock/ETF and simple-options trade-intent review;
- deterministic portfolio and risk calculations;
- freshness, scope, provenance, and caveat handling;
- immutable saved evidence and historical report readback; and
- a bounded, role-separated Agent Team briefing path over approved structured
  evidence.

Covered calls and cash-secured puts are early options workflows because they
make collateral, assignment, payoff, and freshness limitations visible; they
are not the whole product identity.

## Prototype Boundary
Portfolio Copilot is manual decision support only, not investment, tax, or legal
advice, a trading bot, automated portfolio manager, stock picker, brokerage
dashboard, or order-execution platform. It does not place, cancel, modify, or
execute orders, perform destructive broker actions, store passwords, bypass MFA,
scrape broker sites, or call broker or market-data providers from browser code.

The backend owns financial calculations. Model or agent prose may explain
approved results and public evidence, but it must not invent metrics, replace
deterministic calculations, or become a trade instruction. Decisions outside the
app remain the user's responsibility.

Broker snapshot freshness and market quote freshness are separate concepts.
Current local demos use synthetic data and mock/offline providers by default.
They must not be described as live market data or real portfolio state.

## Demo

The synthetic seed and mock-default report flow make no broker, market-data,
public-evidence, LLM, or TradingAgents calls. This claim applies to the seeded
demo flow only; broader Docker startup behavior can be configured separately.

Current demo flow:

1. Select the seeded review account and scope.
2. Enter a proposed synthetic stock/ETF or simple-options trade.
3. Run the deterministic portfolio-backed review.
4. Save the reviewed evidence snapshot.
5. Open Reports and explicitly generate the Agent Team briefing.
6. Reopen the historical report and inspect its saved scope, freshness,
   deterministic facts, role-separated analysis, provenance, and caveats.

The current prototype requires explicit generation. The intended future workflow
is a single `Run Pre-Trade Check` action that freezes evidence, invokes bounded
specialist review, and presents the result in the same workspace. That workflow
is a target contract; the current demo retains intermediate routes.

## What the Prototype Demonstrates
The synthetic demo covers scope selection, proposed trade, deterministic review,
frozen evidence, bounded briefing, and historical report readback.

## Engineering Decisions

- **Deterministic-first calculations.** Python services own cash impact,
  collateral and exposure context, allocation and concentration analysis,
  scenario outputs, freshness classification, and risk-rule findings.
- **Frozen evidence.** Saved reports preserve generation-time scope, evidence,
  caveats, freshness, and deterministic summaries. Readback does not silently
  recompute from mutable current account state.
- **Separated report layers.** The deterministic `Calculated figures` layer is
  backend-owned. Specialist analysis may be unavailable or withheld; deterministic
  evidence may remain visible only as an explicitly labelled limited state.
  Deterministic-only output is not a completed Agent Team report and never
  silently substitutes for analysis the team did not perform.
- **Role boundaries.** The specialist team receives approved, role-specific
  evidence projections rather than raw broker payloads or unrestricted private
  account data.
- **Safe external seams.** Broker, market-data, public-evidence, and LLM
  integrations are adapter boundaries with mock or synthetic defaults and
  explicit opt-in gates for any external path.
- **Read-contract discipline.** Frontend surfaces consume backend-owned fields;
  they do not calculate financial metrics or infer report scope from mutable UI
  state.
- **Historical reproducibility.** Reports are read from their saved evidence
  package and retain provenance and timestamps for later inspection.

## Architecture

```mermaid
flowchart LR
    U[Manual investor] --> UI[React and TypeScript workspace]
    UI --> API[FastAPI API]
    API --> PORT[Portfolio system of record]
    PORT --> DB[(PostgreSQL)]
    API --> REVIEW[Deterministic trade and risk engine]
    REVIEW --> EVIDENCE[Frozen evidence package]
    EVIDENCE --> TEAM[Bounded role-separated Agent Team]
    TEAM --> REPORT[Saved report artifact]
    EVIDENCE --> REPORT
    REPORT --> UI
    API --> BROKER[Read-only broker or manual/CSV adapters]
    API --> MARKET[Provider-neutral market-data boundary]
```

TradingAgents is an architectural reference for optional public ticker/company
research. It remains a separate repository. This project does not modify it,
copy its source, vendor it, or use it as the portfolio-aware decision engine.

## Tech Stack

- Python 3.11+
- FastAPI and Uvicorn
- SQLAlchemy and Alembic
- PostgreSQL
- pytest with synthetic, mocked default tests
- React 18 and TypeScript
- Vite and React Router
- Vitest and Testing Library for focused frontend tests
- Docker Compose for the local full stack

Live LLM SDKs are optional. The normal application and default test suite do not
require provider credentials; the local stack defaults to mock/offline behavior.
Live provider testing is separately authorized.

## Run Locally

Keep `.env` private. Start from the committed placeholder template:

```bash
cp .env.example .env
```

Review the local placeholder values in `.env`; do not add real credentials or
private account data to git, prompts, logs, screenshots, or reports. Start the
full stack with:

```bash
docker compose up --build -d
```

Open `http://localhost:5173`.

To load the reproducible synthetic Golden Path demo, run:

```bash
docker compose exec backend python3 scripts/manual/seed_golden_path_demo.py --apply --reset-saved-outputs
```

Then use the seeded local user to exercise one stock/ETF flow and one
cash-secured-put flow through Trade Review and Reports. The seed is local-only,
idempotent, synthetic, and does not make broker, market-data, EDGAR, LLM,
TradingAgents, or other external calls.

Stop the stack with:

```bash
docker compose down
```

This keeps the local PostgreSQL volume. Use `docker compose down -v` only when
you intentionally want to delete local database state.

## Validation

Backend tests:

```bash
cd backend
./.venv/bin/python -m pytest
./.venv/bin/alembic current
```

Frontend checks:

```bash
cd frontend
npm run typecheck
npm run lint
npm run build
```

The default test suite is synthetic and excludes external or slow tests. Live
provider smoke tests, if separately authorized, are not part of the default
validation command.

## Current Status And Roadmap

Working prototype capabilities include:

- PostgreSQL-backed users and multi-account portfolio foundations;
- cash, stock/ETF, option-contract, and option-position storage;
- read-only broker foundations, freshness warnings, manual entry, and CSV
  fallback;
- deterministic stock/ETF and simple-options review services;
- saved evidence artifacts with generation-time scope and historical Reports
  readback; and
- a five-role, role-separated Agent Team briefing boundary over approved
  evidence projections, with mock/default behavior and provider gates.

The prototype still has important limitations:

- the current demo uses synthetic data rather than a production data service;
- official current market-quote coverage is not a production dependency;
- the one-action Pre-Trade Check orchestration remains the target workflow and
  the interactive Agent Console composer remains disabled; and
- broader public evidence, real-time streaming, advanced options strategies,
  production authentication, billing, and deployment are not included.

Near-term roadmap: make the saved-review path useful, safe, and reproducible
before expanding providers or surface area.

1. Keep portfolio, account scope, deterministic review, and frozen report
   contracts stable.
2. Close the one-action Pre-Trade Check command and same-workspace report path.
3. Validate bounded specialist analysis on approved evidence with explicit
   provider, privacy, source-rights, and cost gates.
4. Improve the frontend only over stable reviewed read contracts.
5. Revisit production market data, richer public evidence, realtime behavior,
   and commercial packaging only after the internal report loop is useful and
   safe.

## Safety And Privacy

Do not commit or expose:

- API keys, access tokens, broker credentials, or private configuration;
- real holdings, balances, positions, transactions, reports, or broker files;
- raw provider payloads, account identifiers, prompts, traces, or secrets; or
- private account values and thresholds in agent prompts by default.

## Documentation

- [Documentation map](docs/README.md)
- [Current roadmap](docs/shared/current_roadmap.md)
- [Product requirements](docs/codex-a-product/PRD.md)
- [Architecture reference](docs/codex-b-architecture/architecture.md)
- [Implementation plan](docs/shared/implementation_plan.md)
- [Golden Path demo script](docs/shared/PHASE_30B_FOUNDER_DEMO_SCRIPT.md)
- [Backend working context](docs/codex-c-backend/WORKING_CONTEXT.md)
