"""Backend-owned specialist-analysis truth and reader projection."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.pre_trade_check import PreTradeCheckRun
from app.models.report_thread import ReportThread
from app.schemas.reports import SavedReviewArtifactRead
from app.schemas.specialist_analysis import (
    DeterministicEvidenceLabel,
    SpecialistAnalysisNotice,
    SpecialistAnalysisProjection,
    SpecialistAnalysisState,
)
from app.services.agent_team.agents.roles import PUBLIC_ANALYST_ROLES
from app.services.reports.crud import saved_review_artifact_for_thread


DETERMINISTIC_EVIDENCE_ONLY: DeterministicEvidenceLabel = "Deterministic evidence only"
_SPECIALIST_ROLES = (*PUBLIC_ANALYST_ROLES, "risk_management_agent")
_WITHHOLDING_ANALYSIS_STATUSES = frozenset({"withheld_by_review"})
_EVIDENCE_LIMITED_ANALYSIS_STATUSES = frozenset({"no_evidence", "note_incomplete_response"})


class SpecialistAnalysisReaderError(RuntimeError):
    """Static failure for missing or malformed specialist frozen state."""


def _label_for_state(
    state: SpecialistAnalysisState,
    *,
    notice: SpecialistAnalysisNotice | None,
    deterministic_evidence_displayed: bool,
) -> SpecialistAnalysisProjection:
    if state == "available":
        return SpecialistAnalysisProjection(state="available", notice=None, deterministic_evidence_label=None)
    return SpecialistAnalysisProjection(
        state=state,
        notice=notice,
        deterministic_evidence_label=DETERMINISTIC_EVIDENCE_ONLY
        if deterministic_evidence_displayed
        else None,
    )


def specialist_analysis_from_summary(
    summary: Any,
    *,
    deterministic_evidence_displayed: bool,
) -> SpecialistAnalysisProjection:
    """Freeze specialist truth from one validated generation result.

    This is called at generation/finalization time. Reader code never repeats
    this classification from prose, provider metadata, or section counts.
    """

    provider_mode = getattr(summary, "provider_mode", None)
    if provider_mode == "provider_unavailable":
        return _label_for_state(
            "unavailable",
            notice="Specialist analysis unavailable.",
            deterministic_evidence_displayed=deterministic_evidence_displayed,
        )
    if provider_mode == "deterministic_template":
        return _label_for_state(
            "unavailable",
            notice="Specialist analysis did not complete.",
            deterministic_evidence_displayed=deterministic_evidence_displayed,
        )

    roles = tuple(getattr(summary, "role_summaries", ()) or ())
    if any(getattr(role, "analysis_status", None) in _WITHHOLDING_ANALYSIS_STATUSES for role in roles):
        # Content withholding deliberately shares the unavailable surface with
        # provider capacity failures. No reader state distinguishes the cause.
        return _label_for_state(
            "unavailable",
            notice="Specialist analysis unavailable.",
            deterministic_evidence_displayed=deterministic_evidence_displayed,
        )

    by_role = {getattr(role, "role_name", None): role for role in roles}
    valid_roles = tuple(
        role
        for role_name in _SPECIALIST_ROLES
        if (role := by_role.get(role_name)) is not None
        and getattr(role, "role_status", None) == "completed"
        and bool(getattr(role, "summary_markdown", None) or getattr(role, "live_report_markdown", None))
        and getattr(role, "analysis_status", None) not in {"provider_unavailable", "no_evidence"}
    )
    if len(valid_roles) == len(_SPECIALIST_ROLES):
        return _label_for_state(
            "available",
            notice=None,
            deterministic_evidence_displayed=deterministic_evidence_displayed,
        )
    if valid_roles:
        evidence_limited = any(
            getattr(role, "analysis_status", None) in _EVIDENCE_LIMITED_ANALYSIS_STATUSES
            for role in roles
        )
        return _label_for_state(
            "limited",
            notice=(
                "Specialist analysis was limited by the available evidence."
                if evidence_limited
                else "Some specialist analysis was not included."
            ),
            deterministic_evidence_displayed=deterministic_evidence_displayed,
        )
    if any(getattr(role, "analysis_status", None) == "provider_unavailable" for role in roles):
        return _label_for_state(
            "unavailable",
            notice="Specialist analysis unavailable.",
            deterministic_evidence_displayed=deterministic_evidence_displayed,
        )
    return _label_for_state(
        "unavailable",
        notice="Specialist analysis did not complete.",
        deterministic_evidence_displayed=deterministic_evidence_displayed,
    )


def specialist_analysis_from_frozen_artifact(artifact: Any) -> SpecialistAnalysisProjection:
    """Project frozen truth without reconstructing or recomputing the artifact."""

    deterministic_evidence_displayed = getattr(artifact, "deterministic_summary", None) is not None
    state = getattr(artifact, "specialist_analysis_state", None)
    notice = getattr(artifact, "specialist_analysis_notice", None)
    if state is None:
        # Historical artifacts omit the carrier. Absence is never promoted to
        # available; use the safe unavailable boundary instead.
        return _label_for_state(
            "unavailable",
            notice="Specialist analysis did not complete.",
            deterministic_evidence_displayed=deterministic_evidence_displayed,
        )
    if state == "available":
        return _label_for_state(
            "available",
            notice=None,
            deterministic_evidence_displayed=deterministic_evidence_displayed,
        )
    if state == "limited":
        return _label_for_state(
            "limited",
            notice=notice or "Some specialist analysis was not included.",
            deterministic_evidence_displayed=deterministic_evidence_displayed,
        )
    if state == "pending":
        return _label_for_state(
            "pending",
            notice=None,
            deterministic_evidence_displayed=deterministic_evidence_displayed,
        )
    return _label_for_state(
        "unavailable",
        notice=(
            notice
            if notice is None or isinstance(notice, str)
            else "Specialist analysis unavailable."
        ),
        deterministic_evidence_displayed=deterministic_evidence_displayed,
    )


def specialist_analysis_fields(projection: SpecialistAnalysisProjection) -> dict[str, object]:
    """Return only the three closed fields persisted on a frozen artifact."""

    return {
        "specialist_analysis_state": projection.state,
        "specialist_analysis_notice": projection.notice,
        "deterministic_evidence_label": projection.deterministic_evidence_label,
    }


def _saved_artifact_for_run(db: Session, record: PreTradeCheckRun) -> SavedReviewArtifactRead | None:
    thread = db.scalar(
        select(ReportThread).where(
            ReportThread.id == record.report_thread_id,
            ReportThread.user_id == record.user_id,
            ReportThread.deleted_at.is_(None),
        )
    )
    if thread is None or not isinstance(thread.saved_artifact_json, Mapping):
        if (
            record.state == "terminal"
            and record.terminal_outcome == "preparation_failed"
            and record.save_state == "not_saved"
        ):
            return None
        if record.terminal_outcome is not None or record.save_state == "saved":
            raise SpecialistAnalysisReaderError("frozen pre-trade check artifact is unavailable")
        return None
    try:
        return saved_review_artifact_for_thread(thread)
    except (TypeError, ValidationError, ValueError):
        raise SpecialistAnalysisReaderError("frozen pre-trade check artifact is invalid") from None


def _reconcile_expired_specialist_run(
    db: Session,
    record: PreTradeCheckRun,
    *,
    now: datetime | None = None,
) -> PreTradeCheckRun:
    """Atomically close an abandoned specialist lease before projecting it."""

    current_time = (now or datetime.now(UTC)).astimezone(UTC)
    if not getattr(record, "id", None):
        return record
    if (
        record.state != "specialists_running"
        or record.lease_expires_at is None
        or record.lease_expires_at > current_time
    ):
        return record
    current = db.scalar(
        select(PreTradeCheckRun)
        .where(
            PreTradeCheckRun.id == record.id,
            PreTradeCheckRun.user_id == record.user_id,
        )
        .with_for_update()
    )
    if current is None:
        raise SpecialistAnalysisReaderError("pre-trade check reader state is unavailable")
    if (
        current.state != "specialists_running"
        or current.lease_expires_at is None
        or current.lease_expires_at > current_time
    ):
        db.rollback()
        return current
    if getattr(current, "provider_attempt_started", False):
        from app.services.pre_trade_checks.coordinator import _mark_persistence_recovery_required

        return _mark_persistence_recovery_required(
            db,
            current.user_id,
            current.run_reference,
            now=current_time,
        )
    thread = db.scalar(
        select(ReportThread)
        .where(
            ReportThread.id == current.report_thread_id,
            ReportThread.user_id == current.user_id,
            ReportThread.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if thread is None or not isinstance(thread.saved_artifact_json, dict):
        db.rollback()
        raise SpecialistAnalysisReaderError("frozen pre-trade check artifact is unavailable")
    payload = dict(thread.saved_artifact_json)
    deterministic = payload.get("deterministic_summary") is not None
    payload.update(
        specialist_analysis_fields(
            SpecialistAnalysisProjection(
                state="unavailable",
                notice="Specialist analysis unavailable.",
                deterministic_evidence_label="Deterministic evidence only" if deterministic else None,
            )
        )
    )
    try:
        SavedReviewArtifactRead.model_validate(payload)
    except (TypeError, ValidationError, ValueError):
        db.rollback()
        raise SpecialistAnalysisReaderError("frozen pre-trade check artifact is invalid") from None
    thread.saved_artifact_json = payload
    thread.status = "completed"
    current.state = "terminal"
    current.reader_phase = "terminal"
    current.save_state = "saved"
    current.terminal_outcome = "provider_unavailable"
    current.lease_owner = None
    current.lease_expires_at = None
    current.recovery_at = current_time
    current.revision += 1
    db.add(thread)
    db.add(current)
    db.commit()
    db.refresh(current)
    return current


def specialist_analysis_for_report_thread(
    db: Session,
    report_thread: ReportThread,
    artifact: SavedReviewArtifactRead | None,
    *,
    now: datetime | None = None,
) -> SpecialistAnalysisProjection:
    """Project report-reader truth, reconciling an expired active lease first."""

    record = db.scalar(
        select(PreTradeCheckRun).where(
            PreTradeCheckRun.report_thread_id == report_thread.id,
            PreTradeCheckRun.user_id == report_thread.user_id,
        )
    )
    if record is None:
        return (
            specialist_analysis_from_frozen_artifact(artifact)
            if artifact is not None
            else SpecialistAnalysisProjection(None, None, None)
        )
    record = _reconcile_expired_specialist_run(db, record, now=now)
    if record.state != "specialists_running":
        try:
            artifact = saved_review_artifact_for_thread(report_thread)
        except (TypeError, ValidationError, ValueError):
            raise SpecialistAnalysisReaderError("frozen pre-trade check artifact is invalid") from None
    return specialist_analysis_for_active_run(record, artifact, now=now)


def specialist_analysis_for_active_run(
    record: Any,
    artifact: Any | None,
    *,
    now: datetime | None = None,
) -> SpecialistAnalysisProjection:
    """Return pending only while the owning generation lease is active."""

    current_time = (now or datetime.now(UTC)).astimezone(UTC)
    lease_expires_at = getattr(record, "lease_expires_at", None)
    if (
        getattr(record, "state", None) == "specialists_running"
        and lease_expires_at is not None
        and lease_expires_at > current_time
    ):
        deterministic_evidence_displayed = artifact is not None and getattr(artifact, "deterministic_summary", None) is not None
        return _label_for_state(
            "pending",
            notice=None,
            deterministic_evidence_displayed=deterministic_evidence_displayed,
        )
    if artifact is not None:
        return specialist_analysis_from_frozen_artifact(artifact)
    if getattr(record, "terminal_outcome", None) == "preparation_failed":
        return _label_for_state(
            "unavailable",
            notice="Specialist analysis could not start.",
            deterministic_evidence_displayed=False,
        )
    return SpecialistAnalysisProjection(state=None, notice=None, deterministic_evidence_label=None)


def specialist_analysis_fields_from_payload(payload: Mapping[str, object]) -> SpecialistAnalysisProjection:
    """Static projection helper for a raw frozen artifact payload."""

    state = payload.get("specialist_analysis_state")
    notice = payload.get("specialist_analysis_notice")
    label = payload.get("deterministic_evidence_label")
    if state is None:
        state = "unavailable"
        notice = "Specialist analysis did not complete."
    deterministic = payload.get("deterministic_summary") is not None
    if state == "available":
        return SpecialistAnalysisProjection("available", None, None)
    if state == "pending":
        return SpecialistAnalysisProjection(
            "pending",
            None,
            DETERMINISTIC_EVIDENCE_ONLY if deterministic else None,
        )
    if state == "limited":
        return SpecialistAnalysisProjection(
            "limited",
            notice if isinstance(notice, str) else "Some specialist analysis was not included.",
            DETERMINISTIC_EVIDENCE_ONLY if deterministic else None,
        )
    return SpecialistAnalysisProjection(
        "unavailable",
        notice if isinstance(notice, str) else "Specialist analysis unavailable.",
        DETERMINISTIC_EVIDENCE_ONLY if deterministic else None,
    )
