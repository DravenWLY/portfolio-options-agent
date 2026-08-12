# Phase 36 T7 - N4 Fact-Reference Response Contract

Status: Claude G boundary review PASS after the required Section 3 corrections
and private failure-attribution addition. Approved for the dependency-ordered
implementation in Section 9. This document authorizes no provider call or live
generation.

Amendment status 2026-08-11: **Claude G contract PASS** for the structural
`fact_namespace_not_addressable` precondition, historical PM read vocabulary,
new-emission exclusion, and restored total analyst schema-attribution invariant.
Offline implementation is authorized. Shipping and live execution remain
blocked on implementation review and Claude H's rendered-label review.

Depends on:

- `PHASE_36_T7_CALC_ENVELOPE_V2_CONTRACT.md`
- `PHASE_36_T7_N4_PROMPT_FACT_REFERENCE_AMENDMENT.md`
- the reviewed Track 2 `(role_name, function)` evidence bindings

## 1. Decision

The four N4 analyst roles may return an optional list of opaque fact references
on each atom. A reference points only to one backend-offered, instance-qualified
fact in that role request. The model still writes no number, date, source,
identifier, display label, or evidence reference inside atom text. The backend
owns fact selection enforcement, resolution, labels, values, composition, and
numeric provenance.

This contract supersedes the older inline `{{sentinel}}` proposal. Opaque
references are structural atom metadata and never appear inside `text`.
Inline sentinels, reference tokens in prose, and a separate positional index
are not accepted response shapes.

The structural separation is load-bearing. An inline sentinel would place a
non-prose token inside model-authored text, forcing every text-facing validator
to tolerate it and requiring masking and unmasking around validation. Keeping
references outside `text` lets every existing text gate run on unchanged prose
and makes the no-gate-relaxation rule enforceable without a model-specific
validator branch.

An atom with no fact reference remains valid. This preserves honest limitation,
gap, connective, and verification prose when no labelled fact is offerable.
Absence of a reference does not assert that evidence is absent.

This slice applies to analyst atoms only. It does not add a fact-reference field
to Portfolio Manager synthesis and does not alter the separately scoped
backend-composed deterministic figures section.

## 2. Exact Response Shape

The response remains exactly one strict JSON object:

```json
{
  "atoms": [
    {
      "function": "<closed code>",
      "claim_type": "evidential|connective",
      "text": "<self-contained fact-free statement>"
    }
  ]
}
```

When an atom uses an offered fact, it may add this separate optional key:

```json
"fact_references": ["<offered value_ref>"]
```

Each atom has exactly the three existing base keys:

- `function`
- `claim_type`
- `text`

It may additionally have exactly one optional key:

- `fact_references`

When present, `fact_references` is a non-empty JSON array of non-empty strings.
When the atom uses no offered fact, the key is omitted. Null, an empty array, a
scalar, a nested object, non-string members, unknown atom keys, and duplicate
members are invalid. Existing closed function and claim-type validation remains
unchanged.

An unknown atom key is an atom-shape failure and returns the existing closed
code `note_field_empty`. It is not `note_fact_contract`: no submitted fact
reference necessarily participated, so attributing a fact-contract cause would
fabricate an audit claim.

The same `value_ref` may appear on different atoms because N4 redundancy may
produce two independently validated statements grounded in the same fact.
Duplicates within one atom are forbidden. Backend deduplication remains
responsible for preventing repeated reader-visible figure rows or repeated
sentences after redundant atoms survive.

## 3. Exact Static Prompt Wording

`P36_N4_ATOM_SHAPE` is replaced by this content, following the existing source
wrapping convention without changing the sentence content:

```text
Return exactly one strict JSON object and nothing else:
{"atoms":[{"function":"<closed code>","claim_type":"evidential|connective","text":"<self-contained fact-free statement>"}]}
Optional atom key when an offered fact supports the atom:
"fact_references":["<offered value_ref>"]
Each atom has exactly the three base keys function, claim_type, and text, and
may also have the optional fact_references key. Omit fact_references when the
atom uses no offered fact. When present, fact_references must be a non-empty
list containing only distinct value_ref strings offered in this request and
authorized for that atom's function. Do not list the same reference twice
within one atom. The same reference may support more than one atom. Do not
invent, alter, or copy a reference into text. Return no observations, no
why-it-matters field, no verification field, no citations, no model-authored
labels, no values, no dates, no markdown, and no identifiers except opaque
value_ref strings inside fact_references.
```

`P36_N4_ANALYST_CORE` is replaced by this content:

```text
Write only fact-free, self-contained statements for the atom text. The backend
owns every fact, source, date, value, display label, reference, heading, and
table row. A fact_references entry points to a backend-owned fact that supports
that atom; it does not authorize copying the reference, display label, value,
date, source, or identifier into text. Use only value_ref strings offered in
this request and only for the atom function they are offered to support. Omit
fact_references when no offered fact is needed. Do not name an issuer, symbol,
source, filing, calculation, or evidence label. Do not give advice, a forecast,
a rating, an action cue, a target, a horizon, or a sizing statement. A
connective atom is still a claim and receives the same restrictions.
```

The role blocks retain their reviewed function vocabulary, redundancy
requirements, and distinctness sentence. The prompt-version constant must bump,
and fixture differences must be classified individually as prompt-text-driven
or behavioral. Bulk expectation updates are prohibited.

## 4. Offered Reference Envelope

For v2 calculation results, the model-facing dynamic envelope may offer a fact
only through this exact row shape:

```json
{
  "value_ref": "C1I1F1",
  "display_label": "Fifty-day moving average",
  "value": "58.06"
}
```

The offered set for one role request is exactly the set of `value_ref` strings
in rows that survive all of these backend-owned checks:

1. the result is a valid v2 calculation envelope;
2. the slot belongs to the reviewed calculation vocabulary;
3. one opaque model-facing reference was allocated through the single complete
   role-request registry;
4. the fact is allowed by the static `(role_name, function)` binding;
5. the fact is actually available in this frozen request; and
6. the row carries a non-empty backend-owned `display_label` and a validated
   value.

`display_label` is optional on the internal fact-label projection. Absence is a
fail-closed offerability signal: the complete row is omitted from the
model-facing offered set. The backend never offers an unlabelled reference,
substitutes a placeholder label, humanizes an internal fact key, or asks the
model to guess a description.

Every offered multi-instance fact uses the reviewed instance-qualified display
label. A `#1` or `#2` suffix is a distinctness marker only and carries no
chronological, ranked, preferred, or severity meaning. Descriptor and ordinal
wording is backend-owned and never derived from model output.

The model-facing row exposes no fact key, tool name, `slot_id`, `carrier_ref`,
`calculation_slot_ref`, invocation argument, provider identifier, or account
data. The opaque reference grammar and allocation remain governed by the v2
calculation-envelope contract.

## 5. Parse, Authorization, And Resolution

The parser recognizes only the optional `fact_references` atom key in addition
to the three existing keys. It retains references as immutable atom metadata;
they never enter model-authored text diagnostics.

For every referenced atom, the backend validates in this order:

1. **Shape:** every entry matches the ratified opaque reference grammar.
2. **Atom-local uniqueness:** no reference appears twice in the atom list.
3. **Offer:** every reference exists in the exact offered registry used to
   construct this role request.
4. **Authorization:** the resolved fact belongs to the reviewed static binding
   for this atom's `(role_name, function)`.
5. **Same-role ownership:** resolution cannot reach another role's result.
6. **Cardinality:** reverse resolution returns exactly one internal fact
   instance.
7. **Availability:** the resolved labelled value remains present in the frozen
   role results used to build the request.

The same in-memory registry constructs the offered envelope and resolves the
response. Resolution never falls back to first row, fact key, tool name,
position, a v1 result, current source state, or a newly executed calculation.

The resolution helper may accept the exact offered registry as an optional
parameter so the dispatch path can pass the same in-memory object that built the
request. A caller that omits it may rebuild the registry only from the same
immutable frozen role-result tuple and reviewed allocator. Tests must prove the
rebuilt registry is byte-equivalent to the dispatch registry under reordered
tool results and value rows. Rebuild is a deterministic compatibility seam, not
permission to execute a tool or consult current state.

## 6. Backend Composition And Totality

The model-authored `text` is validated by the existing no-facts and advice
checks without reference substitution or masking because references are outside
the text field. For each retained atom, the composer receives its resolved
backend fact instances and may insert only their frozen `display_label` and
validated value through the reviewed deterministic figure-rendering path.

Every accepted reference must contribute exactly one reader-visible row for
each distinct `(function display label, frozen value)` pair in the retained
note. Consumption is not counted per atom-reference occurrence: N4 redundancy
may ground multiple retained atoms in one fact, and backend deduplication must
still render that pair once. Zero rows or more than one row for a distinct pair,
a missing label/value at composition, an opaque reference in rendered markdown,
or a model-authored label/value in `text` is an unsubstituted fact-contract
failure. No reference token or internal identity may reach frozen section
markdown, report projections, diagnostics, warnings, logs, or error bodies.

The unchanged numeric-consistency gate independently checks every composed
figure against the frozen allowed-number set. Existing advice, privacy,
identifier, output-safety, section-structure, and word-window gates remain
unchanged. This contract authorizes no gate relaxation or model-specific branch.

## 7. Fail-Closed Outcome

Any malformed, unknown, unauthorized, duplicate-within-atom,
multiply-resolved, unavailable-after-offer, or unsubstituted reference causes
the analyst note to fail closed with the existing closed code:

`note_fact_contract`

There is no provider re-ask for this failure and no fallback to ungrounded model
text. Rejected prose and reference values are not frozen or rendered. The
reader receives only the existing neutral unavailable treatment. The reader
must not receive text saying evidence was absent, because the evidence may
exist and the reference contract may have failed instead.

The failure code may appear only in the existing private frozen audit boundary
that already recognizes it. It is not reader copy, a prompt echo, a raw
diagnostic, or a retry signal.

### 7.1 Pre-Dispatch Namespace Precondition

A v1 or otherwise non-slot-addressable calculation envelope fails before any
offered set or provider request exists with the separate closed code:

`fact_namespace_not_addressable`

This is not a fact-contract failure. No reference was offered or submitted and
no response-path rule was violated. The code means only that the calculation
envelope version has no eligible slot-addressable namespace for this path. The
precondition is structural: it checks only calculation-envelope addressability
and never fires for provider, source, data, timeout, quota, or other transient
conditions. It carries no
`fact_contract_failure_counts`, causes zero provider calls, exposes no fact
references, and must not produce evidence-absence prose.

The code is recognized at both frozen role boundaries that currently carry the
precondition outcome: `AnalystNoteFailureCode` and `P36PmGateFailureCode`. It is
private audit vocabulary and is excluded from reader-safe projections, prompts,
warnings, logs, and error bodies. `unavailable_after_offer` is prohibited on
this path because there was no offer.

`note_fact_contract` remains in the frozen-read `P36PmGateFailureCode`
vocabulary for historical compatibility but is not emittable by new PM runs.
Commit `21648d9` added a synthetic saved-artifact JSON round-trip carrying that
value, so deleting it would invalidate a previously accepted frozen shape.
New runtime emission uses a separate closed emittable vocabulary or an
equivalent typed construction boundary that excludes `note_fact_contract` and
includes `fact_namespace_not_addressable`. The PM precondition must return the
new code, and regressions must prove no new PM run freezes the historical value.
A future PM fact-reference response contract requires its own cause carrier and
review before new emission of `note_fact_contract` can be authorized.

Readable-but-not-emittable is pinned in both directions:

1. `backend/tests/unit/test_report_agent_schemas.py:1062-1079` remains the
   named **historical PM readback pin**. The test names/comments must identify
   that purpose so it is not removed as redundant schema coverage.
2. A runtime-boundary test must attempt the PM construction path with the
   historical code and prove new emission rejects it. Testing only the normal
   precondition return value is insufficient; the closed construction boundary
   itself must reject `note_fact_contract` if any future caller supplies it.

### 7.2 Private Frozen Failure Attribution

Every `note_fact_contract` failure is counted per analyst role and per closed
cause in the private frozen tool-run artifact. The additive carrier belongs on
the corresponding `SavedToolMediatedRoleFindingSetRead`, not on
`SavedAgentTeamRoleSummaryRead`, report projections, progress reads, or error
bodies:

```text
fact_contract_failure_counts: tuple[
  {cause: <closed cause>, count: integer >= 1}
]
```

The closed cause vocabulary is exactly:

- `malformed`
- `unknown`
- `unauthorized`
- `duplicate_within_atom`
- `multiply_resolved`
- `unavailable_after_offer`
- `unsubstituted`

Only nonzero entries are frozen, each cause appears at most once for one role,
and historical artifacts default the tuple to empty. A role frozen with
`analyst_note_failure_code="note_fact_contract"` must carry at least one count;
a role with another failure code carries none. Counts are gathered without
freezing rejected prose, submitted references, labels, values, registry
contents, or internal identities. The counts and causes remain private audit
metadata and are excluded from every reader-safe API/report projection, prompt,
warning, log, and error body.

This implication is enforced by the
`SavedToolMediatedRoleFindingSetRead` schema validator, not only by the response
construction helper. The invariant is biconditional and total:

- `analyst_note_failure_code == "note_fact_contract"` requires at least one
  attributed nonzero cause; and
- every other analyst code, including `fact_namespace_not_addressable`, requires an empty
  fact-contract count tuple.

The interim construction-site-only pin is retired. Any direct constructor,
auditor rebuild, deserialization, API-internal projection, or future caller that
violates either direction fails schema validation.

## 8. Required Verification

Tests must prove:

1. an atom with no `fact_references` remains byte-compatible with the existing
   three-key parser result;
2. one and multiple distinct offered references parse as immutable atom
   metadata;
3. null, empty, scalar, nested, non-string, unknown-key, and duplicate-within-
   atom forms fail closed;
4. an unknown or malformed opaque reference returns `note_fact_contract`;
5. a reference offered to the role but not authorized for the atom function
   returns `note_fact_contract`;
6. a cross-role reference cannot resolve;
7. zero-match and multi-match reverse resolution return
   `note_fact_contract`;
8. a row with no `display_label` is absent from the offered envelope rather
   than offered unlabelled;
9. every declared offerable fact key has a reviewed base display label;
10. all 13 multi-instance fact keys receive instance-qualified labels, including
    same-descriptor rows with distinctness-only ordinals;
11. ordinal ordering is not interpreted as chronological or ranked;
12. the model-facing envelope contains exactly `value_ref`, `display_label`,
    and `value` for each offered row and none of the prohibited internal fields;
13. the same registry builds the offer and resolves the response under reordered
    tool results and value rows;
14. each distinct `(function display label, frozen value)` pair is rendered
    exactly once in deterministic composition, including when redundant atoms
    reuse one reference;
15. missing, repeated, or residual substitution returns `note_fact_contract`
    and renders no evidence-absence prose;
16. no opaque reference or internal identity appears in frozen markdown,
    reader/API projections, diagnostics, warnings, logs, or error bodies;
17. the model-authored text remains digit-free and label-free while composed
    figures pass the unchanged numeric-consistency gate;
18. fault-injected foreign numbers still fail the unchanged numeric-consistency
    gate;
19. N4 Stage 1 and Stage 2 redundancy behavior remains unchanged;
20. repeated use of one fact across redundant atoms does not create duplicate
    reader-visible figure rows;
21. all four analyst role prompts carry the same response contract and bump to
    the same reviewed prompt version;
22. prompt fixture changes are individually classified;
23. v1 calculation results fail before provider request construction with zero
    provider calls and no offered references under
    `fact_namespace_not_addressable`, with no fact-contract cause count, for both
    analyst and PM preconditions;
24. each fact-contract failure increments the correct closed cause for the
    correct analyst role without freezing rejected text or references;
25. multiple failures of one cause aggregate to one nonzero entry, while
    different causes remain distinct;
26. `note_fact_contract` cannot freeze without at least one attributed cause,
    and other failure codes cannot carry fact-contract counts;
27. historical artifacts with no count field remain byte-stable and read as an
    empty tuple; and
28. causes and counts appear in no reader-safe summary, report/API projection,
    prompt, warning, log, or error body;
29. unknown atom keys return `note_field_empty`, not a fact-contract code or
    cause;
30. an omitted offered-registry parameter rebuilds a byte-equivalent registry
    from the same frozen results and resolves identically under reordered input;
31. consumption is exactly once per distinct `(function display label, frozen
    value)` pair, while repeated use across redundant atoms remains valid; and
32. every schema-valid `note_fact_contract` instance carries at least one
    attributed nonzero cause and every other failure code carries none; and
33. historical PM artifacts carrying `note_fact_contract` remain readable,
    while the new PM emission boundary rejects that value and emits only
    `fact_namespace_not_addressable` for this precondition; and
34. the historical readback test is explicitly labelled as the compatibility
    pin, while a separate direct runtime-construction test proves the historical
    PM code is not emittable by any new caller.

## 9. Ownership And Sequence

1. Codex B owns this response and composition boundary.
2. Claude G reviews offerability, authorization, failure, non-disclosure, and
   the whole-note fail-closed rule.
3. Claude H reviews the three new base labels and all multi-instance label
   wording before live acceptance. That review does not block structural
   implementation, and this contract authorizes no paid calibration.
4. Claude E implements prompt/version changes, label forwarding, parsing,
   resolution, deterministic composition, and Lane B activation as one reviewed
   agent-orchestration slice.
5. Codex B reviews the implementation boundary; Claude G reviews the resulting
   privacy/safety surface.
6. Only after offline suites are green may the separately authorized smallest-
   scope live Gemini acceptance run occur. The sealed holdout remains forbidden.

Model selection remains parked at contract checkpoint `8f1242c`. No frontend
picker, Anthropic provider, model registry, threshold change, prompt variant,
sealed-holdout access, or live call is authorized here.
