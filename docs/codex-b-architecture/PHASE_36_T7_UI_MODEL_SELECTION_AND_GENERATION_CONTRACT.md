# Phase 36 T7 - Pre-Trade Check Model Selection Contract

Status: approved for dependency-ordered implementation sequencing. Claude G
trust-boundary review PASS and Claude E gate-invariance review PASS. Contract
only; no provider call, paid calibration, or live generation is authorized by
this document.

## 1. Decision

The unified Pre-Trade Check workspace may let a user choose the reviewed model
for the first specialist-analysis attempt before submitting the single
`Run Pre-Trade Check` command. The accepted command carries that choice through
deterministic evidence preparation into backend-owned Agent Team dispatch.

Reports remains history/readback only. It has no model picker and no normal
report-generation control. The legacy `GenerateAgentTeamReport` control and
`POST /users/{user_id}/reports/{thread_id}/agent-team-report` route are not the
user-facing model-selection path and receive no new model-selection behavior.

The choice applies only to the first specialist generation attached to the
accepted Pre-Trade Check command. It does not establish a user preference,
change deterministic calculations, select a model for later discussion, or
create a model picker for provider-outage retry. An eligible retry reuses the
same frozen evidence and the same frozen model selection.

The frontend never submits a provider name or provider model string. It submits
one opaque `model_option_id` obtained from the backend's current reviewed
generation-options response. The backend resolves that ID through one
versioned, app-owned registry and rejects every value that is not enabled in
that registry.

Initial reviewed options may cover the already implemented Google and OpenAI
providers. Anthropic and Claude models are out of scope because no Anthropic
provider client exists.

## 2. Backend-Owned Model Registry

There is one versioned registry for user-selectable Pre-Trade Check specialist
models.
Each retained registry entry owns:

- an opaque stable `model_option_id` exposed to clients;
- the exact backend provider code;
- the exact provider model string used to construct the provider;
- backend-owned display name and provider label;
- a closed availability/cost-and-quota disclosure code; and
- whether the option is currently enabled for new generation.

The availability/cost-and-quota disclosure is a static, code-reviewed registry
property. It is not computed from live quota, recent requests, account usage,
provider telemetry, or another run's state. The options endpoint is not a quota
polling surface and must not reveal whether other generation attempts occurred.

The registry is code-reviewed. Environment values and client values never add
entries to it. Removing an option from new use disables it but does not delete
its historical registry identity; otherwise an older frozen artifact could no
longer validate its provenance.

The first registry revision may contain only the reviewed Google Gemini and
OpenAI models already supported by the provider factory. Adding or changing an
entry is a contract change requiring the same review as this slice.

An entry defaults to disabled until Claude H's mislabeling and interpretation
calibration has been run for that exact registry entry and the result has been
accepted through the model-entry review gate. Calibration is per entry because
gate logic can be invariant while output yield is not: a weaker model can emit
fewer valid atoms and trip the N4-R redundancy floor more often. A result for
one provider/model never enables another entry. Running any paid calibration
still requires its separately recorded authorization; this contract authorizes
no provider call.

## 3. Pre-Trade Check Options Read Contract

Add a safe operational read endpoint:

`GET /pre-trade-checks/model-options`

It belongs to the Pre-Trade Check input workspace and is separate from saved-
report detail because it describes current runtime capability, not frozen
report evidence. It performs no database, source, provider, brokerage, or
generation call.

The response has this shape:

```text
contract_version: "p36_pre_trade_check_model_options_v1"
default_model_option_id: string | null
options[]:
  model_option_id: string
  display_name: string
  provider_label: string
  availability: available | environment_unavailable | configuration_conflict
  usage_disclosure: provider_limits_apply | provider_billing_may_apply
quota_state: unknown
```

The endpoint may use the existing sanitized configuration snapshot and
credential-availability booleans. It never returns credentials, environment
variable values, raw provider errors, account metadata, provider payloads, or
an unreviewed environment model string.

`quota_state` is the literal static value `unknown` in this contract version.
The UI must not invent a remaining-call counter. Per-model limits and charges
are represented only by the static backend-owned usage disclosure; a real quota
failure is reported only after the generation attempt through the existing
provider-unavailable path. Adding live quota state would create a disclosure
channel and requires a new contract and grouped residual-channel review.

`default_model_option_id` is null when no option is available. The frontend
must not manufacture a fallback selection.

## 4. Command Admission Contract

The model selection is an additive field on the conceptual single-command
boundary defined by the Unified Pre-Trade Check orchestration contract:

`POST /users/{user_id}/pre-trade-checks`

The otherwise exact, extra-forbidden request adds:

```text
model_option_id: string
```

The field is required for a user-facing command once this contract activates.
It is part of canonical command validation and the full active-command digest.
It is recorded in the private work item and frozen provenance, but never enters
the deterministic evidence payload or reader-safe command/progress projection.

Content-withhold suppression uses a separate canonical command projection that
removes `model_option_id` before hashing. The existing domain-separated
`upc-review-basis-v1` digest is computed over that model-independent command
projection plus the reviewed version bundle. A different model option is a
configuration change, not a new review basis.

That suppression projection is a frozen versioned contract, not
`model_dump()` followed by a current exclusion list. Its implementation must
declare an explicit recursive field-path allowlist for the command fields that
existed before model selection: `supported_flow`, `symbol`, `quantity`,
`price_assumption`, `option_leg`, `portfolio_context_selection`, and
`review_account_selection`, including the reviewed nested fields for each
structured value. `model_option_id` is not in that allowlist. Every future
additive command field, including a nested field, is excluded by default until
the suppression projection receives a separately reviewed version bump. A
literal regression pins the complete recursive allowlist so request-schema
growth fails loudly instead of silently changing suppression eligibility.

The fallback lookup currently represented by
`_suppressed_for_equivalent_command_without_new_evidence` must use the same
model-independent command projection. It must not query by the full
`active_command_digest`. New runs therefore retain a private, non-unique
`suppression_command_digest` over the model-independent projection. Its digest
domain and canonical bytes preserve compatibility with the pre-model-selection
`upc-active-command-v1` value; a historical row with no separate suppression
digest is matched through its historical `active_command_digest`. The digest is
never returned, logged, placed in prompts, frozen as reader provenance, exposed
by a reader-safe projection, or included in an error body. Every lookup is
scoped to the owning user as well as the digest; an equal digest belonging to a
different user can neither suppress nor reveal a command. These are binding
privacy constraints, not implementation descriptions. The digest is not
globally unique and receives no standalone uniqueness constraint.

Byte compatibility includes the historical serialization rule
`model_dump(mode="json", exclude_none=True)`: an allowlisted optional field
whose value is null is absent from the canonical JSON, not emitted as null. The
projection must reproduce the historical canonical bytes exactly for every
pre-model-selection command before its digest is accepted as compatible.

Both suppression paths are binding:

1. `_suppressed_for_basis` compares the model-independent
   `review_basis_digest`; and
2. `_suppressed_for_equivalent_command_without_new_evidence` compares the
   model-independent suppression-command digest, including the historical
   fallback above.

Rotating `model_option_id` or the idempotency key must miss neither lookup and
cannot bypass a non-retryable content-withheld result. The full active-command
digest still includes `model_option_id`, so ordinary active-command identity and
single-flight behavior remain faithful to the submitted configuration.

Choosing an option is configuration, not a second spend-consent action. The
single `Run Pre-Trade Check` click remains the only consent for one bounded
specialist attempt; this contract adds no confirmation modal or billing flow.

Before shell creation and provider spend, the backend:

1. resolves the option ID through the reviewed registry;
2. confirms that the option is enabled and operationally available;
3. completes the existing command-admission checks and confirms that the
   selection cannot be overridden by environment routing;
4. creates a run-local provider resolution for exactly the registry provider
   and model;
5. stores the selected registry identity with the admitted private command;
6. prepares deterministic evidence and freezes the approved evidence package;
7. performs the necessary-but-not-sufficient identity check that the resolver's
   reported provider and model equal the frozen selection; this check never
   replaces the candidates-empty preflight in step 3 or the executed-model
   comparison in Section 6; and
8. only then dispatches specialists.

An unknown, disabled, unavailable, missing, or malformed option is rejected. It
is never replaced by the backend default. Safe closed error codes are:

- `model_option_not_allowed` for unknown or disabled IDs;
- `model_option_unavailable` when the provider cannot be used in this runtime;
- `model_selection_configuration_conflict` when environment configuration
  could substitute or chain a different model; and
- the existing command-admission/preparation refusal for ownership,
  entitlement, quota, privacy, evidence, or persistence failures.

Errors do not echo the submitted value, environment model, credential state,
provider response, or payload.

## 5. Environment And Fallback Invariants

`POA_LLM_MODEL` and `POA_LLM_PROVIDER` remain operator defaults for explicitly
non-UI compatibility flows. They do not override an accepted Pre-Trade Check
option.

The Pre-Trade Check worker must not call the existing environment resolver and
then assume it honored the request. It constructs a typed run-local
configuration from the frozen reviewed registry entry while reusing only
reviewed common runtime settings such as timeout, retry count, token budget,
and backend-held credentials.

`POA_LLM_MODEL_CANDIDATES` must be empty for UI-selected generation. A chained
provider advances monotonically through candidates and retains that position
across calls, so one report attempt can run early roles on one model and later
roles on another. Its presence therefore produces
`model_selection_configuration_conflict` before any provider call or database
mutation. Cross-role model drift is not reconciled after generation, and no
chain fallback is permitted in this slice.

This also preserves the existing safety invariant encoded by
`CHAIN_ADVANCE_STATUSES`: transport/capacity failures and the upstream
`invalid_response` format failure may advance a legacy operator-configured
chain, but safety/content gate outcomes do not. Model-shopping past unsafe
output is prohibited. UI-selected generation applies the stronger rule that no
candidate chain exists at all, so neither a content outcome nor an
availability/format outcome can rerun a role or later role on a different
model.

After resolution, provider name and model are compared with the registry entry.
This is a necessary identity check but cannot prove that a candidate chain is
absent, because the resolver reports its configured model identity. The
candidates-empty preflight is the primary guard. A provider response that
reports a different provider or executed model also fails the run and must not
freeze a report as though the selected model produced it.

Bounded recovery turns inside one role are permitted, but every provider call
in the attempt uses the same selected model. A provider-outage retry also uses
that selection and does not offer or silently choose another model.

## 6. Frozen Provenance

Add an optional, additive `generation_selection` object to
`SavedAgentTeamSummaryRead`, because a provider-unavailable attempt can exist
without a frozen tool-run artifact:

```text
contract_version: "p36_agent_team_generation_selection_v1"
model_option_id: string
requested_provider: google | openai
requested_model: string
selection_source: pre_trade_check_user_selected
registry_version: string
```

Historical summaries default this field to null. There is no migration,
backfill, inference from provider runs, recomposition, or provider/source
refetch.

Every new Pre-Trade Check specialist attempt writes the object before its final
summary is persisted, including a safe provider-unavailable result. A
successful frozen tool-run artifact must additionally satisfy:

- every `provider_runs[].provider` equals `requested_provider`;
- every `provider_runs[].model` equals `requested_model`;
- `attempted_models`, when present, contains no other model; and
- no role, recovery turn, or PM turn used a different model.

The existing per-call provider-run records remain the record of what actually
ran. `generation_selection` records what the user requested. Both are needed;
one must never be inferred from the other.

This field is not added to `AgentTeamReportRead` in this slice. Reader-visible
model provenance is a separate product decision. The frozen artifact remains
the authoritative audit record.

## 7. Gate And Prompt Invariance

Model choice changes provider resolution only. It does not change:

- analyst or PM prompts or prompt-version keys;
- role ordering or role ownership;
- evidence preparation, frozen evidence, tools, or sources;
- no-advice, privacy, provenance, structure, output-safety, or read-time gates;
- thresholds, word windows, retry eligibility, or deterministic fallback; or
- report composition and readback.

No model-specific prompt text, threshold, exemption, recovery budget, or
validator branch is authorized. Claude E must confirm this boundary before
implementation, and Claude G reviews it with the code.

Gate invariance is not outcome invariance. Each enabled registry entry must have
its own accepted Claude H calibration artifact covering interpretation quality,
mislabeling, valid-atom yield by role, and N4-R redundancy-floor outcomes. A
model that under-yields remains disabled; the system does not weaken the floor,
change prompts, or relabel the resulting absence to accommodate it.

Reader language for an empty or withheld section remains neutral and must not
assert that evidence was absent. The system may know only that no validated
reader-visible section was produced; it must not expose or infer whether the
cause was evidence coverage, provider behavior, model under-yield, or a content
gate.

Quota or rate-limit exhaustion remains provider unavailability. It may produce
the existing retry-eligible state. A content, provenance, advice, privacy, or
structure gate failure remains non-retryable regardless of model.

## 8. Frontend Contract

Codex F extends the unified Pre-Trade Check input workspace. It does not add a
control to Reports or create a second generation workflow.

- Fetch options from the backend endpoint when the Pre-Trade Check composer is
  available.
- Render a standard select/menu using only backend-provided IDs and labels.
- Initialize only from `default_model_option_id`; do not maintain a client-side
  model list or fallback.
- Disable `Run Pre-Trade Check` until one `available` option is selected and the
  existing trade/scope inputs are valid.
- Submit `model_option_id` only as the reviewed additive field on the single
  Pre-Trade Check command; the frontend does not chain deterministic and agent
  endpoints.
- Keep the approved whole-run phases, polling, errors, and backend-owned retry
  behavior.
- Render unavailable/configuration states in reader language without exposing
  credentials, environment variables, provider internals, quotas, or gate
  outcomes.

The picker is absent from Reports, saved-report detail, provider-outage retry,
and any future follow-up-conversation surface. Retry uses the already frozen
selection; changing the model requires a newly admitted, eligible Pre-Trade
Check command and cannot bypass content-withhold suppression.

When changing the model returns an existing non-retryable saved review through
that suppression rule, the composer must explain in neutral reader language
that changing the model does not make the saved review eligible to run again.
It must not identify content withholding, a gate outcome, suppression state, or
provider internals. Exact copy remains subject to product and visible-surface
review.

## 9. Required Verification

Backend tests must prove:

1. the read endpoint returns only reviewed registry IDs and closed metadata;
2. no secret, environment value, raw error, or raw provider model candidate is
   returned;
3. registry disclosures are static and unchanged by simulated quota, prior-run,
   or concurrent-run state;
4. unknown, missing, disabled, and unavailable IDs cause zero provider calls
   and no run/report shell creation;
5. a configured candidate chain fails with
   `model_selection_configuration_conflict` and makes zero provider calls;
6. an available Google option resolves only the exact reviewed Google model;
7. an available OpenAI option resolves only the exact reviewed OpenAI model;
8. a mismatching resolved or response provider/model fails before a successful
   report freeze;
9. successful Pre-Trade Check generation freezes the requested selection and
   matching actual provider runs;
10. provider-unavailable generation retains the selection without inventing a
   tool-run artifact;
11. historical artifacts with no selection remain valid and byte-stable;
12. every model runs the same prompt versions, gates, thresholds, role order,
    and bounded recovery budget;
13. quota/rate-limit failure follows provider-unavailable retry semantics while
    a content-gate failure remains non-retryable;
14. the options read and rejected requests perform no source, brokerage, or
    evidence-preparation call;
15. commands differing only by `model_option_id` have different full active-
    command digests but identical model-independent suppression-command digests
    and, for the same version bundle, identical review-basis digests;
16. model rotation is caught with zero provider calls and no new shell by both
    `_suppressed_for_basis` and
    `_suppressed_for_equivalent_command_without_new_evidence`;
17. a historical suppression row with no separate suppression-command digest
    remains matchable through its legacy model-free `active_command_digest`,
    including commands whose optional null fields were omitted by
    `exclude_none=True`;
18. the suppression projection's complete recursive field-path allowlist is
    pinned literally, excludes `model_option_id`, and does not change when a
    synthetic top-level or nested request field is added;
19. equal suppression digests for different users never cross-match, and the
    digest appears in no reader projection, error body, prompt, or frozen
    reader provenance;
20. provider-resolution identity equality cannot admit a configured candidate
    chain; candidates presence fails before provider construction or calls;
21. provider-outage retry reuses the original frozen selection and offers no
    model substitution;
22. an entry cannot become enabled without its own accepted calibration
    artifact; and
23. empty-section copy remains neutral under simulated evidence absence, model
    under-yield, provider failure, and content withholding.

Frontend tests must prove:

24. options and labels come only from the backend response;
25. no client-side model registry or free-text submission exists;
26. only an available selected ID enables `Run Pre-Trade Check` after the
    existing trade/scope validation passes;
27. the command sends the selected `model_option_id` with the reviewed trade and
    scope fields and does not invoke a separate report-generation endpoint;
28. no available option leaves the command disabled with a neutral message;
29. selection does not alter retry eligibility, deterministic evidence, or
    whole-run progress semantics;
30. no model picker appears in Reports, report detail, retry, or follow-up
    discussion surfaces; and
31. model rotation that returns an existing non-retryable review receives
    neutral reviewed copy without exposing withholding, gates, suppression, or
    provider internals.

## 10. Ownership And Sequence

1. Codex B owns this contract and reviews both implementation surfaces.
2. Claude E confirms Section 7 without changing prompts or gates.
3. Claude G reviews the trust, provenance, quota, and failure boundaries.
4. Codex C first implements and lands the frozen suppression projection,
   recursive allowlist, historical byte-compatibility, user-scoped lookup, and
   regressions while `model_option_id` is still absent from
   `PreTradeCheckCommand`. Existing suppression tests must remain unchanged and
   green at this checkpoint.
5. Only after step 4 lands, Codex C implements the registry, options read,
   Pre-Trade Check command-field admission, and non-provider persistence
   foundation.
6. Claude E implements selected-provider resolution, frozen provenance, and
   model-invariant specialist dispatch in the reviewed orchestration lane.
7. Codex F implements the picker in the unified Pre-Trade Check composer only
   after the backend read/command contracts land.
8. Claude B reviews visible copy and control semantics.

No Reports generation control, live generation, provider call, follow-up
conversation, Anthropic adapter, quota polling, or model-comparison experiment
is authorized by this contract.
