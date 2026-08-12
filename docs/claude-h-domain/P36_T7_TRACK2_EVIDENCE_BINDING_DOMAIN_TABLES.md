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

Third Claude G pass (2026-08-03): the **policy-exclusion rule confirmed
independently in code** — `economic_awareness_snapshot` and
`market_mood_snapshot` are hardcoded `availability="not_reviewed"` in the
evidence-package constructor, so they are permanently not-reviewed *by
construction*, not by data availability. Claude G's refinement is folded in at
§9.3: the exclusion **keys on a reviewed marker, never a name list**, because a
name list would keep excluding `economic_awareness_snapshot` after Codex B's
bridge amendment makes it genuinely sourced. §9.4 records that transition. Also
folded: REQUEST-3's landed `computed_ratio_count` (§2, §4, §7).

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
| calc_financial_ratios | ≥1 computable ratio | computed_ratio_count A (REQUEST-3), gross_margin_percent C, operating_margin_percent C, net_margin_percent C, free_cash_flow_margin_percent C, current_ratio C |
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

`calc_financial_ratios` skips each *ratio* independently (`:527-529 continue`)
and resolves if any one computes, so no individual **ratio** key is guaranteed.
REQUEST-3 added the backend-owned `computed_ratio_count`, emitted on every
available result, which is now the tool's only ALWAYS key and the anchor for
`profile_statement_relation`. That function nevertheless **stays optional** —
the reasoning is in §4, and the tool's ≥1-ratio threshold stays out of the
T_fundamentals computation because it carries no required function.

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
| profile_statement_relation | — | calc_financial_ratios | **computed_ratio_count** A, gross_margin_percent C, operating_margin_percent C, net_margin_percent C, free_cash_flow_margin_percent C, current_ratio C |

Largely forced: `calc_period_change` is the only value-bearing tool in this role
with ALWAYS keys, so the three non-freshness required functions draw from it
with disjoint field sets.

**REQUEST-3 landed** (`computed_ratio_count`, backend-owned, emitted on every
available result). It becomes `calc_financial_ratios`' first ALWAYS key and
therefore the anchor for `profile_statement_relation`, which **stays optional**.
The ALWAYS key makes the tool *eligible* to anchor a required function; it does
not make that a good trade. The tool is still unavailable at zero computable
ratios, so its threshold (≥1 ratio) is independent of the two-comparable-periods
threshold that sets T_fundamentals — promotion would make T_role the conjunction
of both, against the §5 rule to keep T_role as low as domain meaning permits.
It would also add a vanishing-section vector on exactly the thin records: a
snapshot can carry two comparable periods while lacking the numerator/denominator
pairs (a financial or REIT with no meaningful gross-profit line; a `limited`
snapshot with revenue and net income but no balance-sheet items). Optional is not
dropped — the function renders whenever it resolves, which is most reports that
have statements at all. **T_fundamentals is unchanged**, and the ≥1-ratio
threshold stays out of the T_role computation because it carries no required
function.

Rendering constraints for `computed_ratio_count` (domain, binding):

- It is a **coverage** fact about our saved record, never a fact about the
  company. It must never sit adjacent to language about financial strength,
  quality, or completeness *of the business*.
- Render **"N of 5"**, never a bare integer. The denominator is a backend
  constant from `_FUNDAMENTALS_RATIOS`; without it the value is
  uninterpretable, and a bare integer leading a field set of percentages
  invites misreading as a ratio value.
- The domain is **1–5, never 0** — zero computable ratios makes the tool
  unavailable, so "0 of 5" is unrenderable by construction. No zero branch, no
  zero test.
- Absent ratios are nameable with **no new field**: the composer knows
  `_FUNDAMENTALS_RATIOS` and which keys resolved. Preferred form: "3 of 5
  reviewed ratios; operating margin and current ratio were not computable from
  the reviewed record."
- Never compared across companies, periods, or reports. A higher count means our
  record was more complete, nothing else.

The existing `_FUNDAMENTALS_RATIOS` order is affirmed, not churned: gross →
operating → net is the conventional margin cascade and shows *where* margin is
lost; free-cash-flow margin then follows the income statement into cash, and
current ratio closes on balance-sheet liquidity.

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
| REQUEST-3 — unconditional count key on `calc_financial_ratios` | **Claude G PASS on Q1/Q2.** `computed_ratio_count` emitted on every available result | **The §4 `fundamentals_analyst` row is authoritative**: `computed_ratio_count` anchors `profile_statement_relation`, which **stays optional**. No second row is to be written. Rendering constraints in §4 are binding on the composer. |
| REQUEST-4 — single-instance dominant-limitation summary key | **Claude G PASS.** Severity-tiered; policy-excluded lanes never ranked | Codex C — **§9.1 severity tiering only** (tiers, §9.5 tiebreaks, §9.6 wording, §9.7 binding change). The marker, the exclusion and the transition already landed; see §9.3. |
| REQUEST-1 — `classified_coverage_percent` on `calc_exposure_delta` | Approved, not first | After the five existing value keys are bound (done in §4). Then it replaces the thin `position_count` anchor on risk `dominant_limitation`. |
| REQUEST-2 — `trend_context` function for technical | Re-routed to Claude E, deferred | Re-open only if 3a proves fact substitution cannot carry `sma_fifty`/`sma_two_hundred` inside an existing function's prose. |
| REQUEST-5 — `freshness_oldest_observation` summary key | **Held, not opened** (Claude G) | Reason, recorded so it is not re-litigated: it is the *same shape* as REQUEST-4, whose tiering is not yet implemented. Opening a second instance of an unproven pattern adds work without testing the pattern. **Re-open after REQUEST-4 lands and has been seen in a real report.** The enumeration it would fix (§9.8: `input_vintage` at 2 sections, `recency_against_review` at 3) is mild and is not blocking. |
| Invariant strengthening (§3) | Ratified by Claude G | Claude E to implement. |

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

## 9. REQUEST-4 — what makes a limitation *dominant*

Domain rule for the single-instance summary key on `calc_freshness_inventory`.
Deterministic backend selection; never a model choice. Claude G confirmed the
policy-exclusion rule below independently in code and added the marker
refinement recorded in §9.3.

### 9.1 The ranking: severity-tiered, not age-ranked

Evaluated over the requesting role's reviewed sections only.

| Tier | Condition | Meaning |
| --- | --- | --- |
| 1 | `availability ∈ {not_available, not_reviewed}` | lane unusable — contributes nothing |
| 2 | `availability == limited` | lane partial — contributes with known gaps |
| 3 | `available`, freshness worse than `fresh`, ordered `error` → `unavailable` → `manual` → `unknown` → `stale` → `delayed` → `eod_only` | present but degraded |
| 4 | all available and `fresh` | no limitation |

The dominant limitation is the highest-ranked (lowest-numbered) section.
`not_applicable` is **excluded entirely** — a lane that does not apply to this
trade is out of scope, not a limitation, and ranking it produces noise.

Two rejected alternatives, recorded so they are not re-proposed:

- **First unavailable section** ranks by `_PUBLIC_FRESHNESS_SECTION_BY_ROLE`
  tuple order, a configuration artifact. Reordering that tuple for an unrelated
  reason would silently change a reader-facing statement with no test to catch
  it. Retained only as the final deterministic tiebreak.
- **Oldest observation** is wrong as the primary axis: a 400-day-old but
  *present* profile is less limiting than an entirely *absent* statement lane. A
  reader can reason about an old fact; they cannot reason about a missing one.
  Age is the severity metric only *within* Tier 3.

Tier 3 inner order rationale: `error`/`unavailable` mean the value may be wrong;
`manual` means provenance is unverified; `unknown` means the observation cannot
be dated at all, so nothing downstream can be aged; `stale` is known-old and
reasonable about; `delayed` is a bounded known lag; `eod_only` is a precision
bound and **our normal operating mode**, so it must never dominate routinely.
Treat the eight-way order as a reviewed constant Codex B may adjust; the tier
structure is the load-bearing part.

### 9.2 Structural scope is not a review limitation

Some lanes are permanently unsourced by policy. Under a naive severity rule they
sit in Tier 1 on every report forever, so the function emits the same sentence
in perpetuity — true, useless, and a reintroduction of the fixed-message
staleness the founder rejected. A limitation that never changes carries no
information.

**Rule:** a section whose unavailability is caused by source-rights or scope
policy is **excluded from dominance ranking**. It is standing product scope and
belongs in the standing not-reviewed disclosure. The distinction the backend must
make is *"this review could not get X"* versus *"we never source X."* Only the
first is a limitation of the review.

Grounding (Claude G, confirmed in code): `economic_awareness_snapshot` and
`market_mood_snapshot` are constructed with a hardcoded
`availability="not_reviewed"` in the evidence-package constructor
(`schemas/reports.py`, ~:1783-1785) — permanently not-reviewed *by construction*,
not by data availability.

### 9.3 The exclusion keys on a reviewed marker, never a name list

**Binding.** The exclusion must test a reviewed marker carried on the section,
never a hardcoded list of section keys. A name list would keep excluding a lane
after it becomes genuinely sourced, permanently hiding a real limitation.

**LANDED — this is implemented, and no marker work remains.** An earlier revision
of this section reported an implementation gap and sent Codex C to set the
marker. That is now stale and has been corrected: the marker shipped alongside
the ratified dominance rule. Confirmed at source:

- **The exclusion is marker-keyed, not a name list.**
  `calculations.py:1161-1164` skips a section when
  `availability == "not_applicable" or POLICY_SCOPE_NOT_REVIEWED_CAVEAT in
  section.caveat_codes`, and only for roles that rank a dominant limitation.
- **All three policy-scoped stub constructions already carry the marker**
  (`POLICY_SCOPE_NOT_REVIEWED_CAVEAT = "policy_scope_not_reviewed"`,
  `schemas/reports.py:137`): `public_news_snapshot` at `reports.py:2014`,
  `economic_awareness_snapshot` at `:2389`, `market_mood_snapshot` at `:2479`.

Two details worth keeping, because they show the marker is doing the exact job
§9.2 specifies rather than blanket-excluding not-reviewed lanes. The marker is
applied **selectively**: inside `SavedPublicEvidencePackageRead.not_reviewed()`
only `public_news_snapshot` carries it, while `public_company_profile`,
`public_fundamentals_snapshot`, `fred_macro_series_snapshot` and
`public_events_calendar` do not — those are not-reviewed *for this report*, which
is a real limitation, not standing scope. And the `economic_awareness_snapshot`
construction at `:2389` is guarded on the frozen section's availability, so the
§9.4 transition is already wired: once the bridge supplies a genuine section, the
marker is not applied and the lane enters ranking.

The marker remains a positive statement of scope ("this lane is not sourced by
policy"), so **removing it is what flips the behavior**.

**Codex C's remaining REQUEST-4 scope is §9.1 severity tiering only** — the tier
ranking, the tiebreaks (§9.5), the rendered wording (§9.6), and the binding
change in §9.7. The exclusion, the marker, and the transition mechanism need no
further work.

### 9.4 The `economic_awareness_snapshot` transition

`economic_awareness_snapshot` is a stub today but becomes genuinely sourced under
`public_evidence` once Codex B's bridge amendment lands. It must therefore be:

- **excluded** from dominance ranking **before** the bridge — it is scope, not a
  limitation; and
- **included after** the bridge — a genuine lane whose absence or staleness is a
  real, per-review limitation.

Because §9.3 keys on the marker, the transition is a **marker removal at the
construction site**, not a rule change and not an edit to any exclusion list.
The per-role materiality order in §9.5 lists `economic_awareness_snapshot` in
its **post-bridge** position; pre-bridge it is simply never ranked.

`market_mood_snapshot` has no equivalent transition scheduled and remains
excluded until a source-rights decision changes that.

### 9.5 Tiebreaks

Within a tier, rank by a reviewed per-role materiality order — explicit, not the
config tuple:

| Role | Materiality order (most → least) |
| --- | --- |
| technical | `public_market_context` → `public_technical_context` → `market_quote_freshness` |
| fundamentals | `public_fundamentals_snapshot` → `public_company_profile` → `public_events_calendar` |
| news (post-bridge) | `public_events_calendar` → `fred_macro_series_snapshot` → `economic_awareness_snapshot` → `public_market_context` |
| risk | `public_market_context` → `market_quote_freshness` |

`public_news_snapshot` and `market_mood_snapshot` are absent from the news row
because §9.2/§9.3 exclude them. Within Tier 3, **oldest `as_of` wins before
materiality** — there, age *is* the severity. Final deterministic tiebreak: the
existing tuple order.

### 9.6 Rendered wording

Tier 4 must still emit — that is the anchor requirement:

> "All reviewed public lanes for this section were available, with the oldest
> observation dated {date}."

Not "no significant limitations", not "data quality is good". Absence-of-
limitation phrased as reassurance is comfort language and drifts toward the
advice boundary; the reader gets a dated fact and draws their own conclusion.

Tiers 1–3 must distinguish **cause**, because the reader's next action differs:

| State | Rendered form |
| --- | --- |
| Tier 1, `not_reviewed` | "{Section} was not reviewed for this report." |
| Tier 1, `not_available` | "{Section} could not be supplied by its source for this report." |
| Tier 2 | "{Section} was reviewed with incomplete coverage." |
| Tier 3 | "{Section} is the oldest input this section rests on, observed {date}, categorized {freshness}." |

ALWAYS holds in the §2 sense — present whenever the tool resolves. With no
sections at all the tool still returns `_unable_result` and the key is absent;
that is correct and consistent.

### 9.7 Binding changes this rule requires

**News and fundamentals `dominant_limitation` bind the summary key alone** —
drop `freshness_inventory_item` and `humanized_recency_label` from those two
bindings. The function is singular; the enumeration is what contradicts it. News
has no vintage function, so the per-section inventory has no other home in that
role, and that is the correct outcome: an inventory is not a dominant
limitation. Both remain anchored, now on an ALWAYS single-instance key.

### 9.8 Scope of the fix, stated honestly

This corrects the **ratio and the semantics, not the figure count**. News's
figure ceiling is `calc_event_window`, blocked on the event carrier. REQUEST-4
alone takes news from roughly 8 figures / 9 status rows to 8 figures / 3–4 —
readable, honest, and still thin. It must not be presented as fixing news's
substance.

`input_vintage` (risk) and `recency_against_review` (technical) still enumerate,
less severely at 2 and 3 sections. A dominant-limitation string is the wrong
content for a vintage function — "what most limits this section?" and "how old is
my input?" are different questions, and conflating them would repeat the defect
this rule fixes. **REQUEST-5** (proposed, unruled) is the companion: an ALWAYS
single-instance `freshness_oldest_observation` key anchoring those two functions.

### 9.9 Must never happen

The dominant limitation is never model-selected, never inferred from prose, never
derived from incidental iteration order, never reordered by a config edit without
a test, never phrased as reassurance, never omits the *not reviewed* versus *not
supplied* distinction, and never promotes a policy-excluded lane into a
per-review finding.

## 10. Display labels, descriptor qualification, and caveat rendering

Domain review of amendment §12 (the sixteen labels), the instance ordinal, and
the caveat-render path. Claude G accepted §10.1–§10.6 as written and corrected
my reachability evidence in §10.7. Codex C implements this section as one slice;
nothing here changes a number, a calculation, a gate, or a source.

### 10.1 Five rules for a label rendered in a table row

The labels were written to be looked up in a dictionary and now render beside a
calculation heading in a `Calculation | Label | Value` row, where they read
badly. Governing rules:

- **R1 — Do not repeat the calculation.** The heading column carries it.
- **R2 — Do not repeat the unit.** The value column carries it ("100.00
  dollars", "3.20 Percent"), so "percentage" / "value" / "count" in a label is
  doubled.
- **R3 — Sentence case with a capital initial.** It is a cell, not a prose
  fragment.
- **R4 — Name the fact, not the struct field.** "before value" is a field;
  "Before this trade" is a fact.
- **R5 — Four words plus qualifier, maximum.**

Precedent already in code: `annualized_volatility_percent` renders as "Realized
volatility (annual basis)" — capitalized, unit-free, fact-named. R1–R5
generalize what that entry already does right.

### 10.2 The three new labels (amendment §12.1)

| fact key | was | now | why |
| --- | --- | --- | --- |
| `classified_coverage_percent` | classified exposure coverage percentage | **Holdings with sector classification** | It is the P35-T1 §2.3 concept — share of securities value carrying usable sector data. The schema phrasing leaked onto the reader surface; no investor says "classified exposure coverage". |
| `computed_ratio_count` | computed ratio count | **Ratios available** | The value renders "3 of 5" per §4, which already carries the count sense. |
| `quote_vs_latest_completed_close` | frozen quote versus latest completed close | **Quote versus last completed close** | "Frozen" is internal vocabulary. "Completed" is load-bearing under the current-quote freeze contract and stays. |

### 10.3 The thirteen multi-instance labels (amendment §12.2)

**Macro — the observation/value ambiguity, resolved from code.**
`macro_current_observation` is `current.as_of_label` with unit `period` — it is
the **date**. `macro_current_value` is the **figure**. Nothing in the base
labels said so, and a model reading only the label could swap them. The fix is
to make each label demand its own kind:

| fact key | was | now |
| --- | --- | --- |
| `macro_current_value` | macro current value | **Latest reading** |
| `macro_current_observation` | macro current observation | **Latest reading covers** |
| `macro_prior_value` | macro prior value | **Prior reading** |
| `macro_prior_observation` | macro prior observation | **Prior reading covers** |
| `macro_absolute_change` | macro absolute change | **Change from prior reading** |
| `macro_change_direction` | macro change direction | **Direction versus prior reading** |
| `macro_series_label` | macro series | **Series** |

"…covers" makes the pair unswappable — one label demands a number, the other a
period.

**`macro_absolute_change` is a correctness fix, not a clarity fix.** The value is
`current − prior` over the *saved comparison pair*, not over any calendar
period. A bare "change" on CPI reads as month-over-month or year-over-year, and
it is **neither** — that is a wrong claim, not a vague one. "Change from prior
reading" names the actual baseline.

**Events and freshness:**

| fact key | now | renders |
| --- | --- | --- |
| `event_name` | **Event** *(no qualifier, §10.4)* | Event \| 8-K |
| `event_date` | **Date** | Date (8-K) \| 2026-05-29 |
| `event_recency_label` | **Age at snapshot** | Age at snapshot (8-K) \| 21 days ago |
| `event_timing_label` | **Falls after snapshot** | Falls after snapshot (8-K) |
| `freshness_inventory_item` | **Lane freshness** *(no qualifier, §10.4)* | Lane freshness \| Public market context: fresh |
| `humanized_recency_label` | **Observed** | Observed (Public market context) \| 6 days ago |

### 10.4 Descriptor facts take no instance qualifier

A descriptor fact **is** the qualifier, so qualifying it repeats the same fact
up to three times: `macro_series_label` would render "macro series (CPI) |
Consumer Price Index". Same for `event_name` and `freshness_inventory_item`
(whose value already reads "Public market context: fresh").

**Rule:** the fact named in `P36_CALC_INSTANCE_DESCRIPTOR_FACT_KEYS` renders with
its base label only. Group identity survives because the descriptor row's
*value* carries it. This supersedes the earlier uniform-qualification ruling.

### 10.5 The four cash labels

Retained in scope. They are model-invisible (private portfolio facts are never
offered), so they need no qualifier or opacity work — but the *reader*-facing
defect applies to them fully, and the exemplar that opened this review
(`| Cash impact | cash before value | 100.00 dollars |`) is a cash row violating
R1, R2, R3, and R4 at once. Dropping them would leave the worst-reading row in
place.

| fact key | now |
| --- | --- |
| `cash_before_value` | **Before this trade** |
| `cash_after_value` | **After this trade** |
| `trade_cash_delta_value` | **Cash used by this trade** |
| `cash_consumption_percent` | **Share of cash used** |

### 10.6 The instance ordinal: populate `calc_event_window` only

```
P36_CALC_INSTANCE_ORDER_FACT_KEYS = {"calc_event_window": "event_date"}
```

A reader seeing "8-K #1" and "8-K #2" among dated filings reads chronology
whether or not we assert it — that is the dominant convention for numbered dated
items, and documentation does not defeat it. An ordinal that *looks*
chronological and is not is a trap: two filings a month apart could render #1 as
the later one, and the reader would misidentify which is recent. The ordering
fact is already present and free, so aligning the ordinal with reality removes a
misreading at zero cost.

Leave `calc_macro_series_change` and `calc_freshness_inventory` **empty**. Their
descriptor collisions (two identical series labels; two identical
lane-plus-freshness strings) have no meaningful order, so the arbitrary
distinctness marker is the honest one there.

Notes for implementation: ISO dates sort lexicographically, so ascending gives
**#1 = earliest** — acceptable for a filings trail and worth stating wherever it
is documented. Same-date ties still fall through to the arbitrary discriminator,
so "#1/#2" on same-date events correctly asserts nothing.

### 10.7 Unlabeled caveat codes reach the reader — fail closed

**Helper defect.** `display_labels_for_codes` (`display_labels.py:449-460`)
appends the label **unconditionally** — line 459 sits outside the `if` that
detects an unknown token — so an unmapped internal-looking code renders as the
literal string "Unlabeled review detail." The function computes
`unknown_tokens`, but every caller takes `.labels` and discards it, so nothing
fails closed. `dict.fromkeys(labels)` then dedupes, collapsing several distinct
unmapped codes into **one** placeholder: silent information loss on top.

**Corrected reachability.** My first review cited
`orchestration/deterministic_standalone.py:141-144`. That file has **no
production caller** and renders to nobody; the citation was wrong (Claude G had
independently hit the same unwired file earlier in the slice — two reviewers,
same trap). The conclusion survives through two **wired** callers, both
reader-facing and both discarding `unknown_tokens`:

- `tool_mediated_runner.py:3766` — `_readable_scope_caveats`, feeding
  "Saved scope caveats: …"
- `tool_mediated_runner.py:4321` — `_risk_scope_lines`, feeding
  "Scope caveats: …" in the live report

**Coverage check against the real scope-caveat vocabulary.** `scope_caveat_codes`
is typed `tuple[str, ...]` with no Literal constraint, so membership cannot be
read off the schema — but the values are a closed set of literals constructed in
`services/trade_review/frontend_read.py`. Diffing that set against the display
maps gives a definite answer:

| Scope-caveat code | Label |
| --- | --- |
| `portfolio_scope_unavailable` | **UNMAPPED** |
| `review_account_unresolved` | **UNMAPPED** |
| `review_account_not_selected` | **UNMAPPED** |
| `buying_power_display_only` | **UNMAPPED** |
| account_level_feasibility_not_evaluated · account_snapshot_unavailable · cash_collateral_not_fully_modeled · cash_collateral_policy_not_reviewed · current_position_truth_unstable · selected_context_scope | mapped |

Two things this settles. The earlier heuristic candidates
(`evidence_not_reviewed`, `required_evidence_unavailable`, `scope_coverage`) are
indeed unmapped but are **not members of this vocabulary**, so they do not reach
this path — the caution about membership was right. And
`portfolio_scope_unavailable` is the most consequential miss: it is emitted when
there is **no portfolio context at all**, so the single most important scope
caveat currently renders as "Unlabeled review detail."

Privacy note for whoever writes these labels: `buying_power_display_only` is
privacy-adjacent. Its label must describe the *display-only status* and must
never surface a buying-power value or imply one is known.

**The fix, in two parts:**

- **(b) Caller fails closed — this is the blocker.** When `unknown_tokens` is
  non-empty, omit the caveat line rather than render a placeholder. This
  protects *all* callers, including both wired ones, and is what stands between
  the founder and a placeholder in the first live report.
- **(a) Label the vocabularies.** The four scope-caveat codes above, and the
  calculation-caveat codes. `options_not_applicable` should be **suppressed
  rather than labeled** — per §9.1 a not-applicable lane is not a limitation,
  and rendering it as a caveat on every stock trade is noise.

**Live-run gate: (b) plus the scope-caveat coverage check.** The rest of §10
lands in the same slice but does not gate.

### 10.8 R6 — cross-calculation uniqueness beats R1

Reviewing the rendered table (19 calculation results, 95 figure rows, 17
contributing calculations — a fixture observation, not a maximum or a per-report
promise) forced a sixth rule:

> **R6.** Where two calculations would otherwise render an identical **Figure**
> label, R1 yields. The reader scans the Figure column independently of the
> heading, so identical labels on distinct facts is the defect — whatever
> produces it.

Approved by Claude G on the same principle as the instance-qualifier ruling
(§10.4). This is why the cash and exposure rows below reintroduce their noun
despite R1.

### 10.9 Replacement map (table context)

State at the reviewed commit: the §10.2–§10.5 labels landed; the remainder of the
vocabulary was untouched, so the table mixed two registers — `| Cash impact |
Before this trade | 100.00 dollars |` beside `| Exposure change | before value |
35000.00 dollars |`. That mixture reads worse than either register alone.

Keyed by calculation heading (`_CALC_DISPLAY_LABELS`,
`orchestration/deterministic_standalone.py:59-75`) and current Figure label.

**Exposure change** — exposure bucket → **Exposure bucket** · before value →
**Exposure before this trade** · before percentage → **Share of portfolio
before** · trade value change → **Change from this trade** · after value →
**Exposure after this trade** · after percentage → **Share of portfolio after**

**Concentration metrics** — largest single-name value → **Largest single
company** · largest single-name percentage → **Largest company share of
portfolio** · top-three percentage → **Top three share of portfolio** · position
count → **Companies counted**

**Cash impact** — Before this trade → **Cash before this trade** (R6) · After
this trade → **Cash after this trade** (R6) · Cash used by this trade →
**Change in cash from this trade** (B1, §10.10) · Share of cash used *(unchanged)*

**Price range and position** — range latest close → **Latest close** · range high
→ **Fifty-two-week high** · range low → **Fifty-two-week low** · range position →
**Position in fifty-two-week range** · range window start date → **Window
starts** · range window end date → **Window ends**

**Moving-average relationships** — SMA fifty → **Fifty-day average** · SMA two
hundred → **Two-hundred-day average** · close versus SMA fifty → **Close versus
fifty-day average** · close versus SMA two hundred → **Close versus
two-hundred-day average** · frozen quote versus latest completed close *(if
present)* → **Quote versus last completed close**

**Drawdown statistics** — maximum drawdown → **Largest peak-to-trough decline** ·
drawdown peak date → **Decline began** · drawdown trough date → **Decline
bottomed**

**Volatility statistics** — Realized volatility (annual basis) *(unchanged —
already correct)* · volatility return count → **Daily returns used**

**Return windows** — unchanged; capitalise initials only. "one-month return" …
"one-year return" are already fact-named and unambiguous.

**Financial ratios** — Ratios available → **Ratios available (of 5)** *(the
denominator moves to the label so the value cell stays bare; no digits are added
to a value)* · margins and current ratio unchanged, capitalise initials.

**Statement-period change** — statement metric → **Reported item** · statement
current value → **Latest reported** · statement prior value → **Prior reported**
· statement absolute change → **Change from prior period** · statement percentage
change → **Change from prior period, share** · statement change direction →
**Direction versus prior period** · statement current period → **Latest period
covers** · statement prior period → **Prior period covers**

Deliberately parallel to the macro set (§10.3): the same reader question gets the
same shape, and "…covers" again forces a period into the value so the pair cannot
be swapped.

**Macro-series change** — unchanged. The seven §10.3 labels are correct in table
context.

**Event-window recency** — Date → **Event date** (R6: four other date rows exist
in the table) · Event, Age at snapshot, Falls after snapshot *(unchanged)*

**Freshness inventory** — Lane freshness, Observed *(unchanged)* · dominant
limitation → **Dominant limitation** (R3)

Repetition of the freshness rows across roles is real but is a **binding**
problem, not a wording one — §9.7 drops the enumeration from news and
fundamentals `dominant_limitation`, which removes most of it. Deliberately not
masked with wording here; that would hide the binding issue.

### 10.10 Units, and one known overclaim

Two defects confirmed at source by Claude G:

**B1 — signed value under a magnitude label.** `calculations.py:354` passes the
**signed** delta: `_value("trade_cash_delta_value", _dollars(cash.trade_delta),
"dollars")`. A purchase renders "Cash used by this trade | -7000.00 dollars" — a
double negative, and a reader skimming the minus sign takes it for a gain. My own
§10.5 label was wrong: it presumed a magnitude. Corrected to **"Change in cash
from this trade"**; the value is untouched.

**B2 — "price units" is not a unit.** `_price()` (`calculations.py:934-935`)
emits `175.00 price units` on every price row.

| formatter | current suffix | replacement | rows affected |
| --- | --- | --- | --- |
| `_price` (`:934-935`) | `price units` | **`per share`** | latest close, 52-week high/low, both averages |
| `_ratio` (`:1544-1545`) | `ratio` | *(none — bare numeral)* | current ratio |
| `_dollars`, `_percent` | `dollars`, `percent` | *(unchanged in this slice — see below)* | — |

In every case the numeral is byte-identical; only the suffix token changes.

**KNOWN OVERCLAIM, owner required — `_dollars()` asserts a currency the system
does not record.** `_price()` reached for honesty (we hold no currency field) and
produced something unreadable; `_dollars()` (`:1536-1537`) resolves the same
absence by *asserting* "dollars". Under our doctrine `_dollars` is the wrong
half, not `_price`. Taking "per share" now and leaving `_dollars` unexamined
would fix the ugly half and bury the overclaiming half behind a cosmetic win.

Recorded as a standing defect tied to the **C5 currency gap** on the
current-quote freeze contract (currency is not a frozen field on either the quote
fact or `EodBar`). It needs an owner and a slice; it is **not** fixed here,
because correcting it changes existing reader-facing labels and belongs with the
currency-field work, not with a wording pass.

**Source-provided "Percent" stays.** The capitalised unit in macro rows is not
our formatting: `_fact_unit()` (`:1019-1023`) takes the *second token of the
source fact's own `value_label`*, so FRED's "Percent" arrives capitalised while
`_percent()` emits our lowercase "percent". Rewriting a source-provided string
for cosmetics risks meaning. If consistency is ever wanted, the only safe form is
case-folding a **closed allowlist** of exact tokens (`Percent`, `Index`,
`Dollars`), leaving everything else untouched — and that does not belong in this
slice.

### 10.11 Label-collision coverage test (required)

**B3 is forward-looking, not a current defect.** At the reviewed commit
`before_value` still rendered "before value", so only the cash side had moved and
no collision was live. The collision described in §10.9 is one **this map would
create** without R6. Stated this way so nobody hunts for it in today's output.

**A latent fifth exists and is verified.** `FACT_DISPLAY_LABELS` already contains
four duplicate display labels:

| Display label | Fact keys | Declared in a calculation tool? |
| --- | --- | --- |
| SMA fifty | `sma50_usd`, `sma_fifty` | only `sma_fifty` |
| SMA two hundred | `sma200_usd`, `sma_two_hundred` | only `sma_two_hundred` |
| close versus SMA fifty | `close_vs_sma50`, `close_vs_sma_fifty` | only `close_vs_sma_fifty` |
| close versus SMA two hundred | `close_vs_sma200`, `close_vs_sma_two_hundred` | only `close_vs_sma_two_hundred` |

In each pair only one variant appears in `P36_CALC_SLOT_FACT_KEYS`, so the other
cannot reach the figures table — **latent, not live**, exactly as Claude G
assessed. The §10.9 map incidentally resolves all four, because it moves each
*declared* variant to a new string and leaves the `_usd` variants alone.

**Required:** a coverage test asserting that **no two declared calculation fact
keys share a display label**. That makes R6 enforced rather than observed and
catches the next collision at import rather than in a reader's report.

### 10.12 Implementation slice

Codex C implements §10 as one slice: the §10.9 map, the §10.10 unit
replacements, the §10.11 coverage test, the §10.4 descriptor rule, the §10.6
ordinal map entry, the §10.7 fail-closed caller fix, and the four unlabeled
scope-caveat codes from §10.7. No formula, value, row identity, ordering,
privacy rule, architecture, or advice boundary changes — display strings, two
suffix tokens, one map entry, one guard, one test.

## 11. Scope

No code, no calc-service change, no new field, no plan entry, no task, no
contact with Codex C. All 22 bindings use existing emissions verified in code.
Field sets are chosen as the namespace of facts each section may state and
interpret under Track 3, not merely as table rows.
