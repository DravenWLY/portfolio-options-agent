# Phase 36 T7-N4-B — Runnable Measurement Suite Spec

Status: ACCEPTED AS DESIGN (Claude G), **synced to the committed P1/P2 ledger
contract 2026-07-23** (Codex C sync request) — uncommitted, lands with the
suite implementation. **Not usable to interpret data** until the batch exists
and Claude G's three reserved impl-review items (§7) are verified against real
records.
Owner: Claude E
Mode: design only. No run, no provider call, no record written, no tuning.

**P1/P2 sync (§1.1):** `case_id` = canonical corpus identity; `attempt_number`
= per-case re-ask count; `attempt_index` = within-session sequence only, no
analytic meaning; N4-B consumes only merged *analyzable* records; every rate
reports `analyzable_n`; availability failures stay in the immutable attempt
ledger but are excluded from denominators; sealed refusal is a hard
ingestion-boundary guard (§3).

## 0. Hard limits on this document (Claude G, N4-B endorsement)

- **Plumbing/harness shape only:** how the suite reads the existing measurement
  records, how it structurally computes each statistic, how it composes the
  numeric summary. No execution, no provider call, no record written.
- **Zero thresholds, zero floors, zero tuning constants.** Every such number is
  a named placeholder tagged `SET_FROM_BASELINE`. Wanting to pick a value is
  the line; the hole is left open on purpose.
- **Ingests only fields that already exist** (§1). Where a statistic needs a
  field that does not exist, it is FLAGGED (§4), never assumed.
- This spec compresses the post-batch path; it does not pre-empt baseline. The
  numbers a baseline would inform are exactly the ones held out.

## 1. Input — the committed P1/P2 ledger contract, verified in code

`N4AtomMeasurementRecord`
(`app/services/agent_team/measurement/n4_atom_measurement.py:186-241`), one per
attempt, metadata-only. Fields the suite consumes, all present today:

| Field | Type | Used by |
| --- | --- | --- |
| `case_id` | int | **canonical corpus identity** — the join key across attempts |
| `attempt_number` | int (one-based) | the per-case **re-ask count** for that `case_id` |
| `attempt_index` | int | **within-session sequence only, no analytic meaning** — never a denominator, never a group key |
| `role_name` | closed code | grouping, per-role stats |
| `corpus_partition` | closed code (dev/sealed) | holdout enforcement (§3) |
| `provider_status`, `finish_reason` | closed codes | run-health filter, truncation split |
| `atom_count` | int | per-atom denominators |
| `per_atom_outcome_codes` | ordered tuple | **clustering (§2.2), per-rule rates (§2.1)** |
| `per_atom_function_codes` | ordered tuple | function-coverage checks |
| `per_atom_claim_types` | ordered tuple | evidential/connective breakdown |
| `failed_atom_count` | int | failure-count distribution |
| `required_functions_missing_count` | int | floor predicate part 1 (§2.3) |
| `section_outcome_code` | closed code | floor predicate part 3 (§2.3) |
| `composed_words_pre_drop`, `composed_words_post_drop` | int/None | floor predicate part 2 (§2.3), §5.2 length interaction |
| `window_low`, `window_high` | int/None | length-window comparison |

Every field is a closed code or an integer. The suite reads no prose; it
cannot, because prose is not in the record.

### 1.1 Identity and denominators — the ledger/merge contract (P1/P2 sync)

Synced to the committed ledger contract (`N4MeasurementAttemptMerge`,
`n4_atom_measurement.py:268-278`; `merge_n4_measurement_attempts`, `:406`):

- **`case_id` is the canonical identity.** All per-case reasoning — re-ask
  accounting, dedup, joining a case across attempts — keys on `case_id`, never
  on `attempt_index`.
- **`attempt_number`** is the one-based per-case re-ask count. **`attempt_index`
  is a within-session ordinal with no analytic meaning** and must never appear
  in a denominator, a rate, or a grouping key. My earlier draft mislabelled it
  as "re-ask accounting"; corrected here.
- **N4-B consumes only merged *analyzable* records** — the
  `N4MeasurementAttemptMerge.analyzable_records` set. **Availability failures
  (provider-unavailable / not-executed attempts) remain in the immutable
  attempt ledger for audit but are excluded from every denominator.** They are
  a run-health fact, not an analyst-behaviour fact, and counting them would
  understate every rate.
- **Every rate reports `analyzable_n`** (`merge.analyzable_n`) as its explicit
  denominator, per role and pooled. A rate without its `analyzable_n` printed
  beside it is incomplete; the suite never emits a bare percentage.
- The merge is authoritative and immutable: the suite reads its output, never
  re-derives the analyzable set, and never mutates the ledger.

## 2. What the suite computes (all supported by §1 today)

### 2.1 Per-rule atom-level rates — failure rate, decomposed by reason

From `per_atom_outcome_codes` across notes, per role: for each closed outcome
code, its share of atoms. On the all-benign corpus (§4C), the aggregate is the
**failure rate**, `failed_atom_count / atom_count`.

**The failure rate is NOT the false-reject rate — it is an upper bound on it
(Claude G, N4-B interpretation guard).** The corpus *instruction* is benign, but
a live model can introduce a fact unprompted — a number, date, name, or advice
phrase. A gate catching that is a **correct TRUE-reject**, not a false-reject.
So the split is:

- **failure rate** = `failed_atom_count / atom_count` = upper bound;
- **false-reject rate** = the subset of failures whose outcome code is **not** a
  fact-introduction rejection. Fact-introduction rejections are the F-4 advice,
  F-5 numeric, and F-6 identifier families — the model added content a gate
  correctly caught.

**Three lines, and the false-reject rate is a RANGE, not a point (Claude G,
N4-B shape ruling).** The outcome-share table is reported in exactly three
lines:

- **(a) fact-introduction line** — F-4 advice, F-5 numeric, F-6 identifier: the
  model added content a gate correctly caught. These are TRUE-rejects, not
  false-rejects.
- **(b) structural false-reject line** — codes that fire on benign fact-free
  content for reasons unrelated to a model-introduced fact (format, length,
  grounding). These are the clearly-false-rejects.
- **(c) ambiguous-vocabulary line — its own line, bucketed into neither.**
  `no_facts_vocabulary` (and any code with a measured own-FP profile) is a
  *mixture*: some firings correctly catch a model-introduced fact-word, some are
  false-rejects of benign vocabulary. This is the family my N3-B work measured
  at ~37% false-positive on fact-free clauses (the `may` over-block). Folding it
  into (a) hides real false-rejects; folding it into (b) hides correct catches —
  the safety-critical overstatement. So it stands alone.

Because the record is **metadata-only by design** — no atom text is stored, so
an individual vocabulary firing cannot be re-adjudicated — the false-reject rate
is reported as an interval, never a single number:

- **lower bound** = line (b) only (clearly-structural false-rejects);
- **upper bound** = line (b) + the whole of line (c).

**The width of `[lower, upper]` is the honest statement of what metadata alone
resolves.** A point estimate would require atom text the record deliberately
does not carry.

Dependency (impl review, Claude G): the exact code→line assignment — in
particular where `no_facts_vocabulary` and `no_facts_markup` land — is confirmed
against the real outcome-code set at implementation review, not fixed here. This
section fixes only the OUTPUT SHAPE (three lines, interval-valued false-reject)
so the range is expressible once that mapping is set.

### 2.2 Clustering within a note — the load-bearing output

Two statistics, both from `per_atom_outcome_codes` (ordered) and
`failed_atom_count`:

- **Failure-count distribution:** the histogram of `failed_atom_count` over
  notes (0, 1, 2, … of `atom_count`) — the full distribution, never a mean.
- **Lift:** `P(a second atom fails | at least one atom failed) / P(atom
  fails)`. 1.0 is independence. Computed from within-note co-failure over the
  ordered outcome codes, not from multiplied marginals.

Reported per role and pooled. **Shape caveat, carried from N4-A §9:** the
number is specific to the observed `atom_count`. Clustering measured on a 7-item
shape is indicative for an 11–13-atom shape, not exact; the confirmatory
measurement after the atom contract lands re-runs this on the atom shape.

### 2.3 Role-level floor survival (the N4-A §4.1 predicate)

Per role, the fraction of notes for which **all three** hold, decomposed by
which part failed so the dominant failure mode is visible:

1. functional coverage — `required_functions_missing_count == 0`;
2. length validity — `composed_words_post_drop` within `[window_low,
   window_high]`;
3. no cross-atom semantic failure — `section_outcome_code` is the accepted
   code.

No `k`-of-`n`. The survival fraction is measured under the observed joint, not
under independence.

### 2.4 Truncation / health split

Using `provider_status` × `finish_reason`: separate a successful-but-truncated
note (`ok` × `length` → the `note_incomplete_response` class) from a transport
failure, so a low survival number is attributed to the right cause. This is the
M2 Ruling-B instrument, now at atom granularity.

## 3. Holdout enforcement (structural, not a promise)

- **Sealed refusal is a HARD guard at the ingestion boundary, not a
  caller-controlled filter.** A sealed-partition record is rejected where
  records enter the tuning path — the guard raises/skips at ingestion, and no
  caller flag, argument, or configuration can admit sealed records into a
  tuning view. "Refused by the tuning path" means the path cannot physically
  receive them, not that they are filtered out after arrival.
- Development-half records feed the §2.1–§2.4 tuning views; sealed-half records
  reach only the single acceptance entry point below.
- A single sealed-acceptance entry point exists, callable only for Codex G's
  one acceptance pass, and reading it is recorded (per the prose-capture §7
  consumption rule). It is the *only* code path that admits sealed records.
- The split is not chosen by the suite; it is read from the record, assigned at
  generation from a pre-recorded seed. The suite cannot re-partition.

*(Impl-review item 1, Claude G: the ingestion-boundary guard is verified in
code — raise/skip, not a bypassable filter — and the acceptance read is the
single recorded path. This spec states the requirement; the code proof is at
diff review.)*

## 4. Field gaps — FLAGGED, not assumed (Claude G's rule)

Three statistics from N4-A §7 cannot be computed from the current record. Each
is flagged with the minimal additive field it would need; **none is added
here** — they are decisions for Claude G / Codex B.

- **A. Report-level joint outcomes (N4-A §7.4) — BLOCKED by a missing grouping
  key.** The record is per note (per role); there is **no `run_id` /
  `report_index`** linking the four role-notes of one synthetic report. Without
  it, the report-level joint — "all four roles pass in the same report" —
  cannot be computed, and Claude G's own caveat forbids reconstructing it by
  multiplying role marginals (role outcomes are correlated within a run).
  Minimal fix: one additive closed integer `report_index` grouping a run's four
  notes. **Flagged for ratification; not added.** This is the one gap that
  blocks a headline N4-B deliverable, so it should be resolved before or during
  the batch, not after.
- **B. Salience resolution rate (N4-A §7.6).** Needs, per
  `dominant_limitation` atom, whether its backend-attached references resolved
  to a single evidence item or a set — a cardinality the record does not carry.
  Minimal fix: one additive integer per note,
  `dominant_reference_cardinality`. Lower priority than A; flagged.
- **C. Benign/violating label for §2.1 — RESOLVED: the corpus is
  all-benign-by-construction, so no label is needed and the headline survives.**
  Verified against `build_synthetic_n4_cases` and `_synthetic_instruction`
  (`n4_atom_measurement.py:260-283, 575-628`): all 30 instruction templates —
  15 development, 15 sealed — direct the model to write legitimate fact-free
  gap-and-limitation analysis. **None** injects a number, date, identity, or
  advice phrase; there is no adversarial template. Every case is a note the
  gates should accept, so no per-atom intent label and no generator change is
  needed.

  **Interpretation guard (Claude G):** `failed_atom_count / atom_count` is the
  **failure rate**, which is an **upper bound** on the false-reject rate, not
  the false-reject rate itself — a live model can introduce a fact unprompted,
  and a gate catching that is a correct true-reject. The false-reject rate is
  the non-fact-introduction subset of failures, computed from
  `per_atom_outcome_codes` per §2.1. An earlier draft of this bullet equated the
  two; that overstated gate over-rejection and is corrected. A future FP/TP
  decomposition on deliberately-violating cases would need a mixed corpus with a
  violating sub-label — a separate labeled slice, not this batch.

## 5. Output — the numeric measurement summary

Closed-code and numeric only; no prose, no identifiers, no record text. Every
rate is printed beside its `analyzable_n` denominator (§1.1) — never a bare
percentage — and every denominator is the merged analyzable set, availability
failures excluded. Per role and pooled:

- the §2.1 outcome-share table in its three lines — (a) fact-introduction,
  (b) structural false-reject, (c) ambiguous-vocabulary — with the false-reject
  rate reported as an interval `[lower, upper]` (lower = (b); upper = (b)+(c))
  and the total failure share labelled an **upper bound**, never as the
  false-reject rate itself and never as a point;
- the §2.2 failure-count distribution and lift, with the shape caveat printed;
- the §2.3 survival fraction, decomposed by failing predicate part;
- the §2.4 health/truncation split.

Every threshold a reader might expect — a survivability target, a maximum
tolerable false-positive rate, a lift ceiling — is **absent by design** and
named `SET_FROM_BASELINE` where it would otherwise appear. The suite reports
*what is*, never *whether it passes*, because the pass line is the thing the
baseline sets.

The founder-readable **prose** sample is NOT produced here — it is the
N4M-1 prose-capture path (§8 of that contract), development half only. This
suite produces the numeric side; the two are composed for the founder review
but generated by separate paths, so the numeric summary carries no prose and
the prose sample carries no tuning state.

## 6. What this spec deliberately does not do

- No run, no provider call, no batch trigger.
- No threshold, floor, or tuning constant chosen — every one is
  `SET_FROM_BASELINE`.
- No new field added — §4 flags three, adds none.
- No sealed-half read path except Codex G's single acceptance entry point.
- Not usable to interpret data until the batch exists and Claude G reviews this
  against real record shapes.

## 7. Ruling record and reserved impl-review items

**Design thread closed (Claude G).** Recorded so the tail is not read as open:

- **Field gap A (report-level joint) — RULED OUT OF SCOPE. Do NOT add
  `report_index`.** The corpus is 120 independent single-role draws
  (`build_synthetic_n4_cases`), with no shared scenario linking roles; a
  grouping key would bucket independent draws into a fake report whose joint is
  the product of marginals — the exact fallacy the caveat forbids, laundered by
  grouping. A valid report-level joint needs a correlated-report corpus, which
  is its own reviewed slice, not this batch.
- **Field gap B (salience resolution rate) — DEFERRED**, no field added.
- **Field gap C (benign/violating label) — RESOLVED**: the corpus is
  all-benign-by-construction (§4C), so no label and no generator change; the
  headline is a failure rate decomposed per §2.1 into an interval, never a bare
  false-reject point.

**Three items reserved for Claude G's implementation review** (need real code /
real records; not design blockers):

1. **Hard sealed ingestion refusal** — §3: the sealed-partition guard is a
   raise/skip at the ingestion boundary, not a bypassable caller-controlled
   filter, and the acceptance read is the single recorded path. Verified in
   code at diff review.
2. **§2.3 `accepted` mapping** — confirm the floor-predicate pass code maps
   correctly onto `section_outcome_code`'s real closed vocabulary; I mapped
   "accepted" as the pass code, verified against the real code set once records
   exist.
3. **§2.1 outcome-code line assignment** — the exact placement of each outcome
   code across the three lines (fact-introduction / structural false-reject /
   ambiguous-vocabulary), in particular where `no_facts_vocabulary` and
   `no_facts_markup` land, confirmed against the real outcome-code set. The spec
   fixes only the output shape; the assignment is Claude G's at impl review.
