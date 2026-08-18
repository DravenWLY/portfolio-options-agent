"""Generation preflight is chosen by artifact ORIGIN, not by one global policy.

The defect this pins was routing, not policy. Both gates were correct for their
own callers; the registered Reports path applied the legacy endpoint's gate to
UPTC artifacts, and that gate requires prepared public evidence. UPTC's contract
says honest unavailable, limited, stale and not-reviewed sections are role-local
inputs and "not a reason to suppress every specialist attempt" -- a sentence that
was implemented, correct, and unreachable, because its only caller sat behind an
unregistered route.

Origin has two builders, so it has two stamps, and either is sufficient. A UPTC
coordinator run owns its report thread from admission onward; the Reports save
path builds its own artifact with no admission row and stamps the governing
contract as it writes. The admission row alone was inert on the path that needed
it -- the one-click flow is three Reports-route calls and none of them admits a
pre-trade check -- so every real artifact fell through to the legacy gate.

Every test here runs without a database. The gates take a Session only to read one
locked report thread and, for origin, one admission row, so a stub that answers
those two reads exercises the real decision path.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from tests.services.reports.test_normalized_event_carrier import NOW, _artifact

from app.api.routes.reports import _api_saved_review_artifact_projection
from app.models.pre_trade_check import PreTradeCheckRun
from app.models.report_thread import ReportThread
from app.models.saved_review_source import SavedReviewSource
from app.models.user import User
from app.schemas.reports import (
    FUND_EVIDENCE_LIMITATION_NOTICE,
    SavedReviewArtifactCreateRequest,
    SavedReviewArtifactRead,
    UNIFIED_PRE_TRADE_CHECK_CONTRACT,
)
from app.schemas.specialist_analysis import SpecialistAnalysisNotice
from app.services.reports import agent_team_report as service
from app.services.reports import crud

pytestmark = [pytest.mark.unit]

USER_ID = "00000000-0000-0000-0000-0000000000aa"
THREAD_ID = "00000000-0000-0000-0000-0000000000bb"


class _StubThread:
    """The one row both gates read, without a database behind it."""

    def __init__(self, payload: dict) -> None:
        self.saved_artifact_json = payload
        self.id = UUID(THREAD_ID)
        self.title = "Synthetic pre-trade check"
        self.report_type = "trade_review"
        self.status = "completed"
        self.created_at = NOW
        self.updated_at = NOW


class _StubSession:
    """Answers the origin probe and the locked-thread read, and records writes."""

    def __init__(self, *, thread: _StubThread | None, uptc_origin: bool, commit_error: bool = False) -> None:
        self._thread = thread
        self._uptc_origin = uptc_origin
        self._commit_error = commit_error
        self.committed = False
        self.rolled_back = False
        self.added: list[object] = []

    def scalar(self, statement):
        entity = statement.column_descriptions[0]["entity"]
        if entity is PreTradeCheckRun:
            return 1 if self._uptc_origin else None
        if entity is ReportThread:
            return self._thread
        raise AssertionError("unexpected query in the generation preflight")

    def add(self, instance) -> None:
        self.added.append(instance)

    def commit(self) -> None:
        if self._commit_error:
            raise SQLAlchemyError("synthetic commit failure")
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True


def _incomplete_public_evidence_payload(*, stamped: bool) -> dict:
    """A frozen artifact with no prepared public evidence -- the founder's case."""

    payload = _artifact(None).model_dump(mode="json")
    payload["generation_contract"] = UNIFIED_PRE_TRADE_CHECK_CONTRACT if stamped else None
    return payload


def _incomplete_public_evidence_thread(*, stamped: bool = False) -> _StubThread:
    return _StubThread(_incomplete_public_evidence_payload(stamped=stamped))


def _session(
    *,
    uptc_origin: bool = False,
    stamped: bool = False,
    commit_error: bool = False,
) -> _StubSession:
    return _StubSession(
        thread=_incomplete_public_evidence_thread(stamped=stamped),
        uptc_origin=uptc_origin,
        commit_error=commit_error,
    )


# --- routing ----------------------------------------------------------------


def test_a_stamped_artifact_with_incomplete_public_evidence_reaches_dispatch() -> None:
    """The fix. Unavailable public evidence is a role-local input under the UPTC
    contract, so it must reduce what a specialist can say -- not delete the
    attempt and leave the reader an empty report with no stated cause.

    Stamped and NOT admitted: this is the one-click flow's exact shape, and the
    shape the admission-row probe answered "legacy" for.
    """

    db = _session(uptc_origin=False, stamped=True)

    decision = service.evaluate_generation_readiness_for_thread(db, USER_ID, THREAD_ID)

    assert decision is not None
    assert decision.allowed is True
    assert decision.refusal is None


def test_an_admitted_artifact_still_reaches_dispatch_without_a_stamp() -> None:
    """The coordinator path keeps working on the admission row alone. It rebuilds
    the payload wholesale from a model dump, so it must not be made to depend on a
    key surviving that rewrite.
    """

    db = _session(uptc_origin=True, stamped=False)

    decision = service.evaluate_generation_readiness_for_thread(db, USER_ID, THREAD_ID)

    assert decision is not None
    assert decision.allowed is True


def test_an_unstamped_unadmitted_artifact_with_incomplete_public_evidence_is_still_gated() -> None:
    """The constraint. The legacy endpoint's public-evidence requirement belongs to
    its own contract and is not relaxed by fixing someone else's routing.
    """

    db = _session()

    decision = service.evaluate_generation_readiness_for_thread(db, USER_ID, THREAD_ID)

    assert decision is not None
    assert decision.allowed is False
    assert decision.refusal is not None
    assert decision.refusal.reason_codes == ("public_evidence_not_prepared",)


def test_the_legacy_gate_is_unchanged_when_called_directly() -> None:
    """Proven independently of the dispatcher, so a future change to routing cannot
    quietly become a change to legacy policy.
    """

    db = _session()

    decision = service.evaluate_tool_mediated_generation_readiness_for_thread(db, USER_ID, THREAD_ID)

    assert decision is not None
    assert decision.allowed is False
    assert decision.refusal is not None
    assert decision.refusal.reason_codes == ("public_evidence_not_prepared",)


def test_either_builder_stamp_establishes_origin_and_nothing_else_does() -> None:
    """Origin is a durable fact about how the artifact was built. It cannot drift
    with an environment variable, a request body, or a later artifact edit.
    """

    assert service.is_unified_pre_trade_thread(_session(uptc_origin=True), USER_ID, THREAD_ID) is True
    assert service.is_unified_pre_trade_thread(_session(stamped=True), USER_ID, THREAD_ID) is True
    assert service.is_unified_pre_trade_thread(_session(), USER_ID, THREAD_ID) is False


def test_the_contract_stamp_is_a_closed_vocabulary() -> None:
    """A stamp is not a free-text flag. An unrecognised value routes to legacy and
    does not validate, so a typo cannot invent a third generation contract.
    """

    payload = _incomplete_public_evidence_payload(stamped=False)
    payload["generation_contract"] = "unified_pre_trade_check_v2"
    db = _StubSession(thread=_StubThread(payload), uptc_origin=False)

    assert service.is_unified_pre_trade_thread(db, USER_ID, THREAD_ID) is False
    with pytest.raises(Exception):
        SavedReviewArtifactRead.model_validate(payload)


def test_the_stamp_survives_a_model_dump_rebuild_of_the_payload() -> None:
    """Why it is a model field and not a loose payload key: the writeback paths
    rebuild the artifact from a dump, and a loose key would be dropped there --
    origin would evaporate on the first successful generation.
    """

    payload = _incomplete_public_evidence_payload(stamped=True)
    rebuilt = SavedReviewArtifactRead.model_validate(payload).model_dump(mode="json")

    assert rebuilt["generation_contract"] == UNIFIED_PRE_TRADE_CHECK_CONTRACT


def test_a_missing_artifact_still_reports_not_found_on_both_branches() -> None:
    """None means "no artifact", and it must not be confused with a refusal."""

    for uptc_origin in (True, False):
        db = _StubSession(thread=None, uptc_origin=uptc_origin)
        assert service.evaluate_generation_readiness_for_thread(db, USER_ID, THREAD_ID) is None


# --- acceptance: the real creator, the real predicate, the real preflight -----


class _CreationSession:
    """Stands in for the database while the real creator builds the real payload."""

    def __init__(self, source: SavedReviewSource) -> None:
        self._source = source
        self.thread: ReportThread | None = None

    def scalar(self, statement):
        entity = statement.column_descriptions[0]["entity"]
        if entity is User:
            return UUID(USER_ID)
        if entity is SavedReviewSource:
            return self._source
        raise AssertionError("unexpected query while creating a saved artifact")

    def add(self, instance) -> None:
        self.thread = instance

    def commit(self) -> None:
        return None

    def refresh(self, instance) -> None:
        # Stand in for the server defaults the creator relies on.
        instance.id = uuid4()
        instance.created_at = datetime.now(UTC)
        instance.updated_at = instance.created_at


def _saved_review_source() -> SavedReviewSource:
    artifact = _artifact(None)
    assert artifact.scope_metadata is not None and artifact.deterministic_summary is not None
    return SavedReviewSource(
        user_id=UUID(USER_ID),
        source_kind="trade_review_workspace",
        source_reference="trrev_eventcarrier1",
        scope_metadata_json=artifact.scope_metadata.model_dump(mode="json"),
        deterministic_summary_json=artifact.deterministic_summary.model_dump(mode="json"),
        agent_summary_json=None,
        generated_at=NOW,
        review_pipeline_label=artifact.review_pipeline_label,
        limitations_json=list(artifact.limitations),
        caveat_codes_json=list(artifact.caveat_codes),
    )


def test_acceptance_a_from_trade_review_thread_reaches_dispatch_with_incomplete_evidence() -> None:
    """The whole point of F1, end to end at the seam: the real save path builds the
    payload, the real predicate reads it, the real preflight decides.

    The creator never writes an admission row, which is exactly why the first
    origin signal was inert here. Public evidence is None -- the save path always
    freezes it that way -- so this is the founder's case, not a contrived one.
    """

    creation = _CreationSession(_saved_review_source())

    created = crud.create_saved_review_artifact(
        creation,
        UUID(USER_ID),
        SavedReviewArtifactCreateRequest(
            source_kind="trade_review_workspace",
            source_reference="trrev_eventcarrier1",
            title="Synthetic pre-trade check",
            report_type="trade_review",
        ),
    )

    assert created is not None
    assert created.public_evidence is None
    assert creation.thread is not None
    assert creation.thread.saved_artifact_json["generation_contract"] == UNIFIED_PRE_TRADE_CHECK_CONTRACT

    generation = _StubSession(thread=creation.thread, uptc_origin=False)

    assert service.is_unified_pre_trade_thread(generation, USER_ID, THREAD_ID) is True

    decision = service.evaluate_generation_readiness_for_thread(generation, USER_ID, THREAD_ID)

    assert decision is not None
    assert decision.allowed is True
    assert decision.refusal is None
    assert generation.committed is False


# --- decline reason ----------------------------------------------------------


def test_a_decline_records_its_reason_in_the_frozen_artifact() -> None:
    """Without this the operator sees a clean refusal and an empty report and
    cannot tell a gate decline from a provider failure -- the exact ambiguity that
    made the first live run unexplainable.
    """

    db = _session()

    decision = service.evaluate_generation_readiness_for_thread(db, USER_ID, THREAD_ID)

    assert decision is not None and decision.allowed is False
    assert db.committed is True
    assert db._thread.saved_artifact_json["specialist_analysis_decline_reason"] == "public_evidence_not_prepared"


def test_an_allowed_preflight_records_no_decline_reason() -> None:
    db = _session(stamped=True)

    service.evaluate_generation_readiness_for_thread(db, USER_ID, THREAD_ID)

    assert db.committed is False
    assert db._thread.saved_artifact_json.get("specialist_analysis_decline_reason") is None


def test_failing_to_record_the_reason_never_converts_a_refusal_into_an_error() -> None:
    """The refusal is the real answer. Bookkeeping about it is not allowed to
    escalate into a request failure.
    """

    db = _session(commit_error=True)

    decision = service.evaluate_generation_readiness_for_thread(db, USER_ID, THREAD_ID)

    assert decision is not None
    assert decision.allowed is False
    assert db.rolled_back is True


def test_recording_a_decline_creates_nothing_retryable_and_consumes_no_attempt() -> None:
    """The write is bookkeeping, not work. It must not manufacture run state that a
    later caller could mistake for a started, resumable, or already-charged
    attempt: the only thing that changed is one reason code on the row that was
    already there.
    """

    db = _session()
    before = dict(db._thread.saved_artifact_json)

    service.evaluate_generation_readiness_for_thread(db, USER_ID, THREAD_ID)

    # Nothing new was persisted -- only the thread already under the lock.
    assert db.added == [db._thread]
    # No run, attempt, provider record or tool artifact came into existence: the
    # only difference anywhere in the payload is the reason code itself.
    after = db._thread.saved_artifact_json
    assert set(after) == set(before)
    assert {key: value for key, value in after.items() if key != "specialist_analysis_decline_reason"} == {
        key: value for key, value in before.items() if key != "specialist_analysis_decline_reason"
    }
    assert before["specialist_analysis_decline_reason"] is None
    assert after["specialist_analysis_decline_reason"] == "public_evidence_not_prepared"
    # And the decline is repeatable: a second refusal reaches the same state
    # rather than accumulating one more of anything.
    repeat = _session()
    service.evaluate_generation_readiness_for_thread(repeat, USER_ID, THREAD_ID)
    service.evaluate_generation_readiness_for_thread(repeat, USER_ID, THREAD_ID)
    assert repeat._thread.saved_artifact_json == after


# --- reader boundary ---------------------------------------------------------


def test_the_decline_reason_never_reaches_the_reader_projection() -> None:
    """Operator state, not reader state. A reason naming evidence lanes and
    instrument classification is not something a reader can act on, and the notice
    vocabulary stays closed rather than growing a sentence per branch.
    """

    payload = _artifact(None).model_dump(mode="json")
    payload["specialist_analysis_decline_reason"] = "public_evidence_not_prepared"

    artifact = SavedReviewArtifactRead.model_validate(payload)
    assert artifact.specialist_analysis_decline_reason == "public_evidence_not_prepared"

    projected = _api_saved_review_artifact_projection(artifact)
    rendered = projected.model_dump_json()

    assert "specialist_analysis_decline_reason" not in rendered
    assert "public_evidence_not_prepared" not in rendered


def test_the_generation_contract_never_reaches_the_reader_projection() -> None:
    """Which internal contract governed generation is provenance for operators. A
    reader acts on the report, not on the pipeline that produced it.
    """

    payload = _incomplete_public_evidence_payload(stamped=True)

    artifact = SavedReviewArtifactRead.model_validate(payload)
    assert artifact.generation_contract == UNIFIED_PRE_TRADE_CHECK_CONTRACT

    rendered = _api_saved_review_artifact_projection(artifact).model_dump_json()

    assert "generation_contract" not in rendered
    assert UNIFIED_PRE_TRADE_CHECK_CONTRACT not in rendered


def test_the_reader_type_boundary_holds_without_the_projection_pops() -> None:
    """Defence in depth, verified rather than assumed: the API model is a separate
    class with no field for either operator value, so deleting the pops turns a
    silent leak into a loud rejection.
    """

    from app.schemas.reports import SavedReviewArtifactApiRead

    for field in ("generation_contract", "specialist_analysis_decline_reason"):
        assert field not in SavedReviewArtifactApiRead.model_fields
    assert SavedReviewArtifactApiRead.model_config["extra"] == "forbid"


def test_the_closed_neutral_notice_vocabulary_did_not_grow() -> None:
    """Pinned deliberately: the fix adds operator fields, not reader sentences."""

    from typing import get_args

    assert set(get_args(SpecialistAnalysisNotice)) == {
        "Some specialist analysis was not included.",
        "Specialist analysis was limited by the available evidence.",
        "Specialist analysis unavailable.",
        "Specialist analysis did not complete.",
        "Specialist analysis could not start.",
    }


# --- fund evidence: a category fact is not a gap ------------------------------


def test_not_applicable_never_renders_as_unavailable() -> None:
    """Claude G's condition on the ETF ruling. A fund having no issuer financials
    is a category fact, and labelling it a gap asserts more than the system knows.

    This pins the label maps only. It is the half of the condition that holds
    today; see the F1 report for the two sites where the distinction is still
    lost before it ever reaches these maps.
    """

    from app.services.agent_team.orchestration.tool_mediated_runner import _N4_RESULT_DISPLAY_STATUSES
    from app.services.reports.display_labels import AVAILABILITY_DISPLAY_LABELS

    for labels in (AVAILABILITY_DISPLAY_LABELS, _N4_RESULT_DISPLAY_STATUSES):
        assert labels["not_applicable"] == "not applicable"
        assert labels["not_applicable"] != labels["not_available"]
        assert labels["not_applicable"] != labels["not_reviewed"]


def _identity_payload(kind: str) -> dict:
    return {
        "resolved_instrument_kind": kind,
        "resolution_status": "confirmed",
        "source_label": "Nasdaq Symbol Directory",
        "as_of_label": "Nasdaq Symbol Directory as-of unavailable",
    }


def _thread_with_instrument_kind(kind: str) -> _StubThread:
    payload = _incomplete_public_evidence_payload(stamped=True)
    payload["deterministic_summary"]["instrument_identity"] = _identity_payload(kind)
    return _StubThread(payload)


def test_a_fund_is_refused_with_an_evidence_shaped_reason() -> None:
    """Temporary and narrow. The product cannot yet DESCRIBE a fund honestly --
    two vocabularies disagree about the same lanes -- so it declines to describe
    one rather than shipping a sentence it knows to be false.

    The reason is evidence-shaped: it names what is not connected, says plainly
    that nothing was reviewed, and disclaims any reading as a judgement about the
    trade. A merit-shaped or process-shaped refusal ("did not complete") would let
    a reader infer something about the instrument from a fact about the product.
    """

    db = _StubSession(thread=_thread_with_instrument_kind("etf_or_fund"), uptc_origin=False)

    decision = service.evaluate_generation_readiness_for_thread(db, USER_ID, THREAD_ID)

    assert decision is not None
    assert decision.allowed is False
    assert decision.refusal is not None
    assert decision.refusal.reason_codes == ("etf_evidence_contract_not_available",)
    assert decision.refusal.limitation_notice == FUND_EVIDENCE_LIMITATION_NOTICE

    notice = decision.refusal.limitation_notice
    assert "not available yet" in notice
    assert "Nothing was reviewed for this symbol." in notice
    assert "not an assessment of the trade" in notice


def test_the_fund_refusal_does_not_touch_equities() -> None:
    """The scope guarantee. F1 exists for operating-company equities, and the fund
    branch must not become a general instrument gate on the way in.
    """

    db = _StubSession(
        thread=_thread_with_instrument_kind("operating_company_equity"),
        uptc_origin=False,
    )

    decision = service.evaluate_generation_readiness_for_thread(db, USER_ID, THREAD_ID)

    assert decision is not None
    assert decision.allowed is True
    assert decision.refusal is None


def test_the_fund_branch_did_not_import_the_legacy_instrument_policy() -> None:
    """Only the fund KIND is refused, not instrument resolution generally.

    An unresolved instrument is the sharp case: the legacy gate refuses it with
    instrument_kind_unresolved, and the UPTC preflight deliberately does not. If
    the fund branch had been written as a general instrument gate, this artifact
    would now be refused too -- and the F1 defect would be back in a new costume.
    """

    unresolved = _StubSession(thread=_incomplete_public_evidence_thread(stamped=True), uptc_origin=False)
    assert unresolved._thread.saved_artifact_json["deterministic_summary"]["instrument_identity"][
        "resolution_status"
    ] == "unresolved"

    decision = service.evaluate_generation_readiness_for_thread(unresolved, USER_ID, THREAD_ID)

    assert decision is not None
    assert decision.allowed is True

    # The same artifact through the legacy gate still refuses on resolution, so
    # the two policies remain genuinely different rather than converging.
    legacy = _session()
    legacy_decision = service.evaluate_tool_mediated_generation_readiness_for_thread(legacy, USER_ID, THREAD_ID)
    assert legacy_decision is not None and legacy_decision.allowed is False


def test_the_fund_notice_cannot_be_attached_to_any_other_refusal() -> None:
    """The sentence is bound to its reason code by the schema, so it cannot be
    reused as generic apology text on an unrelated decline.
    """

    from app.schemas.reports import AgentTeamGenerationNotReadyDetailRead

    with pytest.raises(Exception):
        AgentTeamGenerationNotReadyDetailRead(
            readiness="not_ready",
            reason_codes=("public_evidence_not_prepared",),
            limitation_notice=FUND_EVIDENCE_LIMITATION_NOTICE,
        )


def test_the_fund_refusal_is_recorded_as_operator_state_like_any_other() -> None:
    """A fund decline is still a decline: the operator can tell it apart from a
    provider failure without reading the code.
    """

    db = _StubSession(thread=_thread_with_instrument_kind("etf_or_fund"), uptc_origin=False)

    service.evaluate_generation_readiness_for_thread(db, USER_ID, THREAD_ID)

    assert db.committed is True
    assert (
        db._thread.saved_artifact_json["specialist_analysis_decline_reason"]
        == "etf_evidence_contract_not_available"
    )


def test_a_fund_evidence_package_cannot_yet_say_not_applicable() -> None:
    """The other half of the condition, pinned as CURRENTLY BROKEN rather than
    quietly passed over.

    The readiness response for a fund calls the three issuer lanes not applicable.
    The frozen package the specialist actually reads calls them not reviewed --
    "nobody looked" rather than "there is nothing to look at". Both come from the
    same reviewed contract, and they disagree. Until they agree, the distinction
    the label maps preserve has no carrier to preserve.

    Change this test when the package and the readiness response are reconciled;
    it is a statement of a known gap, not of desired behaviour.
    """

    from app.services.reports.public_evidence import build_public_evidence_projection

    # The ETF branch of _build_prepared_public_evidence passes no issuer policies.
    fund_package = build_public_evidence_projection(symbol_or_underlying="SYNTH")

    assert fund_package.public_company_profile.availability == "not_reviewed"
    assert fund_package.public_fundamentals_snapshot.availability == "not_reviewed"
