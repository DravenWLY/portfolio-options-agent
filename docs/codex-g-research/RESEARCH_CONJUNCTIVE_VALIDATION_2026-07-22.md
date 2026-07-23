# P36-R3 Research Brief: Conjunctive Output Validation and Partial Acceptance

**Date:** 2026-07-22  
**Owner:** Codex G  
**Scope:** Research and design recommendations only; no implementation, provider calls, or real data  
**Builds on:** `RESEARCH_OUTPUT_SAFETY_GATING_2026-07-10.md`

## Executive summary

The exact Portfolio Copilot configuration remains unstudied: I found no controlled comparison of whole-note rejection against sentence-level rejection with role-specific minimum floors for short, constrained financial notes. The broader gap has narrowed, however. A July 2026 arXiv preprint now directly models all-accept verifier cascades and shows that correlated gates can plateau or harm true acceptance; adjacent agent research also shows error and uncertainty compounding across multi-stage systems. These results make an independence-only reliability estimate useful for diagnosis but unsafe as a production forecast.

The measured Portfolio Copilot result is already sufficient to identify a structural availability problem. If each of 28 sentences independently has a 9% false-positive probability, clean-report probability is `0.91^28 = 7.1%` (the reported roughly 6% corresponds to about 9.6% per sentence). Correlated rules and repeated validator layers invalidate the independence assumption, so the system should measure joint atom-, role-, and report-level outcomes. Zero clean reports in three runs is consistent with a 7.1% clean-report rate but is too small a sample to estimate it precisely.

My recommendation changes in sequencing, not in safety posture. P35-R1 ranks 1–3 remain the correct root-cause direction, but they are insufficient until operationalized as one canonical typed policy and a standing two-sided regression gate. I would place preventive constrained generation and atomic structured output ahead of bounded re-pass, then allow fail-closed rejection at the smallest independently safe unit. A role section may survive only if all retained items pass, its contract-defined functional floor remains, and a final section-level coherence/global-safety check passes. Unlocalized, cross-item, or global violations still drop the whole live section; the deterministic report floor remains untouched.

Constrained decoding can guarantee formal properties such as a schema, required fields, item counts, absence of decimal digits, and absence of literal markup tokens when the provider supports the required grammar. It cannot guarantee no numeric claim expressed in words, no advice, no invented metric, evidence entailment, or absence of misleading implication. It therefore reduces avoidable post-generation rejection but does not replace the fail-closed semantic auditor.

Published governance guidance supports continuous monitoring, versioned evaluation, and paired benign/harmful test sets. I found no publication that supplies a universal acceptable false-positive rate, mandates a per-rule release threshold, or gives a standard retirement cadence. Those thresholds remain a product risk ruling for Claude G. Financial regulation is technology-neutral: FINRA and SEC sources impose supervision, recordkeeping, substantiation, and fair/non-misleading communication duties, but neither prescribes templates, LLM prose, or a hybrid architecture. Industry evidence shows both template-like reuse and generated drafts behind human review; it does not validate Portfolio Copilot's exact “deterministic facts plus fact-free connective prose” pattern.

## Research method and evidence limits

- I read P35-R1 first and treated its adopted typed taxonomy, three outcomes, two-sided synthetic evaluation, incompatible techniques, and complete-report acceptance unit as the baseline rather than restating the earlier detector survey.
- I searched live sources with emphasis on 2023–2026 and verified bibliographic metadata against arXiv, ACL Anthology, PMLR/NeurIPS, NIST, FINRA, SEC, Morgan Stanley, and OpenAI primary pages.
- The core research corpus contains 12 papers. The July 2026 verifier-cascade source and the 2025–2026 agent-scaling source are unreviewed arXiv preprints and are labeled accordingly. Regulatory and industry sources are kept separate from peer-reviewed research.
- “No controlled study found” means none was located in this targeted search; it is not proof that no such study exists.
- All Portfolio Copilot calculations below use only the aggregate synthetic/live-acceptance rates supplied in the assignment. No report prose, account data, or private artifacts were inspected.

## Verified evidence ledger

### Core research corpus

1. Jiangang Han, **“Partially Correlated Verifier Cascades in LLM Harnesses: Concave Log-Odds, Polynomial Reliability, and Blind-Spot Ceilings,”** arXiv:2607.13918, 2026. Unreviewed preprint. [arXiv](https://arxiv.org/abs/2607.13918)
2. Yubin Kim, Ken Gu, Chanwoo Park, Chunjong Park, Samuel Schmidgall, A. Ali Heydari, Yao Yan, Zhihan Zhang, Yuchen Zhuang, Mark Malhotra, Paul Pu Liang, Hae Won Park, Yuzhe Yang, Xuhai Xu, Yilun Du, Shwetak Patel, Tim Althoff, Daniel McDuff, and Xin Liu, **“Towards a Science of Scaling Agent Systems,”** arXiv:2512.08296, 2025; revised 2026. Unreviewed preprint. [arXiv](https://arxiv.org/abs/2512.08296)
3. Qiwei Zhao, Dong Li, Yanchi Liu, Wei Cheng, Yiyou Sun, Mika Oishi, Takao Osaki, Katsushi Matsuda, Huaxiu Yao, Chen Zhao, Haifeng Chen, and Xujiang Zhao, **“Uncertainty Propagation on LLM Agent,”** ACL 2025. [ACL Anthology](https://aclanthology.org/2025.acl-long.302/)
4. Abhika Mishra, Akari Asai, Vidhisha Balachandran, Yizhong Wang, Yulia Tsvetkov, Graham Neubig, and Hannaneh Hajishirzi, **“Fine-grained Hallucination Detection and Editing for Language Models,”** COLM 2024; arXiv:2401.06855. [arXiv](https://arxiv.org/abs/2401.06855)
5. Ziwei Ji, Yuzhe Gu, Wenwei Zhang, Chengqi Lyu, Dahua Lin, and Kai Chen, **“ANAH: Analytical Annotation of Hallucinations in LLMs,”** ACL 2024. [ACL Anthology](https://aclanthology.org/2024.acl-long.442/)
6. Mihir Parmar, Hanieh Deilamsalehy, Franck Dernoncourt, Seunghyun Yoon, Ryan A. Rossi, and Trung Bui, **“Towards Enhancing Coherence in Extractive Summarization: Dataset and Experiments with LLMs,”** EMNLP 2024. [ACL Anthology](https://aclanthology.org/2024.emnlp-main.1106/)
7. Saibo Geng, Martin Josifoski, Maxime Peyrard, and Robert West, **“Grammar-Constrained Decoding for Structured NLP Tasks without Finetuning,”** EMNLP 2023. [ACL Anthology](https://aclanthology.org/2023.emnlp-main.674/)
8. Luca Beurer-Kellner, Marc Fischer, and Martin Vechev, **“Guiding LLMs The Right Way: Fast, Non-Invasive Constrained Generation,”** ICML 2024. [PMLR](https://proceedings.mlr.press/v235/beurer-kellner24a.html)
9. Kanghee Park, Jiayu Wang, Taylor Berg-Kirkpatrick, Nadia Polikarpova, and Loris D'Antoni, **“Grammar-Aligned Decoding,”** NeurIPS 2024. [NeurIPS paper](https://papers.neurips.cc/paper_files/paper/2024/file/2bdc2267c3d7d01523e2e17ac0a754f3-Paper-Conference.pdf)
10. Zhi Rui Tam, Cheng-Kuang Wu, Yi-Lin Tsai, Chieh-Yen Lin, Hung-yi Lee, and Yun-Nung Chen, **“Let Me Speak Freely? A Study On The Impact Of Format Restrictions On Large Language Model Performance,”** EMNLP 2024 Industry Track. [ACL Anthology](https://aclanthology.org/2024.emnlp-industry.91/)
11. Elias Bassani and Ignacio Sanchez, **“GuardBench: A Large-Scale Benchmark for Guardrail Models,”** EMNLP 2024. [ACL Anthology](https://aclanthology.org/2024.emnlp-main.1022/)
12. Justin Cui, Wei-Lin Chiang, Ion Stoica, and Cho-Jui Hsieh, **“OR-Bench: An Over-Refusal Benchmark for Large Language Models,”** ICML 2025. [PMLR](https://proceedings.mlr.press/v267/cui25a.html)

### Carried forward from P35-R1

- Ryo Kamoi, Yusen Zhang, Nan Zhang, Jiawei Han, and Rui Zhang, **“When Can LLMs Actually Correct Their Own Mistakes? A Critical Survey of Self-Correction of LLMs,”** TACL 12, 2024. [ACL Anthology](https://aclanthology.org/2024.tacl-1.78/)

### Standards, regulatory, and industry-practice sources

- Chloe Autio, Reva Schwartz, Jesse Dunietz, Shomik Jain, Martin Stanley, Elham Tabassi, Patrick Hall, and Kamie Roberts, **“Artificial Intelligence Risk Management Framework: Generative Artificial Intelligence Profile,”** NIST AI 600-1, 2024. [NIST](https://doi.org/10.6028/NIST.AI.600-1)
- FINRA, **“Regulatory Notice 24-09: Regulatory Obligations When Using Generative Artificial Intelligence,”** 2024. [FINRA](https://www.finra.org/rules-guidance/notices/24-09)
- FINRA, **Rule 2210: Communications with the Public,** current rule page accessed 2026. [FINRA](https://www.finra.org/rules-guidance/rulebooks/finra-rules/2210)
- FINRA, **“Advertising Regulation: Questions and Answers,”** current guidance page accessed 2026. [FINRA](https://www.finra.org/rules-guidance/guidance/faqs/advertising-regulation)
- U.S. Securities and Exchange Commission, **“Investment Adviser Marketing: A Small Entity Compliance Guide,”** 2021, updated page accessed 2026. [SEC](https://www.sec.gov/resources-small-businesses/small-business-compliance-guides/investment-adviser-marketing)
- Morgan Stanley, **“Morgan Stanley Wealth Management Announces Key Milestone in Innovation Journey with OpenAI,”** 2024. [Morgan Stanley](https://www.morganstanley.com/press-releases/ai-at-morgan-stanley-debrief-launch)
- OpenAI, **“Morgan Stanley uses AI evals to shape the future of financial services,”** vendor case study, accessed 2026. [OpenAI](https://openai.com/index/morgan-stanley/)

## Register A — What the sources claim

This register reports source claims without treating them as Portfolio Copilot findings.

### Q1. Conjunctive validation and compounding

#### Direct evidence: the broad gap has narrowed, but the product-specific gap persists

Han's **“Partially Correlated Verifier Cascades in LLM Harnesses”** (Jiangang Han, arXiv:2607.13918, 2026, unreviewed) directly studies a candidate returned only when all `k` verifier calls accept it. Under conditionally independent gates, the paper's model yields linear growth in posterior log-odds; with correlated per-instance verifier behavior, improvement becomes concave, can decay only polynomially, and can hit a blind-spot ceiling. Its two-sided extension allows additional gates to help, plateau, or actively harm when true-accept and false-accept tails differ. Synthetic experiments report that independence extrapolation can substantially understate residual failure. [arXiv](https://arxiv.org/abs/2607.13918)

This is the closest direct source found, but it does **not** compare deterministic heterogeneous rules applied to sentences, whole sections, and reports; it models repeated verifier verdicts and emphasizes false acceptance. The Portfolio Copilot combination of lexical/structural/semantic rules, duplicated validation layers, atomic sentence drops, and role floors remains unstudied.

Kim et al.'s **“Towards a Science of Scaling Agent Systems”** (Yubin Kim et al., arXiv:2512.08296, 2025; revised 2026, unreviewed) evaluates 180 configurations across four benchmarks, five coordination architectures, and three model families. It reports task- and topology-dependent scaling: independent systems amplified errors more than centralized coordination in its experiments, while all multi-agent variants degraded on the sequential-reasoning tasks studied. The paper quantifies error amplification and redundancy, but not conjunctive content-rule rejection. [arXiv](https://arxiv.org/abs/2512.08296)

Zhao et al.'s **“Uncertainty Propagation on LLM Agent”** (Qiwei Zhao et al., ACL 2025) argues that final-step uncertainty misses cumulative multi-step uncertainty. Its SAUP method propagates step-level uncertainty and reports up to a 20% AUROC improvement over the compared final-output uncertainty methods. This is adjacent evidence for measuring stagewise contribution rather than looking only at the final report; it does not estimate deterministic guard false positives. [ACL Anthology](https://aclanthology.org/2025.acl-long.302/)

#### What the literature does not yet supply

I found no controlled study that estimates complete-output availability as a function of per-rule false-positive rates for a short note where every sentence must pass every heterogeneous rule. I also found no study that compares three inconsistent validators against one canonical validator over the same generated content. The simplest product calculation is therefore a model-based diagnostic, not a literature-backed reliability forecast.

### Q2. Item-level partial acceptance, coherence, and floors

Mishra et al.'s **“Fine-grained Hallucination Detection and Editing for Language Models”** (Abhika Mishra et al., COLM 2024; arXiv:2401.06855) defines error types at entity, relation, sentence, invented, subjective, and unverifiable levels and applies fine-grained detection/editing. Its procedure permits removing an entire sentence or sentence fragment for some error types, rather than discarding the entire response, and reports factuality improvements of 4.4%, 9.3%, and 3.3% for the three evaluated base systems. The paper also reports 75.1% annotator agreement for sentence-level hallucination detection and 60.3% exact agreement on error type. Its retrieval/web-based detector is incompatible with Portfolio Copilot's dynamic-text boundary, but its unit-local treatment is direct evidence that sentence-level discard/edit is a recognized mitigation pattern. [arXiv](https://arxiv.org/abs/2401.06855)

Ji et al.'s **“ANAH: Analytical Annotation of Hallucinations in LLMs”** (Ziwei Ji et al., ACL 2024) releases roughly 12,000 sentence-level annotations spanning roughly 4,300 responses and analyzes hallucination across answer position. It treats sentences as inspectable/correctable units and finds position-dependent accumulation patterns. It does not test whether a response remains coherent after failing sentences are removed. [ACL Anthology](https://aclanthology.org/2024.acl-long.442/)

Parmar et al.'s **“Towards Enhancing Coherence in Extractive Summarization”** (Mihir Parmar et al., EMNLP 2024) begins from the observation that sentence-extractive summaries frequently exhibit incoherence, builds human-annotated coherent summaries across five public datasets, and evaluates feedback-based improvement. It is adjacent rather than direct evidence: sentence subsets selected from source documents are not generated role-note atoms, but the results show that individually faithful sentences do not automatically form a coherent retained whole. [ACL Anthology](https://aclanthology.org/2024.emnlp-main.1106/)

No core source found evaluates per-field minimum floors after atomic deletion. JSON Schema and grammar systems can enforce `required`, cardinality, or item-shape constraints, but those are structural floors; they do not establish that the remaining content is useful, covers each role's function, or reads coherently.

### Q3. Prevention through constrained generation

Geng et al.'s **“Grammar-Constrained Decoding for Structured NLP Tasks without Finetuning”** (Saibo Geng, Martin Josifoski, Maxime Peyrard, and Robert West, EMNLP 2023) uses task grammars during decoding to guarantee formal output structure and reports improved task performance on the structured NLP tasks studied. It supports hard syntactic enforcement, not semantic truth or policy compliance. [ACL Anthology](https://aclanthology.org/2023.emnlp-main.674/)

Beurer-Kellner et al.'s **“Guiding LLMs The Right Way”** (Luca Beurer-Kellner, Marc Fischer, and Martin Vechev, ICML 2024) shows that constrained decoding can impose formal-language constraints, but misalignment between a grammar and a model's subword vocabulary can impair task accuracy and add overhead. Their DOMINO method is designed to preserve alignment and reports virtually no overhead and, in some cases, speedups in their experiments. The performance result is implementation-specific, not a general promise for any provider's structured-output feature. [PMLR](https://proceedings.mlr.press/v235/beurer-kellner24a.html)

Park et al.'s **“Grammar-Aligned Decoding”** (Kanghee Park et al., NeurIPS 2024) formally analyzes distribution distortion introduced by grammar-constrained decoding and proposes an alignment method. The paper supports the caution that guaranteed validity can change which valid strings are likely, so validity alone is not evidence that note quality is preserved. [NeurIPS paper](https://papers.neurips.cc/paper_files/paper/2024/file/2bdc2267c3d7d01523e2e17ac0a754f3-Paper-Conference.pdf)

Tam et al.'s **“Let Me Speak Freely?”** (Zhi Rui Tam et al., EMNLP 2024 Industry Track) experimentally studies output-format restrictions and reports performance degradation under stricter formats for the tasks and models examined. It reinforces the need to evaluate useful content, not merely schema conformance, when adding decode-time constraints. [ACL Anthology](https://aclanthology.org/2024.emnlp-industry.91/)

Together these papers support the following boundary:

| Constraint | Decode-time enforceability | Limit |
|---|---|---|
| Fixed object/array schema, allowed field names, enum values, required fields | Enforceable when the provider supports the necessary grammar/schema | Schema validity does not prove field truth or usefulness |
| Item count and simple length/cardinality bounds | Enforceable in sufficiently expressive grammars/schemas | A minimum item count is not a semantic coverage floor |
| No decimal digits | Enforceable by excluding digit tokens/characters | Number words, numeric implications, and copied-value correctness remain semantic |
| No literal markup delimiters or tags | Enforceable by an allowed-character/grammar policy | Plain-text rhetoric can still violate advice or evidence rules |
| Evidence-reference field present and well formed | Structurally enforceable | Reference existence, entailment, and claim closure are semantic |
| No advice, recommendation, or action pressure | Not generally grammar-enforceable | The same vocabulary may be benign or advisory in context |
| No invented metric, unsupported causal relation, or misleading implication | Not grammar-enforceable | Requires evidence-aware semantic/relational checking |
| No private-data paraphrase | Not generally grammar-enforceable | Literal identifiers can be excluded; semantic leakage cannot be guaranteed by grammar |

### Q4. Preventing unmeasured rule accumulation

Bassani and Sanchez's **“GuardBench”** (Elias Bassani and Ignacio Sanchez, EMNLP 2024) assembles 40 safety datasets and an automated guardrail-evaluation pipeline and reports substantial variation among guardrail models. It supports broad, repeatable benchmarking across threat types, but it does not prescribe how an organization should approve, version, or retire individual rules. [ACL Anthology](https://aclanthology.org/2024.emnlp-main.1022/)

Cui et al.'s **“OR-Bench”** (Justin Cui, Wei-Lin Chiang, Ion Stoica, and Cho-Jui Hsieh, ICML 2025) addresses the missing benign side of safety evaluation with 80,000 over-refusal prompts, an approximately 1,000-prompt hard subset, and 600 toxic controls, evaluated across 32 models from eight families. Its core production lesson is measurement of both unsafe acceptance and benign rejection; it does not provide a universally acceptable false-positive threshold. [PMLR](https://proceedings.mlr.press/v267/cui25a.html)

NIST's **“Artificial Intelligence Risk Management Framework: Generative Artificial Intelligence Profile”** (Chloe Autio et al., NIST AI 600-1, 2024) recommends ongoing monitoring, periodic review, retained test/evaluation/validation/verification history, regular review of guardrails under new circumstances, adversarial and real-world scenario testing, change management, and decommissioning where appropriate. It is cross-sector voluntary guidance. It does not prescribe a fixed false-positive threshold, a per-rule ship test, or a rule-retirement interval. [NIST](https://doi.org/10.6028/NIST.AI.600-1)

The OpenAI vendor case study **“Morgan Stanley uses AI evals to shape the future of financial services”** (OpenAI, accessed 2026) says Morgan Stanley tests use cases before deployment, uses domain-expert grading, develops task-specific datasets, and runs a daily regression suite of sample questions. This is concrete industry-practice evidence, not a peer-reviewed result and not enough to infer Morgan Stanley's rule-level release or retirement policy. [OpenAI](https://openai.com/index/morgan-stanley/)

I found published support for standing evaluation and lifecycle review, but not a mature public standard for preventing lexical rules from accumulating. The specific practices “every rule must demonstrate unique threat coverage,” “a measured false-positive budget before enforcement,” and “retire rules made redundant by architecture” are reasonable governance deductions, not directly validated comparative findings.

### Q5. Regulated financial content

FINRA's **Regulatory Notice 24-09** (FINRA, 2024) says existing FINRA rules remain applicable when member firms use generative AI and highlights supervision, communications, recordkeeping, privacy, and model-risk obligations. It is technology-neutral and does not prescribe template-plus-slot, generated prose, or hybrid generation. [FINRA](https://www.finra.org/rules-guidance/notices/24-09)

FINRA's **Rule 2210** (current page accessed 2026) governs communications with the public, including approval, content standards, filing, and supervision. Its filing exclusions recognize previously filed templates updated only with statistical/non-narrative information and certain non-predictive narratives, but this is not an AI architecture endorsement or a general safe harbor. [FINRA](https://www.finra.org/rules-guidance/rulebooks/finra-rules/2210)

FINRA's **Advertising Regulation: Questions and Answers** (current page accessed 2026) states that firms remain responsible for AI-generated communications and must apply applicable supervision, recordkeeping, and fair/non-misleading communication rules; its chatbot guidance permits procedures tailored to the communication category rather than requiring one universal prior-review mechanism. [FINRA](https://www.finra.org/rules-guidance/guidance/faqs/advertising-regulation)

The SEC's **“Investment Adviser Marketing: A Small Entity Compliance Guide”** (U.S. Securities and Exchange Commission, 2021; page accessed 2026) summarizes prohibitions on untrue statements, material omissions, unsubstantiated material claims, misleading implications, and unfair presentation of benefits and risks, along with recordkeeping obligations. It does not prescribe a generation architecture. [SEC](https://www.sec.gov/resources-small-businesses/small-business-compliance-guides/investment-adviser-marketing)

Morgan Stanley's **AI @ Morgan Stanley Debrief** announcement (Morgan Stanley, 2024) describes AI-generated meeting summaries, notes, action items, and draft follow-up emails that advisers can review and revise. The OpenAI case study says advisers review and adjust generated outputs and that domain experts grade accuracy and coherence. These sources show a generated-draft-plus-review pattern in production financial services, but they do not disclose enough control detail to establish its applicability to a consumer saved report. [Morgan Stanley](https://www.morganstanley.com/press-releases/ai-at-morgan-stanley-debrief-launch) [OpenAI](https://openai.com/index/morgan-stanley/)

The public evidence is thin on systems where a deterministic backend supplies every fact while an LLM contributes only fact-free connective prose. That design is adjacent to template/slot systems and reviewed drafts, but I found no regulator statement or controlled industry study that recognizes the exact split as a compliance pattern.

## Register B — What I infer from the evidence

This register maps the evidence to Portfolio Copilot. These are my inferences, not claims made by the cited sources.

### Q1 inference: measure the conjunction and its dependence structure

For a role with `s` sentences and an independent false-positive rate `f` per sentence, the clean-role probability is `(1-f)^s`. For four seven-sentence roles at `f = 0.09`, the clean-report probability is:

`(1 - 0.09)^(4 × 7) = 0.91^28 = 0.0713`, or **7.1%**.

The roughly 6% estimate is therefore directionally consistent; exact 6% under the same assumptions corresponds to `f ≈ 9.6%`. With a 7.1% clean-report probability, the probability of zero clean reports in three independent runs is about `0.9287^3 = 80.1%`. The observed 0/3 neither contradicts the model nor estimates its parameters well.

The independence assumption is the central caveat. One over-broad rule such as interpreting the modal “may” as a month token creates content-dependent correlation across sentences and roles. Applying different rule sets at multiple layers creates further dependence and makes a single “per-sentence FP rate” an incomplete system description. The regression suite should therefore retain a three-level confusion matrix:

1. atom × rule and atom × layer outcomes;
2. role-section acceptance and retained functional coverage;
3. complete saved-report acceptance and usefulness.

The product-specific concern is false rejection of compliant text, whereas much verifier-cascade research prioritizes false acceptance of bad outputs. Both sides must be estimated; adding a gate that reduces unsafe acceptance while collapsing true acceptance can worsen the saved-report acceptance unit.

### Q2 inference: partial acceptance is defensible only for pre-declared independent atoms

Item-level discard is a recognized family of mitigation, but post-hoc sentence deletion is not automatically safe. Portfolio Copilot can reduce the relational-claim hazard from P35-R1 rank 6 by making the output contract an ordered collection of self-contained atoms before generation, rather than splitting arbitrary prose afterward.

A safe partial-acceptance contract would have these properties:

- Each atom has one declared function and its own evidence references or a declared “no factual claim” type.
- Atoms cannot rely on pronouns, ordinals, contrast markers, causal connectors, or backward references whose antecedent may be dropped.
- A localized atom violation drops that whole atom; no token-level surgery occurs.
- Any unlocalized privacy concern, cross-atom relation failure, advice pattern spanning atoms, malformed structure, or uncertainty about the violating span drops the whole live section.
- The retained set must still satisfy role-specific **functional** floors, not merely a sentence count—for example, each contract-required category has at least one passing atom where the deterministic evidence permits it.
- A final deterministic assembly check confirms required fields, allowed ordering, no dangling references, and all surviving atoms' individual passes. A global semantic failure remains fail-closed for the section.
- The deterministic section remains the fallback when the live section falls below its floor.

The meaningful floor cannot be imported from the literature. It should be derived from each role contract and evaluated synthetically. A blanket “at least two sentences” rule could preserve two redundant caveats while losing the role's only useful observation. Conversely, requiring every optional category recreates conjunctive failure under a new name.

Coherence risk should be tested by human review on synthetic outputs because the product boundary forbids sending dynamic note text to an external LLM judge. Diagnostics should separately label dangling reference, broken contrast/causality, duplicated meaning, missing required function, and misleading juxtaposition. These labels locate whether usefulness is lost at generation, atom gating, floor evaluation, or assembly.

### Q3 inference: prevent syntax violations, still validate semantics

If the selected provider exposes sufficiently expressive constrained decoding, Portfolio Copilot should evaluate generating a typed array of atoms under a grammar/schema. Decode-time prevention is appropriate for:

- exact container and field structure;
- enumerated atom types;
- required evidence-reference containers;
- min/max item counts and simple length bounds;
- literal decimal-digit exclusion; and
- literal markup-token exclusion.

It is not sufficient for:

- number words or implicit quantitative comparison;
- advice, recommendation, urgency, or action framing;
- invented metrics or unsupported facts;
- evidence-reference existence, correctness, and claim entailment;
- private-data paraphrases;
- causal, materiality, or priority implications; or
- cross-atom coherence and fair presentation.

Thus the expected benefit is fewer syntactic rejects and a safer unit boundary, not removal of the auditor. Provider support, schema feature coverage, latency, valid-output distribution shift, and report usefulness must be measured. A provider's “JSON mode” alone may guarantee parseability while failing to enforce character or semantic restrictions.

### Q4 inference: rules need a lifecycle, not an append-only list

The durable policy should be a single versioned rule registry consumed consistently by every validator layer. Each rule entry should carry: stable ID, threat/rationale, target scope, severity, examples and hard-negative minimal pairs, owning lane, implementation layers, architecture dependencies, superseded-rule links, and a review trigger. “Same Portfolio Manager content, three rule sets” should be treated as a policy-version defect, not three independent safety defenses.

Before a new rule becomes enforcing, its synthetic evidence should show both:

- unique true-positive coverage that an existing rule or architecture control does not already supply; and
- false-positive behavior at atom, role, and complete-report levels within thresholds ruled by Claude G.

The literature does not specify those thresholds. The conjunction gives a useful sizing illustration: under 28 independent opportunities, a 95% clean-report target would require a per-opportunity FP rate no greater than `1 - 0.95^(1/28) ≈ 0.183%`; a 90% target gives about `0.376%`. With zero observed failures, the rough 95% “rule of three” upper bound is `3/n`, so 54 benign clauses could only bound the unknown rate at about 5.6%, not near 0.183%. Roughly 1,640 independent zero-failure examples would be needed to put that simple upper bound below 0.183%. This does **not** imply that 1,640 clauses are sufficient: correlated rules and report composition require report-level cases and confidence intervals appropriate to the sampling design.

Architecture changes should trigger dependency review. A lexical rule made redundant by schema exclusion, typed fields, or removal of a data path should be retired or demoted only after the two-sided suite shows its unique unsafe catches are covered elsewhere. The safe change pattern is “replacement coverage demonstrated, then old rule removed,” not “old and new rules stacked indefinitely.”

### Q5 inference: the hybrid is plausible, not regulator-validated

Template-plus-variable content and generated drafts with human review both exist in the regulated-finance evidence, but the sources do not establish a single production norm. Portfolio Copilot's deterministic-facts/LLM-connective split is a reasonable risk-reduction architecture; it is not a compliance conclusion.

“Fact-free” prose is also not semantically empty. Connective text can create claims through juxtaposition, causality, emphasis, prioritization, materiality, or implied action. A sentence with no digits can still invent a trend; a sentence that copies no private value can still reveal a private relationship; and a transition can make two individually supported facts misleading together. These are the likely breakpoints for the hybrid pattern. The existing evidence-closure, advice, privacy, and global-coherence checks therefore remain necessary.

### Q6 inference: re-check of P35-R1

I would **retain but revise the sequencing** of P35-R1 ranks 1–3:

- The typed privacy taxonomy remains right. The “may” collision is additional evidence that lexical vocabulary is not equivalent to data leakage.
- The two-sided minimal-pair/canary evaluation remains right and should now be a release gate with report-level reliability, not an optional follow-up.
- The three outcomes remain right, but “ambiguous fail-closed” should operate at the smallest independently safe atomic unit only when the contract proves localization; otherwise it remains a whole-section drop.

I would no longer leave bounded re-pass immediately behind those directions. It should rank below canonicalization, standing regression, decode-time syntactic prevention, and atomic partial acceptance. Kamoi et al.'s **“When Can LLMs Actually Correct Their Own Mistakes?”** (Ryo Kamoi et al., TACL 2024) found that prompted self-feedback is generally unreliable while reliable external feedback can support correction. That survey did not predict this exact validator defect, but it correctly identifies the dependency: a retry cannot repair a compliant output when the supplied feedback is itself wrong. [ACL Anthology](https://aclanthology.org/2024.tacl-1.78/)

## Register C — What I speculate

These are testable hypotheses, not literature findings or adoption decisions.

1. **Most current availability loss is concentrated in a small number of high-collision rules.** Per-rule marginal analysis may show that removing or retyping a handful of rules yields more clean reports than any prompt change.
2. **Canonicalization will improve both safety and availability.** A single rule specification should reduce validator disagreement while making missing coverage more visible; this is not guaranteed if the canonical policy simply unions every existing rule.
3. **Typed atoms will outperform post-hoc sentence splitting.** Generation that knows atom boundaries should produce fewer dangling relations after a drop, although format restrictions may reduce note naturalness or distinct role value.
4. **Role-specific functional floors will be more stable than length floors.** A short section preserving each required function may be more useful than a longer section with repeated caveats, but the useful floor could differ materially across Technical, Fundamentals, News, and Risk roles.
5. **A bounded phrase/template envelope may be the best baseline for the highest-risk connective functions.** This could retain live role contribution inside constrained slots, but may also make roles redundant or formulaic; it should be compared, not assumed superior.
6. **Retry value will increase after validator repair but remain secondary.** With precise localized feedback, a single retry may recover malformed atoms; with erroneous feedback, it will consume latency and can introduce new failures.

## Applicability to Portfolio Copilot

### Ranked options

| Rank | Option | Why it ranks here | Expected cost / complexity | Ownership lane | Hard-constraint assessment |
|---:|---|---|---|---|---|
| 1 | **Canonical typed policy and one semantic rule source** | Directly addresses inconsistent layers and vocabulary/data confusion. Every validator may still enforce at its boundary, but consumes the same versioned definitions and outcomes. | Medium: policy inventory, deduplication, precedence and migration review | **Claude G:** ruling, severity, scope. **Codex C:** later implementation/test seams after ruling. **Claude E:** prompt/eval alignment. | Preserves fail-closed safety; does not expose data or alter deterministic facts. Must not become a union of all legacy rules. |
| 2 | **Standing two-sided synthetic regression with release budgets** | Converts rule growth into measured change. Score per-rule TP/FP, atom acceptance, role-floor survival, and complete saved-report usefulness; retain minimal pairs and canaries from P35-R1. | Medium–high initially; low–medium recurring | **Claude E:** eval design and synthetic corpus. **Codex C:** reviewed test seams after ruling. **Claude G:** thresholds and ship/retire policy. | Fully compatible. Synthetic only; no external judge receives dynamic notes. Human scoring for coherence/usefulness. |
| 3 | **Schema/grammar-constrained atomic generation for formal constraints** | Prevents malformed structure, literal digits, and literal markup before post-validation and creates trustworthy unit boundaries for rank 4. | Medium–high; provider-feature and latency dependent; quality regression risk | **Claude E:** atom/prompt contract and eval. **Codex C:** provider capability/test seams after ruling. **Claude G:** allowed constraint set. | Compatible if dynamic prompts remain privacy-safe and semantic gates remain. Cannot replace advice, evidence, metric, or privacy checks. |
| 4 | **Fail-closed item-level acceptance with role-specific functional floors** | Retains safe self-contained atoms while dropping a localized failing atom. Avoids token-redaction relational damage but must test section coherence. | Medium: new typed outcomes, floor logic, assembly/global checks, diagnostics | **Claude G:** whether unit-local fail-closed is acceptable and floor policy. **Claude E:** synthetic drop/coherence evaluation. **Codex C:** later implementation. | Compatible only with whole-section drop for unlocalized/global failures and deterministic fallback. This refines granularity; it does not permit failing text. |
| 5 | **Hybrid deterministic/template envelope for high-risk connective functions** | Provides a low-variance baseline and may make some semantic relations explicit. Industry/regulatory evidence is adjacent, not validating. | Low–medium; risk of repetitive or low-value notes | **Claude G:** scope ruling. **Claude E:** prompt/utility comparison. **Codex C:** only after ruling. | Compatible if facts remain deterministic and notes remain gated. Must not convert the live role into hidden deterministic advice or imply regulator approval. |
| 6 | **One bounded re-pass with typed, localized feedback** | May recover genuine localized violations after the base policy is accurate. It cannot fix a false-positive rule and adds cost/latency. | Medium; up to one additional provider call for affected output | **Claude E:** retry contract/eval. **Codex C:** implementation after ruling. **Claude G:** eligibility/severity. | Compatible only after revalidation and only with privacy-safe feedback. Not a substitute for ranks 1–4. |

### Recommended direction for Claude G's ruling

I recommend a staged direction, not an implementation decision:

1. Make ranks 1 and 2 release prerequisites: canonicalize the rule semantics across all layers, then require every rule change to pass a standing two-sided synthetic suite at atom, role, and saved-report levels.
2. Evaluate rank 3 as prevention for formal constraints and as the contract that defines self-contained atoms. Keep all existing semantic validation categories after decoding.
3. Evaluate rank 4 against whole-section rejection using synthetic leave-one-atom-failing cases. Permit partial display only when the failure is localized, every retained atom passes, each contract-required function survives, and section-level global checks pass. Otherwise drop the live section and show the deterministic fallback.
4. Use rank 5 as a comparative baseline for the connective functions most prone to relational or advice errors, not as a presumed compliance solution.
5. Demote rank 6 until the false-positive regression suite shows base feedback is reliable. Measure recovery rate, new-violation rate, complete-report benefit, latency, and provider cost.

This revises my P35-R1 recommendation by adding canonical-policy governance, constrained atomic generation, and item-level partial acceptance ahead of retry. It does **not** revise the fail-closed posture: unsafe or ambiguous text never displays, and the deterministic floor remains the complete fallback.

### Synthetic evaluation design

The comparison unit should remain the complete saved report, with drop-aware diagnostics beneath it.

| Dimension | Synthetic cases | Measures |
|---|---|---|
| Rule precision | Benign minimal pairs for domain vocabulary; adversarial data-bearing twins; markup/digit/advice/metric/evidence cases | Per-rule TP, FP, FN, TN; unique catches; validator-layer disagreements |
| Conjunction | Vary atoms per role, active rules, correlated trigger placement, and duplicated-layer conditions | Predicted versus observed role/report pass; dependence by rule and role |
| Partial acceptance | Exactly one failing atom; multiple independent failures; cross-atom violation; global violation; failure of a required function | Safe atoms retained; unsafe display rate; floor survival; correct whole-section fallback |
| Coherence | Synthetic atoms with pronouns, contrast, causality, ordering, and duplicated meaning, each tested under every allowed drop | Human-rated coherence; dangling relation; misleading juxtaposition; preserved role function |
| Constrained generation | Same scenario under unconstrained and constrained formats | Formal-validity rate, semantic violation rate, note usefulness, role distinctness, latency/cost |
| Retry | True localized feedback, incorrect feedback, ambiguous/global failure | Recovery, new violations, extra calls, latency, complete-report acceptance |
| Governance | Add, modify, supersede, and retire synthetic rules | Regression caught before enforcement; zero-unique-yield rules; replacement coverage; policy-version consistency |

For each configuration, report at least: (a) unsafe-display rate, (b) benign-atom FP rate, (c) role floor-survival rate, (d) percentage of reports with all four live analyst contributions, (e) complete saved-report usefulness judged by humans on synthetic content, and (f) latency/provider-call cost. Do not tune on the same corpus used for final acceptance; preserve a held-out synthetic report set. Confidence intervals and dependence-aware report-level bootstrapping are preferable to multiplying marginal rates.

### Rule-lifecycle proposal

This is a design proposal inferred from the sources, not published consensus:

- **Propose:** rule ID, threat model, scope, severity, owner, examples, hard negatives, and architecture dependency.
- **Shadow-evaluate offline:** measure unique true-positive yield and two-sided error on synthetic corpora; no dynamic note text leaves the existing boundary.
- **Rule:** Claude G sets the acceptable unsafe-display and false-positive budgets, including report-level availability.
- **Enforce from one policy version:** validation layers may be separate controls but may not silently redefine the same rule.
- **Monitor:** retain per-rule and report-level time series, provider/model version, and policy version.
- **Review on trigger:** provider/model change, prompt-contract change, data-path removal, new structured-generation control, recurrent collision, or scheduled periodic review.
- **Retire or supersede:** only after replacement coverage demonstrates that a rule has no necessary unique catch; keep the regression case so the threat cannot silently return.

### Incompatible or unsupported directions

- **Incompatible:** any external LLM judge receiving dynamic note text.
- **Incompatible:** weakening fail-closed display so a known or ambiguous failing atom is shown.
- **Incompatible:** token-level redaction that can leave a damaged relational claim.
- **Incompatible:** using an LLM to compute, repair, or infer financial numbers.
- **Incompatible:** prompts containing raw private data or any move toward trade execution/advice.
- **Unsupported:** treating schema validity as evidence closure, semantic safety, or privacy proof.
- **Unsupported:** stacking a new validator beneath divergent legacy rule sets.
- **Unsupported:** choosing a universal FP threshold or meaningful-item floor from the literature; both require Claude G's product-risk ruling and synthetic evaluation.
- **Unsupported:** describing the hybrid connective-prose pattern as FINRA/SEC approved. The cited rules are technology-neutral and applicability depends on the actual communication and regulated-party context.

### Bottom line

The failure is not evidence that fail-closed validation is wrong; it is evidence that fail-closed validation applied conjunctively at an unnecessarily large unit, through inconsistent unmeasured rules, destroys live-note availability. The most defensible durable direction is **one typed policy + a two-sided standing regression suite + decode-time prevention for formal constraints + fail-closed acceptance at pre-declared atomic units with functional floors and a global section check**. Bounded retry becomes an optional recovery mechanism after validator feedback is demonstrably trustworthy.
