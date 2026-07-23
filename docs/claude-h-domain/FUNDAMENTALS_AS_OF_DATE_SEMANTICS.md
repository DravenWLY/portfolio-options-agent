# Fundamentals "As Of" Date Semantics (P36-T7-N3-D)

Status: accepted 2026-07-10. Domain ruling by Claude H; accepted in full by
Claude G, who withdrew the competing proposal to reclassify undated
fundamentals as no-evidence (see §7). Scope split into N3-D-1 (gates the next
live run) and N3-D-2 (does not gate) by Claude G's ruling; §10 is the binding
slice boundary.
Mode: domain reference. No code. Implementers: Codex B (contract), Codex C
(evidence preparation + composer). Consumers: the report's "What was verified"
provenance surface, and the P36 calculation tools C11/C12.
Related: `PHASE_36_FIVE_ROLE_DOMAIN_DESIGN.md` §6 (fundamentals lane, pending
source approval), §3 (calc catalog), §1.1 (verification protocol).

All dates and figures in this document are synthetic examples.

---

## 0. What this decides

The "What was verified" section is the report's provenance surface. A
fundamentals fact carries three different dates that answer three different
questions, and citing the wrong one there is a false provenance claim in the
one place the product explicitly promises provenance.

**No single date is correct.** The destination is a compound. The minimum that
is *not false about the figures* is the fiscal period end rendered with its
period length — that is N3-D-1. Everything else is N3-D-2.

## 1. The three dates and what each one answers

| Date | Answers | Nature |
| --- | --- | --- |
| **Fiscal period end** (+ period length) | What do these figures describe? | The figures' meaning. An interval for flow measures, an instant for stock measures (§2). |
| **Filing date** | When did this become public, and is it superseded? | Availability + the only discriminator between an original filing and an amendment of the same period. |
| **Retrieval timestamp** | What could our copy possibly have known? | The verification act itself. Bounds our ignorance: anything published after it is absent by construction. |

Two distinct senses of "as of" are routinely conflated here: the as-of of the
evidence **content** (period end) and the as-of of the **verification act**
(retrieval). They are different dates with different meanings.

**Rule 0.** The bare phrase "as of" is not used for fundamentals figures
without a qualifier naming which sense is meant.

## 2. Rule 1 — period end is primary, and period length is part of it

Period end is primary because it is what the numbers describe. Labeling a
10-Q's revenue with the filing date asserts the figures describe the company
on the filing date, which is false by roughly five weeks.

Period length is not decoration. It differs by statement type:

- **Balance sheet — a stock measure.** Describes the company's position at the
  close of one day. `as of March 31, 2026` is literally correct.
- **Income statement and cash flow statement — flow measures.** Describe an
  interval. `for the three months ended March 31, 2026` is correct. A bare
  endpoint is a category error with fourfold ambiguity on the most-read lines
  in the statements: a reader seeing "revenue 5,000 as of March 31" cannot
  tell whether that is a quarter, a trailing twelve months, a half, or a
  fiscal year.
- **Derived metrics inherit the worst of their inputs.** Margins (flow ÷ flow)
  are period-labeled. Ratios mixing a flow and a stock — debt-to-EBITDA,
  return on equity, asset turnover — span an interval *and* an instant, and
  their honest label names both. This binds the P36 calc tools directly:
  `calc_financial_ratios` (C11) and `calc_period_change` (C12) results must
  carry inherited period labels, never a single scalar date.

**Rule 1.** Every fundamentals figure is labeled with its fiscal period end
*and* its period length, derived from the statement type. Flow figures render
as "for the <length> ended <date>"; stock figures render as "as of <date>".

## 3. Rule 2 — filing date, not acceptance datetime

*This section exists because this is the detail most likely to be silently
reintroduced by whoever touches the code next.*

EDGAR exposes both a **filing date** (`filed`) and an **acceptance datetime**
(`acceptanceDateTime`). They are not the same field and they legitimately
disagree: submissions accepted after the 5:30 p.m. ET cutoff receive the
**next business day** as their filing date.

Use the **filing date**. It is the official date of record and the date every
external source the reader might check will show. Citing the acceptance
timestamp — which is an EDGAR submission-processing artifact — creates an
unnecessary one-day discrepancy against every other source, on a provenance
surface, for no reader benefit.

If the acceptance datetime is retained internally for deduplication or audit,
it is not the rendered date.

**Rule 2.** The rendered filing date is the filing date of record. Acceptance
datetime is never rendered as the filing date.

Why the filing date cannot simply be dropped, even though period end is
primary: two filings can carry **identical period ends and different figures**
(amendment or restatement — 10-Q/A, 10-K/A). The filing date is the only field
that can reveal the report is holding superseded numbers.

## 4. Rule 3 — the retrieval timestamp, and the prohibition on it

The retrieval timestamp is what "What was verified" literally verified: we
asked source S at time T and it returned this. It is legitimate and useful —
it is the only date that tells the reader what our copy could not have
included.

**Rule 3 (prohibition, carried into N3-D-1 by Claude G's ruling).** The
retrieval timestamp is **never** substituted for the period end, and is never
used as the section's "as of" simply because it is the field most likely to
exist in the frozen evidence.

This is precisely the shortcut an implementer under time pressure would take —
retrieval always exists, period end may not — and it is the most misleading of
the three. A July 8 retrieval date sitting beside fundamentals figures reads to
a non-professional as "these are July 8 figures", when they may describe a
quarter that ended in March. If only one date can be plumbed, plumb the period
end and name the absence of the others.

## 5. Canonical renderings

Both are **backend-composed fixed templates**, not LLM-authored prose. Field
values come from the frozen evidence; the template is deterministic.

**N3-D-1 (ships now, gates the next live run):**

    Company statement facts: newest period covered is the quarter ended
    March 31, 2026. Filing date and retrieval time were not disclosed in
    the saved evidence for this review.

**N3-D-2 (the destination):**

    Company statement facts: newest period covered is the quarter ended
    March 31, 2026 (Form 10-Q filed May 5, 2026); annual figures cover the
    fiscal year ended December 31, 2025 (Form 10-K filed February 12,
    2026). Retrieved from <source label> on July 8, 2026. Filings
    published after that retrieval are not included.

Degradation is field-by-field and always **names** the missing field rather
than substituting another. "Not disclosed in the saved evidence" is the
honest form; silence is not.

## 6. Edge cases requiring a compound or a range

Each of these is ordinary, not exotic:

1. **Mixed-period snapshots have no single period end.** The
   `public_fundamentals_snapshot` shape carries latest annual + latest quarter
   + prior-year quarter by design; a section-level single as-of would be false
   for most rows. Honest disclosure is per-row period labels plus one
   section-level statement of the newest period covered. (Per-row labels are
   N3-D-2.)
2. **Fiscal-year misalignment.** Always render the calendar date, never only
   the fiscal label. "Q1 FY26" ends in March for one company and September for
   another; the fiscal label alone is unreadable across companies.
3. **Preliminary versus filed figures.** Vendors often carry earnings-release
   (8-K) numbers before the 10-Q lands. Those have a period end and a release
   date but no filed-statement date, and they can change when the filing
   arrives. If the source cannot distinguish the two, the disclosure names
   that uncertainty rather than picking a date.
4. **Same-period restatements and amendments.** Per §3.

## 7. When the evidence carries no date at all

Withholding the fundamentals section is the **correct outcome**, not a defect
to route around, and not a misclassification. Undated fundamentals figures are
unverifiable by the reader; rendering them with a substituted date would be
worse than not rendering them.

The corrective work belongs upstream in evidence preparation — plumb the dates
— not in reclassifying the withholding or in relaxing the composer. Claude G's
earlier proposal to surface this as no-evidence rather than a review-withheld
state was withdrawn on this basis (2026-07-10); it would also have required a
contract change with no reader benefit.

## 8. Wrong / right pairs (implementable as test cases)

| Wrong | Right |
| --- | --- |
| "Revenue 5,000 as of March 31, 2026" | "Revenue 5,000 for the three months ended March 31, 2026" |
| "Company statement facts as of July 8, 2026" (retrieval substituted) | "…newest period covered is the quarter ended March 31, 2026" |
| "Statement facts as of May 5, 2026" (filing date as the figures' date) | "…quarter ended March 31, 2026 (Form 10-Q filed May 5, 2026)" |
| "Filed May 6, 2026" from `acceptanceDateTime` after the ET cutoff | "Filed May 5, 2026" from the filing date of record |
| "Total assets for the three months ended March 31, 2026" | "Total assets as of March 31, 2026" |
| "Q1 FY26 figures" | "the quarter ended March 31, 2026" |
| One section-level as-of over a mixed-period snapshot | Per-row period labels + "newest period covered is …" |
| Section renders figures with no date at all | Section withheld; upstream evidence gap named |

## 9. Formatting and precision

- Period end and filing date render as **dates with no time component**. Never
  synthesize a time onto a period end.
- Retrieval renders with an explicit timezone.
- The fundamentals as-of is a distinct clock from the broker snapshot
  timestamp, the market-context EOD close date, and the report generation
  timestamp. Never merge or reuse them.

## 10. Slice boundary (binding, per Claude G's ruling)

| Item | Slice |
| --- | --- |
| Fiscal period end as the primary label | **N3-D-1** (gates next live run) |
| Period length rendered with it (stock vs flow, §2) | **N3-D-1** |
| Filing date and retrieval named as "not disclosed" rather than substituted | **N3-D-1** |
| Prohibition on retrieval-timestamp fallback (§4) | **N3-D-1**, explicit |
| Filing date rendered (filing date of record, §3) | N3-D-2 |
| Retrieval timestamp rendered | N3-D-2 |
| Per-row labels for mixed-period snapshots | N3-D-2 |
| Stock/flow period-label inheritance in calc tools C11/C12 | N3-D-2 |

## 11. Related backlog (not P36-T7)

The News lane already carries SEC filing metadata (form type + filing date).
If it shows a filing for the reviewed issuer dated after the fundamentals
snapshot's filing date, that is a mechanically detectable "our statements are
a period behind" condition — turning the "a newer filing may exist" caveat
into a verified statement. Claude G recorded this in the plan as a backlog
item: it is new analytical capability spanning two lanes, and it is
deliberately out of P36-T7 to protect the baseline.

Staleness note for whoever picks that up: the disclosure trigger is not "the
figures are N days old", it is **"has the next reporting deadline passed?"**
US deadlines are roughly 40–45 days after quarter end for a 10-Q and 60–90
days after fiscal year end for a 10-K, depending on filer status. Past the
deadline for the period *following* our newest one, a newer filing very likely
exists and the snapshot is a full period behind.
