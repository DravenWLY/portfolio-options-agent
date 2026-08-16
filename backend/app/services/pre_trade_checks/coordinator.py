"""One-shot internal coordinator for the first unified pre-trade report path.

This module deliberately stops at one bounded tool-mediated generation attempt.
It does not persist specialist checkpoints, alter the runner, or register an HTTP
route.  The existing ``PreTradeCheckRun`` lease and attempt fields are enough to
prevent a repeated call from repeating provider spend while the durable T3
checkpoint design remains held.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from dataclasses import dataclass
import hashlib
import hmac
import json
from typing import Literal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.pre_trade_check import PreTradeCheckRun
from app.models.report_thread import ReportThread
from app.schemas.pre_trade_checks import PreTradeCheckAcceptedRead, PreTradeCheckVersionBundle
from app.schemas.reports import SavedAgentTeamSummaryRead, SavedReviewArtifactRead
from app.services.agent_team.llm_clients.factory import LLMProviderResolution
from app.services.pre_trade_checks import admission, construction
from app.services.pre_trade_checks.specialist_analysis import (
    specialist_analysis_fields,
    specialist_analysis_from_summary,
)
from app.schemas.specialist_analysis import SpecialistAnalysisProjection
from app.services.reports import agent_team_report
from app.services.reports.crud import saved_review_artifact_for_thread


GenerationTerminalOutcome = Literal[
    "preparation_failed",
    "provider_unavailable",
    "completed",
    "partial",
    "content_withheld",
    "persistence_recovery_required",
]

_GENERATION_LEASE_MINIMUM_SECONDS = 60
GENERATION_LEASE_MAXIMUM_SECONDS = 900
_PREPARATION_LEASE_SECONDS = 120
_PERSISTENCE_RECOVERY_STATE = "persistence_recovery_required"


class PreTradeCheckCoordinatorError(RuntimeError):
    """Static internal coordinator failure without command/provider details."""


class PreTradeCheckCoordinatorConflict(PreTradeCheckCoordinatorError):
    """Another worker owns the exact run or its consumed attempt."""


class PreTradeCheckCoordinatorPersistenceError(PreTradeCheckCoordinatorError):
    """The run cannot be finalized without claiming saved state."""


@dataclass(frozen=True)
class _GenerationClassification:
    terminal_outcome: GenerationTerminalOutcome
    content_withheld: bool


@dataclass(frozen=True)
class _FrozenGenerationBasis:
    artifact: SavedReviewArtifactRead
    evidence_snapshot_version: str
    evidence_bytes: bytes
    evidence_fingerprint: str


def _now_utc() -> datetime:
    return datetime.now(UTC)


def _validated_generation_lease_seconds(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("generation lease arguments are invalid")
    if value < _GENERATION_LEASE_MINIMUM_SECONDS or value > GENERATION_LEASE_MAXIMUM_SECONDS:
        raise ValueError("generation lease arguments are invalid")
    return value


def _run_for_update(
    db: Session,
    user_id: UUID,
    run_reference: str,
) -> PreTradeCheckRun:
    record = db.scalar(
        select(PreTradeCheckRun)
        .where(
            PreTradeCheckRun.user_id == user_id,
            PreTradeCheckRun.run_reference == run_reference,
        )
        .with_for_update()
    )
    if record is None:
        raise admission.PreTradeCheckNotFound
    return record


def _write_specialist_analysis_projection(
    db: Session,
    record: PreTradeCheckRun,
    projection: SpecialistAnalysisProjection,
    *,
    allow_missing: bool = False,
) -> None:
    """Persist the small reader truth alongside the frozen report shell."""

    thread = db.scalar(
        select(ReportThread)
        .where(
            ReportThread.id == record.report_thread_id,
            ReportThread.user_id == record.user_id,
            ReportThread.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if thread is None or not isinstance(thread.saved_artifact_json, dict):
        if allow_missing:
            return
        raise PreTradeCheckCoordinatorPersistenceError("pre-trade check report shell is missing")
    payload = dict(thread.saved_artifact_json)
    payload.update(specialist_analysis_fields(projection))
    try:
        SavedReviewArtifactRead.model_validate(payload)
    except (TypeError, ValidationError, ValueError):
        raise PreTradeCheckCoordinatorPersistenceError("specialist analysis reader state is invalid") from None
    thread.saved_artifact_json = payload
    db.add(thread)


def _safe_projection(record: PreTradeCheckRun, *, reused_existing_run: bool) -> PreTradeCheckAcceptedRead:
    return admission._projection(record, reused_existing_run=reused_existing_run)


def _active_lease(record: PreTradeCheckRun, worker_id: str, current_time: datetime) -> bool:
    return (
        record.lease_owner == worker_id
        and record.lease_expires_at is not None
        and record.lease_expires_at > current_time
    )


def _mark_persistence_recovery_required(
    db: Session,
    user_id: UUID,
    run_reference: str,
    *,
    now: datetime | None = None,
) -> PreTradeCheckRun:
    """Move a consumed attempt to recovery without replaying it."""

    current_time = (now or _now_utc()).astimezone(UTC)
    record = _run_for_update(db, user_id, run_reference)
    if record.state == "terminal" and record.save_state == "saved":
        db.rollback()
        return record
    if not record.provider_attempt_started:
        db.rollback()
        raise PreTradeCheckCoordinatorConflict("pre-trade check attempt was not consumed")
    record.state = _PERSISTENCE_RECOVERY_STATE
    record.reader_phase = "finalizing_report"
    record.save_state = "not_saved"
    record.lease_owner = None
    record.lease_expires_at = None
    record.recovery_at = current_time
    record.revision += 1
    thread = db.scalar(
        select(ReportThread).where(
            ReportThread.id == record.report_thread_id,
            ReportThread.user_id == record.user_id,
            ReportThread.deleted_at.is_(None),
        )
    )
    deterministic_evidence_displayed = bool(
        isinstance(getattr(thread, "saved_artifact_json", None), dict)
        and thread.saved_artifact_json.get("deterministic_summary") is not None
    ) if thread is not None else False
    _write_specialist_analysis_projection(
        db,
        record,
        SpecialistAnalysisProjection(
            state="unavailable",
            notice=None,
            deterministic_evidence_label=(
                "Deterministic evidence only" if deterministic_evidence_displayed else None
            ),
        ),
        allow_missing=True,
    )
    db.commit()
    db.refresh(record)
    return record


def _claim_specialist_run(
    db: Session,
    user_id: UUID,
    run_reference: str,
    worker_id: str,
    *,
    generation_lease_seconds: int,
    now: datetime | None = None,
) -> PreTradeCheckRun | None:
    current_time = (now or _now_utc()).astimezone(UTC)
    effective_lease_seconds = max(generation_lease_seconds, _GENERATION_LEASE_MINIMUM_SECONDS)
    record = _run_for_update(db, user_id, run_reference)
    if record.state == "terminal" or record.save_state == "saved":
        db.rollback()
        return record
    if record.state == _PERSISTENCE_RECOVERY_STATE:
        db.rollback()
        return record
    if record.provider_attempt_started:
        if record.lease_expires_at is None or record.lease_expires_at <= current_time:
            return _mark_persistence_recovery_required(db, user_id, run_reference, now=current_time)
        db.rollback()
        raise PreTradeCheckCoordinatorConflict("pre-trade check worker conflict")
    if record.state == "specialists_running":
        if record.lease_owner == worker_id and _active_lease(record, worker_id, current_time):
            db.rollback()
            return record
        if record.lease_expires_at is not None and record.lease_expires_at > current_time:
            db.rollback()
            raise PreTradeCheckCoordinatorConflict("pre-trade check worker conflict")
    elif record.state != "evidence_frozen":
        db.rollback()
        raise PreTradeCheckCoordinatorConflict("pre-trade check is not ready for specialist review")
    elif record.lease_expires_at is not None and record.lease_expires_at > current_time:
        db.rollback()
        raise PreTradeCheckCoordinatorConflict("pre-trade check worker conflict")

    record.state = "specialists_running"
    record.reader_phase = "specialists_reviewing"
    record.lease_owner = worker_id
    record.lease_expires_at = current_time + timedelta(seconds=effective_lease_seconds)
    record.revision += 1
    try:
        artifact = _frozen_artifact_for_run(db, record)
        if (
            artifact.scope_metadata is None
            or artifact.deterministic_summary is None
            or artifact.public_evidence is None
        ):
            raise PreTradeCheckCoordinatorPersistenceError("frozen evidence package is incomplete")
    except PreTradeCheckCoordinatorPersistenceError:
        return _mark_pre_dispatch_failure(
            db,
            user_id,
            run_reference,
            worker_id,
            now=current_time,
        )
    deterministic_evidence_displayed = False
    if isinstance(record.report_thread_id, UUID):
        thread = db.scalar(
            select(ReportThread).where(
                ReportThread.id == record.report_thread_id,
                ReportThread.user_id == record.user_id,
                ReportThread.deleted_at.is_(None),
            )
        )
        deterministic_evidence_displayed = bool(
            isinstance(getattr(thread, "saved_artifact_json", None), dict)
            and thread.saved_artifact_json.get("deterministic_summary") is not None
        ) if thread is not None else False
    _write_specialist_analysis_projection(
        db,
        record,
        SpecialistAnalysisProjection(
            state="pending",
            notice=None,
            deterministic_evidence_label=(
                "Deterministic evidence only" if deterministic_evidence_displayed else None
            ),
        ),
    )
    db.commit()
    db.refresh(record)
    return record


def _begin_generation_attempt(
    db: Session,
    user_id: UUID,
    run_reference: str,
    worker_id: str,
    *,
    generation_lease_seconds: int,
    now: datetime | None = None,
) -> PreTradeCheckRun:
    current_time = (now or _now_utc()).astimezone(UTC)
    effective_lease_seconds = max(generation_lease_seconds, _GENERATION_LEASE_MINIMUM_SECONDS)
    record = _run_for_update(db, user_id, run_reference)
    if record.state != "specialists_running" or not _active_lease(record, worker_id, current_time):
        db.rollback()
        raise PreTradeCheckCoordinatorConflict("pre-trade check worker conflict")
    if record.provider_attempt_started:
        db.rollback()
        raise PreTradeCheckCoordinatorConflict("pre-trade check attempt already consumed")
    record.provider_attempt_started = True
    record.provider_attempt_count += 1
    record.lease_expires_at = current_time + timedelta(seconds=effective_lease_seconds)
    record.revision += 1
    db.commit()
    db.refresh(record)
    return record


def _release_specialist_lease(
    db: Session,
    user_id: UUID,
    run_reference: str,
    worker_id: str,
    *,
    now: datetime | None = None,
) -> PreTradeCheckRun:
    current_time = (now or _now_utc()).astimezone(UTC)
    record = _run_for_update(db, user_id, run_reference)
    if record.state != "specialists_running" or record.provider_attempt_started:
        db.rollback()
        return record
    if not _active_lease(record, worker_id, current_time):
        db.rollback()
        raise PreTradeCheckCoordinatorConflict("pre-trade check worker conflict")
    record.state = "evidence_frozen"
    record.reader_phase = "preparing_review"
    record.lease_owner = None
    record.lease_expires_at = None
    record.revision += 1
    _write_specialist_analysis_projection(
        db,
        record,
        SpecialistAnalysisProjection(state=None, notice=None, deterministic_evidence_label=None),
    )
    db.commit()
    db.refresh(record)
    return record


def _mark_pre_dispatch_failure(
    db: Session,
    user_id: UUID,
    run_reference: str,
    worker_id: str,
    *,
    now: datetime | None = None,
) -> PreTradeCheckRun:
    """Terminalize a hard preflight failure without consuming provider spend."""

    current_time = (now or _now_utc()).astimezone(UTC)
    record = _run_for_update(db, user_id, run_reference)
    if record.state == "terminal":
        db.rollback()
        return record
    if (
        record.provider_attempt_started
        or record.state != "specialists_running"
        or not _active_lease(record, worker_id, current_time)
    ):
        db.rollback()
        raise PreTradeCheckCoordinatorConflict("pre-trade check worker conflict")

    record.state = "terminal"
    record.reader_phase = "terminal"
    record.save_state = "not_saved"
    record.terminal_outcome = "preparation_failed"
    record.lease_owner = None
    record.lease_expires_at = None
    record.recovery_at = None
    record.revision += 1

    thread = db.scalar(
        select(ReportThread)
        .where(
            ReportThread.id == record.report_thread_id,
            ReportThread.user_id == user_id,
            ReportThread.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if thread is not None:
        thread.status = "preparation_failed"
        thread.saved_artifact_json = None
        db.add(thread)
    db.commit()
    db.refresh(record)
    return record


def _frozen_artifact_for_run(db: Session, record: PreTradeCheckRun) -> SavedReviewArtifactRead:
    thread = db.scalar(
        select(ReportThread).where(
            ReportThread.id == record.report_thread_id,
            ReportThread.user_id == record.user_id,
            ReportThread.deleted_at.is_(None),
        )
    )
    if thread is None or not isinstance(thread.saved_artifact_json, dict):
        raise PreTradeCheckCoordinatorPersistenceError("frozen pre-trade check artifact is unavailable")
    try:
        return saved_review_artifact_for_thread(thread)
    except (TypeError, ValidationError, ValueError):
        raise PreTradeCheckCoordinatorPersistenceError("frozen pre-trade check artifact is invalid") from None


def _canonical_frozen_evidence_bytes(artifact: SavedReviewArtifactRead) -> bytes:
    try:
        payload = {
            "scope_metadata": artifact.scope_metadata.model_dump(mode="json")
            if artifact.scope_metadata is not None
            else None,
            "deterministic_summary": artifact.deterministic_summary.model_dump(mode="json")
            if artifact.deterministic_summary is not None
            else None,
            "public_evidence": artifact.public_evidence.model_dump(mode="json")
            if artifact.public_evidence is not None
            else None,
        }
        return json.dumps(
            payload,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError):
        raise PreTradeCheckCoordinatorPersistenceError("frozen evidence identity is invalid") from None


def _capture_frozen_generation_basis(
    db: Session,
    record: PreTradeCheckRun,
    *,
    digest_key: bytes | None,
) -> _FrozenGenerationBasis:
    artifact = _frozen_artifact_for_run(db, record)
    try:
        version_bundle = PreTradeCheckVersionBundle.model_validate(record.review_basis_version_bundle_json or {})
    except (TypeError, ValidationError, ValueError):
        raise PreTradeCheckCoordinatorPersistenceError("frozen evidence version is invalid") from None
    if not version_bundle.evidence_snapshot_version:
        raise PreTradeCheckCoordinatorPersistenceError("frozen evidence version is unavailable")
    if (
        artifact.scope_metadata is None
        or artifact.deterministic_summary is None
        or artifact.public_evidence is None
    ):
        raise PreTradeCheckCoordinatorPersistenceError("frozen evidence package is incomplete")
    expected_version = construction._evidence_snapshot_version(
        artifact.scope_metadata,
        artifact.deterministic_summary,
        artifact.public_evidence,
        digest_key=digest_key,
    )
    if not hmac.compare_digest(expected_version, version_bundle.evidence_snapshot_version):
        raise PreTradeCheckCoordinatorPersistenceError("frozen evidence version is invalid")
    evidence_bytes = _canonical_frozen_evidence_bytes(artifact)
    return _FrozenGenerationBasis(
        artifact=artifact,
        evidence_snapshot_version=version_bundle.evidence_snapshot_version,
        evidence_bytes=evidence_bytes,
        evidence_fingerprint=hashlib.sha256(evidence_bytes).hexdigest(),
    )


def _assert_frozen_generation_basis(
    record: PreTradeCheckRun,
    artifact: SavedReviewArtifactRead,
    basis: _FrozenGenerationBasis,
    *,
    digest_key: bytes | None,
) -> None:
    try:
        version_bundle = PreTradeCheckVersionBundle.model_validate(record.review_basis_version_bundle_json or {})
    except (TypeError, ValidationError, ValueError):
        raise PreTradeCheckCoordinatorPersistenceError("frozen evidence version is invalid") from None
    if version_bundle.evidence_snapshot_version != basis.evidence_snapshot_version:
        raise PreTradeCheckCoordinatorPersistenceError("frozen evidence changed during generation")
    if (
        artifact.scope_metadata is None
        or artifact.deterministic_summary is None
        or artifact.public_evidence is None
    ):
        raise PreTradeCheckCoordinatorPersistenceError("frozen evidence package is incomplete")
    expected_version = construction._evidence_snapshot_version(
        artifact.scope_metadata,
        artifact.deterministic_summary,
        artifact.public_evidence,
        digest_key=digest_key,
    )
    if not hmac.compare_digest(expected_version, version_bundle.evidence_snapshot_version):
        raise PreTradeCheckCoordinatorPersistenceError("frozen evidence version is invalid")
    current_evidence_bytes = _canonical_frozen_evidence_bytes(artifact)
    if (
        current_evidence_bytes != basis.evidence_bytes
        or hashlib.sha256(current_evidence_bytes).hexdigest() != basis.evidence_fingerprint
    ):
        raise PreTradeCheckCoordinatorPersistenceError("frozen evidence changed during generation")


def _classify_summary(summary: SavedAgentTeamSummaryRead) -> _GenerationClassification:
    if summary.provider_mode == "provider_unavailable" or summary.report_status == "agent_unavailable":
        return _GenerationClassification("provider_unavailable", False)

    content_withheld = summary.report_status == "validation_failed" or any(
        role.analysis_status == "withheld_by_review" for role in summary.role_summaries
    )
    has_completed_role = any(role.role_status == "completed" for role in summary.role_summaries)
    if content_withheld:
        return _GenerationClassification("partial" if has_completed_role else "content_withheld", True)
    if (
        summary.run_status == "completed"
        and summary.final_synthesis_markdown is not None
        and summary.final_synthesis_authored_by is not None
    ):
        return _GenerationClassification("completed", False)
    if summary.run_status in {"completed", "partially_completed", "failed"}:
        return _GenerationClassification("partial", False)
    raise PreTradeCheckCoordinatorPersistenceError("tool-mediated summary outcome is invalid")


def _finalize_generation(
    db: Session,
    user_id: UUID,
    run_reference: str,
    worker_id: str,
    summary: SavedAgentTeamSummaryRead,
    classification: _GenerationClassification,
    basis: _FrozenGenerationBasis,
    *,
    now: datetime | None = None,
    require_attempt_started: bool = True,
    digest_key: bytes | None,
) -> PreTradeCheckRun:
    current_time = (now or _now_utc()).astimezone(UTC)
    record = _run_for_update(db, user_id, run_reference)
    if record.state == "terminal" and record.save_state == "saved":
        db.rollback()
        return record
    if record.state != "specialists_running" or (require_attempt_started and not record.provider_attempt_started):
        db.rollback()
        raise PreTradeCheckCoordinatorConflict("pre-trade check worker conflict")
    if not _active_lease(record, worker_id, current_time):
        db.rollback()
        raise PreTradeCheckCoordinatorConflict("pre-trade check worker conflict")

    thread = db.scalar(
        select(ReportThread)
        .where(
            ReportThread.id == record.report_thread_id,
            ReportThread.user_id == user_id,
            ReportThread.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if thread is None or not isinstance(thread.saved_artifact_json, dict):
        db.rollback()
        raise PreTradeCheckCoordinatorPersistenceError("pre-trade check report shell is missing")

    try:
        persisted_artifact = saved_review_artifact_for_thread(thread)
    except (TypeError, ValidationError, ValueError):
        db.rollback()
        raise PreTradeCheckCoordinatorPersistenceError("final report artifact is invalid") from None
    _assert_frozen_generation_basis(record, persisted_artifact, basis, digest_key=digest_key)

    artifact_payload = dict(thread.saved_artifact_json)
    artifact_payload["agent_summary"] = summary.model_dump(mode="json")
    artifact_payload.update(
        specialist_analysis_fields(
            specialist_analysis_from_summary(
                summary,
                deterministic_evidence_displayed=persisted_artifact.deterministic_summary is not None,
            )
        )
    )
    report_payload = dict(artifact_payload.get("report") or {})
    report_payload["status"] = "completed"
    report_payload["updated_at"] = current_time.isoformat()
    artifact_payload["report"] = report_payload
    try:
        SavedReviewArtifactRead.model_validate(artifact_payload)
    except (TypeError, ValidationError, ValueError):
        db.rollback()
        raise PreTradeCheckCoordinatorPersistenceError("final report artifact is invalid") from None

    thread.saved_artifact_json = artifact_payload
    thread.status = "completed"
    db.add(thread)
    record.state = "terminal"
    record.reader_phase = "terminal"
    record.save_state = "saved"
    record.terminal_outcome = classification.terminal_outcome
    record.lease_owner = None
    record.lease_expires_at = None
    record.recovery_at = None
    if classification.terminal_outcome == "content_withheld" or (
        classification.terminal_outcome == "partial" and classification.content_withheld
    ):
        record.suppression_marker = admission.CONTENT_WITHHOLD_SUPPRESSION_MARKER
        record.suppression_expires_at = current_time + timedelta(
            seconds=admission.CONTENT_WITHHOLD_SUPPRESSION_COOLDOWN_SECONDS
        )
    else:
        record.suppression_marker = None
        record.suppression_expires_at = None
    record.revision += 1
    db.commit()
    db.refresh(record)
    return record


def run_admitted_pre_trade_check_once(
    db: Session,
    *,
    user_id: UUID,
    run_reference: str,
    worker_id: str,
    generation_lease_seconds: int,
    now: datetime | None = None,
    digest_key: bytes | None = None,
    quote_resolver: construction.FrozenReviewQuoteResolver | None = None,
    provider_resolution: LLMProviderResolution | None = None,
) -> PreTradeCheckAcceptedRead:
    """Run one exact admitted review and atomically finalize its report shell."""

    _validated_generation_lease_seconds(generation_lease_seconds)
    if not worker_id or len(worker_id) > 120:
        raise ValueError("worker arguments are invalid")

    record = db.scalar(
        select(PreTradeCheckRun).where(
            PreTradeCheckRun.user_id == user_id,
            PreTradeCheckRun.run_reference == run_reference,
        )
    )
    if record is None:
        raise admission.PreTradeCheckNotFound

    if record.state == "terminal":
        if record.save_state == "saved":
            _frozen_artifact_for_run(db, record)
        db.rollback()
        return _safe_projection(record, reused_existing_run=True)
    if record.state == _PERSISTENCE_RECOVERY_STATE:
        db.rollback()
        return _safe_projection(record, reused_existing_run=True)
    if record.provider_attempt_started and record.state != "specialists_running":
        recovered = _mark_persistence_recovery_required(db, user_id, run_reference, now=now)
        return _safe_projection(recovered, reused_existing_run=True)

    if record.state == "preparing_review":
        claimed = admission.claim_pre_trade_check_by_reference(
            db,
            user_id,
            run_reference,
            worker_id,
            now=now,
            lease_seconds=_PREPARATION_LEASE_SECONDS,
            digest_key=digest_key,
        )
        if claimed is None:
            current = db.scalar(
                select(PreTradeCheckRun).where(
                    PreTradeCheckRun.user_id == user_id,
                    PreTradeCheckRun.run_reference == run_reference,
                )
            )
            if current is None:
                raise admission.PreTradeCheckNotFound
            db.rollback()
            return _safe_projection(current, reused_existing_run=True)
        construction_result = construction.construct_pre_trade_check(
            db,
            user_id,
            run_reference,
            worker_id,
            now=now,
            digest_key=digest_key,
            quote_resolver=quote_resolver,
        )
        current = db.scalar(
            select(PreTradeCheckRun).where(
                PreTradeCheckRun.user_id == user_id,
                PreTradeCheckRun.run_reference == run_reference,
            )
        )
        if current is None:
            raise admission.PreTradeCheckNotFound
        if construction_result.state == "preparation_failed":
            db.rollback()
            return _safe_projection(current, reused_existing_run=True)
        record = current

    if record.state != "evidence_frozen" and record.state != "specialists_running":
        db.rollback()
        return _safe_projection(record, reused_existing_run=True)

    claimed_specialists = _claim_specialist_run(
        db,
        user_id,
        run_reference,
        worker_id,
        generation_lease_seconds=generation_lease_seconds,
        now=now,
    )
    if claimed_specialists is None:
        raise PreTradeCheckCoordinatorConflict("pre-trade check worker conflict")
    if claimed_specialists.state in {"terminal", _PERSISTENCE_RECOVERY_STATE}:
        return _safe_projection(claimed_specialists, reused_existing_run=True)

    try:
        basis = _capture_frozen_generation_basis(db, claimed_specialists, digest_key=digest_key)
        gate = agent_team_report.evaluate_unified_pre_trade_generation_preflight_for_thread(
            db,
            user_id,
            claimed_specialists.report_thread_id,
        )
        db.rollback()
        if gate is None or not gate.allowed:
            raise PreTradeCheckCoordinatorPersistenceError("unified preflight refused the frozen package")
    except PreTradeCheckCoordinatorPersistenceError:
        db.rollback()
        failed = _mark_pre_dispatch_failure(
            db,
            user_id,
            run_reference,
            worker_id,
            now=now,
        )
        return _safe_projection(failed, reused_existing_run=True)

    resolution = provider_resolution
    if resolution is None:
        try:
            resolution = agent_team_report.resolve_agent_team_report_provider_resolution()
        except Exception:  # noqa: BLE001 - provider configuration is reader-safe unavailable
            resolution = None

    if resolution is None or not resolution.available:
        summary = agent_team_report.build_agent_team_summary_for_frozen_artifact(
            basis.artifact,
            mode="provider_unavailable",
            report_generated_at=now,
        )
        classification = _classify_summary(summary)
        finalized = _finalize_without_attempt(
            db,
            user_id,
            run_reference,
            worker_id,
            summary,
            classification,
            basis,
            now=now,
            digest_key=digest_key,
        )
        return _safe_projection(finalized, reused_existing_run=False)

    try:
        p36_risk, p36_public, p36_pm = agent_team_report.resolve_p36_live_lane_flags()
    except Exception:  # noqa: BLE001 - configuration failure is pre-dispatch and static
        _release_specialist_lease(db, user_id, run_reference, worker_id, now=now)
        raise PreTradeCheckCoordinatorError("generation configuration is unavailable") from None

    try:
        _begin_generation_attempt(
            db,
            user_id,
            run_reference,
            worker_id,
            generation_lease_seconds=generation_lease_seconds,
            now=now,
        )
        summary = agent_team_report.build_agent_team_summary_for_frozen_artifact(
            basis.artifact,
            mode="tool_mediated",
            report_generated_at=now,
            provider_resolution=resolution,
            p36_risk_live_enabled=p36_risk,
            p36_public_live_enabled=p36_public,
            p36_pm_live_enabled=p36_pm,
        )
        classification = _classify_summary(summary)
        finalized = _finalize_generation(
            db,
            user_id,
            run_reference,
            worker_id,
            summary,
            classification,
            basis,
            now=now,
            digest_key=digest_key,
        )
        return _safe_projection(finalized, reused_existing_run=False)
    except PreTradeCheckCoordinatorConflict:
        db.rollback()
        current = db.scalar(
            select(PreTradeCheckRun).where(
                PreTradeCheckRun.user_id == user_id,
                PreTradeCheckRun.run_reference == run_reference,
            )
        )
        current_time = (now or _now_utc()).astimezone(UTC)
        if current is not None and current.provider_attempt_started and (
            current.lease_expires_at is None or current.lease_expires_at <= current_time
        ):
            recovered = _mark_persistence_recovery_required(db, user_id, run_reference, now=current_time)
            return _safe_projection(recovered, reused_existing_run=True)
        db.rollback()
        raise
    except Exception:  # noqa: BLE001 - consumed attempt cannot be replayed
        db.rollback()
        try:
            recovered = _mark_persistence_recovery_required(db, user_id, run_reference, now=now)
        except PreTradeCheckCoordinatorConflict:
            raise
        return _safe_projection(recovered, reused_existing_run=True)


def _finalize_without_attempt(
    db: Session,
    user_id: UUID,
    run_reference: str,
    worker_id: str,
    summary: SavedAgentTeamSummaryRead,
    classification: _GenerationClassification,
    basis: _FrozenGenerationBasis,
    *,
    now: datetime | None = None,
    digest_key: bytes | None,
) -> PreTradeCheckRun:
    """Finalize an explicit pre-dispatch provider-unavailable result."""

    current_time = (now or _now_utc()).astimezone(UTC)
    record = _run_for_update(db, user_id, run_reference)
    if record.state != "specialists_running" or not _active_lease(record, worker_id, current_time):
        db.rollback()
        raise PreTradeCheckCoordinatorConflict("pre-trade check worker conflict")
    if record.provider_attempt_started:
        db.rollback()
        raise PreTradeCheckCoordinatorConflict("pre-trade check attempt already consumed")
    db.rollback()
    return _finalize_generation(
        db,
        user_id,
        run_reference,
        worker_id,
        summary,
        classification,
        basis,
        now=now,
        require_attempt_started=False,
        digest_key=digest_key,
    )
