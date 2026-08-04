# Pricing-model research for an LLM-backed Portfolio Copilot

**Date:** 2026-08-03
**Owner:** Codex G
**Mode:** Market research; docs-only; no product recommendation

## Source status and scope

**External source access: VERIFIED available.** I checked current public pages and
official documentation on 2026-08-03. Pricing figures below are dated snapshots,
not durable assumptions; list prices, included allowances, model names, and
billing rules can change. Where a vendor uses quote-only enterprise pricing, I
say so rather than infer a number. No account, holdings, broker, report, or
private product data was accessed.

Evidence labels used in this brief:

- **VERIFIED** means the claim or figure was checked against the linked vendor
  page or official documentation on the access date. The Microsoft 365, AWS,
  Twilio, OpenAI, Salesforce, and Snowflake software/pricing examples are in
  this category; where their pages publish a list price, the figure is a
  dated public snapshot.
- **VERIFIED — NO PUBLIC PRICE** means the reviewed provider page explicitly
  exposes contact-sales, contract, or licensing language without a numeric
  commercial price. This label applies specifically to the commercial
  real-time market-data quote-feed rows in §4, not to all software pricing
  patterns in the brief. ServiceNow also has verified contract-specific
  pricing, but its public pages do not provide a universal list price.
- **RECALLED: NONE USED.** No price, entitlement, or vendor practice is being
  presented from memory alone. Unlinked economic statements are Register B
  inferences or Register C hypotheses, not recalled market facts.

This brief describes pricing patterns and their operational trade-offs. Codex A owns the product decision. The founder's prerequisite is binding on the analysis: no pricing choice is defensible until the team measures marginal cost per complete saved report, including all five roles, re-asks, retries, validator work, provider/model mix, and quota/circuit-breaker behavior.

Price-data rights are a separate prerequisite for any future publication. The
companion [TradingAgents price-retrieval and frozen-evidence brief](RESEARCH_TRADINGAGENTS_PRICE_RETRIEVAL_2026-08-03.md)
records that yfinance/Yahoo Finance and Alpha Vantage publish personal-use or
commercial-use restrictions, and that FMP's terms restrict multi-user display
without a specific agreement. Any eventual price must therefore include the
licensed market-data source, retention/display rights, and related fees as
COGS/compliance inputs alongside LLM spend. The founder has now ruled that a
fresh current price may be shown during trading hours, while indicator history
must use completed bars; this makes **real-time quote licensing and cost** a
direct product input rather than a hypothetical future concern.

## Executive summary

The market separates three things that are often conflated (the examples and
figures below are **VERIFIED** against the cited public sources):

1. a **platform or seat entitlement** that pays for access, administration, security, and product features;
2. a **usage allowance or credit wallet** that meters expensive AI work; and
3. a **provider bill** that may remain the customer's responsibility under BYOK.

Microsoft 365 illustrates seat tiers: the subscription gates applications, storage, device limits, and Copilot/agent capabilities; heavier or more privileged AI access is handled with add-on licensing, priority access, or Copilot Credits rather than an assumption that every seat has identical unlimited work-data reasoning. ServiceNow combines role/application subscriptions with Now Assist or AI-agent entitlements and an assist meter whose consumption varies by skill/agent complexity.

AWS, Twilio, and OpenAI make the variable unit explicit. AWS meters each service with its own unit (for example, compute time, storage, requests, or data transfer), and adds calculators, budgets, commitments, and volume tiers. Twilio charges message segments, phone numbers, minutes, monthly active users, and carrier/channel fees depending on the product. OpenAI API prices input, cached input, and output tokens by model, with separate tool charges and prepaid credits/auto-recharge controls; API access stops or errors when the balance/quota is exhausted, subject to billing delay.

The closest analogues to an LLM-backed report product are hybrids. Salesforce places Agentforce on the Salesforce platform and offers conversation pricing, action-based Flex Credits, per-user access, and a flat-fee option. Snowflake separates platform credits from AI Credits, bills AI features by tokens, pages, retrieval, or serving compute, and provides account/resource budgets. ServiceNow combines base product/SKU gates with AI assist pools and monitors usage by skill and instance. These systems expose the metered AI layer without making the whole platform a raw token bill.

BYOK moves provider consumption cost **and the provider entitlement/account
responsibility** to the customer while the SaaS vendor charges for the platform.
Cursor documents this directly for supported model providers; Salesforce's Flex
Credit rate card also distinguishes “Bring Your Own Large Language Models”
usage types. BYOK can remove the vendor's model-spend risk, but it adds key
lifecycle, privacy, provider-policy, model-availability, support, and margin
questions. “Bring your own provider/model” is not automatically “the customer
key never touches the SaaS boundary.” The commercial distinction is therefore
stronger than cost-shifting: BYOK changes who holds the inference entitlement
and who must satisfy the provider's permitted-use terms.

The founder's flat-subscription concern is economically real: if monthly price is fixed while a user's report count, re-asks, model tier, and token volume vary, a heavy user can create more variable COGS than the subscription covers. Standard mitigations are prepaid or included credits, fair-use/rate caps, tier-gated model access, explicit overage, usage alerts/budgets, model routing/caching, and a cold-start design that limits or prices expensive features until the cost distribution is measured. None of these is a recommendation for Portfolio Copilot; each moves cost, friction, or support work to a different place.

Real-time quote data adds a separate cost layer. **VERIFIED finding:** the
provider/API price is not
the same as the right to display a quote to an end user: Yahoo's public terms
restrict commercial reuse without permission, Alpha Vantage directs commercial
real-time users to sales, and FMP's commercial display/redistribution tier is
enterprise quote-based. A free or personal API plan therefore cannot be treated
as a commercial quote license. The provider rows below record what is publicly
verifiable and leave unposted commercial prices as unposted.

This is a **publish-time gate, not a build-time gate**. A team can continue
building and measuring the report path without a commercial real-time display
entitlement; the entitlement must be contracted before a public product shows
current quotes to end users. It should not be read as a reason to stall
implementation.

## Register A — What the sources show

This register reports vendor-published mechanics. It is not a recommendation.

### 1. Seat and subscription pricing

#### Microsoft 365

Microsoft's **“Microsoft 365 Business Plans and Pricing”** page showed, on the access date, U.S. annual-billing list snapshots of **$6.00/user/month for Business Basic, $12.50 for Business Standard, and $22.00 for Business Premium**. The page shows a 1–300 employee range, 1 TB per user, and different desktop/mobile application and security entitlements by plan. These are plan/feature gates, not a usage meter. [Microsoft 365 Business Plans and Pricing](https://www.microsoft.com/en-us/microsoft-365/business/microsoft-365-plans-and-pricing) (Microsoft, page accessed 2026-08-03)

Microsoft's **“License options for Microsoft 365 Copilot”** says Microsoft 365 Copilot is an add-on to qualifying Microsoft 365/Office plans, while Copilot Chat is automatically available to eligible organizations. Microsoft's **“How Copilot Chat works with and without a Microsoft 365 Copilot license”** distinguishes standard access and limited work-data reasoning without the add-on from priority access, full work-data reasoning, and extensive agent access with the add-on. Microsoft also documents pay-as-you-go agent access measured in Copilot Credits for tenants that do not assign a full Copilot license. [License options for Microsoft 365 Copilot](https://learn.microsoft.com/en-us/microsoft-365/copilot/microsoft-365-copilot-licensing), [How Copilot Chat works with and without a Microsoft 365 Copilot license](https://support.microsoft.com/en-US/Microsoft-365-Copilot/how-copilot-chat-works-with-and-without-a-microsoft-365-copilot-license), [Set up Microsoft 365 Copilot and assign licenses](https://learn.microsoft.com/en-us/microsoft-365/copilot/microsoft-365-copilot-setup) (Microsoft, updated 2026)

The source pages do not describe an unlimited, identical AI-cost envelope for every seat. They use license assignment, capability tiering, priority access, limited standard access, and credits/pay-as-you-go agents to separate ordinary users from heavier or more advanced AI work. Exact Copilot add-on pricing is not consistently exposed on the public plan page used here; it is therefore omitted.

#### ServiceNow

ServiceNow's **ITSM Pricing** page presents scalable Standard, Professional, and Enterprise packages and calls out Now Assist and AI Platform capabilities in the higher packages, but it directs buyers to contact ServiceNow rather than publishing a universal list price. [IT Service Management Pricing](https://www.servicenow.com/products/itsm/pricing.html) (ServiceNow, page accessed 2026-08-03)

ServiceNow's **“Now Assist FAQs”** says licensing for Now Assist and Pro Plus/Enterprise Plus is account-specific and that consumption is measured in **assists**, with different skills and uses consuming different numbers of assists. ServiceNow's **“Monitoring Now Assist usage”** documentation exposes purchased versus consumed entitlements, instance and skill breakdowns, action counts, assist ratios, and total assists. In January 2026 release notes, ServiceNow changed Now Assist tracking from a rolling look-back to a contract-anniversary **365-day burn-down** model. [Now Assist FAQs](https://www.servicenow.com/community/now-assist-articles/now-assist-faqs/ta-p/2685122), [Monitoring Now Assist usage](https://www.servicenow.com/docs/r/platform-administration/monitoring-now-assist-usage.html), [Subscription Management v2 release notes](https://www.servicenow.com/docs/en-US/bundle/store-release-notes/page/release-notes/store/platform-capabilities/store-platcap-rn-subscription-mgmt-v2.html) (ServiceNow, updated 2026)

ServiceNow's public AI-agent announcement said AI Agent Orchestrator and AI Agent Studio would be included for Pro Plus and Enterprise Plus customers, while current documentation still describes license-dependent features and assist consumption. The safe factual statement is that the **SKU gates access and an assist entitlement meters usage**; it is not that the AI layer is unmetered. [ServiceNow AI Agent Orchestrator and AI Agent Studio](https://www.servicenow.com/uk/company/media/press-room/ai-agents-studio.html) (ServiceNow, 2025 announcement)

### 2. Consumption and usage pricing

#### AWS

AWS's **Pricing** page describes pay-as-you-go for most services: customers pay for individual services for as long as used, without long-term licensing, and can use the AWS Pricing Calculator. AWS also documents flat-rate plans with no overage charges, one- or three-year Savings Plans measured in committed dollars per hour, and volume-based discounts where per-unit rates fall as usage grows. AWS Budgets adds threshold alerts and optional actions that can control resources or permissions. [AWS Pricing](https://aws.amazon.com/pricing/), [AWS Budgets Pricing](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/) (Amazon Web Services, pages accessed 2026-08-03)

AWS does not have one universal unit. The billable unit is service-specific: examples include vCPU-hour, request, GB-month, GB transferred, invocation, or model token. Predictability comes from the calculator, budgets, alerts/actions, service-specific rate cards, commitments, and—in selected offerings—flat-rate packaging. The operational burden is a large meter vocabulary and a need to attribute usage to accounts, services, regions, and projects.

#### Twilio

Twilio's **Messaging Pricing** page describes pay-as-you-go, volume discounts, and monthly volume commitments. The U.S. SMS page shown on the access date lists **$0.0083 per outbound or inbound SMS segment** for long codes, plus carrier fees; MMS and other channel rates differ. Twilio emphasizes that a message may incur phone-number, message-segment, carrier, channel, and compliance/feature fees. [Messaging Pricing](https://www.twilio.com/en-us/pricing/messaging), [U.S. SMS Pricing](https://www.twilio.com/en-us/sms/pricing/us) (Twilio, current pages accessed 2026-08-03; SMS page says prices may change)

Twilio's newer conversational products use different units: Conversations can charge per monthly active user, message segment, number, and channel; Conversation Relay is listed at **$0.07/minute**; knowledge storage is listed at **$0.018/GB-hour** and retrieval at **$0.005/retrieval**. These figures are snapshots from Twilio's **Conversational AI solutions pricing** page. [Conversational AI solutions pricing](https://www.twilio.com/en-us/products/conversational-ai/pricing) (Twilio, accessed 2026-08-03)

Predictability comes from exposing each fee component, downloadable rate data, volume tiers, and customer-controlled volume commitments. Overage is ordinary usage billing rather than a hidden penalty; the trade-off is bill complexity when one interaction crosses several metered channels.

#### OpenAI

OpenAI's developer model pages price API usage by **input tokens, cached input tokens, and output tokens**, with model-specific rates and possible per-tool charges. On 2026-08-03, the GPT-5.6 model pages displayed these snapshots per million text tokens: Luna **$1 input / $0.10 cached input / $6 output**, Terra **$2.50 / $0.25 / $15**, and Sol **$5 / $0.50 / $30**. Long-context surcharges, reasoning tokens, batch/flex modes, and tool-specific charges can change the effective report cost. [GPT-5.6 Luna](https://developers.openai.com/api/docs/models/gpt-5.6-luna), [GPT-5.6 Terra](https://developers.openai.com/api/docs/models/gpt-5.6-terra), [GPT-5.6 Sol](https://developers.openai.com/api/docs/models/gpt-5.6-sol) (OpenAI, current model pages accessed 2026-08-03)

OpenAI's **Prepaid Billing** documentation says new API accounts use prepaid billing, with a **$5 minimum purchase and $10 default**, configurable auto-recharge threshold and amount, and an optional monthly recharge limit. Purchased credits expire after one year and are non-refundable. When credits are exhausted, requests return a billing-quota error; OpenAI notes that cut-off can be delayed, allowing negative balance to appear and be deducted from a later purchase. Trust tiers also control RPM/TPM limits. [What is prepaid billing?](https://help.openai.com/en/articles/8264778-what-is-prepaid-billing) (OpenAI Help Center, updated 2026)

OpenAI therefore makes a variable bill more predictable with token-level rates, cached-input discounts, prepaid balance, auto-recharge limits, quota errors, and trust-tier rate limits. It does not make the cost of a multi-agent report predictable without measuring the actual prompt, tool, reasoning, retry, and output distribution.

### 3. Hybrid platform fee plus metered AI

#### Salesforce

Salesforce's **Agentforce Pricing** page shows a platform/edition context plus several AI access models. Current page snapshots show **Flex Credits at $500 per 100,000 credits**, **Conversations at $2 per conversation**, an **Agentforce User License at $5/user/month**, a **$0 Salesforce Foundations** entry point, and a **$125/user/month Flat Fee Access** option. The page also describes action-based consumption and feature eligibility by model. These are public list-price snapshots and may be changed by Salesforce or contract. [Agentforce Pricing](https://www.salesforce.com/agentforce/pricing/) (Salesforce, page accessed 2026-08-03)

Salesforce's **Agentforce Pricing** help article explains that one Agentforce action consumes 20 Flex Credits, or $0.10 at the listed credit price, while conversation pricing charges $2 regardless of conversation complexity. Salesforce's launch announcement says Flex Credits are intended to align cost with actions and let customers start with small use cases and expand. [Agentforce Pricing](https://help.salesforce.com/s/articleView?id=004811240&language=en_US&type=1), [Salesforce Introduces New Flexible Agentforce Pricing](https://www.salesforce.com/news/press-releases/2025/05/15/agentforce-flexible-pricing-news/) (Salesforce, 2025–2026)

The important hybrid mechanics are: base Salesforce platform/edition; optional or included AI access; a coarse conversation unit for simplicity; a finer action/credit unit for cost/value alignment; and a flat-fee alternative for buyers who prefer predictability. Salesforce also publishes a rate card in which BYO-LLM prompts have distinct credit multipliers from Salesforce-enabled foundational LLM prompts. [Flex Credits Rate Card](https://www.salesforce.com/en-us/wp-content/uploads/sites/4/assets/pdf/agentforce/Flex-Credits-Rate-Card-02.23.2026.pdf) (Salesforce, February 2026)

#### Snowflake

Snowflake's **Snowflake AI Pricing** documentation explicitly separates **AI Credits** from Platform Credits. AI features have no per-seat fee; AI Credits use a flat pricing model by feature and route, while warehouses, storage, and data transfer continue to use Platform Credits. The page displayed **$2.00 per AI Credit for global routing and $2.20 for regional routing** at access time, with automatic discounts based on annual contract value. [Snowflake AI Pricing](https://docs.snowflake.com/en/user-guide/snowflake-cortex/pricing) (Snowflake, page accessed 2026-08-03)

Snowflake's AI units vary by capability: Cortex Agents and AI Functions are token-based; Cortex Analyst can be billed per 1,000 messages when called directly; Cortex Search uses serving compute per indexed data and embedding compute; AI Parse Doc uses pages. Multi-step agent cost is additive across underlying services. Snowflake provides usage-history views and resource/shared budgets, including actions that can revoke access or cancel runaway work, though budget evaluation/enforcement is periodic rather than instant. [AI cost management and governance](https://docs.snowflake.com/en/user-guide/snowflake-cortex/governance-and-availability/ai-cost-management), [Resource budgets for Cortex Agents](https://docs.snowflake.com/en/en/user-guide/snowflake-cortex/cortex-agents-resource-budgets) (Snowflake, updated 2026)

This is a hybrid in a different shape from Salesforce: an existing data/compute platform bill remains, while AI gets a separate credit currency and governance surface. It makes AI spend visible without requiring a seat for every person, but requires usage attribution across models, queries, agents, warehouses, and regions.

#### ServiceNow's AI SKU layer

ServiceNow's base application/role subscription gates applications and users. Now Assist/AI Agent features are license-dependent, and ServiceNow documents an assist pool whose consumption depends on skills, actions, and agent complexity. The **Now Assist usage** page provides purchased-versus-used entitlement reporting by instance and skill, while the 365-day burn-down model gives a contract-period allowance rather than an unlimited promise. Exact prices and overage/true-up terms are contract-specific. [Monitoring Now Assist usage](https://www.servicenow.com/docs/r/platform-administration/monitoring-now-assist-usage.html), [Now Assist FAQs](https://www.servicenow.com/community/now-assist-articles/now-assist-faqs/ta-p/2685122) (ServiceNow, updated 2026)

ServiceNow's community operational guidance gives an illustrative agentic-workflow meter: 0–4 tools, 5–8 tools, and 9–20 tools map to small, medium, and large tiers with 25, 50, and 150 assists in that example. This is an official community guidance page for the Australia release, not a universal public rate card; it is useful evidence of complexity-based metering, not a number to copy. [Best practices in managing AI agents, skills, and assists](https://www.servicenow.com/community/now-assist-articles/best-practices-in-managing-ai-agents-skills-and-assists-in/ta-p/3569710) (ServiceNow Community, updated 2026)

### 4. Real-time quote data: licensing and public price visibility

This section covers the providers already present in the retrieval brief. It
distinguishes an API subscription from exchange-data rights and end-user
display rights. A quote shown inside a multi-user product is a display/
redistribution use even when the product is read-only and the quote is shown
only once per saved report. Every provider-row capability, terms statement, and
price-status statement below is **VERIFIED** against the linked public source on
2026-08-03; “No verified commercial quote-feed price posted” means **VERIFIED —
NO PUBLIC PRICE**, not a recalled or guessed number.

| Provider | Real-time capability described publicly | Public price found for a commercial end-user quote feed | Terms / display posture | Cost implication |
|---|---|---|---|---|
| **Yahoo Finance / yfinance** | Yahoo's consumer pages advertise real-time market data; yfinance is an open-source wrapper around Yahoo data, not a licensed commercial feed. | **No verified commercial quote-feed price posted.** Yahoo's API terms say no fee is currently charged for API access under that agreement, but that is not a finance-data redistribution license. | yfinance's README points users to Yahoo terms and personal-use limits; Yahoo's Terms of Service prohibit commercial exploitation and creating a data feed/app or substitute service without explicit written permission. The Yahoo Developer guidelines say non-commercial APIs cannot be embedded in paid/SaaS or ad-monetized applications. [yfinance legal notice](https://github.com/ranaroussi/yfinance#legal-stuff), [Yahoo Terms of Service](https://legal.yahoo.com/xw/en/yahoo/terms/otos/index.html), [Yahoo Developer guidelines](https://legal.yahoo.com/us/en/yahoo/guidelines/ydn/index.html), [Yahoo API terms](https://legal.yahoo.com/us/en/yahoo/terms/product-atos/apitnc/index.html) | Treat yfinance as an evaluation/personal-use source only until Yahoo grants a written commercial data/display license. A Yahoo consumer subscription price is not a SaaS redistribution price. |
| **Alpha Vantage** | `GLOBAL_QUOTE` and `REALTIME_BULK_QUOTES` support realtime or delayed US data through entitlement/premium paths; default quote responses are end-of-day. Alpha Vantage states it is Nasdaq-licensed for realtime and delayed US data. | Personal premium plans have a monthly/annual selector, but the current public page did not expose a numeric amount in the retrieved HTML. **Commercial realtime pricing is contact-sales/quote-based.** | Alpha Vantage's realtime policy and API docs say personal/non-commercial users can subscribe to premium plans, while business/commercial realtime or 15-minute delayed use must contact Alpha Vantage. Its Terms define providing accessed information to others and commercial investment analysis as commercial use. [Market Data Policies](https://www.alphavantage.co/realtime_data_policy/), [Premium API Key](https://www.alphavantage.co/premium/), [API documentation](https://www.alphavantage.co/documentation/), [Terms of Service](https://www.alphavantage.co/terms_of_service/) | Budget for both an API/premium plan and a negotiated exchange/data-display license. The publicly visible personal plan does not establish permission to display quotes to Portfolio Copilot users. |
| **Financial Modeling Prep (FMP)** | FMP documents real-time stock quote, batch quote, ETF quote, aftermarket trade, and aftermarket quote endpoints. | The commercial pricing page lists **Enterprise — Contact Us** for real-time data, 3,000+ calls/minute, 99.9% SLA, and commercial display/redistribution. No fixed public dollar amount is shown. | FMP's commercial page explicitly labels display/redistribution and says a specific Data Display and Licensing Agreement is required. Its Terms prohibit personal-plan multi-user display, redistribution, and third-party access without that agreement. [Commercial pricing](https://site.financialmodelingprep.com/developer/docs/pricing?planType=commercial), [Stock Quote API](https://site.financialmodelingprep.com/developer/docs/stable/quote), [Terms of Service](https://site.financialmodelingprep.com/developer/docs/terms-of-service) | Commercial quote cost is an enterprise sales input, not the personal Starter/Premium subscription price. The agreement must cover quote freshness, display audience, retention, redistribution, call volume, and any exchange pass-through fees. |

The source evidence is thin on comparable dollar prices because commercial
real-time market data is commonly sold by quote rather than consumer list
price. The safe accounting treatment is therefore **license cost unknown until
sales quote/contract**, plus API calls, bandwidth, storage/retention, and any
exchange or redistribution fees. Do not use a public personal-plan number as a
proxy for commercial cost. This absence applies to the reviewed providers'
commercial end-user real-time quote feeds; it does **not** mean that the
software pricing patterns in §§1–3 lack verified public sources. Those sections
separate public list prices (for example, Microsoft, Twilio, OpenAI, Salesforce,
and Snowflake) from verified contract-only pricing (for example, ServiceNow).

### 5. Bring-your-own-key / bring-your-own-model

#### Cursor: explicit BYOK

Cursor's **Bring your own API key** documentation says users can enter their own OpenAI, Anthropic, Google, Azure OpenAI, or AWS Bedrock credentials and send unlimited AI messages at their own provider cost. It also says custom keys work only with standard chat models; specialized features such as tab completion continue using Cursor-built models. This is **VERIFIED** documentation, not a recalled BYOK example. [Bring your own API key](https://cursor.com/help/models-and-usage/api-keys) (Cursor, page accessed 2026-08-03)

The commercial pattern is a platform subscription plus customer-paid inference
for supported paths. It shifts token invoices, provider limits, and the
inference entitlement to the customer, while the SaaS still owns product
functionality and feature coverage. The documented restriction on specialized
features shows why BYOK is rarely a complete replacement for managed
inference.

#### Salesforce: BYO-LLM as a metered category

Salesforce's **Flex Credits Rate Card** has a distinct “Bring Your Own Large Language Models” category with its own prompt multipliers. This is not a pure zero-usage platform plan: the customer supplies or selects the model path, while Salesforce still meters platform actions/prompts through its credit currency. [Flex Credits Rate Card](https://www.salesforce.com/en-us/wp-content/uploads/sites/4/assets/pdf/agentforce/Flex-Credits-Rate-Card-02.23.2026.pdf) (Salesforce, February 2026)

#### ServiceNow: bring-your-own provider, not necessarily customer-key billing

ServiceNow's **Now Assist FAQs** describe support for ServiceNow's own and OEM/external LLMs through connectors, including Azure OpenAI and Claude for some skills. This is a bring-your-own-provider/model capability; the FAQ does not establish that the customer always supplies a raw API key or that ServiceNow relinquishes the consumption bill. [Now Assist FAQs](https://www.servicenow.com/community/now-assist-articles/now-assist-faqs/ta-p/2685122) (ServiceNow, updated 2026)

### 6. Standard cost-control mitigations visible in the market

The sources show several recurring controls, though no source says that one combination is universally correct:

- **Included credits or allowances:** Microsoft Copilot Chat is included for eligible subscriptions with a standard access envelope; Salesforce Foundations advertises a $0 entry point; ServiceNow contracts assist entitlements; Snowflake separates AI Credits; OpenAI offers prepaid API credits.
- **Fair-use and abuse controls:** OpenAI's ChatGPT Business page says unlimited access is subject to abuse guardrails; ChatGPT Pro likewise qualifies “unlimited” access by abuse guardrails. A seat promise can therefore be a policy-bounded service promise rather than a hard cost ceiling. [OpenAI Business Pricing](https://openai.com/business/pricing/), [What is ChatGPT Pro?](https://help.openai.com/en/articles/9793128/) (OpenAI, current pages accessed 2026)
- **Tier-gated model/capability access:** Microsoft distinguishes standard from priority access and limited from full work-data reasoning; OpenAI distinguishes plan access, API trust tiers, model rates, and flexible/priority processing; ServiceNow gates AI by product/SKU and roles; Cursor limits BYOK to supported standard models.
- **Prepaid wallets and overage controls:** OpenAI supports balance thresholds, auto-recharge, and monthly recharge limits; Salesforce sells credit packs; AWS supports budgets, alerts, flat-rate plans, and commitments; Snowflake supports budgets and automated actions; Twilio offers volume commitments and discounts.
- **Model and workload shaping:** OpenAI documents cached-input pricing and recommends lower-cost models for cost-sensitive workloads; Snowflake exposes token/usage history and budget controls; ServiceNow's assist ratio makes over-tooled agent workflows visibly more expensive. These are operational levers, not merely price-page copy.

## Register B — What I infer for Portfolio Copilot's cost problem

These are inferences from the sourced patterns, not recommendations.

### Why an early flat subscription can lose money

Let `P` be fixed monthly subscription revenue per customer, `F` the allocated fixed service cost, `r` the number of complete saved reports in a month, and `C_report` the marginal cost of one complete report. A simplified monthly contribution is:

`contribution = P - F - r × C_report`.

For an LLM-backed five-role report, `C_report` is not merely one model call. It includes all role calls, prompts, tool calls, input/output/reasoning tokens, cached and uncached input, provider fees, retries/re-asks, auditor passes, circuit-breaker recovery, storage/queue overhead, and any paid external retrieval or source operation. The founder's 120-case batch already demonstrated why a mean based on successful first attempts is insufficient: quota limits and a circuit breaker make the tail operationally material.

Early-stage flat subscription economics are especially exposed because:

- the user distribution is unknown, so a few heavy reviewers can dominate usage;
- the product has not yet pooled enough customers for light and heavy usage to average out;
- five-role orchestration multiplies calls before any failed-note re-ask;
- quality/safety gates can add calls without adding a visible report unit;
- model prices, quota tiers, and routing can change; and
- a user can value one report while causing highly variable provider work.

This is not an argument against subscriptions. It is why a seat price without an allowance, cap, model gate, or overage path is a cost-risk decision rather than a neutral packaging choice.

### What makes a variable bill predictable

The recurring design choices are:

1. **Choose a customer-visible unit:** report, report credit, role analysis, token, action, conversation, minute, or a mixed wallet. A good unit is countable before execution, legible after execution, and correlated enough with COGS that heavy users cannot hide in a “simple” label.
2. **Expose the allowance:** included reports/credits, expiry/rollover, per-user or per-workspace pool, and what happens at zero.
3. **Bound the tail:** pre-run eligibility checks, maximum role calls, re-ask budget, model tier, prompt/output budgets, daily/monthly limits, and circuit-breaker behavior.
4. **Choose overage semantics:** hard stop, explicit top-up, postpaid invoice, lower-cost fallback, or no overage with a slower/limited service. “Unlimited” generally requires abuse/fair-use controls and an internal cost budget.
5. **Make usage attributable:** per customer, report, role, model, retry, and outcome. Without this, a price unit cannot be reconciled to gross margin.
6. **Offer predictability tools:** calculator, spend dashboard, alerts, budget actions, prepaid balance, volume commitments, or an enterprise contract with a true-up.

### How the patterns map to Portfolio Copilot's shape

Portfolio Copilot's billable experience is a **complete saved report**, not a token stream. The backend already has a deterministic floor and role gates, so a report-level allowance could be more intelligible to a manual investor than raw tokens. However, a report is not cost-homogeneous: a five-role run with re-asks and a report that falls back after a first-pass gate failure consume different resources. A report credit therefore needs an internal cost envelope and explicit treatment of failed, retried, and fallback runs.

The market suggests a few neutral design questions for Codex A:

- Should one credit mean an attempted report, a successfully saved report, or a bounded report budget regardless of acceptance outcome?
- Is a role-level or report-level unit more legible while preserving the ability to stop runaway re-asks?
- Are deterministic-only/fallback reports included in the same allowance as five-role live reports?
- Is the expensive model a tier gate, an add-on, a credit multiplier, or an internal routing choice?
- Does zero balance hard-stop generation, offer a paid top-up, or produce deterministic-only output?
- Are credits pooled per user, account/workspace, or plan, and do they roll over?
- Which customer-facing estimate is safe before the system has measured p50/p95 report cost?

### Operational requirements by pattern

| Pattern | Customer-facing simplicity | Margin behavior | Heavy-user control | Operational requirements | Main failure mode |
|---|---|---|---|---|---|
| Seat/subscription | High; predictable invoice | Vendor absorbs usage variance unless caps/gates exist | Feature tiers, fair use, model/priority gates, admin assignment | Seat provisioning, entitlement enforcement, abuse monitoring, cohort margin analysis | Heavy users consume more than price assumes; “unlimited” becomes an unbounded COGS promise |
| Pure consumption | Accurate cost alignment | Strong variable-cost pass-through | Balance, quotas, budgets, rate limits, hard stop or overage | Metering, billing, customer estimates, usage attribution, support for bill shocks | Complex/volatile bills; customers cannot predict multi-step usage |
| Platform + metered AI | Separates durable platform value from variable AI work | Platform fee covers fixed product; AI meter protects variable margin | Included credits, per-action/conversation tier, top-ups, flat-fee alternative | Wallet/credit ledger, rate card, entitlements, reconciliation, usage UI | Meter unit does not match value or COGS; disputes over what counts |
| BYOK | Low or separate AI bill for vendor; customer pays provider | Vendor avoids model COGS but may lose usage margin | Provider-side limits plus platform feature limits | Key custody/rotation or pass-through, model compatibility, privacy/terms, support boundaries | Key/security liability, fragmented provider UX, provider variance, incomplete feature coverage |
| Cold-start/intro allowance | Low-friction trial if bounded | Limits launch exposure while measuring demand | Expiring credits, invite/paid pilot, lower model tier, report cap | Fraud controls, expiry, conversion analytics, accurate cost telemetry | Users perceive limits as arbitrary; underpricing can persist after launch |

No row is ranked. The table is a decision input, not an adoption recommendation.

## Register C — Speculation and hypotheses to test

These are deliberately speculative and should not be treated as market facts.

1. A report-credit model may be easier for a manual investor to understand than token billing, but only if the report's cost variance is kept within a bounded band by call/re-ask/model controls.
2. A hybrid platform fee plus included report credits plus explicit top-up may map better to the product's saved-report acceptance unit than per-seat “unlimited” access, but this depends on measured usage concentration and willingness to pay.
3. If five-role re-asks produce a long cost tail, a tier-gated model or re-ask allowance may control COGS more effectively than a larger flat subscription price, at the cost of quality/availability differences across tiers.
4. BYOK may fit privacy-sensitive technical buyers while being a poor default for manual investors who do not already manage model-provider accounts. It also may be incompatible with a simple read-only product experience if key handling expands the privacy/support boundary.
5. A cold-start plan with bounded live-report credits could generate a more informative cost/retention sample than a free unlimited trial, but the right allowance cannot be chosen before the marginal-cost harness is run across representative synthetic cases.
6. The most damaging hidden variable may be not reports per user but **reports per user × re-ask rate × model tier**. A pricing study that measures only report count could still understate cost risk.

## Required measurement before a pricing decision

This is a prerequisite flag for Codex A, not a recommendation. The existing harness should measure at least:

| Measurement | Required breakdown |
|---|---|
| Marginal provider COGS per attempted run | model/provider, input/cached/output/reasoning tokens, tool calls, prompt-cache status |
| Marginal provider COGS per complete saved report | successful five-role report, partial/failed role, deterministic fallback, re-ask path |
| Tail cost | p50, p75, p90, p95, p99; maximum bounded by circuit breaker |
| Reliability-cost interaction | first-pass acceptance, re-ask count, validator drops, report completion, quota/circuit-breaker events |
| Infrastructure variable cost | queue/runtime, storage, retrieval/source calls, observability, payment/billing costs attributable to the report |
| Real-time quote COGS | provider/API call cost, quote frequency, symbol count, current-vs-previous-close branch, timestamp/storage costs, and any exchange/display/redistribution fees |
| Real-time licensing status | provider contract, exchange entitlements, permitted audience, display/redistribution rights, retention, derived-data rules, and renewal/true-up terms |
| Usage distribution | reports/customer/month, concurrent runs, heavy-user share, cohort retention, free/trial behavior |
| Unit sensitivity | cost per role note, cost per attempted report, cost per saved report, cost per accepted live report |
| Counterfactual controls | lower model, fewer roles, no re-ask, cached prompt, deterministic-only fallback |

The output should include a cost distribution and a customer-visible unit mapping. A single average cost is inadequate if 120-case runs encounter quota ceilings or circuit breakers. The measurement also needs a policy for whether failed provider attempts are counted as product cost even when no report is displayed; economically they are still COGS.

## Applicability boundaries and safety notes

- This research does not authorize a price, plan, usage allowance, model tier, or BYOK path.
- Read-only operation, no trade execution, deterministic financial math, private-data minimization, opt-in live reasoning, evidence closure, and frozen saved-report readback remain unchanged.
- Usage metering must not expose raw holdings, account identifiers, provider secrets, prompts, or dynamic private evidence in customer-facing billing records.
- BYOK would not remove the need for the existing privacy boundary; it may add key-management and provider-boundary risk.
- A usage cap may stop an LLM run, but it must not make deterministic outputs appear incomplete or imply that a blocked live note is a financial recommendation.
- The founder's freshness rule creates two separate market-data cost lines:
  current-price acquisition (fresh during trading hours, previous close when
  closed) and completed-bar history for indicators. Quote licensing/display
  rights and price must be measured independently from EOD-bar access.
- “Unlimited,” “fair use,” “credits,” “actions,” “conversations,” and “reports” are commercial terms requiring explicit definitions, expiry/overage behavior, and auditability.

## Source ledger

The links in Register A are the primary sources used for the corresponding claims. The most important current pages are:

- Microsoft 365 Business Plans and Pricing; Microsoft 365 Copilot licensing and Copilot Chat comparison pages.
- ServiceNow ITSM Pricing; Now Assist FAQ; Monitoring Now Assist Usage; Subscription Management release notes; AI Agent announcement.
- AWS Pricing and AWS Budgets Pricing.
- Twilio Messaging, U.S. SMS, and Conversational AI pricing pages.
- OpenAI developer model pages, OpenAI prepaid billing, and OpenAI Business/Pro pricing pages.
- Salesforce Agentforce Pricing, pricing help article, launch announcement, and Flex Credits Rate Card.
- Snowflake AI Pricing, AI cost management/governance, and Cortex Agent resource-budget documentation.
- Cursor API Keys documentation.
- Yahoo Finance/yfinance legal and API terms; Yahoo Developer Network commercial-use guidelines.
- Alpha Vantage Market Data Policies, Premium API Key page, realtime quote/API documentation, and Terms of Service.
- FMP commercial pricing, Stock Quote API documentation, and Terms of Service.

## Applicability to Portfolio Copilot

The market evidence describes mechanisms, not a product decision. The closest observed patterns are: a seat/platform entitlement for durable product value; an included allowance or credit wallet for expensive AI work; explicit overage/top-up or hard-stop semantics; and optional provider-billed BYOK for customers who accept additional operational complexity. Salesforce, Snowflake, and ServiceNow show three different hybrid meters—actions/conversations, AI credits/tokens, and assists—demonstrating that the unit is a product and accounting choice, not a universal industry standard.

The concrete next input for Codex A is the measured marginal cost distribution for a complete saved five-role report, including re-asks and circuit-breaker runs. Until that measurement exists, this brief intentionally does not recommend seat, usage, hybrid, BYOK, or cold-start adoption.

The pricing decision also depends on the separate data-rights/freshness review
in [RESEARCH_TRADINGAGENTS_PRICE_RETRIEVAL_2026-08-03.md](RESEARCH_TRADINGAGENTS_PRICE_RETRIEVAL_2026-08-03.md).

The new direct input is the real-time quote line item: no reviewed provider
offers a publicly verified commercial display price in the pages above. Yahoo
and Alpha Vantage expose personal-use or contact-sales boundaries, while FMP
exposes a commercial Enterprise contact-sales tier with display/redistribution
and real-time data. Codex A therefore needs a provider quote/contract—not a
consumer subscription number—before treating current-price freshness as a
publishable operating cost.

## Report-back (AGENT_REPORT_FORMAT)

**Task:** Update the pricing-model brief with real-time quote data licensing,
commercial display terms, and publicly verifiable provider pricing; preserve
the no-recommendation posture.

**Status:** Complete; required VERIFIED/RECALLED clarification and publish-time
entitlement revision applied. No new research is proposed.

**Files changed:**

- `docs/codex-g-research/RESEARCH_PRICING_MODELS_2026-08-03.md`

**Verification:** External source access was available; current official
Microsoft, ServiceNow, AWS, Twilio, OpenAI, Salesforce, Snowflake, Yahoo, Alpha
Vantage, FMP, and BYOK documentation/pricing/terms pages were checked on
2026-08-03. Public software figures are marked VERIFIED dated snapshots or
verified contract-only/quote-only status. Commercial real-time quote rows are
marked VERIFIED — NO PUBLIC PRICE. No account, holdings, broker, report,
secret, or provider API data was accessed. No TradingAgents code was run or
modified. The companion retrieval brief remains accepted and unchanged.

**Blockers:** Commercial real-time quote prices are not publicly posted by the
reviewed providers; Yahoo and Alpha Vantage direct commercial users to terms or
sales, and FMP lists Enterprise as Contact Us. Exact COGS therefore requires
provider sales quotes/contracts and exchange-entitlement terms. This is a
publish-time gate, not a build-time blocker.

**Next step:** Stand down on new research. Codex A owns the pricing decision
after marginal report and quote-data COGS measurement; the accepted
TradingAgents brief is routed separately to Codex B, Claude H, and Claude E as
already assigned by Claude G.
