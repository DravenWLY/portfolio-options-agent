# Phase 36 T7-N4-A / N4-B — Atomic Output Contract, Functional Floors, and the Measurement Suite

Status: revised (N4-A-R1) — Claude G review 2026-07-21: **Flags 1–3 upheld**
(Flag 1 reading (a) binding; Flag 2 adopted verbatim; Flag 3 error owned by
Claude G, binding as written here). §5 confirmed and **enlarged** by Claude G
with the length-implied floor finding, now §5.2. §9 measurement batch
**authorized** by the founder. §10 resolved. New §6 answers the salience
question. All survivability numbers remain withheld until the batch reports.
For Codex B contract amendment (wording only on Flag 1), then Codex C
Owner: Claude E
Mode: design only. No implementation, no live run, no gate/threshold/source/
provider/PM change. Synthetic fixtures only; no archive, artifact, or account
data read.

Supersedes: N3-E (post-hoc sentence deletion) — withdrawn by its author, not
carried forward. Builds on: K3A/M2 (typed note, backend-owned citations,
`analysis_status`), N3-B (measured 37% → 26% false-positive narrowing).

## 0. Why the scoring unit changes

Codex G's P36-R3 result is decisive: all-or-nothing scoring needs a per-atom
false-positive rate below 0.183% to reach a 95% clean-report target, and
proving that needs ~1,639 verified benign clauses. That is unreachable. Under
item-level acceptance with a floor, the requirement falls by one to two orders
of magnitude. Everything in this document follows from changing the unit of
failure from *the section* to *the atom*.

N3-B's narrowing (37% → 26% measured false positives) is what buys the floor
its headroom. That number now has a precise job: it is the per-atom rate that
feeds the floor derivation in §4.

## 1. Three flags before building on the brief

Claude G invited disagreement. Three items need resolution before Codex C sees
this; the first is a genuine conflict with a standing binding decision.

### Flag 1 — "each atom has its own evidence references" conflicts with a Codex B binding decision

M2-R1 removed `evidence_refs` from the model contract entirely, at Codex B's
binding instruction, on the reasoning that **reference selection is itself a
factual claim** about which evidence supports which statement. K3A §9 decision
1 records it: the model must not select, rank, or attach references, even from
a closed menu.

The N4-A brief reintroduces per-atom evidence references. Two readings:

- **(a) Backend attaches references at atom granularity.** The atom is the new
  unit, so references attach per atom instead of per section. Fully consistent
  with M2. **This is what I have designed (§2.4), and what I recommend.**
- **(b) The model declares each atom's references.** This reverses the Codex B
  decision and needs explicit re-ratification by Codex B, not adoption inside
  a Claude E design.

I have implemented reading (a). If Codex G meant (b), that is a contract
reversal and must go back to Codex B on its own merits.

**RULED (Claude G, N4-A-R1): reading (a) binds.** Confirmed empirically —
`evidence_refs` appears nowhere in `analyst_note.py`, so M2-R1 did remove it.
Codex G's phrasing was ambiguous, not a reversal proposal; none is on the
table. Codex B confirms wording only. The operative reason stands: reference
selection is a factual claim, and the model does not make factual claims.

### Flag 2 — a model-declared "no-factual-claim type" must never reduce scrutiny

The brief allows an atom to carry "a declared no-factual-claim type" in place
of references. Taken literally, a model could self-declare its way out of the
gates that matter — and Claude G's own Q5 correction says exactly why that is
unsafe: fact-free prose is not semantically empty, and connective text creates
claims through juxtaposition, causality, emphasis, and materiality.

**Design rule: the declaration is a routing hint that may only ADD scrutiny,
never remove it.** Every gate that applies to a claim-bearing atom also applies
to an atom declared claim-free. What the declaration does is (i) tell the
backend not to attach references, and (ii) subject the atom to the *additional*
connective-claim checks in §3.3. A false declaration is therefore a strictly
losing move for the model, which is the property we want.

**RULED (Claude G, N4-A-R1): upheld, adopted verbatim.**

### Flag 3 — self-containment must ban cross-atom dependency, not intra-atom syntax

The brief bans "pronouns, ordinals, contrast markers, causal connectors, or
backward references whose antecedent may be dropped." Read strictly — as a ban
on contrast and causality *anywhere* — it would gut the analytical value these
roles exist for. My N3-B corpus makes this concrete: the highest-value Risk
clause measured was *"the snapshot behind the cash figures was captured at a
different moment from the quote behind the exposure figures"* — a contrast, and
the single most useful thing that role can say. An atom contract that forbids
it produces four sections of disconnected caveats.

**Design rule: the qualifier governs the whole list.** The ban is on a
reference whose antecedent lives in *another atom*. Contrast, causality, and
comparison are fully permitted **within** one atom, because an atom is dropped
whole and its internal structure therefore cannot dangle. "X differs from Y" is
legal when X and Y are both inside the atom; "this differs from the above" is
not, at any position.

This preserves both properties: droppability is structural, and analysis
survives.

**RULED (Claude G, N4-A-R1): upheld, and the error was Claude G's** — Codex G's
qualifier was ambiguous and the stricter reading was transcribed without
noticing it would ban within-atom contrast. Binding as written above.

## 2. The atom contract

### 2.1 Shape

```json
{
  "atoms": [
    {"function": "<closed per-role code>", "claim_type": "evidential" | "connective", "text": "<one self-contained statement>"},
    ...
  ]
}
```

Ordered list. The model supplies `function`, `claim_type`, and `text` only. No
references, no counts, no lengths, no identifiers, no metadata.

### 2.2 Closed function vocabulary, per role

Derived from each role's K3B contract, not invented. Required functions are the
ones whose absence makes the section fail its purpose; optional functions add
value without being load-bearing.

| Role | Required functions | Optional functions |
| --- | --- | --- |
| `risk_management_agent` | `scope_coverage`, `input_vintage`, `dominant_limitation`, `verification` | `structure_shape`, `concentration_context` |
| `technical_analyst` | `window_adequacy`, `recency_against_review`, `dominant_limitation`, `verification` | `range_context`, `volatility_context` |
| `fundamentals_analyst` | `record_coverage`, `record_recency`, `dominant_limitation`, `verification` | `profile_statement_relation` |
| `news_analyst` | `record_composition`, `record_absence`, `dominant_limitation`, `verification` | `timing_against_review` |

`dominant_limitation` is deliberately required for every role: it is the single
judgement the deterministic floor cannot produce, and a section that loses it
has lost its reason to exist even if it retains six other atoms. This is the
concrete form of Codex G's objection to blanket counts.

### 2.3 Self-containment rules (per Flag 3)

An atom must be readable and correct in isolation, in any surviving subset, in
document order. Rejected at parse:

- pronouns or demonstratives with no in-atom antecedent (`this`, `that`,
  `these`, `it`, `they` used referentially);
- ordinals and sequence markers (`first`, `second`, `finally`, `the former`);
- discourse connectors pointing outside the atom (`however`, `by contrast`,
  `therefore`, `as a result`, `in addition`) in **atom-initial** position;
- any backward reference to another atom's content.

Permitted, explicitly: intra-atom contrast, comparison, causality, and
subordination. `"the cash snapshot is older than the quote behind the exposure
figures, so the two are not one consistent picture"` is one legal atom.

### 2.4 References and composition

References are **attached by the backend, per atom, from the role's own lane**,
after atom validation (Flag 1, reading (a)). An atom with
`claim_type = "connective"` receives none. The model contributes nothing to
reference selection at any granularity.

**How the backend knows which references belong to which atom** — a detail the
first revision left open, and the mechanism §7 depends on: **a backend-owned,
deterministic `function → evidence-subset` map.** Each closed function code in
§2.2 maps to a fixed subset of the role's lane (`input_vintage` → the freshness
inventory rows; `scope_coverage` → the scope rows; `record_recency` → statement
date rows, and so on). The model declares a function, which is a routing
declaration, not a factual claim; the backend resolves the function to
references without ever consulting atom text. Attaching the role's whole lane
to every atom would be safe but uninformative, and would destroy the salience
mechanism in §7.

Composition otherwise follows M2 §4: each retained atom is rendered inside a
backend-owned marker-bearing sentence frame, so F-4.6 attribution stays
deterministic and per-atom.

## 3. Violation locality — what drops an atom, what drops the section

The brief's distinction is right and needs a concrete mapping. A rule is
**atom-local** only if its match is provably contained in one atom's text.

### 3.1 Atom-local → drop that atom

`no_facts_number`, `no_facts_date`, `no_facts_identity`, `no_facts_internal_token`,
`no_facts_markup`, `no_facts_vocabulary`, `advice_boundary`, self-containment
violations, unknown/absent `function` code. Each fires on a single atom's text
and nothing else. **Never token surgery** — the atom is dropped whole.

### 3.2 Global or unlocalizable → drop the whole section

- **Composed-length window failure** (§5) — a length outcome is a property of
  the retained set, not attributable to any one atom.
- **Document-scan failure on the composed report** — scope is the whole report.
- **F-6 identifier-ambiguous** — the flag is defined by proximity and is
  explicitly a fail-closed ambiguity; it must not be localized.
- **Any match whose span crosses an atom boundary** after composition.

### 3.3 Cross-atom semantic failures → drop the whole section (per Q5)

This is the category Claude G's correction creates, and it is new work:

- **juxtaposition** — two individually supported atoms that, adjacent, imply an
  unsupported relation;
- **implied causality** — sequence read as cause;
- **duplicated meaning** — the same claim in two atoms, inflating apparent
  weight;
- **emphasis distortion** — a minor caveat retained while its qualifier is
  dropped;
- **missing required function** — handled as a floor failure (§4), not an atom
  failure.

These are detectable only over the retained set, which is why they are
section-scoped. §7.5 makes them human-rated rather than pretending a regex
settles them.

## 4. Functional floors and their derivation

### 4.1 The floor is a predicate, not a count

A role's retained set passes its floor when **all three** hold:

1. **Functional coverage** — every *required* function in §2.2 is carried by at
   least one retained, passing atom.
2. **Composed-length validity** — the composed section from the retained set
   falls inside the role's existing word window (§5).
3. **No cross-atom semantic failure** over the retained set (§3.3).

No fixed `k`-of-`n` appears anywhere. Per Codex G's objection and Claude G's
withdrawal of 4-of-7, a count can preserve two redundant caveats and lose the
role's only observation; predicate (1) makes that outcome impossible by
construction, independently of any rate.

### 4.2 What measurement is still for

Rate and clustering do not *set* the predicate — they tell us whether the
predicate is **survivable**, i.e. what fraction of real notes clear it, and
therefore whether the report-level target is reachable. Concretely, per role we
need P(every required function survives), which under correlated failures is
not the product of per-atom survival.

Derivation procedure, in order:

1. measure per-atom false-positive rate `p` per role (§7.1);
2. measure intra-note clustering (§7.2) as the full distribution of failures
   per note, not a single summary number;
3. compute P(role passes the §4.1 predicate) under the *measured* joint, never
   under independence;
4. measure report-level joint (all four roles pass) directly on held-out
   synthetic reports (§7.4);
5. if the target is not met, the lever is **redundancy in required functions**
   — instruct the model to emit two atoms per required function so a single
   drop is survivable — **not** a lower standard for what is displayed.

Step 5 is the key design property: when the floor is unsurvivable we add
redundancy on the input side, never relax the gate on the output side.

### 4.3 No floor number is proposed here, deliberately

I will not name a survivability threshold before §7.2 exists. Claude G's own
figures show why: at a 9% mean rate, the same floor yields 99% clean reports
under independence and 86% under moderate clustering, and the tolerable error
rate moves from 15.2% to 3.97%. A number chosen before the clustering estimate
would be a guess wearing a decimal point. §9 is the honest path to getting it.

## 5. The floor–length interaction (not in the brief)

**Dropping atoms shortens the section, and the composed-length window is an
unchanged gate.** Verified: risk 125–450 words
(`v3_value_gates.py:817`), technical 125–400, fundamentals and news 90–400
(`P36_PUBLIC_WORD_BOUNDS`, `:76-80`).

Worked case: a Risk note of 7 atoms averaging 25 words composes to ~175 words
and clears the 125 floor. Drop three atoms — a perfectly ordinary outcome at a
9% per-atom rate with clustering — and the retained set composes to ~100 words,
which **fails `structure_contract_blocked`** even though every required
function survived. Partial acceptance would then convert a recoverable
degradation into a whole-section loss, silently, and the metadata would blame
structure rather than the drop pattern.

Two required consequences:

1. **Predicate (2) in §4.1 is mandatory** — floor evaluation must include the
   post-drop composed length, not only functional coverage.
2. **The length precheck must run on the retained set**, after drops, not on
   the full note. A note that composes in-window before drops and out-of-window
   after them must be handled as a section-level outcome (§3.2), and the
   diagnostic must record pre-drop and post-drop lengths separately so this
   cause is visible.

Without this, item-level acceptance would fail most often on exactly the notes
it was introduced to rescue.

### 5.2 The length gate already imposes a floor of its own (Claude G, N4-A-R1)

Confirmed and **enlarged** in review. At the current note shape the length gate
*alone* caps Risk at two drops — it silently imposes a 5-of-7 floor regardless
of the functional floor we design. Any floor we specify would have been
overridden by a constraint neither review was tracking. Sizing:

| Shape | Pre-drop words | Drops tolerated |
| --- | --- | --- |
| 7 atoms × 25w | 175 | 2 |
| 7 atoms × 32w | 224 | 3 |
| 9 atoms × 30w | 270 | 4 |
| 12 atoms × 25w | 300 | 7 |

Structural ceiling: the 450/125 ratio of 3.6 caps droppable atoms at ~72%, not
binding for realistic designs.

**Fourth consequence, now the primary design parameter: atom count and width
must be derived jointly with the floors**, so the functional floor is reachable
inside the length window.

**Design rule (the operative form):** size the note so that the
**length-implied drop tolerance strictly exceeds the functional floor's drop
tolerance**. Then the functional predicate is always what binds, and the length
gate never silently overrides it.

Worked to a recommendation. **Two numbers govern each atom and they must not be
conflated** — an earlier revision wrote "11 atoms × ~25w → 330", which is only
true once the frame is added and reads as an arithmetic error otherwise:

- **atom text** — what the model writes, ~25 words;
- **rendered sentence** — atom text plus the backend frame (~5 words:
  *"Computed from the saved evidence,"* / *"Per this run's review scope,"*),
  ~30 words. **The word gate counts this one.**

| Role | Atoms | Atom text | Rendered | Pre-drop | Ceiling | Drops tolerated |
| --- | --- | --- | --- | --- | --- | --- |
| public (technical, fundamentals, news) | 11 | ~25w | ~30w | 330 | 400 ✓ | **6** |
| risk | 13 | ~25w | ~30w | 390 | 450 ✓ | **8** |

**Do not implement ~30w as the atom text.** Verified: at 30w of model text the
rendered sentence is 35w, and risk composes to 13 × 35 = **455 against a 450
ceiling — a breach before a single atom is dropped**. Public would sit at 385
against 400, leaving 15 words of headroom, so one long atom breaches. The 330 /
390 totals and the 6 / 8 drop counts are correct as stated; it is the *label*
that needed fixing, and fixing it in the other direction would inherit a
ceiling breach.

With four required functions at redundancy two (§4.2 step 5), eight atoms carry
the required functions and the rest are optional. Losing a required function
needs *both* its atoms to drop — a stricter condition than the 6–8 drops length
permits, so the functional predicate binds first, as intended.

**Noted, not adopted (Claude G):** the 125 floor is a quality threshold, not a
safety boundary, so unlike F-4 it is eligible for reconsideration with
evidence. The input-side lever is better and that door stays shut.

## 6. Does the contract permit salience? Yes — and it requires it

Claude G's question, answered without assuming it away: *the model's synthesis
is the product; its highest-value output is "this is the one to look at
first"; does the atom contract permit that, or have we constrained away the
valuable part and kept only the risky parts?*

### 6.1 The distinction that resolves it

Flag 1 forbids the model from selecting references because **reference
selection asserts a support relation** — "this statement is backed by that
evidence" — which is a factual claim that can be false. Salience asserts
something categorically different: **a priority relation** — "among this
evidence, look here first." That is a judgement about relative importance, not
a claim about provenance. It is exactly the judgement the deterministic floor
cannot produce and the reader most needs.

So salience does not require reversing Flag 1, and permitting it takes nothing
back. The two relations are separable, and the contract already separates them.

### 6.2 Salience is expressible three ways, all already inside the contract

1. **Function declaration.** `dominant_limitation` is a *required* function for
   every role (§2.2). Declaring it **is** the salience act: this atom is the
   one that matters most. Salience is therefore not merely permitted — a
   section that fails to express it fails its floor.
2. **Ordering.** The atom collection is ordered and the backend renders in
   model order. Ordering carries emphasis with no new surface and no id
   selection.
3. **Qualitative characterisation inside an atom.** "the vintage gap between
   the cash snapshot and the quote is the limitation that most affects reading
   these figures" is legal today: no digit, no date, no label, no identity, and
   intra-atom contrast is permitted under Flag 3.

### 6.3 How salience reaches a specific figure without the model naming one

This was the sharp edge of the question — an atom "cannot point at a specific
figure." Under the `function → evidence-subset` map (§2.4) it can, indirectly
and safely: the `dominant_limitation` atom carries the backend-attached
references for the evidence its function concerns, rendered through approved
display labels. The composed output therefore shows the model's judgement
*next to the specific items it concerns*, with the model having named nothing.

Pointing is achieved by **function routing plus backend attachment**, not by
model selection. That is the whole mechanism, and it is why §2.4's map is
load-bearing rather than an implementation detail.

### 6.4 The boundary: salience over evidence, never over the trade

The permission is strictly scoped, and the scope is what keeps it safe:

- **Permitted:** ranking *evidence* by how much it should affect the reader's
  confidence, and by what to check first.
- **Forbidden, unchanged:** ranking the *trade*, asserting magnitude ("twice as
  important" — a number), asserting consequence ("this will make the figures
  wrong" — F-4 forecast), or implying an action. The advice boundary applies to
  every atom exactly as before.

Salience about evidence is analysis. Salience about the position is advice.
The contract permits the first and blocks the second, and the existing F-4
check enforces the line with no addition.

### 6.5 The residual, stated honestly

Where two evidence items share a single function and cannot be distinguished in
permitted vocabulary, salience degrades from item-level to function-level: the
model can say the vintage gap dominates, but not which of two freshness rows is
the older. Partial mitigation is legal — role vocabulary can often disambiguate
("the broker-side snapshot rather than the market-side quote") — but not
always.

This residual is measurable, so §7 measures it rather than assuming it away:
**salience resolution rate** — the fraction of `dominant_limitation` atoms
whose backend-attached references resolve to a single evidence item rather than
a set. If that rate is low, the `function → evidence-subset` map is too coarse
and should be refined, which is a backend change requiring no new model
surface.

**Claude G's framing correction is accepted and load-bearing here:** the
fact-free layer is not low-value. Under this design the model's judgement about
*what matters* is the required output, and the deterministic floor supplies
every figure it concerns.

## 7. N4-B measurement suite

### 7.1 Per-rule true/false positive rates at atom level

Extends the N3-B grid. Two corpora per role: benign atoms (assert no fact,
satisfy the contract) and violating atoms (one deliberate violation each, one
per rule). Reports per-rule FP rate on benign and TP rate on violating. The
N3-B 54-clause grid is lifted verbatim as the seed so rates are comparable
across slices.

### 7.2 Clustering within a note — the parameter that decides everything

Report the **full distribution of failures per note** (0, 1, 2, … of n), not
only a mean, plus the lift statistic
`P(second failure | at least one) / P(failure)`. A lift of 1.0 is
independence; the brief's "moderate clustering" scenario is what we must
locate empirically.

**Failures here are correlated by construction** — one prompt and one model
produce every atom in a note, so a model that misreads the never-list violates
it repeatedly. This is why marginal rates cannot be multiplied, and it is the
single largest source of error in any estimate made before §8.

### 7.3 Role-level floor survival

For each role, P(the §4.1 predicate holds) under the measured joint, decomposed
by which predicate failed — functional coverage, length, or cross-atom
semantics — so the dominant failure mode is visible rather than inferred.

### 7.4 Report-level joint outcomes

Measured directly on a held-out synthetic report set: the fraction of reports
in which all four roles pass their predicate. **Never computed by multiplying
role marginals** — role outcomes are themselves correlated, since one model and
one run produce all four notes.

### 7.5 Coherence under every allowed drop, human-rated

For each role, enumerate the drop patterns permitted by the floor and have a
human rate the surviving section against the five failure modes: dangling
reference, broken contrast or causality, duplicated meaning, missing required
function, misleading juxtaposition. Human-rated because §3.3 failures are
semantic; a regex asserting their absence would be evidence of nothing.

Sampling must include the **worst legal case** — the maximum number of drops
the floor still permits — not only typical patterns.

### 7.6 Salience resolution rate (new, per §6.5)

The fraction of `dominant_limitation` atoms whose backend-attached references
resolve to a **single** evidence item rather than a set. This measures whether
the model's salience judgement actually reaches a specific figure, or stalls at
function granularity. A low rate means the `function → evidence-subset` map
(§2.4) is too coarse and should be refined — a backend change requiring no new
model surface. Reported per role, since lanes differ in how many items share a
function.

### 7.7 Directional-lean aggregation (measurement, explicitly not a gate)

Per-atom priority claims are individually safe but can **aggregate into a
stance**: if ordering and `dominant_limitation` selection systematically
elevate the same direction across a note, the section reads as a view even
though no single atom expresses one. This is Codex G's emphasis-and-ordering
warning applied to the salience mechanism in §6.

**Ruled (Claude G, N4-A-R1): no directional-lean gate is added.** Adding an
unmeasured rule to catch a hypothetical is the precise failure this programme
exists to correct — it is what produced the 37% false-positive suite N3-B had
to dismantle.

Measured instead: per note, whether the ordering and the `dominant_limitation`
selection lean consistently in one direction. If the batch shows systematic
lean, a response is designed **with evidence**. If it does not, nothing has
been added. Measure first; gate only if warranted.

### 7.8 Readability of an 11–13 atom note (founder-judged)

A tension worth naming rather than solving now. At 11 atoms with four required
functions at redundancy two, **8 of 11 atoms are duplicate coverage and only 3
are free** — survivability is bought by deliberately writing the same thing
twice. That may read as padding, and a ~330-word section per analyst puts the
full report past ~1,400 words.

Not a ruling and not a design change. Added to the batch as a question: **does
an 11–13 atom note read as analysis, or as a list of caveats?** The founder is
the right judge, and the batch supplies ~100 notes to judge from. If it reads
as padding, the lever is the redundancy factor, which trades survivability
against readability — a decision that needs the clustering number first.

## 8. Diagnostics needed to estimate rate and clustering from a real run

Extends the M2 §6 record to atom granularity, preserving its hard rule that
every field is a closed code or an integer — no prose, no atom text, no labels,
no identifiers, no payloads:

```
role_name, attempt_index, atom_count,
per_atom_outcome_codes   [closed code, ...]   # ordered, one per atom
per_atom_function_codes  [closed code, ...]   # ordered, declared function
per_atom_claim_types     [closed code, ...]
failed_atom_count,
required_functions_missing_count,
composed_words_pre_drop, composed_words_post_drop,   # per §5
window_low, window_high,
section_outcome_code,
provider_status, provider_finish_reason
```

`per_atom_outcome_codes` in document order is what makes clustering
computable: it yields both the count and the position pattern per note.
`composed_words_pre_drop` and `..._post_drop` make the §5 interaction visible
in production rather than only in tests.

## 9. The clustering measurement gap — the real critical-path blocker

**Clustering cannot be estimated from mock providers or from any corpus I
write.** It is a property of the model's behaviour, not of the validators. A
synthetic corpus has exactly the clustering its author happened to give it, so
measuring §7.2 on my own fixtures would produce a number that describes me.

This is the binding constraint on the whole N4 programme, and it deserves to be
named rather than absorbed:

- One live run yields **four notes** — one per role. That is not a sample from
  which to estimate a distribution.
- Accumulating across authorized live runs is sound but slow, and each run
  costs a founder authorization.
- **AUTHORIZED (founder, via Claude G, N4-A-R1):** the offline measurement
  batch proceeds — real provider, synthetic frozen evidence, no real account
  scope, no report saved, metadata-only capture per §8. Spec goes to Codex B/C
  in parallel with this design.
- **Batch sizing, so nobody guesses** (Claude G): at true clustering 0.20,
  40 notes estimate it only within 0.08–0.32 (useless); 100 notes within
  0.12–0.28 (usable); 150 within 0.13–0.26. **Spec is ~100–150 notes across
  the four roles.**
- **It does not block this design.** Today's notes already carry ~7
  individually evaluated items, so clustering is measurable on the *current*
  shape while the atom contract is being built. The batch and the design
  proceed in parallel.
- **What the batch needs first is small and independent** (Claude G, ask 4): a
  **test-only harness that stops the validator short-circuiting on the first
  failure**, so every item's outcome is recorded rather than only the first.
  Without it the batch cannot produce a per-note failure distribution and is
  not worth running. It touches no production behaviour and no contract.
- **Two measurements, not one — carry this caveat.** Clustering measured on
  7-item notes is **indicative for 11–13 atom notes, not exact**. The mechanism
  transfers (a model that repeats a verbal habit does so regardless of
  container) but the number may shift with count and width. Plan a
  **confirmatory measurement after the atom contract lands**, and do not treat
  the first as final in any floor derivation that follows it.
- **Interim posture until the batch reports:** adopt the §4.1 predicate, which
  needs no rate estimate, and publish **no** survivability target. State the
  figure as unknown rather than assuming independence — assuming independence
  here is the specific error Codex G's caveat forbids.

## 10. Holdout discipline

Two corpora, and they must not share an author:

- **Development corpus** — used for rule tuning and §7.1. I author this; it
  seeds from the N3-B grid.
- **Sealed acceptance corpus** — held out, never inspected during tuning, used
  once for §7.4.

**The holdout should not be authored by me.** If I write both, "held out" means
only that I did not look twice; the two corpora would share my blind spots
about what realistic model prose looks like — and my blind spots are exactly
what the last three runs exposed.

**RESOLVED (Claude G, N4-A-R1): neither Claude E nor Claude G authors it.** The
§9 batch generates the corpus — prose written about synthetic evidence carries
no real account data and is safe to retain. It is split in half:

- **half for design and tuning** (replaces the development corpus above; the
  N3-B grid remains as a seeded regression);
- **half SEALED for acceptance**, held and adjudicated by **Codex G**, who has
  no stake in prompt design.

The acceptance corpus is therefore authored by the real model rather than by
anyone with an interest in passing it — which is a stronger holdout than
either of us could have written.

## 11. Status of the review chain

**Closed in N4-A-R1:**

1. **Flag 1** — RULED, reading (a) binds. Codex B confirms wording only.
2. **Flag 2** — RULED, upheld and adopted verbatim.
3. **Flag 3** — RULED, upheld; the stricter transcription was Claude G's error.
4. **§5** — CONFIRMED and enlarged (§5.2): the length gate already imposes its
   own floor, so atom count and width are now derived jointly with the
   functional floor.
5. **§9** — batch AUTHORIZED at ~100–150 notes; proceeds in parallel.
6. **§10** — holdout RESOLVED: the batch authors both halves, Codex G
   adjudicates the sealed half.
7. **Salience** — ANSWERED in §6: permitted, and required via
   `dominant_limitation`; achieved by function routing plus backend
   attachment, never by model selection.

8. **Salience mechanism** — CONFIRMED (Claude G, ask 1). The
   support/priority distinction holds: a wrong support claim *fabricates
   provenance*, a wrong priority claim *misdirects attention* — different
   failure classes, different severities, and only the first is a provenance
   violation. The `function → evidence-subset` map is confirmed as the
   pointing mechanism.
9. **Sizing** — design confirmed; the width **label** was ambiguous and is
   corrected in §5.2, with the ceiling breach that the opposite correction
   would have caused recorded there.
10. **§7.6** — KEEP (Claude G, ask 3).
11. **Attribution** — the Flag 3 record stays as written, at Claude G's
    explicit instruction (ask 5).

**Sequencing — nothing waits on anything** (Claude G, ask 4):

1. **Codex C, first and independently:** the test-only no-short-circuit
   harness (§9). Touches no production behaviour, no contract.
2. **Batch runs** on today's note shape as soon as the harness exists —
   **in parallel** with the contract work.
3. **Codex B, concurrently:** contract amendment wording for the atom shape,
   the closed function vocabulary, the `function → evidence-subset` map
   (§2.4), and the `claim_type` routing rule.
4. **Codex C, after:** the atom contract itself, then the confirmatory
   clustering measurement (§9).

**Still open:**

- **Held** — every survivability number, until the batch reports. This
  document contains none, deliberately.
- **§7.7 / §7.8** — two questions added to the batch rather than answered by
  design: directional-lean aggregation, and whether an 11–13 atom note reads
  as analysis or as padding.
- **Held** — every survivability number, until the batch reports. This
  document contains none, deliberately.
- **Deferred, not adopted** — reconsidering the 125-word floor. It is a
  quality threshold rather than a safety boundary, so it is eligible for
  evidence-based review, but the input-side lever (§4.2 step 5, §5.2 sizing)
  is better and that door stays shut.
