# Phase 36 T7 — Track 3a Mock-up: Technical section, before and after

Status: mock-up for Claude G's pre-implementation gate. Design only; no code, no
provider, no live calls.
Owner: Claude E
Fixture: the 260-row synthetic evidence package, real calculation services, on
Track 2 as committed (`be56000`).

**Reference caveat, stated up front.** The DRAM `market.md` is a TradingAgents
output and is not in this repository; reading that artifact is outside my data
boundary, so I have **not** read it. The reference line below is the excerpt
Claude G quoted in-thread. If the comparison needs more of the reference, paste
the section and I will redo §5 against it.

## 1. Facts available to Technical after Track 2

Rendered from the real calculation services on the 260-row fixture.

| Fn | Req | Tool | Fact keys and values |
| --- | --- | --- | --- |
| `verification` | ✔ | `calc_ma_relationships` | `close_vs_sma_fifty`=above · `sma_fifty`=235.50 price units · `close_vs_sma_two_hundred`=above · `sma_two_hundred`=160.50 price units |
| `window_adequacy` | ✔ | `calc_return_windows` | `return_one_week_percent`=2.0 percent · `one_month`=8.8 · `three_month`=32.0 · `six_month`=94.0 · `one_year`=3150.0 percent |
| `dominant_limitation` | ✔ | `calc_drawdown_stats` | `maximum_drawdown_percent`=0.0 percent · `drawdown_peak_date`=2025-01-01 · `drawdown_trough_date`=2025-01-01 |
| `recency_against_review` | ✔ | `calc_freshness_inventory` | `freshness_inventory_item`=Market Quote Freshness: not reviewed · `humanized_recency_label`=257 days old |
| `range_context` | — | `calc_price_range_position` | `range_position_percent`=99.6 · `range_latest_close`=260.00 · `range_high`=261.00 · `range_low`=8.00 price units |
| `volatility_context` | — | `calc_volatility_stats` | `annualized_volatility_percent`=120.6 percent · `volatility_return_count`=259 |

Nineteen facts across six functions. Before Track 2 the same section had access
to four, one per function.

## 2. The atom a model would plausibly emit (3a)

For `verification`, with the run-scoped namespace offering exactly the four
`calc_ma_relationships` keys:

```json
{"function": "verification", "claim_type": "evidential",
 "text": "The latest close is {{close_vs_sma_fifty}} the fifty-day moving average
          ({{sma_fifty}}) and {{close_vs_sma_two_hundred}} the two-hundred-day
          moving average ({{sma_two_hundred}}). Both reference levels were
          recomputed from the saved closes rather than carried over."}
```

Digit-free, so F-5 stays vacuous for the model's contribution; every sentinel
resolves inside the `(technical_analyst, verification)` namespace.

## 3. Composed output after substitution — as a reader sees it

```
The latest close is above the fifty-day moving average (235.50 price units) and
above the two-hundred-day moving average (160.50 price units). Both reference
levels were recomputed from the saved closes rather than carried over.
```

## 4. The same section as it renders today

Actual output, not a description:

```
#### Technical analysis — unavailable

##### Range and trend context

##### Volatility context

##### Gaps and caveats

Computed from the saved evidence, the deepest peak-to-trough decline in the saved window bounds what can be claimed.

Computed from the saved evidence, the deepest peak-to-trough decline in the saved window bounds what can be claimed across the reviewed period.

Computed from the saved evidence, the saved market context predates this review by a material margin.

Computed from the saved evidence, the saved market context predates this review by a material margin across the reviewed period.

Computed from the saved evidence, realized volatility was computed from the saved return series.

Computed from the saved evidence, the latest close sits toward the upper end of the saved range.

Computed from the saved evidence, the saved end-of-day window covers the review period without gaps.

Computed from the saved evidence, the saved end-of-day window covers the review period without gaps across the reviewed period.

Computed from the saved evidence, the moving-average relationship was checked against the saved closes.

Computed from the saved evidence, the moving-average relationship was checked against the saved closes across the reviewed period.

##### What was verified
...
| Context item | Value or finding | Source and as-of | Status/caveat |
| Primary limitation | 0.0 percent | ... | limited |
```

Ten sentences, **zero figures in the prose**, every one opening with the same
seven words, and all nineteen figures marooned in the table below.

## 5. Against the reference

> Reference (Claude G's quoted excerpt): "The 50-day moving average (58.06) is
> above the 200-day moving average (52.63). This indicates a positive long-term
> trend."

> 3a (§3): "The latest close is above the fifty-day moving average (235.50 price
> units) and above the two-hundred-day moving average (160.50 price units)."

## 6. The answer, plainly

**At the sentence level, 3a closes the gap. At the section level, it does not —
and the reasons are not 3a's to fix.** It is neither "reads like the reference"
nor "today's section with numbers pasted in"; it is a real sentence sitting in a
section whose remaining problems are structural.

Four issues survive 3a. Three are cheap; one is not.

**6.1 Redundancy duplicates the prose, and 3a duplicates the figures with it.**
The worst of the four. N4-R requires 2× per required function, and Stage 2
retains **both** copies when both pass — so `_compose_n4_analyst_section` emits
both as sentences. That is visible today as five near-identical pairs. Under 3a
each pair carries the *same substituted figures*, so the reader sees 235.50 twice
in adjacent sentences. The evidence table dedups byte-identical rows; **the prose
has no dedup at all.** Redundancy is a validation mechanism that was never meant
to reach the page, and 3a makes that leak conspicuous. This needs a composition
rule — compose one atom per required function and keep the spare as validation
margin only — and it is a genuine gap in the N4-A contract, not a 3a defect.

**6.2 Value labels carry their units, which reads wrong inline.** `sma_fifty` is
`"235.50 price units"`, so substitution yields "(235.50 price units)" where the
reference writes "(58.06)". Fine in a table column, clumsy in a sentence. 3a
needs a display form for inline substitution distinct from the table form — a
design question I own, and it should land in the 3a contract before implementation.

**6.3 Three subheadings render empty.** `Range and trend context`, `Volatility
context`, and `Gaps and caveats` all emit with no content beneath them; every
sentence lands after the last one. A reader sees three empty sections before a
wall of prose. Purely a composition-ordering defect, cheap to fix, unrelated to
3a — but it will make the 3a output look worse than it is.

**6.4 ~~We cannot state the reference's actual claim.~~ WITHDRAWN — Claude G
correction.** I argued the reference compares **MA to MA** (golden cross) while
`_calc_ma_relationships` emits only **close vs MA**, and that we therefore could
not reach the reference form. That was wrong about *which* reference. Technical's
reference form in `market.md` is **close vs both MAs** — "The price of 60.59
remains above both the 200 SMA (52.75) and the 50 SMA (58.54)". The MA-vs-MA
sentence is from `fundamentals.md`. **The §3 output is already the reference form
for Technical**, and no new key is needed for this section.

What remains of 6.4 is smaller and belongs elsewhere: whether an MA-vs-MA
relationship is wanted at all, and if so whether it belongs to Technical or to
Fundamentals where the reference actually uses it. Queued to Codex C behind
REQUEST-4/5, with Claude H ruling the placement.

## 7. Rulings (Claude G) — supersedes §8

**Order: 6.3 → 6.1 → 3a.**

1. **6.3 first**, as its own small commit. Independent of 3a, visible today, and
   a direct instance of the founder's original complaint — it is not to be queued
   behind the last piece of work.
2. **6.1 before 3a, with a different rule than I proposed.** "One sentence per
   required function" is **too blunt**: under 3a the model chooses which fact IDs
   each atom references, so two copies can legitimately reference *different*
   facts, and a blanket cap would silently drop content.
   **Rule: dedup composed sentences on their RESOLVED FACT SET.** Same fact set →
   one sentence. Different fact sets → both, because they are not duplicates.
   Byte-identical dedup will not work: under 3a the model authors the wording, so
   duplicates will differ in prose while carrying the same figures — exactly the
   case that must collapse. Which copy survives is **deterministic and
   backend-owned**, never model-selected, never iteration order.
3. **6.2 folded into the 3a contract.** Inline display form distinct from the
   table form, **backend-owned and deterministic** — not a surface the model
   influences.
4. **6.4 to Codex C via Claude G**, queued behind REQUEST-4/5, with Claude H
   ruling whether MA-vs-MA belongs to Technical or Fundamentals.

## 8. Recommendation as submitted (superseded by §7)

3a is worth building — §3 is the shape the founder asked for and Track 2 supplies
the facts. But **6.1 is the one that decides whether the section reads well**, and
it is cheaper to settle now than to build 3a and discover the page shows every
figure twice. My proposal, for your ruling:

1. **Rule on 6.1 before 3a implementation** — one composed sentence per required
   function, spare copies retained as validation margin only. Small change to
   `_compose_n4_analyst_section`, in my lane.
2. **Fold 6.2 into the 3a contract** — inline display form vs table form.
3. **Fix 6.3 as a separate small commit** — composition ordering, independent of 3a.
4. **Route 6.4 to Codex C via you** — an MA-vs-MA key, with Claude H's domain call.

Items 1 and 2 are pre-implementation. Items 3 and 4 can run in parallel.
