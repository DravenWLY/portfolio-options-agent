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
