# P36-T7-N4-R3 Draft: Distinct Atom Self-Containment Outcome

Status: blackout draft only. No implementation is authorized until a Claude
architecture/privacy review clears the final contract.

## Problem

The N4 atom path currently maps `_ATOM_EXTERNAL_REFERENCE_RE` matches to
`note_clause_punctuation`. That code predates the atom self-containment rule and
does not describe what failed. N4-B must therefore classify every such result
as ambiguous because metadata cannot distinguish an external-reference match
from a punctuation failure.

## Proposed Closed Code

Add the closed code `note_external_reference` for the N4 branch in
`validate_analyst_atom` that matches `_ATOM_EXTERNAL_REFERENCE_RE`.

This is diagnostic separation only:

- The regex, match behavior, atom drop, recovery budget, and section outcome do
  not change.
- `note_clause_punctuation` remains available for the legacy clause/punctuation
  contract and historical frozen artifacts.
- The static recovery instruction remains: "Make each atom a self-contained
  statement with no reference to another atom."
- No matched atom text, regex fragment, or provider content is retained.

The code must be added to the existing closed vocabularies that carry analyst
note outcomes: `AnalystNoteFailureCode`, `_NOTE_FAILURE_CODES`, and the N4
measurement `_OUTCOME_CODES`. It adds no field and requires no migration or
backfill.

## Measurement Classification

Until R4 narrowing and adjudication are reviewed, N4-B should classify
`note_external_reference` in the existing ambiguous-pattern bucket with the
fixed display label `atom self-containment / external reference`. Moving it to
a confirmed structural-failure or false-reject category requires the reviewed
development adjudication; R3 alone does not make that determination.

Historical `note_clause_punctuation` records retain their existing ambiguous
classification. They must not be reinterpreted or rewritten.

## Required Tests For A Later Implementation

1. An N4 atom matching `_ATOM_EXTERNAL_REFERENCE_RE` returns
   `note_external_reference`, is dropped atom-locally, and retains no prose.
2. The legacy clause/punctuation path continues returning
   `note_clause_punctuation` byte-for-byte.
3. The static recovery map selects the self-containment instruction for the new
   code without echoing model text.
4. Frozen atom outcomes and role-level failure metadata accept and round-trip
   the new code; historical artifacts with the old code remain byte-stable.
5. N4 measurement exports accept the new closed code and continue classifying
   both old and new codes as ambiguous pending R4 review.
6. The regex pattern and every gate/threshold remain zero-diff.

## Hold

R3 does not authorize a regex change, prompt change, measurement rerun, sealed
holdout access, provider call, or founder-facing interpretation. The code name,
closed-vocabulary propagation, recovery wording, and measurement classification
require Claude review before implementation.
