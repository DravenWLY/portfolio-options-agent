# Phase 36 T7 Agent Section Content Contract

Status: finalized for P36-T7 F-DIR-1 implementation; Claude G's two K1R
required edits applied in place 2026-07-20 (availability row 2 extension;
whole-synthesis-document non-embedding rule). First implementation pass
returned BLOCKED on the composer embed + read-side suppression; Claude G
re-review required before commit.

## K1R Finalization

K2B/K2C is the committed baseline at `393af1a`. This contract now authorizes
only the backend composition and Markdown-projection change described below.
It does not authorize a schema, route, source, provider, prompt, validator, or
frontend change.

The existing frozen `SavedAgentTeamRoleSummaryRead` read contract is sufficient
for this slice: `live_report_markdown` supplies `Analysis`; `summary_markdown`
supplies `Frozen debugging details`; and the existing role status, provider
status, warning codes, unavailable reason, and evidence references supply the
reviewed metadata. No additive read-contract field is approved for K1R.

If Codex C cannot make the two-part projection solely from those existing
frozen fields without inferring content, combining fields, or exposing a new
value, implementation must stop and return the smallest additive read-contract
proposal for Codex B and Claude G review. It must not invent a fallback field
or repurpose a currently private field.

## Purpose

The 2026-07-20 five-role internal run completed safely but the analyst live
sections were withheld by output gates. This contract makes that state legible
without turning each role section into a mixed wall of role prose, deterministic
facts, and status codes.

This is a composition and projection contract only. It changes neither output
gates nor prompts, evidence acquisition, provider behavior, persistence, source
rights, frozen-readback behavior, or the Portfolio Manager prompt.

## Scope

Applies to the tool-mediated saved-report role sections in the backend composer,
the generated Markdown projection, and a later frontend read-only rendering.
It applies equally to a newly generated report and historical frozen readback.

It does not apply to the legacy console, a live Agent Console run, or the
deterministic Trade Review surface.

## Binding Rendering Rule

For each role, the report has two explicitly labeled parts:

1. `Analysis`: only the accepted live analysis authored for that same role.
2. `Frozen debugging details`: backend-owned, historical facts about that role's
   evidence, freshness, scope, availability, caveats, and output review status.

`Analysis` must render `live_report_markdown` verbatim when it is present and
accepted. It must not append, prepend, or interleave `summary_markdown`,
deterministic finding text, freshness narration, scope narration, tool status,
warning labels, citations, or text from another role. This is the only
user-facing analyst narrative in the primary role section.

If accepted live analysis is absent, `Analysis` renders exactly one static,
closed-vocabulary line selected by backend status:

| Condition | Visible analysis line |
| --- | --- |
| A safety or output gate withheld the role prose | `Live analysis was withheld by review safeguards.` |
| Provider or role execution was unavailable, or no live analysis was attempted for this saved report | `Live analysis was unavailable for this saved report.` |
| No role evidence was available | `Analysis was not available from the frozen evidence package.` |

The line is an availability disclosure, not an explanation, conclusion, or
recommendation. It contains no raw warning code, private data, provider detail,
or inference about the trade.

## Frozen Debugging Details

The debugging subsection is clearly labeled `Frozen debugging details`, is
visually and semantically secondary to `Analysis`, and is the sole location in
this projection for deterministic role material. It may show only data already
permitted in the frozen report read contract and only for the same role:

- the role's deterministic `summary_markdown` or deterministic findings;
- humanized availability, freshness, scope, caveat, and warning labels;
- safe evidence/provenance labels and opaque reviewed references already allowed
  by the saved-report contract;
- the closed availability state used for the Analysis line.

It must not show raw tool payloads, URLs, prompts, traces, provider responses,
provider keys, account/provider/broker identifiers, account numbers, balances,
buying power, holdings, positions, quantities, lots, or any current-state data.
Codes are humanized through the existing display-label path. Unknown internal
tokens remain unavailable rather than being rendered as raw text.

The subsection is a frozen audit aid, not a second analyst narrative. It does
not render a new calculation, recompute evidence, or cause a source or provider
call. Historical reports render exactly their saved content.

## Cross-Role Separation

- An analyst's `Analysis` can contain only that analyst's accepted role prose.
- Deterministic facts assigned to one role cannot be copied into another
  analyst's Analysis.
- The Portfolio Manager section contains only the Portfolio Manager's accepted
  synthesis. It may make a high-level, non-verdict-capable synthesis of the
  frozen package but must not embed an analyst's `live_report_markdown`,
  deterministic section, or debugging subsection verbatim.
- The final synthesis document as a whole must not embed any analyst's
  `live_report_markdown` or its absence-fallback line. The existing Market
  context embed of the Technical Analyst note is removed by this contract; the
  deterministic market-context table remains. This non-embedding rule is a
  composition invariant for newly generated documents; historical frozen
  documents render exactly their saved content.
- This contract does not change the existing PM prompt input or PM gate. It
  constrains only user-facing composition and readback projection.

## Required Behavior and Tests

Codex C's implementation must add focused offline tests that prove:

1. accepted role prose appears only in its own `Analysis` subsection;
2. deterministic role facts appear only in that role's `Frozen debugging
   details`, never mixed into `Analysis`;
3. each withheld/unavailable/no-evidence state renders exactly one approved
   availability line and preserves its humanized debugging metadata;
4. the PM section does not reproduce any analyst section verbatim;
5. frozen readback is byte-stable and performs zero provider/source calls;
6. all current output safety, private-data, URL, advice, order, execution,
   safe-to-trade, ready-to-trade, and guaranteed-return checks remain green;
7. gate outcomes and warning-code semantics are unchanged from the pre-slice
   runner for the same deterministic and fake-provider inputs.

8. the implementation reads only the saved role summary and frozen artifact;
   it performs no provider, source, selector, Account Details, or current-scope
   lookup while composing either subsection.

No schema expansion is approved for this slice. If the existing frozen role
summary cannot represent the two subsections without guessing, stop and return
the smallest additive read-contract proposal for Codex B and Claude G review.

## Delivery Sequence

1. Codex C implements only this composition/projection change against the
   finalized K1R contract and committed K2B/K2C baseline.
2. Codex B performs contract/readback review.
3. Claude G performs the final architecture/privacy review of the implemented
   projection before it is accepted.
4. The frontend follows later, display-only, using the same two-part rule and
   no new report fields.

## Non-Goals

- No output-gate threshold or validator change.
- No prompt tuning, provider change, source expansion, or live run.
- No frontend implementation in this slice.
- No second live validation without fresh founder authorization.

## Amendment — K3 additive status field (Codex B binding decision, K3A-R1)

Recorded by Claude E at Codex B's direction while resolving the P36-T7-K3A
design blockers. See
`docs/claude-e-agentic/PHASE_36_T7_K3A_ANALYST_OUTPUT_SURVIVAL_DESIGN.md` §5.

K3 authorizes **exactly two** additive fields and no other expansion:

```python
analysis_status: Literal[
    "accepted", "withheld_by_review", "provider_unavailable", "no_evidence"
] | None = None
```

- It is added to the frozen source model and to the read projection.
- It is **nullable with default `None`**. It must not default to
  `no_evidence`: a pre-K3 artifact never had this state evaluated, and
  stamping one would retroactively assert a status that was never determined.
- **Historical artifacts carrying `None` retain the existing K1-compatible
  projection behavior exactly** — the two-part rendering rule above is
  unchanged for them. No migration and no backfill.
- Every newly generated K3 role writes a non-null value, asserted by test.
- `analysis_status == "accepted"` becomes the sole signal that a role's
  `Analysis` may render composed live analysis for a K3 run; any other
  non-null value renders exactly one approved availability line from the table
  above. A completed provider request is explicitly not sufficient.

K3 also authorizes this metadata-only frozen tool-run artifact field:

```python
pm_fallback_reason: Literal["unavailable", "gate_drop"] | None = None
```

- It has a closed vocabulary and defaults to `None` for successful synthesis
  and legacy artifacts.
- It records only the deterministic PM fallback category after the P36-T7-L1
  regression; it does not expose provider content, prompts, calculations, or
  new report facts.
- It is rendered solely through one of the two approved static PM fallback
  disclosure lines, never as free-form metadata or new user-visible prose.

No other field, subsection, or projection behavior is expanded by K3. The
binding rendering rule, cross-role separation rule, and privacy constraints of
this contract remain in force unchanged.

## Amendment — M2 truncation status (Codex B binding decision, M2-R1)

Recorded by Claude E at Codex B's direction while resolving the P36-T7-M2
design blockers. See
`docs/claude-e-agentic/PHASE_36_T7_M2_ANALYST_CONSTRAINT_REMOVAL.md` §8.1.

The L2 run classified a Fundamentals response as `provider_unavailable` while
`provider_status` was `ok` — a **content** outcome reported as an
**availability** outcome. M2 splits the two. The `analysis_status`
enumeration above gains exactly one additive value:

```python
analysis_status: Literal[
    "accepted", "withheld_by_review", "provider_unavailable",
    "note_incomplete_response", "no_evidence"
] | None = None
```

- `note_incomplete_response` is set **only** when the provider returned a
  response whose finish reason is `length`. Every other outcome keeps its
  current classification: transport failure, auth error, timeout, and
  quota/rate-limit results remain `provider_unavailable`.
- One additive closed warning code accompanies it:
  `live_note_incomplete_response`.
- The rendering table above gains exactly one row:

| Condition | Visible analysis line |
| --- | --- |
| The live response arrived incomplete | `Live analysis was incomplete for this saved report.` |

  The line follows the same rule as the others: an availability disclosure,
  not an explanation, conclusion, or recommendation. It discloses no provider
  detail, no internals, and no blame.
- **Historical artifacts remain `analysis_status = None` with unchanged
  behavior.** No migration, no backfill, no re-derivation.
- No gate, threshold, source, provider, PM-prompt, or
  no-facts/advice/privacy rule changes accompany this value.

## Amendment — N1 closed-code failure diagnostics (Codex B, pending Claude G review)

The AAPL and TSLA live runs showed that the existing coarse values
`analyst_note_no_facts_blocked` and `pm_fallback_reason = "gate_drop"` are
insufficient to identify the failing rule without retaining model prose. N1
therefore authorizes two additive, metadata-only diagnostics.

Each analyst role summary and its frozen audited finding set gain:

```python
analyst_note_failure_code: Literal[
    "note_unparseable", "note_field_empty", "note_clause_punctuation",
    "note_verify_form", "no_facts_number", "no_facts_date",
    "no_facts_identity", "no_facts_internal_token", "no_facts_markup",
    "no_facts_vocabulary", "advice_boundary", "length_below_window",
    "length_above_window",
] | None = None
```

- The value records the final failed AnalystNote parser or note-validation
  rule only. A later successful bounded recovery leaves it `None`.
- Backend-composed section-gate flags remain in existing warning metadata and
  do not populate this field.
- The field is never rendered as report prose and contains no model text,
  evidence label, identifier, prompt, or provider payload.

The frozen tool-run artifact gains:

```python
pm_gate_failure_code: Literal[
    "numeric_provenance_blocked", "identifier_privacy_blocked",
    "identifier_ambiguous_dropped", "advice_boundary_blocked",
    "structure_contract_blocked", "grounding_blocked",
] | None = None
```

- It is populated only when the PM's existing v3 validator returns a specific
  flag. Transport/unavailability and malformed-response fallbacks keep it
  `None` and remain classified by `pm_fallback_reason`.
- It does not change PM acceptance, fallback, composition, or rendering.

Both fields are nullable with default `None`. Historical artifacts validate
without migration, backfill, provider rerun, source fetch, or inferred
diagnostic values. No gate, threshold, prompt, source, provider, report prose,
or frontend behavior changes are authorized by this amendment.

## Amendment — N4-A Atomic Analyst Output Contract

This amendment authorizes the atomic analyst-output contract described in
`docs/claude-e-agentic/PHASE_36_T7_N4A_ATOMIC_CONTRACT_DESIGN.md` §§2.1–2.4
and §5.2. It applies only to newly generated N4 analyst sections. Historical
artifacts keep the K1R projection exactly as frozen; they are not parsed,
backfilled, or recomposed into atoms.

### Model Atom Shape

For each of the four analyst roles, the live provider may return only an
ordered list of atoms. Each atom has exactly these model-authored fields:

```json
{"function": "<closed per-role code>", "claim_type": "evidential" | "connective", "text": "<self-contained statement>"}
```

The model supplies no evidence reference, reference choice, count, word
length, identifier, source label, value, date, metadata, or citation. An
unknown field is discarded at the parse boundary and never reaches composition,
diagnostics, a re-ask, a frozen artifact, or readback.

The closed function vocabulary is role-specific:

| Role | Required functions | Optional functions |
| --- | --- | --- |
| `risk_management_agent` | `scope_coverage`, `input_vintage`, `dominant_limitation`, `verification` | `structure_shape`, `concentration_context` |
| `technical_analyst` | `window_adequacy`, `recency_against_review`, `dominant_limitation`, `verification` | `range_context`, `volatility_context` |
| `fundamentals_analyst` | `record_coverage`, `record_recency`, `dominant_limitation`, `verification` | `profile_statement_relation` |
| `news_analyst` | `record_composition`, `record_absence`, `dominant_limitation`, `verification` | `timing_against_review` |

`dominant_limitation` is required for every analyst role. It is a constrained
salience judgement about which evidence limitation deserves attention; it is
not a verdict about the trade, recommendation, ranking of an action, or a
model-selected support claim.

### Backend-Owned Routing, References, And Composition

The backend owns a deterministic `function -> evidence-subset` map for each
role. It resolves that map without reading atom text and attaches only the
resulting same-role reviewed references. The model never selects, ranks, or
attaches a reference at any granularity.

The backend composes exactly one table per section: the existing deterministic
evidence table. Its header row is the first `|` line in the section, and its
final row is the section's final non-empty line. No atom-adjacent table row is
rendered at any position.

For each retained `evidential` atom, the backend deterministically maps the
atom's declared function to its same-role evidence subset without reading atom
text. It renders one row in that existing table, keyed by a closed,
backend-owned `function -> display label` map in the `Context item` column.
The remaining cells contain only that role's reviewed evidence from the
existing approved display-label path. The atom carrying `dominant_limitation`
is marked through the approved status vocabulary in `Status/caveat`.
Association between an atom and evidence is by function key, never physical
line adjacency.

Before use, every member of the closed function-display and status
vocabularies must be screened against `INVENTED_LEVEL_PATTERNS` from
`report_output_safety.py`. Implementation must include a unit test asserting
that no active vocabulary member matches any pattern. This is a composition
precondition, not a post-freeze report failure: an unsafe backend-owned label
must be rejected before it can cause the document-level safety pass to discard
the whole report.

Every value, label, and as-of date in a function-keyed row must be drawn from
the same role's surfaced facts. A value or as-of date from another role fails
role-scoped numeric provenance deterministically and is prohibited. A function
that resolves to an empty reviewed subset must render an explicit approved
unavailable row; its atom is retained and the row is never silently omitted.
Reference labels must be normalized so they cannot introduce a table delimiter,
raw value, URL, opaque identifier, or unreviewed text. A `connective` atom
renders only its backend-owned attribution-frame prose sentence and no
function-keyed evidence row. It runs all claim-bearing checks plus the
additive connective-claim checks. `claim_type` is therefore a routing hint
that may add scrutiny but can never suppress a gate that would apply to an
evidential atom.

This narrowly supersedes K1R's statement that `Analysis` must contain only
verbatim model prose and must not contain citations. For N4 atoms,
`live_report_markdown` is the frozen, backend-composed accepted Analysis: it
contains retained model text only within deterministic frames and may contain
the backend-attached safe reference labels described above. It must not contain
raw source values, URLs, opaque identifiers, deterministic findings from a
different role, or any data outside the atom's mapped same-role subset.

No additive read-contract field is authorized by this amendment. The fully
composed section remains frozen in the existing `live_report_markdown`; the
existing role-level `evidence_references` remains a role-level union for the
debugging subsection. If implementation cannot preserve function-keyed routing
and byte-stable readback with those existing frozen fields, it must stop and
return the smallest additive frozen-field proposal for Codex B and Claude G
review.

### Atom Independence And Length Accounting

An atom must stand alone after any other atom is dropped. Cross-atom backward
references, dangling pronouns, and sequence-dependent connectors are rejected.
Contrast, comparison, causality, and qualification remain permitted when their
antecedents are wholly inside the same atom.

The design carries three distinct rendering measures which implementation and
diagnostics must never conflate:

- Model atom text is planned at approximately **25 words**.
- The backend-rendered sentence is planned at approximately **30 words**,
  including the deterministic frame; the existing word gate counts this
  rendered sentence.
- Function-keyed rows are part of the existing deterministic table and are
  excluded from the existing word gate because that gate counts only lines
  that do not begin with `#` or `|`. They add no prose words and are not part
  of the 30-word rendered-sentence budget.

These are sizing measures, not newly authorized word-window thresholds or a
survivability floor. The current role windows, gates, and thresholds remain
unchanged. Any post-drop length result remains a section-level outcome, and
future atom diagnostics must record pre-drop and post-drop composed rendered
word counts separately.

The budget closes under this mandatory rendering rule: public roles compose at
approximately `11 * 30 = 330` counted prose words against the existing
400-word ceiling, and Risk composes at approximately `13 * 30 = 390` counted
prose words against its existing 450-word ceiling. Function-keyed rows remain
visible within the deterministic table but do not consume the gate's prose
budget. Implementation must add a regression test proving the deterministic
table is the first and final table content, that function-keyed rows add zero
counted prose words, and that the existing word counter reports these same
prose totals for public and Risk planning fixtures. A change to the
word-counter inclusion rule is out of scope and requires a new contract review.

Before implementation, compose representative public and Risk sections under
this amendment and run the real unchanged
`validate_p36_risk_analysis_section` and
`validate_p36_public_analysis_section` validators with each role's own
`role_results`. Implementation stops on any validator failure and returns the
exact flag; no validator, threshold, or gate constant may be adjusted to make
a composition pass. The probe set must show that a function-keyed row carrying
another role's as-of date fails, proving the role-scoped provenance boundary.

### Preserved Boundaries

This amendment does not authorize a gate or threshold change, source/provider
change, PM prompt or PM synthesis change, live run, frontend change, model
reference selection, raw model-response persistence, or a new persistence
surface. The K1R two-part display rule, cross-role separation, privacy
containment, and frozen-readback zero-rerun requirements remain binding except
for the narrow N4 Analysis composition rule above.

## Amendment — N3-D1 Frozen Fundamentals Period Semantics

This amendment replaces the display-label parsing used by the current
reported-statement comparison path. `as_of_label`, section `as_of`, and
section `collected_at` are display/freshness fields and are never a source for
fiscal-period, filing-date, or flow-length inference.

For newly frozen FMP reported-statement facts, an additive optional structured
statement-period object is attached directly to each normalized fact. The
direct attachment avoids a later fact-to-period join. Historical facts retain
`statement_period=None`; they are not backfilled or reinterpreted.

The structured object contains only:

```text
statement_group: income_statement | balance_sheet | cash_flow
measure_kind: stock | flow
fiscal_period_end: date
period_type: quarter | annual | ttm | other | null
filing_date: date | null
period_start: date | null
```

`measure_kind` is mandatory and is not inferred from a missing period field.
Balance-sheet facts are `stock`: they use `fiscal_period_end` and have
`period_type=None`. Income-statement and cash-flow facts are `flow`: they
require a resolvable `period_type` and render by period type plus period end,
never as an instant "as of" value. `period_start` is captured only when the
provider explicitly supplies one; no day count is inferred from a fiscal token
or rendered to users.

`fiscal_period_end` is populated only from the explicit FMP statement-row
period-end field `date`, after strict date normalization. The generic
`report_date` / `reportDate`, `acceptedDate`, `fillingDate`, filing date, and
retrieval timestamp must never populate it. If that explicit period-end field
is absent or malformed, the period is not established: it is withheld with
`fundamentals_period_end_not_established`, never substituted from the generic
or acceptance date already in hand.

`filing_date` is populated only from an explicitly filing-date-semantic source
field (FMP `fillingDate` when available). A generic report date, fiscal-period
end, acceptance datetime, or retrieval timestamp must not populate it. N3-D1
does not render a captured filing date; absent filing/retrieval data remains
honestly not disclosed.

If the newest reporting period cannot be established, the affected statement
section is withheld with `fundamentals_period_end_not_established`. If a flow
group has a period end but lacks a resolvable period type, that group is
withheld with `fundamentals_period_length_not_established`; valid stock facts
from a co-present balance sheet remain available. Group unavailability is
represented by the existing section-level availability/caveat boundary; it is
not duplicated on every fact. No retrieval time may rescue either condition.

`calc_period_change` (C12) must read this structured metadata only. It orders
by `fiscal_period_end`, compares only compatible flow period types, and returns
the existing honest unavailable result when required metadata is absent or
incompatible. It must not parse `as_of_label` or fall back to section dates.

Required tests cover: stock versus flow rendering, text-only fiscal labels,
missing period end with a present retrieval timestamp, missing period type for
a flow group while a balance sheet remains usable, `acceptedDate` versus
`fillingDate`, mixed-period snapshots, historical compatibility, and frozen
readback with zero source/provider calls. They must also prove that a fact with
only a generic report/acceptance date is withheld with
`fundamentals_period_end_not_established`, rather than receiving a populated
`fiscal_period_end`. This amendment authorizes no new source, provider, gate,
threshold, PM, frontend, or live-run behavior.

## Amendment -- N3-C Portfolio Manager Pre-Freeze Read-Contract Validation

### Purpose

The Portfolio Manager's typed synthesis is currently validated by its v3 gate
before it is frozen. The final composed synthesis document is also subject to
the report read-contract safety scan, but discovering a failure only after the
typed synthesis has been accepted creates a non-recoverable post-freeze
failure. N3-C moves that same final-document safety decision before freeze. It
does not remove, weaken, defer, or exempt the existing read-time scan.

### Binding Behavior

After a PM response has passed `validate_p36_pm_synthesis`, the runner must
compose the exact candidate final-synthesis Markdown using the same frozen
evidence, audited findings, tool results, evidence references, and report
generation timestamp that the saved report would use. Before accepting or
freezing the typed PM synthesis, it must run
`validate_agent_team_report_output` over that composed candidate in the same
evidence-package context used by saved-report validation.

The candidate scan covers the final composed synthesis document, not merely
the PM's individual typed fields. It must therefore include backend-composed
headings, deterministic frames, fallback-free PM content, and all rendered PM
typed fields. The implementation must not substitute a partial string, an
uncomposed typed payload, a readback projection, or a scan with absent evidence
context.

If the candidate scan passes, the PM synthesis remains accepted and follows
the existing persistence path. If it fails, the runner must discard the
candidate before freeze, persist no PM model prose or typed PM content, set
`pm_fallback_reason="gate_drop"`, and render the existing deterministic PM
fallback. The normal saved-report/readback validation still runs on that
fallback document. No retry beyond the PM loop's existing bounded behavior is
authorized by a candidate-scan failure.

### Closed Diagnostics

Every N3-C candidate-scan failure must populate `pm_gate_failure_code` with a
closed, backend-owned category. It must never retain exception text, model
text, matched phrases, identifiers, URLs, source payloads, or raw scan paths.
The existing PM gate values remain unchanged. The closed vocabulary expands
only as needed for the final read-contract scan:

```text
private_leak_blocked
source_leak_blocked
invented_metric_blocked
display_token_blocked
evidence_reference_blocked
read_contract_validation_blocked
```

The implementation must classify known scan categories deterministically. A
validation error that cannot be assigned to a known category maps only to
`read_contract_validation_blocked`; it still fails closed. The diagnostic is
metadata-only and is not added to user-visible synthesis prose. Historical
artifacts retain `pm_gate_failure_code=None` unless already populated under the
existing N1 contract; no migration, backfill, provider rerun, or source fetch
is allowed.

### Required Tests and Boundaries

Tests must prove all of the following with fake PM responses and frozen
synthetic evidence only:

1. a candidate that passes the v3 PM gate but fails each representative
   read-contract category is rejected before freeze, has
   `pm_fallback_reason="gate_drop"`, records only its closed failure code, and
   produces the deterministic PM fallback;
2. no rejected PM typed field or model prose appears in the frozen tool-run
   artifact, final synthesis, readback, diagnostics, or logs;
3. an accepted PM candidate is composed and persisted unchanged, and frozen
   readback remains byte-stable with zero provider/source calls;
4. the existing read-time `validate_agent_team_report_output` call remains in
   place and still rejects an independently constructed unsafe frozen payload;
5. legacy artifacts with no new diagnostic value validate unchanged.

N3-C authorizes no gate or threshold change, no PM prompt change, no source or
provider change, no new persistence field, no frontend work, and no live run.
The only schema change permitted is the additive expansion of the existing
closed `P36PmGateFailureCode` vocabulary required above. If implementation
cannot run the exact final-synthesis scan before freeze using existing frozen
fields, it must stop and return the smallest contract proposal for Codex B and
Claude G review.
