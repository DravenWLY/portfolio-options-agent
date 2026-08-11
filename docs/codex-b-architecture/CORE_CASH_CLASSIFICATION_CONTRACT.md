# Core Cash Classification Contract

Status: approved for narrow implementation sequencing on 2026-08-10.

Owners:

- Product semantics: Codex A
- Architecture contract and review: Codex B
- Backend normalization, persistence, calculations, and tests: Codex C
- Frontend reader companion, if required by the backend read contract: Codex F

## 1. Problem

Account Details currently includes every normalized `StockPosition` in its
Stock/ETF total and equity-position rows. Fidelity core positions such as SPAXX
can therefore inflate Stock/ETF exposure even though an account's automatic
core position is operational cash.

Ticker and security type do not establish account role. SPAXX and FZFXX can be
an account's automatic core position or a separately purchased money-market
holding. FCASH and an FDIC-insured deposit sweep may be represented through a
cash lane rather than as a security position.

## 2. Binding Product Semantics

Classification is by account role, not ticker or security type alone.

- A position authoritatively confirmed as the account's automatic core position
  is `core_cash` and is excluded from Stock/ETF exposure.
- A separately purchased money-market fund is a `money_market_holding`, not
  core cash and not Stock/ETF exposure.
- A money-market instrument whose account role is not established is
  `money_market_unconfirmed`. It is excluded from both confirmed cash and
  Stock/ETF exposure.
- An FDIC sweep is core cash only when the provider/account lane explicitly
  establishes the sweep program. No synthetic security position is created.
- SPAXX must never be described as FDIC insured. A sweep program must not be
  described as fully insured without a separately reviewed coverage contract.
- Cash balance, core balance, settled cash, buying power, and available to
  withdraw remain distinct values.

Reader copy for an unconfirmed money-market role:

> The broker data does not confirm whether this is the account's automatic core
> position. It is not included in confirmed cash or stock/ETF exposure.

## 3. Normalized Contract

The normalized position boundary must carry separate instrument and account-role
semantics. Exact implementation names may follow local schema conventions, but
the closed values and invariants are binding.

### 3.1 Instrument category

Closed values:

- `stock`
- `etf`
- `money_market_fund`
- `mutual_fund`
- `cash_program`
- `other`
- `unknown`

A reviewed instrument catalogue may identify SPAXX and FZFXX as money-market
funds. That catalogue establishes instrument kind only; it must never establish
that the instrument is the account's core position.

### 3.2 Account cash role

Closed values:

- `core_cash`
- `ordinary_holding`
- `unconfirmed`

`core_cash` is valid only with an explicit normalized basis:

- `provider_core_marker`
- `provider_account_core_selection`
- `provider_cash_lane`

Symbol, instrument name, price behavior, generic `open_ended_fund` type, and a
known Fidelity-core symbol are prohibited bases. Historical rows default to
`unconfirmed`; there is no backfill from ticker.

### 3.3 Cash-balance relationship

The account cash snapshot must state one of:

- `includes_core_cash`
- `excludes_core_cash`
- `unknown`

This value is source-contract metadata, not inferred from arithmetic or matching
amounts.

### 3.4 Cash-equivalent inclusion

The normalized position boundary may carry a nullable backend-only statement
that the provider includes this position in its reported cash balance.

For SnapTrade, `true` comes only from the explicit position
`cash_equivalent=true` field. SnapTrade states that account `cash` includes
money-market funds and that those funds may also appear as cash-equivalent
positions; see the official
[balance contract](https://docs.snaptrade.com/reference/Account%20Information/AccountInformation_getUserAccountBalance).

That documented exact-once guarantee is accepted only for a normalized
`money_market_fund` row. A `true` value on any other instrument category is
outside the reviewed source contract and routes dependent totals and exposure
denominators to `unavailable_ambiguous_cash_holding`. The row must never be
silently removed from a plausible total on the assumption that broker cash
already contains it.

This field controls exact-once accounting only. It never establishes automatic
core role, confirmed cash classification, or FDIC status. `false` means the
position is not represented by this provider cash-equivalent mechanism. A
missing value remains unknown and is never inferred from ticker, name, price,
amount matching, or position order.

## 4. Calculation Rules

1. Stock/ETF exposure includes only normalized `stock` and `etf` positions.
2. Money-market funds, mutual funds, cash programs, other, and unknown
   instruments never enter a field labelled Stock/ETF exposure.
3. If a confirmed core position is already included in reported cash, retain the
   reported cash total and do not add the position again.
4. If the source explicitly says reported cash excludes a confirmed core
   position, add its validated value exactly once.
5. If the relationship is unknown, do not add the position to confirmed cash.
   Render the honest unconfirmed state.
6. A separate money-market holding is never added to confirmed cash.
7. Missing values, conflicting core markers, multiple claimed core positions, or
   malformed classification values fail closed and must not be resolved by
   ticker precedence.
8. The same rules apply to Account Details, portfolio summary, Trade Review
   context, exposure calculations, and frozen deterministic evidence. No
   consumer maintains an independent core-symbol rule.
9. A position explicitly included in provider cash is excluded from the
   holdings side of the total and remains counted through reported cash exactly
   once. A cash-like position with unknown inclusion keeps the total
   unavailable. Other validated holdings remain included once.

## 5. Reader Contract

Account Details must separate these concepts:

- confirmed cash/core cash;
- Stock/ETF exposure;
- money-market or other fund holdings;
- unconfirmed money-market role.

The frontend renders backend-owned categories and totals. It does not infer core
status, add balances, maintain Fidelity ticker lists, or parse display labels.
The generic stock-position API may continue to list all normalized security
holdings for compatibility, but its rows must not be interpreted as Stock/ETF
exposure solely because they use the historical `StockPosition` storage model.

When exact-once component accounting is available, Account Details renders the
calculated total normally. When unavailable, selected-account detail uses
`Total value unavailable`, not `hidden`; `hidden` is reserved for a
privacy-withheld amount or the deliberately lossy account-list overview.

## 6. Implementation Sequence

### CORE-CASH-2A - Safe classification and exposure correction

- Introduce the closed normalized instrument/role/balance-relationship fields as
  additive, historical-compatible carriers.
- Canonicalize provider security types without assigning core role from symbol.
- Replace Account Details, portfolio summary, and Trade Review symbol-only
  Stock/ETF/core logic with the shared classifier.
- Exclude unconfirmed money-market and non-stock funds from Stock/ETF totals and
  rows; expose the neutral unconfirmed reader state.
- Preserve reported cash when its core relationship is unknown. Do not add a
  security value to cash in this slice.

### CORE-CASH-2B - Confirmed provider core lane

Starts only if a reviewed provider/account field establishes core role and the
cash-balance relationship. It may then project `core_cash` and apply the exact
once-only cash rule. No raw-payload parsing or Fidelity-specific scraping is
authorized.

### CORE-CASH-2C - Frontend companion

Only if 2A adds a new reader row/category. Codex F consumes the backend contract
and renders backend-owned totals and the approved neutral copy. No frontend
financial computation.

### CORE-CASH-3C - Cash-equivalent exact-once calculation

- Add one nullable backend-only per-position cash-inclusion carrier.
- Populate it only from reviewed provider position semantics during refresh.
- Exclude explicitly included positions from the holdings side of totals while
  retaining them in the appropriate reader holding category.
- Keep historical unknown rows readable and fail dependent totals closed.

## 7. Required Synthetic Tests

- Confirmed SPAXX, FZFXX, and FCASH/core-program examples leave Stock/ETF.
- The same symbols without an account-role basis never become confirmed cash.
- Separately purchased SPAXX/FZFXX and another money-market fund remain ordinary
  money-market holdings.
- Generic open-ended and mutual funds do not enter Stock/ETF exposure.
- FDIC sweep through an explicit cash lane creates no synthetic position.
- `includes_core_cash` does not double count; `excludes_core_cash` adds once;
  `unknown` adds nothing.
- Conflicting/multiple core claims and malformed values fail closed.
- Account Details summary, displayed rows, portfolio summary, Trade Review, and
  frozen evidence agree on the same synthetic fixture.
- Historical rows lacking the new carriers remain readable and unconfirmed.
- Generic position-list compatibility remains intact.
- No raw provider payload, account identifier, or classification diagnostic is
  added to reader projections.
- Cash 100 plus a cash-equivalent position of 100 plus an ordinary stock of 50
  produces total 150, never 250.
- The same cash-like position with unknown inclusion keeps the total
  unavailable; explicit false includes its value once as a holding.
- Refresh updates the inclusion carrier from the provider position field;
  historical rows remain unknown without backfill.
- Provider cash-equivalent accounting never assigns automatic core role or
  changes Stock/ETF classification.

## 8. Boundaries

No broker scraping, Fidelity login automation, live provider call, real-account
inspection, LLM classification, frontend calculation, advice, order, or
execution behavior is authorized. The screenshot supplied by the founder is
problem evidence, not a persistence or classification input.
