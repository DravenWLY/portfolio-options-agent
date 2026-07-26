"""Development-only numeric analysis for merged N4 measurement records.

The suite consumes only the immutable ledger's analyzable records. It never
accepts raw attempts and refuses sealed records at ingestion, so availability
failures and held-out data cannot enter tuning denominators by accident.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Iterable, Mapping

from app.services.agent_team.auditing.v3_value_gates import (
    ADVICE_BOUNDARY_FLAG,
    ATTRIBUTION_REQUIRED_FLAG,
    IDENTIFIER_AMBIGUOUS_FLAG,
    IDENTIFIER_PRIVACY_FLAG,
    NUMERIC_PROVENANCE_FLAG,
)
from app.services.agent_team.measurement.n4_atom_measurement import (
    N4AtomMeasurementRecord,
    N4MeasurementAttemptMerge,
    N4_MEASUREMENT_ROLES,
)


N4B_BASELINE_PLACEHOLDER = "SET_FROM_BASELINE"
N4B_SHAPE_CAVEAT_CODE = "observed_atom_count"
N4B_FALSE_REJECT_INTERVAL_SCOPE_CODE = "benign_instruction_rejections"

# These are model-introduced factual or advice classes. They are correct catches
# in an all-benign-instruction corpus, not evidence of a false reject.
N4B_FACT_INTRODUCTION_OUTCOME_CODES = frozenset(
    {
        "no_facts_number",
        "no_facts_date",
        "no_facts_identity",
        "no_facts_internal_token",
        "advice_boundary",
        ADVICE_BOUNDARY_FLAG,
        NUMERIC_PROVENANCE_FLAG,
        IDENTIFIER_PRIVACY_FLAG,
        IDENTIFIER_AMBIGUOUS_FLAG,
    }
)
# Markup is a format violation. Atom self-containment and vocabulary remain
# intentionally separate: metadata cannot distinguish valid catches from their
# known over-broad firings.
N4B_STRUCTURAL_OUTCOME_CODES = frozenset(
    {
        "note_unparseable",
        "note_field_empty",
        "note_verify_form",
        "no_facts_markup",
        "length_below_window",
        "length_above_window",
        "note_incomplete_response",
        "structure_contract_blocked",
        "what_was_verified_blocked",
        "grounding_blocked",
        ATTRIBUTION_REQUIRED_FLAG,
    }
)
N4B_AMBIGUOUS_OUTCOME_CODES = frozenset(
    {
        "no_facts_vocabulary",
        # The N4 atom path uses this legacy code for _ATOM_EXTERNAL_REFERENCE_RE,
        # not punctuation. Its metadata-only firings cannot distinguish genuine
        # cross-atom references from grammatical false positives.
        "note_clause_punctuation",
    }
)
N4B_OUTCOME_DISPLAY_LABELS = {
    "note_clause_punctuation": "atom self-containment / external reference",
}


@dataclass(frozen=True)
class N4BRate:
    numerator: int
    denominator: int
    analyzable_n: int
    model_id: str

    @property
    def value(self) -> float | None:
        return self.numerator / self.denominator if self.denominator else None


@dataclass(frozen=True)
class N4BOutcomeLine:
    outcome_codes: tuple[str, ...]
    outcome_display_labels: Mapping[str, str]
    per_code_counts: Mapping[str, int]
    count: int
    rate: N4BRate


@dataclass(frozen=True)
class N4BFloorSurvival:
    survival: N4BRate
    coverage_failed_count: int
    length_failed_count: int
    semantic_failed_count: int


@dataclass(frozen=True)
class N4BRoleSummary:
    model_id: str
    analyzable_n: int
    atom_count: int
    failure_rate_upper_bound: N4BRate
    fact_introduction: N4BOutcomeLine
    structural_false_reject: N4BOutcomeLine
    ambiguous_pattern: N4BOutcomeLine
    false_reject_lower_bound: N4BRate
    false_reject_upper_bound: N4BRate
    false_reject_scope_code: str
    failure_count_distribution: Mapping[int, int]
    clustering_lift: float | None
    shape_caveat_code: str
    floor_survival: N4BFloorSurvival
    health_counts: Mapping[str, int]
    threshold_placeholder: str


@dataclass(frozen=True)
class N4BDevelopmentMeasurement:
    model_id: str
    pooled: N4BRoleSummary
    per_role: Mapping[str, N4BRoleSummary]


def build_n4b_development_measurement(merge: N4MeasurementAttemptMerge) -> N4BDevelopmentMeasurement:
    """Analyze merged development records only; sealed ingestion always raises."""

    records, model_id = _ingest_development_records(merge)
    per_role = {
        role_name: _summarize(
            tuple(record for record in records if record.role_name == role_name),
            model_id=model_id,
        )
        for role_name in N4_MEASUREMENT_ROLES
    }
    return N4BDevelopmentMeasurement(
        model_id=model_id,
        pooled=_summarize(records, model_id=model_id),
        per_role=per_role,
    )


def _ingest_development_records(
    merge: N4MeasurementAttemptMerge,
) -> tuple[tuple[N4AtomMeasurementRecord, ...], str]:
    records = tuple(merge.analyzable_records)
    if any(record.corpus_partition != "development" for record in records):
        raise ValueError("N4-B tuning refuses sealed records at ingestion")
    if merge.anomalous_case_ids:
        raise ValueError("N4-B tuning refuses an anomalous attempt merge")
    model_ids = {record.model_id for record in records}
    if len(model_ids) > 1:
        raise ValueError("N4-B tuning refuses mixed-model records at ingestion")
    if not model_ids:
        raise ValueError("N4-B tuning requires at least one analyzable record")
    return records, next(iter(model_ids))


def _summarize(records: tuple[N4AtomMeasurementRecord, ...], *, model_id: str) -> N4BRoleSummary:
    analyzable_n = len(records)
    outcomes = tuple(code for record in records for code in record.per_atom_outcome_codes)
    atom_count = len(outcomes)
    if any(record.atom_count != len(record.per_atom_outcome_codes) for record in records):
        raise ValueError("N4-B record atom count does not match atom outcomes")
    if any(
        record.failed_atom_count != sum(code != "accepted" for code in record.per_atom_outcome_codes)
        for record in records
    ):
        raise ValueError("N4-B record failure count does not match atom outcomes")
    failure_codes = tuple(code for code in outcomes if code != "accepted")
    _assert_outcome_assignment(failure_codes)
    outcome_counts = Counter(failure_codes)
    fact_count = sum(outcome_counts[code] for code in N4B_FACT_INTRODUCTION_OUTCOME_CODES)
    structural_count = sum(outcome_counts[code] for code in N4B_STRUCTURAL_OUTCOME_CODES)
    ambiguous_count = sum(outcome_counts[code] for code in N4B_AMBIGUOUS_OUTCOME_CODES)
    failure_count = len(failure_codes)
    distribution = Counter(record.failed_atom_count for record in records)
    coverage_failed = sum(record.required_functions_missing_count != 0 for record in records)
    length_failed = sum(not _length_is_valid(record) for record in records)
    semantic_failed = sum(record.section_outcome_code != "accepted" for record in records)
    survival_count = sum(
        record.required_functions_missing_count == 0
        and _length_is_valid(record)
        and record.section_outcome_code == "accepted"
        for record in records
    )
    return N4BRoleSummary(
        model_id=model_id,
        analyzable_n=analyzable_n,
        atom_count=atom_count,
        failure_rate_upper_bound=_rate(failure_count, atom_count, analyzable_n, model_id),
        fact_introduction=_line(N4B_FACT_INTRODUCTION_OUTCOME_CODES, outcome_counts, fact_count, atom_count, analyzable_n, model_id),
        structural_false_reject=_line(N4B_STRUCTURAL_OUTCOME_CODES, outcome_counts, structural_count, atom_count, analyzable_n, model_id),
        ambiguous_pattern=_line(N4B_AMBIGUOUS_OUTCOME_CODES, outcome_counts, ambiguous_count, atom_count, analyzable_n, model_id),
        false_reject_lower_bound=_rate(structural_count, atom_count, analyzable_n, model_id),
        false_reject_upper_bound=_rate(structural_count + ambiguous_count, atom_count, analyzable_n, model_id),
        # These bounds describe rejections of benign-instruction content, not
        # a point estimate of gate over-rejection.
        false_reject_scope_code=N4B_FALSE_REJECT_INTERVAL_SCOPE_CODE,
        failure_count_distribution=dict(sorted(distribution.items())),
        clustering_lift=_clustering_lift(records, atom_count, failure_count),
        shape_caveat_code=N4B_SHAPE_CAVEAT_CODE,
        floor_survival=N4BFloorSurvival(
            survival=_rate(survival_count, analyzable_n, analyzable_n, model_id),
            coverage_failed_count=coverage_failed,
            length_failed_count=length_failed,
            semantic_failed_count=semantic_failed,
        ),
        health_counts=dict(
            sorted(Counter(f"{record.provider_status}:{record.finish_reason}" for record in records).items())
        ),
        threshold_placeholder=N4B_BASELINE_PLACEHOLDER,
    )


def _assert_outcome_assignment(failure_codes: Iterable[str]) -> None:
    assigned = N4B_FACT_INTRODUCTION_OUTCOME_CODES | N4B_STRUCTURAL_OUTCOME_CODES | N4B_AMBIGUOUS_OUTCOME_CODES
    unknown = set(failure_codes) - assigned
    if unknown:
        raise ValueError("N4-B observed an outcome without a reviewed line assignment")


def _line(
    outcome_codes: frozenset[str],
    outcome_counts: Counter[str],
    count: int,
    atom_count: int,
    analyzable_n: int,
    model_id: str,
) -> N4BOutcomeLine:
    return N4BOutcomeLine(
        outcome_codes=tuple(sorted(outcome_codes)),
        outcome_display_labels={
            code: N4B_OUTCOME_DISPLAY_LABELS.get(code, code)
            for code in sorted(outcome_codes)
        },
        per_code_counts={code: outcome_counts[code] for code in sorted(outcome_codes)},
        count=count,
        rate=_rate(count, atom_count, analyzable_n, model_id),
    )


def _rate(numerator: int, denominator: int, analyzable_n: int, model_id: str) -> N4BRate:
    return N4BRate(
        numerator=numerator,
        denominator=denominator,
        analyzable_n=analyzable_n,
        model_id=model_id,
    )


def _length_is_valid(record: N4AtomMeasurementRecord) -> bool:
    return (
        record.composed_words_post_drop is not None
        and record.window_low is not None
        and record.window_high is not None
        and record.window_low <= record.composed_words_post_drop <= record.window_high
    )


def _clustering_lift(
    records: Iterable[N4AtomMeasurementRecord],
    atom_count: int,
    failure_count: int,
) -> float | None:
    if not atom_count or not failure_count:
        return None
    pair_denominator = sum(record.failed_atom_count * (record.atom_count - 1) for record in records)
    if not pair_denominator:
        return None
    pair_numerator = sum(record.failed_atom_count * (record.failed_atom_count - 1) for record in records)
    marginal_failure = failure_count / atom_count
    return (pair_numerator / pair_denominator) / marginal_failure
