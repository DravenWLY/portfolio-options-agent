# Phase 36 T7 — Track 3a: Fact Slot Identity Design

Status: **rev R2** — Codex B passed R1 except one narrow contract issue; the two
R2 corrections (v1 fail-closed behaviour §3.1; event-identifier ownership §3.3)
are applied and nothing else changed. For Codex B narrow re-review, then Claude G.
Design only; no implementation, no live calls.
Owner: Claude E
Depends on: Track 2 (committed `56c526c`).

## 0. What changed

### R2 — two narrow corrections (Codex B)

Both correct decisions I made in R1, and both turn on the same principle:
**do not describe absence when the truth is "we cannot reliably address this."**

| # | R1 | Corrected in R2 |
| --- | --- | --- |
| R2-1 | v1 → empty namespace → honest gap prose | **v1 fails closed as a contract-version incompatibility, before offering facts and before calling the model**, with a closed backend-owned withheld code. Gap prose would tell the reader the evidence was absent when it may exist and merely lack slot identity (§3.1). |
| R2-2 | event identifier "app-normalized", ownership open | **Identity originates in the normalized source/frozen-evidence layer**; the calculation layer may copy it but never originate one from position, date, label, or composite. Requires a separately reviewed additive carrier + Claude G approval (§3.3). |

Nothing else changed: v1/v2 row shapes, slot dedup, structured
`invocation_args`, freshness/macro discriminators, outer freeze version, and the
test inventory are as approved, except tests 6 and 8 which the two corrections
require.

### R1 — Codex B corrections B-1…B-4

Codex B blocked R0 with four contract corrections. **Two of them correct claims I
made, and both were load-bearing** — each is now restated with the verification
that settles it:

| # | R0 claim | Corrected |
| --- | --- | --- |
| B-2 | "all repeated instances survive the dedup" | **False.** Dedup is `dict.fromkeys` over `(fact_key, value_label)` pairs (`live_report_gates.py:256`) — different values survive, **identical pairs collapse**. Two same-date events collapse to one row: silent loss, not merely ambiguous order. |
| B-3 | invocation identity is "a behavioural no-op today" | **False.** The same tool can be requested repeatedly on analyst and PM loop paths, and `calc_exposure_delta` with different `scope_category`. `ToolResult` (`envelopes.py:486-508`) retains **no request arguments**, so the proposed `(tool_name, pinned_args)` resolver could not be implemented at all. |
| B-1 | storage/versioning left open | Decided: `slot_id` on the row; `p36_calc_envelope_v2`. |
| B-4 | macro discriminator = `current.fact_label` | **Wrong field.** `_macro_comparison_pairs` groups on `fact.fact_key` (`:846`); `fact_label` is display text. Event discriminator is blocked pending a stable identifier. |

## 1. Verified taxonomy

### Class A — fixed tuple, single instance. Stable.

`calc_exposure_delta` (fixed 6-tuple, one selected row, `:184-190`);
`calc_period_change` (fixed 8-tuple, `:628-635`); `calc_concentration_metrics`,
`calc_cash_impact`, `calc_price_range_position`, `calc_drawdown_stats`,
`calc_volatility_stats`. Both risk anchors and the fundamentals workhorse are
here.

### Class B — conditional append, strictly last. Stable by accident.

`calc_ma_relationships`: `sma_fifty`, `close_vs_sma_fifty`, then a conditional
`extend` of the 200-day pair **at the end** (`:480-493`) — verified strictly
last. Nothing enforces it; a future edit inserting a conditional earlier
silently renumbers.

### Class C — compacting loop. Unstable.

`calc_return_windows`: loop over 5 windows with **two** `continue` paths —
`len(bars) <= days` *and* `prior == 0` (`:363-370`). The second is data-driven,
not history-length driven, so a matrix indexed only on bar count misses it.
`calc_financial_ratios`: per-ratio `continue` (`:527-529`); no key guaranteed.

### Class D — multi-instance. The dangerous class.

| Tool | Evidence | Repeats |
| --- | --- | --- |
| `calc_event_window` | loop over `event_dates[:3]`; per event appends `event_timing_label` **or** `event_recency_label`, then `event_date`, then `event_name` if labelled (`:930-946`) | up to 3× per key |
| `calc_macro_series_change` | `for current, prior in _macro_comparison_pairs(...)`: `values.extend((...7 keys...))` (`:660-676`) | 7 keys × N pairs |
| `calc_freshness_inventory` | loop over the role's sections, appends `freshness_inventory_item` per section (`:968-974`) | 1× per section |

**Dedup behaviour, corrected (B-2).** `prompt_fact_labels_for_tool_result`
dedups on `(fact_key, value_label)` **pairs** (`:256`). So:

- instances with **distinct values** survive, and the renderer's `next(...)`
  (`:1397`) silently returns instance #1 — *ambiguity*;
- instances with **identical values** collapse — *silent loss*.

Both failure modes are live. The second is the more serious and it is exactly
the same-date-event case (§3.3).

**Why this class matters.** Per Track 2 §4, Class D tools carry required
functions in every role: `freshness_inventory_item` is the declared anchor for
`input_vintage` (risk), `recency_against_review` (technical), and
`dominant_limitation` (fundamentals, news); `event_date` anchors both news
required functions; `macro_series_change` carries `record_absence`. Under
Track 3 the model authors a sentence *about* one of these values, so a positional
accident would be attached to prose interpreting it.

## 2. The class defect, stated once

Four instances, one defect — **a positional accident doing the work of a name**:

1. **Positional value refs** — a ref meaning "the nth value."
2. **First-match `tool_name` resolution** — `next(...)` over `role_results`
   (`tool_mediated_runner.py:1386-1393`) takes whichever invocation is first.
3. **Compacting value lists** (Class C) — skips renumber successors.
4. **Multi-instance `fact_key`s** (Class D) — `next(...)` takes instance #1, or
   the instance is lost to dedup.

A scheme fixing only (1) leaves (2)-(4) live.

## 3. The slot scheme

**Every emitted fact carries a `slot_id`, stable across runs and unique within a
tool result. References name slots, never positions.**

### 3.1 Storage and versioning (B-1, binding)

`slot_id` is a field **on each `value_labels` row**. A parallel structure is
rejected because it can drift from the rows; encoding identity into `fact_key` is
rejected because it string-packs instance identity into the semantic fact type.

**`p36_calc_envelope_v2`:**

| Version | Exact rows |
| --- | --- |
| v1 (retained) | `fact_key`, `value_label`, `unit_label` |
| v2 (new) | `fact_key`, `slot_id`, `value_label`, `unit_label` |

- New generation emits v2.
- **Historical v1 artifacts receive no migration, backfill, inferred slot,
  recomposition, or refetch.**
- The outer `p36_tool_run_freeze_v1` does **not** bump — the nested calculation
  contract declares its own version.
- Prompt/value validation recognises **both** v1 and v2.
- **Track 3 slot resolution accepts v2 only.**
- Scattered v1 literal-equality checks (e.g. the
  `allow_p36_calculation_values=result.contract_version == P36_CALC_TOOL_CONTRACT_VERSION`
  gate at `live_report_gates.py:261-265`) are replaced by **one supported-version
  definition plus version-specific exact-shape validation**.

**v1 behaviour (Codex B R2, binding — this replaces R1's empty-namespace/gap-prose
rule).**

- Historical v1 artifacts remain **byte-stable readbacks**. Track 3 is **never
  invoked** for them.
- New Track 3 generation **requires** a v2 calculation envelope.
- If a v1 result reaches new generation, **fail closed as a contract-version
  incompatibility — before offering facts and before calling the model.** It is a
  precondition, not a post-validation.
- The outcome is a **closed backend-owned withheld/unavailable code**. It must
  **not** emit prose claiming evidence was unavailable.
- No migration, backfill, recomposition, refetch, or inferred slot IDs.

**Why R1's rule was wrong, since it is the same trap twice.** Degrading to gap
prose would have the section tell the reader *the evidence was absent* — when the
evidence may well exist and merely lacks reliable slot identity. That is a false
statement about the source, and it is the same failure family as the status-token
anchor Track 2 §3 removes: **output that looks like a finding while saying
something untrue about what we know.** Withholding is the honest outcome;
describing absence is not.

### 3.2 Slot identity by class

- **Class A/B (single-instance):** `slot_id == fact_key`. The declaration makes
  it explicit and testable; Class B's strictly-last property becomes irrelevant
  rather than load-bearing.
- **Class C (compacting):** `slot_id == fact_key` also — compaction stops
  mattering the moment refs are named, because a skipped window removes a slot
  instead of shifting its neighbours. **That is the entire Class C fix**: no
  padding, no placeholder values, no dense indexing.
- **Class D (multi-instance):** `slot_id == fact_key` + a declared
  **discriminator** (§3.3).

### 3.3 Discriminators must be identities, not ordinals (B-4)

The obvious move is `event_date#1`, `event_date#2`. **That is the same defect
wearing a slot's clothing** — an ordinal is position, so adding an event
re-points every existing ref. Discriminators are data-derived and stable:

| Tool | Discriminator | Status |
| --- | --- | --- |
| `calc_freshness_inventory` | the section key | **Approved** (Codex B). Already the loop variable (`:968`). |
| `calc_macro_series_change` | normalized **`current.fact_key`** | **Corrected** (Codex B). `_macro_comparison_pairs` already groups on `fact.fact_key` (`:846`), so it is the stable series identity; `fact_label` is display text and must not be used. |
| `calc_event_window` | — | **BLOCKED pending a stable identifier.** |

**`calc_event_window` (blocked).** The event date is not unique, and per B-2 two
same-date events do not merely collide — their `event_date` rows are an identical
`(fact_key, value_label)` pair and **collapse**, losing an event silently.

**Ownership (Codex B R2, binding):**

- **Stable event identity originates in the normalized source / frozen-evidence
  layer.**
- The calculation layer **may copy** that identifier into `slot_id` but **must
  not originate one** from position, date, display label, or a guessed composite.
- This requires a **separately reviewed additive normalized event carrier** and
  **Claude G architecture/privacy approval**.
- Until that carrier exists, **event instances remain excluded from the
  addressable namespace. Required event-backed functions fail closed; they do
  not describe the source as absent.**

**Product consequence, stated because it affects 3a's shipping scope.** News
carries two required functions bound to `calc_event_window` (`record_composition`
and `verification`, Track 2 §4). Until the event carrier lands, those functions
can neither reference an event instance (not addressable) nor describe the source
as absent (untrue, and forbidden above) — so they fail closed and **news sections
withhold under Track 3a**. That is the honest outcome, and it is an argument for
sequencing the event carrier early rather than a reason to soften the rule.

### 3.4 Invocation identity (B-3, corrected)

R0 asserted one invocation per tool per role and called this a behavioural no-op.
**Both parts were wrong**: the same tool can be requested repeatedly on analyst
and PM loop paths, `calc_exposure_delta` can be requested with different
`scope_category`, and `ToolResult` retains **no request arguments at all**
(`envelopes.py:486-508` — `scope` is a different concept and must not be
overloaded to carry args, which would repeat the packing anti-pattern).

**v2 adds structured `invocation_args` to the calculation envelope.** Binding
identity is the triple:

```
(role_name, tool_name, canonical backend-validated invocation_args)
```

- **Not hashed, not string-packed** — structured, matched field-wise.
- Function bindings carry the expected pinned args (Track 2 §7); resolution
  matches the structured identity.
- Exact duplicate invocations with the same role/tool/args are semantically
  identical deterministic calls and may resolve interchangeably.
- **A different argument set is a distinct invocation and must never be shadowed
  by a first tool-name match.**

This also makes Claude H's sector-vs-single-name proposal implementable later
without reopening the class.

## 4. Claude G's three properties

| Property | Satisfied by | Note |
| --- | --- | --- |
| 1. A ref denotes the same fact across every run | §3.2, §3.3, §3.4 | **Strengthened twice**: "same `fact_key`" is insufficient for Class D (needs instance identity), and identity is incomplete without invocation identity (§3.4). |
| 2. A test at two history lengths per compacting tool | §5.2 | Extended: `return_windows` also needs a **zero-prior-close** case, which is not a history length. |
| 3. Catalogue and runtime slots from one source | §3.5 | One declaration generates catalogue, offered namespace, and runtime stamp. |

### 3.5 Single source

Each tool **declares its slot catalogue**: each slot's `fact_key`, presence class
(`A`/`C` per Track 2), and for multi-instance slots its discriminator. Runtime
emission stamps `slot_id` from that same declaration. Authorization catalogue,
prompt-offered namespace, and runtime stamp are **generated from one
declaration**. A tool emitting an undeclared slot is a hard error; a declared
slot no tool can emit fails the completeness test.

## 5. Required R1 tests (Codex B)

1. **v1 readback** — a historical v1 artifact validates and reads back
   **byte-identical**; no migration, backfill, or inferred slot occurs.
2. **v2 shape** — exact row shape and `slot_id` grammar.
3. **Supported-version behaviour** — every current literal-equality site accepts
   both v1 and v2 via the single supported-version definition, with
   version-specific exact-shape validation.
4. **Dedup by slot (B-2)** — two distinct slots with **identical `fact_key` and
   identical `value_label`** both survive to the prompt fact-label record.
5. **Macro identity (B-4)** — the discriminator is the normalized `fact_key`, not
   the display label; a label change does not re-point a ref.
6. **Same-date events** — remain distinct through stable event identifiers
   originating in the normalized source layer; where no stable identifier exists
   the event is excluded from the addressable namespace and the required
   event-backed function **fails closed**, asserting that no output describes the
   source as absent.
7. **Duplicate invocations (B-3)** — analyst and PM duplicate-tool invocations
   resolve by structured pinned args; a different arg set is never shadowed by
   first tool-name match.
8. **v1 fails closed before the model (R2)** — a v1 result reaching new Track 3
   generation asserts all three: **no model call is made**, **no fact references
   are exposed**, and **no misleading gap prose is produced** (the outcome is the
   closed backend-owned withheld/unavailable code, not a claim of absent
   evidence). Separately, any unresolved ref in a v2 run fails closed at the
   totality assertion.

Plus, carried from R0: two history lengths per compacting tool including
`return_windows`' zero-prior-close path (property 2); Class B non-regression at
50-199 and ≥200 closes; ordinal-as-discriminator rejected by the declaration
test.

## 6. Scope — now conditional (B-4)

R0 claimed "no schema/source change" unconditionally. **That cannot stand**: a
stable event carrier for `calc_event_window` may require a reviewed **additive
normalized field** at the source-normalization layer. Restated:

- No calc *logic* change, no new calculation, no gate edit, no Route D change, no
  provider/PM/frontend change.
- **Contract change: yes** — `p36_calc_envelope_v2` (`slot_id` +
  `invocation_args`), owned by Codex B, additive, with v1 retained and
  unmigrated.
- **A separately reviewed additive normalized event carrier** is **required** for
  stable event identity (R2 §3.3) — it originates in the source/frozen-evidence
  layer, needs Claude G architecture/privacy approval, and until it exists event
  instances stay out of the addressable namespace with required event-backed
  functions failing closed.
- Track 3a remains "fact substitution with the table retained." The
  `"Computed from the saved evidence, "` prefix (`:1338`) still goes.

## 7. Track 2 amendment required (B-4)

Track 2 §5.2 requires each required function's anchor to be an ALWAYS
`value_labels` key. For Class D anchors the *key* is ALWAYS but each *instance*
is conditional. Amended wording, per Codex B:

> **at least one addressable instance is present whenever the tool resolves.**

True for both Class D anchors: the role always has ≥1 freshness section, and
`calc_event_window` resolves only when ≥1 dated event exists. Applied to the
committed Track 2 doc as a separate wording amendment.

## 8. Sequence

Codex B narrow re-review → Claude G → Codex C. Codex C remains stopped until both
clear R1.
