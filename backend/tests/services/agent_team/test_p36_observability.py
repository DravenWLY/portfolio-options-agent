"""Every silent decline path now says why.

One live run produced three separate silent failures. Each needed a code audit to
diagnose and one could not be diagnosed at all without reading private data. The
common shape was not a missing feature -- each path had already COMPUTED its
reason and then dropped it.

The privacy constraint is the load-bearing part. Observability that leaks is worse
than no observability, because it is added once and read forever, so the tests
below try to force a leak rather than assert an absence.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import pytest

from app.services.agent_team.llm_clients.contracts import (
    LLMProviderMessage,
    LLMProviderRequest,
)
from app.services.agent_team.llm_clients.google import (
    GoogleGeminiLLMProvider,
    GoogleGeminiProviderError,
)
from app.services.agent_team.llm_clients.openai import OpenAILLMProvider, OpenAIProviderError
from app.services.agent_team.llm_clients.provider_logging import LOGGER_NAME

pytestmark = [pytest.mark.unit]

# Canaries, planted where a careless implementation would pick them up.
#
# Note where they are NOT: the prompt itself carries only benign text, because
# LLMProviderRequest already rejects private values and secret-like strings at
# construction -- a holding cannot reach a prompt in the first place. The real
# leak vectors for a LOG line are narrower and all covered below: the provider's
# API key, the SDK exception (which routinely embeds the request body), the
# error's own safe_message, and the rejected response body.
SECRET_KEY = "sk-CANARYapikeymustneverappear"
PROMPT_TEXT = "Summarize the reviewed evidence for this role."
LEAKY_EXCEPTION_TEXT = (
    "CANARYSYM position 412 shares in account CANARY-ACCT-9931 valued 98765.43 "
    f"rejected for key {SECRET_KEY}"
)
RESPONSE_TEXT = "CANARY-response body 98765.43"
CANARIES = (
    SECRET_KEY,
    LEAKY_EXCEPTION_TEXT,
    RESPONSE_TEXT,
    "CANARYSYM",
    "CANARY-ACCT-9931",
    "98765.43",
)


def _request() -> LLMProviderRequest:
    return LLMProviderRequest(
        request_id="req_canary_1",
        role_name="risk_management_agent",
        messages=(LLMProviderMessage(role="user", content=PROMPT_TEXT),),
    )


class _RaisingClient:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def generate(self, request):  # noqa: ANN001, ANN201
        raise self._exc


class _EmptyClient:
    def generate(self, request):  # noqa: ANN001, ANN201
        return "   "


# --- one line, naming the failure class -------------------------------------


def test_a_google_failure_produces_exactly_one_line_naming_its_cause(caplog) -> None:
    provider = GoogleGeminiLLMProvider(
        model="gemini-canary", client=_RaisingClient(GoogleGeminiProviderError(status="provider_auth_error"))
    )

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        response = provider.complete(_request())

    assert response.status == "provider_auth_error"
    records = [record for record in caplog.records if record.name == LOGGER_NAME]
    assert len(records) == 1
    assert records[0].getMessage() == (
        "agent_team.provider_failure role=risk_management_agent provider=google "
        "model=gemini-canary status=provider_auth_error cause=provider_rejected_call"
    )


def test_a_missing_sdk_is_distinguishable_from_a_missing_key(caplog) -> None:
    """The defect this whole task came from. google-genai is an optional extra and
    was absent from the backend image, so every live call failed at import for the
    life of the project. Both outcomes were silent, and both would have looked the
    same even if they had not been.
    """

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        GoogleGeminiLLMProvider(model="gemini-canary", api_key=None).complete(_request())
        no_sdk = GoogleGeminiLLMProvider(model="gemini-canary", api_key=SECRET_KEY)
        no_sdk._build_default_client = _raise_missing_sdk  # type: ignore[method-assign]
        no_sdk.complete(_request())

    causes = [record.getMessage().rsplit("cause=", 1)[1] for record in caplog.records]
    assert causes == ["api_key_not_configured", "sdk_not_installed"]


def _raise_missing_sdk():
    raise GoogleGeminiProviderError(status="provider_unavailable", cause="sdk_not_installed")


def test_a_bad_response_is_its_own_cause(caplog) -> None:
    provider = GoogleGeminiLLMProvider(model="gemini-canary", client=_EmptyClient())

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        response = provider.complete(_request())

    assert response.status == "invalid_response"
    assert caplog.records[-1].getMessage().endswith("cause=empty_content")


def test_the_openai_client_logs_the_same_shape(caplog) -> None:
    provider = OpenAILLMProvider(
        model="gpt-canary", client=_RaisingClient(OpenAIProviderError(status="provider_unavailable"))
    )

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        provider.complete(_request())

    assert caplog.records[-1].getMessage() == (
        "agent_team.provider_failure role=risk_management_agent provider=openai "
        "model=gpt-canary status=provider_unavailable cause=provider_rejected_call"
    )


# --- the privacy proof -------------------------------------------------------


@pytest.mark.parametrize(
    "client",
    (
        _RaisingClient(GoogleGeminiProviderError(status="provider_auth_error", safe_message=RESPONSE_TEXT)),
        _RaisingClient(RuntimeError(LEAKY_EXCEPTION_TEXT)),
        _RaisingClient(TimeoutError(LEAKY_EXCEPTION_TEXT)),
        _RaisingClient(ValueError(RESPONSE_TEXT)),
        _EmptyClient(),
    ),
)
def test_no_secret_prompt_response_holding_amount_account_or_symbol_can_reach_the_line(
    client, caplog
) -> None:
    """Attempts a leak through every channel an implementation could plausibly use:
    a raw SDK exception, the error's own safe_message, a timeout, and a rejected
    response body. The API key is planted on the provider, and the exception text
    carries a symbol, a share count, an account identifier and an amount -- the
    shape a real provider error takes when it echoes the request back.
    """

    provider = GoogleGeminiLLMProvider(model="gemini-canary", api_key=SECRET_KEY, client=client)

    with caplog.at_level(logging.DEBUG):
        provider.complete(_request())

    emitted = "\n".join(record.getMessage() for record in caplog.records)
    assert emitted, "the failure must still be logged; an empty log passes vacuously"
    for canary in CANARIES:
        assert canary not in emitted, f"{canary!r} leaked into the provider log line"


def test_the_log_helper_has_no_argument_that_could_carry_content() -> None:
    """Structural, not behavioural. The privacy property holds because there is no
    parameter to pass a prompt through -- no **kwargs, no exception, no free text --
    so it cannot be undone by a caller being careless at one call site.
    """

    import inspect

    from app.services.agent_team.llm_clients.provider_logging import log_provider_failure

    parameters = inspect.signature(log_provider_failure).parameters
    assert set(parameters) == {"role_name", "provider", "model", "status", "cause"}
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in parameters.values())


# --- zero figures now says which zero it was ---------------------------------


def _figures_module():
    from app.services.agent_team.orchestration import deterministic_figures

    return deterministic_figures


def test_zero_figure_rows_records_which_case_applied() -> None:
    """Four causes, one observable outcome. An empty section could not be told
    from a fully suppressed one without reading the resolver, and the founder's
    run gave no way to know which had happened.

    Reuses the figures module's own fixtures rather than new ones, so these cases
    stay tied to the constructions that module already proves render.
    """

    from dataclasses import replace

    from tests.services.agent_team import test_p36_deterministic_figures as fixtures
    from app.services.agent_team.tools.envelopes import P36_CALC_TOOL_CONTRACT_VERSION_V1

    reason = _figures_module().p36_deterministic_figures_empty_reason

    # 1. nothing calculated at all
    assert reason(()) == "no_calculation_results"

    renderable = fixtures._identical_macro_instance(discriminator="cpi_a")

    # 2. calculated, but not at the version this section requires. A v1 result has
    #    no slot_id, so instance identity cannot be established.
    v1 = replace(
        renderable,
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V1,
        summary_payload={
            # v1 has neither slot_id nor invocation_args -- that absence IS the
            # reason this section cannot use it.
            **{k: v for k, v in renderable.summary_payload.items() if k != "invocation_args"},
            "value_labels": tuple(
                {key: value for key, value in row.items() if key != "slot_id"}
                for row in renderable.summary_payload["value_labels"]
            ),
        },
    )
    assert reason((v1,)) == "calculation_contract_version_mismatch"

    # 3. right version, EVERY row suppressed because two frozen answers disagree.
    #    Both rows must differ: leaving one agreeing row makes the section
    #    non-empty and the case is then not this one.
    assert reason((renderable,)) is None
    conflicting = fixtures._synthetic_v2_result(
        tool_name="calc_macro_series_change",
        role_name="technical_analyst",
        value_labels=tuple(
            {**row, "value_label": f"{row['value_label']} (conflicting)"}
            for row in renderable.summary_payload["value_labels"]
        ),
    )
    assert reason((renderable, conflicting)) == "all_rows_suppressed_by_identity_conflict"

    # 4. the case not in the brief: present, unsuppressed, and carrying no row
    #    this section can render
    no_rows = fixtures._synthetic_v2_result(
        tool_name="calc_macro_series_change", role_name="technical_analyst", value_labels=()
    )
    assert reason((no_rows,)) == "no_renderable_rows"


def test_a_populated_section_records_no_reason() -> None:
    from tests.services.agent_team import test_p36_deterministic_figures as fixtures

    populated = fixtures._identical_macro_instance(discriminator="cpi_a")

    assert _figures_module().p36_deterministic_figures_empty_reason((populated,)) is None
    assert _figures_module().p36_deterministic_figure_rows((populated,))


def test_a_reason_on_a_populated_section_is_refused() -> None:
    """The guard worth having. An operator reading "no calculation results" beside
    three rendered figures would believe it, so this direction stays enforced.
    """

    from app.schemas.reports import SavedDeterministicFiguresRead

    with pytest.raises(Exception):
        SavedDeterministicFiguresRead(
            section_markdown="x",
            figure_row_count=3,
            contributing_tool_result_count=1,
            empty_reason="no_calculation_results",
        )


def test_a_historical_zero_row_section_without_a_reason_still_loads() -> None:
    """The regression this replaces. Every artifact frozen before empty_reason
    existed has zero rows and no reason, and the first version of the guard
    demanded one -- so every historical report raised, and the Reports library
    returned 500 for the whole list rather than for one row.

    A frozen artifact is a historical record. It cannot be rewritten to satisfy a
    contract added after it was saved, so the contract has to accept it.
    """

    from app.schemas.reports import SavedDeterministicFiguresRead

    historical = SavedDeterministicFiguresRead(
        section_markdown="## Calculated figures\nNo calculated figures were available.",
        figure_row_count=0,
        contributing_tool_result_count=0,
    )

    assert historical.empty_reason is None
    assert historical.figure_row_count == 0


def test_a_reclassified_validation_error_leaves_its_cause_in_the_log(caplog) -> None:
    """A privacy guard must not destroy the operator's only diagnostic.

    The reclassifier replaces the real error because the real one echoes the
    payload. That intent stands. But the cause used to be discarded outright, so a
    production 500 said "payload is not a valid closed projection" and the message
    naming the actual field and rule existed nowhere.

    Messages, locations and types only -- `input` is never read, which is why this
    is a log line and not `raise ... from`: a chained pydantic error carries
    input_value= in its traceback, which is the echo being prevented.
    """

    from app.schemas.reports import SavedReviewArtifactRead

    payload = _artifact_payload_with_a_bad_specialist_field()

    with caplog.at_level(logging.WARNING, logger="app.schemas.reports"):
        with pytest.raises(Exception):
            SavedReviewArtifactRead.model_validate(payload)

    logged = "\n".join(
        record.getMessage() for record in caplog.records if record.name == "app.schemas.reports"
    )
    assert "schemas.reclassified_validation_error" in logged
    assert "label=SavedReviewArtifactRead" in logged
    # The payload itself must not ride out through the diagnostic.
    assert "CANARY-HOLDING" not in logged


def _artifact_payload_with_a_bad_specialist_field() -> dict:
    from tests.services.reports.test_normalized_event_carrier import _artifact

    payload = _artifact(None).model_dump(mode="json")
    payload["review_pipeline_label"] = "CANARY-HOLDING pipeline"
    payload["specialist_analysis_state"] = "not_a_valid_state"
    return payload


def test_the_empty_reason_is_operator_state_and_cannot_reach_a_reader() -> None:
    """Same pattern as the generation decline reason: the internal frozen model
    carries it, the reader-facing model has no field for it. Here the boundary is
    stronger than a pop -- the reader projection names its two fields and copies
    them, so there is no dump for a new field to ride out on.
    """

    from app.schemas.reports import (
        AgentTeamReportCalculatedFiguresRead,
        SavedDeterministicFiguresRead,
    )

    carrier = SavedDeterministicFiguresRead(
        section_markdown="## Calculated figures",
        figure_row_count=0,
        contributing_tool_result_count=0,
        empty_reason="all_rows_suppressed_by_identity_conflict",
    )
    assert carrier.empty_reason == "all_rows_suppressed_by_identity_conflict"
    assert "empty_reason" not in AgentTeamReportCalculatedFiguresRead.model_fields


# --- catalog, plan and result counts -----------------------------------------


def test_the_run_shape_lines_carry_counts_and_nothing_else(caplog) -> None:
    """The number that would have answered in one second what took an hour: a thin
    evidence package becomes an empty plan, and downstream an empty plan is
    indistinguishable from a plan that ran and returned nothing.

    Exercises the emitters directly rather than through a full orchestrator run.
    See the F1 report: running the orchestrator here trips a PRE-EXISTING order
    dependence in test_tool_mediated_report.py::test_e6_validation_backstop_falls_
    back_to_validation_failed, which passes only when nothing has run the
    orchestrator earlier in the same process. That is not this task's defect and
    is not silently worked around -- it is reported, with a repro, for the module
    owner. What is lost here is the end-to-end wiring assertion; what is kept is
    the whole privacy-relevant property.
    """

    from app.services.agent_team.orchestration.tool_mediated_runner import (
        _log_completed_run_shape,
        _log_planned_run_shape,
    )

    with caplog.at_level(logging.INFO, logger="app.agent_team.run"):
        _log_planned_run_shape(
            catalog_tool_count=11, catalog_section_count=14, planned_request_count=0
        )
        _log_completed_run_shape(tool_result_count=0, roles_with_results=0, provider_run_count=0)

    emitted = [record.getMessage() for record in caplog.records if record.name == "app.agent_team.run"]

    assert emitted == [
        "agent_team.run_planned catalog_tools=11 catalog_sections=14 planned_requests=0",
        "agent_team.run_completed tool_results=0 roles_with_results=0 provider_runs=0",
    ]

    # Counts only: every field is an integer, so no content can ride along.
    for line in emitted:
        for field in line.split()[1:]:
            assert field.split("=", 1)[1].isdigit(), field


def test_the_run_shape_emitters_accept_only_integer_counts() -> None:
    """Structural, like the provider logger: there is no parameter that could
    carry a symbol, an amount or a section body, so the counts-only property
    cannot be undone at a call site.
    """

    import inspect

    from app.services.agent_team.orchestration.tool_mediated_runner import (
        _log_completed_run_shape,
        _log_planned_run_shape,
    )

    for emitter in (_log_planned_run_shape, _log_completed_run_shape):
        parameters = inspect.signature(emitter).parameters
        assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in parameters.values())
        assert all(p.annotation in (int, "int") for p in parameters.values()), emitter.__name__


# --- the diagnostics have to be readable, not merely correct -----------------


def test_agent_team_info_is_discarded_until_startup_configures_it() -> None:
    """The defect this pins: the run-shape lines were INFO, nothing in the app
    configured logging, so Python's default left root at WARNING with no handlers
    and every INFO record was dropped. The code was correct and the output was
    silently absent, which is the same shape as the bugs it was added to expose.

    Restores the logger afterwards so the stdout handler does not leak into the
    rest of the session -- a test that configures real logging and leaves it
    configured makes every later agent-team INFO line print into the test run.
    """

    import logging

    from app.observability import AGENT_TEAM_LOGGER_NAME, configure_agent_team_logging

    logger = logging.getLogger(AGENT_TEAM_LOGGER_NAME)
    run_logger = logging.getLogger("app.agent_team.run")
    saved_level, saved_handlers = logger.level, list(logger.handlers)
    root = logging.getLogger()
    root_level_before, root_handlers_before = root.level, list(root.handlers)
    try:
        logger.setLevel(logging.NOTSET)
        logger.handlers = []
        assert run_logger.isEnabledFor(logging.INFO) is False

        configure_agent_team_logging()

        assert run_logger.isEnabledFor(logging.INFO) is True
        # Idempotent: uvicorn --reload calls startup repeatedly and must not
        # produce duplicate lines.
        configure_agent_team_logging()
        assert len(logger.handlers) == 1
        # Scoped: a fintech app must not start emitting from unaudited libraries.
        assert root.level == root_level_before
        assert root.handlers == root_handlers_before
    finally:
        logger.setLevel(saved_level)
        logger.handlers = saved_handlers


def test_the_apps_own_startup_makes_the_run_lines_readable() -> None:
    """Behavioural, not a source scan: RUN the lifespan uvicorn runs and check the
    logger afterwards. Asserting that a call appears in the source proves the text
    is present, not that startup does it -- and text is what was already correct
    while the output was silently absent.
    """

    import asyncio
    import logging

    from app.main import app, lifespan
    from app.observability import AGENT_TEAM_LOGGER_NAME

    logger = logging.getLogger(AGENT_TEAM_LOGGER_NAME)
    run_logger = logging.getLogger("app.agent_team.run")
    saved_level, saved_handlers = logger.level, list(logger.handlers)
    try:
        logger.setLevel(logging.NOTSET)
        logger.handlers = []
        assert run_logger.isEnabledFor(logging.INFO) is False

        async def _startup() -> None:
            async with lifespan(app):
                return

        asyncio.run(_startup())

        assert run_logger.isEnabledFor(logging.INFO) is True
        assert logger.handlers, "startup must attach a handler, not only raise the level"
    finally:
        logger.setLevel(saved_level)
        logger.handlers = saved_handlers


# --- pipeline trace: counts and closed names, never content ------------------


def test_no_section_content_or_private_value_can_enter_a_stage_line(caplog) -> None:
    """Membership, not sanitisation. A value outside the closed vocabulary is
    COUNTED rather than echoed, so a section body, a symbol, an amount or an
    account identifier arriving at a call site by mistake can only inflate a tally.

    These lines are permanent product traceability, so the privacy property has to
    hold for every future call site, not just today's four.
    """

    from app.observability import TRACE_LOGGER_NAME, log_pipeline_stage

    content = "CANARYSYM 412 shares in account CANARY-ACCT-9931 valued 98765.43"

    with caplog.at_level(logging.INFO, logger=TRACE_LOGGER_NAME):
        log_pipeline_stage(
            stage="summary_composed",
            roles_in=5,
            roles_out=2,
            role_names=("news_analyst", content, "CANARY-ROLE"),
            status_counts=(("completed", 2), (content, 3)),
        )

    emitted = "\n".join(record.getMessage() for record in caplog.records)
    assert emitted, "the stage line must still be emitted; an empty log passes vacuously"
    assert "news_analyst" in emitted
    for canary in ("CANARYSYM", "CANARY-ACCT-9931", "98765.43", "412", "CANARY-ROLE", content):
        assert canary not in emitted, f"{canary!r} leaked into a pipeline trace line"
    # The unknown values are still ACCOUNTED for -- suppressed, not silently lost.
    assert "unrecognisedx2" in emitted
    assert "unrecognised=3" in emitted


def test_the_stage_emitters_have_no_argument_that_could_carry_content() -> None:
    """Structural, like log_provider_failure: there is no free-text parameter and
    no **kwargs, so the property cannot be undone at one careless call site.
    """

    import inspect

    from app.observability import log_deterministic_figures_outcome, log_pipeline_stage

    stage_params = inspect.signature(log_pipeline_stage).parameters
    assert set(stage_params) == {"stage", "roles_in", "roles_out", "role_names", "status_counts"}
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in stage_params.values())

    figure_params = inspect.signature(log_deterministic_figures_outcome).parameters
    assert set(figure_params) == {
        "figure_row_count",
        "empty_reason",
        "calc_result_count",
        "calc_at_contract_v2_count",
    }
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in figure_params.values())


def test_an_unrecognised_figures_reason_is_not_echoed(caplog) -> None:
    from app.observability import TRACE_LOGGER_NAME, log_deterministic_figures_outcome

    with caplog.at_level(logging.INFO, logger=TRACE_LOGGER_NAME):
        log_deterministic_figures_outcome(figure_row_count=0, empty_reason="CANARY-REASON")
        log_deterministic_figures_outcome(figure_row_count=0, empty_reason="no_calculation_results")
        log_deterministic_figures_outcome(figure_row_count=7, empty_reason=None)

    emitted = "\n".join(record.getMessage() for record in caplog.records)
    assert "CANARY-REASON" not in emitted
    assert "empty_reason=unrecognised" in emitted
    assert "empty_reason=no_calculation_results" in emitted
    assert "rows=7 empty_reason=none" in emitted


# --- why a role produced nothing ---------------------------------------------


def test_a_skip_reason_is_never_echoed_and_the_role_is_still_named(caplog) -> None:
    from app.observability import TRACE_LOGGER_NAME, log_role_skipped

    with caplog.at_level(logging.INFO, logger=TRACE_LOGGER_NAME):
        log_role_skipped(role_name="news_analyst", reason="no_reviewed_public_evidence")
        log_role_skipped(role_name="CANARYSYM 412 shares", reason="CANARY-ACCT-9931")
        log_role_skipped(role_name="technical_analyst", reason=None)

    emitted = "\n".join(record.getMessage() for record in caplog.records)
    assert "role=news_analyst reason=no_reviewed_public_evidence" in emitted
    assert "role=unrecognised reason=unrecognised" in emitted
    assert "role=technical_analyst reason=none" in emitted
    for canary in ("CANARYSYM", "412", "CANARY-ACCT-9931"):
        assert canary not in emitted


def test_every_reason_a_skip_site_can_produce_is_in_the_closed_set() -> None:
    """The completeness claim, checked rather than asserted in a comment.

    Membership-not-echo costs a run if the set is short: the founder's report
    would read `unrecognised` and we would be one round-trip from the answer
    again. There are exactly three sites that build a skipped RoleFindingSet, so
    the set can be proven complete instead of hoped complete.
    """

    from app.observability import _SKIP_REASONS
    from app.services.agent_team.orchestration.tool_mediated_runner import (
        _live_provider_warning_code,
        _public_unavailable_reason,
    )

    provider_statuses = (
        "provider_auth_error",
        "provider_timeout",
        "rate_limited",
        "quota_exceeded",
        "safety_fallback",
        "anything_else",
    )
    degrade_reasons = (
        None,
        "public_evidence_not_available",
        "no_reviewed_public_evidence",
        "public_evidence_not_applicable",
        "public_evidence_unavailable",
    )
    roles = ("news_analyst", "technical_analyst", "fundamentals_analyst")

    produced = {"role_not_planned"}
    produced.update(_live_provider_warning_code(status) for status in provider_statuses)
    produced.update(
        _public_unavailable_reason(role, degrade)
        for role in roles
        for degrade in degrade_reasons
    )

    missing = produced - _SKIP_REASONS
    assert not missing, f"skip reasons reachable in code but absent from the closed set: {sorted(missing)}"


def test_the_skip_emitter_has_no_argument_that_could_carry_content() -> None:
    import inspect

    from app.observability import log_role_skipped

    parameters = inspect.signature(log_role_skipped).parameters
    assert set(parameters) == {"role_name", "reason"}
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in parameters.values())


# --- what our own gates decided ----------------------------------------------


def _finding_set(**overrides):
    from app.services.agent_team.orchestration.models import RoleFindingSet

    base = dict(
        role_name="risk_management_agent",
        role_status="completed",
        findings=(),
        warning_codes=(),
    )
    base.update(overrides)
    return RoleFindingSet(**base)


def test_the_role_outcome_is_resolved_from_the_roles_own_frozen_state() -> None:
    """The attempt resolution in _record_note_attempt_measurement returns early
    unless live-run measurement is enabled, so on an ordinary run it resolves
    nothing. This reads the composed RoleFindingSet, which exists on every run.
    """

    from app.services.agent_team.orchestration.tool_mediated_runner import _resolved_role_outcome

    assert _resolved_role_outcome(_finding_set(analysis_status="accepted"))[0] == "accepted"
    assert _resolved_role_outcome(
        _finding_set(role_status="validation_failed", analyst_note_failure_code="no_facts_number")
    )[0] == "no_facts_number"
    # A safety stop leaves no content-contract code behind; it must not be
    # reported as one.
    assert _resolved_role_outcome(_finding_set(role_status="validation_failed"))[0] == "safety_validation_failed"
    # A role that never reached a note attempt says so, rather than borrowing its
    # role status to answer a different question.
    assert _resolved_role_outcome(_finding_set())[0] == "no_note_attempt"


def test_fact_contract_causes_carry_counts_and_nothing_else() -> None:
    from app.services.agent_team.orchestration.tool_mediated_runner import _resolved_role_outcome

    outcome, causes = _resolved_role_outcome(
        _finding_set(
            role_status="validation_failed",
            analyst_note_failure_code="note_fact_contract",
            fact_contract_failure_counts=(
                {"cause": "unresolvable_reference", "count": 2},
                {"cause": "value_not_in_registry", "count": 1},
            ),
        )
    )

    assert outcome == "note_fact_contract"
    assert causes == (("unresolvable_reference", 2), ("value_not_in_registry", 1))


def test_every_outcome_the_resolution_can_produce_is_readable() -> None:
    """Membership-not-echo costs a run if the set is short. My first version of
    this fell back to the ROLE STATUS, which is not in the attempt vocabulary, so
    a real run printed `unrecognised` for four of five roles -- the exact failure
    this pin exists to prevent, caught before it reached the founder.
    """

    from app.observability import _known_outcomes
    from app.services.agent_team.orchestration.tool_mediated_runner import _resolved_role_outcome

    analysis_statuses = (
        "accepted",
        "no_evidence",
        "note_incomplete_response",
        "provider_unavailable",
        "withheld_by_review",
        None,
    )
    role_statuses = ("completed", "skipped", "gated", "unavailable", "validation_failed")

    produced = {
        _resolved_role_outcome(_finding_set(analysis_status=status, role_status=role_status))[0]
        for status in analysis_statuses
        for role_status in role_statuses
    }
    missing = produced - _known_outcomes()
    assert not missing, f"outcomes reachable in code but unreadable in the log: {sorted(missing)}"


def test_no_outcome_or_cause_can_carry_content(caplog) -> None:
    from app.observability import TRACE_LOGGER_NAME, log_role_outcome

    with caplog.at_level(logging.INFO, logger=TRACE_LOGGER_NAME):
        log_role_outcome(
            role_name="CANARYSYM 412 shares",
            outcome="CANARY-ACCT-9931",
            causes=(("unresolvable_reference", 2), ("holding worth 98765.43", 1)),
        )

    emitted = "\n".join(record.getMessage() for record in caplog.records)
    assert "role=unrecognised outcome=unrecognised" in emitted
    assert "unresolvable_reference=2" in emitted
    assert "unrecognised=1" in emitted
    for canary in ("CANARYSYM", "412", "CANARY-ACCT-9931", "98765.43"):
        assert canary not in emitted


# --- what the model actually emitted -----------------------------------------


def test_a_near_miss_reference_prints_but_no_private_value_does(caplog) -> None:
    """The shape is drawn from the GRAMMAR, not from "looks like an identifier".

    A general alphanumeric class would print CANARY-ACCT-9931 verbatim: short, no
    whitespace, and exactly the account identifier that must never appear. So a
    candidate must be built from the grammar's own letters and carry at least one
    of them and at least one digit.
    """

    from app.observability import TRACE_LOGGER_NAME, log_malformed_fact_reference

    near_misses = ("c1i2f3", "C0I1F1", "CI1F1", "C1-I2-F3", "CI1F1:")
    private = (
        "CANARY-ACCT-9931",
        "CANARYSYM",
        "98765.43",
        "412",
        "The position is 412 shares of CANARYSYM worth 98765.43",
    )

    with caplog.at_level(logging.INFO, logger=TRACE_LOGGER_NAME):
        for value in (*near_misses, *private):
            log_malformed_fact_reference(role_name="risk_management_agent", reference=value)
        log_malformed_fact_reference(role_name="risk_management_agent", reference=None)
        log_malformed_fact_reference(role_name="risk_management_agent", reference=17)

    emitted = "\n".join(record.getMessage() for record in caplog.records)

    for value in near_misses:
        assert f"reference={value}" in emitted, f"near miss {value!r} must print in full"
    for value in private:
        assert value not in emitted, f"{value!r} leaked verbatim"
    # Rejected values are still CHARACTERISED, so a run never goes silent on them.
    assert "shape=len:16 classes:upper+digit+punct" in emitted
    prose = private[-1]
    assert f"shape=len:{len(prose)} classes:upper+lower+digit+space" in emitted
    assert "classes:not_a_string:NoneType" in emitted
    assert "classes:not_a_string:int" in emitted


def test_the_reference_emitter_has_no_argument_that_could_carry_content() -> None:
    import inspect

    from app.observability import log_malformed_fact_reference

    parameters = inspect.signature(log_malformed_fact_reference).parameters
    assert set(parameters) == {"role_name", "reference"}
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in parameters.values())


def test_the_figures_line_separates_never_ran_from_filtered(caplog) -> None:
    """no_calculation_results cannot distinguish "no calc tool ran on this path"
    from "they ran and were filtered by contract version". The founder's run showed
    21 tool results and that reason, and the two are different defects.
    """

    from app.observability import TRACE_LOGGER_NAME, log_deterministic_figures_outcome

    with caplog.at_level(logging.INFO, logger=TRACE_LOGGER_NAME):
        log_deterministic_figures_outcome(
            figure_row_count=0, empty_reason="no_calculation_results",
            calc_result_count=0, calc_at_contract_v2_count=0,
        )
        log_deterministic_figures_outcome(
            figure_row_count=0, empty_reason="calculation_contract_version_mismatch",
            calc_result_count=7, calc_at_contract_v2_count=0,
        )

    emitted = "\n".join(record.getMessage() for record in caplog.records)
    assert "empty_reason=no_calculation_results calc_results=0 calc_at_v2=0" in emitted
    assert "empty_reason=calculation_contract_version_mismatch calc_results=7 calc_at_v2=0" in emitted


# --- did the model use what it was given? ------------------------------------


def test_reference_yield_separates_an_ignored_offer_from_an_empty_one(caplog) -> None:
    """Two opposite fixes, one number.

    offered>0 with referenced=0 means the model ignored facts it was given, and the
    fix is the prompt and the contract. offered=0 means no facts reached the role,
    and the fix is evidence assembly, upstream, different owner. Without this the
    two are indistinguishable, because a note that cites nothing passes the fact
    contract trivially -- there is nothing to validate.
    """

    from app.observability import TRACE_LOGGER_NAME, log_reference_yield

    with caplog.at_level(logging.INFO, logger=TRACE_LOGGER_NAME):
        log_reference_yield(
            role_name="risk_management_agent", offered_count=15,
            retained_atom_count=13, referenced_atom_count=0, resolved_reference_count=0,
            grounded_required_count=0, required_function_count=4,
        )
        log_reference_yield(
            role_name="fundamentals_analyst", offered_count=0,
            retained_atom_count=13, referenced_atom_count=0, resolved_reference_count=0,
            grounded_required_count=0, required_function_count=4,
        )
        log_reference_yield(
            role_name="technical_analyst", offered_count=15,
            retained_atom_count=13, referenced_atom_count=4, resolved_reference_count=6,
            grounded_required_count=4, required_function_count=4,
        )

    emitted = "\n".join(record.getMessage() for record in caplog.records)
    assert "role=risk_management_agent offered=15 atoms=13 referenced=0 resolved=0 grounded_required=0/4" in emitted
    assert "role=fundamentals_analyst offered=0 atoms=13 referenced=0 resolved=0 grounded_required=0/4" in emitted
    assert "role=technical_analyst offered=15 atoms=13 referenced=4 resolved=6 grounded_required=4/4" in emitted


def test_the_yield_emitter_has_no_argument_that_could_carry_content() -> None:
    import inspect

    from app.observability import log_reference_yield

    parameters = inspect.signature(log_reference_yield).parameters
    assert set(parameters) == {
        "role_name",
        "offered_count",
        "retained_atom_count",
        "referenced_atom_count",
        "resolved_reference_count",
        "grounded_required_count",
        "required_function_count",
    }
    assert all(p.kind is inspect.Parameter.KEYWORD_ONLY for p in parameters.values())


def test_grounded_required_separates_a_concentrated_note_from_a_spread_one(caplog) -> None:
    """The role-level counts cannot see this, and it is the case that matters.

    The redundancy floor operates per required FUNCTION; every other count on the
    yield line aggregates across the role. A note that piles every reference it has
    on one function reads as healthy role-level yield -- MORE resolved references
    than a note that grounds all four -- while three of its four required functions
    rest on nothing. Only the per-function count tells them apart, and it must
    prefer the note with fewer references.
    """

    import dataclasses

    from app.observability import TRACE_LOGGER_NAME
    import tests.services.agent_team.test_p36_n4_fact_reference_contract as n4
    import app.services.agent_team.orchestration.tool_mediated_runner as runner
    import tests.services.agent_team.test_p36_calculation_foundation as foundation

    role = "risk_management_agent"
    results = n4._risk_results()
    offered = n4._offered(results)
    base = tuple(foundation._n4_atoms_for_role(role, 13))

    def _authorized(function: str) -> tuple[str, ...]:
        binding = runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS[(role, function)]
        return tuple(
            value_ref
            for value_ref, fact in sorted(offered.items())
            if fact.tool_name == binding.tool_name and fact.fact_key in binding.fact_keys
        )

    # Every reference this note carries is authorized for ONE function.
    scope_refs = _authorized("scope_coverage")
    assert len(scope_refs) >= 5, "fixture no longer offers enough scope_coverage facts"
    concentrated = []
    remaining = list(scope_refs[:5])
    for atom in base:
        if atom.function == "scope_coverage" and remaining:
            take, remaining = tuple(remaining[:2]), remaining[2:]
            concentrated.append(dataclasses.replace(atom, fact_references=take))
        else:
            concentrated.append(atom)
    concentrated = tuple(concentrated)

    # Fewer references, one on each required function.
    used: set[str] = set()
    spread = []
    for atom in base:
        references = _authorized(atom.function)
        if atom.function not in used and references:
            used.add(atom.function)
            spread.append(dataclasses.replace(atom, fact_references=(references[0],)))
        else:
            spread.append(atom)
    spread = tuple(spread)

    with caplog.at_level(logging.INFO, logger=TRACE_LOGGER_NAME):
        _, concentrated_cause = runner.n4_validate_atom_fact_contract(role, concentrated, results, offered)
        _, spread_cause = runner.n4_validate_atom_fact_contract(role, spread, results, offered)

    # Both notes PASS the fact contract. That is the point: nothing already in the
    # pipeline objects to the concentrated one.
    assert concentrated_cause is None
    assert spread_cause is None

    emitted = [record.getMessage() for record in caplog.records if "reference_yield" in record.getMessage()]
    assert len(emitted) == 2, emitted
    concentrated_line, spread_line = emitted

    assert "resolved=5 grounded_required=1/4" in concentrated_line, concentrated_line
    assert "resolved=4 grounded_required=4/4" in spread_line, spread_line


def test_yield_is_measured_even_when_the_note_later_fails_validation(caplog) -> None:
    """Measured before the validation loop, which returns on the first closed
    cause. Measuring only successful notes would report yield exactly where it is
    least in doubt.
    """

    import dataclasses

    from app.observability import TRACE_LOGGER_NAME
    import tests.services.agent_team.test_p36_n4_fact_reference_contract as n4
    import app.services.agent_team.orchestration.tool_mediated_runner as runner

    results = n4._risk_results()
    offered = n4._offered(results)
    atoms = n4._accepted_risk_atoms(offered)
    # A reference the offer does not contain: validation will refuse this note.
    broken = tuple(
        dataclasses.replace(atom, fact_references=("C9I9F9",)) if atom.fact_references else atom
        for atom in atoms
    )

    with caplog.at_level(logging.INFO, logger=TRACE_LOGGER_NAME):
        _, cause = runner.n4_validate_atom_fact_contract("risk_management_agent", broken, results, offered)

    assert cause is not None, "this note must fail, or the test proves nothing"
    emitted = "\n".join(record.getMessage() for record in caplog.records)
    assert "agent_team.reference_yield role=risk_management_agent offered=" in emitted
