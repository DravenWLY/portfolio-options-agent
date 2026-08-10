# Phase 36 T7 — N4 Prompt Amendment: Offered Fact References

Status: DRAFT for Claude G (boundary) and Codex B (response-contract wording).
Design only; no prompt text changed, no implementation, no live calls.
Owner: Claude E
Blocks: Lane B F3 item 1 (production resolution), which cannot be wired against
prompts that declare responses fact-free.

## 0. Why this exists

Codex B F3 item 1 requires wiring fact-reference extraction, authorization,
resolution, masking, substitution and totality into the real analyst atom path.
The same message holds prompt text. Those cannot both be satisfied: the current
static prompts tell the model its response is **fact-free and carries no evidence
references**, so production resolution today would build a path the model can
never exercise. Claude G confirmed the contradiction and approved parts 1-3 in
principle, requiring part 4.

## 1. Part 1 — optional per-atom fact-reference list

The response contract permits each atom an **optional** list of fact references.
References may be drawn **only** from the offered set; anything else fails closed
under `note_fact_contract`. Atoms remain valid with no references, so the
honest-gap path is unchanged.

Exact wording is Codex B's.

## 2. Part 2 — offered references in the dynamic envelope

Today the calculation envelope carries `{value_ref, value}` and the request
carries `available_calculation_ids` (`tool_mediated_runner.py:883`), which passes
**identifiers only**. The model is never told which references exist for a given
calculation, so it has no vocabulary to cite one. The envelope must carry the
offered reference set for that request.

## 3. Part 3 — prompt version and byte parity

`P36_ROLE_PROMPT_VERSION` bumps; K2B byte-parity is re-established against the
new text.

**Fixture discipline, per Claude G.** Regenerate fixtures against the new prompt
but do **not** bulk-update expectations to green. For each changed fixture, state
whether the change is **prompt-text-driven** or **behavioural**. This is the
discipline the 40-failure episode needed and did not get: assertions were updated
without each being classified, which is how a real regression hides behind an
assertion flip.

## 4. Part 4 (REQUIRED) — every offered reference carries a backend-owned display label

**Verified in code.** `available_calculation_ids` (`:883`) passes identifiers
only, and the envelope rows are `{value_ref, value}`. Under the ratified grammar
`C` is stable from the reviewed catalogue but `I` and `F` are **request-local**,
so the model would receive:

```
C1I1F1 = 58.06
C1I1F2 = 52.63
```

with no way to know which is the fifty-day and which the two-hundred-day average.
Any metric it names is a **guess**, and F-5 admits it because the digit is real.

**This is the mislabeling failure, and it is worse than an empty section.** An
empty section tells the reader nothing. A real number under a wrong label reads
as authoritative and is believed. Every safety property we have built protects
the *provenance* of the digit; none of them protects the *description* attached
to it.

**Requirement.** Every offered reference carries a backend-owned display label:

```
{"value_ref": "C1I1F1", "display_label": "Fifty-day moving average", "value": "58.06"}
```

**No new leak surface.** `display_label_for_code` already exists and is already
used by the fact-label projection (`live_report_gates.py:289`). A display label
is reader-safe text that appears in the report anyway — it is not an internal
identifier. Opacity protects internal identity: `slot_id`, `carrier_ref`,
`evslot_`, tool names, argument values. A label is none of those, and the
distinction is the point: **the reference stays opaque, the description does
not.**

## 5. What remains closed

- References stay opaque; no `slot_id`, `carrier_ref`, `calculation_slot_ref`,
  fact key, tool name, or invocation argument reaches the model.
- The model still writes no digits: it cites a reference, the backend
  substitutes.
- Unknown, unauthorized, duplicate, multiply-resolved and unsubstituted
  references all fail closed under `note_fact_contract`, with no
  evidence-absence prose.
- Tool arguments remain backend-supplied.

## 6. Calibration owed before any paid batch (Claude H + Claude E)

The interpretation calibration already owed now measures **mislabeling rate**
specifically: given references with known labels, how often does the model name
the metric correctly? Offline, against fixtures, before any paid batch.

This is the only direct evidence part 4 works. Part 4 makes correct labelling
*possible*; the measurement establishes whether it *happens*. Reporting a
false-reject interval on interpretation prose without it would describe the wrong
risk — a wrong label passes every gate we have.

## 7. Sequence

Claude G reviews this draft → Codex B drafts the exact response-contract wording
→ Claude G reviews the boundary → prompt lands with the version bump and
classified fixture diff → Lane B F3 item 1 is then a short slice → mislabeling
calibration → only then a paid batch.

## 8. Part 4 addition (REQUIRED) — labels come from a reviewed map

**Correction to the earlier draft of this section.** It reported "26 of 55 bound
keys unlabeled, 53% coverage" and built an argument on a humanized-fallback leak.
Both were wrong. Re-run against the code: **all 55 Track 2 bound keys have
explicit `FACT_DISPLAY_LABELS` entries**, and no bound or offerable key reaches
the raw-token branch at all. The numbers below replace them.

The error was in the *basis*, and the basis is the finding. I measured coverage
over the **Track 2 binding tables**. Bindings govern the evidence table. They do
not govern the offered reference set — that comes from what the calculation
envelope emits, which is a different and larger vocabulary. Measuring the wrong
one returned 100% on a set that has three real gaps.

### 8.1 The correct coverage basis is the declared slot vocabulary

`P36_CALC_SLOT_FACT_KEYS` (`envelopes.py:95`) is each tool's declared slot
vocabulary, and `envelopes.py:745` **rejects any v2 `fact_key` outside it**. So
the declaration is authoritative and fixture-independent — the right basis:

```
declared slot fact keys   64      <- the offerable set
emitted by the fixture    46      <- 18 declared keys the fixture never exercises
Track 2 bound keys        55      <- governs the evidence table, not references
```

**Three declared keys had no reviewed label**, and all three are offerable and
never bound, which is exactly why a binding-based sweep could not see them:

| fact key | tool | why it was invisible |
| --- | --- | --- |
| `computed_ratio_count` | `calc_financial_ratios` | emitted today; not bound |
| `classified_coverage_percent` | `calc_exposure_delta` | declared, not exercised by the fixture |
| `quote_vs_latest_completed_close` | `calc_ma_relationships` | declared, not exercised by the fixture |

A fixture sweep alone finds only the first of the three. This is the durable
point: **coverage must be asserted against the declared contract, not against
emission and not against bindings.**

### 8.2 On the humanized fallback

`display_labels.py:348` does return the raw token when a token does not match
`INTERNAL_DISPLAY_TOKEN_RE`, and that branch would hand the model a readable fact
key. But it is unreachable for this vocabulary: **all 64 declared and 55 bound
keys match the internal shape**, so a missing entry degrades to
`UNKNOWN_DISPLAY_LABEL` — visible and honest, not a leak.

The branch stays a real hazard for a *future* key: the shape test fails when
digits are glued to letters, so `sma50_usd`, `atr14_usd`, `rsi14_index` and
`ema10_usd` all sit on the raw-token side. None is in the calculation vocabulary
today. A regression test pins the boundary rather than trusting it.

### 8.3 Requirements (unchanged in substance, corrected in scope)

1. Every declared calculation fact key gets an explicit reviewed
   `FACT_DISPLAY_LABELS` entry. Scope: **3 entries**, not 26.
2. An unmapped offerable key **fails closed**. The precedent already exists —
   `tool_mediated_runner.py:3907` omits the row and renders an explicit
   "Omitted indicator" disclosure rather than guessing. The offered-reference
   path adopts the same rule when part 4 lands; until then the coverage test is
   the guard, because the prompt envelope does not yet carry labels at all.
3. A coverage test over the declared vocabulary **and** the binding tables, plus
   the raw-token boundary. Landed:
   `backend/tests/services/agent_team/test_p36_fact_display_label_coverage.py`.

### 8.4 Claude G's example was right

`computed_ratio_count` was Claude G's single named instance and it is the one
live gap of the three — emitted by `calc_financial_ratios` on every fundamentals
run. The earlier draft "corrected" it as not-currently-bound. That was true and
irrelevant: it is *offerable*, and offerable is the set part 4 labels.

### 8.5 Smaller than it looked, in one respect

`prompt_fact_labels_for_tool_result` **already computes `display_label`** on the
v2 path (`live_report_gates.py:289`). The label is then dropped when the prompt
envelope is built (`tool_mediated_runner.py:2744` keeps only
`{value_ref, value}`). Part 4 is largely forwarding a value that already exists,
not building a new labelling path.

## 9. Part 4 labels are per INSTANCE, not per fact key (Claude G, required)

`P36_CALC_MULTI_INSTANCE_SLOT_FACT_KEYS` covers **3 tools and 13 fact keys** that
emit several rows in one result, separated only by the `slot_id` discriminator:

| tool | multi-instance keys | descriptor |
| --- | ---: | --- |
| `calc_macro_series_change` | 7 (all declared) | `macro_series_label` |
| `calc_event_window` | 4 (all declared) | `event_name` |
| `calc_freshness_inventory` | 2 of 3 | `freshness_inventory_item` |

`display_label_for_code` keys on `fact_key` alone, so three macro series arrive as
three identical "macro current value" labels. Real digit, correct provenance,
wrong series — the failure part 4 exists to prevent, surviving part 4 intact.

This is the **fifth instance of the positional-identity class and the sharpest**:
the discriminator *exists* and is withheld for opacity, so the disambiguating
information reaches neither the model nor the reader.

**Implemented.** `p36_instance_display_labels(tool_name, rows)`
(`display_labels.py`) composes the fact-key label with that instance's own
descriptor **value** — already computed, already offered, already reader-safe:

```
recency (Public market context: Synthetic frozen end-of-day window) = 257 days old
event date (8-K)                                                    = 2026-05-29
```

Wired into the v2 projection (`live_report_gates.py`). Fails closed twice: an
unreviewed `fact_key`, and a group with no descriptor, both yield **no
`display_label` key at all**, so a consumer must handle absence rather than
receive a guess.

### 9.1 The ordinal — approved, with a constraint on what it asserts

Two instances can share a descriptor value — two 8-K filings in one window. Their
labels stay *true* but stop being *unique*, so a collided group gets an ordinal:
`event date (8-K #1)`, `event date (8-K #2)`.

**Claude G approved it and corrected my case against it.** I had argued the
ordinal risks asserting more than the system knows. The doctrine cuts both ways:
*a label must not assert more than the system knows in either direction*. Two rows
both reading `event date (8-K)` assert we **cannot** separate them when slot
identity can, and leave the reader unable to tell two filings from one duplicated
row. The ordinal claims distinctness and nothing more, and distinctness is true.

**Constraint (required).** `#1`/`#2` reads as chronological or ranked. It is
neither. It is a **distinctness marker with no order semantics**, and the contract
must say so, so that nothing downstream builds on it. Sorted-discriminator order
is arbitrary *by design* — the test pins a case where the earlier date sorts
second, so an order assumption fails loudly rather than quietly holding.

`P36_CALC_INSTANCE_ORDER_FACT_KEYS` ships **empty**. Naming a fact key there opts
a tool into reader-meaningful order — `calc_event_window` is the cheap candidate
since its instances carry their own `event_date`. That removes the misreading
instead of disclaiming it, and it is **Claude H's pick, not the renderer's**. If
it is taken, the marker stops being distinctness-only and the contract wording
changes with it.

### 9.2 Descriptor rows are qualified too

`event name (8-K) = 8-K` is redundant. It is deliberate: the qualifier is what
lets the model group rows into instances, and an exception for descriptor rows
would break the invariant that every multi-instance row carries its instance
qualifier. Cost is verbosity, and it is worst for freshness, whose descriptor
values are long sentences. Flagged for Claude H.

## 10. Track 3b — the evidence table backstops SINGLE-instance mislabeling only

Recorded per Claude G: the evidence table renders through
`display_label_for_code`, so it is the reader's independent check on a wrong
description in the prose. **Track 3b must not retire it while the prose can
mislabel.**

**Qualified, per Claude G's amendment.** `deterministic_standalone.py:210` labels
by `fact_key` and ignores `slot_id`, so for the 13 multi-instance keys the table
prints the same label repeatedly and cannot distinguish the instances either.
**For those 13 there is no backstop at all** — neither surface can tell the reader
which series a figure belongs to.

### 10.1 Ruling 2 accepted, and then BLOCKED by a fact neither of us had

Claude G ruled: apply the fix, it is not a product decision, the reader-facing
surface must not print `recency` twice with different ages. Accepted. It does not
work, and the reason matters more than the fix.

**The standalone path runs at v1, and v1 has no discriminator.**
`build_deterministic_standalone_summary_check` calls `execute_tool_request`
without `contract_version` (`deterministic_standalone.py:99` and `:106`), so
`_project_calculation_contract_version` (`executors.py:100`) **strips `slot_id`
from every row** on the way out. Verified: all 15 standalone results are
`p36_calc_envelope_v1` and their rows are `{fact_key, value_label, unit_label}`.

`p36_instance_display_labels` groups by the discriminator inside `slot_id`. Given
v1 rows it has nothing to group by and correctly returns nothing — so wiring it
into `_render_values` would not disambiguate the table, it would **empty it**.

Confirmed BEFORE text, `calc_freshness_inventory` for the risk role:

```
Frozen values: freshness inventory item: Public Technical Context: Not reviewed
(label); freshness inventory item: Public market context: Synthetic frozen
end-of-day window (label); recency: 257 days old (recency); ...
```

Two items, then one `recency`. A reader can only guess which item is 257 days
old, and adjacency is the only cue — which is the positional-identity defect in a
renderer.

### 10.2 The two real options

1. **Run the standalone path at v2** — literally
   `contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2` at the two call sites; the
   slot_ids already exist upstream and are being discarded. But that changes the
   **frozen standalone artifact**: rows gain `slot_id` and `invocation_args`, and
   v1-retained-unmigrated is a ratified decision. This is Codex B's contract call,
   not a renderer fix, and it needs fixture classification.
2. **Leave v1 and record the limitation** — the standalone table cannot
   disambiguate multi-instance facts at all, which strengthens rather than weakens
   the §10 ruling: nothing may be retired.

**Not an option: adjacency.** Inferring the grouping from row order would
reintroduce positional identity — the defect class the slot_id work exists to
eliminate, and this would be its sixth instance rather than a fix for the fifth.

Recommendation: option 1, as its own reviewed slice owned by Codex B, since the
information is already computed and only the projection discards it.

## 11. Ruling log

- **ASK 1 — coverage basis.** Confirmed: the declared slot vocabulary. Offered is
  a subset of declared, so covering declared over-covers — the fail-safe
  direction. The emission-stays-inside-declared test is load-bearing: without it
  the declared set can drift below emission and the basis silently inverts.
- **ASK 2 — fail-closed timing.** Same slice as the envelope label forwarding. A
  guard on a path with no labels cannot be exercised by a test, so it would ship
  unverified and first fire in production. Shape is `tool_mediated_runner.py:3907`
  — omit the row, render an explicit omission disclosure, never guess. The
  coverage test is the guard meanwhile and is sufficient because it makes the
  runtime branch unreachable.
- **ASK 3 — label review.** Claude H reviews the 3 new wordings and the 13
  multi-instance labels. List in §12.
- **Ruling 1 — the ordinal.** Approved as a distinctness marker with **no order
  semantics**; the contract must say so. Order source ships empty; opting a tool
  into reader-meaningful order is Claude H's call. §9.1.
- **Ruling 2 — the standalone table.** Accepted, then blocked: that surface is v1
  and v1 carries no discriminator. §10.1.
- **9.2 — uniform qualification.** Kept. No exception for descriptor rows; the
  grouping invariant is what makes instances legible. Claude H rules on a
  shortened descriptor form, which is a wording change, not a structural one.
- **§13 — structural offerability.** Promoted from a someday item to a
  precondition and implemented. §13.

## 11.1 The v1/v2 asymmetry that remains, deliberately

The UNKNOWN placeholder is removed on the **v2** projection only. v1 still emits
it. That is a decision, not an oversight, and it is pinned by a test that fails if
v1 changes silently:

- v1 rows carry no `slot_id`, so `p36_offerable_fact_rows` rejects every one of
  them. The part 4 leak cannot occur through v1, and the v1 precondition already
  blocks Track 3a there outright.
- Changing the v1 projection moves prompt bytes on the **currently active lane**.
  That belongs with the prompt version bump and its classified fixture diff, not
  with a label slice.

## 12. For Claude H — label wordings to review

The base labels are backend-owned text the model interprets and the reader sees.
Domain judgment wanted on whether each names the metric a trader would recognise.

### 12.1 The three newly added (part 4 coverage gaps)

| fact key | tool | proposed label | note |
| --- | --- | --- | --- |
| `classified_coverage_percent` | `calc_exposure_delta` | classified exposure coverage percentage | **least confident** — taken from the schema constraint in `reports.py`, not from trading usage |
| `computed_ratio_count` | `calc_financial_ratios` | computed ratio count | count of ratios that resolved, not a ratio |
| `quote_vs_latest_completed_close` | `calc_ma_relationships` | frozen quote versus latest completed close | a relationship category, not a number |

### 12.2 The thirteen multi-instance labels, with their instance qualifier

`calc_macro_series_change` — descriptor `macro_series_label`

| fact key | base label | composed |
| --- | --- | --- |
| `macro_absolute_change` | macro absolute change | macro absolute change (CPI) |
| `macro_change_direction` | macro change direction | macro change direction (CPI) |
| `macro_current_observation` | macro current observation | macro current observation (CPI) |
| `macro_current_value` | macro current value | macro current value (CPI) |
| `macro_prior_observation` | macro prior observation | macro prior observation (CPI) |
| `macro_prior_value` | macro prior value | macro prior value (CPI) |
| `macro_series_label` | macro series | macro series (CPI) |

`calc_event_window` — descriptor `event_name`

| fact key | base label | composed |
| --- | --- | --- |
| `event_date` | event date | event date (8-K) |
| `event_name` | event name | event name (8-K) |
| `event_recency_label` | event recency | event recency (8-K) |
| `event_timing_label` | event timing | event timing (8-K) |

`calc_freshness_inventory` — descriptor `freshness_inventory_item`

| fact key | base label | composed |
| --- | --- | --- |
| `freshness_inventory_item` | freshness inventory item | freshness inventory item (Public market context) |
| `humanized_recency_label` | recency | recency (Public market context) |

**Two questions worth your judgment specifically.** `macro current observation`
versus `macro current value` — the base labels do not say which is the date and
which is the figure, and a model reading only the label could swap them.
`macro absolute change` does not say over what period. Neither is fixed by the
instance qualifier.

## 13. Structural offerability (promoted from "small item", implemented)

I filed this as a someday item gated on "if that projection ever becomes
reader-facing." **Claude G promoted it to a precondition of the next slice, and
was right about the gate: part 4 is what makes the projection model-facing**, and
the obvious wiring for Codex B is to reuse the projection that already computes
the label. That hands the model a *placeholder description attached to a real
date* — the mislabeling failure arriving through the fix for mislabeling.

Two defects, not one:

1. **The placeholder is present, not absent.** `calculation_as_of_label_N` is
   added at `live_report_gates.py:266` with no `calculation_row` and no
   `slot_id`, so it took the not-a-slot branch and carried
   `"Unlabeled review detail."` Absence is the fail-closed signal every consumer
   reads; a placeholder defeats it while looking like compliance. On v2 the
   `display_label` key is now **omitted entirely** in that case.
2. **Offerability was implicit.** Fixed **structurally, not by name**:
   `p36_offerable_fact_rows` selects only rows carrying a declared calculation
   slot *and* a description the backend stands behind. Synthetic keys are excluded
   by construction rather than by a denylist — the `_N` family is unbounded, so a
   `calculation_as_of_label_` prefix rule would miss the next synthetic key.
   Same class as `_N4_SYNTHETIC_FACT_KEYS` in the runner's import-time validator.

Requiring `display_label` makes the two fail-closed paths in
`p36_instance_display_labels` do double duty: **a fact the backend cannot
describe is a fact it will not offer.**

Codex B's contract must therefore define `display_label` as *possibly absent*,
and absence must mean *not offerable* rather than *offer it unlabelled*.
