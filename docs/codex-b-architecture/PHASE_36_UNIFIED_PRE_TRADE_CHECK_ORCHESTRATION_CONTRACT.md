# Phase 36 Unified Pre-Trade Check Orchestration Contract

**Status:** approved for implementation sequencing; Codex A product gate PASS;
Claude G architecture/safety gate PASS
**Owner:** Codex B
**Date:** 2026-08-05
**Product authority:**
`docs/codex-a-product/UNIFIED_PRE_TRADE_REVIEW_WORKFLOW_DECISION.md`

## 1. Purpose

This contract turns the approved one-action workflow into a backend-owned,
idempotent orchestration boundary:

`select scope + enter proposed trade -> Run Pre-Trade Check -> read the specialist report in the same workspace`

It defines command admission, durable state, evidence freeze, specialist
dispatch, persistence, polling, readback, retry, and migration. It does not
authorize implementation.

The following remain independent and must not be modified by this work:

- Phase 36 Track 2 evidence-content work;
- normalized event carriers;
- REQUEST-4/5;
- Track 3a event-slot work;
- current-quote and EOD-freshness work; and
- cost-per-report measurement design.

## 2. Binding Architecture Decision

One backend command owns the normal workflow. The frontend never chains the
legacy preview, source-save, report-create, evidence-prepare, and explicit
generation routes itself.

The command composes existing reviewed services behind a new orchestration
boundary. It does not merge their trust boundaries:

1. deterministic calculations remain backend-owned;
2. saved evidence is validated and frozen before specialist dispatch;
3. provider calls receive only approved role-scoped evidence and tools;
4. every role output passes its existing validation and output-safety gates;
5. saved readback consumes only the frozen artifact; and
6. Reports remains a library/readback surface, not a generation surface.

The existing app-owned runner remains the orchestration engine. This contract
does not introduce LangGraph, MCP, WebSocket, TradingAgents runtime, a new
provider, or a new source. A separately reviewed additive model-selection
proposal, if approved, attaches only to this single Pre-Trade Check command as
defined by `PHASE_36_T7_UI_MODEL_SELECTION_AND_GENERATION_CONTRACT.md`; it does
not restore generation controls to Reports or alter this orchestration's
evidence, retry, progress, or safety boundaries.

## 3. Current-To-Target Gap Map

| Concern | Current implementation | Target contract | Gap |
| --- | --- | --- | --- |
| User command | Trade Review preview is separate from report creation and generation. | One `Run Pre-Trade Check` command. | New command and coordinator required. |
| Deterministic review | `/trade-reviews/portfolio-preview` calculates and stores a safe `SavedReviewSource`. | Same calculation boundary, invoked inside the command. | Compose without exposing the intermediate save action. |
| Report shell | `/reports/from-trade-review` creates a completed thread and source artifact. | Reserve one running report/thread before background work. | Shell and terminal status must be separated. |
| Public evidence | `/reports/{thread_id}/prepare-evidence` is a separate action. | Evidence preparation runs automatically and freezes once. | Move behind coordinator; preserve idempotent freeze. |
| Generation | `/reports/{thread_id}/agent-team-report` is explicitly invoked from Reports. | Dispatch follows a valid freeze automatically. | Remove normal frontend use; retain temporary compatibility route. |
| Evidence readiness | Current tool-mediated gate can refuse the whole run when required public lanes are unavailable. | Missing, stale, analysis-only, or actionability-blocked evidence does not by itself suppress the whole specialist workflow. | Split hard construction/privacy failures from role-local evidence gaps. |
| Partial roles | The existing runner can produce partial summaries, but the route returns only after generation. | Every expected section terminates as validated content or neutral absence. | Add durable checkpoints and reader-safe terminal projection. |
| Progress | No unified durable progress read exists. | Three whole-run phases through ordinary GET polling. | Add dedicated safe projection; never expose generic run/step reads. |
| Retry | Detail read exposes a strict provider-outage retry boolean; generation reuses the thread. | Retry stays on the same run/report and exact frozen evidence. | Add stable retry command, evidence digest check, and attempt checkpoint. |
| Idempotency | UI single-flight exists, but no command-level durable idempotency contract exists. | Same command/key returns the same active run; equivalent active commands cannot duplicate. | Add database uniqueness and opaque digests. |
| Persistence recovery | Report JSON is updated at evidence and final-summary commits; no unified recovery state exists. | Milestones are durable and final artifact/status commit atomically. | Add run lease/checkpoint and read-safe save state. |
| Reader | Reports detail is frozen and private-safe, but generation controls still exist there. | Same-workspace result first; Reports history/readback only. | Unified workspace plus Reports cleanup. |
| Agent Console | Separate read-only preview route and UI remain. | Fold the reader experience into Pre-Trade Check; composer remains disabled. | Hide/redirect normal navigation; preserve internal regression route temporarily. |

## 4. Conceptual Command Contract

### 4.1 Route

Target route:

`POST /users/{user_id}/pre-trade-checks`

The existing authentication/local-user boundary supplies the acting user. The
backend must resolve every scope and account reference under that user. A
reference owned by another user is treated as not found; the response must not
confirm its existence.

### 4.2 Input

The request body reuses the validated semantics of
`TradeReviewPortfolioPreviewRequest`:

- `supported_flow`;
- stock/ETF symbol, hypothetical quantity, and price assumption when applicable;
- one supported option leg when applicable;
- `portfolio_context_selection`; and
- `review_account_selection`.

The client may not supply:

- report title, status, role state, provider, model, prompt version, gate state,
  retry permission, source payload, calculated value, or artifact field;
- account, broker, or provider database identifiers; or
- holdings, positions, balances, account values, thresholds, prompts, traces,
  credentials, or raw payloads.

The hypothetical quantity and price are command inputs for deterministic
calculation. They do not become generic run output, logs, prompts, report
metadata, or new saved-artifact fields under this contract.

### 4.3 Idempotency

`Idempotency-Key` is required. It is an opaque client-generated value with a
strict length/character contract. The raw key is never logged, returned, or
persisted. The backend stores only a keyed digest.

The backend also derives a user-scoped keyed digest over the canonical validated
command. A plain hash is forbidden because low-entropy trade inputs could be
enumerated. The digest key is backend-only and is never persisted with the run.

Database constraints must enforce both:

1. one result for `(user, idempotency-key digest)`; and
2. at most one nonterminal run for `(user, active-command digest)`.

Behavior:

- same key plus same command: return the existing run and its current state;
- same key plus a different command: `409` with a static conflict response;
- different key plus an equivalent active command: return the existing active
  run without creating another shell or provider attempt;
- different key plus an equivalent terminal command: apply section 4.4 before
  admitting a new run; and
- concurrent submissions are serialized by the database constraint/lock, not
  by frontend state alone.

### 4.4 Equivalent Terminal Resubmission Suppression

A new idempotency key is not evidence of a meaningful review change. It must
not bypass a non-retryable content-withheld result.

The backend derives a separate user-scoped keyed `review_basis_digest`. It is
not the idempotency-key digest or the active-command digest. It covers:

- the canonical validated proposed trade;
- the selected scope and review-account selectors;
- any comparable frozen-evidence or selected source/snapshot version that is
  available during admission without a source fetch; and
- the approved evidence-contract, analyst-prompt, and gate-version bundle.

The digest is backend-only. Its source values, the digest key, and the digest
itself are absent from reader APIs, logs, prompts, provider payloads, and saved
report prose. If a new evidence/source version cannot be established without
acquisition, the backend must not perform source or provider work merely to
bypass suppression; the prior basis remains equivalent until another listed
condition changes or the cooldown expires.

Suppression activates when a terminal run contains an internal non-retryable
content withhold from role or synthesis output-safety, privacy, evidence,
contract, or content validation. It applies whether the reader projection is
`unavailable` or `partial`. It does not activate for pre-freeze preparation
failure, provider outage/timeout, a normally completed report, or persistence
recovery. The internal activation reason is closed backend state and is never a
reader field.

Admission order is binding:

1. same idempotency key follows section 4.3;
2. an equivalent active command returns the active run;
3. a different key with an equivalent terminal `review_basis_digest` and an
   active content-withhold suppression returns the existing run, thread, and
   report without creating a shell or making a provider call; and
4. only an unsuppressed command may create a new run.

The suppressed response uses the ordinary safe command/read projection with
`reused_existing_run=true` and HTTP `200`, because no new background work was
accepted. It exposes no suppression flag, withheld status, gate cause, provider
quota, model identity, cooldown, version comparison, or diagnostic. The
workspace may say only that the existing report is unchanged and remains
available to read. It must not describe suppression as a trade, safety, quality,
or eligibility judgment.

A later explicit command becomes eligible only when at least one backend-
verified condition changes:

- the canonical proposed trade or selected scope;
- the comparable frozen-evidence or source/snapshot version;
- the approved evidence-contract, prompt, or gate version; or
- a bounded backend-owned cooldown expires.

Changing only the idempotency key, request timestamp, client session, or display
copy is never sufficient. Cooldown duration and all suppression metadata remain
backend policy. Database state must preserve the prior result and suppression
decision across process restart and concurrent submissions.

### 4.5 Admission And Spend Preflight

Before a provider call, and before accepting a new run where the condition is
already knowable, the backend checks:

- request shape and supported flow;
- user, scope, and selected-account ownership;
- feature permission and entitlement;
- known quota/allowance availability;
- backend provider configuration availability;
- forbidden-field and privacy projection rules; and
- ability to create the idempotent shell.

Invalid input, cross-user scope, known entitlement/quota refusal, or a hard
privacy failure produces no provider call. Static reader-safe errors are used;
provider names, gate names, quota internals, and traces are not returned.

The click authorizes one bounded specialist attempt. It does not authorize an
overage charge. Any future direct overage requires a separate product and
contract decision.

### 4.6 Accepted Response

An accepted command returns `202` and a dedicated safe projection containing
only:

- opaque `run_reference` (`ptrun_...`);
- opaque `thread_reference` (`rptth_...`);
- reserved `report_reference` (`svrev_...`);
- reader phase, initially `preparing_review`;
- `progress_url` and `report_url`;
- `reused_existing_run`; and
- monotonic `revision` plus `updated_at`.

It does not return database IDs, generic `AgentRunRead`, input snapshots,
provider/model fields, step records, errors, gate codes, or spend telemetry.

## 5. Persistence And Ownership Model

### 5.1 Reuse Existing Spine

The target reuses:

- `ReportThread` as the durable report shell and saved-artifact owner;
- `AgentRun` as the internal orchestration record; and
- `AgentStep` as an internal milestone/attempt ledger.

No generic run or step schema is exposed to the frontend. New dedicated command
and progress schemas project only approved fields.

Minimum future persistence additions are:

- opaque run/thread references;
- keyed idempotency and active-command digests with database uniqueness;
- keyed review-basis digest, closed content-withhold suppression marker, and
  bounded suppression expiry used only by command admission;
- internal orchestration state and reader phase;
- monotonic revision;
- worker lease/expiry and recovery timestamps;
- evidence-frozen marker plus backend digest;
- bounded provider-attempt count; and
- terminal outcome and save state.

The generic `input_snapshot_json`, `output_snapshot_json`, and `error` fields
must not become unvalidated storage. Any use by this workflow requires a strict
Pre-Trade Check internal schema. They must not contain raw account state,
provider payloads, prompts, rejected prose, credentials, or trace text.

The command's hypothetical trade values may exist only in a private work item
until deterministic construction succeeds. They are deleted or replaced by the
keyed command digest when the safe deterministic source freezes. They are never
available through an API or LLM boundary.

### 5.2 Frozen Artifact Authority

The saved artifact remains the readback authority for:

- generation-time safe trade-intent summary;
- scope and review-account state;
- deterministic findings;
- frozen public evidence and source provenance;
- freshness and caveats;
- validated specialist sections;
- synthesis when safely available; and
- exact safe tool/provider provenance already approved by existing contracts.

Evidence fields are immutable after the evidence-freeze commit. Analysis
checkpoints may append validated terminal role results, but no accepted role
result may be replaced. Historical artifacts are never migrated, backfilled,
recomposed, or refetched on read.

## 6. Internal State And Reader Projection

Internal states are not reader vocabulary.

| Internal state | Reader phase | Provider allowed? | Required durable result |
| --- | --- | --- | --- |
| `accepted` / `preparing_deterministic` | `preparing_review` | No | Shell/run identity and command digests. |
| `preparing_evidence` | `preparing_review` | Source calls only where already approved | Validated deterministic source or preparation failure. |
| `evidence_frozen` | `preparing_review` | Not yet | Immutable evidence marker and digest. |
| `specialists_running` | `specialists_reviewing` | Yes, within existing budgets | Attempt ledger plus validated or neutral role terminals. |
| `synthesis_running` | `finalizing_report` | Yes, only existing PM path | Validated synthesis or neutral absence. |
| `finalizing` | `finalizing_report` | No | Final artifact validation and atomic save. |
| `completed` | `terminal` | No | Saved complete report. |
| `partial` | `terminal` | No | Saved report with at least one validated section and neutral absences. |
| `provider_unavailable` | `terminal` | No | Frozen evidence, neutral sections, strict retry decision. |
| `content_withheld` | `terminal` | No | No rejected prose; neutral reader projection; retry false. |
| `preparation_failed` | `terminal` | No | No dispatch; correction/retry state in workspace. |
| `persistence_recovery_required` | `finalizing_report` | No | Durable validated checkpoints; save not claimed. |

Allowed transitions are forward-only except a backend-approved provider retry:

`provider_unavailable -> specialists_running -> synthesis_running/finalizing -> terminal`

That retry does not return to deterministic or evidence preparation.

## 7. Transaction And Recovery Boundaries

### 7.1 Admission Transaction

In one transaction:

1. enforce user ownership and idempotency constraints;
2. create the internal run and report shell with reserved opaque references;
3. record `preparing_review`; and
4. commit before work that may outlive the request.

If this transaction fails, no accepted response is returned.

### 7.2 Deterministic Construction

Deterministic calculations use the transient validated command and backend
resolved scope. No frontend calculation is permitted. The safe
`SavedReviewSource` projection is validated before commit.

If the process is interrupted before the safe source commits, no provider call
may occur. A repeated identical command may resume the same shell using the
same submitted command; it does not silently substitute a different scope.

### 7.3 Evidence Acquisition And Freeze

Approved source acquisition occurs outside a long database transaction. A
worker lease prevents concurrent builders. The assembled package crosses the
existing privacy, source-rights, and frozen-artifact validators.

One short transaction then:

- verifies the run is still in the expected state;
- writes the deterministic/public evidence package;
- records its backend digest and freeze timestamp; and
- advances to `evidence_frozen`.

If the artifact already carries a frozen package, preparation returns that
package and never refetches or replaces it.

Missing, stale, analysis-only, or actionability-blocked evidence is represented
honestly and may produce role-local neutral terminals. Only malformed evidence,
privacy/safety failure, contract failure, or inability to construct a valid
frozen package prevents all specialist dispatch.

### 7.4 Specialist Attempts

Before each provider call, a short transaction records that the bounded attempt
has started. After the response arrives, output is validated before any prose is
persisted. A second transaction stores only validated content or a closed neutral
terminal outcome.

If a worker dies after recording attempt start but before storing a response,
recovery treats the attempt as consumed and terminates that section neutrally.
It does not make an unrecorded replacement call. This closes the duplicate-spend
window.

Role checkpoints are keyed by stable role key, not completion order. They expose
no per-role runtime state to the reader.

### 7.5 Synthesis

Synthesis starts only after every expected specialist role has a terminal
checkpoint. It consumes only accepted role content and approved frozen evidence.
Failure retains the role sections and records a neutral synthesis absence. A
deterministic template is never labelled as specialist-authored synthesis.

### 7.6 Finalization

Final artifact validation, artifact write, report-thread terminal status, run
terminal status, save state, and revision advance commit atomically.

If commit acknowledgment is lost, GET status reads the database marker and does
not regenerate. If final persistence fails, the run remains
`persistence_recovery_required`; provider calls do not repeat. Recovery retries
only artifact validation/write from already validated durable checkpoints.

The reader must never show `saved=true` or a saved-report link before this
transaction commits.

## 8. Background Execution

The implementation uses an app-owned database-backed worker/claim seam. It may
run in the backend process for the first local slice, but durable rows, leases,
and idempotent recovery remain authoritative. FastAPI `BackgroundTasks` or an
in-memory task alone is not sufficient authority.

Workers claim eligible runs with row locking/skip-locked semantics and an expiry
lease. Restart recovery may reclaim expired pre-provider work. It may not repeat
a provider attempt already marked started.

No new orchestration framework or message broker is required by this contract.

## 9. Progress And Read Contract

### 9.1 Polling First

Target route:

`GET /users/{user_id}/pre-trade-checks/{run_reference}`

Ordinary GET polling is sufficient for the first slice. The response uses a
monotonic revision and may support `ETag`/conditional GET. A one- or two-second
poll interval is adequate for the three coarse phases.

SSE may later transport this exact projection. It must not introduce new event
content or become required for correctness. WebSocket is out of scope. Raw
model-token streaming is permanently prohibited on every transport.

### 9.2 Safe Progress Projection

The progress read may contain only:

- run, thread, and report references;
- whole-run phase;
- terminal report status when available;
- save state: `saving`, `saved`, or `not_saved`;
- fixed expected specialist section projections;
- synthesis projection;
- high-importance deterministic evidence after freeze;
- detailed safe scope/source/provenance links or projections;
- strict backend-owned retry boolean;
- revision and timestamps; and
- static reader-safe correction/retry text.

It must not contain:

- `AgentRunRead`, `AgentStepRead`, raw statuses, step keys, attempt counts, error
  objects, provider/model fields, quota internals, token/cost values, or leases;
- gate names/codes/outcomes, validation diagnostics, rejected prose, prompts,
  traces, chain-of-thought, source payloads, or raw evidence; or
- account/broker/provider IDs, raw holdings/positions/quantities, balances,
  account values, thresholds, or secrets.

### 9.3 Specialist Sections

The response always projects the fixed expected roles in reviewed display order.
Each section is one of:

- `pending`: expected section name only, no diagnostic;
- `available`: validated reader-visible markdown; or
- `not_included`: one backend-owned neutral sentence, no cause detail.

The frontend never derives a role state from warnings, provider status, run
status, or missing fields. It renders markdown with raw HTML disabled.

The first implementation may publish validated sections progressively only
after their durable checkpoint commits. It may instead keep them pending until
terminal finalization. It must never stream raw model tokens or unvalidated
content.

### 9.4 Terminal Report Status

Internal terminal outcomes map to the reader as follows:

| Internal outcome | Reader/library status | Reader behavior |
| --- | --- | --- |
| all expected content valid | `complete` | Render report and evidence. |
| some validated content | `partial` | Render available sections and neutral absences. |
| provider unavailable with no validated sections | `unavailable` | Neutral unavailable report; retry only from backend boolean. |
| content withheld with no validated sections | `unavailable` | Same neutral surface; do not disclose gate cause. |
| preparation failure before evidence freeze | no library report | Keep same-workspace correction state; no empty report listing. |
| persistence recovery pending | no saved claim | Keep finalizing/recovery surface until saved or terminally not saved. |

Provider unavailability and content withholding deliberately share the neutral
`unavailable` reader language. Retry may be present for a provider outage and
is absent for content withholding, so the affordance creates a limited indirect
distinction. Codex A accepts that residual distinction. The reader still must
not expose a raw gate cause, rejected prose, validation code, provider
diagnostic, or a distinct content-withheld status. Retry absence alone must not
be described as a content or safety judgment.

### 9.5 Accepted Residual Disclosure Channels Register

This is the single authoritative register of accepted residual disclosure
channels for the orchestration/read contract. An entry records a limited
reader-observable distinction that remains after lossy projection. Acceptance
is not precedent for adding another channel silently.

| Channel | Observable distinction | Accepted boundary |
| --- | --- | --- |
| Retry affordance on `unavailable` | Provider unavailability may show retry while content withholding does not. | Accepted by Codex A in section 9.4. Both outcomes retain neutral `unavailable` language; no cause, code, diagnostic, or rejected content is exposed. |
| Equivalent resubmission on `partial` | A fresh submission may start a new run for an ordinary partial result, while section 4.4 returns the existing report immediately when the partial result contains a content withhold. | Accepted as a necessary consequence of preventing key rotation from bypassing a non-retryable content outcome. The response exposes only the existing safe report projection and never names suppression or withholding. |
| Lexicographic sentence selection for equal resolved-fact sets | When redundant validated atoms resolve to the same function and fact signature, section 6.1 composition retains the lexicographically smallest rendered sentence. Repeated generation could therefore reveal which of two otherwise valid phrasings sorts first. | Accepted as the deterministic alternative to model-controlled parsed-order preference. The reader sees only the selected validated sentence, never the rejected candidate, comparison, or selection reason. |

Any future mechanism whose reader-visible behavior differs for a content
withhold versus provider unavailability must be added to this register before
implementation. Claude G and Codex A must re-review the complete register as a
set, including cumulative inference risk, rather than judging only the new
channel in isolation.

## 10. Retry Contract

Target route:

`POST /users/{user_id}/pre-trade-checks/{run_reference}/retry`

Retry requires its own idempotency key and is permitted only when the backend
strictly classifies the previous terminal as provider outage/timeout after a
valid evidence freeze. The current three-conjunct retry invariant remains the
minimum precedent; it must not collapse to `run_status == failed` or widen
without re-review.

A permitted retry:

- keeps the same run, thread, report, and artifact references;
- verifies the frozen evidence marker and digest byte-for-byte;
- increments only an internal bounded provider-attempt ledger;
- does not recompute deterministic, account, market, or public evidence;
- does not refetch sources;
- does not change or widen provider/model routing;
- preserves validated existing role sections;
- attempts only sections made unavailable by the provider condition; and
- finalizes the same report artifact without creating a duplicate library row.

Content validation, advice, privacy, evidence, contract, and output-safety
withholding are never retryable through this route. The boolean is backend-owned
and the frontend uses strict identity: only `true` enables retry; `false` and
`null` do not.

## 11. Failure Contract

### Evidence Preparation Failure

- no specialist dispatch;
- report shell remains internal to the workspace;
- no complete or empty saved-report presentation;
- reader receives static correction/resubmit behavior; and
- no provider/gate/source internals are exposed.

### Provider Unavailable Or Timeout After Freeze

- preserve exact evidence and identity;
- preserve validated completed sections;
- terminate missing sections neutrally;
- mark reader report incomplete/unavailable; and
- set retry only through the strict backend policy.

### Content Safety Or Evidence Validation Failure

- rejected text is discarded;
- section terminates with neutral reader text;
- no diagnostic or gate code is projected; and
- retry is false.

### Synthesis Failure

- validated specialist sections remain;
- synthesis is neutral/not included;
- report is partial where appropriate; and
- no deterministic fallback is attributed to the Portfolio Manager.

### Persistence Or Readback Failure

- never claim saved state;
- do not repeat provider work;
- recover from durable validated checkpoints;
- repeated command/status reads return the same identity; and
- historical readback remains zero-rerun.

## 12. Reports And Unified Workspace

### Unified Workspace

The target workspace owns input, command submission, whole-run progress,
specialist report, synthesis, supporting deterministic evidence, provenance,
and permitted retry. The Agent Console composer remains disabled.

The normal frontend performs one command and then polls one progress resource.
It does not call legacy save/prepare/generate routes in sequence.

### Reports Library

Reports lists saved complete, partial, and unavailable projections. Internally
withheld reports use the same neutral unavailable reader treatment. The library
does not show pre-freeze preparation failures as empty reports.

Reports supports reopen/readback only. It has no normal Generate control. A
strict provider-availability retry, when allowed, routes to the same saved
run/report and returns the user to that report.

## 13. Authorization And Privacy

- Every command, progress read, retry, and report read filters by acting user
  plus opaque reference.
- Cross-user references return not found without existence disclosure.
- Scope/account selection is resolved server-side; client references never
  substitute for ownership checks.
- Database UUIDs and generic run/step objects are not new reader fields.
- Command digests are keyed, user-scoped, and never reader-visible.
- No raw private account data enters the command checkpoint, specialist prompt,
  tool result, progress read, report, log, or diagnostic.
- No provider payload, prompt, rejected prose, or chain-of-thought is retained
  by this orchestration contract.
- Existing frozen-artifact, output-safety, source-rights, advice, and readback
  validators remain binding and model-invariant.

## 14. Compatibility And Deprecation

### Stage 0 - Contract Only

No behavior changes. Existing endpoints remain regression scaffolding.

### Stage 1 - Add Unified Backend Boundary

Add the command, progress, and retry routes behind tests. The coordinator may
call existing reviewed services internally. Existing routes remain unchanged.

### Stage 2 - Move The User Workflow

The unified frontend uses only the new command/progress/retry contract. Hide or
redirect the Agent Console normal navigation. Remove Generate from Reports.
Existing endpoints remain for fixtures, regression, and internal tooling.

### Stage 3 - Mark Legacy Mutations Internal/Deprecated

Deprecate normal frontend use of:

- `/trade-reviews/portfolio-preview` as a standalone workflow command;
- `/users/{user_id}/reports/from-trade-review`;
- `/users/{user_id}/reports/{thread_id}/prepare-evidence`; and
- `/users/{user_id}/reports/{thread_id}/agent-team-report`.

Do not remove them until route-spine regression tests and internal callers move.
The preview route may remain as synthetic/internal inspection support.

Generation preflight is selected by artifact **origin**, and as of P36-GATE-1 the
strict `evaluate_tool_mediated_generation_readiness_for_thread` gate is a
**compatibility path for historical artifacts, not live policy**: every artifact
created from now on is stamped `generation_contract="unified_pre_trade_check"` at
creation, so its public-evidence requirement applies to nothing new. Do not read
that gate as protecting current traffic.

Funds are refused in the UPTC preflight **temporarily**, pending reconciliation of
the readiness-lane and package-section vocabularies for funds
(`company_recent_filings` vs `public_events_calendar` vs `etf_fund_events`), which
do not map one-to-one; until then a fund report would label a category fact as a
missing lane. Remove this paragraph with the refusal branch.

### Stage 4 - Cleanup

Remove legacy mutation routes only after founder acceptance, compatibility
telemetry/test review, and a separate deprecation approval. Frozen historical
GET readback and artifact schemas are never removed or recomposed as part of
this migration.

## 15. Required Tests

All tests use synthetic/private-safe fixtures and fake/injected providers unless
a separately authorized live smoke is issued.

1. stock/ETF one-command flow through same-workspace saved report;
2. covered-call or cash-secured-put one-command flow;
3. same idempotency key/same command returns one run/report;
4. same key/different command rejects; different key/equivalent active command
   returns the active run;
5. rotating the idempotency key after an equivalent terminal content withhold
   returns the same run/thread/report, creates no shell, and makes zero provider
   calls;
6. the same suppression applies to a partial report containing a non-retryable
   withheld role or synthesis while exposing only ordinary neutral reader state;
7. changing only request time, client session, or display copy does not bypass
   suppression, while a changed canonical trade/scope, comparable evidence or
   snapshot version, approved prompt/gate version, or expired bounded cooldown
   permits a later explicit run;
8. concurrent rotated-key submissions cannot escape suppression or create more
   than one new shell/provider attempt;
9. deterministic or evidence preparation failure performs zero provider calls
   and creates no library-visible complete report;
10. known permission/entitlement/quota refusal occurs before provider spend;
11. partial role completion preserves validated sections and neutralizes others;
12. provider timeout retry preserves exact evidence digest, report identity, and
   validated sections while making no source/calculation call;
13. content validation withholding returns neutral text and retry false;
14. synthesis failure preserves specialist sections and does not attribute a
    deterministic fallback to the Portfolio Manager;
15. persistence failure never claims saved, makes no duplicate provider call,
    and recovers idempotently;
16. historical report readback performs zero calculation, source, provider, or
    generation work;
17. cross-user command/progress/retry/report references disclose nothing;
18. progress exposes only whole-run phases and approved projections;
19. no raw role runtime, gate/provider detail, prompt, trace, rejected prose,
    private field, unsafe language, or raw HTML reaches the reader;
20. Reports has no normal Generate action and Agent Console is absent from
    normal navigation;
21. old endpoints remain regression-compatible during staged migration; and
22. worker restart after provider-attempt start consumes that attempt rather
    than duplicating provider spend.

## 16. Dependency-Ordered Implementation Slices

All slices are `not_started` and blocked until Claude G passes this contract and
Codex A confirms product alignment.

1. **UPTC-T1 - Persistence and command admission.** Codex C. Add opaque refs,
   idempotency/active-command constraints, equivalent terminal content-withhold
   suppression state/admission, run/report shell transaction, worker lease, and
   safe command/accepted schemas. No provider calls.
2. **UPTC-T2 - Deterministic construction and evidence freeze.** Codex C.
   Compose the existing portfolio review, safe source, artifact, and evidence
   preparation services behind the coordinator. Preserve existing calculation,
   privacy, source-rights, and freeze contracts.
3. **UPTC-T3 - Specialist checkpoint orchestration.** Claude E. Integrate the
   reviewed agentic runner with durable attempt-start and terminal role
   checkpoints, partial completion, synthesis, and no-duplicate-spend recovery.
   Codex C owns the API/DB seam; Claude E owns agentic workflow code.
4. **UPTC-T4 - Progress/read/retry projection.** Codex C. Implement the lossy
   polling model, evidence digest enforcement, strict retry, and frozen report
   projection. No generic run/step reader.
5. **UPTC-T5 - Unified frontend workspace.** Claude A; Codex F is the documented
   backup if Claude A is unavailable. Build one command, polling, report-first
   workspace, supporting evidence rail/drawer, neutral terminal sections, and
   strict backend retry consumption.
6. **UPTC-T6 - Reports and navigation cleanup.** Same frontend owner. Remove
   normal Generate controls, make Reports history/readback only, and hide or
   redirect Agent Console while leaving the composer disabled.
7. **UPTC-T7 - Compatibility/deprecation.** Codex C plus the active frontend
   owner. Move internal callers/tests, mark legacy mutations deprecated, and
   preserve historical readback.
8. **UPTC-T8 - Architecture/privacy review.** Codex B contract review plus
   Claude G architecture, evidence, retry, safety, and disclosure review.
9. **UPTC-T9 - Visual/accessibility review.** Claude B reviews the visible
   workspace and Reports surfaces after implementation.
10. **UPTC-T10 - Founder acceptance.** Codex A/founder confirms one-action flow,
    usefulness, neutral failures, and Reports-library posture.

## 17. Product Gate - PASS

Codex A confirmed these binding defaults on 2026-08-05:

1. pre-freeze preparation failures remain in the workspace and create no
   Reports-library item;
2. content-withheld outcomes use neutral `unavailable` reader language and are
   non-retryable;
3. ordinary polling is approved for the first slice;
4. raw model-token streaming is permanently prohibited;
5. future progressive delivery may publish only already-validated sections;
6. `Run Pre-Trade Check` is the single consent action for one bounded
   specialist attempt, with no second confirmation modal;
7. provider calls remain conditional on structural, ownership, entitlement,
   known-quota, privacy, and evidence preflight; and
8. future direct overage charges require a separate product decision and
   confirmation.

Codex A also requires section 4.4: a new idempotency key alone cannot bypass an
equivalent non-retryable content-withheld result.

## 18. Review Gate - PASS

The implementation-sequencing gate passed on 2026-08-05:

1. Claude G returned PASS on architecture, evidence, retry, safety, privacy,
   persistence, and disclosure, with the section 9.5 register required as a
   parallel documentation closeout that does not block UPTC-T1;
2. the reviewed retry-disclosure and equivalent-resubmission corrections are
   resolved in this contract; and
3. Codex A product gate is PASS as recorded in section 17.

UPTC-T1 may start. Later slices remain dependency-blocked as listed in section
16. Any future change to the accepted residual-channel set reopens the grouped
Claude G and Codex A review described in section 9.5.
