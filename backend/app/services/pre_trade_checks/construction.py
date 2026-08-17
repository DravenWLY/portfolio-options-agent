"""Deterministic construction and evidence freeze for Unified Pre-Trade Check.

This module owns the narrow T2 seam between the admitted private work item and
the existing saved-report artifact.  It does not dispatch a provider or expose
the command payload.  The private command is read once for construction and is
deleted in the same transaction that freezes the validated artifact and review
basis.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import hmac
import json
from collections.abc import Callable
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.trade_reviews import (
    _deterministic_summary_from_workspace,
    _saved_review_safe_caveat_codes,
    _saved_review_safe_scope_metadata,
)
from app.models.pre_trade_check import PreTradeCheckRun, PreTradeCheckWorkItem
from app.models.report_thread import ReportThread
from app.models.saved_review_source import SavedReviewSource
from app.schemas.pre_trade_checks import PreTradeCheckCommand, PreTradeCheckVersionBundle
from app.schemas.reports import (
    SavedCurrentQuoteRead,
    SavedDeterministicReviewSummaryRead,
    SavedEvidencePackageRead,
    SavedPublicEvidencePackageRead,
    SavedReviewArtifactRead,
    SavedReviewReportMetadataRead,
)
from app.schemas.trade_review_workspace import TradeReviewPortfolioPreviewRequest, TradeReviewWorkspaceRead
from app.services.pre_trade_checks import admission
from app.services.market_data.quote_freeze import (
    FrozenReviewQuoteInputs,
    frozen_current_quote_payload,
    select_review_quote_for_evidence,
)
from app.services.reports.public_evidence import build_public_evidence_projection
from app.services.trade_review.frontend_read import build_trade_review_workspace_portfolio_preview


_EVIDENCE_VERSION_DOMAIN = "upc-evidence-snapshot-v1"
_PREPARATION_FAILURE = "preparation_failed"


class PreTradeCheckConstructionError(RuntimeError):
    """Static internal construction failure; never carries command or source data."""


class PreTradeCheckWorkerConflict(RuntimeError):
    """The requested worker does not own the private construction lease."""


FrozenReviewQuoteResolver = Callable[
    [UUID, str, PreTradeCheckCommand],
    FrozenReviewQuoteInputs | None,
]


@dataclass(frozen=True)
class PreparedPreTradeCheck:
    """In-memory, validated T2 output waiting for the freeze transaction."""

    workspace: TradeReviewWorkspaceRead
    artifact: SavedReviewArtifactRead
    evidence: SavedEvidencePackageRead
    version_bundle: PreTradeCheckVersionBundle


@dataclass(frozen=True)
class PreTradeCheckConstructionResult:
    """Internal worker result; no field is a public reader projection."""

    run_reference: str
    state: str
    artifact: SavedReviewArtifactRead | None
    evidence: SavedEvidencePackageRead | None
    workspace: TradeReviewWorkspaceRead | None


def construct_next_pre_trade_check(
    db: Session,
    worker_id: str,
    *,
    now: datetime | None = None,
    lease_seconds: int = 120,
    digest_key: bytes | None = None,
    quote_resolver: FrozenReviewQuoteResolver | None = None,
) -> PreTradeCheckConstructionResult | None:
    """Claim one admitted item and construct/freeze it exactly once."""

    claimed = admission.claim_next_pre_trade_check(
        db,
        worker_id,
        now=now,
        lease_seconds=lease_seconds,
        digest_key=digest_key,
    )
    if claimed is None:
        return None
    if claimed.state != "preparing_review":
        # The claim seam is intentionally generic for later T3 work. T2 must not
        # rebuild a basis that is already frozen or terminal.
        admission.release_pre_trade_check_lease(db, claimed.run_reference, worker_id)
        return _read_frozen_result(db, claimed.user_id, claimed.run_reference)
    return construct_pre_trade_check(
        db,
        claimed.user_id,
        claimed.run_reference,
        worker_id,
        now=now,
        digest_key=digest_key,
        quote_resolver=quote_resolver,
    )


def construct_pre_trade_check(
    db: Session,
    user_id: UUID,
    run_reference: str,
    worker_id: str,
    *,
    now: datetime | None = None,
    digest_key: bytes | None = None,
    quote_resolver: FrozenReviewQuoteResolver | None = None,
) -> PreTradeCheckConstructionResult:
    """Build deterministic evidence and freeze the existing run/report shell.

    The HMAC and lease are revalidated before any deterministic construction. A
    preparation exception closes the run as ``preparation_failed`` without an
    artifact; it never exposes the underlying exception.
    """

    freeze_time = (now or datetime.now(UTC)).astimezone(UTC)
    command, report_reference, thread_title, report_type = _claim_context(
        db,
        user_id,
        run_reference,
        worker_id,
        lease_time=now,
        digest_key=digest_key,
    )
    try:
        quote_inputs = (
            quote_resolver(user_id, run_reference, command)
            if quote_resolver is not None
            else None
        )
        prepared = _prepare(
            db,
            user_id,
            command,
            report_reference=report_reference,
            thread_title=thread_title,
            report_type=report_type,
            generated_at=freeze_time,
            digest_key=digest_key,
            quote_inputs=quote_inputs,
        )
    except Exception:  # noqa: BLE001 - ordinary preparation failures are fail-closed
        _mark_preparation_failed(db, user_id, run_reference, worker_id, lease_time=now)
        return PreTradeCheckConstructionResult(
            run_reference=run_reference,
            state=_PREPARATION_FAILURE,
            artifact=None,
            evidence=None,
            workspace=None,
        )

    try:
        return _freeze_prepared(
            db,
            user_id,
            run_reference,
            worker_id,
            prepared,
            lease_time=now,
            digest_key=digest_key,
        )
    except Exception:  # noqa: BLE001 - no half-frozen artifact may escape
        db.rollback()
        _mark_preparation_failed(db, user_id, run_reference, worker_id, lease_time=now)
        return PreTradeCheckConstructionResult(
            run_reference=run_reference,
            state=_PREPARATION_FAILURE,
            artifact=None,
            evidence=None,
            workspace=None,
        )


def _claim_context(
    db: Session,
    user_id: UUID,
    run_reference: str,
    worker_id: str,
    *,
    lease_time: datetime | None,
    digest_key: bytes | None,
) -> tuple[PreTradeCheckCommand, str, str, str]:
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
    try:
        _require_active_lease(record, worker_id, lease_time=lease_time)
    except PreTradeCheckWorkerConflict:
        db.rollback()
        raise
    try:
        _, command, _ = admission._validated_work_item(db, record, digest_key=digest_key)
        thread = db.scalar(
            select(ReportThread)
            .where(
                ReportThread.id == record.report_thread_id,
                ReportThread.user_id == user_id,
                ReportThread.deleted_at.is_(None),
            )
            .with_for_update()
        )
        if thread is None:
            raise admission.PreTradeCheckPersistenceError("pre-trade check report shell is missing")
        context = (command, record.report_reference, thread.title, thread.report_type)
    except Exception:
        db.rollback()
        raise
    db.rollback()
    return context


def _prepare(
    db: Session,
    user_id: UUID,
    command: PreTradeCheckCommand,
    *,
    report_reference: str,
    thread_title: str,
    report_type: str,
    generated_at: datetime,
    digest_key: bytes | None,
    quote_inputs: FrozenReviewQuoteInputs | None = None,
) -> PreparedPreTradeCheck:
    derived_exposure_sections: list[object] = []

    def capture(sections: tuple[object, ...]) -> None:
        derived_exposure_sections.clear()
        derived_exposure_sections.extend(sections)

    preview_payload = TradeReviewPortfolioPreviewRequest.model_validate(
        command.model_dump(mode="python", exclude={"model_selection"})
    )
    workspace = build_trade_review_workspace_portfolio_preview(
        preview_payload,
        generated_at=generated_at,
        db=db,
        current_user_id=user_id,
        derived_exposure_sections_callback=capture,
    )
    if workspace.scope_metadata is None:
        raise PreTradeCheckConstructionError("pre-trade check scope was not constructed")

    caveat_codes = _saved_review_safe_caveat_codes(workspace)
    scope_metadata = _saved_review_safe_scope_metadata(workspace.scope_metadata)
    deterministic_summary = _deterministic_summary_from_workspace(
        workspace,
        caveat_codes=caveat_codes,
        derived_exposure_sections=tuple(derived_exposure_sections),
    )
    if quote_inputs is not None:
        selected_quote = select_review_quote_for_evidence(
            quote_inputs,
            expected_symbol=_command_review_symbol(command),
        )
        deterministic_summary = deterministic_summary.model_copy(
            update={
                "current_quote": (
                    SavedCurrentQuoteRead.model_validate(frozen_current_quote_payload(selected_quote))
                    if selected_quote is not None
                    else None
                )
            }
        )
    public_evidence = build_public_evidence_projection(
        symbol_or_underlying=deterministic_summary.symbol_or_underlying,
    )

    source_reference = f"trrev_{uuid4().hex}"
    saved_at = generated_at
    artifact = SavedReviewArtifactRead(
        artifact_reference=report_reference,
        source_kind="trade_review_workspace",
        source_reference=source_reference,
        status="saved",
        report=SavedReviewReportMetadataRead(
            report_reference=report_reference,
            title=thread_title,
            report_type=report_type,
            status="preparing_review",
            created_at=generated_at,
            updated_at=saved_at,
        ),
        scope_metadata=scope_metadata,
        deterministic_summary=deterministic_summary,
        agent_summary=None,
        public_evidence=public_evidence,
        generated_at=generated_at,
        saved_at=saved_at,
        review_pipeline_label="Portfolio Copilot pre-trade review pipeline",
        limitations=("Deterministic review evidence was frozen before specialist review.",),
        caveat_codes=caveat_codes,
    )
    evidence = SavedEvidencePackageRead.from_saved_review_artifact(artifact)
    version_bundle = PreTradeCheckVersionBundle(
        evidence_snapshot_version=_evidence_snapshot_version(
            scope_metadata,
            deterministic_summary,
            public_evidence,
            digest_key=digest_key,
        ),
        prompt_version=admission.CURRENT_REVIEW_BASIS_VERSION_BUNDLE.prompt_version,
        gate_version=admission.CURRENT_REVIEW_BASIS_VERSION_BUNDLE.gate_version,
        contract_version=admission.CURRENT_REVIEW_BASIS_VERSION_BUNDLE.contract_version,
    )
    return PreparedPreTradeCheck(
        workspace=workspace,
        artifact=artifact,
        evidence=evidence,
        version_bundle=version_bundle,
    )


def _command_review_symbol(command: PreTradeCheckCommand) -> str | None:
    symbol = command.symbol
    if symbol is None and command.option_leg is not None:
        symbol = command.option_leg.underlying_symbol
    return symbol.strip().upper() if isinstance(symbol, str) and symbol.strip() else None


def _evidence_snapshot_version(
    scope_metadata: object,
    deterministic_summary: SavedDeterministicReviewSummaryRead,
    public_evidence: SavedPublicEvidencePackageRead,
    *,
    digest_key: bytes | None,
) -> str:
    canonical = json.dumps(
        {
            "scope_metadata": scope_metadata.model_dump(mode="json"),
            "deterministic_summary": deterministic_summary.model_dump(mode="json"),
            "public_evidence": public_evidence.model_dump(mode="json"),
        },
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    key = digest_key or admission._digest_key()
    return hmac.new(key, f"{_EVIDENCE_VERSION_DOMAIN}\0{canonical}".encode("utf-8"), hashlib.sha256).hexdigest()


def _freeze_prepared(
    db: Session,
    user_id: UUID,
    run_reference: str,
    worker_id: str,
    prepared: PreparedPreTradeCheck,
    *,
    lease_time: datetime | None,
    digest_key: bytes | None,
) -> PreTradeCheckConstructionResult:
    record = db.scalar(
        select(PreTradeCheckRun)
        .where(PreTradeCheckRun.user_id == user_id, PreTradeCheckRun.run_reference == run_reference)
        .with_for_update()
    )
    if record is None:
        raise admission.PreTradeCheckNotFound
    if record.state == "evidence_frozen":
        db.rollback()
        return _read_frozen_result(db, user_id, run_reference)
    _require_active_lease(record, worker_id, lease_time=lease_time)
    work_item, command, expected_digest = admission._validated_work_item(
        db,
        record,
        digest_key=digest_key,
    )
    record.active_command_digest = expected_digest
    record.review_basis_version_bundle_json = prepared.version_bundle.model_dump(mode="json")
    record.review_basis_digest = admission._review_basis_digest(
        record.user_id,
        command,
        prepared.version_bundle,
        key=digest_key or admission._digest_key(),
    )
    record.state = "evidence_frozen"
    record.reader_phase = "preparing_review"
    record.save_state = "not_saved"
    record.lease_owner = None
    record.lease_expires_at = None
    record.revision += 1
    work_item.lifecycle_state = "frozen"
    db.delete(work_item)

    # Retain the already-validated deterministic source projection in the same
    # short transaction as the artifact and run marker.  The older public save
    # helper commits source rows independently; using it here would create a
    # half-frozen source if the artifact transaction later failed.
    if (
        prepared.artifact.source_kind is None
        or prepared.artifact.source_reference is None
        or prepared.artifact.scope_metadata is None
        or prepared.artifact.deterministic_summary is None
    ):
        raise admission.PreTradeCheckPersistenceError("pre-trade check source projection is missing")
    db.add(
        SavedReviewSource(
            user_id=user_id,
            source_kind=prepared.artifact.source_kind,
            source_reference=prepared.artifact.source_reference,
            scope_metadata_json=prepared.artifact.scope_metadata.model_dump(mode="json"),
            deterministic_summary_json=prepared.artifact.deterministic_summary.model_dump(mode="json"),
            generated_at=prepared.artifact.generated_at,
            review_pipeline_label=prepared.artifact.review_pipeline_label,
            limitations_json=list(prepared.artifact.limitations),
            caveat_codes_json=list(prepared.artifact.caveat_codes),
        )
    )

    report_thread = db.scalar(
        select(ReportThread)
        .where(
            ReportThread.id == record.report_thread_id,
            ReportThread.user_id == user_id,
            ReportThread.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if report_thread is None:
        raise admission.PreTradeCheckPersistenceError("pre-trade check report shell is missing")
    report_thread.saved_artifact_json = prepared.artifact.model_dump(mode="json")
    report_thread.status = "preparing_review"
    db.add(report_thread)
    db.commit()
    return PreTradeCheckConstructionResult(
        run_reference=run_reference,
        state="evidence_frozen",
        artifact=prepared.artifact,
        evidence=prepared.evidence,
        workspace=prepared.workspace,
    )


def _read_frozen_result(
    db: Session,
    user_id: UUID,
    run_reference: str,
) -> PreTradeCheckConstructionResult:
    record = db.scalar(
        select(PreTradeCheckRun).where(
            PreTradeCheckRun.user_id == user_id,
            PreTradeCheckRun.run_reference == run_reference,
        )
    )
    if record is None:
        raise admission.PreTradeCheckNotFound
    report_thread = db.scalar(
        select(ReportThread).where(
            ReportThread.id == record.report_thread_id,
            ReportThread.user_id == user_id,
        )
    )
    db.rollback()
    if report_thread is None or not isinstance(report_thread.saved_artifact_json, dict):
        raise PreTradeCheckConstructionError("frozen pre-trade check artifact is unavailable")
    try:
        artifact = SavedReviewArtifactRead.model_validate(report_thread.saved_artifact_json)
        evidence = SavedEvidencePackageRead.from_saved_review_artifact(artifact)
    except (TypeError, ValidationError, ValueError):
        raise PreTradeCheckConstructionError("frozen pre-trade check artifact is invalid") from None
    return PreTradeCheckConstructionResult(
        run_reference=run_reference,
        state=record.state,
        artifact=artifact,
        evidence=evidence,
        workspace=None,
    )


def _mark_preparation_failed(
    db: Session,
    user_id: UUID,
    run_reference: str,
    worker_id: str,
    *,
    lease_time: datetime | None,
) -> None:
    db.rollback()
    record = db.scalar(
        select(PreTradeCheckRun)
        .where(PreTradeCheckRun.user_id == user_id, PreTradeCheckRun.run_reference == run_reference)
        .with_for_update()
    )
    if record is None:
        raise admission.PreTradeCheckNotFound
    if record.state == "evidence_frozen":
        db.rollback()
        return
    try:
        _require_active_lease(record, worker_id, lease_time=lease_time)
    except PreTradeCheckWorkerConflict:
        db.rollback()
        raise
    record.state = "terminal"
    record.reader_phase = "terminal"
    record.terminal_outcome = _PREPARATION_FAILURE
    record.save_state = "not_saved"
    record.lease_owner = None
    record.lease_expires_at = None
    record.revision += 1
    work_item = db.scalar(select(PreTradeCheckWorkItem).where(PreTradeCheckWorkItem.run_id == record.id))
    if work_item is not None:
        db.delete(work_item)
    report_thread = db.scalar(
        select(ReportThread)
        .where(ReportThread.id == record.report_thread_id, ReportThread.user_id == user_id)
        .with_for_update()
    )
    if report_thread is not None:
        report_thread.status = _PREPARATION_FAILURE
        report_thread.saved_artifact_json = None
        db.add(report_thread)
    db.commit()


def _require_active_lease(
    record: PreTradeCheckRun,
    worker_id: str,
    *,
    lease_time: datetime | None,
) -> None:
    """Require the same live construction lease at every mutation boundary."""

    current_time = (lease_time or datetime.now(UTC)).astimezone(UTC)
    lease_expires_at = record.lease_expires_at
    if (
        record.state != "preparing_review"
        or record.lease_owner != worker_id
        or lease_expires_at is None
        or lease_expires_at <= current_time
    ):
        raise PreTradeCheckWorkerConflict("pre-trade check construction lease is not active")
