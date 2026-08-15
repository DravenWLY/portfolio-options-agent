from datetime import datetime, timedelta, timezone
from threading import Barrier, Thread

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.pre_trade_check import PreTradeCheckRun, PreTradeCheckWorkItem
from app.models.report_thread import ReportThread
from app.schemas.reports import SavedReviewArtifactRead
from app.models.user import User
from app.schemas.pre_trade_checks import PreTradeCheckCommand
from app.services.pre_trade_checks.admission import (
    CONTENT_WITHHOLD_SUPPRESSION_COOLDOWN_SECONDS,
    REPORT_LIBRARY_TERMINAL_OUTCOMES,
    PreTradeCheckConflict,
    PreTradeCheckNotFound,
    admit_pre_trade_check,
    claim_next_pre_trade_check,
    clear_content_withhold_suppression,
    mark_terminal_outcome,
    response_for_admission,
    freeze_pre_trade_check_command,
    read_pre_trade_check_command,
    PreTradeCheckPersistenceError,
    _suppressed_for_equivalent_command_without_new_evidence,
    update_review_basis_version_bundle,
)
from app.services.reports import crud as report_service
from app.services.reports.crud import list_report_threads
from app.schemas.pre_trade_checks import PreTradeCheckVersionBundle


def _command(*, quantity: str = "2") -> dict[str, object]:
    return {
        "supported_flow": "stock_buy",
        "symbol": "XYZ",
        "quantity": quantity,
        "price_assumption": "10",
        "portfolio_context_selection": {"mode": "latest_available"},
        "review_account_selection": {"mode": "unselected"},
    }


def _user(db_session: Session, suffix: str) -> User:
    user = User(display_name=f"Synthetic {suffix}", email=f"synthetic-{suffix}@example.com")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def _admit(db: Session, user: User, key: str, *, quantity: str = "2"):
    result = admit_pre_trade_check(
        db,
        user.id,
        PreTradeCheckCommand.model_validate(_command(quantity=quantity)),
        key,
        digest_key=b"test-only-key",
    )
    return result, response_for_admission(result)


def _valid_saved_artifact_payload() -> dict[str, object]:
    timestamp = datetime(2026, 8, 5, 12, tzinfo=timezone.utc).isoformat()
    return {
        "artifact_reference": "svrev_uptcfinalized000000000000000000",
        "source_kind": "trade_review_workspace",
        "source_reference": "workspace_uptcfinalized1",
        "scope_metadata": {
            "review_account": None,
            "portfolio_context_scope": {
                "scope_reference": "scope_uptcfinalized1",
                "scope_mode": "all_connected_accounts",
                "display_label": "All reviewed accounts",
                "selection_mode": "latest_available",
                "context_reference": None,
                "included_account_labels": (),
                "excluded_account_labels": (),
                "account_level_feasibility_evaluated": False,
                "account_level_feasibility_label": "Account-level feasibility was not evaluated.",
                "caveat_codes": (),
            },
            "scope_summary_label": "All reviewed accounts",
            "account_level_feasibility_evaluated": False,
            "scope_caveat_codes": (),
        },
        "deterministic_summary": {
            "supported_flow": "stock_buy",
            "review_flow_label": "Stock buy",
            "symbol_or_underlying": "XYZ",
            "review_actionability_status": "analysis_only",
            "actionability_label": "Analysis-only review",
            "highest_severity": None,
            "report_status": "generated",
            "broker_snapshot_freshness_label": None,
            "market_quote_freshness_label": None,
            "caveat_codes": (),
        },
        "agent_summary": None,
        "public_evidence": None,
        "generated_at": timestamp,
        "saved_at": timestamp,
        "review_pipeline_label": "Portfolio Copilot review pipeline",
        "limitations": ("Synthetic finalized artifact.",),
        "caveat_codes": (),
    }


def _seed_saved_uptc_report(
    db_session: Session,
    user: User,
    key: str,
    terminal_outcome: str,
) -> ReportThread:
    result, _ = _admit(db_session, user, key)
    report_thread = db_session.get(ReportThread, result.record.report_thread_id)
    record = db_session.get(PreTradeCheckRun, result.record.id)
    assert report_thread is not None
    assert record is not None
    report_thread.saved_artifact_json = _valid_saved_artifact_payload()
    record.state = "terminal"
    record.reader_phase = "terminal"
    record.terminal_outcome = terminal_outcome
    record.save_state = "saved"
    db_session.commit()
    return report_thread


def test_same_key_same_command_is_one_shell_and_rotated_key_reuses_active(db_session: Session) -> None:
    user = _user(db_session, "same-key")
    first, first_read = _admit(db_session, user, "same-key-123456")
    second, second_read = _admit(db_session, user, "same-key-123456")
    rotated, rotated_read = _admit(db_session, user, "rotated-key-123456")
    assert first.reused_existing_run is False
    assert second.reused_existing_run is rotated.reused_existing_run is True
    assert second_read.run_reference == rotated_read.run_reference == first_read.run_reference
    assert db_session.scalar(select(func.count()).select_from(PreTradeCheckRun)) == 1
    assert db_session.scalar(select(func.count()).select_from(PreTradeCheckWorkItem)) == 1


def test_same_key_different_command_is_static_conflict(db_session: Session) -> None:
    user = _user(db_session, "conflict")
    _admit(db_session, user, "same-key-123456")
    try:
        _admit(db_session, user, "same-key-123456", quantity="3")
    except PreTradeCheckConflict as exc:
        body = str(exc).lower()
    else:
        raise AssertionError("same-key/different-command admission did not conflict")
    for forbidden in (
        "same-key",
        "suppression",
        "withheld",
        "gate",
        "quota",
        "model",
        "cooldown",
        "version",
        "digest",
        "diagnostic",
        "provider",
    ):
        assert forbidden not in body


def test_terminal_content_withhold_suppresses_key_rotation_without_provider_path(db_session: Session) -> None:
    user = _user(db_session, "suppressed")
    first, first_read = _admit(db_session, user, "first-key-123456")
    run_reference = first_read.run_reference
    mark_terminal_outcome(db_session, run_reference, "content_withheld")
    second, second_read = _admit(db_session, user, "second-key-123456")
    assert second.reused_existing_run is True
    assert second_read.run_reference == run_reference
    body = second_read.model_dump_json().lower()
    for forbidden in (
        "suppression",
        "withheld",
        "gate",
        "quota",
        "model",
        "cooldown",
        "version",
        "digest",
        "diagnostic",
        "provider",
    ):
        assert forbidden not in body
    assert db_session.scalar(select(func.count()).select_from(PreTradeCheckRun)) == 1


def test_suppression_digest_persists_and_historical_null_rows_use_active_digest_fallback(
    db_session: Session,
) -> None:
    user = _user(db_session, "suppression-digest")
    first, first_read = _admit(db_session, user, "suppression-first-123456")
    assert first.record.suppression_command_digest == first.record.active_command_digest
    assert first.record.suppression_command_digest not in first_read.model_dump_json()

    mark_terminal_outcome(db_session, first_read.run_reference, "content_withheld")
    stored = db_session.get(PreTradeCheckRun, first.record.id)
    assert stored is not None
    stored.suppression_command_digest = None
    db_session.commit()

    rotated, rotated_read = _admit(db_session, user, "suppression-second-123456")
    assert rotated.reused_existing_run is True
    assert rotated_read.run_reference == first_read.run_reference


def test_suppression_lookup_is_user_scoped_even_for_an_equal_digest(db_session: Session) -> None:
    owner = _user(db_session, "suppression-owner")
    other = _user(db_session, "suppression-other")
    first, first_read = _admit(db_session, owner, "owner-suppression-123456")
    mark_terminal_outcome(db_session, first_read.run_reference, "content_withheld")
    stored = db_session.get(PreTradeCheckRun, first.record.id)
    assert stored is not None
    assert _suppressed_for_equivalent_command_without_new_evidence(
        db_session,
        other.id,
        stored.suppression_command_digest or stored.active_command_digest,
        PreTradeCheckVersionBundle(
            evidence_snapshot_version=None,
            prompt_version="p36-role-analysis-v2",
            gate_version="v3-frozen",
            contract_version="p36-upc-evidence-v1",
        ),
        datetime(2026, 8, 5, tzinfo=timezone.utc),
    ) is None


def test_partial_content_withhold_is_suppressed_but_excluded_terminals_are_not(db_session: Session) -> None:
    outcomes = (
        "partial",
        "preparation_failed",
        "provider_unavailable",
        "completed",
        "persistence_recovery_required",
    )
    for outcome_index, outcome in enumerate(outcomes):
        user = _user(db_session, outcome.replace("_", "-"))
        first, first_read = _admit(db_session, user, f"first-{outcome}-123456")
        mark_terminal_outcome(
            db_session,
            first_read.run_reference,
            outcome,
            content_withheld=outcome == "partial",
        )
        second, second_read = _admit(db_session, user, f"second-{outcome}-123456")
        if outcome == "partial":
            assert second.reused_existing_run is True
            assert second_read.run_reference == first_read.run_reference
        else:
            assert second.reused_existing_run is False
            assert second_read.run_reference != first_read.run_reference
        expected_work_items = sum(item != "partial" for item in outcomes[: outcome_index + 1])
        assert db_session.scalar(select(func.count()).select_from(PreTradeCheckWorkItem)) == expected_work_items


def test_generic_terminal_marking_never_claims_artifact_saved(db_session: Session) -> None:
    outcomes = (
        ("completed", False),
        ("partial", True),
        ("content_withheld", False),
        ("provider_unavailable", False),
        ("preparation_failed", False),
    )
    for index, (outcome, content_withheld) in enumerate(outcomes):
        user = _user(db_session, f"save-state-{index}")
        _, projection = _admit(db_session, user, f"save-state-{index}-123456")
        marked = mark_terminal_outcome(
            db_session,
            projection.run_reference,
            outcome,
            content_withheld=content_withheld,
        )
        assert marked.state == "terminal"
        assert marked.terminal_outcome == outcome
        assert marked.save_state == "not_saved"


def test_freeze_then_content_withhold_preserves_basis_without_new_evidence_version(db_session: Session) -> None:
    user = _user(db_session, "frozen-suppression")
    first, first_read = _admit(db_session, user, "frozen-first-123456")
    freeze_pre_trade_check_command(
        db_session,
        first_read.run_reference,
        PreTradeCheckVersionBundle(
            evidence_snapshot_version="snapshot-1",
            prompt_version="p36-role-analysis-v2",
            gate_version="v3-frozen",
            contract_version="p36-upc-evidence-v1",
        ),
        digest_key=b"test-only-key",
    )
    mark_terminal_outcome(db_session, first_read.run_reference, "content_withheld")
    retry, retry_read = _admit(db_session, user, "frozen-rotated-123456")
    assert retry.reused_existing_run is True
    assert retry_read.run_reference == first_read.run_reference
    assert db_session.scalar(select(func.count()).select_from(PreTradeCheckRun)) == 1

    changed, changed_read = _admit(db_session, user, "frozen-changed-command-123456", quantity="3")
    assert changed.reused_existing_run is False
    assert changed_read.run_reference != first_read.run_reference


def test_concrete_evidence_version_change_allows_new_equivalent_run(db_session: Session) -> None:
    user = _user(db_session, "version-change")
    first, first_read = _admit(db_session, user, "version-first-123456")
    freeze_pre_trade_check_command(
        db_session,
        first_read.run_reference,
        PreTradeCheckVersionBundle(
            evidence_snapshot_version="snapshot-1",
            prompt_version="p36-role-analysis-v2",
            gate_version="v3-frozen",
            contract_version="p36-upc-evidence-v1",
        ),
        digest_key=b"test-only-key",
    )
    mark_terminal_outcome(db_session, first_read.run_reference, "content_withheld")
    changed = admit_pre_trade_check(
        db_session,
        user.id,
        PreTradeCheckCommand.model_validate(_command()),
        "version-second-123456",
        digest_key=b"test-only-key",
        version_bundle=PreTradeCheckVersionBundle(
            evidence_snapshot_version="snapshot-2",
            prompt_version="p36-role-analysis-v2",
            gate_version="v3-frozen",
            contract_version="p36-upc-evidence-v1",
        ),
    )
    assert changed.reused_existing_run is False
    assert changed.record.run_reference != first.record.run_reference


def test_selected_context_is_rejected_without_a_user_owned_context_registry(db_session: Session) -> None:
    user = _user(db_session, "selected-context")
    payload = PreTradeCheckCommand.model_validate(
        {
            **_command(),
            "portfolio_context_selection": {"mode": "selected_context", "context_reference": "ctx_unknown"},
        }
    )
    with pytest.raises(PreTradeCheckNotFound):
        admit_pre_trade_check(db_session, user.id, payload, "selected-key-123456", digest_key=b"test-only-key")


def test_private_command_is_revalidated_and_removed_at_evidence_freeze(db_session: Session) -> None:
    user = _user(db_session, "work-item")
    result = admit_pre_trade_check(
        db_session,
        user.id,
        PreTradeCheckCommand.model_validate(_command()),
        "work-item-key-123456",
        digest_key=b"test-only-key",
    )
    loaded = read_pre_trade_check_command(db_session, result.record.run_reference, digest_key=b"test-only-key")
    assert loaded == PreTradeCheckCommand.model_validate(_command())
    frozen = freeze_pre_trade_check_command(
        db_session,
        result.record.run_reference,
        PreTradeCheckVersionBundle(
            evidence_snapshot_version="snapshot-1",
            prompt_version="p36-role-analysis-v2",
            gate_version="v3-frozen",
            contract_version="p36-upc-evidence-v1",
        ),
        digest_key=b"test-only-key",
    )
    assert frozen.state == "evidence_frozen"
    assert db_session.scalar(select(PreTradeCheckWorkItem).where(PreTradeCheckWorkItem.run_id == frozen.id)) is None


def test_pre_trade_shell_and_preparation_failure_are_hidden_from_reports_library(db_session: Session) -> None:
    user = _user(db_session, "visibility")
    result, projection = _admit(db_session, user, "visibility-key-123456")
    assert list_report_threads(db_session, user.id) == []
    mark_terminal_outcome(db_session, projection.run_reference, "preparation_failed")
    assert list_report_threads(db_session, user.id) == []
    report_thread = db_session.scalar(select(ReportThread).where(ReportThread.id == result.record.report_thread_id))
    assert report_thread is not None
    report_thread.saved_artifact_json = {"artifact_reference": "svrev_frozen"}
    db_session.commit()
    assert report_thread not in list_report_threads(db_session, user.id)
    mark_terminal_outcome(db_session, projection.run_reference, "completed")
    assert report_thread not in list_report_threads(db_session, user.id)


def test_reports_requires_finalized_saved_state_and_valid_artifact(db_session: Session) -> None:
    user = _user(db_session, "finalized-visibility")
    result, projection = _admit(db_session, user, "finalized-visibility-123456")
    report_thread = db_session.get(ReportThread, result.record.report_thread_id)
    record = db_session.get(PreTradeCheckRun, result.record.id)
    assert report_thread is not None
    assert record is not None

    report_thread.saved_artifact_json = _valid_saved_artifact_payload()
    record.state = "terminal"
    record.reader_phase = "terminal"
    record.terminal_outcome = "completed"
    record.save_state = "not_saved"
    db_session.commit()
    assert report_thread not in list_report_threads(db_session, user.id)

    record.state = "evidence_frozen"
    record.save_state = "saved"
    db_session.commit()
    assert report_thread not in list_report_threads(db_session, user.id)

    record.state = "terminal"
    record.save_state = "saved"
    report_thread.saved_artifact_json = {"artifact_reference": "svrev_malformed"}
    db_session.commit()
    assert report_thread not in list_report_threads(db_session, user.id)

    report_thread.saved_artifact_json = _valid_saved_artifact_payload()
    db_session.commit()
    artifact = report_service.saved_review_artifact_for_thread(report_thread)
    assert isinstance(artifact, SavedReviewArtifactRead)
    assert report_thread in list_report_threads(db_session, user.id)

    record.terminal_outcome = "future_unrecognized_terminal"
    db_session.commit()
    assert report_thread not in list_report_threads(db_session, user.id)


def test_reports_terminal_allowlist_matches_section_9_4() -> None:
    assert REPORT_LIBRARY_TERMINAL_OUTCOMES == frozenset(
        {"completed", "partial", "provider_unavailable", "content_withheld"}
    )


def test_reports_hides_saved_terminal_without_artifact(db_session: Session) -> None:
    user = _user(db_session, "saved-without-artifact")
    result, _ = _admit(db_session, user, "saved-without-artifact-123456")
    record = db_session.get(PreTradeCheckRun, result.record.id)
    assert record is not None
    record.state = "terminal"
    record.reader_phase = "terminal"
    record.terminal_outcome = "completed"
    record.save_state = "saved"
    db_session.commit()

    assert list_report_threads(db_session, user.id) == []


def test_reports_hides_saved_preparation_failure_with_valid_artifact(db_session: Session) -> None:
    user = _user(db_session, "saved-preparation-failure")
    report_thread = _seed_saved_uptc_report(
        db_session,
        user,
        "saved-preparation-failure-123456",
        "preparation_failed",
    )

    assert report_thread not in list_report_threads(db_session, user.id)


def test_reports_hides_saved_persistence_recovery_with_valid_artifact(db_session: Session) -> None:
    user = _user(db_session, "saved-persistence-recovery")
    report_thread = _seed_saved_uptc_report(
        db_session,
        user,
        "saved-persistence-recovery-123456",
        "persistence_recovery_required",
    )

    assert report_thread not in list_report_threads(db_session, user.id)


def test_content_withhold_cooldown_is_exactly_300_seconds(db_session: Session) -> None:
    assert CONTENT_WITHHOLD_SUPPRESSION_COOLDOWN_SECONDS == 300
    user = _user(db_session, "exact-cooldown")
    _, projection = _admit(db_session, user, "exact-cooldown-123456")
    marked_at = datetime(2026, 8, 5, 15, 30, tzinfo=timezone.utc)

    marked = mark_terminal_outcome(
        db_session,
        projection.run_reference,
        "content_withheld",
        now=marked_at,
    )

    assert marked.suppression_expires_at == marked_at + timedelta(seconds=300)


def test_operator_clear_procedure_removes_only_content_withhold_suppression(db_session: Session) -> None:
    user = _user(db_session, "operator-clear")
    _, projection = _admit(db_session, user, "operator-clear-key-123456")
    marked = mark_terminal_outcome(db_session, projection.run_reference, "content_withheld")
    assert marked.suppression_marker == "content_withhold"
    assert marked.suppression_expires_at is not None

    clear_content_withhold_suppression(db_session, projection.run_reference)

    cleared = db_session.scalar(
        select(PreTradeCheckRun).where(PreTradeCheckRun.run_reference == projection.run_reference)
    )
    assert cleared is not None
    assert cleared.suppression_marker is None
    assert cleared.suppression_expires_at is None


def test_tampered_private_command_fails_on_read_claim_update_and_freeze(db_session: Session) -> None:
    user = _user(db_session, "tampered-command")
    result = admit_pre_trade_check(
        db_session,
        user.id,
        PreTradeCheckCommand.model_validate(_command()),
        "tampered-key-123456",
        digest_key=b"test-only-key",
    )
    work_item = db_session.scalar(select(PreTradeCheckWorkItem).where(PreTradeCheckWorkItem.run_id == result.record.id))
    assert work_item is not None
    work_item.command_payload_json = {**work_item.command_payload_json, "quantity": "999"}
    db_session.commit()

    with pytest.raises(PreTradeCheckPersistenceError, match="private command work item is invalid") as exc_info:
        read_pre_trade_check_command(db_session, result.record.run_reference, digest_key=b"test-only-key")
    assert "999" not in str(exc_info.value)
    db_session.rollback()
    with pytest.raises(PreTradeCheckPersistenceError, match="private command work item is invalid"):
        claim_next_pre_trade_check(db_session, "tampered-worker", digest_key=b"test-only-key")
    db_session.rollback()
    with pytest.raises(PreTradeCheckPersistenceError, match="private command work item is invalid"):
        update_review_basis_version_bundle(
            db_session,
            result.record.run_reference,
            PreTradeCheckVersionBundle(
                evidence_snapshot_version="snapshot-1",
                prompt_version="p36-role-analysis-v2",
                gate_version="v3-frozen",
                contract_version="p36-upc-evidence-v1",
            ),
            digest_key=b"test-only-key",
        )
    db_session.rollback()
    with pytest.raises(PreTradeCheckPersistenceError, match="private command work item is invalid"):
        freeze_pre_trade_check_command(
            db_session,
            result.record.run_reference,
            PreTradeCheckVersionBundle(
                evidence_snapshot_version="snapshot-1",
                prompt_version="p36-role-analysis-v2",
                gate_version="v3-frozen",
                contract_version="p36-upc-evidence-v1",
            ),
            digest_key=b"test-only-key",
        )


def test_basis_change_and_cooldown_expiry_permit_later_shell(db_session: Session) -> None:
    user = _user(db_session, "expiry")
    marked_at = datetime(2026, 8, 5, tzinfo=timezone.utc)
    payload = PreTradeCheckCommand.model_validate(_command())
    first = admit_pre_trade_check(
        db_session,
        user.id,
        payload,
        "first-key-123456",
        digest_key=b"test-only-key",
    )
    first_run = first.record.run_reference
    mark_terminal_outcome(db_session, first_run, "content_withheld", now=marked_at)
    changed = admit_pre_trade_check(
        db_session,
        user.id,
        PreTradeCheckCommand.model_validate(_command(quantity="3")),
        "changed-key-123456",
        digest_key=b"test-only-key",
        now=marked_at,
    )
    assert changed.reused_existing_run is False
    assert changed.record.run_reference != first_run
    later = admit_pre_trade_check(
        db_session,
        user.id,
        payload,
        "later-key-123456",
        digest_key=b"test-only-key",
        now=marked_at + timedelta(seconds=CONTENT_WITHHOLD_SUPPRESSION_COOLDOWN_SECONDS + 1),
    )
    assert later.reused_existing_run is False
    assert later.record.run_reference != first_run


def test_cross_user_internal_lookup_is_not_found(db_session: Session) -> None:
    owner = _user(db_session, "owner")
    other = _user(db_session, "other")
    _, owner_read = _admit(db_session, owner, "owner-key-123456")
    cross_user = db_session.scalar(
        select(PreTradeCheckRun).where(
            PreTradeCheckRun.user_id == other.id,
            PreTradeCheckRun.run_reference == owner_read.run_reference,
        )
    )
    assert cross_user is None


def test_claim_lease_and_expired_claim_do_not_repeat_started_attempt(db_session: Session) -> None:
    user = _user(db_session, "lease")
    payload = PreTradeCheckCommand.model_validate(_command())
    first = admit_pre_trade_check(db_session, user.id, payload, "lease-key-123456", digest_key=b"test-only-key")
    claimed = claim_next_pre_trade_check(
        db_session,
        "worker-one",
        now=datetime(2026, 8, 5, tzinfo=timezone.utc),
        lease_seconds=10,
        digest_key=b"test-only-key",
    )
    assert claimed is not None
    assert claimed.run_reference == first.record.run_reference
    claimed.provider_attempt_started = True
    claimed.provider_attempt_count = 1
    db_session.commit()
    assert claim_next_pre_trade_check(
        db_session,
        "worker-two",
        now=datetime(2026, 8, 5, 0, 1, tzinfo=timezone.utc),
        digest_key=b"test-only-key",
    ) is None


def test_simultaneous_rotated_active_commands_deduplicate_on_database_constraint(db_session: Session) -> None:
    from app.db.session import SessionLocal

    user = _user(db_session, "simultaneous-active")
    barrier = Barrier(2)
    results: list[str] = []

    def submit(key: str) -> None:
        session = SessionLocal()
        try:
            barrier.wait(timeout=5)
            result = admit_pre_trade_check(
                session,
                user.id,
                PreTradeCheckCommand.model_validate(_command()),
                key,
                digest_key=b"test-only-key",
            )
            results.append(result.record.run_reference)
        finally:
            session.close()

    threads = [Thread(target=submit, args=("parallel-a-123456",)), Thread(target=submit, args=("parallel-b-123456",))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert len(results) == 2
    assert len(set(results)) == 1


def test_simultaneous_rotated_terminal_withhold_commands_reuse_one_run(db_session: Session) -> None:
    from app.db.session import SessionLocal

    user = _user(db_session, "simultaneous-terminal")
    first, first_read = _admit(db_session, user, "terminal-first-123456")
    mark_terminal_outcome(db_session, first_read.run_reference, "content_withheld")
    barrier = Barrier(2)
    results: list[str] = []

    def submit(key: str) -> None:
        session = SessionLocal()
        try:
            barrier.wait(timeout=5)
            result = admit_pre_trade_check(
                session,
                user.id,
                PreTradeCheckCommand.model_validate(_command()),
                key,
                digest_key=b"test-only-key",
            )
            results.append(result.record.run_reference)
        finally:
            session.close()

    threads = [Thread(target=submit, args=("terminal-a-123456",)), Thread(target=submit, args=("terminal-b-123456",))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert len(results) == 2
    assert set(results) == {first_read.run_reference}
