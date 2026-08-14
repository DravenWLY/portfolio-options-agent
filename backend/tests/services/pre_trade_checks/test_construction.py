from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.pre_trade_check import PreTradeCheckRun, PreTradeCheckWorkItem
from app.models.report_thread import ReportThread
from app.models.saved_review_source import SavedReviewSource
from app.models.user import User
from app.schemas.pre_trade_checks import PreTradeCheckCommand
from app.schemas.reports import SavedEvidencePackageRead, SavedReviewArtifactCreateRequest
from app.services.market_data.quote_freeze import FrozenCurrentQuote, FrozenReviewQuoteInputs
from app.services.pre_trade_checks import construction
from app.services.pre_trade_checks.admission import (
    PreTradeCheckPersistenceError,
    admit_pre_trade_check,
    claim_next_pre_trade_check,
)
from app.services.reports.crud import list_report_threads
from app.services.reports.crud import create_saved_review_artifact, record_saved_review_source


_DIGEST_KEY = b"test-only-key"
_FROZEN_AT = datetime(2026, 8, 14, 12, 0, tzinfo=UTC)


def _quote_inputs(*, live_session_state: str = "open_session") -> FrozenReviewQuoteInputs:
    live = FrozenCurrentQuote(
        symbol="XYZ",
        price=Decimal("392.00"),
        currency="USD",
        price_basis="as_traded",
        observed_at=datetime(2026, 8, 14, 15, 30, tzinfo=UTC),
        collected_at=_FROZEN_AT,
        source_label="Synthetic frozen quote",
        data_mode="synthetic",
        provider_status="available",
        freshness_status="fresh",
        session_state=live_session_state,
        session_complete=False,
        retention_classification="frozen_review_evidence",
        display_rights_classification="display_cleared",
    )
    previous_close = FrozenCurrentQuote(
        symbol="XYZ",
        price=Decimal("388.00"),
        currency="USD",
        price_basis="as_traded",
        observed_at=datetime(2026, 8, 13, 20, 0, tzinfo=UTC),
        collected_at=_FROZEN_AT,
        source_label="Synthetic frozen close",
        data_mode="eod",
        provider_status="available",
        freshness_status="fresh",
        session_state="completed_session",
        session_complete=True,
        retention_classification="frozen_review_evidence",
        display_rights_classification="display_cleared",
    )
    return FrozenReviewQuoteInputs(live_quote=live, previous_completed_close=previous_close)


def _command() -> PreTradeCheckCommand:
    return PreTradeCheckCommand.model_validate(
        {
            "supported_flow": "stock_buy",
            "symbol": "XYZ",
            "quantity": "2",
            "price_assumption": "10",
            "portfolio_context_selection": {"mode": "latest_available"},
            "review_account_selection": {"mode": "unselected"},
        }
    )


def _admit(db: Session, suffix: str):
    user = User(display_name=f"T2 Synthetic {suffix}", email=f"t2-{suffix}@example.com")
    db.add(user)
    db.commit()
    db.refresh(user)
    admission = admit_pre_trade_check(
        db,
        user.id,
        _command(),
        f"t2-{suffix}-idempotency-key",
        digest_key=_DIGEST_KEY,
        now=_FROZEN_AT,
    )
    return user, admission.record


def _construct(
    db: Session,
    user: User,
    record: PreTradeCheckRun,
    *,
    quote_resolver: construction.FrozenReviewQuoteResolver | None = None,
):
    return construction.construct_next_pre_trade_check(
        db,
        f"t2-worker-{uuid4().hex}",
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        quote_resolver=quote_resolver,
    )


def test_deterministic_preparation_builds_safe_evidence_without_provider_entry_points() -> None:
    prepared = construction._prepare(
        None,
        uuid4(),
        _command(),
        report_reference="svrev_0123456789abcdef0123456789abcdef",
        thread_title="Synthetic pre-trade review",
        report_type="pre_trade_check",
        generated_at=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
    )

    assert prepared.artifact.status == "saved"
    assert prepared.artifact.saved_at == _FROZEN_AT
    assert prepared.evidence.requires_runtime_tools is False
    assert prepared.version_bundle.evidence_snapshot_version
    assert prepared.artifact.source_reference is not None
    assert prepared.artifact.source_reference.startswith("trrev_")
    assert prepared.artifact.public_evidence.public_evidence_mode == "not_reviewed"
    artifact_json = prepared.artifact.model_dump(mode="json")
    for private_command_field in (
        "price_assumption",
        "quantity",
        "portfolio_context_selection",
        "review_account_selection",
    ):
        assert private_command_field not in artifact_json
    assert all(
        section.availability == "not_reviewed"
        for section in (
            prepared.artifact.public_evidence.public_company_profile,
            prepared.artifact.public_evidence.public_events_calendar,
            prepared.artifact.public_evidence.public_fundamentals_snapshot,
            prepared.artifact.public_evidence.public_market_context,
            prepared.artifact.public_evidence.public_news_snapshot,
            prepared.artifact.public_evidence.public_technical_context,
            prepared.artifact.public_evidence.fred_macro_series_snapshot,
            prepared.artifact.public_evidence.economic_awareness_snapshot,
        )
        if section is not None
    )


@pytest.mark.parametrize(
    ("quote_inputs", "expected_price"),
    (
        (_quote_inputs(live_session_state="open_session"), "392.00"),
        (_quote_inputs(live_session_state="after_hours"), "388.00"),
        (_quote_inputs(live_session_state="pre_market"), "388.00"),
        (FrozenReviewQuoteInputs(live_quote=None, previous_completed_close=None), None),
        (None, None),
    ),
)
def test_quote_selection_is_frozen_before_uptc_artifact_and_evidence_version(
    quote_inputs: FrozenReviewQuoteInputs | None,
    expected_price: str | None,
) -> None:
    prepared = construction._prepare(
        None,
        uuid4(),
        _command(),
        report_reference="svrev_0123456789abcdef0123456789abcdef",
        thread_title="Synthetic pre-trade review",
        report_type="pre_trade_check",
        generated_at=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        quote_inputs=quote_inputs,
    )

    selected = prepared.artifact.deterministic_summary.current_quote
    assert (selected.price if selected is not None else None) == expected_price
    assert prepared.evidence.current_quote == selected
    assert prepared.version_bundle.evidence_snapshot_version == construction._evidence_snapshot_version(
        prepared.artifact.scope_metadata,
        prepared.artifact.deterministic_summary,
        prepared.artifact.public_evidence,
        digest_key=_DIGEST_KEY,
    )
    artifact_json = prepared.artifact.model_dump(mode="json")
    assert "live_quote" not in artifact_json
    assert "previous_completed_close" not in artifact_json


def test_distinct_selected_quote_changes_evidence_snapshot_version() -> None:
    first_inputs = _quote_inputs(live_session_state="open_session")
    second_inputs = FrozenReviewQuoteInputs(
        live_quote=replace(first_inputs.live_quote, price=Decimal("393.00")),
        previous_completed_close=first_inputs.previous_completed_close,
    )
    first = construction._prepare(
        None,
        uuid4(),
        _command(),
        report_reference="svrev_0123456789abcdef0123456789abcdef",
        thread_title="Synthetic pre-trade review",
        report_type="pre_trade_check",
        generated_at=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        quote_inputs=first_inputs,
    )
    second = construction._prepare(
        None,
        uuid4(),
        _command(),
        report_reference="svrev_0123456789abcdef0123456789abcdef",
        thread_title="Synthetic pre-trade review",
        report_type="pre_trade_check",
        generated_at=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        quote_inputs=second_inputs,
    )

    assert first.artifact.deterministic_summary.current_quote is not None
    assert second.artifact.deterministic_summary.current_quote is not None
    assert first.artifact.deterministic_summary.current_quote.price == "392.00"
    assert second.artifact.deterministic_summary.current_quote.price == "393.00"
    assert first.version_bundle.evidence_snapshot_version != second.version_bundle.evidence_snapshot_version


def test_latest_available_construction_freezes_basis_and_keeps_report_out_of_library(db_session: Session) -> None:
    user, record = _admit(db_session, "success")

    result = _construct(db_session, user, record)

    assert result is not None
    assert result.state == "evidence_frozen"
    assert result.artifact is not None
    assert result.evidence is not None
    stored = db_session.get(PreTradeCheckRun, record.id)
    thread = db_session.get(ReportThread, record.report_thread_id)
    source = db_session.scalar(
        select(SavedReviewSource).where(
            SavedReviewSource.user_id == user.id,
            SavedReviewSource.source_reference == result.artifact.source_reference,
            SavedReviewSource.deleted_at.is_(None),
        )
    )
    assert stored is not None
    assert thread is not None
    assert source is not None
    assert source.deterministic_summary_json == result.artifact.deterministic_summary.model_dump(mode="json")
    assert stored.state == "evidence_frozen"
    assert stored.save_state == "not_saved"
    assert stored.review_basis_digest
    assert stored.review_basis_version_bundle_json["evidence_snapshot_version"]
    assert db_session.scalar(select(PreTradeCheckWorkItem).where(PreTradeCheckWorkItem.run_id == record.id)) is None
    assert thread.saved_artifact_json == result.artifact.model_dump(mode="json")
    assert "price_assumption" not in thread.saved_artifact_json
    assert list_report_threads(db_session, user.id) == []


def test_source_freeze_persists_only_selected_quote_and_readback_does_not_select(
    monkeypatch,
    db_session: Session,
) -> None:
    user = User(display_name="T2 Quote Source", email="t2-quote-source@example.com")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    prepared = construction._prepare(
        None,
        user.id,
        _command(),
        report_reference="svrev_abcdef0123456789abcdef0123456789",
        thread_title="Synthetic quote source",
        report_type="pre_trade_check",
        generated_at=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
    )
    payload = SavedReviewArtifactCreateRequest(
        source_kind="trade_review_workspace",
        source_reference="trrev_abcdef0123456789abcdef0123456789",
        title="Synthetic quote source",
        report_type="pre_trade_check",
        scope_metadata=prepared.artifact.scope_metadata,
        deterministic_summary=prepared.artifact.deterministic_summary,
        generated_at=prepared.artifact.generated_at,
        limitations=prepared.artifact.limitations,
        caveat_codes=prepared.artifact.caveat_codes,
    )

    source = record_saved_review_source(
        db_session,
        user.id,
        payload,
        quote_inputs=_quote_inputs(live_session_state="after_hours"),
    )

    assert source is not None
    assert source.deterministic_summary_json["current_quote"]["price"] == "388.00"
    assert "live_quote" not in source.deterministic_summary_json
    assert "previous_completed_close" not in source.deterministic_summary_json
    artifact = create_saved_review_artifact(db_session, user.id, payload)
    assert artifact is not None
    frozen_json = artifact.model_dump(mode="json")

    def fail_if_selection_is_attempted(*args, **kwargs):
        raise AssertionError("frozen quote selection was attempted during readback")

    monkeypatch.setattr(
        "app.services.market_data.quote_freeze.select_review_quote_for_evidence",
        fail_if_selection_is_attempted,
    )
    evidence = SavedEvidencePackageRead.from_saved_review_artifact(artifact)

    assert evidence.current_quote is not None
    assert evidence.current_quote.price == "388.00"
    assert artifact.model_dump(mode="json") == frozen_json


def test_claimed_quote_pair_freezes_source_artifact_and_version_once(
    monkeypatch,
    db_session: Session,
) -> None:
    user, record = _admit(db_session, "bound-quote")
    resolver_calls: list[tuple[UUID, str, str]] = []

    def resolve_quote(user_id: UUID, run_reference: str, command: PreTradeCheckCommand):
        resolver_calls.append((user_id, run_reference, command.symbol or ""))
        assert command.symbol == "XYZ"
        return _quote_inputs(live_session_state="after_hours")

    first = _construct(db_session, user, record, quote_resolver=resolve_quote)

    assert first is not None and first.artifact is not None and first.evidence is not None
    assert resolver_calls == [(user.id, record.run_reference, "XYZ")]
    assert first.artifact.deterministic_summary.current_quote is not None
    assert first.artifact.deterministic_summary.current_quote.price == "388.00"
    assert first.evidence.current_quote == first.artifact.deterministic_summary.current_quote
    stored = db_session.get(PreTradeCheckRun, record.id)
    thread = db_session.get(ReportThread, record.report_thread_id)
    source = db_session.scalar(
        select(SavedReviewSource).where(
            SavedReviewSource.user_id == user.id,
            SavedReviewSource.source_reference == first.artifact.source_reference,
            SavedReviewSource.deleted_at.is_(None),
        )
    )
    assert stored is not None and thread is not None and source is not None
    assert source.deterministic_summary_json == first.artifact.deterministic_summary.model_dump(mode="json")
    assert thread.saved_artifact_json == first.artifact.model_dump(mode="json")
    expected_version = construction._evidence_snapshot_version(
        first.artifact.scope_metadata,
        first.artifact.deterministic_summary,
        first.artifact.public_evidence,
        digest_key=_DIGEST_KEY,
    )
    assert stored.review_basis_version_bundle_json["evidence_snapshot_version"] == expected_version
    assert "live_quote" not in first.artifact.model_dump(mode="json")
    assert "previous_completed_close" not in first.artifact.model_dump(mode="json")

    def fail_if_readback_reconstructs(*args, **kwargs):
        raise AssertionError("frozen quote construction was attempted during readback")

    monkeypatch.setattr(construction, "build_trade_review_workspace_portfolio_preview", fail_if_readback_reconstructs)
    monkeypatch.setattr(construction, "select_review_quote_for_evidence", fail_if_readback_reconstructs)
    second = _construct(
        db_session,
        user,
        record,
        quote_resolver=lambda *_args: (_ for _ in ()).throw(AssertionError("resolver ran during readback")),
    )

    assert second is not None and second.artifact is not None and second.evidence is not None
    assert second.artifact.model_dump(mode="json") == first.artifact.model_dump(mode="json")
    assert second.evidence.current_quote == first.evidence.current_quote


def test_repeated_claim_returns_frozen_basis_without_reconstruction(monkeypatch, db_session: Session) -> None:
    user, record = _admit(db_session, "readback")
    first = _construct(db_session, user, record)
    assert first is not None and first.artifact is not None
    first_json = first.artifact.model_dump(mode="json")

    def fail_if_called(*args, **kwargs):
        raise AssertionError("deterministic reconstruction was attempted during readback")

    monkeypatch.setattr(construction, "build_trade_review_workspace_portfolio_preview", fail_if_called)
    monkeypatch.setattr(construction, "build_public_evidence_projection", fail_if_called)
    second = _construct(db_session, user, record)

    assert second is not None
    assert second.state == "evidence_frozen"
    assert second.artifact is not None
    assert second.artifact.model_dump(mode="json") == first_json


def test_preparation_failure_is_terminal_not_saved_and_not_in_report_library(monkeypatch, db_session: Session) -> None:
    user, record = _admit(db_session, "failure")

    def fail_before_construction(*args, **kwargs):
        raise ValueError("private synthetic preparation detail")

    monkeypatch.setattr(construction, "build_trade_review_workspace_portfolio_preview", fail_before_construction)
    result = _construct(db_session, user, record)

    assert result is not None
    assert result.state == "preparation_failed"
    assert result.artifact is None
    stored = db_session.get(PreTradeCheckRun, record.id)
    thread = db_session.get(ReportThread, record.report_thread_id)
    assert stored is not None and thread is not None
    assert stored.state == "terminal"
    assert stored.terminal_outcome == "preparation_failed"
    assert stored.save_state == "not_saved"
    assert thread.saved_artifact_json is None
    assert list_report_threads(db_session, user.id) == []


def test_tampered_private_command_fails_closed_without_echo(db_session: Session) -> None:
    user, record = _admit(db_session, "tamper")
    work_item = db_session.scalar(select(PreTradeCheckWorkItem).where(PreTradeCheckWorkItem.run_id == record.id))
    assert work_item is not None
    work_item.command_payload_json = {**work_item.command_payload_json, "symbol": "TAMPERED_PRIVATE_VALUE"}
    db_session.commit()

    with pytest.raises(PreTradeCheckPersistenceError) as caught:
        _construct(db_session, user, record)
    db_session.rollback()

    message = str(caught.value)
    assert message == "private command work item is invalid"
    assert "TAMPERED_PRIVATE_VALUE" not in message
    assert "digest" not in message


def test_freeze_transaction_rolls_back_source_artifact_and_marker(monkeypatch, db_session: Session) -> None:
    user, record = _admit(db_session, "rollback")
    original_add = db_session.add

    def fail_after_source_is_pending(value):
        if isinstance(value, ReportThread) and value.saved_artifact_json is not None:
            raise RuntimeError("synthetic freeze transaction failure")
        original_add(value)

    monkeypatch.setattr(db_session, "add", fail_after_source_is_pending)
    result = _construct(db_session, user, record)

    assert result is not None
    assert result.state == "preparation_failed"
    stored = db_session.get(PreTradeCheckRun, record.id)
    thread = db_session.get(ReportThread, record.report_thread_id)
    assert stored is not None and thread is not None
    assert stored.state == "terminal"
    assert stored.terminal_outcome == "preparation_failed"
    assert stored.save_state == "not_saved"
    assert thread.saved_artifact_json is None
    assert db_session.scalar(select(func.count()).select_from(SavedReviewSource)) == 0
    assert db_session.scalar(select(PreTradeCheckWorkItem).where(PreTradeCheckWorkItem.run_id == record.id)) is None


def test_expired_reclaimed_worker_cannot_freeze_or_mark_failure(db_session: Session) -> None:
    user, record = _admit(db_session, "reclaim")
    old_worker = "t2-old-worker"
    new_worker = "t2-new-worker"
    claimed = claim_next_pre_trade_check(
        db_session,
        old_worker,
        now=_FROZEN_AT,
        lease_seconds=1,
        digest_key=_DIGEST_KEY,
    )
    assert claimed is not None
    reclaimed = claim_next_pre_trade_check(
        db_session,
        new_worker,
        now=_FROZEN_AT.replace(second=_FROZEN_AT.second + 2),
        lease_seconds=120,
        digest_key=_DIGEST_KEY,
    )
    assert reclaimed is not None
    prepared = construction._prepare(
        None,
        user.id,
        _command(),
        report_reference=record.report_reference,
        thread_title="Synthetic pre-trade review",
        report_type="pre_trade_check",
        generated_at=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
    )
    reclaimed_at = _FROZEN_AT.replace(second=_FROZEN_AT.second + 2)

    with pytest.raises(construction.PreTradeCheckWorkerConflict) as freeze_error:
        construction._freeze_prepared(
            db_session,
            user.id,
            record.run_reference,
            old_worker,
            prepared,
            lease_time=reclaimed_at,
            digest_key=_DIGEST_KEY,
        )
    db_session.rollback()
    with pytest.raises(construction.PreTradeCheckWorkerConflict) as failure_error:
        construction._mark_preparation_failed(
            db_session,
            user.id,
            record.run_reference,
            old_worker,
            lease_time=reclaimed_at,
        )
    db_session.rollback()

    assert str(freeze_error.value) == "pre-trade check construction lease is not active"
    assert str(failure_error.value) == "pre-trade check construction lease is not active"
    stored = db_session.get(PreTradeCheckRun, record.id)
    thread = db_session.get(ReportThread, record.report_thread_id)
    assert stored is not None and thread is not None
    assert stored.state == "preparing_review"
    assert stored.lease_owner == new_worker
    assert thread.saved_artifact_json is None
    assert db_session.scalar(select(func.count()).select_from(SavedReviewSource)) == 0


def test_current_lease_owner_freezes_one_source_and_repeated_freeze_reads_it_back(db_session: Session) -> None:
    user, record = _admit(db_session, "owner")
    worker = "t2-current-worker"
    claimed = claim_next_pre_trade_check(
        db_session,
        worker,
        now=_FROZEN_AT,
        lease_seconds=120,
        digest_key=_DIGEST_KEY,
    )
    assert claimed is not None
    prepared = construction._prepare(
        None,
        user.id,
        _command(),
        report_reference=record.report_reference,
        thread_title="Synthetic pre-trade review",
        report_type="pre_trade_check",
        generated_at=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
    )

    first = construction._freeze_prepared(
        db_session,
        user.id,
        record.run_reference,
        worker,
        prepared,
        lease_time=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
    )
    second = construction._freeze_prepared(
        db_session,
        user.id,
        record.run_reference,
        worker,
        prepared,
        lease_time=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
    )

    assert first.state == second.state == "evidence_frozen"
    assert first.artifact is not None and second.artifact is not None
    assert first.artifact.model_dump(mode="json") == second.artifact.model_dump(mode="json")
    assert db_session.scalar(select(func.count()).select_from(SavedReviewSource)) == 1
    stored = db_session.get(PreTradeCheckRun, record.id)
    assert stored is not None and stored.state == "evidence_frozen"
