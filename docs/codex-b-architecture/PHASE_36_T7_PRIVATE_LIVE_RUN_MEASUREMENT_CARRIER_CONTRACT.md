# Phase 36 T7 Private Live-Run Measurement Carrier Contract

Status: **PRIVACY AND TRUST-BOUNDARY REVIEW PASS; OFFLINE IMPLEMENTATION
COMPLETE IN `80e85a0`**. This document authorizes only the frozen offline carrier
and request-backed timeout implementation described below. It does not authorize
provider spend, a live run, a paid batch, a metric-name sidecar, or sealed-holdout
access.

Owner: Codex B

Depends on:

- `PHASE_36_T7_FROZEN_DETERMINISTIC_FIGURES_CONTRACT.md`;
- `PHASE_36_T7_N4_FACT_REFERENCE_RESPONSE_CONTRACT.md`;
- `PHASE_36_T7_CALC_ENVELOPE_V2_CONTRACT.md`; and
- `docs/codex-g-research/RESEARCH_LIVE_RUN_MEASUREMENT_2026-08-11.md`.

## 1. Decision

The current frozen artifact is sufficient for eventual role outcomes and final
fact-contract cause counts. It is not sufficient to reproduce the per-attempt
model-reference funnel or distinguish first-pass from eventual-final results.

New reports may carry one optional, private, versioned measurement object inside
`SavedToolMediatedRunArtifactRead`:

```text
live_run_measurement: SavedP36LiveRunMeasurementRead | None = None
```

The field is internal audit material. It is excluded from every report-list,
report-detail, progress, retry, export, and frontend projection. It is never
included in prompts, provider requests, error bodies, warning text, diagnostics,
or logs.

Historical artifacts omit the field and continue to read as `None`. They are not
backfilled, migrated, recomputed, or reinterpreted.

## 2. Version And Exact Shape

The first carrier version is:

```text
p36_live_run_measurement_v1
```

`SavedP36LiveRunMeasurementRead` has exactly:

```text
contract_version: Literal["p36_live_run_measurement_v1"]
floor_eligible_figure_count: int >= 0
roles: tuple[SavedP36RoleMeasurementRead, ...]
```

`SavedP36RoleMeasurementRead` has exactly:

```text
role_name: P36MeasuredAnalystRole
final_outcome_code: P36MeasurementOutcomeCode
final_attempt_index: int >= 0 | None
final_model_reference_consumed_count: int >= 0
final_role_section_figure_count: int >= 0
attempts: tuple[SavedP36AttemptMeasurementRead, ...]
```

`P36MeasuredAnalystRole` is the closed four-role set:

```text
risk_management_agent
technical_analyst
fundamentals_analyst
news_analyst
```

Portfolio Manager synthesis is not part of model-reference yield. PM health and
cost remain in the existing provider-run and PM outcome fields.

`SavedP36AttemptMeasurementRead` has exactly:

```text
attempt_index: int >= 0
role_attempt_number: int >= 1
outcome_code: P36MeasurementOutcomeCode
model_reference_eligible_count: int >= 0
model_reference_submitted_occurrence_count: int >= 0
model_reference_submitted_distinct_count: int >= 0
model_reference_selected_eligible_distinct_count: int >= 0
model_reference_resolved_occurrence_count: int >= 0
model_reference_resolved_distinct_count: int >= 0
model_reference_consumed_distinct_count: int >= 0
model_reference_omitted_distinct_count: int >= 0
fact_contract_failure_counts: tuple[SavedN4FactContractFailureCountRead, ...]
```

No field may be added to v1 without a reviewed carrier-version change. In
particular, v1 contains no reference, slot, label, fact key, value, prose,
prompt content, source key, account data, user identifier, report identifier,
request identifier, provider name, model name, timestamp, latency, token count,
cost, or arbitrary string.

## 3. Attempt Identity And Provider Runs

An attempt in this contract is a **note-evaluation attempt**, not every provider
call. A provider turn that returns only calculation requests is a protocol step,
not a model-reference attempt. It freezes as a provider run with
`attempt_index=None` and contributes no attempt record or model-reference funnel.

`attempt_index` is backend-owned, zero-based, and unique across all
note-evaluation attempts in one frozen tool-run artifact. It is allocated only
once the returned turn is classified as note-evaluating. The provider run then
carries that final index when it is constructed. Instrumentation never rewrites
an already-frozen provider-run record to add, remove, or replace an attempt
index. The index is never derived from tuple position, role order, provider
output, a request identifier, or model text.

`role_attempt_number` is one-based and contiguous within one role. The first
attempt for a role is number 1. This is the authoritative first-pass marker;
later values are bounded recovery attempts. Tuple order is never attempt
identity.

To join private measurement outcomes to existing provider health and cost
metadata, `SavedToolMediatedProviderRunRead` and the internal `ProviderRunMeta`
gain one additive historical-compatible field:

```text
attempt_index: int >= 0 | None = None
```

Every new P36 provider run associated with a note-evaluation attempt carries the
same non-null `attempt_index` as exactly one measurement attempt. Every persisted
measurement attempt is joined by exactly one same-role provider run. Historical
provider runs, calculation-only turns, and PM provider runs may retain `None`;
PM is outside this carrier. The pre-response timeout case authorized in Section
4.4 is a note-evaluation attempt and therefore carries a non-null joined index.

The carrier never copies provider, model, token, cost, finish-reason, or latency
metadata. Those remain in `provider_runs`. The shared opaque integer is the only
join key, and neither structure reaches a reader-safe projection.

## 4. Closed Outcome Vocabulary

`P36MeasurementOutcomeCode` is one closed union with four classes. The persisted
value is one code, not a free-form status plus inferred explanation.

### 4.1 Successful model outcome

```text
accepted
```

### 4.2 Model response and content-contract outcomes

```text
note_unparseable
note_field_empty
note_redundancy_floor
note_fact_contract
note_clause_punctuation
note_verify_form
no_facts_number
no_facts_date
no_facts_identity
no_facts_internal_token
no_facts_markup
no_facts_vocabulary
advice_boundary
length_below_window
length_above_window
note_incomplete_response
```

### 4.3 Structural pre-dispatch outcomes

```text
no_evidence
fact_namespace_not_addressable
```

These may be role-final outcomes with no provider attempt. They are not model
behavior and never enter model-yield denominators.

### 4.4 Provider/run-health outcomes

```text
skipped
failed
rate_limited
quota_exceeded
provider_timeout
provider_auth_error
provider_unavailable
```

Run-health outcomes remain visible only to private measurement and existing
internal provider metadata. They are excluded from model-behavior denominators.
`failed` is a residual run-health code and is excluded because it does not
establish model-analyzable output.

A pre-response timeout freezes one **static request-backed provider-run record**
with `status=provider_timeout`. It carries only `role_name`, `provider`, `model`,
`prompt_version`, and `is_mock` from the request context the backend constructed.
Because no provider response exists, `tokens_in`, `tokens_out`,
`estimated_cost`, and `model_chain_position` remain `None`, while
`attempted_models` remains empty. These values are absent, never zero, and are
not inferred from another run. One note-evaluation measurement attempt is
allocated and joined to this static provider run.

This static request-backed record is authorized **only** for the pre-response
timeout path. It is not a template for synthesizing provider runs for any other
exception, missing response, or historical artifact. No provider-run field may
be defaulted, estimated, copied from another attempt, or backfilled merely to
satisfy a required column or measurement join.

### 4.5 Invalid/safety response outcomes

```text
invalid_response
safety_validation_failed
```

These outcomes are neither successful content-gate observations nor ordinary
provider-capacity/transport health. They receive their own count and denominator
line. They are excluded from the accepted model-reference-yield denominator and
must not be merged into provider-unavailable counts. `invalid_response` can
reflect model formatting behavior, while `safety_validation_failed` establishes
only that output did not cross the safety boundary; neither supports reference
consumption measurement.

The denominator for each separate outcome line is the complete set of persisted
analyst attempt records in the carrier. Neither outcome enters an omitted-fact,
selection, resolution, consumption, or accepted-yield population. In particular,
an `eligible - selected` value observed on either outcome must not be described
as facts the model omitted because the response was not eligible for that
interpretation.

New codes require a carrier-version review. Unknown codes fail artifact
validation; they are never mapped to a generic fallback.

## 5. Counter Semantics And Invariants

All counters are backend-owned and computed once from the in-memory offered set,
parsed response, resolver result, and accepted composition for that same
attempt. They are never reconstructed from prose or a saved report.

- `eligible` counts distinct authorized, labeled, available slots offered in
  that attempt.
- `submitted_occurrence` counts every model-submitted reference occurrence.
- `submitted_distinct` counts distinct submitted aliases before resolution.
- `selected_eligible_distinct` counts distinct aliases from the offered eligible
  set that appeared at least once in the submitted response, before duplicate,
  resolution, or whole-note acceptance checks. Unknown, malformed, and
  unauthorized strings do not increase it.
- `resolved_occurrence` counts submitted occurrences resolving exactly once.
- `resolved_distinct` counts distinct exactly-resolved aliases.
- `consumed_distinct` counts distinct resolved slots inserted into the accepted
  role composition.
- `omitted_distinct` is `eligible - selected_eligible_distinct`: an eligible
  offered fact the model did not select. It does not mean "not consumed." A
  selected reference can fail resolution or whole-note acceptance without being
  relabeled as omitted.

Every attempt satisfies:

```text
0 <= submitted_distinct <= submitted_occurrence
0 <= selected_eligible_distinct <= submitted_distinct
0 <= selected_eligible_distinct <= eligible
0 <= resolved_occurrence <= submitted_occurrence
0 <= resolved_distinct <= submitted_distinct
0 <= resolved_distinct <= selected_eligible_distinct
0 <= consumed_distinct <= resolved_distinct
0 <= consumed_distinct <= eligible
omitted_distinct == eligible - selected_eligible_distinct
```

`note_fact_contract` requires at least one positive cause count. Any other
attempt outcome requires an empty cause tuple. Causes are unique within an
attempt and use the existing seven-code `N4FactContractCause` vocabulary.

An `accepted` attempt requires every submitted occurrence to resolve exactly
once and requires consumed and visible counts to match the accepted backend
composition. It does not require every eligible fact to be submitted.

A role's `attempt_index` values are unique, `role_attempt_number` values are
exactly `1..N`, and every artifact-wide attempt index is unique. If attempts are
present, `final_attempt_index` references exactly one attempt for that role. A
role with no attempts must have `final_attempt_index=None` and a structural
pre-dispatch final outcome.

`final_model_reference_consumed_count` and
`final_role_section_figure_count` are zero unless the final outcome is
`accepted`. For an accepted role both equal the final accepted attempt's
`model_reference_consumed_distinct_count`.

The carrier contains exactly one role record for each of the four measured
analyst roles, in reviewed role order. Missing, duplicate, extra, or reordered
roles fail validation rather than being repaired.

## 6. Deterministic Floor

`floor_eligible_figure_count` is computed once from the same in-memory v2 prefix
used to compose `SavedDeterministicFiguresRead`. It is not derived at readback.

When a v1 measurement carrier is present:

- `SavedAgentTeamSummaryRead.deterministic_figures` must be present;
- its frozen `figure_row_count` must equal `floor_eligible_figure_count`; and
- no calculation, label lookup, source acquisition, or provider call may run
  during validation or readback.

The equality is intentional. Under the deterministic-figures contract, every
eligible validated and labeled v2 row renders, and a mismatch prevents
finalization. The measurement carrier therefore records a freeze-time witness,
not a second reader total or a model-quality score. For a finalized artifact,
`floor_figure_yield` is an invariant check whose value is 1, not a quality
distribution.

Version 1 supports only this report-total invariant. It does not preserve a
requesting-role or calculation-family floor breakdown. Those breakdowns must be
reported as `not measured`; they may not be reconstructed at readback from tool
results, current catalogues, or current labels. Adding a closed private
breakdown requires a later carrier version and separate retention review.

## 7. Thirteen-Family Aggregate Gate

The v1 core shape above does **not** persist per-family counts. Adding them is
held for Claude G privacy review because a family histogram increases the
granularity of private model behavior retained per role and attempt.

The proposed closed vocabulary, if approved in a later version, is the thirteen
reviewed multi-instance fact families already declared by the calculation
envelope:

```text
macro_series_label
macro_current_value
macro_prior_value
macro_absolute_change
macro_change_direction
macro_current_observation
macro_prior_observation
event_date
event_name
event_recency_label
event_timing_label
freshness_inventory_item
humanized_recency_label
```

Any approved aggregate must use these family codes directly and store no
instance identity. Weighting is macro-by-family: first aggregate all eligible
instances within one declared family, compute that family's rate, and then give
each of the thirteen family rates equal weight. A family with many rows must not
outweigh a family with one row. The aggregate may retain only nonnegative
eligible/selected/resolved/consumed/omitted counts. It may not infer family from
output order, positional ordinal, display label, or slot suffix.

Any future family aggregate is report-final and artifact-level only. It must not
be persisted per attempt or retain an attempt join. Per-attempt family data would
create a more granular behavioral record and requires a new contract and privacy
review; it is not an additive interpretation of this proposal.

Version 1 intentionally contains no family aggregate, and the corresponding
metric is `not measured`. Any future family aggregate requires a new contract
and privacy review under the artifact-level constraints above; it is not an
additive interpretation of the v1 carrier.

## 8. Privacy And Projection Boundary

The complete carrier and `provider_runs.attempt_index` are private frozen audit
metadata. They are excluded by construction from:

- `SavedAgentTeamSummaryApiRead`;
- `SavedReviewArtifactApiRead`;
- `AgentTeamReportRead` and projected role sections;
- report list/detail and export payloads;
- Unified Pre-Trade Check progress, retry, and status payloads;
- prompts and provider requests; and
- reader-facing warnings, unavailable reasons, errors, logs, and diagnostics.

Validation errors are static and input-free. They must not echo counts, role
names, attempt indices, outcome codes, or nested input. Tests cover
`str(exception)`, `errors(include_input=True)`, and
`json(include_input=True)` at direct carrier, tool artifact, summary, create
request, and saved-artifact boundaries.

Error containment must preserve the failing boundary's identity. A validation
failure originating in the measurement carrier is reported as a static carrier
validation failure. It must not be reclassified as a normalized-event identity
failure merely because an enclosing artifact payload also contains normalized
event identities. A regression must construct that combined payload and prove
the carrier failure survives every owning validation boundary with no input
echo. This prevents the enclosing identity-redaction retry from swallowing or
falsely relabeling the carrier defect.

The carrier contains no cross-report identifier. Attempt indices restart for
each artifact and have no meaning across reports. No global uniqueness or
cross-user lookup is authorized.

Carrier retention is exactly the retention of the frozen artifact that owns it.
There is no separate measurement store, export surface, telemetry copy, or
cross-report aggregation database. Deleting or expiring the artifact deletes or
expires its carrier under the same policy. Any cross-report persistence,
indexing, aggregation, or analysis store is a new contract and requires a new
privacy review before implementation.

## 9. Write, Freeze, And Read Boundary

Instrumentation observes existing reviewed execution. It must not change the
prompt, offered facts, resolver, gate order, recovery budget, provider routing,
role order, or report outcome.

Nothing may read the carrier during a run to influence dispatch, re-ask, retry,
gate, routing, recovery, composition, persistence, or any other decision. The
carrier is write-once measurement output assembled from decisions already made;
it is never decision input. In particular, per-attempt yield or failure counts
must not drive a future retry heuristic. That would make re-ask behavior depend
on model content and violate the anti-bias invariant.

The complete carrier is assembled once before artifact finalization from the
same in-memory objects that produced the provider attempts and final role
findings. Artifact finalization validates all invariants atomically. A missing
counter, outcome, attempt join, or final-role match prevents the measurement
carrier from being attached; it must not invent zeroes or drop only the bad
role.

Measurement failure must not mutate or fail an otherwise valid report outcome,
and it must not prevent that report from being finalized or persisted. For the
first instrumentation pilot, a requested measurement carrier that cannot be
validated is omitted; the pilot artifact is ineligible for measurement
acceptance and cannot support provider-spend interpretation, but the product
report stands unchanged.

Readback copies the frozen carrier internally. Calculation, evidence, provider,
resolver, gate, composition, and measurement entry points are patched to fail
in readback tests.

## 10. Compatibility

- The field is additive and nullable; no database migration or artifact-schema
  version bump is required if the existing additive P36 artifact policy accepts
  it. Otherwise the outer artifact version must be bumped before implementation.
- Historical omission is valid and means `not measured`, never zero.
- A historical provider run with `attempt_index=None` remains readable.
- Calculation-only turns remain provider runs with `attempt_index=None`; they
  are not measurement attempts and are never re-stamped after construction.
- A new carrier cannot reference a historical `None` provider-run attempt.
- Response-derived fields absent from the authorized pre-response timeout record
  remain `None` (and `attempted_models` remains empty); absence must never be
  converted to zero, an estimate, or a backfilled value.
- No existing final role status, fact-contract count, provider-run field, or
  deterministic-figures count is reinterpreted.
- No backfill, recomposition, source lookup, model call, or inferred attempt
  ordering is permitted.

## 11. Required Synthetic Verification

1. Historical artifacts without the carrier remain byte-stable and project no
   measurement fields.
2. One accepted first-pass role freezes attempt number 1 and valid funnel
   counts.
3. One failed first pass plus accepted re-ask freezes two distinct attempt
   indices, contiguous role attempt numbers, and the accepted final pointer.
4. Provider unavailable freezes a run-health outcome and is excluded from
   model-denominator aggregation. A pre-response timeout freezes exactly one
   static request-backed provider run and one joined measurement attempt with
   `provider_timeout`; `tokens_in`, `tokens_out`, `estimated_cost`, and
   `model_chain_position` remain `None`, `attempted_models` remains empty, and
   the report still records the same provider-timeout outcome it would record
   with instrumentation disabled.
5. No-evidence and fact-namespace preconditions freeze no provider attempt and
   no false fact-contract cause.
6. Every fact-contract cause can freeze independently; duplicate causes and
   zero counts fail.
7. Each cross-count inequality and the omitted equation fail independently.
   A selected-but-rejected eligible reference is not counted as omitted.
8. Unknown outcomes, roles, versions, and extra fields fail closed.
9. Duplicate, missing, extra, or reordered role records fail closed.
10. Duplicate attempt indices, noncontiguous role attempt numbers, bad final
    pointers, and missing provider-run joins fail closed.
11. `floor_eligible_figure_count` mismatch with frozen figures fails without
    recomputation.
12. API, progress, retry, export, report, prompt, diagnostic, and log-shaped
    payloads contain no carrier field or attempt index.
13. Validation-error tests prove no nested input echo across all owning frozen
    schema boundaries. A combined artifact carrying normalized event identities
    and an invalid measurement carrier reports a carrier validation failure,
    never a normalized-event identity failure.
14. Readback tripwires prove no calculation, source, provider, resolver, gate,
    composition, or measurement rerun.
15. Instrumentation-on and instrumentation-off synthetic runs produce identical
    provider requests, role outcomes, report prose, and deterministic figures.
16. The thirteen-family field is absent from v1 and remains `not measured`.
17. Invalid-response and safety-validation outcomes have separate populations;
    neither is merged into provider-health or accepted reference-yield counts.
    Neither contributes to omitted-fact, selection, resolution, or consumption
    aggregates.
18. Role/calculation deterministic-floor breakdowns remain absent from v1 and
    are never derived during readback.
19. Instrumentation code never reads an attached or in-progress carrier to make
    dispatch, re-ask, retry, gate, routing, recovery, composition, or persistence
    decisions.
20. An invalid carrier is omitted and makes the pilot ineligible for measurement
    acceptance while an otherwise valid report finalizes and persists unchanged.
21. A calculation-only provider turn freezes once with `attempt_index=None`,
    creates no measurement attempt, and is never rewritten after its turn kind is
    known. The timeout-only static-record exception is not generalized to any
    other provider or orchestration failure.

## 12. Implementation Sequence And Gates

1. **Claude G privacy review - PASS:** carrier granularity, error containment,
   attempt-index linkage, retention, runtime non-influence, report survival, and
   the held thirteen-family aggregate were reviewed. The required amendments are
   incorporated in Sections 7-9.
2. **Claude E orchestration review - PASS:** counters are observed without
   changing prompts, gates, recovery, or role outcomes.
3. **Codex B correction/checkpoint - complete:** the approved exact contract and
   privacy amendments are recorded without changing the v1 shape.
4. **Offline implementation - complete in `80e85a0`:** schemas, deterministic
   instrumentation, request-backed timeout recording, and synthetic regressions
   landed with no live calls.
5. **Codex B implementation review and Claude G trust-boundary review - PASS.**
6. **Founder authorization - pending** for one preset-Gemini pilot. No baseline
   spend is implied by pilot authorization.

No live execution may begin before step 6. The metric-name sidecar remains
separately unauthorized.

## 13. Out Of Scope

- reader or frontend measurement fields;
- report scores, recommendations, rankings, or model comparisons;
- semantic metric-name adjudication or prose retention;
- external LLM judging;
- model selection or fallback changes;
- provider/source changes;
- prompt, gate, threshold, recovery, or calculation changes;
- live calls, paid batches, or sealed-holdout access; and
- commercial reliability claims from the pilot or six-report baseline.
