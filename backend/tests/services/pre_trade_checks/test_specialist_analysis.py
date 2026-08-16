from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4
import json

import pytest
from pydantic import ValidationError
from unittest.mock import Mock

from app.models.agent_run import AgentRun
from app.models.pre_trade_check import PreTradeCheckRun
from app.models.report_thread import ReportThread
from app.models.user import User
from app.schemas.reports import SavedReviewArtifactApiRead, SavedReviewArtifactRead
from app.schemas.specialist_analysis import SpecialistAnalysisProjection
from app.services.pre_trade_checks import coordinator
from app.services.pre_trade_checks.specialist_analysis import (
    _reconcile_expired_specialist_run,
    specialist_analysis_fields,
    specialist_analysis_from_frozen_artifact,
    specialist_analysis_from_summary,
    specialist_analysis_for_active_run,
    specialist_analysis_for_report_thread,
)
from tests.unit.test_report_agent_schemas import _saved_review_artifact


def _role(role_name: str, *, status: str = "completed", analysis_status: str | None = "accepted") -> object:
    return SimpleNamespace(
        role_name=role_name,
        role_status=status,
        provider_status="rate_limited" if analysis_status == "provider_unavailable" else "ok",
        analysis_status=analysis_status,
        summary_markdown="Validated specialist section.",
        live_report_markdown=None,
    )


def _summary(*roles: object, provider_mode: str = "tool_mediated_live") -> object:
    return SimpleNamespace(provider_mode=provider_mode, role_summaries=roles)


def test_specialist_truth_distinguishes_available_limited_and_unavailable() -> None:
    roles = (
        _role("fundamentals_analyst"),
        _role("news_analyst"),
        _role("technical_analyst"),
        _role("risk_management_agent"),
    )
    available = specialist_analysis_from_summary(_summary(*roles), deterministic_evidence_displayed=True)
    assert available == SpecialistAnalysisProjection("available", None, None)

    limited = specialist_analysis_from_summary(
        _summary(*roles[:2], _role("technical_analyst", status="skipped", analysis_status="no_evidence")),
        deterministic_evidence_displayed=True,
    )
    assert limited.state == "limited"
    assert limited.notice == "Specialist analysis was limited by the available evidence."
    assert limited.deterministic_evidence_label == "Deterministic evidence only"

    withheld = specialist_analysis_from_summary(
        _summary(*roles[:3], _role("risk_management_agent", analysis_status="withheld_by_review")),
        deterministic_evidence_displayed=True,
    )
    unavailable = specialist_analysis_from_summary(
        _summary(provider_mode="provider_unavailable"),
        deterministic_evidence_displayed=True,
    )
    assert withheld.state == unavailable.state == "unavailable"
    assert withheld.notice == unavailable.notice == "Specialist analysis unavailable."
    assert withheld.deterministic_evidence_label == unavailable.deterministic_evidence_label


def test_deterministic_template_never_becomes_specialist_available() -> None:
    projection = specialist_analysis_from_summary(
        _summary(
            _role("fundamentals_analyst"),
            _role("news_analyst"),
            _role("technical_analyst"),
            _role("risk_management_agent"),
            provider_mode="deterministic_template",
        ),
        deterministic_evidence_displayed=True,
    )
    assert projection.state == "unavailable"
    assert projection.notice == "Specialist analysis did not complete."
    assert projection.deterministic_evidence_label == "Deterministic evidence only"


def test_provider_unavailable_role_outcome_uses_unavailable_notice() -> None:
    unavailable_role = _role("technical_analyst", status="skipped", analysis_status="provider_unavailable")
    projection = specialist_analysis_from_summary(
        _summary(unavailable_role),
        deterministic_evidence_displayed=True,
    )
    assert projection.state == "unavailable"
    assert projection.notice == "Specialist analysis unavailable."
    assert projection.deterministic_evidence_label == "Deterministic evidence only"

    valid_roles = (
        _role("fundamentals_analyst"),
        _role("news_analyst"),
        _role("technical_analyst"),
        _role("risk_management_agent"),
    )
    limited = specialist_analysis_from_summary(
        _summary(*valid_roles[:3], unavailable_role),
        deterministic_evidence_displayed=True,
    )
    assert limited.state == "limited"
    assert limited.notice == "Some specialist analysis was not included."


def test_frozen_specialist_fields_round_trip_without_reconstruction() -> None:
    artifact = _saved_review_artifact()
    payload = artifact.model_dump(mode="json")
    payload.update(
        specialist_analysis_fields(
            SpecialistAnalysisProjection(
                state="limited",
                notice="Some specialist analysis was not included.",
                deterministic_evidence_label="Deterministic evidence only",
            )
        )
    )
    frozen = SavedReviewArtifactRead.model_validate(payload)
    reread = SavedReviewArtifactRead.model_validate(json.loads(frozen.model_dump_json()))
    assert reread.specialist_analysis_state == "limited"
    assert reread.specialist_analysis_notice == "Some specialist analysis was not included."
    assert reread.deterministic_evidence_label == "Deterministic evidence only"


def test_historical_missing_specialist_fields_fail_closed_at_reader_projection() -> None:
    artifact = _saved_review_artifact()
    projection = specialist_analysis_from_frozen_artifact(artifact)
    assert projection.state == "unavailable"
    assert projection.notice == "Specialist analysis did not complete."
    assert projection.deterministic_evidence_label == "Deterministic evidence only"


def test_persistence_recovery_unavailable_keeps_notice_null_and_label_closed() -> None:
    payload = _saved_review_artifact().model_dump(mode="json")
    payload.update(
        specialist_analysis_fields(
            SpecialistAnalysisProjection(
                state="unavailable",
                notice=None,
                deterministic_evidence_label="Deterministic evidence only",
            )
        )
    )
    artifact = SavedReviewArtifactRead.model_validate(payload)
    projection = specialist_analysis_from_frozen_artifact(artifact)
    assert projection.state == "unavailable"
    assert projection.notice is None
    assert projection.deterministic_evidence_label == "Deterministic evidence only"


def test_reports_api_projection_uses_the_same_historical_fail_closed_mapping() -> None:
    from app.api.routes.reports import _api_saved_review_artifact_projection

    projected = _api_saved_review_artifact_projection(_saved_review_artifact())
    assert projected.specialist_analysis_state == "unavailable"
    assert projected.specialist_analysis_notice == "Specialist analysis did not complete."
    assert projected.deterministic_evidence_label == "Deterministic evidence only"


def test_frozen_specialist_projection_does_not_reconstruct_generation(monkeypatch) -> None:
    import app.services.pre_trade_checks.specialist_analysis as specialist_module

    def fail_if_reconstructed(*args, **kwargs):
        raise AssertionError("frozen specialist readback attempted generation reconstruction")

    monkeypatch.setattr(specialist_module, "specialist_analysis_from_summary", fail_if_reconstructed)
    projection = specialist_module.specialist_analysis_from_frozen_artifact(_saved_review_artifact())
    assert projection.state == "unavailable"
    assert projection.notice == "Specialist analysis did not complete."


def test_malformed_specialist_carrier_is_static_and_input_free() -> None:
    payload = _saved_review_artifact().model_dump(mode="json")
    leaked = "provider diagnostic must not escape"
    payload["specialist_analysis_state"] = leaked
    with pytest.raises(ValidationError) as error:
        SavedReviewArtifactRead.model_validate(payload)
    assert leaked not in str(error.value)
    assert leaked not in repr(error.value.errors(include_input=True))
    assert leaked not in error.value.json(include_input=True)

    from app.api.routes.reports import _api_saved_review_artifact_projection

    api_payload = _api_saved_review_artifact_projection(_saved_review_artifact()).model_dump(mode="json")
    api_payload["specialist_analysis_notice"] = leaked
    with pytest.raises(ValidationError) as api_error:
        SavedReviewArtifactApiRead.model_validate(api_payload)
    assert leaked not in str(api_error.value)
    assert leaked not in repr(api_error.value.errors(include_input=True))
    assert leaked not in api_error.value.json(include_input=True)


def test_pending_is_only_projected_while_generation_lease_is_active() -> None:
    now = datetime(2026, 8, 15, 12, tzinfo=UTC)
    record = SimpleNamespace(
        id=None,
        user_id=uuid4(),
        run_reference="ptrun_0123456789abcdef0123456789abcdef",
        thread_reference="rptth_0123456789abcdef0123456789abcdef",
        report_reference="svrev_0123456789abcdef0123456789abcdef",
        report_thread_id=uuid4(),
        reader_phase="specialists_reviewing",
        state="specialists_running",
        save_state="not_saved",
        terminal_outcome=None,
        revision=1,
        updated_at=now,
        lease_expires_at=now + timedelta(seconds=30),
    )
    projection = specialist_analysis_for_active_run(record, None, now=now)
    assert projection.state == "pending"
    assert projection.notice is None


def test_preparation_failure_without_artifact_has_unavailable_reader_projection() -> None:
    now = datetime(2026, 8, 15, 12, tzinfo=UTC)
    record = SimpleNamespace(
        user_id=uuid4(),
        run_reference="ptrun_0123456789abcdef0123456789abcdef",
        thread_reference="rptth_0123456789abcdef0123456789abcdef",
        report_reference="svrev_0123456789abcdef0123456789abcdef",
        report_thread_id=uuid4(),
        reader_phase="terminal",
        state="terminal",
        save_state="not_saved",
        terminal_outcome="preparation_failed",
        revision=1,
        updated_at=now,
        lease_expires_at=None,
    )
    projection = specialist_analysis_for_active_run(record, None, now=now)
    assert projection.state == "unavailable"
    assert projection.notice == "Specialist analysis could not start."
    assert projection.deterministic_evidence_label is None


def test_report_thread_projection_preserves_pending_only_for_active_lease() -> None:
    now = datetime(2026, 8, 15, 12, tzinfo=UTC)
    record = SimpleNamespace(
        id=uuid4(),
        user_id=uuid4(),
        report_thread_id=uuid4(),
        state="specialists_running",
        lease_expires_at=now + timedelta(seconds=30),
        terminal_outcome=None,
    )
    thread = SimpleNamespace(id=record.report_thread_id, user_id=record.user_id)
    db = Mock()
    db.scalar.return_value = record
    projection = specialist_analysis_for_report_thread(
        db,
        thread,
        _saved_review_artifact(),
        now=now,
    )
    assert projection.state == "pending"
    assert projection.notice is None
    assert projection.deterministic_evidence_label == "Deterministic evidence only"


def test_expired_generation_lease_is_reconciled_to_unavailable() -> None:
    now = datetime(2026, 8, 15, 12, tzinfo=UTC)
    base_artifact = _saved_review_artifact().model_dump(mode="json")
    record = SimpleNamespace(
        id=uuid4(),
        user_id=uuid4(),
        report_thread_id=uuid4(),
        run_reference="ptrun_0123456789abcdef0123456789abcdef",
        thread_reference="rptth_0123456789abcdef0123456789abcdef",
        report_reference="svrev_0123456789abcdef0123456789abcdef",
        state="specialists_running",
        reader_phase="specialists_reviewing",
        save_state="not_saved",
        terminal_outcome=None,
        lease_expires_at=now - timedelta(seconds=1),
        lease_owner="worker",
        recovery_at=None,
        revision=1,
        updated_at=now,
    )
    thread = SimpleNamespace(
        id=uuid4(),
        user_id=record.user_id,
        created_at=now,
        updated_at=now,
        title="Synthetic specialist report",
        report_type="pre_trade_check",
        deleted_at=None,
        saved_artifact_json=base_artifact,
        status="running",
    )
    db = Mock()
    db.scalar.side_effect = [record, thread, thread]
    record = _reconcile_expired_specialist_run(db, record, now=now)
    artifact = SavedReviewArtifactRead.model_validate(thread.saved_artifact_json)
    projection = specialist_analysis_for_active_run(record, artifact, now=now)
    assert record.state == "terminal"
    assert record.terminal_outcome == "provider_unavailable"
    assert projection.state == "unavailable"
    assert projection.notice == "Specialist analysis unavailable."
    assert projection.deterministic_evidence_label == "Deterministic evidence only"
    assert thread.saved_artifact_json["specialist_analysis_state"] == "unavailable"
    assert thread.saved_artifact_json["specialist_analysis_notice"] == "Specialist analysis unavailable."
    assert thread.saved_artifact_json["deterministic_evidence_label"] == "Deterministic evidence only"
    db.commit.assert_called_once()


@pytest.mark.usefixtures("db_session")
@pytest.mark.parametrize("provider_attempt_started", (False, True))
def test_expired_generation_lease_reconciles_atomically_in_postgres(
    db_session,
    provider_attempt_started: bool,
) -> None:
    now = datetime(2026, 8, 15, 12, tzinfo=UTC)
    user = User(display_name="Reader timeout", email="reader-timeout@example.com")
    db_session.add(user)
    db_session.flush()
    thread = ReportThread(
        user_id=user.id,
        title="Reader timeout report",
        report_type="pre_trade_check",
        status="running",
        saved_artifact_json=_saved_review_artifact().model_dump(mode="json"),
    )
    db_session.add(thread)
    db_session.flush()
    agent_run = AgentRun(user_id=user.id, report_thread_id=thread.id, status="running")
    db_session.add(agent_run)
    db_session.flush()
    record = PreTradeCheckRun(
        user_id=user.id,
        report_thread_id=thread.id,
        agent_run_id=agent_run.id,
        run_reference="ptrun_0123456789abcdef0123456789abcdef",
        thread_reference="rptth_0123456789abcdef0123456789abcdef",
        report_reference="svrev_0123456789abcdef0123456789abcdef",
        idempotency_digest="a" * 64,
        active_command_digest="b" * 64,
        review_basis_digest="c" * 64,
        review_basis_version_bundle_json={},
        state="specialists_running",
        reader_phase="specialists_reviewing",
        save_state="not_saved",
        lease_owner="reader-timeout-worker",
        lease_expires_at=now - timedelta(seconds=1),
        provider_attempt_count=1 if provider_attempt_started else 0,
        provider_attempt_started=provider_attempt_started,
        revision=1,
    )
    db_session.add(record)
    db_session.commit()
    db_session.refresh(record)

    record = _reconcile_expired_specialist_run(db_session, record, now=now)
    artifact = SavedReviewArtifactRead.model_validate(thread.saved_artifact_json)
    projection = specialist_analysis_for_active_run(record, artifact, now=now)

    assert projection.state == "unavailable"
    assert projection.notice in {None, "Specialist analysis unavailable."}
    assert projection.deterministic_evidence_label == "Deterministic evidence only"
    db_session.refresh(record)
    db_session.refresh(thread)
    assert record.lease_owner is None
    assert thread.saved_artifact_json["specialist_analysis_state"] == "unavailable"
    if provider_attempt_started:
        assert record.state == "persistence_recovery_required"
        assert record.save_state == "not_saved"
        assert record.terminal_outcome is None
        assert thread.status == "running"
        with pytest.raises(coordinator.PreTradeCheckCoordinatorConflict):
            coordinator._begin_generation_attempt(
                db_session,
                record.user_id,
                record.run_reference,
                "reclaimed-worker",
                generation_lease_seconds=60,
                now=now,
            )
        db_session.refresh(record)
        assert record.provider_attempt_count == 1
    else:
        assert record.state == "terminal"
        assert record.terminal_outcome == "provider_unavailable"
        assert record.save_state == "saved"
