"""Tool-mediated Agent Team runner (relocated from tool_mediated_report, P34A-T11E).

Catalog + deterministic planner + backend tool execution + role findings +
live-prose overlay + PM synthesis + summary/freeze assembly. Delegates the
Evidence Auditor to ``auditing.evidence_auditor`` and shares dataclasses via
``orchestration.models``. No behavior change from the pre-split module.
"""

from __future__ import annotations

import logging
from collections import Counter

from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
import json
import re
from time import monotonic
from typing import Callable, Literal

from pydantic import ValidationError

from app.schemas.reports import (
    SavedAgentTeamRoleSummaryRead,
    SavedAgentTeamSummaryRead,
    SavedEvidencePackageRead,
    SavedN4RoleEvidenceBasisRead,
    SavedP36LiveRunMeasurementRead,
    SavedToolMediatedRunArtifactRead,
    SavedToolMediatedToolResultRead,
    p36_pm_gate_failure_code,
    validate_p36_measurement_attempt_joins,
    validate_saved_tool_freeze_payload,
)
from app.services.agent_team.dormant_rights import (
    P36_DORMANT_RIGHTS_POLICY,
    p36_dormant_rights_result,
)
from app.services.agent_team.n4_basis import (
    P36_N4_ANALYST_ROLES,
    P36N4OfferedRegistryEntry,
    P36N4RoleEvidenceBasisBuild,
    build_n4_role_evidence_basis,
)
from app.services.agent_team.orchestration.live_run_measurement import (
    P36LiveRunMeasurementRecorder,
    P36LiveRunMeasurementStore,
    P36ReferenceCounts,
    p36_build_live_run_measurement,
    p36_measurement_provider_status_code,
    p36_reference_counts,
)
from app.services.agent_team.llm_clients.contracts import (
    AGENT_TEAM_ROLES,
    AgentTeamRole,
    LLMProvider,
    LLMProviderMessage,
    LLMProviderRequest,
    LLMProviderResponse,
    find_forbidden_string_values,
    find_prohibited_llm_phrases,
    find_secret_like_values,
    register_static_system_prompts,
)
from app.services.agent_team.safety.output_safety import validate_llm_provider_output
from app.services.agent_team.llm_clients.factory import LLMProviderResolution
from app.services.agent_team.safety.report_output_safety import (
    INVENTED_LEVEL_PATTERNS,
    REPORT_PROHIBITED_PHRASES,
    ROLE_ALLOWED_EVIDENCE_KEYS,
    SOURCE_LEAK_PATTERNS,
    validate_agent_team_report_output,
)
from app.services.agent_team.agents.roles import PUBLIC_ANALYST_ROLES, role_definition
from app.services.agent_team.tools import (
    TOOL_FORBIDDEN_KEYS,
    TOOL_GENERATED_METRIC_PATTERNS,
    P36_CALC_TOOL_NAMES,
    TOOL_PROHIBITED_PHRASES,
    P36_CALC_TOOL_CONTRACT_VERSION,
    P36_CALC_TOOL_CONTRACT_VERSION_V2,
    P36_CALC_TOOL_CONTRACT_VERSIONS,
    P36_CALC_EVENT_SLOT_SUFFIX_RE,
    SEC_RAW_PATH_OR_FILE_RE,
)
from app.services.agent_team.tools import (
    ToolRegistryEntry,
    ToolRequest,
    ToolResult,
    blocked_tool_result,
    default_tool_registry,
    execute_tool_request,
    validate_tool_payload,
)
from app.services.market_data.eod_history import (
    MarketContextExecutionContext,
    default_market_context_execution_context,
)
from app.services.privacy import find_forbidden_keys
from app.observability import (
    log_deterministic_figures_outcome,
    log_pipeline_stage,
    log_reference_yield,
    log_malformed_fact_reference,
    log_role_outcome,
    log_role_skipped,
)
from app.services.reports.agent_team_report import _deterministic_draft_summary, _validate_or_fallback
from app.services.reports.display_labels import (
    FACT_DISPLAY_LABELS,
    display_label_for_code,
    display_label_for_section,
    display_labels_for_codes,
    find_internal_display_tokens,
    replace_internal_display_tokens,
    render_display_list,
)
from app.services.reports.public_evidence import build_public_role_evidence_projection



from app.services.agent_team.orchestration.models import *  # noqa: F401,F403
from app.services.agent_team.auditing.evidence_auditor import audit_findings
from app.services.agent_team.orchestration.deterministic_figures import (
    p36_contributing_calculation_results,
    p36_deterministic_figures_markdown,
    p36_deterministic_figures_empty_reason,
)
from app.services.agent_team.orchestration.calculation_prefix import (
    build_p36_calculation_prefix,
    p36_canonical_invocation_args,
    p36_calculation_prefix_index,
    p36_prefix_result_for,
)
from app.services.agent_team.auditing.live_report_gates import (
    freshness_category_from_label,
    p36_offerable_fact_rows,
    prompt_fact_labels_for_tool_result,
)
from app.services.agent_team.auditing.v3_value_gates import (
    P36_ARTIFACT_SCHEMA_VERSION,
    P36_PM_PROMPT_VERSION,
    P36_PUBLIC_WORD_BOUNDS,
    P36_ROLE_PROMPT_VERSION,
    P36_RISK_HEADINGS,
    P36_RISK_TABLE_HEADER,
    p36_public_content_headings,
    pm_calculation_matches_surfaced_values,
    validate_p36_public_analysis_section,
    validate_p36_risk_analysis_section,
    validate_p36_pm_synthesis,
)
from app.services.agent_team.auditing.analyst_note import (
    ANALYST_NOTE_NO_FACTS_FLAG,
    ANALYST_NOTE_STRUCTURE_FLAG,
    AnalystAtom,
    AnalystNote,
    N4_ROLE_FUNCTIONS,
    N4_REQUIRED_ROLE_FUNCTIONS,
    build_analyst_note_diagnostic,
    check_n4_redundancy_floor,
    extract_one_object,
    parse_analyst_note,
    parse_analyst_note_diagnostic,
    validate_analyst_note,
    validate_analyst_note_diagnostic,
    validate_n4_atoms,
)
from app.services.agent_team.orchestration.p36_risk_prompt import P36_RISK_SYSTEM_PROMPT
from app.services.agent_team.orchestration.p36_public_prompts import P36_PUBLIC_SYSTEM_PROMPTS
from app.services.agent_team.orchestration.p36_pm_prompt import P36_PM_SYSTEM_PROMPT
from app.services.agent_team.orchestration.fundamentals_period_composition import (
    compose_fundamentals_period_floor,
)

_K3_RECOVERY_INSTRUCTIONS: dict[str, str] = {
    "note_unparseable": "Return only one strict JSON object with the three required keys and no other text.",
    "note_field_empty": "Each of the three keys must hold at least one entry. Return the complete object again.",
    "note_clause_punctuation": "Write each observation and why-it-matters entry as a clause with no period, question mark, or exclamation mark inside it.",
    "note_verify_form": "Write each verification entry as one single sentence.",
    "no_facts_number": "Write no digits and no spelled quantities. The system supplies every figure.",
    "no_facts_date": "Write no dates and no month, quarter, or fiscal-period names. The system supplies them.",
    "no_facts_identity": "Do not name a company, symbol, exchange, agency, or data source. Refer to the reviewed symbol, the company, or the portfolio.",
    "no_facts_internal_token": "Remove any link, path, code, or system field name.",
    "no_facts_markup": "Write plain sentences with no markdown, list, or table syntax.",
    "no_facts_vocabulary": "Rewrite without evaluative, forecasting, or recommending words.",
    "advice_boundary": "Rewrite without evaluative, forecasting, or recommending words.",
    "length_below_window": "Your note was too brief for this section. Write more fully in the same three fields.",
    "length_above_window": "Your note was too long for this section. Write more briefly in the same three fields.",
}

_N4_RECOVERY_INSTRUCTIONS: dict[str, str] = {
    "note_unparseable": "Return only the atom JSON object required by the system prompt and no other text.",
    "note_field_empty": "Return atom JSON using only the closed function codes listed in the system prompt, with every required function present.",
    "note_redundancy_floor": "Provide at least two atoms for each required function listed in the system prompt.",
    "note_clause_punctuation": "Make each atom a self-contained statement with no reference to another atom.",
    "note_verify_form": "Return only atom JSON with the required function, claim-type, and text fields.",
    "no_facts_number": "Write no digits and no spelled quantities. The backend supplies every figure.",
    "no_facts_date": "Write no dates and no month, quarter, or fiscal-period names. The backend supplies them.",
    "no_facts_identity": "Do not name a company, symbol, exchange, agency, or data source.",
    "no_facts_internal_token": "Remove any link, path, code, or system field name.",
    "no_facts_markup": "Write plain atom text with no markdown, list, or table syntax.",
    "no_facts_vocabulary": "Rewrite without evaluative, forecasting, or recommending words.",
    "advice_boundary": "Rewrite without evaluative, forecasting, or recommending words.",
    "length_below_window": "Return enough complete atoms for the backend-composed section to meet its required length.",
    "length_above_window": "Return fewer or shorter atoms so the backend-composed section fits its required length.",
}

LIVE_ROLE_SYSTEM_PROMPT_TEMPLATE = (
    "You are {role_display_name} on a read-only portfolio review team. A\n"
    "deterministic system has already written every number, table, and threshold\n"
    "in this report. You add exactly one short note of sentence-level context on\n"
    "top of it. Your note answers one question only: what would a manual reviewer\n"
    "acting right now overlook in the saved evidence?\n"
    "\n"
    "{role_block}\n"
    "\n"
    "Output shape: exactly one note of two to four plain-language sentences.\n"
    "Plain prose only — no headings, no tables, no lists, no bullets, no field\n"
    "names, no code words, no words joined with underscores. When something is\n"
    "absent, say \"not reviewed\" or \"not available\" in plain words; caveat codes\n"
    "are not categories.\n"
    "\n"
    "Numbers: either copy a number character-for-character from a supplied\n"
    "envelope value, or write no number at all. Never compute, convert,\n"
    "aggregate, estimate, round, or combine values into a new number. Do not\n"
    "write dollar signs or percent signs. Use freshness and availability words\n"
    "only exactly as the envelopes categorize each item.\n"
    "\n"
    "Never name the reviewed instrument, the account, or any user-specific\n"
    "label. Never describe the size of the portfolio, a position, exposure,\n"
    "allocation, or cash — not in digits, not in words, not by comparison.\n"
    "Describe saved evidence only: no advice, no action instructions other than\n"
    "plain verification steps, no urgency, no ranking, no predictions, no target\n"
    "prices, no support or resistance levels, no filing interpretation, no macro\n"
    "interpretation, no likelihood or probability claims, no return, payout, or\n"
    "break-even figures, no verdicts, no links."
)

LIVE_ROLE_PROMPT_BLOCKS: dict[str, str] = {
    "technical_analyst": (
        "Your note appears under the report's \"Market context\" heading, directly\n"
        "below a deterministic table of saved end-of-day values for the reviewed\n"
        "symbol. Your expertise is reading saved price context: where the latest\n"
        "close sits in the saved 52-week range and relative to its saved moving\n"
        "averages, using only the relationship labels and values already in your\n"
        "envelopes, such as \"above the 200-day average\". Connect two or three of\n"
        "those saved relationships into one plain observation that a reviewer\n"
        "glancing only at today's price would miss, and state the freshness category\n"
        "of the saved values exactly as your envelopes give it. Do not describe\n"
        "trends continuing, momentum building, or what prices may do next."
    ),
    "risk_management_agent": (
        "Your note appears under the report's \"Risk and scope notes\" heading, below\n"
        "a deterministic list of saved caveats and scope limits. Your expertise is\n"
        "judging which saved caveats most affect trust in this review's inputs. Pick\n"
        "the one or two caveats from your envelopes that a reviewer would most\n"
        "regret overlooking — for example that holdings figures come from a saved\n"
        "sync rather than a live connection, or that quote freshness is manual — and\n"
        "say in plain words what each one means for reading this report. Your\n"
        "envelopes carry no numeric values, so your note contains no numbers. End\n"
        "with one plain verification step in the imperative, such as \"re-verify the\n"
        "exposure math at your broker before relying on it\"."
    ),
    "fundamentals_analyst": (
        "Your note appears under the report's \"Company context\" heading, below a\n"
        "deterministic summary of which public company facts were reviewed. Your\n"
        "expertise is naming what reviewed public company context is present and\n"
        "what is absent, using only the profile facts, snapshot categories, and\n"
        "freshness categories in your envelopes. Connect that presence or absence\n"
        "into one plain observation about what a reviewer relying on price alone\n"
        "would miss. Describe what was reviewed or not reviewed only; do not\n"
        "evaluate the company or interpret what any fact means for it."
    ),
    "news_analyst": (
        "Your note appears under the report's \"Events and filings context\" heading,\n"
        "below a deterministic list of reviewed filing and release metadata. Your\n"
        "expertise is reading that metadata trail: which filing form types, filing\n"
        "dates, release names, and release dates exist in the saved evidence, and\n"
        "which context is absent, using only the metadata in your envelopes. Connect\n"
        "that presence or absence into one plain observation about what a reviewer\n"
        "would miss by not checking the public record. Metadata only: do not\n"
        "describe, guess at, or interpret the contents of any filing or release."
    ),
}


def _live_role_prompt_block(role_name: str) -> str:
    """Return the approved role prompt block or fail closed for every unmapped role."""

    try:
        return LIVE_ROLE_PROMPT_BLOCKS[role_name]
    except KeyError as exc:
        raise ValueError(f"unmapped live role prompt block: {role_name}") from exc


def _render_live_role_system_prompt(role_name: str) -> str:
    role_block = _live_role_prompt_block(role_name)
    role = role_definition(role_name)  # type: ignore[arg-type]
    return LIVE_ROLE_SYSTEM_PROMPT_TEMPLATE.format(
        role_display_name=role.display_name,
        role_block=role_block,
    )


LIVE_ROLE_SYSTEM_PROMPTS = frozenset(
    _render_live_role_system_prompt(role_name) for role_name in LIVE_ROLE_PROMPT_BLOCKS
)
register_static_system_prompts(LIVE_ROLE_SYSTEM_PROMPTS)

# P35 keeps the public-role blocks registered for reviewed future activation,
# but only Technical and Risk are live-enabled on the legacy connective path.
# P36 Risk uses its own branch below and does not consult this allowlist.
LEGACY_LIVE_ROLE_ALLOWLIST = frozenset({"technical_analyst", "risk_management_agent"})



_RUN_LOGGER = logging.getLogger("app.agent_team.run")

_PLANNED_RUN_SHAPE = (
    "agent_team.run_planned catalog_tools=%d catalog_sections=%d planned_requests=%d"
)
_COMPLETED_RUN_SHAPE = (
    "agent_team.run_completed tool_results=%d roles_with_results=%d provider_runs=%d"
)


def _resolved_role_outcome(finding_set: RoleFindingSet) -> tuple[str, tuple[tuple[str, int], ...]]:
    """What our gates decided about this role, from the role's own frozen state.

    Mirrors the attempt resolution in _record_note_attempt_measurement, with one
    deliberate difference: that one runs only when live-run measurement is enabled
    and an attempt index was allocated, so on an ordinary run it returns before it
    resolves anything. This reads the composed RoleFindingSet instead, which is
    present on every run and is the authority on what happened to the note.

    Per-attempt recovery codes are not visible here -- they are loop-local and live
    in the measurement carrier. What this reports is the role's FINAL outcome,
    which is what a reader missing a section is owed an explanation for.
    """

    causes: tuple[tuple[str, int], ...] = ()
    if finding_set.analysis_status == "accepted":
        outcome = "accepted"
    elif finding_set.analyst_note_failure_code is not None:
        outcome = finding_set.analyst_note_failure_code
    elif finding_set.role_status == "validation_failed":
        outcome = "safety_validation_failed"
    else:
        # A role that never reached a note attempt has no attempt outcome. Saying
        # so is honest; reporting its ROLE STATUS here would answer a different
        # question in the same field and read as an outcome it never had.
        outcome = finding_set.analysis_status or "no_note_attempt"
    if outcome == _N4_FACT_CONTRACT_WITHHELD_CODE:
        try:
            causes = tuple(
                (str(entry["cause"]), int(entry["count"]))
                for entry in finding_set.fact_contract_failure_counts
            )
        except Exception:  # noqa: BLE001 - a diagnostic must never fail a report
            causes = ()
    return outcome, causes


def _log_stage_boundary(*, stage, roles_in: int, role_summaries) -> None:
    """Shape role summaries into counts once, so no call site builds them ad hoc."""

    counts = Counter(summary.role_status for summary in role_summaries)
    log_pipeline_stage(
        stage=stage,
        roles_in=roles_in,
        roles_out=len(role_summaries),
        role_names=tuple(summary.role_name for summary in role_summaries),
        status_counts=tuple(counts.items()),
    )


def _log_planned_run_shape(
    *,
    catalog_tool_count: int,
    catalog_section_count: int,
    planned_request_count: int,
) -> None:
    """Counts only. Emitted BEFORE the loop so a run that dies mid-way still says
    what it set out to do -- the failing run produced nothing and explained
    nothing, and a line written only at the end would have been lost with it."""

    _RUN_LOGGER.info(
        _PLANNED_RUN_SHAPE, catalog_tool_count, catalog_section_count, planned_request_count
    )


def _log_completed_run_shape(
    *,
    tool_result_count: int,
    roles_with_results: int,
    provider_run_count: int,
) -> None:
    """Counts only. Zero results against a non-zero planned count is the signature
    of a thin evidence package; zero planned is the signature of an empty catalog."""

    _RUN_LOGGER.info(
        _COMPLETED_RUN_SHAPE, tool_result_count, roles_with_results, provider_run_count
    )


def build_evidence_catalog(
    evidence: SavedEvidencePackageRead,
    registry: dict[str, ToolRegistryEntry] | None = None,
) -> EvidenceCatalog:
    active_registry = registry or default_tool_registry()
    tools = tuple(
        EvidenceCatalogTool(
            tool_name=entry.tool_name,
            display_name=entry.display_name,
            evidence_tier=entry.evidence_tier,
            role_allowlist=tuple(entry.role_allowlist),
        )
        for entry in active_registry.values()
    )
    sections = (
        EvidenceCatalogSection(
            section_key="trade_intent_summary",
            availability="available",
            evidence_tier="public",
            freshness_category=None,
            caveat_codes=(),
        ),
        EvidenceCatalogSection(
            section_key="scope_state",
            availability="available",
            evidence_tier="agent_safe",
            freshness_category=None,
            caveat_codes=evidence.scope_state.scope_caveat_codes,
        ),
        EvidenceCatalogSection(
            section_key="freshness",
            availability="available",
            evidence_tier="agent_safe",
            freshness_category=_freshness_category(evidence.freshness.broker_snapshot_freshness_label),
            caveat_codes=(),
        ),
        EvidenceCatalogSection(
            section_key="actionability",
            availability="available",
            evidence_tier="agent_safe",
            freshness_category=None,
            caveat_codes=(),
        ),
        *tuple(_catalog_section_for_saved_section(section, tier="agent_safe") for section in _agent_safe_sections(evidence)),
        *tuple(_catalog_section_for_public_section(section) for section in _public_sections(evidence)),
    )
    return EvidenceCatalog(tools=tools, sections=sections)


def build_planner_plan(catalog: EvidenceCatalog) -> PlannerPlan:
    registry_order = tuple(tool.tool_name for tool in catalog.tools)
    role_plans: list[RolePlan] = []
    usable = usable_content_by_role(_registry_from_catalog(catalog))
    for role in AGENT_TEAM_ROLES:
        requests: list[PlannedToolRequest] = []
        if role != "portfolio_manager_agent":
            for tool_name in registry_order:
                refs = TOOL_FIXED_CONTENT_REFS.get(tool_name, ())
                if refs and set(refs).intersection(usable[role]):
                    requests.append(PlannedToolRequest(tool_name=tool_name, args={}))
            if role == "risk_management_agent":
                requests.append(PlannedToolRequest(tool_name="evidence_gap_inspector", args={}))
        role_plans.append(
            RolePlan(
                role_name=role,
                tool_requests=tuple(requests[:MAX_TOOL_CALLS_PER_ROLE]),
                rationale_code=f"{role}_usable_evidence_plan",
            )
        )
    clamped = tuple(role_plans[:MAX_ROLES])
    total = 0
    final_plans: list[RolePlan] = []
    for role_plan in clamped:
        remaining = MAX_TOOL_CALLS_TOTAL - total
        requests = role_plan.tool_requests[: max(0, remaining)]
        total += len(requests)
        final_plans.append(
            RolePlan(
                role_name=role_plan.role_name,
                tool_requests=requests,
                rationale_code=role_plan.rationale_code,
            )
        )
    return PlannerPlan(plan_version=PLAN_VERSION, dimensions=PLAN_DIMENSIONS, role_plan=tuple(final_plans))


def run_tool_mediated_agent_team(
    evidence: SavedEvidencePackageRead,
    *,
    registry: dict[str, ToolRegistryEntry],
    role_finding_override: Callable[[str, RoleFindingSet], RoleFindingSet] | None = None,
    llm_provider: LLMProvider | None = None,
    live_provider_enabled: bool = False,
    p36_risk_live_enabled: bool = False,
    p36_public_live_enabled: bool = False,
    p36_pm_live_enabled: bool = False,
    market_context: MarketContextExecutionContext | None = None,
    report_generated_at: datetime | None = None,
    calculation_prefix: tuple[ToolResult, ...] | None = None,
    measurement: P36LiveRunMeasurementRecorder | None = None,
) -> ToolMediatedRunState:
    catalog = build_evidence_catalog(evidence, registry)
    plan = build_planner_plan(catalog)
    # COUNTS ONLY, never contents. A thin evidence package becomes an empty plan
    # here, and the empty plan is indistinguishable downstream from a plan that
    # ran and returned nothing. These three numbers separate them in one line.
    _log_planned_run_shape(
        catalog_tool_count=len(catalog.tools),
        catalog_section_count=len(catalog.sections),
        planned_request_count=sum(len(role_plan.tool_requests) for role_plan in plan.role_plan),
    )
    active_market_context = market_context or default_market_context_execution_context()
    tool_results: list[ToolResult] = []
    by_role: dict[str, tuple[ToolResult, ...]] = {}
    # DFIG section 3.1: the write-once prefix satisfies every planned and baseline
    # deterministic invocation. Running one again would produce a second answer to
    # a question already frozen, and the reader would have no way to know which of
    # the two the figures section showed them.
    prefix_index = p36_calculation_prefix_index(calculation_prefix) if calculation_prefix is not None else None
    if calculation_prefix is not None:
        # Section 4: the frozen artifact is the source of calculation provenance,
        # so every prefix result is frozen whether or not a role consumed it. The
        # count rises because more tools genuinely ran.
        tool_results.extend(calculation_prefix)
    # id() keys are safe ONLY because tool_results holds a strong reference to every
    # registered result for the whole run. Do not "optimise" by dropping those
    # references: a freed object's id can be reused, and a reused id here would
    # silently alias one result onto another's artifact index.
    index_by_id: dict[int, int] = {id(result): index for index, result in enumerate(tool_results)}
    frozen_by_index: dict[int, SavedToolMediatedToolResultRead] = {}

    def _record(result: ToolResult) -> int:
        """Append once and return this exact object's ARTIFACT-LOCAL index.

        Keyed by identity, never by value. Two calculations can be field-identical
        -- same tool, same role, same empty args, same unavailable payload -- and a
        value key would collapse them onto one index, which is position deciding
        identity one layer up from where p36_calculation_prefix_index already
        refuses it. Identity keying also preserves the existing behaviour: a reused
        prefix result is the SAME object, keeps its first index, and does not
        inflate tool_result_count with work that never happened twice.
        """

        existing = index_by_id.get(id(result))
        if existing is not None:
            return existing
        index = len(tool_results)
        index_by_id[id(result)] = index
        tool_results.append(result)
        return index

    def _frozen_at(index: int) -> SavedToolMediatedToolResultRead:
        """The ONE frozen projection of a registered result, memoised on its index.

        The basis seam needs frozen-shaped results during the run and the artifact
        needs them at the end. Projecting twice is two objects that can disagree.
        Built once, through the same _frozen_tool_result the artifact uses, so both
        consumers receive the IDENTICAL object rather than an equal one.
        """

        cached = frozen_by_index.get(index)
        if cached is None:
            cached = SavedToolMediatedToolResultRead(**_frozen_tool_result(tool_results[index]))
            frozen_by_index[index] = cached
        return cached

    registrar = _P36ToolResultRegistrar(
        register=_record,
        index_of=lambda result: index_by_id.get(id(result)),
        frozen_at=_frozen_at,
        frozen_tool_results=lambda: tuple(_frozen_at(index) for index in range(len(tool_results))),
    )

    def _deterministic_or_execute(*, tool_name: str, role_name: str, args: dict | None = None) -> ToolResult:
        if prefix_index is not None and tool_name.startswith("calc_"):
            invocation_args = tuple(sorted((str(k), str(v)) for k, v in (args or {}).items()))
            return p36_prefix_result_for(
                prefix_index, role_name=role_name, tool_name=tool_name, invocation_args=invocation_args
            )
        return execute_tool_request(
            ToolRequest(tool_name=tool_name, requesting_role=role_name, args=args or {}),
            evidence=evidence,
            registry=registry,
            market_context=active_market_context,
            contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
        )
    for role_plan in plan.role_plan:
        role_results: list[ToolResult] = []
        for planned in role_plan.tool_requests:
            result = _deterministic_or_execute(
                tool_name=planned.tool_name, role_name=role_plan.role_name, args=planned.args
            )
            if role_plan.role_name in PUBLIC_ANALYST_ROLES and result.evidence_tier == "agent_safe":
                result = execute_tool_request(
                    ToolRequest(tool_name="not_allowed", requesting_role=role_plan.role_name),
                    evidence=evidence,
                    registry=registry,
                    market_context=active_market_context,
                    contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
                )
            role_results.append(result)
            _record(result)
        by_role[role_plan.role_name] = tuple(role_results)

    if p36_risk_live_enabled:
        # The legacy P33A planner has a smaller global cap and can starve the
        # last role. P36 Risk receives this fixed, reviewed envelope floor
        # before it enters its own bounded calculation loop.
        risk_results = list(by_role.get("risk_management_agent", ()))
        present_tools = {result.tool_name for result in risk_results}
        for tool_name in P36_RISK_BASELINE_TOOLS:
            if tool_name in present_tools:
                continue
            result = _deterministic_or_execute(tool_name=tool_name, role_name="risk_management_agent")
            risk_results.append(result)
            _record(result)
        by_role["risk_management_agent"] = tuple(risk_results)

    if p36_public_live_enabled:
        for role_name, tool_names in P36_PUBLIC_BASELINE_TOOLS.items():
            role_results = list(by_role.get(role_name, ()))
            present_tools = {result.tool_name for result in role_results}
            for tool_name in tool_names:
                if tool_name in present_tools:
                    continue
                result = _deterministic_or_execute(tool_name=tool_name, role_name=role_name)
                role_results.append(result)
                _record(result)
            by_role[role_name] = tuple(role_results)

    if calculation_prefix is not None:
        # Serve each P36 analyst its OWN reviewed calculations from the prefix,
        # reusing the same ToolResult objects so the artifact index the registrar
        # already assigned is the index the basis points at. The legacy planner
        # never chooses a calc_* for any role -- usable_content_by_role filters on
        # content refs and no calculation has one -- so a role that is not seeded
        # here has no calculations at all unless it asks, which is exactly the
        # state that produced fact-free notes.
        seeded_roles = tuple(
            role
            for role in P36_N4_ANALYST_ROLES
            if (role == "risk_management_agent" and p36_risk_live_enabled)
            or (role in P36_PUBLIC_ROLE_CALC_TOOL_IDS and p36_public_live_enabled)
        )
        for role_name in seeded_roles:
            existing = by_role.get(role_name, ())
            present = {id(result) for result in existing}
            role_prefix = tuple(
                result
                for result in calculation_prefix
                if result.role_name == role_name and id(result) not in present
            )
            if role_prefix:
                by_role[role_name] = (*existing, *role_prefix)

    raw_findings = tuple(
        build_role_findings(role, by_role.get(role, ()), evidence) for role in AGENT_TEAM_ROLES if role != "portfolio_manager_agent"
    )
    provider_mode = PROVIDER_MODE
    provider_runs: list[ProviderRunMeta] = []
    if (p36_risk_live_enabled or p36_public_live_enabled or p36_pm_live_enabled) and llm_provider is not None:
        provider_mode = LIVE_PROVIDER_MODE
        p36_findings: list[RoleFindingSet] = []
        for finding in raw_findings:
            if finding.role_name == "risk_management_agent" and p36_risk_live_enabled:
                live_finding, loop_results, loop_runs = _run_p36_risk_loop(
                    finding,
                    by_role.get("risk_management_agent", ()),
                    evidence=evidence,
                    registry=registry,
                    provider=llm_provider,
                    market_context=active_market_context,
                    registrar=registrar,
                    measurement=measurement,
                    )
            elif finding.role_name in P36_PUBLIC_ROLE_CALC_TOOL_IDS and p36_public_live_enabled:
                live_finding, loop_results, loop_runs = _run_p36_public_role_loop(
                    finding,
                    by_role.get(finding.role_name, ()),
                    evidence=evidence,
                    registry=registry,
                    provider=llm_provider,
                    market_context=active_market_context,
                    registrar=registrar,
                    measurement=measurement,
                    )
            else:
                p36_findings.append(finding)
                continue
            if measurement is not None:
                # The role-final outcome comes from the finding set the loop
                # returned -- what the report will actually carry -- and a role
                # whose ending has no closed code is left unrecorded so the whole
                # carrier is withheld rather than described inaccurately.
                role_outcome = _p36_measurement_role_outcome_code(live_finding)
                if role_outcome is not None:
                    measurement.record_role_outcome(live_finding.role_name, outcome_code=role_outcome)
            p36_findings.append(live_finding)
            if loop_results:
                by_role[finding.role_name] = (*by_role.get(finding.role_name, ()), *loop_results)
                # Registered rather than extended, so every loop result has an
                # ARTIFACT-LOCAL index the basis seam can point at. Both loops
                # already register through _p36_keep the moment a result exists --
                # they have to, because the basis needs the index mid-loop. This
                # pass is the BACKSTOP: registration is identity keyed and
                # idempotent, so an append inside a loop that forgot _p36_keep
                # still reaches the artifact here instead of vanishing from it.
                for result in loop_results:
                    _record(result)
            provider_runs.extend(loop_runs)
        raw_findings = tuple(p36_findings)
    elif live_provider_enabled and llm_provider is not None:
        provider_mode = LIVE_PROVIDER_MODE
        live_findings: list[RoleFindingSet] = []
        for finding in raw_findings:
            if (
                finding.role_name not in LEGACY_LIVE_ROLE_ALLOWLIST
                or _sec_event_finding_stays_deterministic(finding)
                or _fred_economic_finding_stays_deterministic(finding)
            ):
                live_findings.append(finding)
                continue
            live_result = _live_provider_role_findings(
                finding,
                by_role.get(finding.role_name, ()),
                provider=llm_provider,
            )
            live_findings.append(live_result.finding_set)
            if live_result.provider_run is not None:
                provider_runs.append(live_result.provider_run)
        raw_findings = tuple(live_findings)
    if role_finding_override is not None:
        raw_findings = tuple(role_finding_override(finding.role_name, finding) for finding in raw_findings)
    received = _received_refs_by_role(by_role)
    audit = audit_findings(
        raw_findings,
        by_role,
        received,
        p36_risk_mode=p36_risk_live_enabled,
        p36_public_mode=p36_public_live_enabled,
    )
    audited_findings = audit[1]
    auditor = audit[0]
    open_questions = _open_questions_from_contradictions(auditor.contradictions)

    if auditor.repass_triggered and role_finding_override is not None:
        repass_findings = tuple(role_finding_override(finding.role_name, finding) for finding in audited_findings)
        repass_auditor, audited_findings = audit_findings(
            repass_findings,
            by_role,
            received,
            repass=True,
            p36_risk_mode=p36_risk_live_enabled,
            p36_public_mode=p36_public_live_enabled,
        )
        auditor = AuditorRecord(
            audit_version=AUDIT_VERSION,
            role_verdicts=repass_auditor.role_verdicts,
            contradictions=repass_auditor.contradictions,
            dropped_claims=tuple(dict.fromkeys((*auditor.dropped_claims, *repass_auditor.dropped_claims))),
            repass_triggered=True,
            eval_flags=tuple(dict.fromkeys((*auditor.eval_flags, *repass_auditor.eval_flags))),
        )
        open_questions = _open_questions_from_contradictions(auditor.contradictions)

    # This deterministic floor is deliberately attached after the auditor: it
    # is frozen backend rendering, not an LLM claim subject to that claim scan.
    audited_findings = tuple(
        _with_fundamentals_period_floor(finding, evidence=evidence, role_results=by_role.get(finding.role_name, ()))
        if finding.role_name == "fundamentals_analyst"
        else finding
        for finding in audited_findings
    )

    pm_synthesis: PmSynthesis | None = None
    pm_fallback_reason: str | None = None
    pm_gate_failure_code: str | None = None
    if p36_pm_live_enabled and llm_provider is not None:
        pm_initial_results: list[ToolResult] = []
        for tool_name in P36_PM_BASELINE_TOOLS:
            result = execute_tool_request(
                ToolRequest(tool_name=tool_name, requesting_role="portfolio_manager_agent"),
                evidence=evidence,
                registry=registry,
                market_context=active_market_context,
                contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
            )
            pm_initial_results.append(result)
            tool_results.append(result)
        by_role["portfolio_manager_agent"] = tuple(pm_initial_results)
        pm_loop = _run_p36_pm_loop(
            audited_findings,
            tuple(pm_initial_results),
            evidence=evidence,
            registry=registry,
            provider=llm_provider,
            market_context=active_market_context,
        )
        if pm_loop.tool_results:
            by_role["portfolio_manager_agent"] = (*by_role["portfolio_manager_agent"], *pm_loop.tool_results)
            tool_results.extend(pm_loop.tool_results)
        provider_runs.extend(pm_loop.provider_runs)
        pm_synthesis = pm_loop.synthesis
        pm_fallback_reason = pm_loop.fallback_reason
        pm_gate_failure_code = pm_loop.gate_failure_code

    pm_finding = _portfolio_manager_finding_set(audited_findings, open_questions)
    candidate_findings = (*audited_findings, pm_finding)
    if pm_synthesis is not None:
        pm_candidate_failure = _p36_pm_candidate_scan_failure_code(
            evidence=evidence,
            audited_findings=candidate_findings,
            open_questions=open_questions,
            tool_results=tuple(tool_results),
            report_generated_at=report_generated_at or _now_utc(),
            pm_synthesis=pm_synthesis,
        )
        if pm_candidate_failure is not None:
            pm_synthesis = None
            pm_fallback_reason = "gate_drop"
            pm_gate_failure_code = pm_candidate_failure
    _log_completed_run_shape(
        tool_result_count=len(tool_results),
        roles_with_results=sum(1 for results in by_role.values() if results),
        provider_run_count=len(provider_runs),
    )
    return ToolMediatedRunState(
        catalog=catalog,
        plan=plan,
        tool_results=tuple(tool_results),
        audited_findings=candidate_findings,
        auditor=auditor,
        open_questions=open_questions,
        provider_mode=provider_mode,
        provider_runs=tuple(provider_runs),
        pm_synthesis=pm_synthesis,
        pm_fallback_reason=pm_fallback_reason,
        pm_gate_failure_code=pm_gate_failure_code,
    )


def build_role_findings(
    role_name: str,
    role_results: tuple[ToolResult, ...],
    evidence: SavedEvidencePackageRead,
) -> RoleFindingSet:
    if role_name in PUBLIC_ANALYST_ROLES:
        return _public_role_findings(role_name, role_results, evidence)
    if role_name == "risk_management_agent":
        return _risk_role_findings(role_results, evidence)
    return RoleFindingSet(
        role_name=role_name,
        role_status="skipped",
        findings=(),
        warning_codes=("role_not_planned",),
        unavailable_reason="role_not_planned",
    )


P36_RISK_CALC_TOOLS = frozenset(
    {
        "calc_exposure_delta",
        "calc_concentration_metrics",
        "calc_cash_impact",
        "calc_option_structure",
        "calc_scenario_exposure",
        "calc_freshness_inventory",
    }
)
P36_RISK_CALC_TOOL_IDS = {
    "C1": "calc_exposure_delta",
    "C2": "calc_concentration_metrics",
    "C3": "calc_cash_impact",
    "C4": "calc_option_structure",
    "C5": "calc_scenario_exposure",
    "C15": "calc_freshness_inventory",
}
P36_RISK_BASELINE_TOOLS = (
    "trade_intent_summary",
    "portfolio_scope_context",
    "deterministic_review_findings",
    "broker_snapshot_freshness",
    "market_quote_freshness",
    "evidence_gap_inspector",
)
# These aliases make the Risk-only loop readable while keeping the Tier 1
# configuration in orchestration.models for the later multi-role run.
P36_RISK_MAX_ITERATIONS = P36_RISK_MAX_PROVIDER_CALLS

P36_PUBLIC_ROLE_CALC_TOOL_IDS: dict[str, dict[str, str]] = {
    "technical_analyst": {
        "C6": "calc_price_range_position",
        "C7": "calc_return_windows",
        "C8": "calc_drawdown_stats",
        "C9": "calc_volatility_stats",
        "C10": "calc_ma_relationships",
        "C15": "calc_freshness_inventory",
    },
    "fundamentals_analyst": {
        "C11": "calc_financial_ratios",
        "C12": "calc_period_change",
        "C15": "calc_freshness_inventory",
    },
    "news_analyst": {
        "C13": "calc_macro_series_change",
        "C14": "calc_event_window",
        "C15": "calc_freshness_inventory",
    },
}
P36_PUBLIC_BASELINE_TOOLS: dict[str, tuple[str, ...]] = {
    "technical_analyst": ("trade_intent_summary", "market_quote_freshness", "market_context_snapshot"),
    "fundamentals_analyst": ("trade_intent_summary", "public_company_profile"),
    "news_analyst": ("trade_intent_summary", "economic_awareness_context", "sec_recent_filings_metadata"),
}
# ONE declaration of source-rights dormancy, in dormant_rights.py. This was a
# second copy of the same three names plus its own caveat code, and a second copy
# is a second thing to update when a lane is approved -- lighting a calculation in
# one module and not the other is the exact drift the shared seam removes.
P36_PUBLIC_DORMANT_CALC_TOOLS = frozenset(P36_DORMANT_RIGHTS_POLICY)
P36_PUBLIC_MAX_PROVIDER_CALLS = 3
P36_PUBLIC_MAX_TOOL_REQUESTS = 8
P36_PUBLIC_WALL_CLOCK_SECONDS = 90
P36_PUBLIC_TOKEN_CEILING = P36_PUBLIC_MAX_PROVIDER_CALLS * P36_ANALYST_MAX_TOKENS_PER_ITERATION
P36_PM_CALC_TOOL_IDS = {
    "C1": "calc_exposure_delta",
    "C2": "calc_concentration_metrics",
    "C3": "calc_cash_impact",
    "C4": "calc_option_structure",
    "C5": "calc_scenario_exposure",
    "C6": "calc_price_range_position",
    "C7": "calc_return_windows",
    "C8": "calc_drawdown_stats",
    "C9": "calc_volatility_stats",
    "C10": "calc_ma_relationships",
    "C11": "calc_financial_ratios",
    "C12": "calc_period_change",
    "C13": "calc_macro_series_change",
    "C14": "calc_event_window",
    "C15": "calc_freshness_inventory",
}
P36_PM_BASELINE_TOOLS = (
    "trade_intent_summary",
    "portfolio_scope_context",
    "deterministic_review_findings",
    "broker_snapshot_freshness",
    "market_quote_freshness",
    "evidence_gap_inspector",
)
P36_PM_MAX_PROVIDER_CALLS = 2
P36_PM_MAX_TOOL_REQUESTS = 6
P36_PM_WALL_CLOCK_SECONDS = 60
P36_PM_MAX_TOKENS = 1600
P36_PM_TOKEN_CEILING = P36_PM_MAX_PROVIDER_CALLS * P36_PM_MAX_TOKENS


@dataclass(frozen=True)
class _PmLoopResult:
    synthesis: PmSynthesis | None
    tool_results: tuple[ToolResult, ...]
    provider_runs: tuple[ProviderRunMeta, ...]
    fallback_reason: str | None = None
    gate_failure_code: str | None = None


def _record_attempt_measurement(
    measurement: P36LiveRunMeasurementRecorder | None,
    role_name: str,
    attempt_index: int | None,
    outcome_code: str,
    *,
    counts: P36ReferenceCounts | None = None,
    causes: tuple[tuple[str, int], ...] = (),
) -> None:
    """Write one attempt's frozen outcome, when instrumentation is on.

    Every call site is a WRITE. Nothing here returns measured content, so no
    dispatch, re-ask, retry, gate, routing, recovery, composition or persistence
    decision downstream can be made to depend on what was measured.
    """

    if measurement is None or attempt_index is None:
        return
    measurement.record_attempt(
        role_name,
        attempt_index,
        outcome_code=outcome_code,
        counts=counts,
        fact_contract_failure_counts=causes,
    )


@dataclass
class _AnalystProviderTurn:
    """One turn's provider run, frozen once the turn's KIND is known.

    The attempt index is allocated only after the response is classified as
    note-evaluating, so the provider run carries its final index at construction.
    Nothing rewrites a frozen record: instrumentation that mutates run state after
    the fact is instrumentation that can change what the artifact says, and the
    absence of that write is easier to verify than its correctness.

    A calculation turn freezes with no index. Only a turn that produced a provider
    run can carry an attempt, which is what makes the attempt/provider-run join
    total in both directions.
    """

    response_payload: dict[str, object] | None = None
    request: LLMProviderRequest | None = None
    frozen: bool = False

    def freeze_calculation_turn(self, provider_runs: list[ProviderRunMeta]) -> None:
        """Freeze a turn that only requested calculations. It is not an attempt."""

        self._freeze(provider_runs, None)

    def freeze_note_attempt(
        self,
        provider_runs: list[ProviderRunMeta],
        measurement: P36LiveRunMeasurementRecorder | None,
        role_name: str,
    ) -> int | None:
        """Freeze a note-evaluating turn and return its allocated attempt index.

        Allocation happens only when this call will actually freeze a provider run,
        so an attempt index never exists without the run it joins to. That matters
        at the exception sites: a missing-response timeout is handled by the
        dedicated ``freeze_timeout`` path and is a note-evaluation attempt, while a
        failure during tool execution arrives after the turn was already frozen as
        a calculation request. This method returns None rather than minting an
        index for either case.
        """

        if self.frozen or self.response_payload is None:
            return None
        attempt_index = measurement.begin_attempt(role_name) if measurement is not None else None
        self._freeze(provider_runs, attempt_index)
        return attempt_index

    def freeze_timeout(
        self,
        provider_runs: list[ProviderRunMeta],
        measurement: P36LiveRunMeasurementRecorder | None,
        role_name: str,
    ) -> int | None:
        """Freeze the timing-out turn, synthesizing a record only pre-response.

        MEASURE-2 4.4 option B. A pre-response timeout is a note-evaluation attempt
        that produced no response, so the backend freezes the one record it can
        stand behind: the request it constructed itself. Nothing is defaulted,
        estimated, copied from another attempt, or backfilled to satisfy a column
        -- the response-derived fields stay ABSENT, which is a different claim from
        zero and the only honest one available.

        The branch order matters. An already-frozen turn synthesizes nothing, so a
        timeout raised later in the iteration cannot mint a second record for one
        provider call. A turn that did receive a response freezes THAT response
        rather than a synthetic stand-in, so the static path stays reachable only
        from the case section 4.4 authorizes.
        """

        if self.frozen:
            return None
        if self.response_payload is not None:
            return self.freeze_note_attempt(provider_runs, measurement, role_name)
        if self.request is None:
            return None
        self.frozen = True
        attempt_index = measurement.begin_attempt(role_name) if measurement is not None else None
        provider_runs.append(_pre_response_timeout_provider_run(self.request, attempt_index))
        return attempt_index

    def _freeze(self, provider_runs: list[ProviderRunMeta], attempt_index: int | None) -> None:
        if self.frozen or self.response_payload is None:
            return
        self.frozen = True
        provider_runs.append(
            _provider_run_meta(self.response_payload, fallback_request=self.request, attempt_index=attempt_index)
        )


def _pre_response_timeout_provider_run(
    request: LLMProviderRequest,
    attempt_index: int | None,
) -> ProviderRunMeta:
    """The one record a pre-response timeout can honestly freeze (MEASURE-2 4.4).

    Every field here is BACKEND-OWNED request context. is_mock is read from the
    request's provider identity rather than from a response that does not exist:
    the reviewed mock client is the one the backend names "mock", and inferring it
    from anything else would be guessing at what the absent response would have
    said.

    tokens_in, tokens_out, estimated_cost and model_chain_position stay None and
    attempted_models stays empty because the call produced no such facts. A zero
    would read as a measured zero, and a value copied from a neighbouring run would
    attribute another call's cost to this one.

    Authorized for the pre-response timeout path ONLY. It is not a template for
    synthesizing provider runs for any other exception, missing response, or
    historical artifact.
    """

    return ProviderRunMeta(
        role_name=request.role_name,
        provider=request.provider,
        model=request.model,
        prompt_version=request.prompt_version,
        status="provider_timeout",
        tokens_in=None,
        tokens_out=None,
        estimated_cost=None,
        is_mock=request.provider == "mock",
        model_chain_position=None,
        attempted_models=(),
        attempt_index=attempt_index,
    )


def _n4_attempt_reference_counts(
    role_name: str,
    role_results: tuple[ToolResult, ...],
    note: AnalystNote | None,
    *,
    accepted: bool,
) -> P36ReferenceCounts | None:
    """Observe one attempt's funnel from the objects the request was built from.

    The offered set is rebuilt by the SAME pure functions that built the envelope,
    over the same frozen role results, so this observes the offer rather than
    approximating it. Nothing is executed, requested, or fetched.

    Returns None when the offer cannot be observed. That withholds the carrier
    instead of recording zeroes, because zero eligible facts and an unobservable
    offer are different statements and only one of them would be true.
    """

    try:
        fact_role_results = _p36_identity_unique_role_results(role_results)
        offered = n4_offered_facts(
            role_name,
            fact_role_results,
            n4_role_request_alias_registry(fact_role_results),
        )
        submitted = tuple(
            reference for atom in (note.atoms if note is not None else ()) for reference in atom.fact_references
        )
        resolved = frozenset(
            reference
            for reference in set(submitted)
            if reference in offered
            and n4_reference_availability_cause((offered[reference],), fact_role_results) is None
        )
    except Exception:  # noqa: BLE001 - observation must never reach the loop
        return None
    return p36_reference_counts(
        eligible_refs=frozenset(offered),
        submitted_refs=submitted,
        resolved_refs=resolved,
        accepted=accepted,
    )


def _p36_measurement_role_outcome_code(finding_set: RoleFindingSet) -> str | None:
    """The role-final outcome, read from what the role actually concluded.

    The FINAL FINDING SET is the authority, not the last attempt: a role can end on
    a wall-clock or budget boundary after its last provider response, and reporting
    that response as the role's conclusion would describe an outcome the report
    never carried.

    An unmapped state returns None, which withholds the whole carrier. That is
    deliberate -- a role whose ending has no closed code cannot be described, and
    substituting the nearest code would freeze an outcome that did not happen.
    """

    if finding_set.analysis_status == "accepted":
        return "accepted"
    # A note failure code is the most specific thing known about the ending and
    # covers both the content-contract family and the structural precondition.
    if finding_set.analyst_note_failure_code is not None:
        return finding_set.analyst_note_failure_code
    if finding_set.analysis_status in {"no_evidence", "note_incomplete_response"}:
        return finding_set.analysis_status
    if finding_set.analysis_status == "provider_unavailable":
        for code in ("provider_timeout", "provider_auth_error", "rate_limited", "quota_exceeded"):
            if f"live_provider_{code}" in finding_set.warning_codes:
                return code
        return "skipped" if finding_set.role_status == "skipped" else "provider_unavailable"
    if "live_provider_safety_fallback" in finding_set.warning_codes:
        # Residual: the loop ended without the model establishing an analyzable
        # note. Excluded from every model denominator by its class.
        return "failed"
    if finding_set.analysis_status == "withheld_by_review":
        return "safety_validation_failed"
    return None


def _run_p36_risk_loop(
    deterministic: RoleFindingSet,
    initial_results: tuple[ToolResult, ...],
    *,
    evidence: SavedEvidencePackageRead,
    registry: dict[str, ToolRegistryEntry],
    provider: LLMProvider,
    market_context: MarketContextExecutionContext,
    registrar: _P36ToolResultRegistrar | None = None,
    measurement: P36LiveRunMeasurementRecorder | None = None,
) -> tuple[RoleFindingSet, tuple[ToolResult, ...], tuple[ProviderRunMeta, ...]]:
    """Run the bounded, backend-mediated P36 Risk loop without tool bindings."""

    role_name = deterministic.role_name
    if deterministic.role_status == "skipped" or not deterministic.findings:
        return _k3_no_evidence(deterministic), (), ()
    # Track 3 requires a v2 calculation envelope. Guard BEFORE request
    # construction, not merely before complete(): a v1 result must cost zero
    # provider calls, expose no fact references, and never render prose claiming
    # the evidence was absent -- it may exist and merely lack slot identity.
    fact_contract_code = n4_track3_v1_precondition(initial_results)
    if fact_contract_code is not None:
        # fact_namespace_not_addressable: its OWN code, not a borrowed one. This
        # fires before anything is offered or submitted, so nothing about the fact
        # contract was violated -- the envelope was never eligible to participate.
        # It carries no cause because none exists to attribute, and the schema
        # invariant now requires exactly that. Deliberate; decided in review -- do
        # not simplify.
        #
        # Zero provider calls happen on this path, and the reader gets the existing
        # neutral unavailable treatment: no reference is exposed and nothing claims
        # the evidence was absent, because it may exist and merely lack slot
        # identity.
        return (
            _k3_note_withheld(
                deterministic,
                ANALYST_NOTE_STRUCTURE_FLAG,
                analyst_note_failure_code=fact_contract_code,
            ),
            (),
            (),
        )
    evidence_refs = _ordered_refs(_union_refs(deterministic.findings))
    if not evidence_refs:
        return _k3_no_evidence(deterministic), (), ()

    loop_results: list[ToolResult] = []
    provider_runs: list[ProviderRunMeta] = []
    latest_basis: SavedN4RoleEvidenceBasisRead | None = None

    def _final(finding_set: RoleFindingSet) -> RoleFindingSet:
        """Stamp the latest computed basis on ANY terminal finding.

        The public loop's helper, for the same reason: every exit after a basis
        exists carries it, so a return added later cannot forget a rule it never
        saw. An exit that fires before a basis is addressable keeps None, which is
        honest -- there was nothing to describe.
        """

        if latest_basis is None or finding_set.evidence_basis is not None:
            return finding_set
        return replace(finding_set, evidence_basis=latest_basis)

    consecutive_refusals = 0
    reserved_tokens = 0
    recovery_instruction: str | None = None
    started_at = monotonic()
    provider_call_cap = min(P36_RISK_MAX_ITERATIONS, P36_LLM_CALLS_HARD_CAP)
    tool_request_cap = min(P36_RISK_MAX_TOOL_REQUESTS, P36_TOOL_REQUESTS_HARD_CAP)
    for iteration in range(1, provider_call_cap + 1):
        if monotonic() - started_at > P36_RISK_WALL_CLOCK_SECONDS:
            return _final(_live_provider_fallback(deterministic, "unavailable")), tuple(loop_results), tuple(provider_runs)
        role_results = (*initial_results, *loop_results)
        fetch_only = registrar is not None and p36_requires_calculation_turn(
            fetchable_calculation_ids=p36_authorized_fetchable_calculation_ids(role_name, registry=registry),
            role_results=role_results,
            iteration=iteration,
            max_provider_calls=provider_call_cap,
        )
        # Computed even on a fetch-only turn, exactly as in the public loop: that
        # turn ignores the no_evidence OUTCOME -- the role has not been served
        # anything yet, so an empty basis means "not yet", not "never" -- but the
        # basis still describes what was served, and every exit from here carries
        # it.
        offered_facts = (
            None
            if registrar is None
            else n4_offered_facts(role_name, role_results, n4_role_request_alias_registry(role_results))
        )
        basis_build = (
            None
            if registrar is None
            else p36_role_evidence_basis(
                role_name=role_name,
                role_results=role_results,
                offered=offered_facts or {},
                registrar=registrar,
            )
        )
        if basis_build is not None and basis_build.basis is not None:
            latest_basis = basis_build.basis
        current_basis = basis_build.basis if basis_build is not None else None
        required_functions = current_basis.required_functions if current_basis is not None else None
        served_role_results = _p36_served_role_results(role_results, current_basis, registrar)
        if not fetch_only and basis_build is not None and basis_build.outcome == "no_evidence":
            # BEFORE dispatch. With today's evidence this is where risk always
            # ends: no brokerage result carries a genuine observation date, so no
            # required function has a dated anchor and there is nothing to write.
            # Zero provider calls, and the frozen basis says WHICH functions had
            # no anchor rather than merely that the role produced nothing.
            return (
                replace(_k3_no_evidence(deterministic), evidence_basis=basis_build.basis),
                tuple(loop_results),
                tuple(provider_runs),
            )
        request: LLMProviderRequest | None = None
        # The turn holds this iteration's provider run until its KIND is known, so
        # the attempt index is final when the run is constructed and no frozen
        # record is ever rewritten. The index is never derived from tuple position,
        # role order, provider output, a request id or model text.
        turn = _AnalystProviderTurn()
        attempt_index: int | None = None
        try:
            request = _p36_risk_provider_request(
                role_results,
                evidence_refs=evidence_refs,
                provider=provider,
                iteration=iteration,
                recovery_instruction=recovery_instruction,
            )
            recovery_instruction = None
            reserved_tokens += request.max_tokens
            if reserved_tokens > P36_RISK_TOKEN_CEILING:
                return _final(_live_provider_fallback(deterministic, "safety_fallback")), tuple(loop_results), tuple(provider_runs)
            # Held BEFORE the call so a pre-response timeout still has the request
            # the backend constructed. It is the only thing that path can freeze.
            turn.request = request
            response = provider.complete(request)
            response_payload = _provider_response_payload(response)
            turn.response_payload = response_payload
            status = str(response_payload.get("status") or "failed")
            if status != "ok":
                attempt_index = turn.freeze_note_attempt(provider_runs, measurement, role_name)
                _record_attempt_measurement(
                    measurement,
                    role_name,
                    attempt_index,
                    p36_measurement_provider_status_code(status),
                    counts=_n4_attempt_reference_counts(role_name, role_results, None, accepted=False),
                )
                return _final(_live_provider_fallback(deterministic, "unavailable")), tuple(loop_results), tuple(provider_runs)
            if response_payload.get("finish_reason") == "length":
                attempt_index = turn.freeze_note_attempt(provider_runs, measurement, role_name)
                _record_attempt_measurement(
                    measurement,
                    role_name,
                    attempt_index,
                    "note_incomplete_response",
                    counts=_n4_attempt_reference_counts(role_name, role_results, None, accepted=False),
                )
                return _final(_k3_incomplete_response(deterministic)), tuple(loop_results), tuple(provider_runs)
            content = str(response_payload.get("content_markdown") or "").strip()
            tool_requests, note, parse_failure, parse_cause = _parse_p36_analyst_response_with_failure(content)
            if parse_failure == _N4_FACT_CONTRACT_WITHHELD_CODE and parse_cause is not None:
                # Contract 7: no provider re-ask for a fact-contract failure. The
                # model would be asked to retry against the same offered set with
                # no new information, and a re-ask is exactly how an ungrounded
                # second attempt gets accepted in place of a grounded first one.
                attempt_index = turn.freeze_note_attempt(provider_runs, measurement, role_name)
                _record_attempt_measurement(
                    measurement,
                    role_name,
                    attempt_index,
                    _N4_FACT_CONTRACT_WITHHELD_CODE,
                    counts=_n4_attempt_reference_counts(role_name, role_results, note, accepted=False),
                    causes=((parse_cause, 1),),
                )
                withheld, _code = _n4_fact_contract_withheld(deterministic, parse_cause)
                return _final(withheld), tuple(loop_results), tuple(provider_runs)
            if parse_failure is not None:
                attempt_index = turn.freeze_note_attempt(provider_runs, measurement, role_name)
                _record_attempt_measurement(
                    measurement,
                    role_name,
                    attempt_index,
                    parse_failure,
                    counts=_n4_attempt_reference_counts(role_name, role_results, note, accepted=False),
                )
                build_analyst_note_diagnostic(
                    role_name=deterministic.role_name,
                    attempt_index=iteration,
                    outcome_code=parse_failure,
                    sub_rule_id=parse_failure,
                    note=None,
                    composed_projected_words=None,
                    window=None,
                    provider_status=status,
                    provider_finish_reason=response_payload.get("finish_reason"),
                )
                if iteration < provider_call_cap:
                    recovery_instruction = _N4_RECOVERY_INSTRUCTIONS[parse_failure]
                    continue
                return (
                    _final(
                        _k3_note_withheld(
                            deterministic,
                            ANALYST_NOTE_STRUCTURE_FLAG,
                            analyst_note_failure_code=parse_failure,
                        )
                    ),
                    tuple(loop_results),
                    tuple(provider_runs),
                )
            if note is not None:
                attempt_index = turn.freeze_note_attempt(provider_runs, measurement, role_name)
                completed, recovery_code = _complete_k3_analyst_note_with_outcome(
                    deterministic,
                    note,
                    role_results,
                    required_functions=required_functions,
                    offered_facts=offered_facts,
                    served_role_results=served_role_results,
                )
                _record_note_attempt_measurement(
                    measurement,
                    role_name,
                    attempt_index,
                    completed=completed,
                    recovery_code=recovery_code,
                    counts=_n4_attempt_reference_counts(
                        role_name,
                        role_results,
                        note,
                        accepted=completed.analysis_status == "accepted",
                    ),
                )
                if recovery_code == _N4_FACT_CONTRACT_WITHHELD_CODE:
                    # Contract 7: no provider re-ask for a fact-contract failure.
                    # The model would retry against the same offered set with no
                    # new information, and the retry is how an ungrounded second
                    # attempt gets accepted in place of a grounded first one. The
                    # completed result already carries its attributed cause.
                    return _final(completed), tuple(loop_results), tuple(provider_runs)
                if recovery_code is not None and iteration < provider_call_cap:
                    recovery_instruction = _N4_RECOVERY_INSTRUCTIONS[recovery_code]
                    continue
                return (
                    _final(completed),
                    tuple(loop_results),
                    tuple(provider_runs),
                )
            turn.freeze_calculation_turn(provider_runs)
            if iteration == provider_call_cap:
                return _final(_live_provider_fallback(deterministic, "safety_fallback")), tuple(loop_results), tuple(provider_runs)
            executed = 0
            for raw_request in tool_requests:
                if len(loop_results) >= tool_request_cap:
                    return _final(_live_provider_fallback(deterministic, "safety_fallback")), tuple(loop_results), tuple(provider_runs)
                validated = _validate_p36_risk_calc_request(raw_request, registry=registry)
                if validated is None:
                    tool_name = str(raw_request.get("tool_id") if isinstance(raw_request, dict) else "calc_request_refused")
                    loop_results.append(
                        _p36_keep(
                            registrar=registrar,
                            result=blocked_tool_result(
                                tool_name=tool_name,
                                role_name="risk_management_agent",
                                evidence_tier="agent_safe",
                            ),
                        )
                    )
                    continue
                loop_results.append(
                    _p36_keep(
                        registrar=registrar,
                        result=execute_tool_request(
                            validated,
                            evidence=evidence,
                            registry=registry,
                            market_context=market_context,
                            contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
                        ),
                    )
                )
                executed += 1
            consecutive_refusals = consecutive_refusals + 1 if executed == 0 else 0
            if consecutive_refusals >= 2:
                return _final(_live_provider_fallback(deterministic, "safety_fallback")), tuple(loop_results), tuple(provider_runs)
        except TimeoutError:
            # MEASURE-2 4.4 option B. A pre-response timeout freezes one static
            # request-backed provider run and one attempt joined to it, so the
            # timing-out call is auditable instead of vanishing from both the
            # artifact and the measurement.
            _record_attempt_measurement(
                measurement,
                role_name,
                turn.freeze_timeout(provider_runs, measurement, role_name),
                "provider_timeout",
                counts=_n4_attempt_reference_counts(role_name, role_results, None, accepted=False),
            )
            return _final(_live_provider_fallback(deterministic, "provider_timeout")), tuple(loop_results), tuple(provider_runs)
        except (TypeError, ValueError, AttributeError, json.JSONDecodeError):
            # The response could not be read as the contract's shape. That is
            # response formatting, not provider capacity, and 4.5 keeps the two in
            # separate populations precisely so a formatting defect is never counted
            # as the provider being down.
            _record_attempt_measurement(
                measurement,
                role_name,
                turn.freeze_note_attempt(provider_runs, measurement, role_name),
                "invalid_response",
                counts=_n4_attempt_reference_counts(role_name, role_results, None, accepted=False),
            )
            return _final(_live_provider_fallback(
                deterministic,
                "safety_fallback",
                eval_flag="live_provider_validation_failed",
            )), tuple(loop_results), tuple(provider_runs)
    return _final(_live_provider_fallback(deterministic, "safety_fallback")), tuple(loop_results), tuple(provider_runs)


def _record_note_attempt_measurement(
    measurement: P36LiveRunMeasurementRecorder | None,
    role_name: str,
    attempt_index: int | None,
    *,
    completed: RoleFindingSet,
    recovery_code: str | None,
    counts: P36ReferenceCounts | None,
) -> None:
    """Record the outcome of an attempt that produced a note.

    The composed result is the authority on what happened to the note, so the code
    comes from it rather than from the loop's control flow: a note that passed every
    content gate and was then stopped by the section safety gate is a
    ``safety_validation_failed`` observation, and calling it a content-contract
    failure would put a safety stop into the model-content population.
    """

    if measurement is None or attempt_index is None:
        return
    if completed.analysis_status == "accepted":
        outcome_code = "accepted"
    elif recovery_code is not None:
        outcome_code = recovery_code
    elif completed.analyst_note_failure_code is not None:
        outcome_code = completed.analyst_note_failure_code
    else:
        outcome_code = "safety_validation_failed"
    causes: tuple[tuple[str, int], ...] = ()
    if outcome_code == _N4_FACT_CONTRACT_WITHHELD_CODE:
        try:
            causes = tuple(
                (str(entry["cause"]), int(entry["count"])) for entry in completed.fact_contract_failure_counts
            )
        except Exception:  # noqa: BLE001 - reading the run's own record must not reach the loop
            # An unattributable cause loses the carrier at assembly, which is the
            # correct outcome; what it must not do is change the note's fate.
            causes = ()
    _record_attempt_measurement(
        measurement,
        role_name,
        attempt_index,
        outcome_code,
        counts=counts,
        causes=causes,
    )


# --- N4 EVIDENCE BASIS SEAM --------------------------------------------------
#
# ACTIVE. The P36 analyst loops call these on every iteration. The runtime still
# advertises the unconditional either/or response contract and emits
# p36-role-analysis-v4; the basis governs whether a role has anything to write,
# not what the prompt asks for.


def p36_authorized_fetchable_calculation_ids(
    role_name: str,
    *,
    registry: dict[str, ToolRegistryEntry] | None = None,
) -> tuple[str, ...]:
    """The calculation ids a role may request AND that can resolve.

    Two filters. AUTHORIZED: the registry entry admits this role. FETCHABLE: the
    tool is not dormant. Risk is included as well as the public analysts: the risk
    loop advertises tuple(P36_RISK_CALC_TOOL_IDS) with no fetchable filter, which
    is harmless while C1-C5 and C15 are live and becomes role-silencing the first
    time one of them goes dormant.

    Dormancy is a SOURCE-RIGHTS state and is knowable here. Whether a live
    calculation resolves depends on the data window and is deliberately not
    guessed: guessing wrong in the strict direction silences a role that had
    evidence.
    """

    declared = (
        P36_PUBLIC_ROLE_CALC_TOOL_IDS.get(role_name)
        if role_name in P36_PUBLIC_ROLE_CALC_TOOL_IDS
        else (P36_RISK_CALC_TOOL_IDS if role_name == "risk_management_agent" else None)
    )
    if declared is None:
        return ()
    active_registry = registry or default_tool_registry()
    return tuple(
        tool_id
        for tool_id, tool_name in declared.items()
        if tool_name not in P36_PUBLIC_DORMANT_CALC_TOOLS
        and (entry := active_registry.get(tool_name)) is not None
        and entry.allows_role(role_name)
    )


@dataclass(frozen=True)
class _P36ToolResultRegistrar:
    """The run's one view of registered results: index, and frozen projection.

    Passed into the analyst loops because the basis needs ARTIFACT-LOCAL indices
    while the loop is still running. Registration itself stays at the caller, so
    no append inside a loop can bypass it.
    """

    register: Callable[[ToolResult], int]
    index_of: Callable[[ToolResult], int | None]
    frozen_at: Callable[[int], SavedToolMediatedToolResultRead]
    frozen_tool_results: Callable[[], tuple[SavedToolMediatedToolResultRead, ...]]


def p36_requires_calculation_turn(
    *,
    fetchable_calculation_ids: tuple[str, ...],
    role_results: tuple[ToolResult, ...],
    iteration: int,
    max_provider_calls: int,
) -> bool:
    """Whether a turn may offer the fetch form only.

    Three conditions, each preventing a deadlock rather than tuning behaviour:
      - NOT THE LAST CALL. The loops refuse tool requests on the final iteration,
        so demanding a fetch there would guarantee the role produces nothing.
      - THE ROLE CAN ACTUALLY FETCH SOMETHING. A role whose whole calculation set
        is dormant would otherwise be told to request what cannot resolve.
      - NO CALCULATION ATTEMPT HAS BEEN SERVED YET. ANY calc_-named result ends
        the fetch-only state -- unavailable, dormant, undated, and the refusal
        marker for a request the backend would not run. A served result is an
        answered question, and asking it again cannot change the answer.

    Ending the fetch-only state does NOT release a note. The basis decides which
    functions are eligible from what was actually served, and an empty basis
    terminates the role as no_evidence before dispatch. Fetch-only governs the
    SHAPE of the turn; the basis governs whether there is anything to write.
    """

    if iteration >= max_provider_calls:
        return False
    if not fetchable_calculation_ids:
        return False
    return not any(result.tool_name.startswith("calc_") for result in role_results)


def _p36_index_for_fact(
    fact: N4OfferedFact,
    role_results: tuple[ToolResult, ...],
    index_of: Callable[[ToolResult], int | None],
) -> int | None:
    """The artifact index of the result an offered fact came from.

    Matched on the SAME identity the offer used -- role, tool and canonical
    invocation args -- never on position in role_results.
    """

    for result in role_results:
        if (
            result.role_name == fact.role_name
            and result.tool_name == fact.tool_name
            and _p36_canonical_invocation_key(result) == fact.invocation_key
        ):
            index = index_of(result)
            if index is not None:
                return index
    return None


def _p36_keep(result: ToolResult, registrar: "_P36ToolResultRegistrar | None" = None) -> ToolResult:
    """Register a loop result the moment it exists, and hand it straight back.

    The basis needs an ARTIFACT-LOCAL index while the loop is still running, so
    waiting for the caller's registration is too late -- the role's own results
    would have no index at the exact moment the basis is built from them. The
    caller still registers whatever the loop returns; registration is identity
    keyed and idempotent, so that stays a no-op backstop against any append here
    that forgets to call this.
    """

    if registrar is not None:
        registrar.register(result)
    return result


def p36_role_evidence_basis(
    *,
    role_name: str,
    role_results: tuple[ToolResult, ...],
    offered: dict[str, N4OfferedFact],
    registrar: _P36ToolResultRegistrar,
) -> P36N4RoleEvidenceBasisBuild | None:
    """Build the run-owned basis from the EXACT registry used for this request.

    The served subset is this role's registered results by artifact-local index. A
    computed-but-unserved result never enters it: role_results is what built the
    envelope the model saw, so nothing the role was not shown can point into it.
    """

    if role_name not in P36_N4_ANALYST_ROLES:
        return None
    served: list[int] = []
    for result in role_results:
        if result.role_name != role_name:
            continue
        index = registrar.index_of(result)
        if index is not None and index not in served:
            served.append(index)
    served_indices = tuple(served)
    entries = tuple(
        P36N4OfferedRegistryEntry(
            role_name=role_name,  # type: ignore[arg-type]
            tool_name=fact.tool_name,
            tool_result_index=index,
            fact_key=fact.fact_key,
            slot_id=fact.slot_id,
        )
        for fact in offered.values()
        for index in (_p36_index_for_fact(fact, role_results, registrar.index_of),)
        if index is not None and index in served_indices
    )
    return build_n4_role_evidence_basis(
        role_name=role_name,  # type: ignore[arg-type]
        offered_registry=entries,
        served_tool_result_indices=served_indices,
        tool_results=registrar.frozen_tool_results(),
    )


def _p36_served_role_results(
    role_results: tuple[ToolResult, ...],
    basis: SavedN4RoleEvidenceBasisRead | None,
    registrar: _P36ToolResultRegistrar | None,
) -> tuple[ToolResult, ...]:
    """Project the exact live role results named by the run-owned basis.

    The basis stores artifact-local indices, while the composer receives the
    original objects so it can render their existing deterministic rows. Mapping
    through the registrar preserves both identities without reconstructing the
    basis or choosing results by tool name.
    """

    if basis is None or registrar is None:
        return role_results
    by_index = {
        index: result
        for result in role_results
        if (index := registrar.index_of(result)) is not None
    }
    return tuple(by_index[index] for index in basis.served_tool_result_indices if index in by_index)


def _p36_identity_unique_role_results(role_results: tuple[ToolResult, ...]) -> tuple[ToolResult, ...]:
    """Collapse repeated references to one frozen object without merging copies.

    A seeded calculation can be returned by the deterministic prefix and then
    encountered again when a provider asks for that same calculation. The runner
    keeps both tuple positions for its audit trail, but the fact resolver must not
    call one object two live instances. Distinct equal-looking objects remain
    separate and continue to fail the existing multiply-resolved guard.
    """

    seen: set[int] = set()
    unique: list[ToolResult] = []
    for result in role_results:
        identity = id(result)
        if identity in seen:
            continue
        seen.add(identity)
        unique.append(result)
    return tuple(unique)


def _p36_reuse_existing_calculation_result(
    role_results: tuple[ToolResult, ...],
    request: ToolRequest,
) -> ToolResult | None:
    """Reuse the already frozen calculation for an identical P36 request.

    The deterministic prefix is authoritative.  A model may still ask for one
    of those calculations during its bounded tool turn, but executing it again
    would create a second result object for one frozen identity and make the
    fact resolver report a false multiply-resolved conflict.  Distinct payloads
    claiming that identity remain fail-closed rather than position-selected.
    """

    if not request.tool_name.startswith("calc_"):
        return None
    invocation_args = tuple(sorted((str(key), str(value)) for key, value in request.args.items()))
    matches = tuple(
        result
        for result in role_results
        if result.role_name == request.requesting_role
        and result.tool_name == request.tool_name
        and p36_canonical_invocation_args(result) == invocation_args
    )
    if not matches:
        return None
    first = matches[0]
    if any(result != first for result in matches[1:]):
        raise ValueError("p36 calculation request has conflicting frozen results")
    return first


def _p36_risk_provider_request(
    role_results: tuple[ToolResult, ...],
    *,
    evidence_refs: tuple[str, ...],
    provider: LLMProvider,
    iteration: int,
    recovery_instruction: str | None = None,
) -> LLMProviderRequest:
    alias_registry = n4_role_request_alias_registry(role_results)
    envelopes = tuple(_prompt_tool_result_envelope(result, alias_registry) for result in role_results)
    messages = (
        LLMProviderMessage(role="system", content=P36_RISK_SYSTEM_PROMPT),
        LLMProviderMessage(
            role="user",
            content=repr(
                {
                    "iteration": iteration,
                    "allowed_evidence_refs": evidence_refs,
                    "tool_result_envelopes": envelopes,
                    "available_calculation_ids": tuple(P36_RISK_CALC_TOOL_IDS),
                    "response_contract": (
                        "Return either JSON object {'tool_requests': [{'tool_id': <approved calculation ID>, "
                        "'args': {}}]} or the final strict AnalystNote JSON object. Tool arguments are "
                        "supplied by the backend; always send an empty args object."
                    ),
                }
            ),
        ),
        *((LLMProviderMessage(role="user", content=recovery_instruction),) if recovery_instruction else ()),
    )
    return LLMProviderRequest(
        request_id=f"p36_risk_management_agent_iteration_{iteration}",
        role_name="risk_management_agent",
        messages=messages,
        provider=provider.provider_name,
        model=provider.model,
        prompt_version=P36_ROLE_PROMPT_VERSION,
        max_tokens=P36_ANALYST_MAX_TOKENS_PER_ITERATION,
        timeout_seconds=30,
        temperature=0.0,
        metadata={"runner_mode": LIVE_PROVIDER_MODE},
    )


def _parse_p36_risk_response(content: str) -> tuple[tuple[dict[str, object], ...], AnalystNote | None] | None:
    return _parse_p36_analyst_response(content)


def _validate_p36_risk_calc_request(
    raw_request: dict[str, object],
    *,
    registry: dict[str, ToolRegistryEntry],
) -> ToolRequest | None:
    if set(raw_request) != {"tool_id", "args"}:
        return None
    tool_id = raw_request.get("tool_id")
    args = raw_request.get("args")
    if not isinstance(tool_id, str):
        return None
    tool_name = P36_RISK_CALC_TOOL_IDS.get(tool_id)
    if tool_name is None:
        return None
    entry = registry.get(tool_name)
    if entry is None or not entry.allows_role("risk_management_agent"):
        return None
    if not isinstance(args, dict) or not all(isinstance(key, str) and isinstance(value, str) for key, value in args.items()):
        return None
    if any(any(character.isdigit() for character in value) for value in args.values()):
        return None
    if tool_name == "calc_exposure_delta":
        binding = _N4_ROLE_FUNCTION_EVIDENCE_BINDINGS[("risk_management_agent", "scope_coverage")]
        pinned_args = dict(binding.pinned_args)
        if args and dict(args) != pinned_args:
            return None
        args = pinned_args
    elif args:
        return None
    if tool_name == "calc_exposure_delta" and set(args) != {"scope_category"}:
        return None
    try:
        return ToolRequest(tool_name=tool_name, requesting_role="risk_management_agent", args=dict(args))
    except ValueError:
        return None


def _run_p36_public_role_loop(
    deterministic: RoleFindingSet,
    initial_results: tuple[ToolResult, ...],
    *,
    evidence: SavedEvidencePackageRead,
    registry: dict[str, ToolRegistryEntry],
    provider: LLMProvider,
    market_context: MarketContextExecutionContext,
    registrar: _P36ToolResultRegistrar | None = None,
    measurement: P36LiveRunMeasurementRecorder | None = None,
) -> tuple[RoleFindingSet, tuple[ToolResult, ...], tuple[ProviderRunMeta, ...]]:
    """Run one sequential, bounded public-analyst loop over frozen evidence."""

    role_name = deterministic.role_name
    if role_name not in P36_PUBLIC_ROLE_CALC_TOOL_IDS or deterministic.role_status == "skipped" or not deterministic.findings:
        return _k3_no_evidence(deterministic), (), ()
    # Track 3 requires a v2 calculation envelope. Guard BEFORE request
    # construction, not merely before complete(): a v1 result must cost zero
    # provider calls, expose no fact references, and never render prose claiming
    # the evidence was absent -- it may exist and merely lack slot identity.
    fact_contract_code = n4_track3_v1_precondition(initial_results)
    if fact_contract_code is not None:
        # fact_namespace_not_addressable: its OWN code, not a borrowed one. This
        # fires before anything is offered or submitted, so nothing about the fact
        # contract was violated -- the envelope was never eligible to participate.
        # It carries no cause because none exists to attribute, and the schema
        # invariant now requires exactly that. Deliberate; decided in review -- do
        # not simplify.
        #
        # Zero provider calls happen on this path, and the reader gets the existing
        # neutral unavailable treatment: no reference is exposed and nothing claims
        # the evidence was absent, because it may exist and merely lack slot
        # identity.
        return (
            _k3_note_withheld(
                deterministic,
                ANALYST_NOTE_STRUCTURE_FLAG,
                analyst_note_failure_code=fact_contract_code,
            ),
            (),
            (),
        )
    evidence_refs = _ordered_refs(_union_refs(deterministic.findings))
    if not evidence_refs:
        return _k3_no_evidence(deterministic), (), ()

    loop_results: list[ToolResult] = []
    provider_runs: list[ProviderRunMeta] = []
    latest_basis: SavedN4RoleEvidenceBasisRead | None = None

    def _final(finding_set: RoleFindingSet) -> RoleFindingSet:
        """Stamp the latest computed basis on ANY terminal finding.

        Every exit after a basis exists carries it -- ceiling, provider failure,
        incomplete response, parse failure, refusal, timeout, exhaustion, and the
        accepted note alike. One helper rather than one attachment per return,
        because a return added later cannot remember a rule it never saw. An exit
        that fires before a basis is addressable keeps None, which is honest:
        there was nothing to describe.
        """

        if latest_basis is None or finding_set.evidence_basis is not None:
            return finding_set
        return replace(finding_set, evidence_basis=latest_basis)

    consecutive_refusals = 0
    reserved_tokens = 0
    recovery_instruction: str | None = None
    started_at = monotonic()
    for iteration in range(1, P36_PUBLIC_MAX_PROVIDER_CALLS + 1):
        if monotonic() - started_at > P36_PUBLIC_WALL_CLOCK_SECONDS:
            return _final(_live_provider_fallback(deterministic, "unavailable")), tuple(loop_results), tuple(provider_runs)
        role_results = (*initial_results, *loop_results)
        fetch_only = registrar is not None and p36_requires_calculation_turn(
            fetchable_calculation_ids=p36_authorized_fetchable_calculation_ids(role_name, registry=registry),
            role_results=role_results,
            iteration=iteration,
            max_provider_calls=P36_PUBLIC_MAX_PROVIDER_CALLS,
        )
        # Computed even on a fetch-only turn. That turn ignores the no_evidence
        # OUTCOME -- the role has not been served anything yet, so an empty basis
        # there means "not yet", not "never" -- but the basis still describes what
        # was served, and every exit from this point carries it.
        offered_facts = (
            None
            if registrar is None
            else n4_offered_facts(role_name, role_results, n4_role_request_alias_registry(role_results))
        )
        basis_build = (
            None
            if registrar is None
            else p36_role_evidence_basis(
                role_name=role_name,
                role_results=role_results,
                offered=offered_facts or {},
                registrar=registrar,
            )
        )
        if basis_build is not None and basis_build.basis is not None:
            latest_basis = basis_build.basis
        if not fetch_only and basis_build is not None and basis_build.outcome == "no_evidence":
            # BEFORE dispatch. A role with no offerable required function cannot
            # produce a grounded note, and asking it to try buys one more turn of
            # provider-authored status prose -- the output this slice exists to
            # remove. The basis is frozen on the no_evidence outcome too: a reader
            # of the artifact should be able to see WHICH functions had no anchor,
            # not merely that the role produced nothing.
            return (
                replace(_k3_no_evidence(deterministic), evidence_basis=basis_build.basis),
                tuple(loop_results),
                tuple(provider_runs),
            )
        current_basis = basis_build.basis if basis_build is not None else None
        required_functions = current_basis.required_functions if current_basis is not None else None
        served_role_results = _p36_served_role_results(role_results, current_basis, registrar)
        request: LLMProviderRequest | None = None
        # The turn holds this iteration's provider run until its KIND is known, so
        # the attempt index is final when the run is constructed and no frozen
        # record is ever rewritten.
        turn = _AnalystProviderTurn()
        attempt_index: int | None = None
        try:
            request = _p36_public_provider_request(
                role_name,
                role_results,
                evidence_refs=evidence_refs,
                provider=provider,
                iteration=iteration,
                recovery_instruction=recovery_instruction,
            )
            recovery_instruction = None
            reserved_tokens += request.max_tokens
            if reserved_tokens > P36_PUBLIC_TOKEN_CEILING:
                return _final(_live_provider_fallback(deterministic, "safety_fallback")), tuple(loop_results), tuple(provider_runs)
            # Held BEFORE the call so a pre-response timeout still has the request
            # the backend constructed.
            turn.request = request
            response_payload = _provider_response_payload(provider.complete(request))
            turn.response_payload = response_payload
            status = str(response_payload.get("status") or "failed")
            if status != "ok":
                attempt_index = turn.freeze_note_attempt(provider_runs, measurement, role_name)
                _record_attempt_measurement(
                    measurement,
                    role_name,
                    attempt_index,
                    p36_measurement_provider_status_code(status),
                    counts=_n4_attempt_reference_counts(role_name, role_results, None, accepted=False),
                )
                return _final(_live_provider_fallback(deterministic, "unavailable")), tuple(loop_results), tuple(provider_runs)
            if response_payload.get("finish_reason") == "length":
                attempt_index = turn.freeze_note_attempt(provider_runs, measurement, role_name)
                _record_attempt_measurement(
                    measurement,
                    role_name,
                    attempt_index,
                    "note_incomplete_response",
                    counts=_n4_attempt_reference_counts(role_name, role_results, None, accepted=False),
                )
                return _final(_k3_incomplete_response(deterministic)), tuple(loop_results), tuple(provider_runs)
            tool_requests, note, parse_failure, parse_cause = _parse_p36_analyst_response_with_failure(
                str(response_payload.get("content_markdown") or "").strip()
            )
            if parse_failure == _N4_FACT_CONTRACT_WITHHELD_CODE and parse_cause is not None:
                # Contract 7: no provider re-ask for a fact-contract failure.
                attempt_index = turn.freeze_note_attempt(provider_runs, measurement, role_name)
                _record_attempt_measurement(
                    measurement,
                    role_name,
                    attempt_index,
                    _N4_FACT_CONTRACT_WITHHELD_CODE,
                    counts=_n4_attempt_reference_counts(role_name, role_results, note, accepted=False),
                    causes=((parse_cause, 1),),
                )
                withheld, _code = _n4_fact_contract_withheld(deterministic, parse_cause)
                return _final(withheld), tuple(loop_results), tuple(provider_runs)
            if parse_failure is not None:
                attempt_index = turn.freeze_note_attempt(provider_runs, measurement, role_name)
                _record_attempt_measurement(
                    measurement,
                    role_name,
                    attempt_index,
                    parse_failure,
                    counts=_n4_attempt_reference_counts(role_name, role_results, note, accepted=False),
                )
                build_analyst_note_diagnostic(
                    role_name=role_name,
                    attempt_index=iteration,
                    outcome_code=parse_failure,
                    sub_rule_id=parse_failure,
                    note=None,
                    composed_projected_words=None,
                    window=None,
                    provider_status=status,
                    provider_finish_reason=response_payload.get("finish_reason"),
                )
                if iteration < P36_PUBLIC_MAX_PROVIDER_CALLS:
                    recovery_instruction = _N4_RECOVERY_INSTRUCTIONS[parse_failure]
                    continue
                return (
                    _final(
                        _k3_note_withheld(
                            deterministic,
                            ANALYST_NOTE_STRUCTURE_FLAG,
                            analyst_note_failure_code=parse_failure,
                        )
                    ),
                    tuple(loop_results),
                    tuple(provider_runs),
                )
            if note is not None:
                attempt_index = turn.freeze_note_attempt(provider_runs, measurement, role_name)
                completed, recovery_code = _complete_k3_analyst_note_with_outcome(
                    deterministic,
                    note,
                    role_results,
                    required_functions=required_functions,
                    offered_facts=offered_facts,
                    served_role_results=served_role_results,
                )
                # Every new-path finding set carries its basis, accepted or not.
                # Attached once here so each downstream return carries it rather
                # than each return remembering to.
                if basis_build is not None and basis_build.basis is not None:
                    completed = replace(completed, evidence_basis=basis_build.basis)
                _record_note_attempt_measurement(
                    measurement,
                    role_name,
                    attempt_index,
                    completed=completed,
                    recovery_code=recovery_code,
                    counts=_n4_attempt_reference_counts(
                        role_name,
                        role_results,
                        note,
                        accepted=completed.analysis_status == "accepted",
                    ),
                )
                if recovery_code == _N4_FACT_CONTRACT_WITHHELD_CODE:
                    # Contract 7: no provider re-ask for a fact-contract failure.
                    # The model would retry against the same offered set with no
                    # new information, and the retry is how an ungrounded second
                    # attempt gets accepted in place of a grounded first one. The
                    # completed result already carries its attributed cause.
                    return _final(completed), tuple(loop_results), tuple(provider_runs)
                if recovery_code is not None and iteration < P36_PUBLIC_MAX_PROVIDER_CALLS:
                    recovery_instruction = _N4_RECOVERY_INSTRUCTIONS[recovery_code]
                    continue
                return (
                    _final(completed),
                    tuple(loop_results),
                    tuple(provider_runs),
                )
            turn.freeze_calculation_turn(provider_runs)
            if iteration == P36_PUBLIC_MAX_PROVIDER_CALLS:
                return _final(_live_provider_fallback(deterministic, "safety_fallback")), tuple(loop_results), tuple(provider_runs)
            executed = 0
            for raw_request in tool_requests:
                if len(loop_results) >= P36_PUBLIC_MAX_TOOL_REQUESTS:
                    return _final(_live_provider_fallback(deterministic, "safety_fallback")), tuple(loop_results), tuple(provider_runs)
                validated = _validate_p36_public_calc_request(raw_request, role_name=role_name, registry=registry)
                if validated is None:
                    loop_results.append(_p36_keep(registrar=registrar, result=blocked_tool_result(tool_name="calc_request_refused", role_name=role_name, evidence_tier="public")))
                    continue
                if validated.tool_name in P36_PUBLIC_DORMANT_CALC_TOOLS:
                    # The SHARED envelope: V2 and value-free. The local copy this
                    # replaces stamped the bare P36_CALC_TOOL_CONTRACT_VERSION
                    # alias, which resolves to V1 -- so a dormant result reached
                    # the artifact at a version the offer seam then refused, and
                    # the reason read as a version problem rather than as source
                    # rights. Same refusal, stated as what it is.
                    loop_results.append(
                        _p36_keep(
                            registrar=registrar,
                            result=p36_dormant_rights_result(
                                tool_name=validated.tool_name,
                                role_name=role_name,  # type: ignore[arg-type]
                            ),
                        )
                    )
                else:
                    existing = _p36_reuse_existing_calculation_result(
                        (*role_results, *loop_results), validated
                    ) if registrar is not None else None
                    loop_results.append(
                        _p36_keep(
                            registrar=registrar,
                            result=(
                                existing
                                if existing is not None
                                else execute_tool_request(
                                    validated,
                                    evidence=evidence,
                                    registry=registry,
                                    market_context=market_context,
                                    contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
                                )
                            ),
                        )
                    )
                executed += 1
            consecutive_refusals = consecutive_refusals + 1 if executed == 0 else 0
            if consecutive_refusals >= 2:
                return _final(_live_provider_fallback(deterministic, "safety_fallback")), tuple(loop_results), tuple(provider_runs)
        except TimeoutError:
            # MEASURE-2 4.4 option B, identical to the risk loop: one static
            # request-backed provider run and one attempt joined to it.
            _record_attempt_measurement(
                measurement,
                role_name,
                turn.freeze_timeout(provider_runs, measurement, role_name),
                "provider_timeout",
                counts=_n4_attempt_reference_counts(role_name, role_results, None, accepted=False),
            )
            return _final(_live_provider_fallback(deterministic, "provider_timeout")), tuple(loop_results), tuple(provider_runs)
        except (TypeError, ValueError, AttributeError, json.JSONDecodeError):
            # Response formatting, not provider capacity: 4.5 keeps them in separate
            # populations so neither is read as the other.
            _record_attempt_measurement(
                measurement,
                role_name,
                turn.freeze_note_attempt(provider_runs, measurement, role_name),
                "invalid_response",
                counts=_n4_attempt_reference_counts(role_name, role_results, None, accepted=False),
            )
            return _final(_live_provider_fallback(
                deterministic,
                "safety_fallback",
                eval_flag="live_provider_validation_failed",
            )), tuple(loop_results), tuple(provider_runs)
    return _final(_live_provider_fallback(deterministic, "safety_fallback")), tuple(loop_results), tuple(provider_runs)


def _p36_public_provider_request(
    role_name: str,
    role_results: tuple[ToolResult, ...],
    *,
    evidence_refs: tuple[str, ...],
    provider: LLMProvider,
    iteration: int,
    recovery_instruction: str | None = None,
) -> LLMProviderRequest:
    try:
        system_prompt = P36_PUBLIC_SYSTEM_PROMPTS[role_name]
        calculation_ids = tuple(P36_PUBLIC_ROLE_CALC_TOOL_IDS[role_name])
    except KeyError as exc:
        raise ValueError(f"unmapped p36 public role: {role_name}") from exc
    alias_registry = n4_role_request_alias_registry(role_results)
    envelopes = tuple(_prompt_tool_result_envelope(result, alias_registry) for result in role_results)
    messages = (
        LLMProviderMessage(role="system", content=system_prompt),
        LLMProviderMessage(
            role="user",
            content=repr(
                {
                    "iteration": iteration,
                    "allowed_evidence_refs": evidence_refs,
                    "tool_result_envelopes": envelopes,
                    "available_calculation_ids": calculation_ids,
                    "response_contract": (
                        "Return either JSON object {'tool_requests': [{'tool_id': <approved calculation ID>, "
                        "'args': {}}]} or the final strict AnalystNote JSON object. Tool arguments must be empty."
                    ),
                }
            ),
        ),
        *((LLMProviderMessage(role="user", content=recovery_instruction),) if recovery_instruction else ()),
    )
    return LLMProviderRequest(
        request_id=f"p36_{role_name}_iteration_{iteration}",
        role_name=role_name,  # type: ignore[arg-type]
        messages=messages,
        provider=provider.provider_name,
        model=provider.model,
        prompt_version=P36_ROLE_PROMPT_VERSION,
        max_tokens=P36_ANALYST_MAX_TOKENS_PER_ITERATION,
        timeout_seconds=30,
        temperature=0.0,
        metadata={"runner_mode": LIVE_PROVIDER_MODE},
    )


def _parse_p36_public_response(
    role_name: str,
    content: str,
) -> tuple[tuple[dict[str, object], ...], AnalystNote | None] | None:
    del role_name
    return _parse_p36_analyst_response(content)


def _parse_p36_analyst_response(content: str) -> tuple[tuple[dict[str, object], ...], AnalystNote | None] | None:
    """Parse one mediated calc request or the exact K3 AnalystNote shape."""

    tool_requests, note, failure, _cause = _parse_p36_analyst_response_with_failure(content)
    return None if failure is not None else (tool_requests, note)


def _parse_p36_analyst_response_with_failure(
    content: str,
) -> tuple[tuple[dict[str, object], ...], AnalystNote | None, str | None, str | None]:
    """Return mediated requests, a parsed note, a closed failure, and its cause.

    The fourth element is set only for note_fact_contract. It is carried rather
    than re-derived because 7.1 requires an ATTRIBUTED cause: the code alone
    cannot say whether the reference list was malformed or carried a duplicate,
    and guessing would put a fabricated cause in the frozen audit record.
    """

    if not content:
        return (), None, "note_unparseable", None
    parsed, failure_code = extract_one_object(content)
    if parsed is None:
        return (), None, failure_code or "note_unparseable", None
    if set(parsed) == {"tool_requests"}:
        requests = parsed.get("tool_requests")
        if isinstance(requests, list) and requests and all(isinstance(item, dict) for item in requests):
            return tuple(requests), None, None, None
        return (), None, "note_unparseable", None
    parsed_note = parse_analyst_note_diagnostic(json.dumps(parsed, separators=(",", ":")))
    return (), parsed_note.note, parsed_note.failure_code, parsed_note.fact_contract_cause


def _complete_k3_analyst_note(
    deterministic: RoleFindingSet,
    note: AnalystNote,
    role_results: tuple[ToolResult, ...],
) -> RoleFindingSet:
    """Validate and compose one fact-free AnalystNote into the frozen section."""

    return _complete_k3_analyst_note_with_outcome(deterministic, note, role_results)[0]


def _complete_k3_analyst_note_with_outcome(
    deterministic: RoleFindingSet,
    note: AnalystNote,
    role_results: tuple[ToolResult, ...],
    *,
    required_functions: tuple[str, ...] | None = None,
    offered_facts: dict[str, N4OfferedFact] | None = None,
    served_role_results: tuple[ToolResult, ...] | None = None,
) -> tuple[RoleFindingSet, str | None]:
    """Complete a note or return its closed re-ask reason without exposing prose."""

    if note.atoms:
        return _complete_n4_analyst_atoms(
            deterministic,
            note.atoms,
            role_results,
            offered_facts=offered_facts,
            required_functions=required_functions,
            served_role_results=served_role_results,
        )

    flag, recovery_code = validate_analyst_note_diagnostic(
        note,
        frozen_symbol=_k3_frozen_symbol(role_results),
    )
    if flag is not None:
        return _k3_note_withheld(
            deterministic,
            flag,
            analyst_note_failure_code=recovery_code,
        ), recovery_code
    markdown = _compose_k3_analyst_section(
        deterministic.role_name,
        note,
        role_results,
        served_role_results=served_role_results,
    )
    if not _k3_composed_length_is_valid(deterministic.role_name, markdown):
        recovery_code = _k3_length_recovery_code(deterministic.role_name, markdown)
        return _k3_note_withheld(
            deterministic,
            ANALYST_NOTE_STRUCTURE_FLAG,
            analyst_note_failure_code=recovery_code,
        ), recovery_code
    flag = (
        validate_p36_risk_analysis_section(markdown=markdown, role_results=role_results)
        if deterministic.role_name == "risk_management_agent"
        else validate_p36_public_analysis_section(
            role_name=deterministic.role_name,
            markdown=markdown,
            role_results=role_results,
            served_role_results=served_role_results,
        )
    )
    if flag is not None:
        return _k3_note_withheld(deterministic, flag), None
    return RoleFindingSet(
        role_name=deterministic.role_name,
        role_status="completed",
        findings=deterministic.findings,
        warning_codes=tuple(dict.fromkeys((*deterministic.warning_codes, "live_provider_reasoning_used"))),
        live_report_markdown=markdown,
        analysis_status="accepted",
    ), None


_N4_FUNCTION_DISPLAY_LABELS: dict[str, str] = {
    "scope_coverage": "Saved scope coverage",
    "input_vintage": "Input freshness",
    "dominant_limitation": "Primary limitation",
    "verification": "Verification context",
    "structure_shape": "Position structure",
    "concentration_context": "Concentration context",
    "window_adequacy": "Window coverage",
    "recency_against_review": "Review recency",
    "range_context": "Range context",
    "volatility_context": "Volatility context",
    "record_coverage": "Record coverage",
    "record_recency": "Record recency",
    "profile_statement_relation": "Profile and statement coverage",
    "record_composition": "Record composition",
    "record_absence": "Record availability",
    "timing_against_review": "Review timing",
}
_N4_RESULT_DISPLAY_STATUSES: dict[str, str] = {
    "available": "available",
    "limited": "limited",
    "not_available": "unavailable",
    "not_reviewed": "not reviewed",
    "not_applicable": "not applicable",
}


@dataclass(frozen=True)
class _N4EvidenceBinding:
    tool_name: str
    fact_keys: tuple[str, ...]
    pinned_args: tuple[tuple[str, str], ...] = ()


# The atom text never participates in this routing. Each (role, function) has
# one fixed, same-role result subset, ordered only by this reviewed backend map.
_N4_ROLE_FUNCTION_EVIDENCE_BINDINGS: dict[tuple[str, str], _N4EvidenceBinding] = {
    # Risk: the backend pins the exposure dimension instead of accepting a
    # model-selected scope category for the N4 evidence path.
    ("risk_management_agent", "scope_coverage"): _N4EvidenceBinding(
        "calc_exposure_delta",
        ("bucket_label", "before_value", "before_percent", "after_value", "after_percent"),
        (("scope_category", "industry"),),
    ),
    ("risk_management_agent", "input_vintage"): _N4EvidenceBinding(
        "calc_freshness_inventory", ("freshness_inventory_item", "humanized_recency_label")
    ),
    ("risk_management_agent", "verification"): _N4EvidenceBinding(
        "calc_cash_impact", ("cash_after_value", "cash_consumption_percent", "cash_before_value", "trade_cash_delta_value")
    ),
    ("risk_management_agent", "dominant_limitation"): _N4EvidenceBinding(
        "calc_concentration_metrics", ("position_count",)
    ),
    ("risk_management_agent", "structure_shape"): _N4EvidenceBinding(
        "calc_exposure_delta", ("trade_delta_value",), (("scope_category", "industry"),)
    ),
    ("risk_management_agent", "concentration_context"): _N4EvidenceBinding(
        "calc_concentration_metrics", ("largest_single_name_percent", "largest_single_name_value", "top_three_percent")
    ),
    ("technical_analyst", "window_adequacy"): _N4EvidenceBinding(
        "calc_return_windows",
        ("return_one_week_percent", "return_one_month_percent", "return_three_month_percent", "return_six_month_percent", "return_one_year_percent"),
    ),
    ("technical_analyst", "recency_against_review"): _N4EvidenceBinding(
        "calc_freshness_inventory", ("freshness_inventory_item", "humanized_recency_label")
    ),
    ("technical_analyst", "dominant_limitation"): _N4EvidenceBinding(
        "calc_drawdown_stats", ("maximum_drawdown_percent", "drawdown_peak_date", "drawdown_trough_date")
    ),
    ("technical_analyst", "verification"): _N4EvidenceBinding(
        "calc_ma_relationships", ("close_vs_sma_fifty", "sma_fifty", "close_vs_sma_two_hundred", "sma_two_hundred")
    ),
    ("technical_analyst", "range_context"): _N4EvidenceBinding(
        "calc_price_range_position", ("range_position_percent", "range_latest_close", "range_high", "range_low")
    ),
    ("technical_analyst", "volatility_context"): _N4EvidenceBinding(
        "calc_volatility_stats", ("annualized_volatility_percent", "volatility_return_count")
    ),
    ("fundamentals_analyst", "record_coverage"): _N4EvidenceBinding(
        "calc_period_change", ("statement_metric_label", "statement_current_value", "statement_prior_value")
    ),
    ("fundamentals_analyst", "record_recency"): _N4EvidenceBinding(
        "calc_period_change", ("statement_current_period", "statement_prior_period")
    ),
    ("fundamentals_analyst", "dominant_limitation"): _N4EvidenceBinding(
        "calc_freshness_inventory", ("dominant_limitation",)
    ),
    ("fundamentals_analyst", "verification"): _N4EvidenceBinding(
        "calc_period_change", ("statement_absolute_change", "statement_percent_change", "statement_change_direction")
    ),
    ("fundamentals_analyst", "profile_statement_relation"): _N4EvidenceBinding(
        "calc_financial_ratios", ("gross_margin_percent", "operating_margin_percent", "net_margin_percent", "free_cash_flow_margin_percent", "current_ratio")
    ),
    ("news_analyst", "record_composition"): _N4EvidenceBinding(
        "calc_event_window", ("event_date", "event_name", "event_recency_label")
    ),
    ("news_analyst", "record_absence"): _N4EvidenceBinding(
        "calc_macro_series_change", ("macro_series_label", "macro_current_value", "macro_change_direction", "macro_prior_value")
    ),
    ("news_analyst", "dominant_limitation"): _N4EvidenceBinding(
        "calc_freshness_inventory", ("dominant_limitation",)
    ),
    ("news_analyst", "verification"): _N4EvidenceBinding(
        "calc_event_window", ("event_date",)
    ),
    ("news_analyst", "timing_against_review"): _N4EvidenceBinding(
        "calc_event_window", ("event_timing_label", "event_recency_label")
    ),
}

_N4_SYNTHETIC_FACT_KEYS = frozenset({"availability_category", "freshness_category", "as_of_date"})
_N4_TOOL_VALUE_FACT_KEYS: dict[str, frozenset[str]] = {
    "calc_exposure_delta": frozenset({"bucket_label", "before_value", "before_percent", "trade_delta_value", "after_value", "after_percent"}),
    "calc_concentration_metrics": frozenset({"largest_single_name_percent", "largest_single_name_value", "top_three_percent", "position_count"}),
    "calc_cash_impact": frozenset({"cash_before_value", "cash_after_value", "trade_cash_delta_value", "cash_consumption_percent"}),
    "calc_price_range_position": frozenset({"range_position_percent", "range_latest_close", "range_high", "range_low", "range_window_start_date"}),
    "calc_return_windows": frozenset({"return_one_week_percent", "return_one_month_percent", "return_three_month_percent", "return_six_month_percent", "return_one_year_percent"}),
    "calc_drawdown_stats": frozenset({"maximum_drawdown_percent", "drawdown_peak_date", "drawdown_trough_date"}),
    "calc_volatility_stats": frozenset({"annualized_volatility_percent", "volatility_return_count"}),
    "calc_ma_relationships": frozenset({"close_vs_sma_fifty", "sma_fifty", "close_vs_sma_two_hundred", "sma_two_hundred"}),
    "calc_financial_ratios": frozenset({"gross_margin_percent", "operating_margin_percent", "net_margin_percent", "free_cash_flow_margin_percent", "current_ratio"}),
    "calc_period_change": frozenset({"statement_metric_label", "statement_current_value", "statement_prior_value", "statement_absolute_change", "statement_percent_change", "statement_change_direction", "statement_current_period", "statement_prior_period"}),
    "calc_macro_series_change": frozenset({"macro_series_label", "macro_current_value", "macro_prior_value", "macro_absolute_change", "macro_change_direction", "macro_current_observation", "macro_prior_observation"}),
    "calc_event_window": frozenset({"event_date", "event_name", "event_recency_label", "event_timing_label"}),
    "calc_freshness_inventory": frozenset(
        {"freshness_inventory_item", "humanized_recency_label", "dominant_limitation"}
    ),
}
_N4_CALC_EXEMPTIONS = frozenset({"calc_option_structure", "calc_scenario_exposure"})
# Presence classes. A key is CONDITIONAL when its emission depends on the data
# window even though the tool itself resolved; every other value key is ALWAYS.
# Declared once per tool so the anchor invariant and the generated boundary
# cases read from a single source.
_N4_TOOL_CONDITIONAL_FACT_KEYS: dict[str, frozenset[str]] = {
    "calc_return_windows": frozenset(
        {"return_one_month_percent", "return_three_month_percent", "return_six_month_percent", "return_one_year_percent"}
    ),
    "calc_ma_relationships": frozenset({"close_vs_sma_two_hundred", "sma_two_hundred"}),
    "calc_financial_ratios": frozenset(
        {"gross_margin_percent", "operating_margin_percent", "net_margin_percent", "free_cash_flow_margin_percent", "current_ratio"}
    ),
    "calc_event_window": frozenset({"event_name", "event_recency_label", "event_timing_label"}),
    "calc_freshness_inventory": frozenset({"humanized_recency_label"}),
}


def _n4_conditional_fact_keys(tool_name: str) -> frozenset[str]:
    return _N4_TOOL_CONDITIONAL_FACT_KEYS.get(tool_name, frozenset())


def n4_conditional_boundary_cases() -> tuple[tuple[str, str, str, str], ...]:
    """Generate one boundary case per bound CONDITIONAL key.

    Returns (role_name, function, tool_name, conditional_fact_key). Boundary
    coverage is derived from the presence-class declaration rather than from a
    hand-written threshold list, so a binding that adds a conditional key gains
    its boundary case automatically.
    """

    cases: list[tuple[str, str, str, str]] = []
    for (role_name, function), binding in _N4_ROLE_FUNCTION_EVIDENCE_BINDINGS.items():
        conditional = _n4_conditional_fact_keys(binding.tool_name)
        cases.extend(
            (role_name, function, binding.tool_name, fact_key)
            for fact_key in binding.fact_keys
            if fact_key in conditional
        )
    return tuple(cases)


def _validate_n4_evidence_bindings() -> None:
    expected = {
        (role_name, function)
        for role_name, functions in N4_ROLE_FUNCTIONS.items()
        for function in functions
    }
    actual = set(_N4_ROLE_FUNCTION_EVIDENCE_BINDINGS)
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        raise ValueError(f"N4 evidence binding coverage mismatch: missing={missing}, extra={extra}")

    registry = default_tool_registry()
    for (role_name, function), binding in _N4_ROLE_FUNCTION_EVIDENCE_BINDINGS.items():
        entry = registry.get(binding.tool_name)
        if entry is None or not entry.allows_role(role_name):
            raise ValueError(f"N4 binding tool is not callable by role: {role_name}/{function}")
        if not binding.fact_keys:
            raise ValueError(f"N4 binding has no fact keys: {role_name}/{function}")
        if binding.fact_keys[0] in _N4_SYNTHETIC_FACT_KEYS:
            raise ValueError(f"N4 binding uses metadata as anchor: {role_name}/{function}")
        value_keys = _N4_TOOL_VALUE_FACT_KEYS.get(binding.tool_name, frozenset())
        if not set(binding.fact_keys).issubset(value_keys):
            raise ValueError(f"N4 binding uses an unknown value key: {role_name}/{function}")
        if len(set(binding.fact_keys)) != len(binding.fact_keys):
            raise ValueError(f"N4 binding repeats a fact key: {role_name}/{function}")
        conditional = _n4_conditional_fact_keys(binding.tool_name)
        if not conditional.issubset(value_keys):
            raise ValueError(f"N4 conditional declaration names an unknown value key: {binding.tool_name}")
        # The anchor leads, and for a required function it must be an ALWAYS
        # key: the renderer emits in map order, so the lead row is what the
        # section stands on when every conditional key is absent.
        if function in N4_REQUIRED_ROLE_FUNCTIONS.get(role_name, frozenset()) and binding.fact_keys[0] in conditional:
            raise ValueError(f"N4 required binding anchors on a conditional key: {role_name}/{function}")

    for role_name in N4_ROLE_FUNCTIONS:
        callable_calcs = {
            entry.tool_name
            for entry in registry.values()
            if entry.tool_name in P36_CALC_TOOL_NAMES and entry.allows_role(role_name)
        }
        bound_calcs = {
            binding.tool_name
            for (bound_role, _), binding in _N4_ROLE_FUNCTION_EVIDENCE_BINDINGS.items()
            if bound_role == role_name
        }
        missing = callable_calcs - bound_calcs - _N4_CALC_EXEMPTIONS
        if missing:
            raise ValueError(f"N4 calculation tools are unbound for {role_name}: {sorted(missing)}")


_validate_n4_evidence_bindings()


def _n4_fact_contract_withheld(
    deterministic: RoleFindingSet,
    cause: str,
    frozen_atom_outcomes: tuple[tuple[str, str, str], ...] = (),
) -> tuple[RoleFindingSet, str]:
    """Withhold the COMPLETE note under note_fact_contract with its cause frozen.

    The whole note goes, not the offending atom: a note that silently drops the
    atom whose fact failed still reads as a complete analysis, and the reader has
    no way to know a grounded claim was removed. There is no provider re-ask for
    this cause and no fallback to ungrounded model text.

    The reader receives the existing neutral unavailable treatment and must NOT be
    told evidence was absent -- the evidence may exist and the reference contract
    may have failed instead.
    """

    withheld = _k3_note_withheld(
        deterministic,
        ANALYST_NOTE_STRUCTURE_FLAG,
        analyst_note_failure_code=_N4_FACT_CONTRACT_WITHHELD_CODE,
        analyst_atom_outcomes=frozen_atom_outcomes,
    )
    return (
        replace(withheld, fact_contract_failure_counts=({"cause": cause, "count": 1},)),
        _N4_FACT_CONTRACT_WITHHELD_CODE,
    )


def _complete_n4_analyst_atoms(
    deterministic: RoleFindingSet,
    atoms: tuple[AnalystAtom, ...],
    role_results: tuple[ToolResult, ...],
    offered_facts: dict[str, N4OfferedFact] | None = None,
    required_functions: tuple[str, ...] | None = None,
    served_role_results: tuple[ToolResult, ...] | None = None,
) -> tuple[RoleFindingSet, str | None]:
    """Compose retained, same-role atoms without changing the downstream gates."""

    role_name = deterministic.role_name
    recovery_code = check_n4_redundancy_floor(
        atoms,
        role_name=role_name,
        required_functions=required_functions,
    )
    if recovery_code is not None:
        return (
            _k3_note_withheld(
                deterministic,
                ANALYST_NOTE_STRUCTURE_FLAG,
                analyst_note_failure_code=recovery_code,
            ),
            recovery_code,
        )
    retained, atom_outcomes = validate_n4_atoms(
        atoms,
        role_name=role_name,
        frozen_symbol=_k3_frozen_symbol(role_results),
    )
    required = (
        frozenset(required_functions)
        if required_functions is not None
        else N4_REQUIRED_ROLE_FUNCTIONS.get(role_name, frozenset())
    )
    frozen_atom_outcomes = tuple(
        (outcome.function, outcome.claim_type, outcome.outcome_code)
        for outcome in atom_outcomes
    )
    if not retained or not required <= {atom.function for atom in retained}:
        failed_required = next(
            (
                outcome.outcome_code
                for outcome in atom_outcomes
                if outcome.function in required and outcome.outcome_code != "accepted"
            ),
            "note_field_empty",
        )
        return (
            _k3_note_withheld(
                deterministic,
                ANALYST_NOTE_STRUCTURE_FLAG,
                analyst_note_failure_code=failed_required,
                analyst_atom_outcomes=frozen_atom_outcomes,
            ),
            failed_required,
        )
    # Fact contract runs on the RETAINED atoms, after atom-local validation and
    # before composition: an atom that failed its own gates never had its
    # references honoured, so attributing a fact-contract cause to it would freeze
    # a cause for a claim that was already gone.
    fact_role_results = _p36_identity_unique_role_results(role_results)
    resolved_by_atom, fact_cause = n4_validate_atom_fact_contract(
        role_name,
        retained,
        fact_role_results,
        offered_facts,
        required_functions=required_functions,
    )
    if fact_cause is not None:
        return _n4_fact_contract_withheld(deterministic, fact_cause, frozen_atom_outcomes)
    if required_functions is not None:
        grounded_functions = {
            atom.function
            for index, atom in enumerate(retained)
            if atom.claim_type == "evidential"
            and resolved_by_atom is not None
            and resolved_by_atom.get(f"{index}:{atom.function}")
        }
        if not set(required).issubset(grounded_functions):
            return (
                _k3_note_withheld(
                    deterministic,
                    ANALYST_NOTE_STRUCTURE_FLAG,
                    analyst_note_failure_code="note_field_empty",
                    analyst_atom_outcomes=frozen_atom_outcomes,
                ),
                "note_field_empty",
            )
    markdown = _compose_n4_analyst_section(
        role_name,
        retained,
        role_results,
        served_role_results=served_role_results,
    )
    consumption_cause = n4_fact_consumption_cause(role_name, retained, resolved_by_atom or {}, markdown)
    if consumption_cause is not None:
        return _n4_fact_contract_withheld(deterministic, consumption_cause, frozen_atom_outcomes)
    if not _k3_composed_length_is_valid(role_name, markdown):
        recovery_code = _k3_length_recovery_code(role_name, markdown)
        return (
            _k3_note_withheld(
                deterministic,
                ANALYST_NOTE_STRUCTURE_FLAG,
                analyst_note_failure_code=recovery_code,
                analyst_atom_outcomes=frozen_atom_outcomes,
            ),
            recovery_code,
        )
    flag = (
        validate_p36_risk_analysis_section(markdown=markdown, role_results=role_results)
        if role_name == "risk_management_agent"
        else validate_p36_public_analysis_section(
            role_name=role_name,
            markdown=markdown,
            role_results=role_results,
            served_role_results=served_role_results,
        )
    )
    if flag is not None:
        return _k3_note_withheld(
            deterministic,
            flag,
            analyst_atom_outcomes=frozen_atom_outcomes,
        ), None
    return (
        RoleFindingSet(
            role_name=role_name,
            role_status="completed",
            findings=deterministic.findings,
            warning_codes=tuple(dict.fromkeys((*deterministic.warning_codes, "live_provider_reasoning_used"))),
            live_report_markdown=markdown,
            analysis_status="accepted",
            analyst_atom_outcomes=frozen_atom_outcomes,
        ),
        None,
    )


# Which content heading each function's prose belongs under, as an index into
# the role's content headings. Without this every sentence lands after the last
# heading, so a reader sees the earlier headings rendered empty above a single
# undifferentiated block. The heading SET and its order are unchanged; only
# placement of prose within it changes.
_N4_FUNCTION_SECTION_INDEX: dict[tuple[str, str], int] = {
    ("risk_management_agent", "scope_coverage"): 0,
    ("risk_management_agent", "structure_shape"): 0,
    ("risk_management_agent", "concentration_context"): 1,
    ("risk_management_agent", "verification"): 1,
    ("risk_management_agent", "input_vintage"): 2,
    ("risk_management_agent", "dominant_limitation"): 2,
    ("technical_analyst", "range_context"): 0,
    ("technical_analyst", "window_adequacy"): 0,
    ("technical_analyst", "verification"): 0,
    ("technical_analyst", "volatility_context"): 1,
    ("technical_analyst", "dominant_limitation"): 2,
    ("technical_analyst", "recency_against_review"): 2,
    ("fundamentals_analyst", "record_coverage"): 0,
    ("fundamentals_analyst", "verification"): 0,
    ("fundamentals_analyst", "profile_statement_relation"): 0,
    ("fundamentals_analyst", "record_recency"): 1,
    ("fundamentals_analyst", "dominant_limitation"): 1,
    ("news_analyst", "record_composition"): 0,
    ("news_analyst", "record_absence"): 0,
    ("news_analyst", "verification"): 0,
    ("news_analyst", "timing_against_review"): 1,
    ("news_analyst", "dominant_limitation"): 1,
}


# Track 3a fact-reference primitives.
#
# The inline-sentinel design ({{...}} spans placed in model text, then masked
# before validation and substituted after) is SUPERSEDED by the ratified response
# contract. References are now immutable atom metadata in a separate
# fact_references key, outside the text field entirely. That removes the
# laundering surface rather than defending it: there is no span to mask, so the
# no-facts family, the advice checks and the self-containment guard run on the
# model's unchanged prose, and nothing the model writes can be rewritten by the
# backend before validation sees it.
_N4_MAX_SENTENCES_PER_FUNCTION = 2
# Track 3 requires a v2 calculation envelope. Its own closed code, NOT an alias
# of the structure flag: the audit trail has to distinguish "wrong envelope
# version" or "unresolved/ambiguous fact reference" from a structure failure.
# It must never be rendered as prose claiming the evidence was absent -- the
# evidence may exist and merely lack slot identity.
_N4_FACT_CONTRACT_WITHHELD_CODE = "note_fact_contract"
# STRUCTURAL PRECONDITION, not a fact-contract failure. The envelope has no
# eligible slot-addressable namespace, so the fact contract was never reachable --
# nothing was offered, nothing was submitted, and no cause in the fact-contract
# vocabulary describes it. It covers no provider, source, data, timeout, quota or
# environmental failure; each of those has its own code, and borrowing this one
# would say the namespace was unaddressable when the real cause was elsewhere.
_N4_FACT_NAMESPACE_NOT_ADDRESSABLE_CODE = "fact_namespace_not_addressable"


def n4_resolve_calculation_result(
    role_name: str,
    tool_name: str,
    pinned_args: tuple[tuple[str, str], ...],
    role_results: tuple[ToolResult, ...],
) -> ToolResult | None:
    """Resolve by (role_name, tool_name, canonical invocation_args).

    First-match on tool_name alone is positional: with the same tool invoked
    twice under different arguments it returns whichever landed first, so a
    binding pinned to one dimension could render another's values. Exact
    duplicate invocations are semantically identical deterministic calls and
    remain interchangeable; a different argument set is a distinct invocation and
    must never be shadowed.
    """

    expected = dict(pinned_args)
    fallback: ToolResult | None = None
    for candidate in role_results:
        if candidate.role_name != role_name or candidate.tool_name != tool_name:
            continue
        if candidate.contract_version != P36_CALC_TOOL_CONTRACT_VERSION_V2:
            # v1 carries no invocation identity; keep the historical first match
            # so frozen readback is unchanged.
            if fallback is None:
                fallback = candidate
            continue
        invocation_args = candidate.summary_payload.get("invocation_args")
        if not isinstance(invocation_args, dict):
            continue
        if {str(key): str(value) for key, value in invocation_args.items()} == expected:
            return candidate
    return fallback


def n4_track3_v1_precondition(role_results: tuple[ToolResult, ...]) -> str | None:
    """Track 3 requires a v2 calculation envelope. Fail closed BEFORE dispatch.

    Returns a closed outcome code when any calculation result on this path is
    still v1, so the caller makes no model call and exposes no fact references.
    The caller must not render evidence-absence prose for this: the evidence may
    exist and merely lack slot identity, and saying it was absent would be untrue
    about the source.
    """

    for result in role_results:
        if not result.tool_name.startswith("calc_"):
            continue
        if result.contract_version != P36_CALC_TOOL_CONTRACT_VERSION_V2:
            return _N4_FACT_NAMESPACE_NOT_ADDRESSABLE_CODE
    return None


def n4_model_facing_fact_refs(result: ToolResult) -> dict[str, str]:
    """Map internal slot_id -> opaque model-facing reference.

    Event slots carry the frozen normalized carrier alias in their discriminator.
    That alias is never placed in a model payload, reader projection, API
    response, diagnostic, warning, or log, so events receive a separate
    projection-local reference. Event aliases are RANDOM and artifact-local --
    not content-derived -- so ordering by slot_id is stable only within one
    artifact and its readback. That is exactly the scope of the identity it
    stands for: an event deliberately receives a fresh carrier in each
    independently constructed artifact so saved reviews cannot be correlated.
    """

    slot_ids = sorted(
        {
            row["slot_id"]
            for row in prompt_fact_labels_for_tool_result(result)
            if isinstance(row.get("slot_id"), str) and row["slot_id"]
        }
    )
    # An alias carries no fact key, no slot id, and no carrier value -- a reader
    # of the model payload learns only that two references differ.
    return {slot_id: f"F{index}" for index, slot_id in enumerate(slot_ids, start=1)}


# Contract 3.2: the exact ratified grammar. Anything else is malformed.
_N4_MODEL_FACT_REFERENCE_RE = re.compile(r"^C(?:[1-9]|1[0-5])I[1-9][0-9]*F[1-9][0-9]*$")
# Same grammar, unanchored, for scanning rendered output. A reference that
# survived substitution would sit inside a sentence, not alone in a field.
_N4_MODEL_FACT_REFERENCE_RE_INLINE = re.compile(r"\bC(?:[1-9]|1[0-5])I[1-9][0-9]*F[1-9][0-9]*\b")


def n4_resolve_model_fact_references(
    references: tuple[str, ...],
    alias_registry: dict[tuple[str, tuple[tuple[str, str], ...], str], str],
) -> tuple[dict[str, tuple[str, tuple[tuple[str, str], ...], str]] | None, str | None]:
    """Resolve every returned reference exactly once through the SAME registry.

    Unknown, malformed, duplicate, unresolved, or multiply resolved references
    all route to note_fact_contract. There is no v1 first-match fallback: a
    reference resolves through the registry that offered it, or not at all.
    """

    reverse: dict[str, list[tuple[str, tuple[tuple[str, str], ...], str]]] = {}
    for key, alias in alias_registry.items():
        reverse.setdefault(alias, []).append(key)

    resolved: dict[str, tuple[str, tuple[tuple[str, str], ...], str]] = {}
    for reference in references:
        if _N4_MODEL_FACT_REFERENCE_RE.fullmatch(reference) is None:
            return None, _N4_FACT_CONTRACT_WITHHELD_CODE
        if reference in resolved:
            return None, _N4_FACT_CONTRACT_WITHHELD_CODE
        matches = reverse.get(reference, ())
        if len(matches) != 1:
            return None, _N4_FACT_CONTRACT_WITHHELD_CODE
        resolved[reference] = matches[0]
    return resolved, None


@dataclass(frozen=True)
class N4OfferedFact:
    """One backend-owned fact offered to the model under an opaque reference."""

    value_ref: str
    role_name: str
    tool_name: str
    invocation_key: tuple[tuple[str, str], ...]
    slot_id: str
    fact_key: str
    display_label: str
    value: str

    def model_facing_row(self) -> dict[str, str]:
        """Contract 4: exactly these three keys reach the model. Nothing else."""

        return {"value_ref": self.value_ref, "display_label": self.display_label, "value": self.value}


def _n4_role_authorized_fact_keys(role_name: str) -> frozenset[str]:
    """Every fact key any function of this role may rest on."""

    return frozenset(
        fact_key
        for (bound_role, _function), binding in _N4_ROLE_FUNCTION_EVIDENCE_BINDINGS.items()
        if bound_role == role_name
        for fact_key in binding.fact_keys
    )


def n4_offered_facts(
    role_name: str,
    role_results: tuple[ToolResult, ...],
    alias_registry: dict[tuple[str, str, tuple[tuple[str, str], ...], str], str],
) -> dict[str, N4OfferedFact]:
    """The exact offered set for one role request, keyed by opaque reference.

    Contract 4. A row survives only if it is a v2 calculation slot, holds an
    allocated reference from the single complete role-request registry, rests on a
    fact key some function of THIS role is bound to, and carries a backend-owned
    display label and a validated value.

    The label gate is the load-bearing one. A row whose description the backend
    cannot stand behind is omitted entirely rather than offered unlabelled: the
    reference protects the provenance of the digit, and the label is the only
    thing protecting its description. Offering a real number with no description
    invites the model to supply one, which is the mislabeling failure arriving
    through the mechanism built to prevent it.
    """

    authorized_fact_keys = _n4_role_authorized_fact_keys(role_name)
    offered: dict[str, N4OfferedFact] = {}
    for result in role_results:
        if result.role_name != role_name or result.contract_version != P36_CALC_TOOL_CONTRACT_VERSION_V2:
            continue
        invocation_key = _p36_canonical_invocation_key(result)
        for row in p36_offerable_fact_rows(prompt_fact_labels_for_tool_result(result)):
            fact_key = row["fact_key"]
            if fact_key not in authorized_fact_keys:
                continue
            value_ref = alias_registry.get((role_name, result.tool_name, invocation_key, row["slot_id"]))
            if value_ref is None:
                continue
            value = row["value_label"]
            # THE OFFER BOUNDARY. Deliberate; decided in review -- do not
            # simplify. PUBLIC MARKET FACTS ARE OFFERED TO THE MODEL; PRIVATE
            # PORTFOLIO FACTS ARE COMPOSED DETERMINISTICALLY
            # AND NEVER LEAVE. The label is new payload text, so it faces the same
            # private-topic scanner the value already faced -- and when it trips,
            # the scanner is not an obstacle, it is naming a fact that must not go
            # to an external provider at all. {"cash before value", "12,340.00"}
            # would teach an external model the user's cash position; the value
            # alone was already the weaker link, not the safer one.
            #
            # So this is a deliberate, permanent boundary rather than a coverage
            # gap awaiting a reworded label. calc_cash_impact offers nothing here
            # and is rendered in full by the deterministic figures path, which
            # already owns it (deterministic_standalone.py:33 and :62).
            if find_forbidden_string_values(value) or find_forbidden_string_values(row["display_label"]):
                continue
            offered[value_ref] = N4OfferedFact(
                value_ref=value_ref,
                role_name=role_name,
                tool_name=result.tool_name,
                invocation_key=invocation_key,
                slot_id=row["slot_id"],
                fact_key=fact_key,
                display_label=row["display_label"],
                value=value,
            )
    return offered


def n4_authorized_atom_facts(
    role_name: str,
    atom: AnalystAtom,
    offered: dict[str, N4OfferedFact],
) -> tuple[tuple[N4OfferedFact, ...] | None, str | None]:
    """Validate one atom's references, returning its facts or the closed cause.

    Contract 5, in order. Each stage owns a distinct cause because 7.1 requires an
    ATTRIBUTED cause: a single generic code would make the frozen audit record say
    only that something failed, which is exactly what per-cause attribution exists
    to prevent.
    """

    if not atom.fact_references:
        return (), None

    seen: set[str] = set()
    resolved: list[N4OfferedFact] = []
    binding = _N4_ROLE_FUNCTION_EVIDENCE_BINDINGS.get((role_name, atom.function))
    for reference in atom.fact_references:
        # 1. Shape.
        if _N4_MODEL_FACT_REFERENCE_RE.fullmatch(reference) is None:
            # The one place a malformed reference is still in hand. The cause
            # reaches the carrier as "malformed", which says a rule failed but not
            # what the model wrote, and "close but not conforming" is unactionable
            # without the near-miss itself.
            log_malformed_fact_reference(role_name=role_name, reference=reference)
            return None, "malformed"
        # 2. Atom-local uniqueness. The parser already rejects this; repeated here
        # because this function is the boundary any future caller reaches first.
        if reference in seen:
            return None, "duplicate_within_atom"
        seen.add(reference)
        # 3. Offer.
        fact = offered.get(reference)
        if fact is None:
            return None, "unknown"
        # 5. Same-role ownership. Resolution may never reach another role's result.
        if fact.role_name != role_name:
            return None, "unauthorized"
        # 4. Authorization for THIS atom's function, not merely for the role.
        if binding is None or fact.tool_name != binding.tool_name or fact.fact_key not in binding.fact_keys:
            return None, "unauthorized"
        if binding.pinned_args and fact.invocation_key != tuple(sorted(binding.pinned_args)):
            return None, "unauthorized"
        resolved.append(fact)
    return tuple(resolved), None


def n4_reference_availability_cause(
    facts: tuple[N4OfferedFact, ...],
    role_results: tuple[ToolResult, ...],
) -> str | None:
    """Contract 5.6/5.7: exactly one live instance, still carrying label and value.

    Re-read from the frozen role results rather than trusting the offer, so a
    result that changed between offering and resolution fails closed instead of
    composing a value the request no longer supports.
    """

    for fact in facts:
        matches = [
            row
            for result in role_results
            if result.role_name == fact.role_name
            and result.tool_name == fact.tool_name
            and _p36_canonical_invocation_key(result) == fact.invocation_key
            for row in p36_offerable_fact_rows(prompt_fact_labels_for_tool_result(result))
            if row["slot_id"] == fact.slot_id
        ]
        if len(matches) > 1:
            return "multiply_resolved"
        if len(matches) != 1:
            return "unavailable_after_offer"
        row = matches[0]
        if row["display_label"] != fact.display_label or row["value_label"] != fact.value:
            return "unavailable_after_offer"
    return None


def n4_validate_atom_fact_contract(
    role_name: str,
    atoms: tuple[AnalystAtom, ...],
    role_results: tuple[ToolResult, ...],
    offered: dict[str, N4OfferedFact] | None = None,
    *,
    required_functions: tuple[str, ...] | None = None,
) -> tuple[dict[str, tuple[N4OfferedFact, ...]] | None, str | None]:
    """Validate every atom's references against the offered set for this request.

    Returns the per-atom resolved facts, or the first closed cause. The offered
    set is passed in by the dispatch path so the SAME registry that built the
    envelope resolves the response; rebuilding it here from the same frozen
    results is deterministic and used only when no caller supplied one.
    """

    if offered is None:
        offered = n4_offered_facts(role_name, role_results, n4_role_request_alias_registry(role_results))

    # Per FUNCTION, not per role. Every other count on the yield line aggregates
    # across the note, and the redundancy floor operates per required function, so
    # a note can pile every reference it has on one function and still leave the
    # rest of its required set resting on nothing.
    required = (
        frozenset(required_functions)
        if required_functions is not None
        else N4_REQUIRED_ROLE_FUNCTIONS.get(role_name, frozenset())
    )
    grounded_functions = {
        atom.function
        for atom in atoms
        if atom.function in required
        and any(reference in offered for reference in atom.fact_references)
    }
    # Measured BEFORE the loop, which returns early on the first closed cause. Yield
    # is a question about what the model did with its offer, and a note that fails
    # validation later still answers it -- measuring only successful notes would
    # report yield exactly where it is least in doubt.
    log_reference_yield(
        role_name=role_name,
        offered_count=len(offered),
        retained_atom_count=len(atoms),
        referenced_atom_count=sum(1 for atom in atoms if atom.fact_references),
        resolved_reference_count=sum(
            1 for atom in atoms for reference in atom.fact_references if reference in offered
        ),
        grounded_required_count=len(grounded_functions),
        required_function_count=len(required),
    )

    resolved_by_atom: dict[str, tuple[N4OfferedFact, ...]] = {}
    for index, atom in enumerate(atoms):
        facts, cause = n4_authorized_atom_facts(role_name, atom, offered)
        if cause is not None:
            return None, cause
        availability_cause = n4_reference_availability_cause(facts or (), role_results)
        if availability_cause is not None:
            return None, availability_cause
        resolved_by_atom[f"{index}:{atom.function}"] = facts or ()
    return resolved_by_atom, None


def n4_fact_consumption_cause(
    role_name: str,
    atoms: tuple[AnalystAtom, ...],
    resolved_by_atom: dict[str, tuple[N4OfferedFact, ...]],
    markdown: str,
) -> str | None:
    """Contract 6 totality: every accepted reference is consumed exactly once.

    Consumption is counted per DISTINCT (function label, value), not per
    atom-reference occurrence, because N4 redundancy deliberately grounds two
    validated statements in one fact and backend dedup collapses them to a single
    reader-visible row. Counting occurrences would make correct redundancy look
    like double consumption, and the fix for that would be to stop deduplicating,
    which is the reader-visible defect the dedup exists to prevent.
    """

    if n4_markdown_reference_residue(markdown):
        return "unsubstituted"
    table_rows = tuple(line for line in markdown.splitlines() if line.startswith("|"))
    expected: set[tuple[str, str]] = set()
    for index, atom in enumerate(atoms):
        for fact in resolved_by_atom.get(f"{index}:{atom.function}", ()):
            if not fact.display_label or not fact.value:
                return "unsubstituted"
            expected.add((_N4_FUNCTION_DISPLAY_LABELS[atom.function], fact.value))
    for label, value in expected:
        if sum(1 for row in table_rows if row.startswith(f"| {label} | {value} |")) != 1:
            return "unsubstituted"
    return None


def n4_markdown_reference_residue(markdown: str) -> bool:
    """Totality post-condition: no opaque reference may reach rendered output.

    Contract 6. Scans the ratified grammar as a substring rather than anchored,
    because a reference embedded mid-sentence is exactly the leak this catches.
    """

    return _N4_MODEL_FACT_REFERENCE_RE_INLINE.search(markdown) is not None


def _n4_atom_fact_signature(
    role_name: str,
    atom: AnalystAtom,
    role_results: tuple[ToolResult, ...],
) -> tuple[tuple[str, str], ...]:
    """The facts this atom's prose actually rests on, as a sorted signature.

    Today an atom's facts come from its (role, function) binding. Under Track 3a
    they will come from the atom's own resolved fact references; this is the one
    place that has to change for that.
    """

    binding = _N4_ROLE_FUNCTION_EVIDENCE_BINDINGS.get((role_name, atom.function))
    if binding is None:
        return ()
    result = n4_resolve_calculation_result(role_name, binding.tool_name, binding.pinned_args, role_results)
    if result is None:
        return ()
    fact_rows = prompt_fact_labels_for_tool_result(result)
    return tuple(
        sorted(
            (row["fact_key"], row["value_label"])
            for fact_key in binding.fact_keys
            for row in fact_rows
            if row.get("fact_key") == fact_key
            and isinstance(row.get("value_label"), str)
            and row.get("value_label")
        )
    )


def _n4_sentences_by_section(
    role_name: str,
    atoms: tuple[AnalystAtom, ...],
    role_results: tuple[ToolResult, ...],
    heading_count: int,
) -> tuple[tuple[str, ...], ...]:
    """Group composed sentences under their heading, deduplicating copies that
    rest on the same facts.

    The redundancy floor requires two atoms per required function as a validation
    margin. Both are retained when both pass, so without this every required
    function contributes two near-identical sentences -- and once fact
    substitution lands, the same figures twice in adjacent sentences.

    Deduplication is on the resolved fact SET, not on the wording: the model
    authors the prose, so duplicates differ in text while carrying identical
    figures, which is exactly the case that must collapse. Copies resting on
    DIFFERENT facts are not duplicates and both survive.

    The function is part of the key so that two functions whose tools are both
    unavailable -- an empty signature each -- cannot collapse into one another
    and silently drop content.

    Ties are broken lexicographically on the composed sentence: deterministic,
    backend-owned, and it removes the "emit the preferred framing first" channel
    that picking by parsed order would hand to the model.
    """

    grouped: list[list[str]] = [[] for _ in range(heading_count)]
    order: list[tuple[str, tuple[tuple[str, str], ...]]] = []
    candidates: dict[tuple[str, tuple[tuple[str, str], ...]], list[str]] = {}
    section_of: dict[tuple[str, tuple[tuple[str, str], ...]], int] = {}

    for atom in atoms:
        key = (atom.function, _n4_atom_fact_signature(role_name, atom, role_results))
        sentence = f"Computed from the saved evidence, {atom.text.rstrip('.!?')}."
        if key not in candidates:
            candidates[key] = []
            order.append(key)
            index = _N4_FUNCTION_SECTION_INDEX.get((role_name, atom.function), heading_count - 1)
            section_of[key] = min(index, heading_count - 1)
        candidates[key].append(sentence)

    survivors = {key: min(values) for key, values in candidates.items()}
    kept = _n4_capped_keys(order, survivors)
    for key in order:
        if key in kept:
            grouped[section_of[key]].append(survivors[key])
    return tuple(tuple(group) for group in grouped)


def _n4_capped_keys(
    order: list[tuple[str, tuple[tuple[str, str], ...]]],
    survivors: dict[tuple[str, tuple[tuple[str, str], ...]], str],
) -> set[tuple[str, tuple[tuple[str, str], ...]]]:
    """Keep at most N composed sentences per function.

    Dedup collapses copies resting on the SAME facts, but once atoms carry their
    own fact references a model can emit several copies with disjoint fact
    subsets, all legitimately distinct. Without a cap the only bound left is the
    section word gate, so verbosity would WITHHOLD a section rather than trim it
    -- more content producing nothing rendered.

    The cap is on composed sentences only. Dropped atoms still count toward the
    redundancy floor: Stage 1 runs on parsed atoms and Stage 2 on retained atoms,
    both before composition, so the validation margin is untouched.

    Which copies survive is chosen lexicographically among that function's
    survivors -- deterministic and backend-owned, the same rule as the dedup
    tiebreak.
    """

    by_function: dict[str, list[tuple[str, tuple[tuple[str, str], ...]]]] = {}
    for key in order:
        by_function.setdefault(key[0], []).append(key)
    kept: set[tuple[str, tuple[tuple[str, str], ...]]] = set()
    for keys in by_function.values():
        kept.update(sorted(keys, key=lambda key: survivors[key])[:_N4_MAX_SENTENCES_PER_FUNCTION])
    return kept


def _compose_n4_analyst_section(
    role_name: str,
    atoms: tuple[AnalystAtom, ...],
    role_results: tuple[ToolResult, ...],
    *,
    served_role_results: tuple[ToolResult, ...] | None = None,
) -> str:
    """Render N4 atoms with one terminal deterministic evidence table."""

    table = (P36_RISK_TABLE_HEADER, *_n4_function_table_rows(role_name, atoms, role_results))
    if role_name == "risk_management_agent":
        content_headings = (P36_RISK_HEADINGS[1], P36_RISK_HEADINGS[2], P36_RISK_HEADINGS[3])
        grouped = _n4_sentences_by_section(role_name, atoms, role_results, len(content_headings))
        body: list[str] = [P36_RISK_HEADINGS[0]]
        for heading, sentences in zip(content_headings, grouped):
            body.append(heading)
            body.extend(sentences)
        body.append(P36_RISK_HEADINGS[4])
        body.append(_k3_verified_line(role_results))
        body.extend(table)
        return "\n\n".join(body)
    symbol = _k3_frozen_symbol(role_results)
    title_prefix = {
        "technical_analyst": "#### Technical analysis — ",
        "fundamentals_analyst": "#### Company context — ",
        "news_analyst": "#### Events and macro context — ",
    }[role_name]
    content_headings = p36_public_content_headings(
        role_name=role_name,
        role_results=role_results,
        served_role_results=served_role_results,
    )
    grouped = _n4_sentences_by_section(role_name, atoms, role_results, len(content_headings))
    body = [f"{title_prefix}{symbol or 'unavailable'}"]
    for heading, sentences in zip(content_headings, grouped):
        body.append(heading)
        body.extend(sentences)
    body.append("##### What was verified")
    body.append(_k3_verified_line(role_results))
    body.extend(table)
    return "\n\n".join(body)


def _n4_function_table_rows(
    role_name: str,
    atoms: tuple[AnalystAtom, ...],
    role_results: tuple[ToolResult, ...],
) -> tuple[str, ...]:
    rows: list[str] = []
    rendered_rows: set[str] = set()

    def append_row(row: str) -> None:
        if row not in rendered_rows:
            rows.append(row)
            rendered_rows.add(row)

    for atom in atoms:
        if atom.claim_type != "evidential":
            continue
        label = _N4_FUNCTION_DISPLAY_LABELS[atom.function]
        binding = _N4_ROLE_FUNCTION_EVIDENCE_BINDINGS[(role_name, atom.function)]
        result = n4_resolve_calculation_result(role_name, binding.tool_name, binding.pinned_args, role_results)
        if result is None:
            append_row(f"| {label} | No reviewed evidence was available | Computed from the saved evidence; as-of unavailable | unavailable |")
            continue
        fact_rows = prompt_fact_labels_for_tool_result(result)
        resolved_facts = tuple(
            row
            for fact_key in binding.fact_keys
            for row in fact_rows
            if row.get("fact_key") == fact_key
            and isinstance(row.get("value_label"), str)
            and row.get("value_label")
        )
        if not resolved_facts:
            append_row(f"| {label} | No reviewed evidence was available | Computed from the saved evidence; as-of unavailable | unavailable |")
            continue
        source = result.source_label or "Frozen saved evidence"
        as_of = result.as_of.date().isoformat() if result.as_of is not None else "as-of unavailable"
        status = "limited" if atom.function == "dominant_limitation" else _N4_RESULT_DISPLAY_STATUSES.get(
            result.availability,
            "unavailable",
        )
        for fact in resolved_facts:
            append_row(f"| {label} | {fact['value_label']} | Computed from the saved evidence; {source} {as_of} | {status} |")
    return tuple(rows) or ("| Frozen evidence status | No reviewed calculation value was available | Computed from the saved evidence; as-of unavailable | unavailable |",)


def _k3_length_recovery_code(role_name: str, markdown: str) -> str:
    prose = " ".join(line for line in markdown.splitlines() if not line.strip().startswith(("#", "|")))
    count = len(re.findall(r"\b[\w'-]+\b", prose))
    lower, upper = (125, 450) if role_name == "risk_management_agent" else P36_PUBLIC_WORD_BOUNDS[role_name]
    return "length_below_window" if count < lower else "length_above_window"


def _k3_note_withheld(
    deterministic: RoleFindingSet,
    flag: str,
    *,
    analyst_note_failure_code: str | None = None,
    analyst_atom_outcomes: tuple[tuple[str, str, str], ...] = (),
) -> RoleFindingSet:
    return RoleFindingSet(
        role_name=deterministic.role_name,
        role_status="validation_failed",
        findings=deterministic.findings,
        warning_codes=tuple(dict.fromkeys((*deterministic.warning_codes, flag, "live_provider_validation_failed"))),
        unavailable_reason=flag,
        analysis_status="withheld_by_review",
        analyst_note_failure_code=analyst_note_failure_code,
        analyst_atom_outcomes=analyst_atom_outcomes,
    )


def _k3_no_evidence(deterministic: RoleFindingSet) -> RoleFindingSet:
    return RoleFindingSet(
        role_name=deterministic.role_name,
        role_status=deterministic.role_status,
        findings=deterministic.findings,
        warning_codes=deterministic.warning_codes,
        unavailable_reason=deterministic.unavailable_reason,
        analysis_status="no_evidence",
    )


def _compose_k3_analyst_section(
    role_name: str,
    note: AnalystNote,
    role_results: tuple[ToolResult, ...],
    *,
    served_role_results: tuple[ToolResult, ...] | None = None,
) -> str:
    """Compose all factual prose, labels, tables, and references backend-side."""

    observations = tuple(f"Computed from the saved evidence, {clause}." for clause in note.observation)
    matters = tuple(f"Per this run's review scope, {clause}." for clause in note.why_it_matters)
    verified = _k3_verified_line(role_results)
    table_rows = _k3_table_rows(role_results)
    table = (P36_RISK_TABLE_HEADER, *table_rows)
    if role_name == "risk_management_agent":
        sections = (
            P36_RISK_HEADINGS[0],
            P36_RISK_HEADINGS[1],
            *observations[:2],
            P36_RISK_HEADINGS[2],
            *observations[2:],
            *(matters[:1]),
            P36_RISK_HEADINGS[3],
            *(matters[1:]),
            P36_RISK_HEADINGS[4],
            verified,
            *tuple(f"Per the saved scope: {sentence}" for sentence in note.what_to_verify),
            *table,
        )
        return "\n\n".join(sections)

    symbol = _k3_frozen_symbol(role_results)
    title_prefixes = {
        "technical_analyst": "#### Technical analysis — ",
        "fundamentals_analyst": "#### Company context — ",
        "news_analyst": "#### Events and macro context — ",
    }
    title = f"{title_prefixes[role_name]}{symbol}" if symbol else f"{title_prefixes[role_name]}unavailable"
    headings = p36_public_content_headings(
        role_name=role_name,
        role_results=role_results,
        served_role_results=served_role_results,
    )
    prose_groups = (observations, matters)
    sections: list[str] = [title]
    for index, heading in enumerate(headings):
        sections.append(heading)
        sections.extend(prose_groups[index] if index < len(prose_groups) else matters)
    sections.extend(
        (
            "##### What was verified",
            verified,
            *tuple(f"Per the saved scope: {sentence}" for sentence in note.what_to_verify),
            *table,
        )
    )
    return "\n\n".join(sections)


def _k3_composed_length_is_valid(role_name: str, markdown: str) -> bool:
    prose = " ".join(
        line for line in markdown.splitlines() if not line.strip().startswith(("#", "|"))
    )
    count = len(re.findall(r"\b[\w'-]+\b", prose))
    lower, upper = (125, 450) if role_name == "risk_management_agent" else P36_PUBLIC_WORD_BOUNDS[role_name]
    return lower <= count <= upper


def _k3_frozen_symbol(role_results: tuple[ToolResult, ...]) -> str | None:
    for result in role_results:
        if result.tool_name != "trade_intent_summary":
            continue
        symbol = result.summary_payload.get("symbol_or_underlying")
        if isinstance(symbol, str) and re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,14}", symbol.strip().upper()):
            return symbol.strip().upper()
    return None


def _k3_verified_line(role_results: tuple[ToolResult, ...]) -> str:
    for result in role_results:
        descriptor = _k3_result_source_or_method_label(result)
        if descriptor is None:
            continue
        as_of = _k3_result_as_of_label(result)
        if as_of is None:
            continue
        return (
            f"Computed from the saved evidence, {descriptor} was cross-checked against "
            f"{as_of}; unavailable frozen inputs remain a named gap."
        )

    descriptor = next(
        (
            label
            for result in role_results
            if (label := _k3_result_source_or_method_label(result)) is not None
        ),
        None,
    )
    as_of = next(
        (
            label
            for result in role_results
            if (label := _k3_result_as_of_label(result)) is not None
        ),
        None,
    )
    if descriptor is not None and as_of is not None:
        return (
            f"Computed from the saved evidence, {descriptor} was reviewed, and the role's frozen inputs "
            f"include the recorded as-of date {as_of}; unavailable frozen inputs remain a named gap."
        )
    return "Computed from the saved evidence, no dated source could be cross-checked because the frozen inputs were unavailable."


def _k3_result_source_or_method_label(result: ToolResult) -> str | None:
    method_label = result.summary_payload.get("method_label")
    method = method_label if isinstance(method_label, str) and method_label else None
    if result.source_label:
        return f"{result.source_label} using {method}" if method is not None else result.source_label
    return method


def _k3_result_as_of_label(result: ToolResult) -> str | None:
    if result.as_of is not None:
        return result.as_of.date().isoformat()
    return next(
        (
            str(row["value_label"])
            for row in prompt_fact_labels_for_tool_result(result)
            if isinstance(row.get("value_label"), str)
            and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(row["value_label"]))
        ),
        None,
    )


def _k3_table_rows(role_results: tuple[ToolResult, ...]) -> tuple[str, ...]:
    rows: list[str] = []
    for result in role_results:
        if len(rows) >= 4:
            break
        source = result.source_label or "Frozen saved evidence"
        as_of = result.as_of.date().isoformat() if result.as_of is not None else "as-of unavailable"
        for fact in prompt_fact_labels_for_tool_result(result):
            if len(rows) >= 4:
                break
            key = str(fact.get("fact_key") or "")
            label = FACT_DISPLAY_LABELS.get(key)
            value = fact.get("value_label")
            if label is None or not isinstance(value, str) or not value:
                continue
            rows.append(
                f"| {label} | {value} | Computed from the saved evidence; {source} {as_of} | {result.availability} |"
            )
    return tuple(rows) or (
        "| Frozen evidence status | No reviewed calculation value was available | Computed from the saved evidence; as-of unavailable | unavailable |",
    )


def _validate_p36_public_calc_request(
    raw_request: dict[str, object],
    *,
    role_name: str,
    registry: dict[str, ToolRegistryEntry],
) -> ToolRequest | None:
    if set(raw_request) != {"tool_id", "args"}:
        return None
    tool_id = raw_request.get("tool_id")
    args = raw_request.get("args")
    if not isinstance(tool_id, str) or not isinstance(args, dict) or args:
        return None
    tool_name = P36_PUBLIC_ROLE_CALC_TOOL_IDS.get(role_name, {}).get(tool_id)
    entry = registry.get(tool_name) if tool_name is not None else None
    if entry is None or not entry.allows_role(role_name):
        return None
    try:
        return ToolRequest(tool_name=tool_name, requesting_role=role_name, args={})  # type: ignore[arg-type]
    except ValueError:
        return None


def _run_p36_pm_loop(
    audited_findings: tuple[RoleFindingSet, ...],
    initial_results: tuple[ToolResult, ...],
    *,
    evidence: SavedEvidencePackageRead,
    registry: dict[str, ToolRegistryEntry],
    provider: LLMProvider,
    market_context: MarketContextExecutionContext,
) -> _PmLoopResult:
    """Run the PM last over audited, frozen analyst work only."""

    # Track 3 requires a v2 calculation envelope. The PM receives calculation
    # results directly, not composed sections only, so it guards before request
    # construction exactly as the analyst loops do.
    namespace_code = n4_track3_v1_precondition(initial_results)
    if namespace_code is not None:
        # Zero provider calls, no reference exposed, no evidence-absence prose. The
        # code goes through the construction boundary rather than being assigned
        # directly: a Literal annotation is not checked at runtime, so the boundary
        # is the only thing that can stop a future caller minting the historical
        # note_fact_contract here. Deliberate; decided in review -- do not simplify.
        return _PmLoopResult(None, (), (), "unavailable", p36_pm_gate_failure_code(namespace_code))

    loop_results: list[ToolResult] = []
    provider_runs: list[ProviderRunMeta] = []
    consecutive_refusals = 0
    reserved_tokens = 0
    started_at = monotonic()
    accepted_role_names = frozenset(
        finding.role_name
        for finding in audited_findings
        if finding.role_name != "portfolio_manager_agent" and bool(finding.live_report_markdown)
    )
    surfaced_markdown = _pm_surfaced_markdown(audited_findings, accepted_role_names=accepted_role_names)
    for iteration in range(1, P36_PM_MAX_PROVIDER_CALLS + 1):
        if monotonic() - started_at > P36_PM_WALL_CLOCK_SECONDS:
            return _PmLoopResult(None, tuple(loop_results), tuple(provider_runs), "unavailable")
        request: LLMProviderRequest | None = None
        try:
            role_results = (*initial_results, *loop_results)
            request = _p36_pm_provider_request(
                audited_findings,
                role_results,
                provider=provider,
                iteration=iteration,
            )
            reserved_tokens += request.max_tokens
            if reserved_tokens > P36_PM_TOKEN_CEILING:
                return _PmLoopResult(None, tuple(loop_results), tuple(provider_runs), "unavailable")
            response_payload = _provider_response_payload(provider.complete(request))
            provider_runs.append(_provider_run_meta(response_payload, fallback_request=request))
            if str(response_payload.get("status") or "failed") != "ok" or response_payload.get("finish_reason") == "length":
                return _PmLoopResult(None, tuple(loop_results), tuple(provider_runs), "unavailable")
            parsed = _parse_p36_pm_response(str(response_payload.get("content_markdown") or "").strip())
            if parsed is None:
                loop_results.append(
                    blocked_tool_result(
                        tool_name="calc_request_refused",
                        role_name="portfolio_manager_agent",
                        evidence_tier="agent_safe",
                    )
                )
                consecutive_refusals += 1
                if consecutive_refusals >= 2:
                    return _PmLoopResult(None, tuple(loop_results), tuple(provider_runs), "unavailable")
                continue
            tool_requests, synthesis = parsed
            if synthesis is not None:
                gate_results = _pm_gate_results(
                    audited_findings,
                    initial_results=initial_results,
                    loop_results=tuple(loop_results),
                    accepted_role_names=accepted_role_names,
                    surfaced_markdown=surfaced_markdown,
                )
                flag = validate_p36_pm_synthesis(
                    evidence_weighting=synthesis.evidence_weighting,
                    evidence_tensions=synthesis.evidence_tensions,
                    verification_priorities=synthesis.verification_priorities,
                    trust_assessment=synthesis.trust_assessment,
                    role_results=gate_results,
                    accepted_role_names=accepted_role_names,
                    surfaced_markdown=surfaced_markdown,
                )
                if flag is not None:
                    return _PmLoopResult(
                        None,
                        tuple(loop_results),
                        tuple(provider_runs),
                        "gate_drop",
                        flag,
                    )
                return _PmLoopResult(synthesis, tuple(loop_results), tuple(provider_runs))
            if iteration == P36_PM_MAX_PROVIDER_CALLS:
                return _PmLoopResult(None, tuple(loop_results), tuple(provider_runs), "unavailable")
            executed = 0
            for raw_request in tool_requests:
                if len(loop_results) >= P36_PM_MAX_TOOL_REQUESTS:
                    return _PmLoopResult(None, tuple(loop_results), tuple(provider_runs), "unavailable")
                validated = _validate_p36_pm_calc_request(raw_request, registry=registry)
                if validated is None:
                    loop_results.append(
                        blocked_tool_result(
                            tool_name="calc_request_refused",
                            role_name="portfolio_manager_agent",
                            evidence_tier="agent_safe",
                        )
                    )
                    continue
                loop_results.append(
                    execute_tool_request(
                        validated,
                        evidence=evidence,
                        registry=registry,
                        market_context=market_context,
                        contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
                    )
                )
                executed += 1
            consecutive_refusals = consecutive_refusals + 1 if executed == 0 else 0
            if consecutive_refusals >= 2:
                return _PmLoopResult(None, tuple(loop_results), tuple(provider_runs), "unavailable")
        except TimeoutError:
            return _PmLoopResult(None, tuple(loop_results), tuple(provider_runs), "unavailable")
        except (TypeError, ValueError, AttributeError, json.JSONDecodeError):
            return _PmLoopResult(None, tuple(loop_results), tuple(provider_runs), "gate_drop")
    return _PmLoopResult(None, tuple(loop_results), tuple(provider_runs), "unavailable")


def _p36_pm_provider_request(
    audited_findings: tuple[RoleFindingSet, ...],
    role_results: tuple[ToolResult, ...],
    *,
    provider: LLMProvider,
    iteration: int,
) -> LLMProviderRequest:
    accepted_sections = tuple(
        {
            "role_name": finding.role_name,
            "display_name": role_definition(finding.role_name).display_name,  # type: ignore[arg-type]
            "section_markdown": finding.live_report_markdown,
        }
        for finding in audited_findings
        if finding.role_name != "portfolio_manager_agent" and finding.live_report_markdown
    )
    deterministic_findings = tuple(
        {
            "role_name": finding_set.role_name,
            "finding_text": finding.claim_text,
            "evidence_refs": finding.evidence_refs,
            "caveat_codes": finding.caveat_codes,
        }
        for finding_set in audited_findings
        if finding_set.role_name != "portfolio_manager_agent"
        for finding in finding_set.findings
    )
    alias_registry = n4_role_request_alias_registry(role_results)
    envelopes = tuple(_prompt_tool_result_envelope(result, alias_registry) for result in role_results)
    messages = (
        LLMProviderMessage(role="system", content=P36_PM_SYSTEM_PROMPT),
        LLMProviderMessage(
            role="user",
            content_kind="p36_pm_accepted_sections",
            content=repr(
                {
                    "iteration": iteration,
                    "accepted_sections": accepted_sections,
                    "deterministic_findings": deterministic_findings,
                    "tool_result_envelopes": envelopes,
                    "available_calculation_ids": tuple(P36_PM_CALC_TOOL_IDS),
                    "response_contract": (
                        "Return either JSON object {'tool_requests': [{'tool_id': <approved calculation ID>, "
                        "'args': {}}]} or the final strict PmSynthesis JSON object. "
                        "Tool arguments must use only approved reference or enum fields."
                    ),
                }
            ),
        ),
    )
    return LLMProviderRequest(
        request_id=f"p36_portfolio_manager_agent_iteration_{iteration}",
        role_name="portfolio_manager_agent",
        messages=messages,
        provider=provider.provider_name,
        model=provider.model,
        prompt_version=P36_PM_PROMPT_VERSION,
        max_tokens=P36_PM_MAX_TOKENS,
        timeout_seconds=30,
        temperature=0.0,
        metadata={"runner_mode": LIVE_PROVIDER_MODE},
    )


def _parse_p36_pm_response(content: str) -> tuple[tuple[dict[str, object], ...], PmSynthesis | None] | None:
    if not content:
        return None
    parsed, _failure_code = extract_one_object(content)
    if parsed is None:
        return None
    if set(parsed) == {"tool_requests"}:
        requests = parsed.get("tool_requests")
        if not isinstance(requests, list) or not requests or not all(isinstance(item, dict) for item in requests):
            return None
        return tuple(requests), None
    required = {"evidence_weighting", "evidence_tensions", "verification_priorities", "trust_assessment"}
    if set(parsed) != required:
        return None
    weighting = parsed.get("evidence_weighting")
    tensions = parsed.get("evidence_tensions")
    priorities = parsed.get("verification_priorities")
    trust = parsed.get("trust_assessment")
    if (
        not isinstance(weighting, str)
        or not isinstance(trust, str)
        or not isinstance(tensions, list)
        or not isinstance(priorities, list)
        or not all(isinstance(item, str) for item in (*tensions, *priorities))
    ):
        return None
    return (), PmSynthesis(
        evidence_weighting=weighting,
        evidence_tensions=tuple(tensions),
        verification_priorities=tuple(priorities),
        trust_assessment=trust,
    )


def _validate_p36_pm_calc_request(
    raw_request: dict[str, object],
    *,
    registry: dict[str, ToolRegistryEntry],
) -> ToolRequest | None:
    if set(raw_request) != {"tool_id", "args"}:
        return None
    tool_id = raw_request.get("tool_id")
    args = raw_request.get("args")
    if not isinstance(tool_id, str) or not isinstance(args, dict):
        return None
    tool_name = P36_PM_CALC_TOOL_IDS.get(tool_id)
    entry = registry.get(tool_name) if tool_name is not None else None
    if entry is None or not entry.allows_role("portfolio_manager_agent"):
        return None
    if not all(isinstance(key, str) and isinstance(value, str) for key, value in args.items()):
        return None
    if any(any(character.isdigit() for character in value) for value in args.values()):
        return None
    if tool_name == "calc_exposure_delta":
        if set(args) - {"scope_category"}:
            return None
        if args.get("scope_category", "industry") not in {"single_name", "industry", "sector"}:
            return None
    elif args:
        return None
    try:
        return ToolRequest(tool_name=tool_name, requesting_role="portfolio_manager_agent", args=dict(args))
    except ValueError:
        return None


def _pm_surfaced_markdown(
    audited_findings: tuple[RoleFindingSet, ...],
    *,
    accepted_role_names: frozenset[str],
) -> tuple[str, ...]:
    sections = tuple(
        finding.live_report_markdown
        for finding in audited_findings
        if finding.role_name in accepted_role_names and finding.live_report_markdown
    )
    findings = tuple(
        finding.claim_text
        for finding_set in audited_findings
        if finding_set.role_name != "portfolio_manager_agent"
        for finding in finding_set.findings
    )
    return (*sections, *findings)


def _pm_gate_results(
    audited_findings: tuple[RoleFindingSet, ...],
    *,
    initial_results: tuple[ToolResult, ...],
    loop_results: tuple[ToolResult, ...],
    accepted_role_names: frozenset[str],
    surfaced_markdown: tuple[str, ...],
) -> tuple[ToolResult, ...]:
    # Analyst result envelopes are only provenance sources when their section
    # was accepted. PM re-checks join only if their values were already shown.
    # The runner stores roles sequentially, so reconstruct the analyst set from
    # each accepted finding's frozen references rather than reading current data.
    accepted_refs = {
        ref
        for finding_set in audited_findings
        if finding_set.role_name in accepted_role_names
        for finding in finding_set.findings
        for ref in finding.evidence_refs
    }
    # PM baseline envelopes never grant numeric provenance: the PM can repeat
    # only values already visible in accepted sections or deterministic
    # findings. A verification calculation is retained only when every value
    # reproduces that surfaced record.
    matched = tuple(
        result
        for result in loop_results
        if pm_calculation_matches_surfaced_values(
            result,
            surfaced_results=(),
            surfaced_markdown=surfaced_markdown,
        )
    )
    del accepted_refs  # refs are carried in surfaced markdown and frozen findings.
    del initial_results
    return matched


def _live_provider_role_findings(
    deterministic: RoleFindingSet,
    role_results: tuple[ToolResult, ...],
    *,
    provider: LLMProvider,
) -> LiveRoleResult:
    if deterministic.role_status == "skipped" or not deterministic.findings:
        return LiveRoleResult(deterministic, None)
    evidence_refs = _ordered_refs(_union_refs(deterministic.findings))
    if not evidence_refs:
        return LiveRoleResult(deterministic, None)
    request: LLMProviderRequest | None = None
    try:
        request = _live_provider_request(
            deterministic.role_name,
            role_results,
            evidence_refs=evidence_refs,
            provider=provider,
        )
        response = provider.complete(request)
        response_payload = _provider_response_payload(response)
        provider_run = _provider_run_meta(response_payload, fallback_request=request)
        status = str(response_payload.get("status") or "failed")
        if status != "ok":
            return LiveRoleResult(
                _live_provider_fallback(deterministic, status),
                provider_run,
            )
        if response_payload.get("finish_reason") == "length":
            return LiveRoleResult(
                _live_provider_fallback(deterministic, "unavailable", eval_flag="live_note_truncated_dropped"),
                provider_run,
            )
        content = str(response_payload.get("content_markdown") or "").strip()
        if not content:
            return LiveRoleResult(
                _live_provider_fallback(deterministic, "unavailable"),
                provider_run,
            )
        return LiveRoleResult(
            RoleFindingSet(
                role_name=deterministic.role_name,
                role_status="completed",
                findings=deterministic.findings,
                warning_codes=tuple(dict.fromkeys((*deterministic.warning_codes, "live_provider_reasoning_used"))),
                live_report_markdown=content,
            ),
            provider_run,
        )
    except TimeoutError:
        return LiveRoleResult(
            _live_provider_fallback(deterministic, "provider_timeout"),
            _provider_run_meta(None, fallback_request=request, fallback_status="provider_timeout"),
        )
    except (TypeError, ValueError, AttributeError):
        return LiveRoleResult(
            _live_provider_fallback(deterministic, "safety_fallback", eval_flag="live_provider_validation_failed"),
            _provider_run_meta(None, fallback_request=request, fallback_status="safety_validation_failed"),
        )


def _live_provider_request(
    role_name: str,
    role_results: tuple[ToolResult, ...],
    *,
    evidence_refs: tuple[str, ...],
    provider: LLMProvider,
) -> LLMProviderRequest:
    sanitized_results = tuple(_prompt_tool_result_envelope(result) for result in role_results)
    messages = (
        LLMProviderMessage(
            role="system",
            content=_render_live_role_system_prompt(role_name),
        ),
        LLMProviderMessage(
            role="user",
            content=repr(
                {
                    "allowed_evidence_refs": evidence_refs,
                    "tool_result_envelopes": sanitized_results,
                    "output_rule": "one connective note only; two to four sentences; no heading, table, list, symbol, or portfolio magnitude",
                }
            ),
        ),
    )
    return LLMProviderRequest(
        request_id=f"p35_{role_name}_tool_mediated",
        role_name=role_name,  # type: ignore[arg-type]
        messages=messages,
        provider=provider.provider_name,
        model=provider.model,
        prompt_version=LIVE_PROMPT_VERSION,
        max_tokens=LIVE_ROLE_MAX_TOKENS.get(role_name, 600),
        timeout_seconds=30,
        temperature=0.0,
        metadata={"runner_mode": LIVE_PROVIDER_MODE},
)


def _prompt_tool_result_envelope(result: ToolResult, alias_registry: dict | None = None) -> dict[str, object]:
    if result.contract_version in P36_CALC_TOOL_CONTRACT_VERSIONS:
        # Every supported calculation version uses the REVIEWED calculation
        # envelope, never the generic one. A literal v1 check sent v2 results
        # down the generic path with allow_p36_calculation_values False, so
        # validate_tool_payload rejected their values and the prompt lost its
        # entire evidence envelope.
        return _p36_calculation_prompt_envelope(result, alias_registry)
    envelope = {
        "tool_name": result.tool_name,
        "status": result.status,
        "evidence_tier": result.evidence_tier,
        "data_mode": result.data_mode,
        "source_key": result.source_key,
        "source_label": result.source_label,
        "availability": result.availability,
        "freshness": result.freshness,
        "caveat_codes": result.caveat_codes,
        "evidence_refs": result.evidence_refs,
        "fact_labels": prompt_fact_labels_for_tool_result(result),
        "is_mock": result.is_mock,
    }
    validate_tool_payload(
        envelope,
        label="live provider prompt tool result envelope",
        allow_p36_calculation_values=result.contract_version in P36_CALC_TOOL_CONTRACT_VERSIONS,
    )
    return envelope


# ONE catalogue. Every entry is DERIVED from the reviewed per-role maps, never
# retyped: a hand-copied C1-C15 table is a second source that can drift from the
# catalogue the prompts and validators already use.
_P36_CALC_REFERENCE_ID_BY_TOOL: dict[str, str] = {
    **{tool_name: identifier for identifier, tool_name in P36_RISK_CALC_TOOL_IDS.items()},
    **{
        tool_name: identifier
        for role_ids in P36_PUBLIC_ROLE_CALC_TOOL_IDS.values()
        for identifier, tool_name in role_ids.items()
    },
}


def _p36_calculation_reference_id(tool_name: str) -> str:
    """Opaque id for an approved calculation; unknown calculations fail closed.

    A shared "C0" fallback collapsed every unmapped calculation onto one id, so
    references from different tools collided inside a single role request.
    """

    identifier = _P36_CALC_REFERENCE_ID_BY_TOOL.get(tool_name)
    if identifier is None:
        raise ValueError("p36 calculation has no reviewed reference id")
    return identifier


def _p36_canonical_invocation_key(result: ToolResult) -> tuple[tuple[str, str], ...]:
    invocation_args = result.summary_payload.get("invocation_args")
    if not isinstance(invocation_args, dict):
        return ()
    return tuple(sorted((str(key), str(value)) for key, value in invocation_args.items()))


def n4_role_request_alias_registry(
    role_results: tuple[ToolResult, ...],
) -> dict[tuple[str, tuple[tuple[str, str], ...], str], str]:
    """Allocate model-facing aliases ONCE across a complete role request.

    Shape C{calculation}I{invocation}F{fact}. Allocating per ToolResult made two
    invocations of one tool with different arguments both start at F1, so
    industry and sector exposure collided on a single reference.

    I distinguishes canonical (role, tool, invocation_args) identities; exact
    duplicate invocations are interchangeable and share one namespace. Ordering
    is over sorted identities and sorted slot ids, so reordering results or value
    rows cannot change an assignment. No tool name, argument, fact key, slot id,
    carrier ref, or event alias reaches the reference.
    """

    by_identity: dict[tuple[str, str, tuple[tuple[str, str], ...]], frozenset[tuple[str, str, str]]] = {}
    for result in role_results:
        if result.contract_version != P36_CALC_TOOL_CONTRACT_VERSION_V2:
            continue
        if result.tool_name not in _P36_CALC_REFERENCE_ID_BY_TOOL:
            raise ValueError("p36 calculation has no reviewed reference id")
        identity = (result.role_name, result.tool_name, _p36_canonical_invocation_key(result))
        # Compare the COMPLETE prompt-relevant rows, not the slot set alone: two
        # invocations can offer the same slots while disagreeing on their values,
        # and that must fail closed rather than one winning by position.
        rows = frozenset(
            (row["slot_id"], row["fact_key"], row["value_label"])
            for row in prompt_fact_labels_for_tool_result(result)
            if isinstance(row.get("slot_id"), str) and row["slot_id"]
        )
        existing = by_identity.get(identity)
        if existing is not None and existing != rows:
            raise ValueError("p36 duplicate invocation disagrees on its validated rows")
        by_identity[identity] = rows

    registry: dict[tuple[str, str, tuple[tuple[str, str], ...], str], str] = {}
    invocation_index: dict[str, int] = {}
    for identity in sorted(by_identity):
        role_name, tool_name, invocation_key = identity
        calculation_id = _P36_CALC_REFERENCE_ID_BY_TOOL[tool_name]
        invocation_index[tool_name] = invocation_index.get(tool_name, 0) + 1
        index = invocation_index[tool_name]
        for fact_index, (slot_id, _fact_key, _value) in enumerate(sorted(by_identity[identity]), start=1):
            registry[(role_name, tool_name, invocation_key, slot_id)] = f"{calculation_id}I{index}F{fact_index}"
    return registry


def _p36_calculation_prompt_envelope(result: ToolResult, alias_registry: dict | None = None) -> dict[str, object]:
    """Project value-bearing calculations without legacy private-topic tokens.

    The Risk static prompt is the reviewed semantic catalogue. Its dynamic
    envelope receives only opaque calculation/value references, the frozen
    values, and the backend-owned display label for each -- exactly the three
    keys of contract 4 and nothing else. The legacy input scanner stays strict for
    every runtime message. F-5 later admits report numerals from the original
    frozen result, not from these aliases.

    v2 rows are offered through n4_offered_facts, so a row the backend cannot
    describe is absent rather than offered unlabelled. v1 keeps its historical
    positional projection and offers no reference at all; the v1 precondition
    withholds before dispatch, so a v1 envelope never reaches a model that could
    cite one.
    """

    calculation_id = _p36_calculation_reference_id(result.tool_name)
    values: list[dict[str, str]] = []
    payload_rows = result.summary_payload.get("value_labels")
    registry = alias_registry if alias_registry is not None else n4_role_request_alias_registry((result,))
    if result.contract_version == P36_CALC_TOOL_CONTRACT_VERSION_V2:
        offered = n4_offered_facts(result.role_name, (result,), registry)
        by_slot = {fact.slot_id: fact for fact in offered.values() if fact.tool_name == result.tool_name}
        if isinstance(payload_rows, (tuple, list)):
            for row in payload_rows:
                if not isinstance(row, dict):
                    continue
                fact = by_slot.get(row.get("slot_id")) if isinstance(row.get("slot_id"), str) else None
                if fact is None:
                    # Not offerable: no reviewed label, not bound to this role, or
                    # a forbidden private-topic value. Omitted, never offered bare.
                    continue
                values.append(fact.model_facing_row())
    elif isinstance(payload_rows, (tuple, list)):
        for index, row in enumerate(payload_rows, start=1):
            if not isinstance(row, dict):
                continue
            value = row.get("value_label")
            if not isinstance(value, str) or not value.strip():
                continue
            # A result value such as a bucket name may itself be a forbidden
            # private topic word. The calculation remains frozen and usable by
            # F-5, but that single value never enters the dynamic prompt.
            if find_forbidden_string_values(value):
                continue
            values.append({"value_ref": f"{calculation_id}V{index}", "value": value})
    envelope = {
        "calculation_id": calculation_id,
        "status": result.status,
        "availability": result.availability,
        "freshness": result.freshness,
        "as_of": result.as_of.date().isoformat() if result.as_of is not None else None,
        "values": tuple(values),
    }
    validate_tool_payload(
        envelope,
        label="p36 live provider calculation envelope",
        allow_p36_calculation_values=True,
    )
    return envelope


def _provider_response_payload(response: LLMProviderResponse | object) -> dict[str, object]:
    if isinstance(response, LLMProviderResponse):
        return asdict(response)
    return {
        "request_id": getattr(response, "request_id"),
        "role_name": getattr(response, "role_name"),
        "status": getattr(response, "status"),
        "provider": getattr(response, "provider"),
        "model": getattr(response, "model"),
        "prompt_version": getattr(response, "prompt_version"),
        "content_markdown": getattr(response, "content_markdown"),
        "is_mock": getattr(response, "is_mock"),
        "finish_reason": getattr(response, "finish_reason", None),
        "generated_at": getattr(response, "generated_at", None),
        "error_code": getattr(response, "error_code", None),
        "error_message": getattr(response, "error_message", None),
        "tokens_in": getattr(response, "tokens_in", None),
        "tokens_out": getattr(response, "tokens_out", None),
        "estimated_cost": getattr(response, "estimated_cost", None),
        "metadata": getattr(response, "metadata", {}),
        "contract_version": getattr(response, "contract_version", "llm-provider-contract-v1"),
    }


def _provider_run_meta(
    response_payload: dict[str, object] | None,
    *,
    fallback_request: LLMProviderRequest | None,
    fallback_status: str | None = None,
    attempt_index: int | None = None,
) -> ProviderRunMeta | None:
    if response_payload is None and fallback_request is None:
        return None
    role_name = str(
        (response_payload or {}).get("role_name")
        or (fallback_request.role_name if fallback_request is not None else "")
    )
    if not role_name:
        return None
    provider = str(
        (response_payload or {}).get("provider")
        or (fallback_request.provider if fallback_request is not None else "unavailable")
    )
    model = str(
        (response_payload or {}).get("model")
        or (fallback_request.model if fallback_request is not None else "unavailable")
    )
    prompt_version = str(
        (response_payload or {}).get("prompt_version")
        or (fallback_request.prompt_version if fallback_request is not None else LIVE_PROMPT_VERSION)
    )
    chain_position, attempted_models = _chain_metadata((response_payload or {}).get("metadata"))
    return ProviderRunMeta(
        role_name=role_name,
        provider=provider,
        model=model,
        prompt_version=prompt_version,
        status=str((response_payload or {}).get("status") or fallback_status or "failed"),
        tokens_in=_optional_int((response_payload or {}).get("tokens_in")),
        tokens_out=_optional_int((response_payload or {}).get("tokens_out")),
        estimated_cost=_optional_str((response_payload or {}).get("estimated_cost")),
        is_mock=bool((response_payload or {}).get("is_mock", False)),
        model_chain_position=chain_position,
        attempted_models=attempted_models,
        # Backend-owned. It is passed in from the attempt that started this call,
        # never read back out of the provider response -- a provider-supplied
        # identifier would let model output choose which attempt it joined to.
        attempt_index=attempt_index,
    )


def _chain_metadata(metadata: object) -> tuple[int | None, tuple[str, ...]]:
    """Extract safe model-chain freeze fields from provider response metadata.

    Only plain model-id strings and a non-negative position survive; anything
    malformed degrades to absent so freeze validation stays strict.
    """

    if not isinstance(metadata, dict):
        return None, ()
    raw_position = metadata.get("model_chain_position")
    position: int | None = None
    if isinstance(raw_position, str) and raw_position.strip().isdigit():
        position = int(raw_position.strip())
    raw_attempted = metadata.get("attempted_models")
    attempted: tuple[str, ...] = ()
    if isinstance(raw_attempted, str):
        attempted = tuple(item.strip() for item in raw_attempted.split(",") if item.strip())
    return position, attempted


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) else None


def _optional_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _live_provider_fallback(
    deterministic: RoleFindingSet,
    status: str,
    *,
    eval_flag: str | None = None,
) -> RoleFindingSet:
    if not deterministic.findings:
        return _live_provider_skipped(deterministic.role_name, status, eval_flag=eval_flag)
    warning_code = _live_provider_warning_code(status)
    warning_codes = tuple(
        dict.fromkeys(
            (
                *deterministic.warning_codes,
                warning_code,
                *((eval_flag,) if eval_flag else ()),
            )
        )
    )
    return RoleFindingSet(
        role_name=deterministic.role_name,
        role_status="completed",
        findings=deterministic.findings,
        warning_codes=warning_codes,
        unavailable_reason=None,
        analysis_status=(
            "provider_unavailable"
            if status in {"unavailable", "provider_timeout", "provider_auth_error", "rate_limited", "quota_exceeded"}
            else "withheld_by_review"
        ),
    )


def _k3_incomplete_response(deterministic: RoleFindingSet) -> RoleFindingSet:
    """Classify only a length-truncated K3 response as incomplete, never unavailable."""

    warning_codes = tuple(
        dict.fromkeys((*deterministic.warning_codes, "live_note_incomplete_response"))
    )
    return RoleFindingSet(
        role_name=deterministic.role_name,
        role_status="completed",
        findings=deterministic.findings,
        warning_codes=warning_codes,
        unavailable_reason=None,
        analysis_status="note_incomplete_response",
    )


def _live_provider_skipped(
    role_name: str,
    status: str,
    *,
    eval_flag: str | None = None,
) -> RoleFindingSet:
    warning_code = _live_provider_warning_code(status)
    return RoleFindingSet(
        role_name=role_name,
        role_status="skipped",
        findings=(),
        warning_codes=tuple(dict.fromkeys((warning_code, *((eval_flag,) if eval_flag else ())))),
        unavailable_reason=warning_code,
        analysis_status="provider_unavailable",
    )


def _live_provider_warning_code(status: str) -> str:
    if status in {"provider_auth_error", "provider_timeout", "rate_limited", "quota_exceeded"}:
        return f"live_provider_{status}"
    if status == "safety_fallback":
        return "live_provider_safety_fallback"
    return "live_provider_unavailable"



def _p36_deterministic_figures_carrier(run_tool_results: tuple[ToolResult, ...]) -> dict[str, object]:
    """Compose the frozen figures carrier once, from the WHOLE-RUN result tuple.

    The parameter was named calculation_prefix and it never held one. The single
    caller passes run_state.tool_results -- every result the review produced,
    including tool results that are not calculations at all -- and on live lanes
    the prefix is not built, so the name described a tuple that does not exist on
    the path that matters. A reader of `calc_at_v2=0` would reasonably conclude
    the prefix was empty rather than that no role requested a calculation.

    The counts on the figures trace line are exactly what they were: calc_results
    counts calc_-prefixed results present in the run, and calc_at_v2 counts how
    many of those carry the v2 envelope. Neither is a manifest of what the review
    COULD have computed, and neither is a quality measure.

    Composed BEFORE persistence and stored as a value. Nothing here is a
    read-time view: a later label correction changes future reports and leaves
    saved ones exactly as the reader saw them.
    """

    section_markdown, figure_row_count = p36_deterministic_figures_markdown(run_tool_results)
    contributing = p36_contributing_calculation_results(run_tool_results)
    empty_reason = p36_deterministic_figures_empty_reason(run_tool_results)
    calc_results = tuple(r for r in run_tool_results if r.tool_name.startswith("calc_"))
    log_deterministic_figures_outcome(
        figure_row_count=figure_row_count,
        empty_reason=empty_reason,
        calc_result_count=len(calc_results),
        calc_at_contract_v2_count=sum(
            1 for r in calc_results if r.contract_version == P36_CALC_TOOL_CONTRACT_VERSION_V2
        ),
    )
    return {
        "contract_version": "p36_deterministic_figures_v1",
        "section_markdown": section_markdown,
        "figure_row_count": figure_row_count,
        "contributing_tool_result_count": len(contributing),
        # Frozen with the section it explains, so an operator reading a saved
        # review sees why that review was empty -- not why an empty review would
        # be empty if it were produced by today's code.
        "empty_reason": empty_reason,
    }

def build_tool_mediated_agent_team_summary(
    evidence: SavedEvidencePackageRead,
    *,
    report_generated_at: datetime | None = None,
    registry: dict[str, ToolRegistryEntry] | None = None,
    role_finding_override: Callable[[str, RoleFindingSet], RoleFindingSet] | None = None,
    llm_provider: LLMProvider | None = None,
    live_provider_enabled: bool = False,
    p36_risk_live_enabled: bool = False,
    p36_public_live_enabled: bool = False,
    p36_pm_live_enabled: bool = False,
    market_context: MarketContextExecutionContext | None = None,
    measure_live_run: bool = False,
) -> SavedAgentTeamSummaryRead:
    generated_at = report_generated_at or _now_utc()
    if evidence.actionability.review_actionability_status.startswith("blocked_"):
        return _deterministic_draft_summary(evidence, report_generated_at=generated_at)
    active_registry = registry or default_tool_registry()
    try:
        # DFIG section 3: built once, after the evidence package is frozen and
        # before any provider request exists. The same tuple composes the figures
        # section, seeds orchestration, and freezes provenance.
        # A frozen artifact carrying p36 calculation results must be a pure v3-gate
        # artifact (v3_value_gates.py:428). The legacy P33A/P34A live lane freezes
        # legacy prompt versions, so seeding it with the prefix would force every
        # legacy report onto the P36 contract -- a gate change, which this slice is
        # not authorized to make. Legacy runs therefore carry no prefix and no
        # figures carrier, and their behaviour is unchanged.
        # The exclusion is LEGACY-ONLY. The earlier reading -- "on live paths the
        # baselines already execute them, so seeding is redundant" -- was wrong on
        # its facts: P36_RISK_BASELINE_TOOLS, P36_PM_BASELINE_TOOLS and every
        # P36_PUBLIC_BASELINE_TOOLS entry contain ZERO calc_* tools. Nothing on a
        # P36 live path executes a calculation unless a role asks for one, which is
        # how a role reached its note with no facts at all.
        #
        # The heading coupling that argument rested on is real and is closed at the
        # other end: headings derive from the SERVED subset, so a calculation the
        # review computed and served to nobody cannot move a section's shape.
        p36_live_lane_enabled = (
            p36_risk_live_enabled or p36_public_live_enabled or p36_pm_live_enabled
        )
        legacy_live_lane_enabled = live_provider_enabled and not p36_live_lane_enabled
        calculation_prefix = (
            None
            if legacy_live_lane_enabled
            else build_p36_calculation_prefix(evidence, registry=active_registry)
        )
        # Keep the owning store at the composition boundary and hand only its
        # write-only recorder to the bounded analyst loops.  The loops must not
        # receive the store: assembly reads the store exactly once after the run,
        # while recorder failures remain fail-safe and cannot affect report flow.
        measurement_store = P36LiveRunMeasurementStore() if measure_live_run else None
        measurement = measurement_store.recorder() if measurement_store is not None else None
        run_state = run_tool_mediated_agent_team(
            evidence,
            registry=active_registry,
            role_finding_override=role_finding_override,
            llm_provider=llm_provider,
            live_provider_enabled=live_provider_enabled,
            p36_risk_live_enabled=p36_risk_live_enabled,
            p36_public_live_enabled=p36_public_live_enabled,
            p36_pm_live_enabled=p36_pm_live_enabled,
            market_context=market_context,
            report_generated_at=generated_at,
            calculation_prefix=calculation_prefix,
            measurement=measurement,
        )
        # Composed from the calculation results the run actually produced, which on
        # every P36 path now includes the reviewed deterministic prefix. The
        # composer is a pure function of ToolResults, so the section does not
        # depend on how the results got there.
        #
        # P36-CALC-FIX-1 IS FIXED, and the three statements this comment used to
        # make are all false now:
        #   - the prefix IS seeded on P36 live lanes; only the legacy lane is
        #     excluded, because it freezes legacy prompt versions;
        #   - the figures therefore no longer depend on provider outcome. A total
        #     provider outage leaves them intact, because the prefix is built
        #     before any provider request exists;
        #   - the artifact provenance rule is satisfied rather than weakened: the
        #     prefix results ARE in the frozen tool_results, so the figures claim
        #     no more contributing results than the artifact holds.
        # The contract decision the old comment was waiting on was taken: the
        # frozen artifact records deterministic calculations the model never
        # requested, and headings derive from the SERVED subset so a computed but
        # unserved result cannot change a section's shape.
        figures = _p36_deterministic_figures_carrier(tuple(run_state.tool_results))
        # MEASURE-2 section 6: the floor is taken from the SAME composition that
        # produced the frozen figures, in the same breath, so the witness cannot
        # disagree with the thing it witnesses.
        carrier = None
        if measurement_store is not None:
            # Measurement is audit material, never product work. Keep carrier
            # assembly outside the product-failure boundary: a defect while
            # freezing the private witness must leave the completed run intact
            # and merely make that run ineligible for measurement acceptance.
            try:
                carrier = p36_build_live_run_measurement(
                    measurement_store,
                    floor_eligible_figure_count=int(figures["figure_row_count"]),  # type: ignore[arg-type]
                )
            except Exception:  # noqa: BLE001 - instrumentation must never fail a report
                carrier = None
        payload = _summary_payload_from_run_state(
            run_state,
            evidence,
            report_generated_at=generated_at,
            live_run_measurement=carrier,
        )
        payload["deterministic_figures"] = figures
        return _validate_or_fallback(payload, evidence, report_generated_at=generated_at)
    except (TypeError, ValueError):
        return _validate_or_fallback(
            {"run_status": "failed", "provider_mode": PROVIDER_MODE, "role_summaries": ()},
            evidence,
            report_generated_at=generated_at,
        )


def build_tool_mediated_agent_team_summary_from_provider_resolution(
    evidence: SavedEvidencePackageRead,
    *,
    provider_resolution: LLMProviderResolution,
    report_generated_at: datetime | None = None,
    registry: dict[str, ToolRegistryEntry] | None = None,
    p36_risk_live_enabled: bool = False,
    p36_public_live_enabled: bool = False,
    p36_pm_live_enabled: bool = False,
    market_context: MarketContextExecutionContext | None = None,
    measure_live_run: bool = False,
) -> SavedAgentTeamSummaryRead:
    """Build a tool-mediated summary using the reviewed provider-factory seam.

    Live role reasoning is active only when the resolved provider is non-mock
    and explicit backend configuration supplied a provider object. Unavailable
    live provider shims still run through the same path so roles degrade to
    skipped/unavailable without re-reading current account state.
    """

    provider = provider_resolution.provider
    live_enabled = provider is not None and provider_resolution.provider_name != "mock"
    return build_tool_mediated_agent_team_summary(
        evidence,
        report_generated_at=report_generated_at,
        registry=registry,
        llm_provider=provider,
        live_provider_enabled=live_enabled,
        p36_risk_live_enabled=p36_risk_live_enabled and live_enabled,
        p36_public_live_enabled=p36_public_live_enabled and live_enabled,
        p36_pm_live_enabled=p36_pm_live_enabled and live_enabled,
        market_context=market_context,
        measure_live_run=measure_live_run,
    )


def _public_role_findings(
    role_name: str,
    role_results: tuple[ToolResult, ...],
    evidence: SavedEvidencePackageRead,
) -> RoleFindingSet:
    projection = build_public_role_evidence_projection(evidence, role_name=role_name)  # type: ignore[arg-type]
    received = _received_refs(role_results)
    if role_name == "technical_analyst" and (
        "market_quote_freshness" in received or "public_market_context" in received
    ):
        refs = tuple(ref for ref in ("market_quote_freshness", "public_market_context") if ref in received)
        warning_codes = (
            ("eod_not_live_prices",)
            if any(result.tool_name == "market_context_snapshot" and result.availability in {"available", "limited"} for result in role_results)
            else ()
        )
        return RoleFindingSet(
            role_name=role_name,
            role_status="completed",
            findings=(
                RoleFinding(
                    finding_type="missing_context",
                    claim_text=_technical_market_context_claim(role_results),
                    evidence_refs=("trade_intent_summary", *refs),
                    caveat_codes=warning_codes,
                ),
            ),
            warning_codes=warning_codes,
        )
    if role_name == "news_analyst" and (
        "economic_awareness_snapshot" in received
        or "public_events_calendar" in received
        or _fred_economic_awareness_unavailable(role_results)
        or _sec_recent_filings_unavailable(role_results)
    ):
        fred_listing = _fred_economic_awareness_listing(role_results)
        fred_unavailable = fred_listing is None and _fred_economic_awareness_unavailable(role_results)
        sec_listing = _sec_recent_filings_listing(role_results)
        sec_unavailable = sec_listing is None and _sec_recent_filings_unavailable(role_results)
        context_refs = tuple(
            ref
            for ref in ("economic_awareness_snapshot", "public_events_calendar")
            if ref in received
            and (
                (ref == "economic_awareness_snapshot" and fred_listing is not None)
                or (ref == "public_events_calendar" and sec_listing is not None)
            )
        )
        warnings = tuple(
            code
            for code, ref in (
                ("fred_economic_awareness_context_only", "economic_awareness_snapshot"),
                ("sec_edgar_recent_filings_metadata_only", "public_events_calendar"),
            )
            if ref in context_refs
        )
        if fred_unavailable:
            warnings = tuple(dict.fromkeys((*warnings, "fred_economic_awareness_not_available")))
        if sec_unavailable:
            warnings = tuple(dict.fromkeys((*warnings, "sec_edgar_recent_filings_not_available")))
        claim_sentences: list[str] = []
        if fred_listing is not None:
            claim_sentences.append(fred_listing)
        elif fred_unavailable:
            claim_sentences.append(
                "FRED macro calendar metadata was not available or not reviewed in the saved evidence."
            )
        if sec_listing is not None:
            claim_sentences.append(sec_listing)
        elif sec_unavailable:
            claim_sentences.append(
                "Recent SEC EDGAR filing metadata was not available or not reviewed for this instrument."
            )
        claim_sentences.append("Filing contents and general public news interpretation remain unreviewed.")
        return RoleFindingSet(
            role_name=role_name,
            role_status="completed",
            findings=(
                RoleFinding(
                    finding_type="missing_context",
                    claim_text=" ".join(claim_sentences),
                    evidence_refs=("trade_intent_summary", *context_refs),
                    caveat_codes=warnings,
                ),
            ),
            warning_codes=warnings,
        )
    citable = tuple(ref for ref in projection.citable_section_keys if ref in received)
    if not citable:
        reason = _public_unavailable_reason(role_name, projection.degrade_reason)
        return RoleFindingSet(
            role_name=role_name,
            role_status="skipped",
            findings=(),
            warning_codes=(reason,),
            unavailable_reason=reason,
        )
    limited = any(section.availability == "limited" for section in projection.sections if section.section_key in citable)
    return RoleFindingSet(
        role_name=role_name,
        role_status="completed",
        findings=(
            RoleFinding(
                finding_type="missing_context",
                claim_text=_public_claim_text(role_name, limited=limited),
                evidence_refs=tuple(dict.fromkeys(("trade_intent_summary", *citable))),
                caveat_codes=("public_evidence_limited",) if limited else (),
            ),
        ),
        warning_codes=("public_evidence_limited",) if limited else (),
    )


def _with_fundamentals_period_floor(
    finding_set: RoleFindingSet,
    *,
    evidence: SavedEvidencePackageRead,
    role_results: tuple[ToolResult, ...],
) -> RoleFindingSet:
    """Refresh only the frozen deterministic fundamentals floor after C12 returns."""

    fundamentals = evidence.public_evidence.public_fundamentals_snapshot if evidence.public_evidence is not None else None
    if fundamentals is None or fundamentals.availability not in {"available", "limited"}:
        return finding_set
    frozen_c12 = next(
        (
            result
            for result in role_results
            if result.role_name == "fundamentals_analyst" and result.tool_name == "calc_period_change"
        ),
        None,
    )
    return RoleFindingSet(
        role_name=finding_set.role_name,
        role_status=finding_set.role_status,
        findings=finding_set.findings,
        warning_codes=finding_set.warning_codes,
        unavailable_reason=finding_set.unavailable_reason,
        live_report_markdown=finding_set.live_report_markdown,
        analysis_status=finding_set.analysis_status,
        analyst_note_failure_code=finding_set.analyst_note_failure_code,
        deterministic_summary_markdown=compose_fundamentals_period_floor(fundamentals, frozen_period_change=frozen_c12),
        analyst_atom_outcomes=finding_set.analyst_atom_outcomes,
        # Named explicitly for the same reason as the auditor rebuild: a field-by-
        # field copy silently drops any carrier it does not list.
        fact_contract_failure_counts=finding_set.fact_contract_failure_counts,
        evidence_basis=finding_set.evidence_basis,
    )


def _sec_event_finding_stays_deterministic(finding_set: RoleFindingSet) -> bool:
    if finding_set.role_name != "news_analyst":
        return False
    return any(code.startswith("sec_edgar_recent_filings") for code in finding_set.warning_codes)


def _fred_economic_finding_stays_deterministic(finding_set: RoleFindingSet) -> bool:
    if finding_set.role_name != "news_analyst":
        return False
    return any(code.startswith("fred_economic_awareness") for code in finding_set.warning_codes)


def _fred_economic_awareness_unavailable(role_results: tuple[ToolResult, ...]) -> bool:
    return any(
        result.tool_name == "economic_awareness_context"
        and result.availability not in {"available", "limited"}
        for result in role_results
    )


def _sec_recent_filings_unavailable(role_results: tuple[ToolResult, ...]) -> bool:
    return any(
        result.tool_name == "sec_recent_filings_metadata"
        and result.availability not in {"available", "limited"}
        for result in role_results
    )


def _fred_economic_awareness_listing(role_results: tuple[ToolResult, ...]) -> str | None:
    for result in role_results:
        if (
            result.tool_name == "economic_awareness_context"
            and result.source_key == "fred_macro_calendar_metadata"
            and result.availability in {"available", "limited"}
            and "economic_awareness_snapshot" in result.evidence_refs
        ):
            rows = result.summary_payload.get("reviewed_release_metadata", ())
            items = _fred_release_items(rows)
            if items:
                return f"FRED macro calendar entries (metadata only): {'; '.join(items)}."
            return "FRED macro calendar metadata was checked and is available as economic context only."
    return None


def _fred_release_items(rows: object) -> tuple[str, ...]:
    if not isinstance(rows, (tuple, list)):
        return ()
    names: list[str] = []
    dates: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        fact_key = str(row.get("fact_key") or "")
        value_label = str(row.get("value_label") or "").strip()
        if not value_label:
            continue
        if fact_key in {"release_name", "event_name"}:
            names.append(value_label)
        elif fact_key in {"release_date", "event_date"}:
            dates.append(value_label)
    count = max(len(names), len(dates))
    items: list[str] = []
    for index in range(count):
        name = names[index] if index < len(names) else "FRED calendar entry"
        date = dates[index] if index < len(dates) else ""
        items.append(f"{name} ({date})" if date else name)
    return tuple(items)


def _sec_recent_filings_listing(role_results: tuple[ToolResult, ...]) -> str | None:
    for result in role_results:
        if (
            result.tool_name == "sec_recent_filings_metadata"
            and result.availability in {"available", "limited"}
            and "public_events_calendar" in result.evidence_refs
        ):
            rows = result.summary_payload.get("reviewed_filing_metadata", ())
            items = _sec_recent_filing_items(rows)
            if items:
                return f"Recent SEC EDGAR filings (metadata only): {'; '.join(items)}."
            return "Recent SEC EDGAR filing metadata was checked and is available as company-event context only."
    return None


def _sec_recent_filing_items(rows: object) -> tuple[str, ...]:
    if not isinstance(rows, (tuple, list)):
        return ()
    forms: list[str] = []
    dates: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        fact_key = str(row.get("fact_key") or "")
        value_label = str(row.get("value_label") or "").strip()
        if not value_label:
            continue
        if fact_key == "form_type":
            forms.append(value_label)
        elif fact_key == "filing_date":
            dates.append(value_label)
    count = max(len(forms), len(dates))
    items: list[str] = []
    for index in range(count):
        form = forms[index] if index < len(forms) else "Recent filing"
        date = dates[index] if index < len(dates) else ""
        items.append(f"{form} ({date})" if date else form)
    return tuple(items)


def _risk_role_findings(role_results: tuple[ToolResult, ...], evidence: SavedEvidencePackageRead) -> RoleFindingSet:
    available = _received_refs(role_results)
    findings: list[RoleFinding] = []
    if {"actionability", "portfolio_impact_summary", "concentration_risk_drift"}.issubset(available):
        findings.append(
            RoleFinding(
                finding_type="ignored_risk",
                claim_text=(
                    "Saved deterministic risk flags, portfolio impact, and concentration drift are context "
                    "that could be overlooked during manual review."
                ),
                evidence_refs=("actionability", "portfolio_impact_summary", "concentration_risk_drift"),
                caveat_codes=evidence.caveat_codes,
            )
        )
    freshness_refs = tuple(ref for ref in ("freshness", "market_quote_freshness") if ref in available)
    if freshness_refs:
        findings.append(
            RoleFinding(
                finding_type="missing_context",
                claim_text=_freshness_specificity_claim(role_results),
                evidence_refs=freshness_refs,
            )
        )
    if any(result.tool_name == "market_context_snapshot" and result.availability in {"available", "limited"} for result in role_results):
        findings.append(
            RoleFinding(
                finding_type="missing_context",
                claim_text=(
                    "FMP end-of-day market context was frozen as public background; "
                    "indicator values are end-of-day context and not live prices."
                ),
                evidence_refs=("public_market_context",),
                caveat_codes=("eod_not_live_prices",),
            )
        )
    if "scope_state" in available:
        scope_claim = _scope_specificity_claim(evidence.scope_state.scope_caveat_codes)
        if scope_claim is not None:
            findings.append(
                RoleFinding(
                    finding_type="missing_context",
                    claim_text=scope_claim,
                    evidence_refs=("scope_state",),
                    caveat_codes=evidence.scope_state.scope_caveat_codes,
                )
            )
    if "options_exposure_summary" in available:
        findings.append(
            RoleFinding(
                finding_type="ignored_risk",
                claim_text=(
                    "Option-structure caveats around collateral, assignment, exercise, and expiry remain "
                    "qualitative review context."
                ),
                evidence_refs=("options_exposure_summary",),
                caveat_codes=evidence.options_exposure_summary.caveat_codes,
            )
        )
    gap_refs = _gap_refs(role_results)
    warnings = tuple(dict.fromkeys((*evidence.caveat_codes, *(_gap_warning(ref) for ref in gap_refs))))
    if gap_refs:
        anchors = tuple(ref for ref in ("trade_intent_summary", "scope_state") if ref in available)
        findings.append(
            RoleFinding(
                finding_type="missing_context",
                claim_text=_gap_specificity_claim(gap_refs),
                evidence_refs=anchors or ("trade_intent_summary",),
            )
        )
    return RoleFindingSet(
        role_name="risk_management_agent",
        role_status="completed",
        findings=tuple(findings),
        warning_codes=warnings,
    )


def _freshness_specificity_claim(role_results: tuple[ToolResult, ...]) -> str:
    clauses: list[str] = []
    for result in role_results:
        if result.tool_name == "broker_snapshot_freshness" and "freshness" in result.evidence_refs:
            category = _freshness_category(result.freshness)
            clauses.append(f"Saved broker snapshot freshness is categorized as {_category_text(category)}.")
        elif result.tool_name == "market_quote_freshness" and "market_quote_freshness" in result.evidence_refs:
            category = _freshness_category(result.freshness)
            clauses.append(f"Market quote freshness is categorized as {_category_text(category)}.")
    if clauses:
        return " ".join(clauses)
    return "Freshness categories should be checked because saved evidence may age before manual review."


def _market_quote_freshness_claim(role_results: tuple[ToolResult, ...]) -> str:
    for result in role_results:
        if result.tool_name == "market_quote_freshness" and "market_quote_freshness" in result.evidence_refs:
            category = _freshness_category(result.freshness)
            return (
                f"Market quote freshness is categorized as {_category_text(category)} in the saved evidence; "
                "saved quotes are not live prices."
            )
    return "Market quote freshness is public context that could be overlooked during manual review."


def _technical_market_context_claim(role_results: tuple[ToolResult, ...]) -> str:
    clauses = [_market_quote_freshness_claim(role_results)]
    if any(result.tool_name == "market_context_snapshot" and result.availability in {"available", "limited"} for result in role_results):
        clauses.append(
            "FMP end-of-day market context is available as internal-evaluation background; "
            "the saved values are end-of-day, not live prices."
        )
    return " ".join(clauses)


def _scope_specificity_claim(scope_caveat_codes: tuple[str, ...]) -> str | None:
    clauses = _readable_scope_caveats(scope_caveat_codes)
    if clauses is None:
        return None
    if not clauses:
        return "Saved scope and account-feasibility caveats remain important manual-review context."
    return f"Saved scope caveats: {render_display_list(clauses)}."


def _readable_scope_caveats(scope_caveat_codes: tuple[str, ...]) -> tuple[str, ...] | None:
    labeled = display_labels_for_codes(code for code in scope_caveat_codes if code.strip())
    if labeled.unknown_tokens:
        return None
    return labeled.labels


def _gap_specificity_claim(gap_refs: tuple[str, ...]) -> str:
    labels = _readable_section_labels(gap_refs)
    if not labels:
        return "Evidence sections outside the saved package remain open context gaps for manual review."
    return f"Evidence sections not available in the saved package: {render_display_list(labels)}."


def _readable_section_labels(section_refs: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(display_label_for_section(ref) for ref in section_refs))


def _category_text(category: str | None) -> str:
    return display_label_for_code(category or "unknown")


def _summary_payload_from_run_state(
    run_state: ToolMediatedRunState,
    evidence: SavedEvidencePackageRead,
    *,
    report_generated_at: datetime,
    live_run_measurement: SavedP36LiveRunMeasurementRead | None = None,
) -> dict:
    role_summaries = tuple(_role_summary_from_findings(item) for item in run_state.audited_findings)
    _log_stage_boundary(
        stage="summary_composed",
        roles_in=len(run_state.audited_findings),
        role_summaries=role_summaries,
    )
    # Logged from the AUDITED findings rather than at the three construction
    # sites: the auditor can change a role's status after it is built, and what a
    # reader is owed an explanation for is the status that actually composes the
    # summary. One place also covers a skip path nobody has written yet.
    for finding_set in run_state.audited_findings:
        if finding_set.role_status == "skipped":
            log_role_skipped(
                role_name=finding_set.role_name,
                reason=finding_set.unavailable_reason,
            )
        outcome, causes = _resolved_role_outcome(finding_set)
        log_role_outcome(role_name=finding_set.role_name, outcome=outcome, causes=causes)
    synthesis_refs = _synthesis_evidence_references(run_state.audited_findings)
    synthesis = _synthesis_markdown(
        evidence,
        run_state.audited_findings,
        synthesis_refs,
        run_state.open_questions,
        tool_results=run_state.tool_results,
        report_generated_at=report_generated_at,
        pm_synthesis=run_state.pm_synthesis,
        pm_fallback_reason=run_state.pm_fallback_reason,
    )
    terminal = {"completed", "skipped"}
    run_status = "completed" if all(summary.role_status in terminal for summary in role_summaries) else "partially_completed"
    warning_codes = _top_level_warning_codes(role_summaries, run_state.auditor)
    tool_run_artifact = _tool_run_artifact_payload(
        run_state,
        synthesis_refs=synthesis_refs,
        warning_codes=warning_codes,
        frozen_at=report_generated_at,
        live_run_measurement=live_run_measurement,
    )
    return {
        "run_status": run_status,
        "provider_mode": run_state.provider_mode,
        "report_generated_at": report_generated_at,
        "role_summaries": tuple(summary.model_dump(mode="python") for summary in role_summaries),
        "warning_codes": warning_codes,
        "report_status": "full_agent_report",
        "final_synthesis_markdown": synthesis,
        "final_synthesis_authored_by": (
            "portfolio_manager_agent" if run_state.pm_synthesis is not None else "deterministic_template"
        ),
        "evidence_schema_version": evidence.evidence_schema_version,
        "evidence_references": synthesis_refs,
        "tool_run_artifact": tool_run_artifact.model_dump(mode="python"),
    }


def _tool_run_artifact_payload(
    run_state: ToolMediatedRunState,
    *,
    synthesis_refs: tuple[str, ...],
    warning_codes: tuple[str, ...],
    frozen_at: datetime,
    live_run_measurement: SavedP36LiveRunMeasurementRead | None = None,
) -> SavedToolMediatedRunArtifactRead:
    # MEASURE-2 section 9. A carrier that does not join cleanly to the frozen
    # provider runs is OMITTED, and the report freezes unchanged around the hole.
    # Measurement is audit material about a report; it is never a reason to fail
    # one, and a run that loses its carrier merely becomes ineligible for
    # measurement acceptance.
    measurement = live_run_measurement
    if measurement is not None:
        try:
            validate_p36_measurement_attempt_joins(measurement, run_state.provider_runs)
        except (ValidationError, ValueError, TypeError):
            measurement = None
    provider_runs = tuple(asdict(provider_run) for provider_run in run_state.provider_runs)
    if measurement is None:
        # An attempt index with no carrier joins to nothing. Dropping the carrier
        # drops the indices with it rather than freezing a pointer into an empty
        # room.
        provider_runs = tuple({**provider_run, "attempt_index": None} for provider_run in provider_runs)
    return SavedToolMediatedRunArtifactRead(
        artifact_schema_version=(
            P36_ARTIFACT_SCHEMA_VERSION
            if any(result.contract_version in P36_CALC_TOOL_CONTRACT_VERSIONS for result in run_state.tool_results)
            or any(
                provider_run.prompt_version in {P36_ROLE_PROMPT_VERSION, P36_PM_PROMPT_VERSION}
                for provider_run in run_state.provider_runs
            )
            else "p33a_tool_run_freeze_v1"
        ),
        provider_mode=run_state.provider_mode,  # type: ignore[arg-type]
        plan_version=run_state.plan.plan_version,
        audit_version=run_state.auditor.audit_version,
        locked_question=run_state.catalog.locked_question,
        dimensions=run_state.plan.dimensions,
        role_plan=tuple(asdict(role_plan) for role_plan in run_state.plan.role_plan),
        tool_results=tuple(_frozen_tool_result(result) for result in run_state.tool_results),
        audited_findings=tuple(_frozen_finding_set(finding_set) for finding_set in run_state.audited_findings),
        auditor=asdict(run_state.auditor),
        provider_runs=provider_runs,
        live_run_measurement=measurement,
        pm_synthesis=asdict(run_state.pm_synthesis) if run_state.pm_synthesis is not None else None,
        pm_fallback_reason=run_state.pm_fallback_reason,  # type: ignore[arg-type]
        # NEW EMISSION passes the runtime boundary here, at the freeze site.
        # p36_pm_gate_failure_code protects only callers that choose to use it, and
        # a code reaching this line has already escaped every one of them -- this is
        # the last point before it becomes a frozen fact. Historical
        # DESERIALIZATION is deliberately untouched: an artifact frozen before the
        # structural precondition existed carries note_fact_contract, and rejecting
        # it on read would make a saved review unreadable rather than un-writable.
        pm_gate_failure_code=(
            p36_pm_gate_failure_code(run_state.pm_gate_failure_code)
            if run_state.pm_gate_failure_code is not None
            else None
        ),  # type: ignore[arg-type]
        open_questions=run_state.open_questions,
        synthesis_evidence_references=synthesis_refs,
        warning_codes=warning_codes,
        tool_result_count=len(run_state.tool_results),
        frozen_at=frozen_at,
    )


def _frozen_tool_result(result: ToolResult) -> dict:
    return {
        "tool_name": result.tool_name,
        "role_name": result.role_name,
        "status": result.status,
        "evidence_tier": result.evidence_tier,
        "data_mode": result.data_mode,
        "source_key": result.source_key,
        "source_label": result.source_label,
        "availability": result.availability,
        "freshness": result.freshness,
        # One of the TWO freeze sites that keep the raw datetime; the other is
        # deterministic_standalone._frozen_result. Every rendering path calls
        # .date() first, so midnight is a widening there; here it is written to an
        # immutable record and a later reader cannot tell a widened DATE from an
        # observed TIME. A calculation only ever knows a date, and the invariant
        # that keeps that readable -- calc as_of is always midnight UTC -- is
        # pinned by test_every_calculation_as_of_is_a_widened_date_never_a_timestamp.
        "as_of": result.as_of,
        "scope": result.scope,
        "caveat_codes": result.caveat_codes,
        "evidence_refs": result.evidence_refs,
        "summary_payload": result.summary_payload,
        "provenance": result.provenance,
        "latency_ms": result.latency_ms,
        "estimated_cost": result.estimated_cost,
        "is_mock": result.is_mock,
        "contract_version": result.contract_version,
    }


def _frozen_finding_set(finding_set: RoleFindingSet) -> dict:
    return {
        "role_name": finding_set.role_name,
        "role_status": finding_set.role_status,
        "findings": tuple(
            {
                "finding_type": finding.finding_type,
                "claim_text": replace_internal_display_tokens(finding.claim_text) or "",
                "evidence_refs": finding.evidence_refs,
                "caveat_codes": finding.caveat_codes,
            }
            for finding in finding_set.findings
        ),
        "warning_codes": finding_set.warning_codes,
        "unavailable_reason": finding_set.unavailable_reason,
        "live_report_markdown": replace_internal_display_tokens(finding_set.live_report_markdown),
        "analysis_status": finding_set.analysis_status,
        "analyst_note_failure_code": finding_set.analyst_note_failure_code,
        "analyst_atom_outcomes": tuple(
            {
                "function": function,
                "claim_type": claim_type,
                "outcome_code": outcome_code,
            }
            for function, claim_type, outcome_code in finding_set.analyst_atom_outcomes
        ),
        # Private frozen audit metadata. This is the ONLY projection that carries
        # it; the reader-safe role summary, report projections and progress reads
        # deliberately do not.
        # Frozen AS COMPUTED by the originating run. None means this role did not
        # run the new path; a historical artifact simply has no field, reads as
        # None, and is never given a reconstructed one -- a basis re-derived from
        # today's role rules would describe a run that did not happen.
        "evidence_basis": (
            finding_set.evidence_basis.model_dump(mode="python")
            if finding_set.evidence_basis is not None
            else None
        ),
        "fact_contract_failure_counts": tuple(
            {"cause": str(entry["cause"]), "count": int(entry["count"])}
            for entry in finding_set.fact_contract_failure_counts
        ),
    }


def _role_summary_from_findings(finding_set: RoleFindingSet) -> SavedAgentTeamRoleSummaryRead:
    role = role_definition(finding_set.role_name)  # type: ignore[arg-type]
    refs = _ordered_refs(_union_refs(finding_set.findings))
    if finding_set.role_status == "skipped" and finding_set.role_name in PUBLIC_ANALYST_ROLES:
        refs = ("trade_intent_summary",)
    summary = finding_set.deterministic_summary_markdown
    if summary is None and finding_set.findings:
        summary = replace_internal_display_tokens(" ".join(finding.claim_text for finding in finding_set.findings))
    provider_status = "ok" if finding_set.role_status == "completed" else "skipped"
    return SavedAgentTeamRoleSummaryRead(
        role_name=finding_set.role_name,
        display_name=role.display_name,
        role_status=finding_set.role_status,  # type: ignore[arg-type]
        provider_status=provider_status,
        summary_markdown=summary,
        live_report_markdown=replace_internal_display_tokens(finding_set.live_report_markdown),
        analysis_status=finding_set.analysis_status,
        analyst_note_failure_code=finding_set.analyst_note_failure_code,
        evidence_references=refs,
        warning_codes=finding_set.warning_codes,
        unavailable_reason=finding_set.unavailable_reason,
    )


def _portfolio_manager_finding_set(
    audited_findings: tuple[RoleFindingSet, ...],
    open_questions: tuple[str, ...],
) -> RoleFindingSet:
    refs = _synthesis_evidence_references(audited_findings)
    event_clauses = [
        (
            "Company-event metadata was included as background only."
            if "public_events_calendar" in refs
            else "Reviewed company-event metadata remains an uncited context gap."
        ),
        (
            "FRED macro calendar metadata was included as background only."
            if "economic_awareness_snapshot" in refs
            else "FRED macro calendar metadata remains unavailable or uncited context."
        ),
        *((("FMP end-of-day market context was included as background only.",) if "public_market_context" in refs else ())),
    ]
    return RoleFindingSet(
        role_name="portfolio_manager_agent",
        role_status="completed",
        findings=(
            RoleFinding(
                finding_type="ignored_risk",
                claim_text=(
                    "Portfolio Manager synthesis groups deterministic risk flags, freshness gaps, "
                    "scope caveats, and context not reviewed."
                )
                + " "
                + " ".join(event_clauses)
                + (" Open questions remain for manual review." if open_questions else ""),
                evidence_refs=refs,
            ),
        ),
        warning_codes=(),
    )


def _synthesis_markdown(
    evidence: SavedEvidencePackageRead,
    audited_findings: tuple[RoleFindingSet, ...],
    evidence_refs: tuple[str, ...],
    open_questions: tuple[str, ...],
    *,
    tool_results: tuple[ToolResult, ...],
    report_generated_at: datetime,
    pm_synthesis: PmSynthesis | None = None,
    pm_fallback_reason: str | None = None,
) -> str:
    before_after = evidence.before_after_portfolio_impact
    concentration = evidence.concentration_risk_drift
    groups = before_after.trade_impact_narrative_groups
    proceed_statements = groups.proceed_statements if groups is not None else ()
    not_reviewed_statement = groups.not_reviewed_statement if groups is not None else None
    verify_statement = groups.verify_statement if groups is not None else None
    title = _trade_review_title(evidence)
    headline = _summary_headline(proceed_statements, before_after)
    sections = (
        title,
        "",
        "_Read-only analysis for your manual review. Not advice, not a recommendation, and not an instruction to trade._",
        "",
        "## Summary",
        "What would I be ignoring if I acted manually now? What you would be ignoring is organized below from frozen saved evidence only.",
        _summary_paragraph(evidence, headline=headline),
        *_pm_synthesis_lines(pm_synthesis, fallback_reason=pm_fallback_reason),
        "",
        "## If you proceed",
        *_markdown_paragraphs(
            proceed_statements
            or (
                "Trade-impact narrative statements were not frozen with this saved package, so this section cannot be reconstructed without recomputation.",
            )
        ),
        "",
        "## Exposure before and after",
        *_exposure_table_blocks(before_after),
        "",
        "## Reference points",
        *_reference_point_lines(concentration),
        "",
        "## Market context",
        *_market_context_lines(tool_results),
        "",
        "## Risk and scope notes",
        *_risk_scope_lines(evidence, cited_refs=evidence_refs),
        "",
        *(("## Open questions", *open_questions, "") if open_questions else ()),
        "## What was not reviewed",
        *_markdown_paragraphs(
            (
                not_reviewed_statement
                or "Fund holdings, public events, taxes, and accounts outside the reviewed scope were not reviewed in the saved package.",
            )
        ),
        *_markdown_list_items(_unavailable_inventory(evidence, cited_refs=evidence_refs)),
        "",
        "## Verify before acting",
        *_markdown_paragraphs(
            (
                verify_statement
                or "Verify the saved scope, confirm the latest broker snapshot, check current prices, and review any missing public context.",
            )
        ),
        "",
        "---",
        _document_footer(evidence),
    )
    document = "\n".join(line for line in sections if line is not None)
    document = replace_internal_display_tokens(document) or ""
    if find_internal_display_tokens(document):
        raise ValueError("tool-mediated document contains an internal display token")
    return document


def _pm_synthesis_lines(
    synthesis: PmSynthesis | None,
    *,
    fallback_reason: str | None,
) -> tuple[str, ...]:
    if synthesis is None:
        if fallback_reason == "gate_drop":
            return (
                "",
                "A live Portfolio Manager synthesis was generated for this report but did not pass its safety checks and was omitted. The summary above is deterministic.",
            )
        if fallback_reason == "unavailable":
            return (
                "",
                "A live Portfolio Manager synthesis was not available for this run. The summary above is deterministic.",
            )
        return ()
    tension_lines = (
        ("", "Where the evidence pulls apart:", *_markdown_list_items(synthesis.evidence_tensions))
        if synthesis.evidence_tensions
        else ()
    )
    verification_lines = tuple(
        f"{index}. {item}" for index, item in enumerate(synthesis.verification_priorities, start=1)
    )
    return (
        "",
        "**Portfolio Manager synthesis** (AI-generated analysis of the saved evidence; verified against this report's frozen calculations):",
        "",
        synthesis.evidence_weighting,
        *tension_lines,
        "",
        "Verify first:",
        *verification_lines,
        "",
        synthesis.trust_assessment,
    )


def _p36_pm_candidate_scan_failure_code(
    *,
    evidence: SavedEvidencePackageRead,
    audited_findings: tuple[RoleFindingSet, ...],
    open_questions: tuple[str, ...],
    tool_results: tuple[ToolResult, ...],
    report_generated_at: datetime,
    pm_synthesis: PmSynthesis,
) -> str | None:
    """Validate the exact PM-bearing document before its typed content can freeze."""

    try:
        synthesis_references = _synthesis_evidence_references(audited_findings)
        candidate = _synthesis_markdown(
            evidence,
            audited_findings,
            synthesis_references,
            open_questions,
            tool_results=tool_results,
            report_generated_at=report_generated_at,
            pm_synthesis=pm_synthesis,
        )
        validate_agent_team_report_output(
            {
                "final_synthesis_markdown": candidate,
                "evidence_references": synthesis_references,
            },
            label="p36 PM final-synthesis candidate",
            evidence_package=evidence,
        )
    except (TypeError, ValueError) as exc:
        return _p36_pm_read_contract_failure_code(exc)
    return None


def _p36_pm_read_contract_failure_code(error: Exception) -> str:
    """Map candidate-scan errors to the closed frozen PM diagnostic vocabulary."""

    message = str(error).lower()
    if "forbidden private" in message or "private identifier" in message or "secret-like" in message:
        return "private_leak_blocked"
    if "source url" in message or "raw source reference" in message:
        return "source_leak_blocked"
    if "invented technical level" in message:
        return "invented_metric_blocked"
    if "display_token_blocked" in message or "internal display token" in message:
        return "display_token_blocked"
    if "evidence outside" in message or "cites unavailable" in message or "not citable" in message:
        return "evidence_reference_blocked"
    return "read_contract_validation_blocked"


def _trade_review_title(evidence: SavedEvidencePackageRead) -> str:
    action = _trade_action_label(evidence)
    # The frozen nickname remains scope metadata only; summaries never project it.
    return f"# Trade review: {action} - reviewed account - {_long_date(evidence.source_snapshot.generated_at)}"


def _trade_action_label(evidence: SavedEvidencePackageRead) -> str:
    symbol = (evidence.trade_intent_summary.symbol_or_underlying or "instrument").upper()
    flow = evidence.trade_intent_summary.supported_flow
    if flow in {"stock_buy", "etf_buy"}:
        return f"Buy {symbol}"
    if flow == "stock_sell_trim":
        return f"Review stock trim for {symbol}"
    if flow == "etf_sell_trim":
        return f"Review ETF trim for {symbol}"
    return f"{evidence.trade_intent_summary.review_flow_label} for {symbol}"


def _long_date(value: datetime) -> str:
    return value.strftime("%B %d, %Y").replace(" 0", " ")


def _summary_headline(
    proceed_statements: tuple[str, ...],
    before_after: object,
) -> str:
    for statement in proceed_statements:
        if "semiconductor-classified holdings" in statement.lower() or "position" in statement.lower():
            return statement
    summary = getattr(before_after, "summary_label", None)
    if summary:
        return str(summary)
    return "The saved exposure impact was unavailable, so this report names the gap instead of reconstructing it."


def _summary_paragraph(evidence: SavedEvidencePackageRead, *, headline: str) -> str:
    flow_label = evidence.trade_intent_summary.review_flow_label.removesuffix(" review").lower()
    return (
        f"This saved report covers the saved {flow_label} "
        f"for reviewed account using frozen evidence only. **{headline}**"
    )


def _markdown_paragraphs(lines: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(line.strip() for line in lines if line and line.strip())


def _markdown_list_items(lines: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(f"- {line.strip()}" for line in lines if line and line.strip())


def _exposure_table_blocks(section) -> tuple[str, ...]:
    if section.availability not in {"available", "limited"}:
        return (
            section.summary_label
            or "Your account positions were not available for this run, so exposure could not be computed.",
        )
    labels = tuple(section.detail_labels)
    tables: list[tuple[str, list[str]]] = []
    current_title: str | None = None
    current_rows: list[str] = []
    for label in labels:
        if label == "Trade-impact narrative:":
            break
        if ": Row | Before $ | Before % | Trade Delta $ | After $ | After %." in label:
            if current_title is not None:
                tables.append((current_title, current_rows))
            current_title = label.split(": Row |", 1)[0]
            current_rows = []
            continue
        if current_title is not None and " | " in label:
            current_rows.append(label)
    if current_title is not None:
        tables.append((current_title, current_rows))
    blocks: list[str] = []
    if section.summary_label:
        blocks.append(section.summary_label)
    for title, rows in tables:
        blocks.extend(_markdown_exposure_table(title, rows))
    if not tables:
        blocks.append("Frozen before/after table rows were not available in this saved package.")
    return tuple(blocks)


def _markdown_exposure_table(title: str, row_labels: list[str]) -> tuple[str, ...]:
    rows: list[str] = []
    for label in row_labels:
        cells = tuple(cell.strip().rstrip(".") for cell in label.split(" | "))
        if len(cells) != 6:
            continue
        rows.append(f"| {cells[0]} | {cells[1]} | {cells[2]} | {cells[3]} | {cells[4]} | {cells[5]} |")
    if not rows:
        return (f"{title}: no frozen rows were available.",)
    return (
        f"{title}.",
        "| Row | Before $ | Before % | Trade Delta $ | After $ | After % |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
        *rows,
    )


def _reference_point_lines(section) -> tuple[str, ...]:
    if section.availability not in {"available", "limited"}:
        return (section.summary_label or "Reference-point findings were not available in this saved package.",)
    lines = [section.summary_label] if section.summary_label else []
    lines.extend(label for label in section.detail_labels if label)
    if not lines:
        lines.append("Reference-point findings were not available in this saved package.")
    return tuple(lines)


def _market_context_lines(tool_results: tuple[ToolResult, ...]) -> tuple[str, ...]:
    result = next(
        (
            item
            for item in tool_results
            if item.tool_name == "market_context_snapshot" and item.availability in {"available", "limited"}
        ),
        None,
    )
    if result is None:
        return ("Saved end-of-day market context was not available for this report run.",)
    rows = _market_context_display_rows(result)
    if not rows:
        return ("Saved end-of-day market context was available, but no reviewed indicator rows were frozen.",)
    return (
        "FMP end-of-day market context is frozen background only; it is not live pricing.",
        "| Indicator | Frozen value or category |",
        "| --- | ---: |",
        *rows,
    )


def _market_context_display_rows(result: ToolResult) -> list[str]:
    """Render only reviewed display-mapped market facts, without duplicate metadata."""

    rows: list[str] = []
    seen_semantics: set[str] = set()
    omitted_unmapped = False
    aliases = {
        "market_context_as_of_date": "as_of_date",
        "market_context_freshness_category": "freshness_category",
    }
    for fact in prompt_fact_labels_for_tool_result(result):
        fact_key = str(fact["fact_key"])
        semantic_key = aliases.get(fact_key, fact_key)
        if semantic_key in seen_semantics:
            continue
        display_label = FACT_DISPLAY_LABELS.get(fact_key)
        if display_label is None:
            omitted_unmapped = True
            continue
        seen_semantics.add(semantic_key)
        value = replace_internal_display_tokens(fact["value_label"]) or "Unlabeled review detail."
        rows.append(f"| {display_label} | {value} |")
    if omitted_unmapped:
        rows.append("| Omitted indicator | A reviewed indicator was omitted because its display label was unavailable. |")
    return rows


def _risk_scope_lines(
    evidence: SavedEvidencePackageRead,
    *,
    cited_refs: tuple[str, ...],
) -> tuple[str, ...]:
    scope_labels = display_labels_for_codes(evidence.scope_state.scope_caveat_codes)
    account_line = (
        "Account-level feasibility was evaluated in the saved scope."
        if evidence.scope_state.account_level_feasibility_evaluated
        else "Account-level feasibility was not evaluated in the saved scope."
    )
    lines = [
        account_line,
    ]
    if not scope_labels.unknown_tokens:
        lines.append(f"Scope caveats: {render_display_list(scope_labels.labels) if scope_labels.labels else 'none'}.")
    if evidence.freshness.broker_snapshot_freshness_label:
        lines.append(_sentence(evidence.freshness.broker_snapshot_freshness_label))
    if evidence.freshness.market_quote_freshness_label:
        lines.append(_sentence(evidence.freshness.market_quote_freshness_label))
    if "public_events_calendar" in cited_refs:
        lines.append("Company-event metadata was included as background only.")
    if "economic_awareness_snapshot" in cited_refs:
        lines.append("FRED macro calendar metadata was included as economic context only.")
    if "public_market_context" in cited_refs:
        lines.append("FMP end-of-day market context was included as background only.")
    gaps = _unavailable_inventory(evidence, cited_refs=cited_refs)
    if gaps:
        lines.append(f"Unavailable or not-reviewed context: {render_display_list(gaps)}.")
    return tuple(lines)


def _document_footer(evidence: SavedEvidencePackageRead) -> str:
    broker_freshness = evidence.freshness.broker_snapshot_freshness_label or "saved account sync"
    market_freshness = evidence.freshness.market_quote_freshness_label or "saved end-of-day prices"
    return (
        "_Reference points are common rule-of-thumb levels used to organize this report. "
        "They are not personalized limits, targets, or recommendations. "
        f"{_sentence(broker_freshness)} {_sentence(market_freshness)} End-of-day prices are not live._"
    )


def _sentence(value: str) -> str:
    text = value.strip()
    return text if text.endswith((".", "!", "?")) else f"{text}."


def _role_digest_lines(audited_findings: tuple[RoleFindingSet, ...]) -> tuple[str, ...]:
    lines: list[str] = []
    for finding_set in audited_findings:
        if finding_set.role_name == "portfolio_manager_agent":
            continue
        role = role_definition(finding_set.role_name)  # type: ignore[arg-type]
        if finding_set.findings:
            digest = _first_sentence(
                replace_internal_display_tokens(" ".join(finding.claim_text for finding in finding_set.findings))
                or ""
            )
        elif finding_set.unavailable_reason:
            digest = display_label_for_code(finding_set.unavailable_reason)
        else:
            digest = "no citable saved evidence was available"
        lines.append(f"{role.display_name}: {digest}")
    return tuple(lines)


def _first_sentence(text: str) -> str:
    cleaned = " ".join(text.split())
    if not cleaned:
        return "no summary available"
    match = re.search(r"(?<=[.!?])\s", cleaned)
    if match:
        return cleaned[: match.start()].strip()
    return cleaned


def _unavailable_inventory(
    evidence: SavedEvidencePackageRead,
    *,
    cited_refs: tuple[str, ...] = (),
) -> tuple[str, ...]:
    unavailable: list[str] = []
    for section in (
        evidence.before_after_portfolio_impact,
        evidence.market_quote_freshness,
        evidence.economic_awareness_snapshot,
        evidence.market_mood_snapshot,
    ):
        if section.availability not in {"available", "limited"}:
            unavailable.append(display_label_for_section(section.section_key))
    if evidence.public_evidence is not None:
        for section in (
            evidence.public_evidence.public_fundamentals_snapshot,
            evidence.public_evidence.public_news_snapshot,
            evidence.public_evidence.public_events_calendar,
            evidence.public_evidence.public_technical_context,
            evidence.public_evidence.public_market_context,
        ):
            if section.section_key in cited_refs:
                continue
            if section.availability not in {"available", "limited"}:
                unavailable.append(display_label_for_section(section.section_key))
    if not unavailable:
        return ("No unavailable saved-evidence sections were flagged by the deterministic inventory.",)
    return tuple(dict.fromkeys(unavailable))


def _received_refs_by_role(results_by_role: dict[str, tuple[ToolResult, ...]]) -> dict[str, frozenset[str]]:
    return {role: frozenset(_received_refs(results)) for role, results in results_by_role.items()}


def _received_refs(results: tuple[ToolResult, ...]) -> tuple[str, ...]:
    refs: list[str] = []
    for result in results:
        if result.availability in {"available", "limited"}:
            refs.extend(result.evidence_refs)
    return tuple(dict.fromkeys(refs))


def _gap_refs(role_results: tuple[ToolResult, ...]) -> tuple[str, ...]:
    for result in role_results:
        if result.tool_name == "evidence_gap_inspector":
            refs = result.summary_payload.get("unavailable_evidence_refs", ())
            if isinstance(refs, tuple):
                return tuple(str(ref) for ref in refs if str(ref) in GAPPABLE_SECTIONS)
            if isinstance(refs, list):
                return tuple(str(ref) for ref in refs if str(ref) in GAPPABLE_SECTIONS)
    return ()


def _gap_warning(ref: str) -> str:
    return f"{ref}_unavailable"


def _public_unavailable_reason(role_name: str, degrade_reason: str | None) -> str:
    if role_name == "news_analyst":
        return "public_news_context_unavailable"
    if role_name == "technical_analyst":
        return "public_technical_context_unavailable"
    if degrade_reason:
        return degrade_reason
    return "public_fundamentals_context_unavailable"


def _public_claim_text(role_name: str, *, limited: bool) -> str:
    limited_sentence = " Some public evidence is limited and remains background context." if limited else ""
    if role_name == "fundamentals_analyst":
        return (
            "Reviewed public company profile context is background that could be overlooked."
            f"{limited_sentence}"
        )
    if role_name == "technical_analyst":
        return "Market quote freshness is public context that could be overlooked during manual review."
    return "Reviewed public context is background that could be overlooked during manual review."


def _public_sections(evidence: SavedEvidencePackageRead):
    if evidence.public_evidence is None:
        return ()
    return (
        evidence.public_evidence.public_company_profile,
        evidence.public_evidence.public_fundamentals_snapshot,
        evidence.public_evidence.public_news_snapshot,
        evidence.public_evidence.public_events_calendar,
        evidence.public_evidence.public_technical_context,
        evidence.public_evidence.public_market_context,
    )


def _agent_safe_sections(evidence: SavedEvidencePackageRead):
    return (
        evidence.portfolio_impact_summary,
        evidence.before_after_portfolio_impact,
        evidence.concentration_risk_drift,
        evidence.cash_collateral_caveats,
        evidence.options_exposure_summary,
        evidence.market_quote_freshness,
        evidence.economic_awareness_snapshot,
        evidence.market_mood_snapshot,
    )


def _catalog_section_for_saved_section(section, *, tier: str) -> EvidenceCatalogSection:
    return EvidenceCatalogSection(
        section_key=section.section_key,
        availability=section.availability,
        evidence_tier=(
            "public" if section.section_key in {"market_quote_freshness", "economic_awareness_snapshot"} else tier
        ),
        freshness_category=_freshness_category(section.summary_label),
        caveat_codes=section.caveat_codes,
    )


def _catalog_section_for_public_section(section) -> EvidenceCatalogSection:
    return EvidenceCatalogSection(
        section_key=section.section_key,
        availability=section.availability,
        evidence_tier="public",
        freshness_category=getattr(section, "freshness_category", None),
        caveat_codes=section.caveat_codes,
    )


def _freshness_category(label: str | None) -> str | None:
    # T18-F2: delegates to the shared gate-module helper so the deterministic
    # floor wording and the category-gate vocabulary can never drift apart.
    return freshness_category_from_label(label)


def _registry_from_catalog(catalog: EvidenceCatalog) -> dict[str, ToolRegistryEntry]:
    default = default_tool_registry()
    return {tool.tool_name: default[tool.tool_name] for tool in catalog.tools if tool.tool_name in default}


def _open_questions_from_contradictions(contradictions: tuple[Contradiction, ...]) -> tuple[str, ...]:
    return tuple(
        f"{display_label_for_section(item.evidence_ref)} has conflicting freshness or availability framing across reviewed roles."
        for item in contradictions
    )


def _union_refs(findings: tuple[RoleFinding, ...]) -> tuple[str, ...]:
    refs: list[str] = []
    for finding in findings:
        refs.extend(finding.evidence_refs)
    return tuple(dict.fromkeys(refs))


def _synthesis_evidence_references(finding_sets: tuple[RoleFindingSet, ...]) -> tuple[str, ...]:
    refs: list[str] = []
    for finding_set in finding_sets:
        if finding_set.role_name == "portfolio_manager_agent":
            continue
        for finding in finding_set.findings:
            refs.extend(finding.evidence_refs)
    allowed = usable_content_by_role()["portfolio_manager_agent"]
    return _ordered_refs(tuple(ref for ref in refs if ref in allowed))


def _ordered_refs(refs: tuple[str, ...]) -> tuple[str, ...]:
    unique = set(refs)
    return tuple(ref for ref in CANONICAL_EVIDENCE_ORDER if ref in unique)


def _top_level_warning_codes(
    role_summaries: tuple[SavedAgentTeamRoleSummaryRead, ...],
    auditor: AuditorRecord,
) -> tuple[str, ...]:
    public_roles = [summary for summary in role_summaries if summary.role_name in PUBLIC_ANALYST_ROLES]
    completed = [summary for summary in public_roles if summary.role_status == "completed"]
    if not completed:
        coverage = "public_evidence_roles_skipped"
    elif len(completed) < len(public_roles):
        coverage = "public_evidence_partial_coverage"
    else:
        coverage = "public_evidence_roles_included"
    warnings: list[str] = [coverage]
    warnings.extend(auditor.eval_flags)
    return tuple(dict.fromkeys(warnings))


__all__ = [
    "AUDIT_VERSION",
    "GAPPABLE_SECTIONS",
    "MAX_PLANNER_REPASSES",
    "MAX_ROLES",
    "MAX_TOOL_CALLS_PER_ROLE",
    "MAX_TOOL_CALLS_TOTAL",
    "PLAN_VERSION",
    "PROVIDER_MODE",
    "AuditorRecord",
    "Contradiction",
    "EvidenceCatalog",
    "EvidenceCatalogSection",
    "EvidenceCatalogTool",
    "PlannerPlan",
    "PlannedToolRequest",
    "RoleFinding",
    "RoleFindingSet",
    "RolePlan",
    "ToolMediatedRunState",
    "audit_findings",
    "build_evidence_catalog",
    "build_planner_plan",
    "build_role_findings",
    "build_tool_mediated_agent_team_summary",
    "build_tool_mediated_agent_team_summary_from_provider_resolution",
    "run_tool_mediated_agent_team",
    "usable_content_by_role",
]
