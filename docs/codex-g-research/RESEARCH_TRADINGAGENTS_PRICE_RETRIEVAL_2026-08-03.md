# TradingAgents price retrieval, section formation, and frozen-evidence compatibility

**Date:** 2026-08-03

**Owner:** Codex G

**Mode:** Source review; docs-only; no live calls; no implementation

**TradingAgents revision inspected:** `01477f9afb7a47b849ed4c9259d3a9a4738d9fda`

## Scope and source status

I read the price, provider-routing, indicator, validator, analyst-prompt,
agent-schema, graph-state, and report-writing code in `../TradingAgents` at the
revision above. I did not run TradingAgents, invoke a fetcher, read its `.env`
or secrets, inspect generated reports, or make a live API call. I also
inspected Portfolio Copilot's existing FMP EOD, saved-evidence, and live-note
prompt envelopes in source only. The widened question is evaluated against the
founder's yardstick: integrate useful analytical functionality, but never
produce buy/sell/hold advice or model-authored financial digits.

The decisive answer is first:

> **TradingAgents does not freeze one price/evidence package at run start. It
> fetches data when graph tools execute, during generation. Its report writer
> does not fetch again at render/readback time; it serializes strings already
> present in graph state.**

That is neither a strict run-start snapshot nor a render-time refresh. It is a
live/tool-time acquisition followed by text persistence. A saved text report
can be reread without another fetch, but the source rows, provider identity,
collection timestamp, and per-fact as-of are not persisted as an immutable
evidence package. This is a structural difference from Portfolio Copilot's
`SavedEvidencePackageRead(requires_runtime_tools=False)` boundary.

For the VOO behavior reported in the assignment, this distinction matters:
TradingAgents requests a **daily** yfinance history with an end date extended
by one day, then keeps every row whose date is `<= curr_date`. There is no
"previous completed session" branch. On an open trading day a fresh fetch can
therefore expose today's still-forming daily bar, which explains why the
displayed value can move during the day instead of remaining yesterday's close;
an existing cache can still make the result look like the prior day. This is
not an intraday quote endpoint; it is a daily-bar fetch whose current-day row is
permitted.

The founder's revised rule separates the two uses: a **current price** may be
fresh, timestamped, and frozen as its own review-construction fact, while a
partial current-day bar must not enter the completed-bar series used for
indicators. TradingAgents does not make that separation: the same date cutoff
permits a partial row into `load_ohlcv`, so its indicator path remains
incompatible with the ruled indicator boundary even though a separate live
quote capability is now in scope.

## Register A — What the code and provider documentation show

### 1. Retrieval lifecycle: tool-time, not run-start freezing

The TradingAgents graph resolves instrument identity near the beginning of
`TradingAgentsGraph._run_graph`, then initializes graph state. That identity
lookup is cached per process, but it is not a price snapshot. The market analyst
is instructed to call `get_stock_data`, then `get_indicators`, and finally
`get_verified_market_snapshot` before writing its report. Each tool call routes
through `route_to_vendor` while the graph is running:

- `get_stock_data` calls a configured OHLCV vendor on demand.
- `get_indicators` calls the configured technical-indicator vendor on demand.
- `get_verified_market_snapshot` calls `load_ohlcv` and recomputes a validator
  snapshot on demand.

The three calls do not share a typed, immutable evidence object. With the
default yfinance configuration, the raw-price path uses `Ticker.history`
directly, while the indicator/validator path uses the separate `load_ohlcv`
cache. They can therefore observe different provider responses or cache
states even inside one graph run. The validator's instruction to treat its
snapshot as the numeric source of truth is a prompt/output discipline, not a
persisted evidence boundary.

`write_report_tree` receives `final_state` and writes the already-produced
analyst/research/risk/portfolio strings. `_log_state` likewise writes selected
strings and decisions to JSON. Neither function calls a market-data provider.
Thus render/readback of an existing final state is text-only, but a new run (or
any tool call still pending in a run) can see newly fetched data.

**Direct answer to the architecture question:** the TradingAgents retrieval
pattern is **not compatible as-is** with frozen evidence. It could be adapted
by moving acquisition into one explicit generation-time snapshot, normalizing
and validating it once, persisting it with source/as-of/collection metadata,
and making all analysts and readback consume only that package. That is an
implication, not an adoption decision.

### 2. What “most recent” means

#### yfinance path

`get_YFin_data_online` calls `yf.Ticker(canonical).history(start=..., end=...)`
without an interval. The yfinance API documents `history`'s default as
`interval='1d'`, with `start` inclusive and `end` exclusive; TradingAgents adds
one day to `end` so the requested end-date row is included. The path therefore
retrieves **daily OHLCV bars**, not an explicitly requested live quote or
intraday series. The yfinance API also documents `auto_adjust=True` as the
default, and TradingAgents does not override it on this path. It rounds
selected numeric columns and returns a CSV with a retrieval-time header.

`load_ohlcv` uses `yf.download` with the same default daily interval and asks
for tomorrow as the exclusive end so a current-day row is not accidentally
dropped. It then filters rows to `Date <= curr_date`. Consequently:

- for a completed historical trading date, the latest eligible row is that
  date's daily bar. Calling a completed daily row an EOD close is a provider
  semantics inference, not an explicit TradingAgents guarantee;
- for the current trading date, the code deliberately permits a same-day row,
  with no session-completion check. During an open session that row may be
  incomplete;
- on weekends/holidays, the latest prior trading row is used;
- the code does not require a completed session, identify an exchange close
  timestamp, or label a row “EOD” at the provider boundary.

Under the revised product rule, this is a defect specifically for indicator
inputs. A compatible design needs two frozen facts at review construction:
(a) a current quote with its provider timestamp during trading hours, or the
previous completed close when closed; and (b) a completed-bar history whose
latest row is never the still-forming session. The existing TradingAgents code
provides neither split nor session-completion assertion.

The yfinance documentation confirms the daily default and date-boundary
semantics in [`PriceHistory.history`](https://ranaroussi.github.io/yfinance/reference/yfinance.price_history.html).
Therefore the DRAM report's historical-date close is consistent with a daily
bar, but code alone does not justify calling a current-day row a final EOD
close. I did not inspect the protected generated DRAM artifact.

#### Alpha Vantage path

`alpha_vantage_stock.get_stock` calls `TIME_SERIES_DAILY_ADJUSTED` with
`datatype=csv`, chooses `compact` for a recent range and `full` for an older
range, then filters the returned daily CSV to the requested dates. It does not
set Alpha Vantage's `entitlement` parameter. Alpha Vantage documents this
endpoint as **daily** OHLCV plus adjusted close and corporate-action fields;
its `entitlement` option, when supplied, controls realtime or 15-minute
delayed freshness. With no entitlement in this code, the call requests the
historical/default daily series, not an explicitly realtime or delayed quote.
See [Alpha Vantage API documentation](https://www.alphavantage.co/documentation/),
including the `TIME_SERIES_DAILY_ADJUSTED` section.

The code has no explicit “market closed” check. “Most recent” therefore means
the latest daily row returned by the selected provider that survives the date
filter—not a guaranteed exchange-close observation for a run made during the
current session.

The two providers also expose different adjustment semantics. yfinance's
documented default is adjusted OHLC, while Alpha Vantage's daily-adjusted
endpoint returns raw/as-traded OHLC alongside a separate adjusted-close field.
The TradingAgents wrappers do not normalize these choices before routing or
label the selected adjustment mode in the report. A provider fallback can
therefore change both freshness and the numeric meaning of a “close” even when
the ticker/date are identical.

### 3. Alpha Vantage versus yfinance: primary and fallback

The default configuration sets `core_stock_apis` and `technical_indicators` to
`yfinance`. Alpha Vantage is available but is not a default automatic fallback.
The routing contract is:

| Configuration | Effective behavior |
|---|---|
| `yfinance` (current default) | Try yfinance only. A typed no-data result becomes a `NO_DATA_AVAILABLE` sentinel; other failures surface as errors after logging. |
| `yfinance,alpha_vantage` | Try yfinance first; then Alpha Vantage for typed vendor failures, no data, or other exceptions. |
| `alpha_vantage,yfinance` | Reverse the order explicitly. |
| `default` | Use the available implementations in the method map; this is not the same as the current default setting. |

`route_to_vendor` does not silently introduce a vendor the operator did not
configure when an explicit chain is present. It catches rate-limit,
not-configured, no-data, and generic exceptions, logs the failure, and tries
the next configured implementation. If no implementation returns usable data,
it returns one explicit no-data sentinel when a vendor reported no data, or
re-raises the first real error for core categories. Optional enrichment
categories degrade to a data-unavailable sentinel instead.

The yfinance wrapper retries only `YFRateLimitError`, up to three retries with
exponential delays. Other yfinance exceptions are left to the router. Alpha
Vantage uses a 30-second request timeout and classifies rate-limit/API-key
notices into typed errors. Its CSV date-filter helper warns and returns the
original CSV if filtering itself fails, which is weaker than a fail-closed
snapshot contract.

### 4. `market_data_validator.py`: what it enforces

`build_verified_market_snapshot` is a deterministic numeric guard, not an LLM
judge. It:

1. obtains OHLCV through `load_ohlcv`;
2. rejects empty data;
3. re-parses and re-applies `Date <= curr_date` even though `load_ohlcv` already
   filters, preventing look-ahead rows from entering the verification path;
4. selects the latest eligible trading row;
5. computes a fixed indicator set with `stockstats.wrap`: 10 EMA, 50 SMA, 200
   SMA, RSI, Bollinger middle/upper/lower, MACD/signal/histogram, and ATR;
6. emits the latest OHLCV row and at most 30 recent closes; and
7. instructs the analyst to use this snapshot for exact claims, flag conflicts,
   and avoid unsupported historical validation or exact percentage claims.

The associated stale guard rejects an OHLCV frame whose latest row is more than
10 calendar days before the requested analysis date. This is useful protection
against a year-old partial response. It is not a collection-time guarantee:
`load_ohlcv` can serve a persistent cache, and the validator output does not
carry vendor identity, cache-file age, retrieval timestamp, or a content hash.
Nor does it prove that the raw-price CSV used by the analyst and the validator
snapshot came from the same source/response.

### 5. Indicators and the DRAM table

`stockstats_utils.py`'s bulk path loads cached OHLCV once, wraps it with
`stockstats`, triggers the requested indicator, and returns a date-to-value map
for the lookback window. If bulk calculation fails, it falls back to the
per-date `StockstatsUtils.get_stock_stats` path. The supported yfinance
indicator vocabulary includes the DRAM-relevant families:

- RSI;
- MACD, signal, and histogram;
- ATR; and
- Bollinger middle, upper, and lower bands.

The market analyst prompt explicitly asks for `get_stock_data` first, then
`get_indicators`, and finally the verified snapshot. The code therefore
supports producing those indicator rows. I cannot prove the exact contents of
the protected DRAM generated report without violating the no-generated-artifact
boundary; the code path is the evidence available here.

Portfolio Copilot's current coverage is not a simple “we lack those
indicators” gap:

- `backend/app/services/market_data/eod_history.py` already computes latest
  SMA50/SMA200, EMA10, RSI14, MACD/signal/histogram, Bollinger bands, and ATR14
  over normalized FMP EOD bars.
- `backend/app/services/agent_team/tools/calculations.py` exposes frozen-bar
  range, return-window, drawdown, volatility, and moving-average relationship
  calculations; it does not expose a separate historical RSI/MACD/ATR/Bollinger
  time-series tool in the inspected surface.
- TradingAgents' yfinance indicator path exceeds the current deterministic
  surface in two practical ways: it exposes per-day indicator windows, and it
  includes VWMA and MFI. Portfolio Copilot does not currently expose VWMA/MFI
  in the FMP EOD snapshot/calculation path.

The important difference is provenance: Portfolio Copilot computes from a
bounded normalized EOD window, whereas TradingAgents computes from a provider
call or cache at tool time. Indicator-name parity alone does not make the two
tables numerically interchangeable; EMA seeding, Bollinger variance convention,
ATR treatment, adjustment mode, and source bars must be aligned before any
comparison.

### 6. Caching and persistence

There are three distinct mechanisms:

1. **Direct yfinance stock retrieval:** `get_YFin_data_online` calls
   `Ticker.history` on each tool invocation. It has no TradingAgents-level
   persistent cache.
2. **yfinance indicator/validator retrieval:** `load_ohlcv` stores a CSV in
   `data_cache_dir`, keyed by symbol and a five-year-to-today window. A
   non-empty cache with a `Close` column is reused; otherwise a five-year
   `yf.download` is performed and written. There is no TTL or `collected_at`
   field in the cache data. The current-date filter and 10-day stale guard are
   applied after loading.
3. **Alpha Vantage:** the price and indicator wrappers issue direct HTTP calls;
   no persistent source snapshot or cache is implemented in these modules.

The graph persists final report strings and selected state fields. That is
useful for reopening the text, but it is not a replayable source package: the
full normalized OHLCV/indicator inputs, source/rights metadata, collection time,
and per-fact as-of are not stored alongside the report. The generated report
header's `Generated:` time is a render/write time, not a market-data as-of.

### 7. As-of and staleness visibility

The normal yfinance CSV header includes `Data retrieved on` from
`datetime.now()`, but it is a naive retrieval timestamp, not a bar close time,
exchange timezone, or source freshness classification. `load_ohlcv` and the
validator expose the requested analysis date and latest row date, not the cache
file's acquisition time. Alpha Vantage's daily outputs carry dates but the
TradingAgents wrapper does not add a collection timestamp. The final report
writer adds a generation timestamp only.

Staleness is primarily a failure path: a frame older than the ten-day threshold
is rejected and can become a no-data sentinel. A successful reader-facing
report does not consistently show “as of,” source, cache age, or EOD-versus
current-session status. This is weaker than Portfolio Copilot's saved public
evidence facts, which carry source labels, bar dates, `as_of`, `collected_at`,
freshness category, and explicit EOD caveats.

### 8. Provider-rights posture and pricing cross-link

This is an evidence/compliance input, not legal advice. The code does not prove
that a provider grants redistribution rights.

- **yfinance/Yahoo Finance:** the yfinance project is Apache-licensed as
  software, but its README says the downloaded Yahoo data rights are governed
  by Yahoo's terms and that the Yahoo Finance API is intended for personal use
  only. See [yfinance README legal notice](https://github.com/ranaroussi/yfinance#legal-stuff)
  and [yfinance daily-history documentation](https://ranaroussi.github.io/yfinance/reference/yfinance.price_history.html).
  This is not a demonstrated license for a public Portfolio Copilot product.
- **Alpha Vantage:** its [Terms of Service](https://www.alphavantage.co/terms_of_service/)
  grant ordinary platform use for personal, non-commercial use and define use
  beyond personal activity, investment analysis, or providing accessed
  information to others as commercial use; the terms direct commercial users
  to contact Alpha Vantage. The TradingAgents code selects the premium daily
  adjusted endpoint when configured but does not itself establish a commercial
  data license.
- **Financial Modeling Prep (Portfolio Copilot's existing EOD lane):** FMP's
  [API Terms of Service](https://site.financialmodelingprep.com/developer/docs/terms-of-service)
  state that the personal license is non-commercial, prohibit displaying FMP
  data in multi-user software without a specific agreement, and restrict
  distribution/derived-data use absent permission. Portfolio Copilot's source
  label “FMP end-of-day data (internal evaluation use)” is therefore an
  internal-governance label, not a public redistribution grant.

These rights constraints must be carried into the existing
[pricing-model research brief](RESEARCH_PRICING_MODELS_2026-08-03.md): if the
product is ever published, licensed price-data access, redistribution/display
terms, retention rules, and per-user or per-application fees are COGS and
compliance inputs alongside LLM cost. The pricing brief has been cross-linked
back to this retrieval analysis as well.

### 9. Section formation and per-agent prompt architecture

`reporting.py` supplies the outer file and section labels (`market.md`,
`fundamentals.md`, and so on, plus `### Market Analyst` in the consolidated
report). It does not parse or impose headings inside an analyst's returned
string. That makes the observed DRAM headings, including an “Actionable
Insights” heading, **model-chosen unless the prompt happens to induce them**.
The market, fundamentals, and news prompts demand a detailed report and a
Markdown table, but do not enumerate exact headings or table columns. I did not
read the protected generated DRAM artifact; this conclusion is from the source
contract only.

#### Analyst inputs, output shape, and the change required for a no-advice product

**Market Analyst**

- **Prompt and tools (claim):** The system wrapper injects the tool names,
  analysis date, instrument identity, and a generic stop-signal instruction.
  The role prompt asks the model to choose up to eight complementary
  indicators, call `get_stock_data` first, then `get_indicators`, then
  `get_verified_market_snapshot`, and write a “very detailed and nuanced”
  report with “specific, actionable insights” followed by a Markdown table.
- **Evidence shape (claim):** `get_stock_data` returns a labelled CSV of daily
  OHLCV rows; `get_indicators` returns dated value lines plus an indicator
  description; the validator returns a labelled latest-row/recent-closes
  snapshot and fixed indicators. These are full labelled values, not opaque
  positional references. The model is responsible for deciding which rows to
  mention.
- **Section formation and advice (claim):** The table is prompt-demanded, but
  its columns and any headings are free text. “Actionable Insights” is
  semantically encouraged by the prompt, not emitted by a renderer. Advice is
  structurally encouraged: the indicator catalogue itself uses phrases such as
  entry points, stop-loss levels, position sizing, and trade triggers, and the
  report is explicitly for traders.
- **Required change for Portfolio Copilot (inference):** Keep the analytical
  categories and deterministic indicator floor, but replace entry/exit,
  stop-loss, position-sizing, and “actionable” language with descriptive
  observations. Feed the live model only approved labels/refs and compose any
  values in the deterministic layer; otherwise the copied CSV makes
  no-model-authored-digits impossible.

**Fundamentals Analyst**

- **Prompt and tools (claim):** The role prompt asks for a comprehensive report
  of company profile, financial documents, basic financials, and history, with
  “specific, actionable insights” and a Markdown table. Tools are
  `get_fundamentals`, `get_balance_sheet`, `get_cashflow`, and
  `get_income_statement`.
- **Evidence shape (claim):** The yfinance implementation returns labelled
  `Name: value` lines for the overview and CSV tables for statements; the
  Alpha Vantage implementation can return filtered JSON statement payloads.
  The prompt therefore exposes raw/pre-computed public facts and numeric
  values directly, not a compact evidence-reference vocabulary.
- **Section formation and advice (claim):** There is no fixed field schema or
  required internal heading. The prose/table shape is emergent apart from the
  final-table request. This explains why a fundamentals section can look more
  descriptive and closer to Portfolio Copilot's target while still being
  permitted to recommend.
- **Required change for Portfolio Copilot (inference):** This is the closest
  transplant at the level of descriptive coverage: retain labelled profile
  categories and presence/absence reporting, remove the trader-facing
  recommendation language, and let the deterministic composer place any
  values. It cannot be copied as a raw statement-table prompt under the
  no-digits contract.

**News Analyst**

- **Prompt and tools (claim):** The prompt requests a comprehensive trading and
  macro report, “specific, actionable insights,” and a final Markdown table.
  It can call ticker news, global news, FRED macro indicators, prediction
  markets, and (through the graph tool node) insider transactions. News tools
  return article titles, summaries, publishers, links, and dates; FRED returns
  series metadata and an observation table; Polymarket returns probabilities,
  volume, resolution dates, and recent moves.
- **Evidence shape (claim):** These are full free-text/markdown blocks and
  labelled tables supplied after tool calls. They are materially richer than
  Portfolio Copilot's bounded News Analyst surface: SEC EDGAR filing metadata
  plus the separately ruled FRED/economic-calendar metadata seams, with no
  article text or interpretation.
- **Section formation and advice (claim):** Headings and table columns are not
  schema-fixed. Trading/macro framing and the “actionable” demand make
  recommendations structurally likely, even when a particular output happens
  to remain descriptive.
- **Required change for Portfolio Copilot (inference):** Only the
  presence/absence and dated-form trail is portable. The assignment's News
  Analyst lane is SEC EDGAR filing metadata; the current P36 source contract
  also has deterministic FRED/economic-calendar metadata seams. Neither lane
  permits article text or interpretation. TradingAgents' article summaries,
  prediction-market probabilities, and insider details would have to be
  removed from the prompt; retained metadata should be rendered
  deterministically and described without inferring filing contents, macro
  meaning, or a trade implication.

**Sentiment Analyst**

- **Prompt and tools (claim):** This node pre-fetches Yahoo news, StockTwits,
  and Reddit before the LLM call, then injects each source as a labelled block
  between explicit start/end markers. It does not use LLM tool calls in the
  prompt loop. The system prompt asks for source-by-source analysis,
  divergences, themes, catalysts, risks, and a Markdown summary table.
- **Output shape and numbers (claim):** `SentimentReport` fixes
  `overall_band`, `overall_score`, `confidence`, and `narrative`; the renderer
  deterministically adds the band/score/confidence header. The model still
  chooses the band and score and writes the narrative, and a free-text fallback
  bypasses the schema when structured invocation fails. Headings inside the
  narrative remain model-chosen.
- **Advice (claim):** The role includes a useful boundary sentence — treat
  past sentiment as a signal for a trader, not a price call — but the source
  and catalyst/risk instructions still make decision-oriented language
  acceptable. The numeric score is a model-authored metric even though its
  range is schema-validated.
- **Required change for Portfolio Copilot (inference):** The source-block
  pattern is a useful provenance shape only if the sources are in scope. For a
  no-advice/no-digits note, omit model-generated scores and bands, expose only
  approved evidence labels, and make the renderer own any numeric or date
  display. Social-post text is not a substitute for the product's reviewed
  public-evidence boundary.

The four analyst rows above explain the richness difference directly:
TradingAgents gives the model readable tables, CSVs, headlines, and numeric
values; Portfolio Copilot's live role contracts expose sanitized metadata and
fact labels, with calculation envelopes using opaque `value_ref` aliases where
values are admitted. The latter is intentionally safer and less expressive;
it is not evidence that the TradingAgents live-fetch or free-number pattern is
compatible with the product.

#### Shared context and section sequencing

The graph adds selected analysts in a configured **sequence**, not in a
parallel fan-out. The market, fundamentals, and news analysts may loop through
their own graph tool node until they return a final message; the Sentiment
Analyst pre-fetches its three sources synchronously inside its node instead of
using that ToolNode. A `Msg Clear ...` node then removes the prior message
history and inserts a fresh instrument/date placeholder before the next
analyst. The report fields (`market_report`, `sentiment_report`,
`news_report`, `fundamentals_report`) remain in graph state, but the next
analyst's prompt reads `state["messages"]`, not those prior report fields.
Therefore the analysts do not directly read one another's outputs. The Bull
and Bear Researchers are the first downstream consumers that explicitly
receive all four report strings; risk debaters then receive all reports plus
the trader plan. Portfolio Copilot's analyst notes are independently scoped,
so this difference is sequencing/cost behavior rather than a reason to leak
cross-role context into a note.

#### Number handling and the exact advice injection points

TradingAgents permits digits throughout the analyst surface. CSV rows, labelled
fundamental facts, macro observations, probabilities, and sentiment samples
are visible to the model, and the prompts ask it to cite/support claims. The
market validator says to treat its snapshot as the source of truth, but that is
an instruction, not a deterministic binding of every generated number. The
structured renderers also print model-selected numeric fields: sentiment
score, Trader entry/stop values, and Portfolio Manager price target.

Portfolio Copilot's current P36 path is narrower but worth stating precisely:
the deterministic `_synthesis_markdown` composer owns the document and floor,
while an additive live synthesis can append only after its gates. Existing
gates permit provenance-matched repeats in some accepted sections/calculation
contexts; that is different from invented/computed digits. If the founder's
goal is interpreted literally as **no model-authored financial digits at all**,
the live synthesis must also be digit-free (or receive backend substitution),
rather than relying on provenance matching alone.

The exact `FINAL TRANSACTION PROPOSAL: **HOLD**` line is not emitted by the
market/fundamentals/news/sentiment section writer. In the structured Trader
path, the model supplies `TraderProposal.action`, and
`render_trader_proposal()` deterministically appends
`FINAL TRANSACTION PROPOSAL: **{action.value.upper()}**`. The Trader's system
prompt independently asks for a specific Buy/Sell/Hold recommendation. If
structured output is unavailable or fails, the helper falls back to plain
free text, so even that renderer-level guarantee is conditional.

The repeated analyst instruction to prefix a response when any assistant has a
final proposal is only prompt text. `conditional_logic.py` routes analyst
steps based on whether the last message has tool calls; it does not parse that
prefix. Recommendation language is injected structurally elsewhere:

The founder also reported direct inspection of the protected DRAM outputs:
`market.md` contains sentences such as “a HOLD position is recommended,”
“traders should wait for a bullish crossover,” and “aggressive buying at this
level is risky.” I have not opened that generated artifact under the repository
boundary, so those exact sentences are recorded as founder-supplied
observations rather than independently verified source claims. They matter
because they demonstrate that advice is present in analyst prose itself, not
only in the Trader's final proposal renderer.

| Section/agent | Recommendation source | Advice density against the founder's goal |
|---|---|---|
| Market Analyst | Indicator usage tips, “actionable insights,” generic stop-signal wrapper; founder-observed direct recommendations in `market.md` | **High; not portable as written** |
| Fundamentals Analyst | “Actionable insights” request; observed section is largely descriptive and close to the target | **Low-to-medium in the observed section; prompt still permits advice** |
| News Analyst | Trading/macro action framing and prediction-market context | Medium-high and structural |
| Sentiment Analyst | Trader-facing signal framing, catalysts/risks, model score | Medium; still metric/advice-prone |
| Bull/Bear Researchers | Explicitly advocate for/against investing and debate | High; incompatible as written |
| Aggressive/Conservative/Neutral Risk Analysts | Explicitly argue for high-, low-, or moderate-risk adjustments | High; incompatible as written |
| Research Manager | Structured Buy/Overweight/Hold/Underweight/Sell recommendation and strategic actions | Explicit; incompatible as written |
| Trader | Structured Buy/Hold/Sell action, entry/stop/sizing fields, final proposal line | Explicit; omit for no-advice output |
| Portfolio Manager | Structured rating, action-plan summary, price target/time horizon | Explicit; omit or replace with deterministic composition |

To integrate analytical content under Portfolio Copilot's constraints, the
required transformation is therefore two-layered: (1) narrow the analyst
prompt/tool evidence to approved public, frozen, labelled facts and
fact-free connective observations; (2) remove the downstream decision chain
and any renderer fields whose purpose is a recommendation or model-authored
number. This is a compatibility description, not an adoption decision.

## Register B — What I infer for Portfolio Copilot

### Analytical functionality that is portable, and what must change

The portable part of TradingAgents is the **coverage vocabulary**: daily trend
and volatility context, labelled public-company profile/statement categories,
and a dated event/filing trail. Its expressive section richness comes from
giving a model the complete labelled source material and allowing it to write
numbers and recommendations. Portfolio Copilot cannot import that mechanism
without violating its evidence boundary, no-advice boundary, or no-digit
contract.

| TradingAgents behavior to study | Change required for a Portfolio Copilot-compatible version | Primary lane touched |
|---|---|---|
| Readable indicator/statement tables | Keep deterministic calculations and approved labels; give the live note only the permitted refs/metadata and let the composer inject values | Codex C implementation; Claude G evidence ruling |
| Prompt-demanded final Markdown table | Make table rows deterministic; constrain the model to note atoms or connective prose rather than a model-authored table | Codex C; Claude E prompt/eval |
| Rich article and social blocks | For the News Analyst, retain SEC filing metadata plus only the separately ruled deterministic FRED/event metadata seams; no article text or interpretation | Claude G evidence boundary; Codex B ruling |
| “Actionable insights” and trader-facing tips | Replace with neutral presence/absence, trend, or coverage observations that do not tell a reader what to do | Claude E prompt contract; Claude G ruling |
| Structured sentiment score/band | Keep only if a deterministic, reviewed calculation owns it; do not let the LLM invent a metric or its digits | Codex C implementation; Claude G ruling |
| Research/debate/trader/PM decision chain | Do not carry over the recommendation-producing stages into a no-advice product; the deterministic PM floor remains the boundary, and any additive live synthesis must stay digit-free or receive backend substitution | Codex B architecture; Claude G ruling |

The exact Portfolio Copilot configuration described here is not a published
TradingAgents benchmark; its value/availability trade-off is unstudied. The
table describes necessary compatibility work, not a recommendation to adopt
any row.

### Capability gap versus freshness-of-our-snapshot gap

**Plain conclusion: this is primarily a freshness-of-our-snapshot question,
not a missing-pipe question.** Portfolio Copilot already has the important
architecture:

1. an explicitly gated FMP EOD acquisition path;
2. one bounded execution context with a request budget and in-context cache;
3. normalization into `EodBar` values;
4. frozen EOD facts retained in the saved public evidence package;
5. `as_of` and `collected_at` metadata plus freshness/caveat labels; and
6. report-generation/readback logic that rejects runtime source replacement and
   reads the saved package.

If that package's latest bar is too old, the missing capability is a fresher
approved/licensed source or a permitted refresh policy—not a new evidence
architecture. If FMP rights or endpoint access are unavailable, that is a
source-rights/configuration blocker, not proof that TradingAgents' live fetch
pattern should be imported.

### Compatibility matrix

| Concern | TradingAgents observed behavior | Portfolio Copilot existing behavior | Architectural implication |
|---|---|---|---|
| Acquisition boundary | Tool-time calls during graph execution | Public evidence prepared once, then saved | TradingAgents pattern would need a snapshot adapter |
| Price granularity | Daily bars; current-day row permitted | FMP EOD bars by contract | Difference is freshness/granularity policy, not math capability |
| Source consistency | Raw, indicator, and validator paths can use different calls/cache | One injected package-build context and normalized rows | Preserve one source/package boundary |
| Look-ahead | Date filters and validator re-check | Frozen window and saved as-of facts | Both address look-ahead; Portfolio Copilot adds replayability |
| Staleness | Ten-day stale rejection, mostly failure/sentinel | Freshness categories and EOD caveats in evidence | Keep reader-facing status, not only failure behavior |
| Persistence | Final strings/state; no source package | Saved evidence package, `requires_runtime_tools=False` | This is the structural safety difference |
| Indicator breadth | Adds VWMA/MFI and per-day windows | Latest standard indicators plus frozen-bar calculations | Optional coverage expansion, not a reason to weaken freeze |
| Rights | yfinance/Alpha Vantage rights are not solved by code | FMP lane explicitly marked internal evaluation | Commercial/public use requires a separate source-rights decision |

The existing `market_data_snapshot` endpoint and `_frozen_eod_bars` calculation
path already demonstrate that deterministic indicators can be computed after
source acquisition without handing runtime tools to report readback. The
important remaining question is whether the approved source supplies a
sufficiently recent EOD bar for the intended report date and whether its data
license permits the intended audience.

## Register C — Speculation and hypotheses to test

These are unverified hypotheses, not adoption recommendations:

1. The highest practical discrepancy risk may be same-day versus completed-EOD
   handling, not the choice between Alpha Vantage and yfinance. A synthetic
   fixture with a partial current-day bar would expose whether a consumer can
   accidentally label it EOD.
2. A provider-aware, content-hashed frozen package would make TradingAgents'
   validator concept useful without inheriting its live-fetch boundary.
3. Indicator parity may require an explicit conformance fixture because two
   implementations can both be called “RSI,” “ATR,” or “Bollinger” while
   differing in seed/history/adjustment conventions.
4. If FMP's latest permitted EOD row is consistently older than the product's
   report acceptance window, the limiting factor would be source freshness or
   rights, not a need to run provider calls during readback.
5. The apparent richness gap between DRAM's market and fundamentals sections
   may be driven more by full labelled tool payloads plus an unconstrained
   table request than by a superior section planner. A synthetic comparison of
   the same facts as labelled rows versus opaque refs could separate prompt
   structure from evidence readability.
6. “Actionable Insights” may be an emergent heading that appears reliably only
   because the role prompt repeats actionable language. Removing that phrase
   may reduce advice density without removing the underlying descriptive
   indicator coverage; this is a prompt/evaluation hypothesis, not a source
   finding.
7. The current-day-row behavior observed with VOO may produce a larger
   reader-visible discrepancy than provider choice when a run occurs during an
   open session. A synthetic clock/session fixture should compare the
   permitted-current-row and previous-completed-row policies without calling a
   provider.

The test inputs for these hypotheses should remain synthetic and provider-free:
fixed daily bars, a deliberately partial current-day row, missing/holiday rows,
stale cache metadata, and conflicting source snapshots. No live fetch is needed.

## Applicability to Portfolio Copilot

This section reports implications only; it does not recommend adoption.

- **What exists:** TradingAgents offers a useful deterministic validator pattern
  (date cutoff, fixed indicator snapshot, recent closes, explicit conflict
  instruction) and a provider router with typed failure behavior. Its live
  acquisition and persistent-cache details are not a frozen-evidence contract.
- **What is already covered here:** Portfolio Copilot already owns a bounded
  FMP EOD source path, normalized frozen bars, deterministic indicator
  calculations, source/as-of labels, and readback with no runtime tools. The
  main open variable is freshness/rights of the approved snapshot.
- **Potentially useful design input:** Codex B could compare the validator's
  fixed-indicator/conflict semantics against the existing frozen calculation
  envelope; Codex C owns any later reviewed provider/cache implementation; Claude
  G rules the evidence boundary. None of those lanes is authorized by this
  brief.
- **Widened prompt/section finding:** the market and fundamentals coverage is
  portable only after replacing model-authored tables, digits, and trader
  directives with deterministic rows plus neutral connective notes. The News
  Analyst content must remain metadata-only under the current contract. Claude
  E owns prompt/evaluation design; Codex C owns reviewed seams and deterministic
  rendering; Codex B rules whether any graph/role shape fits the architecture;
  Claude G rules the evidence and advice boundary.
- **Operational cost/complexity:** a frozen-source adapter needs one
  generation-time fetch, normalization, content/as-of metadata, validator
  coverage, stale handling, and rights attribution. Importing the live
  tool-time pattern would add source-consistency, replay, and licensing risk.
- **Hard-constraint check:** adopting a live re-fetch during report generation or
  readback would conflict with frozen saved-report reproducibility. Reusing the
  deterministic validator idea over already-saved EOD bars is compatible with
  read-only operation, deterministic finance math, private-data minimization,
  opt-in/gated LLM use, and `requires_runtime_tools=False`.
- **Provider-rights check:** yfinance's personal-use notice, Alpha Vantage's
  commercial-use terms, and FMP's multi-user display restrictions must be
  treated as unresolved commercial/public-use inputs. Code inspection does not
  establish permission to redistribute or display any provider's data.

## Source ledger and verification

### Repository sources read (no execution)

- `TradingAgents/tradingagents/dataflows/y_finance.py`
- `TradingAgents/tradingagents/dataflows/stockstats_utils.py`
- `TradingAgents/tradingagents/dataflows/market_data_validator.py`
- `TradingAgents/tradingagents/dataflows/interface.py`
- `TradingAgents/tradingagents/dataflows/alpha_vantage_common.py`
- `TradingAgents/tradingagents/dataflows/alpha_vantage_stock.py`
- `TradingAgents/tradingagents/dataflows/alpha_vantage_indicator.py`
- `TradingAgents/tradingagents/agents/analysts/market_analyst.py`
- `TradingAgents/tradingagents/agents/analysts/fundamentals_analyst.py`
- `TradingAgents/tradingagents/agents/analysts/news_analyst.py`
- `TradingAgents/tradingagents/agents/analysts/sentiment_analyst.py`
- `TradingAgents/tradingagents/agents/schemas.py`
- `TradingAgents/tradingagents/agents/utils/agent_utils.py`
- `TradingAgents/tradingagents/agents/utils/core_stock_tools.py`
- `TradingAgents/tradingagents/agents/utils/technical_indicators_tools.py`
- `TradingAgents/tradingagents/agents/utils/fundamental_data_tools.py`
- `TradingAgents/tradingagents/agents/utils/news_data_tools.py`
- `TradingAgents/tradingagents/agents/utils/macro_data_tools.py`
- `TradingAgents/tradingagents/agents/utils/prediction_markets_tools.py`
- `TradingAgents/tradingagents/agents/utils/market_data_validation_tools.py`
- `TradingAgents/tradingagents/agents/utils/structured.py`
- `TradingAgents/tradingagents/agents/managers/research_manager.py`
- `TradingAgents/tradingagents/agents/trader/trader.py`
- `TradingAgents/tradingagents/agents/managers/portfolio_manager.py`
- `TradingAgents/tradingagents/agents/researchers/bull_researcher.py`
- `TradingAgents/tradingagents/agents/researchers/bear_researcher.py`
- `TradingAgents/tradingagents/agents/risk_mgmt/aggressive_debator.py`
- `TradingAgents/tradingagents/agents/risk_mgmt/conservative_debator.py`
- `TradingAgents/tradingagents/agents/risk_mgmt/neutral_debator.py`
- `TradingAgents/tradingagents/graph/setup.py`
- `TradingAgents/tradingagents/graph/analyst_execution.py`
- `TradingAgents/tradingagents/graph/conditional_logic.py`
- `TradingAgents/tradingagents/graph/propagation.py`
- `TradingAgents/tradingagents/graph/trading_graph.py`
- `TradingAgents/tradingagents/reporting.py`
- `TradingAgents/tests/test_date_boundaries.py`
- `TradingAgents/tests/test_yfinance_stale_ohlcv_guard.py`
- `TradingAgents/tests/test_market_data_validator.py`
- `portfolio-options-agent/backend/app/services/market_data/eod_history.py`
- `portfolio-options-agent/backend/app/services/reports/source_snapshots.py`
- `portfolio-options-agent/backend/app/schemas/reports.py`
- `portfolio-options-agent/backend/app/services/reports/public_evidence.py`
- `portfolio-options-agent/backend/app/services/reports/agent_team_report.py`
- `portfolio-options-agent/backend/app/services/agent_team/tools/calculations.py`
- `portfolio-options-agent/backend/app/services/agent_team/orchestration/tool_mediated_runner.py`
- `portfolio-options-agent/docs/claude-e-agentic/PHASE_35_T7C_ROLE_PROMPT_CONTRACT_DESIGN.md`
- `portfolio-options-agent/docs/codex-b-architecture/PHASE_34A_LIVE_TOOL_MEDIATED_AGENT_TEAM_CONTRACT.md`

### External documentation checked

- [yfinance `PriceHistory.history` reference](https://ranaroussi.github.io/yfinance/reference/yfinance.price_history.html)
- [yfinance README legal notice](https://github.com/ranaroussi/yfinance#legal-stuff)
- [Alpha Vantage API documentation](https://www.alphavantage.co/documentation/)
- [Alpha Vantage Terms of Service](https://www.alphavantage.co/terms_of_service/)
- [FMP API Terms of Service](https://site.financialmodelingprep.com/developer/docs/terms-of-service)

## Cross-link to pricing research

The pricing brief now links here because licensed market-data access can be a
material variable cost and compliance prerequisite. This brief links back to
[`RESEARCH_PRICING_MODELS_2026-08-03.md`](RESEARCH_PRICING_MODELS_2026-08-03.md)
so the two decision inputs remain connected without collapsing data-rights
analysis into LLM pricing.

## Report-back (AGENT_REPORT_FORMAT)

**Task:** Revise the TradingAgents retrieval brief with the founder's
current-price/previous-close ruling, completed-bar indicator boundary, and
per-analyst advice-density correction; retain the prompt/data architecture,
shared-context, number-handling, and exact advice-injection analysis.

**Status:** Revised and complete; source review and doc-only update.

**Files changed:**

- `docs/codex-g-research/RESEARCH_TRADINGAGENTS_PRICE_RETRIEVAL_2026-08-03.md`

**Verification:** Read-only source inspection at TradingAgents revision
`01477f9afb7a47b849ed4c9259d3a9a4738d9fda`; no TradingAgents execution, live
API/provider call, generated-report inspection, `.env`/secret access, or code
change. Checked the widened conclusions against Portfolio Copilot's frozen
evidence and live-role prompt-envelope source. Codex B reviewed the brief and
confirmed the VOO/current-day-row, prompt/section, and sequential-context
findings; the brief incorporates the P36 News metadata/FRED seam and strict
no-model-digit caveat.

**Blockers:** The protected DRAM generated artifact was not inspected, so its
exact internal headings/table rows are not independently verified. The brief
marks that boundary and distinguishes source-prompt evidence from inference.

**Next step:** Codex B contracts the two-part freshness rule; Codex C owns the
completed-bar staleness question; Claude E owns the parked labelled-facts versus
opaque-reference evaluation when Track 2/3a opens. No further TradingAgents
research is proposed.
