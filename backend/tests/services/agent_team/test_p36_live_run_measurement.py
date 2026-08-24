"""Private live-run measurement carrier (PHASE_36_T7_PRIVATE_LIVE_RUN_MEASUREMENT_CARRIER_CONTRACT).

Every test names the section 11 verification it discharges.

The property under test throughout: the carrier is AUDIT MATERIAL ABOUT a report,
never an input to one. It is written once from decisions already made, it is
excluded from every reader-facing projection by construction, and when it cannot
be validated it is dropped -- because a measurement defect that could change,
delay or fail a report would have made instrumentation part of the product.
"""

from __future__ import annotations

import dataclasses
import inspect
import json
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from tests.services.agent_team import test_p36_calculation_foundation as foundation
from tests.services.agent_team import test_p36_n4_fact_reference_contract as n4

from app.schemas.reports import (
    P36_MEASURED_ANALYST_ROLE_ORDER,
    P36_MEASUREMENT_INVALID_RESPONSE_OUTCOME_CODES,
    P36_MEASUREMENT_RUN_HEALTH_OUTCOME_CODES,
    P36_MEASUREMENT_STRUCTURAL_OUTCOME_CODES,
    SavedAgentTeamSummaryRead,
    SavedP36AttemptMeasurementRead,
    SavedP36LiveRunMeasurementRead,
    SavedP36RoleMeasurementRead,
    SavedReviewArtifactCreateRequest,
    SavedToolMediatedProviderRunRead,
    validate_p36_measurement_attempt_joins,
)
from app.services.agent_team.auditing.analyst_note import AnalystNote
from app.services.agent_team.llm_clients.contracts import (
    LLMProviderMessage,
    LLMProviderRequest,
    LLMProviderResponse,
)
from app.services.agent_team.orchestration import live_run_measurement
from app.services.agent_team.orchestration import tool_mediated_runner as runner
from app.services.agent_team.orchestration.live_run_measurement import (
    P36LiveRunMeasurementRecorder,
    P36LiveRunMeasurementStore,
    P36ReferenceCounts,
    p36_build_live_run_measurement,
    p36_measurement_provider_status_code,
    p36_reference_counts,
)

RISK_ROLE = "risk_management_agent"
# Risk never dispatches on today's evidence: no brokerage result carries a genuine
# observation date, so no required function has a dated anchor, the basis is empty
# and the loop terminates no_evidence BEFORE the first provider call. Tests whose
# subject is what a dispatching role's attempts look like take a public analyst as
# their vehicle. The subject is unchanged; only the role that can reach it is.
DISPATCHING_ROLE = "technical_analyst"
PUBLIC_TOOL_IDS = {
    "technical_analyst": ("C6", "C7", "C8", "C9", "C10", "C15"),
    "fundamentals_analyst": ("C11", "C12", "C15"),
    "news_analyst": ("C13", "C14", "C15"),
    RISK_ROLE: ("C1", "C2", "C3", "C15"),
}


# --- fixtures ---------------------------------------------------------------


class _MeasuredRunProvider:
    """Drives all four measured analyst roles through the P36 live lane."""

    provider_name = "p36-measure-fake"
    model = "p36-measure-model"

    def __init__(
        self,
        *,
        status: str = "ok",
        finish_reason: str = "stop",
        tool_turn_first: bool = True,
        first_note_unparseable: bool = False,
        raise_timeout: bool = False,
    ) -> None:
        self.calls: list = []
        self.status = status
        self.finish_reason = finish_reason
        self.tool_turn_first = tool_turn_first
        self.first_note_unparseable = first_note_unparseable
        self.raise_timeout = raise_timeout

    def complete(self, request):
        self.calls.append(request)
        if self.raise_timeout:
            raise TimeoutError("synthetic timeout")
        role_name = request.role_name
        calls_for_role = sum(item.role_name == role_name for item in self.calls)
        content: str | None
        if self.status != "ok":
            content = None
        elif self.tool_turn_first and calls_for_role == 1:
            content = json.dumps(
                {"tool_requests": [{"tool_id": tool_id, "args": {}} for tool_id in PUBLIC_TOOL_IDS[role_name]]}
            )
        elif self.first_note_unparseable and calls_for_role == (2 if self.tool_turn_first else 1):
            content = "not a structured request or final section"
        else:
            content = json.dumps(
                {
                    "atoms": [
                        {"function": atom.function, "claim_type": atom.claim_type, "text": atom.text}
                        for atom in foundation._n4_atoms_for_role(role_name, 13)
                    ]
                }
            )
        if isinstance(content, str):
            content = foundation._attach_p36_test_fact_references(role_name, content)
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=role_name,
            status=self.status,
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=content,
            is_mock=True,
            finish_reason=self.finish_reason,
        )


def _measured_summary(provider: _MeasuredRunProvider, *, measure_live_run: bool = True) -> SavedAgentTeamSummaryRead:
    return runner.build_tool_mediated_agent_team_summary(
        foundation._public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 22, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        measure_live_run=measure_live_run,
    )


def _note_attempt_roles(
    carrier: SavedP36LiveRunMeasurementRead,
) -> tuple[SavedP36RoleMeasurementRead, ...]:
    """The measured roles that can produce a note attempt at all.

    Risk is excluded by CONSTRUCTION, not to make a number come out right: it
    ends before dispatch, so averaging it into a note-attempt or model-behaviour
    population would count a role that never spoke alongside roles that did. The
    exclusion cannot hide a regression that stops risk running, because every
    caller also asserts risk's own outcome through _assert_risk_made_no_attempt.
    """

    return tuple(role for role in carrier.roles if role.role_name != RISK_ROLE)


def _assert_risk_made_no_attempt(carrier: SavedP36LiveRunMeasurementRead) -> None:
    """Risk reached its terminal state without dispatching, and said so."""

    risk = next(role for role in carrier.roles if role.role_name == RISK_ROLE)
    assert risk.final_outcome_code == "no_evidence"
    assert risk.attempts == ()
    assert risk.final_attempt_index is None


def _carrier(summary: SavedAgentTeamSummaryRead) -> SavedP36LiveRunMeasurementRead | None:
    assert summary.tool_run_artifact is not None
    return summary.tool_run_artifact.live_run_measurement


def _measurement_store_and_recorder() -> tuple[P36LiveRunMeasurementStore, P36LiveRunMeasurementRecorder]:
    store = P36LiveRunMeasurementStore()
    return store, store.recorder()


def _timeout_request() -> LLMProviderRequest:
    """The backend-constructed request a pre-response timeout has to fall back on."""

    return LLMProviderRequest(
        request_id="p36_risk_management_agent_iteration_1",
        role_name=RISK_ROLE,
        messages=(LLMProviderMessage(role="system", content="synthetic"),),
        provider=_MeasuredRunProvider.provider_name,
        model=_MeasuredRunProvider.model,
        prompt_version="p36-role-analysis-v2",
    )


def _attempt_payload(**overrides) -> dict:
    payload = {
        "attempt_index": 0,
        "role_attempt_number": 1,
        "outcome_code": "accepted",
        "model_reference_eligible_count": 4,
        "model_reference_submitted_occurrence_count": 2,
        "model_reference_submitted_distinct_count": 2,
        "model_reference_selected_eligible_distinct_count": 2,
        "model_reference_resolved_occurrence_count": 2,
        "model_reference_resolved_distinct_count": 2,
        "model_reference_consumed_distinct_count": 2,
        "model_reference_omitted_distinct_count": 2,
        "fact_contract_failure_counts": (),
    }
    payload.update(overrides)
    return payload


def _role_payload(role_name: str, **overrides) -> dict:
    payload = {
        "role_name": role_name,
        "final_outcome_code": "no_evidence",
        "final_attempt_index": None,
        "final_model_reference_consumed_count": 0,
        "final_role_section_figure_count": 0,
        "attempts": (),
    }
    payload.update(overrides)
    return payload


def _carrier_payload(*, floor: int = 0, roles: tuple[dict, ...] | None = None) -> dict:
    return {
        "floor_eligible_figure_count": floor,
        "roles": roles if roles is not None else tuple(_role_payload(name) for name in P36_MEASURED_ANALYST_ROLE_ORDER),
    }


# --- 2, 3, 15: instrumented runs --------------------------------------------


def test_an_accepted_first_pass_freezes_attempt_number_one_with_its_funnel() -> None:
    """Section 11.2."""

    summary = _measured_summary(_MeasuredRunProvider())
    carrier = _carrier(summary)

    assert carrier is not None
    assert tuple(role.role_name for role in carrier.roles) == P36_MEASURED_ANALYST_ROLE_ORDER
    _assert_risk_made_no_attempt(carrier)
    assert _note_attempt_roles(carrier)
    for role in _note_attempt_roles(carrier):
        assert role.final_outcome_code == "accepted"
        assert len(role.attempts) == 1
        attempt = role.attempts[0]
        assert attempt.role_attempt_number == 1
        assert role.final_attempt_index == attempt.attempt_index
        # The offer is observed, not assumed: each accepted role now cites the
        # synthetic references required by the frozen basis.
        assert attempt.model_reference_eligible_count > 0
        assert attempt.model_reference_submitted_occurrence_count > 0
        assert attempt.model_reference_resolved_distinct_count > 0
        assert attempt.model_reference_consumed_distinct_count == attempt.model_reference_resolved_distinct_count
        assert attempt.model_reference_omitted_distinct_count < attempt.model_reference_eligible_count


def test_a_failed_first_pass_then_an_accepted_reask_freezes_two_attempts() -> None:
    """Section 11.3. Tuple order is never attempt identity, so the numbering and
    the final pointer are checked against the recorded values themselves.
    """

    summary = _measured_summary(_MeasuredRunProvider(first_note_unparseable=True))
    carrier = _carrier(summary)

    assert carrier is not None
    role = next(item for item in carrier.roles if item.role_name == DISPATCHING_ROLE)
    assert [attempt.role_attempt_number for attempt in role.attempts] == [1, 2]
    assert len({attempt.attempt_index for attempt in role.attempts}) == 2
    assert role.attempts[0].outcome_code == "note_unparseable"
    assert role.attempts[1].outcome_code == "accepted"
    assert role.final_outcome_code == "accepted"
    assert role.final_attempt_index == role.attempts[1].attempt_index
    # First-pass and eventual-final are now distinguishable, which is the whole
    # reason the carrier exists.
    assert role.attempts[0].attempt_index != role.final_attempt_index
    _assert_risk_made_no_attempt(carrier)


def test_every_attempt_index_is_unique_across_the_whole_artifact() -> None:
    """Section 11.3/11.10."""

    summary = _measured_summary(_MeasuredRunProvider())
    carrier = _carrier(summary)

    assert carrier is not None
    indices = [attempt.attempt_index for role in carrier.roles for attempt in role.attempts]
    assert len(indices) == len(set(indices))
    assert all(index >= 0 for index in indices)


def test_a_calculation_turn_is_not_a_note_attempt() -> None:
    """Section 11.3. A turn that returns only calculation requests is a step in the
    bounded loop, not an attempt at a note: it has no reference funnel, and no code
    in the closed vocabulary describes it. Counting it would put a normal protocol
    step into a measured population and would make an accepted first pass impossible
    to observe, since the section gates require the calculations first.
    """

    summary = _measured_summary(_MeasuredRunProvider())
    carrier = _carrier(summary)

    assert carrier is not None
    assert summary.tool_run_artifact is not None
    role = next(item for item in carrier.roles if item.role_name == DISPATCHING_ROLE)
    assert len(role.attempts) == 1
    assert role.attempts[0].role_attempt_number == 1
    assert role.final_outcome_code == "accepted"
    role_runs = [run for run in summary.tool_run_artifact.provider_runs if run.role_name == DISPATCHING_ROLE]
    # Two provider calls, one measured attempt: the calculation turn's run keeps no
    # join into a room with nothing in it.
    assert len(role_runs) == 2
    assert [run.attempt_index for run in role_runs] == [None, role.attempts[0].attempt_index]
    _assert_risk_made_no_attempt(carrier)


def test_instrumentation_on_and_off_produce_identical_reports() -> None:
    """Section 11.15. Instrumentation observes; it does not participate."""

    measured_provider = _MeasuredRunProvider()
    plain_provider = _MeasuredRunProvider()
    measured = _measured_summary(measured_provider)
    plain = _measured_summary(plain_provider, measure_live_run=False)

    def _requests(provider: _MeasuredRunProvider) -> list:
        return [
            (call.role_name, call.prompt_version, call.max_tokens, [item.content for item in call.messages])
            for call in provider.calls
        ]

    assert _requests(measured_provider) == _requests(plain_provider)
    assert [
        (role.role_name, role.role_status, role.analysis_status, role.live_report_markdown)
        for role in measured.role_summaries
    ] == [
        (role.role_name, role.role_status, role.analysis_status, role.live_report_markdown)
        for role in plain.role_summaries
    ]
    assert measured.final_synthesis_markdown == plain.final_synthesis_markdown
    assert measured.deterministic_figures == plain.deterministic_figures
    assert _carrier(plain) is None
    assert _carrier(measured) is not None


def test_the_uninstrumented_artifact_carries_no_attempt_index() -> None:
    """Section 11.1/11.12. Historical and uninstrumented artifacts read the same:
    the field is absent, which means NOT MEASURED and never zero.
    """

    summary = _measured_summary(_MeasuredRunProvider(), measure_live_run=False)

    assert summary.tool_run_artifact is not None
    assert summary.tool_run_artifact.live_run_measurement is None
    assert all(run.attempt_index is None for run in summary.tool_run_artifact.provider_runs)
    assert "live_run_measurement" not in json.dumps(
        summary.model_dump(mode="json"), default=str
    ) or summary.model_dump(mode="json")["tool_run_artifact"]["live_run_measurement"] is None


# --- 4, 5, 17: outcome classes ----------------------------------------------


@pytest.mark.parametrize(
    "status", ("provider_unavailable", "rate_limited", "quota_exceeded", "provider_auth_error", "skipped")
)
def test_provider_health_outcomes_freeze_their_own_class(status: str) -> None:
    """Section 11.4. Run-health outcomes are excluded from model denominators."""

    summary = _measured_summary(_MeasuredRunProvider(status=status))
    carrier = _carrier(summary)

    assert carrier is not None
    role = next(item for item in carrier.roles if item.role_name == DISPATCHING_ROLE)
    assert role.attempts[0].outcome_code == status
    assert role.attempts[0].outcome_code in P36_MEASUREMENT_RUN_HEALTH_OUTCOME_CODES
    assert role.attempts[0].model_reference_consumed_distinct_count == 0
    _assert_risk_made_no_attempt(carrier)


def test_a_pre_response_timeout_freezes_a_request_backed_run_and_one_attempt() -> None:
    """Section 4.4 option B, 3, 10, 11.4, 11.10 -- CONTRACT SHAPE.

    This assertion is INVERTED from the F1 revision, and the inversion is the
    ruling, not a drift. Withholding the carrier made a timing-out call vanish from
    the measurement AND from the artifact, which is the least auditable of the
    available outcomes. Option B keeps it: the backend freezes the one record it
    can stand behind -- the request it constructed itself -- and joins exactly one
    attempt to it.

    The invariant is asserted per DISPATCHING role rather than once. Risk cannot
    time out on today's evidence because it never calls the provider, so it is
    checked for the outcome it does reach instead of being counted as a role that
    should have timed out.
    """

    summary = _measured_summary(_MeasuredRunProvider(raise_timeout=True))
    carrier = _carrier(summary)

    assert carrier is not None
    assert summary.tool_run_artifact is not None
    _assert_risk_made_no_attempt(carrier)
    assert _note_attempt_roles(carrier)
    for role in _note_attempt_roles(carrier):
        assert role.final_outcome_code == "provider_timeout"
        assert len(role.attempts) == 1
        attempt = role.attempts[0]
        assert attempt.outcome_code == "provider_timeout"
        assert attempt.role_attempt_number == 1
        assert role.final_attempt_index == attempt.attempt_index
        joined = [
            run
            for run in summary.tool_run_artifact.provider_runs
            if run.attempt_index == attempt.attempt_index
        ]
        assert len(joined) == 1
        assert joined[0].role_name == role.role_name


def test_the_static_timeout_record_carries_only_backend_owned_request_context() -> None:
    """Section 4.4 option B. Absent is not zero.

    A zero token count would read as a measured zero and a cost copied from a
    neighbouring run would attribute another call's spend to this one. The call
    produced no such facts, so the record carries none.
    """

    summary = _measured_summary(_MeasuredRunProvider(raise_timeout=True))

    assert summary.tool_run_artifact is not None
    for run in summary.tool_run_artifact.provider_runs:
        assert run.status == "provider_timeout"
        assert run.provider == _MeasuredRunProvider.provider_name
        assert run.model == _MeasuredRunProvider.model
        assert run.prompt_version
        assert run.tokens_in is None
        assert run.tokens_out is None
        assert run.estimated_cost is None
        assert run.model_chain_position is None
        assert run.attempted_models == ()
        # is_mock is read from the request identity the backend constructed, never
        # from a response that does not exist.
        assert run.is_mock is False
    # Every role that CALLED the provider froze a request-backed run -- not every
    # measured role. Risk constructs no request at all now, so demanding a frozen
    # run from it would assert a call this lane is designed never to make.
    assert {run.role_name for run in summary.tool_run_artifact.provider_runs} == {
        name for name in P36_MEASURED_ANALYST_ROLE_ORDER if name != RISK_ROLE
    }


def test_the_timeout_record_leaves_the_report_exactly_as_it_was() -> None:
    """Section 9. The ruling changed what is MEASURED, not what is reported."""

    measured = _measured_summary(_MeasuredRunProvider(raise_timeout=True))
    plain = _measured_summary(_MeasuredRunProvider(raise_timeout=True), measure_live_run=False)

    assert _carrier(measured) is not None
    assert _carrier(plain) is None
    assert measured.run_status == plain.run_status
    assert measured.final_synthesis_markdown == plain.final_synthesis_markdown
    assert measured.deterministic_figures == plain.deterministic_figures
    assert [
        (role.role_name, role.role_status, role.analysis_status, role.live_report_markdown, role.warning_codes)
        for role in measured.role_summaries
    ] == [
        (role.role_name, role.role_status, role.analysis_status, role.live_report_markdown, role.warning_codes)
        for role in plain.role_summaries
    ]
    assert measured.tool_run_artifact is not None
    assert plain.tool_run_artifact is not None
    # The static record is frozen whether or not measurement is on -- it is
    # provider health metadata, and only the attempt index it carries is private.
    assert [
        (run.role_name, run.status, run.provider, run.model, run.tokens_in, run.estimated_cost)
        for run in measured.tool_run_artifact.provider_runs
    ] == [
        (run.role_name, run.status, run.provider, run.model, run.tokens_in, run.estimated_cost)
        for run in plain.tool_run_artifact.provider_runs
    ]
    assert all(run.attempt_index is None for run in plain.tool_run_artifact.provider_runs)


def test_the_static_record_is_unreachable_from_a_non_timeout_failure() -> None:
    """Section 4.4 option B. Authorized for the pre-response timeout ONLY.

    A synthesized run is a claim that a provider call happened with these
    properties. Reaching for it on any other failure would let the artifact assert
    calls whose shape the backend was guessing at.
    """

    turn = runner._AnalystProviderTurn(request=_timeout_request(), response_payload=None)
    _store, recorder = _measurement_store_and_recorder()
    runs: list = []

    # The path every other exception site uses cannot synthesize anything.
    assert turn.freeze_note_attempt(runs, recorder, RISK_ROLE) is None
    assert runs == []

    # An already-frozen turn cannot mint a second record for one provider call.
    frozen_turn = runner._AnalystProviderTurn(request=_timeout_request(), response_payload=None)
    assert frozen_turn.freeze_timeout(runs, recorder, RISK_ROLE) is not None
    assert len(runs) == 1
    assert frozen_turn.freeze_timeout(runs, recorder, RISK_ROLE) is None
    assert len(runs) == 1

    # A turn that DID receive a response freezes that response, not a stand-in.
    responded = runner._AnalystProviderTurn(
        request=_timeout_request(),
        response_payload={
            "role_name": RISK_ROLE,
            "provider": "p36-measure-fake",
            "model": "p36-measure-model",
            "prompt_version": "p36-role-analysis-v2",
            "status": "ok",
            "is_mock": True,
            "tokens_in": 11,
        },
    )
    responded.freeze_timeout(runs, recorder, RISK_ROLE)
    assert runs[-1].status == "ok"
    assert runs[-1].tokens_in == 11


def test_a_truncated_response_is_incomplete_not_unavailable() -> None:
    """Section 11.4/11.17."""

    summary = _measured_summary(_MeasuredRunProvider(finish_reason="length"))
    carrier = _carrier(summary)

    assert carrier is not None
    role = next(item for item in carrier.roles if item.role_name == DISPATCHING_ROLE)
    assert role.attempts[0].outcome_code == "note_incomplete_response"
    assert role.attempts[0].outcome_code not in P36_MEASUREMENT_RUN_HEALTH_OUTCOME_CODES
    _assert_risk_made_no_attempt(carrier)


def test_invalid_and_safety_outcomes_are_their_own_populations() -> None:
    """Section 11.17. Neither may be merged into provider health or accepted yield."""

    assert not (P36_MEASUREMENT_INVALID_RESPONSE_OUTCOME_CODES & P36_MEASUREMENT_RUN_HEALTH_OUTCOME_CODES)
    assert not (P36_MEASUREMENT_INVALID_RESPONSE_OUTCOME_CODES & P36_MEASUREMENT_STRUCTURAL_OUTCOME_CODES)
    assert "accepted" not in P36_MEASUREMENT_INVALID_RESPONSE_OUTCOME_CODES
    assert p36_measurement_provider_status_code("invalid_response") == "invalid_response"
    assert p36_measurement_provider_status_code("safety_validation_failed") == "safety_validation_failed"
    # An unrecognised status lands on the residual rather than being guessed into
    # a measured population.
    assert p36_measurement_provider_status_code("something_new") == "failed"


def test_an_invalid_or_safety_outcome_cannot_be_read_as_model_omission() -> None:
    """Section 11.17. The eligible-minus-selected value exists on these outcomes
    but the outcome class, not the arithmetic, decides what it may be called.
    """

    attempt = SavedP36AttemptMeasurementRead(
        **_attempt_payload(
            outcome_code="safety_validation_failed",
            model_reference_submitted_occurrence_count=0,
            model_reference_submitted_distinct_count=0,
            model_reference_selected_eligible_distinct_count=0,
            model_reference_resolved_occurrence_count=0,
            model_reference_resolved_distinct_count=0,
            model_reference_consumed_distinct_count=0,
            model_reference_omitted_distinct_count=4,
        )
    )

    assert attempt.outcome_code in P36_MEASUREMENT_INVALID_RESPONSE_OUTCOME_CODES
    assert attempt.model_reference_consumed_distinct_count == 0


def test_a_precondition_role_freezes_no_attempt_and_no_fact_contract_cause() -> None:
    """Section 11.5. A structural precondition is not model behaviour."""

    for code in sorted(P36_MEASUREMENT_STRUCTURAL_OUTCOME_CODES):
        role = SavedP36RoleMeasurementRead(**_role_payload(RISK_ROLE, final_outcome_code=code))
        assert role.attempts == ()
        assert role.final_attempt_index is None
        assert role.final_model_reference_consumed_count == 0


def test_a_role_with_no_attempts_cannot_claim_a_model_outcome() -> None:
    """Section 11.5. Without a dispatch there is no model behaviour to report."""

    with pytest.raises(ValidationError) as error:
        SavedP36RoleMeasurementRead(**_role_payload(RISK_ROLE, final_outcome_code="note_unparseable"))

    assert "structural precondition" in str(error.value)


# --- 6, 7: causes and counter invariants ------------------------------------


@pytest.mark.parametrize(
    "cause",
    (
        "malformed",
        "unknown",
        "unauthorized",
        "duplicate_within_atom",
        "multiply_resolved",
        "unavailable_after_offer",
        "unsubstituted",
    ),
)
def test_every_fact_contract_cause_freezes_independently(cause: str) -> None:
    """Section 11.6."""

    attempt = SavedP36AttemptMeasurementRead(
        **_attempt_payload(
            outcome_code="note_fact_contract",
            model_reference_consumed_distinct_count=0,
            fact_contract_failure_counts=({"cause": cause, "count": 1},),
        )
    )

    assert attempt.fact_contract_failure_counts[0].cause == cause


def test_duplicate_causes_and_zero_counts_fail_closed() -> None:
    """Section 11.6."""

    with pytest.raises(ValidationError):
        SavedP36AttemptMeasurementRead(
            **_attempt_payload(
                outcome_code="note_fact_contract",
                model_reference_consumed_distinct_count=0,
                fact_contract_failure_counts=(
                    {"cause": "malformed", "count": 1},
                    {"cause": "malformed", "count": 2},
                ),
            )
        )
    with pytest.raises(ValidationError):
        SavedP36AttemptMeasurementRead(
            **_attempt_payload(
                outcome_code="note_fact_contract",
                model_reference_consumed_distinct_count=0,
                fact_contract_failure_counts=({"cause": "malformed", "count": 0},),
            )
        )


def test_a_cause_is_attributed_never_inferred_from_the_outcome() -> None:
    """Section 11.6. A code with no cause records only that something about facts
    failed; a cause on another code attributes a failure that did not happen.
    """

    with pytest.raises(ValidationError) as missing:
        SavedP36AttemptMeasurementRead(
            **_attempt_payload(outcome_code="note_fact_contract", model_reference_consumed_distinct_count=0)
        )
    with pytest.raises(ValidationError) as spurious:
        SavedP36AttemptMeasurementRead(
            **_attempt_payload(fact_contract_failure_counts=({"cause": "malformed", "count": 1},))
        )

    assert "at least one attributed cause" in str(missing.value)
    assert "only valid for note_fact_contract" in str(spurious.value)


@pytest.mark.parametrize(
    ("overrides", "reason"),
    (
        ({"model_reference_submitted_distinct_count": 3}, "submitted distinct exceeds submitted occurrences"),
        (
            {"model_reference_selected_eligible_distinct_count": 3, "model_reference_omitted_distinct_count": 1},
            "selected eligible distinct exceeds submitted distinct",
        ),
        (
            {
                "model_reference_eligible_count": 1,
                "model_reference_omitted_distinct_count": 0,
                "model_reference_consumed_distinct_count": 1,
            },
            "selected eligible distinct exceeds the offered eligible set",
        ),
        ({"model_reference_resolved_occurrence_count": 3}, "resolved occurrences exceed submitted occurrences"),
        (
            {"model_reference_submitted_occurrence_count": 5, "model_reference_submitted_distinct_count": 1,
             "model_reference_selected_eligible_distinct_count": 1, "model_reference_omitted_distinct_count": 3,
             "model_reference_resolved_occurrence_count": 2, "model_reference_resolved_distinct_count": 2,
             "model_reference_consumed_distinct_count": 1},
            "resolved distinct exceeds submitted distinct",
        ),
        (
            {"model_reference_selected_eligible_distinct_count": 1, "model_reference_omitted_distinct_count": 3,
             "model_reference_resolved_distinct_count": 2, "model_reference_consumed_distinct_count": 1},
            "resolved distinct exceeds selected eligible distinct",
        ),
        (
            {"model_reference_resolved_distinct_count": 1, "model_reference_consumed_distinct_count": 2},
            "consumed distinct exceeds resolved distinct",
        ),
        (
            {"model_reference_omitted_distinct_count": 1},
            "omitted distinct does not equal eligible minus selected eligible",
        ),
    ),
)
def test_each_cross_count_invariant_fails_independently(overrides: dict, reason: str) -> None:
    """Section 11.7."""

    with pytest.raises(ValidationError) as error:
        SavedP36AttemptMeasurementRead(**_attempt_payload(**overrides))

    assert reason in str(error.value)


def test_a_selected_but_rejected_reference_is_not_counted_as_omitted() -> None:
    """Section 11.7. Omitted means the model did not select it. A reference that
    was selected and then failed resolution or whole-note acceptance stays
    selected -- calling it omitted would charge the model for a backend rejection.
    """

    counts = p36_reference_counts(
        eligible_refs=frozenset({"C1I1F1", "C1I1F2", "C2I1F1"}),
        submitted_refs=("C1I1F1", "C1I1F1", "C9I9F9"),
        resolved_refs=frozenset(),
        accepted=False,
    )

    assert counts.selected_eligible_distinct == 1
    assert counts.omitted_distinct == 2
    assert counts.resolved_distinct == 0
    assert counts.consumed_distinct == 0
    # The unknown alias is submitted but never eligible, so it cannot raise
    # selection and cannot lower omission.
    assert counts.submitted_distinct == 2


def test_only_an_accepted_attempt_consumes_a_reference() -> None:
    """Section 11.7. Consumption is defined against the accepted composition."""

    rejected = p36_reference_counts(
        eligible_refs=frozenset({"C1I1F1"}),
        submitted_refs=("C1I1F1",),
        resolved_refs=frozenset({"C1I1F1"}),
        accepted=False,
    )
    accepted = dataclasses.replace(rejected, consumed_distinct=1)

    assert rejected.consumed_distinct == 0
    assert accepted.consumed_distinct == 1
    with pytest.raises(ValidationError) as error:
        SavedP36AttemptMeasurementRead(
            **_attempt_payload(outcome_code="note_verify_form", model_reference_consumed_distinct_count=1)
        )
    assert "only an accepted attempt can consume" in str(error.value)


def test_the_funnel_is_observed_from_the_real_offer_and_accepted_composition() -> None:
    """Section 11.2/11.7. The counts come from the same offered set, resolver and
    accepted composition the run used, not from an approximation of them.
    """

    results = n4._risk_results()
    offered = n4._offered(results)
    atoms = n4._accepted_risk_atoms(offered)
    resolved, cause = runner.n4_validate_atom_fact_contract(RISK_ROLE, atoms, results, offered)
    markdown = runner._compose_n4_analyst_section(RISK_ROLE, atoms, results)
    note = AnalystNote(observation=(), why_it_matters=(), what_to_verify=(), atoms=atoms)

    counts = runner._n4_attempt_reference_counts(RISK_ROLE, results, note, accepted=True)

    assert cause is None
    assert runner.n4_fact_consumption_cause(RISK_ROLE, atoms, resolved or {}, markdown) is None
    assert counts is not None
    assert counts.eligible == len(offered)
    assert counts.submitted_occurrence == 1
    assert counts.selected_eligible_distinct == 1
    assert counts.resolved_distinct == 1
    assert counts.consumed_distinct == 1
    assert counts.omitted_distinct == len(offered) - 1


def test_the_role_outcome_mapper_reads_the_conclusion_the_report_carries() -> None:
    """Section 11.5. A structural precondition freezes no provider attempt and no
    false fact-contract cause; a run-health ending keeps its specific code instead
    of collapsing into a generic unavailable.
    """

    deterministic = foundation._k3_deterministic_role(RISK_ROLE)
    precondition = runner._k3_note_withheld(
        deterministic,
        runner.ANALYST_NOTE_STRUCTURE_FLAG,
        analyst_note_failure_code="fact_namespace_not_addressable",
    )

    assert runner._p36_measurement_role_outcome_code(runner._k3_no_evidence(deterministic)) == "no_evidence"
    assert runner._p36_measurement_role_outcome_code(precondition) == "fact_namespace_not_addressable"
    assert precondition.fact_contract_failure_counts == ()
    assert (
        runner._p36_measurement_role_outcome_code(runner._live_provider_fallback(deterministic, "rate_limited"))
        == "rate_limited"
    )
    assert (
        runner._p36_measurement_role_outcome_code(runner._live_provider_fallback(deterministic, "unavailable"))
        == "provider_unavailable"
    )
    assert (
        runner._p36_measurement_role_outcome_code(runner._live_provider_fallback(deterministic, "safety_fallback"))
        == "failed"
    )
    assert runner._p36_measurement_role_outcome_code(runner._k3_incomplete_response(deterministic)) == (
        "note_incomplete_response"
    )
    # A section-gate stop is a safety observation, not a content-contract failure.
    assert runner._p36_measurement_role_outcome_code(
        runner._k3_note_withheld(deterministic, runner.ANALYST_NOTE_STRUCTURE_FLAG)
    ) == "safety_validation_failed"


# --- 8, 9, 10: fail-closed structure ----------------------------------------


def test_unknown_outcomes_roles_versions_and_extra_fields_fail_closed() -> None:
    """Section 11.8. An unknown code is never mapped to a generic fallback."""

    with pytest.raises(ValidationError):
        SavedP36AttemptMeasurementRead(**_attempt_payload(outcome_code="mostly_fine"))
    with pytest.raises(ValidationError):
        SavedP36RoleMeasurementRead(**_role_payload("portfolio_manager_agent"))
    with pytest.raises(ValidationError):
        SavedP36LiveRunMeasurementRead(**_carrier_payload(), contract_version="p36_live_run_measurement_v2")
    with pytest.raises(ValidationError):
        SavedP36AttemptMeasurementRead(**_attempt_payload(), thirteen_family_counts=())


@pytest.mark.parametrize(
    "roles",
    (
        tuple(_role_payload(name) for name in P36_MEASURED_ANALYST_ROLE_ORDER[:3]),
        tuple(_role_payload(name) for name in reversed(P36_MEASURED_ANALYST_ROLE_ORDER)),
        tuple(_role_payload(name) for name in (*P36_MEASURED_ANALYST_ROLE_ORDER, RISK_ROLE)),
        tuple(_role_payload(RISK_ROLE) for _ in P36_MEASURED_ANALYST_ROLE_ORDER),
    ),
)
def test_missing_duplicate_extra_or_reordered_roles_fail_closed(roles: tuple[dict, ...]) -> None:
    """Section 11.9. Failing beats repairing: a repaired carrier reads exactly like
    a complete one and describes a run that did not happen.
    """

    with pytest.raises(ValidationError) as error:
        SavedP36LiveRunMeasurementRead(**_carrier_payload(roles=roles))

    assert "four measured roles in reviewed order" in str(error.value)


def test_duplicate_attempt_indices_and_broken_pointers_fail_closed() -> None:
    """Section 11.10."""

    with pytest.raises(ValidationError) as duplicate:
        SavedP36RoleMeasurementRead(
            **_role_payload(
                RISK_ROLE,
                final_outcome_code="accepted",
                final_attempt_index=0,
                final_model_reference_consumed_count=2,
                final_role_section_figure_count=2,
                attempts=(
                    _attempt_payload(attempt_index=0, role_attempt_number=1),
                    _attempt_payload(attempt_index=0, role_attempt_number=2),
                ),
            )
        )
    with pytest.raises(ValidationError) as noncontiguous:
        SavedP36RoleMeasurementRead(
            **_role_payload(
                RISK_ROLE,
                final_outcome_code="accepted",
                final_attempt_index=1,
                final_model_reference_consumed_count=2,
                final_role_section_figure_count=2,
                attempts=(
                    _attempt_payload(attempt_index=0, role_attempt_number=1),
                    _attempt_payload(attempt_index=1, role_attempt_number=3),
                ),
            )
        )
    with pytest.raises(ValidationError) as pointer:
        SavedP36RoleMeasurementRead(
            **_role_payload(
                RISK_ROLE,
                final_outcome_code="accepted",
                final_attempt_index=7,
                final_model_reference_consumed_count=2,
                final_role_section_figure_count=2,
                attempts=(_attempt_payload(attempt_index=0, role_attempt_number=1),),
            )
        )

    assert "attempt indices repeat within one role" in str(duplicate.value)
    assert "not contiguous from one" in str(noncontiguous.value)
    assert "matches no attempt of this role" in str(pointer.value)


def test_an_accepted_role_must_agree_with_its_accepted_attempt() -> None:
    """Section 11.10."""

    with pytest.raises(ValidationError) as error:
        SavedP36RoleMeasurementRead(
            **_role_payload(
                RISK_ROLE,
                final_outcome_code="accepted",
                final_attempt_index=0,
                final_model_reference_consumed_count=1,
                final_role_section_figure_count=1,
                attempts=(_attempt_payload(attempt_index=0, role_attempt_number=1),),
            )
        )

    assert "final consumed count does not match" in str(error.value)


def test_attempt_indices_repeat_across_roles_fail_closed() -> None:
    """Section 11.10. Uniqueness is artifact-wide, not per role."""

    roles = []
    for index, name in enumerate(P36_MEASURED_ANALYST_ROLE_ORDER):
        roles.append(
            _role_payload(
                name,
                final_outcome_code="note_unparseable",
                final_attempt_index=0,
                attempts=(_attempt_payload(attempt_index=0, role_attempt_number=1,
                                           outcome_code="note_unparseable",
                                           model_reference_consumed_distinct_count=0),),
            )
        )

    with pytest.raises(ValidationError) as error:
        SavedP36LiveRunMeasurementRead(**_carrier_payload(roles=tuple(roles)))

    assert "repeat across roles" in str(error.value)


def _provider_run(role_name: str, attempt_index: int | None) -> SavedToolMediatedProviderRunRead:
    return SavedToolMediatedProviderRunRead(
        role_name=role_name,
        provider="p36-measure-fake",
        model="p36-measure-model",
        prompt_version="p36-role-analysis-v2",
        status="ok",
        is_mock=True,
        attempt_index=attempt_index,
    )


def test_a_missing_or_dangling_provider_run_join_fails_closed() -> None:
    """Section 11.10. The opaque integer is the ONLY join key, so a dangling one
    on either side is unrepairable -- nothing else in the artifact carries attempt
    identity.
    """

    carrier = SavedP36LiveRunMeasurementRead(
        **_carrier_payload(
            roles=(
                _role_payload(
                    RISK_ROLE,
                    final_outcome_code="note_unparseable",
                    final_attempt_index=0,
                    attempts=(
                        _attempt_payload(
                            attempt_index=0,
                            role_attempt_number=1,
                            outcome_code="note_unparseable",
                            model_reference_consumed_distinct_count=0,
                        ),
                    ),
                ),
                *(_role_payload(name) for name in P36_MEASURED_ANALYST_ROLE_ORDER[1:]),
            )
        )
    )

    validate_p36_measurement_attempt_joins(carrier, (_provider_run(RISK_ROLE, 0),))
    # A calculation turn is an analyst provider run with no attempt. It joins to
    # nothing by design and coexists with the run that does carry the attempt.
    validate_p36_measurement_attempt_joins(
        carrier, (_provider_run(RISK_ROLE, None), _provider_run(RISK_ROLE, 0))
    )
    with pytest.raises(ValidationError) as wrong_role:
        validate_p36_measurement_attempt_joins(carrier, (_provider_run("technical_analyst", 0),))
    with pytest.raises(ValidationError) as duplicate:
        validate_p36_measurement_attempt_joins(
            carrier, (_provider_run(RISK_ROLE, 0), _provider_run(RISK_ROLE, 0))
        )
    with pytest.raises(ValidationError) as dangling:
        validate_p36_measurement_attempt_joins(None, (_provider_run(RISK_ROLE, 0),))
    # THE OTHER DIRECTION: an attempt no provider run claims. Checking only
    # run-to-attempt would have let this through, and it is the more dangerous of
    # the two -- a measured attempt with no frozen provider run behind it.
    with pytest.raises(ValidationError) as unclaimed:
        validate_p36_measurement_attempt_joins(carrier, (_provider_run(RISK_ROLE, None),))
    with pytest.raises(ValidationError) as no_runs:
        validate_p36_measurement_attempt_joins(carrier, ())

    assert "matches no attempt of its own role" in str(wrong_role.value)
    assert "two provider runs claim one attempt index" in str(duplicate.value)
    assert "no carrier attached" in str(dangling.value)
    assert "not joined by exactly one provider run" in str(unclaimed.value)
    assert "not joined by exactly one provider run" in str(no_runs.value)


def test_a_pm_provider_run_may_stay_outside_the_carrier() -> None:
    """Section 3. PM synthesis is not model-reference yield."""

    carrier = SavedP36LiveRunMeasurementRead(**_carrier_payload())

    validate_p36_measurement_attempt_joins(carrier, (_provider_run("portfolio_manager_agent", None),))


# --- 11, 16, 18: floor and held aggregate -----------------------------------


def test_the_floor_is_a_frozen_witness_checked_without_recomputation(monkeypatch) -> None:
    """Section 11.11. The equality is checked, never recalculated."""

    summary = _measured_summary(_MeasuredRunProvider())
    carrier = _carrier(summary)
    payload = summary.model_dump(mode="python")

    assert carrier is not None
    assert summary.deterministic_figures is not None
    assert carrier.floor_eligible_figure_count == summary.deterministic_figures.figure_row_count

    def _must_not_recompute(*args, **kwargs):
        raise AssertionError("carrier validation must not recompute figures")

    monkeypatch.setattr(
        "app.services.agent_team.auditing.live_report_gates.p36_deterministic_figures_markdown",
        _must_not_recompute,
        raising=False,
    )
    assert SavedAgentTeamSummaryRead(**payload).deterministic_figures is not None

    # The carrier's floor is moved, not the figures: the figures have their own
    # DFIG invariants, and a test that trips those proves nothing about this one.
    payload["tool_run_artifact"]["live_run_measurement"] = {
        **payload["tool_run_artifact"]["live_run_measurement"],
        "floor_eligible_figure_count": carrier.floor_eligible_figure_count + 1,
    }
    with pytest.raises(ValidationError) as error:
        SavedAgentTeamSummaryRead(**payload)
    assert "measurement floor does not match the frozen figure row count" in str(error.value)


def test_a_carrier_without_frozen_figures_fails_closed() -> None:
    """Section 11.11."""

    summary = _measured_summary(_MeasuredRunProvider())
    payload = summary.model_dump(mode="python")
    payload["deterministic_figures"] = None

    with pytest.raises(ValidationError) as error:
        SavedAgentTeamSummaryRead(**payload)

    assert "requires the frozen calculated figures" in str(error.value)


def test_the_thirteen_family_aggregate_is_absent_from_v1() -> None:
    """Section 11.16/11.18. Held for privacy review; the metric is NOT MEASURED,
    and no role or calculation floor breakdown may be derived at readback.
    """

    summary = _measured_summary(_MeasuredRunProvider())
    carrier = _carrier(summary)

    assert carrier is not None
    fields = set(SavedP36AttemptMeasurementRead.model_fields) | set(SavedP36RoleMeasurementRead.model_fields)
    fields |= set(SavedP36LiveRunMeasurementRead.model_fields)
    for held in ("family", "macro_series_label", "event_date", "breakdown", "by_role", "by_calculation"):
        assert not any(held in name for name in fields)
    assert set(SavedP36LiveRunMeasurementRead.model_fields) == {
        "contract_version",
        "floor_eligible_figure_count",
        "roles",
    }


# --- 12: projection boundary ------------------------------------------------


def test_no_reader_projection_carries_the_carrier_or_an_attempt_index() -> None:
    """Section 11.12. Excluded BY CONSTRUCTION: the reader-facing model has no
    field to carry it, so exclusion cannot be undone by a payload.
    """

    from app.api.routes import reports as report_routes
    from tests.services.reports.test_normalized_event_carrier import _artifact

    evidence = foundation._public_calculation_evidence(include_eod=True)
    assert evidence.public_evidence is not None
    summary = _measured_summary(_MeasuredRunProvider())
    internal = _artifact(evidence.public_evidence).model_copy(update={"agent_summary": summary})
    internal_bytes_before = internal.model_dump_json()

    api = report_routes._api_saved_review_artifact_projection(internal)
    rendered = api.model_dump_json()

    # The internal artifact still holds it; the projection simply has nowhere to
    # put it, so exclusion cannot be undone by a payload.
    assert "live_run_measurement" in internal_bytes_before
    assert internal.model_dump_json() == internal_bytes_before
    assert not hasattr(api.agent_summary, "tool_run_artifact")
    for token in ("live_run_measurement", "attempt_index", "p36_live_run_measurement", "role_attempt_number"):
        assert token not in rendered


def test_no_prompt_or_provider_request_carries_measurement_fields() -> None:
    """Section 11.12. The carrier never enters a prompt or provider request."""

    provider = _MeasuredRunProvider()
    _measured_summary(provider)

    for call in provider.calls:
        rendered = json.dumps([message.content for message in call.messages])
        for token in ("live_run_measurement", "attempt_index", "role_attempt_number", "p36_live_run_measurement"):
            assert token not in rendered


# --- 13: error containment --------------------------------------------------


def _error_surfaces(error: ValidationError) -> str:
    return " ".join((str(error), repr(error.errors(include_input=True)), error.json(include_input=True)))


def test_carrier_validation_errors_echo_no_input_at_any_boundary() -> None:
    """Section 11.13. A private structure that leaks its contents on every failure
    path is not private; the failure path is the one a reader sees most often.
    """

    invalid_attempt = _attempt_payload(
        attempt_index=4242,
        outcome_code="note_verify_form",
        model_reference_eligible_count=1717,
        model_reference_omitted_distinct_count=1717,
    )
    with pytest.raises(ValidationError) as direct:
        SavedP36AttemptMeasurementRead(**invalid_attempt)
    with pytest.raises(ValidationError) as nested:
        SavedP36RoleMeasurementRead(
            **_role_payload(
                RISK_ROLE,
                final_outcome_code="note_verify_form",
                final_attempt_index=4242,
                attempts=(invalid_attempt,),
            )
        )

    for error in (direct, nested):
        surfaces = _error_surfaces(error.value)
        for leaked in ("4242", "1717", "note_verify_form", RISK_ROLE):
            assert leaked not in surfaces


def test_a_carrier_failure_survives_every_owning_frozen_boundary() -> None:
    """Section 11.13. The whole point is the OWNING boundaries: an inner structure
    that redacts itself and an outer one that re-echoes it is not redacted.
    """

    summary = _measured_summary(_MeasuredRunProvider())
    payload = summary.model_dump(mode="python")
    artifact_payload = payload["tool_run_artifact"]
    artifact_payload["live_run_measurement"]["roles"][0]["attempts"] = (
        _attempt_payload(attempt_index=4242, model_reference_omitted_distinct_count=99),
    )

    with pytest.raises(ValidationError) as summary_error:
        SavedAgentTeamSummaryRead(**payload)

    surfaces = _error_surfaces(summary_error.value)
    assert "p36 live-run measurement carrier" in surfaces
    for leaked in ("4242", "99"):
        assert leaked not in surfaces


def test_a_carrier_failure_survives_the_create_request_and_saved_artifact_boundaries() -> None:
    """Section 11.13. The create request and the saved artifact each own their own
    error path, and each of them would otherwise re-echo or relabel the failure.
    """

    summary = _measured_summary(_MeasuredRunProvider())
    payload = summary.model_dump(mode="python")
    payload["tool_run_artifact"]["live_run_measurement"]["roles"][0]["attempts"] = (
        _attempt_payload(attempt_index=4242, model_reference_omitted_distinct_count=99),
    )

    with pytest.raises(ValidationError) as create_error:
        SavedReviewArtifactCreateRequest(
            source_kind="agent_team_run",
            source_reference="agent_team_run:synthetic",
            title="synthetic",
            agent_summary=payload,
        )

    surfaces = _error_surfaces(create_error.value)
    assert "p36 live-run measurement carrier" in surfaces
    for leaked in ("4242", "99"):
        assert leaked not in surfaces


def test_a_carrier_failure_beside_event_identities_stays_a_carrier_failure() -> None:
    """Section 11.13. Error containment preserves the FAILING BOUNDARY'S IDENTITY.
    Relabelling this as a normalized-event identity failure would send the reader
    to the wrong module and destroy the evidence needed to find the real cause --
    the exact reclassification DFIG 3.1 had to undo once already.
    """

    summary = _measured_summary(_MeasuredRunProvider())
    payload = summary.model_dump(mode="python")
    artifact_payload = payload["tool_run_artifact"]
    assert "evslot_" in json.dumps(artifact_payload, default=str), "fixture no longer carries event identities"
    artifact_payload["live_run_measurement"]["roles"][0]["attempts"] = (
        _attempt_payload(attempt_index=4242, model_reference_omitted_distinct_count=99),
    )

    with pytest.raises(ValidationError) as error:
        SavedAgentTeamSummaryRead(**payload)

    surfaces = _error_surfaces(error.value)
    assert "p36 live-run measurement carrier" in surfaces
    assert "normalized event identity validation failed" not in surfaces
    assert "evslot_" not in surfaces


# --- 14, 19, 20: runtime non-influence and survival --------------------------


def test_readback_reruns_no_calculation_provider_or_measurement(monkeypatch) -> None:
    """Section 11.14. Readback copies the frozen carrier and computes nothing."""

    provider = _MeasuredRunProvider()
    summary = _measured_summary(provider)
    payload = summary.model_dump(mode="python")
    calls_before_readback = len(provider.calls)

    def _must_not_run(*args, **kwargs):
        raise AssertionError("readback must not rerun frozen work")

    monkeypatch.setattr(
        "app.services.agent_team.orchestration.live_run_measurement.p36_build_live_run_measurement",
        _must_not_run,
    )
    monkeypatch.setattr(runner, "n4_offered_facts", _must_not_run)
    monkeypatch.setattr(runner, "n4_role_request_alias_registry", _must_not_run)
    monkeypatch.setattr(runner, "_compose_n4_analyst_section", _must_not_run)
    monkeypatch.setattr("app.services.agent_team.tools.calculations._calc_cash_impact", _must_not_run)

    reread = SavedAgentTeamSummaryRead(**payload)

    assert len(provider.calls) == calls_before_readback
    assert reread.tool_run_artifact is not None
    assert reread.tool_run_artifact.live_run_measurement == _carrier(summary)


@pytest.mark.parametrize("entry_point", ("_allocate_attempt_index", "_append_attempt", "_record_role_outcome"))
def test_no_recorder_entry_point_can_raise_into_the_bounded_loop(monkeypatch, entry_point: str) -> None:
    """Section 9 F1. Instrumentation that can raise is instrumentation that can
    change the run: the loop would take an exception handler it would not otherwise
    take, and a measured run would end differently from an unmeasured one. The
    containment lives in the three entry points, not at the call sites -- a
    call-site guard is correct until the next call site is added without one.
    """

    reference_provider = _MeasuredRunProvider()
    reference = _measured_summary(reference_provider, measure_live_run=False)

    def _explode(*args, **kwargs):
        raise RuntimeError("synthetic instrumentation defect")

    monkeypatch.setattr(f"app.services.agent_team.orchestration.live_run_measurement.{entry_point}", _explode)
    measured_provider = _MeasuredRunProvider()
    measured = _measured_summary(measured_provider)

    def _requests(provider: _MeasuredRunProvider) -> list:
        return [
            (call.role_name, call.prompt_version, call.max_tokens, [item.content for item in call.messages])
            for call in provider.calls
        ]

    assert _carrier(measured) is None
    assert _requests(measured_provider) == _requests(reference_provider)
    assert measured.run_status == reference.run_status
    assert measured.final_synthesis_markdown == reference.final_synthesis_markdown
    assert measured.deterministic_figures == reference.deterministic_figures
    assert [
        (role.role_name, role.role_status, role.analysis_status, role.live_report_markdown)
        for role in measured.role_summaries
    ] == [
        (role.role_name, role.role_status, role.analysis_status, role.live_report_markdown)
        for role in reference.role_summaries
    ]
    assert measured.tool_run_artifact is not None
    assert reference.tool_run_artifact is not None
    assert measured.tool_run_artifact.model_dump(mode="json") == reference.tool_run_artifact.model_dump(mode="json")


def test_a_failing_entry_point_disables_measurement_without_a_raise() -> None:
    """Section 9 F1, at the unit. Swallow, self-disable, never propagate."""

    store, recorder = _measurement_store_and_recorder()

    def _explode(*args, **kwargs):
        raise RuntimeError("synthetic instrumentation defect")

    original = live_run_measurement._allocate_attempt_index
    live_run_measurement._allocate_attempt_index = _explode
    try:
        assert recorder.begin_attempt(RISK_ROLE) is None
    finally:
        live_run_measurement._allocate_attempt_index = original

    # Disabled, and it stays disabled: later writes succeed at the call site and
    # still produce no carrier, so a run cannot be half-measured.
    for role_name in P36_MEASURED_ANALYST_ROLE_ORDER:
        recorder.record_role_outcome(role_name, outcome_code="no_evidence")
    assert p36_build_live_run_measurement(store, floor_eligible_figure_count=0) is None


def test_a_calculation_turn_rewrites_no_frozen_provider_run() -> None:
    """Section 9 F2. The index is allocated only once the turn is known to be
    note-evaluating, so the run carries its final value at construction. The
    absence of a writeback is easier to verify than its correctness.
    """

    summary = _measured_summary(_MeasuredRunProvider())
    carrier = _carrier(summary)

    assert carrier is not None
    assert summary.tool_run_artifact is not None
    role_runs = [run for run in summary.tool_run_artifact.provider_runs if run.role_name == DISPATCHING_ROLE]
    role = next(item for item in carrier.roles if item.role_name == DISPATCHING_ROLE)
    assert [run.attempt_index for run in role_runs] == [None, role.attempts[0].attempt_index]
    _assert_risk_made_no_attempt(carrier)
    # The writeback helper is gone, and the turn freezes ONCE: a second freeze on
    # the same turn cannot re-stamp a record that was already written.
    assert not hasattr(runner, "_release_calculation_turn_attempt")
    _store, recorder = _measurement_store_and_recorder()
    turn = runner._AnalystProviderTurn(
        response_payload={
            "role_name": RISK_ROLE,
            "provider": "p36-measure-fake",
            "model": "p36-measure-model",
            "prompt_version": "p36-role-analysis-v2",
            "status": "ok",
            "is_mock": True,
        },
        request=None,
    )
    frozen_runs: list = []
    turn.freeze_calculation_turn(frozen_runs)
    assert turn.freeze_note_attempt(frozen_runs, recorder, RISK_ROLE) is None
    assert len(frozen_runs) == 1
    assert frozen_runs[0].attempt_index is None


def test_assembly_lives_on_an_object_the_loops_never_hold() -> None:
    """Section 9 F5. The loops receive four write closures. Python has no true
    privacy and a closure cell can still be walked, but reaching measured content
    from inside a loop cannot happen by accident or by a plausible refactor.
    """

    store, recorder = _measurement_store_and_recorder()

    assert not hasattr(recorder, "_state")
    assert all(callable(getattr(recorder, slot)) for slot in P36LiveRunMeasurementRecorder.__slots__)
    assert not any(isinstance(getattr(recorder, slot, None), P36LiveRunMeasurementStore)
                   for slot in P36LiveRunMeasurementRecorder.__slots__)
    # The loops are handed the recorder, never the store.
    signature = inspect.signature(runner._run_p36_risk_loop).parameters["measurement"]
    assert signature.annotation == "P36LiveRunMeasurementRecorder | None"


def test_an_accepted_attempt_whose_funnel_narrows_is_rejected() -> None:
    """Section 9 F4. Acceptance is TOTAL: the gates required every submitted
    occurrence to resolve exactly once and every resolved reference to be consumed
    exactly once. An accepted row with submitted > resolved is not a model that did
    slightly worse -- it is counters and composition disagreeing about one attempt,
    and frozen it would later read as a yield below one.
    """

    with pytest.raises(ValidationError) as unresolved_occurrence:
        SavedP36AttemptMeasurementRead(
            **_attempt_payload(
                model_reference_submitted_occurrence_count=3,
                model_reference_resolved_occurrence_count=2,
            )
        )
    with pytest.raises(ValidationError) as unresolved_distinct:
        SavedP36AttemptMeasurementRead(
            **_attempt_payload(
                model_reference_resolved_distinct_count=1,
                model_reference_consumed_distinct_count=1,
            )
        )
    with pytest.raises(ValidationError) as unconsumed:
        SavedP36AttemptMeasurementRead(**_attempt_payload(model_reference_consumed_distinct_count=1))
    with pytest.raises(ValidationError) as unselected:
        SavedP36AttemptMeasurementRead(
            **_attempt_payload(
                model_reference_selected_eligible_distinct_count=1,
                model_reference_omitted_distinct_count=3,
            )
        )

    assert "resolves every submitted occurrence" in str(unresolved_occurrence.value)
    assert "resolves every submitted reference" in str(unresolved_distinct.value)
    assert "consumes every resolved reference" in str(unconsumed.value)
    # selected == submitted is the third equality the ruling names. It needs no
    # check of its own: the general inequalities catch a mismatch first, which is
    # why the schema deliberately does not carry a fourth, unreachable guard.
    assert "resolved distinct exceeds selected eligible distinct" in str(unselected.value)


def test_the_recorder_exposes_no_way_to_read_what_was_measured() -> None:
    """Section 11.19. Non-influence is enforced by SHAPE, not by discipline: a
    per-attempt yield that could be read is a retry heuristic waiting to happen,
    and re-ask behaviour that depends on model content breaks the anti-bias
    invariant the loops were built around.
    """

    surface = {name for name in dir(P36LiveRunMeasurementRecorder) if not name.startswith("_")}

    assert surface == {"begin_attempt", "record_attempt", "record_role_outcome"}
    store, recorder = _measurement_store_and_recorder()
    assert recorder.begin_attempt(RISK_ROLE) == 0
    assert recorder.record_attempt(RISK_ROLE, 0, outcome_code="accepted", counts=P36ReferenceCounts()) is None
    assert recorder.record_role_outcome(RISK_ROLE, outcome_code="accepted") is None


def test_the_recorder_seals_when_the_carrier_is_assembled() -> None:
    """Section 11.19. Write-once: a record written after the freeze would describe
    an attempt the frozen artifact never carried.
    """

    store, recorder = _measurement_store_and_recorder()
    for role_name in P36_MEASURED_ANALYST_ROLE_ORDER:
        recorder.record_role_outcome(role_name, outcome_code="no_evidence")
    carrier = p36_build_live_run_measurement(store, floor_eligible_figure_count=0)

    assert carrier is not None
    # The write-only recorder contains the sealed-state exception at its entry
    # point; a late write disables measurement but never reaches the report path.
    assert recorder.begin_attempt(RISK_ROLE) is None


def test_a_role_the_lane_never_concluded_withholds_the_whole_carrier() -> None:
    """Section 11.9/11.20. Three honest roles and one invented one read exactly
    like a complete measurement.
    """

    store, recorder = _measurement_store_and_recorder()
    for role_name in P36_MEASURED_ANALYST_ROLE_ORDER[:3]:
        recorder.record_role_outcome(role_name, outcome_code="no_evidence")

    assert p36_build_live_run_measurement(store, floor_eligible_figure_count=0) is None


def test_an_unobservable_funnel_withholds_the_carrier_rather_than_inventing_zeroes() -> None:
    """Section 11.20. Zero eligible facts and an unobservable offer are different
    statements, and only one of them would be true.
    """

    store, recorder = _measurement_store_and_recorder()
    for role_name in P36_MEASURED_ANALYST_ROLE_ORDER:
        recorder.record_role_outcome(role_name, outcome_code="note_unparseable")
    index = recorder.begin_attempt(RISK_ROLE)
    recorder.record_attempt(RISK_ROLE, index, outcome_code="note_unparseable", counts=None)

    assert p36_build_live_run_measurement(store, floor_eligible_figure_count=0) is None


def test_an_invalid_carrier_is_omitted_and_the_report_finalizes_unchanged(monkeypatch) -> None:
    """Section 11.20. A measurement defect never mutates, fails or blocks a report.
    The run merely becomes ineligible for measurement acceptance.
    """

    reference = _measured_summary(_MeasuredRunProvider(), measure_live_run=False)

    def _unjoinable(recorder, *, floor_eligible_figure_count):
        return SavedP36LiveRunMeasurementRead(
            **_carrier_payload(
                floor=floor_eligible_figure_count,
                roles=(
                    _role_payload(
                        RISK_ROLE,
                        final_outcome_code="note_unparseable",
                        final_attempt_index=99,
                        attempts=(
                            _attempt_payload(
                                attempt_index=99,
                                role_attempt_number=1,
                                outcome_code="note_unparseable",
                                model_reference_consumed_distinct_count=0,
                            ),
                        ),
                    ),
                    *(_role_payload(name) for name in P36_MEASURED_ANALYST_ROLE_ORDER[1:]),
                ),
            )
        )

    monkeypatch.setattr(runner, "p36_build_live_run_measurement", _unjoinable)
    measured = _measured_summary(_MeasuredRunProvider())

    assert _carrier(measured) is None
    assert measured.tool_run_artifact is not None
    assert all(run.attempt_index is None for run in measured.tool_run_artifact.provider_runs)
    assert measured.run_status == reference.run_status
    assert measured.final_synthesis_markdown == reference.final_synthesis_markdown
    assert measured.deterministic_figures == reference.deterministic_figures
    assert [
        (role.role_name, role.analysis_status, role.live_report_markdown) for role in measured.role_summaries
    ] == [(role.role_name, role.analysis_status, role.live_report_markdown) for role in reference.role_summaries]


def test_carrier_assembly_failure_omits_measurement_without_changing_the_report(monkeypatch) -> None:
    """Section 11.20. Carrier assembly is outside the product-failure boundary."""

    plain = _measured_summary(_MeasuredRunProvider(), measure_live_run=False)

    def _assembly_failure(*args, **kwargs):
        raise ValueError("synthetic measurement assembly failure")

    monkeypatch.setattr(runner, "p36_build_live_run_measurement", _assembly_failure)
    measured = _measured_summary(_MeasuredRunProvider())

    assert measured.model_dump(mode="python") == plain.model_dump(mode="python")
    assert _carrier(measured) is None
    assert measured.tool_run_artifact is not None
    assert all(run.attempt_index is None for run in measured.tool_run_artifact.provider_runs)
