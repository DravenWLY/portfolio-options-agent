# Phase 36 T7 — Track 2: Evidence Binding Design

Status: **rev R3 — PASS (Claude G).** Consolidated single artifact; the §7
guardrail amendment is applied and the `scope_category` pin is folded into §4 and
§8.9. Ready for Codex C, re-keying (§2.1) first. Claude H's
domain tables (§4-§7, §9) folded in from
`docs/claude-h-domain/P36_T7_TRACK2_EVIDENCE_BINDING_DOMAIN_TABLES.md`
(dc6b5a4, ee6f754). Design only; no implementation, no live calls.
Owner: Claude E (mechanism) · Claude H (domain judgment, §4-§7)
Amends: `_N4_FUNCTION_EVIDENCE_BINDINGS` and the N4 evidence-attachment path.

## 1. Verified diagnosis

Claude G's diagnosis holds in code, with one count correction and three
structural findings that change what the fix has to be.

| Claim | Verified |
| --- | --- |
| 15 available calc tools | **Yes** — `calculations.py` dispatch (`:133-140`) |
| Five tools bound to nothing | **Yes** — `calc_cash_impact`, `calc_scenario_exposure`, `calc_return_windows`, `calc_drawdown_stats`, `calc_ma_relationships` |
| `calc_freshness_inventory` bound four times | **Yes** — `input_vintage`, `dominant_limitation`, `verification`, `recency_against_review` |
| Every binding pulls exactly one field | **Yes in data** — all 16 entries have a 1-tuple; see F1 |
| 17 entries | **No — 16** (`tool_mediated_runner.py:1228-1243`). 16 over 10 distinct tools; 10 + 5 unbound = 15. Substance unaffected. |

### F1 — `fact_keys` is already a tuple, but the renderer makes it a *fallback chain*, not a field set

`_N4EvidenceBinding.fact_keys` is typed `tuple[str, ...]` (`:1222`), so the
dataclass already admits several keys. But the renderer resolves with
`next(...)` over a comprehension (`:1397-1407`) and stops at the **first** match.
Today's multi-key semantics is an *ordered fallback chain*: adding keys would add
resilience, **not** output.

**Consequence:** widening to a field set is a **renderer cardinality change**,
not a data edit. Adding fact keys alone would change nothing visible.

### F2 — the map is keyed by function alone, which *mechanically forces* the freshness repetition

`dominant_limitation` and `verification` are required for **all four** roles
(`N4_REQUIRED_ROLE_FUNCTIONS`), but the map holds one binding per function. A
function required by every role can only bind to a tool available to every role —
and `calc_freshness_inventory` is that tool. The 4× repetition is a **consequence
of the map's key shape**, not merely a poor choice. Ratified by Claude G
(ruling 2).

### F3 — the DRAM material is computed and discarded

`_calc_ma_relationships` (`calculations.py:480-493`) already emits `sma_fifty`,
`close_vs_sma_fifty`, and — at ≥200 closes — `sma_two_hundred` and
`close_vs_sma_two_hundred`: exactly the founder's reference sentence. We compute
it and bind nothing to it. **A binding problem, not a computation problem.**

### F4 — `structure_shape` resolves via a synthetic status token (Claude G's ask, confirmed independently)

Claude H reports that `structure_shape → calc_option_structure("availability_category")`
(`:1232`) resolves today via the synthetic key. **Confirmed, on both halves:**

1. `availability_category` is added **unconditionally for every tool result** at
   `live_report_gates.py:201` — `add("availability_category", result.availability)`
   sits *before* the tool-specific `if/elif` chain, so it is present for any
   result whatever.
2. `_calc_option_structure` (`calculations.py:253-280`) contains **zero**
   `_value()` calls, as does `_calc_scenario_exposure` (`:281-307`) — verified by
   exact-range count against a control (`_calc_cash_impact`, `:222-252`, has 4).
   These two tools have **no `value_labels` keys at all**, so the three synthetic
   keys are the only keys they can ever offer.

So `structure_shape` never emits the unavailable row and always renders an
availability word (`not_applicable` on stock flows, `unable` on option flows). It
is a live contributor to status-token noise and belongs in the Track 2 fix, not
merely the plan. Claude H's §4 fix — `structure_shape → calc_exposure_delta
("trade_delta_value")` — is correct and adopted.

## 2. Mechanism design

### 2.1 STEP ONE — re-key the map to `(role_name, function)`

Claude G ruling 2: this is the **first** Track 2 step, ahead of binding the
unused tools. Nothing in the freshness cap or the per-role tables is achievable
until it lands.

```
_N4_ROLE_FUNCTION_EVIDENCE_BINDINGS: dict[tuple[str, str], _N4EvidenceBinding]
```

Lookup becomes `(role_name, atom.function)`. This lets `verification` bind to a
cash calculation for Risk and an event calculation for News, which the current
shape cannot express. Resolution stays same-role (`candidate.role_name ==
role_name`, `:1390`).

**A missing `(role, function)` key is a hard error at import/startup, not a
runtime fallback.** Every function in `N4_ROLE_FUNCTIONS[role]` must have an
entry — 22 entries (§4), enforced by §8.1.

### 2.2 Widen `fact_keys` to a reviewed field set

Change the renderer from "first match" to "**every available key, in reviewed map
order**", with graceful degradation:

- Each key that resolves contributes its value; keys that do not resolve are
  skipped.
- Only when **no** key in the set resolves does the function emit its unavailable
  path.
- Fallback-chain behaviour is preserved as the degenerate case.

Ordering stays deterministic and reviewed: the comprehension's outer loop is
`fact_keys` (`:1400`), so map order — not payload order — sets precedence. This
is what makes §5.2's "anchor leads" rule mechanically meaningful.

**Interaction with N4-R:** exact-duplicate row suppression (`append_row`,
`:1376-1379`) still applies and does more work under widening; it remains correct
because suppressed rows are byte-identical.

**No length interaction:** `_k3_length_recovery_code` (`:1422`) excludes lines
starting with `|` and `#` from the prose word count, so extra rows cannot move a
role in or out of its window. Verified.

### 2.3 Freshness cap

`calc_freshness_inventory` is capped at **one binding per role** (Claude G
ruling 2 as ratified with Claude H), realised in §4: `input_vintage` for Risk,
`recency_against_review` for Technical, `dominant_limitation` for Fundamentals
and News. Freshness is a caveat, not a finding.

### 2.4 The map is Track 3's authorization surface

Under Track 3 the map becomes the **namespace of fact IDs an atom of that
`(role, function)` may legally reference**. Field sets in §4 are chosen as *the
facts a section may state and interpret*, not merely as table rows. This is why
Track 2 lands first.

### 2.5 Availability is data-dependent — presence classes

Fact keys are not uniformly present (`calc_ma_relationships` omits the 200-day
pair between 50 and 199 closes). Under Track 3 that makes atom drops
instrument-dependent, and if both N4-R redundancy copies of a required function
lean on the same conditional key, the section is withheld — on short-history
instruments only. Every key is therefore annotated **`A` (ALWAYS)** or
**`C` (CONDITIONAL)** in §2 of Claude H's inventory and in §4 here, with the
invariant in §5 and the anchor rule in §3.

## 3. Anchor eligibility — the hole in the invariant (Claude H §3, ratified)

`prompt_fact_labels_for_tool_result` (`live_report_gates.py:190-204`) injects
three keys that are **not** in any tool's `value_labels`:

| Synthetic key | Source | Class |
| --- | --- | --- |
| `availability_category` | `result.availability` | **A for every tool, unconditionally** |
| `freshness_category` | `result.freshness` | C |
| `as_of_date` | `result.as_of` | C |

**Consequence — "≥1 ALWAYS key" is satisfiable by a status token.** Because
`availability_category` is ALWAYS for *every* tool including the two that emit no
values, any required binding could pass the invariant while rendering nothing but
an availability word. That is precisely the empty-section failure the founder
rejected — and per F4 it is not hypothetical, it is `structure_shape` today.

**Rule (ratified by Claude G; mine to implement):** the invariant requires ≥1
ALWAYS key **drawn from the tool's own `value_labels`**, with
`availability_category`, `freshness_category`, and `as_of_date` explicitly
excluded from anchor eligibility. They remain usable as supporting keys; they may
not be the anchor.

**State this rationale wherever the rule is implemented**, because it is the
point a future reader will miss: those three keys are *metadata about the result*,
not *content from the tool*. A section anchored on `availability_category` says
"this tool could not run," dressed as a finding — **strictly worse than a withheld
section, because it looks like content.** The reader cannot tell the difference,
and the redundancy floor counts it as a surviving atom.

## 4. The 22 bindings (Claude H, domain)

**bold** = the required-function anchor (a `value_labels` key, per §3).

### risk_management_agent — T_risk: portfolio table with ≥1 non-Cash single-name row and a Cash row

| Function | Req | Tool | Ordered fact keys |
| --- | --- | --- | --- |
| scope_coverage | ✔ | calc_exposure_delta | **bucket_label** A, before_value A, before_percent A, after_value A, after_percent A |
| input_vintage | ✔ | calc_freshness_inventory | **freshness_inventory_item** A, humanized_recency_label C |
| verification | ✔ | calc_cash_impact | **cash_after_value** A, cash_consumption_percent A‡, cash_before_value A, trade_cash_delta_value A |
| dominant_limitation | ✔ | calc_concentration_metrics | **position_count** A |
| structure_shape | — | calc_exposure_delta | trade_delta_value A |
| concentration_context | — | calc_concentration_metrics | largest_single_name_percent A, largest_single_name_value A, top_three_percent A |

`scope_coverage` carries the full before→after comparison so the founder's
headline portfolio-impact content sits on a **required** function;
`structure_shape` takes `trade_delta_value` and is released from
`calc_option_structure` (F4). All six exposure keys bound, no overlap, zero
Codex C work.

**Pinned arg (§7).** Both `calc_exposure_delta` bindings carry a pinned
`scope_category`, supplied by the backend rather than the model. Both risk
functions resolve against the one exposure result, so they share the pinned
dimension; their field sets are disjoint, which is what makes that correct today.
Serving two functions from *different* dimensions additionally requires multiple
invocations and identity-based resolution — deferred to 3a's slot scheme (§7),
not to a second binding entry.

### technical_analyst — **T_technical = 50 daily closes**

| Function | Req | Tool | Ordered fact keys |
| --- | --- | --- | --- |
| window_adequacy | ✔ | calc_return_windows | **return_one_week_percent** A†, return_one_month_percent C, return_three_month_percent C, return_six_month_percent C, return_one_year_percent C |
| recency_against_review | ✔ | calc_freshness_inventory | **freshness_inventory_item** A, humanized_recency_label C |
| dominant_limitation | ✔ | calc_drawdown_stats | **maximum_drawdown_percent** A, drawdown_peak_date A, drawdown_trough_date A |
| verification | ✔ | calc_ma_relationships | **close_vs_sma_fifty** A, sma_fifty A, close_vs_sma_two_hundred C, sma_two_hundred C |
| range_context | — | calc_price_range_position | range_position_percent A, range_latest_close A, range_high A, range_low A |
| volatility_context | — | calc_volatility_stats | annualized_volatility_percent A, volatility_return_count A |

T_technical is set by `verification → ma_relationships` (50); the 252-close
`price_range_position` serves only the **optional** `range_context`. Holding at
50 accepted by Claude G — roughly ten weeks, so the affected cohort is very
recent listings only.

`window_adequacy` runs **ascending** (corrected under §5.2): longest-first would
place the sole ALWAYS key last, the exact shape where both redundancy copies lean
on CONDITIONAL keys and the section vanishes between 6 and 252 closes.

### fundamentals_analyst — **T_fundamentals = 2 comparable statement periods**

| Function | Req | Tool | Ordered fact keys |
| --- | --- | --- | --- |
| record_coverage | ✔ | calc_period_change | **statement_metric_label** A, statement_current_value A, statement_prior_value A |
| record_recency | ✔ | calc_period_change | **statement_current_period** A, statement_prior_period A |
| dominant_limitation | ✔ | calc_freshness_inventory | **freshness_inventory_item** A, humanized_recency_label C |
| verification | ✔ | calc_period_change | **statement_absolute_change** A, statement_percent_change A, statement_change_direction A |
| profile_statement_relation | — | calc_financial_ratios | gross_margin_percent C, operating_margin_percent C, net_margin_percent C, free_cash_flow_margin_percent C, current_ratio C |

Largely forced: `calc_period_change` is the only value-bearing tool in this role
with ALWAYS keys, so the three non-freshness required functions draw from it with
disjoint field sets. The all-conditional `calc_financial_ratios` (no individual
key guaranteed — `:527-529 continue`) is confined to the optional function until
REQUEST-3 lands.

### news_analyst — **T_news = ≥1 dated event and ≥1 macro comparison pair**

| Function | Req | Tool | Ordered fact keys |
| --- | --- | --- | --- |
| record_composition | ✔ | calc_event_window | **event_date** A, event_name C, event_recency_label C |
| record_absence | ✔ | calc_macro_series_change | **macro_series_label** A, macro_current_value A, macro_change_direction A, macro_prior_value A |
| dominant_limitation | ✔ | calc_freshness_inventory | **freshness_inventory_item** A, humanized_recency_label C |
| verification | ✔ | calc_event_window | **event_date** A |
| timing_against_review | — | calc_event_window | event_timing_label C, event_recency_label C |

`event_timing_label` and `event_recency_label` are mutually exclusive per event
(`:911-921`), so neither can anchor a required function.

† `return_one_week_percent` is the shortest window, so any resolution implies it
qualifies — except the degenerate zero-reference-close case (`:363`), not
reachable with real price data.
‡ `cash_consumption_percent` is always *present* but renders the literal
`not_available` when `before_value` is zero (`:243`); field order leads with a
key that is always numeric.

## 5. The threshold invariant (ruling 4), in testable form

1. **T_role** = the maximum resolution threshold across the tools carrying that
   role's **required** functions, in that role's natural evidence unit.
2. Required functions may bind only to tools with threshold ≤ T_role; T_role is
   chosen as low as domain meaning permits.
3. T_role is documented explicitly per role (§4 headers).
4. **Boundary tests:** at evidence volume exactly T_role every required function
   resolves ≥1 fact; at T_role − 1 the section degrades to a clean withheld
   state, never a malformed one. **Extended by §5.1.**
5. **Anchor eligibility (§3):** the satisfying ALWAYS key must come from the
   tool's `value_labels`; the three synthetic keys are not eligible anchors. For
   multi-instance tools, read as **at least one addressable instance present
   whenever the tool resolves** (§5.2 amendment).

Per Claude G this subsumes but does not replace the short-history cohort batches:
the invariant proves it structurally, the cohorts prove it empirically.

### 5.1 Boundary tests are generated from the CONDITIONAL annotations

Testing only at T_role and T_role − 1 leaves the dangerous band untested.
T_technical = 50, but the 200-day pair flips at 200: between 50 and 199 the tool
resolves, the anchor is present, and half the field set is absent — exactly where
the N4-R floor bites.

**Rule:** generate one boundary test at *every* threshold where any bound key's
availability changes, not only at T_role. Mechanical — §4's annotations carry
every threshold. Test at N − 1 and N for each.

| Role | Boundary values |
| --- | --- |
| technical_analyst | **2** drawdown · **6** return_windows + `one_week` · **22** `one_month` + volatility · **50** ma + `sma_fifty` · **64** `three_month` · **127** `six_month` · **200** `sma_two_hundred` pair · **252** price_range · **253** `one_year` |
| fundamentals_analyst | **1 → 2** comparable statement periods · five independent per-ratio flips in `calc_financial_ratios` |
| news_analyst | **0 → 1** dated event · event before vs after snapshot (flips `event_recency_label` ↔ `event_timing_label`) · `event_name` present vs absent · **1 → 2** observations of one macro series |
| risk_management_agent | before/after row present vs absent · ≥1 non-Cash single-name row · Cash row present vs absent · Cash `before_value` zero vs non-zero (flips `cash_consumption_percent` to literal `not_available`) |

Technical's nine thresholds are count-based and must be generator-emitted; the
other three roles' flips are shape-based, so their fixtures vary evidence shape
rather than a bar count.

### 5.2 Corollary — the anchor leads

For any **required** function, the two N4-R redundancy copies must not both
depend on CONDITIONAL keys of the same tool; at least one copy must be anchored
on an ALWAYS `value_labels` key.

**Amended wording (Codex B, Track 3a B-4).** For multi-instance tools
(`calc_freshness_inventory`, `calc_event_window`, `calc_macro_series_change`) the
*key* is ALWAYS but each *instance* is conditional on that section, event, or
series existing. The anchor rule is therefore:

> **at least one addressable instance is present whenever the tool resolves.**

True for both Class D anchors here: a role always has ≥1 freshness section, and
`calc_event_window` resolves only when ≥1 dated event exists. This supersedes the
bare "ALWAYS key" phrasing wherever it appears in §5.5 and §8.1.

Track 2 supports this structurally by **ordering the ALWAYS anchor first** in
every required field set, since §2.2's renderer emits in map order and the lead
row is the natural anchor. Audited across all **16** required bindings (4 roles ×
4 required functions): compliant after correcting technical `window_adequacy`.
Enforcing *which copy* anchors on what is a Track 3 authoring rule; Track 2
guarantees the anchor exists and leads.

## 6. Exemptions

`calc_option_structure` and `calc_scenario_exposure` emit no `_value()` on any
path — independently verified by exact-range count (F4). They require explicit
entries in the §8.4 exemption set. Binding either to `availability_category`
satisfies the mechanism but renders a status token, not a finding (§3) — the
current `structure_shape` defect, fixed in §4.

## 7. Tool args and the trust boundary (Claude H §8.2 + mechanism finding)

**Claude G's guardrail, restated on the corrected premise (ruling: pin adopted).**

The guardrail was originally stated as protecting a boundary that is *already
crossed* for this exact arg: the model **already supplies `scope_category`
today**. `tool_mediated_runner.py:859` instructs the model to use "only the enum
scope_category single_name, industry, or sector"; `:906-908` validates
`set(args) - {"scope_category"}` and defaults to `"industry"`;
`calc_exposure_delta` reads `request.args.get("scope_category")`
(`calculations.py:156`). The same validation appears at `:1920-1922`. So the
model already chooses the exposure dimension, constrained by a three-value
allowlist.

Restated, and binding:

- **Static args pinned in the reviewed binding table: PERMITTED and now
  REQUIRED for bound functions.** Reviewed, deterministic; the binding table is
  the authority on what gets computed.
- **Args derived from model output: PROHIBITED — and this is a narrowing, not a
  status quo.** For `scope_category` the boundary is currently open; the pin
  **closes** it for the N4 evidence path.

**The pin (adopted).** `scope_category` for the N4 evidence path is supplied by
the backend from the reviewed binding table, not by the model. Concretely: the
binding carries an optional pinned-args mapping; the runner supplies those args
when the tool is invoked for evidence purposes; the enum instruction leaves the
tool-call prompt surface (`:859`) and its validation (`:906-908`, `:1920-1922`)
becomes a backend-supplied constant rather than a model-supplied allowlist.

This strictly reduces model influence over *what is computed* — the direction the
guardrail wants — and makes the rendered dimension deterministic per function
rather than varying with the model's choice run to run.

**Mechanism answer to Claude H's question:** a binding cannot pin a dimension
today. The resolver matches on `tool_name` only and takes the **first** match
(`:1386-1393`), so `scope_coverage` and `structure_shape` both resolve against
the same single `calc_exposure_delta` result. Their disjoint field sets (§4) work
correctly on that one result. The sector-vs-single-name proposal additionally
requires (1) the tool invoked more than once with different args and (2) an
args-aware resolver — neither exists. **Latent issue worth recording:** first-match
on `tool_name` is positionally nondeterministic if a tool is ever invoked twice in
one role; adding args-aware resolution would need to fix that at the same time.
§4 stands as written.

## 8. Regression tests (committed)

1. **Table completeness and anchor eligibility** — all 22 `(role, function)`
   pairs bound; every bound tool callable by that role per `registry.py`
   `role_allowlist`; **every required binding has ≥1 ALWAYS key drawn from the
   tool's `value_labels`** — for multi-instance tools, ≥1 **addressable
   instance** present whenever the tool resolves (§5.2 amendment) — with the
   three synthetic keys rejected as anchors (§3); import-time failure otherwise.
2. **Anchor leads** — in every required field set the ALWAYS anchor is first
   (§5.2), asserted across all 16.
3. **Field-set rendering** — three resolvable keys render three rows in map
   order; one unresolvable key is skipped without the unavailable row;
   all-unresolvable emits exactly one unavailable row.
4. **Freshness cap and unbound-tool sweep** — `calc_freshness_inventory` appears
   in at most one binding **per role**; every tool in a role's allowlist is bound
   by ≥1 function or listed in the §6 exemption set, so a future unbound tool
   fails loudly.
5. **Generated boundary tests (§5.1)** — one test at N − 1 and N for **every**
   threshold in the §5.1 table, generated from the CONDITIONAL annotations, not
   hand-written. Technical's nine are the generator's proof case.
6. **No status-token anchor regression** — `structure_shape` no longer resolves
   through `calc_option_structure`; asserts no required or optional binding
   anchors on `availability_category` (F4).
7. **Duplicate-row suppression under widening** — byte-identical rows only,
   order preserved (N4-R §2 unchanged).
8. **Existing role gates unchanged** — composed sections still pass
   `validate_p36_risk_analysis_section` / `validate_p36_public_analysis_section`
   with no gate edits.
9. **Pinned args are backend-supplied, never model-supplied (§7)** — the
   `scope_category` used on the N4 evidence path comes from the binding table;
   a model-supplied `scope_category` is rejected rather than honoured on that
   path; the rendered dimension is identical across runs for the same evidence.
   Asserts the guardrail as a narrowing, not merely as documentation.

## 9. Request status (Claude H §7)

| Item | Ruling | Next |
| --- | --- | --- |
| REQUEST-3 — unconditional count key on `calc_financial_ratios` | Approved | Codex C. Unblocks the tool for required functions; today it has no ALWAYS key. |
| REQUEST-1 — `classified_coverage_percent` on `calc_exposure_delta` | Approved, not first | After the five existing value keys are bound (done in §4). Then replaces the thin `position_count` anchor on risk `dominant_limitation`. |
| REQUEST-2 — `trend_context` function for technical | Re-routed to me, deferred | Re-open only if 3a proves fact substitution cannot carry `sma_fifty`/`sma_two_hundred` inside an existing function's prose. |
| Anchor-eligibility rule (§3) | Ratified | Implemented as §8.1. |
| `_PUBLIC_TECHNICAL_CALC_NAMES` dead code (`calculations.py:47`) | Spun off | Not a Track 2 edit. |

## 10. Scope — what does not change

- No calc service logic, no new calculation, no new output field without an
  approved request (§9).
- No validator threshold, no F-4/F-5/F-6 rule, no provider, no PM, no schema, no
  frontend change.
- No atom-text participation in routing — routing stays backend-determined by the
  reviewed map (`:1225-1226`).
- N4-R Stage 1/Stage 2 untouched.
- **Interim appearance:** with Track 2 alone the freshness lines may still read
  near-identically across roles. Per ruling 2 this dissolves at 3a and must not
  be "fixed" in between.

## 11. Sequence

Claude G reviews this artifact → Codex C implements §2.1 re-keying **first**,
then §4/§2.2/§3 → §8 regressions → Track 3a design (positional-ref stability,
already scoped: five compacting tools, stable-slot scheme) → re-evaluate 3b.
