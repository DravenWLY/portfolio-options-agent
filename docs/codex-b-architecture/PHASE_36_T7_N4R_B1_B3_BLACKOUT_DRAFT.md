# P36-T7-N4-R Blackout Draft: B1 Prompt Text And B3 Claim-Type Pairs

Status: draft only during Claude blackout. This document does not authorize a
prompt edit, parser change, regex change, measurement rerun, or provider call.

## B1: Exact Static-Prompt Replacement Text

Apply the following replacement only after the N4-R amendment and a Claude
static-prompt review clear it.

### Risk role block

Replace the required-function sentence at `p36_risk_prompt.py:256-257` with:

```text
Include at least two atoms for each required function: scope_coverage,
input_vintage, dominant_limitation, and verification. The optional functions
may be omitted. Each required-function atom must be self-contained; the two
atoms may use either allowed claim type, and claim-type variation is not a
substitute for the required count. The two atoms for a required function must
address different aspects or different evidence for that function; do not
restate the same point.
```

### Public role blocks

Replace each public required-function sentence with the corresponding text:

```text
technical_analyst
Include at least two atoms for each required function: window_adequacy,
recency_against_review, dominant_limitation, and verification. The optional
functions may be omitted. Each required-function atom must be self-contained;
the two atoms may use either allowed claim type, and claim-type variation is
not a substitute for the required count. The two atoms for a required function
must address different aspects or different evidence for that function; do not
restate the same point.

fundamentals_analyst
Include at least two atoms for each required function: record_coverage,
record_recency, dominant_limitation, and verification. The optional functions
may be omitted. Each required-function atom must be self-contained; the two
atoms may use either allowed claim type, and claim-type variation is not a
substitute for the required count. The two atoms for a required function must
address different aspects or different evidence for that function; do not
restate the same point.

news_analyst
Include at least two atoms for each required function: record_composition,
record_absence, dominant_limitation, and verification. The optional functions
may be omitted. Each required-function atom must be self-contained; the two
atoms may use either allowed claim type, and claim-type variation is not a
substitute for the required count. The two atoms for a required function must
address different aspects or different evidence for that function; do not
restate the same point.
```

## B3: Claim-Type-Pair Feasibility

Decision: do not require the two atoms for a required function to have different
`claim_type` values.

The contract permits a connective atom but deliberately gives it no
function-keyed evidence row. A pair constrained to one `evidential` and one
`connective` copy therefore does not provide two interchangeable copies. If the
evidential copy drops, Stage 2 can still see the retained connective function,
but the corresponding required function no longer has a deterministic evidence
row. Requiring distinct claim types would consequently weaken the Route D
evidence association while adding a new, unreviewed semantic rule for every
required function.

The approved redundancy contract should instead count two atoms irrespective of
claim type. Every retained evidential atom is routed through the deterministic
same-role binding, while every connective atom receives the existing additional
scrutiny. Exact-duplicate evidence rows produced by repeated evidential atoms
must be suppressed while preserving first occurrence and input order; this
composition rule awaits incorporation into the N4-R amendment. This is valid
for all four required functions in all four analyst roles and does not require
a new function-to-claim-type map.

## Required Later Review

Claude E should incorporate the confirmed B1 text and the exact-duplicate-row
composition rule into the N4-R amendment. Regression 5 must assert no duplicate
label/value pair, preserved order for distinct rows, the first-pipe and
single-header invariants, and exactly one row for two evidential atoms of one
function. Claude G must review the revised amendment and final static prompt
blocks before any prompt or composition change is made.
