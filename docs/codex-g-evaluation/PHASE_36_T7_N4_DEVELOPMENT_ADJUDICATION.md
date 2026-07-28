# P36-T7-N4 Development Adjudication

Status: accepted by Claude G as an internal development-only adjudication. Not
founder-facing and not sealed-validated. Claude G reviewed the methodology and
cross-document consistency but did not inspect or independently verify the
individual prose adjudications. The sealed holdout was not accessed.

Owner: Codex G

Date: 2026-07-27

## Findings

### F-1. Recorded structure failures are lower-word-window failures

The existing development tally records
`structure_contract_blocked` for 7 of 15 Risk cases and 5 of 15 Technical
cases, with zero such cases for Fundamentals and News.

The available development-only evidence identifies the failing branch as the
lower word bound:

- Every locally persisted blocked metric row has
  `composed_words_post_drop < window_low`.
- No persisted blocked row exceeds `window_high`.
- Rechecking the development composed sections against the unchanged
  structure predicates found no missing, duplicated, or misordered heading;
  no title mismatch; no table-header count or placement error; no first-table
  or terminal-row error; and no upper-word-window error.
- The relevant unchanged bounds are 125-450 prose words for Risk and 125-400
  for Technical. Heading and table lines are excluded from that prose count.

The diagnosis is therefore:

| Role | Existing development blocked tally | Lower bound | Lower-word failures | Upper-word failures | Heading/table/order or other structure failures |
| --- | ---: | ---: | ---: | ---: | ---: |
| Risk | 7/15 | 125 | 7 | 0 | 0 |
| Technical | 5/15 | 125 | 5 | 0 | 0 |
| Fundamentals | 0/15 | 90 | 0 | 0 | 0 |
| News | 0/15 | 90 | 0 | 0 | 0 |

This is a diagnosis only. It does not establish that a word-bound change is
appropriate, and it does not authorize one.

#### Retention limitation

The full metric-side development population that produced the existing
7-of-15 and 5-of-15 tally is not present as one complete local development
metrics file. The retained local metric fragment independently reproduces
five blocked rows (three Risk and two Technical), all five below their lower
bound and none failing another structure condition. The complete set of 60
development prose captures supplies a separate structural cross-check, but it
is not used to recompute the post-drop metric tally because prose capture and
metric retention are different surfaces.

Accordingly, the failure-cause classification is reproducible from the
retained development files, while the exact 7/15 and 5/15 population counts
remain the previously recorded internal development tally. A future
development-only measurement must persist its complete metadata partition if
independent row-for-row reconstruction is required. This is a retention
finding, not permission to remeasure.

The accepted root-cause framing therefore has two problems, not three:

1. atom under-yield relative to the composed-length target, which manifests as
   lower-word-window failures; and
2. the over-broad external-reference regex.

`structure_contract_blocked` is the observable code for the first cause, not a
separate third root problem.

### F-2. Every development `note_clause_punctuation` firing is an over-broad match

The development prose capture contains 60 synthetic notes, balanced at 15 per
role, with 258 atoms in total. Applying the current
`_ATOM_EXTERNAL_REFERENCE_RE` to every development atom produced 35 firings.
Each firing was adjudicated from the atom itself without consulting another
partition.

| Role | Development atoms | Firings | Genuine external or cross-atom reference | Over-broad regex match |
| --- | ---: | ---: | ---: | ---: |
| Risk | 60 | 9 | 0 | 9 |
| Technical | 60 | 7 | 0 | 7 |
| Fundamentals | 63 | 8 | 0 | 8 |
| News | 75 | 11 | 0 | 11 |
| **Total** | **258** | **35** | **0** | **35** |

The matched-token tally was:

- relative/demonstrative `that`: 34;
- determiner `this`: 1;
- initial sequence connector or explicit cross-atom locator: 0.

For all 35 cases, the matched word participated in a self-contained clause or
an atom-internal noun phrase. None depended on a previous or subsequent atom,
an absent antecedent, an ordinal sequence, or an external section. No raw
model prose is retained in this document.

### F-3. Development-only ambiguity interval

Before adjudication, the 35 ambiguous firings supported only an interval from
0/258 to 35/258, conventionally rounded to `[0%, 14%]`, because the closed
outcome code did not distinguish genuine external references from benign
matches.

Development adjudication assigns:

- genuine external-reference rate: `0/258 = 0.0%`;
- over-broad-match rate: `35/258 = 13.6%`.

This converts the development-only ambiguity interval into an observed
development adjudication rate for this corpus. It is internal evaluation
evidence only. It is not a sealed-holdout result, a production estimate, a
founder-facing number, or authority to modify the regex.

## Method

1. Restricted all file selection to
   `reports/p36-n4m-1/prose/development/p36-n4m-g31-20260725/` and the explicitly
   named development metrics file. No sealed directory or file was listed,
   opened, counted, or inferred.
2. Confirmed the development prose population contained 60 files, 15 per role.
3. Ran the current Risk or public section validator using the existing
   synthetic role-local `ToolResult` fixtures.
4. Decomposed the unchanged structure predicates into title, heading
   presence/order, table-header count/placement, first/terminal table-row,
   lower-word, and upper-word checks. Prose words were counted exactly as the
   validators count them: lines beginning with `#` or `|` were excluded.
5. Applied the current `_ATOM_EXTERNAL_REFERENCE_RE` to all 258 development
   atom texts.
6. Adjudicated every firing as genuine only when its antecedent or sequencing
   depended on another atom or an external section. Atom-internal relative
   clauses and noun phrases were classified as over-broad matches.
7. Retained only aggregate counts and methodology in this document. Raw prose,
   prompts, responses, labels, references, and payloads were not copied.

## Code Anchors

- `backend/app/services/agent_team/auditing/analyst_note.py:325-372`:
  atom validation and the current mapping of an external-reference regex hit
  to `note_clause_punctuation`.
- `backend/app/services/agent_team/auditing/analyst_note.py:471-475`:
  `_ATOM_EXTERNAL_REFERENCE_RE`.
- `backend/app/services/agent_team/auditing/v3_value_gates.py:798-844`:
  unchanged Risk and public structure predicates and word windows.
- `backend/app/services/agent_team/measurement/n4_atom_measurement.py:702-747`:
  development metric fields, post-drop composition, and unchanged-validator
  section outcome.
- `backend/app/services/agent_team/measurement/n4_measurement_suite.py:169-218`:
  development-only aggregation and ambiguity-bound construction.

## Holds

This artifact proposes and implements no production change. The following
remain explicitly held:

- any regex modification, including narrowing
  `_ATOM_EXTERNAL_REFERENCE_RE`;
- any gate, threshold, word-window, validator, or outcome-code change;
- any prompt or composition change;
- access to, enumeration of, inference from, or evaluation of the sealed
  holdout;
- any provider or source call;
- any measurement or remeasurement batch;
- any live report generation;
- any founder-facing use or interpretation of these development-only counts.

## Verification

- Development prose files inspected: 60.
- Role balance: 15 per role.
- Development atoms adjudicated: 258.
- `note_clause_punctuation` firings adjudicated: 35 of 35.
- Provider calls: 0.
- Source calls: 0.
- Database access: 0.
- Live reports: 0.
- Sealed holdout access: 0.

## Next Step

The next authorized production slice is the separately reviewed R4 regex
narrowing with paired regressions. All other production, remeasurement, and
sealed-holdout work remains stopped.
