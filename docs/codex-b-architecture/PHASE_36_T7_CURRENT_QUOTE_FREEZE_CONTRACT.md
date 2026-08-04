# Phase 36 T7 Current Quote Freeze Contract

Status: architecture decision recorded; implementation not started

Owner: Codex B

Reviewers: Claude G (evidence/safety), Claude H (market semantics)

## Decision

Portfolio Copilot adopts a current-price fact as a distinct, timestamped input
to review construction. When an approved source and rights policy permit it,
the backend acquires the quote once while constructing the review, normalizes
it, and freezes it into that review's evidence package. Generation and
readback reuse the frozen fact and must not refresh it.

The current-price fact remains separate from the historical EOD bar window. It
must preserve at least:

- the normalized price value and instrument identity;
- the quoted currency, recorded explicitly, with comparison and indicator
  inputs required to share it;
- the price basis of the value, recorded explicitly as one of `as_traded`,
  `split_adjusted`, or `split_and_dividend_adjusted`, determined at
  normalization from the source contract and never inferred from a provider
  field name;
- the market observation timestamp and backend collection timestamp;
- source, data mode, provider status, and freshness classification;
- session state and completeness, always present, drawn from
  `completed_session`, `open_session`, `pre_market`, `after_hours`, or
  `unknown`, where `unknown` is the recorded value whenever the source does not
  establish it and is never upgraded by inference; and
- the applicable retention and display-rights classification.

The new quote fact uses distinct freshness states. A known age beyond the stale
threshold is `outdated`; `unknown` is reserved for an unestablished observation
time. It must not inherit the existing EOD helper's behavior that maps every
known age beyond ten days to `unknown`.

The reader must not describe the fact as live, real-time, a closing price, or
completed EOD unless those semantics are established by the source contract
and the frozen metadata.

## Current-Day Bars And Indicators

The proposal to exclude every partial current-day bar from every indicator
calculation is rejected. The opposite blanket rule, including every such bar,
is also rejected. Eligibility is calculation-specific and must be explicit.

- Indicators defined over completed daily bars use completed bars only.
- A frozen current quote may be compared with an indicator computed from
  completed EOD bars, provided the output keeps the quote timestamp and the
  indicator's EOD as-of date distinct.
- A frozen current quote and an EOD-derived indicator may be compared only when
  both carry the same recorded price basis. If the two bases differ, or either
  is unrecorded, the comparison is not produced and the output states that the
  price basis could not be reconciled.
- Quote/indicator comparisons also require the same explicitly recorded
  currency. A mismatch or unrecorded currency fails closed and does not produce
  the comparison.
- A calculation may consume a partial current-session bar only when its
  reviewed contract explicitly supports that input, labels the result as
  current-session/partial, and prevents it from being presented as completed
  EOD.
- A provider date alone does not establish session completion. If completion
  cannot be established, the bar cannot silently enter a completed-EOD input
  set.
- When the quote's observation date equals the latest completed EOD bar's date,
  the two remain distinct observations of the same session from different
  acquisitions. Neither may be presented as confirming, correcting, or
  replacing the other, and a difference between them is not reported as a
  price move.

Completed bars are required for every indicator currently computed by the
product: SMA50/SMA200, EMA10, RSI14, MACD, Bollinger bands, ATR14, 52-week
high/low, range position, return windows, drawdown, volatility, and moving-
average relationships. ATR and any future volume-derived measure, including
VWMA or MFI, must not consume a partial-session high, low, or fractional daily
volume under a completed-daily contract.

Permitted quote-versus-EOD comparisons are relationship statements only: a
quote may be described as above or below a completed-window average, band edge,
or extreme, or compared with the prior completed close. The quote is never
appended to recompute an indicator, never extends the 52-week window, and never
becomes a series endpoint.

No LLM decides bar eligibility, source selection, session completion, price
basis, currency, prior close, or freshness. Those remain backend-owned
deterministic decisions.

## Reader Terminology

A saved report uses observation-anchored wording such as "quote observed
{timestamp}", not the unqualified phrase "current quote". "Prior close" means
the official close of the most recent completed session strictly before the
quote's session. A `pre_market` or `after_hours` observation is never called a
close.

A quote above the saved window's 52-week high is described only as "above the
highest completed-session high in the saved window". It is not called a new
52-week high because the quote does not extend the completed-session window.

The backend never infers session completion, price basis, currency, prior
close, current price from a broker position or report prose, reconciliation
between a quote and a same-date bar, or one fact's freshness from the other.

## Compatibility

This decision extends the existing frozen-evidence architecture; it does not
authorize live readback, provider calls from the frontend, source replacement,
or a market-data vendor. Broker snapshot freshness and market quote freshness
remain separate.

Historical artifacts are unchanged and are not backfilled. An artifact without
the new fact continues to report current price as unavailable rather than
deriving it from a broker position, report prose, or the latest EOD bar.

## Required Verification

An implementation slice must use synthetic fixtures to prove:

1. the quote is acquired at most once for one review and readback performs zero
   provider calls;
2. observation time, collection time, source, data mode, freshness, and rights
   metadata round-trip through freeze/readback;
3. a current-session quote remains distinct from the latest completed EOD bar;
4. completed-daily indicators exclude a fixture explicitly marked partial;
5. an explicitly partial-aware calculation may include that fixture only with
   partial/current-session labeling;
6. a current quote can be compared with an EOD indicator without collapsing
   their two timestamps;
7. a date-only same-day row is not promoted to completed EOD; and
8. historical artifacts remain byte-stable and current-price-unavailable;
9. a quote/EOD price-basis mismatch produces no comparison;
10. an unrecorded price basis produces no comparison;
11. a quote and completed bar sharing one date remain distinct and their
    difference is not labeled a price move;
12. an after-hours quote is observation-anchored and never labeled a close;
13. a pre-market quote is observation-anchored and never labeled a close;
14. a holiday quote uses the prior completed session without treating the
    holiday observation date as a completed bar;
15. an exchange-calendar fixture for an early-close half-day establishes
    completion explicitly rather than from the calendar date alone;
16. a currency mismatch produces no quote/EOD comparison;
17. reopening a frozen artifact retains observation-anchored terminology and
    performs zero refresh or reinterpretation; and
18. a known stale age beyond the threshold is `outdated`, while `unknown` is
    used only when observation time cannot be established.

## Separate EOD Freshness Follow-Up

The existing `_freshness_category` helper maps every bar older than ten days to
`unknown`, conflating a known old age with an age that cannot be established.
Correcting that helper changes existing EOD labels and is not authorized by
this additive quote contract. It requires a separate reviewed slice with
legacy-readback and reader-copy tests. The new quote fact must use the corrected
`outdated`/`unknown` distinction from its first implementation.

## Non-Goals

- provider or license selection;
- live/intraday streaming;
- frontend implementation;
- indicator-threshold changes;
- report-generation or prompt changes; or
- advice, price targets, sizing, or trade execution.
