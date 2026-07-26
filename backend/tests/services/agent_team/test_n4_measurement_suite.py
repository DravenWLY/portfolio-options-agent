from __future__ import annotations

from dataclasses import replace
import random

import pytest

from app.services.agent_team.llm_clients.contracts import LLMProviderResponse
from app.services.agent_team.measurement.n4_atom_measurement import (
    N4AtomMeasurementRecord,
    build_synthetic_n4_cases,
    merge_n4_measurement_attempts,
    run_n4_atom_measurement,
    synthetic_response_for_measurement_request,
)
from app.services.agent_team.measurement.n4_measurement_suite import (
    N4B_AMBIGUOUS_OUTCOME_CODES,
    N4B_BASELINE_PLACEHOLDER,
    N4B_FACT_INTRODUCTION_OUTCOME_CODES,
    N4B_FALSE_REJECT_INTERVAL_SCOPE_CODE,
    N4B_STRUCTURAL_OUTCOME_CODES,
    build_n4b_development_measurement,
)
from app.services.agent_team.measurement import n4_measurement_suite as suite


class _RequestDrivenProvider:
    provider_name = "n4-suite-fake"
    model = "n4-suite-fake-v1"

    def complete(self, request):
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


class _QuotaProvider(_RequestDrivenProvider):
    def complete(self, request):
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status="quota_exceeded",
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=None,
            is_mock=True,
            finish_reason="unknown",
        )


def _development_cases(count: int = 2):
    return tuple(case for case in build_synthetic_n4_cases() if case.corpus_partition == "development")[:count]


def test_n4b_refuses_sealed_records_at_tuning_ingestion_boundary() -> None:
    sealed_case = next(case for case in build_synthetic_n4_cases() if case.corpus_partition == "sealed")
    record = run_n4_atom_measurement((sealed_case,), provider=_RequestDrivenProvider(), execute=True)[0]
    merge = merge_n4_measurement_attempts((sealed_case,), (record,))

    with pytest.raises(ValueError, match="refuses sealed records at ingestion"):
        build_n4b_development_measurement(merge)


def test_n4b_consumes_only_merged_analyzable_records_and_prints_analyzable_n() -> None:
    first, second = _development_cases()
    accepted = run_n4_atom_measurement((first,), provider=_RequestDrivenProvider(), execute=True)[0]
    unavailable = run_n4_atom_measurement((second,), provider=_QuotaProvider(), execute=True)[0]
    merge = merge_n4_measurement_attempts((first, second), (accepted, unavailable))

    summary = build_n4b_development_measurement(merge).pooled

    assert merge.analyzable_n == 1
    assert merge.reask_case_ids == (second.case_id,)
    assert summary.analyzable_n == 1
    assert summary.model_id == "synthetic"
    assert summary.failure_rate_upper_bound.analyzable_n == 1
    assert summary.failure_rate_upper_bound.model_id == "synthetic"
    assert summary.floor_survival.survival.analyzable_n == 1
    assert summary.health_counts == {"ok:stop": 1}


def test_n4b_assigns_fact_structural_and_ambiguous_outcomes_to_distinct_lines() -> None:
    (case,) = _development_cases(1)
    accepted = run_n4_atom_measurement((case,), provider=_RequestDrivenProvider(), execute=True)[0]
    measured = replace(
        accepted,
        atom_count=3,
        per_atom_function_codes=("scope_coverage", "input_vintage", "verification"),
        per_atom_claim_types=("evidential", "evidential", "evidential"),
        per_atom_outcome_codes=("no_facts_number", "no_facts_markup", "note_clause_punctuation"),
        failed_atom_count=3,
        required_functions_missing_count=0,
        section_outcome_code="accepted",
    )
    merge = merge_n4_measurement_attempts((case,), (measured,))

    summary = build_n4b_development_measurement(merge).pooled

    assert summary.fact_introduction.count == 1
    assert summary.structural_false_reject.count == 1
    assert summary.ambiguous_pattern.count == 1
    assert summary.fact_introduction.per_code_counts["no_facts_number"] == 1
    assert summary.structural_false_reject.per_code_counts["no_facts_markup"] == 1
    assert summary.ambiguous_pattern.per_code_counts["note_clause_punctuation"] == 1
    assert (
        summary.ambiguous_pattern.outcome_display_labels["note_clause_punctuation"]
        == "atom self-containment / external reference"
    )
    assert summary.false_reject_lower_bound.numerator == 1
    assert summary.false_reject_upper_bound.numerator == 2
    assert summary.false_reject_scope_code == N4B_FALSE_REJECT_INTERVAL_SCOPE_CODE
    assert "no_facts_number" in N4B_FACT_INTRODUCTION_OUTCOME_CODES
    assert "no_facts_markup" in N4B_STRUCTURAL_OUTCOME_CODES
    assert "no_facts_vocabulary" in N4B_AMBIGUOUS_OUTCOME_CODES
    assert "note_clause_punctuation" in N4B_AMBIGUOUS_OUTCOME_CODES
    assert "note_clause_punctuation" not in N4B_STRUCTURAL_OUTCOME_CODES


def test_n4b_exposes_every_role_floor_decomposition() -> None:
    cases = _development_cases(4)
    records = run_n4_atom_measurement(cases, provider=_RequestDrivenProvider(), execute=True)
    merge = merge_n4_measurement_attempts(cases, records)

    measurement = build_n4b_development_measurement(merge)

    assert set(measurement.per_role) == {
        "risk_management_agent",
        "technical_analyst",
        "fundamentals_analyst",
        "news_analyst",
    }
    for summary in measurement.per_role.values():
        decomposition = summary.floor_survival
        assert decomposition.coverage_failed_count >= 0
        assert decomposition.length_failed_count >= 0
        assert decomposition.semantic_failed_count >= 0


def test_n4b_floor_survival_uses_the_real_accepted_section_outcome_code() -> None:
    first, second = _development_cases()
    records = run_n4_atom_measurement((first, second), provider=_RequestDrivenProvider(), execute=True)
    semantic_failure = replace(records[1], section_outcome_code="note_field_empty")
    merge = merge_n4_measurement_attempts((first, second), (records[0], semantic_failure))

    summary = build_n4b_development_measurement(merge).pooled

    assert summary.floor_survival.survival.numerator == 1
    assert summary.floor_survival.survival.denominator == 2
    assert summary.floor_survival.semantic_failed_count == 1
    assert summary.threshold_placeholder == N4B_BASELINE_PLACEHOLDER


def test_n4b_rejects_an_observed_failure_without_a_reviewed_line_assignment() -> None:
    (case,) = _development_cases(1)
    accepted = run_n4_atom_measurement((case,), provider=_RequestDrivenProvider(), execute=True)[0]
    unassigned = replace(
        accepted,
        atom_count=1,
        per_atom_function_codes=("scope_coverage",),
        per_atom_claim_types=("evidential",),
        per_atom_outcome_codes=("unreviewed_outcome",),
        failed_atom_count=1,
    )
    merge = merge_n4_measurement_attempts((case,), (unassigned,))

    with pytest.raises(ValueError, match="without a reviewed line assignment"):
        build_n4b_development_measurement(merge)


def test_n4b_refuses_mixed_model_analyzable_records_at_ingestion() -> None:
    first, second = _development_cases()
    records = run_n4_atom_measurement((first, second), provider=_RequestDrivenProvider(), execute=True)
    mixed = replace(records[1], model_id="gemini-3.1-flash-lite")
    merge = merge_n4_measurement_attempts((first, second), (records[0], mixed))

    with pytest.raises(ValueError, match="refuses mixed-model records at ingestion"):
        build_n4b_development_measurement(merge)


@pytest.mark.parametrize("atom_count", (7, 11))
def test_n4b_pairwise_lift_is_one_for_independent_atom_failures(atom_count: int) -> None:
    randomizer = random.Random(20260725 + atom_count)
    records = []
    for case_id in range(8_000):
        outcomes = tuple("note_field_empty" if randomizer.random() < 0.2 else "accepted" for _ in range(atom_count))
        failures = sum(code != "accepted" for code in outcomes)
        records.append(
            N4AtomMeasurementRecord(
                role_name="risk_management_agent",
                model_id="synthetic",
                case_id=case_id,
                attempt_number=1,
                attempt_index=case_id + 1,
                corpus_partition="development",
                provider_status="ok",
                finish_reason="stop",
                atom_count=atom_count,
                per_atom_function_codes=("scope_coverage",) * atom_count,
                per_atom_claim_types=("evidential",) * atom_count,
                per_atom_outcome_codes=outcomes,
                failed_atom_count=failures,
                required_functions_missing_count=0,
                section_outcome_code="accepted",
                composed_words_pre_drop=125,
                composed_words_post_drop=125,
                window_low=125,
                window_high=450,
            )
        )

    lift = suite._clustering_lift(records, atom_count * len(records), sum(record.failed_atom_count for record in records))

    assert lift == pytest.approx(1.0, abs=0.04)
