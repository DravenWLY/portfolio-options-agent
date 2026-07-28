from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.agent_team.llm_clients.contracts import LLMProviderResponse
from app.services.agent_team.measurement.n4_atom_measurement import (
    N4_FIRST_RECORD_DIAGNOSTIC_FIELDS,
    N4MeasurementExecutionContext,
    N4_MEASUREMENT_MODEL_IDS,
    N4_REASK_ANTI_BIAS_INVARIANT,
    N4_MEASUREMENT_RECORD_FIELDS,
    N4_MEASUREMENT_SESSION_SUMMARY_FIELDS,
    N4_MEASUREMENT_CALL_CAP,
    N4SyntheticMeasurementCase,
    build_n4_first_record_diagnostic,
    build_n4_measurement_session_summary,
    backfill_initial_n4_measurement_attempts,
    backfill_n4_measurement_model_id,
    build_n4_measurement_run_metadata,
    build_synthetic_n4_cases,
    resolve_n4_measurement_reports_root,
    merge_n4_measurement_attempts,
    run_n4_atom_measurement,
    select_n4_measurement_provider,
    serialize_n4_measurement_records,
    synthetic_response_for_measurement_request,
    teardown_n4_measurement_provider,
    write_n4_measurement_session_outputs,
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
                for function in (
                    "scope_coverage",
                    "input_vintage",
                    "dominant_limitation",
                    "verification",
                    "scope_coverage",
                    "input_vintage",
                    "dominant_limitation",
                    "verification",
                )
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
    assert record.model_id == "synthetic"
    assert record.per_atom_outcome_codes == ("accepted",) * 8
    assert record.required_functions_missing_count == 0
    assert record.composed_words_pre_drop is not None
    assert record.composed_words_post_drop is not None
    assert (record.window_low, record.window_high) == (125, 450)
    assert provider.requests[0].messages[0].content == P36_RISK_SYSTEM_PROMPT


def test_n4_measurement_records_only_a_reviewed_google_model_id_before_the_call() -> None:
    provider = _FakeMeasurementProvider(_valid_atom_response())
    provider.provider_name = "google"
    provider.model = "gemini-3.1-flash-lite"

    (record,) = run_n4_atom_measurement((_case(),), provider=provider, execute=True)

    assert record.model_id == "gemini-3.1-flash-lite"
    assert len(provider.requests) == 1


def test_n4_measurement_rejects_an_unreviewed_google_model_before_the_call() -> None:
    provider = _FakeMeasurementProvider(_valid_atom_response())
    provider.provider_name = "google"
    provider.model = "unreviewed-google-model"

    with pytest.raises(ValueError, match="unreviewed model"):
        run_n4_atom_measurement((_case(),), provider=provider, execute=True)

    assert provider.requests == []


def test_n4_measurement_malformed_response_records_only_closed_metadata() -> None:
    malformed = "not atom json and never retained"
    provider = _FakeMeasurementProvider(malformed)

    (record,) = run_n4_atom_measurement((_case(),), provider=provider, execute=True)
    serialized = serialize_n4_measurement_records((record,))

    assert record.section_outcome_code == "note_unparseable"
    assert record.atom_count == 0
    assert malformed not in serialized
    assert set(json.loads(serialized)[0]) == set(N4_MEASUREMENT_RECORD_FIELDS)


def test_n4_measurement_session_outputs_write_closed_records_and_summary(tmp_path) -> None:
    provider = _FakeMeasurementProvider(_valid_atom_response())
    records = run_n4_atom_measurement((_case(),), provider=provider, execute=True)
    reports_root = tmp_path / "reports"

    receipt = write_n4_measurement_session_outputs(
        reports_root,
        records=records,
        records_filename="session-records.json",
        summary_filename="session-summary.json",
    )

    assert receipt.summary_written is True
    assert set(receipt.summary_payload) == set(N4_MEASUREMENT_SESSION_SUMMARY_FIELDS)
    assert json.loads(receipt.records_path.read_text()) == json.loads(serialize_n4_measurement_records(records))
    assert json.loads(receipt.summary_path.read_text()) == receipt.summary_payload
    assert "saved review remains bounded" not in receipt.records_path.read_text()


def test_n4_measurement_summary_write_failure_keeps_records_and_collected_summary(tmp_path, monkeypatch) -> None:
    provider = _FakeMeasurementProvider(_valid_atom_response())
    records = run_n4_atom_measurement((_case(),), provider=provider, execute=True)
    reports_root = tmp_path / "reports"
    original_write = measurement._atomic_write_json

    def fail_summary(path, payload) -> None:
        if path.name == "session-summary.json":
            raise TypeError("synthetic serialization failure")
        original_write(path, payload)

    monkeypatch.setattr(measurement, "_atomic_write_json", fail_summary)

    receipt = write_n4_measurement_session_outputs(
        reports_root,
        records=records,
        records_filename="session-records.json",
        summary_filename="session-summary.json",
    )

    assert receipt.summary_written is False
    assert receipt.records_path.exists()
    assert not receipt.summary_path.exists()
    assert json.loads(receipt.records_path.read_text()) == json.loads(serialize_n4_measurement_records(records))
    assert receipt.summary_payload == build_n4_measurement_session_summary(records)


def test_n4_measurement_summary_build_failure_keeps_records_without_summary_payload(tmp_path, monkeypatch) -> None:
    provider = _FakeMeasurementProvider(_valid_atom_response())
    records = run_n4_atom_measurement((_case(),), provider=provider, execute=True)
    reports_root = tmp_path / "reports"

    def fail_build(_records):
        raise ValueError("synthetic summary validation failure")

    monkeypatch.setattr(measurement, "build_n4_measurement_session_summary", fail_build)

    receipt = write_n4_measurement_session_outputs(
        reports_root,
        records=records,
        records_filename="session-records.json",
        summary_filename="session-summary.json",
    )

    assert receipt.summary_written is False
    assert receipt.summary_payload == {}
    assert receipt.records_path.exists()
    assert not receipt.summary_path.exists()
    assert json.loads(receipt.records_path.read_text()) == json.loads(serialize_n4_measurement_records(records))


def test_n4_measurement_backfills_initial_records_only_after_canonical_order_validation() -> None:
    cases = build_synthetic_n4_cases()[:2]
    provider = _FakeMeasurementProvider(_valid_atom_response())
    records = run_n4_atom_measurement(cases, provider=provider, execute=True)
    legacy_records = []
    for record in records:
        payload = record.as_dict()
        payload.pop("case_id")
        payload.pop("attempt_number")
        legacy_records.append(payload)

    backfilled = backfill_initial_n4_measurement_attempts(legacy_records)

    assert [(record["case_id"], record["attempt_number"], record["attempt_index"]) for record in backfilled] == [
        (0, 1, 1),
        (1, 1, 2),
    ]
    assert {record["model_id"] for record in backfilled} == {"gemini-2.5-flash-lite"}
    legacy_records[1]["role_name"] = "risk_management_agent"
    with pytest.raises(ValueError, match="canonical corpus"):
        backfill_initial_n4_measurement_attempts(legacy_records)


def test_n4_measurement_backfills_one_closed_model_id_without_mutating_legacy_records() -> None:
    provider = _FakeMeasurementProvider(_valid_atom_response())
    (record,) = run_n4_atom_measurement((_case(),), provider=provider, execute=True)
    legacy = record.as_dict()
    legacy.pop("model_id")

    (backfilled,) = backfill_n4_measurement_model_id((legacy,), model_id="gemini-2.5-flash-lite")

    assert "model_id" not in legacy
    assert backfilled["model_id"] == "gemini-2.5-flash-lite"
    assert set(backfilled) == set(N4_MEASUREMENT_RECORD_FIELDS)
    with pytest.raises(ValueError, match="already model-labeled"):
        backfill_n4_measurement_model_id((backfilled,), model_id="gemini-2.5-flash-lite")
    with pytest.raises(ValueError, match="reviewed live model"):
        backfill_n4_measurement_model_id((legacy,), model_id="unreviewed-model")
    malformed = dict(legacy, role_name="news_analyst")
    with pytest.raises(ValueError, match="canonical corpus"):
        backfill_n4_measurement_model_id((malformed,), model_id="gemini-2.5-flash-lite")
    assert N4_MEASUREMENT_MODEL_IDS == {
        "synthetic",
        "gemini-2.5-flash-lite",
        "gemini-3.1-flash-lite",
    }


def test_n4_measurement_merge_reasks_only_absent_ok_records_never_content_failures() -> None:
    cases = build_synthetic_n4_cases()[:2]
    content_failure_provider = _FakeMeasurementProvider("{}")
    availability_failure_provider = _FakeMeasurementProvider(None, status="quota_exceeded")
    content_failure = run_n4_atom_measurement((cases[0],), provider=content_failure_provider, execute=True)[0]
    availability_failure = run_n4_atom_measurement(
        (cases[1],),
        provider=availability_failure_provider,
        execute=True,
        attempt_numbers_by_case={cases[1].case_id: 2},
    )[0]

    merged = merge_n4_measurement_attempts(cases, (content_failure, availability_failure))

    assert content_failure.provider_status == "ok"
    assert content_failure.section_outcome_code == "note_field_empty"
    assert merged.analyzable_n == 1
    assert merged.analyzable_records == (content_failure,)
    assert merged.reask_case_ids == (cases[1].case_id,)
    assert merged.anomalous_case_ids == ()
    assert "never re-ask because a content outcome failed validation" in N4_REASK_ANTI_BIAS_INVARIANT


def test_n4_measurement_merge_reports_multiple_ok_attempts_as_scheduler_anomaly() -> None:
    case = build_synthetic_n4_cases()[0]
    first_provider = _FakeMeasurementProvider(_valid_atom_response())
    second_provider = _FakeMeasurementProvider(_valid_atom_response())
    first = run_n4_atom_measurement((case,), provider=first_provider, execute=True)[0]
    second = run_n4_atom_measurement(
        (case,),
        provider=second_provider,
        execute=True,
        attempt_numbers_by_case={case.case_id: 2},
    )[0]

    merged = merge_n4_measurement_attempts((case,), (first, second))

    assert merged.analyzable_records == ()
    assert merged.reask_case_ids == ()
    assert merged.anomalous_case_ids == (case.case_id,)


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


def test_n4_measurement_one_invalid_duplicate_preserves_required_coverage() -> None:
    invalid = json.loads(_valid_atom_response())
    invalid["atoms"][0]["text"] = "the saved review contains 7 bounded observations"
    provider = _FakeMeasurementProvider(json.dumps(invalid))

    (record,) = run_n4_atom_measurement((_case(),), provider=provider, execute=True)

    assert record.per_atom_outcome_codes[0] == "no_facts_number"
    assert record.required_functions_missing_count == 0
    assert record.section_outcome_code == "accepted"


def test_n4_measurement_redundancy_floor_records_once_without_atom_diagnostics() -> None:
    payload = json.loads(_valid_atom_response())
    payload["atoms"] = payload["atoms"][:4]
    provider = _FakeMeasurementProvider(json.dumps(payload))

    (record,) = run_n4_atom_measurement((_case(),), provider=provider, execute=True)

    assert record.provider_status == "ok"
    assert record.section_outcome_code == "note_redundancy_floor"
    assert record.per_atom_function_codes == ()
    assert record.per_atom_claim_types == ()
    assert record.per_atom_outcome_codes == ()
    assert len(provider.requests) == 1
