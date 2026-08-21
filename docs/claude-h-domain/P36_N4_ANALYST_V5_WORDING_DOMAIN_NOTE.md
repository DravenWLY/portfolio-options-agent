# Analyst v5: fetch-first wording, and what the model is actually told

Status: wording accepted by Claude G 2026-08-20 (P36-N4-ANALYST-V5-WORDING-F1).
Integration is Claude E's and is not done. **Section 7 records a correction to
this author's own earlier slice: the prompt change committed at `028228e` edits a
constant with no production consumer and never reached the model.**

Owner: Claude H (portfolio and trading domain)

Reviewer: Claude G (architecture). Sections 2, 3 and 6 are written for Claude E.

Scope: analyst v5 wording only. PM stays on `p36-pm-synthesis-v1`. No runner
edit, no wiring, no version bump, no fixture regeneration.

## 1. Where the live analyst prompt comes from

Establish this first, because two constants in `p36_public_prompts.py` look like
the prompt and are not.

`render_p36_public_system_prompt` (`:285-300`) assembles exactly four pieces:

```
P36_CORE_A
P36_N4_PUBLIC_ROLE_BLOCKS[role_name]     <- the short atom-JSON block
P36_N4_ATOM_SHAPE                        <- shared response contract
P36_N4_ANALYST_CORE                      <- shared restrictions
```

`P36_PUBLIC_SYSTEM_PROMPTS` is built from that function. The rendered
fundamentals prompt is 2,981 characters and contains **no** section headings, no
evidence-table header, no worked example, and no absence-line instruction.

Two constants in the same file are **not** in that assembly and have no
production consumer:

| Constant | Consumers |
| --- | --- |
| `P36_PUBLIC_ROLE_BLOCKS` (`:22`) | one test only (`test_p36_calculation_foundation.py:5025-5027`) |
| `P36_PUBLIC_ROLE_SHAPES` (`:223`) | none anywhere |

Both are K2-era text. They carry the headings contract, the closing-table
contract, the worked examples and the absence-line instruction. None of it
reaches a model.

## 2. The three wording pieces (accepted verbatim)

All three land in the live assembly.

**New constant, placed before `P36_N4_ATOM_SHAPE` in every analyst assembly:**

```
P36_N4_FETCH_SHAPE = """This run has two response shapes, and one rule chooses
between them: until this run has supplied you facts, return the request shape;
once it has supplied you facts, return the atom shape.

The request shape is exactly one strict JSON object and nothing else:
{"tool_requests":[{"tool_id":"<supplied id>","args":{}}]}
Include one entry for each calculation you want. Use only the calculation ids
listed for you in this request, written exactly as they appear there, and leave
args as an empty object. A request turn carries the request object and nothing
else: no atoms, no text, no prose, no explanation of what you are asking for or
why.

The listed ids are the whole of what you may ask for. Do not request an id that
is not listed, do not refer to one, and do not remark on which calculations are
listed, absent, or possible. Which calculations are offered is the backend's to
decide and is not a subject for your section."""
```

**Amendment to `P36_N4_ATOM_SHAPE`, first line only.** Everything after it stays
byte-identical, including the whole `fact_references` paragraph.

```
- Return exactly one strict JSON object and nothing else:
+ On a turn where this run has supplied you facts, return exactly one strict
+ JSON object and nothing else:
```

**Addition to `P36_N4_ANALYST_CORE`, appended after the existing advice sentence:**

```
Write an atom only where an offered fact or the section's own reasoning carries
it. Where evidence is absent, do not write your own account of what this run did
or did not do: no remark on a calculation, a tool, a lane, a request, an
availability state, or a system step. Naming an absence is a fact the backend
supplies; where it has offered you one, reference it as you would any other
offered fact and let it stand. Do not add an atom to fill a gap, and do not write
in a way that implies the section covers more than it does. A shorter section
that stops where the evidence stops is the correct result.
```

**Per-turn user message** on a fetch-required turn, replacing the
`response_contract` string at `tool_mediated_runner.py:1846` (public) and `:1517`
(risk). The existing either/or string stays for turns that are not
fetch-required.

```
Return JSON object {'tool_requests': [{'tool_id': <listed calculation id>,
'args': {}}]} and nothing else. Tool arguments are supplied by the backend;
always send an empty args object.
```

## 3. Why the absence paragraph is worded the way it is

**Do not rewrite this paragraph as "do not describe an absent lane." It would
undo the work it exists to protect.**

Two different things look alike here:

- **Model-authored narration of system state.** "Missing quantitative
  calculations reduce the scope of record evaluation." This is what the ban is
  for.
- **A backend-supplied absence fact.** "public fundamentals snapshot was not
  reviewed for this report" — computed by `_dominant_freshness_statement`
  (`tools/calculations.py:1329`), frozen, and referenced by the model through
  `fact_references`. This must survive.

The ban is on the model writing its own account of what the run did. It is not on
referencing an absence the backend has already established as a fact. A ban that
did not draw that line would forbid the single most useful sentence a dark-lane
fundamentals section can carry — see
[the WITHOUT-variant note](P36_FUNDAMENTALS_WITHOUT_VARIANT_DOMAIN_NOTE.md) §5.

## 4. The final-turn escape stays out of the prompt

The rule keys on **whether facts have been supplied**, never on which turn it is.

The bounded escape already exists backend-side: `p36_requires_calculation_turn`
(`tool_mediated_runner.py:1458`) returns `False` when
`iteration >= max_provider_calls`, so the loop simply stops requiring the fetch
form on a final turn and accepts the note. The model never sees it.

Teaching the model "fetch first unless it is the last turn" would do two bad
things at once: hand it a lever to skip fetching, and make it reason about turn
counts — which is itself the system-state narration §3 bans.

## 5. Closed vocabulary versus required subset (Claude G ruling, 2026-08-20)

**The closed function vocabulary may not leave the static prompt. The required
subset may.**

The vocabulary is response-contract *shape*: `function` is an atom field and its
allowed values define what the model may emit. Per-iteration content may vary
within a version; contract shape may not. Moving the vocabulary per-turn would
let two artifacts at the same version record different emittable vocabularies
with nothing to distinguish them.

The required subset is genuinely run-derived and is already frozen in
`SavedN4RoleEvidenceBasisRead.required_functions`, so a reviewer reading an
artifact can see which subset applied. Provenance sits in the carrier rather than
the prompt version — which is what the carrier is for.

The two are already separate sentences in every role block, so nothing has to be
restructured:

```
"Use these closed function codes: record_coverage, record_recency,
 dominant_limitation, verification, profile_statement_relation."   <- STAYS STATIC
"Include at least two atoms for each required function: record_coverage,
 record_recency, dominant_limitation, and verification."           <- LIST BECOMES RUN-SUPPLIED
```

Keep the sentence stem `Include at least two atoms for each required function:`
and vary only what follows the colon.

## 6. Role findings

**Fundamentals.** Resolve the new basis against dormancy: `record_coverage`,
`record_recency` and `verification` all anchor on `calc_period_change`, and
`profile_statement_relation` on `calc_financial_ratios`, all in
`P36_N4_DORMANT_CALCULATION_TOOLS`. `build_n4_role_evidence_basis` skips them.
Eligible reduces to `(dominant_limitation,)` and required to the same. The static
role block demands two atoms each for three functions the basis will not accept.

This is the fundamentals section becoming short and honest **by construction**.
The WITHOUT-variant note concluded that outcome needed a binding change; the
basis reaches it instead by refusing to declare a function required when its
anchor cannot resolve. That is the better answer, and it retires the variant-
binding proposal in that note's §9.

**News.** Same defect, smaller: `record_absence` anchors on
`calc_macro_series_change`, dormant, so news drops from four required functions
to three against a role block that hardcodes four.

**Technical.** No drop. All four required anchors resolve to live calculations —
which is exactly why a static list survives review here and fails on the other
two roles.

**Risk — LATENT DEFECT, OWNER: Claude E.** The risk loop passes
`tuple(P36_RISK_CALC_TOOL_IDS)` at `tool_mediated_runner.py:1509` with no
fetchable filter, and there is no risk-side equivalent of
`p36_authorized_fetchable_calculation_ids`. Harmless while C1-C5 and C15 are all
live. **It becomes a role-silencing bug the first time one of them goes dormant**,
because the fetch-first rule will require a fetch, the only advertised ids will
resolve to unavailable envelopes, and the role will spend its turns on a
calculation that cannot answer. Recorded here with a name on it so it is not
rediscovered.

## 7. Correction: the WITHOUT-variant prompt fix never reached the model

`028228e` edited `P36_PUBLIC_ROLE_BLOCKS["fundamentals_analyst"]`. Per §1 that
constant has no production consumer. The rendered live prompt contains neither
the corrected worked example nor the WITHOUT paragraph. **The founder's symptom
was not fixed by that commit.**

Three consequences, and the second is the one that matters most:

**The diagnosis in the WITHOUT-variant note needs amending.** Its cause (c) said
"the prompt taught it that framing," citing a worked example that named the
calculation. That example is in dead text. There is no worked example in the live
prompt. Causes (a) — three of four required functions bound to dormant
calculations — and (b) — the redundancy floor counting fact-free atoms — stand
unchanged and are now the *whole* explanation.

**The live prompt already forbade what the model did.** `P36_N4_ANALYST_CORE`
says "Do not name an issuer, symbol, source, filing, **calculation**, or evidence
label" — verified present in all four rendered prompts — and the model wrote
"Missing quantitative calculations reduce the scope of record evaluation" anyway.
That is a compliance failure against an existing instruction, not a missing
instruction.

**This is the argument for why the guarantee cannot live in the prompt.** An
instruction the model has already been observed to break is not a control. It
raises the expected value of the basis, which refuses a function whose anchor
cannot resolve regardless of what the model attempts, and lowers the expected
value of any further wording — including §2's. Ship §2 as reinforcement, and do
not count it as the fix.

**This is the third time this slice that an unwired constant has been mistaken
for a live one** — `deterministic_standalone.py` twice (two reviewers), and now
`P36_PUBLIC_ROLE_BLOCKS`. The pattern is a file or constant whose name matches
what you are looking for. The cheap defence is to render the artifact and assert
on the rendered output, not to read the constant that looks right.

## 8. The dead constants

**Done, 2026-08-20.** `P36_PUBLIC_ROLE_BLOCKS` and `P36_PUBLIC_ROLE_SHAPES` are
deleted. `test_p36_k2b_analyst_prompt_constants_match_the_reviewed_k2a_r2_document`
is re-pointed from those constants to the rendered `P36_PUBLIC_SYSTEM_PROMPTS`
and `P36_RISK_SYSTEM_PROMPT`.

### 8.1 The re-pointed test fails, and the failure is the finding

All four reviewed K2A-R2 blocks are absent from the rendered prompts — not one
line survives, risk included. They are **not merely absent; they are
contradicted.** Each block instructs the model to attribute in the way N4
forbids:

| Reviewed K2A-R2 block requires | Every live prompt says |
| --- | --- |
| technical: "name the calculation in that sentence" | "Do not name an issuer, symbol, source, filing, calculation, or evidence label" |
| risk: "sentences that name the calculation or saved source they come from" | same prohibition |
| news: 'Refer to filings as "the 8-K filing" or "form type 10-Q"' | same prohibition, filings included |
| fundamentals: "Every figure you write must be one the … calculations returned … restated at the same or fewer decimal places" | the model writes no figures at all; atom text is fact-free and the backend owns every value |

**Domain answer to the question this raises: the reviewed text should not be made
live.** It is K2-era guidance for a model that wrote section prose carrying its
own figures. N4 moved figure-carrying, attribution and labelling to the backend.
Restoring that wording would re-authorize the model to name calculations and
filings in its text, reversing the N4 boundary. The design document
`PHASE_36_T7_ANALYST_GATE_SURVIVAL_TUNING_DESIGN.md` needs amending to record
that its §3.3/§3.4 wording was superseded by N4 — the prompt does not.

Recorded as `xfail(strict=True)` with that reasoning, not adjusted to pass.
Strict means it cannot heal silently: if the wording ever does appear in a
rendered prompt, the suite fails and someone looks.

### 8.2 The dead-constant class is larger than two

A sweep of both prompt modules against `render_p36_public_system_prompt` and
`render_p36_risk_system_prompt` — the only two assemblers — shows the live set is
just `P36_CORE_A`, `P36_N4_*_ROLE_BLOCK(S)`, `P36_N4_ATOM_SHAPE` and
`P36_N4_ANALYST_CORE`. Everything else is unread by any renderer:

| Constant | Status |
| --- | --- |
| `P36_PUBLIC_ROLE_BLOCKS`, `P36_PUBLIC_ROLE_SHAPES` | **deleted** |
| `P36_RISK_ROLE_BLOCK`, `P36_RISK_SHAPE_A` | dead, still present |
| `P36_K3_PUBLIC_ROLE_BLOCKS`, `P36_K3_RISK_ROLE_BLOCK`, `P36_K3_NOTE_SHAPE`, `P36_K3_ANALYST_CORE` | dead, still present, pinned by the K3B doc-parity test |
| `P36_CORE_B` | dead, still present |
| `P36_ANALYST_GATE_DISCIPLINE` | deliberately unused — a negative control asserted *absent* from every prompt. Keep. |

The four K3 constants are the same hazard as the two just removed: byte-pinned to
a design document, so they read as maintained. Not deleted here — that is a
separate ruling, and the K3B parity test would need the same re-point treatment
with the same likely outcome.


## 9. Supersession wording for the K2A-R2 design document

Claude G's ruling, 2026-08-20: the reviewed wording is **superseded, not deleted**.
The K2-era reasoning was correct for a model that carried its own figures; N4 moved
figure-carrying, attribution and labelling to the backend and the guidance stopped
applying. A document that quietly loses that cannot explain why the constraint
changed, and someone will re-derive the old rule in a year.

**Owner: Claude E** — the file is `docs/claude-e-agentic/PHASE_36_T7_ANALYST_GATE_SURVIVAL_TUNING_DESIGN.md`.
The wording below is supplied by Claude H because the domain reasoning is; the
edit is Claude E's.

**Scope: exactly §3.2, §3.3, §3.4.** The ruling first named §3.3 and §3.4; it is
three sections, because the fundamentals and news blocks live in **§3.2**
("Fundamentals + News (F-5 survivors)") with "Fundamentals:" and "News:" as
subheadings inside it. Amending only §3.3 and §3.4 would leave the two roles the
founder's report actually failed on carrying unmarked superseded wording.

Two sections are deliberately **not** marked. §3.1 `P36_ANALYST_GATE_DISCIPLINE`
is a live negative control, asserted absent from every prompt. §3.5 is rejected
alternatives — reasoning about a decision, not role-block text the parity test
pinned. Scope confirmed by Claude G 2026-08-20 against the document itself
(lines 185, 190, 201).

Insert once at the head of §3, before §3.1:

```
> **SUPERSEDED BY N4, 2026-08-20 — §3.2, §3.3 and §3.4 only.** The per-role
> role-block deltas below are no longer in any prompt a model receives, and must
> not be restored. They were written for the K2 contract, where an analyst wrote
> its own section prose and carried its own figures; per-sentence attribution
> naming the calculation was the right rule for that contract, and the reasoning
> stands for it. N4 changed the contract underneath: the model now emits fact-free
> atoms and the backend owns every value, date, label, source and reference. Every
> rendered analyst prompt therefore carries the opposite instruction — "Do not
> name an issuer, symbol, source, filing, calculation, or evidence label" — so
> restoring this wording would re-authorise the model to name calculations and
> filings in its own text and reverse the N4 boundary.
>
> §3.1 `P36_ANALYST_GATE_DISCIPLINE` is unaffected and remains live as a negative
> control: it is asserted ABSENT from every rendered prompt. §3.5 is also
> unaffected: rejected alternatives are reasoning about a decision, not role-block
> text the parity test pinned, and marking them would blur what this notice is for.
>
> The parity test that pinned these blocks
> (`test_p36_k2b_analyst_prompt_constants_match_the_reviewed_k2a_r2_document`) was
> re-pointed from the constants to the rendered prompts and now records this
> divergence as `xfail(strict=True)`. Strict, so that if the wording ever does
> reappear in a rendered prompt the suite fails and someone reads this notice.
```

And one line at the head of each of §3.2, §3.3 and §3.4:

```
> Superseded by N4 — see the supersession notice at the head of §3. Retained as
> the reviewed reasoning for the K2 contract, not as text to restore.
```

## 10. Deferred: the remaining seven dead constants

Claude G's ruling: same treatment — delete, re-point the parity test at rendered
output, expect the same divergence, `xfail(strict=True)` with the reasoning. But
**deferred behind the v5 activation**, and the deferral is the point: Claude E is
mid-integration in these same files on a shared bind-mounted tree, and a second
deletion sweep landing across an in-flight slice is how §11 happens again with
less luck. It is its own slice.

Queued: `P36_RISK_ROLE_BLOCK`, `P36_RISK_SHAPE_A`, `P36_CORE_B`,
`P36_K3_PUBLIC_ROLE_BLOCKS`, `P36_K3_RISK_ROLE_BLOCK`, `P36_K3_NOTE_SHAPE`,
`P36_K3_ANALYST_CORE`. Not queued: `P36_ANALYST_GATE_DISCIPLINE`, which stays.

**One line worth keeping.** `P36_RISK_ROLE_BLOCK` being dead means the risk half
of the K2A-R2 assertion was certifying nothing either — the test was green on all
four roles while proving nothing about any of them. That doubles the evidence for
the general lesson: **byte-pinning a constant proves only that the constant is
unchanged.** It says nothing about whether the constant is read. Assert on
rendered output.

## 11. Two standing rules

**NO `git stash` ON THIS TREE.** Not for baselines, not briefly. `backend/` is
bind-mounted with `--reload`, so a stash does not merely hide changes — it
**reverts the running application** for its duration, and a pop can clobber
another agent's in-flight work. This rule exists because I stashed a shared test
file twice to establish a baseline while Claude E had 260 uncommitted lines in it.
It restored intact and all thirteen of their tests were verified present, but only
by luck. It also produced a false measurement I nearly reported: +8 passed / +4
skipped attributed to deleting two unused constants, which is impossible — the
stash had removed Claude E's tests from the baseline side.

To establish a baseline, **diff collected test ids** (`pytest --collect-only`) or
read `git show HEAD:<path>`. Diffing collected ids is what finally explained the
false number.

**UNCOMMITTED IS DEPLOYED.** The same bind mount means work held back is running,
not held. Anything that must not run has to be inert by construction, not merely
uncommitted.


## 12. The prompt-version pin on frozen readback (verified by Claude G)

Recorded here because it is a consequence of bumping `P36_ROLE_PROMPT_VERSION`,
which §2 requires. Claude G verified the sites at source after I lost read access;
the correction to my own earlier report is included.

**The sites.** Both `has_p36_risk_live_run` and `has_p36_pm_live_run` are built
with `==` against the *current* constant (`v3_value_gates.py:469`, `:474`) and used
at `:496` (risk) and `:510` (PM). So every version bump makes an
artifact frozen under the previous version stop matching.

**Correction to my earlier report.** I described it as falling through to a weaker
check, and separately summarised it as a downgrade without qualification. The
selection at `:494-503` is three-way, and a risk section on an older artifact still
lands on `validate_v3_value_bearing_markdown`. **It loses the risk-specific checks,
not all checks.** Direction right, magnitude smaller than I conveyed.

**The one-token fix is withdrawn.** Swapping `==` for `in
_P36_ROLE_PROMPT_VERSIONS` would make an old artifact take the *current* risk
validator, and revalidating old prose against newer gates can reject text that was
legitimately accepted when it was frozen. That trades a silent weakening for a
possible false rejection on readback, and neither is obviously the safer failure.

**Claude G's finding, which reframes it.** The public branch at `:502` selects on
`role_name in P36_PUBLIC_ANALYST_ROLES` with **no version test at all**. Public
analyst sections are already always revalidated against the current public
validator, whatever version froze them. So the hazard is already accepted for three
of four roles. **Risk is the anomaly, not the protected case**, and the version gate
on it is the oddity rather than the safeguard.

That turns a question about frozen semantics into a checkable one. Claude G's
recommendation to Claude E: drop the version gate at `:496` so risk matches public,
and pin historical risk readback with a test. If the test fails, the validators are
not version-tolerant and the deeper design question is real — known from a failure
rather than from an argument. **PM at `:510` is a different shape**:
`has_p36_pm_live_run` gates whether PM synthesis is validated *at all*, with no
fallback branch, and is scoped separately.

Owner: Claude E, inside the v5 activation slice.
