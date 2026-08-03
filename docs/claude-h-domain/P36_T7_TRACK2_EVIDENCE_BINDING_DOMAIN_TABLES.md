# P36-T7 Track 2 — Domain Binding Tables (deliverables (a) and (d))

Status: domain deliverable, complete. **Input to Claude E's fold** into
`docs/claude-e-agentic/PHASE_36_T7_TRACK2_EVIDENCE_BINDING_DESIGN.md`, which
then goes to Claude G as one artifact. Committed at Claude G's direction
(2026-07-28 ruling 1) because 22 bindings with verified emission guards are
the input to a tested invariant and cannot live in a working thread.
Owner: Claude H (domain judgment). Mechanism owner: Claude E.
Mode: design only. No code, no live calls, no plan entry, no task.
Verified against: `backend/app/services/agent_team/tools/calculations.py`,
`tools/registry.py`, `auditing/analyst_note.py`, `auditing/live_report_gates.py`
(read-only, at the commit current on 2026-07-28).

Claude G rulings incorporated: (1) fold-first, tables committed; (2) freshness
cap **one per role** ratified; (3) REQUEST-3 approved, REQUEST-1 approved but
not first, REQUEST-2 re-routed to Claude E post-3a; (4) threshold gap adopted
as a tested invariant; (5) both input corrections accepted, dead-code cleanup
spun off separately.

Second Claude G pass (same date): **anchor eligibility ratified as proposed**
(§3), verified independently at `live_report_gates.py:187-205`. Two additions
folded in here and required in the same Claude E fold: **boundary tests are
generated from the CONDITIONAL annotations, not only from T_role** (§5.1), with
a binding-table corollary that changed one of my orderings (§4, technical
`window_adequacy`); and a **trust-boundary guardrail on tool args** (§8.2).

---

## 1. Verified availability (from `registry.py` `role_allowlist`, the real gate)

| Role | Callable calc tools |
| --- | --- |
| risk_management_agent | exposure_delta, concentration_metrics, cash_impact, option_structure, scenario_exposure, freshness_inventory |
| technical_analyst | price_range_position, return_windows, drawdown_stats, volatility_stats, ma_relationships, freshness_inventory |
| fundamentals_analyst | financial_ratios, period_change, freshness_inventory |
| news_analyst | macro_series_change, event_window, freshness_inventory |

`_PUBLIC_TECHNICAL_CALC_NAMES` (`calculations.py:47`) is **dead code** — its only
occurrence is its own definition. Cleanup spun off separately per ruling 5; it
is not a Track 2 edit.

## 2. Fact-key inventory: presence class and resolution threshold

`A` = ALWAYS (present whenever the tool resolves) · `C` = CONDITIONAL.
Threshold = the condition under which the tool resolves at all.

| Tool | Threshold | Keys |
| --- | --- | --- |
| calc_exposure_delta | before/after table has a row for the requested dimension | bucket_label A, before_value A, before_percent A, trade_delta_value A, after_value A, after_percent A |
| calc_concentration_metrics | ≥1 non-Cash single-name row | largest_single_name_percent A, largest_single_name_value A, top_three_percent A, position_count A |
| calc_cash_impact | a Cash row exists | cash_before_value A, cash_after_value A, trade_cash_delta_value A, cash_consumption_percent A‡ |
| calc_price_range_position | **≥252 closes** | range_latest_close A, range_high A, range_low A, range_position_percent A, range_window_start_date A, range_window_end_date A |
| calc_return_windows | **≥6 closes** | return_one_week_percent A†, return_one_month_percent C, return_three_month_percent C, return_six_month_percent C, return_one_year_percent C |
| calc_drawdown_stats | **≥2 closes** | maximum_drawdown_percent A, drawdown_peak_date A, drawdown_trough_date A |
| calc_volatility_stats | **≥22 closes** | annualized_volatility_percent A, volatility_return_count A |
| calc_ma_relationships | **≥50 closes** | sma_fifty A, close_vs_sma_fifty A, sma_two_hundred C (≥200), close_vs_sma_two_hundred C (≥200) |
| calc_financial_ratios | ≥1 computable ratio | gross_margin_percent C, operating_margin_percent C, net_margin_percent C, free_cash_flow_margin_percent C, current_ratio C — **no ALWAYS key** |
| calc_period_change | a valid comparison pair, both periods present, non-zero prior | statement_metric_label A, statement_current_value A, statement_prior_value A, statement_absolute_change A, statement_percent_change A, statement_change_direction A, statement_current_period A, statement_prior_period A |
| calc_macro_series_change | ≥1 comparison pair | macro_series_label A, macro_current_value A, macro_prior_value A, macro_absolute_change A, macro_change_direction A, macro_current_observation A, macro_prior_observation A |
| calc_event_window | ≥1 dated event | event_date A, event_name C, event_recency_label C, event_timing_label C |
| calc_freshness_inventory | ≥1 known section for the role | freshness_inventory_item A, humanized_recency_label C |
| calc_option_structure | — | **none** (no `_value()` on any path) |
| calc_scenario_exposure | — | **none** (no `_value()` on any path) |

† `return_one_week_percent` is the shortest window, so any resolution implies it
qualifies — except the degenerate case where the reference close is zero
(`:363`). Treat as ALWAYS; the pathology is not reachable with real price data.

‡ `cash_consumption_percent` is always *present* but renders the literal string
`not_available` when `before_value` is zero (`:243`). Field order below leads
with a key that is always numeric.

`calc_financial_ratios` skips each ratio independently (`:527-529 continue`) and
resolves if any one computes — so **no individual key is guaranteed**. This is
why it may serve only an optional function (§4).

## 3. Three synthetic keys, and a hole in the new invariant

`prompt_fact_labels_for_tool_result` (`live_report_gates.py:190-204`) injects
keys that are **not** in any tool's `value_labels`:

| Synthetic key | Source | Class |
| --- | --- | --- |
| `availability_category` | `result.availability` | **A for every tool, unconditionally** |
| `freshness_category` | `result.freshness` | C |
| `as_of_date` | `result.as_of` | C |

**Consequence — the invariant as drafted is satisfiable by a status token.**
Because `availability_category` is ALWAYS for *every* tool including the two
that emit no values, any required binding could pass "≥1 ALWAYS key" while
rendering nothing but an availability word. That is precisely the empty-section
failure the founder rejected.

**Rule (RATIFIED by Claude G; Claude E to implement):** the invariant requires
≥1 ALWAYS key **drawn from the tool's own `value_labels`**, with
`availability_category`, `freshness_category`, and `as_of_date` explicitly
excluded from anchor eligibility. They remain usable as supporting keys; they
may not be the anchor.

**Why — state this wherever the rule is implemented, because it is the point a
future reader will miss:** those three keys are *metadata about the result*, not
*content from the tool*. A section anchored on `availability_category` says
"this tool could not run," dressed as a finding. That is **strictly worse than a
withheld section, because it looks like content** — the reader cannot tell the
difference, and the redundancy floor counts it as a surviving atom.

This also **answers Claude G's question to Claude E**: `structure_shape →
calc_option_structure("availability_category")` (`tool_mediated_runner.py:1232`)
**does resolve today** — via the synthetic key, not a value key. It renders the
tool's availability status (`not_applicable` on stock flows, `unable` on option
flows). So it is a live contributor to status-token noise and belongs in the
Track 2 fix, not merely the plan. Claude E should still confirm independently.

## 4. The 22 bindings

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

Changed under ruling 3: `scope_coverage` now carries the full before→after
comparison rather than the "before" half, so the founder's headline
portfolio-impact content sits on a **required** function; `structure_shape`
takes `trade_delta_value` (the trade's own contribution to the shape) and is
released from `calc_option_structure`. All six exposure keys are bound with no
overlap and zero Codex C work, as ruling 3 asks.

### technical_analyst — **T_technical = 50 daily closes**

| Function | Req | Tool | Ordered fact keys |
| --- | --- | --- | --- |
| window_adequacy | ✔ | calc_return_windows | **return_one_week_percent** A†, return_one_month_percent C, return_three_month_percent C, return_six_month_percent C, return_one_year_percent C |
| recency_against_review | ✔ | calc_freshness_inventory | **freshness_inventory_item** A, humanized_recency_label C |
| dominant_limitation | ✔ | calc_drawdown_stats | **maximum_drawdown_percent** A, drawdown_peak_date A, drawdown_trough_date A |
| verification | ✔ | calc_ma_relationships | **close_vs_sma_fifty** A, sma_fifty A, close_vs_sma_two_hundred C, sma_two_hundred C |
| range_context | — | calc_price_range_position | range_position_percent A, range_latest_close A, range_high A, range_low A |
| volatility_context | — | calc_volatility_stats | annualized_volatility_percent A, volatility_return_count A |

T_technical is set by `verification → ma_relationships` (50). The other required
tools sit at 6, 2, and 0. The 252-close `price_range_position` serves only the
**optional** `range_context`, where its threshold is safe. Lowering T_technical
below 50 is possible only by moving `verification` off MA, at a real cost in
section quality — 50 closes is roughly ten weeks, so the affected cohort is
very recent listings only. Recommend holding at 50 (accepted by Claude G).

**`window_adequacy` order corrected** under the §5.2 corollary. It previously
ran longest-window-first on the domain argument that the one-year return is the
most meaningful figure — but that placed the sole ALWAYS key (`one_week`)
**last**, which is precisely the shape where both redundancy copies can end up
leaning on CONDITIONAL keys and the section vanishes between 6 and 252 closes.
Ascending order puts the anchor first and still reads correctly: for an adequacy
function, "the saved history supports windows out to N" is the finding, and the
shortest window is the one always available to say it.

### fundamentals_analyst — **T_fundamentals = 2 comparable statement periods**

| Function | Req | Tool | Ordered fact keys |
| --- | --- | --- | --- |
| record_coverage | ✔ | calc_period_change | **statement_metric_label** A, statement_current_value A, statement_prior_value A |
| record_recency | ✔ | calc_period_change | **statement_current_period** A, statement_prior_period A |
| dominant_limitation | ✔ | calc_freshness_inventory | **freshness_inventory_item** A, humanized_recency_label C |
| verification | ✔ | calc_period_change | **statement_absolute_change** A, statement_percent_change A, statement_change_direction A |
| profile_statement_relation | — | calc_financial_ratios | gross_margin_percent C, operating_margin_percent C, net_margin_percent C, free_cash_flow_margin_percent C, current_ratio C |

Largely forced: `calc_period_change` is the only value-bearing tool in this role
with ALWAYS keys, so the three non-freshness required functions draw from it
with disjoint field sets. The all-conditional `calc_financial_ratios` is
confined to the one optional function until REQUEST-3 lands.

### news_analyst — **T_news = ≥1 dated event and ≥1 macro comparison pair**

| Function | Req | Tool | Ordered fact keys |
| --- | --- | --- | --- |
| record_composition | ✔ | calc_event_window | **event_date** A, event_name C, event_recency_label C |
| record_absence | ✔ | calc_macro_series_change | **macro_series_label** A, macro_current_value A, macro_change_direction A, macro_prior_value A |
| dominant_limitation | ✔ | calc_freshness_inventory | **freshness_inventory_item** A, humanized_recency_label C |
| verification | ✔ | calc_event_window | **event_date** A |
| timing_against_review | — | calc_event_window | event_timing_label C, event_recency_label C |

`event_timing_label` and `event_recency_label` are mutually exclusive per event
(`:911-921`), so neither can anchor a required function — both live on the
optional `timing_against_review`.

## 5. The threshold invariant (ruling 4), in testable form

1. **T_role** = the maximum resolution threshold across the tools carrying that
   role's **required** functions, expressed in that role's natural evidence
   unit (closes for technical; statement periods for fundamentals; events and
   macro pairs for news; table-row shape for risk).
2. Required functions may bind only to tools with threshold ≤ T_role, and
   T_role is chosen as low as domain meaning permits.
3. T_role is documented as an explicit value per role — recorded in the §4
   headers.
4. **Boundary tests:** at evidence volume exactly T_role, every required
   function resolves ≥1 fact; at T_role − 1, the section degrades to a clean
   withheld state, never a malformed one. **Extended by §5.1 — T_role alone is
   not sufficient.**
5. **Anchor eligibility (§3):** the ALWAYS key satisfying the invariant must
   come from the tool's `value_labels`; the three synthetic keys are not
   eligible anchors.

Per Claude G, this subsumes but does not replace the short-history cohort
batches: the invariant proves it structurally, the cohorts prove it
empirically.

### 5.1 Boundary tests are generated from the CONDITIONAL annotations

Testing only at T_role and T_role − 1 leaves the dangerous band untested.
Technical is the clear case: T_technical = 50, but `sma_two_hundred` and
`close_vs_sma_two_hundred` flip at 200. Between 50 and 199 the tool resolves,
the anchor is present, and half the field set is absent — a 49/50 test says
nothing about that band, and it is exactly where the N4-R redundancy floor
bites.

**Rule:** generate one boundary test at *every* threshold where any bound key's
availability changes, not only at T_role. This is mechanical — the §2 and §4
annotations already carry every threshold. Test at N − 1 and N for each.

| Role | Boundary values (evidence volume where a bound key flips) |
| --- | --- |
| technical_analyst | **2** drawdown resolves · **6** return_windows resolves + `one_week` · **22** `one_month` + volatility resolves · **50** ma resolves + `sma_fifty` · **64** `three_month` · **127** `six_month` · **200** `sma_two_hundred` pair · **252** price_range resolves · **253** `one_year` |
| fundamentals_analyst | **1 → 2** comparable statement periods (period_change resolves) · per-ratio fact presence, five independent flips in `calc_financial_ratios` |
| news_analyst | **0 → 1** dated event (event_window resolves) · event before vs after the snapshot (flips `event_recency_label` ↔ `event_timing_label`) · event label present vs absent (`event_name`) · **1 → 2** observations of one macro series |
| risk_management_agent | before/after row present vs absent · ≥1 non-Cash single-name row · Cash row present vs absent · Cash `before_value` zero vs non-zero (flips `cash_consumption_percent` to the literal `not_available`, §2‡) |

Technical's nine thresholds are the ones a generator must emit; the other three
roles' flips are shape-based rather than count-based, so their fixtures vary the
evidence shape instead of a bar count.

### 5.2 Corollary for the binding tables (required functions)

For any **required** function, the two N4-R redundancy copies must not both
depend on CONDITIONAL keys of the same tool — at least one copy must be anchored
on an ALWAYS `value_labels` key.

Track 2 supports this structurally by **ordering the ALWAYS anchor first** in
every required field set, since the renderer emits in map order and the lead row
is the natural anchor. Audited across all **16** required bindings in §4 (four
roles × four required functions): compliant after correcting technical
`window_adequacy` (see §4). Enforcing which copy
anchors on what is a Track 3 authoring rule; Track 2 guarantees the anchor
exists and leads.

## 6. Exemptions

`calc_option_structure` and `calc_scenario_exposure` emit no `_value()` on any
path (`:253-307`). They require explicit entries in Claude E's test-4 exemption
set. Binding either to `availability_category` satisfies the mechanism but
renders a status token, not a finding (§3) — that is the current
`structure_shape` defect, now fixed in §4.

## 7. Request status

| Item | Ruling | Next |
| --- | --- | --- |
| REQUEST-3 — unconditional count key on `calc_financial_ratios` | Approved | Codex C. Unblocks that tool for required functions; today it has no ALWAYS key. |
| REQUEST-1 — `classified_coverage_percent` on `calc_exposure_delta` | Approved, not first | After the five existing value keys are bound (done in §4). Then it replaces the thin `position_count` anchor on risk `dominant_limitation`. |
| REQUEST-2 — `trend_context` function for technical | Re-routed to Claude E, deferred | Re-open only if 3a proves fact substitution cannot carry `sma_fifty`/`sma_two_hundred` inside an existing function's prose. |
| Invariant strengthening (§3) | New, this document | Claude E to implement, Claude G to ratify. |

## 8. Open items for Claude E

1. **Anchor-eligibility rule (§3)** — needs to land with the fold, or the
   invariant can be satisfied by a status token.
2. **Can a binding carry tool args?** `calc_exposure_delta` reads
   `request.args["scope_category"]` (`:157`). If a binding can pin a dimension,
   `scope_coverage` and `structure_shape` could speak from *different*
   dimensions (e.g. sector vs single-name) instead of splitting one row's
   fields — materially better sections. If not, §4 stands as written.

   **Trust-boundary guardrail (Claude G, ratified in advance of the design):**
   - **Static args pinned in the reviewed binding table: PERMITTED.** Reviewed,
     deterministic, no new capability — the binding table remains the authority
     on what gets computed.
   - **Args derived from model output: PROHIBITED.** Today the model chooses
     which *function* to emit and the binding decides what is *computed*.
     Letting the model supply args moves the choice of computation to the model,
     which is a materially different trust boundary — it could probe dimensions
     rather than report on a fixed one. The tier gate already bars public roles
     from portfolio tools, so a public role could not reach `scope_category`
     this way, but the principle holds independently of that backstop.

   So the sector-vs-single-name proposal is viable only as **pinned static
   args**, never inferred from a response.
3. **Confirm the `structure_shape` diagnosis (§3)** independently, per Claude
   G's ask.
4. **Interim appearance:** with Track 2 alone the four freshness lines may read
   near-identically across roles. Per Claude G's ruling 2 this dissolves at 3a
   and must not be "fixed" in between.

## 9. Scope

No code, no calc-service change, no new field, no plan entry, no task, no
contact with Codex C. All 22 bindings use existing emissions verified in code.
Field sets are chosen as the namespace of facts each section may state and
interpret under Track 3, not merely as table rows.
