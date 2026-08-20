# The fundamentals WITHOUT-variant: the live-anchor gradient

Status: P36-WITHOUT-VARIANT-1 investigation accepted by Claude G 2026-08-19.
Prompt change authorized and implemented as P36-WITHOUT-VARIANT-2. The binding
work it points at is **not** authorized and is not done.

Owner: Claude H (portfolio and trading domain)

Reviewer: Claude G (architecture). Section 5 is written for Claude E.

Scope: why a fundamentals section reads worse than a technical one when the FMP
lane is dark, what it should say instead, and what part of that a prompt can
reach. No binding, floor, contract or gate change is authorized by this note.

## 1. What was observed

The founder's live run produced an **accepted** fundamentals note whose prose was:

> "Missing quantitative calculations reduce the scope of record evaluation,
> leaving context relying primarily on descriptive profile attributes."
>
> "Cross-referencing background submission metadata against trade summary details
> verifies structural alignment without resolving missing empirical calculations."

Both sentences are about the evidence container. Neither names which lane was
absent. `PHASE_36_FIVE_ROLE_DOMAIN_DESIGN.md` specifies the opposite for this
state: "the section is short and honest, and its most useful sentence is the gap."

## 2. The live-anchor gradient

Each analyst role's required N4 functions are bound to a calculation
(`_N4_ROLE_FUNCTION_EVIDENCE_BINDINGS`, `tool_mediated_runner.py:1967-1981`).
`P36_PUBLIC_DORMANT_CALC_CAVEATS` (`:833`) makes C11 `calc_financial_ratios`,
C12 `calc_period_change` and C13 `calc_macro_series_change` dormant on every run.
Resolving one against the other:

| Role | Required functions with a live anchor | Dark |
| --- | --- | --- |
| `technical_analyst` | **4 of 4** | — |
| `news_analyst` | **3 of 4** | `record_absence` (C13) |
| `fundamentals_analyst` | **1 of 4** | `record_coverage`, `record_recency`, `verification` (all C12) |

Fundamentals is bound as follows. Required functions are `record_coverage`,
`record_recency`, `dominant_limitation`, `verification`:

| Function | Bound calculation | State |
| --- | --- | --- |
| `record_coverage` | `calc_period_change` (C12) | dark |
| `record_recency` | `calc_period_change` (C12) | dark |
| `verification` | `calc_period_change` (C12) | dark |
| `profile_statement_relation` (optional) | `calc_financial_ratios` (C11) | dark |
| `dominant_limitation` | `calc_freshness_inventory` (C15) | **live** |

News survives the same dormancy because only `record_absence` rides C13;
`record_composition`, `verification` and `timing_against_review` all ride C14,
which stays live.

**This gradient predicts which section reads worst before anyone opens the
report, and it matches what the founder saw.** It is structural, not luck. When
someone asks in three months why fundamentals reads worse than technical, this
table is the answer.

## 3. Why an empty section was accepted

`check_n4_redundancy_floor` (`auditing/analyst_note.py:446-458`) counts atoms per
required function and never reads `claim_type`. Two `connective` atoms — fact-free
by design — satisfy a required function. So a note with **zero resolved facts
behind three of its four required functions is accepted**.

Nothing is broken here. The floor measures shape, not substance. It is simply not
the guard its name suggests, and on a role with one live anchor there is nothing
else holding the section to its evidence.

## 4. Why the prose was about calculations

> **AMENDED 2026-08-20.** The second cause below — the prompt's worked example —
> is **withdrawn for the live path.** That example lives in
> `P36_PUBLIC_ROLE_BLOCKS`, a constant with no production consumer, so it never
> reached the model, and neither did the fix committed at `028228e`. The first
> cause stands. See
> [the v5 wording note](P36_N4_ANALYST_V5_WORDING_DOMAIN_NOTE.md) §7. Sections 2,
> 3 and 5 of this note are unaffected: they are read from the binding table, the
> floor, and the calculation, all of which are live.

Two reinforcing causes.

`_p36_dormant_public_calculation_result` (`tool_mediated_runner.py:3072-3101`)
returns status `unavailable`, caveat `source_rights_not_approved`, empty
`value_labels`, outcome `unable_to_verify`. `public_fundamentals_snapshot` is not
in `P36_PUBLIC_BASELINE_TOOLS` for this role (`:828-831`), so no statement
envelope reaches the model at all. **The only absence made visible to the model
was "the calculation did not return."** It reported what it was shown.

And the prompt taught that framing. The worked example read: "name the gap in
plain words — for example, that the ratio calculation was unavailable because no
reported statements were reviewed." The example named the calculation. So did the
model.

## 5. The named gap already exists as a frozen fact

This is the finding that makes the fix cheap, and it is the part Claude E needs.

In the WITHOUT state the fundamentals lane is **not missing from the evidence** —
it is present as a stub. `SavedPublicEvidencePackageRead.not_reviewed`
(`schemas/reports.py:2649-2653`) builds `public_fundamentals_snapshot` with
availability `not_reviewed`, `section_label` "Public fundamentals snapshot" and
`freshness_label` "Not reviewed for this saved report".

`_calc_freshness_inventory` (`tools/calculations.py:1144-1236`) inventories that
lane for this role (`_PUBLIC_FRESHNESS_SECTION_BY_ROLE:73-77`). The `:1161`
exclusion does not skip it — that skips only `not_applicable` and policy-marked
sections. `fundamentals_analyst` ranks `public_fundamentals_snapshot` **first** in
`_DOMINANT_LIMITATION_MATERIALITY_BY_ROLE:115`. `not_reviewed` is Tier 1
(`_freshness_tier:1258`), Tier 1 wins the sort, and the Tier-1 `not_reviewed`
branch of `_dominant_freshness_statement:1329` returns, verbatim:

> `public fundamentals snapshot was not reviewed for this report.`

C15 is live. `dominant_limitation` is a required function bound to C15. **The
sentence was computed for the founder's run and handed to the model.** If the
model emitted an evidential `dominant_limitation` atom, that string is already in
the closing evidence table under "Primary limitation" with status `limited` —
the named gap sitting in the table while the prose talked about containers above
it.

The gap is not missing. Nothing makes it lead.

## 6. Wording rule: name the lane, never the filing

An earlier draft of the target sentence read "The latest annual income statement
was not attached to this review." **That form is rejected.** It asserts that such
a statement exists and was withheld; our evidence carries no filing history, so
the only thing we know is which lane was not reviewed.

This is the same discipline as `P35_T1_TRADE_IMPACT_METHODOLOGY.md` §2.4's "its
holdings were not reviewed": say what we did not review, never what exists out
there. Any WITHOUT-variant wording that names a specific filing fails for this
reason.

## 7. Target section shape

The target the prompt aims at. **This is a target, not a template** — the model
writes the connectives per run, and none of this text is hard-coded.

```
#### Company context — SYNTH

##### What was reviewed
The company profile was the only company evidence attached to this review:
public fundamentals snapshot was not reviewed for this report.
    [record_coverage, evidential, anchored on freshness_inventory_item]
No reported-statement record was read for this symbol, so this section carries
no reported figures at all.
    [record_coverage, connective]

##### Recency and coverage
The profile lane's as-of date sits {humanized_recency_label} from this review's
snapshot.
    [record_recency, evidential, anchored on humanized_recency_label —
     conditional on the profile carrying an as-of; if absent, say so instead]
With no statement lane attached there is no fiscal period for this section to be
current or stale against, so the recency question it would normally answer does
not arise.
    [record_recency, connective]
{dominant_limitation}
    [dominant_limitation, evidential, C15 — the one live anchor today]
The absent statement record is the limitation that most restricts this section;
every other lane it could name is secondary to it.
    [dominant_limitation, connective]

##### What was verified
Checked: that the profile's identity fields match the symbol on the trade
intent, and that the fundamentals lane is recorded as not reviewed rather than
as reviewed-and-empty.
    [verification, evidential]
Not checked: any reported figure, any ratio, and any change between periods —
none were present to verify. To read the reported record yourself, the company's
filings are on SEC EDGAR.
    [verification, connective]
```

Reviewed-and-empty versus not-reviewed is the distinction doing real work in the
verification atom. A reader who cannot tell those apart cannot tell whether the
company has no statements or *we* have no statements.

## 8. Why this survives Q-H2

The constraint on any proposal here was that it must still be true when C11/C12
light up.

This is not a different section shape. It is the same four functions under the
same headings in the same slots, anchored on the lane inventory instead of on
statement values. When the statement lane turns on, `record_coverage` leads with
the statement figures and the inventory item falls behind them; `record_recency`
leads with the fiscal period; `verification` leads with the period change. The
frames hold and the connectives are model-written per run regardless.

A WITHOUT-variant with its own bespoke shape is the thing that would need
rewriting the week the lane is approved. That is why one is not proposed.

## 9. What the prompt can and cannot reach

**Implemented (P36-WITHOUT-VARIANT-2).** In
`orchestration/p36_public_prompts.py`, `P36_PUBLIC_SYSTEM_PROMPTS["fundamentals_analyst"]`:
the worked example now names the missing evidence lane rather than the
unavailable calculation, and the WITHOUT paragraph now requires the lane to be
named as the freshness inventory names it, forbids asserting what the company
filed, and requires both halves of the verification statement.
`P36_ROLE_PROMPT_VERSION` bumped to `p36-role-analysis-v4`.

**Superseded 2026-08-20.** The run-owned N4 evidence basis
(`services/agent_team/n4_basis.py`) reaches the same outcome without a binding
change, by refusing to declare a function required when its anchor cannot
resolve. The proposal below is retained as the reasoning, not as work to do —
see [the v5 wording note](P36_N4_ANALYST_V5_WORDING_DOMAIN_NOTE.md) §6.

**Not implemented, and not authorized.** `record_coverage` is a required function
whose only anchor is dormant on every run. Until it has an anchor live in both
states, the model can only produce connective prose there, and connective prose
passes the floor. C15 already supplies the anchor; the obstacle is shape.
`_N4EvidenceBinding` names **one** tool, so a binding cannot lead on C15's
`freshness_inventory_item` and fall back to C12's statement keys. That needs
either a variant-aware binding or a second anchor slot, and the anchor rule at
`tool_mediated_runner.py:2091` still has to hold — `fact_keys[0]` must be an
ALWAYS key, which `freshness_inventory_item` is (`tools/envelopes.py:184`).
Claude E's design call.

**Why the prompt ships alone.** It tests whether the model leads with the
dominant limitation once the example stops pointing it at calculations. If it
does, the binding work is about *guaranteeing* the sentence rather than producing
it — a different and lower-urgency job. If it does not, that is evidence the
floor is the load-bearing problem. Either outcome is worth more than the change
itself.
