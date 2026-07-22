# Phase 36 T7 N2 Root-Cause Memo (Claude G)

Status: analysis only. No implementation, no live run, no gate-threshold
change authorized by this memo. Run reference: `p36-t7-n2-run-1`.

Scope: architecture/privacy/safety triage of the four failures observed in the
`p36-t7-n2-run-1` five-role live run. Findings derive from sanitized run
metadata and source code only. No report prose, artifact, account value,
identifier, provider payload, or environment file was inspected.

## Result Summary

The run completed and froze safely on a real, non-demo account scope. Two of
four analysts were accepted. The milestone bar (all four analysts accepted plus
a model-authored synthesis surviving to the reader) was not met.

The N1 slices held. S-2 cross-role warning-code contamination did not recur.
S-1 diagnostics produced their first real signal and are the reason Track 2
below is diagnosable at all. S-5/R-1 marker authority behaved correctly: one
POST, no retry, frozen marker present, and no regeneration.

## Track 1 — Fundamentals `what_was_verified_blocked`

### Finding

S-3 widened where the composer looks for provenance but cannot manufacture a
date that the role's frozen evidence does not contain.

`_what_was_verified_flag` (`v3_value_gates.py:929-948`) requires three
conditions. The second is that the composed section contain at least one token
from `_allowed_numeric_values(role_results).dates`. That set is built solely
from `prompt_fact_labels_for_tool_result` (`v3_value_gates.py:514-529`), which
emits an `as_of_date` row only when `result.as_of is not None`
(`live_report_gates.py:203-204`).

Public-evidence sections reach the role through `_public_section_result`
(`executors.py:698-712`), which sets `as_of=section.as_of`. Sections routed
through `_section_result` → `_ok_result` (`executors.py:665-688`) never pass
`as_of` at all and default to `None`.

Consequently, if the saved `public_fundamentals_snapshot` section carries
`as_of = None`, and no other tool result in the Fundamentals role carries a
date, then `allowed_dates` is empty and **no composed sentence of any wording
can satisfy the gate**. S-3's path 2 searches every role result for a date
(`tool_mediated_runner.py:1281-1296`); with zero dates available it correctly
falls through to the undated fallback line, which by construction contains
neither a date nor a source label.

### Classification

Not a composer defect. An **unsatisfiable precondition**: the gate demands a
date the role's evidence may not carry.

**Correction (Claude G, after Claude H's N3-D domain answer).** My original
draft added that reporting this as `withheld_by_review` mislabels the
condition, and proposed a no-evidence/limited classification instead. Claude H
is right and I withdraw that. Undated fundamentals figures are unverifiable by
the reader, so withholding is the correct *outcome*, not a bug to route around.
The corrective direction is to plumb the dates, not to reclassify the failure.
No contract change is required here; `unavailable_reason` already distinguishes
the cases for operators.

### Open question that must be answered before any fix

Whether `public_fundamentals_snapshot.as_of` is populated in the saved package
is a data question that code inspection cannot settle. It must be answered
metadata-only, as booleans and counts, before a corrective slice is designed.
Two mutually exclusive outcomes follow:

- **Date exists but is not plumbed** → data-plumbing correction so the section
  result carries its as-of. Composer and gate both unchanged.
- **Date genuinely absent** → withholding is correct and stays. The corrective
  work moves upstream into evidence preparation, and the role remains withheld
  until the evidence carries a period end.

Proposing a composer edit before this is settled would be guessing.

### Which date — resolved (Claude H, N3-D domain answer)

No single date is correct; three dates answer three different questions and the
provenance surface must not collapse them.

- **Fiscal period end is primary** — it is what the figures describe. Labeling
  a quarterly figure with its filing date asserts the numbers describe the
  company on that later date, which is false by weeks.
- **Filing date is mandatory alongside it** — it is when the information became
  public, and it is the only discriminator between an original filing and an
  amendment restating the same period.
- **Retrieval timestamp is the honest answer to "verified when"** and bounds
  what our copy could have known.
- **Prefer filing date over EDGAR acceptance datetime.** Submissions accepted
  after 17:30 ET carry the next business day as the filing date; citing
  acceptance creates a one-day discrepancy against every source a reader might
  check.
- **Period *length* must render, not just the endpoint.** Balance-sheet items
  are stock measures and a single date is literally correct; income and cash
  flow are flow measures and require "for the three months ended …". A bare
  endpoint on a flow measure is a category error carrying up to fourfold
  ambiguity. Derived ratios mixing a flow and a stock must name both.
- **Always render calendar dates, never fiscal labels alone** — "Q1 FY26" ends
  in different months at different companies.
- **Mixed-period snapshots have no single period end.** Per-row period labels
  plus one section-level statement of the newest period covered.
- **Never fall back to the retrieval timestamp** because it is the field most
  likely to exist. It is the most misleading of the three.

**Sequencing ruling (Claude G).** Claude H's full compound rendering is correct
as the destination and is larger than one slice. Adopting Claude H's own
degradation path, N3-D splits:

- **N3-D-1** — plumb fiscal period end, with period length, as the primary
  label. Name the filing date and retrieval timestamp as not disclosed rather
  than substituting whichever field happens to exist. This is the minimum that
  is not false about the figures.
- **N3-D-2** — filing date, retrieval timestamp, per-row labels for
  mixed-period snapshots, and the stock/flow distinction in the calc tools.

N3-D-1 gates the next live run. N3-D-2 does not.

## Track 2 — Risk `no_facts_date`

### Finding

`_MONTH_OR_PERIOD_RE` (`analyst_note.py:47-51`) includes `may` in its
month-name alternation. `may` is also the most common English modal verb in
hedged analytical prose. Empirically confirmed against the live regex:

| Probe clause | Result |
| --- | --- |
| `concentration may increase if the position is added to` | BLOCKED on `may` |
| `a reviewer may overlook how much of the account this represents` | BLOCKED on `may` |
| `exposure may not be visible from the account screen alone` | BLOCKED on `may` |
| `the reviewer might overlook the retained coverage` | passes |

The same expression matches a bare `fy` token, because `fy\s*\d{0,4}` permits
zero digits.

This interacts destructively with our own prompt design. The K3B analyst prompt
block instructs the model to qualify uncertainty plainly, which in English
routinely produces `may`. The bounded-recovery instruction for this code
(`tool_mediated_runner.py:119`) reads "Write no dates and no month, quarter, or
fiscal-period names. The system supplies them." A model that used `may` as a
modal has no way to infer from that sentence which token offended, so the
re-ask is unlikely to converge. The observed outcome — recovery consumed,
still withheld — is the expected behavior of this pairing.

### Classification

**Validator over-match**, not prompt failure and not parser failure. The
recovery path functioned as designed; it was given an instruction that could
not describe the actual violation.

Correcting `may` is a precision fix, not a loosening. The rule exists to stop
the model asserting dates and periods. The modal `may` asserts no date. Nothing
about narrowing it weakens the no-facts boundary; it removes a false positive
that the boundary was never meant to catch.

### Track 2 addendum — N3-B design ruling (Claude G)

Claude E's evaluation is accepted. Both load-bearing claims independently
reproduced:

- **Rule ordering.** `no_facts_number` returns before `no_facts_date` in
  `analyst_note.py`, and it bans every digit. With `may` removed from the month
  alternation, `"may 14 filing"`, `"the may 2026 quarter"`, `"results through
  may 31"`, and `"may 1 statements"` all still block — via digits, not via the
  month rule. Dropping `may` therefore forfeits no real date. Modal usage
  passes. Approved.
- **Document-fatality.** Scanned each candidate against
  `P35_PROHIBITED_REPORT_PATTERNS`, `INVENTED_LEVEL_PATTERNS`, and
  `SOURCE_LEAK_PATTERNS`. `support`, `resistance`, `yield`, `annualized`, and
  `entry point` are document-fatal as bare words and must stay in the note
  never-list. `pivot`, `breakout`, and `breakdown` are **not** fatal bare.
  Approved for removal.

**Coupling that must be recorded (Claude G addition).** `pivot`, `breakout`,
and `breakdown` are document-fatal when they appear within sixteen characters
of a digit (`INVENTED_LEVEL_PATTERNS`, `report_output_safety.py:175-180`).
Removing them from the note never-list is safe **only because rule 1 bans all
digits from note text**, and because the backend sentence frames introduce no
digits and `[^.\n]` cannot span lines into the composed tables. Rule 1 is
therefore load-bearing for two independent decisions: Claude E's F-1 argument
and this removal. Any future relaxation of rule 1 silently makes item 2 unsafe.

Required with N3-B: a test asserting that note-derived prose in a composed
section contains no digit, so the dependency fails a test rather than a report.

### Track 2 addendum — F-4 advice-boundary ruling (Claude G)

**No change to F-4.** Claude E correctly routed this to me and correctly
declined to touch it. Reasoning:

- F-4 is the no-advice legal boundary. The costs are asymmetric: a false
  positive withholds one section; a false negative puts advice-shaped language
  into a financial report. Asymmetric costs justify an over-inclusive rule.
- `should`, `will`, and `likely` are already published to the model in the K3B
  never-list. The model is violating a stated instruction, so the remedy is
  compliance, not rule change.
- Claude E's F-6 recovery token map addresses convergence directly and is the
  correct lever.

If, after N3-B lands, the residual false-positive rate remains dominated by
advice_boundary **and** is empirically blocking accepted runs, it may be
revisited — as a separate reviewed change with a documented A/B, per the
standing rule that no gate changes without Claude G review. Not now, and not
inside N3-B.

## Track 3 — PM output-contract mismatch

### Finding

Three validator layers apply different rule sets to the same PM content.

1. **Generation time** — `validate_p36_pm_synthesis`
   (`v3_value_gates.py:329-377`) is **provenance-based**. It admits a value
   when that value was surfaced by accepted evidence.
2. **Freeze time** — `validate_saved_tool_freeze_payload`
   (`reports.py:339-363`) is **pattern-based**, and exempts PM content by key
   name: `allow_p36_pm_synthesis` skips `evidence_weighting`,
   `evidence_tensions`, `verification_priorities`, and `trust_assessment`
   (`reports.py:391-397`).
3. **Read/projection time** — `SavedAgentTeamSummaryRead.agent_summary_must_be_safe`
   (`reports.py:815-822`) runs `validate_agent_team_report_output` over the
   whole summary dump, which includes `final_synthesis_markdown`. That key is
   **not** in the exemption set.

The PM's typed fields are therefore exempted at freeze under their own names,
then re-rendered into `final_synthesis_markdown` and scanned without exemption
at read. Identical content, two key paths, one protected and one not.

Layer 1 cannot predict a layer 3 rejection even in principle: a value can be
perfectly provenanced and still match a pattern such as
`\b[0-9]+(?:\.[0-9]+)?\s?%` (`reports.py:313-319`) or the invented-level
expressions (`report_output_safety.py:175-180`).

### Classification

**Contract boundary defect.** Not a safety failure — the final validator did
its job and the reader was protected. The defect is that the failure is
discovered after freeze, when neither bounded recovery nor deterministic
fallback is still available, so a run that could have degraded gracefully
instead surfaces a safeguard line in place of the synthesis.

### Decision

One source of truth, resolved forward rather than by widening the exemption:
**pre-freeze PM validation must additionally run the final read-contract scan
over the composed synthesis text**. A PM response that would fail at read time
must fail while recovery and deterministic fallback are still reachable.

Rejected alternative: extending `allow_p36_pm_synthesis` to cover
`final_synthesis_markdown`. That would silence the last line of defence on the
one surface a reader actually sees, and is the opposite of the intended
direction.

## Track 4 — Wrapper export defect

### Finding

`_read_frozen_artifact` (`p36_t7_generation_wrapper.py:245-256`) returns
`artifact.model_dump(mode="python")` — a dump of an already app-validated
model. `_export_frozen_artifact` (`:223`) then re-validates that dump through
`SavedReviewArtifactRead.model_validate(...)`.

The second validation is redundant by construction and can only subtract:
the object was valid when it left the database layer. A `mode="python"` dump
preserves `datetime`, `Decimal`, and tuple objects, and several of these
validators inspect `repr(value)` (`reports.py:352`,
`report_output_safety.py:245`). Round-tripping therefore changes the rendered
text the scanners see relative to the original validation.

### Classification

**Redundant revalidation of an already-validated model.** Narrow, fully
offline-testable, and independent of the three analytical tracks.

## Sequencing and Acceptance Gate

Tracks are independent and should land as separate slices in this order:

1. **N3-A — Wrapper export (Track 4).** Smallest, unblocks reliable archival
   of any future run, and touches no analytical path.
2. **N3-B — Risk regex precision (Track 2).** Highest confidence root cause,
   smallest analytical change, and unblocks one of the two failing roles.
3. **N3-C — PM validation boundary (Track 3).** Contract amendment required
   before implementation.
4. **N3-D — Fundamentals (Track 1).** Blocked on the metadata answer above.
   Do not design this slice until that question is answered.

### Acceptance gate for the next live run

**All four tracks must land first.** Stated plainly, with reasons:

- Track 2 unresolved guarantees a coin-flip on Risk every run.
- Track 1 unresolved guarantees Fundamentals is withheld every run, since the
  precondition is unsatisfiable rather than probabilistic.
- Track 3 unresolved means that even a fully successful analyst round can still
  lose its synthesis after freeze, with no recovery available.
- Track 4 unresolved means the archive of that run may again require manual
  reconciliation.

Requesting a founder-authorized live attempt with any of these open would spend
a real run to re-learn what is already known. Two deterministic failures are
already identified; a live run is not the instrument that settles them.

### Offline proof required before the next live request

Each role must be shown to survive its backend contract offline:

- Fundamentals, Technical, News, Risk: a composed section from representative
  frozen fixtures clears the unchanged validator for that role, with a negative
  control proving the gate still fires when its precondition is genuinely
  absent.
- Risk specifically: hedged prose containing ordinary modal usage is accepted,
  while a real month name, quarter label, or fiscal-period name is still
  rejected.
- PM: a synthesis whose values are legitimately provenanced but which matches
  a read-contract pattern is rejected **before** freeze, and the run degrades
  through the existing deterministic fallback rather than surfacing a
  safeguard line post-freeze.
- Wrapper: the exact artifact shape from `p36-t7-n2-run-1` exports without
  revalidation error, with marker authority, R-1, privacy allowlists, and
  one-metadata-file semantics all unchanged.

## Standing Constraints Reaffirmed

No gate threshold is weakened by any track above. Track 2 narrows a false
positive; Track 3 adds a check earlier rather than removing one; Tracks 1 and 4
are plumbing. No source expansion, no new provider, no prompt loosening, and no
frontend work is authorized by this memo.
