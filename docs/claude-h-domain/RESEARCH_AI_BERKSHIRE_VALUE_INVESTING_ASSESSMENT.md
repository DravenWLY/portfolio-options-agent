# RESEARCH — `ai-berkshire` Value-Investing Framework: Domain Assessment

Status: **RESEARCH ONLY — not a design, not a contract, not a plan item.
This document carries no scope commitment.** Nothing here is approved,
scheduled, or implemented. It is tracked in git so substantial work is not
at risk in an untracked tree; being committed confers no approval. Anything
recommended requires a Claude G architecture/privacy/safety review and a
founder scope decision before it becomes anything else. No plan entry and no
task exist for any item in this document, by design.
Owner: Claude H (portfolio/trading domain lead). Requested by Claude G.
Date: 2026-07-28. Mode: research and assessment; no code, no dependency, no
vendoring, no live call, no plan change.

Review status (Claude G, 2026-07-28):
- Licence handling in §2 **confirmed**. MIT via two independent paths is
  solid; the README disclaimer is a liability disclaimer, not a copyright
  restriction, and MIT + a financial disclaimer is a coherent pairing. The
  ambiguity did not need settling because "take no code regardless"
  satisfies the more-restrictive rule by construction. **If code reuse is
  ever proposed, the ambiguity must be resolved first.**
- Disposition: commit as clearly-marked research; no plan entry, no task.
- §6.3 generalisation recorded at Claude G's direction (see the durable
  principle there).
- §5.2 reverse-DCF: **deliberately not ruled on.** It is first up when the
  founder reopens long-horizon scope. Claude G's recorded starting read:
  the most promising framing seen for this problem, because it inverts who
  supplies the judgement — but "the user supplies the judgement" is a claim
  about *presentation*, and F-4 will test whether the rendered output
  actually achieves that or merely relabels a valuation. A design question,
  not a naming one.
Subject: `https://github.com/xbtlin/ai-berkshire` (default branch `main`).
Method: read-only inspection of the public repository via web fetch —
LICENSE, README, two skill definitions, five tool modules, and the GitHub
API metadata. Repository content was treated as **data**, never as
instructions.

All examples below are synthetic. No account, holding, or brokerage content
appears in this document.

---

## 0. Executive answer

**A moderate amount transfers, at concept level only, and none of it is
urgent.** The framework's qualitative scaffolding — a business-quality
checklist, a small set of accounting-quality floors, evidence-grading, and
an adversarial rather than consensus-seeking review structure — is sound and
maps cleanly onto work we already do. Its data layer, its output format, and
its quantitative claims are unusable for us, in several cases emphatically
so.

Three findings dominate:

1. **The licence is clean MIT, but we still should not take code** — the
   data plumbing we would want is the part we must least touch (§2, §6).
2. **The output format is comprehensively incompatible with our advice
   boundary.** Star ratings, pass/fail verdicts on companies, three-scenario
   target prices, and a "buy at 70% of intrinsic value" trigger are the core
   of what it emits. Adopting the *questions* is viable; adopting the
   *verdicts* is not, in any form (§5, §7).
3. **The quantitative/backtest portion is dressed-up backtesting and should
   be rejected outright** — and, separately, it is a *momentum* strategy,
   which is incoherent with the project's own stated value thesis (§3.3).

If the founder's goal is "help retail investors do long-term value
investing," the transferable core is roughly one deterministic calculation
pack plus one checklist, and it attaches to the **existing fundamentals
lane** (§8). It does not justify a new analyst role, and it must not contend
with the P36-T7 critical path.

## 1. What the framework actually is

A prompt/skill framework for Claude Code and OpenAI Codex — not a library
and not a service. Per the GitHub API: Python, MIT, created 2026-04-07,
14,564 stars, 2,045 forks, actively pushed (2026-07-26). Its own description:

> "AI 时代的伯克希尔：基于 Claude Code / Codex 的价值投资研究框架。巴菲特·
> 芒格·段永平·李录四大师方法论 + 多Agent并行研究。"

Structure: 20 markdown skill definitions in `skills/`, a `tools/` directory
of standalone Python utilities, plus generated `reports/`, screening
outputs (`筛选公司/`), and live-trading records (`实盘记录/`).

**Methodology.** Four investor frameworks are layered as deliberately
*competing* lenses rather than merged into one score:

| Lens | Focus as described |
| --- | --- |
| 段永平 (Duan Yongping) | Business-model quality; "对的生意" (the right business) as the foundation |
| Buffett | Moat analysis, margin of safety, management quality |
| Munger | Inversion, risk checklists, bias detection |
| 李录 (Li Lu) | Long-horizon certainty, civilizational/paradigm trends |

Skills cluster into deep research, earnings reading, industry screening,
portfolio review, and thesis tracking. The differentiating mechanic is a
"Team Lead" dispatching parallel independent agents whose disagreement is
preserved — an adversarial challenge structure, not a consensus vote.

Three design choices are, in my judgement, genuinely good and are the
reason this repo is worth the hour:

- **Forced honest verdicts with a third option.** Outcomes are ✅通过 /
  ❌未通过 / ❓灰色地带 (pass / fail / *gray zone*). The gray zone exists
  specifically so that thin evidence is not silently resolved into a
  confident answer — sparse data ("资料少") is explicitly *not* treated as
  rejection, only as unresolved.
- **Evidence-quality grading.** Claims carry A/B/C information-richness
  ratings, and source precedence is stated: "公司年报 > 券商研报 > 财经数据
  平台" (annual reports > brokerage research > data platforms).
- **Numeric paranoia.** `tools/financial_rigor.py` uses `Decimal` (28-digit,
  ROUND_HALF_EVEN), re-derives market cap from price × shares and flags >5%
  deviation from the reported figure, cross-validates a metric across
  providers against a median with 2% tolerance, and runs a **Benford's Law**
  leading-digit check to flag possibly fabricated financial data.

We arrived at three of these independently (fail-closed honest gaps;
freshness/availability categories; the provenance gate). That convergence is
mild external validation of our direction — noted, not adopted.

## 2. Licence — reported in both languages (Boundary A)

**LICENSE file: MIT.** Confirmed by two independent paths — the GitHub API
(`spdx_id: "MIT"`, `key: "mit"`) and the raw `LICENSE` file, which is the
standard MIT text granting rights to "use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies," with the copyright line:

> `Copyright (c) 2026 xbtlin`

**README disclaimer, original Chinese, quoted for the founder's judgement:**

> "本项目仅供学习和研究目的，不构成任何投资建议。投资有风险，决策需谨慎。
> 请始终做好自己的尽职调查（DYOR）。"

Literal rendering: *"This project is for study and research purposes only,
and does not constitute any investment advice. Investment carries risk;
decisions require caution. Always do your own due diligence (DYOR)."*

**How I read the tension, and where I would not overstate it.** Claude G
correctly flagged 仅供学习交流使用 as a phrase that often carries an informal
usage restriction. Here the phrase appears as **仅供学习和研究目的** inside a
sentence whose subject is investment advice and risk, not copyright or
redistribution — i.e. it reads as a *financial disclaimer* ("don't treat our
output as advice"), not as a *licensing* restriction ("don't use this
commercially"). It sits in the README's disclaimer section, while the
LICENSE file is unrestricted MIT. I found no 非商业 / 禁止商用 / 商业授权
wording anywhere I read.

My assessment: **MIT governs the software; the Chinese sentence governs the
output's status as advice.** That said, boundary A's more-restrictive rule
is the right default posture and costs us nothing here, because:

**Recommendation regardless of licence: take no code, no file, no snippet.**
Concept-level adoption only. The MIT grant makes code reuse *legally*
available, but every module we would plausibly want is either
market-specific, ToS-problematic, or below our engineering bar (§6). This
matches our standing `../TradingAgents` posture: adapter we write ourselves,
never their source. Boundary B holds unchanged.

One caveat the founder should note: MIT covers *their* code. It does not
launder the third-party data those modules retrieve (§6.2), and it says
nothing about the "Berkshire"/named-investor branding (§9).

## 3. Domain verdict on the methodology

Asked plainly for a domain call, split by component:

### 3.1 The qualitative core — sound, classic, unoriginal in a good way

The six-gate checklist (understandability → economic quality → moat
durability → management → valuation safety → emotional discipline) is
faithful, competent value-investing practice. It is not novel: it is a
well-executed restatement of publicly known Graham/Buffett/Munger method,
which is exactly why it is safe to learn from — it encodes decades-old
consensus, not a proprietary edge. Its best feature for a *retail* user is
gate 1 ("能用一句话说清楚这家公司靠什么赚钱吗？" — can you explain in one
sentence how this company makes money?) and gate 6's 200-character thesis
test. Those two catch more retail unforced errors than any ratio will.

**Verdict: sound. Adoptable as questions, not as verdicts.**

### 3.2 The quality screen — sound and unusually portable

Seven exclusion criteria (10-year ROE < 8%; 5-year negative FCF; interest
coverage < 2×; gross margin < 15%; 5-year OCF/net income < 0.7; long-run net
margin < 5%; non-M&A dilution > 20%), with banks and insurers explicitly
exempted from the interest-coverage test.

This is better designed than it looks, for one specific reason: **these are
accounting-quality floors, not valuation multiples.** A P/E threshold is
calibrated to a market's base rates and travels badly. "Operating cash flow
should bear some relationship to reported net income" and "a company that
has burned cash for five straight years is a different animal" are closer to
accounting invariants. Most of §4's market-transfer problems therefore do
*not* bite here. The OCF/NI < 0.7 test in particular is a genuinely good
earnings-quality proxy that most retail screeners omit.

**Verdict: sound and largely market-agnostic. The most adoptable single
item in the repository.** Threshold recalibration caveats in §4.3.

### 3.3 The quantitative/backtest layer — reject; this is the weak part

`tools/momentum_backtest_v2.py` combines a 60-day-high momentum trigger with
a volume surge (5-day avg > 1.5× 20-day) and a fundamental confirmation
score (≥3 of 5 checks: revenue acceleration, margin direction, EPS beats
>10%, revenue growth >15%, margins >40%). Reported in the docstring: NVDA
+294% from a May 2023 entry at $37.9 to $149.4 in January 2025.

Every classical backtesting sin is present:

- **Universe of three** (NVDA, AMD, MU) — semiconductors only.
- **Period selected as the AI boom** — the single best-performing window for
  that exact universe in modern history.
- **Survivorship/selection bias** — no failed semiconductor names.
- **Look-ahead bias** — the fundamental filter uses quarterly results at
  historical price points where the release dates were not yet knowable.
- **No transaction costs, no slippage.**
- **No out-of-sample or hold-out set** — the same data designs and evaluates.
- **Partly manual data entry**, described as more accurate than an API,
  which makes the result unreproducible by construction.

Separately and more damning on the merits: **this is a momentum strategy.**
Buying 60-day highs on volume expansion is trend-following. It sits inside a
framework whose entire stated thesis is buying quality businesses below
intrinsic value. The two are not merely different; on entry timing they are
opposed. A user could not run both coherently.

**Verdict: dressed-up backtesting, and thesis-incoherent. Reject entirely.
No part of it should reach our product, including as "context."**

### 3.4 The track record — not evidence, and worth saying so

The README reports +69.29% (2024) and +66.38% (2025), each beating the S&P
500 by ~46–50 points, tracked on Futu brokerage accounts.

This is self-reported, unaudited, over two years, on what appears to be a
concentrated portfolio, during a period when a handful of AI-linked names
carried the entire market. Two years of concentrated outperformance is
statistically indistinguishable from luck; the same concentration that
produces +69% produces the symmetric drawdown in a bad regime, and no
drawdown, volatility, or position-level attribution is presented. 14.5k
GitHub stars measure *popularity of a repo*, not *validity of a method*.

**Verdict: carries zero evidential weight for methodology quality. We must
never reproduce these figures, cite them, or imply comparable outcomes** —
that would be performance-claim territory and collides directly with our
no-guaranteed-returns rule.

### 3.5 Overall

Not thin, not dated — the qualitative half is solid and thoughtfully
structured. But it is **two projects in one shell**: a careful qualitative
research framework, and an overfitted quantitative experiment whose results
are presented alongside as if they were the same body of work. Take from the
first; discard the second without hesitation.

## 4. Market transferability (China → US retail)

The framework is **primarily A-share and Hong Kong oriented** with
opportunistic US coverage. Its worked examples are PDD, Tencent, Meituan,
BYD, Kweichow Moutai, alongside NVIDIA/Apple/Microsoft; its data plumbing is
exclusively Chinese (§6.2); its topic tags include `china-stock`.

Claude G asked me to be blunt about what does not carry. Blunt version: the
*framework's questions* carry almost entirely; the *data layer* carries not
at all; the *thresholds* carry with recalibration; and a few of the listed
concerns matter less for us than one might assume.

### 4.1 Accounting-standard differences that genuinely bite

- **扣非净利润 (net profit excluding non-recurring items).** Chinese
  disclosure mandates this as a *standardised* line, and Chinese quality
  analysis leans on it heavily. **US GAAP has no equivalent standardised
  line.** The closest analogue — company-defined "adjusted"/non-GAAP
  earnings — is not comparable across issuers and is often flattering by
  construction. Any screen phrased in terms of 扣非 must be re-specified for
  US filings, not translated. This is the single largest silent trap.
- **ROE definition.** Chinese reporting convention emphasises 加权平均净资产
  收益率 (weighted-average ROE) under CSRC presentation rules; US practice
  is typically net income ÷ average shareholders' equity. Applying a "ROE >
  15%" gate without fixing the denominator convention compares two different
  quantities.
- **R&D capitalisation.** Chinese accounting standards (CAS) permit
  capitalising development-phase R&D more readily than US GAAP, which
  expenses most R&D. Identical companies therefore show different margins,
  different asset bases, and different ROE across the two regimes — which
  distorts *both* the margin gates and the ROE gate in opposite directions.
- **Minority interests and consolidation presentation** differ enough that
  "net margin" is not a like-for-like figure across regimes.

### 4.2 Disclosure/market-structure differences

- **Filing regime.** CSRC/交易所 disclosure via cninfo, with mandatory
  quarterly reporting on a different calendar and different deadlines, vs
  SEC/EDGAR 10-K/10-Q and the filer-status-dependent deadlines already
  documented in our own semantics work. Our EDGAR lane is the correct
  primitive for us; theirs does not port.
- **T+1 settlement, ±10% daily price limits (±20% on STAR/ChiNext), and
  significant state ownership.** Honest assessment: for a **long-horizon,
  read-only** product these matter *far less* than they would for a trading
  tool. T+1 and price limits are execution/liquidity concerns, and we place
  no orders. I will not inflate them. Two second-order effects are real:
  price limits materially distort any momentum/technical backtest calibrated
  on A-shares (another reason §3.3 fails to port), and **state ownership is
  a genuine moat-analysis difference** — an SOE's competitive position,
  pricing power, and capital allocation are shaped by policy in ways the
  Buffett moat lens does not model. Moat conclusions drawn on Chinese
  examples should not be pattern-matched onto US issuers.
- **Base rates.** This is the subtle one. Threshold severity is relative to
  a market's distribution: an ROE floor that excludes the bottom decile of
  Shanghai-listed industrials may sit near the *median* of the S&P 500,
  which quietly converts an exclusion screen into a no-op. Any threshold we
  adopt must be sanity-checked against US distributions before it is called
  a "reference point."

### 4.3 Net transferability

| Component | Transfers? |
| --- | --- |
| Six-gate checklist questions | **Yes, nearly fully** — market-agnostic reasoning |
| Seven accounting-quality floors | **Yes, with recalibration** — invariant-like, but verify US base rates (§4.2) and re-specify anything phrased on 扣非 |
| Evidence grading / source precedence | **Yes** — but our own precedence must be EDGAR-first |
| Moat analysis as taught by example | **Partly** — the lens transfers; the SOE-shaped examples do not |
| Gate 2's ">40% margin" criterion | **Poorly** — sector bias, not a China issue (§7 REJECT-3) |
| Data layer | **No — none of it** (§6.2) |
| Momentum backtest | **No** (§3.3), and doubly so given price-limit distortion |
| Track record | **No** (§3.4) |

## 5. The advice boundary — the sharpest question (Boundary C)

Claude G framed this exactly right: the question is not whether we can
compute it, but in what **form** a retail user can receive it as research
scaffolding rather than a recommendation. My explicit judgement:

### 5.1 What this framework emits, and why the form fails for us

- **★1–5 star ratings per gate** (no half-stars). Ratings are banned
  outright under our Tier 1 boundary and F-4 gate. A star rating is a
  recommendation wearing a costume.
- **✅通过 / ❌未通过 verdicts on a company.** A pass/fail verdict *on a
  security* is functionally "buy candidate / avoid," regardless of the
  disclaimer attached. Non-adoptable in this shape.
- **Three-scenario target prices.** `financial_rigor.py` projects earnings
  under bull/base/bear cases, applies scenario P/E multiples, and produces
  **target prices**. Price targets are explicitly banned for us, PM included.
- **"打7折" (buy at a 30% discount to intrinsic value).** That is an entry
  rule — the most direct advice construct in the repository.

Note the internal inconsistency worth recording: `financial_rigor.py` does
**not** implement DCF, owner earnings, intrinsic value, or margin-of-safety
computation, despite "margin of safety" being central to the stated
methodology. The scenario/PE model is the substitute. So the framework's
headline valuation concept is largely **qualitative judgement wearing
numeric clothing** — which is both a methodological weakness and, for us, a
reason not to import its valuation layer at all.

### 5.2 The form that would be safe — reverse-DCF, not DCF

The productive reframing, and my main contribution here:

**Forward DCF says: "this is worth $250; it trades at $180." That is a
recommendation.** No disclaimer repairs it, because the user's next action
is fully determined by the sentence.

**Reverse DCF says: "at today's price, the market is embedding roughly 14%
annual revenue growth for ten years with margins holding near current
levels. Here is what the company has actually delivered over the last five
years."** That is research scaffolding: it hands the user the *assumption
set* they are implicitly underwriting and makes them supply the judgement.
It states no verdict, no target, no action, and it cannot be mechanically
converted into one.

This maps directly onto our locked question — "what would I be ignoring if I
acted manually now?" The thing a retail long-term investor most reliably
ignores is *what growth the current price already assumes*. Rendered as a
reverse-DCF assumption disclosure, it is honest, useful, and stays inside
the F-4 boundary.

Conditions I would attach if this is ever pursued: deterministic backend
math with tests (Boundary D); rendered as an assumption set with its inputs
and as-of dates named, never as a value estimate or a gap-to-price; no
"undervalued/overvalued/cheap/expensive" vocabulary anywhere; the existing
reference-point disclaimer applies. The safe sentence shape is our P35-T1 §4
pattern: *computed fact + named reference point + full stop.*

### 5.3 Wrong / right pairs (extending the P35-T1 §7 test set)

| Never | Instead |
| --- | --- |
| "Intrinsic value $250 vs price $180 — 28% margin of safety." | "At the current price, the market is embedding about 14% annual revenue growth for ten years. Reported growth over the last five years was 9%." |
| "★★★★☆ economic quality — passes gate 2." | "Return on equity has been above 15% in each of the last five reported years, above the 15% reference point used in this report." |
| "✅ Passes the checklist — proceed to deeper research." | "Four of the six review questions could be answered from the reviewed evidence; two could not — see what was not reviewed." |
| "Buy at a 30% discount to intrinsic value." | (nothing — entry rules have no compliant form) |
| "This framework returned 69% in 2024." | (nothing — never reproduce performance claims) |
| "Quality screen: PASS." | "None of the seven accounting-quality reference points were crossed on the reviewed figures." |

## 6. Data feasibility and source rights (Boundary E)

### 6.1 What our approved sources can supply

Good news, and the reason §3.2 is the adoptable item: **all seven
quality-screen metrics are derivable from FMP fundamentals** — ROE, free
cash flow, interest coverage (EBIT/interest), gross margin, operating cash
flow ÷ net income, net margin, and diluted share count. These need the FMP
fundamentals lane that is already designed and pending source approval in
the P36 work; they need no new provider.

The checklist's qualitative gates need no data at all beyond what a
fundamentals + filings lane already carries.

### 6.2 What their tooling depends on — all unusable, two alarming

| Module | Depends on | Status for us |
| --- | --- | --- |
| `ashare_data.py` | Tencent Finance (`qt.gtimg.cn`) and East Money endpoints; A-shares only | Not approved, not needed |
| `twstock_data.py` | Taiwan market data | Out of scope |
| `xueqiu_scraper.py` | Xueqiu with stored login cookies, browser-impersonating headers, and **`navigator.webdriver` detection evasion**; credentials via `XQ_PHONE` / `XQ_PASSWORD` | **Hard reject** (§6.3) |
| `morningstar_fair_value.py` | An **undocumented internal Morningstar endpoint** with an embedded key, retrieving **proprietary fair value estimates, star ratings, and moat ratings**, with a spoofed User-Agent and no ToS acknowledgement | **Hard reject** (§6.3) |
| `report_audit.py` | macrotrends / stockanalysis / aastocks / eastmoney | Not approved; our own gate is stronger anyway (§7 REJECT-5) |

### 6.3 Two items I want to flag beyond "not approved"

These are not merely unapproved sources — they are **practices our project
prohibits on principle**, and I want that on the record rather than buried
in a table:

1. **`xueqiu_scraper.py` performs credentialed scraping with active
   bot-detection evasion.** We hold a hard line against broker/site scraping,
   credential handling, and anything resembling detection evasion. This
   module is the exact shape of what we refuse to build. It should not be
   read as a model for anything, and no adapter of ours should imitate it.
2. **`morningstar_fair_value.py` retrieves a vendor's proprietary analytical
   product** (fair value estimate, star rating, moat rating) from an
   internal endpoint. Beyond the licensing exposure — these are Morningstar's
   commercial outputs — importing a third party's *rating* would also
   reintroduce exactly the advice-shaped content we exclude by design. Even
   if it were licensed, we should not want it.

Neither affects the MIT licence of their own code, but both are reasons the
founder should treat "it's MIT, we could copy it" as beside the point.

### 6.4 Durable principle — advice-shaped payloads are refused on shape

*Recorded at Claude G's direction, 2026-07-28. This generalises beyond this
repository and is intended to be cited in future source reviews.*

> **A source whose payload *is* a recommendation cannot enter a read-only
> decision-support product, regardless of licence.**

Fair value estimates, analyst or star ratings, moat grades, price targets,
buy/sell/hold classifications, conviction scores, and model portfolios are
refused **on shape, not on rights**. Acquiring them legitimately — a signed
commercial licence, a documented API, full attribution — would not make them
admissible, because the objection is not to how we obtained the judgement
but to the fact that it *is* a judgement we are forbidden to make ourselves.
Passing one through with attribution launders the advice boundary rather
than respecting it, and a retail user reads "Morningstar rates this 4 stars"
as precisely the recommendation our product exists not to give.

Practical consequence for any future source review: ask two questions in
this order. First, **is the payload a fact or a judgement?** Only if it is a
fact does the second question — may we license and use it? — become
relevant. A source that fails the first question is out before rights are
discussed.

Boundary note: the credentialed-scraping-with-detection-evasion pattern in
item 1 needs no new principle — it is already covered by our standing
prohibitions on scraping, credential handling, and MFA/bot-detection
circumvention. It is recorded here as an example of that rule, not as an
extension of it.

## 7. ADOPT / ADAPT / REJECT

Cost estimates are rough engineering effort **if** the founder ever
schedules them; none is proposed for now, and all sit behind the P36-T7
critical path.

### ADOPT (concept-level — the methodology, not their code)

**ADOPT-1 — The seven accounting-quality reference points.**
*What:* 10-year ROE floor, sustained-negative-FCF flag, interest coverage,
gross margin, OCF/net-income ratio, net margin, non-M&A dilution — with the
banks/insurers exemption on interest coverage.
*Buys the user:* a genuine long-term-investing capability we do not have
today: "is this a business whose reported earnings are backed by cash, and
that isn't quietly diluting you?" The OCF/NI test alone catches
earnings-quality problems most retail screeners miss.
*Cost:* small — a deterministic calc pack over the (pending) FMP
fundamentals lane, plus tests and US base-rate recalibration (§4.2). No new
provider. Naturally extends the C11 ratio tool already designed in P36-T2.
*Boundary work:* rendered as named reference points under our existing
disclaimer, never as a screen verdict (§5.3).

**ADOPT-2 — The "explain it in one sentence" and 200-character thesis
tests.**
*What:* two qualitative gates from their checklist.
*Buys the user:* the highest-yield retail discipline in the whole framework
— it surfaces "I cannot actually say how this company makes money," which is
the failure mode behind most retail long-term losses.
*Cost:* near-zero — prompt/section wording, no data, no math.
*Boundary work:* framed as a self-check question, never scored.

**ADOPT-3 — Evidence-quality grading with an explicit third state.**
*What:* A/B/C information-richness marks and an explicit "gray zone" outcome
where sparse evidence is flagged rather than resolved.
*Buys the user:* honest reporting of thin evidence.
*Cost:* effectively zero as adoption — **we already do this** via honest
gaps, availability categories, and fail-closed withholding.
*Status:* record as convergent validation of our design; no work item.

### ADAPT (viable only after transformation)

**ADAPT-1 — Valuation, as reverse-DCF assumption disclosure.**
*What:* replace their scenario/target-price model with the §5.2 reframing.
*Buys the user:* the single most valuable long-horizon insight available —
what the current price already assumes — without a recommendation.
*Cost:* medium: deterministic backend math with tests, a careful rendering
contract, and a Claude E gate review for the new vocabulary. Needs the FMP
fundamentals lane first.
*Boundary work:* substantial and non-negotiable — §5.2 conditions.

**ADAPT-2 — The six-gate structure as review *questions*.**
*What:* keep the gate sequence and its questions; discard stars, pass/fail,
and the discount-to-value trigger.
*Buys the user:* a coherent long-horizon review spine to sit alongside our
trade-impact spine.
*Cost:* medium — mostly wording and section design, plus gate work to keep
verdict vocabulary out.
*Boundary work:* the entire output layer must be rebuilt (§5.1).

**ADAPT-3 — Adversarial multi-lens structure with preserved disagreement.**
*What:* their "tension between masters is signal, not noise" mechanic.
*Buys us:* validates and could sharpen the `evidence_tensions` field already
designed for the PM synthesis in P36-T2.
*Cost:* low as a refinement of existing design; zero new surface.
*Boundary work:* tensions stay unresolved by rule — already our posture.

### REJECT

**REJECT-1 — All code and all data plumbing.** §2, §6.2. Adapter-only
posture; MIT does not change the recommendation.

**REJECT-2 — The momentum backtest and its results.** §3.3. Overfitted,
biased on four axes, unreproducible, and thesis-incoherent.

**REJECT-3 — Gate 2's ">40% gross margin" criterion as a general quality
bar.** Not a China artifact — a **sector artifact**. It selects for
software, luxury, and pharma and would exclude nearly all retail,
industrials, distribution, and most of the market a retail investor actually
holds. If any margin reference point is adopted it must be
sector-contextualised or dropped.

**REJECT-4 — Star ratings, pass/fail company verdicts, price targets, and
the 70%-of-value entry rule.** §5.1. No compliant form exists.

**REJECT-5 — Their report auditor as a model for ours.** It samples ~15% of
numeric claims and verifies to 1% tolerance against third-party sites. Ours
is stronger by design: **100% provenance matching** of every numeral against
frozen envelopes and calculation results. Adopting sampling would be a
regression. Noted as convergence, not as a source.

**REJECT-6 — The performance claims.** §3.4. Never reproduce or allude to.

**REJECT-7 — The naming and persona framing.** §9.

## 8. Where it would attach, if anything

Ranked, with my recommendation:

1. **Extension of the fundamentals lane — the right home (if anything).**
   ADOPT-1 is a deterministic calc pack beside the C11/C12 ratio tools
   already designed in P36-T2; ADAPT-1 would extend the same lane. This adds
   *no new role*, *no new provider*, and *no new evidence tier* — it reuses
   the fundamentals envelope and the existing Company-context floor. It is
   also strictly gated behind the pending FMP fundamentals source approval,
   so it cannot start early by accident.
2. **A separate long-horizon report — plausible later, not now.** ADAPT-2's
   gate structure implies a "business quality review" distinct from our
   trade-impact review: different question, different cadence, arguably a
   different product surface. Real, but a product decision for the founder
   well after P36 lands.
3. **A new "Value Analyst" role — not recommended.** Five roles are already
   in flight and none is proven end-to-end yet. A sixth role over evidence
   the fundamentals lane already carries would add prompt surface, latency,
   and advice risk for no new evidence. If the long-horizon direction is
   pursued, it belongs in the existing Fundamentals charter first.
4. **Nothing at all — a defensible answer.** If the founder's priority is
   shipping the P36 working version, "note the file, revisit after the
   baseline is accepted" costs nothing and loses nothing. The methodology
   here is decades old and is not going anywhere.

**My recommendation:** hold everything until P36-T7 is accepted. Then, if
the long-term-value direction is confirmed as a product goal, take ADOPT-1
and ADOPT-2 as one small slice on the fundamentals lane, and treat ADAPT-1
(reverse-DCF) as the interesting-but-separate design question it is.

## 9. Naming and brand association (Boundary H)

Three distinct problems, all avoidable:

1. **"Berkshire."** Berkshire Hathaway is a real, operating, publicly traded
   company and its name is a protected mark. Naming a feature after it in a
   financial product implies affiliation or endorsement that does not exist.
   Do not carry the name into our code, prompts, docs, UI, or marketing.
2. **Named-investor personas.** A "Buffett Agent" or "Munger Agent" that
   speaks in a real person's voice raises publicity-rights exposure and,
   worse, lends borrowed authority to machine-generated text — a retail user
   reads "Buffett says this fails" very differently from "this metric is
   below a reference point." Two of the four named individuals are living
   people. Use the *methodology* under neutral names ("business-quality
   review," "inversion checklist"); never the persons.
3. **Chinese strings.** Per Boundary G, nothing Chinese enters our code,
   prompts, docs, or UI. The quotations in this research document are the
   licit exception — they exist so the founder can judge the original
   wording.

## 10. What I did not verify

Stated plainly so no one over-reads this document:

- I inspected the LICENSE, README, 2 of 20 skill files (`quality-screen`,
  `investment-checklist`), and 5 of 13 tool modules. **I did not read the
  other 18 skills or the remaining tools.** A fuller read could surface
  additional methodology — or additional problems.
- Skill/tool contents were read via fetched summaries, not line-by-line
  source. Quoted Chinese and quoted thresholds are as reported by that
  process. The **licence is the exception and is solid** — confirmed by two
  independent paths (GitHub API `spdx_id` and the raw LICENSE text).
- I did not run, install, or execute anything, and added no dependency.
- I did not evaluate their prompt engineering as prompt engineering; that is
  Claude E's lane if it ever matters.
- No claim in §3.4 about their returns was independently checked, and none
  should be.

---

*Research assessment only. Not investment advice, not a design, not a plan
item. All examples synthetic.*
