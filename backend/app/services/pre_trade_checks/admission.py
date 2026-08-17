from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import secrets
from typing import Final
from uuid import UUID

from pydantic_core import to_jsonable_python
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import ConfigurationError, Settings, get_settings
from app.models.agent_run import AgentRun
from app.models.agent_step import AgentStep
from app.models.broker_account import BrokerAccount
from app.models.broker_connection import BrokerConnection
from app.models.pre_trade_check import PreTradeCheckRun, PreTradeCheckWorkItem
from app.models.report_thread import ReportThread
from app.models.user import User
from app.schemas.pre_trade_checks import (
    PreTradeCheckAcceptedRead,
    PreTradeCheckCommand,
    PreTradeCheckVersionBundle,
    validate_idempotency_key,
)
from app.schemas.trade_review_workspace import validate_account_reference
from app.services.agent_team.auditing.v3_value_gates import P36_ROLE_PROMPT_VERSION
from app.services.agent_team.llm_clients.config import LLMRuntimeSnapshot
from app.services.broker_import.references import opaque_account_reference
from app.services.pre_trade_checks.model_options import (
    ModelSelectionError,
    validate_model_selection_for_admission,
)


CONTENT_WITHHOLD_SUPPRESSION_COOLDOWN_SECONDS: Final[int] = 300
CONTENT_WITHHOLD_SUPPRESSION_MARKER: Final[str] = "content_withhold"
CONTENT_WITHHOLD_TERMINALS: Final[frozenset[str]] = frozenset({"content_withheld", "partial"})
TERMINAL_OUTCOMES: Final[frozenset[str]] = frozenset(
    {
        "preparation_failed",
        "provider_unavailable",
        "completed",
        "partial",
        "content_withheld",
        "persistence_recovery_required",
    }
)
EXCLUDED_SUPPRESSION_TERMINALS: Final[frozenset[str]] = frozenset(
    {"preparation_failed", "provider_unavailable", "completed", "persistence_recovery_required"}
)
# Section 9.4's library-report outcomes. Preparation and persistence-recovery
# terminals remain deliberately absent until a reviewed finalizer saves a report.
REPORT_LIBRARY_TERMINAL_OUTCOMES: Final[frozenset[str]] = frozenset(
    {"completed", "partial", "provider_unavailable", "content_withheld"}
)
_DIGEST_ALGORITHM: Final[str] = "hmac-sha256"
SUPPRESSION_COMMAND_PROJECTION_VERSION: Final[str] = "upc-suppression-command-v1"
SUPPRESSION_COMMAND_FIELD_PATH_ALLOWLIST: Final[tuple[str, ...]] = (
    "supported_flow",
    "symbol",
    "quantity",
    "price_assumption",
    "option_leg",
    "option_leg.underlying_symbol",
    "option_leg.option_type",
    "option_leg.leg_action",
    "option_leg.expiration_date",
    "option_leg.strike",
    "option_leg.quantity",
    "option_leg.premium",
    "option_leg.multiplier",
    "option_leg.occ_symbol",
    "option_leg.support_status",
    "option_leg.unsupported_reason",
    "portfolio_context_selection",
    "portfolio_context_selection.mode",
    "portfolio_context_selection.context_reference",
    "review_account_selection",
    "review_account_selection.mode",
    "review_account_selection.account_reference",
)
_EVIDENCE_CONTRACT_VERSION: Final[str] = "p36-upc-evidence-v1"
_ANALYST_PROMPT_VERSION: Final[str] = P36_ROLE_PROMPT_VERSION
_GATE_VERSION: Final[str] = "v3-frozen"
CURRENT_REVIEW_BASIS_VERSION_BUNDLE: Final[PreTradeCheckVersionBundle] = PreTradeCheckVersionBundle(
    evidence_snapshot_version=None,
    prompt_version=P36_ROLE_PROMPT_VERSION,
    gate_version=_GATE_VERSION,
    contract_version=_EVIDENCE_CONTRACT_VERSION,
)


class PreTradeCheckConflict(Exception):
    """Static public conflict; callers must not attach the internal cause."""


class PreTradeCheckNotFound(Exception):
    """Internal ownership-safe lookup failure."""


class PreTradeCheckPersistenceError(Exception):
    """Closed internal failure for an invalid private command work item."""


PreTradeCheckModelSelectionError = ModelSelectionError


@dataclass(frozen=True)
class AdmissionResult:
    record: PreTradeCheckRun
    reused_existing_run: bool


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _digest_key(settings: Settings | None = None) -> bytes:
    active_settings = settings or get_settings()
    # Reuse the existing local authentication secret; no new environment toggle
    # or independently managed signing key is introduced by this slice.
    if not active_settings.local_dev_access_token:
        raise ConfigurationError("pre-trade admission signing key is not configured")
    return active_settings.local_dev_access_token.encode("utf-8")


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _compact_mapping(values: dict[str, object]) -> dict[str, object]:
    return {key: value for key, value in values.items() if value is not None}


def canonical_command(payload: PreTradeCheckCommand) -> str:
    return _canonical_json(payload.model_dump(mode="json", exclude_none=True))


def suppression_command_projection(payload: PreTradeCheckCommand) -> dict[str, object]:
    """Project only the reviewed pre-model-selection command field paths."""

    option_leg = payload.option_leg
    return to_jsonable_python(
        _compact_mapping(
            {
                "supported_flow": payload.supported_flow,
                "symbol": payload.symbol,
                "quantity": payload.quantity,
                "price_assumption": payload.price_assumption,
                "option_leg": (
                    None
                    if option_leg is None
                    else _compact_mapping(
                        {
                            "underlying_symbol": option_leg.underlying_symbol,
                            "option_type": option_leg.option_type,
                            "leg_action": option_leg.leg_action,
                            "expiration_date": option_leg.expiration_date,
                            "strike": option_leg.strike,
                            "quantity": option_leg.quantity,
                            "premium": option_leg.premium,
                            "multiplier": option_leg.multiplier,
                            "occ_symbol": option_leg.occ_symbol,
                            "support_status": option_leg.support_status,
                            "unsupported_reason": option_leg.unsupported_reason,
                        }
                    )
                ),
                "portfolio_context_selection": _compact_mapping(
                    {
                        "mode": payload.portfolio_context_selection.mode,
                        "context_reference": payload.portfolio_context_selection.context_reference,
                    }
                ),
                "review_account_selection": _compact_mapping(
                    {
                        "mode": payload.review_account_selection.mode,
                        "account_reference": payload.review_account_selection.account_reference,
                    }
                ),
            }
        )
    )


def canonical_suppression_command(payload: PreTradeCheckCommand) -> str:
    return _canonical_json(suppression_command_projection(payload))


def keyed_digest(value: str, *, key: bytes, domain: str) -> str:
    message = f"{domain}\0{value}".encode("utf-8")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def review_account_digest(
    user_id: UUID,
    account_reference: str,
    *,
    digest_key: bytes | None = None,
) -> str:
    """Return the private, domain-separated digest for a selected account ref."""

    reference = validate_account_reference(account_reference)
    return keyed_digest(
        f"{user_id}:{reference}",
        key=digest_key or _digest_key(),
        domain="upc-review-account-v1",
    )


def _review_basis_digest(
    user_id: UUID,
    payload: PreTradeCheckCommand,
    version_bundle: PreTradeCheckVersionBundle,
    *,
    key: bytes,
) -> str:
    return keyed_digest(
        _canonical_json(
            {
                "command": suppression_command_projection(payload),
                "version_bundle": version_bundle.model_dump(mode="json"),
            }
        ),
        key=key,
        domain=f"upc-review-basis-v1:{user_id}",
    )


def command_digests(
    user_id: UUID,
    payload: PreTradeCheckCommand,
    idempotency_key: str,
    *,
    digest_key: bytes | None = None,
    version_bundle: PreTradeCheckVersionBundle | None = None,
) -> tuple[str, str, str]:
    validate_idempotency_key(idempotency_key)
    key = digest_key or _digest_key()
    active_version_bundle = version_bundle or CURRENT_REVIEW_BASIS_VERSION_BUNDLE
    command = canonical_command(payload)
    user_prefix = f"{user_id}:{command}"
    return (
        keyed_digest(f"{user_id}:{idempotency_key}", key=key, domain="upc-idempotency-v1"),
        keyed_digest(user_prefix, key=key, domain="upc-active-command-v1"),
        _review_basis_digest(user_id, payload, active_version_bundle, key=key),
    )


def suppression_command_digest(
    user_id: UUID,
    payload: PreTradeCheckCommand,
    *,
    digest_key: bytes | None = None,
) -> str:
    """Return the model-independent digest using the historical active domain."""

    return keyed_digest(
        f"{user_id}:{canonical_suppression_command(payload)}",
        key=digest_key or _digest_key(),
        domain="upc-active-command-v1",
    )


def _reference(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(16)}"


def _projection(record: PreTradeCheckRun, *, reused_existing_run: bool) -> PreTradeCheckAcceptedRead:
    return PreTradeCheckAcceptedRead(
        run_reference=record.run_reference,
        thread_reference=record.thread_reference,
        report_reference=record.report_reference,
        reader_phase=record.reader_phase,
        progress_url=f"/users/{record.user_id}/pre-trade-checks/{record.run_reference}",
        report_url=None,
        reused_existing_run=reused_existing_run,
        revision=record.revision,
        updated_at=record.updated_at,
    )


def _user_exists(db: Session, user_id: UUID) -> bool:
    return db.scalar(select(User.id).where(User.id == user_id, User.deleted_at.is_(None))) is not None


def _validate_owned_account_selector(
    db: Session,
    user_id: UUID,
    payload: PreTradeCheckCommand,
) -> None:
    selection = payload.review_account_selection
    if payload.portfolio_context_selection.mode == "selected_context":
        # There is no persisted user-owned context registry in the current
        # application. Never infer ownership from an opaque client reference.
        raise PreTradeCheckNotFound
    if selection.mode != "selected_account" or selection.account_reference is None:
        return
    try:
        account_reference = validate_account_reference(selection.account_reference)
        owned_accounts = db.scalars(
            select(BrokerAccount)
            .join(BrokerConnection, BrokerAccount.broker_connection_id == BrokerConnection.id)
            .where(
                BrokerAccount.deleted_at.is_(None),
                BrokerConnection.user_id == user_id,
                BrokerConnection.deleted_at.is_(None),
            )
            .with_for_update()
        ).all()
        owned_account = next(
            (account for account in owned_accounts if opaque_account_reference(account.id) == account_reference),
            None,
        )
    except Exception:
        # Ownership resolution is a fail-closed local read. It does not refresh
        # the broker or expose the underlying lookup failure.
        raise PreTradeCheckNotFound from None
    if owned_account is None:
        raise PreTradeCheckNotFound


def _existing_for_idempotency(db: Session, user_id: UUID, digest: str) -> PreTradeCheckRun | None:
    return db.scalar(
        select(PreTradeCheckRun)
        .where(PreTradeCheckRun.user_id == user_id, PreTradeCheckRun.idempotency_digest == digest)
        .with_for_update()
    )


def _active_for_command(db: Session, user_id: UUID, digest: str) -> PreTradeCheckRun | None:
    return db.scalar(
        select(PreTradeCheckRun)
        .where(
            PreTradeCheckRun.user_id == user_id,
            PreTradeCheckRun.active_command_digest == digest,
            PreTradeCheckRun.terminal_outcome.is_(None),
        )
        .with_for_update()
    )


def _suppressed_for_basis(
    db: Session,
    user_id: UUID,
    digest: str,
    now: datetime,
) -> PreTradeCheckRun | None:
    return db.scalar(
        select(PreTradeCheckRun)
        .where(
            PreTradeCheckRun.user_id == user_id,
            PreTradeCheckRun.review_basis_digest == digest,
            PreTradeCheckRun.suppression_marker == CONTENT_WITHHOLD_SUPPRESSION_MARKER,
            PreTradeCheckRun.suppression_expires_at > now,
            PreTradeCheckRun.terminal_outcome.in_(CONTENT_WITHHOLD_TERMINALS),
        )
        .order_by(PreTradeCheckRun.updated_at.desc(), PreTradeCheckRun.id.desc())
        .with_for_update()
    )


def _suppressed_for_equivalent_command_without_new_evidence(
    db: Session,
    user_id: UUID,
    suppression_digest: str,
    current_bundle: PreTradeCheckVersionBundle,
    now: datetime,
) -> PreTradeCheckRun | None:
    """Keep the prior frozen basis when admission cannot establish a new version."""

    if current_bundle.evidence_snapshot_version is not None:
        return None
    candidates = db.scalars(
        select(PreTradeCheckRun)
        .where(
            PreTradeCheckRun.user_id == user_id,
            or_(
                PreTradeCheckRun.suppression_command_digest == suppression_digest,
                (
                    PreTradeCheckRun.suppression_command_digest.is_(None)
                    & (PreTradeCheckRun.active_command_digest == suppression_digest)
                ),
            ),
            PreTradeCheckRun.suppression_marker == CONTENT_WITHHOLD_SUPPRESSION_MARKER,
            PreTradeCheckRun.suppression_expires_at > now,
            PreTradeCheckRun.terminal_outcome.in_(CONTENT_WITHHOLD_TERMINALS),
        )
        .order_by(PreTradeCheckRun.updated_at.desc(), PreTradeCheckRun.id.desc())
        .with_for_update()
    ).all()
    current_without_evidence = current_bundle.model_dump(mode="json", exclude={"evidence_snapshot_version"})
    for candidate in candidates:
        stored_bundle = candidate.review_basis_version_bundle_json or {}
        if isinstance(stored_bundle, dict) and {
            key: stored_bundle.get(key) for key in current_without_evidence
        } == current_without_evidence:
            return candidate
    return None


def admit_pre_trade_check(
    db: Session,
    user_id: UUID,
    payload: PreTradeCheckCommand,
    idempotency_key: str,
    *,
    settings: Settings | None = None,
    digest_key: bytes | None = None,
    now: datetime | None = None,
    version_bundle: PreTradeCheckVersionBundle | None = None,
    require_model_selection: bool = False,
    runtime_snapshot: LLMRuntimeSnapshot | None = None,
) -> AdmissionResult:
    """Atomically admit one shell, or return an existing safe shell."""

    if require_model_selection or payload.model_selection is not None:
        validate_model_selection_for_admission(
            payload.model_selection,
            runtime_snapshot=runtime_snapshot,
        )
    # Keep the value local to this pre-shell validation boundary.  The later
    # provider/provenance lane owns persistence and dispatch; admission must
    # not resolve or construct a provider from it.
    current_time = now or _now_utc()
    active_version_bundle = PreTradeCheckVersionBundle.model_validate(
        version_bundle or CURRENT_REVIEW_BASIS_VERSION_BUNDLE
    )
    admission_key = digest_key or _digest_key(settings)
    idempotency_digest, active_digest, basis_digest = command_digests(
        user_id,
        payload,
        idempotency_key,
        digest_key=admission_key,
        version_bundle=active_version_bundle,
    )
    suppression_digest = suppression_command_digest(user_id, payload, digest_key=admission_key)
    if not _user_exists(db, user_id):
        db.rollback()
        raise PreTradeCheckNotFound
    try:
        _validate_owned_account_selector(db, user_id, payload)
    except PreTradeCheckNotFound:
        db.rollback()
        raise
    selected_account_digest = None
    selection = payload.review_account_selection
    if selection.mode == "selected_account" and selection.account_reference is not None:
        selected_account_digest = review_account_digest(
            user_id,
            selection.account_reference,
            digest_key=admission_key,
        )

    try:
        existing = _existing_for_idempotency(db, user_id, idempotency_digest)
        if existing is not None:
            if existing.active_command_digest != active_digest:
                db.rollback()
                raise PreTradeCheckConflict
            db.rollback()
            return AdmissionResult(existing, True)

        active = _active_for_command(db, user_id, active_digest)
        if active is not None:
            db.rollback()
            return AdmissionResult(active, True)

        suppressed = _suppressed_for_basis(db, user_id, basis_digest, current_time)
        if suppressed is None:
            suppressed = _suppressed_for_equivalent_command_without_new_evidence(
                db, user_id, suppression_digest, active_version_bundle, current_time
            )
        if suppressed is not None:
            db.rollback()
            return AdmissionResult(suppressed, True)

        report_thread = ReportThread(
            user_id=user_id,
            title="Pre-trade review",
            report_type="pre_trade_check",
            status="preparing_review",
        )
        db.add(report_thread)
        db.flush()
        agent_run = AgentRun(
            user_id=user_id,
            report_thread_id=report_thread.id,
            run_type="pre_trade_check",
            status="queued",
        )
        db.add(agent_run)
        db.flush()
        db.add(
            AgentStep(
                agent_run_id=agent_run.id,
                step_order=1,
                step_key="pre_trade_check_admission",
                step_type="admission",
                status="queued",
            )
        )
        record = PreTradeCheckRun(
            user_id=user_id,
            report_thread_id=report_thread.id,
            agent_run_id=agent_run.id,
            run_reference=_reference("ptrun"),
            thread_reference=_reference("rptth"),
            report_reference=_reference("svrev"),
            idempotency_digest=idempotency_digest,
            active_command_digest=active_digest,
            review_basis_digest=basis_digest,
            suppression_command_digest=suppression_digest,
            review_account_digest=selected_account_digest,
            review_basis_version_bundle_json=active_version_bundle.model_dump(mode="json"),
        )
        db.add(record)
        db.flush()
        db.add(
            PreTradeCheckWorkItem(
                run_id=record.id,
                command_digest=active_digest,
                command_payload_json=payload.model_dump(mode="json", exclude_none=True),
                lifecycle_state="queued",
            )
        )
        db.commit()
        db.refresh(record)
        return AdmissionResult(record, False)
    except IntegrityError:
        db.rollback()
        existing = _existing_for_idempotency(db, user_id, idempotency_digest)
        if existing is not None:
            if existing.active_command_digest != active_digest:
                db.rollback()
                raise PreTradeCheckConflict from None
            db.rollback()
            return AdmissionResult(existing, True)
        active = _active_for_command(db, user_id, active_digest)
        if active is not None:
            db.rollback()
            return AdmissionResult(active, True)
        db.rollback()
        raise PreTradeCheckConflict from None


def response_for_admission(result: AdmissionResult) -> PreTradeCheckAcceptedRead:
    return _projection(result.record, reused_existing_run=result.reused_existing_run)


def _validated_work_item(
    db: Session,
    record: PreTradeCheckRun,
    *,
    digest_key: bytes | None = None,
) -> tuple[PreTradeCheckWorkItem, PreTradeCheckCommand, str]:
    work_item = db.scalar(
        select(PreTradeCheckWorkItem).where(PreTradeCheckWorkItem.run_id == record.id).with_for_update()
    )
    if work_item is None:
        raise PreTradeCheckPersistenceError("private command work item is missing")
    try:
        command = PreTradeCheckCommand.model_validate(work_item.command_payload_json)
        expected_digest = keyed_digest(
            f"{record.user_id}:{canonical_command(command)}",
            key=digest_key or _digest_key(),
            domain="upc-active-command-v1",
        )
        if work_item.command_digest != expected_digest or record.active_command_digest != expected_digest:
            raise ValueError("private command digest mismatch")
    except Exception:
        raise PreTradeCheckPersistenceError("private command work item is invalid") from None
    return work_item, command, expected_digest


def read_pre_trade_check_command(
    db: Session, run_reference: str, *, digest_key: bytes | None = None
) -> PreTradeCheckCommand:
    """Revalidate the private command for an internal worker/read boundary."""

    record = db.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.run_reference == run_reference))
    if record is None:
        raise PreTradeCheckNotFound
    _, command, _ = _validated_work_item(db, record, digest_key=digest_key)
    db.rollback()
    return command


def update_review_basis_version_bundle(
    db: Session,
    run_reference: str,
    version_bundle: PreTradeCheckVersionBundle,
    *,
    digest_key: bytes | None = None,
) -> PreTradeCheckRun:
    """Update reviewed versions at a freeze boundary and recompute the basis digest."""

    record = db.scalar(
        select(PreTradeCheckRun).where(PreTradeCheckRun.run_reference == run_reference).with_for_update()
    )
    if record is None:
        raise PreTradeCheckNotFound
    if record.terminal_outcome is not None:
        raise ValueError("terminal review basis cannot be changed")
    _, command, expected_digest = _validated_work_item(db, record, digest_key=digest_key)
    record.active_command_digest = expected_digest
    bundle = PreTradeCheckVersionBundle.model_validate(version_bundle)
    record.review_basis_version_bundle_json = bundle.model_dump(mode="json")
    record.review_basis_digest = _review_basis_digest(
        record.user_id,
        command,
        bundle,
        key=digest_key or _digest_key(),
    )
    record.suppression_command_digest = suppression_command_digest(
        record.user_id,
        command,
        digest_key=digest_key,
    )
    record.revision += 1
    db.commit()
    db.refresh(record)
    return record


def freeze_pre_trade_check_command(
    db: Session,
    run_reference: str,
    version_bundle: PreTradeCheckVersionBundle,
    *,
    digest_key: bytes | None = None,
) -> PreTradeCheckRun:
    """Freeze the deterministic source and remove the private command payload."""

    record = db.scalar(
        select(PreTradeCheckRun).where(PreTradeCheckRun.run_reference == run_reference).with_for_update()
    )
    if record is None:
        raise PreTradeCheckNotFound
    if not version_bundle.evidence_snapshot_version:
        raise ValueError("a frozen evidence version is required")
    work_item, command, expected_digest = _validated_work_item(db, record, digest_key=digest_key)
    record.active_command_digest = expected_digest
    bundle = PreTradeCheckVersionBundle.model_validate(version_bundle)
    record.review_basis_version_bundle_json = bundle.model_dump(mode="json")
    record.review_basis_digest = _review_basis_digest(
        record.user_id,
        command,
        bundle,
        key=digest_key or _digest_key(),
    )
    record.suppression_command_digest = suppression_command_digest(
        record.user_id,
        command,
        digest_key=digest_key,
    )
    record.state = "evidence_frozen"
    record.revision += 1
    work_item.lifecycle_state = "frozen"
    db.delete(work_item)
    db.commit()
    db.refresh(record)
    return record


def mark_terminal_outcome(
    db: Session,
    run_reference: str,
    terminal_outcome: str,
    *,
    content_withheld: bool = False,
    now: datetime | None = None,
) -> PreTradeCheckRun:
    """Store a closed terminal result without retaining content or diagnostics."""

    if terminal_outcome not in TERMINAL_OUTCOMES:
        raise ValueError("unsupported terminal outcome")
    if content_withheld and terminal_outcome not in {"partial", "content_withheld"}:
        raise ValueError("content withholding is only valid for a partial or withheld terminal")
    current_time = now or _now_utc()
    record = db.scalar(
        select(PreTradeCheckRun).where(PreTradeCheckRun.run_reference == run_reference).with_for_update()
    )
    if record is None:
        raise PreTradeCheckNotFound
    record.state = "terminal"
    record.reader_phase = "terminal"
    record.terminal_outcome = terminal_outcome
    # The reviewed finalizer owns the atomic transition to save_state="saved".
    # A generic terminal marker alone is never proof that an artifact persisted.
    record.save_state = "not_saved"
    record.revision += 1
    should_suppress = terminal_outcome == "content_withheld" or (
        terminal_outcome == "partial" and content_withheld
    )
    if should_suppress:
        record.suppression_marker = CONTENT_WITHHOLD_SUPPRESSION_MARKER
        record.suppression_expires_at = current_time + timedelta(seconds=CONTENT_WITHHOLD_SUPPRESSION_COOLDOWN_SECONDS)
    else:
        record.suppression_marker = None
        record.suppression_expires_at = None
    work_item = db.scalar(select(PreTradeCheckWorkItem).where(PreTradeCheckWorkItem.run_id == record.id))
    if work_item is not None:
        db.delete(work_item)
    db.commit()
    db.refresh(record)
    return record


def claim_next_pre_trade_check(
    db: Session,
    worker_id: str,
    *,
    now: datetime | None = None,
    lease_seconds: int = 120,
    digest_key: bytes | None = None,
) -> PreTradeCheckRun | None:
    """Claim only unstarted work; an expired started attempt is never repeated."""

    if not worker_id or len(worker_id) > 120 or lease_seconds <= 0:
        raise ValueError("invalid worker lease arguments")
    current_time = now or _now_utc()
    record = db.scalar(
        select(PreTradeCheckRun)
        .where(
            PreTradeCheckRun.terminal_outcome.is_(None),
            PreTradeCheckRun.provider_attempt_started.is_(False),
            (PreTradeCheckRun.lease_expires_at.is_(None) | (PreTradeCheckRun.lease_expires_at <= current_time)),
        )
        .order_by(PreTradeCheckRun.created_at.asc())
        .with_for_update(skip_locked=True)
    )
    if record is None:
        db.rollback()
        return None
    if record.state == "preparing_review":
        _validated_work_item(db, record, digest_key=digest_key)
        work_item = db.scalar(
            select(PreTradeCheckWorkItem).where(PreTradeCheckWorkItem.run_id == record.id).with_for_update()
        )
        if work_item is not None:
            work_item.lifecycle_state = "claimed"
    record.lease_owner = worker_id
    record.lease_expires_at = current_time + timedelta(seconds=lease_seconds)
    record.revision += 1
    db.commit()
    db.refresh(record)
    return record


def claim_pre_trade_check_by_reference(
    db: Session,
    user_id: UUID,
    run_reference: str,
    worker_id: str,
    *,
    now: datetime | None = None,
    lease_seconds: int = 120,
    digest_key: bytes | None = None,
) -> PreTradeCheckRun | None:
    """Claim one exact preparation run without consulting the queue.

    This is deliberately narrower than ``claim_next_pre_trade_check``.  The
    unified one-click coordinator already has an admitted opaque run reference
    and must never bind construction to whichever queued row happens to win a
    skip-locked query.
    """

    if not worker_id or len(worker_id) > 120 or lease_seconds <= 0:
        raise ValueError("invalid worker lease arguments")
    current_time = now or _now_utc()
    record = db.scalar(
        select(PreTradeCheckRun)
        .where(
            PreTradeCheckRun.user_id == user_id,
            PreTradeCheckRun.run_reference == run_reference,
            PreTradeCheckRun.state == "preparing_review",
            PreTradeCheckRun.terminal_outcome.is_(None),
            PreTradeCheckRun.provider_attempt_started.is_(False),
            (PreTradeCheckRun.lease_expires_at.is_(None) | (PreTradeCheckRun.lease_expires_at <= current_time)),
        )
        .with_for_update()
    )
    if record is None:
        db.rollback()
        return None
    try:
        _validated_work_item(db, record, digest_key=digest_key)
        work_item = db.scalar(
            select(PreTradeCheckWorkItem).where(PreTradeCheckWorkItem.run_id == record.id).with_for_update()
        )
        if work_item is None:
            raise PreTradeCheckPersistenceError("private command work item is missing")
        work_item.lifecycle_state = "claimed"
    except Exception:
        db.rollback()
        raise
    record.lease_owner = worker_id
    record.lease_expires_at = current_time + timedelta(seconds=lease_seconds)
    record.revision += 1
    db.commit()
    db.refresh(record)
    return record


def release_pre_trade_check_lease(db: Session, run_reference: str, worker_id: str) -> None:
    record = db.scalar(
        select(PreTradeCheckRun)
        .where(PreTradeCheckRun.run_reference == run_reference, PreTradeCheckRun.lease_owner == worker_id)
        .with_for_update()
    )
    if record is None:
        raise PreTradeCheckNotFound
    record.lease_owner = None
    record.lease_expires_at = None
    record.revision += 1
    db.commit()


def clear_content_withhold_suppression(db: Session, run_reference: str) -> None:
    """Trusted operator path; intentionally no HTTP endpoint or reader exposure.

    From a controlled database console, the equivalent procedure is:
    ``UPDATE pre_trade_check_runs SET suppression_marker = NULL,
    suppression_expires_at = NULL, revision = revision + 1
    WHERE run_reference = :run_reference AND suppression_marker = 'content_withhold';``
    The supplied reference must be resolved from the operator's protected run
    record; this function does not return or disclose the command or reason.
    """

    record = db.scalar(
        select(PreTradeCheckRun)
        .where(
            PreTradeCheckRun.run_reference == run_reference,
            PreTradeCheckRun.suppression_marker == CONTENT_WITHHOLD_SUPPRESSION_MARKER,
        )
        .with_for_update()
    )
    if record is None:
        raise PreTradeCheckNotFound
    record.suppression_marker = None
    record.suppression_expires_at = None
    record.revision += 1
    db.commit()
