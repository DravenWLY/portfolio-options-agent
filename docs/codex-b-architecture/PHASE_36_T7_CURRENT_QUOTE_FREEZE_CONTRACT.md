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
- the market observation timestamp and backend collection timestamp;
- source, data mode, provider status, and freshness classification;
- session/completeness semantics when the source supplies them; and
- the applicable retention and display-rights classification.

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
- A calculation may consume a partial current-session bar only when its
  reviewed contract explicitly supports that input, labels the result as
  current-session/partial, and prevents it from being presented as completed
  EOD.
- A provider date alone does not establish session completion. If completion
  cannot be established, the bar cannot silently enter a completed-EOD input
  set.

No LLM decides bar eligibility, source selection, session completion, or
freshness. Those remain backend-owned deterministic decisions.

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
8. historical artifacts remain byte-stable and current-price-unavailable.

## Non-Goals

- provider or license selection;
- live/intraday streaming;
- frontend implementation;
- indicator-threshold changes;
- report-generation or prompt changes; or
- advice, price targets, sizing, or trade execution.
