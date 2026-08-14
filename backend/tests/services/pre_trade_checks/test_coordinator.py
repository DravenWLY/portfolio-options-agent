from datetime import UTC, datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.pre_trade_check import PreTradeCheckRun
from app.models.report_thread import ReportThread
from app.models.user import User
from app.schemas.pre_trade_checks import PreTradeCheckCommand
from app.schemas.reports import SavedAgentTeamRoleSummaryRead, SavedAgentTeamSummaryRead
from app.services.agent_team.llm_clients.factory import LLMProviderResolution
from app.services.agent_team.tools import calculations
from app.services.pre_trade_checks import admission, construction, coordinator
from app.services.reports import agent_team_report


_DIGEST_KEY = b"test-only-key"
_FROZEN_AT = datetime(2026, 8, 14, 12, 0, tzinfo=UTC)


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


def _admit(db_session, suffix: str):
    user = User(display_name=f"Coordinator {suffix}", email=f"coordinator-{suffix}@example.com")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    result = admission.admit_pre_trade_check(
        db_session,
        user.id,
        _command(),
        f"coordinator-{suffix}-idempotency-key",
        digest_key=_DIGEST_KEY,
        now=_FROZEN_AT,
    )
    return user, result.record


def _freeze_for_coordinator(db_session, user, record):
    claimed = admission.claim_pre_trade_check_by_reference(
        db_session,
        user.id,
        record.run_reference,
        "construction-worker",
        now=_FROZEN_AT,
        lease_seconds=120,
        digest_key=_DIGEST_KEY,
    )
    assert claimed is not None
    result = construction.construct_pre_trade_check(
        db_session,
        user.id,
        record.run_reference,
        "construction-worker",
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
    )
    assert result.state == "evidence_frozen"
    return result


def _available_mock_resolution() -> LLMProviderResolution:
    return LLMProviderResolution(
        provider=object(),  # type: ignore[arg-type]
        status="ok",
        provider_name="mock",
        model="synthetic",
    )


def _summary(evidence_schema_version: str | None = None) -> SavedAgentTeamSummaryRead:
    return SavedAgentTeamSummaryRead(
        run_status="completed",
        provider_mode="tool_mediated_mock",
        report_generated_at=_FROZEN_AT,
        role_summaries=(
            SavedAgentTeamRoleSummaryRead(
                role_name="risk_management_agent",
                display_name="Risk Manager",
                role_status="completed",
                provider_status="ok",
                summary_markdown="Reviewed deterministic evidence only.",
                evidence_references=(),
                warning_codes=(),
            ),
        ),
        warning_codes=(),
        report_status="full_agent_report",
        final_synthesis_markdown="Validated synthesis.",
        final_synthesis_authored_by="portfolio_manager_agent",
        evidence_schema_version=evidence_schema_version,
    )


def test_generation_lease_is_explicit_and_bounded() -> None:
    assert coordinator._validated_generation_lease_seconds(60) == 60
    assert coordinator._validated_generation_lease_seconds(coordinator.GENERATION_LEASE_MAXIMUM_SECONDS) == (
        coordinator.GENERATION_LEASE_MAXIMUM_SECONDS
    )
    for value in (0, -1, coordinator.GENERATION_LEASE_MAXIMUM_SECONDS + 1, True):
        with pytest.raises(ValueError, match="generation lease arguments are invalid"):
            coordinator._validated_generation_lease_seconds(value)


def test_persistence_free_frozen_artifact_generation_does_not_mutate_artifact() -> None:
    prepared = construction._prepare(
        None,
        uuid4(),
        _command(),
        report_reference="svrev_0123456789abcdef0123456789abcdef",
        thread_title="Synthetic coordinator report",
        report_type="pre_trade_check",
        generated_at=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
    )
    before = prepared.artifact.model_dump(mode="json")

    summary = agent_team_report.build_agent_team_summary_for_frozen_artifact(
        prepared.artifact,
        mode="provider_unavailable",
        report_generated_at=_FROZEN_AT,
    )

    assert summary.provider_mode == "provider_unavailable"
    assert prepared.artifact.model_dump(mode="json") == before


def test_summary_classification_is_closed_and_prose_independent() -> None:
    completed = coordinator._classify_summary(_summary("p36-upc-evidence-v1"))
    assert completed.terminal_outcome == "completed"
    assert completed.content_withheld is False

    withheld = _summary("p36-upc-evidence-v1").model_copy(
        update={
            "report_status": "validation_failed",
            "role_summaries": (),
            "final_synthesis_markdown": None,
            "final_synthesis_authored_by": None,
        }
    )
    classified = coordinator._classify_summary(withheld)
    assert classified.terminal_outcome == "content_withheld"
    assert classified.content_withheld is True

    partial = _summary("p36-upc-evidence-v1").model_copy(
        update={
            "run_status": "partially_completed",
            "final_synthesis_markdown": None,
            "final_synthesis_authored_by": None,
        }
    )
    assert coordinator._classify_summary(partial).terminal_outcome == "partial"

    role_withheld = _summary("p36-upc-evidence-v1").role_summaries[0].model_copy(
        update={"analysis_status": "withheld_by_review"}
    )
    partial_withheld = _summary("p36-upc-evidence-v1").model_copy(
        update={"role_summaries": (role_withheld,)}
    )
    classified_partial_withheld = coordinator._classify_summary(partial_withheld)
    assert classified_partial_withheld.terminal_outcome == "partial"
    assert classified_partial_withheld.content_withheld is True

    synthesis_failed = _summary("p36-upc-evidence-v1").model_copy(
        update={
            "run_status": "failed",
            "final_synthesis_markdown": None,
            "final_synthesis_authored_by": None,
        }
    )
    assert coordinator._classify_summary(synthesis_failed).terminal_outcome == "partial"


@pytest.mark.usefixtures("db_session")
def test_exact_preparation_claim_is_user_and_run_scoped_and_has_one_winner(db_session) -> None:
    user_a, record_a = _admit(db_session, "a")
    user_b, record_b = _admit(db_session, "b")

    claimed = admission.claim_pre_trade_check_by_reference(
        db_session,
        user_a.id,
        record_a.run_reference,
        "worker-a",
        now=_FROZEN_AT,
        lease_seconds=120,
        digest_key=_DIGEST_KEY,
    )
    assert claimed is not None
    assert claimed.run_reference == record_a.run_reference

    second_winner = admission.claim_pre_trade_check_by_reference(
        db_session,
        user_a.id,
        record_a.run_reference,
        "worker-b",
        now=_FROZEN_AT,
        lease_seconds=120,
        digest_key=_DIGEST_KEY,
    )
    assert second_winner is None
    untouched = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record_b.id))
    assert untouched is not None
    assert untouched.lease_owner is None
    assert untouched.state == "preparing_review"


@pytest.mark.usefixtures("db_session")
def test_separate_sessions_have_one_exact_preparation_claim_winner(db_session) -> None:
    user, record = _admit(db_session, "concurrent-claim")
    user_id = user.id
    run_reference = record.run_reference
    barrier = Barrier(2)

    def claim(worker_id: str) -> bool:
        session = SessionLocal()
        try:
            barrier.wait()
            return (
                admission.claim_pre_trade_check_by_reference(
                    session,
                    user_id,
                    run_reference,
                    worker_id,
                    now=_FROZEN_AT,
                    lease_seconds=120,
                    digest_key=_DIGEST_KEY,
                )
                is not None
            )
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = tuple(pool.map(claim, ("claim-a", "claim-b")))
    assert sorted(results) == [False, True]


@pytest.mark.usefixtures("db_session")
def test_separate_sessions_dispatch_one_generation_attempt(monkeypatch, db_session) -> None:
    user, record = _admit(db_session, "concurrent-dispatch")
    _freeze_for_coordinator(db_session, user, record)
    user_id = user.id
    run_reference = record.run_reference
    barrier = Barrier(2)
    counter_lock = Lock()
    generated = {"count": 0}

    def fake_build(artifact, **kwargs):
        with counter_lock:
            generated["count"] += 1
        return _summary("p36-upc-evidence-v1")

    monkeypatch.setattr(agent_team_report, "build_agent_team_summary_for_frozen_artifact", fake_build)
    monkeypatch.setattr(agent_team_report, "resolve_p36_live_lane_flags", lambda: (False, False, False))

    def dispatch(worker_id: str) -> str:
        session = SessionLocal()
        try:
            barrier.wait()
            try:
                result = coordinator.run_admitted_pre_trade_check_once(
                    session,
                    user_id=user_id,
                    run_reference=run_reference,
                    worker_id=worker_id,
                    generation_lease_seconds=60,
                    now=_FROZEN_AT,
                    digest_key=_DIGEST_KEY,
                    provider_resolution=_available_mock_resolution(),
                )
                return result.reader_phase
            except coordinator.PreTradeCheckCoordinatorConflict:
                return "conflict"
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = tuple(pool.map(dispatch, ("dispatch-a", "dispatch-b")))
    assert generated["count"] == 1
    assert all(outcome in {"terminal", "conflict"} for outcome in outcomes)
    assert outcomes.count("terminal") >= 1


@pytest.mark.usefixtures("db_session")
def test_one_click_dispatches_once_and_terminal_readback_does_no_work(monkeypatch, db_session) -> None:
    user, record = _admit(db_session, "one")
    generated = {"count": 0}

    def fake_build(artifact, **kwargs):
        generated["count"] += 1
        assert artifact.deterministic_summary is not None
        assert artifact.deterministic_summary.current_quote is None
        return _summary("p36-upc-evidence-v1")

    monkeypatch.setattr(agent_team_report, "build_agent_team_summary_for_frozen_artifact", fake_build)
    monkeypatch.setattr(agent_team_report, "resolve_p36_live_lane_flags", lambda: (False, False, False))

    first = coordinator.run_admitted_pre_trade_check_once(
        db_session,
        user_id=user.id,
        run_reference=record.run_reference,
        worker_id="coordinator-worker",
        generation_lease_seconds=60,
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        provider_resolution=_available_mock_resolution(),
    )
    assert first.reader_phase == "terminal"
    assert generated["count"] == 1

    def fail_on_readback(*args, **kwargs):
        raise AssertionError("terminal readback attempted generation work")

    monkeypatch.setattr(construction, "construct_pre_trade_check", fail_on_readback)
    monkeypatch.setattr(agent_team_report, "build_agent_team_summary_for_frozen_artifact", fail_on_readback)
    monkeypatch.setattr(agent_team_report, "resolve_agent_team_report_provider_resolution", fail_on_readback)
    monkeypatch.setattr(agent_team_report, "resolve_p36_live_lane_flags", fail_on_readback)
    monkeypatch.setattr(agent_team_report, "build_public_evidence_projection", fail_on_readback)
    monkeypatch.setattr(calculations, "execute_calculation_tool", fail_on_readback)
    second = coordinator.run_admitted_pre_trade_check_once(
        db_session,
        user_id=user.id,
        run_reference=record.run_reference,
        worker_id="different-worker",
        generation_lease_seconds=60,
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        provider_resolution=_available_mock_resolution(),
        quote_resolver=fail_on_readback,
    )
    assert second.run_reference == first.run_reference
    assert second.reader_phase == "terminal"
    assert generated["count"] == 1

    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    assert stored.state == "terminal"
    assert stored.save_state == "saved"
    assert stored.provider_attempt_started is True
    assert stored.provider_attempt_count == 1


@pytest.mark.usefixtures("db_session")
def test_evidence_mutation_between_build_and_finalize_enters_recovery(monkeypatch, db_session) -> None:
    user, record = _admit(db_session, "mutation")

    def fake_build(artifact, **kwargs):
        assert artifact.deterministic_summary is not None
        thread = db_session.scalar(select(ReportThread).where(ReportThread.id == record.report_thread_id))
        assert thread is not None
        mutated_summary = artifact.deterministic_summary.model_copy(
            update={"market_quote_freshness_label": "synthetic mutation"}
        )
        payload = dict(thread.saved_artifact_json)
        payload["deterministic_summary"] = mutated_summary.model_dump(mode="json")
        thread.saved_artifact_json = payload
        db_session.add(thread)
        db_session.commit()
        return _summary("p36-upc-evidence-v1")

    monkeypatch.setattr(agent_team_report, "build_agent_team_summary_for_frozen_artifact", fake_build)
    monkeypatch.setattr(agent_team_report, "resolve_p36_live_lane_flags", lambda: (False, False, False))

    result = coordinator.run_admitted_pre_trade_check_once(
        db_session,
        user_id=user.id,
        run_reference=record.run_reference,
        worker_id="coordinator-worker",
        generation_lease_seconds=60,
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        provider_resolution=_available_mock_resolution(),
    )
    assert result.reader_phase == "finalizing_report"
    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    assert stored.state == "persistence_recovery_required"
    assert stored.save_state == "not_saved"
    assert stored.terminal_outcome is None
    assert stored.provider_attempt_started is True
    assert stored.provider_attempt_count == 1


@pytest.mark.usefixtures("db_session")
def test_existing_artifact_mutation_fails_before_provider_attempt(monkeypatch, db_session) -> None:
    user, record = _admit(db_session, "existing-mutation")
    frozen = _freeze_for_coordinator(db_session, user, record)
    assert frozen.artifact is not None
    thread = db_session.scalar(select(ReportThread).where(ReportThread.id == record.report_thread_id))
    assert thread is not None
    assert thread.saved_artifact_json is not None
    mutated = frozen.artifact.deterministic_summary.model_copy(
        update={"market_quote_freshness_label": "pre-dispatch mutation"}
    )
    payload = dict(thread.saved_artifact_json)
    payload["deterministic_summary"] = mutated.model_dump(mode="json")
    thread.saved_artifact_json = payload
    db_session.add(thread)
    db_session.commit()

    generated = {"count": 0}

    def fail_build(*args, **kwargs):
        generated["count"] += 1
        raise AssertionError("provider generation was reached")

    monkeypatch.setattr(agent_team_report, "build_agent_team_summary_for_frozen_artifact", fail_build)
    result = coordinator.run_admitted_pre_trade_check_once(
        db_session,
        user_id=user.id,
        run_reference=record.run_reference,
        worker_id="coordinator-worker",
        generation_lease_seconds=60,
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        provider_resolution=_available_mock_resolution(),
    )
    assert result.reader_phase == "terminal"
    assert generated["count"] == 0
    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    assert stored.state == "terminal"
    assert stored.terminal_outcome == "preparation_failed"
    assert stored.save_state == "not_saved"
    assert stored.provider_attempt_started is False
    assert stored.provider_attempt_count == 0


@pytest.mark.usefixtures("db_session")
def test_stored_evidence_version_mismatch_fails_before_provider_attempt(monkeypatch, db_session) -> None:
    user, record = _admit(db_session, "version-mismatch")
    _freeze_for_coordinator(db_session, user, record)
    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    stored.review_basis_version_bundle_json = {
        **stored.review_basis_version_bundle_json,
        "evidence_snapshot_version": "a" * 64,
    }
    db_session.commit()

    generated = {"count": 0}

    def fail_build(*args, **kwargs):
        generated["count"] += 1
        raise AssertionError("provider generation was reached")

    monkeypatch.setattr(agent_team_report, "build_agent_team_summary_for_frozen_artifact", fail_build)
    result = coordinator.run_admitted_pre_trade_check_once(
        db_session,
        user_id=user.id,
        run_reference=record.run_reference,
        worker_id="coordinator-worker",
        generation_lease_seconds=60,
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        provider_resolution=_available_mock_resolution(),
    )
    assert result.reader_phase == "terminal"
    assert generated["count"] == 0
    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    assert stored.terminal_outcome == "preparation_failed"
    assert stored.provider_attempt_started is False
    assert stored.provider_attempt_count == 0


@pytest.mark.usefixtures("db_session")
def test_malformed_frozen_artifact_is_terminalized_without_report_claim(monkeypatch, db_session) -> None:
    user, record = _admit(db_session, "malformed-artifact")
    _freeze_for_coordinator(db_session, user, record)
    thread = db_session.scalar(select(ReportThread).where(ReportThread.id == record.report_thread_id))
    assert thread is not None
    thread.saved_artifact_json = {"malformed": True}
    db_session.add(thread)
    db_session.commit()

    monkeypatch.setattr(
        agent_team_report,
        "build_agent_team_summary_for_frozen_artifact",
        lambda *args, **kwargs: pytest.fail("provider generation was reached"),
    )
    result = coordinator.run_admitted_pre_trade_check_once(
        db_session,
        user_id=user.id,
        run_reference=record.run_reference,
        worker_id="coordinator-worker",
        generation_lease_seconds=60,
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        provider_resolution=_available_mock_resolution(),
    )
    assert result.reader_phase == "terminal"
    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    assert stored.terminal_outcome == "preparation_failed"
    assert stored.save_state == "not_saved"
    assert stored.provider_attempt_started is False
    assert stored.provider_attempt_count == 0
    refreshed_thread = db_session.scalar(select(ReportThread).where(ReportThread.id == record.report_thread_id))
    assert refreshed_thread is not None
    assert refreshed_thread.saved_artifact_json is None


@pytest.mark.usefixtures("db_session")
def test_unified_preflight_refusal_is_terminalized_without_provider_spend(monkeypatch, db_session) -> None:
    user, record = _admit(db_session, "preflight-refusal")
    _freeze_for_coordinator(db_session, user, record)
    refusal = agent_team_report.AgentTeamGenerationNotReadyDetailRead(
        readiness="not_ready",
        reason_codes=("evidence_privacy_validation_failed",),
    )
    monkeypatch.setattr(
        agent_team_report,
        "evaluate_unified_pre_trade_generation_preflight_for_thread",
        lambda *args, **kwargs: agent_team_report.ToolMediatedGenerationGateDecision(
            allowed=False,
            refusal=refusal,
        ),
    )
    monkeypatch.setattr(
        agent_team_report,
        "build_agent_team_summary_for_frozen_artifact",
        lambda *args, **kwargs: pytest.fail("provider generation was reached"),
    )
    result = coordinator.run_admitted_pre_trade_check_once(
        db_session,
        user_id=user.id,
        run_reference=record.run_reference,
        worker_id="coordinator-worker",
        generation_lease_seconds=60,
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        provider_resolution=_available_mock_resolution(),
    )
    assert result.reader_phase == "terminal"
    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    assert stored.terminal_outcome == "preparation_failed"
    assert stored.provider_attempt_started is False
    assert stored.provider_attempt_count == 0


@pytest.mark.usefixtures("db_session")
def test_finalization_commit_failure_rolls_back_report_and_run_together(monkeypatch, db_session) -> None:
    user, record = _admit(db_session, "finalize-rollback")
    original_commit = db_session.commit
    fail_once = {"pending": True}

    def commit_once() -> None:
        if fail_once["pending"]:
            fail_once["pending"] = False
            raise RuntimeError("synthetic finalization commit failure")
        original_commit()

    def fake_build(artifact, **kwargs):
        db_session.commit = commit_once
        return _summary("p36-upc-evidence-v1")

    monkeypatch.setattr(agent_team_report, "build_agent_team_summary_for_frozen_artifact", fake_build)
    monkeypatch.setattr(agent_team_report, "resolve_p36_live_lane_flags", lambda: (False, False, False))

    result = coordinator.run_admitted_pre_trade_check_once(
        db_session,
        user_id=user.id,
        run_reference=record.run_reference,
        worker_id="coordinator-worker",
        generation_lease_seconds=60,
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        provider_resolution=_available_mock_resolution(),
    )
    assert result.reader_phase == "finalizing_report"
    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    assert stored.state == "persistence_recovery_required"
    assert stored.save_state == "not_saved"
    assert stored.terminal_outcome is None
    assert stored.provider_attempt_started is True
    assert stored.provider_attempt_count == 1
    thread = db_session.scalar(select(ReportThread).where(ReportThread.id == record.report_thread_id))
    assert thread is not None
    assert thread.status == "preparing_review"
    assert thread.saved_artifact_json is not None
    assert thread.saved_artifact_json.get("agent_summary") is None


@pytest.mark.usefixtures("db_session")
def test_wrong_user_exact_reference_is_static_and_does_not_echo_identifiers(db_session) -> None:
    owner, record = _admit(db_session, "owned")
    other, _ = _admit(db_session, "other")
    assert (
        admission.claim_pre_trade_check_by_reference(
            db_session,
            other.id,
            record.run_reference,
            "wrong-worker",
            now=_FROZEN_AT,
            digest_key=_DIGEST_KEY,
        )
        is None
    )
    with pytest.raises(admission.PreTradeCheckNotFound) as coordinator_error:
        coordinator.run_admitted_pre_trade_check_once(
            db_session,
            user_id=other.id,
            run_reference=record.run_reference,
            worker_id="wrong-worker",
            generation_lease_seconds=60,
            now=_FROZEN_AT,
            digest_key=_DIGEST_KEY,
            provider_resolution=_available_mock_resolution(),
        )
    assert str(record.run_reference) not in str(coordinator_error.value)
    assert str(owner.id) not in str(coordinator_error.value)
    assert str(other.id) not in str(coordinator_error.value)


@pytest.mark.parametrize(
    ("summary_update", "expected_outcome", "expected_marker"),
    (
        (
            {
                "run_status": "partially_completed",
                "final_synthesis_markdown": None,
                "final_synthesis_authored_by": None,
            },
            "partial",
            False,
        ),
        (
            {
                "run_status": "failed",
                "report_status": "validation_failed",
                "role_summaries": (),
                "final_synthesis_markdown": None,
                "final_synthesis_authored_by": None,
            },
            "content_withheld",
            True,
        ),
        (
            {
                "run_status": "failed",
                "final_synthesis_markdown": None,
                "final_synthesis_authored_by": None,
            },
            "partial",
            False,
        ),
        (
            {
                "provider_mode": "provider_unavailable",
                "run_status": "failed",
                "report_status": "agent_unavailable",
                "role_summaries": (),
                "final_synthesis_markdown": None,
                "final_synthesis_authored_by": None,
            },
            "provider_unavailable",
            False,
        ),
    ),
)
@pytest.mark.usefixtures("db_session")
def test_terminal_outcomes_are_persisted_from_validated_summary(
    monkeypatch,
    db_session,
    summary_update,
    expected_outcome,
    expected_marker,
) -> None:
    suffix = expected_outcome.replace("_", "-")
    user, record = _admit(db_session, suffix)
    summary = _summary("p36-upc-evidence-v1").model_copy(update=summary_update)
    monkeypatch.setattr(agent_team_report, "build_agent_team_summary_for_frozen_artifact", lambda *args, **kwargs: summary)
    monkeypatch.setattr(agent_team_report, "resolve_p36_live_lane_flags", lambda: (False, False, False))

    result = coordinator.run_admitted_pre_trade_check_once(
        db_session,
        user_id=user.id,
        run_reference=record.run_reference,
        worker_id="coordinator-worker",
        generation_lease_seconds=60,
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        provider_resolution=_available_mock_resolution(),
    )
    assert result.reader_phase == "terminal"
    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    assert stored.terminal_outcome == expected_outcome
    assert stored.save_state == "saved"
    assert (stored.suppression_marker is not None) is expected_marker


@pytest.mark.usefixtures("db_session")
def test_invalid_lane_configuration_is_pre_dispatch_and_does_not_recover(monkeypatch, db_session) -> None:
    user, record = _admit(db_session, "bad-config")
    generated = {"count": 0}

    def fail_build(*args, **kwargs):
        generated["count"] += 1
        raise AssertionError("provider generation was reached")

    def fail_flags(*args, **kwargs):
        raise ValueError("invalid synthetic lane configuration")

    monkeypatch.setattr(agent_team_report, "build_agent_team_summary_for_frozen_artifact", fail_build)
    monkeypatch.setattr(agent_team_report, "resolve_p36_live_lane_flags", fail_flags)

    with pytest.raises(coordinator.PreTradeCheckCoordinatorError, match="generation configuration is unavailable"):
        coordinator.run_admitted_pre_trade_check_once(
            db_session,
            user_id=user.id,
            run_reference=record.run_reference,
            worker_id="coordinator-worker",
            generation_lease_seconds=60,
            now=_FROZEN_AT,
            digest_key=_DIGEST_KEY,
            provider_resolution=_available_mock_resolution(),
        )

    assert generated["count"] == 0
    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    assert stored.state == "evidence_frozen"
    assert stored.reader_phase == "preparing_review"
    assert stored.provider_attempt_started is False
    assert stored.provider_attempt_count == 0
    assert stored.terminal_outcome is None


@pytest.mark.usefixtures("db_session")
def test_lease_loss_before_dispatch_makes_zero_provider_calls(monkeypatch, db_session) -> None:
    user, record = _admit(db_session, "pre-dispatch-expiry")
    generated = {"count": 0}

    def expire_before_attempt(*args, **kwargs):
        current = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
        assert current is not None
        current.lease_expires_at = _FROZEN_AT - timedelta(seconds=1)
        db_session.commit()
        return False, False, False

    def fail_build(*args, **kwargs):
        generated["count"] += 1
        raise AssertionError("provider generation was reached")

    monkeypatch.setattr(agent_team_report, "resolve_p36_live_lane_flags", expire_before_attempt)
    monkeypatch.setattr(agent_team_report, "build_agent_team_summary_for_frozen_artifact", fail_build)

    with pytest.raises(coordinator.PreTradeCheckCoordinatorConflict):
        coordinator.run_admitted_pre_trade_check_once(
            db_session,
            user_id=user.id,
            run_reference=record.run_reference,
            worker_id="coordinator-worker",
            generation_lease_seconds=60,
            now=_FROZEN_AT,
            digest_key=_DIGEST_KEY,
            provider_resolution=_available_mock_resolution(),
        )

    assert generated["count"] == 0
    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    assert stored.provider_attempt_started is False
    assert stored.provider_attempt_count == 0
    assert stored.state == "specialists_running"


@pytest.mark.usefixtures("db_session")
def test_lease_loss_after_dispatch_enters_recovery_without_replay(monkeypatch, db_session) -> None:
    user, record = _admit(db_session, "post-dispatch-expiry")
    generated = {"count": 0}

    def expire_after_attempt(artifact, **kwargs):
        generated["count"] += 1
        current = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
        assert current is not None
        current.lease_expires_at = _FROZEN_AT - timedelta(seconds=1)
        db_session.commit()
        return _summary("p36-upc-evidence-v1")

    monkeypatch.setattr(agent_team_report, "build_agent_team_summary_for_frozen_artifact", expire_after_attempt)
    monkeypatch.setattr(agent_team_report, "resolve_p36_live_lane_flags", lambda: (False, False, False))

    result = coordinator.run_admitted_pre_trade_check_once(
        db_session,
        user_id=user.id,
        run_reference=record.run_reference,
        worker_id="coordinator-worker",
        generation_lease_seconds=60,
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        provider_resolution=_available_mock_resolution(),
    )
    assert result.reader_phase == "finalizing_report"
    assert generated["count"] == 1
    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    assert stored.state == "persistence_recovery_required"
    assert stored.save_state == "not_saved"
    assert stored.provider_attempt_started is True
    assert stored.provider_attempt_count == 1


@pytest.mark.usefixtures("db_session")
def test_provider_unavailable_finalizes_without_consuming_provider_attempt(db_session) -> None:
    user, record = _admit(db_session, "unavailable")
    result = coordinator.run_admitted_pre_trade_check_once(
        db_session,
        user_id=user.id,
        run_reference=record.run_reference,
        worker_id="coordinator-worker",
        generation_lease_seconds=60,
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        provider_resolution=LLMProviderResolution(
            provider=None,
            status="provider_unavailable",
            provider_name="synthetic",
            model="synthetic",
        ),
    )
    assert result.reader_phase == "terminal"
    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    assert stored.terminal_outcome == "provider_unavailable"
    assert stored.save_state == "saved"
    assert stored.provider_attempt_started is False
    assert stored.provider_attempt_count == 0


@pytest.mark.usefixtures("db_session")
def test_expired_consumed_attempt_enters_recovery_without_replay(db_session) -> None:
    user, record = _admit(db_session, "recovery")
    record.state = "specialists_running"
    record.reader_phase = "specialists_reviewing"
    record.provider_attempt_started = True
    record.provider_attempt_count = 1
    record.lease_owner = "old-worker"
    record.lease_expires_at = _FROZEN_AT - timedelta(seconds=1)
    db_session.commit()

    result = coordinator.run_admitted_pre_trade_check_once(
        db_session,
        user_id=user.id,
        run_reference=record.run_reference,
        worker_id="new-worker",
        generation_lease_seconds=60,
        now=_FROZEN_AT,
        digest_key=_DIGEST_KEY,
        provider_resolution=_available_mock_resolution(),
    )
    assert result.reader_phase == "finalizing_report"
    stored = db_session.scalar(select(PreTradeCheckRun).where(PreTradeCheckRun.id == record.id))
    assert stored is not None
    assert stored.state == "persistence_recovery_required"
    assert stored.save_state == "not_saved"
    assert stored.provider_attempt_started is True
    assert stored.provider_attempt_count == 1
