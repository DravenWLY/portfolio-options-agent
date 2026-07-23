# Phase 36 T7-N3-B — No-Facts Validator Evaluation and Fix Design

Status: **approved** — Claude G architecture/safety review PASS 2026-07-21
(design items 1 and 2 approved, one required addition applied as §4; F-4 ruling
recorded in §5; survival proof concurred). Recovery token map (§6) pending
Codex B contract ratification. Cleared for Codex C on items 1, 2, and the §4
coupling test.
Owner: Claude E
Mode: design and evaluation. No implementation, no live run, no gate,
threshold, source, or prompt change. Synthetic fixtures only; no archive,
artifact, or account data was read.

## 1. The headline number

**A validator suite we wrote was rejecting 37% of compliant analyst prose.**

Measured over 54 realistic, role-specific, *fact-free* clauses — 12 per analyst
plus 6 verification sentences, every one asserting no digit, date, identity,
label, or source — 20 were blocked. This reframes the last three live runs.
Those were not flaky models and not a provider problem: they were prose that
followed the contract being refused by our own rules. Risk failed two of three
runs against a rule that rejects the English modal `may`.

Per-rule false-positive counts (n = 54):

| Rule | False positives | Rate |
| --- | --- | --- |
| `advice_boundary` | 9 | 17% |
| `no_facts_vocabulary` | 7 | 13% |
| `no_facts_date` | 4 | 7% |
| `no_facts_number` | 0 | 0% |
| `no_facts_internal_token` | 0 | 0% |
| `no_facts_identity` (ticker, proper noun) | 0 | 0% |
| `no_facts_markup` | 0 | 0% |
| secret scan | 0 | 0% |

Verification sentences: 0 of 6 blocked. A twelve-clause hand check had surfaced
one rule; a 54-clause grid surfaced three. That difference is the argument for
keeping the grid as a standing regression (§7).

## 2. Design item 1 — `_MONTH_OR_PERIOD_RE` (APPROVED)

`analyst_note.py:47-51` lists `may` in its month alternation, so the modal verb
is rejected as a date, and `fy\s*\d{0,4}` permits a bare `fy`.

**Change:** drop `may`; require `fy\s*\d{2,4}`.

**Why this forfeits no real date.** `no_facts_number` runs *before*
`no_facts_date` in `validate_analyst_note_diagnostic`, and it bans every digit.
Any real date carries digits and is therefore blocked one rule earlier.
Verified independently on both sides: with `may` removed, `may 14 filing`,
`the may 2026 quarter`, `results through may 31`, and `may 1 statements` all
still block — via digits, not the month rule — while modal usage passes.
Precision, not loosening.

**Measured effect:** `no_facts_date` false positives 4 → 0, with all real-date
controls still blocking.

## 3. Design item 2 — `_DOCUMENT_FATAL_VOCABULARY_RE` (APPROVED)

The rule mixed gate-aligned entries with invented ones. Each token was tested
against the real document gates:

| Token | Note rule | Document gate (bare) | Verdict |
| --- | --- | --- | --- |
| `support`, `resistance`, `yield`, `annualized`, `entry point`, `return on collateral` | BLOCK | **BLOCK** — `P35_PROHIBITED_REPORT_PATTERNS` | **Keep.** The note rule correctly converts a report-fatal failure into a role-level withheld |
| `pivot`, `breakout`, `breakdown` | BLOCK | **PASS** | **Remove** — over-matching beyond any gate |

**Change:** drop `pivot|breakout|breakdown`; keep the rest.

This set was flagged at K3B §6 as not document-fatal, with the warning that
listing it would restrict analysts for no safety gain. It was added anyway from
a stale plan record and has since blocked ordinary prose such as *"a breakdown
of the holdings by sleeve is absent"*.

**Measured effect:** `no_facts_vocabulary` false positives 7 → 5, the residue
being the correctly gate-aligned `support`/`yield`.

## 4. Required addition — the rule-1 coupling (Claude G, N3-B review)

A coupling neither review had stated. `pivot`, `breakout`, and `breakdown`
**are** document-fatal when they sit within sixteen characters of a digit:

```python
# report_output_safety.py:175-180
re.compile(r"\b(?:support|resistance|pivot|breakout|breakdown)\b[^.\n]{0,16}?\d")
```

Independently verified: `breakdown at 412`, `breakout above 250`, and
`pivot near 88` are all fatal; the same words bare are safe; and `[^.\n]`
cannot cross a newline, so a digit in a composed table row on a later line
cannot couple to a note word on an earlier one.

**Therefore item 2 is safe only because of three facts that hold today:**

1. rule 1 (`no_facts_number`) bans every digit from note text;
2. the backend sentence frames introduce no digit;
3. `[^.\n]` cannot span lines into the composed tables.

**Rule 1 is now load-bearing for two independent decisions** — the item-1
argument in §2 and the item-2 removal here. If rule 1 is ever relaxed, item 2
silently becomes unsafe.

**Required test:** assert that note-derived prose in a composed section
contains no digit, so this dependency fails a test rather than a report.

## 5. F-4 ruling — no change to the advice boundary (Claude G, recorded)

The note-scoped advice check calls the **same `_advice_boundary_flag`** the
composed section faces, so its 9 false positives are genuine F-4 outcomes, not
a note-scoped invention. Measured triggers: `should` (action class), `will` and
`likely` (forecast class).

**Ruled: no change to F-4.** The recorded reasoning:

- F-4 is the no-advice legal boundary, and its costs are asymmetric — a false
  positive withholds one section, a false negative puts advice-shaped language
  into a financial report. Asymmetric costs justify an over-inclusive rule.
- `should`, `will`, and `likely` are already published to the model in the K3B
  §5 never-list. The model is breaking a stated instruction, so the remedy is
  compliance, not a rule change.
- The §6 recovery token map is the correct lever and is expected to absorb most
  of the residual.

Revisit only if, after N3-B, the residual is still dominated by
`advice_boundary` **and** is empirically blocking accepted runs — then as a
separate reviewed change with a documented A/B, never folded into another
slice.

## 6. Recovery token map (endorsed in concept; Codex B ratification pending)

`no_facts_vocabulary` and `advice_boundary` each fire on a single word the
current static instruction cannot name, so a re-ask is a coin flip and bounded
recovery cannot converge.

**Proposal:** extend recovery with a **closed token → static instruction map,
keyed only on which of our own published words matched.** Example:
`support` → *"Do not use the word support; state what the evidence establishes
instead."*

This stays inside the M2 §5 boundary: the lookup is closed, it echoes no model
text, and it discloses no validator internal — the keys are already published
to the model in the K3B §5 never-list, so there is no new disclosure at all.

## 7. Per-role survival proof (gates the next live-run request)

Concurred as the gate. Per analyst:

representative frozen synthetic fixtures → typed note of realistic role prose →
note validator clears → composed section clears its **unchanged** role
validator → `analysis_status = accepted`.

Each paired with a **negative control** proving the gate still fires when its
precondition is genuinely absent: a real month-name date (`no_facts_date`),
`support`/`yield` (`no_facts_vocabulary`), a digit (`no_facts_number`), a
snake_case token (`no_facts_internal_token`), a ticker (`no_facts_identity`),
and a `should` clause (`advice_boundary`). Plus the §4 coupling test.

**Standing regression:** the 54-clause grid is retained with its
false-positive rate asserted. This is the piece that stops the pattern
recurring — a future rule addition that raises the rate then fails a test
instead of a live run.

## 8. Accepted residuals

- `march`, `april` as ordinary English words (0 occurrences measured in the
  grid) and spelled-ordinal dates carrying no digits — canaried, not fixed.
- The ~26% post-fix false-positive rate, which is entirely F-4 per §5.

## 9. Sequence

Codex B ratifies the §6 recovery map → Codex C implements items 1, 2, and the
§4 coupling test → Claude G reviews. N3-A is with Codex C in parallel. No live
run until the §7 survival proof passes offline.
