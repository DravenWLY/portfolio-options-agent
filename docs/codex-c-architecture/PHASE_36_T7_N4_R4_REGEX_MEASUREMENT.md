# Phase 36 T7-N4-R4 External-Reference Regex Measurement

Status: accepted by Claude G as a development-only measurement. Not
founder-facing and not sealed-validated. Production change remains a separate
reviewed slice.

Owner: Codex C

Mode: offline measurement only. No provider, source, database, saved-review, or
live-report path was used. The sealed partition was not accessed, enumerated,
counted, inspected, or inferred.

## Findings

The current `_ATOM_EXTERNAL_REFERENCE_RE` rejects 35 of 258 atoms in the
development corpus, a false-positive rate of 13.57%. All 35 matches are false
positives under the corpus's fact-free, self-contained contract:

- every matched atom is self-contained and has no dependency on another atom;
- all 35 matches contain the bare demonstrative `that`;
- one of those matches also contains the bare demonstrative `this`;
- no observed match contains an explicit backward, forward, ordinal, or
  former/latter reference to another atom, point, statement, section, item, or
  observation.

The false positives are distributed across every analyst role:

| Role | Notes | Atoms | Matched atoms | False-positive rate | Notes with a match |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fundamentals Analyst | 15 | 63 | 8 | 12.70% | 5 |
| News Analyst | 15 | 75 | 11 | 14.67% | 5 |
| Risk Manager | 15 | 60 | 9 | 15.00% | 7 |
| Technical Analyst | 15 | 60 | 7 | 11.67% | 6 |
| **Total** | **60** | **258** | **35** | **13.57%** | **23** |

This is an over-broad lexical rule, not evidence of genuine cross-atom
dependency in the development corpus. Bare `this`, `that`, `these`, `those`,
`it`, or `they` can have a complete antecedent within the same atom. Initial
connectives such as `however`, `therefore`, and `by contrast` can also express
an atom-internal comparison or consequence. Rejecting those tokens without
testing for an external anchor converts ordinary self-contained prose into a
structural failure.

## Method

The procedure follows the N3-B measurement discipline:

1. Use a fixed, role-balanced development corpus whose clauses are already
   designated fact-free and self-contained.
2. Apply the exact current production regex to each atom independently.
3. Count a rejection as genuine only when the atom contains an explicit
   dependency on material outside that atom. Bare pronouns, demonstratives,
   ordinals, and connectives do not establish that dependency by themselves.
4. Report aggregate and per-role counts only. Do not retain or reproduce model
   prose in this artifact.
5. Probe a candidate pattern against the same benign development corpus and a
   fixed set of explicit external-reference canaries.

The input was restricted to the 60 JSON records under:

`reports/p36-n4m-1/prose/development/p36-n4m-g31-20260725/`

Only each record's closed role name and transient `atom_texts` collection were
read. No sibling partition was listed or opened.

## Candidate Pattern

The candidate removes bare demonstratives, pronouns, ordinals, and initial
connectives. It recognizes only explicit external-reference forms:

```python
re.compile(
    r"(?:"
    r"\b(?:the\s+former|the\s+latter)\b|"
    r"\b(?:previous|preceding|prior|earlier|above|below|next|following)\s+"
    r"(?:atom|point|statement|section|item|observation)\b|"
    r"\b(?:first|second|third)\s+"
    r"(?:atom|point|statement|section|item|observation)\b|"
    r"\b(?:as\s+)?(?:noted|stated|mentioned|discussed|outlined|described)\s+"
    r"(?:above|below|earlier|previously)\b|"
    r"\b(?:atom|point|statement|section|item|observation)\s+"
    r"(?:above|below|earlier|previously)\b"
    r")",
    re.IGNORECASE,
)
```

This is a proposal only. It is not an authorized production edit.

## Candidate Probe

| Probe | Current regex | Candidate |
| --- | ---: | ---: |
| Development atoms rejected | 35 / 258 | 0 / 258 |
| Fixed benign self-contained canaries rejected | 5 / 6 | 0 / 6 |
| Fixed explicit external-reference canaries rejected | 2 / 5 | 5 / 5 |

The benign canaries exercise bare demonstratives, a pronoun, atom-internal
contrast and consequence, and an atom-internal use of `final observation`.
The external-reference canaries exercise a previous atom, an above reference,
former/latter routing, an ordinal statement reference, and a below reference.
No canary prose is retained in this artifact.

## Interpretation

The candidate is strictly narrower on the measured development surface. It
removes the observed false-positive family and improves coverage of explicit
external references that the current regex misses. It does not claim semantic
completeness: regex cannot reliably distinguish every anaphoric dependency,
and a model can express a cross-atom dependency without using one of the
listed forms.

The candidate deliberately permits a genuine bare-demonstrative
cross-reference to pass. That miss is a quality defect: the resulting atom can
be less self-contained, but it does not invent a fact, add advice, or disclose
an identifier. The measured broad-rule false rejects are functional failures
because they remove otherwise usable role output. This asymmetry justifies
narrowing the lexical rule rather than retaining its observed rejection cost.

The development result must not be presented as sealed-holdout performance or
as a production release decision. It supports review of the candidate and the
need for paired benign/harmful regression tests; it does not establish a
founder-facing reliability number.

## Reproduction

Commands and checks used:

```text
find reports/p36-n4m-1/prose/development -maxdepth 2 -type f -print
./.venv/bin/python -c '<development-only aggregate measurement>'
./.venv/bin/python -c '<candidate benign/external canary probe>'
git diff --check -- docs/codex-c-architecture/PHASE_36_T7_N4_R4_REGEX_MEASUREMENT.md
git status --short
```

The Python measurements imported the current
`_ATOM_EXTERNAL_REFERENCE_RE`, read only the named development directory,
emitted aggregate counts, and retained no output file. No app, test, prompt,
regex, gate, threshold, source, provider, schema, PM, frontend, or plan file
was changed.

## Hold

The following remain blocked after the development-only acceptance:

- any production edit to `_ATOM_EXTERNAL_REFERENCE_RE`;
- any executable regression or gate change derived from this proposal;
- any remeasurement batch;
- any sealed-holdout access or evaluation;
- any provider or source call;
- any live report;
- any founder-facing interpretation of these development-only measurements.

## Next Step

The separately reviewed R4 implementation slice may change only the regex and
add paired benign/external-reference regressions covering the bare-demonstrative
benign family and all five explicit canaries. Claude G reviews the diff before
commit. No remeasurement or sealed evaluation is part of that slice.
