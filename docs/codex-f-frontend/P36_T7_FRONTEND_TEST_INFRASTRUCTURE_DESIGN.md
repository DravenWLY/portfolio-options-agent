# P36-T7 Frontend Test Infrastructure Design

## Purpose

Add the smallest unit-test setup that proves the Reports reader binds the manual
retry control to the backend-owned `agent_team_retry_eligible` field by strict
identity. This is a future implementation slice; it does not change the reader
contract or replace the required synthetic full-stack smoke.

## Minimal Tooling

Add these frontend development dependencies:

- `vitest` as the runner and assertion API;
- `jsdom` as the DOM environment;
- `@testing-library/react` for accessible React rendering and queries.

Do not add a browser runner, network mocking library, or visual-regression
service. The contract is pure reader behavior and needs no API, provider, or
stack access.

Add one focused script to `frontend/package.json`:

    "test": "vitest run"

Use a small `frontend/vitest.config.ts` with `environment: "jsdom"`, a
`src/**/*.test.{ts,tsx}` include pattern, and no global setup file unless a
future test needs one. Keep this separate from `vite.config.ts` so the dev
proxy and fixture-header behavior are unchanged.

## First Test

Create `frontend/src/components/reports/ReportDetail.test.tsx`. Render the
actual `ReportDetail` component with literal, private-safe synthetic
`ReportThreadRead` and `ReportThreadDetailRead` fixtures. The detail fixture
uses a non-null `agent_team_report` whose `role_sections` are empty, a non-null
safe `scope_metadata`, and no provider, account, source, or audit values.

The test varies only:

    agent_team_retry_eligible: true | false | null

Required assertions:

1. `true` renders one enabled `Try again` button.
2. `false` renders no `Try again` button.
3. `null` renders no `Try again` button.

Use role/name queries against the existing control. The test must not read or
construct `agent_summary` run status, provider status, unavailable reason, role
status, warning codes, coverage counts, or any other audit field to decide the
expected outcome. It proves that the reader's only retry input is the explicit
backend-owned boolean and that `null` is treated as false.

## Fixture Boundary

Fixtures live inline in the test or in a nearby
`frontend/src/components/reports/reportDetailTestFixtures.ts` helper if they
become repetitive. They are static literals and must remain synthetic-only:

- no HTTP calls, MSW, backend fixtures, local stack, or provider calls;
- no real report, account, brokerage, source, or generated-artifact data;
- no raw identifiers, payloads, prompts, traces, or financial values.

This test covers reader gating only. Synthetic full-stack smoke continues to
cover backend fixture activation, projection rendering, HTML inertness, and
responsive layout.

## Review And Rollout

Implement as an isolated frontend tooling change after the P36-T7 reader
checkpoint is committed or path-isolated. Run the new test plus typecheck,
lint, build, the Skyframe token guard, and `git diff --check`.

Codex B reviews the strict backend-field contract and fixture boundary. Claude
B then reviews the visible retry surface, including true/false/null states.
