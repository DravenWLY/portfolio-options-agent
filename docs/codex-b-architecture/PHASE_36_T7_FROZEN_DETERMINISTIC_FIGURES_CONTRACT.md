# Phase 36 T7 Frozen Deterministic Figures Contract

Status: **APPROVED FOR IMPLEMENTATION SEQUENCING**. Claude G accepted the
compute/freeze/read boundary and required the reader wording in Section 7 on
2026-08-11. This contract authorizes offline implementation and synthetic
verification only. It does not authorize a provider call or sealed-holdout use.

Owner: Codex B

Depends on:

- `PHASE_36_T7_CALC_ENVELOPE_V2_CONTRACT.md`;
- the frozen saved-evidence package; and
- the existing P36 calculation catalogue and reviewed display-label service.

## 1. Decision

Every newly generated Agent Team report computes the reviewed deterministic
calculation set exactly once from the evidence already frozen for that report.
The resulting v2 calculation envelopes and a reader-ready Calculated figures
section are frozen with the report. Reader and export paths copy the frozen
section; they never execute a calculation, acquire evidence, resolve a source,
or call a provider.

This is deterministic CPU work and creates no provider spend. It is performed
for deterministic-template, tool-mediated, provider-unavailable, partial, and
content-withheld report outcomes whenever evidence preparation reached the
frozen-evidence boundary. A hard evidence-construction or privacy failure that
prevents a report artifact also prevents this section.

Historical artifacts remain byte-stable. They receive no calculation run,
backfill, inferred figures section, or regenerated labels on readback.

## 2. Why This Slice Exists

The current baseline calculation packs are executed only when the P36 live
analyst flags are enabled. On the deterministic report path no calculation runs,
so there is nothing for a figures composer to render. This is a computation and
freeze gap, independent of the N4 model fact-reference contract.

The N4 route may later let analyst atoms point to backend-owned figures, but it
does not replace this section. Calculated figures remain a model-independent
report surface and are the first path to a report containing real numbers.

## 3. Write-Once Calculation Boundary

The report-generation service constructs one immutable calculation prefix after
the complete evidence package is frozen and before any provider request is
built. The prefix contains:

- every calculation in the reviewed P36 deterministic catalogue;
- one freshness-inventory invocation for each reviewed role that requires it;
- `p36_calc_envelope_v2` results only; and
- canonical backend-pinned invocation arguments.

The prefix receives only `SavedEvidencePackageRead`, the reviewed tool registry,
and deterministic execution dependencies. It must not read current account or
market state, acquire public evidence, call a provider, inspect model output, or
mutate the frozen evidence.

Production report generation invokes the prefix once. Tests may call the pure
builder directly, but no production fallback may silently recompute it.

### 3.1 Validation-error reclassification prerequisite

The normalized-event identity containment must preserve the safe underlying
validation cause. When an alias-bearing input fails validation, the boundary
revalidates `_redact_normalized_event_identities(value)` and carries the
resulting redacted original message, location, and error category. A wrapper
must not replace that surviving cause with the generic `normalized event
identity validation failed` label merely because the original input contained
an event identity.

The generic identity error is permitted only when no underlying validation
failure survives redaction. In every path, `str(exception)`,
`errors(include_input=True)`, and `json(include_input=True)` remain free of raw
`evcar_...` and `evslot_...` values. Preserving the cause does not authorize
echoing the input, internal identities, provider data, or raw payloads.

This correction is a prerequisite to classifying the currently failing suite.
The reason is recorded verbatim from the boundary review:

> it produced a false label that survived scrutiny from both of us across three
> rounds, generating two wrong diagnoses from Claude E and two wrong rulings
> from me, while we were auditing for precisely that failure elsewhere. It also
> destroyed the evidence that would have settled the event question in round
> one.

After the reclassifier is corrected, every remaining failure is classified
individually as exactly one of:

- contract-shape;
- behavioural; or
- prompt-text-driven.

A behavioural expectation may change only after its old behavior is compared
with and rejected by a named contract rule. Prompt-text-driven expectations
must identify the exact reviewed prompt clause. Contract-shape expectations
must identify the exact schema or grammar change. Bulk flipping, blanket xfail,
or classification from a pre-reclassifier traceback is prohibited.

### 3.2 Evaluation semantics prerequisite

Freezing the deterministic prefix makes more unavailable calculation results
visible to artifact evaluation. That reachability does not change the meaning
of an evidence gap or a private value.

#### 3.2.1 Producer-owned evidence availability

Evidence-reference availability is a property of the reviewed producer, not of
every tool that consumes the reference. An unavailable calculation says that
the calculation did not run successfully; it does not say that each evidence
reference listed as its input is unavailable.

`tool_gaps_not_cited` and `tool_missing_context_surfaced` derive unavailable
references only from:

1. an unavailable result whose tool is the explicitly reviewed producer of that
   evidence reference; or
2. a result's explicit `summary_payload.unavailable_evidence_refs` declaration.

The producer relationship must be a closed backend-owned mapping. It must not be
inferred from result order, source labels, calculation names, or the mere
presence of a reference in `evidence_refs`. Calculation results are consumers
unless a future reviewed contract explicitly declares otherwise.

A reference with no producing result in the artifact is `unproduced`, not
`unavailable`. This contract does not merge that state into
`tool_gaps_not_cited`. If citation of unproduced references needs a guard, it
receives a separate check, detail message, tests, and review. The reader and
evaluation output must not use one label for both "this calculation could not
run" and "this evidence section is a gap."

Required regressions include an unavailable calculation consuming
`trade_intent_summary` while an available producer supplies that reference; the
reference remains citable. An explicit `unavailable_evidence_refs` declaration
continues to mark the named reference unavailable.

#### 3.2.2 Closed-vocabulary privacy values

`prompt_privacy_values` may exempt a string only through an explicit,
path-specific backend-owned closed vocabulary. The path must be declared, and
the value must validate against the corresponding `Literal`, enumeration,
reviewed registry, or immutable allowlist. A field name, a trusted object type,
or the fact that code produced the payload is not enough.

The exemption never applies to model-authored prose, source/provider text,
arbitrary labels, nested unknown keys, or any value-bearing member beneath
`summary_payload.value_labels`. In particular,
`value_labels[*].value`, `value_labels[*].value_label`, and equivalent future
value carriers remain fully subject to forbidden-value and secret-like scans.
No wildcard exemption for `value_labels`, `summary_payload`, or calculation
results is permitted.

Evaluation order is binding. A closed `_NEVER_EXEMPT` path/pattern set is
checked first. If it matches, the value is scanned and cannot be rescued by any
later allowlist. Only after that check may an exact declared path be compared
with its exact closed vocabulary. Exemption therefore requires both locks:

1. the path is explicitly allowlisted; and
2. the value is a member of that path's closed allowlist.

Neither lock may be replaced by prefix matching, suffix matching, field-name
matching, object trust, or a single global vocabulary. Every value carrier,
including all descendants of `value_labels`, belongs in `_NEVER_EXEMPT` and is
evaluated before path allowlisting.

Regression tests prove that each newly exempt closed field passes only its
declared vocabulary, while the same forbidden token in a calculated value,
free-form field, model text, or unknown path remains flagged. Existing
credential-like detection remains unchanged.

### 3.3 Live and deterministic reuse

The exact same in-memory result tuple is used for both purposes:

1. composing the frozen Calculated figures section; and
2. seeding the tool-mediated run when specialist generation is enabled.

The tool-mediated runner must not execute an equivalent deterministic
invocation again. Planned and baseline calculation requests are satisfied by
the precomputed tuple using the reviewed invocation identity
`(role_name, tool_name, canonical invocation_args)`. A missing required result,
duplicate non-identical result, or identity mismatch fails closed; it never
selects a row by position or recomputes from current state.

Non-calculation tools may continue through their existing reviewed path. This
contract does not alter provider dispatch, prompts, gates, role ordering, or
calculation formulas.

## 4. Frozen Artifact Contract

The internal frozen artifact remains the source of calculation provenance. Its
`tool_results` contains the v2 calculation prefix and `tool_result_count`
includes every newly frozen result. An increased count is expected because more
tools genuinely ran.

`SavedAgentTeamSummaryRead` gains one optional historical-compatible field:

```text
deterministic_figures: SavedDeterministicFiguresRead | None = None
```

`SavedDeterministicFiguresRead` has exactly:

```text
contract_version: Literal["p36_deterministic_figures_v1"]
section_markdown: str
figure_row_count: int >= 0
contributing_tool_result_count: int >= 0
```

The section is composed once from the same v2 tuple before persistence. Its
markdown and counts are frozen values, not a read-time view over current labels
or code.

When `deterministic_figures` is present:

- the summary must carry an internal frozen tool-run artifact;
- every contributing result must be a validated v2 calculation result in that
  artifact;
- `contributing_tool_result_count` must match the contributing result set;
- `figure_row_count` must match the frozen table rows; and
- the saved markdown must pass the existing deterministic metric, privacy,
  identifier, and advice safety checks.

The artifact may also carry non-calculation tool results. Therefore
`contributing_tool_result_count` need not equal the complete
`tool_result_count`, but it may never exceed it.

A failed invariant prevents finalization. It must not be repaired by dropping
provenance, recomputing, or rendering a partial table from whichever rows pass.

## 5. Label And Value Rules

Only validated v2 rows with a non-empty backend-owned instance-qualified display
label and validated value may contribute. A v1 result, missing label, missing
slot identity, unresolved instance, duplicate instance, or unsupported fact
contributes no row. The composer never humanizes an internal key or asks a model
to supply a label.

Rows follow the reviewed calculation order and reviewed instance order.
Deduplication is by frozen fact instance, not rendered string. Internal fact
keys, tool names, slot IDs, carrier references, calculation aliases, invocation
arguments, provider fields, and account identifiers never enter the markdown.

Claude H reviews all currently visible labels in table context before the first
live acceptance run. That review gates live acceptance, not structural offline
implementation. A label correction made after a report is saved applies only to
future reports; historical readback keeps its frozen markdown unchanged.

## 6. Reader Projection

`AgentTeamReportRead` gains one nullable lossy projection:

```text
calculated_figures: AgentTeamReportCalculatedFiguresRead | None
```

with exactly:

```text
section_markdown: str
figure_row_count: int >= 0
```

The projection copies the frozen fields from `SavedDeterministicFiguresRead`.
It does not expose `contract_version`, tool results, tool counts, fact keys,
slots, invocation arguments, audit fields, or provider/run internals.

The Reports API summary continues to omit `tool_run_artifact`. The browser
renders only `calculated_figures.section_markdown`; it performs no financial
calculation, label lookup, row reconstruction, status inference, or fallback to
legacy summaries.

The section appears as a secondary report section after specialist role sections
and before saved scope/source provenance. It remains visible when specialist
sections are empty or withheld, provided the frozen figures carrier exists. It
must not be styled as an alert, recommendation, score, actionability judgment,
or substitute specialist conclusion.

Any Markdown export of the Agent Team report uses the same frozen reader
projection and places the section in the same logical order. Export must not use
the standalone legacy renderer or recalculate figures.

## 7. Exact Reader Wording

The heading is exactly:

```text
## Calculated figures
```

When at least one row is available, the introduction is exactly:

```text
Every figure below was calculated from the evidence frozen for this review. Both the value and its description are fixed by the system; no analyst model produced or described them.
```

When no row is available, the complete section is exactly:

```text
## Calculated figures
No calculated figures were available from the evidence frozen for this review.
```

Reader-facing text in this section must not use `backend`, `reviewed`,
`verified`, or wording that implies a person checked the figures. It must not
state that evidence was absent merely because a v2 labelled row was unavailable.

## 8. Failure And Retry Semantics

Deterministic calculation or composition failure occurs before provider spend
and prevents provider dispatch for that attempt. It returns through the existing
same-workspace preparation/finalization failure boundary and must not create a
false complete report.

After the figures carrier and evidence are frozen, a provider outage or content
withhold does not remove or recompute them. Provider-availability retry reuses
the exact frozen evidence and figures on the same report/run history. A retry
must not execute the deterministic prefix again.

Persistence failure never claims the report or figures were saved. Recovery
uses the existing idempotent report finalization/read status; it does not rebuild
the section from current data.

## 9. Compatibility

- Historical artifacts with no carrier project `calculated_figures = None`.
- Historical v1 calculation envelopes are readable internally but do not create
  figures and are never upgraded.
- The existing standalone deterministic summary remains test/internal legacy
  compatibility until explicitly deprecated. It is not a production reader
  fallback.
- The current report schema version may remain unchanged only if its additive
  nullable-field policy already covers this carrier. Otherwise the saved-summary
  schema version must be bumped without mutating historical artifacts.
- No database migration is required because the carrier lives inside the saved
  artifact JSON.

## 10. Required Verification

1. Deterministic-template generation executes the complete reviewed calculation
   prefix at v2 and freezes it with zero provider calls.
2. Tool-mediated generation reuses the exact prefix; an execution spy proves no
   equivalent calculation runs twice.
3. The prefix is constructed only after evidence freeze and uses no ambient
   account, source, market-data, provider, or model lookup.
4. The frozen artifact includes every contributing v2 result and its exact
   `tool_result_count`; figures counts match the frozen rows.
5. Repeated readback and export are byte-stable while calculation, source,
   provider, label, and generation entry points are patched to fail if called.
6. Historical artifacts without the carrier remain readable and project null.
7. v1-only input renders the exact empty wording and no unlabelled row.
8. Missing labels, malformed values, duplicate slots, unknown facts, and
   unsupported invocation identities fail closed without internal identity in
   errors or projections.
9. Provider unavailable, partial, and content-withheld reports retain the same
   frozen figures section; retry does not rerun calculations.
10. API and browser payloads contain no tool artifact, fact key, tool name,
    `slot_id`, `evcar_`, `evslot_`, invocation argument, provider diagnostic, or
    private account identifier.
11. The Reports reader renders the exact heading, introduction, table, and empty
    copy from the frozen field, including a report with zero specialist sections.
12. The reader uses a neutral secondary treatment in light/dark and compact
    layouts with no overflow and no advice or actionability wording.
13. Every current visible figure label is reviewed by Claude H in rendered table
    context before the first live acceptance run.

## 11. Implementation Sequence

### DFIG-T0 - Identity-safe validation error reclassifier

Owner: Claude E. Status: `in_progress`; blocks fixture classification and the
figures checkpoint.

- Preserve the redacted original validation cause through every alias-bearing
  schema wrapper.
- Retain the existing no-echo guarantees across all three Pydantic exception
  representations.
- Add regressions proving that distinct safe underlying causes remain distinct
  after redaction and are not relabelled as the generic identity failure.
- Run the affected suite before classifying any remaining failure.

### DFIG-T0B - Evaluation semantic corrections

Owner: Claude E. Status: `in_progress`; blocks the remaining fixture
classification.

- Replace the unavailable-reference union with the producer/explicit-gap rule
  in Section 3.2.1.
- Keep `unproduced` separate and do not invent a guard or reuse the gap label in
  this slice.
- Add only explicit path-and-vocabulary privacy exemptions under Section 3.2.2;
  calculation values remain scanned without exception.
- Add focused positive and negative regressions for both checks.
- Re-run the affected suite before judging the remaining five failures.

### DFIG-T1 - Shared write-once v2 prefix and frozen carrier

Owner: Claude E. Status: `in_progress`; commit held behind DFIG-T0, DFIG-T0B,
and the individual fixture classification below.

- Make the standalone calculation builder accept and emit v2 explicitly.
- Extract one pure shared prefix used by deterministic and tool-mediated report
  paths.
- Add the frozen carrier, invariants, internal provenance tests, and the lossy
  backend `AgentTeamReportRead` projection defined in Section 6.
- Reuse precomputed results in the runner and prove no duplicate calculation.
- Apply the exact Section 7 wording to the existing figures composer.
- After DFIG-T0 is green, classify each remaining failure independently as
  contract-shape, behavioural, or prompt-text-driven. Record the contract basis
  before changing any behavioural expectation; do not bulk-update fixtures.
- No frontend work and no provider call.

### DFIG-T2 - Lossy read projection and Reports rendering

Owner: Codex F after DFIG-T1 PASS. Status: `blocked`.

- Consume the reviewed backend projection in the minimal TypeScript mirror.
- Render the frozen Markdown as a neutral secondary section.
- Add synthetic non-recomputation, empty-role, privacy, responsive, and theme
  coverage.
- Do not read internal tool artifacts or calculate in the browser.

### DFIG-T3 - Label and boundary review

Owners: Claude H and Claude G. Status: `blocked`.

- Claude H reviews all labels in rendered table context.
- Claude G reviews freeze/provenance/privacy and zero-provider-spend boundaries.
- Claude B performs final contract confirmation.

### DFIG-T4 - Founder acceptance

Owner: founder. Status: `blocked`.

- Run one smallest-useful-scope report on the preset Gemini configuration only
  after DFIG-T1 through DFIG-T3 pass.
- Count rendered figures per section; gate outcomes alone are insufficient.
- Do not use the sealed holdout.

## 12. Out Of Scope

- model selection or a model picker;
- prompt or fact-reference changes;
- provider/model routing changes;
- gate, threshold, word-window, or advice-policy changes;
- new calculations, sources, providers, frameworks, or billing behavior;
- current-state recomputation on saved-report read;
- live acceptance before label and boundary review; and
- sealed-holdout access.
