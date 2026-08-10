"""Synthetic-only N4 atom-survival measurement.

The module intentionally keeps synthetic atom text transient. Its public record
contains only finite codes and integers, making it suitable for a later
authorized provider batch without creating a report artifact or prose archive.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Callable, Iterable, Literal, Mapping, Protocol

from app.services.agent_team.auditing.analyst_note import (
    AnalystAtom,
    check_n4_redundancy_floor,
    N4_REQUIRED_ROLE_FUNCTIONS,
    N4_ROLE_FUNCTIONS,
    parse_analyst_note_diagnostic,
    validate_n4_atoms,
)
from app.services.agent_team.auditing.v3_value_gates import (
    ADVICE_BOUNDARY_FLAG,
    ATTRIBUTION_REQUIRED_FLAG,
    GROUNDING_FLAG,
    IDENTIFIER_AMBIGUOUS_FLAG,
    IDENTIFIER_PRIVACY_FLAG,
    NUMERIC_PROVENANCE_FLAG,
    P36_PUBLIC_WORD_BOUNDS,
    P36_ROLE_PROMPT_VERSION,
    STRUCTURE_CONTRACT_FLAG,
    WHAT_WAS_VERIFIED_FLAG,
    validate_p36_public_analysis_section,
    validate_p36_risk_analysis_section,
)
from app.services.agent_team.llm_clients.contracts import (
    LLM_PROVIDER_STATUSES,
    LLMProviderMessage,
    LLMProviderRequest,
    LLMProviderResponse,
)
from app.services.agent_team.orchestration.p36_public_prompts import P36_PUBLIC_SYSTEM_PROMPTS
from app.services.agent_team.orchestration.p36_risk_prompt import P36_RISK_SYSTEM_PROMPT
from app.services.agent_team.orchestration import tool_mediated_runner as runner
from app.services.agent_team.tools import P36_CALC_TOOL_CONTRACT_VERSION, ToolResult


N4_MEASUREMENT_ROLES = (
    "risk_management_agent",
    "technical_analyst",
    "fundamentals_analyst",
    "news_analyst",
)
N4_MEASUREMENT_PARTITIONS = ("development", "sealed")
N4_MEASUREMENT_PROVIDER_SELECTIONS = ("fake", "gemini")
N4_MEASUREMENT_CALL_CAP = 120
N4_FIRST_RECORD_DIAGNOSTIC_FIELDS = (
    "parser_failure_code",
    "finish_reason",
    "provider_status",
    "content_empty",
    "json_object_found",
    "wrapped_in_code_fence",
    "has_leading_or_trailing_text",
    "content_length_bucket",
)
N4_MEASUREMENT_RECORD_FIELDS = (
    "role_name",
    "model_id",
    "case_id",
    "attempt_number",
    "attempt_index",
    "corpus_partition",
    "provider_status",
    "finish_reason",
    "atom_count",
    "per_atom_function_codes",
    "per_atom_claim_types",
    "per_atom_outcome_codes",
    "failed_atom_count",
    "required_functions_missing_count",
    "section_outcome_code",
    "composed_words_pre_drop",
    "composed_words_post_drop",
    "window_low",
    "window_high",
)
N4_MEASUREMENT_MODEL_IDS = frozenset(
    {
        "synthetic",
        "gemini-2.5-flash-lite",
        "gemini-3.1-flash-lite",
    }
)
N4_REASK_ANTI_BIAS_INVARIANT = (
    "Re-ask only when a case has no provider_status=ok record; never re-ask "
    "because a content outcome failed validation."
)
N4_MEASUREMENT_SESSION_SUMMARY_FIELDS = (
    "record_count",
    "session_sequence_low",
    "session_sequence_high",
    "per_partition_counts",
    "per_role_counts",
    "provider_status_counts",
    "section_outcome_counts",
)

_ROLE_CODES = frozenset(N4_MEASUREMENT_ROLES)
_PARTITION_CODES = frozenset(N4_MEASUREMENT_PARTITIONS)
_PROVIDER_SELECTION_CODES = frozenset(N4_MEASUREMENT_PROVIDER_SELECTIONS)
_FUNCTION_CODES = frozenset((*{code for values in N4_ROLE_FUNCTIONS.values() for code in values}, "unknown"))
_CLAIM_TYPE_CODES = frozenset({"evidential", "connective", "unknown"})
_OUTCOME_CODES = frozenset(
    {
        "accepted",
        "note_unparseable",
        "note_field_empty",
        "note_redundancy_floor",
        "note_fact_contract",
        "note_clause_punctuation",
        "note_verify_form",
        "no_facts_number",
        "no_facts_date",
        "no_facts_identity",
        "no_facts_internal_token",
        "no_facts_markup",
        "no_facts_vocabulary",
        "advice_boundary",
        "length_below_window",
        "length_above_window",
        "provider_unavailable",
        "note_incomplete_response",
        NUMERIC_PROVENANCE_FLAG,
        IDENTIFIER_PRIVACY_FLAG,
        IDENTIFIER_AMBIGUOUS_FLAG,
        ADVICE_BOUNDARY_FLAG,
        ATTRIBUTION_REQUIRED_FLAG,
        STRUCTURE_CONTRACT_FLAG,
        WHAT_WAS_VERIFIED_FLAG,
        GROUNDING_FLAG,
    }
)
_FINISH_REASONS = frozenset({"none", "stop", "length", "unknown"})
_CONTENT_LENGTH_BUCKETS = frozenset({"empty", "tiny", "short", "medium", "long"})
_WORD_RE = re.compile(r"[A-Za-z]+(?:-[A-Za-z]+)?")


class N4MeasurementProvider(Protocol):
    """Minimal injected boundary; a later authorized batch may supply Gemini."""

    provider_name: str
    model: str

    def complete(self, request: LLMProviderRequest) -> LLMProviderResponse:
        """Return one provider response."""


@dataclass(frozen=True)
class N4MeasurementExecutionContext:
    """Explicit containment declaration for a measurement-only provider batch."""

    synthetic_evidence: bool = True
    report_thread_attached: bool = False
    artifact_write_requested: bool = False
    saved_review_write_requested: bool = False
    database_write_requested: bool = False


@dataclass(frozen=True)
class N4MeasurementRunMetadata:
    """Closed execution metadata kept separately from the per-case export."""

    provider_selection: Literal["fake", "gemini"]
    provider_resolution: Literal["not_requested", "resolved"]
    execution_enabled: bool
    synthetic_evidence_verified: bool
    case_count: int
    call_cap: int = N4_MEASUREMENT_CALL_CAP

    def as_dict(self) -> dict[str, object]:
        payload = {
            "provider_selection": self.provider_selection,
            "provider_resolution": self.provider_resolution,
            "execution_enabled": self.execution_enabled,
            "synthetic_evidence_verified": self.synthetic_evidence_verified,
            "case_count": self.case_count,
            "call_cap": self.call_cap,
        }
        _validate_run_metadata_payload(payload)
        return payload


@dataclass(frozen=True)
class N4SyntheticMeasurementCase:
    """Transient synthetic input; never serialized by this module."""

    case_id: int
    role_name: Literal[
        "risk_management_agent",
        "technical_analyst",
        "fundamentals_analyst",
        "news_analyst",
    ]
    corpus_partition: Literal["development", "sealed"]
    template_identity: str
    synthetic_instruction: str


@dataclass(frozen=True)
class N4AtomMeasurementRecord:
    """The complete metadata-only record exported by the measurement runner.

    ``case_id`` is the corpus identity. ``attempt_number`` is the one-based
    re-ask count for that case. ``attempt_index`` is only a within-session
    sequence and has no analytic or merge meaning.
    """

    role_name: str
    model_id: str
    case_id: int
    attempt_number: int
    attempt_index: int
    corpus_partition: str
    provider_status: str
    finish_reason: str
    atom_count: int
    per_atom_function_codes: tuple[str, ...]
    per_atom_claim_types: tuple[str, ...]
    per_atom_outcome_codes: tuple[str, ...]
    failed_atom_count: int
    required_functions_missing_count: int
    section_outcome_code: str
    composed_words_pre_drop: int | None
    composed_words_post_drop: int | None
    window_low: int | None
    window_high: int | None

    def as_dict(self) -> dict[str, object]:
        return {
            "role_name": self.role_name,
            "model_id": self.model_id,
            "case_id": self.case_id,
            "attempt_number": self.attempt_number,
            "attempt_index": self.attempt_index,
            "corpus_partition": self.corpus_partition,
            "provider_status": self.provider_status,
            "finish_reason": self.finish_reason,
            "atom_count": self.atom_count,
            "per_atom_function_codes": self.per_atom_function_codes,
            "per_atom_claim_types": self.per_atom_claim_types,
            "per_atom_outcome_codes": self.per_atom_outcome_codes,
            "failed_atom_count": self.failed_atom_count,
            "required_functions_missing_count": self.required_functions_missing_count,
            "section_outcome_code": self.section_outcome_code,
            "composed_words_pre_drop": self.composed_words_pre_drop,
            "composed_words_post_drop": self.composed_words_post_drop,
            "window_low": self.window_low,
            "window_high": self.window_high,
        }


@dataclass(frozen=True)
class N4MeasurementSessionWriteReceipt:
    """Metadata-only result of independently persisted session outputs.

    ``summary_payload`` is retained in memory only when summary writing fails.
    A summary-build failure has no payload to retain, but records are already
    durable and can be used for an offline rebuild without provider content or
    exception text.
    """

    records_path: Path
    summary_path: Path
    summary_written: bool
    summary_payload: dict[str, object]


@dataclass(frozen=True)
class N4MeasurementAttemptMerge:
    """Closed-code merge result for immutable N4 measurement attempts."""

    analyzable_records: tuple[N4AtomMeasurementRecord, ...]
    reask_case_ids: tuple[int, ...]
    anomalous_case_ids: tuple[int, ...]

    @property
    def analyzable_n(self) -> int:
        return len(self.analyzable_records)


@dataclass(frozen=True)
class N4FirstRecordDiagnostic:
    """Closed structural metadata for the one-case real-provider shape gate.

    The provider content is inspected transiently and is never stored on this
    object, its dict projection, or the measurement-record export.
    """

    parser_failure_code: str
    finish_reason: str
    provider_status: str
    content_empty: bool
    json_object_found: bool
    wrapped_in_code_fence: bool
    has_leading_or_trailing_text: bool
    content_length_bucket: str

    def as_dict(self) -> dict[str, object]:
        payload = {
            "parser_failure_code": self.parser_failure_code,
            "finish_reason": self.finish_reason,
            "provider_status": self.provider_status,
            "content_empty": self.content_empty,
            "json_object_found": self.json_object_found,
            "wrapped_in_code_fence": self.wrapped_in_code_fence,
            "has_leading_or_trailing_text": self.has_leading_or_trailing_text,
            "content_length_bucket": self.content_length_bucket,
        }
        _validate_first_record_diagnostic(payload)
        return payload


def build_synthetic_n4_cases(*, case_count: int = 120) -> tuple[N4SyntheticMeasurementCase, ...]:
    """Return a deterministic, balanced, transient corpus of 100–150 cases."""

    if not 100 <= case_count <= 150 or case_count % len(N4_MEASUREMENT_ROLES):
        raise ValueError("case_count must be divisible across roles and remain between 100 and 150")
    cases: list[N4SyntheticMeasurementCase] = []
    cases_per_role = case_count // len(N4_MEASUREMENT_ROLES)
    cases_per_partition = cases_per_role // len(N4_MEASUREMENT_PARTITIONS)
    for case_id in range(case_count):
        role_name = N4_MEASUREMENT_ROLES[case_id % len(N4_MEASUREMENT_ROLES)]
        role_case_index = case_id // len(N4_MEASUREMENT_ROLES)
        partition_index = role_case_index // cases_per_partition
        partition = N4_MEASUREMENT_PARTITIONS[partition_index]
        template_index = role_case_index % cases_per_partition
        cases.append(
            N4SyntheticMeasurementCase(
                case_id=case_id,
                role_name=role_name,  # type: ignore[arg-type]
                corpus_partition=partition,  # type: ignore[arg-type]
                template_identity=f"{role_name}:{partition}:{template_index}",
                synthetic_instruction=_synthetic_instruction(role_name, partition, template_index),
            )
        )
    return tuple(cases)


def build_n4_first_record_diagnostic(response: LLMProviderResponse) -> N4FirstRecordDiagnostic:
    """Classify a first provider response without retaining any content or fragment."""

    content = response.content_markdown or ""
    stripped = content.strip()
    parsed = parse_analyst_note_diagnostic(content)
    first_object = stripped.find("{")
    last_object = stripped.rfind("}")
    object_text = stripped[first_object : last_object + 1] if first_object >= 0 and last_object >= first_object else ""
    try:
        json_object_found = isinstance(json.loads(object_text), dict) if object_text else False
    except json.JSONDecodeError:
        json_object_found = False
    wrapped_in_code_fence = stripped.startswith("```") and stripped.endswith("```")
    has_leading_or_trailing_text = bool(
        object_text and (stripped[:first_object].strip() or stripped[last_object + 1 :].strip())
    )
    return N4FirstRecordDiagnostic(
        parser_failure_code=parsed.failure_code or "parsed",
        finish_reason=_finish_reason(response.finish_reason),
        provider_status=response.status if response.status in LLM_PROVIDER_STATUSES else "failed",
        content_empty=not bool(stripped),
        json_object_found=json_object_found,
        wrapped_in_code_fence=wrapped_in_code_fence,
        has_leading_or_trailing_text=has_leading_or_trailing_text,
        content_length_bucket=_content_length_bucket(len(content)),
    )


def resolve_n4_measurement_reports_root(repo_root: Path) -> Path:
    """Require an absolute repository root; never derive capture storage from cwd."""

    if not repo_root.is_absolute():
        raise ValueError("N4 measurement requires an absolute repository root")
    return repo_root.resolve() / "reports"


def run_n4_atom_measurement(
    cases: Iterable[N4SyntheticMeasurementCase],
    *,
    provider: N4MeasurementProvider | None = None,
    execute: bool = False,
    execution_context: N4MeasurementExecutionContext | None = None,
    attempt_numbers_by_case: Mapping[int, int] | None = None,
) -> tuple[N4AtomMeasurementRecord, ...]:
    """Run only when explicitly enabled; the default path cannot call a provider."""

    case_set = tuple(cases)
    if len(case_set) > N4_MEASUREMENT_CALL_CAP:
        raise ValueError("N4 measurement call cap exceeded")
    if execute and provider is None:
        raise ValueError("an injected provider is required when execute is enabled")
    if execute:
        _validate_execution_containment(execution_context or N4MeasurementExecutionContext())
    records: list[N4AtomMeasurementRecord] = []
    for attempt_index, case in enumerate(case_set, start=1):
        attempt_number = (attempt_numbers_by_case or {}).get(case.case_id, 1)
        if not isinstance(attempt_number, int) or isinstance(attempt_number, bool) or attempt_number < 1:
            raise ValueError("N4 measurement attempt number must be a positive integer")
        if not execute:
            records.append(_not_executed_record(case, attempt_index, attempt_number, model_id="synthetic"))
            continue
        assert provider is not None
        records.append(_execute_case(case, attempt_index, attempt_number, provider))
    return tuple(records)


def merge_n4_measurement_attempts(
    cases: Iterable[N4SyntheticMeasurementCase],
    attempts: Iterable[N4AtomMeasurementRecord],
) -> N4MeasurementAttemptMerge:
    """Merge immutable attempts without re-asking content-gated responses.

    The anti-bias invariant is deliberate: only absence of an ``ok`` provider
    response schedules a re-ask. A validation or parser result on an ``ok``
    response stays in the analyzable corpus and is never rolled again.
    """

    case_sequence = tuple(cases)
    case_by_id = {case.case_id: case for case in case_sequence}
    if len(case_by_id) != len(case_sequence):
        raise ValueError("N4 measurement corpus contains duplicate case ids")
    grouped: dict[int, list[N4AtomMeasurementRecord]] = {}
    for record in attempts:
        case = case_by_id.get(record.case_id)
        if case is None or case.role_name != record.role_name or case.corpus_partition != record.corpus_partition:
            raise ValueError("N4 measurement attempt does not match the canonical corpus")
        grouped.setdefault(record.case_id, []).append(record)

    analyzable: list[N4AtomMeasurementRecord] = []
    reask_case_ids: list[int] = []
    anomalous_case_ids: list[int] = []
    for case_id in sorted(case_by_id):
        successful = sorted(
            (record for record in grouped.get(case_id, ()) if record.provider_status == "ok"),
            key=lambda record: record.attempt_number,
        )
        if len(successful) > 1:
            anomalous_case_ids.append(case_id)
            continue
        if successful:
            analyzable.append(successful[-1])
        else:
            reask_case_ids.append(case_id)
    return N4MeasurementAttemptMerge(
        analyzable_records=tuple(analyzable),
        reask_case_ids=tuple(reask_case_ids),
        anomalous_case_ids=tuple(anomalous_case_ids),
    )


def backfill_initial_n4_measurement_attempts(
    legacy_records: Iterable[Mapping[str, object]],
    *,
    model_id: str = "gemini-2.5-flash-lite",
) -> tuple[dict[str, object], ...]:
    """Backfill the canonical first session only after strict-order validation.

    The initial runner used ``attempt_index = case_id + 1`` while iterating the
    immutable synthetic corpus in canonical order. This helper proves that
    relationship against role and partition before adding the ledger fields.
    """

    if model_id not in N4_MEASUREMENT_MODEL_IDS or model_id == "synthetic":
        raise ValueError("N4 measurement backfill requires a reviewed live model id")
    cases = build_synthetic_n4_cases()
    backfilled: list[dict[str, object]] = []
    for legacy in legacy_records:
        payload = dict(legacy)
        attempt_index = payload.get("attempt_index")
        if not isinstance(attempt_index, int) or isinstance(attempt_index, bool):
            raise ValueError("legacy N4 attempt index is invalid")
        case_id = attempt_index - 1
        if not 0 <= case_id < len(cases):
            raise ValueError("legacy N4 attempt index is outside the canonical corpus")
        case = cases[case_id]
        if payload.get("role_name") != case.role_name or payload.get("corpus_partition") != case.corpus_partition:
            raise ValueError("legacy N4 attempt order does not match the canonical corpus")
        payload["case_id"] = case_id
        payload["attempt_number"] = 1
        payload["model_id"] = model_id
        payload = {key: payload[key] for key in N4_MEASUREMENT_RECORD_FIELDS}
        _validate_record_payload(payload)
        backfilled.append(payload)
    return tuple(backfilled)


def backfill_n4_measurement_model_id(
    legacy_records: Iterable[Mapping[str, object]],
    *,
    model_id: str,
) -> tuple[dict[str, object], ...]:
    """Add one reviewed model id to legacy records without mutating them.

    A fresh labeled ledger is returned so the original collected records remain
    immutable. The caller must select a single reviewed model id for the entire
    source ledger; mixed-model pooling is rejected by N4-B at ingestion.
    """

    if model_id not in N4_MEASUREMENT_MODEL_IDS or model_id == "synthetic":
        raise ValueError("N4 measurement backfill requires a reviewed live model id")
    cases_by_id = {case.case_id: case for case in build_synthetic_n4_cases()}
    backfilled: list[dict[str, object]] = []
    for legacy in legacy_records:
        payload = dict(legacy)
        if "model_id" in payload:
            raise ValueError("N4 measurement record is already model-labeled")
        case_id = payload.get("case_id")
        if not isinstance(case_id, int) or isinstance(case_id, bool) or case_id not in cases_by_id:
            raise ValueError("legacy N4 model backfill has an invalid canonical case id")
        case = cases_by_id[case_id]
        if payload.get("role_name") != case.role_name or payload.get("corpus_partition") != case.corpus_partition:
            raise ValueError("legacy N4 model backfill does not match the canonical corpus")
        payload["model_id"] = model_id
        payload = {key: payload[key] for key in N4_MEASUREMENT_RECORD_FIELDS}
        _validate_record_payload(payload)
        backfilled.append(payload)
    return tuple(backfilled)


def select_n4_measurement_provider(
    selection: Literal["fake", "gemini"],
    *,
    fake_provider: N4MeasurementProvider,
    gemini_provider_resolver: Callable[[], N4MeasurementProvider],
) -> N4MeasurementProvider:
    """Resolve Gemini only for the explicit selection; never silently fall back."""

    if selection == "fake":
        return fake_provider
    if selection != "gemini":
        raise ValueError("unsupported N4 measurement provider selection")
    provider = gemini_provider_resolver()
    if provider.provider_name != "google":
        raise ValueError("explicit Gemini measurement provider is unavailable")
    return provider


def teardown_n4_measurement_provider(provider: N4MeasurementProvider | None) -> None:
    """Close a future adapter resource when it exposes a synchronous close hook."""

    close = getattr(provider, "close", None)
    if callable(close):
        close()


def build_n4_measurement_run_metadata(
    *,
    provider_selection: Literal["fake", "gemini"],
    execution_enabled: bool,
    provider_resolved: bool,
    case_count: int,
    execution_context: N4MeasurementExecutionContext,
) -> N4MeasurementRunMetadata:
    """Return safe metadata that records the explicit provider selection only."""

    _validate_execution_containment(execution_context)
    if case_count > N4_MEASUREMENT_CALL_CAP:
        raise ValueError("N4 measurement call cap exceeded")
    return N4MeasurementRunMetadata(
        provider_selection=provider_selection,
        provider_resolution="resolved" if provider_resolved else "not_requested",
        execution_enabled=execution_enabled,
        synthetic_evidence_verified=True,
        case_count=case_count,
    )


def serialize_n4_measurement_records(
    records: Iterable[N4AtomMeasurementRecord],
    *,
    corpus_partition: Literal["development", "sealed"] | None = None,
) -> str:
    """Serialize only approved closed-code/integer fields for one partition."""

    selected = tuple(
        record.as_dict()
        for record in records
        if corpus_partition is None or record.corpus_partition == corpus_partition
    )
    for record in selected:
        _validate_record_payload(record)
    return json.dumps(selected, sort_keys=True, separators=(",", ":"))


def build_n4_measurement_session_summary(
    records: Iterable[N4AtomMeasurementRecord],
) -> dict[str, object]:
    """Build a closed-code session summary from already-collected records."""

    collected = tuple(records)
    payload = {
        "record_count": len(collected),
        "session_sequence_low": min((record.attempt_index for record in collected), default=0),
        "session_sequence_high": max((record.attempt_index for record in collected), default=0),
        "per_partition_counts": _closed_count_map(record.corpus_partition for record in collected),
        "per_role_counts": _closed_count_map(record.role_name for record in collected),
        "provider_status_counts": _closed_count_map(record.provider_status for record in collected),
        "section_outcome_counts": _closed_count_map(record.section_outcome_code for record in collected),
    }
    _validate_session_summary_payload(payload)
    return payload


def write_n4_measurement_session_outputs(
    reports_root: Path,
    *,
    records: Iterable[N4AtomMeasurementRecord],
    records_filename: str,
    summary_filename: str,
) -> N4MeasurementSessionWriteReceipt:
    """Write records before summary output so a summary failure is recoverable.

    Both outputs are closed-code JSON. Records persist before either summary
    construction or summary writing. A summary-write failure preserves the
    built payload for a later offline retry; a summary-build failure returns an
    empty payload while leaving records durable for reconstruction.
    """

    _validate_measurement_reports_root(reports_root)
    collected = tuple(records)
    records_path = reports_root / "p36-n4m-1" / "metrics" / records_filename
    summary_path = reports_root / "p36-n4m-1" / "metrics" / summary_filename
    record_payload = [record.as_dict() for record in collected]
    for record in record_payload:
        _validate_record_payload(record)
    _atomic_write_json(records_path, record_payload)
    try:
        summary_payload = build_n4_measurement_session_summary(collected)
    except (TypeError, ValueError):
        return N4MeasurementSessionWriteReceipt(
            records_path=records_path,
            summary_path=summary_path,
            summary_written=False,
            summary_payload={},
        )
    try:
        _atomic_write_json(summary_path, summary_payload)
    except (OSError, TypeError, ValueError):
        return N4MeasurementSessionWriteReceipt(
            records_path=records_path,
            summary_path=summary_path,
            summary_written=False,
            summary_payload=summary_payload,
        )
    return N4MeasurementSessionWriteReceipt(
        records_path=records_path,
        summary_path=summary_path,
        summary_written=True,
        summary_payload=summary_payload,
    )


def _execute_case(
    case: N4SyntheticMeasurementCase,
    attempt_index: int,
    attempt_number: int,
    provider: N4MeasurementProvider,
) -> N4AtomMeasurementRecord:
    model_id = _measurement_model_id(provider)
    try:
        response = provider.complete(_measurement_request(case, attempt_index, attempt_number, provider))
    except TimeoutError:
        return _provider_record(case, attempt_index, attempt_number, model_id, "provider_timeout", "none")
    except Exception:
        return _provider_record(case, attempt_index, attempt_number, model_id, "failed", "unknown")
    if response.status != "ok":
        return _provider_record(case, attempt_index, attempt_number, model_id, response.status, _finish_reason(response.finish_reason))
    finish_reason = _finish_reason(response.finish_reason)
    if finish_reason == "length":
        return _provider_record(case, attempt_index, attempt_number, model_id, "ok", finish_reason, section_outcome_code="note_incomplete_response")
    parsed = parse_analyst_note_diagnostic(response.content_markdown or "")
    if parsed.note is None or not parsed.note.atoms:
        return _provider_record(
            case,
            attempt_index,
            attempt_number,
            model_id,
            "ok",
            finish_reason,
            section_outcome_code=parsed.failure_code or "note_unparseable",
        )
    redundancy_failure = check_n4_redundancy_floor(parsed.note.atoms, role_name=case.role_name)
    if redundancy_failure is not None:
        return _provider_record(
            case,
            attempt_index,
            attempt_number,
            model_id,
            "ok",
            finish_reason,
            section_outcome_code=redundancy_failure,
        )
    return _evaluate_atoms(
        case,
        attempt_index,
        attempt_number,
        model_id,
        provider_status="ok",
        finish_reason=finish_reason,
        atoms=parsed.note.atoms,
    )


def _evaluate_atoms(
    case: N4SyntheticMeasurementCase,
    attempt_index: int,
    attempt_number: int,
    model_id: str,
    *,
    provider_status: str,
    finish_reason: str,
    atoms: tuple[AnalystAtom, ...],
) -> N4AtomMeasurementRecord:
    retained, outcomes = validate_n4_atoms(atoms, role_name=case.role_name)
    required = N4_REQUIRED_ROLE_FUNCTIONS[case.role_name]
    retained_functions = {atom.function for atom in retained}
    missing_required = len(required - retained_functions)
    role_results = _synthetic_role_results(case.role_name)
    window = _role_window(case.role_name)
    pre_drop_words = _composed_words(case.role_name, _composable_atoms(case.role_name, atoms), role_results)
    post_drop_words = _composed_words(case.role_name, retained, role_results)
    section_outcome = _section_outcome(
        role_name=case.role_name,
        retained=retained,
        outcomes=outcomes,
        required=required,
        role_results=role_results,
    )
    return N4AtomMeasurementRecord(
        role_name=case.role_name,
        model_id=model_id,
        case_id=case.case_id,
        attempt_number=attempt_number,
        attempt_index=attempt_index,
        corpus_partition=case.corpus_partition,
        provider_status=provider_status,
        finish_reason=finish_reason,
        atom_count=len(atoms),
        per_atom_function_codes=tuple(outcome.function for outcome in outcomes),
        per_atom_claim_types=tuple(outcome.claim_type for outcome in outcomes),
        per_atom_outcome_codes=tuple(outcome.outcome_code for outcome in outcomes),
        failed_atom_count=sum(outcome.outcome_code != "accepted" for outcome in outcomes),
        required_functions_missing_count=missing_required,
        section_outcome_code=section_outcome,
        composed_words_pre_drop=pre_drop_words,
        composed_words_post_drop=post_drop_words,
        window_low=window[0],
        window_high=window[1],
    )


def _not_executed_record(
    case: N4SyntheticMeasurementCase,
    attempt_index: int,
    attempt_number: int,
    *,
    model_id: str,
) -> N4AtomMeasurementRecord:
    return _provider_record(case, attempt_index, attempt_number, model_id, "skipped", "none")


def _provider_record(
    case: N4SyntheticMeasurementCase,
    attempt_index: int,
    attempt_number: int,
    model_id: str,
    provider_status: str,
    finish_reason: str,
    *,
    section_outcome_code: str = "provider_unavailable",
) -> N4AtomMeasurementRecord:
    return N4AtomMeasurementRecord(
        role_name=case.role_name,
        model_id=model_id,
        case_id=case.case_id,
        attempt_number=attempt_number,
        attempt_index=attempt_index,
        corpus_partition=case.corpus_partition,
        provider_status=provider_status if provider_status in LLM_PROVIDER_STATUSES else "failed",
        finish_reason=finish_reason if finish_reason in _FINISH_REASONS else "unknown",
        atom_count=0,
        per_atom_function_codes=(),
        per_atom_claim_types=(),
        per_atom_outcome_codes=(),
        failed_atom_count=0,
        required_functions_missing_count=len(N4_REQUIRED_ROLE_FUNCTIONS[case.role_name]),
        section_outcome_code=section_outcome_code if section_outcome_code in _OUTCOME_CODES else "provider_unavailable",
        composed_words_pre_drop=None,
        composed_words_post_drop=None,
        window_low=None,
        window_high=None,
    )


def _measurement_request(
    case: N4SyntheticMeasurementCase,
    attempt_index: int,
    attempt_number: int,
    provider: N4MeasurementProvider,
) -> LLMProviderRequest:
    return LLMProviderRequest(
        request_id=(
            f"p36_n4_measurement_{case.role_name}_case_{case.case_id}_"
            f"attempt_{attempt_number}_sequence_{attempt_index}"
        ),
        role_name=case.role_name,  # type: ignore[arg-type]
        messages=(
            LLMProviderMessage(role="system", content=_system_prompt(case.role_name)),
            LLMProviderMessage(
                role="user",
                content=(
                    "Synthetic evidence instruction follows. Return only the required N4 atom JSON object.\n"
                    f"{case.synthetic_instruction}"
                ),
            ),
        ),
        provider=provider.provider_name,
        model=provider.model,
        prompt_version=P36_ROLE_PROMPT_VERSION,
        max_tokens=600,
        timeout_seconds=30,
        temperature=0.0,
        metadata={"runner_mode": "n4_measurement"},
    )


def _measurement_model_id(provider: N4MeasurementProvider) -> str:
    """Return the closed measurement model code before any provider call."""

    if provider.provider_name != "google":
        return "synthetic"
    if provider.model not in N4_MEASUREMENT_MODEL_IDS - {"synthetic"}:
        raise ValueError("N4 measurement provider has an unreviewed model id")
    return provider.model


def _system_prompt(role_name: str) -> str:
    if role_name == "risk_management_agent":
        return P36_RISK_SYSTEM_PROMPT
    return P36_PUBLIC_SYSTEM_PROMPTS[role_name]


def synthetic_response_for_measurement_request(request: LLMProviderRequest) -> str:
    """Local fake-provider adapter only; derive a transient atom response from its request."""

    role_name = request.role_name
    user_content = request.messages[-1].content
    variant = sum(ord(character) for character in user_content) % len(_SYNTHETIC_ATOM_TEXTS)
    functions = tuple(sorted(N4_REQUIRED_ROLE_FUNCTIONS[role_name]))
    atoms = [
        {
            "function": function,
            "claim_type": "evidential",
            "text": _synthetic_atom_text(function, variant),
        }
        for function in (*functions, *functions)
    ]
    return json.dumps({"atoms": atoms}, separators=(",", ":"))


_SYNTHETIC_INSTRUCTION_TEMPLATES = {
    "development": (
        "emphasize the boundary between reviewed scope and later context",
        "explain how uneven timing can limit a cautious reading",
        "describe the gap left by an incomplete review record",
        "frame the available material as a fixed historical snapshot",
        "distinguish verified coverage from context that remains absent",
        "focus on uncertainty created by separate review moments",
        "describe why a limited record should remain plainly limited",
        "keep the explanation anchored to the preserved review boundary",
        "identify the difference between observed material and missing context",
        "explain how dated inputs constrain a retrospective reading",
        "describe the effect of partial coverage on the review narrative",
        "frame the available material without filling unreviewed gaps",
        "emphasize that recorded context can differ across review moments",
        "describe the role of scope limits in a manual review",
        "keep uncertainty visible when the preserved record is incomplete",
    ),
    "sealed": (
        "frame the analysis around gaps that remain visible after review",
        "describe how frozen timing can bound the interpretation",
        "explain the limitation created by a narrow preserved context",
        "separate reviewed material from context that was not captured",
        "focus on the uncertainty carried by incomplete coverage",
        "describe the implications of evidence captured at different moments",
        "keep the statement limited to the historical review record",
        "explain why absent context remains an explicit limitation",
        "describe how scope boundaries affect a careful reading",
        "emphasize the difference between available material and later change",
        "frame timing uncertainty without supplying missing context",
        "describe the review as bounded by its recorded evidence",
        "keep coverage limitations visible in the analytical explanation",
        "explain how a partial record narrows what can be described",
        "describe the uncertainty that remains after a fixed review",
    ),
}
_SYNTHETIC_ROLE_FOCUS = {
    "risk_management_agent": "scope and input timing",
    "technical_analyst": "window history and input timing",
    "fundamentals_analyst": "reported record and input timing",
    "news_analyst": "dated event record and input timing",
}
_SYNTHETIC_ATOM_TEXTS = (
    "the saved review remains bounded by the available record and keeps uncertainty about timing coverage scope and missing context visible for the manual reviewer",
    "the reviewed record preserves stated scope and timing limits while keeping missing context visible for the manual reviewer throughout the saved review",
    "the frozen evidence keeps coverage and timing uncertainty visible and limits the reviewed record to context available within the saved package",
    "the saved package records only what reviewed lanes contain and preserves uncertainty about scope timing coverage and missing context for the manual reviewer",
)


def _synthetic_instruction(role_name: str, partition: str, template_index: int) -> str:
    return (
        f"Use the synthetic {_SYNTHETIC_ROLE_FOCUS[role_name]} scenario and "
        f"{_SYNTHETIC_INSTRUCTION_TEMPLATES[partition][template_index]}."
    )


def _synthetic_atom_text(function: str, case_id: int) -> str:
    del function
    return _SYNTHETIC_ATOM_TEXTS[case_id % len(_SYNTHETIC_ATOM_TEXTS)]


def _synthetic_role_results(role_name: str) -> tuple[ToolResult, ...]:
    """Build in-memory calculation envelopes required by the actual N4 composer."""

    # Aggregate per TOOL, not per binding: several functions share one tool with
    # disjoint field sets (fundamentals binds calc_period_change three times),
    # and the composer resolves a binding against the first result matching the
    # tool name. One result per binding would let a function resolve against a
    # sibling's field set and render as unavailable.
    aggregated: dict[str, tuple[str, ...]] = {}
    for function in N4_ROLE_FUNCTIONS[role_name]:
        binding = runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS[(role_name, function)]
        existing = aggregated.get(binding.tool_name, ())
        aggregated[binding.tool_name] = existing + tuple(
            fact_key for fact_key in binding.fact_keys if fact_key not in existing
        )
    results = [_synthetic_trade_intent_result(role_name)]
    for tool_name, fact_keys in aggregated.items():
        results.append(
            _synthetic_calculation_result(
                role_name=role_name,
                tool_name=tool_name,
                fact_keys=fact_keys,
            )
        )
    return tuple(results)


def _synthetic_trade_intent_result(role_name: str) -> ToolResult:
    tier = "agent_safe" if role_name == "risk_management_agent" else "public"
    return ToolResult(
        tool_name="trade_intent_summary",
        role_name=role_name,  # type: ignore[arg-type]
        status="ok",
        evidence_tier=tier,
        data_mode=tier,
        source_label="Synthetic reviewed record",
        availability="available",
        summary_payload={"symbol_or_underlying": "ZZZ"},
        is_mock=True,
    )


def _synthetic_calculation_result(*, role_name: str, tool_name: str, fact_keys: tuple[str, ...]) -> ToolResult:
    public_tools = {
        "calc_price_range_position",
        "calc_return_windows",
        "calc_drawdown_stats",
        "calc_volatility_stats",
        "calc_ma_relationships",
        "calc_financial_ratios",
        "calc_period_change",
        "calc_macro_series_change",
        "calc_event_window",
        "calc_freshness_inventory",
    }
    tier = "public" if tool_name in public_tools else "agent_safe"
    unavailable_variant = (
        (role_name == "fundamentals_analyst" and tool_name == "calc_financial_ratios")
        or (role_name == "news_analyst" and tool_name == "calc_macro_series_change")
    )
    return ToolResult(
        tool_name=tool_name,
        role_name=role_name,  # type: ignore[arg-type]
        status="unavailable" if unavailable_variant else "ok",
        evidence_tier=tier,
        data_mode=tier,
        source_label="Synthetic reviewed record",
        availability="not_available" if unavailable_variant else "available",
        evidence_refs=("synthetic_reviewed_record",),
        summary_payload={
            "calc_name": tool_name,
            "inputs_used": ("synthetic_reviewed_record",),
            "value_labels": tuple(
                {"fact_key": fact_key, "value_label": "reviewed synthetic value", "unit_label": "reviewed value"}
                for fact_key in fact_keys
            ),
            "method_label": "Synthetic frozen calculation",
            "as_of_labels": ("2026-07-01",),
            "caveats": (),
            "outcome": "unable_to_verify" if unavailable_variant else "available",
        },
        is_mock=True,
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION,
    )


def _composable_atoms(role_name: str, atoms: tuple[AnalystAtom, ...]) -> tuple[AnalystAtom, ...]:
    return tuple(atom for atom in atoms if atom.function in N4_ROLE_FUNCTIONS[role_name])


def _composed_words(role_name: str, atoms: tuple[AnalystAtom, ...], role_results: tuple[ToolResult, ...]) -> int | None:
    if not atoms:
        return None
    markdown = runner._compose_n4_analyst_section(role_name, atoms, role_results)
    return _word_count(" ".join(line for line in markdown.splitlines() if not line.strip().startswith(("#", "|"))))


def _section_outcome(
    *,
    role_name: str,
    retained: tuple[AnalystAtom, ...],
    outcomes: tuple[object, ...],
    required: frozenset[str],
    role_results: tuple[ToolResult, ...],
) -> str:
    if not retained or not required <= {atom.function for atom in retained}:
        return _first_required_failure(outcomes, required)
    markdown = runner._compose_n4_analyst_section(role_name, retained, role_results)
    if role_name == "risk_management_agent":
        return validate_p36_risk_analysis_section(markdown=markdown, role_results=role_results) or "accepted"
    return validate_p36_public_analysis_section(role_name=role_name, markdown=markdown, role_results=role_results) or "accepted"


def _role_window(role_name: str) -> tuple[int, int]:
    return (125, 450) if role_name == "risk_management_agent" else P36_PUBLIC_WORD_BOUNDS[role_name]


def _first_required_failure(outcomes: Iterable[object], required: frozenset[str]) -> str:
    for outcome in outcomes:
        function = getattr(outcome, "function", "unknown")
        outcome_code = getattr(outcome, "outcome_code", "note_field_empty")
        if function in required and outcome_code != "accepted":
            return outcome_code if outcome_code in _OUTCOME_CODES else "note_field_empty"
    return "note_field_empty"


def _finish_reason(value: object) -> str:
    return value if isinstance(value, str) and value in _FINISH_REASONS else "none"


def _content_length_bucket(length: int) -> str:
    if length == 0:
        return "empty"
    if length <= 80:
        return "tiny"
    if length <= 512:
        return "short"
    if length <= 2048:
        return "medium"
    return "long"


def _word_count(value: str) -> int:
    return len(_WORD_RE.findall(value))


def _validate_record_payload(record: dict[str, object]) -> None:
    if tuple(record) != N4_MEASUREMENT_RECORD_FIELDS:
        raise ValueError("measurement record contains unsupported fields")
    for key, value in record.items():
        if key in {"role_name"} and value not in _ROLE_CODES:
            raise ValueError("measurement record contains an unsupported role")
        if key == "model_id" and value not in N4_MEASUREMENT_MODEL_IDS:
            raise ValueError("measurement record contains an unsupported model")
        if key == "corpus_partition" and value not in _PARTITION_CODES:
            raise ValueError("measurement record contains an unsupported partition")
        if key == "provider_status" and value not in LLM_PROVIDER_STATUSES:
            raise ValueError("measurement record contains an unsupported provider status")
        if key == "finish_reason" and value not in _FINISH_REASONS:
            raise ValueError("measurement record contains an unsupported finish reason")
        if key == "section_outcome_code" and value not in _OUTCOME_CODES:
            raise ValueError("measurement record contains an unsupported section outcome")
        if key == "per_atom_function_codes" and not all(item in _FUNCTION_CODES for item in value):
            raise ValueError("measurement record contains an unsupported atom function")
        if key == "per_atom_claim_types" and not all(item in _CLAIM_TYPE_CODES for item in value):
            raise ValueError("measurement record contains an unsupported claim type")
        if key == "per_atom_outcome_codes" and not all(item in _OUTCOME_CODES for item in value):
            raise ValueError("measurement record contains an unsupported atom outcome")
        if key not in {"role_name", "model_id", "corpus_partition", "provider_status", "finish_reason", "section_outcome_code", "per_atom_function_codes", "per_atom_claim_types", "per_atom_outcome_codes"}:
            nullable = {"composed_words_pre_drop", "composed_words_post_drop", "window_low", "window_high"}
            if (value is None and key not in nullable) or (
                value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < 0)
            ):
                raise ValueError("measurement record contains a non-integer metric")
    if not 0 <= record["case_id"] < N4_MEASUREMENT_CALL_CAP:
        raise ValueError("measurement record contains an invalid case id")
    if record["attempt_number"] < 1:
        raise ValueError("measurement record contains an invalid attempt number")
    if record["attempt_index"] < 1:
        raise ValueError("measurement record contains an invalid session sequence")


def _validate_execution_containment(context: N4MeasurementExecutionContext) -> None:
    if not context.synthetic_evidence:
        raise ValueError("N4 measurement requires synthetic evidence")
    if any(
        (
            context.report_thread_attached,
            context.artifact_write_requested,
            context.saved_review_write_requested,
            context.database_write_requested,
        )
    ):
        raise ValueError("N4 measurement cannot attach to persisted report state")


def _validate_run_metadata_payload(metadata: dict[str, object]) -> None:
    if tuple(metadata) != (
        "provider_selection",
        "provider_resolution",
        "execution_enabled",
        "synthetic_evidence_verified",
        "case_count",
        "call_cap",
    ):
        raise ValueError("N4 measurement metadata contains unsupported fields")
    if metadata["provider_selection"] not in _PROVIDER_SELECTION_CODES:
        raise ValueError("N4 measurement metadata contains an unsupported provider selection")
    if metadata["provider_resolution"] not in {"not_requested", "resolved"}:
        raise ValueError("N4 measurement metadata contains an unsupported provider resolution")
    if not isinstance(metadata["execution_enabled"], bool) or not isinstance(metadata["synthetic_evidence_verified"], bool):
        raise ValueError("N4 measurement metadata contains an invalid execution flag")
    for key in ("case_count", "call_cap"):
        value = metadata[key]
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError("N4 measurement metadata contains a non-integer value")


def _validate_first_record_diagnostic(payload: dict[str, object]) -> None:
    if tuple(payload) != N4_FIRST_RECORD_DIAGNOSTIC_FIELDS:
        raise ValueError("first-record diagnostic contains unsupported fields")
    if payload["parser_failure_code"] not in (_OUTCOME_CODES | frozenset({"parsed"})):
        raise ValueError("first-record diagnostic contains an unsupported parser result")
    if payload["finish_reason"] not in _FINISH_REASONS:
        raise ValueError("first-record diagnostic contains an unsupported finish reason")
    if payload["provider_status"] not in LLM_PROVIDER_STATUSES:
        raise ValueError("first-record diagnostic contains an unsupported provider status")
    if payload["content_length_bucket"] not in _CONTENT_LENGTH_BUCKETS:
        raise ValueError("first-record diagnostic contains an unsupported content-length bucket")
    if not all(isinstance(payload[key], bool) for key in ("content_empty", "json_object_found", "wrapped_in_code_fence", "has_leading_or_trailing_text")):
        raise ValueError("first-record diagnostic contains an invalid structural flag")


def _closed_count_map(values: Iterable[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def _validate_measurement_reports_root(reports_root: Path) -> None:
    if not reports_root.is_absolute() or reports_root.name != "reports":
        raise ValueError("N4 measurement outputs require an absolute reports root")


def _validate_session_summary_payload(payload: dict[str, object]) -> None:
    if tuple(payload) != N4_MEASUREMENT_SESSION_SUMMARY_FIELDS:
        raise ValueError("measurement session summary contains unsupported fields")
    for key in ("record_count", "session_sequence_low", "session_sequence_high"):
        value = payload[key]
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError("measurement session summary contains an invalid count")
    allowed_by_field = {
        "per_partition_counts": _PARTITION_CODES,
        "per_role_counts": _ROLE_CODES,
        "provider_status_counts": frozenset(LLM_PROVIDER_STATUSES),
        "section_outcome_counts": _OUTCOME_CODES,
    }
    for key, allowed_values in allowed_by_field.items():
        counts = payload[key]
        if not isinstance(counts, dict) or not all(
            isinstance(code, str)
            and code in allowed_values
            and isinstance(count, int)
            and not isinstance(count, bool)
            and count >= 0
            for code, count in counts.items()
        ):
            raise ValueError("measurement session summary contains an invalid closed count map")


def _atomic_write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    temporary.replace(path)
