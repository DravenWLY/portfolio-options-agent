# Phase 36 T7-N4-R — Required-Function Redundancy Amendment

Status: PASS — Claude G approved the B1 distinctness wording, B3 no-claim-type
constraint, and exact-duplicate evidence-row suppression rule. Implementation
is complete in the working tree and awaits Claude G's required diff review
before commit. No remeasurement or live calls are authorized.
Owner: Claude E
Amends: the N4-A atomic contract (redundancy is the survivability mechanism)
and the K3B/N4 analyst prompts.

## R1 revision — measurement-parity correction

Codex B's review found one blocker: the measurement harness bypasses
`_complete_n4_analyst_atoms` and calls `validate_n4_atoms` directly
(`n4_atom_measurement.py:712`, inside `_evaluate_atoms`). If Stage 1 lived only
in the runner, redundancy would be **enforced in production but invisible to the
batch** — under-supply would silently vanish from the measured distribution and
the corpus could not report how often the model fails the floor.

R1 fixes this by making Stage 1 **one shared pure helper consumed by both
paths**. Changes from the reviewed version: §1 (one helper, two consumers),
new §3.1 (measurement path — record, don't re-ask), §5 (measurement vocab is
additive), §6 (new parity regression 7), §7 (three edit sites). Everything else
is unchanged.

## 0. Why a prompt instruction is not enough

The completed measurement tested a 4-atom shape, not the N4-A design. N4-A
specified ~8 required-coverage atoms via **2× redundancy per required
function** — the redundancy *is* the survivability mechanism: with one atom per
function, a single atom-local rejection destroys that function's coverage
(observed collapse: raw 15/15 → 7/15 Risk, 5/15 Technical).

**A static prompt instruction ("two atoms per required function") is advisory.**
The runner requires only one *retained* atom per required function
(`_complete_n4_analyst_atoms`, `tool_mediated_runner.py:1263`), so a
non-compliant model is accepted at 1×, and the survivability claim has no
binding basis. Codex B's parity review confirmed the composition tolerates
duplicates safely (per-atom rows, read-only bindings, order and frozen atom
outcomes preserved); the missing piece is **enforcement**. This amendment adds
it as a binding two-stage floor.

## 1. The binding two-stage redundancy floor

### Stage 1 — parsed-note redundancy floor (NEW)

**Before atom-local validation, every required function must occur at least
twice in the parsed N4 atom list.** Evaluated on `note.atoms` immediately after
`parse_analyst_note_diagnostic`, prior to `validate_n4_atoms`. A note in which
any required function occurs fewer than twice fails the redundancy floor and is
withheld — recoverably in production (§3), so the model is asked to supply the
missing redundancy rather than the run being lost.

This makes redundancy **mandatory, not advisory**: an accepted note provably
carried a 2× margin for every required function, so the measurement tests the
N4-A design.

- Counted on the raw parsed function codes, duplicates included. Optional
  functions are not counted (§2).
- `claim_type` is not consulted at Stage 1 — a required function's two
  occurrences may be any claim types; composition/table routing handles the
  rest per the unchanged Route D path.

### Stage 1 is one shared helper, two consumers (R1)

The floor is a single pure predicate, and **both** the production runner and the
measurement harness call it — that is what closes the parity gap. There are two
atom-local `validate_n4_atoms` call sites, and Stage 1 sits immediately before
each:

| Consumer | File / site | Stage-1 call point | On failure |
| --- | --- | --- | --- |
| Production | `tool_mediated_runner.py:1253` (`_complete_n4_analyst_atoms`) | before `validate_n4_atoms` | bounded static re-ask, then clean withhold (§3) |
| Measurement | `n4_atom_measurement.py:712` (`_evaluate_atoms`, reached from `_execute_case`) | after parse, before `validate_n4_atoms` | record `note_redundancy_floor`, **no re-ask** (§3.1) |

The predicate is identical in both; only the *response* to a failure differs —
recover-then-withhold in production, record-and-move-on in measurement. That is
the definition of parity here: the same note that is withheld in production is
counted as `note_redundancy_floor` in the batch.

### Stage 2 — retained-atom composition floor (UNCHANGED, already present)

**After atom-local validation and drops, every required function must still
occur at least once among retained atoms.** This is the existing check
(`required <= {atom.function for atom in retained}`, `:1263`) and is **not
modified**. It is what makes the redundancy pay off: when the model supplied 2
and one is rejected atom-locally, 1 remains, Stage 2 is met, and composition
proceeds. When both copies are rejected, Stage 2 fails and the section is
withheld safely.

### The two stages together

| Parsed supply | Atom-local drops | Stage 1 | Stage 2 | Outcome |
| --- | --- | --- | --- | --- |
| 2× each required | none | pass | pass | accepted, full redundancy |
| 2× each required | one copy of a required fn | pass | pass | **accepted — the survivability case** |
| 2× each required | both copies of a required fn | pass | fail | withheld safely |
| 1× a required fn | — | **fail (recoverable)** | — | re-ask (production) / recorded `note_redundancy_floor` (measurement); never enters the accepted population without a margin |

## 2. Optional functions

Optional functions may repeat, appear once, or be absent — Stage 1 does not
constrain them, Stage 2 never applies to them. Duplicate atoms of any function
(required or optional) remain independently ordered, composed, and recorded in
the existing closed atom-outcome metadata (`per_atom_function_codes` /
`per_atom_claim_types` / `per_atom_outcome_codes`, in parsed order, no dedup).

The deterministic Route D evidence table is the narrow exception: when two
evidential atoms compose to byte-identical rendered rows, retain the first row
and suppress each later exact duplicate. This preserves input order for all
distinct rows and cannot lose information because the suppressed row is
identical. It does not deduplicate atoms, atom outcomes, diagnostics, or rows
that differ in any rendered column.

## 3. Recovery for a Stage-1 failure — production path (closed, static)

Consistent with the M2 §5 recovery contract: a Stage-1 failure is recoverable
within the **existing** three-provider-call budget, via a **static** instruction
selected by a closed code — never the model's own text, never validator
internals.

- **New closed failure code** (additive to `_NOTE_FAILURE_CODES`, which flows
  into `_DIAGNOSTIC_OUTCOME_CODES` by union; Codex B ratification):
  `note_redundancy_floor`.
- **Static re-ask instruction** (added to the closed-code→instruction maps used
  by the runner): *"Provide at least two atoms for each required function listed
  in the system prompt."*
- After the final attempt without a satisfying note, the role records the
  Stage-1 code and withholds, exactly as other note-level failures do today.

## 3.1 Measurement path — record, do not re-ask (R1)

The measurement harness must exercise the **same** `check_n4_redundancy_floor`
helper, but it must not recover — the measurement anti-bias rule is that the
batch records the model's raw first-shot behavior and never re-asks.

- **Call site:** `_execute_case` (`n4_atom_measurement.py:662`), immediately
  after `parse_analyst_note_diagnostic` (`:680`) and the existing empty-note
  guard (`:681`), and **before** `_evaluate_atoms` (`:691`). This is the exact
  seam already used by the note-level short-circuits `note_incomplete_response`
  (`:679`) and `note_unparseable` (`:689`).
- **On failure:** return a note-level record via the same short-circuit record
  path those two use (currently `_provider_record`), with
  `section_outcome_code="note_redundancy_floor"`, `provider_status="ok"`, and
  the parsed `finish_reason`. Atom-local validation is deliberately **not** run,
  so the record carries no per-atom outcome codes — preserving the invariant
  that `per_atom_*` outcomes exist only when `validate_n4_atoms` ran.
- **No re-ask:** the short-circuit returns a record and yields control to the
  caller with no additional `provider.complete` call — structurally identical to
  the two existing note-level short-circuits. The anti-bias rule is preserved by
  construction, and is asserted in regression 7.
- **Closed export vocabulary:** add `note_redundancy_floor` to `_OUTCOME_CODES`
  (`n4_atom_measurement.py:115`). This frozenset is an independent literal — it
  does not import the note-module sets — so the add is a distinct edit. It gates
  `_provider_record` (`:785`), `_validate_record_payload` (`:1073`), and the
  session-summary `section_outcome_counts` (`:1169`/`:607`); once present, the
  batch summary reports the under-supply count with no further plumbing. This is
  the measurable signal the original §3 promised, now actually realized on the
  export side.

## 4. Prompt change (advisory, supports compliance — static-prompt path)

The K3B/N4 analyst prompts are amended to **request two atoms for each required
function**, so a compliant model satisfies Stage 1 on the first attempt and the
re-ask path is the exception, not the rule. This is a static-prompt change
through the reviewed-static-prompt path (Claude G's review), byte-parity
enforced as in K2B. The prompt is the *cooperation* mechanism; Stage 1 is the
*enforcement* mechanism. Neither alone supports the survivability claim — the
prompt without Stage 1 is advisory; Stage 1 without the prompt would just raise
the re-ask rate (production) and the recorded-failure rate (measurement).

### 4.1 Exact role-block additions

Each analyst role block requests at least two atoms for each required function,
permits either allowed claim type for either copy, and appends this exact
advisory sentence:

> The two atoms for a required function must address different aspects or
> different evidence for that function; do not restate the same point.

The required-function lists are:

| Role | Required functions |
| --- | --- |
| Risk Manager | `scope_coverage`, `input_vintage`, `dominant_limitation`, `verification` |
| Technical Analyst | `window_adequacy`, `recency_against_review`, `dominant_limitation`, `verification` |
| Fundamentals Analyst | `record_coverage`, `record_recency`, `dominant_limitation`, `verification` |
| News Analyst | `record_composition`, `record_absence`, `dominant_limitation`, `verification` |

The exact role-block text is:

```text
Risk Manager
Include at least two atoms for each required function: scope_coverage,
input_vintage, dominant_limitation, and verification. The optional functions
may be omitted. Each required-function atom must be self-contained; the two
atoms may use either allowed claim type, and claim-type variation is not a
substitute for the required count. The two atoms for a required function must
address different aspects or different evidence for that function; do not
restate the same point.

Technical Analyst
Include at least two atoms for each required function: window_adequacy,
recency_against_review, dominant_limitation, and verification. The optional
functions may be omitted. Each required-function atom must be self-contained;
the two atoms may use either allowed claim type, and claim-type variation is
not a substitute for the required count. The two atoms for a required function
must address different aspects or different evidence for that function; do not
restate the same point.

Fundamentals Analyst
Include at least two atoms for each required function: record_coverage,
record_recency, dominant_limitation, and verification. The optional functions
may be omitted. Each required-function atom must be self-contained; the two
atoms may use either allowed claim type, and claim-type variation is not a
substitute for the required count. The two atoms for a required function must
address different aspects or different evidence for that function; do not
restate the same point.

News Analyst
Include at least two atoms for each required function: record_composition,
record_absence, dominant_limitation, and verification. The optional functions
may be omitted. Each required-function atom must be self-contained; the two
atoms may use either allowed claim type, and claim-type variation is not a
substitute for the required count. The two atoms for a required function must
address different aspects or different evidence for that function; do not
restate the same point.
```

This is advisory-only. No mechanical near-duplicate validator is authorized;
the later measurement reports the both-copies-failed rate per required function.

## 5. Scope — what does NOT change (Codex B's boundary, restated)

- **No Route D evidence-binding change.** Bindings remain read-only and
  function-keyed. Composition suppresses only exact duplicate rendered evidence
  rows, preserving first occurrence and input order for distinct rows (§2).
- **No output-gate / existing validator threshold change.** Stage 1 is a *new
  additive list-level structural check*; it alters no per-atom
  no-facts/advice/length rule and no gate constant. (Flagged for Codex B:
  confirm a new list-level floor is within "no validator threshold change" — it
  adds a rule, it does not retune one.)
- **No source, provider, PM-prompt, schema, or frontend change.** `note_redundancy_floor`
  is additive diagnostic vocabulary in **both** closed sets — `_NOTE_FAILURE_CODES`
  (production) and `_OUTCOME_CODES` (measurement export) — not a schema field.
  The N4 measurement record shape is unchanged; the frozen artifact model is
  untouched.
- **No atom, outcome, or diagnostic dedup and no reordering.** The only
  presentation-level suppression is exact duplicate evidence rows (§2).

## 6. Required committed regression tests

Committed tests, not the design-time scratchpad exploration — the scratchpad
harness is **not** cited as evidence anywhere in this amendment; proof is the
committed regressions below.

1. **Valid 2× note composes and passes each unchanged role validator** — for all
   four roles, a note with 2× every required function composes and
   `validate_p36_risk_analysis_section` / `validate_p36_public_analysis_section`
   return `None`; `analysis_status == "accepted"`.
2. **Survivability** — rejecting one duplicate of a required function
   (atom-local drop) still yields accepted composition: Stage 1 passed on the
   parsed note, Stage 2 met by the surviving copy.
3. **Stage-1 under-supply (production)** — a parsed note with only one
   occurrence of a required function fails the redundancy floor, records
   `note_redundancy_floor`, and withholds safely (recoverable path exercised:
   the static instruction is asserted, and after budget exhaustion the withhold
   is clean).
4. **Both-copies-lost** — losing both copies of a required function (both fail
   atom-local) withholds safely at Stage 2, no partial/hollow composition.
5. **Exact duplicate evidence rows are suppressed without losing order** — a
   note with two evidential atoms of one function yields exactly one row for
   that function; no duplicate `(label, value)` pair remains; distinct rows keep
   first-occurrence/input order; and the `P36_RISK_TABLE_HEADER` first-pipe-line
   and single-header rules hold.
6. **Historical frozen artifacts unchanged** — a pre-amendment frozen artifact
   round-trips byte-identical; `analysis_status`/`analyst_atom_outcomes`
   defaults preserved; no migration.
7. **Production/measurement parity (R1)** — one shared
   one-copy-required-function payload, asserted against both paths:
   - Production returns the closed redundancy code and uses **only** the existing
     recovery mechanism (the static instruction is the one selected; no new
     recovery machinery).
   - Measurement exports a record with
     `section_outcome_code == "note_redundancy_floor"` and **zero** retry
     (`provider.complete` called exactly once).
   - The compliant 2× note continues through atom validation, composition, and
     the unchanged role gates in **both** paths.

Plus: **diagnostics carry duplicates in order** — `per_atom_*` tuples record
both copies of a duplicated function, no dedup, matching parsed order.

## 7. Placement (recommendation; Codex C's to finalize)

Three edit sites — one shared helper, wired into both consumers, plus the
measurement export vocabulary:

1. **Shared helper** — a **pure function in `analyst_note.py`**
   (e.g. `check_n4_redundancy_floor(atoms, role_name) -> str | None`), keyed on
   `N4_REQUIRED_ROLE_FUNCTIONS`, returning `note_redundancy_floor` or `None`.
   Add `note_redundancy_floor` to `_NOTE_FAILURE_CODES` (flows into
   `_DIAGNOSTIC_OUTCOME_CODES`).
2. **Production wiring** — call the helper at the top of
   `_complete_n4_analyst_atoms`, before `validate_n4_atoms`
   (`tool_mediated_runner.py:1253`), routing a failure into the existing
   note-level withhold/recovery path. Add the static instruction to the runner's
   closed-code→instruction map. Stage 2 untouched at `:1263`.
3. **Measurement wiring** — call the **same** helper in `_execute_case`
   (`n4_atom_measurement.py`) between the parse guard (`:690`) and
   `_evaluate_atoms` (`:691`); on failure return the note-level short-circuit
   record with `section_outcome_code="note_redundancy_floor"` and no re-ask. Add
   `note_redundancy_floor` to `_OUTCOME_CODES` (`:115`).

## 8. Sequence

Codex B drafted this revision during Claude E's unavailability → Claude G
architecture/privacy review (§2 exact-duplicate suppression, §4 static-prompt
wording, §3 no-echo recovery, §3.1 measurement records no model text, and the
survivability claim) → Codex C implements §1/§3/§3.1/§4/§7 plus the §6 committed
regressions → Claude G diff review → the amended prompt and floor are what a
separately authorized re-measured 120-case batch tests.
