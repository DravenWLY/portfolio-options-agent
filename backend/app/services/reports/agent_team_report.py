"""On-demand Agent Team report generation from saved review evidence."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
import os
from typing import TYPE_CHECKING, Literal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import ConfigurationError
from app.observability import log_pipeline_stage
# Model only, never the pre_trade_checks services: the coordinator already imports
# this module, and importing back across that seam would close a cycle.
from app.models.pre_trade_check import PreTradeCheckRun
from app.models.report_thread import ReportThread
from app.schemas.reports import (
    AgentTeamGenerationLimitationNotice,
    AgentTeamGenerationNotReadyDetailRead,
    AgentTeamGenerationNotReadyReasonCode,
    PublicEvidenceLaneRead,
    PublicEvidencePreparationRead,
    SavedAgentTeamRoleSummaryRead,
    SavedAgentTeamSummaryRead,
    SavedEvidencePackageRead,
    SavedPublicEvidencePackageRead,
    SavedPublicEvidenceSectionRead,
    SavedReviewArtifactRead,
    FUND_EVIDENCE_LIMITATION_NOTICE,
    UNIFIED_PRE_TRADE_CHECK_CONTRACT,
)
from app.schemas.trade_review_workspace import InstrumentIdentityRead
from app.services.agent_team.safety.report_output_safety import validate_agent_team_report_output
from app.services.agent_team.agents.roles import role_registry
from app.services.economic_calendar import EconomicCalendarSnapshot
from app.services.reports.crud import saved_review_artifact_for_thread
from app.services.pre_trade_checks.specialist_analysis import (
    specialist_analysis_fields,
    specialist_analysis_from_summary,
)
from app.services.reports.public_evidence import (
    EdgarCompanyProfileClient,
    EdgarCompanyProfileSourcePolicy,
    EdgarRecentFilingsClient,
    EdgarRecentFilingsSourcePolicy,
    build_public_evidence_projection,
    build_public_role_evidence_projection,
)
from app.services.reports.source_snapshots import (
    FmpFundamentalsExecutionContext,
    FmpFundamentalsSourcePolicy,
    FredMacroSeriesExecutionContext,
    FredMacroSeriesSourcePolicy,
)
from app.services.market_data.eod_history import MarketContextExecutionContext, MarketContextPolicy

if TYPE_CHECKING:
    from collections.abc import Mapping

    from app.services.agent_team.llm_clients.factory import LLMProviderResolution

AgentTeamReportGenerationMode = Literal["deterministic_template", "provider_unavailable", "tool_mediated"]
BackendAgentTeamReportGenerationMode = Literal["deterministic_template", "tool_mediated"]

P36_LIVE_LANES_ENV = "POA_P36_LIVE_LANES"
_P36_LIVE_LANE_NAMES = frozenset({"risk", "public", "pm"})

_PUBLIC_ROLE_NAMES: frozenset[str] = frozenset(
    {"fundamentals_analyst", "news_analyst", "technical_analyst"}
)
_PORTFOLIO_ROLE_EVIDENCE = (
    "trade_intent_summary",
    "scope_state",
    "actionability",
    "account_readiness",
    "freshness",
    "portfolio_impact_summary",
    "concentration_risk_drift",
    "liquidity_collateral_caveats",
    "options_exposure_summary",
    "market_quote_freshness",
)

# Deterministic, provider-safe public-role narrative. Digit-free and
# non-directional by construction so the invented-level/metric guards and the
# advice-phrase guard cannot trip on generated output.
_PUBLIC_ROLE_TEMPLATES: dict[str, str] = {
    "fundamentals_analyst": (
        "Fundamentals analyst briefing for {symbol}: public company context you "
        "might overlook. It summarizes reviewed public company and fundamentals "
        "evidence only ({sections}), states what is missing as qualitative context, "
        "and leaves all calculations to deterministic backend services."
    ),
    "news_analyst": (
        "News analyst briefing for {symbol}: public event context you might "
        "overlook. It summarizes reviewed public news and event evidence only "
        "({sections}) and notes unavailable context without price-movement "
        "predictions or event-timing directives."
    ),
    "technical_analyst": (
        "Technical analyst briefing for {symbol}: reviewed public market context "
        "you might overlook. It summarizes reviewed public technical evidence only "
        "({sections}) using non-directional qualitative framing, without invented "
        "indicator values or directional calls."
    ),
}
_PUBLIC_ROLE_LIMITED_CAVEAT = (
    "One or more cited public sections are limited or stale; treat that context as "
    "partial and verify it manually."
)


@dataclass(frozen=True)
class ToolMediatedGenerationGateDecision:
    allowed: bool
    refusal: AgentTeamGenerationNotReadyDetailRead | None = None

    def __post_init__(self) -> None:
        if self.allowed == (self.refusal is not None):
            raise ValueError("tool-mediated generation gate decision is inconsistent")


class AgentTeamGenerationNotReadyError(RuntimeError):
    """Closed-contract refusal raised by the service boundary."""

    def __init__(self, detail: AgentTeamGenerationNotReadyDetailRead) -> None:
        super().__init__(detail.code)
        self.detail = detail


def _now_utc() -> datetime:
    return datetime.now(UTC)


def resolve_backend_agent_team_report_generation_mode(
    env: "Mapping[str, str] | None" = None,
) -> BackendAgentTeamReportGenerationMode:
    """Resolve the backend-only report generation mode without client input."""

    values = env if env is not None else os.environ
    raw = values.get("POA_AGENT_TEAM_REPORT_GENERATION_MODE", "").strip().lower()
    if raw in {"tool_mediated", "tool-mediated", "tool_mediated_mock", "tool_mediated_live"}:
        return "tool_mediated"
    return "deterministic_template"


def resolve_agent_team_report_provider_resolution(env: "Mapping[str, str] | None" = None) -> "LLMProviderResolution":
    """Resolve the backend-owned provider only after tool-mediated mode is enabled."""

    from app.services.agent_team.llm_clients.factory import resolve_llm_provider_from_env

    return resolve_llm_provider_from_env(env)


def resolve_p36_live_lane_flags(env: "Mapping[str, str] | None" = None) -> tuple[bool, bool, bool]:
    """Resolve the backend-only P36 live-lane subset without client input."""

    values = env if env is not None else os.environ
    raw = values.get(P36_LIVE_LANES_ENV, "")
    if not raw.strip():
        return False, False, False
    lanes = frozenset(part.strip().lower() for part in raw.split(","))
    unknown = lanes - _P36_LIVE_LANE_NAMES
    if unknown:
        raise ConfigurationError(f"{P36_LIVE_LANES_ENV} contains unsupported lane names")
    return "risk" in lanes, "public" in lanes, "pm" in lanes


def _report_thread_for_update(db: Session, user_id: UUID, thread_id: UUID) -> ReportThread | None:
    """Lock the saved artifact so evidence freeze and summary writes cannot race."""

    return db.scalar(
        select(ReportThread)
        .where(
            ReportThread.id == thread_id,
            ReportThread.user_id == user_id,
            ReportThread.deleted_at.is_(None),
        )
        .with_for_update()
    )


def evaluate_tool_mediated_generation_readiness_for_thread(
    db: Session,
    user_id: UUID,
    thread_id: UUID,
) -> ToolMediatedGenerationGateDecision | None:
    """Evaluate only frozen saved evidence before route-level provider resolution."""

    report_thread = _report_thread_for_update(db, user_id, thread_id)
    if report_thread is None or not isinstance(report_thread.saved_artifact_json, dict):
        return None
    return _tool_mediated_generation_gate_decision(report_thread)


def evaluate_unified_pre_trade_generation_preflight_for_thread(
    db: Session,
    user_id: UUID,
    thread_id: UUID,
) -> ToolMediatedGenerationGateDecision | None:
    """Validate a frozen UPTC package without requiring complete public lanes.

    The ordinary Reports generation gate intentionally requires the reviewed
    public-evidence lanes needed by that legacy endpoint.  UPTC has a different
    contract: honest unavailable, limited, stale, and not-reviewed sections are
    role-local inputs, not a reason to suppress every specialist attempt.  This
    preflight therefore checks only that the frozen artifact can be rebuilt into
    the privacy-safe evidence package and has no runtime-tool requirement.
    """

    report_thread = _report_thread_for_update(db, user_id, thread_id)
    if report_thread is None or not isinstance(report_thread.saved_artifact_json, dict):
        return None
    try:
        artifact = saved_review_artifact_for_thread(report_thread)
        evidence = SavedEvidencePackageRead.from_saved_review_artifact(artifact)
        if evidence.requires_runtime_tools:
            return _not_ready_generation_decision("evidence_privacy_validation_failed")
    except (TypeError, ValidationError, ValueError):
        return _not_ready_generation_decision("evidence_privacy_validation_failed")

    # TEMPORARY, and narrow to funds. Everything else about the UPTC contract is
    # unchanged: unavailable, limited, stale and not-reviewed lanes stay role-local
    # inputs, and no other instrument class is checked here.
    #
    # A fund is refused only because the product cannot yet DESCRIBE a fund
    # honestly, not because a fund is riskier or less worth reviewing. Two
    # vocabularies disagree about the same lanes: _public_evidence_preparation_
    # readiness calls a fund's issuer lanes not_applicable, while the frozen
    # package a specialist reads calls them not_reviewed, and
    # _unavailable_inventory in tool_mediated_runner buckets not_applicable as
    # unavailable regardless. So a fund run would tell the reader that fund
    # fundamentals are missing, when the truth is that a fund has no issuer
    # financials to miss.
    #
    # REMOVE THIS BRANCH once the lane/section vocabularies are reconciled --
    # company_recent_filings versus public_events_calendar versus etf_fund_events
    # do not map one-to-one for a fund, which is why the fix is a contract change
    # and not a restamp. Codex B owns that reconciliation. Nothing else needs to
    # change here when it lands: delete the branch and its test.
    identity = evidence.trade_intent_summary.instrument_identity
    if identity.resolved_instrument_kind == "etf_or_fund":
        return _not_ready_generation_decision(
            "etf_evidence_contract_not_available",
            limitation_notice=FUND_EVIDENCE_LIMITATION_NOTICE,
        )
    return ToolMediatedGenerationGateDecision(allowed=True)


def is_unified_pre_trade_thread(db: Session, user_id: UUID, thread_id: UUID) -> bool:
    """Whether this artifact was built under the UPTC generation contract.

    Origin, not configuration, and there are two builders, so there are two
    stamps. Either one is sufficient and neither is inferred from artifact
    contents:

    * the admission ledger -- a UPTC coordinator run owns its report thread from
      admission onward, and construction writes the artifact onto that thread;
    * the creation stamp -- the Reports save path builds its own artifact with no
      admission row, and records the governing contract as it writes.

    The first signal alone was inert on the path that needed it. The one-click
    flow is three Reports-route calls and none of them admits a pre-trade check,
    so every real artifact fell through to the legacy gate and every specialist
    attempt was suppressed.

    Both remain facts about how the artifact was built. Neither can drift with an
    environment variable or a request body, and a later edit to the artifact
    cannot manufacture one: the stamp is closed-vocabulary and written once at
    creation.
    """

    admitted = (
        db.scalar(
            select(PreTradeCheckRun.id)
            .where(
                PreTradeCheckRun.user_id == user_id,
                PreTradeCheckRun.report_thread_id == thread_id,
            )
            .limit(1)
        )
        is not None
    )
    if admitted:
        return True

    report_thread = _report_thread_for_update(db, user_id, thread_id)
    if report_thread is None or not isinstance(report_thread.saved_artifact_json, dict):
        return False
    return report_thread.saved_artifact_json.get("generation_contract") == UNIFIED_PRE_TRADE_CHECK_CONTRACT


def evaluate_generation_readiness_for_thread(
    db: Session,
    user_id: UUID,
    thread_id: UUID,
) -> ToolMediatedGenerationGateDecision | None:
    """Apply the preflight belonging to the artifact's ORIGIN contract.

    Both gates are correct for their own callers and neither is relaxed here. The
    defect this fixes was routing, not policy: the registered Reports path applied
    the legacy endpoint's gate to UPTC artifacts, and that gate requires prepared
    public evidence, a resolved instrument, and an operating-company equity. UPTC's
    contract says honest unavailable, limited, stale and not-reviewed sections are
    role-local inputs and not a reason to suppress every specialist attempt. The
    implementation of that sentence existed and had exactly one caller, behind an
    unregistered route, so the one-click flow could never reach it.

    Declines are recorded in the frozen artifact before the caller is refused,
    because a decline the operator cannot attribute is what turned a clean gate
    refusal into an unexplained empty report.
    """

    if is_unified_pre_trade_thread(db, user_id, thread_id):
        decision = evaluate_unified_pre_trade_generation_preflight_for_thread(db, user_id, thread_id)
    else:
        # COMPATIBILITY PATH FOR HISTORICAL ARTIFACTS, not live policy. Do not
        # reason about this branch as though it protects current traffic.
        #
        # create_saved_review_artifact is the only creator of a saved artifact and
        # it rejects every source kind but trade_review_workspace, so every
        # artifact made from here on is stamped and takes the branch above. This
        # one serves rows that predate the stamp. Its public-evidence requirement
        # therefore applies to nothing new -- which is intended: it was the wrong
        # requirement for this product's contract, and requiring complete public
        # lanes is what suppressed every specialist attempt on the one-click flow.
        decision = evaluate_tool_mediated_generation_readiness_for_thread(db, user_id, thread_id)
    if decision is not None and not decision.allowed and decision.refusal is not None:
        record_generation_decline_reason(db, user_id, thread_id, decision.refusal.reason_codes)
    return decision


def record_generation_decline_reason(
    db: Session,
    user_id: UUID,
    thread_id: UUID,
    reason_codes: tuple[AgentTeamGenerationNotReadyReasonCode, ...],
) -> None:
    """Freeze the preflight decline reason as internal operator state.

    Committed in its own short transaction: the caller refuses the request
    immediately afterwards, and a reason that dies with the rolled-back request is
    the state we are trying to leave behind. The reader projection is untouched --
    the closed neutral notice vocabulary does not gain a member, and the API
    payload drops this field explicitly.

    Best effort by design. Failing to record a reason must not convert a clean
    preflight refusal into a request error: the refusal is the real answer and it
    still reaches the caller.
    """

    if not reason_codes:
        return
    try:
        report_thread = _report_thread_for_update(db, user_id, thread_id)
        if report_thread is None or not isinstance(report_thread.saved_artifact_json, dict):
            db.rollback()
            return
        payload = dict(report_thread.saved_artifact_json)
        payload["specialist_analysis_decline_reason"] = reason_codes[0]
        SavedReviewArtifactRead.model_validate(payload)
        report_thread.saved_artifact_json = payload
        db.add(report_thread)
        db.commit()
    except (TypeError, ValidationError, ValueError, SQLAlchemyError):
        db.rollback()


def _tool_mediated_generation_gate_decision(
    report_thread: ReportThread,
    *,
    source_replacement_attempted: bool = False,
) -> ToolMediatedGenerationGateDecision:
    try:
        artifact = saved_review_artifact_for_thread(report_thread)
        evidence = SavedEvidencePackageRead.from_saved_review_artifact(artifact)
    except (TypeError, ValidationError, ValueError):
        return _not_ready_generation_decision("evidence_privacy_validation_failed")

    if source_replacement_attempted:
        return _not_ready_generation_decision("frozen_evidence_replacement_forbidden")
    if artifact.public_evidence is None or evidence.public_evidence is None:
        return _not_ready_generation_decision("public_evidence_not_prepared")

    identity = evidence.trade_intent_summary.instrument_identity
    if identity.resolution_status == "declared_only":
        return _not_ready_generation_decision("instrument_kind_not_confirmed")
    if identity.resolution_status == "unresolved":
        return _not_ready_generation_decision("instrument_kind_unresolved")
    if identity.resolved_instrument_kind == "etf_or_fund":
        return _not_ready_generation_decision("etf_evidence_contract_not_available")
    if identity.resolved_instrument_kind != "operating_company_equity":
        return _not_ready_generation_decision("instrument_kind_unresolved")

    try:
        readiness = _public_evidence_preparation_readiness(
            identity=identity,
            public_evidence=artifact.public_evidence,
            evidence_state="frozen",
        )
    except (TypeError, ValidationError, ValueError):
        return _not_ready_generation_decision("evidence_privacy_validation_failed")
    if readiness.readiness == "ready":
        return ToolMediatedGenerationGateDecision(allowed=True)
    return ToolMediatedGenerationGateDecision(
        allowed=False,
        refusal=AgentTeamGenerationNotReadyDetailRead(
            readiness=readiness.readiness,
            reason_codes=("required_evidence_unavailable",),
        ),
    )


def _not_ready_generation_decision(
    reason_code: Literal[
        "public_evidence_not_prepared",
        "instrument_kind_not_confirmed",
        "instrument_kind_unresolved",
        "etf_evidence_contract_not_available",
        "evidence_privacy_validation_failed",
        "frozen_evidence_replacement_forbidden",
    ],
    *,
    limitation_notice: AgentTeamGenerationLimitationNotice | None = None,
) -> ToolMediatedGenerationGateDecision:
    return ToolMediatedGenerationGateDecision(
        allowed=False,
        refusal=AgentTeamGenerationNotReadyDetailRead(
            readiness="not_ready",
            reason_codes=(reason_code,),
            limitation_notice=limitation_notice,
        ),
    )


def prepare_public_evidence_for_thread(
    db: Session,
    user_id: UUID,
    thread_id: UUID,
    *,
    edgar_policy: EdgarCompanyProfileSourcePolicy | None = None,
    edgar_client: EdgarCompanyProfileClient | None = None,
    edgar_recent_filings_policy: EdgarRecentFilingsSourcePolicy | None = None,
    edgar_recent_filings_client: EdgarRecentFilingsClient | None = None,
    fmp_fundamentals_policy: FmpFundamentalsSourcePolicy | None = None,
    fmp_fundamentals_context: FmpFundamentalsExecutionContext | None = None,
    fmp_eod_history_policy: MarketContextPolicy | None = None,
    fmp_eod_history_context: MarketContextExecutionContext | None = None,
    economic_calendar_snapshot: EconomicCalendarSnapshot | None = None,
) -> PublicEvidencePreparationRead | None:
    """Freeze reviewed public evidence without resolving or invoking an LLM."""

    report_thread = _report_thread_for_update(db, user_id, thread_id)
    if report_thread is None or not isinstance(report_thread.saved_artifact_json, dict):
        return None

    try:
        artifact = saved_review_artifact_for_thread(report_thread)
        evidence = SavedEvidencePackageRead.from_saved_review_artifact(artifact)
    except (TypeError, ValidationError, ValueError):
        return None

    identity = evidence.trade_intent_summary.instrument_identity
    if artifact.public_evidence is not None:
        return _public_evidence_preparation_readiness(
            identity=identity,
            public_evidence=artifact.public_evidence,
            evidence_state="frozen",
        )

    public_evidence = _build_prepared_public_evidence(
        evidence=evidence,
        identity=identity,
        edgar_policy=edgar_policy,
        edgar_client=edgar_client,
        edgar_recent_filings_policy=edgar_recent_filings_policy,
        edgar_recent_filings_client=edgar_recent_filings_client,
        fmp_fundamentals_policy=fmp_fundamentals_policy,
        fmp_fundamentals_context=fmp_fundamentals_context,
        fmp_eod_history_policy=fmp_eod_history_policy,
        fmp_eod_history_context=fmp_eod_history_context,
        economic_calendar_snapshot=economic_calendar_snapshot,
    )
    try:
        # Reconstruct the full saved artifact before persistence so the new
        # frozen package crosses the same privacy and source validators as
        # ordinary saved-report readback.
        SavedReviewArtifactRead.model_validate(
            {
                **artifact.model_dump(mode="python"),
                "public_evidence": public_evidence.model_dump(mode="python"),
            }
        )
    except (TypeError, ValidationError, ValueError):
        return None

    report_thread.saved_artifact_json = {
        **report_thread.saved_artifact_json,
        "public_evidence": public_evidence.model_dump(mode="json"),
    }
    db.add(report_thread)
    db.commit()
    return _public_evidence_preparation_readiness(
        identity=identity,
        public_evidence=public_evidence,
        evidence_state="prepared",
    )


def _build_prepared_public_evidence(
    *,
    evidence: SavedEvidencePackageRead,
    identity: InstrumentIdentityRead,
    edgar_policy: EdgarCompanyProfileSourcePolicy | None,
    edgar_client: EdgarCompanyProfileClient | None,
    edgar_recent_filings_policy: EdgarRecentFilingsSourcePolicy | None,
    edgar_recent_filings_client: EdgarRecentFilingsClient | None,
    fmp_fundamentals_policy: FmpFundamentalsSourcePolicy | None,
    fmp_fundamentals_context: FmpFundamentalsExecutionContext | None,
    fmp_eod_history_policy: MarketContextPolicy | None,
    fmp_eod_history_context: MarketContextExecutionContext | None,
    economic_calendar_snapshot: EconomicCalendarSnapshot | None,
) -> SavedPublicEvidencePackageRead:
    symbol = evidence.trade_intent_summary.symbol_or_underlying
    if identity.resolution_status not in {"confirmed", "mismatch_reconciled"}:
        return SavedPublicEvidencePackageRead.not_reviewed(symbol)
    if identity.resolved_instrument_kind == "etf_or_fund":
        return build_public_evidence_projection(
            symbol_or_underlying=symbol,
            fmp_eod_history_policy=fmp_eod_history_policy,
            fmp_eod_history_context=fmp_eod_history_context,
            economic_calendar_snapshot=economic_calendar_snapshot,
        )
    if identity.resolved_instrument_kind != "operating_company_equity":
        return SavedPublicEvidencePackageRead.not_reviewed(symbol)
    return build_public_evidence_projection(
        symbol_or_underlying=symbol,
        edgar_policy=edgar_policy,
        edgar_client=edgar_client,
        edgar_recent_filings_policy=edgar_recent_filings_policy,
        edgar_recent_filings_client=edgar_recent_filings_client,
        fmp_fundamentals_policy=fmp_fundamentals_policy,
        fmp_fundamentals_context=fmp_fundamentals_context,
        fmp_eod_history_policy=fmp_eod_history_policy,
        fmp_eod_history_context=fmp_eod_history_context,
        economic_calendar_snapshot=economic_calendar_snapshot,
    )


def _public_evidence_preparation_readiness(
    *,
    identity: InstrumentIdentityRead,
    public_evidence: SavedPublicEvidencePackageRead,
    evidence_state: Literal["prepared", "frozen"],
) -> PublicEvidencePreparationRead:
    if identity.resolution_status not in {"confirmed", "mismatch_reconciled"}:
        caveat = (
            "instrument_kind_not_confirmed"
            if identity.resolution_status == "declared_only"
            else "instrument_kind_unresolved"
        )
        return PublicEvidencePreparationRead(
            resolved_instrument_kind=identity.resolved_instrument_kind,
            resolution_status=identity.resolution_status,
            readiness="not_ready",
            evidence_state=evidence_state,
            lanes=(
                PublicEvidenceLaneRead(
                    lane_key="instrument_identity",
                    requirement="required",
                    availability="not_available",
                    caveat_codes=(caveat,),
                ),
            ),
        )

    if identity.resolved_instrument_kind == "etf_or_fund":
        eod_lane = _readiness_lane(
            lane_key="eod_history",
            requirement="required",
            section=public_evidence.public_market_context,
        )
        return PublicEvidencePreparationRead(
            resolved_instrument_kind=identity.resolved_instrument_kind,
            resolution_status=identity.resolution_status,
            readiness="not_ready",
            evidence_state=evidence_state,
            lanes=(
                eod_lane,
                PublicEvidenceLaneRead(
                    lane_key="company_profile",
                    requirement="not_applicable",
                    availability="not_applicable",
                ),
                PublicEvidenceLaneRead(
                    lane_key="company_recent_filings",
                    requirement="not_applicable",
                    availability="not_applicable",
                ),
                PublicEvidenceLaneRead(
                    lane_key="company_fundamentals",
                    requirement="not_applicable",
                    availability="not_applicable",
                ),
                PublicEvidenceLaneRead(
                    lane_key="etf_profile",
                    requirement="required",
                    availability="not_reviewed",
                    caveat_codes=("etf_evidence_contract_not_available",),
                ),
                PublicEvidenceLaneRead(
                    lane_key="etf_holdings",
                    requirement="required",
                    availability="not_reviewed",
                    caveat_codes=("etf_evidence_contract_not_available",),
                ),
                PublicEvidenceLaneRead(
                    lane_key="etf_fund_events",
                    requirement="optional",
                    availability="not_reviewed",
                    caveat_codes=("etf_evidence_contract_not_available",),
                ),
            ),
        )

    required_lanes = (
        _readiness_lane(
            lane_key="eod_history",
            requirement="required",
            section=public_evidence.public_market_context,
        ),
        _readiness_lane(
            lane_key="company_profile",
            requirement="required",
            section=public_evidence.public_company_profile,
        ),
        _readiness_lane(
            lane_key="company_recent_filings",
            requirement="required",
            section=public_evidence.public_events_calendar,
        ),
        _readiness_lane(
            lane_key="company_fundamentals",
            requirement="required",
            section=public_evidence.public_fundamentals_snapshot,
        ),
        PublicEvidenceLaneRead(
            lane_key="etf_profile",
            requirement="not_applicable",
            availability="not_applicable",
        ),
        PublicEvidenceLaneRead(
            lane_key="etf_holdings",
            requirement="not_applicable",
            availability="not_applicable",
        ),
        PublicEvidenceLaneRead(
            lane_key="etf_fund_events",
            requirement="not_applicable",
            availability="not_applicable",
        ),
    )
    available_count = sum(
        lane.availability in {"available", "limited"}
        for lane in required_lanes
        if lane.requirement == "required"
    )
    readiness: Literal["ready", "partial", "not_ready"]
    if available_count == 4:
        readiness = "ready"
    elif available_count:
        readiness = "partial"
    else:
        readiness = "not_ready"
    return PublicEvidencePreparationRead(
        resolved_instrument_kind=identity.resolved_instrument_kind,
        resolution_status=identity.resolution_status,
        readiness=readiness,
        evidence_state=evidence_state,
        lanes=required_lanes,
    )


def _readiness_lane(
    *,
    lane_key: Literal[
        "eod_history",
        "company_profile",
        "company_recent_filings",
        "company_fundamentals",
    ],
    requirement: Literal["required"],
    section: SavedPublicEvidenceSectionRead,
) -> PublicEvidenceLaneRead:
    caveat_codes = {
        "available": (),
        "limited": ("evidence_limited",),
        "not_available": ("evidence_not_available",),
        "not_reviewed": ("evidence_not_reviewed",),
        "not_applicable": (),
    }[section.availability]
    return PublicEvidenceLaneRead(
        lane_key=lane_key,
        requirement=requirement,
        availability=section.availability,
        caveat_codes=caveat_codes,
    )


def build_agent_team_summary_for_frozen_artifact(
    artifact: SavedReviewArtifactRead,
    *,
    mode: AgentTeamReportGenerationMode = "tool_mediated",
    report_generated_at: datetime | None = None,
    provider_resolution: "LLMProviderResolution | None" = None,
    p36_risk_live_enabled: bool = False,
    p36_public_live_enabled: bool = False,
    p36_pm_live_enabled: bool = False,
) -> SavedAgentTeamSummaryRead:
    """Build a summary from one already-frozen artifact without persisting.

    The coordinator uses this seam so report-thread mutation and
    ``PreTradeCheckRun`` finalization can commit atomically.  This function is
    intentionally artifact-only: it does not acquire sources, reconstruct
    deterministic evidence, or mutate the artifact supplied by the caller.
    """

    evidence = SavedEvidencePackageRead.from_saved_review_artifact(artifact)
    return _build_agent_team_summary_from_evidence(
        evidence,
        mode=mode,
        report_generated_at=report_generated_at or _now_utc(),
        provider_resolution=provider_resolution,
        p36_risk_live_enabled=p36_risk_live_enabled,
        p36_public_live_enabled=p36_public_live_enabled,
        p36_pm_live_enabled=p36_pm_live_enabled,
    )


def generate_agent_team_report_for_thread(
    db: Session,
    user_id: UUID,
    thread_id: UUID,
    *,
    mode: AgentTeamReportGenerationMode = "deterministic_template",
    edgar_policy: EdgarCompanyProfileSourcePolicy | None = None,
    edgar_client: EdgarCompanyProfileClient | None = None,
    edgar_recent_filings_policy: EdgarRecentFilingsSourcePolicy | None = None,
    edgar_recent_filings_client: EdgarRecentFilingsClient | None = None,
    fmp_fundamentals_policy: FmpFundamentalsSourcePolicy | None = None,
    fmp_fundamentals_context: FmpFundamentalsExecutionContext | None = None,
    fmp_eod_history_policy: MarketContextPolicy | None = None,
    fmp_eod_history_context: MarketContextExecutionContext | None = None,
    fred_macro_series_policy: FredMacroSeriesSourcePolicy | None = None,
    fred_macro_series_context: FredMacroSeriesExecutionContext | None = None,
    provider_resolution: "LLMProviderResolution | None" = None,
    p36_risk_live_enabled: bool = False,
    p36_public_live_enabled: bool = False,
    p36_pm_live_enabled: bool = False,
) -> SavedAgentTeamSummaryRead | None:
    """Persist a sanitized Agent Team report summary for an existing saved artifact."""

    report_thread = _report_thread_for_update(db, user_id, thread_id)
    if report_thread is None or not isinstance(report_thread.saved_artifact_json, dict):
        return None

    if mode == "tool_mediated":
        gate = _tool_mediated_generation_gate_decision(
            report_thread,
            source_replacement_attempted=any(
                value is not None
                for value in (
                    edgar_policy,
                    edgar_client,
                    edgar_recent_filings_policy,
                    edgar_recent_filings_client,
                    fmp_fundamentals_policy,
                    fmp_fundamentals_context,
                    fmp_eod_history_policy,
                    fmp_eod_history_context,
                    fred_macro_series_policy,
                    fred_macro_series_context,
                )
            ),
        )
        if not gate.allowed:
            assert gate.refusal is not None
            raise AgentTeamGenerationNotReadyError(gate.refusal)

    try:
        artifact = saved_review_artifact_for_thread(report_thread)
        evidence = SavedEvidencePackageRead.from_saved_review_artifact(artifact)
        if mode != "tool_mediated" and artifact.public_evidence is None:
            evidence = evidence.model_copy(
                update={
                    "public_evidence": build_public_evidence_projection(
                        symbol_or_underlying=evidence.trade_intent_summary.symbol_or_underlying,
                        edgar_policy=edgar_policy,
                        edgar_client=edgar_client,
                        edgar_recent_filings_policy=edgar_recent_filings_policy,
                        edgar_recent_filings_client=edgar_recent_filings_client,
                        fmp_fundamentals_policy=fmp_fundamentals_policy,
                        fmp_fundamentals_context=fmp_fundamentals_context,
                        fmp_eod_history_policy=fmp_eod_history_policy,
                        fmp_eod_history_context=fmp_eod_history_context,
                        fred_macro_series_policy=fred_macro_series_policy,
                        fred_macro_series_context=fred_macro_series_context,
                    )
                }
            )
    except (TypeError, ValidationError, ValueError):
        return None

    report_generated_at = _now_utc()
    summary = _build_agent_team_summary_from_evidence(
        evidence,
        mode=mode,
        report_generated_at=report_generated_at,
        provider_resolution=provider_resolution,
        p36_risk_live_enabled=p36_risk_live_enabled,
        p36_public_live_enabled=p36_public_live_enabled,
        p36_pm_live_enabled=p36_pm_live_enabled,
    )
    specialist_projection = specialist_analysis_from_summary(
        summary,
        deterministic_evidence_displayed=artifact.deterministic_summary is not None,
    )
    frozen_summary = summary.model_dump(mode="json")
    log_pipeline_stage(
        stage="artifact_frozen",
        roles_in=len(summary.role_summaries),
        roles_out=len(frozen_summary.get("role_summaries") or ()),
        role_names=tuple(role.role_name for role in summary.role_summaries),
        status_counts=tuple(Counter(role.role_status for role in summary.role_summaries).items()),
    )
    report_thread.saved_artifact_json = {
        **report_thread.saved_artifact_json,
        "public_evidence": evidence.public_evidence.model_dump(mode="json") if evidence.public_evidence else None,
        "agent_summary": frozen_summary,
        **specialist_analysis_fields(specialist_projection),
    }
    db.add(report_thread)
    db.commit()
    return summary


def _build_agent_team_summary_from_evidence(
    evidence: SavedEvidencePackageRead,
    *,
    mode: AgentTeamReportGenerationMode,
    report_generated_at: datetime,
    provider_resolution: "LLMProviderResolution | None",
    p36_risk_live_enabled: bool,
    p36_public_live_enabled: bool,
    p36_pm_live_enabled: bool,
) -> SavedAgentTeamSummaryRead:
    if mode == "tool_mediated":
        summary = _build_tool_mediated_summary(
            evidence,
            provider_resolution=provider_resolution,
            report_generated_at=report_generated_at,
            p36_risk_live_enabled=p36_risk_live_enabled,
            p36_public_live_enabled=p36_public_live_enabled,
            p36_pm_live_enabled=p36_pm_live_enabled,
        )
    else:
        summary = build_agent_team_summary_from_evidence(
            evidence,
            mode=mode,
            report_generated_at=report_generated_at,
        )
    return _validate_or_fallback(
        summary.model_dump(mode="python"),
        evidence,
        report_generated_at=report_generated_at,
    )


def _build_tool_mediated_summary(
    evidence: SavedEvidencePackageRead,
    *,
    provider_resolution: "LLMProviderResolution | None",
    report_generated_at: datetime,
    p36_risk_live_enabled: bool = False,
    p36_public_live_enabled: bool = False,
    p36_pm_live_enabled: bool = False,
) -> SavedAgentTeamSummaryRead:
    from app.services.agent_team.llm_clients.factory import resolve_llm_provider
    from app.services.agent_team.tool_mediated_report import (
        build_tool_mediated_agent_team_summary_from_provider_resolution,
    )

    resolution = provider_resolution or resolve_llm_provider()
    return build_tool_mediated_agent_team_summary_from_provider_resolution(
        evidence,
        provider_resolution=resolution,
        report_generated_at=report_generated_at,
        p36_risk_live_enabled=p36_risk_live_enabled,
        p36_public_live_enabled=p36_public_live_enabled,
        p36_pm_live_enabled=p36_pm_live_enabled,
    )


def build_agent_team_summary_from_evidence(
    evidence: SavedEvidencePackageRead,
    *,
    mode: AgentTeamReportGenerationMode = "deterministic_template",
    report_generated_at: datetime | None = None,
) -> SavedAgentTeamSummaryRead:
    """Build deterministic, provider-safe report content from saved evidence only."""

    generated_at = report_generated_at or _now_utc()
    if mode == "provider_unavailable":
        return _provider_unavailable_summary(evidence, report_generated_at=generated_at)
    if evidence.actionability.review_actionability_status.startswith("blocked_"):
        return _deterministic_draft_summary(evidence, report_generated_at=generated_at)

    summaries_by_role: dict[str, SavedAgentTeamRoleSummaryRead] = {}
    for role in role_registry():
        if role.role_name in _PUBLIC_ROLE_NAMES:
            summaries_by_role[role.role_name] = _public_role_summary(
                role.role_name, role.display_name, evidence
            )
    public_summaries = tuple(summaries_by_role.values())
    public_completed = tuple(s for s in public_summaries if s.role_status == "completed")
    coverage_code = _public_coverage_code(public_summaries, public_completed)

    for role in role_registry():
        if role.role_name not in _PUBLIC_ROLE_NAMES:
            summaries_by_role[role.role_name] = _portfolio_role_summary(
                role.role_name, role.display_name, evidence, coverage_code=coverage_code
            )
    role_summaries = tuple(summaries_by_role[role.role_name] for role in role_registry())
    run_status = (
        "completed"
        if all(summary.role_status == "completed" for summary in role_summaries)
        else "partially_completed"
    )

    evidence_references = _portfolio_role_evidence_references(evidence)
    synthesis = _portfolio_manager_synthesis_markdown(evidence, public_summaries, public_completed)
    return SavedAgentTeamSummaryRead(
        run_status=run_status,
        provider_mode="deterministic_template",
        report_generated_at=generated_at,
        role_summaries=role_summaries,
        warning_codes=(coverage_code,),
        report_status="full_agent_report",
        final_synthesis_markdown=synthesis,
        final_synthesis_authored_by="deterministic_template",
        evidence_schema_version=evidence.evidence_schema_version,
        evidence_references=evidence_references,
    )


def _public_coverage_code(
    public_summaries: tuple[SavedAgentTeamRoleSummaryRead, ...],
    public_completed: tuple[SavedAgentTeamRoleSummaryRead, ...],
) -> str:
    if not public_completed:
        return "public_evidence_roles_skipped"
    if len(public_completed) < len(public_summaries):
        return "public_evidence_partial_coverage"
    return "public_evidence_roles_included"


def _public_role_summary(
    role_name: str,
    display_name: str,
    evidence: SavedEvidencePackageRead,
) -> SavedAgentTeamRoleSummaryRead:
    """Wire one public role to its role-scoped projection with honest degradation."""

    try:
        projection = build_public_role_evidence_projection(
            evidence, role_name=role_name  # type: ignore[arg-type]
        )
    except (TypeError, ValidationError, ValueError):
        return SavedAgentTeamRoleSummaryRead(
            role_name=role_name,
            display_name=display_name,
            role_status="unavailable",
            provider_status="provider_unavailable",
            summary_markdown=None,
            evidence_references=(),
            warning_codes=("public_evidence_provider_unavailable",),
            unavailable_reason="public_evidence_provider_unavailable",
        )

    if not projection.citable_section_keys:
        reason = projection.degrade_reason or "public_evidence_unavailable"
        return SavedAgentTeamRoleSummaryRead(
            role_name=role_name,
            display_name=display_name,
            role_status="skipped",
            provider_status="skipped",
            summary_markdown=None,
            evidence_references=("trade_intent_summary",),
            warning_codes=(reason,),
            unavailable_reason=reason,
        )

    citable = set(projection.citable_section_keys)
    limited = any(
        section.availability == "limited" for section in projection.sections if section.section_key in citable
    )
    return SavedAgentTeamRoleSummaryRead(
        role_name=role_name,
        display_name=display_name,
        role_status="completed",
        provider_status="ok",
        summary_markdown=_public_role_markdown(role_name, projection, limited=limited),
        evidence_references=("trade_intent_summary", *projection.citable_section_keys),
        warning_codes=("public_evidence_limited",) if limited else (),
    )


def _public_role_markdown(role_name: str, projection, *, limited: bool) -> str:
    citable = set(projection.citable_section_keys)
    if role_name == "fundamentals_analyst" and "public_company_profile" in citable:
        return _fundamentals_company_profile_markdown(projection, limited=limited)

    sections_phrase = ", ".join(
        section.section_label for section in projection.sections if section.section_key in citable
    )
    symbol = projection.instrument_context.symbol_or_underlying or "the reviewed instrument"
    markdown = _PUBLIC_ROLE_TEMPLATES[role_name].format(symbol=symbol, sections=sections_phrase)
    if limited:
        markdown = f"{markdown} {_PUBLIC_ROLE_LIMITED_CAVEAT}"
    return markdown


def _fundamentals_company_profile_markdown(projection, *, limited: bool) -> str:
    citable = set(projection.citable_section_keys)
    profile = next(
        section for section in projection.sections if section.section_key == "public_company_profile"
    )
    fact_keys = {fact.fact_key for fact in profile.facts if fact.value_label}
    present_facts = [
        label
        for key, label in (
            ("company_name", "company name"),
            ("ticker", "ticker"),
            ("exchange", "listing exchange"),
            ("cik_reference", "CIK reference"),
            ("sic_label", "SEC SIC regulatory classification metadata"),
            ("fiscal_year_end", "fiscal year-end metadata"),
        )
        if key in fact_keys
    ]
    fact_phrase = ", ".join(present_facts) if present_facts else "company identity metadata"
    unavailable_sections = tuple(
        section.section_label
        for section in projection.sections
        if section.section_key in {"public_fundamentals_snapshot", "public_events_calendar"}
        and section.section_key not in citable
    )
    unavailable_sentence = (
        f" {', '.join(unavailable_sections)} remains not reviewed in this saved evidence package."
        if unavailable_sections
        else ""
    )
    sic_sentence = (
        " SEC SIC metadata is source-specific regulatory metadata and may be broad, legacy, "
        "and may lag company changes."
        if "sic_label" in fact_keys
        else ""
    )
    limited_sentence = f" {_PUBLIC_ROLE_LIMITED_CAVEAT}" if limited else ""
    return (
        "Fundamentals analyst briefing. Reviewed SEC EDGAR metadata - company profile only "
        f"is available as company identity and listing context you might overlook. Present structured facts include {fact_phrase}."
        f"{sic_sentence}{unavailable_sentence}{limited_sentence} This context is background only; "
        "deterministic backend services own all calculations."
    )


def _public_synthesis_clause(
    evidence: SavedEvidencePackageRead,
    public_completed: tuple[SavedAgentTeamRoleSummaryRead, ...],
) -> str:
    if not public_completed:
        return ""
    profile = evidence.public_evidence.public_company_profile if evidence.public_evidence is not None else None
    if profile is not None and profile.availability in {"available", "limited"}:
        return (
            " Saved company identity and listing context is included as analysis-only "
            "background where reviewed profile evidence was available."
        )
    return (
        " Validated public analyst context is included as analysis-only background "
        "where reviewed public evidence was available."
    )


def _portfolio_role_summary(
    role_name: str,
    display_name: str,
    evidence: SavedEvidencePackageRead,
    *,
    coverage_code: str,
) -> SavedAgentTeamRoleSummaryRead:
    evidence_references = _portfolio_role_evidence_references(evidence)
    if role_name == "risk_management_agent":
        markdown = _risk_manager_markdown(evidence)
        warning_codes: tuple[str, ...] = tuple(evidence.caveat_codes)
    else:
        markdown = _portfolio_manager_role_markdown(evidence, coverage_code=coverage_code)
        warning_codes = (coverage_code,)
    return SavedAgentTeamRoleSummaryRead(
        role_name=role_name,
        display_name=display_name,
        role_status="completed",
        provider_status="ok",
        summary_markdown=markdown,
        evidence_references=evidence_references,
        warning_codes=warning_codes,
    )


def _portfolio_role_evidence_references(evidence: SavedEvidencePackageRead) -> tuple[str, ...]:
    references: list[str] = []
    for reference in _PORTFOLIO_ROLE_EVIDENCE:
        if reference == "market_quote_freshness" and evidence.market_quote_freshness.availability == "not_available":
            continue
        references.append(reference)
    return tuple(references)


def _risk_manager_markdown(evidence: SavedEvidencePackageRead) -> str:
    return (
        "Risk Manager briefing: what could be overlooked if acting from memory. "
        "It uses saved deterministic risk flags, freshness categories, scope caveats, "
        "liquidity and collateral caveats, and option-exposure caveats only."
        f"{_account_feasibility_sentence(evidence)}"
        f"{_market_quote_gap_sentence(evidence)} "
        "Deterministic backend services own all calculations."
    )


def _portfolio_manager_role_markdown(
    evidence: SavedEvidencePackageRead,
    *,
    coverage_code: str,
) -> str:
    return (
        "Portfolio Manager briefing: synthesis of what the saved package does and does not cover. "
        "It groups deterministic risk flags, data freshness gaps, scope and feasibility caveats, "
        "and public context gaps as background for manual review."
        f"{_account_feasibility_sentence(evidence)} "
        f"{_public_context_gap_sentence(coverage_code)} Scope, freshness, and caveats remain attached for audit."
    )


def _portfolio_manager_synthesis_markdown(
    evidence: SavedEvidencePackageRead,
    public_summaries: tuple[SavedAgentTeamRoleSummaryRead, ...],
    public_completed: tuple[SavedAgentTeamRoleSummaryRead, ...],
) -> str:
    coverage_code = _public_coverage_code(public_summaries, public_completed)
    return (
        "What you would be ignoring if you acted manually now: "
        "deterministic risk flags from the saved review; data freshness and availability gaps; "
        "scope and feasibility caveats; and context not reviewed in the saved package."
        f"{_market_quote_gap_sentence(evidence)}"
        f"{_account_feasibility_sentence(evidence)} "
        f"{_public_context_gap_sentence(coverage_code)}"
        f"{_public_synthesis_clause(evidence, public_completed)} "
        "Manual verification checklist: review the saved scope, freshness categories, feasibility caveats, "
        "option-leg mechanics, and any missing public context before acting on your own. "
        "This is read-only context for manual review, not an instruction or judgment about whether to act. "
        "Deterministic backend services own all calculations."
    )


def _account_feasibility_sentence(evidence: SavedEvidencePackageRead) -> str:
    if evidence.scope_state.account_level_feasibility_evaluated:
        return ""
    return " Account-level feasibility was not evaluated in the saved scope."


def _market_quote_gap_sentence(evidence: SavedEvidencePackageRead) -> str:
    if evidence.market_quote_freshness.availability == "not_available":
        return " Market quote freshness is unavailable in the saved evidence."
    label = (evidence.market_quote_freshness.summary_label or "").lower()
    if "stale" in label or "unavailable" in label or "unknown" in label:
        return " Market quote freshness is flagged for manual review in the saved evidence."
    return ""


def _public_context_gap_sentence(coverage_code: str) -> str:
    if coverage_code == "public_evidence_roles_included":
        return "Reviewed public-role context is attached as secondary background."
    if coverage_code == "public_evidence_partial_coverage":
        return "Some public-role context is attached; missing public checks remain a context gap."
    return "No reviewed fundamentals, news, or technical context was attached to this saved package."


def _deterministic_draft_summary(
    evidence: SavedEvidencePackageRead,
    *,
    report_generated_at: datetime,
) -> SavedAgentTeamSummaryRead:
    evidence_references = _portfolio_role_evidence_references(evidence)
    synthesis = (
        "What you would be ignoring if you acted manually now: the saved deterministic review did not complete "
        "because the actionability gate stopped the specialist briefing. Deterministic evidence remains attached "
        "for audit."
        f"{_market_quote_gap_sentence(evidence)}"
        f"{_account_feasibility_sentence(evidence)} "
        "Manual verification checklist: review freshness categories, scope caveats, feasibility caveats, "
        "and option-leg mechanics in the saved evidence before acting on your own. "
        "This is read-only context for manual review, not an instruction or judgment about whether to act."
    )
    role_summaries = tuple(
        SavedAgentTeamRoleSummaryRead(
            role_name=role.role_name,
            display_name=role.display_name,
            role_status="gated",
            provider_status="skipped",
            summary_markdown=None,
            evidence_references=(),
            warning_codes=("blocked_actionability_llm_roles_skipped",),
            unavailable_reason="blocked_actionability_llm_roles_skipped",
        )
        for role in role_registry()
    )
    return SavedAgentTeamSummaryRead(
        run_status="failed",
        provider_mode="deterministic_template",
        report_generated_at=report_generated_at,
        role_summaries=role_summaries,
        warning_codes=("blocked_actionability_llm_roles_skipped",),
        report_status="deterministic_draft",
        final_synthesis_markdown=synthesis,
        final_synthesis_authored_by="deterministic_template",
        evidence_schema_version=evidence.evidence_schema_version,
        evidence_references=evidence_references,
    )


def _provider_unavailable_summary(
    evidence: SavedEvidencePackageRead,
    *,
    report_generated_at: datetime,
) -> SavedAgentTeamSummaryRead:
    role_summaries = tuple(
        SavedAgentTeamRoleSummaryRead(
            role_name=role.role_name,
            display_name=role.display_name,
            role_status="unavailable",
            provider_status="provider_unavailable",
            summary_markdown=None,
            evidence_references=(),
            warning_codes=("agent_team_provider_unavailable",),
            unavailable_reason="provider_unavailable",
        )
        for role in role_registry()
    )
    return SavedAgentTeamSummaryRead(
        run_status="failed",
        provider_mode="provider_unavailable",
        report_generated_at=report_generated_at,
        role_summaries=role_summaries,
        warning_codes=("agent_team_provider_unavailable",),
        report_status="agent_unavailable",
        final_synthesis_markdown=None,
        final_synthesis_authored_by=None,
        evidence_schema_version=evidence.evidence_schema_version,
        evidence_references=(),
    )


def _validation_failed_summary(
    evidence: SavedEvidencePackageRead,
    *,
    report_generated_at: datetime,
    eval_flag: str | None = None,
) -> SavedAgentTeamSummaryRead:
    warning_codes = tuple(
        dict.fromkeys(("agent_output_failed_safety_validation", *((eval_flag,) if eval_flag else ())))
    )
    return SavedAgentTeamSummaryRead(
        run_status="failed",
        provider_mode="deterministic_template",
        report_generated_at=report_generated_at,
        role_summaries=(),
        warning_codes=warning_codes,
        report_status="validation_failed",
        final_synthesis_markdown=None,
        final_synthesis_authored_by=None,
        evidence_schema_version=evidence.evidence_schema_version,
        evidence_references=(),
    )


def _validate_or_fallback(
    payload: dict,
    evidence: SavedEvidencePackageRead,
    *,
    report_generated_at: datetime | None = None,
) -> SavedAgentTeamSummaryRead:
    try:
        validate_agent_team_report_output(payload, label="agent-team saved report", evidence_package=evidence)
        return SavedAgentTeamSummaryRead.model_validate(payload)
    except (TypeError, ValidationError, ValueError) as exc:
        eval_flag = "display_token_blocked" if "display_token_blocked" in str(exc) else None
        return _validation_failed_summary(
            evidence,
            report_generated_at=report_generated_at or _now_utc(),
            eval_flag=eval_flag,
        )


def build_validation_failed_summary_for_test(
    evidence: SavedEvidencePackageRead,
    unsafe_payload: dict,
    *,
    report_generated_at: datetime | None = None,
) -> SavedAgentTeamSummaryRead:
    """Exercise failed-safe validation behavior in focused backend tests."""

    return _validate_or_fallback(unsafe_payload, evidence, report_generated_at=report_generated_at)
