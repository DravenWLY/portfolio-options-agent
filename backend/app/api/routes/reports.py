from collections import Counter
from collections.abc import Callable
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.config import ConfigurationError, Settings, get_settings
from app.observability import log_pipeline_stage
from app.db.session import get_db
from app.schemas.reports import (
    AgentTeamReportRead,
    AgentTeamGenerationNotReadyResponseRead,
    PublicEvidencePreparationRead,
    ProjectedRoleSectionCoverageRead,
    ReportThreadCreate,
    ReportThreadDetailRead,
    ReportThreadRead,
    SavedReviewArtifactCreateRequest,
    SavedReviewArtifactApiRead,
    SavedReviewArtifactRead,
    SavedPublicEvidencePackageRead,
)
from app.schemas.specialist_analysis import SpecialistAnalysisProjection
from app.services import economic_calendar
from app.services.reports import crud as report_service
from app.services.reports import agent_team_report as agent_team_report_service
from app.services.pre_trade_checks.specialist_analysis import (
    specialist_analysis_fields,
    specialist_analysis_for_report_thread,
    specialist_analysis_from_frozen_artifact,
)
from app.services.reports.public_evidence import (
    EdgarCompanyProfileClient,
    EdgarCompanyProfileSourcePolicy,
    EdgarRecentFilingsClient,
    EdgarRecentFilingsSourcePolicy,
    resolve_edgar_report_evidence_from_settings,
)
from app.services.market_data.eod_history import (
    MarketContextExecutionContext,
    MarketContextPolicy,
    default_market_context_execution_context,
    market_context_policy_from_environment,
)
from app.services.reports.source_snapshots import (
    FmpFundamentalsClient,
    FmpFundamentalsExecutionContext,
    FmpFundamentalsHttpClient,
    FmpFundamentalsSourcePolicy,
    UtcDayRequestBudget,
    fmp_fundamentals_execution_context_for_client,
    fmp_fundamentals_policy_from_settings,
)

router = APIRouter(tags=["reports"])

# Compatibility seam for fixture tests that assert Skyframe POST interception
# happens before saved-report generation can reach the real service.
generate_agent_team_report_for_thread = agent_team_report_service.generate_agent_team_report_for_thread


def _frozen_agent_team_report_for_thread(report_thread: object) -> AgentTeamReportRead | None:
    return _agent_team_report_from_frozen_artifact(_frozen_saved_review_artifact_for_thread(report_thread))


def _frozen_saved_review_artifact_for_thread(report_thread: object) -> SavedReviewArtifactRead | None:
    if not getattr(report_thread, "saved_artifact_json", None):
        return None
    return report_service.saved_review_artifact_for_thread(report_thread)


def _agent_team_report_from_frozen_artifact(
    artifact: SavedReviewArtifactRead | None,
) -> AgentTeamReportRead | None:
    if artifact is None:
        return None
    return AgentTeamReportRead.from_saved_review_artifact(artifact, include_final_synthesis=False)


def _agent_team_retry_eligibility_from_frozen_artifact(
    artifact: SavedReviewArtifactRead | None,
) -> bool | None:
    """Return only the frozen, deliberately lossy retry permission."""

    if artifact is None:
        return None
    summary = artifact.agent_summary
    if summary is None:
        return False
    if summary.report_status is None:
        return None
    if summary.tool_run_artifact is not None:
        return False
    return (
        summary.run_status == "failed"
        and summary.provider_mode == "provider_unavailable"
        and summary.report_status == "agent_unavailable"
    )


def _projected_role_section_coverage(
    agent_team_report: AgentTeamReportRead | None,
) -> ProjectedRoleSectionCoverageRead | None:
    if agent_team_report is None:
        return None
    role_sections = agent_team_report.role_sections
    rendered = tuple(
        section
        for section in role_sections
        if isinstance(section.section_markdown, str) and section.section_markdown.strip()
    )
    # The last boundary before the reader. roles_out counts sections that actually
    # carry rendered prose, because a section present but empty is invisible to a
    # reader and must not read as delivered here.
    log_pipeline_stage(
        stage="api_projection",
        roles_in=len(role_sections),
        roles_out=len(rendered),
        role_names=tuple(section.role_name for section in rendered),
        status_counts=tuple(Counter(section.role_status for section in role_sections).items()),
    )
    return ProjectedRoleSectionCoverageRead(
        rendered_role_section_count=sum(
            isinstance(section.section_markdown, str) and bool(section.section_markdown.strip())
            for section in role_sections
        ),
        total_role_section_count=len(role_sections),
    )


def _api_public_evidence_projection(
    public_evidence: SavedPublicEvidencePackageRead | None,
) -> SavedPublicEvidencePackageRead | None:
    """Keep reader-facing public facts while dropping internal event carriers."""

    if public_evidence is None:
        return None
    payload = public_evidence.model_dump(mode="python")
    for section in payload.values():
        if isinstance(section, dict) and "normalized_events" in section:
            section["normalized_events"] = ()
    return SavedPublicEvidencePackageRead.model_validate(payload)


def _api_saved_review_artifact_projection(
    artifact: SavedReviewArtifactRead,
) -> SavedReviewArtifactApiRead:
    """Project a frozen artifact without recomputation or internal identities."""

    payload = artifact.model_dump(mode="python")
    summary = payload.get("agent_summary")
    if isinstance(summary, dict):
        summary.pop("tool_run_artifact", None)
    # Internal operator state. The reader is told analysis did not complete through
    # the closed neutral notice; it is never told which preflight branch declined,
    # nor which internal contract governed generation. Defence in depth only: the
    # API model is a separate class that has no field for either, so the boundary
    # survives someone deleting these lines.
    payload.pop("specialist_analysis_decline_reason", None)
    payload.pop("generation_contract", None)
    public_evidence = artifact.public_evidence
    payload["public_evidence"] = _api_public_evidence_projection(public_evidence)
    payload.update(specialist_analysis_fields(specialist_analysis_from_frozen_artifact(artifact)))
    return SavedReviewArtifactApiRead.model_validate(payload)


def _report_thread_read_from_frozen_projection(
    report_thread: object,
    agent_team_report: AgentTeamReportRead | None,
    frozen_artifact: SavedReviewArtifactRead | None = None,
    specialist_projection: SpecialistAnalysisProjection | None = None,
) -> ReportThreadRead:
    base_thread = ReportThreadRead.model_validate(report_thread)
    if specialist_projection is not None:
        specialist_fields = specialist_analysis_fields(specialist_projection)
    elif frozen_artifact is not None:
        specialist_fields = specialist_analysis_fields(specialist_analysis_from_frozen_artifact(frozen_artifact))
    else:
        specialist_fields = {
            "specialist_analysis_state": None,
            "specialist_analysis_notice": None,
            "deterministic_evidence_label": None,
        }
    return base_thread.model_copy(
        update={
            "projected_role_section_coverage": _projected_role_section_coverage(agent_team_report),
            **specialist_fields,
        }
    )


def _resolve_fmp_eod_history_generation_context() -> tuple[
    MarketContextPolicy | None,
    MarketContextExecutionContext | None,
]:
    """Resolve the approved EOD lane only when its existing live config is complete."""

    policy = market_context_policy_from_environment()
    if not policy.live_enabled:
        return None, None
    try:
        return policy, default_market_context_execution_context()
    except ConfigurationError:
        # A live mode without the backend-only FMP credential remains disabled.
        return None, None


def _resolve_fmp_fundamentals_generation_context(
    *,
    settings: Settings | None = None,
    client_factory: Callable[..., FmpFundamentalsClient] | None = None,
) -> tuple[FmpFundamentalsSourcePolicy | None, FmpFundamentalsExecutionContext | None]:
    """Resolve the approved fundamentals lane only for complete live config."""

    try:
        active_settings = settings or get_settings()
        policy = fmp_fundamentals_policy_from_settings(active_settings)
    except (ConfigurationError, TypeError, ValueError):
        return None, None
    if not policy.live_client_ready():
        return None, None

    factory = client_factory or FmpFundamentalsHttpClient
    try:
        client = factory(api_key=active_settings.require_fmp_api_key())
        context = fmp_fundamentals_execution_context_for_client(
            client,
            daily_budget=UtcDayRequestBudget(policy.daily_request_budget),
        )
    except Exception:
        # Client construction is configuration-only here. Fail closed before
        # the report builder can make a source request.
        return None, None
    return policy, context


def _resolve_edgar_report_evidence_generation_context() -> tuple[
    EdgarCompanyProfileSourcePolicy | None,
    EdgarCompanyProfileClient | None,
    EdgarRecentFilingsSourcePolicy | None,
    EdgarRecentFilingsClient | None,
]:
    """Resolve both approved EDGAR report lanes without partial activation."""

    resolution = resolve_edgar_report_evidence_from_settings()
    return (
        resolution.company_profile_policy,
        resolution.company_profile_client,
        resolution.recent_filings_policy,
        resolution.recent_filings_client,
    )


@router.post("/users/{user_id}/reports", response_model=ReportThreadRead, status_code=status.HTTP_201_CREATED)
def create_report_thread(user_id: UUID, payload: ReportThreadCreate, db: Session = Depends(get_db)) -> ReportThreadRead:
    report_thread = report_service.create_report_thread(db, user_id, payload)
    if report_thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User or account not found")
    return report_thread


@router.post(
    "/users/{user_id}/reports/from-trade-review",
    response_model=SavedReviewArtifactApiRead,
    status_code=status.HTTP_201_CREATED,
)
def create_report_from_trade_review(
    user_id: UUID,
    payload: SavedReviewArtifactCreateRequest,
    db: Session = Depends(get_db),
) -> SavedReviewArtifactApiRead:
    saved_artifact = report_service.create_saved_review_artifact(db, user_id, payload)
    if saved_artifact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved review source not found")
    return _api_saved_review_artifact_projection(saved_artifact)


@router.post(
    "/users/{user_id}/reports/{thread_id}/prepare-evidence",
    response_model=PublicEvidencePreparationRead,
    status_code=status.HTTP_200_OK,
)
def prepare_report_public_evidence(
    user_id: UUID,
    thread_id: UUID,
    db: Session = Depends(get_db),
) -> PublicEvidencePreparationRead:
    economic_calendar_snapshot = economic_calendar.get_active_economic_calendar_snapshot()
    fmp_eod_history_policy, fmp_eod_history_context = _resolve_fmp_eod_history_generation_context()
    fmp_fundamentals_policy, fmp_fundamentals_context = _resolve_fmp_fundamentals_generation_context()
    (
        edgar_policy,
        edgar_client,
        edgar_recent_filings_policy,
        edgar_recent_filings_client,
    ) = _resolve_edgar_report_evidence_generation_context()
    readiness = agent_team_report_service.prepare_public_evidence_for_thread(
        db,
        user_id,
        thread_id,
        edgar_policy=edgar_policy,
        edgar_client=edgar_client,
        edgar_recent_filings_policy=edgar_recent_filings_policy,
        edgar_recent_filings_client=edgar_recent_filings_client,
        fmp_eod_history_policy=fmp_eod_history_policy,
        fmp_eod_history_context=fmp_eod_history_context,
        fmp_fundamentals_policy=fmp_fundamentals_policy,
        fmp_fundamentals_context=fmp_fundamentals_context,
        economic_calendar_snapshot=economic_calendar_snapshot,
    )
    if readiness is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved review artifact not found")
    return readiness


@router.post(
    "/users/{user_id}/reports/{thread_id}/agent-team-report",
    response_model=SavedReviewArtifactApiRead,
    status_code=status.HTTP_201_CREATED,
)
def generate_report_agent_team_summary(
    user_id: UUID,
    thread_id: UUID,
    db: Session = Depends(get_db),
) -> SavedReviewArtifactApiRead:
    generation_mode = agent_team_report_service.resolve_backend_agent_team_report_generation_mode()
    if generation_mode == "tool_mediated":
        # Origin-branched: UPTC artifacts get the UPTC preflight, legacy artifacts
        # keep the legacy gate unchanged. Calling the strict gate here for every
        # caller is what suppressed every specialist attempt on the one-click flow.
        gate = agent_team_report_service.evaluate_generation_readiness_for_thread(
            db,
            user_id,
            thread_id,
        )
        if gate is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved review artifact not found")
        if not gate.allowed:
            assert gate.refusal is not None
            refusal = AgentTeamGenerationNotReadyResponseRead(detail=gate.refusal)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=refusal.detail.model_dump(mode="json"),
            )
        provider_resolution = agent_team_report_service.resolve_agent_team_report_provider_resolution()
        p36_risk_live_enabled, p36_public_live_enabled, p36_pm_live_enabled = (
            agent_team_report_service.resolve_p36_live_lane_flags()
        )
        fmp_eod_history_policy = None
        fmp_eod_history_context = None
        fmp_fundamentals_policy = None
        fmp_fundamentals_context = None
        edgar_policy = None
        edgar_client = None
        edgar_recent_filings_policy = None
        edgar_recent_filings_client = None
    else:
        provider_resolution = None
        p36_risk_live_enabled = False
        p36_public_live_enabled = False
        p36_pm_live_enabled = False
        fmp_eod_history_policy, fmp_eod_history_context = _resolve_fmp_eod_history_generation_context()
        fmp_fundamentals_policy, fmp_fundamentals_context = _resolve_fmp_fundamentals_generation_context()
        (
            edgar_policy,
            edgar_client,
            edgar_recent_filings_policy,
            edgar_recent_filings_client,
        ) = _resolve_edgar_report_evidence_generation_context()
    try:
        agent_summary = agent_team_report_service.generate_agent_team_report_for_thread(
            db,
            user_id,
            thread_id,
            mode=generation_mode,
            provider_resolution=provider_resolution,
            p36_risk_live_enabled=p36_risk_live_enabled,
            p36_public_live_enabled=p36_public_live_enabled,
            p36_pm_live_enabled=p36_pm_live_enabled,
            edgar_policy=edgar_policy,
            edgar_client=edgar_client,
            edgar_recent_filings_policy=edgar_recent_filings_policy,
            edgar_recent_filings_client=edgar_recent_filings_client,
            fmp_eod_history_policy=fmp_eod_history_policy,
            fmp_eod_history_context=fmp_eod_history_context,
            fmp_fundamentals_policy=fmp_fundamentals_policy,
            fmp_fundamentals_context=fmp_fundamentals_context,
        )
    except agent_team_report_service.AgentTeamGenerationNotReadyError as exc:
        refusal = AgentTeamGenerationNotReadyResponseRead(detail=exc.detail)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=refusal.detail.model_dump(mode="json"),
        ) from None
    if agent_summary is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved review artifact not found")
    report_thread = report_service.get_report_thread(db, user_id, thread_id)
    if report_thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved review artifact not found")
    artifact = report_service.saved_review_artifact_for_thread(report_thread)
    if artifact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved review artifact not found")
    return _api_saved_review_artifact_projection(artifact)


@router.get("/users/{user_id}/reports", response_model=list[ReportThreadRead])
def list_report_threads(user_id: UUID, db: Session = Depends(get_db)) -> list[ReportThreadRead]:
    report_threads = report_service.list_report_threads(db, user_id)
    if report_threads is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return [
        _report_thread_read_from_frozen_projection(
            report_thread,
            _agent_team_report_from_frozen_artifact(frozen_artifact)
            if (frozen_artifact := _frozen_saved_review_artifact_for_thread(report_thread)) is not None
            else None,
            frozen_artifact,
        )
        for report_thread in report_threads
    ]


@router.get("/users/{user_id}/reports/{thread_id}", response_model=ReportThreadDetailRead)
def get_report_thread(user_id: UUID, thread_id: UUID, db: Session = Depends(get_db)) -> ReportThreadDetailRead:
    report_thread = report_service.get_report_thread(db, user_id, thread_id)
    if report_thread is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report thread not found")
    frozen_artifact = _frozen_saved_review_artifact_for_thread(report_thread)
    specialist_projection = specialist_analysis_for_report_thread(
        db,
        report_thread,
        frozen_artifact,
    )
    agent_team_report = _agent_team_report_from_frozen_artifact(frozen_artifact)
    base_thread = _report_thread_read_from_frozen_projection(
        report_thread,
        agent_team_report,
        frozen_artifact,
        specialist_projection,
    )
    return ReportThreadDetailRead(
        **base_thread.model_dump(),
        messages=report_service.list_report_messages(db, report_thread.id),
        agent_team_report=agent_team_report,
        agent_team_retry_eligible=_agent_team_retry_eligibility_from_frozen_artifact(frozen_artifact),
    )
