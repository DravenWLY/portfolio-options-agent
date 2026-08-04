# Phase 36 T7 — Track 3: Fact-Reference Design

Status: rev R1 — Claude G rulings 1/3/4/5 and the availability finding folded in.
For Claude G review of §3.5 (new). Design only; no implementation, no live calls.
Owner: Claude E
Depends on: Track 2 (the `(role, function)` binding namespace is the
authorization surface here).

## 1. Target

Founder-approved shape — the model STATES and INTERPRETS backend-supplied
figures:

> "The 50-day moving average (58.06) is above the 200-day moving average
> (52.63). This indicates a positive long-term trend."

The model authors the sentence and the interpretation. The backend supplies
`58.06` and `52.63`. The model never writes a digit.

## 2. Mechanism

The atom carries **fact references** inline in its text as alphabetic sentinels;
the backend resolves and substitutes them at composition.

```
{"function": "...", "claim_type": "...",
 "text": "The 50-day moving average ({{sma_fifty}}) is above the
          200-day moving average ({{sma_two_hundred}}). This indicates a
          positive long-term trend."}
```

Inline references, not a parallel index list: a numbered-slot design
(`%1`, `%2` + a separate array) adds an off-by-one failure class for no benefit.
Inline is self-describing and validates locally.

The sentinel is alphabetic and digit-free, so the model's contribution stays
digit-free and F-5 numeric provenance remains vacuous for model text — exactly
as N4-A established.

### 2.1 Order of operations

This ordering is the design. It leaves every existing atom-local validator
byte-unchanged by making sure each one sees text it already understands.

1. Parse note → atoms (unchanged parser boundary).
2. **N4-R Stage 1** redundancy floor — unchanged.
3. **Shape extraction** — match every **sentinel-shaped span**, by shape and not
   by whether the contents look like a key (§2.2).
4. **Authorization** — each shape match must name a key in the legal namespace
   for this atom's `(role, function)` (Track 2 §2.4) *and* offered by this run
   (§3.5). Failure → hard atom drop, `fact_ref_unauthorized`.
5. **Resolution** — resolve each authorized key against same-role results via
   `prompt_fact_labels_for_tool_result`. Failure → hard atom drop,
   `fact_ref_unresolved`.
6. **Masking** — replace each **resolved** sentinel with a neutral alphabetic
   token, then run the existing atom-local validators. They see ordinary prose:
   no braces (so `no_facts_markup` cannot misfire), no digits, no external
   reference. **No change to the no-facts family, F-4, or the self-containment
   guard.**
7. **N4-R Stage 2** retained floor — unchanged.
8. **Composition + substitution** — substitute resolved values into retained
   atom text.
9. **Totality assertion** (§3.3).
10. Existing section gates (F-5 numeric, category, length) run unchanged and
    independently re-validate (§4).

### 2.2 Masking is not a laundering channel (Claude G ruling 3 — required property)

**Every sentinel-shaped span must resolve to an authorized, available fact or the
atom is dropped — before masking, never masked and passed.**

Extraction at step 3 matches on **shape alone** (`{{` … `}}`, any contents), not
on "contents that look like a valid key." A span whose contents are not an
authorized key is not "not a sentinel" — it is an **unauthorized sentinel**, and
it takes the atom down at step 4/5. If extraction were key-shaped instead of
span-shaped, model-authored junk that merely looks like a sentinel would fall
through to masking and be laundered into validated prose. That is the
injection-shaped failure, and this property is what forecloses it.

Corollary for malformed fragments: an unclosed `{{foo` does not match the span
shape, so it survives step 3 as literal text. It is therefore caught twice — by
the unchanged `no_facts_markup` check at step 6, and by the totality scan at
step 9, which scans for the **delimiter characters**, not only for complete
spans (§3.3).

## 3. The required properties

### 3.1 Unavailable fact → per-atom drop, never a section wipe

An atom referencing an unresolvable fact is dropped by the **existing** atom-local
drop machinery with a new closed outcome code `fact_ref_unresolved`
(additive; Codex B ratifies vocabulary per ruling 4). Section survival is then
decided by N4-R Stage 2, not by this failure.

**This composes with N4-R and is the reason the property is safe to hold.**
Required functions carry 2× redundancy, so one atom losing a fact reference
leaves the other copy to satisfy Stage 2 and the section still composes. Without
N4-R this property would be nominally true and practically fatal. Track 3's
fail-closed behaviour is survivable *because* the redundancy floor landed first
— subject to §3.5, which is what stops both copies failing together.

### 3.2 Unauthorized fact → rejected; no cross-role leakage

Three independent restrictions, all already present in the codebase:

- **Namespace:** the legal keys for an atom are exactly the `fact_keys` bound to
  its `(role, function)` in the Track 2 map. Anything else → drop with
  `fact_ref_unauthorized`. A Technical atom cannot reference a fundamentals key
  even if the value exists somewhere in the run.
- **Same-role results only:** resolution filters `candidate.role_name ==
  role_name`, the existing pattern at `tool_mediated_runner.py:1390`. A role
  cannot reach another role's results at all.
- **Public roles cannot reach agent_safe facts:** resolution goes through
  `prompt_fact_labels_for_tool_result`, the established no-raw-payload
  projection, which already applies `validate_tool_payload(...,
  allow_p36_calculation_values=result.contract_version ==
  P36_CALC_TOOL_CONTRACT_VERSION)` (`live_report_gates.py:261-265`). Track 3
  introduces **no new data path** — it reads the same projection the evidence
  table reads today.

Per ruling 4, `fact_ref_unauthorized` is **reported separately in the batch and
never folded into a total**: it measures whether the model *attempts* cross-role
reach, which is a scope/bias signal about the model, not a bug count. A run with
zero unresolved and non-zero unauthorized is telling us something quite
different from the reverse.

### 3.3 Substitution is total

After substitution the composed section is scanned for the sentinel **delimiter
characters** — not merely for well-formed spans. Any residual (unresolved,
partial, malformed, or a fragment extraction did not match) fails closed at
section level with `fact_ref_unsubstituted`. This is a cheap total
post-condition: it does not reason about *why* something survived, only that
nothing may reach output.

### 3.4 Interpretation under F-4 — a measured surface, not a judgment call

Describing what a figure means is permitted; recommending an action is not.
"This indicates a positive long-term trend" is descriptive and passes F-4 today;
"this positions the name well for entry" is advice and F-4 already blocks it. So
**no new mechanism** — the interpretation clause is ordinary model text and the
existing advice-boundary validator governs it unchanged.

Per ruling 5, the residual risk is *drift*, and it gets the same measurement
discipline the atom validators got:

- Permitted-interpretation vocabulary is calibrated **offline with Claude H,
  before any paid batch**.
- It is measured on the N4-B harness, not adjudicated by opinion: produce a
  **false-reject interval on interpretation prose**, the same three-line
  decomposition and `[lower, upper]` interval used for the reference-regex work
  (all-benign-by-construction corpus → firing rate is an upper bound;
  false-reject is the non-advice subset).
- No permitted-vocabulary change ships on the strength of a judgment call about
  a phrase. Interpretation is genuinely new pressure on F-4 and gets treated as
  such.

### 3.5 The namespace offered to the model is run-scoped (NEW — answers Claude G's availability finding)

Claude G is right that availability is instrument-dependent
(`calculations.py:471-495`: `calc_ma_relationships` is unavailable below 50
closes and omits the 200-day keys between 50 and 199), and right that this makes
atom drops instrument-dependent. Track 2 §2.5 adds the static `always` invariant.
This section removes the failure at source.

**The fact IDs offered to the model are the static `(role, function)`
authorization set INTERSECTED with the keys actually present in this run's
`prompt_fact_labels_for_tool_result(role_results)`.** The static map says what a
function *may* speak about; the intersection says what it *can* speak about
today. The model is never offered `sma_two_hundred` on a 120-bar instrument, so
it cannot reference it, so both redundant copies cannot fail on it together.

Two properties this must not break, both checked:

- **It is not a dynamic prompt.** The static instruction text is unchanged and
  stays on the reviewed-static-prompt path with K2B byte-parity. The offered
  fact list rides the **existing evidence channel** — those fact labels are
  already sent to the model (the projection is literally
  `prompt_fact_labels_for_tool_result`). Run-scoping the offered ID list adds no
  new channel and no new instruction surface.
- **It narrows, never widens.** The intersection is a subset of the static
  authorization set, so §3.2's guarantees are untouched; authorization is still
  checked at step 4 against the static map, and the run-scoping only removes
  candidates. A resolution failure after an offer is then a genuine anomaly
  (model error or race), not routine instrument variance — which makes
  `fact_ref_unresolved` a meaningful measurement instead of a proxy for history
  length.

**Graceful degradation is the honest-gap path.** When a required function's whole
field set is unavailable for an instrument, the model has no figure to state and
should speak that function as a gap or limitation instead. This already works
structurally: N4-R Stage 1 does not consult `claim_type`, and only `evidential`
atoms route to evidence rows, so a required function can be satisfied by a
non-evidential gap atom. Short-history instruments should therefore produce
*honest sections about a short history*, not withheld sections.

## 4. Why numeric provenance is preserved — verified, not asserted

`_allowed_numbers` (`live_report_gates.py:371-386`) builds the F-5 allowed set by
iterating **`prompt_fact_labels_for_tool_result`** — the same projection this
design substitutes from. Two consequences, both checked in code:

1. **Substitution cannot fail F-5.** Any value taken from that projection is in
   `allowed.exact_strings` / `allowed.decimals` by construction.
2. **F-5 independently re-validates the output.** `_numeric_consistency_flag`
   (`:290-303`) scans the *composed markdown* against that allowed set,
   regardless of who wrote the digits. A substitution bug injecting a foreign
   number would be caught by a gate that knows nothing about this feature.

Numeric provenance therefore rests on two independent mechanisms: the model
writes no digits, and the composed output is re-checked against frozen evidence.
Stronger than the current table path, not weaker.

## 5. The table stays (Claude G ruling 1)

My §5 in R0 proposed designing 3b (table retirement) separately. Claude G ruled
further and correctly: **do not scope 3b, and do not assume it is needed.**

- The gate requires the table (`v3_value_gates.py:807/811`, `:837/841`: exactly
  one header, first table row, after the last heading, final non-empty line
  starting with `|`). Retiring it is a **protected-path gate edit**, not a
  consequence of Track 3.
- The founder's own reference report **ends both sections with a table** (DRAM
  `market.md` "Key Indicator Summary Table"; `fundamentals.md` "Summary Data
  Table"). The table was never the problem. **An empty table of boilerplate was
  the problem.**
- Once Track 2 binds real calculations and 3a substitutes real values, that table
  becomes the summary table the reference report has.

**Scope, therefore:** Track 3a ships fact substitution with the table retained
and **zero output-gate edits**. The `"Computed from the saved evidence, "`
sentence prefix (`tool_mediated_runner.py:1338`) goes immediately — it is prose
composition, not a gate. Sequence is Track 2 → 3a → **re-evaluate**, and 3b may
never be needed. Deferring a protected-path gate edit we might not need is right
on its own terms, and more so alongside the unauthorized runner edit in this
area.

## 6. Regression tests (committed)

1. **Golden substitution** — a two-reference atom composes to the target
   sentence with both values substituted; output passes all unchanged role
   gates, including the retained table.
2. **Unresolvable fact → per-atom drop** — dropped with `fact_ref_unresolved`;
   the section still composes via the N4-R duplicate; no section wipe.
3. **Both copies lose their fact** — Stage 2 withholds safely.
4. **Unauthorized key** — a key outside the `(role, function)` namespace drops
   with `fact_ref_unauthorized`, including a cross-role key whose value exists in
   another role's results.
5. **Sentinel-shaped junk is dropped, not laundered (ruling 3)** — an atom whose
   sentinel span contains arbitrary non-key text (including instruction-shaped
   text) is hard-dropped at step 4, never masked, never composed. Asserts the
   drop code, and asserts the span never appears in any composed output.
6. **Mask-token inertness over the development corpus (ruling 3)** — for every
   sentinel-free atom in the existing dev corpus, validator outcomes are
   **byte-identical with and without the masking pass**. Proves masking neither
   creates nor destroys a match in `_ATOM_EXTERNAL_REFERENCE_RE`, the
   `no_facts_*` family, or F-4, rather than asserting it.
7. **Totality** — a malformed/unclosed fragment that survives extraction is
   caught by the delimiter scan and withholds with `fact_ref_unsubstituted`.
8. **F-5 re-validation is real** — a fault-injected substitution of a value not
   in `role_results` is caught by `_numeric_consistency_flag` (asserts the
   independent guarantee in §4, not just the constructive one).
9. **Interpretation under F-4** — descriptive interpretation passes; the
   action-recommending variant is blocked.
10. **Run-scoped offer narrows only (§3.5)** — the offered set is always a subset
    of the static authorization set; a key absent from this run's projection is
    never offered; authorization at step 4 still rejects it if referenced anyway.
11. **Short-history cohorts (Claude G required item)** — on a 50-199-bar
    instrument the 200-day keys are not offered, no atom references them, and the
    section composes as an honest short-history section rather than withholding;
    on a <50-bar instrument the tool is unavailable and the function degrades to
    a gap atom.

## 7. Measurement amendment required (Claude G required item)

The N4-B corpus must gain history cohorts, and this is a change to the
measurement suite spec, not just to tests:

- `build_synthetic_n4_cases` currently draws 120 single-role cases with no
  history-length dimension. Add at least one **short-history** instrument
  (50-199 bars) and one **below-50** instrument.
- **Report floor survival separately for those cohorts** — never pooled into the
  headline rate. A pooled rate computed mostly over long-history instruments
  would hide exactly the failure this item exists to catch.
- `fact_ref_unauthorized` is likewise reported on its own line (ruling 4).
- If cohort survival degrades, **the fix is binding-level, not prompt-level**: do
  not let a required function's two copies depend on the same conditional fact
  (Track 2 §2.5 `always` invariant, plus §3.5 run-scoping).

## 8. Rulings record

| Item | Ruling | Where |
| --- | --- | --- |
| 3a/3b split | Approved and extended — do not scope 3b; table stays | §5 |
| Re-key map first | Approved — Track 2 step one | Track 2 §2.1 |
| Masking | Accepted + required no-laundering property | §2.2 |
| Mask inertness proof | Required over dev corpus, byte-identical | §6.6 |
| Three closed codes | Approved; Codex B ratifies vocabulary | §3.1-3.3 |
| `fact_ref_unauthorized` reported separately | Required | §3.2, §7 |
| F-4 interpretation | Measured surface + false-reject interval | §3.4 |
| Availability/redundancy interaction | New required item | §3.5, Track 2 §2.5, §7 |

**Open for Claude G:** §3.5 is new and is my answer to the availability finding —
it needs your review, particularly the claim that run-scoping the offered fact
IDs rides the existing evidence channel and is therefore not a dynamic-prompt
change.

## 9. Sequence

Claude H returns Track 2 (a)+(d) with `always`/`conditional` annotations → I fold
in and return Track 2 final with re-keying as step one → Claude G reviews → 3a
design → implement → re-evaluate whether 3b is needed at all. Codex C: no action.
