from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.agent_team.llm_clients.contracts import LLMProviderResponse
from app.services.agent_team.measurement.n4_atom_measurement import (
    N4_FIRST_RECORD_DIAGNOSTIC_FIELDS,
    N4MeasurementExecutionContext,
    N4_MEASUREMENT_RECORD_FIELDS,
    N4_MEASUREMENT_CALL_CAP,
    N4SyntheticMeasurementCase,
    build_n4_first_record_diagnostic,
    build_n4_measurement_run_metadata,
    build_synthetic_n4_cases,
    resolve_n4_measurement_reports_root,
    run_n4_atom_measurement,
    select_n4_measurement_provider,
    serialize_n4_measurement_records,
    synthetic_response_for_measurement_request,
    teardown_n4_measurement_provider,
)
from app.services.agent_team.measurement import n4_atom_measurement as measurement
from app.services.agent_team.orchestration.p36_risk_prompt import P36_RISK_SYSTEM_PROMPT


class _FakeMeasurementProvider:
    provider_name = "n4-measurement-test-fake"
    model = "n4-measurement-test-model"

    def __init__(self, content: str | None, *, status: str = "ok", raises_timeout: bool = False) -> None:
        self.content = content
        self.status = status
        self.raises_timeout = raises_timeout
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        if self.raises_timeout:
            raise TimeoutError("synthetic timeout")
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status=self.status,
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=self.content if self.status == "ok" else None,
            is_mock=True,
            finish_reason="stop",
        )


def _case(instruction: str = "Use the synthetic reviewed scope scenario.") -> N4SyntheticMeasurementCase:
    return N4SyntheticMeasurementCase(
        case_id=0,
        role_name="risk_management_agent",
        corpus_partition="development",
        template_identity="risk_management_agent:development:test",
        synthetic_instruction=instruction,
    )


def _valid_atom_response() -> str:
    return json.dumps(
        {
            "atoms": [
                {
                    "function": function,
                    "claim_type": "evidential",
                    "text": (
                        "the saved review remains bounded by the available record and keeps uncertainty about timing "
                        "coverage scope and missing context visible for the manual reviewer"
                    ),
                }
                for function in ("scope_coverage", "input_vintage", "dominant_limitation", "verification")
            ]
        }
    )


def test_n4_measurement_corpus_is_deterministic_balanced_and_partitioned() -> None:
    first = build_synthetic_n4_cases()
    second = build_synthetic_n4_cases()

    assert first == second
    assert len(first) == 120
    assert {case.case_id for case in first if case.corpus_partition == "development"}.isdisjoint(
        {case.case_id for case in first if case.corpus_partition == "sealed"}
    )
    for role_name in ("risk_management_agent", "technical_analyst", "fundamentals_analyst", "news_analyst"):
        assert sum(case.role_name == role_name for case in first) == 30
        assert sum(case.role_name == role_name and case.corpus_partition == "development" for case in first) == 15
        assert sum(case.role_name == role_name and case.corpus_partition == "sealed" for case in first) == 15
        development = {case.synthetic_instruction for case in first if case.role_name == role_name and case.corpus_partition == "development"}
        sealed = {case.synthetic_instruction for case in first if case.role_name == role_name and case.corpus_partition == "sealed"}
        development_templates = {case.template_identity for case in first if case.role_name == role_name and case.corpus_partition == "development"}
        sealed_templates = {case.template_identity for case in first if case.role_name == role_name and case.corpus_partition == "sealed"}
        assert len(development) == len(sealed) == 15
        assert development.isdisjoint(sealed)
        assert development_templates.isdisjoint(sealed_templates)
    assert len({case.synthetic_instruction for case in first}) == 120
    assert len({case.template_identity for case in first}) == 120
    assert all(
        forbidden not in case.synthetic_instruction.lower()
        for case in first
        for forbidden in ("account", "symbol", "provider", "source", "identifier", "credential", "http", "www")
    )


def test_n4_measurement_fake_provider_records_accepted_atom_metadata_only() -> None:
    provider = _FakeMeasurementProvider(_valid_atom_response())

    (record,) = run_n4_atom_measurement((_case(),), provider=provider, execute=True)

    assert record.section_outcome_code == "accepted"
    assert record.per_atom_outcome_codes == ("accepted",) * 4
    assert record.required_functions_missing_count == 0
    assert record.composed_words_pre_drop is not None
    assert record.composed_words_post_drop is not None
    assert (record.window_low, record.window_high) == (125, 450)
    assert provider.requests[0].messages[0].content == P36_RISK_SYSTEM_PROMPT


def test_n4_measurement_malformed_response_records_only_closed_metadata() -> None:
    malformed = "not atom json and never retained"
    provider = _FakeMeasurementProvider(malformed)

    (record,) = run_n4_atom_measurement((_case(),), provider=provider, execute=True)
    serialized = serialize_n4_measurement_records((record,))

    assert record.section_outcome_code == "note_unparseable"
    assert record.atom_count == 0
    assert malformed not in serialized
    assert set(json.loads(serialized)[0]) == set(N4_MEASUREMENT_RECORD_FIELDS)


def test_n4_measurement_first_record_diagnostic_keeps_only_closed_structural_metadata() -> None:
    content = "Preamble that must not persist.\n```json\n{\"atoms\":[]}\n```\nTrailing text."
    response = LLMProviderResponse(
        request_id="n4-diagnostic",
        role_name="risk_management_agent",
        status="ok",
        provider="synthetic",
        model="synthetic",
        prompt_version="p36-role-analysis-v1",
        content_markdown=content,
        is_mock=True,
        finish_reason="stop",
    )

    diagnostic = build_n4_first_record_diagnostic(response).as_dict()

    assert tuple(diagnostic) == N4_FIRST_RECORD_DIAGNOSTIC_FIELDS
    assert diagnostic == {
        "parser_failure_code": "note_field_empty",
        "finish_reason": "stop",
        "provider_status": "ok",
        "content_empty": False,
        "json_object_found": True,
        "wrapped_in_code_fence": False,
        "has_leading_or_trailing_text": True,
        "content_length_bucket": "tiny",
    }
    assert content not in repr(diagnostic)
    assert "Preamble" not in json.dumps(diagnostic)


def test_n4_measurement_first_record_diagnostic_handles_empty_content_without_a_fragment() -> None:
    response = LLMProviderResponse(
        request_id="n4-empty",
        role_name="risk_management_agent",
        status="failed",
        provider="synthetic",
        model="synthetic",
        prompt_version="p36-role-analysis-v1",
        content_markdown=None,
        is_mock=True,
        finish_reason="unknown",
    )

    diagnostic = build_n4_first_record_diagnostic(response).as_dict()

    assert diagnostic["content_empty"] is True
    assert diagnostic["json_object_found"] is False
    assert diagnostic["content_length_bucket"] == "empty"


def test_n4_measurement_reports_root_requires_an_explicit_absolute_repository_root(tmp_path) -> None:
    root = resolve_n4_measurement_reports_root(tmp_path)

    assert root == tmp_path / "reports"
    with pytest.raises(ValueError, match="absolute repository root"):
        resolve_n4_measurement_reports_root(Path("."))


def test_n4_measurement_provider_timeout_records_closed_metadata_only() -> None:
    provider = _FakeMeasurementProvider(None, raises_timeout=True)

    (record,) = run_n4_atom_measurement((_case(),), provider=provider, execute=True)

    assert record.provider_status == "provider_timeout"
    assert record.finish_reason == "none"
    assert record.section_outcome_code == "provider_unavailable"
    assert record.atom_count == 0


def test_n4_measurement_does_not_call_provider_without_explicit_execute_flag() -> None:
    provider = _FakeMeasurementProvider(_valid_atom_response())

    (record,) = run_n4_atom_measurement((_case(),), provider=provider, execute=False)

    assert provider.requests == []
    assert record.provider_status == "skipped"
    assert record.section_outcome_code == "provider_unavailable"


def test_n4_measurement_provider_selection_defaults_to_fake_and_gemini_is_explicit() -> None:
    fake_provider = _FakeMeasurementProvider(_valid_atom_response())
    gemini_provider = _FakeMeasurementProvider(_valid_atom_response())
    gemini_provider.provider_name = "google"
    resolver_calls = 0

    def resolve_gemini():
        nonlocal resolver_calls
        resolver_calls += 1
        return gemini_provider

    selected_default = select_n4_measurement_provider(
        "fake",
        fake_provider=fake_provider,
        gemini_provider_resolver=resolve_gemini,
    )
    assert selected_default is fake_provider
    assert resolver_calls == 0

    selected_gemini = select_n4_measurement_provider(
        "gemini",
        fake_provider=fake_provider,
        gemini_provider_resolver=resolve_gemini,
    )
    assert selected_gemini is gemini_provider
    assert resolver_calls == 1
    assert gemini_provider.requests == []


def test_n4_measurement_aborts_before_provider_call_when_containment_is_not_synthetic() -> None:
    provider = _FakeMeasurementProvider(_valid_atom_response())

    with pytest.raises(ValueError, match="requires synthetic evidence"):
        run_n4_atom_measurement(
            (_case(),),
            provider=provider,
            execute=True,
            execution_context=N4MeasurementExecutionContext(synthetic_evidence=False),
        )

    assert provider.requests == []


def test_n4_measurement_aborts_before_provider_call_when_persisted_state_is_requested() -> None:
    provider = _FakeMeasurementProvider(_valid_atom_response())

    with pytest.raises(ValueError, match="cannot attach to persisted report state"):
        run_n4_atom_measurement(
            (_case(),),
            provider=provider,
            execute=True,
            execution_context=N4MeasurementExecutionContext(report_thread_attached=True),
        )

    assert provider.requests == []


def test_n4_measurement_call_cap_aborts_before_provider_call() -> None:
    provider = _FakeMeasurementProvider(_valid_atom_response())
    cases = tuple(_case(f"Use synthetic scenario {index}.") for index in range(N4_MEASUREMENT_CALL_CAP + 1))

    with pytest.raises(ValueError, match="call cap exceeded"):
        run_n4_atom_measurement(cases, provider=provider, execute=True)

    assert provider.requests == []


def test_n4_measurement_run_metadata_is_closed_and_records_explicit_provider_selection() -> None:
    metadata = build_n4_measurement_run_metadata(
        provider_selection="gemini",
        execution_enabled=True,
        provider_resolved=True,
        case_count=N4_MEASUREMENT_CALL_CAP,
        execution_context=N4MeasurementExecutionContext(),
    ).as_dict()

    assert metadata == {
        "provider_selection": "gemini",
        "provider_resolution": "resolved",
        "execution_enabled": True,
        "synthetic_evidence_verified": True,
        "case_count": N4_MEASUREMENT_CALL_CAP,
        "call_cap": N4_MEASUREMENT_CALL_CAP,
    }


def test_n4_measurement_teardown_closes_only_an_injected_closable_provider() -> None:
    provider = _FakeMeasurementProvider(_valid_atom_response())
    provider.closed = False

    def close() -> None:
        provider.closed = True

    provider.close = close
    teardown_n4_measurement_provider(provider)

    assert provider.closed is True


def test_n4_measurement_sealed_export_contains_no_synthetic_atom_prose() -> None:
    cases = build_synthetic_n4_cases()
    records = run_n4_atom_measurement(cases)

    sealed = json.loads(serialize_n4_measurement_records(records, corpus_partition="sealed"))
    development = json.loads(serialize_n4_measurement_records(records, corpus_partition="development"))

    assert sealed
    assert all(set(record) == set(N4_MEASUREMENT_RECORD_FIELDS) for record in sealed)
    exported = json.dumps((sealed, development))
    assert "saved review remains bounded" not in exported
    assert "malformed synthetic atom response" not in exported


def test_n4_measurement_runs_composition_and_validators_for_every_role() -> None:
    cases = tuple(
        next(case for case in build_synthetic_n4_cases() if case.role_name == role_name and case.case_id < 4)
        for role_name in ("risk_management_agent", "technical_analyst", "fundamentals_analyst", "news_analyst")
    )

    class _RequestDrivenFake(_FakeMeasurementProvider):
        def complete(self, request):
            self.requests.append(request)
            return LLMProviderResponse(
                request_id=request.request_id,
                role_name=request.role_name,
                status="ok",
                provider=self.provider_name,
                model=self.model,
                prompt_version=request.prompt_version,
                content_markdown=synthetic_response_for_measurement_request(request),
                is_mock=True,
                finish_reason="stop",
            )

    provider = _RequestDrivenFake(None)
    records = run_n4_atom_measurement(cases, provider=provider, execute=True)

    assert {record.role_name for record in records} == {case.role_name for case in cases}
    assert all(record.section_outcome_code == "accepted" for record in records)
    assert all(record.composed_words_pre_drop is not None for record in records)
    assert all(record.composed_words_post_drop is not None for record in records)
    assert all(record.window_low is not None and record.window_high is not None for record in records)


def test_n4_measurement_sends_distinct_synthetic_instructions_within_one_role() -> None:
    cases = tuple(case for case in build_synthetic_n4_cases() if case.role_name == "risk_management_agent")[:5]

    class _RequestDrivenFake(_FakeMeasurementProvider):
        def complete(self, request):
            self.requests.append(request)
            return LLMProviderResponse(
                request_id=request.request_id,
                role_name=request.role_name,
                status="ok",
                provider=self.provider_name,
                model=self.model,
                prompt_version=request.prompt_version,
                content_markdown=synthetic_response_for_measurement_request(request),
                is_mock=True,
                finish_reason="stop",
            )

    provider = _RequestDrivenFake(None)
    run_n4_atom_measurement(cases, provider=provider, execute=True)

    user_messages = {request.messages[-1].content for request in provider.requests}
    assert len(user_messages) == len(cases)
    assert all("Synthetic evidence instruction follows." in content for content in user_messages)


def test_n4_measurement_sends_each_development_and_sealed_instruction_to_fake_provider() -> None:
    cases = build_synthetic_n4_cases()

    class _RequestDrivenFake(_FakeMeasurementProvider):
        def complete(self, request):
            self.requests.append(request)
            return LLMProviderResponse(
                request_id=request.request_id,
                role_name=request.role_name,
                status="ok",
                provider=self.provider_name,
                model=self.model,
                prompt_version=request.prompt_version,
                content_markdown=synthetic_response_for_measurement_request(request),
                is_mock=True,
                finish_reason="stop",
            )

    provider = _RequestDrivenFake(None)
    run_n4_atom_measurement(cases, provider=provider, execute=True)

    assert len(provider.requests) == len(cases)
    assert all(
        case.synthetic_instruction in request.messages[-1].content
        for case, request in zip(cases, provider.requests, strict=True)
    )
    assert {case.corpus_partition for case in cases} == {"development", "sealed"}


def test_n4_measurement_uses_current_composer_and_unchanged_validator(monkeypatch) -> None:
    provider = _FakeMeasurementProvider(_valid_atom_response())
    composed = 0
    validated = 0
    original_compose = measurement.runner._compose_n4_analyst_section
    original_validate = measurement.validate_p36_risk_analysis_section

    def _compose(*args, **kwargs):
        nonlocal composed
        composed += 1
        return original_compose(*args, **kwargs)

    def _validate(*args, **kwargs):
        nonlocal validated
        validated += 1
        return original_validate(*args, **kwargs)

    monkeypatch.setattr(measurement.runner, "_compose_n4_analyst_section", _compose)
    monkeypatch.setattr(measurement, "validate_p36_risk_analysis_section", _validate)

    (record,) = run_n4_atom_measurement((_case(),), provider=provider, execute=True)

    assert composed >= 2
    assert validated == 1
    assert record.section_outcome_code == "accepted"


def test_n4_measurement_known_invalid_atom_uses_existing_closed_outcome() -> None:
    invalid = json.loads(_valid_atom_response())
    invalid["atoms"][0]["text"] = "the saved review contains 7 bounded observations"
    provider = _FakeMeasurementProvider(json.dumps(invalid))

    (record,) = run_n4_atom_measurement((_case(),), provider=provider, execute=True)

    assert record.per_atom_outcome_codes[0] == "no_facts_number"
    assert record.required_functions_missing_count == 1
    assert record.section_outcome_code == "no_facts_number"
