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

### 9.1 One judgment call for Claude G

Two instances can share a descriptor value — two 8-K filings in one window. Their
labels stay *true* but stop being *unique*, so a group whose descriptor value
collides gets an ordinal drawn from **sorted discriminator order**:
`event date (8-K #1)`, `event date (8-K #2)`. Stable for a given result and
derived from slot identity, not from emission position — it is a display
tie-break and never an identity for resolution.

This was not in the instruction. The alternative is to leave collided instances
sharing a label, which is an ambiguity rather than a mislabel (both labels are
correct). Ruling wanted.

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

The fix is one line: `_render_values` takes the same
`p36_instance_display_labels` mapping the projection now uses. It is **not
applied**, because it changes reader-facing standalone summary text and that is a
product decision rather than a gate correction. Awaiting Claude G's ruling.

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

## 13. Small item noticed, not acted on

`calculation_as_of_label_1` / `_2` are projection-only synthetic keys — never
offerable, since they are not `value_labels` rows — but they do reach
`fact_labels` and render as `Unlabeled review detail.` They are unbounded (`_N`),
so a static map cannot cover them. Harmless today; worth a prefix rule if that
projection ever becomes reader-facing.
