# P36-T7-N3-D2 — Fundamentals Period-Metadata Composition Design

Status: REVISED 2026-07-10 (revision 3) by Claude H. Revision 2 cleared two
frozen-contract errors (retained statement-group identity; period-block key);
Codex B's final review then found one provenance ambiguity — the qualifier to
use when annual and quarterly flow facts share one fiscal_period_end — fixed
here in §5 and §8. This revision replaces the previous in place; all
corrections to date are binding and applied throughout. Returning for Claude G
architecture/privacy review before Codex C implementation.
Mode: deterministic backend composition design. No source, provider, gate,
PM, frontend, or live-run changes; defines only how already-frozen structured
metadata is rendered into the deterministic Company-context floor and its
provenance line.
Binding inputs:
- `docs/claude-h-domain/FUNDAMENTALS_AS_OF_DATE_SEMANTICS.md` (accepted
  ruling; §10 slice boundary).
- N3-D0 review confirmations (`measure_kind`; honest-unavailable states;
  filing-date sourcing).
- Codex B N3-D2 review corrections, rounds 1 and 2 (§0.1).
- `PHASE_36_FIVE_ROLE_DOMAIN_DESIGN.md` §6.

All values, dates, and companies below are synthetic examples.

---

## 0. Scope

N3-D1 **freezes** the structured metadata; it does not render. **N3-D2 owns
the deterministic rendering of both the statement-facts floor and the
provenance line** from that frozen metadata.

Two deterministic surfaces only, both backend-composed fixed templates,
neither LLM-authored (semantics §5):

1. **Statement-facts floor** — the rendered table(s) of reviewed figures
   under the report's Company context heading.
2. **Provenance line** — the composed "What was verified" sentence for the
   fundamentals lane.

The live analysis section a model may write on top is out of scope; its
grounding against these frozen labels is Claude E's gate work (dependency
only, §9).

### 0.1 Corrections applied from Codex B review (binding, cumulative)

Round 1:
1. **Form type not frozen** → no form label rendered or guessed; filing
   provenance is `a filing dated {filing_date}` only; never inferred from
   `period_type`.
2. **Currency not frozen** → never parse `as_of_label` / `value_label`;
   neutral **Value** header; frozen value labels rendered directly; no
   `Value (USD)`, no "currency not disclosed".
3. **No group-status schema field**; no naming of which group is unavailable
   (round 2 refines this).
4. **Company name not frozen** → fixed **Company context** heading.
5. Status/scope corrected (N3-D1 freezes, N3-D2 renders).

Round 2:
6. **`statement_group` IS frozen on each retained fact.** Restore
   deterministic **Income statement / Cash flow statement / Balance sheet**
   subheadings for retained facts. Distinction that must hold: a retained
   fact's group **may** be named; an **unavailable** group may **not** be
   named, because N3-D1 stores only a generic section-level caveat for
   omitted groups.
7. **Period-block key is `fiscal_period_end` only** — not
   `(fiscal_period_end, period_type)`. Balance-sheet facts carry
   `period_type=None` and must not be split from same-date flow facts. Block
   heading is the fixed neutral string **`Reporting period ended {end}`**.
   The subheading/table key **within** a block is
   `(statement_group, measure_kind, period_type)`.

## 1. Frozen metadata this design consumes (read-only)

Fact-local, per **retained** fact:
- `statement_group` ∈ {income statement, cash flow statement, balance sheet}
  (frozen on retained facts; supplies the subheading name).
- `measure_kind` ∈ {`stock`, `flow`} — authoritative for instant-vs-interval
  phrasing; never inferred from label parsing or period_type.
- `fiscal_period_end` — date, no time component.
- `period_type` ∈ {`quarter`, `annual`, `ttm`, `other`, `None`} — `None` for
  stock (balance-sheet) facts.
- `filing_date` — nullable; only from an explicit filing-date source field
  (never a generic report date, never acceptance datetime).
- `period_start` — optional, date, only if source-provided.
- the fact's existing frozen item label and frozen value label, rendered
  directly, never parsed.

Section-level: `collected_at` retrieval timestamp (with timezone); fixed
`source_label`.

**Not frozen** (never rendered, sourced, guessed, or schema-added here):
form type, structured currency, company name, and the identity of an
**unavailable** statement group (only a generic section-level caveat exists
for omissions).

C12's refusal of `period_type="other"` for comparison is given. This design
reads these fields; it never adds, renames, re-derives, or parses label
strings.

## 2. Deterministic display rules

### 2.1 Measure phrasing (from measure_kind + period_type)

`measure_kind` is authoritative for instant-vs-interval; `statement_group`
only supplies the display name (§2.3).

| measure_kind / period_type | phrasing |
| --- | --- |
| stock / None | "as of {end}" |
| flow / quarter | "for the three months ended {end}" |
| flow / annual | "for the fiscal year ended {end}" |
| flow / ttm | "for the trailing twelve months ended {end}" |
| flow / other | NOT RENDERED — fact suppressed (§4c) |

`period_start`, if present, may show as a parenthetical span; the type-derived
label stays primary. No raw day count is ever rendered (semantics §2).
Phrasing derives only from structured `measure_kind` / `period_type` /
`fiscal_period_end`, never from parsing a frozen label string.

### 2.2 Subheading name (from statement_group)

The frozen `statement_group` maps to its fixed display name: "Income
statement", "Cash flow statement", "Balance sheet". A retained fact's group
is named; an unavailable group is never named (§4c).

### 2.3 Grouping: neutral period-end block, then group/measure/type subheading

- **Period block key: `fiscal_period_end` only.** Fixed neutral heading:
  `##### Reporting period ended {end}`. No period_type, no filing clause, no
  company name in the heading.
- **Subheading/table key within a block:
  `(statement_group, measure_kind, period_type)`.** Subheading text =
  `{statement_group display} — {measure phrasing}` (§2.1 + §2.2).

Example:

    #### Company context

    ##### Reporting period ended December 31, 2025
    Income statement — for the fiscal year ended December 31, 2025
    | Statement item | Value |
    | --- | --- |
    | Revenue | 24,500 |
    | Net income | 3,100 |
    Balance sheet — as of December 31, 2025
    | Statement item | Value |
    | --- | --- |
    | Total assets | 61,000 |
    | Total shareholders' equity | 28,400 |

This guarantees: no flow figure ever appears under an "as of" subheading
(measure_kind drives phrasing); annual and quarterly flows never share a
table (period_type is in the subheading key); if annual and quarterly flows
share the same end date they become **separate flow subheadings inside one
neutral `Reporting period ended {end}` block**; and a balance sheet
(`period_type=None`) sits alongside same-date flow facts without inventing a
period type (block key is the end date alone).

Deterministic ordering (for freeze/readback stability): period blocks by
`fiscal_period_end` descending (newest first); subheadings within a block by
a fixed `statement_group` order (Income statement, Cash flow statement,
Balance sheet), then a fixed `period_type` order (annual, ttm, quarter);
rows in frozen order. Value cells render frozen value labels directly; header
word is the neutral **Value**.

### 2.4 Date precision (semantics §9)

`fiscal_period_end` and `filing_date` render as dates with no time component;
`collected_at` with an explicit timezone. Never synthesize a time onto a
period end or filing date. The fundamentals clocks are distinct from the
broker snapshot timestamp, market-context EOD close date, and report
generation timestamp; never merged or reused.

## 3. Mixed-period structure

Different `fiscal_period_end` values are different blocks (§2.3); no table
spans two end dates; no "combined"/"latest" column. Same-end-date facts of
different period types remain separate subheadings inside one block (§2.3).

Cross-period change rows (from C12) render **only** when C12 returned a value
— two same-`period_type` flow periods with establishable lengths. Such a
change renders inside the newer period's block as its own line ("Revenue
change vs the quarter ended March 31, 2025: +8.4%"), naming both period ends.
When C12 refused, **no change row renders** and the §4d caveat appears —
never a raw subtraction.

## 4. Honest-unavailable states (deterministic)

The retrieval timestamp is never substituted for a reporting period or a
filing date (semantics §4).

a. **`fiscal_period_end` absent for the newest period, or only a text label
   with no resolvable structured end** → the whole fundamentals statement
   section is **withheld** (semantics §7). Line: "Company statement facts
   were not reviewed: the reporting period for the saved figures could not be
   established from the saved evidence."

b. **`filing_date` null for a period's retained facts** → the provenance line
   (§5) degrades (drops that period's filing clause, appends the not-disclosed
   sentence). The block heading is neutral and unaffected (filing is not in
   the floor heading in this revision); the block still renders.

c. **Flow figures with an unestablished period length** — two sub-cases, one
   wording, never naming a group (correction 6):
   - a **retained** flow fact with `period_type=other`: suppress only that
     fact/table (no bare-endpoint fallback);
   - a flow group with unresolved/missing period type that N3-D1 did not
     retain: it is simply absent from the facts;
   in either case emit exactly the generic section-level line: "Some flow
   statement figures were not reviewed: the reporting period length could not
   be established." Retained stock facts and retained flow facts with a valid
   length still render.

d. **C12 could not produce a comparable** → no change row; caveat in the
   block: "Period-over-period change was not computed: no comparable prior
   period of the same length was established."

e. **`collected_at` absent** → provenance "retrieval time was not disclosed";
   never used to fill a period or filing date.

Precedence: (a) is section-level and dominates. Otherwise b–e compose per
block/fact.

## 5. Provenance line ("What was verified" — fundamentals lane)

Deterministic fixed template, degrading field by field, always naming a
missing field rather than substituting. No form type; `a filing dated
{filing_date}` is the only filing form. No currency.

Binding period-naming rule: a provenance period uses a quarter, fiscal-year,
or trailing-twelve-month qualifier ("the quarter ended …", "the fiscal year
ended …", "the trailing twelve months ended …") **only when all retained flow
facts at that `fiscal_period_end` share one valid `period_type`**. When no
flow facts exist at that end (stock-only) **or more than one flow
`period_type` is retained at that end**, render the neutral "the reporting
period ended {end}". This mirrors the floor, which already keeps mixed-type
same-end flow facts in separate tables (§2.3, §3); provenance must not pick an
arbitrary qualifier where the floor made no single choice.
`filing_date` is taken at the period level from that period's retained facts;
when they share one it renders, when null or not shared it degrades to the
not-disclosed wording.

Full form:

    Company statement facts: newest period covered is the quarter ended
    March 31, 2026, from a filing dated May 5, 2026; annual figures cover
    the fiscal year ended December 31, 2025, from a filing dated February
    12, 2026. Retrieved from {source_label} on July 8, 2026 (UTC). Filings
    published after that retrieval are not included.

Degraded forms:

- filing_date null/not-shared on a period: drop that period's "from a filing
  dated …" clause; append "Filing dates were not disclosed for one or more
  periods."
- collected_at absent: replace the "Retrieved from … on …" sentence with
  "Retrieval time was not disclosed in the saved evidence."
- single period only: render just the one period clause.
- section withheld (§4a): the provenance line is replaced entirely by the
  §4a withhold sentence.

`{source_label}` is the fixed frozen section-level label rendered verbatim.

## 6. Row/label vocabulary (fixed strings)

- Top heading: exactly `Company context` (no company name).
- Period block heading: exactly `Reporting period ended {end date}` (neutral;
  no period type, no filing clause).
- Subheading: `{Income statement | Cash flow statement | Balance sheet} —
  {measure phrasing}` where measure phrasing is "for the {length} ended {end}"
  (flow) or "as of {end}" (stock).
- Table value header: the single neutral word "Value".
- Unavailable-flow line: exactly "Some flow statement figures were not
  reviewed: the reporting period length could not be established." (never
  names a group).
- No judgment words anywhere (no strong/weak/healthy/high).
- No abbreviations a non-professional would not read: "fiscal year", not
  "FY"; full month-name dates.

## 7. Worked example — mixed period, filing gap, unestablished flow length

Frozen: period end Dec 31 2025 — income-statement flow annual (Revenue, Net
income) and balance-sheet stock None (Total assets, equity), all filing_date
Feb 12 2026; period end Mar 31 2026 — income-statement flow quarter (Revenue)
and balance-sheet stock None (Total assets), filing_date **null**, plus one
cash-flow flow `period_type=other` (suppressed). `collected_at` Jul 8 2026
UTC; source "FMP fundamentals".

Renders:

    #### Company context

    ##### Reporting period ended December 31, 2025
    Income statement — for the fiscal year ended December 31, 2025
    | Statement item | Value |
    | Revenue | 24,500 |
    | Net income | 3,100 |
    Balance sheet — as of December 31, 2025
    | Statement item | Value |
    | Total assets | 61,000 |

    ##### Reporting period ended March 31, 2026
    Income statement — for the three months ended March 31, 2026
    | Statement item | Value |
    | Revenue | 6,600 |
    Balance sheet — as of March 31, 2026
    | Statement item | Value |
    | Total assets | 62,100 |
    Some flow statement figures were not reviewed: the reporting period
    length could not be established.

    Company statement facts: newest period covered is the quarter ended
    March 31, 2026; annual figures cover the fiscal year ended December 31,
    2025, from a filing dated February 12, 2026. Filing dates were not
    disclosed for one or more periods. Retrieved from FMP fundamentals on
    July 8, 2026 (UTC). Filings published after that retrieval are not
    included.

Both blocks use the neutral `Reporting period ended …` heading; retained
groups are named (Income statement, Balance sheet); the suppressed cash-flow
`other` fact yields the generic section-level line with no group named; the
Q1 filing gap is named only in the provenance line.

## 8. Synthetic acceptance tests

Rendering rules:

1. Retained flow facts under a valid quarter → subheading "Income statement —
   for the three months ended {end}"; no row renders "as of".
2. Retained flow facts under a valid annual → "… — for the fiscal year ended
   {end}"; ttm → "… — for the trailing twelve months ended {end}".
3. Retained stock facts → "Balance sheet — as of {end}"; never a length.
4. statement_group names appear for retained facts (Income statement / Cash
   flow statement / Balance sheet), driven by frozen statement_group.
5. Period block heading is exactly "Reporting period ended {end}" — neutral,
   no period type, no filing clause, no company name.
6. Balance sheet (period_type=None) and same-date flow facts render in one
   block (block key is end date only); assert they are not split.
7. Annual and quarterly flows with the same end date → separate flow
   subheadings within one block.
8. Value header is the neutral word "Value"; value cells render frozen labels
   verbatim; assert no currency synthesized and no label parsed.
9. Dates render with no time; `collected_at` with timezone.
10. Top heading exactly "Company context"; assert no company name appears.
11. Deterministic ordering: blocks newest-end first; subheadings in the fixed
    group/type order; stable across readback.

Mixed-period / change:

12. Two end dates → two blocks; no table spans both; no combined column.
13. C12 comparable (Q1 2026 vs Q1 2025) → single change line naming both ends
    in the newer block.
14. C12 refused → no change row; §4d caveat present; assert no raw subtraction.

Honest-unavailable:

15. fiscal_period_end absent → section withheld (§4a); assert no table, no
    per-row date, `collected_at` absent as a date.
16. Text-only label, no structured end → same as 15 (label-parse regression
    guard).
17. filing_date null on the newest period → provenance names the filing gap;
    block heading unchanged (neutral); block still renders.
18. Retained flow fact period_type=other → that fact suppressed; the generic
    section-level line renders with **no group named**; co-present retained
    stock facts and valid-length flow facts still render.
19. Unavailable group absent from facts → the same generic section-level line;
    assert the omitted group is never named.
20. `collected_at` absent → provenance "retrieval time was not disclosed";
    assert retrieval never appears as a period or filing date.

Provenance / anti-substitution:

21. Generic report_date present, filing_date null → provenance renders the
    filing-gap wording; assert no date from the generic field appears as a
    filing date.
22. Filing provenance always "a filing dated {filing_date}"; assert no
    form-type token ("10-Q"/"10-K") ever appears, including where period_type
    would suggest one.
23. Stock-only period → provenance names it "the reporting period ended {end}"
    (no quarter/fiscal-year qualifier, since no flow period_type exists).
24. Retained annual and quarterly flow facts sharing one `fiscal_period_end`
    (e.g. a fiscal year and a Q4 both ending March 31, 2026) → floor keeps
    them in separate tables/subheadings ("… for the fiscal year ended …" and
    "… for the three months ended …" under one "Reporting period ended March
    31, 2026" block); provenance renders the neutral "the reporting period
    ended March 31, 2026"; assert no arbitrary quarter or fiscal-year
    qualifier is applied to that end.
25. Freeze/readback determinism → identical rendered output on saved-report
    readback with no date recompute and no re-fetch.

## 9. Dependencies and non-scope

- Depends on N3-D1's frozen `statement_group` and `measure_kind` per retained
  fact, plus §1's other frozen fields. If `measure_kind` is absent for a
  fact, the composer cannot choose instant-vs-interval and treats that fact
  as unestablished (flow-shape → §4c generic line) rather than guessing —
  Codex B to confirm the freeze contract (Q-D2-1).
- Grouping and naming use only frozen `statement_group` / `measure_kind` /
  `fiscal_period_end` / `period_type`; unavailable groups are never named; no
  group-status schema field is proposed.
- Out of scope by Codex C's fence: no source/provider work, no gate mechanics,
  no PM synthesis, no frontend, no live-run changes. The live Fundamentals
  section above this floor must cite only these frozen labels; enforcing that
  is Claude E's grounding gate (dependency only).
- No new schema field is proposed; rendering over N3-D1 frozen metadata. If a
  needed field (e.g. `period_start`) is not frozen, the affected rule degrades
  to its "not rendered" form (the span is omitted) rather than requiring a
  schema change.

## 10. Open questions for final re-review

- Q-D2-1 (Codex B): confirm the freeze contract carries, per retained fact,
  `statement_group`, `measure_kind`, `fiscal_period_end`, `period_type`
  (incl. `None` for stock), nullable `filing_date`, optional `period_start`;
  and section-level `collected_at` + fixed `source_label` — so §2–§5 source
  entirely from frozen data.
- Q-D2-2 (Claude G): confirm the neutral `Reporting period ended {end}` block
  keyed on `fiscal_period_end` with `(statement_group, measure_kind,
  period_type)` subheadings is the accepted structure (it is the frozen-data
  guarantee against the flow/stock category error and the stock-split-from-
  flow error).
- Q-D2-3 (Claude G): confirm the provenance line stays one deterministic
  paragraph in the Company-context surface rather than moving to a shared
  report-wide provenance block (placement, not wording).
