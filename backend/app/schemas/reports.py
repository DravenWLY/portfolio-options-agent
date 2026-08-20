from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import logging
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any, Literal, Protocol, get_args
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, model_validator

from app.observability import log_pipeline_stage
from app.schemas.specialist_analysis import (
    DeterministicEvidenceLabel,
    SpecialistAnalysisNotice,
    SpecialistAnalysisState,
)
from app.schemas.trade_review_workspace import InstrumentIdentityRead, ReportScopeMetadataRead
from app.services.agent_team.llm_clients.contracts import find_secret_like_values
from app.services.privacy import FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS, find_forbidden_keys

ReportThreadStatus = Literal["draft", "running", "completed", "failed", "cancelled"]
ReportMessageSender = Literal["user", "system", "agent", "tool"]
ReportMessageType = Literal[
    "user_input",
    "system_event",
    "agent_output",
    "tool_output",
    "error",
    "retry_notice",
    "final_report",
    "markdown_report",
]
ReportMessageVisibility = Literal["private", "internal", "public_demo"]
_LOGGER = logging.getLogger("app.schemas.reports")

SavedReviewSourceKind = Literal["trade_review_workspace", "agent_team_run"]
# Which generation contract governs an artifact, stamped by its BUILDER at build
# time. Deliberately not derived from source_kind: that field answers "what
# produced the source data", which is a different question that merely correlates
# with this one today. A third source kind must not silently reroute a gate.
# Single-member and closed on purpose -- absence means "not stamped, therefore
# legacy", which is the honest reading for anything built before the stamp.
SavedReviewGenerationContract = Literal["unified_pre_trade_check"]
UNIFIED_PRE_TRADE_CHECK_CONTRACT: SavedReviewGenerationContract = "unified_pre_trade_check"
SavedReviewArtifactStatus = Literal["saved", "unavailable"]
SavedReviewAgentRunStatus = Literal["completed", "partially_completed", "failed"]
SavedCurrentQuotePriceBasis = Literal["as_traded", "split_adjusted", "split_and_dividend_adjusted"]
SavedCurrentQuoteSessionState = Literal[
    "completed_session",
    "open_session",
    "pre_market",
    "after_hours",
    "unknown",
]
SavedCurrentQuoteFreshness = Literal["fresh", "outdated", "unknown"]
SavedCurrentQuoteDataMode = Literal[
    "live",
    "delayed",
    "indicative",
    "cached",
    "eod",
    "manual",
    "synthetic",
    "unavailable",
    "unknown",
]
SavedCurrentQuoteProviderStatus = Literal["available", "unavailable", "error", "unknown", "not_applicable"]
SavedCurrentQuoteRetention = Literal["frozen_review_evidence", "not_reviewed"]
SavedCurrentQuoteDisplayRights = Literal["not_reviewed", "internal_only", "display_cleared"]
SavedEodSessionCompletion = Literal["completed_session", "partial_session", "unknown"]
AnalystNoteFailureCode = Literal[
    "note_unparseable",
    "note_field_empty",
    "note_fact_contract",
    # Structural precondition, NOT a fact-contract failure. It fires before any
    # reference is offered or submitted: the calculation envelope has no eligible
    # slot-addressable namespace, so the fact contract was never reachable. It
    # covers no provider, source, data, timeout, quota or environmental failure --
    # those have their own codes and borrowing this one would say the namespace was
    # unaddressable when the real cause was somewhere else entirely.
    "fact_namespace_not_addressable",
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
]
N4FactContractCause = Literal[
    "malformed",
    "unknown",
    "unauthorized",
    "duplicate_within_atom",
    "multiply_resolved",
    "unavailable_after_offer",
    "unsubstituted",
]
N4AnalystAtomFunction = Literal[
    "scope_coverage",
    "input_vintage",
    "dominant_limitation",
    "verification",
    "structure_shape",
    "concentration_context",
    "window_adequacy",
    "recency_against_review",
    "range_context",
    "volatility_context",
    "record_coverage",
    "record_recency",
    "profile_statement_relation",
    "record_composition",
    "record_absence",
    "timing_against_review",
    "unknown",
]
N4AnalystAtomClaimType = Literal["evidential", "connective", "unknown"]
P36PmGateFailureCode = Literal[
    # HISTORICAL ONLY. Artifacts frozen before the structural precondition existed
    # carry this value and must stay readable; nothing new may emit it. The runtime
    # boundary that enforces that is p36_pm_gate_failure_code() -- a Literal cannot,
    # because a type annotation is not checked at runtime.
    "note_fact_contract",
    "fact_namespace_not_addressable",
    "numeric_provenance_blocked",
    "identifier_privacy_blocked",
    "identifier_ambiguous_dropped",
    "advice_boundary_blocked",
    "structure_contract_blocked",
    "grounding_blocked",
    "private_leak_blocked",
    "source_leak_blocked",
    "invented_metric_blocked",
    "display_token_blocked",
    "evidence_reference_blocked",
    "read_contract_validation_blocked",
]
# MEASURE-2 section 2. The closed four-role set the private measurement carrier
# covers. Portfolio Manager synthesis is NOT model-reference yield: PM health and
# cost stay in the provider-run and PM outcome fields that already carry them.
P36MeasuredAnalystRole = Literal[
    "risk_management_agent",
    "technical_analyst",
    "fundamentals_analyst",
    "news_analyst",
]
# N4 §4.1. This is intentionally narrower than the full agent-team role union:
# the private evidence basis is only for the four analyst roles, never PM.
N4RoleEvidenceFunction = Literal[
    "scope_coverage",
    "input_vintage",
    "dominant_limitation",
    "verification",
    "structure_shape",
    "concentration_context",
    "window_adequacy",
    "recency_against_review",
    "range_context",
    "volatility_context",
    "record_coverage",
    "record_recency",
    "profile_statement_relation",
    "record_composition",
    "record_absence",
    "timing_against_review",
]
# Frozen-carrier shape vocabulary. This is intentionally a closed persisted
# contract, not a read-time derivation from current auditor bindings.
N4_ROLE_EVIDENCE_FUNCTION_VOCABULARY: dict[str, frozenset[str]] = {
    "risk_management_agent": frozenset(
        {"scope_coverage", "input_vintage", "dominant_limitation", "verification", "structure_shape", "concentration_context"}
    ),
    "technical_analyst": frozenset(
        {"window_adequacy", "recency_against_review", "dominant_limitation", "verification", "range_context", "volatility_context"}
    ),
    "fundamentals_analyst": frozenset(
        {"record_coverage", "record_recency", "dominant_limitation", "verification", "profile_statement_relation"}
    ),
    "news_analyst": frozenset(
        {"record_composition", "record_absence", "dominant_limitation", "verification", "timing_against_review"}
    ),
}
# The reviewed role order, taken from the Literal itself so the two cannot drift.
P36_MEASURED_ANALYST_ROLE_ORDER: tuple[str, ...] = get_args(P36MeasuredAnalystRole)
# MEASURE-2 section 4. One closed union with four classes. The persisted value is
# ONE code -- not a free-form status plus an inferred explanation -- because the
# class an outcome belongs to decides which denominator may ever contain it, and
# a reader who has to infer the class from prose will infer it differently.
P36MeasurementOutcomeCode = Literal[
    # 4.1 successful model outcome.
    "accepted",
    # 4.2 model response and content-contract outcomes.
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
    "note_incomplete_response",
    # 4.3 structural pre-dispatch outcomes. These may be role-final with no
    # provider attempt at all; they are not model behaviour and never enter a
    # model-yield denominator.
    "no_evidence",
    "fact_namespace_not_addressable",
    # 4.4 provider/run-health outcomes, excluded from model-behaviour denominators.
    "skipped",
    "failed",
    "rate_limited",
    "quota_exceeded",
    "provider_timeout",
    "provider_auth_error",
    "provider_unavailable",
    # 4.5 invalid/safety response outcomes. Their own population and their own
    # denominator line: neither is a content-gate observation, and neither may be
    # merged into provider-capacity counts.
    "invalid_response",
    "safety_validation_failed",
]
P36_MEASUREMENT_STRUCTURAL_OUTCOME_CODES: frozenset[str] = frozenset(
    {"no_evidence", "fact_namespace_not_addressable"}
)
P36_MEASUREMENT_RUN_HEALTH_OUTCOME_CODES: frozenset[str] = frozenset(
    {
        "skipped",
        "failed",
        "rate_limited",
        "quota_exceeded",
        "provider_timeout",
        "provider_auth_error",
        "provider_unavailable",
    }
)
P36_MEASUREMENT_INVALID_RESPONSE_OUTCOME_CODES: frozenset[str] = frozenset(
    {"invalid_response", "safety_validation_failed"}
)
P36_MEASUREMENT_CONTRACT_VERSION = "p36_live_run_measurement_v1"
SavedEvidenceAvailability = Literal["available", "limited", "not_available", "not_reviewed", "not_applicable"]
SavedPublicEvidenceRightsStatus = Literal["reviewed", "internal_demo_only", "not_reviewed"]
SavedPublicEvidenceFreshnessCategory = Literal["fresh", "stale", "unknown", "not_available", "not_reviewed"]
SavedPublicEvidenceMode = Literal["not_reviewed", "synthetic_demo", "provider_reference"]
SavedStatementGroup = Literal["income_statement", "balance_sheet", "cash_flow"]
SavedStatementMeasureKind = Literal["stock", "flow"]
SavedStatementPeriodType = Literal["quarter", "annual", "ttm", "other"]

# Positive marker for sections that are outside the reviewed source scope by
# policy. Consumers must test this marker rather than maintaining a section-name
# exclusion list; removing it is the reviewed transition to a sourced lane.
POLICY_SCOPE_NOT_REVIEWED_CAVEAT = "policy_scope_not_reviewed"
PublicEvidenceReadiness = Literal["ready", "partial", "not_ready"]
PublicEvidenceState = Literal["prepared", "frozen"]
AgentTeamGenerationRefusalReadiness = Literal["partial", "not_ready"]
AgentTeamGenerationNotReadyReasonCode = Literal[
    "public_evidence_not_prepared",
    "instrument_kind_not_confirmed",
    "instrument_kind_unresolved",
    "required_evidence_unavailable",
    "etf_evidence_contract_not_available",
    "evidence_privacy_validation_failed",
    "frozen_evidence_replacement_forbidden",
]
# Reader wording for a refusal that is about EVIDENCE, not about the trade. Closed
# to one member on purpose: an interim sentence that can be paraphrased will be
# paraphrased, and the paraphrase is where "we could not review this" turns into
# "there is something wrong with this". It says what is missing, that nothing was
# reviewed, and that the limit belongs to the product.
AgentTeamGenerationLimitationNotice = Literal[
    "This is a fund or ETF. Reviews of funds are not available yet, because fund "
    "holdings and fund profile evidence are not connected to this product. Nothing "
    "was reviewed for this symbol. This is a limit of the evidence connected to "
    "this product, not an assessment of the trade."
]
FUND_EVIDENCE_LIMITATION_NOTICE: AgentTeamGenerationLimitationNotice = (
    "This is a fund or ETF. Reviews of funds are not available yet, because fund "
    "holdings and fund profile evidence are not connected to this product. Nothing "
    "was reviewed for this symbol. This is a limit of the evidence connected to "
    "this product, not an assessment of the trade."
)
PublicEvidenceLaneRequirement = Literal["required", "optional", "not_applicable"]
PublicEvidenceReadinessCaveatCode = Literal[
    "instrument_kind_not_confirmed",
    "instrument_kind_unresolved",
    "etf_evidence_contract_not_available",
    "evidence_limited",
    "evidence_not_available",
    "evidence_not_reviewed",
]
PublicEvidenceLaneKey = Literal[
    "instrument_identity",
    "eod_history",
    "company_profile",
    "company_recent_filings",
    "company_fundamentals",
    "etf_profile",
    "etf_holdings",
    "etf_fund_events",
]
SavedPublicEvidenceSectionKey = Literal[
    "public_company_profile",
    "public_fundamentals_snapshot",
    "fred_macro_series_snapshot",
    "public_news_snapshot",
    "public_events_calendar",
    "public_technical_context",
    "public_market_context",
]
SavedPublicEvidenceSourceKey = Literal[
    "sec_edgar_submissions",
    "sec_edgar_recent_filings",
    "fmp_eod_history",
    "fmp_reported_statement_facts",
    "fred_macro_series",
]

_NORMALIZED_EVENT_CARRIER_REF_RE = re.compile(r"^evcar_[a-f0-9]{32}$")
_NORMALIZED_EVENT_CALCULATION_SLOT_REF_RE = re.compile(r"^evslot_[a-f0-9]{32}$")
_NORMALIZED_EVENT_IDENTITY_RE = re.compile(r"(?:evcar|evslot)_[a-z0-9_-]+", re.IGNORECASE)
_NORMALIZED_EVENT_LABEL_FORBIDDEN_RE = re.compile(
    r"(?:https?://|www\.|/archives/|\\archives\\|edgar/data|\b(?:accession|cik|api[_ -]?key|"
    r"secret|token|password)\b|\b(?:econ_evt|filref|evcar|evslot)_[a-z0-9_-]+\b)",
    re.IGNORECASE,
)
_SPECIALIST_ANALYSIS_FIELD_NAMES = frozenset(
    {
        "specialist_analysis_state",
        "specialist_analysis_notice",
        "deterministic_evidence_label",
    }
)
_SPECIALIST_ANALYSIS_NOTICE_BY_STATE = {
    "limited": frozenset(
        {
            "Some specialist analysis was not included.",
            "Specialist analysis was limited by the available evidence.",
        }
    ),
    "unavailable": frozenset(
        {
            None,
            "Specialist analysis unavailable.",
            "Specialist analysis did not complete.",
            "Specialist analysis could not start.",
        }
    ),
}


def _raise_normalized_event_carrier_error(message: str) -> None:
    raise ValidationError.from_exception_data(
        "SavedNormalizedEventCarrierRead",
        [
            {
                "type": "value_error",
                "loc": (),
                "msg": message,
                "input": None,
                "ctx": {"error": ValueError(message)},
            }
        ],
    )


def _contains_specialist_analysis_fields(value: object) -> bool:
    if isinstance(value, Mapping):
        return bool(_SPECIALIST_ANALYSIS_FIELD_NAMES.intersection(value))
    return False


def _log_discarded_validation_cause(error: Exception, *, label: str) -> None:
    """Keep the ORIGINAL cause for the operator before it is reclassified away.

    The reclassifiers below deliberately replace a real validation error with a
    generic one, because the real one echoes the payload and the payload is the
    reader's portfolio. That intent is right and stays. What was wrong is that the
    cause was DESTROYED rather than relocated: a production 500 named "payload is
    not a valid closed projection" and the actual message -- which named the exact
    field and rule -- existed nowhere, so diagnosing it required diffing a commit.

    Messages, locations and types only. `input` is never read, so the payload
    cannot ride out through the log the way it would through `raise ... from`:
    a chained pydantic error carries input_value= in its traceback, which is the
    echo this whole guard exists to prevent.
    """

    details: list[str] = []
    errors = getattr(error, "errors", None)
    if callable(errors):
        try:
            for item in errors():
                location = ".".join(str(part) for part in item.get("loc", ())) or "(root)"
                details.append(f"{location}: {item.get('type', 'unknown')}: {item.get('msg', '')}")
        except Exception:  # noqa: BLE001 - diagnostics must never mask the refusal
            details = []
    if not details:
        # Our own ValueError text, authored here, so it carries no payload.
        details = [str(error)] if isinstance(error, ValueError) else [type(error).__name__]
    _LOGGER.warning("schemas.reclassified_validation_error label=%s causes=%s", label, " | ".join(details))


def _raise_specialist_analysis_error(detail: str) -> None:
    message = f"specialist analysis reader fields: {detail}"
    raise ValidationError.from_exception_data(
        "SpecialistAnalysisReaderFields",
        [
            {
                "type": "value_error",
                "loc": (),
                "msg": message,
                "input": None,
                "ctx": {"error": ValueError(message)},
            }
        ],
    )


_P36_MEASUREMENT_ERROR_TITLE = "SavedP36LiveRunMeasurementRead"
_P36_MEASUREMENT_ERROR_PREFIX = "p36 live-run measurement carrier"


def _raise_p36_measurement_error(detail: str) -> None:
    """Raise a STATIC, input-free measurement-carrier failure (MEASURE-2 8).

    A plain ``raise ValueError`` inside a validator is re-wrapped by Pydantic with
    ``input`` attached, so the failing counts, role, attempt index and outcome code
    are echoed back through ``str()``, ``errors(include_input=True)`` and
    ``json(include_input=True)``. That turns an audit-only structure into a leak
    surface on every failure path, which is exactly the state a private carrier
    must not have. A pre-built ValidationError carries ``input=None`` through every
    enclosing boundary instead, at any nesting depth.

    The detail says which rule failed. It never says what the value was.
    """

    message = f"{_P36_MEASUREMENT_ERROR_PREFIX}: {detail}"
    raise ValidationError.from_exception_data(
        _P36_MEASUREMENT_ERROR_TITLE,
        [
            {
                "type": "value_error",
                "loc": (),
                "msg": message,
                "input": None,
                "ctx": {"error": ValueError(message)},
            }
        ],
    )


def is_p36_measurement_carrier_error(error: Exception) -> bool:
    """Whether this failure came from the measurement carrier (MEASURE-2 8).

    Error containment must preserve the FAILING BOUNDARY'S IDENTITY. An enclosing
    artifact that also holds normalized event identities must not relabel a carrier
    defect as an identity failure: the identity-redaction retry would swallow the
    real cause, and the reader of that error would go looking in the wrong module.
    """

    if isinstance(error, ValidationError):
        return any(
            str(item.get("msg", "")).startswith(f"Value error, {_P36_MEASUREMENT_ERROR_PREFIX}")
            or str(item.get("msg", "")).startswith(_P36_MEASUREMENT_ERROR_PREFIX)
            for item in error.errors(include_input=False)
        )
    return str(error).startswith(_P36_MEASUREMENT_ERROR_PREFIX)


_REDACTED_EVENT_IDENTITY_TOKEN = "[redacted-event-identity]"


def _redact_identity_text(text: str) -> str:
    """Strip raw evcar_/evslot_ values from a message while keeping the message."""

    return _NORMALIZED_EVENT_IDENTITY_RE.sub(_REDACTED_EVENT_IDENTITY_TOKEN, text)


def _raise_identity_safe_validation_error(error: Exception, *, title: str) -> None:
    """Re-raise the SURVIVING cause with its identities redacted (DFIG 3.1).

    The previous behaviour replaced any failure in an alias-bearing payload with
    the generic identity label and discarded the original. That is a state label
    asserting something the system does not know: it reported an identity failure
    for a cause that had nothing to do with identity, and destroyed the evidence
    needed to find the real one. It survived scrutiny across three review rounds
    and produced four wrong conclusions between two reviewers.

    Message, location and category are preserved; only the identity VALUES are
    redacted. `input` is dropped outright so str(), errors(include_input=True) and
    json(include_input=True) are all alias-free. The generic label remains only
    for the case it was always true of: no underlying cause survives.
    """

    details: list[dict[str, object]] = []
    if isinstance(error, ValidationError):
        for item in error.errors(include_input=False):
            message = _redact_identity_text(str(item.get("msg", "")))
            details.append(
                {
                    "type": "value_error",
                    "loc": tuple(item.get("loc", ()) or ()),
                    "msg": message,
                    "input": None,
                    "ctx": {"error": ValueError(message)},
                }
            )
    else:
        message = _redact_identity_text(str(error))
        if message.strip():
            details.append(
                {
                    "type": "value_error",
                    "loc": (),
                    "msg": message,
                    "input": None,
                    "ctx": {"error": ValueError(message)},
                }
            )
    if not details:
        _raise_normalized_event_carrier_error("normalized event identity validation failed")
    raise ValidationError.from_exception_data(title, details)


def _contains_normalized_event_carriers(value: object) -> bool:
    if isinstance(value, BaseModel):
        normalized_events = getattr(value, "normalized_events", ())
        if normalized_events:
            return True
        return any(_contains_normalized_event_carriers(item) for item in value.__dict__.values())
    if isinstance(value, Mapping):
        normalized_events = value.get("normalized_events")
        if normalized_events:
            return True
        return any(_contains_normalized_event_carriers(item) for item in value.values())
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(_contains_normalized_event_carriers(item) for item in value)
    return False


def _contains_normalized_event_identities(value: object) -> bool:
    """Find carrier or calculation aliases before Pydantic serializes errors."""

    if isinstance(value, str):
        return _NORMALIZED_EVENT_IDENTITY_RE.search(value) is not None
    if isinstance(value, BaseModel):
        return any(_contains_normalized_event_identities(item) for item in value.__dict__.values())
    if isinstance(value, Mapping):
        return any(
            _contains_normalized_event_identities(key) or _contains_normalized_event_identities(item)
            for key, item in value.items()
        )
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(_contains_normalized_event_identities(item) for item in value)
    attributes = getattr(value, "__dict__", None)
    if isinstance(attributes, dict):
        return any(_contains_normalized_event_identities(item) for item in attributes.values())
    return False


def _redact_normalized_event_identities(value: object) -> object:
    """Make a safe retry value for Pydantic errors that otherwise echo input."""

    if isinstance(value, str):
        return _NORMALIZED_EVENT_IDENTITY_RE.sub("opaque_event_identity", value)
    if isinstance(value, BaseModel):
        return _redact_normalized_event_identities(value.model_dump(mode="python"))
    if isinstance(value, Mapping):
        return {
            _redact_normalized_event_identities(key): _redact_normalized_event_identities(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact_normalized_event_identities(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_normalized_event_identities(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return type(value)(_redact_normalized_event_identities(item) for item in value)
    attributes = getattr(value, "__dict__", None)
    if isinstance(attributes, dict):
        return _redact_normalized_event_identities(attributes)
    return value


def _raise_redacted_event_identity_validation_error(value: object, handler: Any) -> None:
    redacted = _redact_normalized_event_identities(value)
    if isinstance(redacted, Mapping):
        redacted = {**redacted, "__event_identity_redaction__": None}
    try:
        handler(redacted)
    except (ValidationError, ValueError) as error:
        raise error
    _raise_normalized_event_carrier_error("normalized event identity validation failed")


def _replace_carrier_validation_error(value: object, error: ValidationError, handler: Any | None = None) -> None:
    # MEASURE-2 section 8. A measurement-carrier failure keeps its own identity at
    # every owning boundary. Routing it through the identity path here would relabel
    # it for every caller of this helper at once.
    if is_p36_measurement_carrier_error(error):
        raise error
    if _contains_normalized_event_carriers(value) or _contains_normalized_event_identities(value):
        if handler is not None:
            _raise_redacted_event_identity_validation_error(value, handler)
        # No handler to revalidate with, but the caught error IS the surviving
        # cause. Carrying it redacted beats discarding it for a generic label.
        _raise_identity_safe_validation_error(error, title="SavedNormalizedEventCarrierRead")
    raise error


_FMP_EOD_HISTORY_FACT_KEYS = frozenset({"eod_ohlcv_bar"})
_FMP_FUNDAMENTALS_FACT_KEYS = frozenset(
    {
        "income_statement_revenue",
        "income_statement_gross_profit",
        "income_statement_operating_income",
        "income_statement_net_income",
        "income_statement_earnings_per_share",
        "balance_sheet_total_assets",
        "balance_sheet_total_liabilities",
        "balance_sheet_total_debt",
        "balance_sheet_current_assets",
        "balance_sheet_current_liabilities",
        "cash_flow_operating_cash_flow",
        "cash_flow_capital_expenditure",
        "cash_flow_free_cash_flow",
    }
)
_FRED_MACRO_SERIES_FACT_KEYS = frozenset(
    {
        "fred_consumer_price_index",
        "fred_core_personal_consumption_expenditures",
        "fred_unemployment_rate",
        "fred_federal_funds_rate",
        "fred_ten_year_treasury_yield",
        "fred_yield_curve_spread",
    }
)
AgentTeamPublicRoleName = Literal["fundamentals_analyst", "news_analyst", "technical_analyst"]
AgentTeamReportStatus = Literal[
    "source_snapshot",
    "deterministic_draft",
    "full_agent_report",
    "agent_unavailable",
    "validation_failed",
]
AgentTeamReportRunCompleteness = Literal["full", "partial", "none"]
AgentTeamReportRoleStatus = Literal["completed", "unavailable", "skipped", "gated", "validation_failed"]
AgentTeamReportSynthesisAuthor = Literal["portfolio_manager_agent", "deterministic_template"]

_OPAQUE_SAVED_REVIEW_REFERENCE_RE = re.compile(r"^svrev_[a-z0-9][a-z0-9_-]{5,79}$")
_OPAQUE_SAVED_REVIEW_SOURCE_REFERENCE_RE = re.compile(
    r"^(trrev|workspace|agentrun)_[a-z0-9][a-z0-9_-]{5,79}$"
)
_INTERNAL_DISPLAY_TOKEN_RE = re.compile(r"\b[a-z]+(?:_[a-z0-9]+)+\b")
_DERIVED_EXPOSURE_SECTION_KEYS = frozenset(
    {"before_after_portfolio_impact", "concentration_risk_drift"}
)
_SAVED_REVIEW_FORBIDDEN_KEYS = FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS | {
    "broker_id",
    "broker_ids",
    "broker_account_id",
    "provider_id",
    "provider_ids",
    "provider_trace_id",
    "provider_trace_ids",
    "quantity",
    "quantities",
    "tax_lot",
    "tax_lots",
    "transaction",
    "transactions",
    "order",
    "orders",
    "prompt",
    "prompts",
    "llm_trace",
    "llm_traces",
}
_SAVED_REVIEW_PROHIBITED_PHRASES = (
    "you should",
    "i recommend",
    "financial advice",
    "investment advice",
    "trading advice",
    "trade advice",
    "trade recommendation",
    "investment recommendation",
    "recommendation to buy",
    "recommendation to sell",
    "recommend buying",
    "recommend selling",
    "safe to trade",
    "ready to trade",
    "guaranteed",
    "guaranteed return",
    "place order",
    "submit order",
    "execute trade",
)
_SAVED_REVIEW_ALLOWED_NEGATED_DISCLOSURES = (
    (
        "source: fred, federal reserve bank of st. louis. economic release/calendar metadata only. "
        "not investment advice or a trading signal."
    ),
    (
        "fred aggregates data from multiple sources; releases may lag, revise, or be subject to "
        "source-specific rights. portfolio copilot does not use this as a trade recommendation."
    ),
    (
        "source: sec edgar submissions/index metadata. recent filing metadata only. "
        "not investment advice or a trading signal."
    ),
    (
        "edgar filing metadata may lag, be corrected, or omit filings that are not available through edgar. "
        "portfolio copilot does not interpret filing contents or treat filing metadata as a trading signal."
    ),
)
_SAVED_REVIEW_FORBIDDEN_REFERENCE_TOKENS = (
    "account",
    "acct",
    "broker",
    "provider",
    "snaptrade",
    "secret",
    "token",
    "cash",
    "holding",
    "position",
    "raw",
    "payload",
    "number",
    "taxlot",
    "tax_lot",
    "transaction",
    "order",
    "prompt",
    "trace",
)
_SAVED_REVIEW_FORBIDDEN_VALUE_TOKENS = (
    "provider_account_id",
    "broker_account_id",
    "account_number",
    "raw_payload",
    "raw_provider_payload",
    "raw_holdings",
    "raw_positions",
    "tax_lot",
    "tax lots",
    "raw_balance",
    "buying_power",
    "api_key",
    "access_token",
    "raw_prompt",
    "prompt text",
    "prompt:",
    "llm_trace",
    "provider_trace_id",
)
_PUBLIC_EVIDENCE_FORBIDDEN_KEYS = {
    "article_body",
    "article_bodies",
    "body",
    "completion",
    "completions",
    "html",
    "page_html",
    "prompt",
    "prompts",
    "raw_metadata",
    "raw_payload",
    "raw_provider_payload",
    "raw_response",
    "source_url",
    "source_urls",
    "trace",
    "traces",
    "url",
    "urls",
}
_PUBLIC_EVIDENCE_FORBIDDEN_VALUE_TOKENS = (
    "api_key",
    "access_token",
    "article body",
    "full article",
    "http://",
    "https://",
    "<html",
    "raw payload",
    "raw provider",
    "source_url",
)
_SAVED_TOOL_FREEZE_FORBIDDEN_VALUE_TOKENS = (
    "http://",
    "https://",
    "source_url",
    "raw url",
    "raw payload",
    "provider_account_id",
    "broker_account_id",
    "account_number",
    "buying_power",
    "raw_holdings",
    "raw_positions",
    "tax_lot",
    "trace",
)
_SAVED_TOOL_FREEZE_FORBIDDEN_KEYS = {
    "source_url",
    "source_urls",
    "url",
    "urls",
    "prompt",
    "prompts",
    "raw_prompt",
    "raw_prompts",
    "prompt_text",
    "prompt_messages",
    "trace",
    "traces",
}
_SAVED_TOOL_FREEZE_GENERATED_METRIC_PATTERNS = (
    re.compile(r"(?<![A-Za-z])\$[0-9][0-9,]*(?:\.[0-9]+)?"),
    re.compile(r"\b[0-9]+(?:\.[0-9]+)?\s?%"),
    re.compile(r"\bprice target\b", re.IGNORECASE),
    re.compile(r"\b(?:roi|yield|breakeven|break-even)\b", re.IGNORECASE),
    re.compile(r"\b[0-9]+(?:\.[0-9]+)?\s*(?:shares?|contracts?)\b", re.IGNORECASE),
)
_P36_TOOL_RUN_ARTIFACT_SCHEMA_VERSION = "p36_tool_run_freeze_v1"


def validate_saved_review_artifact_payload(value: object) -> None:
    forbidden = find_forbidden_keys(value, forbidden_keys=_SAVED_REVIEW_FORBIDDEN_KEYS)
    if forbidden:
        raise ValueError(f"saved review artifact contains forbidden private fields: {sorted(forbidden)}")
    rendered = repr(value).lower()
    for token in _SAVED_REVIEW_FORBIDDEN_VALUE_TOKENS:
        if token in rendered:
            raise ValueError(f"saved review artifact contains forbidden private value: {token}")
    for disclosure in _SAVED_REVIEW_ALLOWED_NEGATED_DISCLOSURES:
        rendered = rendered.replace(disclosure, "")
    for phrase in _SAVED_REVIEW_PROHIBITED_PHRASES:
        if phrase in rendered:
            raise ValueError(f"saved review artifact contains prohibited wording: {phrase}")


def validate_saved_tool_freeze_payload(
    value: object,
    *,
    allow_p36_calculation_values: bool = False,
    allow_p36_live_markdown: bool = False,
    allow_p36_pm_synthesis: bool = False,
) -> None:
    """Validate frozen tool-mediated run artifacts before saved-report persistence."""

    validate_saved_review_artifact_payload(value)
    forbidden = find_forbidden_keys(value, forbidden_keys=_SAVED_TOOL_FREEZE_FORBIDDEN_KEYS)
    if forbidden:
        raise ValueError(f"saved tool-mediated run artifact contains forbidden raw-source fields: {sorted(forbidden)}")
    rendered = repr(value).lower()
    for token in _SAVED_TOOL_FREEZE_FORBIDDEN_VALUE_TOKENS:
        if token in rendered:
            raise ValueError(f"saved tool-mediated run artifact contains forbidden value: {token}")
    metric_paths = _find_saved_tool_freeze_metric_strings(
        value,
        allow_quantity_units=allow_p36_calculation_values,
        allow_value_bearing_live_markdown=allow_p36_live_markdown,
        allow_p36_pm_synthesis=allow_p36_pm_synthesis,
    )
    if metric_paths:
        raise ValueError(f"saved tool-mediated run artifact contains generated metric text: {sorted(metric_paths)}")


def _find_saved_tool_freeze_metric_strings(
    value: object,
    *,
    prefix: str = "",
    allow_quantity_units: bool = False,
    allow_value_bearing_live_markdown: bool = False,
    allow_p36_pm_synthesis: bool = False,
) -> set[str]:
    if isinstance(value, str):
        patterns = _SAVED_TOOL_FREEZE_GENERATED_METRIC_PATTERNS
        if allow_quantity_units:
            patterns = tuple(
                pattern
                for pattern in _SAVED_TOOL_FREEZE_GENERATED_METRIC_PATTERNS
                if "shares?" not in pattern.pattern and "contracts?" not in pattern.pattern
            )
        if any(pattern.search(value) for pattern in patterns):
            return {prefix or "<value>"}
        return set()
    if isinstance(value, dict):
        found: set[str] = set()
        for key, item in value.items():
            key_path = f"{prefix}.{key}" if prefix else str(key)
            if allow_value_bearing_live_markdown and str(key) == "live_report_markdown":
                continue
            if allow_p36_pm_synthesis and str(key) in {
                "evidence_weighting",
                "evidence_tensions",
                "verification_priorities",
                "trust_assessment",
            }:
                continue
            found.update(
                _find_saved_tool_freeze_metric_strings(
                    item,
                    prefix=key_path,
                    allow_quantity_units=allow_quantity_units,
                    allow_value_bearing_live_markdown=allow_value_bearing_live_markdown,
                    allow_p36_pm_synthesis=allow_p36_pm_synthesis,
                )
            )
        return found
    if isinstance(value, (list, tuple)):
        found = set()
        for index, item in enumerate(value):
            item_path = f"{prefix}[{index}]" if prefix else f"[{index}]"
            found.update(
                _find_saved_tool_freeze_metric_strings(
                    item,
                    prefix=item_path,
                    allow_quantity_units=allow_quantity_units,
                    allow_value_bearing_live_markdown=allow_value_bearing_live_markdown,
                    allow_p36_pm_synthesis=allow_p36_pm_synthesis,
                )
            )
        return found
    return set()


def validate_saved_review_reference(value: str) -> None:
    ref = value.strip()
    if ref != value or _OPAQUE_SAVED_REVIEW_REFERENCE_RE.fullmatch(ref) is None:
        raise ValueError("saved review artifact reference must be an opaque svrev_ reference")
    suffix = ref.removeprefix("svrev_").lower()
    if any(token in suffix for token in _SAVED_REVIEW_FORBIDDEN_REFERENCE_TOKENS):
        raise ValueError("saved review artifact reference must not contain broker, account, provider, or private-data hints")


def validate_saved_review_source_reference(value: str) -> None:
    ref = value.strip()
    if ref != value or _OPAQUE_SAVED_REVIEW_SOURCE_REFERENCE_RE.fullmatch(ref) is None:
        raise ValueError("saved review source reference must be an opaque app-owned source reference")
    suffix = re.sub(r"^(trrev|workspace|agentrun)_", "", ref.lower(), count=1)
    if any(token in suffix for token in _SAVED_REVIEW_FORBIDDEN_REFERENCE_TOKENS):
        raise ValueError("saved review source reference must not contain broker, account, provider, or private-data hints")


def validate_public_evidence_payload(value: object) -> None:
    validate_saved_review_artifact_payload(value)
    forbidden = find_forbidden_keys(value, forbidden_keys=_PUBLIC_EVIDENCE_FORBIDDEN_KEYS)
    if forbidden:
        raise ValueError(f"public evidence contains forbidden raw-source fields: {sorted(forbidden)}")
    rendered = repr(value).lower()
    for token in _PUBLIC_EVIDENCE_FORBIDDEN_VALUE_TOKENS:
        if token in rendered:
            raise ValueError(f"public evidence contains forbidden raw-source value: {token}")


class ReportThreadCreate(BaseModel):
    account_id: UUID | None = None
    title: str = Field(min_length=1, max_length=200)
    report_type: str = Field(default="portfolio_report", min_length=1, max_length=80)
    status: ReportThreadStatus = "draft"


class ReportPublicEvidenceAttributionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    section_key: Literal["public_company_profile"]
    source_key: Literal["sec_edgar_submissions"]
    source_label: Literal["SEC EDGAR metadata - company profile only"]
    availability: Literal["available", "limited"]
    has_sic_label: bool

    @model_validator(mode="after")
    def attribution_must_be_safe(self) -> "ReportPublicEvidenceAttributionRead":
        validate_public_evidence_payload(self.model_dump(mode="python"))
        return self


class ProjectedRoleSectionCoverageRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rendered_role_section_count: int = Field(ge=0)
    total_role_section_count: int = Field(ge=0)


class ReportThreadRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    account_id: UUID | None
    title: str
    report_type: str
    status: str
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None
    scope_metadata: ReportScopeMetadataRead | None = None
    agent_summary: "SavedAgentTeamSummaryApiRead | None" = None
    public_evidence_attribution: ReportPublicEvidenceAttributionRead | None = None
    projected_role_section_coverage: ProjectedRoleSectionCoverageRead | None = None
    specialist_analysis_state: SpecialistAnalysisState | None = None
    specialist_analysis_notice: SpecialistAnalysisNotice | None = None
    deterministic_evidence_label: DeterministicEvidenceLabel | None = None


class ReportMessageCreate(BaseModel):
    sender_type: ReportMessageSender
    message_type: ReportMessageType
    content_markdown: str | None = None
    content_json: dict[str, Any] | None = None
    sequence: int = Field(ge=1)
    visibility: ReportMessageVisibility = "private"


class ReportMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    thread_id: UUID
    sender_type: str
    message_type: str
    content_markdown: str | None
    content_json: dict[str, Any] | None
    sequence: int
    visibility: str
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None


class ReportThreadDetailRead(ReportThreadRead):
    messages: list[ReportMessageRead] = Field(default_factory=list)
    agent_team_report: "AgentTeamReportRead | None" = None
    agent_team_retry_eligible: bool | None = None


class SavedDeterministicReviewSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    supported_flow: str
    review_flow_label: str
    symbol_or_underlying: str | None = None
    review_actionability_status: str
    actionability_label: str
    highest_severity: str | None = None
    report_status: str
    broker_snapshot_freshness_label: str | None = None
    market_quote_freshness_label: str | None = None
    caveat_codes: tuple[str, ...]
    derived_exposure_sections: tuple["SavedEvidenceSectionRead", ...] = ()
    instrument_identity: InstrumentIdentityRead = Field(default_factory=InstrumentIdentityRead)
    current_quote: "SavedCurrentQuoteRead | None" = None

    @model_validator(mode="after")
    def deterministic_summary_must_be_safe(self) -> "SavedDeterministicReviewSummaryRead":
        _validate_derived_exposure_sections(self.derived_exposure_sections)
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        return self


class SavedAgentTeamRoleSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    role_name: str
    display_name: str
    role_status: AgentTeamReportRoleStatus = "completed"
    provider_status: str
    summary_markdown: str | None = None
    live_report_markdown: str | None = None
    analysis_status: Literal[
        "accepted", "withheld_by_review", "provider_unavailable", "note_incomplete_response", "no_evidence"
    ] | None = None
    analyst_note_failure_code: AnalystNoteFailureCode | None = None
    evidence_references: tuple[str, ...] = ()
    warning_codes: tuple[str, ...]
    unavailable_reason: str | None = None

    @model_validator(mode="after")
    def agent_role_summary_must_be_safe(self) -> "SavedAgentTeamRoleSummaryRead":
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        from app.services.agent_team.safety.report_output_safety import validate_agent_team_report_output

        validate_agent_team_report_output(
            {
                "role_sections": (
                    {
                        "role_name": self.role_name,
                        "section_markdown": self.summary_markdown,
                        "live_report_markdown": self.live_report_markdown,
                        "evidence_references": self.evidence_references,
                    },
                )
            },
            label="agent-team role summary",
            allow_p36_live_markdown=True,
        )
        return self


class SavedToolMediatedPlannedToolRequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    tool_name: str
    args: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def planned_tool_request_must_be_safe(self) -> "SavedToolMediatedPlannedToolRequestRead":
        validate_saved_tool_freeze_payload(self.model_dump(mode="python"))
        return self


class SavedToolMediatedRolePlanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    role_name: str
    tool_requests: tuple[SavedToolMediatedPlannedToolRequestRead, ...]
    rationale_code: str

    @model_validator(mode="after")
    def role_plan_must_be_safe(self) -> "SavedToolMediatedRolePlanRead":
        validate_saved_tool_freeze_payload(self.model_dump(mode="python"))
        return self


class SavedToolMediatedToolResultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    tool_name: str
    role_name: str
    status: str
    evidence_tier: str
    data_mode: str
    source_key: str
    source_label: str
    availability: SavedEvidenceAvailability
    freshness: str | None = None
    as_of: datetime | None = None
    scope: dict[str, Any] = Field(default_factory=dict)
    caveat_codes: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    summary_payload: dict[str, Any] = Field(default_factory=dict)
    provenance: str
    latency_ms: int = Field(ge=0)
    estimated_cost: str
    is_mock: bool
    contract_version: str

    @model_validator(mode="wrap")
    @classmethod
    def event_identity_validation_errors_must_not_echo(
        cls,
        value: object,
        handler: Any,
    ) -> "SavedToolMediatedToolResultRead":
        try:
            return handler(value)
        except (ValidationError, ValueError) as error:
            if _contains_normalized_event_identities(value):
                _raise_redacted_event_identity_validation_error(value, handler)
            raise error

    @model_validator(mode="after")
    def tool_result_must_be_safe(self) -> "SavedToolMediatedToolResultRead":
        try:
            from app.services.agent_team.tools.envelopes import P36_CALC_TOOL_CONTRACT_VERSIONS

            validate_saved_tool_freeze_payload(
                self.model_dump(mode="python"),
                allow_p36_calculation_values=self.contract_version in P36_CALC_TOOL_CONTRACT_VERSIONS,
            )
            if self.contract_version in P36_CALC_TOOL_CONTRACT_VERSIONS:
                # P36 results are value-bearing. Reconstruct the app-owned envelope
                # on readback so a persisted artifact cannot bypass the same exact
                # shape, tier, privacy, and legacy-scanner reconciliation used when
                # the calculation was first frozen.
                from app.services.agent_team.tools.envelopes import ToolResult

                ToolResult(**self.model_dump(mode="python"))
        except (ValidationError, ValueError) as error:
            if _contains_normalized_event_identities(self):
                # DFIG 3.1: carry the REDACTED ORIGINAL cause. Replacing it with the
                # generic identity label reported an identity failure for a cause
                # that was not about identity, and destroyed the evidence needed to
                # find the real one.
                _raise_identity_safe_validation_error(error, title=type(self).__name__)
            raise error
        return self


class SavedToolMediatedRoleFindingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    finding_type: str
    claim_text: str
    evidence_refs: tuple[str, ...]
    caveat_codes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def role_finding_must_be_safe(self) -> "SavedToolMediatedRoleFindingRead":
        validate_saved_tool_freeze_payload(self.model_dump(mode="python"))
        return self


class SavedN4AnalystAtomOutcomeRead(BaseModel):
    """Closed, non-prose N4 atom outcome retained only in the frozen artifact."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    function: N4AnalystAtomFunction
    claim_type: N4AnalystAtomClaimType
    outcome_code: AnalystNoteFailureCode | Literal["accepted"]

    @model_validator(mode="after")
    def atom_outcome_must_be_safe(self) -> "SavedN4AnalystAtomOutcomeRead":
        validate_saved_tool_freeze_payload(self.model_dump(mode="python"))
        return self


class SavedN4FactContractFailureCountRead(BaseModel):
    """One closed fact-contract cause and how often it fired for this role.

    Private frozen audit metadata. It carries a cause and a count and nothing
    else: no rejected prose, submitted reference, display label, value, or
    registry content, so the record can say which rule failed without preserving
    what the model wrote when it failed.
    """

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    cause: N4FactContractCause
    count: int = Field(ge=1)

    @model_validator(mode="after")
    def fact_contract_count_must_be_safe(self) -> "SavedN4FactContractFailureCountRead":
        validate_saved_tool_freeze_payload(self.model_dump(mode="python"))
        return self


class SavedN4RoleEvidenceBasisRead(BaseModel):
    """Private, run-owned basis for one analyst's final note request.

    The originating run computes these tuples. Read/freeze validation only checks
    the closed shape and uniqueness; artifact-local pointer and same-role checks
    happen when the complete frozen tool-result tuple is available.
    """

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    basis_version: Literal["p36_n4_role_evidence_basis_v1"] = "p36_n4_role_evidence_basis_v1"
    role_name: P36MeasuredAnalystRole
    served_tool_result_indices: tuple[StrictInt, ...]
    eligible_functions: tuple[N4RoleEvidenceFunction, ...]
    required_functions: tuple[N4RoleEvidenceFunction, ...]

    @model_validator(mode="after")
    def basis_shape_must_be_closed(self) -> "SavedN4RoleEvidenceBasisRead":
        allowed_functions = N4_ROLE_EVIDENCE_FUNCTION_VOCABULARY.get(self.role_name)
        if allowed_functions is None:
            raise ValueError("N4 evidence basis role is not in the closed vocabulary")
        if not set(self.eligible_functions) <= allowed_functions:
            raise ValueError("N4 evidence basis eligible function is not valid for its role")
        if not set(self.required_functions) <= allowed_functions:
            raise ValueError("N4 evidence basis required function is not valid for its role")
        if not set(self.required_functions) <= set(self.eligible_functions):
            raise ValueError("N4 evidence basis required functions must be eligible")
        if any(index < 0 for index in self.served_tool_result_indices):
            raise ValueError("N4 evidence basis pointers must be non-negative")
        if len(set(self.served_tool_result_indices)) != len(self.served_tool_result_indices):
            raise ValueError("N4 evidence basis pointers must be unique")
        if len(set(self.eligible_functions)) != len(self.eligible_functions):
            raise ValueError("N4 evidence basis eligible functions must be unique")
        if len(set(self.required_functions)) != len(self.required_functions):
            raise ValueError("N4 evidence basis required functions must be unique")
        validate_saved_tool_freeze_payload(self.model_dump(mode="python"))
        return self


class SavedToolMediatedRoleFindingSetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    role_name: str
    role_status: AgentTeamReportRoleStatus
    findings: tuple[SavedToolMediatedRoleFindingRead, ...]
    warning_codes: tuple[str, ...]
    unavailable_reason: str | None = None
    live_report_markdown: str | None = None
    analysis_status: Literal[
        "accepted", "withheld_by_review", "provider_unavailable", "note_incomplete_response", "no_evidence"
    ] | None = None
    analyst_note_failure_code: AnalystNoteFailureCode | None = None
    analyst_atom_outcomes: tuple[SavedN4AnalystAtomOutcomeRead, ...] = ()
    # Additive and historical-safe: an artifact frozen before this contract has no
    # field and reads as an empty tuple, with no migration or backfill.
    fact_contract_failure_counts: tuple[SavedN4FactContractFailureCountRead, ...] = ()
    # Additive and historical-safe: older role findings omit the run-owned basis.
    # None means historical omission; it is never reconstructed at read time.
    evidence_basis: SavedN4RoleEvidenceBasisRead | None = None

    @model_validator(mode="after")
    def role_finding_set_must_be_safe(self) -> "SavedToolMediatedRoleFindingSetRead":
        if self.evidence_basis is not None and self.evidence_basis.role_name != self.role_name:
            raise ValueError("N4 evidence basis role must match its containing role finding set")
        # TOTAL invariant, both directions, enforced HERE so direct construction,
        # the auditor rebuild and deserialization all obey the same rule.
        #
        # It could not live here while the envelope precondition also froze
        # note_fact_contract: that path fires before anything is offered, so no
        # closed cause describes it, and enforcing the rule at this boundary would
        # have forced a borrowed, false cause onto it. The precondition now carries
        # fact_namespace_not_addressable, which is what it actually is, so the rule
        # is true for every instance however built.
        #
        # A cause is ATTRIBUTED, never inferred from the code. A code with no cause
        # records "something about facts failed", which is what per-cause
        # attribution replaces; a cause on another code attributes a failure that
        # did not happen. Deliberate; decided in review -- do not simplify.
        if self.analyst_note_failure_code == "note_fact_contract":
            if not self.fact_contract_failure_counts:
                raise ValueError("note_fact_contract requires at least one attributed fact-contract cause")
        elif self.fact_contract_failure_counts:
            raise ValueError("fact-contract counts are only valid for note_fact_contract")
        causes = [entry.cause for entry in self.fact_contract_failure_counts]
        if len(set(causes)) != len(causes):
            raise ValueError("each fact-contract cause appears at most once for one role")
        validate_saved_tool_freeze_payload(
            self.model_dump(mode="python"),
            allow_p36_live_markdown=True,
        )
        return self


class SavedToolMediatedContradictionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    evidence_ref: str
    role_a: str
    role_b: str
    description: str

    @model_validator(mode="after")
    def contradiction_must_be_safe(self) -> "SavedToolMediatedContradictionRead":
        validate_saved_tool_freeze_payload(self.model_dump(mode="python"))
        return self


class SavedToolMediatedAuditorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    audit_version: str
    role_verdicts: tuple[tuple[str, bool], ...]
    contradictions: tuple[SavedToolMediatedContradictionRead, ...]
    dropped_claims: tuple[str, ...]
    repass_triggered: bool
    eval_flags: tuple[str, ...]

    @model_validator(mode="after")
    def auditor_must_be_safe(self) -> "SavedToolMediatedAuditorRead":
        validate_saved_tool_freeze_payload(self.model_dump(mode="python"))
        return self


class SavedToolMediatedProviderRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    role_name: str
    provider: str
    model: str
    prompt_version: str
    status: str
    tokens_in: int | None = Field(default=None, ge=0)
    tokens_out: int | None = Field(default=None, ge=0)
    estimated_cost: str | None = None
    is_mock: bool
    model_chain_position: int | None = Field(default=None, ge=0)
    attempted_models: tuple[str, ...] = ()
    # MEASURE-2 section 3. The ONLY join between provider health/cost metadata and
    # the private measurement carrier, and deliberately an opaque integer: it
    # carries no provider, model, token, cost or latency meaning of its own, and
    # neither structure it joins ever reaches a reader-safe projection. Additive
    # and historical-compatible -- a run frozen before this contract reads as None
    # and is not backfilled.
    attempt_index: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def provider_run_must_be_safe(self) -> "SavedToolMediatedProviderRunRead":
        validate_saved_tool_freeze_payload(self.model_dump(mode="python"))
        return self


class SavedP36PmSynthesisRead(BaseModel):
    """Frozen typed PM content; the composer owns all list/heading markup."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    evidence_weighting: str = Field(min_length=1)
    evidence_tensions: tuple[str, ...] = ()
    verification_priorities: tuple[str, ...] = ()
    trust_assessment: str = Field(min_length=1)

    @model_validator(mode="after")
    def pm_synthesis_must_be_safe(self) -> "SavedP36PmSynthesisRead":
        validate_saved_tool_freeze_payload(
            self.model_dump(mode="python"),
            allow_p36_pm_synthesis=True,
        )
        return self


class SavedP36AttemptMeasurementRead(BaseModel):
    """One bounded analyst attempt's model-reference funnel (MEASURE-2 2, 5).

    Private frozen audit metadata. It holds counts, one closed outcome code and
    closed fact-contract causes -- no reference, slot, label, fact key, value,
    prose, prompt content, source key, account datum, identifier, provider name,
    model name, timestamp, latency, token count or cost. The record can therefore
    say which rule the model tripped without preserving anything the model wrote.
    """

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    attempt_index: int = Field(ge=0)
    role_attempt_number: int = Field(ge=1)
    outcome_code: P36MeasurementOutcomeCode
    model_reference_eligible_count: int = Field(ge=0)
    model_reference_submitted_occurrence_count: int = Field(ge=0)
    model_reference_submitted_distinct_count: int = Field(ge=0)
    model_reference_selected_eligible_distinct_count: int = Field(ge=0)
    model_reference_resolved_occurrence_count: int = Field(ge=0)
    model_reference_resolved_distinct_count: int = Field(ge=0)
    model_reference_consumed_distinct_count: int = Field(ge=0)
    model_reference_omitted_distinct_count: int = Field(ge=0)
    fact_contract_failure_counts: tuple[SavedN4FactContractFailureCountRead, ...] = ()

    @model_validator(mode="after")
    def attempt_counters_must_be_consistent(self) -> "SavedP36AttemptMeasurementRead":
        # Each inequality is checked SEPARATELY so a violation names the rule it
        # broke. A single combined assertion would report "counters inconsistent"
        # for nine different defects, and the one number that was wrong would stay
        # hidden behind the eight that were right.
        if self.model_reference_submitted_distinct_count > self.model_reference_submitted_occurrence_count:
            _raise_p36_measurement_error("submitted distinct exceeds submitted occurrences")
        if self.model_reference_selected_eligible_distinct_count > self.model_reference_submitted_distinct_count:
            _raise_p36_measurement_error("selected eligible distinct exceeds submitted distinct")
        if self.model_reference_selected_eligible_distinct_count > self.model_reference_eligible_count:
            _raise_p36_measurement_error("selected eligible distinct exceeds the offered eligible set")
        if self.model_reference_resolved_occurrence_count > self.model_reference_submitted_occurrence_count:
            _raise_p36_measurement_error("resolved occurrences exceed submitted occurrences")
        if self.model_reference_resolved_distinct_count > self.model_reference_submitted_distinct_count:
            _raise_p36_measurement_error("resolved distinct exceeds submitted distinct")
        if self.model_reference_resolved_distinct_count > self.model_reference_selected_eligible_distinct_count:
            _raise_p36_measurement_error("resolved distinct exceeds selected eligible distinct")
        if self.model_reference_consumed_distinct_count > self.model_reference_resolved_distinct_count:
            _raise_p36_measurement_error("consumed distinct exceeds resolved distinct")
        if self.model_reference_consumed_distinct_count > self.model_reference_eligible_count:
            _raise_p36_measurement_error("consumed distinct exceeds the offered eligible set")
        # omitted is DEFINED as eligible minus selected: an eligible offered fact the
        # model did not select. It does not mean "not consumed" -- a selected
        # reference can fail resolution or whole-note acceptance without being
        # relabelled as omitted, and relabelling it would blame the model for a
        # backend rejection.
        if self.model_reference_omitted_distinct_count != (
            self.model_reference_eligible_count - self.model_reference_selected_eligible_distinct_count
        ):
            _raise_p36_measurement_error("omitted distinct does not equal eligible minus selected eligible")
        # Consumption is defined only against an ACCEPTED composition. A rejected
        # note has no accepted composition, so nothing was inserted into one.
        if self.outcome_code != "accepted" and self.model_reference_consumed_distinct_count:
            _raise_p36_measurement_error("only an accepted attempt can consume a reference")
        if self.outcome_code == "accepted":
            # ACCEPTANCE IS TOTAL (contract 5, 6). An accepted note required every
            # submitted occurrence to resolve exactly once and every resolved
            # reference to be consumed exactly once in the composed section. So an
            # accepted record whose funnel narrows is not describing a model that
            # did slightly worse -- it is describing a note the gates could not have
            # accepted, which means the counters and the composition disagree about
            # the same attempt. Enforced here so that disagreement cannot be frozen
            # and later read as a yield below one.
            if self.model_reference_resolved_occurrence_count != self.model_reference_submitted_occurrence_count:
                _raise_p36_measurement_error("an accepted attempt resolves every submitted occurrence")
            if self.model_reference_resolved_distinct_count != self.model_reference_submitted_distinct_count:
                _raise_p36_measurement_error("an accepted attempt resolves every submitted reference")
            # selected == submitted follows and is deliberately NOT re-checked: with
            # resolved == submitted above and resolved <= selected <= submitted from
            # the general inequalities, a mismatch is already impossible to
            # construct. A fourth check would be a branch no input can reach, and an
            # unreachable guard reads like protection while protecting nothing.
            if self.model_reference_consumed_distinct_count != self.model_reference_resolved_distinct_count:
                _raise_p36_measurement_error("an accepted attempt consumes every resolved reference")
        if self.outcome_code == "note_fact_contract":
            if not self.fact_contract_failure_counts:
                _raise_p36_measurement_error("note_fact_contract requires at least one attributed cause")
        elif self.fact_contract_failure_counts:
            _raise_p36_measurement_error("fact-contract causes are only valid for note_fact_contract")
        causes = [entry.cause for entry in self.fact_contract_failure_counts]
        if len(set(causes)) != len(causes):
            _raise_p36_measurement_error("each fact-contract cause appears at most once for one attempt")
        validate_saved_tool_freeze_payload(self.model_dump(mode="python"))
        return self

    @model_validator(mode="wrap")
    @classmethod
    def attempt_failures_must_be_static(cls, value: object, handler: Any) -> "SavedP36AttemptMeasurementRead":
        # Declared LAST so it wraps the field validation and the after-validator
        # both. Every failure of this model -- wrong type, negative count, extra
        # field, broken invariant -- leaves as a static, input-free carrier error.
        return _p36_measurement_static_validation(value, handler)


class SavedP36RoleMeasurementRead(BaseModel):
    """One measured analyst role's attempts and its final outcome (MEASURE-2 2, 5)."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    role_name: P36MeasuredAnalystRole
    final_outcome_code: P36MeasurementOutcomeCode
    final_attempt_index: int | None = Field(default=None, ge=0)
    final_model_reference_consumed_count: int = Field(ge=0)
    final_role_section_figure_count: int = Field(ge=0)
    attempts: tuple[SavedP36AttemptMeasurementRead, ...] = ()

    @model_validator(mode="after")
    def role_attempts_must_be_consistent(self) -> "SavedP36RoleMeasurementRead":
        indices = [attempt.attempt_index for attempt in self.attempts]
        if len(set(indices)) != len(indices):
            _raise_p36_measurement_error("attempt indices repeat within one role")
        # 1..N, in order. TUPLE ORDER IS NEVER ATTEMPT IDENTITY, so the numbering is
        # checked against the values themselves: a carrier whose numbers merely
        # happen to be sorted would otherwise pass while claiming a first pass that
        # was not first.
        if [attempt.role_attempt_number for attempt in self.attempts] != list(range(1, len(self.attempts) + 1)):
            _raise_p36_measurement_error("role attempt numbers are not contiguous from one")
        if self.attempts:
            if self.final_attempt_index is None:
                _raise_p36_measurement_error("a role with attempts must point at its final attempt")
            if indices.count(self.final_attempt_index) != 1:
                _raise_p36_measurement_error("the final attempt pointer matches no attempt of this role")
        else:
            if self.final_attempt_index is not None:
                _raise_p36_measurement_error("a role with no attempts cannot point at a final attempt")
            # A role that never dispatched can only have ended structurally. Any
            # other final code would assert model behaviour that never happened.
            if self.final_outcome_code not in P36_MEASUREMENT_STRUCTURAL_OUTCOME_CODES:
                _raise_p36_measurement_error("a role with no attempts must end on a structural precondition")
        if self.final_outcome_code == "accepted":
            final = next(
                (attempt for attempt in self.attempts if attempt.attempt_index == self.final_attempt_index),
                None,
            )
            if final is None or final.outcome_code != "accepted":
                _raise_p36_measurement_error("an accepted role must point at an accepted attempt")
            if self.final_model_reference_consumed_count != final.model_reference_consumed_distinct_count:
                _raise_p36_measurement_error("final consumed count does not match the accepted attempt")
            if self.final_role_section_figure_count != final.model_reference_consumed_distinct_count:
                _raise_p36_measurement_error("final section figure count does not match the accepted attempt")
        else:
            if self.final_model_reference_consumed_count or self.final_role_section_figure_count:
                _raise_p36_measurement_error("only an accepted role carries final consumed and figure counts")
        validate_saved_tool_freeze_payload(self.model_dump(mode="python"))
        return self

    @model_validator(mode="wrap")
    @classmethod
    def role_failures_must_be_static(cls, value: object, handler: Any) -> "SavedP36RoleMeasurementRead":
        return _p36_measurement_static_validation(value, handler)


class SavedP36LiveRunMeasurementRead(BaseModel):
    """The private live-run measurement carrier, v1 (MEASURE-2 2).

    Internal audit material with the retention of the artifact that owns it. It is
    excluded from every report-list, report-detail, progress, retry, export and
    frontend projection, and never enters a prompt, provider request, error body,
    warning, diagnostic or log. There is no separate measurement store, export
    surface, telemetry copy or cross-report aggregation: deleting the artifact
    deletes this.

    Attempt indices restart per artifact and mean nothing across reports. The
    carrier holds no cross-report identifier, and no global uniqueness or
    cross-user lookup is authorized.
    """

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    contract_version: Literal["p36_live_run_measurement_v1"] = "p36_live_run_measurement_v1"
    floor_eligible_figure_count: int = Field(ge=0)
    roles: tuple[SavedP36RoleMeasurementRead, ...]

    @model_validator(mode="after")
    def carrier_roles_must_be_complete(self) -> "SavedP36LiveRunMeasurementRead":
        if tuple(role.role_name for role in self.roles) != P36_MEASURED_ANALYST_ROLE_ORDER:
            # Missing, duplicate, extra or reordered roles FAIL rather than being
            # repaired. A repaired carrier would silently describe a different run
            # from the one that happened.
            _raise_p36_measurement_error("the carrier must hold the four measured roles in reviewed order")
        indices = [attempt.attempt_index for role in self.roles for attempt in role.attempts]
        if len(set(indices)) != len(indices):
            _raise_p36_measurement_error("attempt indices repeat across roles in one artifact")
        validate_saved_tool_freeze_payload(self.model_dump(mode="python"))
        return self

    @model_validator(mode="wrap")
    @classmethod
    def carrier_failures_must_be_static(cls, value: object, handler: Any) -> "SavedP36LiveRunMeasurementRead":
        return _p36_measurement_static_validation(value, handler)


def _p36_measurement_static_validation(value: object, handler: Any) -> Any:
    """Make every measurement-carrier failure static and input-free (MEASURE-2 8).

    Our own invariant failures already carry a static reason and are re-raised
    unchanged. Everything else Pydantic can produce -- a wrong type, a negative
    count, an extra field -- would otherwise echo the offending payload, so it is
    replaced by a shape failure that names no value.
    """

    try:
        return handler(value)
    except (ValidationError, ValueError) as error:
        if is_p36_measurement_carrier_error(error):
            raise
        _raise_p36_measurement_error("payload does not satisfy the closed v1 carrier shape")
    raise AssertionError("unreachable")  # pragma: no cover


class P36AttemptJoinRun(Protocol):
    """The only two fields the attempt join reads from a provider run.

    Deliberately narrow: the join runs at freeze time over in-memory run metadata
    and again at readback over the frozen schema, and both must answer the same
    question. Nothing about provider, model, tokens, cost or latency participates.
    """

    role_name: str
    attempt_index: int | None


def validate_p36_measurement_attempt_joins(
    measurement: "SavedP36LiveRunMeasurementRead | None",
    provider_runs: "Sequence[P36AttemptJoinRun]",
) -> None:
    """Join private measurement attempts to frozen provider runs (MEASURE-2 3, 10).

    The shared opaque integer is the only join key. A dangling one on either side
    fails closed: an index that points at no attempt describes a measurement that
    was never recorded, and a measured analyst run with no index cannot be joined
    to the funnel it produced. Neither is repairable after the fact, because
    nothing else in the artifact carries attempt identity -- tuple position, role
    order and provider output are all explicitly not it.
    """

    run_indices = [run.attempt_index for run in provider_runs if run.attempt_index is not None]
    if len(set(run_indices)) != len(run_indices):
        _raise_p36_measurement_error("two provider runs claim one attempt index")
    if measurement is None:
        # A historical run keeps attempt_index=None and stays readable. An index
        # WITHOUT a carrier is different: it joins to nothing.
        if run_indices:
            _raise_p36_measurement_error("a provider run claims an attempt index with no carrier attached")
        return
    role_by_index = {
        attempt.attempt_index: role.role_name for role in measurement.roles for attempt in role.attempts
    }
    # A None index on an analyst run is not a defect. A bounded loop also spends
    # turns requesting calculations, and those are not note attempts -- they carry
    # no reference funnel and no outcome code, so they join to nothing by design.
    for run in provider_runs:
        if run.attempt_index is None:
            continue
        if role_by_index.get(run.attempt_index) != run.role_name:
            _raise_p36_measurement_error("a provider run attempt index matches no attempt of its own role")
    # BOTH DIRECTIONS. Checking only run-to-attempt leaves the failure that matters
    # most undetected: an attempt with no provider run is a measurement of a
    # provider call the frozen artifact has no record of, and it is exactly what a
    # measured population must never contain -- an attempt whose cost, model and
    # health cannot be looked up is an unauditable row that still counts.
    run_index_counts: dict[int, int] = {}
    for run in provider_runs:
        if run.attempt_index is not None:
            run_index_counts[run.attempt_index] = run_index_counts.get(run.attempt_index, 0) + 1
    for attempt_index in role_by_index:
        if run_index_counts.get(attempt_index, 0) != 1:
            _raise_p36_measurement_error("an attempt is not joined by exactly one provider run")


class SavedToolMediatedRunArtifactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    artifact_schema_version: Literal["p33a_tool_run_freeze_v1", "p36_tool_run_freeze_v1"] = "p33a_tool_run_freeze_v1"
    provider_mode: Literal["tool_mediated_mock", "tool_mediated_live"]
    plan_version: str
    audit_version: str
    locked_question: str
    dimensions: tuple[str, ...]
    role_plan: tuple[SavedToolMediatedRolePlanRead, ...]
    tool_results: tuple[SavedToolMediatedToolResultRead, ...]
    audited_findings: tuple[SavedToolMediatedRoleFindingSetRead, ...]
    auditor: SavedToolMediatedAuditorRead
    provider_runs: tuple[SavedToolMediatedProviderRunRead, ...] = ()
    pm_synthesis: SavedP36PmSynthesisRead | None = None
    pm_fallback_reason: Literal["unavailable", "gate_drop"] | None = None
    pm_gate_failure_code: P36PmGateFailureCode | None = None
    open_questions: tuple[str, ...]
    synthesis_evidence_references: tuple[str, ...]
    warning_codes: tuple[str, ...]
    tool_result_count: int = Field(ge=0)
    frozen_at: datetime
    # MEASURE-2 section 1. Optional, private, versioned internal audit material.
    # Additive and historical-compatible: an artifact frozen before this contract
    # omits the field and reads as None, which means NOT MEASURED, never zero. It
    # is not backfilled, migrated, recomputed or reinterpreted.
    live_run_measurement: SavedP36LiveRunMeasurementRead | None = None

    @model_validator(mode="wrap")
    @classmethod
    def event_identity_validation_errors_must_not_echo(
        cls,
        value: object,
        handler: Any,
    ) -> "SavedToolMediatedRunArtifactRead":
        try:
            return handler(value)
        except (ValidationError, ValueError) as error:
            # MEASURE-2 section 8. The carrier's own failure survives FIRST. An
            # artifact that also holds normalized event identities would otherwise
            # send this through the identity-redaction retry, which reports an
            # identity failure for a defect that has nothing to do with identity --
            # the same reclassification DFIG 3.1 already had to undo once.
            if is_p36_measurement_carrier_error(error):
                raise
            if _contains_normalized_event_identities(value):
                _raise_redacted_event_identity_validation_error(value, handler)
            raise error

    @model_validator(mode="after")
    def tool_run_artifact_must_be_safe(self) -> "SavedToolMediatedRunArtifactRead":
        try:
            from app.services.agent_team.n4_basis import validate_n4_role_evidence_basis_pointers

            for finding_set in self.audited_findings:
                if finding_set.evidence_basis is not None:
                    validate_n4_role_evidence_basis_pointers(
                        finding_set.evidence_basis,
                        tool_results=self.tool_results,
                    )
            validate_p36_measurement_attempt_joins(self.live_run_measurement, self.provider_runs)
            if self.tool_result_count != len(self.tool_results):
                raise ValueError("tool_result_count must match frozen tool results")
            if self.pm_synthesis is not None and not any(
                run.role_name == "portfolio_manager_agent" and run.prompt_version == "p36-pm-synthesis-v1"
                for run in self.provider_runs
            ):
                raise ValueError("frozen P36 PM synthesis requires its matching PM provider run")
            validate_saved_tool_freeze_payload(
                self.model_dump(mode="python"),
                allow_p36_calculation_values=self.artifact_schema_version == _P36_TOOL_RUN_ARTIFACT_SCHEMA_VERSION,
                allow_p36_live_markdown=self.artifact_schema_version == _P36_TOOL_RUN_ARTIFACT_SCHEMA_VERSION,
                allow_p36_pm_synthesis=self.artifact_schema_version == _P36_TOOL_RUN_ARTIFACT_SCHEMA_VERSION,
            )
            from app.services.agent_team.auditing.v3_value_gates import validate_frozen_artifact_gate_set

            validate_frozen_artifact_gate_set(self)
        except (ValidationError, ValueError) as error:
            if is_p36_measurement_carrier_error(error):
                raise
            if _contains_normalized_event_identities(self):
                # DFIG 3.1: carry the REDACTED ORIGINAL cause. Replacing it with the
                # generic identity label reported an identity failure for a cause
                # that was not about identity, and destroyed the evidence needed to
                # find the real one.
                _raise_identity_safe_validation_error(error, title=type(self).__name__)
            raise error
        return self


_P36_PM_GATE_FAILURE_CODE_VALUES: frozenset[str] = frozenset(get_args(P36PmGateFailureCode))
P36_PM_GATE_FAILURE_CODES_HISTORICAL_ONLY: frozenset[str] = frozenset({"note_fact_contract"})


def p36_pm_gate_failure_code(code: str) -> str:
    """The construction boundary for a NEWLY emitted PM gate failure code.

    A Literal annotation is not checked at runtime, and a normal-path assertion
    only covers the path someone thought of. This is the one place a new PM code is
    minted, and it rejects the historical value outright -- so a future caller who
    passes note_fact_contract directly, from a config, or by copying an old branch,
    fails here rather than freezing a code whose meaning moved.

    The historical value stays READABLE: artifacts frozen before the structural
    precondition existed carry it, and rewriting or migrating them would change what
    a saved review said after the fact.
    """

    if code in P36_PM_GATE_FAILURE_CODES_HISTORICAL_ONLY:
        raise ValueError("p36 pm gate failure code is historical-only and may not be newly emitted")
    if code not in _P36_PM_GATE_FAILURE_CODE_VALUES:
        raise ValueError("p36 pm gate failure code is not in the reviewed closed vocabulary")
    return code


# Defined HERE and imported by the resolver that decides these cases, so a new
# cause cannot exist in one module and not the other.
P36DeterministicFiguresEmptyReason = Literal[
    "no_calculation_results",
    "calculation_contract_version_mismatch",
    "all_rows_suppressed_by_identity_conflict",
    "no_renderable_rows",
]


class SavedDeterministicFiguresRead(BaseModel):
    """Frozen Calculated figures carrier (DFIG contract section 4).

    section_markdown and the counts are FROZEN VALUES, not a read-time view over
    current labels or code. A label corrected after a report is saved applies to
    future reports only: a reader returning to a saved review must see what they
    saw, not what today's code would render.
    """

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    contract_version: Literal["p36_deterministic_figures_v1"] = "p36_deterministic_figures_v1"
    section_markdown: str
    figure_row_count: int = Field(ge=0)
    contributing_tool_result_count: int = Field(ge=0)
    # INTERNAL operator field. Zero rows had one observable outcome and four
    # different causes, so an empty section could not be told from a suppressed
    # one without a code audit. The reader's empty statement is unchanged: it
    # still says no figure was available, in one sentence, and gains nothing here.
    # It cannot reach a reader -- AgentTeamReportCalculatedFiguresRead names its
    # two fields explicitly and copies them, so there is no dump to leak through.
    empty_reason: P36DeterministicFiguresEmptyReason | None = None

    @model_validator(mode="after")
    def a_reason_must_not_contradict_a_populated_section(self) -> "SavedDeterministicFiguresRead":
        """One direction only, and the biconditional was the bug.

        Rejecting a reason on a POPULATED section is the guard worth having: an
        operator would read "no calculation results" beside three rendered figures
        and believe it.

        Accepting a zero-row section with NO reason is required, not tolerated.
        Every artifact frozen before this field existed has exactly that shape,
        and a frozen artifact is a historical record -- it cannot be rewritten to
        satisfy a contract added after it was saved. Demanding a reason from those
        rows made the entire Reports library unreadable.
        """

        if self.empty_reason is not None and self.figure_row_count != 0:
            raise ValueError("deterministic figures empty reason must not accompany a populated section")
        return self


class SavedAgentTeamSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    run_status: SavedReviewAgentRunStatus
    provider_mode: str
    report_generated_at: datetime | None = None
    role_summaries: tuple[SavedAgentTeamRoleSummaryRead, ...]
    warning_codes: tuple[str, ...]
    report_status: AgentTeamReportStatus | None = None
    final_synthesis_markdown: str | None = None
    final_synthesis_authored_by: AgentTeamReportSynthesisAuthor | None = None
    evidence_schema_version: str | None = None
    evidence_references: tuple[str, ...] = ()
    tool_run_artifact: SavedToolMediatedRunArtifactRead | None = None
    # Additive and historical-compatible: an artifact frozen before this contract
    # has no carrier and reads as None, with no recompute and no backfill.
    deterministic_figures: SavedDeterministicFiguresRead | None = None

    @model_validator(mode="wrap")
    @classmethod
    def event_identity_validation_errors_must_not_echo(
        cls,
        value: object,
        handler: Any,
    ) -> "SavedAgentTeamSummaryRead":
        try:
            return handler(value)
        except (ValidationError, ValueError) as error:
            # MEASURE-2 section 8: the carrier keeps the identity of its own failure
            # at every owning boundary, not only the innermost one.
            if is_p36_measurement_carrier_error(error):
                raise
            if _contains_normalized_event_identities(value):
                _raise_redacted_event_identity_validation_error(value, handler)
            raise error

    @model_validator(mode="after")
    def deterministic_figures_must_match_frozen_provenance(self) -> "SavedAgentTeamSummaryRead":
        """DFIG contract section 4 invariants. A failure prevents finalization.

        It must NOT be repaired by dropping provenance, recomputing, or rendering a
        partial table from whichever rows pass. A figures section whose provenance
        does not check out is a table of numbers with nothing behind it, and the
        reader cannot tell that from a correct one.
        """

        from app.services.agent_team.tools.envelopes import P36_CALC_TOOL_CONTRACT_VERSION_V2

        figures = self.deterministic_figures
        if figures is None:
            return self
        artifact = self.tool_run_artifact
        if artifact is None:
            raise ValueError("calculated figures require the internal frozen tool-run artifact")
        contributing = tuple(
            result
            for result in artifact.tool_results
            if result.tool_name.startswith("calc_")
            and result.contract_version == P36_CALC_TOOL_CONTRACT_VERSION_V2
        )
        if figures.contributing_tool_result_count > len(contributing):
            raise ValueError("calculated figures claim more contributing results than the artifact holds")
        if figures.contributing_tool_result_count > artifact.tool_result_count:
            raise ValueError("calculated figures contributing count exceeds the frozen tool result count")
        rendered_rows = sum(
            1
            for line in figures.section_markdown.splitlines()
            if line.startswith("| ") and not line.startswith(("| Calculation |", "| --- |"))
        )
        if rendered_rows != figures.figure_row_count:
            raise ValueError("calculated figures row count does not match the frozen table")
        return self

    @model_validator(mode="after")
    def measurement_floor_must_match_frozen_figures(self) -> "SavedAgentTeamSummaryRead":
        """MEASURE-2 section 6. A freeze-time WITNESS, not a second reader total.

        Under the deterministic-figures contract every eligible validated and
        labelled v2 row renders, so for a finalized artifact the floor yield is an
        invariant whose value is 1 -- not a quality distribution. The equality is
        therefore checked, never recomputed: no calculation, label lookup, source
        acquisition or provider call may run here or at readback, because a figure
        recomputed at read time is a different number wearing the frozen one's name.
        """

        artifact = self.tool_run_artifact
        measurement = artifact.live_run_measurement if artifact is not None else None
        if measurement is None:
            return self
        if self.deterministic_figures is None:
            _raise_p36_measurement_error("a measurement carrier requires the frozen calculated figures")
        elif self.deterministic_figures.figure_row_count != measurement.floor_eligible_figure_count:
            _raise_p36_measurement_error("the measurement floor does not match the frozen figure row count")
        return self

    @model_validator(mode="after")
    def agent_summary_must_be_safe(self) -> "SavedAgentTeamSummaryRead":
        try:
            validate_saved_review_artifact_payload(self.model_dump(mode="python"))
            from app.services.agent_team.safety.report_output_safety import validate_agent_team_report_output

            validate_agent_team_report_output(self.model_dump(mode="python"), label="agent-team summary")
        except (ValidationError, ValueError) as error:
            if is_p36_measurement_carrier_error(error):
                raise
            if _contains_normalized_event_identities(self):
                # DFIG 3.1: carry the REDACTED ORIGINAL cause. Replacing it with the
                # generic identity label reported an identity failure for a cause
                # that was not about identity, and destroyed the evidence needed to
                # find the real one.
                _raise_identity_safe_validation_error(error, title=type(self).__name__)
            raise error
        return self


class SavedAgentTeamSummaryApiRead(BaseModel):
    """Lossy report-reader summary without the internal frozen tool artifact."""

    model_config = ConfigDict(from_attributes=True, extra="ignore")

    run_status: SavedReviewAgentRunStatus
    provider_mode: str
    report_generated_at: datetime | None = None
    role_summaries: tuple[SavedAgentTeamRoleSummaryRead, ...]
    warning_codes: tuple[str, ...]
    report_status: AgentTeamReportStatus | None = None
    final_synthesis_markdown: str | None = None
    final_synthesis_authored_by: AgentTeamReportSynthesisAuthor | None = None
    evidence_schema_version: str | None = None
    evidence_references: tuple[str, ...] = ()

    @model_validator(mode="wrap")
    @classmethod
    def event_identity_validation_errors_must_not_echo(
        cls,
        value: object,
        handler: Any,
    ) -> "SavedAgentTeamSummaryApiRead":
        try:
            return handler(value)
        except (ValidationError, ValueError) as error:
            if _contains_normalized_event_identities(value):
                _raise_redacted_event_identity_validation_error(value, handler)
            raise error

    @model_validator(mode="after")
    def api_summary_must_be_safe(self) -> "SavedAgentTeamSummaryApiRead":
        if _contains_normalized_event_identities(self):
            _raise_normalized_event_carrier_error("normalized event identity validation failed")
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        from app.services.agent_team.safety.report_output_safety import validate_agent_team_report_output

        validate_agent_team_report_output(self.model_dump(mode="python"), label="agent-team API summary")
        return self


class SavedReviewArtifactCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_kind: SavedReviewSourceKind
    source_reference: str
    title: str = Field(min_length=1, max_length=200)
    report_type: str = Field(default="saved_review_artifact", min_length=1, max_length=80)
    scope_metadata: ReportScopeMetadataRead | None = None
    deterministic_summary: SavedDeterministicReviewSummaryRead | None = None
    agent_summary: SavedAgentTeamSummaryRead | None = None
    generated_at: datetime | None = None
    review_pipeline_label: str = Field(default="Portfolio Copilot review pipeline", min_length=1, max_length=120)
    limitations: tuple[str, ...] = (
        "Saved review snapshot generated from reviewed data available at the time.",
    )
    caveat_codes: tuple[str, ...] = ()

    @model_validator(mode="wrap")
    @classmethod
    def event_identity_validation_errors_must_not_echo(
        cls,
        value: object,
        handler: Any,
    ) -> "SavedReviewArtifactCreateRequest":
        try:
            return handler(value)
        except (ValidationError, ValueError) as error:
            if is_p36_measurement_carrier_error(error):
                raise
            if _contains_normalized_event_identities(value):
                _raise_redacted_event_identity_validation_error(value, handler)
            raise error

    @model_validator(mode="after")
    def saved_review_create_request_must_be_safe(self) -> "SavedReviewArtifactCreateRequest":
        try:
            validate_saved_review_source_reference(self.source_reference)
            validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        except (ValidationError, ValueError) as error:
            if is_p36_measurement_carrier_error(error):
                raise
            if _contains_normalized_event_identities(self):
                # DFIG 3.1: carry the REDACTED ORIGINAL cause. Replacing it with the
                # generic identity label reported an identity failure for a cause
                # that was not about identity, and destroyed the evidence needed to
                # find the real one.
                _raise_identity_safe_validation_error(error, title=type(self).__name__)
            raise error
        return self


class SavedReviewReportMetadataRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    report_reference: str
    title: str
    report_type: str
    status: str
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def saved_report_metadata_must_be_safe(self) -> "SavedReviewReportMetadataRead":
        validate_saved_review_reference(self.report_reference)
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        return self


class SavedReviewArtifactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    artifact_reference: str
    source_kind: SavedReviewSourceKind | None = None
    source_reference: str | None = None
    # Provenance stamp, written once by the builder that created this artifact and
    # never recomputed. A model field rather than a loose payload key so it
    # survives the rewrites that rebuild the payload from a model dump; a loose
    # key would be silently dropped by those and the origin would evaporate.
    generation_contract: SavedReviewGenerationContract | None = None
    status: SavedReviewArtifactStatus
    report: SavedReviewReportMetadataRead
    scope_metadata: ReportScopeMetadataRead | None = None
    deterministic_summary: SavedDeterministicReviewSummaryRead | None = None
    agent_summary: SavedAgentTeamSummaryRead | None = None
    public_evidence: "SavedPublicEvidencePackageRead | None" = None
    generated_at: datetime
    saved_at: datetime
    review_pipeline_label: str
    limitations: tuple[str, ...]
    caveat_codes: tuple[str, ...]
    specialist_analysis_state: SpecialistAnalysisState | None = None
    specialist_analysis_notice: SpecialistAnalysisNotice | None = None
    deterministic_evidence_label: DeterministicEvidenceLabel | None = None
    # INTERNAL operator field, not a reader projection. The neutral notice
    # vocabulary is closed and stays closed: a reader is told analysis did not
    # complete, and is not told which preflight branch declined, because that
    # sentence would have to name evidence lanes and instrument classification the
    # reader has no way to act on. A local operator reading the frozen artifact
    # does need it -- without it a clean decline is indistinguishable from a
    # provider failure, which is exactly the ambiguity that made the first live
    # run unexplainable. Excluded from the API projection by an affirmative pop at
    # the one place that payload is built.
    specialist_analysis_decline_reason: AgentTeamGenerationNotReadyReasonCode | None = None

    @model_validator(mode="wrap")
    @classmethod
    def carrier_validation_errors_must_not_echo(
        cls,
        value: object,
        handler: Any,
    ) -> "SavedReviewArtifactRead":
        try:
            return handler(value)
        except (ValidationError, ValueError) as error:
            if _contains_specialist_analysis_fields(value):
                _log_discarded_validation_cause(error, label="SavedReviewArtifactRead")
                _raise_specialist_analysis_error("payload is not a valid closed projection")
            _replace_carrier_validation_error(value, error, handler)
            raise AssertionError("unreachable")

    @model_validator(mode="after")
    def saved_review_artifact_must_be_safe(self) -> "SavedReviewArtifactRead":
        if self.specialist_analysis_state is None:
            if self.specialist_analysis_notice is not None or self.deterministic_evidence_label is not None:
                _raise_specialist_analysis_error("incomplete historical projection")
        elif self.specialist_analysis_state in {"available", "pending"}:
            if self.specialist_analysis_notice is not None:
                _raise_specialist_analysis_error("state has an incompatible notice")
            if self.specialist_analysis_state == "available" and self.deterministic_evidence_label is not None:
                _raise_specialist_analysis_error("available analysis cannot carry a deterministic-only label")
        elif self.specialist_analysis_notice not in _SPECIALIST_ANALYSIS_NOTICE_BY_STATE[self.specialist_analysis_state]:
            _raise_specialist_analysis_error("state has an incompatible notice")
        if (
            self.deterministic_summary is not None
            and self.specialist_analysis_state not in {None, "available"}
            and self.deterministic_evidence_label != "Deterministic evidence only"
        ):
            _raise_specialist_analysis_error("deterministic evidence is missing its reader label")
        if self.deterministic_summary is None and self.deterministic_evidence_label is not None:
            _raise_specialist_analysis_error("deterministic-only label has no deterministic evidence")
        try:
            validate_saved_review_reference(self.artifact_reference)
            if self.source_reference is not None:
                validate_saved_review_source_reference(self.source_reference)
            validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        except (ValidationError, ValueError) as error:
            if is_p36_measurement_carrier_error(error):
                raise
            if _contains_normalized_event_identities(self):
                # DFIG 3.1: carry the REDACTED ORIGINAL cause. Replacing it with the
                # generic identity label reported an identity failure for a cause
                # that was not about identity, and destroyed the evidence needed to
                # find the real one.
                _raise_identity_safe_validation_error(error, title=type(self).__name__)
            raise error
        return self


class SavedEvidenceSourceSnapshotRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    source_kind: SavedReviewSourceKind
    source_reference: str | None = None
    artifact_reference: str
    generated_at: datetime
    saved_at: datetime

    @model_validator(mode="after")
    def source_snapshot_must_be_safe(self) -> "SavedEvidenceSourceSnapshotRead":
        if self.source_reference is not None:
            validate_saved_review_source_reference(self.source_reference)
        validate_saved_review_reference(self.artifact_reference)
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        return self


class SavedEvidenceTradeIntentSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    supported_flow: str
    review_flow_label: str
    symbol_or_underlying: str | None = None
    instrument_identity: InstrumentIdentityRead = Field(default_factory=InstrumentIdentityRead)

    @model_validator(mode="after")
    def trade_intent_must_be_safe(self) -> "SavedEvidenceTradeIntentSummaryRead":
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        return self


class SavedEvidenceScopeStateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    review_account_selected: bool
    review_account_display_label: str | None = None
    review_account_included_in_portfolio_scope: bool | None = None
    review_account_is_feasibility_source: bool
    account_level_feasibility_evaluated: bool
    portfolio_scope_mode: str
    portfolio_selection_mode: str | None = None
    scope_caveat_codes: tuple[str, ...]

    @model_validator(mode="after")
    def scope_state_must_be_safe(self) -> "SavedEvidenceScopeStateRead":
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        return self


class SavedEvidenceFreshnessRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    broker_snapshot_freshness_label: str | None = None
    market_quote_freshness_label: str | None = None

    @model_validator(mode="after")
    def freshness_must_be_safe(self) -> "SavedEvidenceFreshnessRead":
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        return self


class SavedCurrentQuoteRead(BaseModel):
    """One normalized quote frozen with a saved review, if available."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    symbol: str
    price: str
    currency: str
    price_basis: SavedCurrentQuotePriceBasis
    observed_at: datetime | None = None
    collected_at: datetime
    source_label: str
    data_mode: SavedCurrentQuoteDataMode
    provider_status: SavedCurrentQuoteProviderStatus
    freshness_status: SavedCurrentQuoteFreshness
    session_state: SavedCurrentQuoteSessionState
    session_complete: bool
    retention_classification: SavedCurrentQuoteRetention
    display_rights_classification: SavedCurrentQuoteDisplayRights

    @model_validator(mode="after")
    def current_quote_must_be_normalized(self) -> "SavedCurrentQuoteRead":
        if not self.symbol or self.symbol != self.symbol.strip() or not self.symbol.isascii():
            raise ValueError("saved current quote symbol must be normalized")
        if len(self.currency) != 3 or self.currency != self.currency.upper() or not self.currency.isalpha():
            raise ValueError("saved current quote currency must be an uppercase ISO-style code")
        try:
            parsed_price = Decimal(self.price)
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("saved current quote price must be numeric") from exc
        if not parsed_price.is_finite() or parsed_price <= 0 or self.price.strip() != self.price:
            raise ValueError("saved current quote price must be positive and normalized")
        if any(char in self.source_label for char in "\r\n") or not self.source_label.strip():
            raise ValueError("saved current quote source label must be safe text")
        if self.session_state == "completed_session" and not self.session_complete:
            raise ValueError("completed-session quote must be complete")
        if self.session_state != "completed_session" and self.session_complete:
            raise ValueError("only completed-session quotes may be marked complete")
        if self.observed_at is None and self.session_state != "unknown":
            raise ValueError("known quote session state requires observation time")
        if self.observed_at is None and self.freshness_status != "unknown":
            raise ValueError("quote without observation time must have unknown freshness")
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        return self


class SavedEvidenceActionabilityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    review_actionability_status: str
    actionability_label: str
    highest_severity: str | None = None
    report_status: str

    @model_validator(mode="after")
    def actionability_must_be_safe(self) -> "SavedEvidenceActionabilityRead":
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        return self


class SavedNormalizedEventCarrierRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    carrier_ref: str
    event_date: date
    event_label: str | None = None
    # Optional keeps historical frozen carriers readable without migration;
    # new normalization constructors always populate this alias.
    calculation_slot_ref: str | None = None

    @model_validator(mode="before")
    @classmethod
    def normalized_event_carrier_input_must_be_safe(cls, value: object) -> object:
        if not isinstance(value, dict):
            _raise_normalized_event_carrier_error("normalized event carrier is invalid")
        allowed_shapes = (
            {"carrier_ref", "event_date", "event_label"},
            {"carrier_ref", "event_date", "event_label", "calculation_slot_ref"},
        )
        if set(value) not in allowed_shapes:
            _raise_normalized_event_carrier_error("normalized event carrier shape is invalid")
        carrier_ref = value.get("carrier_ref")
        if not isinstance(carrier_ref, str) or _NORMALIZED_EVENT_CARRIER_REF_RE.fullmatch(carrier_ref) is None:
            _raise_normalized_event_carrier_error("normalized event carrier reference is invalid")
        calculation_slot_ref = value.get("calculation_slot_ref")
        if calculation_slot_ref is not None and (
            not isinstance(calculation_slot_ref, str)
            or _NORMALIZED_EVENT_CALCULATION_SLOT_REF_RE.fullmatch(calculation_slot_ref) is None
        ):
            _raise_normalized_event_carrier_error("normalized event calculation slot reference is invalid")
        event_date = value.get("event_date")
        if isinstance(event_date, datetime) or not isinstance(event_date, date):
            if not isinstance(event_date, str) or re.fullmatch(r"\d{4}-\d{2}-\d{2}", event_date) is None:
                _raise_normalized_event_carrier_error("normalized event carrier date is invalid")
            try:
                value = {**value, "event_date": date.fromisoformat(event_date)}
            except ValueError:
                _raise_normalized_event_carrier_error("normalized event carrier date is invalid")
        event_label = value.get("event_label")
        if event_label is not None:
            if (
                not isinstance(event_label, str)
                or not event_label.strip()
                or event_label != event_label.strip()
                or "\n" in event_label
                or "\r" in event_label
                or _NORMALIZED_EVENT_LABEL_FORBIDDEN_RE.search(event_label) is not None
                or find_secret_like_values({"event_label": event_label})
            ):
                _raise_normalized_event_carrier_error("normalized event carrier label is unsafe")
        try:
            validate_saved_review_artifact_payload(value)
        except ValueError:
            _raise_normalized_event_carrier_error("normalized event carrier failed saved-evidence safety validation")
        return value

    @model_validator(mode="after")
    def normalized_event_carrier_must_be_safe(self) -> "SavedNormalizedEventCarrierRead":
        try:
            validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        except ValueError:
            _raise_normalized_event_carrier_error("normalized event carrier failed saved-evidence safety validation")
        return self


class SavedTradeImpactNarrativeGroupsRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    proceed_statements: tuple[str, ...] = ()
    not_reviewed_statement: str | None = None
    verify_statement: str | None = None

    @model_validator(mode="after")
    def narrative_groups_must_be_safe(self) -> "SavedTradeImpactNarrativeGroupsRead":
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        return self


class SavedEvidenceSectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    section_key: str
    section_label: str
    availability: SavedEvidenceAvailability
    summary_label: str | None = None
    detail_labels: tuple[str, ...] = ()
    caveat_codes: tuple[str, ...] = ()
    trade_impact_narrative_groups: SavedTradeImpactNarrativeGroupsRead | None = None
    classified_coverage_percent: Decimal | None = None
    normalized_events: tuple[SavedNormalizedEventCarrierRead, ...] = ()

    @model_validator(mode="wrap")
    @classmethod
    def carrier_validation_errors_must_not_echo(
        cls,
        value: object,
        handler: Any,
    ) -> "SavedEvidenceSectionRead":
        try:
            return handler(value)
        except ValidationError as error:
            _replace_carrier_validation_error(value, error, handler)
            raise AssertionError("unreachable")

    @model_validator(mode="after")
    def section_must_be_safe(self) -> "SavedEvidenceSectionRead":
        try:
            if (
                self.trade_impact_narrative_groups is not None
                and self.section_key != "before_after_portfolio_impact"
            ):
                raise ValueError("trade-impact narrative groups are only approved for before/after exposure sections")
            if self.classified_coverage_percent is not None:
                if self.section_key != "before_after_portfolio_impact":
                    raise ValueError("classified coverage is only approved for before/after exposure sections")
                if self.availability not in {"available", "limited"}:
                    raise ValueError("classified coverage requires an available exposure section")
                if not self.classified_coverage_percent.is_finite() or not (
                    Decimal("0") <= self.classified_coverage_percent <= Decimal("100")
                ):
                    raise ValueError("classified coverage must be a finite percentage from 0 through 100")
            if self.normalized_events:
                if self.section_key != "economic_awareness_snapshot":
                    raise ValueError("normalized event carriers are only approved for economic awareness sections")
                if self.availability not in {"available", "limited"}:
                    raise ValueError("normalized event carriers require an available economic awareness section")
            validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        except ValueError:
            if self.normalized_events:
                _raise_normalized_event_carrier_error("normalized event carrier validation failed")
            raise
        return self


def _validate_derived_exposure_sections(sections: tuple[SavedEvidenceSectionRead, ...]) -> None:
    seen: set[str] = set()
    for section in sections:
        if section.section_key not in _DERIVED_EXPOSURE_SECTION_KEYS:
            raise ValueError("derived exposure section key is not approved for saved review artifacts")
        if section.section_key in seen:
            raise ValueError("derived exposure sections must not contain duplicates")
        seen.add(section.section_key)


def _safe_derived_exposure_sections(
    sections: tuple[SavedEvidenceSectionRead, ...],
) -> dict[str, SavedEvidenceSectionRead]:
    try:
        _validate_derived_exposure_sections(sections)
    except ValueError:
        return {}
    safe: dict[str, SavedEvidenceSectionRead] = {}
    for section in sections:
        if _stored_exposure_section_is_safe(section):
            safe[section.section_key] = section
    return safe


def _stored_exposure_section_is_safe(section: SavedEvidenceSectionRead) -> bool:
    payload = section.model_dump(mode="python")
    if find_forbidden_keys(payload, forbidden_keys=FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS):
        return False
    if find_secret_like_values(payload):
        return False
    if _display_text_has_internal_token(section):
        return False
    try:
        validate_saved_review_artifact_payload(payload)
    except ValueError:
        return False
    return True


def _safe_review_account_display_label(value: str | None) -> str | None:
    """Keep only a reviewed nickname that remains safe for saved-report prose."""

    if not value:
        return None
    label = value.strip()
    if not label or _INTERNAL_DISPLAY_TOKEN_RE.search(label):
        return None
    payload = {"review_account_display_label": label}
    if find_forbidden_keys(payload, forbidden_keys=FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS):
        return None
    if find_secret_like_values(payload):
        return None
    try:
        validate_saved_review_artifact_payload(payload)
    except ValueError:
        return None
    return label


def _display_text_has_internal_token(section: SavedEvidenceSectionRead) -> bool:
    group = section.trade_impact_narrative_groups
    if group is not None and not isinstance(group, SavedTradeImpactNarrativeGroupsRead):
        return True
    display_text = " ".join(
        value
        for value in (
            section.section_label,
            section.summary_label or "",
            *section.detail_labels,
            *((group.proceed_statements if group is not None else ())),
            *((group.not_reviewed_statement,) if group is not None and group.not_reviewed_statement else ()),
            *((group.verify_statement,) if group is not None and group.verify_statement else ()),
        )
        if value
    )
    return _INTERNAL_DISPLAY_TOKEN_RE.search(display_text) is not None


def _stub_before_after_portfolio_impact_section() -> SavedEvidenceSectionRead:
    return SavedEvidenceSectionRead(
        section_key="before_after_portfolio_impact",
        section_label="Before/after portfolio impact",
        availability="not_available",
        summary_label="Before/after portfolio-impact details were not included in this saved source.",
    )


def _stub_concentration_risk_drift_section(
    *,
    highest_severity: str,
    caveat_codes: tuple[str, ...],
) -> SavedEvidenceSectionRead:
    return SavedEvidenceSectionRead(
        section_key="concentration_risk_drift",
        section_label="Concentration and risk drift",
        availability="limited",
        summary_label=f"Highest deterministic severity: {highest_severity}.",
        caveat_codes=caveat_codes,
    )


class SavedStatementPeriodRead(BaseModel):
    """Normalized reporting-period semantics retained with one frozen statement fact."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    statement_group: SavedStatementGroup
    measure_kind: SavedStatementMeasureKind
    fiscal_period_end: date
    period_type: SavedStatementPeriodType | None = None
    filing_date: date | None = None
    period_start: date | None = None

    @model_validator(mode="after")
    def statement_period_must_be_semantically_complete(self) -> "SavedStatementPeriodRead":
        if self.statement_group == "balance_sheet":
            if self.measure_kind != "stock" or self.period_type is not None:
                raise ValueError("balance-sheet statement periods must be stock measures without a period type")
        elif self.measure_kind != "flow" or self.period_type is None:
            raise ValueError("income-statement and cash-flow periods must be flow measures with a period type")
        if self.period_start is not None and self.period_start > self.fiscal_period_end:
            raise ValueError("statement period start must not follow its fiscal period end")
        return self


class SavedPublicEvidenceFactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    fact_key: str
    fact_label: str
    value_label: str | None = None
    as_of_label: str | None = None
    source_label: str | None = None
    currency: str | None = None
    price_basis: SavedCurrentQuotePriceBasis | None = None
    session_completion: SavedEodSessionCompletion | None = None
    # Optional so historical frozen reports retain their original semantics unchanged.
    statement_period: SavedStatementPeriodRead | None = None

    @model_validator(mode="after")
    def public_fact_must_be_safe(self) -> "SavedPublicEvidenceFactRead":
        if self.currency is not None and (
            len(self.currency) != 3 or self.currency != self.currency.upper() or not self.currency.isalpha()
        ):
            raise ValueError("public fact currency must be an uppercase ISO-style code")
        if self.statement_period is not None:
            expected_group = next(
                (
                    group
                    for group in ("income_statement", "balance_sheet", "cash_flow")
                    if self.fact_key.startswith(f"{group}_")
                ),
                None,
            )
            if expected_group != self.statement_period.statement_group:
                raise ValueError("statement-period group must match the normalized statement fact key")
        validate_public_evidence_payload(self.model_dump(mode="python"))
        return self


class SavedPublicEvidenceSectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    section_key: SavedPublicEvidenceSectionKey
    section_label: str
    availability: SavedEvidenceAvailability
    freshness_category: SavedPublicEvidenceFreshnessCategory
    freshness_label: str
    source_label: str
    source_key: SavedPublicEvidenceSourceKey | None = None
    rights_status: SavedPublicEvidenceRightsStatus
    as_of: datetime | None = None
    collected_at: datetime | None = None
    summary_label: str | None = None
    facts: tuple[SavedPublicEvidenceFactRead, ...] = ()
    limitations: tuple[str, ...]
    caveat_codes: tuple[str, ...] = ()
    normalized_events: tuple[SavedNormalizedEventCarrierRead, ...] = ()

    @model_validator(mode="wrap")
    @classmethod
    def carrier_validation_errors_must_not_echo(
        cls,
        value: object,
        handler: Any,
    ) -> "SavedPublicEvidenceSectionRead":
        try:
            return handler(value)
        except ValidationError as error:
            _replace_carrier_validation_error(value, error, handler)
            raise AssertionError("unreachable")

    @model_validator(mode="after")
    def public_section_must_be_safe(self) -> "SavedPublicEvidenceSectionRead":
        try:
            validate_public_evidence_payload(self.model_dump(mode="python"))
            if self.availability in {"available", "limited"} and self.rights_status == "not_reviewed":
                raise ValueError("available public evidence requires reviewed or internal-demo source rights")
            if self.normalized_events:
                if self.section_key != "public_events_calendar":
                    raise ValueError("normalized event carriers are only approved for public event sections")
                if self.availability not in {"available", "limited"}:
                    raise ValueError("normalized event carriers require an available public event section")
            _validate_p36_source_snapshot_section(self)
        except ValueError:
            if self.normalized_events:
                _raise_normalized_event_carrier_error("normalized event carrier validation failed")
            raise
        return self


def _validate_p36_source_snapshot_section(section: SavedPublicEvidenceSectionRead) -> None:
    source_contracts = {
        "fmp_reported_statement_facts": (
            "public_fundamentals_snapshot",
            _FMP_FUNDAMENTALS_FACT_KEYS,
            "FMP normalized reported statement facts",
            "Source: Financial Modeling Prep normalized reported statement facts, with labeled fiscal periods and report dates.",
        ),
        "fmp_eod_history": (
            "public_market_context",
            _FMP_EOD_HISTORY_FACT_KEYS,
            "FMP end-of-day data (internal evaluation use)",
            "Source: Financial Modeling Prep normalized end-of-day OHLCV history. Historical end-of-day data only.",
        ),
        "fred_macro_series": (
            "fred_macro_series_snapshot",
            _FRED_MACRO_SERIES_FACT_KEYS,
            "FRED normalized macro series observations",
            "Source: Federal Reserve Economic Data (FRED), normalized series observations and dates.",
        ),
    }
    contract = source_contracts.get(section.source_key)
    if contract is None:
        return
    expected_section_key, allowed_fact_keys, expected_source_label, required_attribution = contract
    if section.section_key != expected_section_key:
        raise ValueError("source snapshot was attached to an unapproved public evidence section")
    if section.source_label != expected_source_label:
        raise ValueError("source snapshot did not use the reviewed source label")
    fact_keys = {fact.fact_key for fact in section.facts}
    if not fact_keys.issubset(allowed_fact_keys):
        raise ValueError("source snapshot contains an unapproved normalized fact")
    if section.availability in {"available", "limited"}:
        if not section.facts:
            raise ValueError("available source snapshot requires normalized facts")
        if any(
            not fact.value_label or not fact.as_of_label or not fact.source_label
            for fact in section.facts
        ):
            raise ValueError("normalized source snapshot facts require value, as-of, and source labels")
        if required_attribution not in section.limitations:
            raise ValueError("available source snapshot requires the reviewed attribution")
    elif section.facts:
        raise ValueError("unavailable source snapshot must not retain normalized facts")


class SavedPublicEvidencePackageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    public_evidence_schema_version: str = "p29b_public_v1"
    public_evidence_mode: SavedPublicEvidenceMode
    symbol_or_underlying: str | None = None
    public_company_profile: SavedPublicEvidenceSectionRead
    public_fundamentals_snapshot: SavedPublicEvidenceSectionRead
    # Optional so pre-P36 frozen packages remain readable without migration.
    fred_macro_series_snapshot: SavedPublicEvidenceSectionRead | None = None
    economic_awareness_snapshot: SavedEvidenceSectionRead | None = None
    public_news_snapshot: SavedPublicEvidenceSectionRead
    public_events_calendar: SavedPublicEvidenceSectionRead
    public_technical_context: SavedPublicEvidenceSectionRead
    public_market_context: SavedPublicEvidenceSectionRead
    limitations: tuple[str, ...]

    @model_validator(mode="wrap")
    @classmethod
    def carrier_validation_errors_must_not_echo(
        cls,
        value: object,
        handler: Any,
    ) -> "SavedPublicEvidencePackageRead":
        try:
            return handler(value)
        except ValidationError as error:
            _replace_carrier_validation_error(value, error, handler)
            raise AssertionError("unreachable")

    @classmethod
    def not_reviewed(cls, symbol_or_underlying: str | None = None) -> "SavedPublicEvidencePackageRead":
        return cls(
            public_evidence_mode="not_reviewed",
            symbol_or_underlying=symbol_or_underlying,
            public_company_profile=_not_reviewed_public_section(
                "public_company_profile",
                "Public company profile",
                "No reviewed public company profile is attached to this saved report.",
            ),
            public_fundamentals_snapshot=_not_reviewed_public_section(
                "public_fundamentals_snapshot",
                "Public fundamentals snapshot",
                "No reviewed public fundamentals snapshot is attached to this saved report.",
            ),
            fred_macro_series_snapshot=_not_reviewed_public_section(
                "fred_macro_series_snapshot",
                "FRED macro series snapshot",
                "No reviewed FRED macro series snapshot is attached to this saved report.",
            ),
            public_news_snapshot=_not_reviewed_public_section(
                "public_news_snapshot",
                "Public news snapshot",
                "No reviewed public news snapshot is attached to this saved report.",
                caveat_codes=(POLICY_SCOPE_NOT_REVIEWED_CAVEAT,),
            ),
            public_events_calendar=_not_reviewed_public_section(
                "public_events_calendar",
                "Public events calendar",
                "No reviewed public event calendar is attached to this saved report.",
            ),
            public_technical_context=_not_reviewed_public_section(
                "public_technical_context",
                "Public technical context",
                "No reviewed public technical context is attached to this saved report.",
            ),
            public_market_context=_not_reviewed_public_section(
                "public_market_context",
                "Public market context",
                "No reviewed public market context is attached to this saved report.",
            ),
            limitations=(
                "Public analyst evidence was not reviewed or attached when this saved evidence package was built.",
            ),
        )

    @model_validator(mode="after")
    def public_package_must_be_safe(self) -> "SavedPublicEvidencePackageRead":
        try:
            carrier_refs = [
                carrier.carrier_ref
                for section in (self.public_events_calendar, self.economic_awareness_snapshot)
                if section is not None
                for carrier in section.normalized_events
            ]
            if len(carrier_refs) != len(set(carrier_refs)):
                raise ValueError("public evidence contains duplicate normalized event carrier references")
            calculation_slot_refs = [
                carrier.calculation_slot_ref
                for section in (self.public_events_calendar, self.economic_awareness_snapshot)
                if section is not None
                for carrier in section.normalized_events
                if carrier.calculation_slot_ref is not None
            ]
            if len(calculation_slot_refs) != len(set(calculation_slot_refs)):
                raise ValueError("public evidence contains duplicate normalized event calculation slot references")
            validate_public_evidence_payload(self.model_dump(mode="python"))
        except ValueError:
            if _contains_normalized_event_carriers(self):
                _raise_normalized_event_carrier_error("normalized event carrier validation failed")
            raise
        return self


class SavedReviewArtifactApiRead(BaseModel):
    """Lossy API projection that excludes internal event and tool identities."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    artifact_reference: str
    source_kind: SavedReviewSourceKind | None = None
    source_reference: str | None = None
    status: SavedReviewArtifactStatus
    report: SavedReviewReportMetadataRead
    scope_metadata: ReportScopeMetadataRead | None = None
    deterministic_summary: SavedDeterministicReviewSummaryRead | None = None
    agent_summary: SavedAgentTeamSummaryApiRead | None = None
    public_evidence: SavedPublicEvidencePackageRead | None = None
    generated_at: datetime
    saved_at: datetime
    review_pipeline_label: str
    limitations: tuple[str, ...]
    caveat_codes: tuple[str, ...]
    specialist_analysis_state: SpecialistAnalysisState | None = None
    specialist_analysis_notice: SpecialistAnalysisNotice | None = None
    deterministic_evidence_label: DeterministicEvidenceLabel | None = None

    @model_validator(mode="wrap")
    @classmethod
    def event_identity_validation_errors_must_not_echo(
        cls,
        value: object,
        handler: Any,
    ) -> "SavedReviewArtifactApiRead":
        try:
            return handler(value)
        except (ValidationError, ValueError) as error:
            if _contains_specialist_analysis_fields(value):
                _log_discarded_validation_cause(error, label="SavedReviewArtifactApiRead")
                _raise_specialist_analysis_error("payload is not a valid closed projection")
            if _contains_normalized_event_identities(value):
                _raise_redacted_event_identity_validation_error(value, handler)
            raise error

    @model_validator(mode="after")
    def api_artifact_must_not_contain_internal_identities(self) -> "SavedReviewArtifactApiRead":
        if self.specialist_analysis_state is None:
            if self.specialist_analysis_notice is not None or self.deterministic_evidence_label is not None:
                _raise_specialist_analysis_error("incomplete historical projection")
        elif self.specialist_analysis_state in {"available", "pending"}:
            if self.specialist_analysis_notice is not None:
                _raise_specialist_analysis_error("state has an incompatible notice")
            if self.specialist_analysis_state == "available" and self.deterministic_evidence_label is not None:
                _raise_specialist_analysis_error("available analysis cannot carry a deterministic-only label")
        elif self.specialist_analysis_notice not in _SPECIALIST_ANALYSIS_NOTICE_BY_STATE[self.specialist_analysis_state]:
            _raise_specialist_analysis_error("state has an incompatible notice")
        if (
            self.deterministic_summary is not None
            and self.specialist_analysis_state not in {None, "available"}
            and self.deterministic_evidence_label != "Deterministic evidence only"
        ):
            _raise_specialist_analysis_error("deterministic evidence is missing its reader label")
        if self.deterministic_summary is None and self.deterministic_evidence_label is not None:
            _raise_specialist_analysis_error("deterministic-only label has no deterministic evidence")
        if _contains_normalized_event_identities(self):
            _raise_normalized_event_carrier_error("normalized event identity validation failed")
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        return self


class PublicEvidenceLaneRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    lane_key: PublicEvidenceLaneKey
    requirement: PublicEvidenceLaneRequirement
    availability: SavedEvidenceAvailability
    caveat_codes: tuple[PublicEvidenceReadinessCaveatCode, ...] = ()

    @model_validator(mode="after")
    def lane_readiness_must_be_safe(self) -> "PublicEvidenceLaneRead":
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        return self


class PublicEvidencePreparationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    resolved_instrument_kind: Literal["operating_company_equity", "etf_or_fund", "unknown"]
    resolution_status: Literal["confirmed", "declared_only", "mismatch_reconciled", "unresolved"]
    readiness: PublicEvidenceReadiness
    evidence_state: PublicEvidenceState
    lanes: tuple[PublicEvidenceLaneRead, ...]

    @model_validator(mode="after")
    def preparation_readiness_must_be_safe(self) -> "PublicEvidencePreparationRead":
        lane_keys = tuple(lane.lane_key for lane in self.lanes)
        if len(lane_keys) != len(set(lane_keys)):
            raise ValueError("public evidence readiness contains duplicate lanes")
        lanes = {lane.lane_key: lane for lane in self.lanes}
        for lane in self.lanes:
            if lane.requirement == "not_applicable":
                if lane.availability != "not_applicable" or lane.caveat_codes:
                    raise ValueError("not-applicable readiness lanes must not carry availability or caveats")
            elif lane.availability == "not_applicable":
                raise ValueError("applicable readiness lanes must not use not-applicable availability")
            if lane.lane_key in {
                "eod_history",
                "company_profile",
                "company_recent_filings",
                "company_fundamentals",
            } and lane.requirement != "not_applicable":
                expected_caveats = {
                    "available": (),
                    "limited": ("evidence_limited",),
                    "not_available": ("evidence_not_available",),
                    "not_reviewed": ("evidence_not_reviewed",),
                }.get(lane.availability)
                if expected_caveats is None or lane.caveat_codes != expected_caveats:
                    raise ValueError("source readiness caveats must match the provider-neutral availability state")

        if self.resolution_status in {"declared_only", "unresolved"}:
            expected_caveat = (
                "instrument_kind_not_confirmed"
                if self.resolution_status == "declared_only"
                else "instrument_kind_unresolved"
            )
            identity_lane = lanes.get("instrument_identity")
            if (
                set(lanes) != {"instrument_identity"}
                or identity_lane is None
                or identity_lane.requirement != "required"
                or identity_lane.availability != "not_available"
                or identity_lane.caveat_codes != (expected_caveat,)
                or self.readiness != "not_ready"
            ):
                raise ValueError("unconfirmed instrument readiness must use the reviewed identity gap")
            if self.resolution_status == "unresolved" and self.resolved_instrument_kind != "unknown":
                raise ValueError("unresolved readiness must use unknown instrument kind")
            if self.resolution_status == "declared_only" and self.resolved_instrument_kind == "unknown":
                raise ValueError("declared readiness requires a submitted instrument kind")
        elif self.resolved_instrument_kind == "operating_company_equity":
            required_keys = {
                "eod_history",
                "company_profile",
                "company_recent_filings",
                "company_fundamentals",
            }
            not_applicable_keys = {"etf_profile", "etf_holdings", "etf_fund_events"}
            if set(lanes) != required_keys | not_applicable_keys:
                raise ValueError("operating-company readiness requires the complete reviewed lane matrix")
            if any(lanes[key].requirement != "required" for key in required_keys):
                raise ValueError("operating-company source lanes must be required")
            if any(lanes[key].requirement != "not_applicable" for key in not_applicable_keys):
                raise ValueError("ETF lanes must be not applicable for an operating company")
            available_count = sum(
                lanes[key].availability in {"available", "limited"} for key in required_keys
            )
            expected_readiness = (
                "ready"
                if available_count == len(required_keys)
                else "partial"
                if available_count
                else "not_ready"
            )
            if self.readiness != expected_readiness:
                raise ValueError("operating-company readiness must be derived from required lane availability")
        elif self.resolved_instrument_kind == "etf_or_fund":
            expected_keys = {
                "eod_history",
                "company_profile",
                "company_recent_filings",
                "company_fundamentals",
                "etf_profile",
                "etf_holdings",
                "etf_fund_events",
            }
            if set(lanes) != expected_keys:
                raise ValueError("ETF readiness requires the complete reviewed lane matrix")
            if lanes["eod_history"].requirement != "required":
                raise ValueError("ETF end-of-day evidence must remain required")
            if any(
                lanes[key].requirement != "not_applicable"
                for key in {"company_profile", "company_recent_filings", "company_fundamentals"}
            ):
                raise ValueError("operating-company lanes must be not applicable for an ETF")
            if any(lanes[key].requirement != "required" for key in {"etf_profile", "etf_holdings"}):
                raise ValueError("ETF profile and holdings evidence must remain required")
            if lanes["etf_fund_events"].requirement != "optional":
                raise ValueError("ETF fund-event evidence must remain optional")
            for key in {"etf_profile", "etf_holdings", "etf_fund_events"}:
                if (
                    lanes[key].availability != "not_reviewed"
                    or lanes[key].caveat_codes != ("etf_evidence_contract_not_available",)
                ):
                    raise ValueError("ETF-specific evidence remains unavailable until its contract is implemented")
            if self.readiness != "not_ready":
                raise ValueError("ETF readiness remains not ready until its evidence contract is implemented")
        else:
            raise ValueError("confirmed readiness requires a reviewed instrument kind")
        validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        return self


class AgentTeamGenerationNotReadyDetailRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    code: Literal["agent_team_generation_not_ready"] = "agent_team_generation_not_ready"
    readiness: AgentTeamGenerationRefusalReadiness
    reason_codes: tuple[AgentTeamGenerationNotReadyReasonCode, ...]
    # Optional and bound to one reason code. A refusal normally needs no sentence:
    # the codes are the contract and the reader surface renders them. This carries
    # a sentence only where the code alone would be read as a judgement about the
    # instrument rather than a statement about the evidence behind it.
    limitation_notice: AgentTeamGenerationLimitationNotice | None = None

    @model_validator(mode="after")
    def refusal_must_use_closed_consistent_reasons(self) -> "AgentTeamGenerationNotReadyDetailRead":
        if not self.reason_codes or len(self.reason_codes) != len(set(self.reason_codes)):
            raise ValueError("generation readiness refusal requires unique closed reason codes")
        if self.readiness == "partial" and self.reason_codes != ("required_evidence_unavailable",):
            raise ValueError("partial readiness may only report unavailable required evidence")
        if self.limitation_notice is not None and "etf_evidence_contract_not_available" not in self.reason_codes:
            raise ValueError("the fund evidence notice may only accompany the fund evidence reason code")
        return self


class AgentTeamGenerationNotReadyResponseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    detail: AgentTeamGenerationNotReadyDetailRead


class SavedPublicRoleInstrumentContextRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    symbol_or_underlying: str | None = None
    review_flow_label: str

    @model_validator(mode="after")
    def instrument_context_must_be_safe(self) -> "SavedPublicRoleInstrumentContextRead":
        validate_public_evidence_payload(self.model_dump(mode="python"))
        return self


class SavedPublicRoleEvidenceProjectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    role_name: AgentTeamPublicRoleName
    instrument_context: SavedPublicRoleInstrumentContextRead
    allowed_section_keys: tuple[SavedPublicEvidenceSectionKey, ...]
    sections: tuple[SavedPublicEvidenceSectionRead, ...]
    citable_section_keys: tuple[SavedPublicEvidenceSectionKey, ...]
    degrade_reason: str | None = None

    @model_validator(mode="after")
    def public_role_projection_must_be_safe(self) -> "SavedPublicRoleEvidenceProjectionRead":
        validate_public_evidence_payload(self.model_dump(mode="python"))
        allowed = set(self.allowed_section_keys)
        section_keys = {section.section_key for section in self.sections}
        citable = set(self.citable_section_keys)
        if not section_keys.issubset(allowed) or not citable.issubset(allowed):
            raise ValueError("public role projection contains evidence outside the role boundary")
        availability_by_key = {section.section_key: section.availability for section in self.sections}
        if any(availability_by_key.get(section_key) not in {"available", "limited"} for section_key in citable):
            raise ValueError("public role projection cites unavailable public evidence")
        return self


def _not_reviewed_public_section(
    section_key: SavedPublicEvidenceSectionKey,
    section_label: str,
    summary_label: str,
    *,
    caveat_codes: tuple[str, ...] = (),
) -> SavedPublicEvidenceSectionRead:
    return SavedPublicEvidenceSectionRead(
        section_key=section_key,
        section_label=section_label,
        availability="not_reviewed",
        freshness_category="not_reviewed",
        freshness_label="Not reviewed for this saved report",
        source_label="No reviewed public source attached",
        rights_status="not_reviewed",
        summary_label=summary_label,
        limitations=("Public source rights and retention were not reviewed for this section.",),
        caveat_codes=caveat_codes,
    )


class SavedEvidencePackageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    evidence_schema_version: str = "p29a_t1_v1"
    source_snapshot: SavedEvidenceSourceSnapshotRead
    trade_intent_summary: SavedEvidenceTradeIntentSummaryRead
    scope_state: SavedEvidenceScopeStateRead
    account_readiness: SavedEvidenceSectionRead
    freshness: SavedEvidenceFreshnessRead
    actionability: SavedEvidenceActionabilityRead
    portfolio_impact_summary: SavedEvidenceSectionRead
    before_after_portfolio_impact: SavedEvidenceSectionRead
    concentration_risk_drift: SavedEvidenceSectionRead
    cash_collateral_caveats: SavedEvidenceSectionRead
    options_exposure_summary: SavedEvidenceSectionRead
    market_quote_freshness: SavedEvidenceSectionRead
    current_quote: SavedCurrentQuoteRead | None = None
    economic_awareness_snapshot: SavedEvidenceSectionRead
    market_mood_snapshot: SavedEvidenceSectionRead
    public_evidence: SavedPublicEvidencePackageRead | None = None
    caveat_codes: tuple[str, ...]
    limitations: tuple[str, ...]
    requires_runtime_tools: Literal[False] = False

    @model_validator(mode="wrap")
    @classmethod
    def carrier_validation_errors_must_not_echo(
        cls,
        value: object,
        handler: Any,
    ) -> "SavedEvidencePackageRead":
        try:
            return handler(value)
        except ValidationError as error:
            _replace_carrier_validation_error(value, error, handler)
            raise AssertionError("unreachable")

    @classmethod
    def from_saved_review_artifact(cls, artifact: SavedReviewArtifactRead) -> "SavedEvidencePackageRead":
        if artifact.scope_metadata is None or artifact.deterministic_summary is None:
            raise ValueError("saved evidence package requires saved scope metadata and deterministic summary")

        scope = artifact.scope_metadata
        review_account = scope.review_account
        portfolio_scope = scope.portfolio_context_scope
        deterministic = artifact.deterministic_summary
        caveat_codes = tuple(dict.fromkeys((*deterministic.caveat_codes, *artifact.caveat_codes)))
        limitations = tuple(artifact.limitations)
        account_level_label = (
            "Account-level feasibility evaluated from saved review scope."
            if scope.account_level_feasibility_evaluated
            else "Account-level feasibility was not evaluated in the saved review scope."
        )
        highest_severity = deterministic.highest_severity or "not provided"
        frozen_exposure_sections = _safe_derived_exposure_sections(deterministic.derived_exposure_sections)
        before_after_section = frozen_exposure_sections.get("before_after_portfolio_impact")
        concentration_section = frozen_exposure_sections.get("concentration_risk_drift")
        frozen_economic_section = (
            artifact.public_evidence.economic_awareness_snapshot
            if artifact.public_evidence is not None
            else None
        )
        economic_section = (
            frozen_economic_section
            if frozen_economic_section is not None
            and frozen_economic_section.availability in {"available", "limited"}
            else SavedEvidenceSectionRead(
                section_key="economic_awareness_snapshot",
                section_label="Economic awareness snapshot",
                availability="not_reviewed",
                summary_label="Economic awareness was not included in this saved source.",
                caveat_codes=(POLICY_SCOPE_NOT_REVIEWED_CAVEAT,),
            )
        )

        return cls(
            source_snapshot=SavedEvidenceSourceSnapshotRead(
                source_kind=artifact.source_kind or "trade_review_workspace",
                source_reference=artifact.source_reference,
                artifact_reference=artifact.artifact_reference,
                generated_at=artifact.generated_at,
                saved_at=artifact.saved_at,
            ),
            trade_intent_summary=SavedEvidenceTradeIntentSummaryRead(
                supported_flow=deterministic.supported_flow,
                review_flow_label=deterministic.review_flow_label,
                symbol_or_underlying=deterministic.symbol_or_underlying,
                instrument_identity=deterministic.instrument_identity,
            ),
            scope_state=SavedEvidenceScopeStateRead(
                review_account_selected=review_account is not None,
                review_account_display_label=_safe_review_account_display_label(
                    review_account.display_label if review_account is not None else None
                ),
                review_account_included_in_portfolio_scope=(
                    review_account.is_included_in_portfolio_scope if review_account is not None else None
                ),
                review_account_is_feasibility_source=(
                    review_account.is_account_level_feasibility_source if review_account is not None else False
                ),
                account_level_feasibility_evaluated=scope.account_level_feasibility_evaluated,
                portfolio_scope_mode=portfolio_scope.scope_mode,
                portfolio_selection_mode=portfolio_scope.selection_mode,
                scope_caveat_codes=scope.scope_caveat_codes,
            ),
            account_readiness=SavedEvidenceSectionRead(
                section_key="account_readiness",
                section_label="Account readiness",
                availability="available",
                summary_label=account_level_label,
                caveat_codes=scope.scope_caveat_codes,
            ),
            freshness=SavedEvidenceFreshnessRead(
                broker_snapshot_freshness_label=deterministic.broker_snapshot_freshness_label,
                market_quote_freshness_label=deterministic.market_quote_freshness_label,
            ),
            current_quote=deterministic.current_quote,
            actionability=SavedEvidenceActionabilityRead(
                review_actionability_status=deterministic.review_actionability_status,
                actionability_label=deterministic.actionability_label,
                highest_severity=deterministic.highest_severity,
                report_status=deterministic.report_status,
            ),
            portfolio_impact_summary=SavedEvidenceSectionRead(
                section_key="portfolio_impact_summary",
                section_label="Portfolio impact summary",
                availability="limited",
                summary_label="Saved deterministic portfolio-impact summary is available as reviewed labels and caveats.",
                caveat_codes=caveat_codes,
            ),
            before_after_portfolio_impact=before_after_section or _stub_before_after_portfolio_impact_section(),
            concentration_risk_drift=concentration_section or _stub_concentration_risk_drift_section(
                highest_severity=highest_severity,
                caveat_codes=caveat_codes,
            ),
            cash_collateral_caveats=SavedEvidenceSectionRead(
                section_key="liquidity_collateral_caveats",
                section_label="Liquidity and collateral caveats",
                availability="limited",
                summary_label="Liquidity and collateral model caveats are available without raw private amounts.",
                caveat_codes=caveat_codes,
            ),
            options_exposure_summary=SavedEvidenceSectionRead(
                section_key="options_exposure_summary",
                section_label="Options exposure summary",
                availability="limited",
                summary_label="Options feasibility caveats are available as reviewed saved-source labels.",
                caveat_codes=caveat_codes,
            ),
            market_quote_freshness=SavedEvidenceSectionRead(
                section_key="market_quote_freshness",
                section_label="Market quote freshness",
                availability="available" if deterministic.market_quote_freshness_label else "not_available",
                summary_label=deterministic.market_quote_freshness_label,
            ),
            economic_awareness_snapshot=economic_section,
            market_mood_snapshot=SavedEvidenceSectionRead(
                section_key="market_mood_snapshot",
                section_label="Market Mood snapshot",
                availability="not_reviewed",
                summary_label="Market Mood was not included in this saved source.",
                caveat_codes=(POLICY_SCOPE_NOT_REVIEWED_CAVEAT,),
            ),
            public_evidence=(
                artifact.public_evidence
                if artifact.public_evidence is not None
                else SavedPublicEvidencePackageRead.not_reviewed(deterministic.symbol_or_underlying)
            ),
            caveat_codes=caveat_codes,
            limitations=limitations,
        )

    @model_validator(mode="after")
    def evidence_package_must_be_safe(self) -> "SavedEvidencePackageRead":
        try:
            validate_saved_review_artifact_payload(self.model_dump(mode="python"))
        except ValueError:
            if _contains_normalized_event_carriers(self):
                _raise_normalized_event_carrier_error("normalized event carrier validation failed")
            raise
        return self


class AgentTeamReportRoleSectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    role_name: str
    display_name: str
    role_status: AgentTeamReportRoleStatus
    provider_status: str
    section_markdown: str | None = None
    evidence_references: tuple[str, ...] = ()
    warning_codes: tuple[str, ...] = ()
    unavailable_reason: str | None = None

    @model_validator(mode="after")
    def role_section_must_be_safe(self) -> "AgentTeamReportRoleSectionRead":
        from app.services.agent_team.safety.report_output_safety import validate_agent_team_report_output

        validate_agent_team_report_output(
            {"role_sections": (self.model_dump(mode="python"),)},
            label="agent-team report role section",
        )
        return self


class AgentTeamReportSynthesisRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    synthesis_markdown: str | None = None
    authored_by: AgentTeamReportSynthesisAuthor
    evidence_references: tuple[str, ...] = ()
    warning_codes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def synthesis_must_be_safe(self) -> "AgentTeamReportSynthesisRead":
        from app.services.agent_team.safety.report_output_safety import validate_agent_team_report_output

        validate_agent_team_report_output(
            self.model_dump(mode="python"),
            label="agent-team report synthesis",
            # A deterministic fallback is backend-authored and frozen before this
            # read projection; preserve its reviewed metric text without relaxing
            # any advice, privacy, source, or reference checks.
            allow_p36_live_markdown=self.authored_by == "deterministic_template",
        )
        return self


class AgentTeamReportCalculatedFiguresRead(BaseModel):
    """Lossy reader projection of the frozen figures carrier (DFIG section 6).

    Exactly two fields. contract_version, tool results, tool counts, fact keys,
    slots, invocation arguments, audit fields and provider internals are all
    deliberately absent: the reader needs the section and how many rows it has,
    and every additional field would be a channel the reader never asked for.
    """

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    section_markdown: str
    figure_row_count: int = Field(ge=0)


class AgentTeamReportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    report_schema_version: str = "p29a_t2_v1"
    report_status: AgentTeamReportStatus
    run_completeness: AgentTeamReportRunCompleteness
    source_snapshot: SavedEvidenceSourceSnapshotRead
    evidence_schema_version: str
    report_headline: str | None = None
    role_sections: tuple[AgentTeamReportRoleSectionRead, ...] = ()
    final_synthesis: AgentTeamReportSynthesisRead | None = None
    evidence_references: tuple[str, ...] = ()
    limitations: tuple[str, ...]
    caveat_codes: tuple[str, ...]
    provider_mode: str
    warning_codes: tuple[str, ...] = ()
    safety_flags: tuple[str, ...] = ()
    # Nullable and lossy. A historical report with no frozen carrier projects None
    # rather than recomputing anything -- the section a reader sees is the one that
    # was saved, or nothing.
    calculated_figures: AgentTeamReportCalculatedFiguresRead | None = None
    generated_at: datetime
    report_generated_at: datetime | None = None
    report_built_at: datetime

    @classmethod
    def from_saved_review_artifact(
        cls,
        artifact: SavedReviewArtifactRead,
        *,
        include_final_synthesis: bool = True,
    ) -> "AgentTeamReportRead":
        evidence = SavedEvidencePackageRead.from_saved_review_artifact(artifact)
        # This is a projection of frozen evidence, not a new generation run.
        # Reuse the artifact timestamp so list/detail readback is byte-stable.
        built_at = artifact.saved_at
        if artifact.agent_summary is None:
            return cls(
                report_status="source_snapshot",
                run_completeness="none",
                source_snapshot=evidence.source_snapshot,
                evidence_schema_version=evidence.evidence_schema_version,
                role_sections=(),
                final_synthesis=None,
                evidence_references=(),
                limitations=evidence.limitations,
                caveat_codes=evidence.caveat_codes,
                provider_mode="not_run",
                warning_codes=("agent_team_not_generated",),
                safety_flags=("analysis_only", "deterministic_metrics_owned_by_backend"),
                generated_at=artifact.generated_at,
                report_generated_at=None,
                report_built_at=built_at,
            )

        summary = artifact.agent_summary
        role_sections = tuple(
            AgentTeamReportRoleSectionRead(
                role_name=role.role_name,
                display_name=role.display_name,
                role_status=role.role_status,
                provider_status=role.provider_status,
                section_markdown=_render_frozen_role_section(role),
                evidence_references=role.evidence_references,
                warning_codes=role.warning_codes,
                unavailable_reason=role.unavailable_reason,
            )
            for role in summary.role_summaries
        )
        final_synthesis = (
            AgentTeamReportSynthesisRead(
                synthesis_markdown=_projected_final_synthesis_markdown(summary),
                authored_by=summary.final_synthesis_authored_by,
                evidence_references=summary.evidence_references,
                warning_codes=summary.warning_codes,
            )
            if include_final_synthesis and summary.final_synthesis_authored_by is not None
            else None
        )
        report_status = summary.report_status or _agent_team_report_status_from_summary(summary)
        log_pipeline_stage(
            stage="reader_model",
            roles_in=len(summary.role_summaries),
            roles_out=len(role_sections),
            role_names=tuple(section.role_name for section in role_sections),
            status_counts=tuple(Counter(section.role_status for section in role_sections).items()),
        )
        return cls(
            report_status=report_status,
            run_completeness=_agent_team_run_completeness(role_sections),
            source_snapshot=evidence.source_snapshot,
            evidence_schema_version=summary.evidence_schema_version or evidence.evidence_schema_version,
            report_headline=_agent_team_report_headline(report_status),
            role_sections=role_sections,
            final_synthesis=final_synthesis,
            evidence_references=summary.evidence_references,
            limitations=evidence.limitations,
            caveat_codes=evidence.caveat_codes,
            provider_mode=summary.provider_mode,
            warning_codes=summary.warning_codes,
            safety_flags=("analysis_only", "deterministic_metrics_owned_by_backend"),
            # Copied from the frozen carrier. Nothing is recomputed, no label is
            # looked up, no row is reconstructed: if the carrier is absent the
            # reader gets None rather than a section rebuilt from current code.
            calculated_figures=(
                AgentTeamReportCalculatedFiguresRead(
                    section_markdown=summary.deterministic_figures.section_markdown,
                    figure_row_count=summary.deterministic_figures.figure_row_count,
                )
                if summary.deterministic_figures is not None
                else None
            ),
            generated_at=artifact.generated_at,
            report_generated_at=summary.report_generated_at,
            report_built_at=built_at,
        )

    @model_validator(mode="after")
    def agent_team_report_must_be_safe(self) -> "AgentTeamReportRead":
        from app.services.agent_team.safety.report_output_safety import validate_agent_team_report_output

        validate_agent_team_report_output(
            self.model_dump(mode="python"),
            label="agent-team report",
            # The report is a read-only projection of a frozen artifact.  A
            # deterministic fallback may contain backend-owned metric text,
            # while all other report-output safeguards remain active.
            allow_p36_live_markdown=(
                self.final_synthesis is not None and self.final_synthesis.authored_by == "deterministic_template"
            ),
        )
        return self


def _agent_team_report_status_from_summary(summary: SavedAgentTeamSummaryRead) -> AgentTeamReportStatus:
    if summary.run_status == "failed":
        return "agent_unavailable"
    if summary.final_synthesis_markdown:
        return "full_agent_report"
    return "deterministic_draft"


def _agent_team_run_completeness(
    role_sections: tuple[AgentTeamReportRoleSectionRead, ...],
) -> AgentTeamReportRunCompleteness:
    if not role_sections:
        return "none"
    completed = sum(1 for section in role_sections if section.role_status == "completed")
    if completed == len(role_sections):
        return "full"
    if completed > 0:
        return "partial"
    return "none"


def _render_frozen_role_section(role: SavedAgentTeamRoleSummaryRead) -> str:
    """Project one frozen role into the reader-facing report surface."""

    from app.services.reports.display_labels import replace_internal_display_tokens

    if role.analysis_status == "accepted":
        markdown = role.live_report_markdown
    elif (
        role.analysis_status is None
        and role.role_status == "completed"
        and role.provider_status == "ok"
        and not any(_is_live_analysis_safeguard_code(code) for code in role.warning_codes)
    ):
        # Historical completed roles predate analysis_status. Preserve their
        # role-local deterministic content without reintroducing diagnostics.
        markdown = role.live_report_markdown or role.summary_markdown
    else:
        markdown = None
    analysis = _render_reader_facing_live_analysis(replace_internal_display_tokens(markdown))
    if not analysis:
        return ""
    return "## Analysis\n\n" + analysis


def _render_reader_facing_live_analysis(markdown: str | None) -> str:
    """Remove validator-only table framing while retaining real attribution."""

    if not markdown:
        return ""

    prose_lines: list[str] = []
    evidence_lines: list[str] = []
    has_validator_table = "| Context item | Value or finding | Source and as-of | Status/caveat |" in markdown
    for raw_line in markdown.splitlines():
        stripped = raw_line.strip()
        if not has_validator_table or not stripped.startswith("|"):
            prose_lines.append(_reader_facing_prose_line(raw_line))
            continue
        cells = tuple(cell.strip() for cell in stripped.split("|")[1:-1])
        if cells == ("Context item", "Value or finding", "Source and as-of", "Status/caveat"):
            continue
        rendered = _reader_facing_evidence_line(cells)
        if rendered is not None:
            evidence_lines.append(rendered)

    prose = "\n".join(prose_lines).strip()
    evidence = "\n".join(evidence_lines)
    if prose and evidence:
        return f"{prose}\n\n##### Evidence\n\n{evidence}"
    return prose or evidence


def _reader_facing_prose_line(line: str) -> str:
    line = line.replace("Computed from the saved evidence, ", "")
    line = re.sub(r"\bfrozen\s+", "", line, flags=re.IGNORECASE)
    line = re.sub(r"\bsaved evidence\b", "evidence", line, flags=re.IGNORECASE)
    return re.sub(r"\breviewed record\b", "record", line, flags=re.IGNORECASE)


def _reader_facing_evidence_line(cells: tuple[str, ...]) -> str | None:
    if len(cells) != 4:
        return None
    label, value, attribution, _status = cells
    unavailable_tokens = (
        "no reviewed evidence was available",
        "no reviewed calculation value was available",
        "as-of unavailable",
    )
    if not label or not value or not attribution or any(
        token in value.lower() or token in attribution.lower() for token in unavailable_tokens
    ):
        return None
    attribution = attribution.removeprefix("Computed from the saved evidence;").strip()
    if not attribution or "frozen saved evidence" in attribution.lower():
        return None
    return f"- {label}: {value} ({attribution})"


def _is_live_analysis_safeguard_code(code: str) -> bool:
    return code.endswith("_blocked") or (code.startswith("live_") and code.endswith("_dropped")) or code == "live_provider_safety_fallback"


def _projected_final_synthesis_markdown(summary: SavedAgentTeamSummaryRead) -> str | None:
    """Project the saved synthesis exactly, with display-token replacement only."""

    synthesis = summary.final_synthesis_markdown
    if not synthesis:
        return None
    from app.services.reports.display_labels import replace_internal_display_tokens

    return replace_internal_display_tokens(synthesis)


def _agent_team_report_headline(status: AgentTeamReportStatus) -> str | None:
    if status == "full_agent_report":
        return "Agent Team analysis generated from the saved evidence package."
    if status == "deterministic_draft":
        return "Deterministic evidence is available; Agent Team narrative is not generated."
    if status == "agent_unavailable":
        return "Agent Team narrative is unavailable; deterministic evidence remains available."
    if status == "validation_failed":
        return "Agent Team narrative was withheld by safety validation."
    return None
