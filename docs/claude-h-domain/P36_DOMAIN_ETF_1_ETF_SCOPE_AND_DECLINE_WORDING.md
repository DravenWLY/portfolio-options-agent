# P36-DOMAIN-ETF-1 — ETF scope and the honest decline

Status: domain ruling accepted by Claude G 2026-08-18. Q1 depends on a founder
product decision that is not yet made. Q2 and Q3 are cleared to ship
independently of that decision.

Owner: Claude H (portfolio and trading domain)

Reviewer: Claude G (architecture)

Scope: domain scope, reader wording, and where the boundary is disclosed. No
code, tests, or frontend work is authorised by this note.

## 1. What triggered this

The founder's first live run used symbol **DRAM**, a fund. The run produced no
analysis, and the interface said only:

> The deterministic review is ready, but the Agent Team analysis did not
> complete for this review.

Two problems, and they are different problems. The product declined an entire
category of instrument on the strength of one unbuilt evidence lane; and the
decline was worded as a malfunction rather than as a scope boundary.

## 2. Q1 — scope: analyze a fund with a reduced evidence contract

**Ruling: option (b).** The current refusal is not wrong about ETFs. It is
wrong about the *scope* of the refusal.

**Lead argument: the product's flagship insight is an ETF insight.** The
canonical worked example in `P35_T1_TRADE_IMPACT_METHODOLOGY.md` §1.6 and §2.4
is an account holding SMH that is about to buy NVDA. "You already hold this
exposure through a fund" is the single thing a self-directed investor most
reliably misses when acting manually, and it is why the ETF theme map (§2.2),
the `classified_coverage` honesty metric (§2.3) and the holdings-not-reviewed
caveat pattern (§2.5, §4.2) exist at all. Funds are also the most common retail
holding. The present gate removes the product's sharpest analysis from its most
common case.

**The schema already models a fund correctly; the gate is coarser than the
schema.** `schemas/reports.py` validates a confirmed `etf_or_fund` artifact
against a complete lane matrix:

| Lane | Requirement | Availability today |
| --- | --- | --- |
| `eod_history` | **required** | available |
| `company_profile` | not_applicable | — |
| `company_recent_filings` | not_applicable | — |
| `company_fundamentals` | not_applicable | — |
| `etf_profile` | required | `not_reviewed`, caveat `etf_evidence_contract_not_available` |
| `etf_holdings` | required | `not_reviewed`, same caveat |
| `etf_fund_events` | optional | `not_reviewed`, same caveat |

What genuinely has no contract is **fund-specific public evidence** — holdings
and fund profile. Everything else is supported today. Refusing the whole report
on that basis is the same error as refusing a stock review because the news lane
is unapproved.

**Role-by-role support on a fund:**

| Role | Status on a fund | Why |
| --- | --- | --- |
| Risk Manager | **fully supported** | Exposure, concentration, cash impact and reference points need no issuer evidence — only the portfolio snapshot and the trade intent. |
| Technical Analyst | **fully supported** | `eod_history` is required and present. Range, returns, drawdown, volatility and moving averages behave identically for a fund. |
| Fundamentals Analyst | **not applicable** | A fund has no issuer financials. This is a category fact, not a gap, and must render as one — consistent with §9.1 of the evidence-binding tables, where `not_applicable` is excluded from limitations. |
| News Analyst | **partial** | The FRED macro lane is instrument-agnostic and fully supported. The EDGAR lane is issuer-oriented, so fund filings (N-PORT, N-CSR, 497) degrade to an honest gap. |

**Two boundaries that keep (b) honest.** The fund-specific gap must be *named*,
never silently omitted. And no look-through claim may be made or implied while
constituents are absent — the honest sentence is the one already designed and
backend-rendered at §2.4: *"its holdings were not reviewed."*

### 2.1 Option (c), look-through, and why its freshness bar is low

Option (c) — decomposing a fund into its constituents — is not available today.
The founder's FMP account is free tier and ETF holdings sit behind the paid
tier. Two viable free paths exist:

- **SEC N-PORT** — public domain, no licence obstacle, roughly a 60-day
  reporting lag.
- **A reviewed static holdings map** covering only the funds the founder
  actually holds.

**The freshness bar for overlap is low, and this matters for source selection.**
"You already own NVDA through SMH" is a *structural* fact about a fund's
mandate, not a tactical one about today's weights. A semiconductor ETF held
semiconductors last quarter and holds them now. A quarterly source is therefore
adequate for the overlap finding, provided the as-of date is labelled and the
weight is presented as of that date rather than as current. This is the same
discipline the fundamentals lane already applies to statement periods. It does
*not* license a stale weight to be presented as a live one, and it does not
extend to anything price-like.

When constituents arrive, (c) **strengthens** (b) rather than replacing it: the
reduced contract is the floor, look-through is the ceiling.

## 3. Q2 — how the decline must read

The failure mode to design against is specific. A user who receives a full
report on a stock and a refusal on a fund will infer that the fund is riskier,
less legitimate, or a worse idea. The refusal is about **our evidence** and says
nothing whatever about merit. That inference is a form of advice we did not
intend to give, which puts the wording squarely inside the product's safety
boundary rather than beside it.

**Four rules for this wording:**

1. **Name the evidence lane, never the trade.** The subject of the sentence is
   our data, not the user's idea.
2. **State what *was* reviewed, not only what was not.** A notice listing only
   absences reads as condemnation.
3. **Say the disclaimer explicitly.** Implicit neutrality is not neutrality
   here; the user is actively drawing an inference and must be met head-on.
4. **Never use *cannot*, *unsupported*, *insufficient*, *failed*, or
   *incomplete* about the trade.** Each is true of our data and will be read as
   true of the idea.

**Rejected wording:** anything of the form *"not enough evidence to analyze this
instrument."* "Not enough" invites the reading that the instrument is opaque or
poorly documented. Funds are among the most extensively documented instruments
that exist — prospectus, N-PORT, N-CSR, daily published holdings. **We** have
not connected that documentation. The wording must not transfer our gap onto the
instrument. This reasoning is recorded here as the reason, not only the ruling:
any future wording that fails this test fails for the same cause.

## 4. Q3 — state the scope at symbol entry

**Ruling: yes.** Making a user wait through a full run to learn that their
instrument category is not covered is pure waste, and a late failure reads as a
malfunction rather than a boundary. Instrument kind is resolvable at entry, and
`resolution_status` already distinguishes `declared_only`, `unresolved` and
`confirmed`.

Three constraints:

- **Inform, do not block.** The user may legitimately want the deterministic
  portfolio math even in the interim state.
- **Not an error presentation.** No red, no validation styling. Error styling
  tells the user they did something wrong; they did not.
- **Honest about timing.** Before resolution the kind is only *declared*, so the
  entry-time note is conditional and the confirmed statement arrives with the
  review.

This is also the natural home for a standing "what this product reviews today"
statement, which the product currently lacks anywhere.

## 5. The boundary must be a stated product limitation

Today the fund boundary exists in exactly three places: a branch in
`services/reports/agent_team_report.py`, a `Literal` member in
`schemas/reports.py`, and a caveat code. Nothing user-visible and nothing
plan-visible says that fund reviews are limited.

**A limitation that exists only in code is one the product cannot honestly
disclose.** The founder's run is the proof: the interface reported a
malfunction because no layer above the gate knew that a scope boundary had been
reached.

Recommend two plan entries:

1. **A stated product limitation** — fund-specific evidence (holdings, fund
   profile) is not connected; company lanes do not apply to funds.
2. **A scoped task** — move from the current all-or-nothing refusal (a) to the
   reduced evidence contract (b).

## 6. Two surfaces must change, not one — correction to my first report

When I first reported this ruling I said the reader-facing fix was a display-
label gap in the §10.7 class and that no new code was required. That is only
half right, and the half that is wrong is the half the founder actually saw.
Correcting it here because it changes what gets routed: shipping a label alone
would leave the founder's symptom exactly as it is.

**Gap A — the reason code never reaches the reader.** This is what the founder
saw. `evaluate_generation_readiness_for_thread` returns
`etf_evidence_contract_not_available`, and `api/routes/reports.py` puts it on
the wire as a 409 whose body carries `reason_codes`. The client then discards
it: `safeChainError` in `frontend/src/pages/TradeReviewPage.tsx` maps *any* 409
on the Agent Team stage to one generic sentence and never inspects the body. A
repository-wide search confirms no consumer of `reason_codes` exists on this
path — the only `reason_codes` readers in the frontend belong to portfolio
context and dashboard freshness. The information is present, correct, and
thrown away one layer from the screen.

**Gap B — the code has no label.** `etf_evidence_contract_not_available` appears
in no display map in `services/reports/display_labels.py`. Should the lane
caveat ever reach a labeled render path it renders as the literal placeholder
"Unlabeled review detail." — the same §10.7 class as the four unmapped scope
caveats, and it should be fixed in that slice.

Gap A is the founder-visible defect; Gap B is latent. Both need the wording in
§7. Neither depends on the Q1 product decision.

**Note for whoever routes Gap A:** `etf_evidence_contract_not_available` is one
of seven members of `AgentTeamGenerationNotReadyReasonCode`. The other six
currently share the same generic sentence. Wording them is out of scope for this
ruling, but the fix for Gap A is a mapping table, and shipping it with a single
entry leaves six codes still reporting a malfunction. Worth a follow-on.

## 7. Exact text

Fixed, backend-rendered. No LLM generates any of this.

**7.1 — decline text, interim (a) state, while the full refusal stands:**

> This is a fund or ETF. Reviews of funds are not available yet, because fund
> holdings and fund profile evidence are not connected to this product. Nothing
> was reviewed for this symbol. This is a limit of the evidence connected to
> this product, not an assessment of the trade.

"Nothing was reviewed" is deliberately blunt. An honest refusal must not imply
partial coverage.

**7.2 — decline text, once (b) ships:**

> This is a fund or ETF. Company financials and company filings do not apply to
> a fund, and fund holdings data is not connected to this review. Portfolio
> impact, concentration and price context were reviewed; the fund's own holdings
> were not. To see what this fund holds, check the issuer's holdings page. This
> describes the evidence available to this review, not the merits of the trade.

**7.3 — display label for `etf_evidence_contract_not_available` (Gap B):**

> fund holdings and fund profile evidence are not connected to this product

Lower-case, no terminal period, matching the surrounding entries in
`CAVEAT_WARNING_DISPLAY_LABELS`.

**7.4 — symbol-entry note (Q3), declared but unconfirmed kind:**

> This looks like a fund or ETF. Fund holdings are not part of this review yet.
> You can still run the review for portfolio impact and price context.

**7.5 — symbol-entry note (Q3), confirmed kind:**

> This is a fund or ETF. Fund holdings are not part of this review yet. You can
> still run the review for portfolio impact and price context.

Under the interim (a) state, replace the second sentence of 7.4 and 7.5 with:
"Reviews of funds are not available yet."

## 7.6 — the remaining six reason codes (added 2026-08-20)

`etf_evidence_contract_not_available` is one of seven members of
`AgentTeamGenerationNotReadyReasonCode`. A mapping table with one entry leaves six
codes reporting what reads as a malfunction, so all seven now answer. The four
rules in §3 govern every one of them.

**Three name a scope or evidence fact the reader can act on.**

- `instrument_kind_unresolved` — "This symbol was not matched in the reviewed
  symbol directory, so no evidence was gathered for it. Nothing was reviewed.
  Check the symbol, or try again later. This is a limit of the directory
  connected to this product, not an assessment of the trade."
- `instrument_kind_not_confirmed` — "The instrument type for this symbol came
  from your entry and was not confirmed against the reviewed symbol directory.
  Because the evidence gathered depends on the instrument type, the review was
  not run. This is a limit of what the product has confirmed, not an assessment
  of the trade."
- `required_evidence_unavailable` — "Some of the evidence this review requires
  was not available for this symbol. Portfolio impact and concentration were
  still reviewed from your saved snapshot; the public evidence was not. This
  describes the evidence available to this review, not the merits of the trade."

The middle sentence of the third is only true because this gate runs after the
deterministic review is saved. If that ordering ever changes, drop it — rule 2
says state what *was* reviewed, and claiming a review that did not happen breaks
the same rule from the other side.

**Three share one string, and it must stay identical.**

`public_evidence_not_prepared`, `evidence_privacy_validation_failed` and
`frozen_evidence_replacement_forbidden` all render:

> "This review could not be prepared for analysis. Nothing about the trade was
> assessed, and nothing about it went wrong. You can try again."

These are our own faults, not scope boundaries. Distinguishing them would tell a
reader that a privacy validator rejected their artifact, or that a source
replacement was attempted against their frozen evidence. Neither is actionable,
both are alarming, and the second is internal mechanism a reader should never
see. Rendering one sentence for all three keeps the reader boundary that
`api/routes/reports.py:138` already keeps on the saved-artifact path, even though
the codes themselves are on the wire.

"Nothing about it went wrong" is doing real work: it is the rule-3 disclaimer for
the case where a user has the strongest reason to assume their trade tripped
something.

**Shipped and guarded.** `TradeReviewPage.tsx` `AGENT_TEAM_DECLINE_SENTENCES` is
now a total `Record`, not a `Partial`, so a new reason code cannot be added
without wording. Tests assert that no sentence uses *cannot / unsupported /
insufficient / failed / incomplete*, that no raw code reaches the reader, and
that the shared sentence leaks no mechanism.

## 8. Open items

- **Founder / Codex A:** adopt (b)? It changes what the product does, so it is a
  product decision, not a domain one.
- **If (b) is approved:** Codex B contracts the reduced ETF evidence path — the
  lane matrix already exists, so the change is that the report-level gate stops
  treating unbuilt fund lanes as a whole-report refusal — then Codex C
  implements.
- **DONE 2026-08-20:** Gap A wiring (§7.1), Gap B display label (§7.3), and the
  six remaining reason-code sentences (§7.6). All seven codes now answer.
- **Deferred:** option (c) source selection between N-PORT and a static map.
- **Watch:** the backend `AgentTeamGenerationLimitationNotice` literal and the
  frontend table now both carry the fund sentence. Backend wording wins when
  present, so they cannot disagree at render time, but they can drift in source.
  Worth collapsing to one owner when someone next touches this path.


## 9. Option (b) — ADOPTED, THEN HELD. DO NOT BUILD THIS YET.

> ## ⛔ HELD — this is a specification, not an assignment
>
> **The entire ETF track is held, contract included, until the analyst pipeline
> produces.** Claude G, 2026-08-20, reversing an earlier assignment to Codex B
> that should not be acted on. Read this box before reading anything below it: a
> spec this detailed invites being mistaken for a work order.
>
> **Why.** Option (b) removes the refusal so a fund gets a report. That report
> runs through the same four analysts, which today produce `offered=0` and are
> refused. So (b) shipped now would replace an honest "fund reviews are not
> available yet" with a page carrying no analysis. **That is worse than the
> refusal it removes**, in exactly the dimension the product is being judged on.
>
> **And it would be unverifiable.** The test of a good fund implementation is
> whether a fund report says something a stock report does not. With the analysts
> silent, a correct implementation and a broken one render the same empty page.
> Nobody could review it. See §9.6.
>
> **Release condition:** the v5 analyst activation is through and analysts are
> producing. Everything below then applies unchanged.

**Decision: the founder adopted option (b) on 2026-08-20**, and Claude G held it
the same day for the reason above. The adoption stands; the build does not start.
§2 is the reasoning; this section is the specification, and it exists so that
nobody has to re-derive the boundaries from the argument when the hold lifts.

Domain specification only. The contract is Codex B's and the implementation is
Codex C's. **Neither is assigned.**

### 9.1 Three changes, in dependency order

**(1) Construct the company lanes as `not_applicable` for a fund.** This is the
one that is not obvious and it must land first.

> **RECORDED AS A DEFECT, not as ETF scope** (Claude G, 2026-08-20). This is not
> a thing (b) needs built; it is a thing that is already wrong. The system
> records `not_reviewed` for a lane it cannot have reviewed, which asserts
> something it does not know. `not_applicable` is the true state. It is dormant
> only because the refusal hides it, and it bites the day (b) ships — so it
> survives the hold as a defect even though (b) itself does not survive as work.

`_build_prepared_public_evidence` (`services/reports/public_evidence.py:753`)
builds `public_fundamentals_snapshot` from the FMP provider with **no
instrument-kind check**. For a fund it will attempt a company-fundamentals fetch
and record whatever comes back — `not_reviewed` or `not_available`, never
`not_applicable`. Two things then go wrong, and both are silent:

- The fundamentals section reports an **absence** where the truth is a
  **category fact**. A fund has no issuer financials. Saying they "were not
  reviewed" implies they exist and we skipped them.
- `_calc_freshness_inventory` skips a section only when it is `not_applicable`
  or policy-marked (`tools/calculations.py:1161`). A lane marked `not_reviewed`
  stays in the inventory, and since `fundamentals_analyst` ranks
  `public_fundamentals_snapshot` **first** in its materiality order, Tier-1
  `not_reviewed` wins the ranking. **A fund report's stated primary limitation
  would be "public fundamentals snapshot was not reviewed for this report"** —
  which is false for a fund. It is not unreviewed; it does not exist.

So `company_profile`, `company_recent_filings` and `company_fundamentals` must be
constructed `not_applicable` for `etf_or_fund`, matching what the readiness
projection already claims about them.

**(2) Downgrade `etf_profile` and `etf_holdings` from `required` to `optional`,
keeping their caveat.** The schema currently pins them `required` +
`not_reviewed`, so any honest readiness derivation counts them unavailable and
readiness can never leave `not_ready`. Option (b) is unreachable without this.

The ruling: **`required` means the report cannot be honest without the lane.**
That was true when the alternative was silence. It is not true now. A review that
reports portfolio impact, concentration and price context, and *names the
holdings lane as not reviewed*, is honest without holdings. Holdings **upgrade**
the review — that is option (c), look-through — they are not a precondition for
it.

The caveat `etf_evidence_contract_not_available` stays on both lanes. Optional
must not become invisible: §2's boundary is that the fund-specific gap is
**named, never silently omitted**. When the holdings contract lands they may
return to `required`, or stay optional and simply become available.

**(3) Remove the blanket refusal and derive readiness.** Delete the ETF branch at
`services/reports/agent_team_report.py:357` so a fund flows into
`_public_evidence_preparation_readiness` like an operating company, and replace
the `readiness != "not_ready"` raise in the ETF branch of `schemas/reports.py`
with a derivation over the fund's **applicable required** set, which after (2) is
`eod_history` alone.

### 9.2 Per-role disposition on a fund

| Role | Disposition | Requirement |
| --- | --- | --- |
| Risk Manager | runs, fully supported | needs no issuer evidence — portfolio snapshot and trade intent only |
| Technical Analyst | runs, fully supported | `eod_history` required and present |
| Fundamentals Analyst | **not applicable** | must render as a category fact, never as a gap; excluded from limitations per §9.1 of the evidence-binding tables |
| News Analyst | runs, partial | FRED macro lane is instrument-agnostic; EDGAR is issuer-oriented, so fund filings degrade to an honest named gap |

**Open question against defect (1), unowned and unanswerable today.** Does the
fundamentals role render `not_applicable` as a category fact, or does it compose
a section *about* the not-applicability? Recorded here against the defect rather
than as its own thread, because it cannot be answered until the analysts produce
— which is the same gate the hold turns on.

**The agent-team runner has no instrument-kind awareness whatsoever** — `grep -rn
"etf_or_fund" backend/app/services/agent_team/` returns nothing. Every gate is
upstream in `agent_team_report.py`. So once the refusal is removed the runner will
plan and run all four roles on a fund, fundamentals included. Either the runner
learns the fund case, or change (1) must make the fundamentals lane
`not_applicable` convincingly enough that the role's own absence handling
produces the right answer. **(1) is the cheaper and more honest route** — the fact
belongs in the evidence, not in a role rule — but somebody must verify the
fundamentals role actually renders `not_applicable` as a category fact rather
than composing a section about it.

### 9.3 Reader wording switches from §7.1 to §7.2

The interim full-refusal sentence (§7.1) is retired the moment (b) ships;
`TradeReviewPage.tsx` `AGENT_TEAM_DECLINE_SENTENCES` and the backend
`AgentTeamGenerationLimitationNotice` literal both carry it today and both change
together. A fund that now produces a report must not also carry a sentence saying
reviews of funds are unavailable.

### 9.4 What must never be claimed

Unchanged from §2 and binding on (b):

- **No look-through, stated or implied,** until constituents exist. The honest
  sentence is the one already designed and backend-rendered at
  `P35_T1_TRADE_IMPACT_METHODOLOGY.md` §2.4: *"its holdings were not reviewed."*
- **No inference from the fund's name or theme map to its contents.** The theme
  map places a fund in one bucket; it does not tell us what the fund holds.
- **The fund-specific gap is always named.** A report that quietly omits it is
  worse than the refusal it replaced.

### 9.5 Acceptance

A fund review is correct when: the fundamentals lane renders as not applicable
rather than unavailable; the stated primary limitation is not the fundamentals
lane; portfolio impact, concentration and price context are present; the holdings
gap is named exactly once and not as a defect of the trade; and no sentence
implies anything about what the fund holds.


### 9.6 The unverifiability test — why this is held, generalised

The reason this track is held is worth stating as a rule, because it is not about
ETFs:

> **If a correct implementation and a broken one would render the same output,
> the work cannot be reviewed, and "the suite is green" becomes the only
> available evidence.**

Build in that state and nobody — not the reviewer, not the founder, not the agent
who wrote it — can tell the two apart. This slice produced three misdiagnoses
that a rendered-output check would have caught and a green suite did not, so that
is the evidence to trust least.

Applied forward, it also gives the release condition a shape: **(b) is ready to
build when a fund report would visibly differ from a stock report.** Until a
fundamentals section carries its named lane instead of prose about missing
calculations, that difference does not exist to observe.

Companion rule from the same reversal: **file independence is not task
independence.** The ETF track and the activation track touch different files,
which is why they looked parallel. The ETF track's *output* depends on the
analyst pipeline, so it is downstream. Non-collision is not the axis that decides
sequencing.
