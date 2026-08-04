# Phase 36 T7 — Track 2: Evidence Binding Design

Status: proposed — for Claude G review. Design only; no implementation, no live
calls. Domain content for (a) and (d) is **Claude H's**, not filled in here.
Owner: Claude E (mechanism) · Claude H (domain judgment)
Amends: `_N4_FUNCTION_EVIDENCE_BINDINGS` and the N4 evidence-attachment path.

## 1. Verified diagnosis

Claude G's diagnosis holds in code, with one count correction and three
structural findings that change what the fix has to be.

| Claim | Verified |
| --- | --- |
| 15 available calc tools | **Yes** — `calculations.py` dispatch (`:133-140`) |
| Five tools bound to nothing | **Yes** — `calc_cash_impact`, `calc_scenario_exposure`, `calc_return_windows`, `calc_drawdown_stats`, `calc_ma_relationships` |
| `calc_freshness_inventory` bound four times | **Yes** — `input_vintage`, `dominant_limitation`, `verification`, `recency_against_review` |
| Every binding pulls exactly one field | **Yes in data** — all 16 entries have a 1-tuple; see F1 for the nuance |
| 17 entries | **No — 16** (`tool_mediated_runner.py:1228-1243`). 16 entries over 10 distinct tools; 10 + 5 unbound = 15. The substance is unaffected. |

### F1 — `fact_keys` is already a tuple, but the renderer makes it a *fallback chain*, not a field set

`_N4EvidenceBinding.fact_keys` is typed `tuple[str, ...]` (`:1222`), so the
dataclass already admits several keys. But the renderer resolves with
`next(...)` over a comprehension (`:1397-1407`) and stops at the **first**
match. Today's multi-key semantics is therefore an *ordered fallback chain*:
adding keys would add resilience, **not** output.

**Consequence for (b):** widening to a field set is a **renderer cardinality
change**, not a data edit. Adding fact keys alone would change nothing visible.

### F2 — the map is keyed by function alone, which *mechanically forces* the freshness repetition

`dominant_limitation` and `verification` are required for **all four** roles
(`N4_REQUIRED_ROLE_FUNCTIONS`), but the map holds exactly one binding per
function. A function required by every role can only be bound to a tool
available to every role — and `calc_freshness_inventory` is that tool. The 4×
repetition is a **consequence of the map's key shape**, not merely a poor
choice.

**Consequence for (c) and (d):** freshness cannot be cut to one function, and
per-role functions cannot be expressed, until the map is re-keyed to
**`(role_name, function)`**. That re-keying is the enabling change for both.

### F3 — the DRAM material is computed and discarded

`_calc_ma_relationships` (`calculations.py:480-493`) already emits
`sma_fifty`, `close_vs_sma_fifty`, and — when ≥200 bars — `sma_two_hundred`
and `close_vs_sma_two_hundred`. That is exactly the founder's reference
sentence. The tool is in `_PUBLIC_TECHNICAL_CALC_NAMES` (`:47-55`), so the
Technical role can already call it. We compute it and bind nothing to it. This
confirms Claude G's framing: **a binding problem, not a computation problem.**

Related: Technical has five calc tools available but only two bound
(`calc_price_range_position` ×2, `calc_volatility_stats` ×1) — three of its
five are unbound. That is the mechanical reason Technical sections read thin.

## 2. Design

### 2.1 STEP ONE — re-key the map to `(role_name, function)`

Claude G ruling 2: this is the **first** Track 2 step, ahead of binding the
unused tools. Nothing in (c) or (d) is achievable until it lands.

```
_N4_ROLE_FUNCTION_EVIDENCE_BINDINGS: dict[tuple[str, str], _N4EvidenceBinding]
```

Lookup becomes `(role_name, atom.function)`. This lets `verification` bind to a
risk calculation for Risk and an event calculation for News, which the current
shape cannot express. Resolution stays same-role (`candidate.role_name ==
role_name`, `:1390`) — re-keying makes role scoping explicit in the map as well
as in the lookup, which matters for Track 3 (§2.4).

**A missing `(role, function)` key is a hard error at import/startup, not a
runtime fallback.** Every function in `N4_ROLE_FUNCTIONS[role]` must have an
entry; a table-completeness test enforces it (§4.1). No silent default.

### 2.2 Widen `fact_keys` to a reviewed field set

Change the renderer from "first match" to "**every available key, in reviewed
map order**", with graceful degradation:

- Each fact key that resolves contributes its value; keys that do not resolve
  are skipped.
- Only when **no** key in the set resolves does the function emit its
  unavailable path.
- Fallback-chain behaviour is preserved as the degenerate case: a set where only
  one key happens to be available behaves exactly as today.

Ordering stays deterministic and reviewed: the comprehension's outer loop is
`fact_keys` (`:1400`), so map order — not payload order — sets precedence. Keep
that.

**Interaction with the N4-R duplicate-row rule:** the just-approved exact-
duplicate suppression (`append_row`, `:1376-1379`) still applies. Widening
raises row cardinality, so suppression does more work; it remains correct
because suppressed rows are byte-identical. No change to that rule.

**No length interaction:** `_k3_length_recovery_code` (`:1422`) excludes lines
starting with `|` and `#` from the prose word count, so extra rows cannot move a
role in or out of its window. Verified.

### 2.3 Cut `calc_freshness_inventory` to at most one function

Enabled by §2.1. Freshness is a caveat, not a finding. My structural
recommendation is to retain it on `input_vintage` only — that function *is*
vintage — and rebind `dominant_limitation`, `verification`, and
`recency_against_review` per role. **Which tool each of those three takes per
role is Claude H's call (§3), not mine.**

### 2.4 The map becomes Track 3's authorization surface

Under Track 3 the deterministic per-function table is retired, but the map does
not disappear — it becomes the **namespace of fact IDs an atom of that
`(role, function)` may legally reference**. This is why Track 2 must land
first: Track 3 has nothing to authorize, and nothing to interpret, until the
namespace is widened and role-correct. Design the field sets in §3 as *the facts
a section may speak about*, not merely as table rows.

### 2.5 Fact availability is data-dependent — criticality annotation

Claude G's finding, which neither of us raised: fact keys are not uniformly
present. `_calc_ma_relationships` (`calculations.py:471-495`) returns unavailable
below 50 closes and **omits** `sma_two_hundred` / `close_vs_sma_two_hundred`
between 50 and 199 closes. Availability is therefore **instrument-dependent**,
and under Track 3 that makes atom drops instrument-dependent too: if both
redundant copies of a required function lean on the same conditional fact, N4-R
Stage 2 fails and the section is withheld — on short-history instruments only.
A long-history corpus never surfaces it.

The fix is binding-level and static, so it holds before any measurement:

- Each fact key in a binding is annotated **`always`** (present whenever the tool
  resolves at all) or **`conditional`** (presence depends on the data window).
- **Invariant: every REQUIRED `(role, function)` field set contains at least one
  `always` key.** Enforced by the completeness test (§4.1), so a binding that
  could strand a required function on a short-history instrument fails at
  import, not in production.
- Optional functions may be entirely `conditional`.

This invariant is necessary, not sufficient — the model still chooses what to
reference — so it is paired with the run-scoped namespace in Track 3 §3.5, which
removes the failure at source by never offering the model a fact this run does
not have. The two together are what make the redundancy floor instrument-safe.

## 3. What Claude H decides — (a) and (d)

Claude H leads; I have deliberately not guessed. The decision surface:

**(d) Per role, per function → which tool.** For each of the four roles and each
function in that role's `N4_ROLE_FUNCTIONS`, name the calc tool whose output
that function should speak from, such that the section stands on its own.

**(a) Per binding → which fact keys (the reviewed field set), each annotated
`always` or `conditional`.** For each `(role, function)`, the ordered set of
`fact_key`s from that tool's `value_labels`. Ordered, because §2.2 renders in map
order. Annotated, because of §2.5: a key is `conditional` if its presence
depends on the data window (history length, statement count, event count), and
**every required function needs at least one `always` key** or the binding is
rejected at import. `calc_ma_relationships` is the worked example —
`sma_fifty`/`close_vs_sma_fifty` are `always` once the tool resolves;
`sma_two_hundred`/`close_vs_sma_two_hundred` are `conditional` on ≥200 closes.

Inputs Claude H needs:
- Unbound tools to place: `calc_cash_impact`, `calc_scenario_exposure`,
  `calc_return_windows`, `calc_drawdown_stats`, `calc_ma_relationships`.
- Fact keys per tool are each calc service's `value_labels` in
  `backend/app/services/agent_team/tools/calculations.py` (the `_value(...)`
  calls). Worked example — `calc_ma_relationships` offers `sma_fifty`,
  `close_vs_sma_fifty`, `sma_two_hundred`, `close_vs_sma_two_hundred`.
- Role tool availability: `_PUBLIC_CALC_TOOL_NAMES` / `_PUBLIC_TECHNICAL_CALC_NAMES`
  (`calculations.py:33-55`). A binding may only name a tool the role can call.

Constraint to respect: a required function is required for **all four** roles,
so each of `dominant_limitation` and `verification` needs a per-role answer.

**If a needed field does not exist**, do not invent it. It becomes a scoped
request to Codex C, routed by me **after** Claude G's review, per Claude G's
instruction. Flag it in the return instead of stretching an existing field.

## 4. Regression tests (committed)

1. **Table completeness and the `always` invariant** — every `(role, function)`
   in `N4_ROLE_FUNCTIONS` has a binding; every bound tool is callable by that
   role; **every required `(role, function)` field set contains ≥1 `always` key
   (§2.5)**; import-time/startup failure otherwise.
2. **Field-set rendering** — a binding with three resolvable keys renders three
   rows in map order; one unresolvable key is skipped without emitting the
   unavailable row; all-unresolvable emits exactly one unavailable row.
3. **Freshness cap** — `calc_freshness_inventory` appears in at most one
   `(role, function)` binding, asserted over the whole map.
4. **No unbound tool** — every tool in the role's available set is bound by at
   least one function, or is listed in an explicit reviewed exemption set (so a
   future unbound tool fails loudly rather than silently).
5. **Duplicate-row suppression under widening** — a 2× note over a widened
   binding still suppresses only byte-identical rows and preserves order (N4-R
   §2 unchanged).
6. **Existing role gates unchanged** — composed sections still pass
   `validate_p36_risk_analysis_section` / `validate_p36_public_analysis_section`
   with no gate edits.

## 5. Scope — what does not change

- No calc service logic. No new calculation. No new output field without a
  scoped Codex C request via Claude G.
- No validator threshold, no F-4/F-5/F-6 rule, no provider, no PM, no schema, no
  frontend change.
- No atom-text participation in routing — routing stays backend-determined by
  the reviewed map (`:1225-1226` comment holds).
- N4-R Stage 1/Stage 2 untouched.

## 6. Sequence

Claude H returns (a) + (d) → I fold them into this design → Claude G reviews →
Codex C implements → Track 3 builds on the widened namespace.
