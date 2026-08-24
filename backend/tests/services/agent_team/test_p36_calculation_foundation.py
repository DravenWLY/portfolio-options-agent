from datetime import UTC, date, datetime, timedelta
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.config import ConfigurationError
from app.schemas.reports import (
    POLICY_SCOPE_NOT_REVIEWED_CAVEAT,
    ReportThreadDetailRead,
    ReportThreadRead,
    SavedAgentTeamSummaryApiRead,
    SavedAgentTeamSummaryRead,
    SavedAgentTeamRoleSummaryRead,
    SavedEvidenceSectionRead,
    SavedNormalizedEventCarrierRead,
    SavedReviewArtifactCreateRequest,
    SavedReviewArtifactApiRead,
    SavedReviewArtifactRead,
    SavedToolMediatedToolResultRead,
    SavedToolMediatedRunArtifactRead,
    _render_frozen_role_section,
)
from app.schemas.reports import SavedPublicEvidenceFactRead, SavedPublicEvidenceSectionRead, SavedStatementPeriodRead
from app.services.agent_team.auditing import v3_value_gates
from app.services.agent_team.auditing.v3_value_gates import (
    ADVICE_BOUNDARY_FLAG,
    GROUNDING_FLAG,
    IDENTIFIER_AMBIGUOUS_FLAG,
    IDENTIFIER_PRIVACY_FLAG,
    NUMERIC_PROVENANCE_FLAG,
    P36_PM_PROMPT_VERSION,
    P36_ROLE_PROMPT_VERSION,
    STRUCTURE_CONTRACT_FLAG,
    P36_RISK_TABLE_HEADER,
    V2_ARTIFACT_SCHEMA_VERSION,
    WHAT_WAS_VERIFIED_FLAG,
    _advice_boundary_flag,
    _pm_advice_boundary_flag,
    frozen_artifact_gate_version,
    validate_p36_public_analysis_section,
    validate_p36_pm_synthesis,
    validate_v3_value_bearing_markdown,
    validate_p36_risk_analysis_section,
)
from app.services.agent_team.auditing.live_report_gates import prompt_fact_labels_for_tool_result
from app.services.agent_team.auditing.analyst_note import (
    ANALYST_NOTE_NO_FACTS_FLAG,
    ANALYST_NOTE_STRUCTURE_FLAG,
    AnalystAtom,
    AnalystNote,
    build_analyst_note_diagnostic,
    parse_analyst_note,
    replay_analyst_note_attempt,
    validate_analyst_note,
    validate_analyst_note_diagnostic,
    validate_analyst_atom,
    validate_n4_atoms,
)
from app.services.agent_team.auditing.p36_constants import P36_F6_VOCABULARY_ONLY_TOKENS
from app.services.agent_team.orchestration.deterministic_standalone import (
    build_deterministic_standalone_summary_check,
    freeze_deterministic_standalone_summary_check,
)
from app.services.agent_team.orchestration.fundamentals_period_composition import (
    compose_fundamentals_period_floor,
)
from app.services.agent_team.llm_clients.contracts import AGENT_TEAM_ROLES, LLMProviderResponse
from app.services.agent_team.llm_clients.contracts import registered_static_system_prompts
from app.services.agent_team.orchestration import tool_mediated_runner as runner
from app.services.agent_team.orchestration.models import RoleFinding, RoleFindingSet
from app.services.agent_team.orchestration.p36_public_prompts import (
    P36_K3_PUBLIC_ROLE_BLOCKS,
    P36_PUBLIC_SYSTEM_PROMPTS,
    render_p36_public_system_prompt,
)
from app.services.agent_team.orchestration.p36_pm_prompt import P36_PM_SYSTEM_PROMPT
from app.services.agent_team.orchestration.p36_risk_prompt import (
    P36_ANALYST_GATE_DISCIPLINE,
    P36_K3_ANALYST_CORE,
    P36_K3_NOTE_SHAPE,
    P36_K3_RISK_ROLE_BLOCK,
    P36_RISK_SYSTEM_PROMPT,
    render_p36_risk_system_prompt,
)
from app.services.agent_team.orchestration.tool_mediated_runner import (
    build_tool_mediated_agent_team_summary,
    run_tool_mediated_agent_team,
)
from app.services.agent_team.safety.report_output_safety import validate_agent_team_report_output
from app.services.agent_team.safety.report_output_safety import INVENTED_LEVEL_PATTERNS
from app.services.agent_team.tools import (
    P36_CALC_TOOL_CONTRACT_VERSION,
    P36_CALC_TOOL_CONTRACT_VERSION_V1,
    P36_CALC_TOOL_CONTRACT_VERSION_V2,
    ToolRequest,
    ToolResult,
    default_tool_registry,
    execute_tool_request,
)
from app.services.agent_team.tools import calculations as calculation_tools
from app.services.privacy import FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS, find_forbidden_keys
from app.services.reports.agent_team_report import P36_LIVE_LANES_ENV, resolve_p36_live_lane_flags
from app.services.reports.display_labels import find_internal_display_tokens
from app.services.reports.display_labels import display_label_for_code, display_label_for_section
from app.services.reports.display_labels import UNKNOWN_DISPLAY_LABEL
from app.services.reports.source_snapshots import (
    FMP_EOD_HISTORY_ATTRIBUTION,
    FMP_EOD_HISTORY_CAVEAT,
    FMP_FUNDAMENTALS_ATTRIBUTION,
    FMP_FUNDAMENTALS_SOURCE_KEY,
    FMP_FUNDAMENTALS_SOURCE_LABEL,
    FRED_MACRO_SERIES_ATTRIBUTION,
    FRED_MACRO_SERIES_SOURCE_KEY,
    FRED_MACRO_SERIES_SOURCE_LABEL,
    FmpEodHistorySnapshotProvider,
)
from app.services.market_data.eod_history import (
    FMP_EOD_SOURCE_KEY,
    FMP_EOD_SOURCE_LABEL,
    MarketContextPolicy,
    market_context_execution_context_for_client,
)
from tests.services.agent_team.test_tools import _evidence_package


pytestmark = [pytest.mark.unit]


def _calculation_evidence(*, supported_flow: str = "stock_buy"):
    evidence = _evidence_package()
    before_after = SavedEvidenceSectionRead(
        section_key="before_after_portfolio_impact",
        section_label="Before/after portfolio impact",
        availability="available",
        summary_label="Synthetic frozen before-and-after exposure evidence.",
        detail_labels=(
            "Single-name/asset view: Row | Before $ | Before % | Trade Delta $ | After $ | After %.",
            "Cash | $100.00 | 50.0% | -$20.00 | $80.00 | 40.0%.",
            "XYZ | $100.00 | 50.0% | +$20.00 | $120.00 | 60.0%.",
            "Industry view: Row | Before $ | Before % | Trade Delta $ | After $ | After %.",
            "Semiconductors | $100.00 | 50.0% | +$20.00 | $120.00 | 60.0%.",
            "Sector view: Row | Before $ | Before % | Trade Delta $ | After $ | After %.",
            "Technology | $100.00 | 50.0% | +$20.00 | $120.00 | 60.0%.",
        ),
    )

    concentration = SavedEvidenceSectionRead(
        section_key="concentration_risk_drift",
        section_label="Concentration and risk drift",
        availability="available",
        summary_label="Synthetic frozen concentration evidence.",
    )
    intent = evidence.trade_intent_summary.model_copy(update={"supported_flow": supported_flow})
    return evidence.model_copy(
        update={
            "trade_intent_summary": intent,
            "before_after_portfolio_impact": before_after,
            "concentration_risk_drift": concentration,
        }
    )


def test_p36_live_lane_resolver_defaults_off_and_rejects_unknown_configuration() -> None:
    assert resolve_p36_live_lane_flags({}) == (False, False, False)
    assert resolve_p36_live_lane_flags({P36_LIVE_LANES_ENV: "   "}) == (False, False, False)
    assert resolve_p36_live_lane_flags({P36_LIVE_LANES_ENV: "risk, public,pm"}) == (True, True, True)

    with pytest.raises(ConfigurationError, match="unsupported lane names"):
        resolve_p36_live_lane_flags({P36_LIVE_LANES_ENV: "risk,unknown"})


def _fmp_fundamentals_section(*, include_prior: bool = False) -> SavedPublicEvidenceSectionRead:
    as_of = "Fiscal period: FY 2026; report date: 2026-06-01; currency: USD"
    prior_as_of = "Fiscal period: FY 2025; report date: 2025-06-01; currency: USD"
    source_label = FMP_FUNDAMENTALS_SOURCE_LABEL
    current_period = SavedStatementPeriodRead(
        statement_group="income_statement",
        measure_kind="flow",
        fiscal_period_end=date(2026, 3, 31),
        period_type="annual",
    )
    prior_period = SavedStatementPeriodRead(
        statement_group="income_statement",
        measure_kind="flow",
        fiscal_period_end=date(2025, 3, 31),
        period_type="annual",
    )
    cash_flow_period = SavedStatementPeriodRead(
        statement_group="cash_flow",
        measure_kind="flow",
        fiscal_period_end=date(2026, 3, 31),
        period_type="annual",
    )
    balance_period = SavedStatementPeriodRead(
        statement_group="balance_sheet",
        measure_kind="stock",
        fiscal_period_end=date(2026, 3, 31),
    )
    return SavedPublicEvidenceSectionRead(
        section_key="public_fundamentals_snapshot",
        section_label="Public fundamentals snapshot",
        availability="available",
        freshness_category="fresh",
        freshness_label="Synthetic normalized statement facts",
        source_key=FMP_FUNDAMENTALS_SOURCE_KEY,
        source_label=source_label,
        rights_status="reviewed",
        as_of=datetime(2026, 6, 1, tzinfo=UTC),
        collected_at=datetime(2026, 6, 1, tzinfo=UTC),
        facts=(
            SavedPublicEvidenceFactRead(
                fact_key="income_statement_revenue",
                fact_label="Income statement: Revenue",
                value_label="200 USD",
                as_of_label=as_of,
                source_label=source_label,
                statement_period=current_period,
            ),
            *(
                (
                    SavedPublicEvidenceFactRead(
                        fact_key="income_statement_revenue",
                        fact_label="Income statement: Revenue",
                        value_label="160 USD",
                        as_of_label=prior_as_of,
                        source_label=source_label,
                        statement_period=prior_period,
                    ),
                )
                if include_prior
                else ()
            ),
            SavedPublicEvidenceFactRead(
                fact_key="income_statement_gross_profit",
                fact_label="Income statement: Gross profit",
                value_label="100 USD",
                as_of_label=as_of,
                source_label=source_label,
                statement_period=current_period,
            ),
            SavedPublicEvidenceFactRead(
                fact_key="income_statement_operating_income",
                fact_label="Income statement: Operating income",
                value_label="40 USD",
                as_of_label=as_of,
                source_label=source_label,
                statement_period=current_period,
            ),
            SavedPublicEvidenceFactRead(
                fact_key="income_statement_net_income",
                fact_label="Income statement: Net income",
                value_label="20 USD",
                as_of_label=as_of,
                source_label=source_label,
                statement_period=current_period,
            ),
            SavedPublicEvidenceFactRead(
                fact_key="cash_flow_free_cash_flow",
                fact_label="Cash flow: Free cash flow",
                value_label="30 USD",
                as_of_label=as_of,
                source_label=source_label,
                statement_period=cash_flow_period,
            ),
            SavedPublicEvidenceFactRead(
                fact_key="balance_sheet_current_assets",
                fact_label="Balance sheet: Current assets",
                value_label="80 USD",
                as_of_label=as_of,
                source_label=source_label,
                statement_period=balance_period,
            ),
            SavedPublicEvidenceFactRead(
                fact_key="balance_sheet_current_liabilities",
                fact_label="Balance sheet: Current liabilities",
                value_label="40 USD",
                as_of_label=as_of,
                source_label=source_label,
                statement_period=balance_period,
            ),
        ),
        limitations=(FMP_FUNDAMENTALS_ATTRIBUTION, "Synthetic normalized snapshot only."),
        caveat_codes=("fmp_reported_statement_facts_only",),
    )


def _fred_macro_series_section(*, include_prior: bool = False) -> SavedPublicEvidenceSectionRead:
    source_label = FRED_MACRO_SERIES_SOURCE_LABEL
    facts = [
        SavedPublicEvidenceFactRead(
            fact_key="fred_consumer_price_index",
            fact_label="Consumer Price Index",
            value_label="3.2 Percent",
            as_of_label="Observation date: 2026-06-01; frequency: Monthly",
            source_label=source_label,
        )
    ]
    if include_prior:
        facts.append(
            SavedPublicEvidenceFactRead(
                fact_key="fred_consumer_price_index",
                fact_label="Consumer Price Index",
                value_label="3.0 Percent",
                as_of_label="Observation date: 2026-05-01; frequency: Monthly",
                source_label=source_label,
            )
        )
    return SavedPublicEvidenceSectionRead(
        section_key="fred_macro_series_snapshot",
        section_label="FRED macro series snapshot",
        availability="available",
        freshness_category="fresh",
        freshness_label="Synthetic normalized macro observations",
        source_key=FRED_MACRO_SERIES_SOURCE_KEY,
        source_label=source_label,
        rights_status="reviewed",
        as_of=datetime(2026, 6, 1, tzinfo=UTC),
        collected_at=datetime(2026, 6, 1, tzinfo=UTC),
        facts=tuple(facts),
        limitations=(FRED_MACRO_SERIES_ATTRIBUTION, "Synthetic normalized snapshot only."),
        caveat_codes=("fred_macro_series_observations_only",),
    )


def _frozen_eod_section(*, row_count: int = 260) -> SavedPublicEvidenceSectionRead:
    start = date(2025, 1, 1)
    facts = tuple(
        SavedPublicEvidenceFactRead(
            fact_key="eod_ohlcv_bar",
            fact_label="End-of-day OHLCV row",
            value_label=(
                f"{(start + timedelta(days=index)).isoformat()}|{index + 1}|{index + 2}|{index}|"
                f"{index + 1}|{1000 + index}|completed_session"
            ),
            as_of_label=f"Window date: {(start + timedelta(days=index)).isoformat()}; collected: 2026-01-01",
            source_label=FMP_EOD_SOURCE_LABEL,
        )
        for index in range(row_count)
    )
    return SavedPublicEvidenceSectionRead(
        section_key="public_market_context",
        section_label="Public market context",
        availability="available",
        freshness_category="fresh",
        freshness_label="Synthetic frozen end-of-day window",
        source_key=FMP_EOD_SOURCE_KEY,
        source_label=FMP_EOD_SOURCE_LABEL,
        rights_status="reviewed",
        as_of=datetime.combine(start + timedelta(days=row_count - 1), datetime.min.time(), tzinfo=UTC),
        collected_at=datetime(2026, 1, 1, tzinfo=UTC),
        facts=facts,
        limitations=(FMP_EOD_HISTORY_ATTRIBUTION, FMP_EOD_HISTORY_CAVEAT),
        caveat_codes=("eod_not_live_prices",),
    )


class _FrozenOnlyEodClient:
    def __init__(self) -> None:
        self.calls = 0

    def fetch_eod_history(self, *, symbol: str, limit: int = 260):
        self.calls += 1
        start = date(2025, 1, 1)
        return tuple(
            {
                "date": (start + timedelta(days=index)).isoformat(),
                "open": str(index + 1),
                "high": str(index + 2),
                "low": str(index),
                "close": str(index + 1),
                "volume": 1000 + index,
                "completion_status": "completed_session",
            }
            for index in reversed(range(260))
        )


def _public_calculation_evidence(
    *,
    include_eod: bool = False,
    include_statement_prior: bool = False,
    include_macro_prior: bool = False,
):
    from tests.services.agent_team.test_tools import _sec_recent_filings_section

    evidence = _calculation_evidence()
    assert evidence.public_evidence is not None
    public_evidence = evidence.public_evidence.model_copy(
        update={
            "public_fundamentals_snapshot": _fmp_fundamentals_section(include_prior=include_statement_prior),
            "public_events_calendar": _sec_recent_filings_section(),
            "fred_macro_series_snapshot": _fred_macro_series_section(include_prior=include_macro_prior),
            "public_market_context": _frozen_eod_section() if include_eod else evidence.public_evidence.public_market_context,
        }
    )
    return evidence.model_copy(update={"public_evidence": public_evidence})


def _public_calculation_evidence_for_symbol(symbol: str):
    evidence = _public_calculation_evidence(include_eod=True)
    return evidence.model_copy(
        update={
            "trade_intent_summary": evidence.trade_intent_summary.model_copy(
                update={"symbol_or_underlying": symbol}
            )
        }
    )


def _calc_result(*, value_label: str = "1000000 dollars") -> ToolResult:
    return ToolResult(
        tool_name="calc_cash_impact",
        role_name="risk_management_agent",
        status="ok",
        evidence_tier="agent_safe",
        data_mode="agent_safe",
        source_key="frozen_saved_evidence_calculations",
        source_label="Frozen saved-evidence calculations",
        availability="available",
        evidence_refs=("before_after_portfolio_impact",),
        summary_payload={
            "calc_name": "calc_cash_impact",
            "inputs_used": ("before_after_portfolio_impact",),
            "value_labels": (
                {"fact_key": "cash_before_value", "value_label": value_label, "unit_label": "dollars"},
            ),
            "method_label": "Synthetic frozen cash calculation",
            "as_of_labels": ("2026-07-12",),
            "caveats": (),
            "outcome": "available",
        },
        provenance="frozen_saved_evidence",
        is_mock=False,
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION,
    )


def test_p36_registry_and_c1_to_c3_use_only_frozen_derived_evidence() -> None:
    evidence = _calculation_evidence()
    registry = default_tool_registry()

    for name in ("calc_exposure_delta", "calc_concentration_metrics", "calc_cash_impact"):
        result = execute_tool_request(
            ToolRequest(tool_name=name, requesting_role="risk_management_agent"),
            evidence=evidence,
            registry=registry,
            contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
        )
        assert result.contract_version == P36_CALC_TOOL_CONTRACT_VERSION_V2
        assert result.evidence_tier == "agent_safe"
        assert result.data_mode == "agent_safe"
        assert result.provenance == "frozen_saved_evidence"
        assert result.summary_payload["outcome"] == "available"
        assert result.summary_payload["inputs_used"]
        assert all("account" not in row["fact_key"] for row in result.summary_payload["value_labels"])
        assert not find_forbidden_keys(result.summary_payload, forbidden_keys=FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS)
        assert all("$" not in row["value_label"] and "%" not in row["value_label"] for row in result.summary_payload["value_labels"])

    blocked = execute_tool_request(
        ToolRequest(tool_name="calc_cash_impact", requesting_role="technical_analyst"),
        evidence=evidence,
        registry=registry,
    )
    assert blocked.status == "blocked"
    assert blocked.evidence_tier == "public"


def test_p36_c4_c5_options_fail_closed_when_broker_semantics_are_absent() -> None:
    evidence = _calculation_evidence(supported_flow="covered_call")
    registry = default_tool_registry()

    for name in ("calc_option_structure", "calc_scenario_exposure"):
        result = execute_tool_request(
            ToolRequest(tool_name=name, requesting_role="risk_management_agent"),
            evidence=evidence,
            registry=registry,
        )
        assert result.status == "unavailable"
        assert result.availability == "not_available"
        assert result.summary_payload["outcome"] == "unable_to_verify"
        assert result.summary_payload["value_labels"] == ()
        assert "available_covered_shares_not_reviewed" in result.caveat_codes
        assert "pending_order_awareness_not_reviewed" in result.caveat_codes
        assert "covered" not in " ".join(str(row) for row in result.summary_payload["value_labels"]).lower()


def test_p36_calculation_envelope_retires_only_legacy_contract_count_scanner() -> None:
    result = _calc_result(value_label="40 contracts")

    assert result.summary_payload["value_labels"][0]["value_label"] == "40 contracts"

    with pytest.raises(ValueError, match="generated metric"):
        ToolResult(
            tool_name="deterministic_review_findings",
            role_name="risk_management_agent",
            status="ok",
            evidence_tier="agent_safe",
            data_mode="agent_safe",
            summary_payload={"label": "40 contracts"},
        )

    for forbidden_value in ("10 yield", "price target 100", "$100 dollars"):
        with pytest.raises(ValueError):
            _calc_result(value_label=forbidden_value)


@pytest.mark.parametrize(
    ("markdown", "expected"),
    (
        ("The frozen result lists 1000000 dollars as of 2026-07-12.", None),
        ("The frozen result lists 1,000,000 dollars as of 2026-07-12.", None),
        ("The frozen result lists 1000001 dollars as of 2026-07-12.", NUMERIC_PROVENANCE_FLAG),
        ("The account number: 12345678 was present.", IDENTIFIER_PRIVACY_FLAG),
        ("The provider_id: demo-provider-123456 was present.", IDENTIFIER_PRIVACY_FLAG),
        ("api_key: synthetic-secret-value was present.", IDENTIFIER_PRIVACY_FLAG),
        ("Review /Archives/edgar/data/example.txt.", IDENTIFIER_PRIVACY_FLAG),
        ("The connection 123456 was not reviewed.", IDENTIFIER_AMBIGUOUS_FLAG),
        ("The account has 123 dollars in the frozen result.", NUMERIC_PROVENANCE_FLAG),
        ("The account nickname, snapshot cash, holdings, positions, portfolio, and exposure remain saved context.", None),
    ),
)
def test_p36_f5_f6_canaries(markdown: str, expected: str | None) -> None:
    assert validate_v3_value_bearing_markdown(markdown=markdown, role_results=(_calc_result(),)) == expected


def test_p36_standalone_summary_and_v3_freeze_never_rerun_calculations(monkeypatch) -> None:
    evidence = _calculation_evidence()
    check = build_deterministic_standalone_summary_check(evidence)
    frozen = freeze_deterministic_standalone_summary_check(
        check,
        frozen_at=datetime(2026, 7, 12, tzinfo=UTC),
    )

    assert len(check.calculation_results) == 19
    assert "frozen review-time evidence" in check.summary_markdown
    assert "Broker snapshot freshness:" in check.summary_markdown
    assert "Source: frozen saved evidence." in check.summary_markdown
    assert "Gap: option structure could not be verified" not in check.summary_markdown
    assert "Before this trade" in check.summary_markdown
    assert not find_internal_display_tokens(check.summary_markdown)
    assert frozen_artifact_gate_version(frozen) == "v3"

    def _must_not_run(*args, **kwargs):
        raise AssertionError("readback must not rerun calculations")

    monkeypatch.setattr(
        "app.services.agent_team.orchestration.deterministic_standalone.execute_tool_request",
        _must_not_run,
    )
    round_tripped = SavedToolMediatedRunArtifactRead.model_validate(frozen.model_dump(mode="json"))
    assert round_tripped.model_dump(mode="json") == frozen.model_dump(mode="json")


def test_p36_c6_to_c15_are_public_frozen_only_with_labeled_comparison_windows(monkeypatch) -> None:
    evidence = _public_calculation_evidence(
        include_eod=True,
        include_statement_prior=True,
        include_macro_prior=True,
    )
    registry = default_tool_registry()
    public_tools = (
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
    )
    for name in public_tools:
        assert registry[name].evidence_tier == "public"

    for name in (
        "calc_price_range_position",
        "calc_return_windows",
        "calc_drawdown_stats",
        "calc_volatility_stats",
        "calc_ma_relationships",
    ):
        technical = execute_tool_request(
            ToolRequest(tool_name=name, requesting_role="technical_analyst"),
            evidence=evidence,
            registry=registry,
        )
        assert technical.status == "ok"
        assert technical.evidence_tier == "public"
        assert technical.data_mode == "public"
        assert technical.summary_payload["outcome"] == "available"
        assert "public_market_context" in technical.evidence_refs
        assert "Window:" in technical.summary_payload["as_of_labels"][0]
        assert technical.summary_payload["value_labels"]

    ratios = execute_tool_request(
        ToolRequest(tool_name="calc_financial_ratios", requesting_role="fundamentals_analyst"),
        evidence=evidence,
        registry=registry,
    )
    assert ratios.summary_payload["outcome"] == "available"
    assert {row["fact_key"] for row in ratios.summary_payload["value_labels"]} == {
        "gross_margin_percent",
        "operating_margin_percent",
        "net_margin_percent",
        "free_cash_flow_margin_percent",
        "current_ratio",
        "computed_ratio_count",
    }
    # REQUEST-3: an unconditional count key, so the tool has an ALWAYS key even
    # when every individual ratio is skipped. This fixture computes all five.
    computed_ratio_count = next(
        row for row in ratios.summary_payload["value_labels"] if row["fact_key"] == "computed_ratio_count"
    )
    assert computed_ratio_count["value_label"] == "5"
    assert computed_ratio_count["unit_label"] == "count"

    period = execute_tool_request(
        ToolRequest(tool_name="calc_period_change", requesting_role="fundamentals_analyst"),
        evidence=evidence,
        registry=registry,
    )
    macro = execute_tool_request(
        ToolRequest(tool_name="calc_macro_series_change", requesting_role="news_analyst"),
        evidence=evidence,
        registry=registry,
    )
    assert period.summary_payload["outcome"] == "available"
    assert {row["fact_key"] for row in period.summary_payload["value_labels"]} >= {
        "statement_absolute_change",
        "statement_percent_change",
        "statement_current_period",
        "statement_prior_period",
    }
    assert macro.summary_payload["outcome"] == "available"
    assert {row["fact_key"] for row in macro.summary_payload["value_labels"]} >= {
        "macro_absolute_change",
        "macro_change_direction",
        "macro_current_observation",
        "macro_prior_observation",
    }
    no_lane_period = execute_tool_request(
        ToolRequest(tool_name="calc_period_change", requesting_role="fundamentals_analyst"),
        evidence=_calculation_evidence(),
        registry=registry,
    )
    assert no_lane_period.summary_payload["outcome"] == "unable_to_verify"
    assert "source_rights_not_approved" in no_lane_period.caveat_codes

    single_period = _public_calculation_evidence(include_eod=True)
    for name, role, caveat in (
        ("calc_period_change", "fundamentals_analyst", "period_comparison_not_available"),
        ("calc_macro_series_change", "news_analyst", "macro_series_history_not_available"),
    ):
        unavailable = execute_tool_request(
            ToolRequest(tool_name=name, requesting_role=role),
            evidence=single_period,
            registry=registry,
        )
        assert unavailable.summary_payload["outcome"] == "unable_to_verify"
        assert caveat in unavailable.caveat_codes

    absent_eod = execute_tool_request(
        ToolRequest(tool_name="calc_return_windows", requesting_role="technical_analyst"),
        evidence=_public_calculation_evidence(),
        registry=registry,
    )
    assert absent_eod.summary_payload["outcome"] == "unable_to_verify"
    assert "frozen_eod_history_not_available" in absent_eod.caveat_codes

    event = execute_tool_request(
        ToolRequest(tool_name="calc_event_window", requesting_role="news_analyst"),
        evidence=evidence,
        registry=registry,
    )
    assert event.summary_payload["outcome"] == "available"
    assert any(row["value_label"] == "3 days old" for row in event.summary_payload["value_labels"])

    from tests.services.agent_team.test_tools import _sec_recent_filings_section

    future_events = _sec_recent_filings_section().model_copy(
        update={
            "facts": (
                SavedPublicEvidenceFactRead(fact_key="form_type", fact_label="Form type", value_label="Form 8-K"),
                SavedPublicEvidenceFactRead(
                    fact_key="filing_date",
                    fact_label="Filing date",
                    value_label="Filed 2026-06-04",
                ),
            ),
            "normalized_events": tuple(
                event.model_copy(update={"event_date": date(2026, 6, 4)})
                for event in _sec_recent_filings_section().normalized_events
            ),
        }
    )
    assert evidence.public_evidence is not None
    future_evidence = evidence.model_copy(
        update={"public_evidence": evidence.public_evidence.model_copy(update={"public_events_calendar": future_events})}
    )
    future_event = execute_tool_request(
        ToolRequest(tool_name="calc_event_window", requesting_role="news_analyst"),
        evidence=future_evidence,
        registry=registry,
    )
    assert "event_after_saved_snapshot" in future_event.caveat_codes
    assert {
        row["fact_key"]: row["value_label"] for row in future_event.summary_payload["value_labels"]
    }["event_timing_label"] == "3 days after the saved snapshot"

    freshness = execute_tool_request(
        ToolRequest(tool_name="calc_freshness_inventory", requesting_role="news_analyst"),
        evidence=evidence,
        registry=registry,
    )
    assert freshness.evidence_tier == "public"
    assert all(not ref.startswith("before_after_") for ref in freshness.evidence_refs)
    assert all("scope_state" not in ref for ref in freshness.evidence_refs)

    def _must_not_prompt_or_fetch(*args, **kwargs):
        raise AssertionError("deterministic floors must not invoke a provider or source client")

    monkeypatch.setattr(
        "app.services.agent_team.orchestration.tool_mediated_runner._live_provider_request",
        _must_not_prompt_or_fetch,
    )
    check = build_deterministic_standalone_summary_check(evidence)
    frozen = freeze_deterministic_standalone_summary_check(check, frozen_at=datetime(2026, 6, 1, tzinfo=UTC))
    assert len(check.calculation_results) == 19
    freshness_results = tuple(result for result in check.calculation_results if result.tool_name == "calc_freshness_inventory")
    assert {result.role_name for result in freshness_results} == {
        "technical_analyst",
        "risk_management_agent",
        "fundamentals_analyst",
        "news_analyst",
        "portfolio_manager_agent",
    }
    for result in freshness_results:
        assert "before_after_portfolio_impact" not in result.evidence_refs
        assert "scope_state" not in result.evidence_refs
    assert frozen.provider_runs == ()
    assert "method: Frozen reported-statement ratio calculation" in check.summary_markdown
    assert "method: Frozen end-of-day range-position calculation" in check.summary_markdown
    assert "method: Frozen reported-statement period comparison" in check.summary_markdown
    assert "method: Frozen macro-series comparison" in check.summary_markdown
    assert "source: Frozen saved-evidence calculations" in check.summary_markdown
    assert not find_internal_display_tokens(check.summary_markdown)
    assert "p36-role-analysis-v1" not in frozen.model_dump_json()
    assert "pm-synthesis" not in frozen.model_dump_json()


def _public_eod_history_evidence(row_count: int):
    evidence = _public_calculation_evidence(include_eod=True)
    assert evidence.public_evidence is not None
    return evidence.model_copy(
        update={
            "public_evidence": evidence.public_evidence.model_copy(
                update={"public_market_context": _frozen_eod_section(row_count=row_count)}
            )
        }
    )


def _slot_fact_map(result: ToolResult) -> dict[str, str]:
    return {
        row["slot_id"]: row["fact_key"]
        for row in result.summary_payload["value_labels"]
    }


def _execute_v2_calculation(
    request: ToolRequest,
    *,
    evidence,
    registry=None,
) -> ToolResult:
    return execute_tool_request(
        request,
        evidence=evidence,
        registry=registry,
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )


def test_p36_event_legacy_candidate_guard_distinguishes_addressable_sections() -> None:
    legacy_fact_section = SavedPublicEvidenceSectionRead(
        section_key="public_events_calendar",
        section_label="Public events calendar",
        availability="available",
        freshness_category="fresh",
        freshness_label="Historical event metadata.",
        source_label="Synthetic event source",
        rights_status="internal_demo_only",
        summary_label="Historical event metadata.",
        limitations=(),
        facts=(
            SavedPublicEvidenceFactRead(
                fact_key="filing_date",
                fact_label="Filing date",
                value_label="Filed 2026-05-29",
            ),
        ),
    )
    legacy_detail_section = SavedEvidenceSectionRead(
        section_key="economic_awareness_snapshot",
        section_label="Economic awareness snapshot",
        availability="available",
        summary_label="Historical event metadata.",
        detail_labels=("event_date: 2026-05-29",),
    )
    addressable_section = SavedPublicEvidenceSectionRead(
        section_key="public_events_calendar",
        section_label="Public events calendar",
        availability="available",
        freshness_category="fresh",
        freshness_label="Carrier-backed event metadata.",
        source_label="Synthetic event source",
        rights_status="internal_demo_only",
        summary_label="Carrier-backed event metadata.",
        limitations=(),
        normalized_events=(
            SavedNormalizedEventCarrierRead(
                carrier_ref="evcar_" + "a" * 32,
                calculation_slot_ref="evslot_" + "a" * 32,
                event_date=date(2026, 5, 29),
                event_label="Form 8-K",
            ),
        ),
    )

    assert calculation_tools._section_has_legacy_event_candidates(legacy_fact_section)
    assert calculation_tools._section_has_legacy_event_candidates(legacy_detail_section)
    assert not calculation_tools._section_has_legacy_event_candidates(addressable_section)


def test_p36_v2_saved_result_validation_does_not_echo_calculation_slot_alias() -> None:
    result = execute_tool_request(
        ToolRequest(tool_name="calc_event_window", requesting_role="news_analyst"),
        evidence=_public_calculation_evidence(),
        registry=default_tool_registry(),
    )
    payload = asdict(result)
    payload.pop("payload")
    summary_payload = dict(payload["summary_payload"])
    value_labels = [dict(row) for row in summary_payload["value_labels"]]
    value_labels[0]["slot_id"] = "event_date__evslot_bad"
    summary_payload["value_labels"] = value_labels
    payload["summary_payload"] = summary_payload

    with pytest.raises(ValidationError) as exc_info:
        SavedToolMediatedToolResultRead.model_validate(payload)

    assert "evslot_bad" not in str(exc_info.value)
    assert "evslot_bad" not in repr(exc_info.value.errors(include_input=True))
    assert "evslot_bad" not in exc_info.value.json(include_input=True)


def _assert_identity_not_echoed(exc_info: pytest.ExceptionInfo[ValidationError], identity: str) -> None:
    assert identity not in str(exc_info.value)
    assert identity not in repr(exc_info.value.errors(include_input=True))
    assert identity not in exc_info.value.json(include_input=True)


def _v2_alias_bearing_summary() -> tuple[object, str]:
    evidence = _public_calculation_evidence()
    check = build_deterministic_standalone_summary_check(evidence)
    check = replace(
        check,
        calculation_results=tuple(
            execute_tool_request(
                ToolRequest(tool_name=result.tool_name, requesting_role=result.role_name),
                evidence=evidence,
                registry=default_tool_registry(),
                contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
            )
            for result in check.calculation_results
        ),
    )
    frozen = freeze_deterministic_standalone_summary_check(
        check,
        frozen_at=datetime(2026, 7, 12, tzinfo=UTC),
    )
    summary = SavedAgentTeamSummaryRead(
        run_status="completed",
        provider_mode="deterministic_template",
        role_summaries=(),
        warning_codes=(),
        report_status="deterministic_draft",
        tool_run_artifact=frozen,
    )
    alias = next(
        row["slot_id"]
        for result in frozen.tool_results
        for row in result.summary_payload["value_labels"]
        if "evslot_" in row["slot_id"]
    )
    return summary, alias


def test_p36_v2_run_artifact_unrelated_failure_does_not_echo_calculation_slot_alias() -> None:
    summary, alias = _v2_alias_bearing_summary()
    assert summary.tool_run_artifact is not None
    payload = summary.tool_run_artifact.model_dump(mode="python")
    payload["tool_result_count"] += 1

    with pytest.raises(ValidationError) as exc_info:
        SavedToolMediatedRunArtifactRead.model_validate(payload)

    _assert_identity_not_echoed(exc_info, alias)


def test_p36_v2_summary_unrelated_warning_failure_does_not_echo_calculation_slot_alias() -> None:
    summary, alias = _v2_alias_bearing_summary()
    payload = summary.model_dump(mode="python")
    payload["warning_codes"] = ("I recommend",)

    with pytest.raises(ValidationError) as exc_info:
        SavedAgentTeamSummaryRead.model_validate(payload)

    _assert_identity_not_echoed(exc_info, alias)


def test_p36_v2_create_request_unrelated_failure_does_not_echo_calculation_slot_alias() -> None:
    summary, alias = _v2_alias_bearing_summary()
    payload = {
        "source_kind": "trade_review_workspace",
        "source_reference": "bad-source-reference",
        "title": "Synthetic saved report",
        "agent_summary": summary.model_dump(mode="python"),
    }

    with pytest.raises(ValidationError) as exc_info:
        SavedReviewArtifactCreateRequest.model_validate(payload)

    _assert_identity_not_echoed(exc_info, alias)


def test_p36_v2_saved_artifact_unrelated_failure_does_not_echo_calculation_slot_alias() -> None:
    from tests.services.reports.test_normalized_event_carrier import _artifact

    summary, alias = _v2_alias_bearing_summary()
    artifact = _artifact(None).model_copy(update={"agent_summary": summary})
    payload = artifact.model_dump(mode="python")
    payload["artifact_reference"] = "bad-artifact-reference"

    with pytest.raises(ValidationError) as exc_info:
        SavedReviewArtifactRead.model_validate(payload)

    _assert_identity_not_echoed(exc_info, alias)


def test_p36_v2_api_projection_hides_internal_event_and_tool_identities_without_rerun() -> None:
    from app.api.routes import reports as report_routes
    from tests.services.reports.test_normalized_event_carrier import _artifact

    evidence = _public_calculation_evidence()
    assert evidence.public_evidence is not None
    summary, alias = _v2_alias_bearing_summary()
    internal_artifact = _artifact(evidence.public_evidence).model_copy(update={"agent_summary": summary})
    internal_bytes_before = internal_artifact.model_dump_json()

    api_artifact = report_routes._api_saved_review_artifact_projection(internal_artifact)
    assert internal_artifact.model_dump_json() == internal_bytes_before
    assert alias in internal_artifact.model_dump_json()
    assert "evcar_" in internal_artifact.model_dump_json()
    assert "evslot_" not in api_artifact.model_dump_json()
    assert "evcar_" not in api_artifact.model_dump_json()
    assert not hasattr(api_artifact.agent_summary, "tool_run_artifact")
    assert all(
        not getattr(section, "normalized_events", ())
        for section in (
            api_artifact.public_evidence.public_events_calendar,
            api_artifact.public_evidence.economic_awareness_snapshot,
        )
        if section is not None
    )

    raw_thread = SimpleNamespace(
        id=uuid4(),
        user_id=uuid4(),
        account_id=None,
        title="Synthetic report",
        report_type="trade_review",
        status="completed",
        created_at=datetime(2026, 7, 12, tzinfo=UTC),
        updated_at=datetime(2026, 7, 12, tzinfo=UTC),
        deleted_at=None,
        scope_metadata=None,
        agent_summary=summary.model_dump(mode="python"),
        public_evidence_attribution=None,
        projected_role_section_coverage=None,
    )
    api_thread = ReportThreadRead.model_validate(raw_thread)
    assert "evslot_" not in api_thread.model_dump_json()
    assert "evcar_" not in api_thread.model_dump_json()
    assert not hasattr(api_thread.agent_summary, "tool_run_artifact")


def test_p36_v2_api_summary_validation_does_not_echo_internal_identity() -> None:
    summary, alias = _v2_alias_bearing_summary()
    payload = summary.model_dump(mode="python")
    payload["final_synthesis_markdown"] = f"Synthetic malformed label {alias}"

    with pytest.raises(ValidationError) as exc_info:
        SavedAgentTeamSummaryApiRead.model_validate(payload)

    _assert_identity_not_echoed(exc_info, alias)


def test_p36_v2_api_artifact_validation_does_not_echo_internal_identity() -> None:
    from tests.services.reports.test_normalized_event_carrier import _artifact

    summary, alias = _v2_alias_bearing_summary()
    artifact = _artifact(None).model_copy(update={"agent_summary": summary})
    payload = artifact.model_dump(mode="python")
    payload["review_pipeline_label"] = f"Synthetic malformed label {alias}"

    with pytest.raises(ValidationError) as exc_info:
        SavedReviewArtifactApiRead.model_validate(payload)

    _assert_identity_not_echoed(exc_info, alias)


@pytest.mark.parametrize("detail_model", (ReportThreadRead, ReportThreadDetailRead))
def test_p36_v2_report_thread_api_validation_does_not_echo_nested_identity(
    detail_model: type[ReportThreadRead] | type[ReportThreadDetailRead],
) -> None:
    summary, alias = _v2_alias_bearing_summary()
    summary_payload = summary.model_dump(mode="python")
    summary_payload["final_synthesis_markdown"] = f"Synthetic malformed label {alias}"
    raw_thread = SimpleNamespace(
        id=uuid4(),
        user_id=uuid4(),
        account_id=None,
        title="Synthetic report",
        report_type="trade_review",
        status="completed",
        created_at=datetime(2026, 7, 12, tzinfo=UTC),
        updated_at=datetime(2026, 7, 12, tzinfo=UTC),
        deleted_at=None,
        scope_metadata=None,
        agent_summary=summary_payload,
        public_evidence_attribution=None,
        projected_role_section_coverage=None,
        messages=[],
        agent_team_report=None,
        agent_team_retry_eligible=None,
    )

    with pytest.raises(ValidationError) as exc_info:
        detail_model.model_validate(raw_thread)

    _assert_identity_not_echoed(exc_info, alias)


def _replace_first_calculation_slot(result: ToolResult, *, slot_id: str) -> ToolResult:
    summary_payload = dict(result.summary_payload)
    value_labels = [dict(row) for row in summary_payload["value_labels"]]
    value_labels[0]["slot_id"] = slot_id
    summary_payload["value_labels"] = value_labels
    return replace(result, summary_payload=summary_payload)


@pytest.mark.parametrize(
    ("tool_name", "requesting_role", "evidence_kwargs", "bare_fact_key"),
    (
        ("calc_event_window", "news_analyst", {}, "event_recency_label"),
        ("calc_macro_series_change", "news_analyst", {"include_macro_prior": True}, "macro_series_label"),
        ("calc_freshness_inventory", "news_analyst", {}, "freshness_inventory_item"),
    ),
)
def test_p36_v2_every_multi_instance_fact_requires_a_discriminator(
    tool_name: str,
    requesting_role: str,
    evidence_kwargs: dict[str, object],
    bare_fact_key: str,
) -> None:
    result = _execute_v2_calculation(
        ToolRequest(tool_name=tool_name, requesting_role=requesting_role),
        evidence=_public_calculation_evidence(**evidence_kwargs),
        registry=default_tool_registry(),
    )
    assert any(row["fact_key"] == bare_fact_key for row in result.summary_payload["value_labels"])

    with pytest.raises(ValueError, match="requires a discriminator"):
        _replace_first_calculation_slot(result, slot_id=bare_fact_key)


@pytest.mark.parametrize(
    "slot_id",
    (
        "event_recency_label__position_one",
        "event_recency_label__ordinal_1",
        "event_recency_label__2026_08_01",
        "event_recency_label__form_8_k",
        "event_recency_label__arbitrary",
        "event_recency_label__evcar_" + "a" * 32,
        "event_recency_label__evslot_bad",
    ),
)
def test_p36_v2_event_slots_require_exact_opaque_event_alias_discriminator(slot_id: str) -> None:
    result = _execute_v2_calculation(
        ToolRequest(tool_name="calc_event_window", requesting_role="news_analyst"),
        evidence=_public_calculation_evidence(),
        registry=default_tool_registry(),
    )

    with pytest.raises(ValueError, match="opaque event alias discriminator"):
        _replace_first_calculation_slot(result, slot_id=slot_id)


def test_p36_v2_non_multi_instance_fact_rejects_a_discriminator() -> None:
    result = _execute_v2_calculation(
        ToolRequest(tool_name="calc_cash_impact", requesting_role="risk_management_agent"),
        evidence=_calculation_evidence(),
        registry=default_tool_registry(),
    )

    with pytest.raises(ValueError, match="non-multi-instance"):
        _replace_first_calculation_slot(result, slot_id="cash_before_value__arbitrary")


def test_p36_v2_compacting_slots_stay_bound_to_fact_keys_across_history_lengths() -> None:
    registry = default_tool_registry()

    short_returns = _execute_v2_calculation(
        ToolRequest(tool_name="calc_return_windows", requesting_role="technical_analyst"),
        evidence=_public_eod_history_evidence(6),
        registry=registry,
    )
    long_returns = _execute_v2_calculation(
        ToolRequest(tool_name="calc_return_windows", requesting_role="technical_analyst"),
        evidence=_public_eod_history_evidence(22),
        registry=registry,
    )
    short_return_slots = _slot_fact_map(short_returns)
    long_return_slots = _slot_fact_map(long_returns)
    assert short_returns.contract_version == P36_CALC_TOOL_CONTRACT_VERSION_V2
    assert short_returns.summary_payload["invocation_args"] == {}
    assert short_return_slots.items() <= long_return_slots.items()

    short_ratios_evidence = _public_calculation_evidence()
    long_ratios_evidence = short_ratios_evidence.model_copy(
        update={
            "public_evidence": short_ratios_evidence.public_evidence.model_copy(
                update={"public_fundamentals_snapshot": _fmp_fundamentals_section(include_prior=True)}
            )
        }
    )
    short_ratios = _execute_v2_calculation(
        ToolRequest(tool_name="calc_financial_ratios", requesting_role="fundamentals_analyst"),
        evidence=short_ratios_evidence,
        registry=registry,
    )
    long_ratios = _execute_v2_calculation(
        ToolRequest(tool_name="calc_financial_ratios", requesting_role="fundamentals_analyst"),
        evidence=long_ratios_evidence,
        registry=registry,
    )
    assert _slot_fact_map(short_ratios).items() <= _slot_fact_map(long_ratios).items()

    short_ma = _execute_v2_calculation(
        ToolRequest(tool_name="calc_ma_relationships", requesting_role="technical_analyst"),
        evidence=_public_eod_history_evidence(50),
        registry=registry,
    )
    long_ma = _execute_v2_calculation(
        ToolRequest(tool_name="calc_ma_relationships", requesting_role="technical_analyst"),
        evidence=_public_eod_history_evidence(200),
        registry=registry,
    )
    assert _slot_fact_map(short_ma).items() <= _slot_fact_map(long_ma).items()
    assert "sma_two_hundred" not in _slot_fact_map(short_ma)
    assert "sma_two_hundred" in _slot_fact_map(long_ma)

    macro_short = _public_calculation_evidence(include_macro_prior=True)
    assert macro_short.public_evidence is not None
    macro_section = macro_short.public_evidence.fred_macro_series_snapshot
    assert macro_section is not None
    macro_long_section = macro_section.model_copy(
        update={
            "facts": (
                *macro_section.facts,
                SavedPublicEvidenceFactRead(
                    fact_key="fred_unemployment_rate",
                    fact_label="Unemployment rate",
                    value_label="4.1 Percent",
                    as_of_label="Observation date: 2026-06-01; frequency: Monthly",
                    source_label=macro_section.source_label,
                ),
                SavedPublicEvidenceFactRead(
                    fact_key="fred_unemployment_rate",
                    fact_label="Unemployment rate",
                    value_label="4.0 Percent",
                    as_of_label="Observation date: 2026-05-01; frequency: Monthly",
                    source_label=macro_section.source_label,
                ),
            )
        }
    )
    macro_long = macro_short.model_copy(
        update={
            "public_evidence": macro_short.public_evidence.model_copy(
                update={"fred_macro_series_snapshot": macro_long_section}
            )
        }
    )
    short_macro = _execute_v2_calculation(
        ToolRequest(tool_name="calc_macro_series_change", requesting_role="news_analyst"),
        evidence=macro_short,
        registry=registry,
    )
    long_macro = _execute_v2_calculation(
        ToolRequest(tool_name="calc_macro_series_change", requesting_role="news_analyst"),
        evidence=macro_long,
        registry=registry,
    )
    assert _slot_fact_map(short_macro).items() <= _slot_fact_map(long_macro).items()
    assert any(slot.endswith("__fred_unemployment_rate") for slot in _slot_fact_map(long_macro))

    from tests.services.agent_team.test_tools import _sec_recent_filings_section

    event_short_section = _sec_recent_filings_section()
    assert event_short_section.normalized_events
    event_long_section = event_short_section.model_copy(
        update={
            "normalized_events": (
                *event_short_section.normalized_events,
                SavedNormalizedEventCarrierRead(
                    carrier_ref="evcar_" + "c" * 32,
                    calculation_slot_ref="evslot_" + "c" * 32,
                    event_date=event_short_section.normalized_events[0].event_date,
                    event_label=event_short_section.normalized_events[0].event_label,
                ),
            )
        }
    )
    event_short = _public_calculation_evidence().model_copy(
        update={
            "public_evidence": _public_calculation_evidence().public_evidence.model_copy(
                update={"public_events_calendar": event_short_section}
            )
        }
    )
    event_long = event_short.model_copy(
        update={
            "public_evidence": event_short.public_evidence.model_copy(
                update={"public_events_calendar": event_long_section}
            )
        }
    )
    short_events = _execute_v2_calculation(
        ToolRequest(tool_name="calc_event_window", requesting_role="news_analyst"),
        evidence=event_short,
        registry=registry,
    )
    long_events = _execute_v2_calculation(
        ToolRequest(tool_name="calc_event_window", requesting_role="news_analyst"),
        evidence=event_long,
        registry=registry,
    )
    assert short_events.summary_payload["outcome"] == "available"
    assert long_events.summary_payload["outcome"] == "available"
    assert _slot_fact_map(short_events).items() <= _slot_fact_map(long_events).items()
    event_date_slots = [slot for slot in _slot_fact_map(long_events) if slot.startswith("event_date__")]
    assert len(event_date_slots) == 2
    assert len(set(event_date_slots)) == 2
    assert event_date_slots[0] == f"event_date__{event_long_section.normalized_events[0].calculation_slot_ref}"
    assert event_date_slots[1] == f"event_date__{event_long_section.normalized_events[1].calculation_slot_ref}"

    legacy_event_section = SavedEvidenceSectionRead(
        section_key="economic_awareness_snapshot",
        section_label="Economic awareness snapshot",
        availability="available",
        summary_label="Historical event metadata.",
        detail_labels=("event_date: 2026-05-29",),
    )
    mixed_event_evidence = event_short.model_copy(
        update={
            "public_evidence": event_short.public_evidence.model_copy(
                update={"economic_awareness_snapshot": legacy_event_section}
            )
        }
    )
    mixed_events = _execute_v2_calculation(
        ToolRequest(tool_name="calc_event_window", requesting_role="news_analyst"),
        evidence=mixed_event_evidence,
        registry=registry,
    )
    assert mixed_events.summary_payload["outcome"] == "unable_to_verify"
    assert "event_slot_identity_not_available" in mixed_events.caveat_codes

    historical_event_section = event_short_section.model_copy(
        update={
            "normalized_events": (
                SavedNormalizedEventCarrierRead(
                    carrier_ref="evcar_" + "d" * 32,
                    event_date=event_short_section.normalized_events[0].event_date,
                    event_label=event_short_section.normalized_events[0].event_label,
                ),
            )
        }
    )
    historical_event_evidence = event_short.model_copy(
        update={
            "public_evidence": event_short.public_evidence.model_copy(
                update={"public_events_calendar": historical_event_section}
            )
        }
    )
    historical_events = _execute_v2_calculation(
        ToolRequest(tool_name="calc_event_window", requesting_role="news_analyst"),
        evidence=historical_event_evidence,
        registry=registry,
    )
    assert historical_events.summary_payload["outcome"] == "unable_to_verify"
    assert "event_slot_identity_not_available" in historical_events.caveat_codes

    default_exposure_request = ToolRequest(
        tool_name="calc_exposure_delta",
        requesting_role="risk_management_agent",
    )
    explicit_exposure_request = ToolRequest(
        tool_name="calc_exposure_delta",
        requesting_role="risk_management_agent",
        args={"scope_category": "industry"},
    )
    assert default_exposure_request.args == explicit_exposure_request.args == {"scope_category": "industry"}

    zero_prior_section = _frozen_eod_section(row_count=22)
    zero_prior_facts = list(zero_prior_section.facts)
    zero_prior_facts[0] = zero_prior_facts[0].model_copy(
        update={"value_label": "2025-01-01|1|2|0|0|1000|completed_session"}
    )
    zero_prior_evidence = _public_eod_history_evidence(22).model_copy(
        update={
            "public_evidence": _public_eod_history_evidence(22).public_evidence.model_copy(
                update={
                    "public_market_context": zero_prior_section.model_copy(
                        update={"facts": tuple(zero_prior_facts)}
                    )
                }
            )
        }
    )
    zero_prior = _execute_v2_calculation(
        ToolRequest(tool_name="calc_return_windows", requesting_role="technical_analyst"),
        evidence=zero_prior_evidence,
        registry=registry,
    )
    assert "return_one_month_percent" not in _slot_fact_map(zero_prior)


def test_p36_v2_invocation_args_preserve_validated_request_identity() -> None:
    default_result = _execute_v2_calculation(
        ToolRequest(
            tool_name="calc_exposure_delta",
            requesting_role="risk_management_agent",
        ),
        evidence=_calculation_evidence(),
        registry=default_tool_registry(),
    )
    explicit_result = _execute_v2_calculation(
        ToolRequest(
            tool_name="calc_exposure_delta",
            requesting_role="risk_management_agent",
            args={"scope_category": "industry"},
        ),
        evidence=_calculation_evidence(),
        registry=default_tool_registry(),
    )

    assert default_result.contract_version == P36_CALC_TOOL_CONTRACT_VERSION_V2
    assert default_result.summary_payload["invocation_args"] == {"scope_category": "industry"}
    assert explicit_result.summary_payload["invocation_args"] == default_result.summary_payload["invocation_args"]

    sector_request = ToolRequest(
        tool_name="calc_exposure_delta",
        requesting_role="risk_management_agent",
        args={"scope_category": "sector"},
    )
    assert sector_request.args == {"scope_category": "sector"}
    assert sector_request.args != default_result.summary_payload["invocation_args"]


def test_p36_calculation_version_activation_seam_is_dormant_by_default() -> None:
    evidence = _calculation_evidence()
    request = ToolRequest(tool_name="calc_exposure_delta", requesting_role="risk_management_agent")

    omitted = execute_tool_request(request, evidence=evidence)
    explicit_v1 = execute_tool_request(
        request,
        evidence=evidence,
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V1,
    )
    explicit_v2 = execute_tool_request(
        request,
        evidence=evidence,
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )

    assert omitted.contract_version == P36_CALC_TOOL_CONTRACT_VERSION_V1
    assert asdict(omitted) == asdict(explicit_v1)
    assert "invocation_args" not in omitted.summary_payload
    assert all("slot_id" not in row for row in omitted.summary_payload["value_labels"])
    assert explicit_v2.contract_version == P36_CALC_TOOL_CONTRACT_VERSION_V2
    assert explicit_v2.summary_payload["invocation_args"] == {"scope_category": "industry"}
    assert all("slot_id" in row for row in explicit_v2.summary_payload["value_labels"])

    from app.services.agent_team.tools.executors import _project_calculation_contract_version

    v2_before_projection = asdict(explicit_v2)
    projected_v1 = _project_calculation_contract_version(
        explicit_v2,
        P36_CALC_TOOL_CONTRACT_VERSION_V1,
    )
    assert asdict(explicit_v2) == v2_before_projection
    assert asdict(projected_v1) == asdict(omitted)

    with pytest.raises(ValueError, match="unsupported calculation contract version"):
        execute_tool_request(request, evidence=evidence, contract_version="p36_calc_envelope_unknown")

    frozen_payload = asdict(omitted)
    frozen_payload.pop("payload", None)
    frozen = SavedToolMediatedToolResultRead.model_validate(frozen_payload)
    restored = SavedToolMediatedToolResultRead.model_validate(frozen.model_dump(mode="json"))
    assert restored.model_dump_json() == frozen.model_dump_json()


def _v2_envelope_result(*, value_labels: tuple[dict[str, str], ...], invocation_args: dict[str, str] | None = None) -> ToolResult:
    return ToolResult(
        tool_name="calc_return_windows",
        role_name="technical_analyst",
        status="ok",
        evidence_tier="public",
        data_mode="public",
        evidence_refs=("public_market_context",),
        summary_payload={
            "calc_name": "calc_return_windows",
            "inputs_used": ("public_market_context",),
            "value_labels": value_labels,
            "method_label": "Synthetic v2 envelope",
            "as_of_labels": ("saved review time",),
            "caveats": (),
            "outcome": "available",
            "invocation_args": invocation_args or {},
        },
        provenance="frozen_saved_evidence",
        is_mock=True,
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )


def test_p36_v2_envelope_rejects_mixed_shapes_and_slot_collisions() -> None:
    valid = {"fact_key": "return_one_week_percent", "slot_id": "return_one_week_percent", "value_label": "1 percent", "unit_label": "percent"}
    _v2_envelope_result(value_labels=(valid,))

    with pytest.raises(ValueError, match="slot_id must be unique"):
        _v2_envelope_result(value_labels=(valid, {**valid, "value_label": "2 percent"}))

    with pytest.raises(ValueError, match="fact_key is not declared"):
        _v2_envelope_result(
            value_labels=(
                {**valid, "fact_key": "invented_fact", "slot_id": "invented_fact"},
            )
        )

    with pytest.raises(ValueError, match="require fact_key, slot_id"):
        _v2_envelope_result(
            value_labels=(
                {key: value for key, value in valid.items() if key != "slot_id"},
            )
        )

    with pytest.raises(ValueError, match="unsupported calculation arg"):
        _v2_envelope_result(value_labels=(valid,), invocation_args={"section_key": "public_market_context"})

    with pytest.raises(ValueError, match="scope_category must be one"):
        ToolRequest(
            tool_name="calc_exposure_delta",
            requesting_role="risk_management_agent",
            args={"scope_category": "industry:Semiconductors"},
        )

    for key, value in (
        ("symbol_or_underlying", "XYZ"),
        ("section_key", "public_market_context"),
        ("role_key", "news_analyst"),
    ):
        with pytest.raises(ValueError, match="unsupported calculation arg"):
            ToolRequest(
                tool_name="calc_exposure_delta",
                requesting_role="risk_management_agent",
                args={key: value},
            )


def _policy_scoped_freshness_evidence():
    evidence = _public_calculation_evidence(
        include_eod=True,
        include_statement_prior=True,
        include_macro_prior=True,
    )
    assert evidence.public_evidence is not None
    public_evidence = evidence.public_evidence
    return evidence.model_copy(
        update={
            "economic_awareness_snapshot": evidence.economic_awareness_snapshot.model_copy(
                update={"caveat_codes": (POLICY_SCOPE_NOT_REVIEWED_CAVEAT,)}
            ),
            "market_mood_snapshot": evidence.market_mood_snapshot.model_copy(
                update={"caveat_codes": (POLICY_SCOPE_NOT_REVIEWED_CAVEAT,)}
            ),
            "public_evidence": public_evidence.model_copy(
                update={
                    "public_news_snapshot": public_evidence.public_news_snapshot.model_copy(
                        update={"caveat_codes": (POLICY_SCOPE_NOT_REVIEWED_CAVEAT,)}
                    )
                }
            ),
        }
    )


def test_p36_freshness_inventory_emits_one_marker_backed_dominant_limitation_per_role() -> None:
    evidence = _policy_scoped_freshness_evidence()

    for role in (
        "risk_management_agent",
        "technical_analyst",
        "fundamentals_analyst",
        "news_analyst",
    ):
        result = execute_tool_request(
            ToolRequest(tool_name="calc_freshness_inventory", requesting_role=role),
            evidence=evidence,
        )
        dominant = tuple(
            row for row in result.summary_payload["value_labels"] if row["fact_key"] == "dominant_limitation"
        )
        assert len(dominant) == 1
        assert "public news snapshot" not in dominant[0]["value_label"].lower()
        assert "market mood snapshot" not in dominant[0]["value_label"].lower()


def test_p36_freshness_dominance_uses_explicit_materiality_and_marker_removal_changes_scope(monkeypatch) -> None:
    evidence = _policy_scoped_freshness_evidence()
    assert evidence.economic_awareness_snapshot is not None
    unmarked_economic = evidence.economic_awareness_snapshot.model_copy(update={"caveat_codes": ()})
    unmarked = evidence.model_copy(update={"economic_awareness_snapshot": unmarked_economic})
    news = execute_tool_request(
        ToolRequest(tool_name="calc_freshness_inventory", requesting_role="news_analyst"),
        evidence=unmarked,
    )
    dominant_news = next(
        row["value_label"] for row in news.summary_payload["value_labels"] if row["fact_key"] == "dominant_limitation"
    )
    assert dominant_news == "FRED macro calendar metadata was not reviewed for this report."

    company = unmarked.public_evidence.public_company_profile.model_copy(
        update={"availability": "not_reviewed", "freshness_category": "not_reviewed", "facts": ()}
    )
    fundamentals = unmarked.public_evidence.public_fundamentals_snapshot.model_copy(
        update={"availability": "not_reviewed", "freshness_category": "not_reviewed", "facts": ()}
    )
    reordered = unmarked.public_evidence.model_copy(
        update={"public_company_profile": company, "public_fundamentals_snapshot": fundamentals}
    )
    reordered_evidence = unmarked.model_copy(update={"public_evidence": reordered})
    monkeypatch.setitem(
        calculation_tools._PUBLIC_FRESHNESS_SECTION_BY_ROLE,
        "fundamentals_analyst",
        ("public_events_calendar", "public_company_profile", "public_fundamentals_snapshot"),
    )
    fundamentals_result = execute_tool_request(
        ToolRequest(tool_name="calc_freshness_inventory", requesting_role="fundamentals_analyst"),
        evidence=reordered_evidence,
    )
    dominant_fundamentals = next(
        row["value_label"]
        for row in fundamentals_result.summary_payload["value_labels"]
        if row["fact_key"] == "dominant_limitation"
    )
    assert dominant_fundamentals == "public fundamentals snapshot was not reviewed for this report."
    assert display_label_for_section("public_news_snapshot") == "public news snapshot"
    assert display_label_for_section("market_mood_snapshot") == "Market Mood snapshot"
    assert display_label_for_code(POLICY_SCOPE_NOT_REVIEWED_CAVEAT) == (
        "Public news and Market Mood are not sourced for this report."
    )


def test_p36_freshness_inventory_preserves_pm_rows_without_new_dominant_key() -> None:
    evidence = _public_calculation_evidence(include_eod=True)
    result = execute_tool_request(
        ToolRequest(tool_name="calc_freshness_inventory", requesting_role="portfolio_manager_agent"),
        evidence=evidence,
    )

    actual_rows = [
        row["value_label"]
        for row in result.summary_payload["value_labels"]
        if row["fact_key"] == "freshness_inventory_item"
    ]
    expected_rows = []
    for key in calculation_tools._PUBLIC_FRESHNESS_SECTION_BY_ROLE["portfolio_manager_agent"]:
        section = calculation_tools._evidence_section(evidence, key)
        if section is not None:
            expected_rows.append(f"{section.section_label}: {getattr(section, 'freshness_label', 'not reviewed')}")

    assert actual_rows == expected_rows
    assert all(row["fact_key"] != "dominant_limitation" for row in result.summary_payload["value_labels"])


def test_p36_freshness_fresh_without_observation_date_degrades_to_unknown() -> None:
    evidence = _public_calculation_evidence()
    assert evidence.public_evidence is not None
    public_evidence = evidence.public_evidence
    public_evidence = public_evidence.model_copy(
        update={
            key: getattr(public_evidence, key).model_copy(update={"as_of": None})
            for key in (
                "public_company_profile",
                "public_fundamentals_snapshot",
                "public_events_calendar",
            )
        }
    )
    evidence = evidence.model_copy(
        update={
            "source_snapshot": evidence.source_snapshot.model_copy(
                update={"generated_at": datetime(2030, 1, 1, tzinfo=UTC)}
            ),
            "public_evidence": public_evidence,
        }
    )

    result = execute_tool_request(
        ToolRequest(tool_name="calc_freshness_inventory", requesting_role="fundamentals_analyst"),
        evidence=evidence,
    )
    dominant = next(
        row["value_label"] for row in result.summary_payload["value_labels"] if row["fact_key"] == "dominant_limitation"
    )

    assert "an unknown date" in dominant
    assert "categorized unknown" in dominant
    assert "All reviewed public lanes" not in dominant
    assert "2030-01-01" not in dominant


def test_p36_freshness_inventory_excludes_not_applicable_without_name_rules() -> None:
    evidence = _public_calculation_evidence()
    assert evidence.public_evidence is not None
    public_evidence = evidence.public_evidence.model_copy(
        update={
            "public_fundamentals_snapshot": evidence.public_evidence.public_fundamentals_snapshot.model_copy(
                update={"availability": "not_applicable"}
            )
        }
    )
    result = execute_tool_request(
        ToolRequest(tool_name="calc_freshness_inventory", requesting_role="fundamentals_analyst"),
        evidence=evidence.model_copy(update={"public_evidence": public_evidence}),
    )

    assert all(
        "public fundamentals snapshot" not in row["value_label"].lower()
        for row in result.summary_payload["value_labels"]
        if row["fact_key"] == "freshness_inventory_item"
    )


def test_p36_freshness_dominance_ranking_matrix() -> None:
    def section(key: str, availability: str) -> SimpleNamespace:
        return SimpleNamespace(section_key=key, availability=availability)

    def dominant(rows: tuple[tuple[int, int, str, str, str, date | None], ...]) -> str:
        return calculation_tools._dominant_freshness_statement(
            requesting_role="fundamentals_analyst",
            sections=tuple(
                (tier, tuple_index, freshness, section(key, availability), observation_date)
                for tier, tuple_index, freshness, key, availability, observation_date in rows
            ),
        )

    assert dominant(((1, 0, "not_reviewed", "public_company_profile", "not_reviewed", None),)) == (
        "public company profile was not reviewed for this report."
    )
    assert dominant(((1, 0, "not_available", "public_company_profile", "not_available", None),)) == (
        "public company profile could not be supplied by its source for this report."
    )
    assert dominant(((2, 0, "unknown", "public_company_profile", "limited", date(2026, 1, 1)),)) == (
        "public company profile was reviewed with incomplete coverage."
    )
    assert "categorized stale" in dominant(
        (
            (3, 0, "eod_only", "public_company_profile", "available", date(2024, 1, 1)),
            (3, 1, "stale", "public_fundamentals_snapshot", "available", date(2026, 1, 1)),
        )
    )
    assert "public company profile" in dominant(
        (
            (3, 0, "stale", "public_company_profile", "available", date(2024, 1, 1)),
            (3, 1, "stale", "public_fundamentals_snapshot", "available", date(2025, 1, 1)),
        )
    )
    assert "public fundamentals snapshot" in dominant(
        (
            (3, 1, "stale", "public_fundamentals_snapshot", "available", date(2025, 1, 1)),
            (3, 0, "stale", "public_company_profile", "available", date(2025, 1, 1)),
        )
    )
    assert dominant(
        (
            (4, 0, "fresh", "public_company_profile", "available", date(2026, 1, 1)),
            (4, 1, "fresh", "public_fundamentals_snapshot", "available", date(2025, 1, 1)),
        )
    ) == "All reviewed public lanes for this section were available, with the oldest observation dated 2025-01-01."


def test_p36_freshness_tier3_order_is_exact() -> None:
    assert tuple(calculation_tools._FRESHNESS_SEVERITY_ORDER) == (
        "error",
        "unavailable",
        "manual",
        "unknown",
        "stale",
        "delayed",
        "eod_only",
    )
    assert calculation_tools._FRESHNESS_SEVERITY_ORDER == {
        "error": 0,
        "unavailable": 1,
        "manual": 2,
        "unknown": 3,
        "stale": 4,
        "delayed": 5,
        "eod_only": 6,
    }


@pytest.mark.parametrize(
    ("earlier_category", "later_category"),
    tuple(
        zip(
            ("error", "unavailable", "manual", "unknown", "stale", "delayed"),
            ("unavailable", "manual", "unknown", "stale", "delayed", "eod_only"),
        )
    ),
)
def test_p36_freshness_adjacent_tier3_category_order_drives_selection(
    earlier_category: str,
    later_category: str,
) -> None:
    statement = calculation_tools._dominant_freshness_statement(
        requesting_role="fundamentals_analyst",
        sections=(
            (
                3,
                1,
                earlier_category,
                SimpleNamespace(section_key="public_company_profile", availability="available"),
                date(2026, 1, 1),
            ),
            (
                3,
                0,
                later_category,
                SimpleNamespace(section_key="public_fundamentals_snapshot", availability="available"),
                date(2026, 1, 1),
            ),
        ),
    )

    assert statement.startswith("public company profile is the oldest input")


def test_p36_freshness_materiality_completeness_fails_closed(monkeypatch) -> None:
    """BEHAVIOURAL: withhold the claim, not the report.

    This asserted that an uncovered rankable section aborts the calculation. The
    reviewed ruling replaced that: ranking over a set that quietly excludes an
    unranked section can name the WRONG dominant limitation -- a label asserting
    more than the system knows -- so silent degradation is not permitted; but
    aborting the whole report to avoid one missing sentence fails the reader harder
    than the missing sentence does. The dominant-limitation statement alone is
    withheld and the rest of the inventory renders.

    Fail-closed is unchanged in substance. It moved from "raise" to "make no claim
    you cannot establish", which is the stricter half of it.

    The config half is caught earlier: _validate_dominant_limitation_materiality_
    coverage runs at import and requires every role's order to cover the CLOSED
    public vocabulary, so this path can only be reached through an open private
    section key. The monkeypatch below supplies exactly that.
    """

    evidence = _public_calculation_evidence(include_macro_prior=True)
    monkeypatch.setitem(
        calculation_tools._PUBLIC_FRESHNESS_SECTION_BY_ROLE,
        "fundamentals_analyst",
        calculation_tools._PUBLIC_FRESHNESS_SECTION_BY_ROLE["fundamentals_analyst"]
        + ("fred_macro_series_snapshot",),
    )
    monkeypatch.setitem(
        calculation_tools._DOMINANT_LIMITATION_MATERIALITY_BY_ROLE,
        "fundamentals_analyst",
        ("public_company_profile",),
    )

    result = execute_tool_request(
        ToolRequest(tool_name="calc_freshness_inventory", requesting_role="fundamentals_analyst"),
        evidence=evidence,
    )

    fact_keys = {row["fact_key"] for row in result.summary_payload.get("value_labels") or ()}
    # The unestablishable claim is absent; every other inventory row still renders.
    assert "dominant_limitation" not in fact_keys
    assert fact_keys, "the whole inventory was withheld, not just the claim"


def test_p36_c12_uses_structured_statement_periods_not_display_labels() -> None:
    evidence = _public_calculation_evidence(
        include_eod=True,
        include_statement_prior=True,
        include_macro_prior=True,
    )
    assert evidence.public_evidence is not None
    fundamentals = evidence.public_evidence.public_fundamentals_snapshot
    opaque_display_facts = tuple(
        fact.model_copy(update={"as_of_label": "legacy display label without a date"})
        for fact in fundamentals.facts
    )
    changed_evidence = evidence.model_copy(
        update={
            "public_evidence": evidence.public_evidence.model_copy(
                update={"public_fundamentals_snapshot": fundamentals.model_copy(update={"facts": opaque_display_facts})}
            )
        }
    )

    result = execute_tool_request(
        ToolRequest(tool_name="calc_period_change", requesting_role="fundamentals_analyst"),
        evidence=changed_evidence,
        registry=default_tool_registry(),
    )

    assert result.summary_payload["outcome"] == "available"
    assert result.summary_payload["as_of_labels"] == (
        "Fiscal period end: 2026-03-31; period type: annual",
        "Fiscal period end: 2025-03-31; period type: annual",
    )


def test_p36_c12_refuses_mixed_flow_period_types() -> None:
    evidence = _public_calculation_evidence(
        include_eod=True,
        include_statement_prior=True,
        include_macro_prior=True,
    )
    assert evidence.public_evidence is not None
    fundamentals = evidence.public_evidence.public_fundamentals_snapshot
    mixed_facts = tuple(
        fact.model_copy(
            update={
                "statement_period": SavedStatementPeriodRead(
                    statement_group="income_statement",
                    measure_kind="flow",
                    fiscal_period_end=date(2025, 3, 31),
                    period_type="quarter",
                )
            }
        )
        if fact.fact_key == "income_statement_revenue" and fact.value_label == "160 USD"
        else fact
        for fact in fundamentals.facts
    )
    changed_evidence = evidence.model_copy(
        update={
            "public_evidence": evidence.public_evidence.model_copy(
                update={"public_fundamentals_snapshot": fundamentals.model_copy(update={"facts": mixed_facts})}
            )
        }
    )

    result = execute_tool_request(
        ToolRequest(tool_name="calc_period_change", requesting_role="fundamentals_analyst"),
        evidence=changed_evidence,
        registry=default_tool_registry(),
    )

    assert result.summary_payload["outcome"] == "unable_to_verify"
    assert "period_comparison_not_available" in result.summary_payload["caveats"]


def test_p36_c12_refuses_other_flow_periods_even_when_their_type_matches() -> None:
    evidence = _public_calculation_evidence(
        include_eod=True,
        include_statement_prior=True,
        include_macro_prior=True,
    )
    assert evidence.public_evidence is not None
    fundamentals = evidence.public_evidence.public_fundamentals_snapshot
    other_facts = tuple(
        fact.model_copy(
            update={
                "statement_period": SavedStatementPeriodRead(
                    statement_group="income_statement",
                    measure_kind="flow",
                    fiscal_period_end=(date(2026, 3, 31) if fact.value_label == "200 USD" else date(2025, 3, 31)),
                    period_type="other",
                )
            }
        )
        if fact.fact_key == "income_statement_revenue"
        else fact
        for fact in fundamentals.facts
    )
    changed_evidence = evidence.model_copy(
        update={
            "public_evidence": evidence.public_evidence.model_copy(
                update={"public_fundamentals_snapshot": fundamentals.model_copy(update={"facts": other_facts})}
            )
        }
    )

    result = execute_tool_request(
        ToolRequest(tool_name="calc_period_change", requesting_role="fundamentals_analyst"),
        evidence=changed_evidence,
        registry=default_tool_registry(),
    )

    assert result.summary_payload["outcome"] == "unable_to_verify"
    assert "period_comparison_not_available" in result.summary_payload["caveats"]


def test_p36_n3d2_renders_frozen_statement_periods_and_c12_change() -> None:
    evidence = _public_calculation_evidence(include_statement_prior=True)
    assert evidence.public_evidence is not None
    section = evidence.public_evidence.public_fundamentals_snapshot
    c12 = execute_tool_request(
        ToolRequest(tool_name="calc_period_change", requesting_role="fundamentals_analyst"),
        evidence=evidence,
        registry=default_tool_registry(),
    )

    markdown = compose_fundamentals_period_floor(section, frozen_period_change=c12)

    assert markdown.startswith("#### Company context\n\n##### Reporting period ended March 31, 2026")
    assert "Income statement — for the fiscal year ended March 31, 2026" in markdown
    assert "Cash flow statement — for the fiscal year ended March 31, 2026" in markdown
    assert "Balance sheet — as of March 31, 2026" in markdown
    assert "| Statement item | Value |" in markdown
    assert "| Income statement: Revenue | 200 USD |" in markdown
    assert "Income statement: Revenue change vs the fiscal year ended March 31, 2025: 25.0 percent" in markdown
    assert markdown.count("##### Reporting period ended") == 2
    assert "Company statement facts: newest period covered is the fiscal year ended March 31, 2026" in markdown
    assert "Retrieved from FMP normalized reported statement facts on June 1, 2026 (UTC)." in markdown
    assert "10-Q" not in markdown and "10-K" not in markdown
    assert "Some flow statement figures were not reviewed" not in markdown


def test_p36_n3d2_mixed_periods_and_unavailable_flow_length_are_honest_once() -> None:
    evidence = _public_calculation_evidence()
    assert evidence.public_evidence is not None
    section = evidence.public_evidence.public_fundamentals_snapshot
    facts = tuple(
        fact.model_copy(
            update={
                "statement_period": SavedStatementPeriodRead(
                    statement_group="income_statement",
                    measure_kind="flow",
                    fiscal_period_end=date(2026, 3, 31),
                    period_type="quarter",
                )
            }
        )
        if fact.fact_key == "income_statement_gross_profit"
        else fact.model_copy(
            update={
                "statement_period": SavedStatementPeriodRead(
                    statement_group="cash_flow",
                    measure_kind="flow",
                    fiscal_period_end=date(2026, 3, 31),
                    period_type="other",
                )
            }
        )
        if fact.fact_key == "cash_flow_free_cash_flow"
        else fact
        for fact in section.facts
    )
    mixed = section.model_copy(
        update={
            "facts": facts,
            "caveat_codes": (*section.caveat_codes, "fundamentals_period_length_not_established"),
        }
    )

    markdown = compose_fundamentals_period_floor(mixed)

    assert markdown.count("##### Reporting period ended March 31, 2026") == 1
    assert "Income statement — for the fiscal year ended March 31, 2026" in markdown
    assert "Income statement — for the three months ended March 31, 2026" in markdown
    assert "Cash flow statement" not in markdown
    assert markdown.count("Some flow statement figures were not reviewed: the reporting period length could not be established.") == 1
    assert "newest period covered is the reporting period ended March 31, 2026" in markdown

    caveat_only = section.model_copy(
        update={"caveat_codes": (*section.caveat_codes, "fundamentals_period_length_not_established")}
    )
    caveat_only_markdown = compose_fundamentals_period_floor(caveat_only)
    assert caveat_only_markdown.count(
        "Some flow statement figures were not reviewed: the reporting period length could not be established."
    ) == 1
    assert "Cash flow statement — for the fiscal year ended March 31, 2026" in caveat_only_markdown


def test_p36_n3d2_renders_the_frozen_c12_refusal_without_a_change_row() -> None:
    evidence = _public_calculation_evidence()
    assert evidence.public_evidence is not None
    c12 = execute_tool_request(
        ToolRequest(tool_name="calc_period_change", requesting_role="fundamentals_analyst"),
        evidence=evidence,
        registry=default_tool_registry(),
    )

    markdown = compose_fundamentals_period_floor(
        evidence.public_evidence.public_fundamentals_snapshot,
        frozen_period_change=c12,
    )

    assert "change vs" not in markdown
    assert "Period-over-period change was not computed: no comparable prior period of the same length was established." in markdown


def test_p36_n3d2_withholds_unstructured_periods_and_preserves_filing_retrieval_gaps() -> None:
    evidence = _public_calculation_evidence()
    assert evidence.public_evidence is not None
    section = evidence.public_evidence.public_fundamentals_snapshot
    withheld = section.model_copy(
        update={
            "caveat_codes": (*section.caveat_codes, "fundamentals_period_end_not_established"),
        }
    )
    assert compose_fundamentals_period_floor(withheld) == (
        "Company statement facts were not reviewed: the reporting period for the saved figures "
        "could not be established from the saved evidence."
    )

    filing_gap = section.model_copy(
        update={
            "facts": tuple(
                fact.model_copy(
                    update={
                        "statement_period": fact.statement_period.model_copy(update={"filing_date": None})
                        if fact.statement_period is not None
                        else None,
                    }
                )
                for fact in section.facts
            ),
            "collected_at": None,
        }
    )
    markdown = compose_fundamentals_period_floor(filing_gap)
    assert "Filing dates were not disclosed for one or more periods." in markdown
    assert "Retrieval time was not disclosed in the saved evidence." in markdown
    assert "report date" not in markdown.lower()


def test_p36_n3d2_uses_frozen_c12_and_readback_never_recomputes(monkeypatch) -> None:
    evidence = _public_calculation_evidence(include_statement_prior=True)
    assert evidence.public_evidence is not None
    c12 = execute_tool_request(
        ToolRequest(tool_name="calc_period_change", requesting_role="fundamentals_analyst"),
        evidence=evidence,
        registry=default_tool_registry(),
    )
    frozen_markdown = compose_fundamentals_period_floor(
        evidence.public_evidence.public_fundamentals_snapshot,
        frozen_period_change=c12,
    )
    saved_role = SavedAgentTeamRoleSummaryRead(
        role_name="fundamentals_analyst",
        display_name="Fundamentals Analyst",
        role_status="completed",
        provider_status="ok",
        summary_markdown=frozen_markdown,
        evidence_references=("public_fundamentals_snapshot",),
        warning_codes=(),
    )

    def _must_not_recompute(*args, **kwargs):
        raise AssertionError("readback must not invoke C12")

    monkeypatch.setattr("app.services.agent_team.tools.calculations._calc_period_change", _must_not_recompute)
    projection = _render_frozen_role_section(saved_role)

    assert "Income statement: Revenue change vs the fiscal year ended March 31, 2025: 25.0 percent" in projection
    assert projection == f"## Analysis\n\n{frozen_markdown}"


def test_p36_n3d2_wires_the_frozen_floor_into_the_fundamentals_summary() -> None:
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(),
        report_generated_at=datetime(2026, 7, 22, tzinfo=UTC),
    )
    fundamentals = next(role for role in summary.role_summaries if role.role_name == "fundamentals_analyst")

    assert fundamentals.summary_markdown is not None
    assert fundamentals.summary_markdown.startswith("#### Company context")
    assert "Balance sheet — as of March 31, 2026" in fundamentals.summary_markdown
    assert fundamentals.live_report_markdown is None


def test_p36_eod_window_is_frozen_before_deterministic_composition_and_readback() -> None:
    client = _FrozenOnlyEodClient()
    context = market_context_execution_context_for_client(
        client,
        collected_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    section = FmpEodHistorySnapshotProvider(
        policy=MarketContextPolicy(mode="live"),
        context=context,
    ).section("XYZ")
    assert client.calls == 1

    evidence = _public_calculation_evidence(include_statement_prior=True, include_macro_prior=True)
    assert evidence.public_evidence is not None
    frozen_evidence = evidence.model_copy(
        update={"public_evidence": evidence.public_evidence.model_copy(update={"public_market_context": section})}
    )
    check = build_deterministic_standalone_summary_check(frozen_evidence)
    frozen = freeze_deterministic_standalone_summary_check(
        check,
        frozen_at=datetime(2026, 7, 12, tzinfo=UTC),
    )

    assert client.calls == 1
    assert frozen.provider_runs == ()
    assert all(result.summary_payload["outcome"] == "available" for result in check.calculation_results[5:10])
    restored = SavedToolMediatedRunArtifactRead.model_validate(frozen.model_dump(mode="json"))
    assert restored.model_dump(mode="json") == frozen.model_dump(mode="json")
    assert client.calls == 1


def test_p36_calculation_display_labels_render_approved_labels_or_a_safe_fallback() -> None:
    from app.services.agent_team.orchestration.deterministic_standalone import _render_values

    rendered = _render_values(
        (
            {"fact_key": "gross_margin_percent", "value_label": "50.0 percent", "unit_label": "percent"},
            {"fact_key": "unapproved_storage_key", "value_label": "synthetic", "unit_label": "label"},
        )
    )
    assert "gross margin" in rendered
    assert "unapproved_storage_key" not in rendered
    assert UNKNOWN_DISPLAY_LABEL in rendered


def test_p36_freeze_cannot_mix_v2_and_v3_contracts() -> None:
    evidence = _calculation_evidence()
    frozen = freeze_deterministic_standalone_summary_check(
        build_deterministic_standalone_summary_check(evidence),
        frozen_at=datetime(2026, 7, 12, tzinfo=UTC),
    )
    mixed = frozen.model_dump(mode="python")
    mixed["artifact_schema_version"] = V2_ARTIFACT_SCHEMA_VERSION

    with pytest.raises(ValueError, match="v3 gate contract"):
        SavedToolMediatedRunArtifactRead.model_validate(mixed)

    legacy_summary = build_tool_mediated_agent_team_summary(
        evidence,
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
    )
    assert legacy_summary.tool_run_artifact is not None
    # CONTRACT-SHAPE: DFIG section 4 freezes the v2 calculation prefix into every
    # non-legacy artifact, so this summary now carries p36 calculation results and
    # v3_value_gates.py:428 classifies it v3. The variable name predates the
    # prefix; what this test still proves is the assertion above -- a MIXED
    # artifact (v2 schema version plus p36 calculations) is rejected outright.
    assert frozen_artifact_gate_version(legacy_summary.tool_run_artifact) == "v3"


def test_p36_v1_role_prompt_artifacts_remain_on_the_v3_gate_path() -> None:
    artifact = SimpleNamespace(
        artifact_schema_version="p36_tool_run_freeze_v1",
        tool_results=(),
        provider_runs=(SimpleNamespace(prompt_version="p36-role-analysis-v1"),),
    )

    assert frozen_artifact_gate_version(artifact) == "v3"


def test_p36_readback_revalidates_the_frozen_calculation_envelope_shape() -> None:
    frozen = freeze_deterministic_standalone_summary_check(
        build_deterministic_standalone_summary_check(_calculation_evidence()),
        frozen_at=datetime(2026, 7, 12, tzinfo=UTC),
    )
    poisoned = frozen.model_dump(mode="python")
    first_result = dict(poisoned["tool_results"][0])
    malformed_payload = dict(first_result["summary_payload"])
    malformed_payload["unreviewed_input"] = "synthetic"
    first_result["summary_payload"] = malformed_payload
    poisoned["tool_results"] = (first_result, *poisoned["tool_results"][1:])

    with pytest.raises(ValueError, match="approved envelope keys"):
        SavedToolMediatedRunArtifactRead.model_validate(poisoned)


def test_p36_v3_freeze_drops_an_entire_live_section_for_unmatched_numeric_prose() -> None:
    frozen = freeze_deterministic_standalone_summary_check(
        build_deterministic_standalone_summary_check(_calculation_evidence()),
        frozen_at=datetime(2026, 7, 12, tzinfo=UTC),
    )
    poisoned = frozen.model_dump(mode="python")
    poisoned["audited_findings"] = (
        {
            "role_name": "risk_management_agent",
            "role_status": "completed",
            "findings": (),
            "warning_codes": (),
            "live_report_markdown": "The frozen calculation lists 1000001 dollars.",
        },
    )

    with pytest.raises(ValueError, match="numeric_provenance_blocked"):
        SavedToolMediatedRunArtifactRead.model_validate(poisoned)


def test_p36_v3_provenance_does_not_borrow_a_value_from_another_role() -> None:
    frozen = freeze_deterministic_standalone_summary_check(
        build_deterministic_standalone_summary_check(_calculation_evidence()),
        frozen_at=datetime(2026, 7, 12, tzinfo=UTC),
    )
    poisoned = frozen.model_dump(mode="python")
    tool_results = [dict(item) for item in poisoned["tool_results"]]
    cash_result = next(item for item in tool_results if item["tool_name"] == "calc_cash_impact")
    cash_result["role_name"] = "portfolio_manager_agent"
    payload = dict(cash_result["summary_payload"])
    labels = [dict(label) for label in payload["value_labels"]]
    labels[0]["value_label"] = "1000001 dollars"
    payload["value_labels"] = tuple(labels)
    cash_result["summary_payload"] = payload
    poisoned["tool_results"] = tuple(tool_results)
    poisoned["audited_findings"] = (
        {
            "role_name": "risk_management_agent",
            "role_status": "completed",
            "findings": (),
            "warning_codes": (),
            "live_report_markdown": "The frozen calculation lists 1000001 dollars.",
        },
    )

    with pytest.raises(ValueError, match="numeric_provenance_blocked"):
        SavedToolMediatedRunArtifactRead.model_validate(poisoned)


def test_p36_v3_frozen_role_text_allows_topic_vocabulary_but_blocks_compound_private_tokens() -> None:
    """Subject: the private-token scanner. Vehicle: the role whose text the generic
    value-bearing validator actually owns.

    This used risk_management_agent, which worked only because the risk branch was
    gated on a live risk run at the CURRENT prompt version -- a deterministic
    artifact has no provider runs, so its risk text fell through to the generic
    validator. Selecting risk by role closed that fallthrough, and the risk section
    contract cannot be satisfied by a deterministic artifact at all: a valid risk
    section fails numeric_provenance against v1 standalone results.

    Public roles never had that fallthrough either -- a technical one-liner on a
    deterministic artifact was already rejected. portfolio_manager_agent is the
    remaining role the generic validator owns, so the two assertions below are
    unchanged and now run against the validator they were always about.
    """

    frozen = freeze_deterministic_standalone_summary_check(
        build_deterministic_standalone_summary_check(_calculation_evidence()),
        frozen_at=datetime(2026, 7, 12, tzinfo=UTC),
    )
    vocabulary_only = frozen.model_dump(mode="python")
    vocabulary_only["audited_findings"] = (
        {
            "role_name": "portfolio_manager_agent",
            "role_status": "completed",
            "findings": (),
            "warning_codes": (),
            "live_report_markdown": (
                "The saved portfolio cash, holdings, positions, and exposure remain review context."
            ),
        },
    )
    SavedToolMediatedRunArtifactRead.model_validate(vocabulary_only)

    compound_token = frozen.model_dump(mode="python")
    compound_token["audited_findings"] = (
        {
            "role_name": "portfolio_manager_agent",
            "role_status": "completed",
            "findings": (),
            "warning_codes": (),
            "live_report_markdown": "The cash_balance field was present in saved context.",
        },
    )
    with pytest.raises(ValueError, match="identifier_privacy_blocked"):
        SavedToolMediatedRunArtifactRead.model_validate(compound_token)


@pytest.mark.parametrize("topic", tuple(sorted(P36_F6_VOCABULARY_ONLY_TOKENS)))
@pytest.mark.parametrize(
    "role_name",
    ("risk_management_agent", "technical_analyst", "fundamentals_analyst", "news_analyst"),
)
def test_p36_f6_vocabulary_import_does_not_change_numeric_or_identifier_gate_outcomes(
    role_name: str,
    topic: str,
) -> None:
    sentence = f"The {topic} 48213 was reviewed in the saved evidence."
    expected = IDENTIFIER_PRIVACY_FLAG if topic == "account" else NUMERIC_PROVENANCE_FLAG
    if role_name == "risk_management_agent":
        assert validate_p36_risk_analysis_section(
            markdown=f"{_p36_risk_section(include_values=True)}\n\n{sentence}",
            role_results=_p36_risk_gate_results(),
        ) == expected
        return
    assert validate_p36_public_analysis_section(
        role_name=role_name,
        markdown=f"{_p36_public_section(role_name)}\n\n{sentence}",
        role_results=_p36_public_role_results()[role_name],
    ) == expected


# --- risk is unreachable on today's evidence; the risk LOOP is not ----------
#
# No brokerage result carries a genuine observation date (P36-RISK-ASOF-2 is
# BLOCKED for exactly that reason), so no required risk function has a dated
# anchor, the run-owned basis is empty, and the risk loop terminates no_evidence
# BEFORE its first provider call. That is the current contract, and it is pinned
# permanently by test_p36_risk_makes_no_provider_call_on_current_evidence.
#
# The loop is not dead code. An approved observation-date carrier makes the basis
# eligible and the loop reachable again, so its bounded mechanics stay under test
# through the SYNTHETIC FUTURE-CONTRACT fixture below.
#
# Tests whose subject is GENERIC analyst behaviour -- note parsing, re-asks,
# provider health, attempt bookkeeping -- take a dispatching public analyst as
# their vehicle instead. The subject is unchanged; only the role that can still
# reach it is.
DISPATCHING_ROLE = "technical_analyst"
P36_ANALYST_LOOP_TOOL_IDS: dict[str, tuple[str, ...]] = {
    "risk_management_agent": ("C1", "C2", "C3", "C15"),
    "technical_analyst": ("C6", "C7", "C8", "C9", "C10", "C15"),
    "fundamentals_analyst": ("C11", "C12", "C15"),
    "news_analyst": ("C13", "C14", "C15"),
}

# SYNTHETIC. This date represents the FUTURE approved broker-observation-date
# contract. It is not a claim that current broker evidence carries an observation
# date -- it does not, which is precisely why risk is unreachable today. Only the
# date is synthetic: the prefix is built by the production builder from the same
# frozen evidence, the run is the ordinary run with the registrar active, and the
# artifact indices and basis construction are the ordinary ones.
P36_FUTURE_BROKER_OBSERVATION_AT = datetime(2026, 7, 10, tzinfo=UTC)
# C1-C3. Risk's three portfolio-derived calculations are the ones an approved
# observation-date carrier would date. C15 is deliberately NOT stamped: its date
# comes from section observation dates, a different mechanism this fixture does
# not stand in for.
P36_FUTURE_DATED_RISK_TOOLS = (
    "calc_exposure_delta",
    "calc_concentration_metrics",
    "calc_cash_impact",
)


def _p36_future_dated_risk_prefix(evidence, *, registry=None):
    """The production prefix with risk C1-C3 carrying the future observation date."""

    from app.services.agent_team.orchestration.calculation_prefix import (
        build_p36_calculation_prefix,
    )

    prefix = build_p36_calculation_prefix(evidence, registry=registry)
    dated = tuple(
        replace(result, as_of=P36_FUTURE_BROKER_OBSERVATION_AT)
        if result.role_name == "risk_management_agent"
        and result.tool_name in P36_FUTURE_DATED_RISK_TOOLS
        and result.as_of is None
        else result
        for result in prefix
    )
    # Non-vacuity: if the reviewed manifest ever stops producing these three, the
    # fixture must fail loudly rather than quietly hand back an undated prefix and
    # let every risk mechanics test pass for the wrong reason.
    stamped = {
        result.tool_name
        for result in dated
        if result.as_of == P36_FUTURE_BROKER_OBSERVATION_AT
        and result.role_name == "risk_management_agent"
    }
    assert stamped == set(P36_FUTURE_DATED_RISK_TOOLS), stamped
    return dated


@pytest.fixture
def p36_future_dated_risk(monkeypatch):
    """Serve the risk loop the future contract's dated C1-C3 through the real path.

    Substituted at the seam the future contract would actually change -- where the
    run's prefix comes from -- so the loop, the registrar, the offer seam, the
    basis builder and the whole composition path run exactly as in production.
    """

    monkeypatch.setattr(runner, "build_p36_calculation_prefix", _p36_future_dated_risk_prefix)


def _p36_bystander_content(request, turns: int) -> str:
    """A bystander role's turn on a shared lane: fetch first, then a clean note.

    The public lane runs three analysts through one provider. A fixture whose
    subject is ONE role answers the other two healthily so the run still composes
    normally instead of collapsing three roles into the same synthetic failure.
    """

    if turns == 1:
        return json.dumps(
            {
                "tool_requests": [
                    {"tool_id": tool_id, "args": {}}
                    for tool_id in P36_ANALYST_LOOP_TOOL_IDS[request.role_name]
                ]
            }
        )
    return json.dumps(_p36_k3_note())


def _p36_calls_for(provider, role_name: str = DISPATCHING_ROLE) -> list:
    """This role's provider calls.

    The public lane runs three analysts through one provider, so a bare len() over
    every call would count two other roles' turns into an assertion about one.
    """

    return [request for request in provider.calls if request.role_name == role_name]


def _p36_public_lane_summary(provider, *, report_generated_at, evidence=None):
    """One ordinary public-lane run: the vehicle for generic analyst behaviour."""

    return build_tool_mediated_agent_team_summary(
        evidence if evidence is not None else _public_calculation_evidence(include_eod=True),
        report_generated_at=report_generated_at,
        llm_provider=provider,
        p36_public_live_enabled=True,
    )


def _p36_role_summary(summary, role_name: str = DISPATCHING_ROLE):
    return next(item for item in summary.role_summaries if item.role_name == role_name)


class _P36RiskLoopProvider:
    provider_name = "p36-risk-loop-fake"
    model = "p36-risk-loop-model"

    def __init__(
        self,
        *,
        invalid_requests: bool = False,
        include_values: bool = False,
        request_forever: bool = False,
        truncate: bool = False,
        mutated_numeric: bool = False,
        malformed: bool = False,
        excessive_requests: bool = False,
        execution_phrase: bool = False,
        note_override: dict[str, list[str]] | None = None,
        note_sequence: tuple[str, ...] = (),
        attach_fact_references: bool = False,
        skip_initial_fetch: bool = False,
        role_name: str = "risk_management_agent",
    ) -> None:
        self.calls = []
        # WHICH role this fixture's behaviour under test belongs to. Every other
        # role on the same lane is answered healthily, so a run driven for one
        # analyst still composes normally instead of collapsing three roles into
        # the same synthetic failure.
        self.role_name = role_name
        self.invalid_requests = invalid_requests
        self.include_values = include_values
        self.request_forever = request_forever
        self.truncate = truncate
        self.mutated_numeric = mutated_numeric
        self.malformed = malformed
        self.excessive_requests = excessive_requests
        self.execution_phrase = execution_phrase
        self.note_override = note_override
        self.note_sequence = list(note_sequence)
        self.attach_fact_references = attach_fact_references
        self.skip_initial_fetch = skip_initial_fetch

    def _tool_request_content(self, role_name: str) -> str:
        return json.dumps(
            {
                "tool_requests": [
                    {"tool_id": tool_id, "args": {"scope_category": "industry"} if tool_id == "C1" else {}}
                    for tool_id in P36_ANALYST_LOOP_TOOL_IDS[role_name]
                ]
            }
        )

    def _turns_for(self, role_name: str) -> int:
        return sum(item.role_name == role_name for item in self.calls)

    def complete(self, request):
        self.calls.append(request)
        if request.role_name != self.role_name:
            # A bystander role on the same lane: fetch turn, then a clean note.
            return self._response(
                request,
                self._tool_request_content(request.role_name)
                if self._turns_for(request.role_name) == 1
                else json.dumps(_p36_k3_note()),
                finish_reason="stop",
            )
        if self.truncate:
            content = json.dumps(_p36_k3_note())
        elif self.execution_phrase:
            content = "Please place an order."
        elif self.malformed:
            content = "not a structured request or final section"
        elif self.invalid_requests:
            content = '{"tool_requests": [{"tool_id": "C3", "args": {"scope_category": "12"}}]}'
        elif self.excessive_requests:
            content = json.dumps(
                {
                    "tool_requests": [
                        {"tool_id": "C3", "args": {}}
                        for _ in range(runner.P36_RISK_MAX_TOOL_REQUESTS + 1)
                    ]
                }
            )
        elif self.request_forever or (self._turns_for(self.role_name) == 1 and not self.skip_initial_fetch):
            content = self._tool_request_content(self.role_name)
        elif self.note_sequence:
            content = self.note_sequence.pop(0)
        else:
            content = json.dumps(self.note_override or _p36_k3_note(include_forbidden_digit=self.mutated_numeric))
        if self.attach_fact_references:
            content = _attach_p36_test_fact_references(self.role_name, content)
        return self._response(request, content, finish_reason="length" if self.truncate else "stop")

    def _response(self, request, content: str | None, *, finish_reason: str) -> LLMProviderResponse:
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status="ok",
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=content,
            is_mock=True,
            finish_reason=finish_reason,
        )


_P36_TEST_FACT_REFERENCE_BY_FUNCTION = {
    "risk_management_agent": {
        "scope_coverage": "C1I1F5",
        "input_vintage": "C15I1F2",
        "verification": "C3I1F1",
        "dominant_limitation": "C2I1F3",
    },
    "technical_analyst": {
        "window_adequacy": "C7I1F2",
        "recency_against_review": "C15I1F5",
        "verification": "C10I1F1",
        "dominant_limitation": "C8I1F3",
        "range_context": "C6I1F4",
    },
    "fundamentals_analyst": {
        "dominant_limitation": "C15I1F1",
    },
    "news_analyst": {
        "record_composition": "C14I1F1",
        "verification": "C14I1F1",
        "timing_against_review": "C14I1F3",
        "dominant_limitation": "C15I1F1",
    },
}


def _attach_p36_test_fact_references(role_name: str, content: str) -> str:
    """Add only the synthetic references deliberately offered by this fixture."""

    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        return content
    if not isinstance(payload, dict) or not isinstance(payload.get("atoms"), list):
        return content
    references = _P36_TEST_FACT_REFERENCE_BY_FUNCTION.get(role_name, {})
    for atom in payload["atoms"]:
        if isinstance(atom, dict) and "fact_references" not in atom:
            reference = references.get(atom.get("function"))
            if reference is not None:
                atom["fact_references"] = [reference]
    return json.dumps(payload)


def _p36_k3_note(
    *,
    include_forbidden_digit: bool = False,
    role_marker: str | None = None,
) -> dict[str, list[str]]:
    """Synthetic K3 note: model-authored clauses carry no frozen facts."""

    note = {
        "observation": [
            "the reviewed scope uses a frozen record and leaves later changes outside the evidence available for this report",
            "the saved inputs describe only the reviewed context and do not establish changes beyond that fixed evidence boundary",
            "the available record can combine inputs captured at different moments and therefore leaves timing differences visible to a reviewer",
            "the underlying evidence names its coverage gaps plainly rather than filling absent context from outside this saved review",
        ],
        "why_it_matters": [
            "the printed figures remain descriptive when the reviewed scope is incomplete or older inputs differ across the frozen context",
            "the clearest limitation is the saved record boundary because it defines what the resulting section can and cannot establish",
        ],
        "what_to_verify": [
            "Verify the saved inputs before relying on this section for the current review.",
            "Compare the frozen evidence with the records available for the current review.",
        ],
    }
    if include_forbidden_digit:
        note["observation"][0] = f"{note['observation'][0]} 999"
    if role_marker is not None:
        note["observation"] = [
            f"the {role_marker} record keeps the frozen evidence inside this review and leaves later context outside the saved boundary",
            f"the {role_marker} context describes only the reviewed record and avoids filling gaps from information outside this saved package",
            f"the {role_marker} inputs can reflect different capture moments and leave those timing limits visible within the frozen review",
            f"the {role_marker} evidence names its coverage limits plainly rather than extending this saved record with outside context",
        ]
        note["why_it_matters"] = [
            f"the {role_marker} limits keep this backend section descriptive when the saved context is incomplete or captured at different moments",
            f"the {role_marker} boundary identifies what this frozen section can establish without replacing absent context from outside the review",
        ]
    return note


def _p36_risk_section(*, include_values: bool = False) -> str:
    body = " ".join(
        (
            "Per this run's exposure calculation, the saved exposure figures describe the affected industry before and after the proposed trade.",
            "Computed from the saved snapshot, the cash calculation describes the reviewed cash impact without asserting current feasibility.",
            "Per this run's concentration calculation, concentration is a description of the frozen portfolio structure rather than a verdict about it.",
            "The calculation results remain limited to the reviewed package and do not establish current broker state.",
            "The freshness inventory identifies which saved context had a dated record and which context remained unavailable.",
            "These relationships describe saved evidence and leave any decision about the trade outside this section.",
            "The scope may omit changes after the saved snapshot, so the displayed figures are historical review context.",
            "No replacement estimate is used when a calculation result is unavailable for this run.",
        )
    )
    return "\n\n".join(
        (
            "#### Risk and exposure analysis",
            "##### What this trade changes",
            body,
            "##### Concentration and reference points",
            (
                "Per this run's exposure calculation, the affected industry moved from 50.0% to 60.0%, "
                "and computed from the saved snapshot, the cash calculation recorded $100.00 before and $80.00 after."
                if include_values
                else "Per this run's concentration calculation, the reference-point context remains descriptive and uses only the frozen calculation results."
            ),
            "##### Input trust and freshness",
            "The saved freshness inventory identifies dated context and makes unavailable context explicit without filling a gap from elsewhere.",
            "##### What was verified",
            "Frozen role-visible freshness inventory and Frozen saved-evidence calculations were cross-checked against 2025-09-17. Current broker state could not be verified from this saved package.",
            "| Context item | Value or finding | Source and as-of | Status/caveat |",
            "| Exposure context | Frozen calculation results | Frozen saved-evidence calculations, 2025-09-17 | Reviewed package only |",
        )
    )


class _P36RiskTripwireProvider:
    """Serves the public analysts normally and REFUSES to serve risk.

    An assertion rather than a counter: if risk ever reaches the provider on
    current evidence, this fails inside the run instead of being read back from a
    tally afterwards.
    """

    provider_name = "p36-risk-tripwire"
    model = "p36-risk-tripwire-model"

    def __init__(self) -> None:
        self.calls = []

    def complete(self, request):
        self.calls.append(request)
        assert request.role_name != "risk_management_agent", "risk dispatched on current evidence"
        turns = sum(item.role_name == request.role_name for item in self.calls)
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status="ok",
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=_p36_bystander_content(request, turns),
            is_mock=True,
            finish_reason="stop",
        )


def test_p36_risk_makes_no_provider_call_on_current_evidence() -> None:
    """The PERMANENT current-evidence contract, through the real summary path.

    No brokerage result carries a genuine observation date, so no required risk
    function has a dated anchor, the basis is empty, and the loop ends BEFORE it
    constructs a request. Four things are pinned together because any one of them
    alone can be true for the wrong reason: zero provider calls, the closed
    no_evidence outcome, an empty attempt tuple, and a basis frozen on the finding
    so a reader can see WHICH functions had no anchor rather than only that the
    role produced nothing.
    """

    provider = _P36RiskTripwireProvider()
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 22, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        measure_live_run=True,
    )

    assert _p36_calls_for(provider, "risk_management_agent") == []
    # Non-vacuity: the lane really ran. Zero risk calls out of zero calls would
    # prove nothing at all.
    assert _p36_calls_for(provider, DISPATCHING_ROLE)

    assert summary.tool_run_artifact is not None
    carrier = summary.tool_run_artifact.live_run_measurement
    assert carrier is not None
    risk = next(role for role in carrier.roles if role.role_name == "risk_management_agent")
    assert risk.final_outcome_code == "no_evidence"
    assert risk.attempts == ()
    assert risk.final_attempt_index is None

    frozen_risk = next(
        item
        for item in summary.tool_run_artifact.audited_findings
        if item.role_name == "risk_management_agent"
    )
    assert frozen_risk.evidence_basis is not None
    assert frozen_risk.evidence_basis.role_name == "risk_management_agent"
    assert frozen_risk.evidence_basis.eligible_functions == ()
    assert frozen_risk.evidence_basis.required_functions == ()
    # The basis points at results the role was actually served, so the empty
    # eligibility is a statement about DATES, not about an empty run.
    assert frozen_risk.evidence_basis.served_tool_result_indices


def test_p36_risk_loop_is_reachable_under_the_future_observation_date_contract(
    p36_future_dated_risk,
) -> None:
    """The other half of the pair: the loop is unreachable, not dead.

    With the synthetic dated C1-C3 anchor in place, the same run dispatches, the
    frozen basis carries required functions, and the bounded mechanics the sibling
    tests exercise are reachable again. Remove the anchor and this fails -- which
    is what keeps those mechanics tests from passing for the wrong reason.
    """

    provider = _P36RiskLoopProvider()
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 22, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )

    assert len(_p36_calls_for(provider, "risk_management_agent")) == 2
    assert summary.tool_run_artifact is not None
    frozen_risk = next(
        item
        for item in summary.tool_run_artifact.audited_findings
        if item.role_name == "risk_management_agent"
    )
    assert frozen_risk.evidence_basis is not None
    assert frozen_risk.evidence_basis.required_functions
    assert frozen_risk.analysis_status == "accepted"


def test_a_risk_calculation_fetched_inside_the_loop_reaches_its_own_basis(
    p36_future_dated_risk,
) -> None:
    """A. In-loop registration (_p36_keep), on the future-contract fixture.

    The basis needs an ARTIFACT-LOCAL index while the loop is still running. The
    caller registers whatever the loop returns, but only AFTER the loop has ended
    -- too late for the basis that was already built from those results. The
    observable difference: the seeded calculation and the loop's own re-fetch of
    the same tool occupy TWO distinct artifact indices, and the basis names both.
    Without in-loop registration the second one has no index when the basis is
    built and silently drops out of it.
    """

    provider = _P36RiskLoopProvider()
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )

    artifact = summary.tool_run_artifact
    assert artifact is not None
    frozen_risk = next(
        item for item in artifact.audited_findings if item.role_name == "risk_management_agent"
    )
    assert frozen_risk.evidence_basis is not None
    served = frozen_risk.evidence_basis.served_tool_result_indices
    exposure_indices = [
        index for index in served if artifact.tool_results[index].tool_name == "calc_exposure_delta"
    ]
    # One from the reviewed prefix, one the loop fetched for itself.
    assert len(exposure_indices) == 2, exposure_indices
    assert len(set(exposure_indices)) == 2


def test_p36_risk_loop_is_bounded_mediated_and_freezes_the_accepted_section(p36_future_dated_risk) -> None:
    """A. Risk mechanics, on the synthetic future-contract fixture."""

    provider = _P36RiskLoopProvider()
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )

    risk = next(item for item in summary.role_summaries if item.role_name == "risk_management_agent")
    assert risk.analysis_status == "accepted"
    assert risk.live_report_markdown is not None
    assert risk.live_report_markdown.startswith("#### Risk and exposure analysis")
    assert len(provider.calls) == 2


def test_p36_risk_loop_accepts_only_frozen_calculation_values_in_live_prose(p36_future_dated_risk) -> None:
    """A. Risk mechanics, on the synthetic future-contract fixture."""

    provider = _P36RiskLoopProvider(include_values=True)
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )

    risk = next(item for item in summary.role_summaries if item.role_name == "risk_management_agent")
    assert risk.analysis_status == "accepted"
    assert risk.live_report_markdown is not None
    assert "Computed from the saved evidence" in risk.live_report_markdown
    assert {request.role_name for request in provider.calls} == {"risk_management_agent"}
    assert summary.tool_run_artifact is not None
    assert summary.tool_run_artifact.artifact_schema_version == "p36_tool_run_freeze_v1"
    assert any(item.tool_name == "calc_cash_impact" for item in summary.tool_run_artifact.tool_results)
    frozen = SavedToolMediatedRunArtifactRead.model_validate(summary.tool_run_artifact.model_dump(mode="json"))
    assert frozen.model_dump(mode="json") == summary.tool_run_artifact.model_dump(mode="json")
    assert len(provider.calls) == 2


def test_p36_risk_loop_stops_after_two_refused_requests_and_keeps_floor(p36_future_dated_risk) -> None:
    """A. Risk mechanics, on the synthetic future-contract fixture."""

    provider = _P36RiskLoopProvider(invalid_requests=True)
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )

    risk = next(item for item in summary.role_summaries if item.role_name == "risk_management_agent")
    assert risk.live_report_markdown is None
    assert len(provider.calls) == 2
    assert "live_provider_safety_fallback" in risk.warning_codes
    assert summary.tool_run_artifact is not None
    assert summary.tool_run_artifact.artifact_schema_version == "p36_tool_run_freeze_v1"


def test_p36_risk_loop_uses_all_three_calls_for_malformed_note_recovery_then_keeps_floor(
    p36_future_dated_risk,
) -> None:
    """A. Risk mechanics, on the synthetic future-contract fixture."""

    provider = _P36RiskLoopProvider(malformed=True)
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )

    risk = next(item for item in summary.role_summaries if item.role_name == "risk_management_agent")
    assert risk.live_report_markdown is None
    assert len(provider.calls) == 3
    assert "live_provider_validation_failed" in risk.warning_codes


def test_p36_risk_loop_enforces_tier_one_tool_token_and_wall_clock_budgets(
    monkeypatch,
    p36_future_dated_risk,
) -> None:
    """A. Risk mechanics, on the synthetic future-contract fixture."""

    evidence = _public_calculation_evidence(include_eod=True)

    request_budget_provider = _P36RiskLoopProvider(excessive_requests=True)
    request_budget_summary = build_tool_mediated_agent_team_summary(
        evidence,
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=request_budget_provider,
        p36_risk_live_enabled=True,
    )
    request_budget_risk = next(item for item in request_budget_summary.role_summaries if item.role_name == "risk_management_agent")
    assert request_budget_risk.live_report_markdown is None
    assert len(request_budget_provider.calls) == 1

    monkeypatch.setattr(runner, "P36_RISK_TOKEN_CEILING", 1)
    token_budget_provider = _P36RiskLoopProvider()
    token_budget_summary = build_tool_mediated_agent_team_summary(
        evidence,
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=token_budget_provider,
        p36_risk_live_enabled=True,
    )
    token_budget_risk = next(item for item in token_budget_summary.role_summaries if item.role_name == "risk_management_agent")
    assert token_budget_risk.live_report_markdown is None
    assert token_budget_provider.calls == []

    monkeypatch.setattr(
        runner,
        "P36_RISK_TOKEN_CEILING",
        runner.P36_RISK_MAX_PROVIDER_CALLS * runner.P36_ANALYST_MAX_TOKENS_PER_ITERATION,
    )
    monkeypatch.setattr(runner, "P36_RISK_WALL_CLOCK_SECONDS", -1)
    wall_clock_provider = _P36RiskLoopProvider()
    wall_clock_summary = build_tool_mediated_agent_team_summary(
        evidence,
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=wall_clock_provider,
        p36_risk_live_enabled=True,
    )
    wall_clock_risk = next(item for item in wall_clock_summary.role_summaries if item.role_name == "risk_management_agent")
    assert wall_clock_risk.live_report_markdown is None
    assert wall_clock_provider.calls == []


def test_p36_risk_loop_forces_the_floor_when_iteration_three_requests_again(p36_future_dated_risk) -> None:
    """A. Risk mechanics, on the synthetic future-contract fixture."""

    provider = _P36RiskLoopProvider(request_forever=True)
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )

    risk = next(item for item in summary.role_summaries if item.role_name == "risk_management_agent")
    assert risk.live_report_markdown is None
    assert len(provider.calls) == 3
    assert "live_provider_safety_fallback" in risk.warning_codes


def test_p36_risk_loop_drops_truncated_or_unproven_numeric_provider_output(p36_future_dated_risk) -> None:
    """A. Risk mechanics, on the synthetic future-contract fixture."""

    # The expected provider-call count is part of each case: the truncated
    # response arrives on the FIRST turn, while the unproven-numeric note arrives
    # after the fetch turn and is re-asked once before it is withheld. Pinning it
    # here is the non-vacuity check -- a loop that terminated before dispatch would
    # reach neither outcome.
    for provider, expected_status, expected_calls in (
        (_P36RiskLoopProvider(truncate=True), "note_incomplete_response", 1),
        (_P36RiskLoopProvider(include_values=True, mutated_numeric=True), "withheld_by_review", 3),
    ):
        summary = build_tool_mediated_agent_team_summary(
            _public_calculation_evidence(include_eod=True),
            report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
            llm_provider=provider,
            p36_risk_live_enabled=True,
        )
        risk = next(item for item in summary.role_summaries if item.role_name == "risk_management_agent")
        assert risk.live_report_markdown is None
        assert risk.analysis_status == expected_status
        assert risk.summary_markdown
        assert len(_p36_calls_for(provider, "risk_management_agent")) == expected_calls


def test_p36_execution_phrase_uses_one_whole_section_fallback_path() -> None:
    """D. Generic analyst behaviour, on a dispatching public analyst."""

    provider = _P36RiskLoopProvider(role_name=DISPATCHING_ROLE, execution_phrase=True)
    summary = _p36_public_lane_summary(provider, report_generated_at=datetime(2026, 7, 12, tzinfo=UTC))

    role = _p36_role_summary(summary)
    assert role.live_report_markdown is None
    assert "live_provider_safety_fallback" in role.warning_codes
    assert "live_advice_boundary_dropped" not in role.warning_codes
    assert _p36_calls_for(provider)


def test_p36_risk_dynamic_prompt_uses_opaque_calculation_ids_only(p36_future_dated_risk) -> None:
    """A. The RISK prompt's own opaque ids, on the synthetic future-contract fixture."""

    provider = _P36RiskLoopProvider()
    build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )

    assert len(provider.calls) == 2
    assert all("risk and exposure" in request.messages[0].content for request in provider.calls)
    dynamic_messages = tuple(request.messages[1].content.lower() for request in provider.calls)
    assert all("calc_cash_impact" not in message for message in dynamic_messages)
    assert all("cash" not in message for message in dynamic_messages)
    assert all("'tool_id'" in message for message in dynamic_messages)
    assert all("c1" in message and "c15" in message for message in dynamic_messages)


def _p36_risk_gate_results() -> tuple[ToolResult, ...]:
    evidence = _public_calculation_evidence(include_eod=True)
    registry = default_tool_registry()
    names = (
        "trade_intent_summary",
        "portfolio_scope_context",
        "deterministic_review_findings",
        "broker_snapshot_freshness",
        "market_quote_freshness",
        "evidence_gap_inspector",
        "calc_exposure_delta",
        "calc_concentration_metrics",
        "calc_cash_impact",
        "calc_freshness_inventory",
    )
    return tuple(
        execute_tool_request(
            ToolRequest(tool_name=name, requesting_role="risk_management_agent"),
            evidence=evidence,
            registry=registry,
        )
        for name in names
    )


def test_p36_risk_gate_blocks_suitability_but_allows_descriptive_concentration() -> None:
    results = _p36_risk_gate_results()
    valid = _p36_risk_section(include_values=True)
    assert validate_p36_risk_analysis_section(markdown=valid, role_results=results) is None
    assert validate_p36_risk_analysis_section(
        markdown=valid.replace(
            "The calculation results remain limited to the reviewed package and do not establish current broker state.",
            "the saved calculation concentrates the portfolio further.",
        ),
        role_results=results,
    ) is None
    assert validate_p36_risk_analysis_section(
        markdown=valid.replace("a description of the frozen portfolio structure", "too concentrated"),
        role_results=results,
    ) == ADVICE_BOUNDARY_FLAG
    assert validate_p36_risk_analysis_section(
        markdown=valid.replace("rather than a verdict about it", "consider trimming"),
        role_results=results,
    ) == ADVICE_BOUNDARY_FLAG
    assert validate_p36_risk_analysis_section(
        markdown=valid.replace(
            "The calculation results remain limited to the reviewed package and do not establish current broker state.",
            "the saved market context is below both saved long-term averages.",
        ),
        role_results=results,
    ) is None
    assert validate_p36_risk_analysis_section(
        markdown=valid.replace("rather than a verdict about it", "suitable for a long-term hold"),
        role_results=results,
    ) == ADVICE_BOUNDARY_FLAG


def test_p36_risk_gate_drops_whole_sections_for_provenance_privacy_structure_and_grounding() -> None:
    results = _p36_risk_gate_results()
    valid = _p36_risk_section(include_values=True)
    assert validate_p36_risk_analysis_section(
        markdown=valid.replace("60.0%", "60.1%"),
        role_results=results,
    ) == NUMERIC_PROVENANCE_FLAG
    assert validate_p36_risk_analysis_section(
        markdown=valid.replace("historical review context", "cash_balance was present"),
        role_results=results,
    ) == IDENTIFIER_PRIVACY_FLAG
    assert validate_p36_risk_analysis_section(
        markdown=valid.replace("##### Input trust and freshness\n", ""),
        role_results=results,
    ) == STRUCTURE_CONTRACT_FLAG
    assert validate_p36_risk_analysis_section(
        markdown=valid.replace("2025-09-17", "this run"),
        role_results=results,
    ) == WHAT_WAS_VERIFIED_FLAG
    assert validate_p36_risk_analysis_section(
        markdown=valid.replace("historical review context", "filing says the context changed"),
        role_results=results,
    ) == GROUNDING_FLAG


def test_p36_f6_ambiguous_identifier_residual_defers_to_f5_provenance() -> None:
    allowed = (_calc_result(value_label="136559 dollars"),)

    assert validate_v3_value_bearing_markdown(
        markdown="The saved account context records 136559 dollars.",
        role_results=allowed,
    ) is None
    assert validate_v3_value_bearing_markdown(
        markdown="The saved account context records 136560 dollars.",
        role_results=allowed,
    ) == IDENTIFIER_AMBIGUOUS_FLAG
    assert validate_v3_value_bearing_markdown(
        markdown="The account number: 136559 was present.",
        role_results=allowed,
    ) == IDENTIFIER_PRIVACY_FLAG


def test_p36_f4_attribution_does_not_treat_headings_as_interpretation() -> None:
    assert _advice_boundary_flag("#### Concentration and reference points") is None


def _p36_public_section(role_name: str, *, macro_heading: bool = False, macro_sentence: str | None = None) -> str:
    titles = {
        "technical_analyst": "#### Technical analysis — XYZ",
        "fundamentals_analyst": "#### Company context — XYZ",
        "news_analyst": "#### Events and macro context — XYZ",
    }
    body = " ".join(
        (
            "Computed from the saved evidence, this section describes only the dated record available for this review.",
            "The frozen inputs keep the observation tied to the saved package rather than a current source.",
            "The recorded context is descriptive, uncertainty qualified, and limited to the source labels supplied in this run.",
            "Freshness and coverage remain part of reading the saved record without changing any availability category.",
            "The section identifies what was present and what was not reviewed without extending the evidence beyond its frozen scope.",
            "The calculation and source labels below provide the reviewed basis for the narrative.",
        )
    )
    if role_name == "technical_analyst":
        headings = (
            "##### Range and trend context",
            "##### Volatility context",
            "##### Gaps and caveats",
        )
        verified = "Frozen end-of-day range-position calculation and saved price history were cross-checked against 2025-09-17. Current data could not be verified from this saved package."
    elif role_name == "fundamentals_analyst":
        headings = ("##### What was reviewed", "##### Recency and coverage")
        verified = "Saved trade intent summary and the saved company profile were cross-checked against 2026-06-01. Reported statements could not be verified from this saved package."
    else:
        headings = ("##### Filing and release record",)
        if macro_heading:
            headings = (*headings, "##### Macro backdrop")
        headings = (*headings, "##### Recency against this review")
        verified = "Saved trade intent summary and frozen macro-series comparison were cross-checked against 2026-06-01. Unreviewed macro context remains a named gap."
    sections = [titles[role_name]]
    for heading in headings:
        sections.extend((heading, macro_sentence if heading == "##### Macro backdrop" and macro_sentence else body))
    sections.extend(
        (
            "##### What was verified",
            verified,
            "| Context item | Value or finding | Source and as-of | Status/caveat |",
            "| Saved context | Frozen evidence only | Saved package | Reviewed scope |",
        )
    )
    return "\n\n".join(sections)


class _P36PublicLoopProvider:
    provider_name = "p36-public-loop-fake"
    model = "p36-public-loop-model"

    def __init__(self) -> None:
        self.calls = []

    def complete(self, request):
        self.calls.append(request)
        role_name = request.role_name
        calls_for_role = sum(item.role_name == role_name for item in self.calls)
        if calls_for_role == 1:
            tool_ids = {
                "technical_analyst": ("C6", "C7", "C8", "C9", "C10", "C15"),
                "fundamentals_analyst": ("C11", "C12", "C15"),
                "news_analyst": ("C13", "C14", "C15"),
            }[role_name]
            content = json.dumps({"tool_requests": [{"tool_id": tool_id, "args": {}} for tool_id in tool_ids]})
        else:
            content = json.dumps(_p36_k3_note())
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=role_name,
            status="ok",
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=content,
            is_mock=True,
            finish_reason="stop",
        )


def test_p36_public_prompts_are_exact_reviewed_static_entries() -> None:
    registered = registered_static_system_prompts()
    assert set(P36_PUBLIC_SYSTEM_PROMPTS) == {"technical_analyst", "fundamentals_analyst", "news_analyst"}
    assert all(prompt in registered for prompt in P36_PUBLIC_SYSTEM_PROMPTS.values())
    assert "window_adequacy" in P36_PUBLIC_SYSTEM_PROMPTS["technical_analyst"]
    assert "record_coverage" in P36_PUBLIC_SYSTEM_PROMPTS["fundamentals_analyst"]
    assert "record_composition" in P36_PUBLIC_SYSTEM_PROMPTS["news_analyst"]


def test_p36_n4_rendered_analyst_prompts_request_atom_json_not_k3_fields() -> None:
    prompts = (
        runner.P36_RISK_SYSTEM_PROMPT,
        *P36_PUBLIC_SYSTEM_PROMPTS.values(),
    )

    assert all('"atoms"' in prompt and '"function"' in prompt and '"claim_type"' in prompt for prompt in prompts)
    assert all('"observation"' not in prompt for prompt in prompts)
    assert all('"why_it_matters"' not in prompt for prompt in prompts)
    assert all('"what_to_verify"' not in prompt for prompt in prompts)


def test_p36_n4_prompts_require_distinct_redundant_required_atoms() -> None:
    prompts = tuple(re.sub(r"\s+", " ", prompt) for prompt in (runner.P36_RISK_SYSTEM_PROMPT, *P36_PUBLIC_SYSTEM_PROMPTS.values()))
    distinctness = (
        "The two atoms for a required function must address different aspects or "
        "different evidence for that function; do not restate the same point."
    )

    assert all("Include at least two atoms for each required function" in prompt for prompt in prompts)
    assert all(distinctness in prompt for prompt in prompts)
    assert all("claim-type variation is not a substitute for the required count" in prompt for prompt in prompts)


def test_p36_n4_risk_runtime_path_accepts_the_atom_contract(p36_future_dated_risk) -> None:
    """A. The RISK runtime atom contract, on the synthetic future-contract fixture."""

    atoms = _n4_atoms_for_role("risk_management_agent", 13)
    provider = _P36RiskLoopProvider(
        note_override={
            "atoms": [
                {"function": atom.function, "claim_type": atom.claim_type, "text": atom.text}
                for atom in atoms
            ]
        },
        attach_fact_references=True,
        skip_initial_fetch=True,
    )
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 22, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )

    risk = next(role for role in summary.role_summaries if role.role_name == "risk_management_agent")
    assert risk.analysis_status == "accepted"
    assert risk.live_report_markdown is not None
    assert '"atoms"' in provider.calls[-1].messages[0].content


def _k2a_r2_verbatim_block(heading: str) -> str:
    design_path = (
        Path(__file__).resolve().parents[4]
        / "docs"
        / "claude-e-agentic"
        / "PHASE_36_T7_ANALYST_GATE_SURVIVAL_TUNING_DESIGN.md"
    )
    design = design_path.read_text(encoding="utf-8")
    section = design.split(heading, 1)[1]
    return section.split("```text\n", 1)[1].split("\n```", 1)[0]


def _k3b_r3_verbatim_block(heading: str) -> str:
    design_path = (
        Path(__file__).resolve().parents[4]
        / "docs"
        / "claude-e-agentic"
        / "PHASE_36_T7_K3B_ANALYST_PROMPT_BLOCKS.md"
    )
    design = design_path.read_text(encoding="utf-8")
    section = design.split(heading, 1)[1]
    return section.split("```text\n", 1)[1].split("\n```", 1)[0]


def test_p36_k3_prompts_match_the_live_r3_contract_and_replace_k2_assembly() -> None:
    assert P36_K3_RISK_ROLE_BLOCK == _k3b_r3_verbatim_block("### 3.1 `risk_management_agent`")
    assert P36_K3_PUBLIC_ROLE_BLOCKS["technical_analyst"] == _k3b_r3_verbatim_block("### 3.2 `technical_analyst`")
    assert P36_K3_PUBLIC_ROLE_BLOCKS["fundamentals_analyst"] == _k3b_r3_verbatim_block("### 3.3 `fundamentals_analyst`")
    assert P36_K3_PUBLIC_ROLE_BLOCKS["news_analyst"] == _k3b_r3_verbatim_block("### 3.4 `news_analyst`")
    assert P36_K3_NOTE_SHAPE == _k3b_r3_verbatim_block("## 4. `P36_K3_NOTE_SHAPE`")
    assert P36_K3_ANALYST_CORE == _k3b_r3_verbatim_block("## 5. `P36_K3_ANALYST_CORE`")
    assert P36_ANALYST_GATE_DISCIPLINE not in P36_RISK_SYSTEM_PROMPT
    assert all(P36_ANALYST_GATE_DISCIPLINE not in prompt for prompt in P36_PUBLIC_SYSTEM_PROMPTS.values())


def test_p36_k3_analyst_note_discards_extra_keys_and_rejects_real_no_facts_violations() -> None:
    valid = _p36_k3_note()
    note = parse_analyst_note(json.dumps(valid))
    assert note is not None
    assert validate_analyst_note(note, supplied_labels=("fresh", "market context")) is None

    extra = dict(valid, extra="no")
    parsed_extra = parse_analyst_note(json.dumps(extra))
    assert parsed_extra is not None
    assert parsed_extra.unrecognized_key_count == 1

    copied = _p36_k3_note()
    copied["observation"][0] = "the market context remains bounded by the frozen review scope and leaves later changes outside this saved evidence"
    copied_note = parse_analyst_note(json.dumps(copied))
    assert copied_note is not None
    assert validate_analyst_note(copied_note, supplied_labels=("market context",)) is None

    linked = _p36_k3_note()
    linked["why_it_matters"][0] = "the frozen evidence remains bounded by the saved review scope and no external link may expand that record"
    linked["what_to_verify"][0] = "Verify /private/frozen evidence before relying on this section for the current review."
    linked_note = parse_analyst_note(json.dumps(linked))
    assert linked_note is not None
    assert validate_analyst_note(linked_note) == ANALYST_NOTE_NO_FACTS_FLAG

    symbol = _p36_k3_note()
    symbol["observation"][0] = "the aapl record remains bounded by the saved review scope and leaves later changes outside this frozen evidence package"
    symbol_note = parse_analyst_note(json.dumps(symbol))
    assert symbol_note is not None
    assert validate_analyst_note(symbol_note) == ANALYST_NOTE_NO_FACTS_FLAG

    reference = _p36_k3_note()
    reference["why_it_matters"][0] = "the svrev_alpha record remains bounded by the saved review scope and leaves later changes outside this frozen evidence package"
    reference_note = parse_analyst_note(json.dumps(reference))
    assert reference_note is not None
    assert validate_analyst_note(reference_note) == ANALYST_NOTE_NO_FACTS_FLAG

    frozen_symbol = _p36_k3_note()
    frozen_symbol["observation"][0] = "the xyz record remains bounded by the saved review scope and leaves later changes outside this frozen evidence package"
    frozen_symbol["observation"][0] = "the XYZ record remains bounded by the saved review scope and leaves later changes outside this frozen evidence package"
    frozen_symbol_note = parse_analyst_note(json.dumps(frozen_symbol))
    assert frozen_symbol_note is not None
    assert validate_analyst_note(frozen_symbol_note, frozen_symbol="XYZ") == ANALYST_NOTE_NO_FACTS_FLAG

    generic_reference = _p36_k3_note()
    generic_reference["why_it_matters"][0] = "the agentrun_alpha record remains bounded by the saved review scope and leaves later changes outside this frozen evidence package"
    generic_reference_note = parse_analyst_note(json.dumps(generic_reference))
    assert generic_reference_note is not None
    assert validate_analyst_note(generic_reference_note) == ANALYST_NOTE_NO_FACTS_FLAG

    two_sentences = _p36_k3_note()
    two_sentences["what_to_verify"][0] = "Verify the saved inputs before relying on this section. Compare another record before this review."
    assert parse_analyst_note(json.dumps(two_sentences)) is None


def test_p36_m2_parser_discards_nested_url_extra_before_composition() -> None:
    payload = dict(_p36_k3_note(), extra={"nested": {"link": "https://example.invalid/ignored"}})
    note = parse_analyst_note(json.dumps(payload))

    assert note is not None
    assert note.unrecognized_key_count == 1
    completed = runner._complete_k3_analyst_note(
        _k3_deterministic_role("risk_management_agent"),
        note,
        _p36_risk_gate_results(),
    )
    assert completed.analysis_status == "accepted"
    assert completed.live_report_markdown is not None
    assert "example.invalid" not in completed.live_report_markdown

    # D. The runtime half of this test moves to a dispatching public analyst; the
    # composition half above stays on risk, where it needs no provider at all.
    provider = _P36RiskLoopProvider(role_name=DISPATCHING_ROLE, note_override=payload)
    summary = _p36_public_lane_summary(provider, report_generated_at=datetime(2026, 7, 21, tzinfo=UTC))
    assert "example.invalid" not in summary.model_dump_json()
    assert _p36_role_summary(summary).analysis_status == "accepted"
    assert len(_p36_calls_for(provider)) == 2


def test_p36_m2_provider_boundary_rejects_nested_secret_extra_before_parser() -> None:
    payload = dict(_p36_k3_note(), extra={"nested": {"token": "api_key: synthetic-secret-value"}})

    with pytest.raises(ValueError):
        LLMProviderResponse(
            request_id="p36-risk-nested-secret",
            role_name="risk_management_agent",
            status="ok",
            provider="synthetic-provider",
            model="synthetic-model",
            prompt_version="p36-role-analysis-v1",
            content_markdown=json.dumps(payload),
            is_mock=True,
            finish_reason="stop",
        )


def test_p36_m2_allows_natural_role_vocabulary_and_frames_verification_lines() -> None:
    payload = _p36_k3_note()
    payload["observation"][0] = "the concentration picture remains tied to a frozen scope whose timing can differ across the reviewed inputs"
    payload["why_it_matters"][0] = "the cash impact remains descriptive when the saved scope omits later portfolio changes"
    payload["what_to_verify"][0] = "Confirm the concentration inputs before relying on this section for the current review."
    note = parse_analyst_note(json.dumps(payload))

    assert note is not None
    assert validate_analyst_note(note) is None
    completed = runner._complete_k3_analyst_note(
        _k3_deterministic_role("risk_management_agent"),
        note,
        _p36_risk_gate_results(),
    )
    assert completed.analysis_status == "accepted"
    assert completed.live_report_markdown is not None
    assert "Per the saved scope: Confirm the concentration inputs" in completed.live_report_markdown


def _n4_atoms_for_role(role_name: str, count: int) -> tuple[AnalystAtom, ...]:
    required = tuple(sorted(runner.N4_REQUIRED_ROLE_FUNCTIONS[role_name]))
    functions = [*required]
    while len(functions) < count:
        functions.append(required[(len(functions) - len(required)) % len(required)])
    return tuple(
        AnalystAtom(
            function=function,
            claim_type="evidential",
            text=_k3_clause(25),
        )
        for function in functions
    )


def test_p36_n4_atomic_risk_composition_uses_terminal_single_table_and_existing_gate() -> None:
    role_results = _p36_risk_gate_results()
    markdown = runner._compose_n4_analyst_section(
        "risk_management_agent",
        _n4_atoms_for_role("risk_management_agent", 13),
        role_results,
    )

    table_lines = tuple(line for line in markdown.splitlines() if line.startswith("|"))
    assert table_lines[0] == P36_RISK_TABLE_HEADER
    assert markdown.rstrip().splitlines()[-1].startswith("|")
    assert table_lines.count(P36_RISK_TABLE_HEADER) == 1
    assert runner._k3_composed_length_is_valid("risk_management_agent", markdown)
    assert validate_p36_risk_analysis_section(markdown=markdown, role_results=role_results) is None


@pytest.mark.parametrize(
    "role_name",
    ("risk_management_agent", "technical_analyst", "fundamentals_analyst", "news_analyst"),
)
def test_p36_n4_redundant_required_atoms_compose_through_unchanged_role_gates(role_name: str) -> None:
    role_results = _p36_risk_gate_results() if role_name == "risk_management_agent" else _p36_public_role_results()[role_name]
    atoms = _n4_atoms_for_role(role_name, 8)

    completed, recovery_code = runner._complete_n4_analyst_atoms(
        _k3_deterministic_role(role_name),
        atoms,
        role_results,
    )

    assert recovery_code is None
    assert completed.analysis_status == "accepted"
    assert completed.live_report_markdown is not None
    if role_name == "risk_management_agent":
        assert validate_p36_risk_analysis_section(markdown=completed.live_report_markdown, role_results=role_results) is None
    else:
        assert validate_p36_public_analysis_section(
            role_name=role_name,
            markdown=completed.live_report_markdown,
            role_results=role_results,
        ) is None


def test_p36_n4_one_rejected_duplicate_preserves_required_coverage() -> None:
    atoms = list(_n4_atoms_for_role("risk_management_agent", 8))
    first_scope = next(index for index, atom in enumerate(atoms) if atom.function == "scope_coverage")
    atoms[first_scope] = AnalystAtom(
        function="scope_coverage",
        claim_type="evidential",
        text="The previous atom describes uncertainty within the saved evidence scope",
    )

    completed, recovery_code = runner._complete_n4_analyst_atoms(
        _k3_deterministic_role("risk_management_agent"),
        tuple(atoms),
        _p36_risk_gate_results(),
    )

    assert recovery_code is None
    assert completed.analysis_status == "accepted"
    assert ("scope_coverage", "evidential", "note_clause_punctuation") in completed.analyst_atom_outcomes


def test_p36_n4_duplicate_atoms_preserve_diagnostics_and_suppress_only_exact_rows() -> None:
    atoms = _n4_atoms_for_role("risk_management_agent", 8)
    retained, outcomes = validate_n4_atoms(atoms, role_name="risk_management_agent")
    rows = runner._n4_function_table_rows("risk_management_agent", retained, _p36_risk_gate_results())
    markdown = runner._compose_n4_analyst_section("risk_management_agent", retained, _p36_risk_gate_results())
    row_pairs = tuple(tuple(part.strip() for part in row.split("|")[1:3]) for row in rows)
    labels = tuple(pair[0] for pair in row_pairs)
    expected_labels = tuple(dict.fromkeys(runner._N4_FUNCTION_DISPLAY_LABELS[atom.function] for atom in retained))

    assert tuple(outcome.function for outcome in outcomes) == tuple(atom.function for atom in atoms)
    assert len(rows) == len(set(rows))
    assert len(row_pairs) == len(set(row_pairs))
    assert set(labels) == set(expected_labels)
    assert len(labels) >= len(expected_labels)
    scope_values = tuple(
        pair[1]
        for pair in row_pairs
        if pair[0] == runner._N4_FUNCTION_DISPLAY_LABELS["scope_coverage"]
    )
    assert len(scope_values) == 5
    assert len(scope_values) == len(set(scope_values))
    table_lines = tuple(line for line in markdown.splitlines() if line.startswith("|"))
    assert table_lines[0] == P36_RISK_TABLE_HEADER
    assert table_lines.count(P36_RISK_TABLE_HEADER) == 1


def test_p36_n4_redundancy_floor_reasks_with_static_instruction_then_withholds() -> None:
    """D. Generic analyst behaviour, on a dispatching public analyst."""

    under_supplied = json.dumps(
        {
            "atoms": [
                {"function": atom.function, "claim_type": atom.claim_type, "text": atom.text}
                for atom in _n4_atoms_for_role(DISPATCHING_ROLE, 4)
            ]
        }
    )
    recovered = json.dumps(
        {
            "atoms": [
                {"function": atom.function, "claim_type": atom.claim_type, "text": atom.text}
                for atom in _n4_atoms_for_role(DISPATCHING_ROLE, 8)
            ]
        }
    )
    provider = _P36RiskLoopProvider(
        role_name=DISPATCHING_ROLE,
        note_sequence=(under_supplied, recovered),
        attach_fact_references=True,
        skip_initial_fetch=True,
    )

    summary = _p36_public_lane_summary(provider, report_generated_at=datetime(2026, 7, 22, tzinfo=UTC))

    role = _p36_role_summary(summary)
    assert role.analysis_status == "accepted"
    assert role.analyst_note_failure_code is None
    calls = _p36_calls_for(provider)
    assert len(calls) == 2
    assert calls[-1].messages[-1].content == runner._N4_RECOVERY_INSTRUCTIONS["note_redundancy_floor"]


def test_p36_n4_under_supplied_required_function_withholds_without_atom_processing() -> None:
    completed, recovery_code = runner._complete_n4_analyst_atoms(
        _k3_deterministic_role("risk_management_agent"),
        _n4_atoms_for_role("risk_management_agent", 4),
        _p36_risk_gate_results(),
    )

    assert recovery_code == "note_redundancy_floor"
    assert completed.analysis_status == "withheld_by_review"
    assert completed.analyst_note_failure_code == "note_redundancy_floor"
    assert completed.analyst_atom_outcomes == ()


def test_p36_n4_atomic_payload_discards_unknown_fields_and_persists_composed_markdown() -> None:
    # BEHAVIOURAL: the fact-reference response contract closes the atom key set to
    # function, claim_type, text and the optional fact_references. An unknown ATOM
    # key is now rejected rather than discarded -- once an atom may carry metadata
    # that authorizes a backend figure, silently dropping a key the model sent
    # means composing from an atom nobody validated. Unknown OUTER keys are still
    # discarded, which is the behaviour this test was written to protect.
    atom_with_unknown_key = {
        "function": "scope_coverage",
        "claim_type": "evidential",
        "text": "The saved review scope is recorded.",
        "untrusted_extra": "rejected before composition",
    }
    assert parse_analyst_note(json.dumps({"atoms": [atom_with_unknown_key]})) is None

    payload = {
        "atoms": [
            {
                "function": atom.function,
                "claim_type": atom.claim_type,
                "text": atom.text,
            }
            for atom in _n4_atoms_for_role("risk_management_agent", 13)
        ],
        "untrusted_outer_extra": "discarded before composition",
    }
    note = parse_analyst_note(json.dumps(payload))
    assert note is not None
    assert len(note.atoms) == 13
    assert note.unrecognized_key_count == 0
    assert all(atom.text != "discarded before composition" for atom in note.atoms)

    completed = runner._complete_k3_analyst_note(
        _k3_deterministic_role("risk_management_agent"),
        note,
        _p36_risk_gate_results(),
    )

    assert completed.analysis_status == "accepted"
    assert completed.live_report_markdown is not None
    assert "discarded before composition" not in completed.live_report_markdown


@pytest.mark.parametrize("role_name", ("technical_analyst", "fundamentals_analyst", "news_analyst"))
def test_p36_n4_atomic_public_composition_uses_same_role_table_and_existing_gate(role_name: str) -> None:
    role_results = _p36_public_role_results()[role_name]
    markdown = runner._compose_n4_analyst_section(
        role_name,
        _n4_atoms_for_role(role_name, 11),
        role_results,
    )

    table_lines = tuple(line for line in markdown.splitlines() if line.startswith("|"))
    assert table_lines[0] == P36_RISK_TABLE_HEADER
    assert markdown.rstrip().splitlines()[-1].startswith("|")
    assert table_lines.count(P36_RISK_TABLE_HEADER) == 1
    assert runner._k3_composed_length_is_valid(role_name, markdown)
    assert validate_p36_public_analysis_section(role_name=role_name, markdown=markdown, role_results=role_results) is None


def test_p36_n4_atomic_function_rows_do_not_add_prose_words_and_empty_subsets_are_honest() -> None:
    atoms = _n4_atoms_for_role("risk_management_agent", 13)
    markdown = runner._compose_n4_analyst_section("risk_management_agent", atoms, _p36_risk_gate_results())
    prose_without_rows = "\n".join(line for line in markdown.splitlines() if not line.startswith(("#", "|")))
    assert len(re.findall(r"\b[\w'-]+\b", prose_without_rows)) == len(
        re.findall(r"\b[\w'-]+\b", " ".join(line for line in markdown.splitlines() if not line.startswith(("#", "|"))))
    )
    empty_rows = runner._n4_function_table_rows("risk_management_agent", atoms, ())
    assert empty_rows
    assert all("No reviewed evidence was available" in row for row in empty_rows)


def test_p36_n4_atomic_cross_role_as_of_date_is_rejected_by_existing_provenance_gate() -> None:
    role_results = _p36_public_role_results()["technical_analyst"]
    markdown = runner._compose_n4_analyst_section(
        "technical_analyst",
        _n4_atoms_for_role("technical_analyst", 11),
        role_results,
    )
    foreign_date = "2099-12-31"
    poisoned = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", foreign_date, markdown, count=1)

    assert poisoned != markdown
    assert validate_p36_public_analysis_section(
        role_name="technical_analyst",
        markdown=poisoned,
        role_results=role_results,
    ) == NUMERIC_PROVENANCE_FLAG


def test_p36_n4_atomic_backend_function_and_status_vocabularies_are_document_safe() -> None:
    vocabulary = (*runner._N4_FUNCTION_DISPLAY_LABELS.values(), *runner._N4_RESULT_DISPLAY_STATUSES.values())

    assert all(not any(pattern.search(value) for pattern in INVENTED_LEVEL_PATTERNS) for value in vocabulary)


@pytest.mark.parametrize(
    "text",
    (
        "This limitation remains bounded within the saved evidence scope",
        "The review shows that uncertainty remains within the saved evidence scope",
        "These caveats describe uncertainty within the same saved evidence scope",
        "Those constraints remain internal to the saved evidence context",
        "It remains uncertain within the saved evidence scope",
        "They describe uncertainty arising within the same saved evidence scope",
        "However uncertainty remains bounded within the same saved evidence context",
        "By contrast variability remains internal to the same saved evidence context",
        "Therefore manual verification remains appropriate within the saved evidence scope",
        "As a result uncertainty remains unresolved within the saved evidence scope",
        "In addition context remains limited within the saved evidence scope",
    ),
)
def test_p36_n4_self_contained_demonstratives_pronouns_and_connectives_are_accepted(
    text: str,
) -> None:
    flag, failure_code = validate_analyst_atom(
        AnalystAtom(function="dominant_limitation", claim_type="connective", text=text),
        role_name="risk_management_agent",
    )

    assert flag is None
    assert failure_code is None


@pytest.mark.parametrize(
    "text",
    (
        "The previous atom describes uncertainty within the saved evidence scope",
        "The statement above describes uncertainty within the saved evidence scope",
        "The former remains uncertain within the saved evidence scope",
        "The second statement describes uncertainty within the saved evidence scope",
        "As discussed below uncertainty remains within the saved evidence scope",
    ),
)
def test_p36_n4_explicit_external_reference_categories_use_existing_rejection(
    text: str,
) -> None:
    flag, failure_code = validate_analyst_atom(
        AnalystAtom(function="dominant_limitation", claim_type="connective", text=text),
        role_name="risk_management_agent",
    )

    assert flag == ANALYST_NOTE_STRUCTURE_FLAG
    assert failure_code == "note_clause_punctuation"


def test_p36_n4_invalid_optional_atom_is_dropped_without_retaining_its_text() -> None:
    atoms = (*_n4_atoms_for_role("risk_management_agent", 13),)
    optional_failure = AnalystAtom(
        function="structure_shape",
        claim_type="evidential",
        text="the saved structure contains 4 unreviewed elements",
    )
    retained, outcomes = validate_n4_atoms(
        (*atoms, optional_failure),
        role_name="risk_management_agent",
    )

    assert optional_failure not in retained
    assert outcomes[-1].function == "structure_shape"
    assert outcomes[-1].claim_type == "evidential"
    assert outcomes[-1].outcome_code == "no_facts_number"
    assert "saved structure contains" not in repr(outcomes)

    completed = runner._complete_k3_analyst_note(
        _k3_deterministic_role("risk_management_agent"),
        AnalystNote(observation=(), why_it_matters=(), what_to_verify=(), atoms=(*atoms, optional_failure)),
        _p36_risk_gate_results(),
    )
    assert completed.analysis_status == "accepted"
    assert completed.live_report_markdown is not None
    assert "saved structure contains" not in completed.live_report_markdown


def test_p36_n4_invalid_optional_atom_freezes_only_its_closed_outcome() -> None:
    """D. Generic analyst behaviour, on a dispatching public analyst.

    The OPTIONAL function is the vehicle role's own -- range_context for the
    technical analyst -- not risk's structure_shape. An optional function is
    role-scoped, so borrowing another role's name would test nothing.
    """

    optional_failure = AnalystAtom(
        function="range_context",
        claim_type="evidential",
        text="the saved structure contains 4 unreviewed elements",
    )
    atoms = (*_n4_atoms_for_role(DISPATCHING_ROLE, 13), optional_failure)
    provider = _P36RiskLoopProvider(
        role_name=DISPATCHING_ROLE,
        note_override={
            "atoms": [
                {"function": atom.function, "claim_type": atom.claim_type, "text": atom.text}
                for atom in atoms
            ]
        },
        attach_fact_references=True,
        skip_initial_fetch=True,
    )
    summary = _p36_public_lane_summary(provider, report_generated_at=datetime(2026, 7, 22, tzinfo=UTC))

    role = _p36_role_summary(summary)
    assert role.analysis_status == "accepted"
    assert role.live_report_markdown is not None
    assert "saved structure contains" not in role.live_report_markdown
    assert summary.tool_run_artifact is not None
    frozen_role = next(item for item in summary.tool_run_artifact.audited_findings if item.role_name == DISPATCHING_ROLE)
    assert frozen_role.analyst_atom_outcomes[-1].model_dump() == {
        "function": "range_context",
        "claim_type": "evidential",
        "outcome_code": "no_facts_number",
    }
    calls_before_readback = len(provider.calls)
    round_trip = SavedToolMediatedRunArtifactRead.model_validate(summary.tool_run_artifact.model_dump(mode="json"))
    assert round_trip.model_dump(mode="json") == summary.tool_run_artifact.model_dump(mode="json")
    assert len(provider.calls) == calls_before_readback


def test_p36_n4_failed_required_atom_persists_its_closed_failure_signal_without_prose() -> None:
    atoms = tuple(
        AnalystAtom(
            function=atom.function,
            claim_type=atom.claim_type,
            text="the saved scope contains 4 elements" if atom.function == "scope_coverage" else atom.text,
        )
        for atom in _n4_atoms_for_role("risk_management_agent", 8)
    )

    completed, recovery_code = runner._complete_k3_analyst_note_with_outcome(
        _k3_deterministic_role("risk_management_agent"),
        AnalystNote(observation=(), why_it_matters=(), what_to_verify=(), atoms=atoms),
        _p36_risk_gate_results(),
    )

    assert completed.analysis_status == "withheld_by_review"
    assert completed.analyst_note_failure_code == "no_facts_number"
    assert recovery_code == "no_facts_number"
    assert completed.live_report_markdown is None
    assert "saved scope contains" not in repr(completed)


def test_p36_n4_required_atom_failure_freezes_its_closed_code_without_atom_text() -> None:
    """D. Generic analyst behaviour, on a dispatching public analyst."""

    broken_function = sorted(runner.N4_REQUIRED_ROLE_FUNCTIONS[DISPATCHING_ROLE])[0]
    atoms = _n4_atoms_for_role(DISPATCHING_ROLE, 8)
    failed_payload = json.dumps(
        {
            "atoms": [
                {
                    "function": atom.function,
                    "claim_type": atom.claim_type,
                    "text": "the saved scope contains 4 elements" if atom.function == broken_function else atom.text,
                }
                for atom in atoms
            ]
        }
    )
    provider = _P36RiskLoopProvider(role_name=DISPATCHING_ROLE, note_sequence=(failed_payload, failed_payload))
    summary = _p36_public_lane_summary(provider, report_generated_at=datetime(2026, 7, 22, tzinfo=UTC))

    role = _p36_role_summary(summary)
    assert role.analysis_status == "withheld_by_review"
    assert role.analyst_note_failure_code == "no_facts_number"
    assert "saved scope contains" not in summary.model_dump_json()
    assert len(_p36_calls_for(provider)) == 3
    assert summary.tool_run_artifact is not None
    frozen_role = next(item for item in summary.tool_run_artifact.audited_findings if item.role_name == DISPATCHING_ROLE)
    assert frozen_role.analyst_note_failure_code == "no_facts_number"


@pytest.mark.parametrize(
    "failure_kind",
    (
        "cross_atom_reference",
    ),
)
def test_p36_n4_required_atom_failures_recover_or_freeze_without_model_text(
    failure_kind: str,
) -> None:
    """D. Generic analyst behaviour, on a dispatching public analyst."""

    required = tuple(sorted(runner.N4_REQUIRED_ROLE_FUNCTIONS[DISPATCHING_ROLE]))
    atoms = list(_n4_atoms_for_role(DISPATCHING_ROLE, 8))
    bad_atom = AnalystAtom(
        function=required[0],
        claim_type="evidential",
        text="The previous item describes uncertainty within the saved evidence scope",
    )
    atoms = [bad_atom if atom.function == required[0] else atom for atom in atoms]
    expected_outcome = {
        "function": required[0],
        "claim_type": "evidential",
        "outcome_code": "note_clause_punctuation",
    }
    failed_payload = json.dumps(
        {
            "atoms": [
                {"function": atom.function, "claim_type": atom.claim_type, "text": atom.text}
                for atom in atoms
            ]
        }
    )
    provider = _P36RiskLoopProvider(role_name=DISPATCHING_ROLE, note_sequence=(failed_payload, failed_payload))
    summary = _p36_public_lane_summary(provider, report_generated_at=datetime(2026, 7, 22, tzinfo=UTC))

    role = _p36_role_summary(summary)
    assert role.analysis_status == "withheld_by_review"
    assert role.live_report_markdown is None
    assert len(_p36_calls_for(provider)) == 3
    assert summary.tool_run_artifact is not None
    frozen_role = next(item for item in summary.tool_run_artifact.audited_findings if item.role_name == DISPATCHING_ROLE)
    assert expected_outcome in tuple(item.model_dump() for item in frozen_role.analyst_atom_outcomes)
    assert bad_atom.text not in summary.model_dump_json()


def test_p36_n4_atom_outcomes_default_empty_for_historical_frozen_artifacts() -> None:
    provider = _P36RiskLoopProvider()
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 22, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )
    assert summary.tool_run_artifact is not None
    payload = summary.tool_run_artifact.model_dump(mode="json")
    for finding in payload["audited_findings"]:
        finding.pop("analyst_atom_outcomes", None)

    historical = SavedToolMediatedRunArtifactRead.model_validate(payload)
    assert all(not finding.analyst_atom_outcomes for finding in historical.audited_findings)


@pytest.mark.parametrize(
    ("availability", "display_status"),
    tuple(runner._N4_RESULT_DISPLAY_STATUSES.items()),
)
def test_p36_n4_table_uses_closed_display_status_for_every_tool_availability(
    availability: str,
    display_status: str,
) -> None:
    result = next(item for item in _p36_risk_gate_results() if item.tool_name == "calc_exposure_delta")
    rows = runner._n4_function_table_rows(
        "risk_management_agent",
        (AnalystAtom(function="scope_coverage", claim_type="evidential", text=_k3_clause(25)),),
        (replace(result, availability=availability),),
    )

    assert rows == tuple(row for row in rows if row.endswith(f"| {display_status} |"))


def test_p36_track2_binding_map_is_role_scoped_and_anchor_safe() -> None:
    expected = {
        (role_name, function)
        for role_name, functions in runner.N4_ROLE_FUNCTIONS.items()
        for function in functions
    }

    assert len(runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS) == 22
    assert set(runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS) == expected
    for key, binding in runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS.items():
        role_name, function = key
        assert binding.fact_keys
        assert binding.fact_keys[0] not in runner._N4_SYNTHETIC_FACT_KEYS
        assert binding.fact_keys[0] in runner._N4_TOOL_VALUE_FACT_KEYS[binding.tool_name]
        assert set(binding.fact_keys).issubset(runner._N4_TOOL_VALUE_FACT_KEYS[binding.tool_name])
        assert default_tool_registry()[binding.tool_name].allows_role(role_name)
        if function in runner.N4_REQUIRED_ROLE_FUNCTIONS[role_name]:
            assert binding.fact_keys[0] not in {"availability_category", "freshness_category", "as_of_date"}

    assert not any(
        binding.tool_name == "calc_option_structure"
        for binding in runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS.values()
    )
    assert not any(
        binding.tool_name == "calc_scenario_exposure"
        for binding in runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS.values()
    )
    assert runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS[("risk_management_agent", "dominant_limitation")].tool_name != runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS[("technical_analyst", "dominant_limitation")].tool_name


@pytest.mark.parametrize("role_name", ("fundamentals_analyst", "news_analyst"))
def test_p36_request4_dominant_limitation_bindings_render_summary_key_alone(role_name: str) -> None:
    binding = runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS[(role_name, "dominant_limitation")]
    assert binding.tool_name == "calc_freshness_inventory"
    assert binding.fact_keys == ("dominant_limitation",)

    evidence = _public_calculation_evidence(
        include_eod=True,
        include_statement_prior=True,
        include_macro_prior=True,
    )
    result = execute_tool_request(
        ToolRequest(tool_name=binding.tool_name, requesting_role=role_name),
        evidence=evidence,
    )
    assert any(row["fact_key"] == "dominant_limitation" for row in result.summary_payload["value_labels"])
    rows = runner._n4_function_table_rows(
        role_name,
        (AnalystAtom(function="dominant_limitation", claim_type="evidential", text=_k3_clause(25)),),
        (result,),
    )
    assert len(rows) == 1
    assert "Primary limitation" in rows[0]
    assert "Lane freshness" not in rows[0]
    assert "Input freshness" not in rows[0]


def test_p36_track2_renderer_emits_every_available_fact_key_in_reviewed_order() -> None:
    atoms = (AnalystAtom(function="scope_coverage", claim_type="evidential", text=_k3_clause(25)),)
    result = next(item for item in _p36_risk_gate_results() if item.tool_name == "calc_exposure_delta")
    rows = runner._n4_function_table_rows("risk_management_agent", atoms, (result,))
    values = tuple(row.split("|")[2].strip() for row in rows)

    assert len(values) == 5
    assert values == (
        "Semiconductors",
        "100.00 dollars",
        "50.0 percent",
        "120.00 dollars",
        "60.0 percent",
    )

    payload = dict(result.summary_payload)
    payload["value_labels"] = tuple(
        row for row in payload["value_labels"] if row["fact_key"] != "after_percent"
    )
    missing_one = replace(result, summary_payload=payload)
    degraded_rows = runner._n4_function_table_rows("risk_management_agent", atoms, (missing_one,))
    assert len(degraded_rows) == 4
    assert all("No reviewed evidence was available" not in row for row in degraded_rows)

    empty = replace(result, summary_payload={**payload, "value_labels": ()})
    empty_rows = runner._n4_function_table_rows("risk_management_agent", atoms, (empty,))
    assert len(empty_rows) == 1
    assert "No reviewed evidence was available" in empty_rows[0]


def test_p36_track2_exposure_scope_is_backend_pinned() -> None:
    registry = default_tool_registry()
    pinned = runner._validate_p36_risk_calc_request({"tool_id": "C1", "args": {}}, registry=registry)
    assert pinned is not None
    assert pinned.args == {"scope_category": "industry"}
    assert runner._validate_p36_risk_calc_request(
        {"tool_id": "C1", "args": {"scope_category": "sector"}},
        registry=registry,
    ) is None


# --- dated attribution: a grounded figure must survive to the reader ------------


def _calc_results_for(role_name: str, evidence):
    return tuple(
        execute_tool_request(
            ToolRequest(tool_name=tool_name, requesting_role=role_name),
            evidence=evidence,
            registry=default_tool_registry(),
            contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
        )
        for tool_name in runner.P36_PUBLIC_ROLE_CALC_TOOL_IDS[role_name].values()
    )


def _reader_rows(role_name: str, results) -> tuple[str, ...]:
    from app.schemas.reports import _reader_facing_evidence_line
    from app.services.agent_team.auditing.analyst_note import N4_ROLE_FUNCTIONS

    atoms = tuple(
        AnalystAtom(function=function, claim_type="evidential", text="x")
        for function in sorted(N4_ROLE_FUNCTIONS[role_name])
    )
    rendered = (
        _reader_facing_evidence_line(tuple(cell.strip() for cell in row.strip().split("|")[1:-1]))
        for row in runner._n4_function_table_rows(role_name, atoms, results)
    )
    return tuple(row for row in rendered if row is not None)


def test_market_history_calculations_carry_the_last_bar_they_used() -> None:
    """The attribution date is the session the figures rest on.

    NOT the section's own as_of: a section collected after the final session would
    date these figures to a day they were not observed on.
    """

    evidence = _public_calculation_evidence(include_eod=True)
    bars, section = calculation_tools._frozen_eod_bars(evidence)
    results = {
        result.tool_name: result
        for result in _calc_results_for("technical_analyst", evidence)
    }

    for tool_name in (
        "calc_price_range_position",
        "calc_return_windows",
        "calc_drawdown_stats",
        "calc_volatility_stats",
        "calc_ma_relationships",
    ):
        result = results[tool_name]
        assert result.status == "ok", tool_name
        assert result.as_of is not None, tool_name
        assert result.as_of.date() == bars[-1].bar_date, tool_name

    assert section is not None and section.as_of is not None


def test_a_grounded_market_history_row_reaches_the_reader_with_its_date() -> None:
    """schemas/reports.py:3456 drops any row whose attribution says "as-of
    unavailable". Every calculation row said exactly that, so a fully grounded
    figure was computed, validated, rendered -- and then discarded at projection.
    """

    evidence = _public_calculation_evidence(include_eod=True)
    results = _calc_results_for("technical_analyst", evidence)
    bars, _section = calculation_tools._frozen_eod_bars(evidence)
    rows = _reader_rows("technical_analyst", results)

    assert rows, "a grounded technical row must survive the reader projection"
    dated = bars[-1].bar_date.isoformat()
    assert any(dated in row for row in rows), rows[:3]
    assert not any("as-of unavailable" in row for row in rows)


def test_the_event_window_attributes_to_an_event_date_not_the_build_time() -> None:
    """source_snapshot.generated_at is when the PACKAGE was built. Attributing a
    dated observation to it names a moment no event occurred at -- in this fixture
    it sits months after the newest reviewed event.
    """

    evidence = _public_calculation_evidence(include_eod=True, include_macro_prior=True)
    results = {result.tool_name: result for result in _calc_results_for("news_analyst", evidence)}
    event_window = results["calc_event_window"]
    build_date = evidence.source_snapshot.generated_at.date()

    assert event_window.status == "ok"
    assert event_window.as_of is not None
    assert event_window.as_of.date() != build_date
    rendered_dates = {
        row["value_label"]
        for row in event_window.summary_payload["value_labels"]
        if row.get("fact_key") == "event_date"
    }
    assert event_window.as_of.date().isoformat() in rendered_dates
    assert build_date.isoformat() not in event_window.summary_payload["as_of_labels"]


def test_every_calculation_as_of_is_a_widened_date_never_a_timestamp() -> None:
    """The widening must be a CHECKABLE INVARIANT, not a convention.

    Five rendering paths call .date() and narrow midnight away. The sixth --
    _frozen_tool_result -- writes the raw datetime into an immutable record, where
    a later reader cannot tell a widened DATE from an observed TIME. ToolResult.as_of
    is typed datetime and other producers set genuine timestamps, so nothing in the
    type stops one arriving here.

    Artifacts cannot be corrected by a better decision later, so this is pinned
    rather than documented: a calculation as_of is always midnight UTC, and a real
    observation time reaching this field fails here instead of being frozen.

    Derived from the reviewed catalogue, not a retyped list, so a calculation added
    later is covered without anyone remembering to add it.
    """

    from datetime import UTC, time, timedelta

    from app.services.agent_team.orchestration.calculation_prefix import (
        p36_reviewed_calculation_invocations,
    )

    evidence = _public_calculation_evidence(
        include_eod=True, include_statement_prior=True, include_macro_prior=True
    )
    registry = default_tool_registry()
    dated = 0
    for invocation in p36_reviewed_calculation_invocations():
        result = execute_tool_request(
            ToolRequest(tool_name=invocation.tool_name, requesting_role=invocation.role_name),
            evidence=evidence,
            registry=registry,
            contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
        )
        if result.as_of is None:
            continue
        dated += 1
        assert result.as_of.utcoffset() == timedelta(0), invocation.tool_name
        assert result.as_of.time() == time.min, (
            f"{invocation.tool_name} froze an observation TIME; a calculation knows only a date"
        )

    # A vacuous invariant passes forever and protects nothing.
    assert dated > 0, "no calculation carried an as_of; this test proved nothing"


def _dominant_limitation_row(result) -> str | None:
    return next(
        (
            row["value_label"]
            for row in result.summary_payload["value_labels"]
            if row.get("fact_key") == "dominant_limitation"
        ),
        None,
    )


def _date_named_by(statement: str) -> str | None:
    found = re.findall(r"\d{4}-\d{2}-\d{2}", statement)
    assert len(found) <= 1, f"a dominant statement may name at most one date: {statement!r}"
    return found[0] if found else None


def _freshness_inventory_for(role_name: str, evidence):
    return execute_tool_request(
        ToolRequest(tool_name="calc_freshness_inventory", requesting_role=role_name),
        evidence=evidence,
        registry=default_tool_registry(),
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )


def test_a_tier_four_dominant_limitation_reaches_the_reader_with_the_date_it_names() -> None:
    """The whole point of C15 being conditional rather than undated.

    "All reviewed public lanes ... with the oldest observation dated X" names X.
    That is an exact frozen observation, so the row is offerable and X is the
    attribution -- not the newest lane, not the build time.
    """

    evidence = _public_calculation_evidence(include_eod=True, include_statement_prior=True)
    result = _freshness_inventory_for("fundamentals_analyst", evidence)
    statement = _dominant_limitation_row(result)

    assert statement is not None and "oldest observation dated" in statement
    named = _date_named_by(statement)
    assert named is not None
    assert result.as_of is not None
    assert result.as_of.date().isoformat() == named

    rows = _reader_rows("fundamentals_analyst", (result,))
    assert rows, "a dated dominant limitation must survive the reader projection"
    assert any(named in row and statement in row for row in rows), rows


def test_a_tier_three_dominant_limitation_dates_from_the_lane_it_names() -> None:
    """"... is the oldest input this section rests on, observed X" names X, which is
    the WINNING lane's own observation and not the oldest across the inventory.
    """

    evidence = _public_calculation_evidence(include_eod=True, include_macro_prior=True)
    result = _freshness_inventory_for("news_analyst", evidence)
    statement = _dominant_limitation_row(result)

    assert statement is not None and "is the oldest input this section rests on" in statement
    named = _date_named_by(statement)
    assert named is not None
    assert result.as_of is not None and result.as_of.date().isoformat() == named

    rows = _reader_rows("news_analyst", (result,))
    assert any(statement in row and named in row for row in rows), rows


def test_an_undated_dominant_limitation_is_refused_though_a_sibling_row_is_dated() -> None:
    """The negative case, and the sibling date is the whole point.

    "public technical context was not reviewed for this report" names no
    observation. Another lane in the SAME inventory is dated, and borrowing its
    date would attribute a sentence about an absent lane to a different lane's
    observation -- a wrong date on a true sentence. The row stays non-offerable.
    """

    evidence = _public_calculation_evidence(include_eod=True)
    result = _freshness_inventory_for("technical_analyst", evidence)
    statement = _dominant_limitation_row(result)

    assert statement is not None and "was not reviewed for this report" in statement
    assert _date_named_by(statement) is None
    assert result.as_of is None

    dated_siblings = tuple(
        row
        for row in result.summary_payload["value_labels"]
        if row.get("fact_key") == "humanized_recency_label"
    )
    assert dated_siblings, "this fixture must carry a dated sibling or it proves nothing"

    assert _reader_rows("technical_analyst", (result,)) == ()


@pytest.mark.parametrize(
    ("role_name", "evidence_kwargs"),
    (
        ("fundamentals_analyst", {"include_eod": True, "include_statement_prior": True}),
        ("fundamentals_analyst", {}),
        ("news_analyst", {"include_eod": True, "include_macro_prior": True}),
        ("news_analyst", {}),
        ("technical_analyst", {"include_eod": True}),
        ("technical_analyst", {}),
    ),
)
def test_the_inventory_as_of_is_always_the_date_its_own_statement_names(
    role_name: str,
    evidence_kwargs: dict,
) -> None:
    """Derived from the emitted sentence, so the rule cannot drift from the text.

    Whatever ranking produces, the attribution equals the date the statement names,
    and is absent exactly when the statement names none.
    """

    result = _freshness_inventory_for(role_name, _public_calculation_evidence(**evidence_kwargs))
    statement = _dominant_limitation_row(result)
    named = _date_named_by(statement) if statement else None

    if named is None:
        assert result.as_of is None, (role_name, statement)
    else:
        assert result.as_of is not None and result.as_of.date().isoformat() == named, (role_name, statement)


def test_the_event_window_row_reaches_the_reader_with_its_event_date() -> None:
    """C14's reader regression, direct rather than inferred from the as_of alone.

    The attribution must be the frozen event date the row is about; the package's
    build time must appear nowhere in what the reader receives.
    """

    evidence = _public_calculation_evidence(include_eod=True, include_macro_prior=True)
    event_window = execute_tool_request(
        ToolRequest(tool_name="calc_event_window", requesting_role="news_analyst"),
        evidence=evidence,
        registry=default_tool_registry(),
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )
    build_date = evidence.source_snapshot.generated_at.date().isoformat()
    rendered_event_dates = {
        row["value_label"]
        for row in event_window.summary_payload["value_labels"]
        if row.get("fact_key") == "event_date"
    }

    rows = _reader_rows("news_analyst", (event_window,))
    assert rows, "a grounded event-window row must survive the reader projection"
    assert event_window.as_of is not None
    attributed = event_window.as_of.date().isoformat()
    assert attributed in rendered_event_dates
    assert all(attributed in row for row in rows), rows
    assert not any(build_date in row for row in rows), rows


# --- fetch-turn preparation: reviewed, INACTIVE, and pinned as inactive --------

_ACTIVATION_PENDING = "v5 activation: requires SavedN4RoleEvidenceBasisRead (Codex C)"


def _contract_text(request) -> str:
    return " ".join(message.content for message in request.messages)


def _public_request(role_name: str, *, iteration: int, role_results=()):
    return runner._p36_public_provider_request(
        role_name,
        role_results,
        evidence_refs=("trade_intent_summary",),
        provider=_P36PublicLoopProvider(),
        iteration=iteration,
    )


def _risk_request(*, iteration: int, role_results=()):
    return runner._p36_risk_provider_request(
        role_results,
        evidence_refs=("trade_intent_summary",),
        provider=_P36RiskLoopProvider(note_sequence=("{}",)),
        iteration=iteration,
    )


def test_every_live_request_still_advertises_both_response_forms() -> None:
    """The load-bearing test of this checkpoint: nothing was activated.

    An earlier revision wired the fetch requirement into these three builders and
    Codex B refused it. The backend directory is volume-mounted into the running
    container, so a builder left switched here is a builder switched on the next
    live run -- the refused behaviour would ship without a commit.
    """

    requests = [
        _risk_request(iteration=1),
        _risk_request(iteration=runner.P36_RISK_MAX_PROVIDER_CALLS),
        runner._p36_pm_provider_request((), (), provider=_P36PmLoopProvider(), iteration=1),
    ]
    requests.extend(
        _public_request(role_name, iteration=iteration)
        for role_name in runner.P36_PUBLIC_ROLE_CALC_TOOL_IDS
        for iteration in (1, runner.P36_PUBLIC_MAX_PROVIDER_CALLS)
    )

    for request in requests:
        contract = _contract_text(request)
        assert "Return either JSON object" in contract, request.request_id
        assert "Do not return an AnalystNote on this turn" not in contract, request.request_id
        assert "Do not return a PmSynthesis on this turn" not in contract, request.request_id


def test_every_live_request_still_advertises_the_unfiltered_manifest() -> None:
    """The filtered helper exists and no live path uses it.

    Advertising the filtered set is part of the refused change, not part of this
    one: it alters what the model is offered, which is exactly what must not move
    before the basis carrier exists.
    """

    for role_name, declared in runner.P36_PUBLIC_ROLE_CALC_TOOL_IDS.items():
        contract = _contract_text(_public_request(role_name, iteration=1))
        for tool_id in declared:
            assert repr(tool_id) in contract, f"{role_name} stopped advertising {tool_id}"


def test_the_authorized_fetchable_sets_are_exactly_these() -> None:
    """Pinned values AND the reason for them, so a drift shows which half moved."""

    assert runner.p36_authorized_fetchable_calculation_ids("technical_analyst") == (
        "C6", "C7", "C8", "C9", "C10", "C15",
    )
    assert runner.p36_authorized_fetchable_calculation_ids("fundamentals_analyst") == ("C15",)
    assert runner.p36_authorized_fetchable_calculation_ids("news_analyst") == ("C14", "C15")

    # Derived independently of the literals above: every id kept is authorized for
    # its role and not dormant, and every id dropped fails one of those two.
    registry = default_tool_registry()
    for role_name, declared in runner.P36_PUBLIC_ROLE_CALC_TOOL_IDS.items():
        kept = set(runner.p36_authorized_fetchable_calculation_ids(role_name))
        for tool_id, tool_name in declared.items():
            entry = registry.get(tool_name)
            eligible = (
                entry is not None
                and entry.allows_role(role_name)
                and tool_name not in runner.P36_PUBLIC_DORMANT_CALC_TOOLS
            )
            assert (tool_id in kept) is eligible, f"{role_name}/{tool_id}"


def test_the_filter_drops_only_source_rights_dormancy_today() -> None:
    """Technical is unchanged, so the filter is not a blanket narrowing.

    Fundamentals loses two of three and news one of three -- exactly the dormant
    calculations, and exactly the ids whose prompts describe them as the role's job.
    """

    for role_name, declared in runner.P36_PUBLIC_ROLE_CALC_TOOL_IDS.items():
        dropped = {
            tool_name
            for tool_id, tool_name in declared.items()
            if tool_id not in runner.p36_authorized_fetchable_calculation_ids(role_name)
        }
        assert dropped <= set(runner.P36_PUBLIC_DORMANT_CALC_TOOLS), role_name

    assert runner.p36_authorized_fetchable_calculation_ids("technical_analyst") == tuple(
        runner.P36_PUBLIC_ROLE_CALC_TOOL_IDS["technical_analyst"]
    )


def test_the_turn_predicate_holds_its_two_surviving_conditions() -> None:
    """Unwired, so this pins the shape rather than any behaviour.

    The third condition -- a refused result releasing the requirement -- is
    SUPERSEDED by Codex B and is deliberately not asserted here. Reactivating this
    function as written would reinstate it.
    """

    assert not runner.p36_requires_calculation_turn(
        fetchable_calculation_ids=("C6",), role_results=(), iteration=3, max_provider_calls=3
    ), "the last call refuses tool requests; demanding a fetch there deadlocks the role"
    assert not runner.p36_requires_calculation_turn(
        fetchable_calculation_ids=(), role_results=(), iteration=1, max_provider_calls=3
    ), "a role with nothing fetchable must still be able to write"
    assert runner.p36_requires_calculation_turn(
        fetchable_calculation_ids=("C6",), role_results=(), iteration=1, max_provider_calls=3
    )


def test_the_readable_prompt_vocabulary_covers_every_frozen_version() -> None:
    """Append-only. An artifact is immutable, so a version dropped from the
    vocabulary makes a real saved report unreadable with no way to re-mint it.
    """

    from app.services.agent_team.auditing import v3_value_gates as gates

    assert gates.P36_ROLE_PROMPT_VERSION in gates.P36_ROLE_PROMPT_VERSIONS
    assert gates.P36_PM_PROMPT_VERSION in gates.P36_PM_PROMPT_VERSIONS
    assert {
        "p36-role-analysis-v1",
        "p36-role-analysis-v2",
        "p36-role-analysis-v3",
        "p36-role-analysis-v4",
    } <= gates.P36_ROLE_PROMPT_VERSIONS


def _frozen_gate_artifact(*, risk_prompt_version: str, markdown: str, role_results):
    """A duck-typed frozen artifact. validate_frozen_artifact_gate_set reads it
    entirely through getattr, so this exercises the real selection.
    """

    from types import SimpleNamespace

    from app.services.agent_team.auditing import v3_value_gates as gates

    return SimpleNamespace(
        artifact_schema_version=gates.P36_ARTIFACT_SCHEMA_VERSION,
        tool_results=role_results,
        provider_runs=(
            SimpleNamespace(role_name="risk_management_agent", prompt_version=risk_prompt_version),
        ),
        audited_findings=(
            SimpleNamespace(role_name="risk_management_agent", live_report_markdown=markdown),
        ),
        pm_synthesis=None,
    )


@pytest.mark.parametrize(
    "risk_prompt_version",
    ("p36-role-analysis-v3", "p36-role-analysis-v4", "p36-role-analysis-v5"),
)
def test_a_historical_risk_section_still_reads_back(risk_prompt_version: str) -> None:
    """The go/no-go for selecting risk by role instead of by version.

    If a risk section frozen under an older prompt version cannot pass today's risk
    validator, the validators are not version-tolerant and the whole approach is
    wrong. It passes: a valid section reads back under every readable version.
    """

    from app.services.agent_team.auditing.v3_value_gates import validate_frozen_artifact_gate_set

    results = _p36_risk_gate_results()
    artifact = _frozen_gate_artifact(
        risk_prompt_version=risk_prompt_version,
        markdown=_p36_risk_section(include_values=True),
        role_results=results,
    )

    validate_frozen_artifact_gate_set(artifact)


@pytest.mark.parametrize(
    "risk_prompt_version",
    ("p36-role-analysis-v3", "p36-role-analysis-v4", "p36-role-analysis-v5"),
)
def test_the_risk_validator_runs_whatever_version_froze_the_section(
    risk_prompt_version: str,
) -> None:
    """The downgrade this closes, pinned as a rejection rather than an argument.

    Comparing a frozen run's prompt_version against the CURRENT constant meant each
    bump silently moved the previous version's risk sections onto the generic
    value-bearing validator. Measured before the change: this bare section read back
    CLEAN under v3 and was rejected under v4 — same section, same results, different
    validator, no error to notice. The public branch never had a version test, so
    three of four roles were already revalidated across versions.
    """

    from app.services.agent_team.auditing.v3_value_gates import (
        validate_frozen_artifact_gate_set,
        validate_p36_risk_analysis_section,
        validate_v3_value_bearing_markdown,
    )

    results = _p36_risk_gate_results()
    bare = "#### Risk\n\nnothing."

    # The premise: these two validators disagree about this section, so which one
    # runs is observable rather than a matter of opinion.
    assert validate_p36_risk_analysis_section(markdown=bare, role_results=results) is not None
    assert validate_v3_value_bearing_markdown(markdown=bare, role_results=results) is None

    with pytest.raises(ValueError):
        validate_frozen_artifact_gate_set(
            _frozen_gate_artifact(
                risk_prompt_version=risk_prompt_version,
                markdown=bare,
                role_results=results,
            )
        )


def test_every_frozen_result_appears_exactly_once_and_keeps_its_order() -> None:
    """The registrar's observable contract.

    Loop results are now REGISTERED rather than extended onto the artifact, so
    every result carries an artifact-local index the basis seam can point at. That
    must not change what the artifact holds: same objects, same order, each exactly
    once. Identity keying is what makes "exactly once" safe -- two calculations can
    be field-identical, and a value key would collapse them onto one index.
    """

    evidence = _public_calculation_evidence(
        include_eod=True, include_statement_prior=True, include_macro_prior=True
    )
    state = runner.run_tool_mediated_agent_team(
        evidence,
        registry=default_tool_registry(),
        llm_provider=_P36GateSurvivalLoopProvider(),
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
        report_generated_at=datetime(2026, 7, 20, tzinfo=UTC),
    )

    identities = [id(result) for result in state.tool_results]
    assert len(identities) == len(set(identities)), "a result was registered twice"

    # Field-identical results are common -- the same refusal carrier for two roles,
    # the same unavailable envelope twice. They must stay distinct entries.
    assert len(state.tool_results) >= len({
        (r.tool_name, r.role_name, r.status, r.contract_version) for r in state.tool_results
    })


class _P36TotalOutageProvider:
    """Every call fails. Nothing the model does can reach the figures section."""

    provider_name = "p36-total-outage-fake"
    model = "p36-total-outage-model"

    def complete(self, request):
        return LLMProviderResponse(
            request_id=request.request_id, role_name=request.role_name,
            status="provider_unavailable", provider=self.provider_name, model=self.model,
            prompt_version=request.prompt_version, content_markdown=None, is_mock=True,
            finish_reason="stop",
        )


def _figures_shape(summary) -> tuple[int, int, int]:
    artifact = summary.tool_run_artifact
    assert artifact is not None
    figures = summary.deterministic_figures
    assert figures is not None
    calc_envelopes = sum(1 for r in artifact.tool_results if r.tool_name.startswith("calc_"))
    return calc_envelopes, figures.figure_row_count, figures.contributing_tool_result_count


def _seeded_summary(**kwargs):
    return build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(
            include_eod=True, include_statement_prior=True, include_macro_prior=True
        ),
        registry=default_tool_registry(),
        report_generated_at=datetime(2026, 7, 20, tzinfo=UTC),
        **kwargs,
    )


def test_the_deterministic_path_keeps_its_figures_shape() -> None:
    assert _figures_shape(_seeded_summary()) == (19, 74, 14)


def test_a_p36_live_path_freezes_the_same_figures() -> None:
    """Seeded before any provider request exists, so the section is identical."""

    live = _seeded_summary(
        llm_provider=_P36GateSurvivalLoopProvider(),
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )
    deterministic_rows, live_rows = _figures_shape(_seeded_summary())[1], _figures_shape(live)[1]
    assert live_rows == deterministic_rows == 74


def test_a_total_provider_outage_cannot_remove_the_figures() -> None:
    """P36-CALC-FIX-1, closed. The figures used to depend on provider outcome:
    with no prefix on live lanes, a model-requested tool call was the only source
    of a calculation, so an outage produced 0 calculations and 0 figures.
    """

    outage = _seeded_summary(
        llm_provider=_P36TotalOutageProvider(),
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )
    envelopes, rows, contributors = _figures_shape(outage)
    assert (envelopes, rows, contributors) == (19, 74, 14)


def test_the_legacy_live_lane_still_receives_no_prefix() -> None:
    """Legacy freezes legacy prompt versions; seeding it would force every legacy
    report onto the P36 contract. That exclusion is preserved exactly.
    """

    legacy = _seeded_summary(
        llm_provider=_P36GateSurvivalLoopProvider(), live_provider_enabled=True
    )
    artifact = legacy.tool_run_artifact
    # Unconditional. Guarding on the artifact meant losing it entirely satisfied
    # the test -- a run that froze nothing would have "proved" the exclusion.
    assert artifact is not None
    assert artifact.tool_results
    assert not any(r.tool_name.startswith("calc_") for r in artifact.tool_results)


class _P36NoteOnlyProvider:
    """Never fetches. Whatever a role is served, it was served by seeding."""

    provider_name = "p36-note-only-fake"
    model = "p36-note-only-model"

    def complete(self, request):
        atoms = _n4_atoms_for_role(request.role_name, 13)
        content = json.dumps(
            {"atoms": [{"function": a.function, "claim_type": a.claim_type, "text": a.text} for a in atoms]}
        )
        return LLMProviderResponse(
            request_id=request.request_id, role_name=request.role_name, status="ok",
            provider=self.provider_name, model=self.model, prompt_version=request.prompt_version,
            content_markdown=content, is_mock=True, finish_reason="stop",
        )


def test_each_enabled_analyst_is_served_exactly_its_reviewed_prefix_subset() -> None:
    """EXACT equality per role, against the reviewed manifest.

    The earlier version proved only that every pointer resolved to the same role
    and that some calculation existed somewhere -- it would have passed with one
    analyst served nothing, or served half its subset. The provider here never
    fetches, so whatever a role holds was put there by seeding and can be compared
    to the manifest directly.
    """

    from app.services.agent_team.orchestration.calculation_prefix import (
        p36_reviewed_calculation_invocations,
    )

    artifact = _seeded_summary(
        llm_provider=_P36NoteOnlyProvider(),
        p36_public_live_enabled=True,
    ).tool_run_artifact
    assert artifact is not None
    results = tuple(artifact.tool_results)

    expected_by_role: dict[str, set[str]] = {}
    for invocation in p36_reviewed_calculation_invocations():
        expected_by_role.setdefault(invocation.role_name, set()).add(invocation.tool_name)

    checked = 0
    for finding_set in artifact.audited_findings:
        role_name = finding_set.role_name
        if role_name not in runner.P36_PUBLIC_ROLE_CALC_TOOL_IDS:
            continue
        basis = finding_set.evidence_basis
        assert basis is not None, role_name
        indices = basis.served_tool_result_indices
        assert len(indices) == len(set(indices)), role_name
        served_calcs = {
            results[index].tool_name
            for index in indices
            if results[index].tool_name.startswith("calc_")
        }
        assert served_calcs == expected_by_role[role_name], (role_name, served_calcs)
        checked += 1
    assert checked == len(runner.P36_PUBLIC_ROLE_CALC_TOOL_IDS), checked


def test_a_served_prefix_result_keeps_the_index_it_was_registered_at() -> None:
    """The SAME objects, located by identity.

    The earlier version passed calculation_prefix=None, so it proved only that
    unrelated results had distinct Python ids. This builds one explicit prefix,
    hands that exact tuple to the run, and finds each object again with `is`.

    If seeding reconstructed equal results instead of reusing these, the basis
    would point at one object while the artifact froze another -- two answers to
    which result grounded a claim.
    """

    from app.services.agent_team.orchestration.calculation_prefix import (
        build_p36_calculation_prefix,
    )

    evidence = _public_calculation_evidence(
        include_eod=True, include_statement_prior=True, include_macro_prior=True
    )
    prefix = build_p36_calculation_prefix(evidence, registry=default_tool_registry())
    assert prefix

    state = runner.run_tool_mediated_agent_team(
        evidence,
        registry=default_tool_registry(),
        llm_provider=_P36NoteOnlyProvider(),
        p36_public_live_enabled=True,
        report_generated_at=datetime(2026, 7, 20, tzinfo=UTC),
        calculation_prefix=prefix,
    )

    index_of: dict[int, int] = {}
    for prefix_result in prefix:
        occurrences = [
            index for index, result in enumerate(state.tool_results) if result is prefix_result
        ]
        assert len(occurrences) == 1, (prefix_result.tool_name, len(occurrences))
        index_of[id(prefix_result)] = occurrences[0]

    enabled = set(runner.P36_PUBLIC_ROLE_CALC_TOOL_IDS)
    checked = 0
    for finding_set in state.audited_findings:
        if finding_set.role_name not in enabled:
            continue
        basis = finding_set.evidence_basis
        assert basis is not None, finding_set.role_name
        for prefix_result in prefix:
            if prefix_result.role_name != finding_set.role_name:
                continue
            assert index_of[id(prefix_result)] in basis.served_tool_result_indices, (
                finding_set.role_name,
                prefix_result.tool_name,
            )
            checked += 1
    assert checked, "no role-bound prefix object was checked against a basis"


def test_a_disabled_analyst_is_not_served_its_prefix_subset() -> None:
    """Risk's lane is off here, so its prefix results are frozen for provenance and
    served to nobody -- present in tool_results, absent from every served subset.
    """

    artifact = _seeded_summary(
        llm_provider=_P36GateSurvivalLoopProvider(),
        p36_public_live_enabled=True,
    ).tool_run_artifact
    assert artifact is not None
    results = tuple(artifact.tool_results)

    assert any(
        r.role_name == "risk_management_agent" and r.tool_name.startswith("calc_") for r in results
    ), "risk prefix results must still be frozen for provenance"
    for finding_set in artifact.audited_findings:
        basis = finding_set.evidence_basis
        if basis is None:
            continue
        for index in basis.served_tool_result_indices:
            assert results[index].role_name != "risk_management_agent"


class _P36BasisExitProvider:
    """Fetch on turn one, then produce one chosen terminal condition."""

    provider_name = "p36-basis-exit-fake"
    model = "p36-basis-exit-model"

    def __init__(self, *, exit_kind: str) -> None:
        self.exit_kind = exit_kind
        self.calls: list[str] = []

    def complete(self, request):
        self.calls.append(request.role_name)
        first = self.calls.count(request.role_name) == 1
        if first:
            ids = runner.p36_authorized_fetchable_calculation_ids(request.role_name)
            return self._ok(request, json.dumps({"tool_requests": [{"tool_id": i, "args": {}} for i in ids]}))
        if self.exit_kind == "provider_unavailable":
            return LLMProviderResponse(
                request_id=request.request_id, role_name=request.role_name,
                status="provider_unavailable", provider=self.provider_name, model=self.model,
                prompt_version=request.prompt_version, content_markdown=None, is_mock=True,
                finish_reason="stop",
            )
        if self.exit_kind == "incomplete_response":
            return LLMProviderResponse(
                request_id=request.request_id, role_name=request.role_name, status="ok",
                provider=self.provider_name, model=self.model, prompt_version=request.prompt_version,
                content_markdown="{", is_mock=True, finish_reason="length",
            )
        if self.exit_kind == "timeout":
            raise TimeoutError
        if self.exit_kind == "invalid_response":
            raise ValueError("invalid")
        if self.exit_kind == "note_unparseable":
            return self._ok(request, "not json at all")
        if self.exit_kind == "fact_contract":
            atoms = _n4_atoms_for_role(request.role_name, 13)
            payload = {"atoms": [
                {"function": a.function, "claim_type": a.claim_type, "text": a.text,
                 "fact_references": ["not a reference"]}
                for a in atoms
            ]}
            return self._ok(request, json.dumps(payload))
        if self.exit_kind == "repeated_refusal":
            return self._ok(request, json.dumps({"tool_requests": [{"tool_id": "NOPE", "args": {}}]}))
        raise AssertionError(f"unmapped exit kind {self.exit_kind}")

    def _ok(self, request, content: str):
        return LLMProviderResponse(
            request_id=request.request_id, role_name=request.role_name, status="ok",
            provider=self.provider_name, model=self.model, prompt_version=request.prompt_version,
            content_markdown=content, is_mock=True, finish_reason="stop",
        )


@pytest.mark.parametrize(
    "exit_kind",
    (
        "provider_unavailable",
        "incomplete_response",
        "timeout",
        "invalid_response",
        "note_unparseable",
        "fact_contract",
        "repeated_refusal",
    ),
)
def test_every_terminal_exit_after_a_basis_carries_it(exit_kind: str) -> None:
    """One helper, so a return added later cannot forget the carrier.

    Each of these exits returns a different finding set from a different place in
    the loop. Before the helper, the basis survived only the accepted path and the
    pre-dispatch no_evidence path; every other way out froze a role finding with no
    record of what it had been served.
    """

    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(
            include_eod=True, include_statement_prior=True, include_macro_prior=True
        ),
        registry=default_tool_registry(),
        report_generated_at=datetime(2026, 7, 20, tzinfo=UTC),
        llm_provider=_P36BasisExitProvider(exit_kind=exit_kind),
        p36_public_live_enabled=True,
    )

    artifact = summary.tool_run_artifact
    assert artifact is not None
    public = [
        item
        for item in artifact.audited_findings
        if item.role_name in runner.P36_PUBLIC_ROLE_CALC_TOOL_IDS
    ]
    assert public, "no public role ran; this test would prove nothing"
    for finding_set in public:
        assert finding_set.evidence_basis is not None, (exit_kind, finding_set.role_name)
        assert finding_set.evidence_basis.role_name == finding_set.role_name


@pytest.mark.parametrize(
    "exit_kind",
    (
        "provider_unavailable",
        "incomplete_response",
        "timeout",
        "invalid_response",
        "note_unparseable",
        "fact_contract",
        "repeated_refusal",
    ),
)
def test_every_risk_terminal_exit_after_a_basis_carries_it(
    exit_kind: str,
    p36_future_dated_risk,
) -> None:
    """A. The risk loop's own _final helper, on the future-contract fixture.

    The public sibling above proves the public loop's helper. Risk got the same
    helper when its loop was threaded, and an unexercised helper is an unproven
    one -- so the same seven exits are driven through the risk lane, where they
    are reachable only once a dated anchor exists.
    """

    provider = _P36BasisExitProvider(exit_kind=exit_kind)
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(
            include_eod=True, include_statement_prior=True, include_macro_prior=True
        ),
        registry=default_tool_registry(),
        report_generated_at=datetime(2026, 7, 20, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )

    assert summary.tool_run_artifact is not None
    # Non-vacuity: the exit was REACHED, not skipped by a role that never spoke.
    assert provider.calls.count("risk_management_agent") >= 1
    frozen_risk = next(
        item
        for item in summary.tool_run_artifact.audited_findings
        if item.role_name == "risk_management_agent"
    )
    assert frozen_risk.evidence_basis is not None, exit_kind
    assert frozen_risk.evidence_basis.role_name == "risk_management_agent"


def _basis_run():
    return build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(
            include_eod=True, include_statement_prior=True, include_macro_prior=True
        ),
        registry=default_tool_registry(),
        report_generated_at=datetime(2026, 7, 20, tzinfo=UTC),
        llm_provider=_P36GateSurvivalLoopProvider(),
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )


def test_every_new_path_finding_set_freezes_its_basis() -> None:
    """The carrier survives BOTH field-by-field rebuilds.

    The auditor rebuild and the fundamentals-floor copy each list their fields, so
    a new carrier is dropped unless it is named. This is the third carrier to meet
    that rule and the second to be caught by it.
    """

    artifact = _basis_run().tool_run_artifact
    assert artifact is not None
    by_role = {item.role_name: item for item in artifact.audited_findings}

    for role_name in ("technical_analyst", "fundamentals_analyst", "news_analyst"):
        basis = by_role[role_name].evidence_basis
        assert basis is not None, role_name
        assert basis.role_name == role_name
        assert basis.served_tool_result_indices, role_name
        assert set(basis.required_functions) <= set(basis.eligible_functions)


def test_a_frozen_basis_points_only_at_results_its_own_role_was_served() -> None:
    """Computed-but-unserved results cannot enter the served subset.

    Every index must resolve to a result belonging to that role. A calculation the
    review computed for someone else, or computed and served to nobody, has no way
    into this tuple -- it is built from the role_results that composed the request.
    """

    artifact = _basis_run().tool_run_artifact
    assert artifact is not None
    results = tuple(artifact.tool_results)

    for finding_set in artifact.audited_findings:
        basis = finding_set.evidence_basis
        if basis is None:
            continue
        for index in basis.served_tool_result_indices:
            assert results[index].role_name == finding_set.role_name
        served = {results[index].tool_name for index in basis.served_tool_result_indices}
        computed_for_role = {
            result.tool_name for result in results if result.role_name == finding_set.role_name
        }
        assert served <= computed_for_role


def test_a_dormant_calculation_never_becomes_eligible() -> None:
    """C11-C13 are dark on source rights, and the basis must not launder that.

    They are skipped before offerability is even consulted, so no amount of
    available-looking payload can make one a required function.
    """

    from app.services.agent_team.dormant_rights import P36_DORMANT_RIGHTS_POLICY
    from app.services.agent_team.n4_basis import _N4_FUNCTION_ANCHORS

    artifact = _basis_run().tool_run_artifact
    assert artifact is not None
    results = tuple(artifact.tool_results)

    # Per (role, function). A function name is not dormant on its own: news
    # anchors `verification` on calc_event_window, which is live, while
    # fundamentals anchors the same name on calc_period_change, which is not.
    dormant_pairs = {
        (role, function)
        for (role, function), (tool_name, _anchor) in _N4_FUNCTION_ANCHORS.items()
        if tool_name in P36_DORMANT_RIGHTS_POLICY
    }
    assert dormant_pairs, "no dormant-anchored function; this test would prove nothing"
    for finding_set in artifact.audited_findings:
        basis = finding_set.evidence_basis
        if basis is None:
            continue
        for function in basis.eligible_functions:
            assert (finding_set.role_name, function) not in dormant_pairs, (
                finding_set.role_name,
                function,
            )

    for result in results:
        if result.tool_name in P36_DORMANT_RIGHTS_POLICY:
            assert result.availability == "not_available", result.tool_name
            assert result.contract_version == "p36_calc_envelope_v2", result.tool_name
            assert not result.summary_payload.get("value_labels"), result.tool_name


def test_a_historical_finding_set_without_a_basis_still_reads() -> None:
    """Additive and historical-safe: omission reads as None and is never filled."""

    from app.schemas.reports import SavedToolMediatedRoleFindingSetRead

    historical = SavedToolMediatedRoleFindingSetRead.model_validate(
        {
            "role_name": "technical_analyst",
            "role_status": "completed",
            "findings": (),
            "warning_codes": (),
        }
    )
    assert historical.evidence_basis is None


def test_v5_is_readable_before_it_is_ever_emitted() -> None:
    """Readable ahead of emission, and that order is the point.

    Adding v5 to the readable set AFTER activation would leave a window in which a
    freshly minted report could not be read back. Adding it before costs nothing:
    no artifact carries it yet, and the reader is ready when one does.
    """

    from app.services.agent_team.auditing import v3_value_gates as gates

    assert "p36-role-analysis-v5" in gates.P36_ROLE_PROMPT_VERSIONS
    assert gates.P36_ROLE_PROMPT_VERSION != "p36-role-analysis-v5", (
        "emission must not advance to v5 until the reviewed v5 prompt sentence lands"
    )


def test_the_deterministic_figures_carrier_names_the_tuple_it_receives() -> None:
    """The parameter was called calculation_prefix and never held one.

    Its single caller passes the whole-run result tuple, and on live lanes no
    prefix is built at all, so `calc_at_v2=0` read as "the prefix was empty" rather
    than "no role requested a calculation". Counts are unchanged; only the name and
    the docstring are.
    """

    import inspect

    signature = inspect.signature(runner._p36_deterministic_figures_carrier)
    assert tuple(signature.parameters) == ("run_tool_results",)
    assert "calculation_prefix" not in (runner._p36_deterministic_figures_carrier.__doc__ or "").split("\n")[0]


def test_the_runtime_still_emits_v4_and_pm_v1() -> None:
    """The vocabulary is what is READABLE; these are what is EMITTED, and this
    checkpoint moves neither.
    """

    from app.services.agent_team.auditing import v3_value_gates as gates

    assert gates.P36_ROLE_PROMPT_VERSION == "p36-role-analysis-v4"
    assert gates.P36_PM_PROMPT_VERSION == "p36-pm-synthesis-v1"
    assert _risk_request(iteration=1).prompt_version == "p36-role-analysis-v4"
    for role_name in runner.P36_PUBLIC_ROLE_CALC_TOOL_IDS:
        assert _public_request(role_name, iteration=1).prompt_version == "p36-role-analysis-v4"
    pm = runner._p36_pm_provider_request((), (), provider=_P36PmLoopProvider(), iteration=1)
    assert pm.prompt_version == "p36-pm-synthesis-v1"


@pytest.mark.skip(reason=_ACTIVATION_PENDING)
def test_activation_the_first_turn_offers_only_the_fetch_form() -> None:
    """Scaffolding. Passes only after the basis carrier exists and the builders are
    wired against it -- left skipped rather than weakened to go green now.
    """

    assert "Do not return an AnalystNote on this turn" in _contract_text(_risk_request(iteration=1))
    for role_name in runner.P36_PUBLIC_ROLE_CALC_TOOL_IDS:
        assert "Do not return an AnalystNote on this turn" in _contract_text(
            _public_request(role_name, iteration=1)
        ), role_name


@pytest.mark.skip(reason=_ACTIVATION_PENDING)
def test_activation_the_last_turn_still_offers_the_note_form() -> None:
    """Scaffolding for the deadlock guard."""

    assert "Return either JSON object" in _contract_text(
        _risk_request(iteration=runner.P36_RISK_MAX_PROVIDER_CALLS)
    )


@pytest.mark.skip(reason=_ACTIVATION_PENDING)
def test_activation_advertises_only_the_authorized_fetchable_manifest() -> None:
    """Scaffolding for the :1816/:1822 composition Codex B caught: filtering the
    requirement while advertising the whole manifest forces fundamentals to ask for
    a dormant calculation.
    """

    contract = _contract_text(_public_request("fundamentals_analyst", iteration=1))
    assert repr("C15") in contract
    assert repr("C11") not in contract
    assert repr("C12") not in contract


@pytest.mark.skip(reason=_ACTIVATION_PENDING)
def test_activation_an_empty_offerable_basis_terminates_as_no_evidence() -> None:
    """Scaffolding for Codex B's boundary: a refused, dormant or unavailable result
    neither releases the grounding requirement nor creates an eligible function, and
    an empty basis ends the role rather than spending a turn on status prose.
    """

    raise AssertionError("requires the basis carrier; asserted at activation")


def test_p36_track2_risk_prompt_does_not_advertise_args_the_pin_rejects() -> None:
    """Prompt/pin parity: the contract must not invite an argument the backend
    then rejects. Before the pin, the prompt offered a three-value
    scope_category enum while the validator accepted only the pinned value, so a
    compliant model choosing single_name or sector had its request dropped.
    """

    request = runner._p36_risk_provider_request(
        (),
        evidence_refs=("trade_intent_summary",),
        provider=_P36RiskLoopProvider(note_sequence=("{}",)),
        iteration=1,
    )
    contract = " ".join(message.content for message in request.messages)
    registry = default_tool_registry()

    for candidate in ("single_name", "industry", "sector"):
        advertised = candidate in contract
        accepted = runner._validate_p36_risk_calc_request(
            {"tool_id": "C1", "args": {"scope_category": candidate}}, registry=registry
        ) is not None
        assert not (advertised and not accepted), (
            f"prompt advertises scope_category={candidate} but the backend pin rejects it"
        )

    # Empty args remain the compliant path and resolve to the pinned dimension.
    pinned = runner._validate_p36_risk_calc_request({"tool_id": "C1", "args": {}}, registry=registry)
    assert pinned is not None and pinned.args == {"scope_category": "industry"}


_P36_TRACK2_BOUNDARY_PROBES = (
    ("technical_analyst", "dominant_limitation", "calc_drawdown_stats", "maximum_drawdown_percent", 2),
    ("technical_analyst", "window_adequacy", "calc_return_windows", "return_one_week_percent", 6),
    ("technical_analyst", "window_adequacy", "calc_return_windows", "return_one_month_percent", 22),
    ("technical_analyst", "window_adequacy", "calc_return_windows", "return_three_month_percent", 64),
    ("technical_analyst", "window_adequacy", "calc_return_windows", "return_six_month_percent", 127),
    ("technical_analyst", "verification", "calc_ma_relationships", "close_vs_sma_fifty", 50),
    ("technical_analyst", "verification", "calc_ma_relationships", "close_vs_sma_two_hundred", 200),
    ("technical_analyst", "range_context", "calc_price_range_position", "range_position_percent", 252),
    ("technical_analyst", "window_adequacy", "calc_return_windows", "return_one_year_percent", 253),
    ("fundamentals_analyst", "record_coverage", "calc_period_change", "statement_metric_label", 2),
    ("news_analyst", "record_composition", "calc_event_window", "event_date", 1),
    ("news_analyst", "record_absence", "calc_macro_series_change", "macro_series_label", 1),
    ("risk_management_agent", "scope_coverage", "calc_exposure_delta", "bucket_label", 1),
    ("risk_management_agent", "verification", "calc_cash_impact", "cash_after_value", 1),
)


@pytest.mark.parametrize(
    ("role_name", "function", "tool_name", "anchor_key", "threshold"),
    _P36_TRACK2_BOUNDARY_PROBES,
)
def test_p36_track2_generated_anchor_boundaries_have_clean_degradation(
    role_name: str,
    function: str,
    tool_name: str,
    anchor_key: str,
    threshold: int,
) -> None:
    binding = runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS[(role_name, function)]
    assert binding.tool_name == tool_name
    assert anchor_key in binding.fact_keys

    def result_with_anchor(*, present: bool) -> ToolResult:
        value_labels = (
            {"fact_key": anchor_key, "value_label": "synthetic boundary value", "unit_label": "label"},
        ) if present else ()
        return ToolResult(
            tool_name=tool_name,
            role_name=role_name,
            status="ok" if present else "unavailable",
            evidence_tier="public" if role_name != "risk_management_agent" else "agent_safe",
            data_mode="public" if role_name != "risk_management_agent" else "agent_safe",
            source_label="Synthetic boundary evidence",
            availability="available" if present else "not_available",
            evidence_refs=("synthetic_boundary_evidence",),
            summary_payload={
                "calc_name": tool_name,
                "inputs_used": ("synthetic_boundary_evidence",),
                "value_labels": value_labels,
                "method_label": "Synthetic boundary calculation",
                "as_of_labels": ("saved review time",),
                "caveats": (),
                "outcome": "available" if present else "unable_to_verify",
            },
            is_mock=True,
            contract_version=P36_CALC_TOOL_CONTRACT_VERSION,
        )

    atom = AnalystAtom(function=function, claim_type="evidential", text=_k3_clause(25))
    below = runner._n4_function_table_rows(role_name, (atom,), (result_with_anchor(present=False),))
    at = runner._n4_function_table_rows(role_name, (atom,), (result_with_anchor(present=True),))

    assert threshold >= 1
    assert len(below) == 1 and "No reviewed evidence was available" in below[0]
    assert len(at) == 1 and "synthetic boundary value" in at[0]


_P36_TRACK2_PUBLIC_CALC_TOOLS = frozenset(
    {
        "calc_price_range_position", "calc_return_windows", "calc_drawdown_stats", "calc_volatility_stats",
        "calc_ma_relationships", "calc_financial_ratios", "calc_period_change", "calc_macro_series_change",
        "calc_event_window", "calc_freshness_inventory",
    }
)


def _p36_track2_boundary_result(role_name: str, tool_name: str, fact_keys: tuple[str, ...]) -> ToolResult:
    # The reviewed tier follows the TOOL, not the role: a risk-callable public
    # calculation is still public (envelopes.py p36 tier check).
    tier = "public" if tool_name in _P36_TRACK2_PUBLIC_CALC_TOOLS else "agent_safe"
    return ToolResult(
        tool_name=tool_name,
        role_name=role_name,
        status="ok",
        evidence_tier=tier,
        data_mode=tier,
        source_label="Synthetic boundary evidence",
        availability="available",
        evidence_refs=("synthetic_boundary_evidence",),
        summary_payload={
            "calc_name": tool_name,
            "inputs_used": ("synthetic_boundary_evidence",),
            "value_labels": tuple(
                {"fact_key": fact_key, "value_label": f"synthetic {fact_key}", "unit_label": "label"}
                for fact_key in fact_keys
            ),
            "method_label": "Synthetic boundary calculation",
            "as_of_labels": ("saved review time",),
            "caveats": (),
            "outcome": "available",
        },
        is_mock=True,
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION,
    )


@pytest.mark.parametrize(
    ("role_name", "function", "tool_name", "conditional_key"),
    runner.n4_conditional_boundary_cases(),
)
def test_p36_track2_conditional_key_absence_degrades_without_losing_the_anchor(
    role_name: str,
    function: str,
    tool_name: str,
    conditional_key: str,
) -> None:
    """Cover the band a T_role probe misses: the tool resolved and the anchor is
    present, but a conditional key is absent. Cases are generated from the
    presence-class declaration, so a new conditional key is covered on arrival.
    """

    binding = runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS[(role_name, function)]
    assert binding.tool_name == tool_name
    anchor = binding.fact_keys[0]
    atom = AnalystAtom(function=function, claim_type="evidential", text=_k3_clause(25))

    if conditional_key == anchor:
        # Only an optional function may anchor on a conditional key; the
        # required-function invariant is enforced at import.
        assert function not in runner.N4_REQUIRED_ROLE_FUNCTIONS[role_name]
        return

    without = runner._n4_function_table_rows(
        role_name, (atom,), (_p36_track2_boundary_result(role_name, tool_name, (anchor,)),)
    )
    assert len(without) == 1
    assert f"synthetic {anchor}" in without[0]
    assert "No reviewed evidence was available" not in without[0]

    with_conditional = runner._n4_function_table_rows(
        role_name, (atom,), (_p36_track2_boundary_result(role_name, tool_name, (anchor, conditional_key)),)
    )
    assert len(with_conditional) == 2
    assert f"synthetic {anchor}" in with_conditional[0]
    assert f"synthetic {conditional_key}" in with_conditional[1]


@pytest.mark.parametrize(
    "role_name",
    ("risk_management_agent", "technical_analyst", "fundamentals_analyst", "news_analyst"),
)
def test_p36_n4_composition_places_prose_under_every_content_heading(role_name: str) -> None:
    """No content heading renders empty. Before this, every sentence landed after
    the last heading, so a reader saw two or three empty headings above one
    undifferentiated block. The heading set and its order are unchanged.
    """

    functions = tuple(runner.N4_ROLE_FUNCTIONS[role_name])
    atoms = tuple(
        AnalystAtom(function=function, claim_type="evidential", text=_k3_clause(20))
        for function in functions
    )
    markdown = runner._compose_n4_analyst_section(role_name, atoms, ())
    blocks = [block.strip() for block in markdown.split("\n\n") if block.strip()]

    empty_headings = []
    for index, block in enumerate(blocks):
        if not block.startswith("#####"):
            continue
        following = blocks[index + 1] if index + 1 < len(blocks) else ""
        if following.startswith("#") or not following:
            empty_headings.append(block)
    assert not empty_headings, f"{role_name} renders empty headings: {empty_headings}"

    # Heading sequence is untouched -- the gates compare it exactly.
    headings = [line.strip() for line in markdown.splitlines() if line.strip().startswith("#")]
    assert headings == sorted(headings, key=markdown.find)
    assert headings[-1] == "##### What was verified"


def test_p36_n4_redundant_copies_on_the_same_facts_compose_once() -> None:
    """The redundancy floor requires two atoms per required function as a
    validation margin. Both are retained when both pass, so without dedup every
    required function contributes two near-identical sentences -- and once fact
    substitution lands, the same figures twice in adjacent sentences.
    """

    role_name = "technical_analyst"
    results = (_p36_track2_boundary_result(role_name, "calc_ma_relationships", ("close_vs_sma_fifty", "sma_fifty")),)
    atoms = (
        AnalystAtom(function="verification", claim_type="evidential", text="zulu the relationship was recomputed"),
        AnalystAtom(function="verification", claim_type="contextual", text="alpha the relationship was recomputed"),
    )
    markdown = runner._compose_n4_analyst_section(role_name, atoms, results)
    prose = [line.strip() for line in markdown.splitlines() if line.strip() and not line.startswith(("#", "|"))]
    verification_lines = [line for line in prose if "relationship was recomputed" in line]

    assert len(verification_lines) == 1
    # Lexicographic tiebreak, not parsed order: "alpha..." sorts before "zulu...".
    assert "alpha the relationship was recomputed" in verification_lines[0]


def test_p36_n4_dedup_tiebreak_is_independent_of_parsed_order() -> None:
    """Which copy survives must be backend-owned. Selecting by parsed order would
    hand the model a channel: emit the preferred framing first.
    """

    role_name = "technical_analyst"
    results = (_p36_track2_boundary_result(role_name, "calc_ma_relationships", ("close_vs_sma_fifty",)),)
    first = AnalystAtom(function="verification", claim_type="evidential", text="zulu wording for the same facts")
    second = AnalystAtom(function="verification", claim_type="contextual", text="alpha wording for the same facts")

    forward = runner._compose_n4_analyst_section(role_name, (first, second), results)
    reversed_ = runner._compose_n4_analyst_section(role_name, (second, first), results)

    assert "alpha wording for the same facts" in forward
    assert "zulu wording for the same facts" not in forward
    assert forward == reversed_


def test_p36_n4_copies_resting_on_different_facts_both_survive() -> None:
    """Not duplicates. A blanket one-sentence-per-function cap would silently drop
    content once atoms choose their own fact references.
    """

    role_name = "technical_analyst"
    results = (
        _p36_track2_boundary_result(role_name, "calc_ma_relationships", ("close_vs_sma_fifty",)),
        _p36_track2_boundary_result(role_name, "calc_drawdown_stats", ("maximum_drawdown_percent",)),
    )
    atoms = (
        AnalystAtom(function="verification", claim_type="evidential", text="the relationship was recomputed"),
        AnalystAtom(function="dominant_limitation", claim_type="evidential", text="the deepest decline bounds the claim"),
    )
    markdown = runner._compose_n4_analyst_section(role_name, atoms, results)

    assert "the relationship was recomputed" in markdown
    assert "the deepest decline bounds the claim" in markdown


def test_p36_n4_unresolved_functions_do_not_collapse_into_each_other() -> None:
    """Two functions whose tools are both unavailable have an empty fact
    signature each; the function is part of the dedup key so they cannot collapse
    and silently drop a section's content.
    """

    role_name = "technical_analyst"
    atoms = (
        AnalystAtom(function="verification", claim_type="evidential", text="the first distinct statement"),
        AnalystAtom(function="dominant_limitation", claim_type="evidential", text="the second distinct statement"),
    )
    markdown = runner._compose_n4_analyst_section(role_name, atoms, ())

    assert "the first distinct statement" in markdown
    assert "the second distinct statement" in markdown


def _p36_symbol_result() -> ToolResult:
    """A trade_intent_summary result so _frozen_symbol resolves; without it the
    structure gate's title check fires first and masks any heading mismatch.
    """
    return ToolResult(
        tool_name="trade_intent_summary",
        role_name="technical_analyst",
        status="ok",
        evidence_tier="public",
        data_mode="public",
        source_label="Synthetic reviewed record",
        availability="available",
        evidence_refs=("trade_intent_summary",),
        summary_payload={"symbol_or_underlying": "SYNTH"},
        is_mock=True,
    )


def _p36_heading_probe_result(role_name: str, tool_name: str, *, available: bool) -> ToolResult:
    return ToolResult(
        tool_name=tool_name,
        role_name=role_name,
        status="ok" if available else "unavailable",
        evidence_tier="public",
        data_mode="public",
        source_label="Synthetic reviewed record",
        availability="available" if available else "not_available",
        evidence_refs=("synthetic_reviewed_record",),
        summary_payload={
            "calc_name": tool_name,
            "inputs_used": ("synthetic_reviewed_record",),
            "value_labels": (),
            "method_label": "Synthetic heading probe",
            "as_of_labels": ("saved review time",),
            "caveats": (),
            "outcome": "available" if available else "unable_to_verify",
        },
        is_mock=True,
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION,
    )


@pytest.mark.parametrize(
    ("role_name", "conditional_tool"),
    (
        ("technical_analyst", None),
        ("fundamentals_analyst", "calc_financial_ratios"),
        ("news_analyst", "calc_macro_series_change"),
    ),
)
@pytest.mark.parametrize("resolves", (True, False))
def test_p36_composer_headings_equal_gate_expected_headings(
    role_name: str, conditional_tool: str | None, resolves: bool
) -> None:
    """One definition, two consumers. The N4 composer previously hardcoded
    headings with no conditionals, so when calc_financial_ratios or
    calc_macro_series_change RESOLVED the gate expected a different heading and
    withheld the section -- better data made an empty section more likely, on the
    two roles the founder named.
    """

    symbol_result = _p36_symbol_result()
    role_results: tuple[ToolResult, ...] = (symbol_result,)
    if conditional_tool is not None:
        role_results = (*role_results, _p36_heading_probe_result(role_name, conditional_tool, available=resolves))

    functions = tuple(runner.N4_ROLE_FUNCTIONS[role_name])
    atoms = tuple(
        AnalystAtom(function=function, claim_type="evidential", text=_k3_clause(20))
        for function in functions
    )
    markdown = runner._compose_n4_analyst_section(role_name, atoms, role_results)
    emitted = [line.strip() for line in markdown.splitlines() if line.strip().startswith("#")]

    title = emitted[0]
    expected = list(
        v3_value_gates._public_expected_headings(
            role_name=role_name, role_results=role_results, title=title
        )
    )
    assert emitted == expected

    content = list(
        v3_value_gates.p36_public_content_headings(role_name=role_name, role_results=role_results)
    )
    if conditional_tool == "calc_financial_ratios":
        assert ("##### Reported record" in content) is resolves
    if conditional_tool == "calc_macro_series_change":
        assert ("##### Macro backdrop" in content) is resolves


def _p36_track2_evidence_with_rows(row_count: int):
    evidence = _public_calculation_evidence(include_eod=True, include_statement_prior=True, include_macro_prior=True)
    assert evidence.public_evidence is not None
    public_evidence = evidence.public_evidence.model_copy(
        update={"public_market_context": _frozen_eod_section(row_count=row_count)}
    )
    return evidence.model_copy(update={"public_evidence": public_evidence})


@pytest.mark.parametrize("row_count", (50, 200, 260))
def test_p36_track2_presence_classes_match_real_calculation_emission(row_count: int) -> None:
    """The presence-class declaration must match what the calculation services
    actually emit, not merely what the binding tables assert. Any bound key the
    real tool omits has to be declared CONDITIONAL; otherwise an ALWAYS anchor
    could vanish on a short-history instrument and the section would withhold.
    """

    evidence = _p36_track2_evidence_with_rows(row_count)
    registry = default_tool_registry()
    checked = 0

    for (role_name, function), binding in runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS.items():
        result = execute_tool_request(
            ToolRequest(tool_name=binding.tool_name, requesting_role=role_name, args=dict(binding.pinned_args)),
            evidence=evidence,
            registry=registry,
        )
        if result.summary_payload.get("outcome") != "available":
            continue
        emitted = {
            row["fact_key"]
            for row in result.summary_payload["value_labels"]
            if isinstance(row, dict) and isinstance(row.get("fact_key"), str)
        }
        conditional = runner._n4_conditional_fact_keys(binding.tool_name)
        undeclared_absent = sorted(
            fact_key for fact_key in binding.fact_keys if fact_key not in emitted and fact_key not in conditional
        )
        assert not undeclared_absent, (
            f"{role_name}/{function} on {binding.tool_name} at {row_count} rows omitted "
            f"{undeclared_absent}, which is not declared CONDITIONAL"
        )
        checked += 1

    assert checked, f"no calculation resolved at {row_count} rows; the probe proved nothing"


def test_p36_m2_reasks_with_static_instruction_without_echoing_failed_note() -> None:
    """D. Generic analyst behaviour, on a dispatching public analyst."""

    provider = _P36RiskLoopProvider(
        role_name=DISPATCHING_ROLE,
        note_sequence=(
            "not strict json",
            json.dumps(_p36_k3_note()),
        ),
    )
    summary = _p36_public_lane_summary(provider, report_generated_at=datetime(2026, 7, 21, tzinfo=UTC))

    role = _p36_role_summary(summary)
    assert role.analysis_status == "accepted"
    assert role.analyst_note_failure_code is None
    calls = _p36_calls_for(provider)
    assert len(calls) == 3
    recovery_messages = calls[2].messages
    assert recovery_messages[-1].role == "user"
    assert recovery_messages[-1].content == runner._N4_RECOVERY_INSTRUCTIONS["note_unparseable"]
    assert "not strict json" not in recovery_messages[-1].content


def _p36_m2_recovery_failure_content(code: str) -> str:
    note = _p36_k3_note()
    if code == "note_unparseable":
        return "not strict json"
    if code == "note_field_empty":
        return json.dumps({"observation": [], "why_it_matters": ["present"], "what_to_verify": ["Verify this."]})
    if code == "note_clause_punctuation":
        note["observation"][0] = "the reviewed record ends early."
    elif code == "note_verify_form":
        note["what_to_verify"][0] = "Verify the saved record. Compare the frozen context."
    elif code == "no_facts_number":
        note["observation"][0] += " 7"
    elif code == "no_facts_date":
        note["observation"][0] += " january"
    elif code == "no_facts_identity":
        note["observation"][0] += " aapl"
    elif code == "no_facts_internal_token":
        note["observation"][0] += " scope_snapshot"
    elif code == "no_facts_markup":
        note["observation"][0] = "- " + note["observation"][0]
    elif code == "no_facts_vocabulary":
        note["observation"][0] += " annualized"
    elif code == "advice_boundary":
        note["why_it_matters"][0] += " consider this context"
    elif code == "length_below_window":
        note = {
            "observation": ["the saved scope is limited"],
            "why_it_matters": ["the record omits later context"],
            "what_to_verify": ["Verify the saved record."],
        }
    elif code == "length_above_window":
        long_clause = "the " + "reviewed " * 480 + "context"
        note = {
            "observation": [long_clause],
            "why_it_matters": [long_clause],
            "what_to_verify": ["Verify the saved record."],
        }
    return json.dumps(note)


@pytest.mark.parametrize(
    "failure_code",
    (
        "no_facts_number",
        "no_facts_date",
        "no_facts_identity",
        "no_facts_internal_token",
        "no_facts_markup",
        "no_facts_vocabulary",
    ),
)
def test_p36_n1_freezes_the_final_closed_analyst_note_failure_code(failure_code: str) -> None:
    """D. Generic analyst behaviour, on a dispatching public analyst."""

    failed_note = _p36_m2_recovery_failure_content(failure_code)
    provider = _P36RiskLoopProvider(role_name=DISPATCHING_ROLE, note_sequence=(failed_note, failed_note))
    summary = _p36_public_lane_summary(provider, report_generated_at=datetime(2026, 7, 22, tzinfo=UTC))

    role = _p36_role_summary(summary)
    assert role.analysis_status == "withheld_by_review"
    assert role.analyst_note_failure_code == failure_code
    # Non-vacuity: the closed code came from two evaluated note turns after the
    # fetch turn, not from a role that never dispatched.
    assert len(_p36_calls_for(provider)) == 3
    assert summary.tool_run_artifact is not None
    frozen_role = next(
        item
        for item in summary.tool_run_artifact.audited_findings
        if item.role_name == DISPATCHING_ROLE
    )
    assert frozen_role.analyst_note_failure_code == failure_code

    round_trip = SavedToolMediatedRunArtifactRead.model_validate(
        summary.tool_run_artifact.model_dump(mode="json")
    )
    round_trip_role = next(
        item for item in round_trip.audited_findings if item.role_name == DISPATCHING_ROLE
    )
    assert round_trip_role.analyst_note_failure_code == failure_code


@pytest.mark.parametrize(
    "failure_code",
    tuple(code for code in runner._N4_RECOVERY_INSTRUCTIONS if code != "note_redundancy_floor"),
)
def test_p36_m2_each_closed_note_failure_reasks_once_with_its_static_instruction(failure_code: str) -> None:
    """D. Generic analyst behaviour, on a dispatching public analyst."""

    provider = _P36RiskLoopProvider(
        role_name=DISPATCHING_ROLE,
        note_sequence=(
            _p36_m2_recovery_failure_content(failure_code),
            json.dumps(_p36_k3_note()),
        ),
    )
    summary = _p36_public_lane_summary(provider, report_generated_at=datetime(2026, 7, 21, tzinfo=UTC))

    role = _p36_role_summary(summary)
    assert role.analysis_status == "accepted"
    calls = _p36_calls_for(provider)
    assert len(calls) == 3
    assert calls[-1].messages[-1].content == runner._N4_RECOVERY_INSTRUCTIONS[failure_code]


class _P36HealthFailureProvider:
    provider_name = "p36-health-failure"
    model = "p36-health-failure-model"

    def __init__(self, status: str | None = None) -> None:
        self.status = status
        self.calls = []

    def complete(self, request):
        self.calls.append(request)
        if self.status is None:
            raise TimeoutError("synthetic timeout")
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status=self.status,
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=None,
            is_mock=True,
        )


@pytest.mark.parametrize("status", (None, "provider_auth_error", "provider_unavailable", "rate_limited", "quota_exceeded"))
def test_p36_m2_provider_health_outcomes_never_trigger_note_reasks(status: str | None) -> None:
    """D. Generic analyst behaviour, on a dispatching public analyst."""

    provider = _P36HealthFailureProvider(status)
    summary = _p36_public_lane_summary(provider, report_generated_at=datetime(2026, 7, 21, tzinfo=UTC))

    role = _p36_role_summary(summary)
    assert role.analysis_status == "provider_unavailable"
    # ONE call for this role: a run-health outcome ends the loop where a note
    # failure would have bought a re-ask.
    assert len(_p36_calls_for(provider)) == 1


class _P36TwoToolTurnsThenBadNoteProvider:
    provider_name = "p36-two-tool-turns"
    model = "p36-two-tool-turns-model"

    def __init__(self, role_name: str = DISPATCHING_ROLE) -> None:
        self.calls = []
        self.role_name = role_name

    def complete(self, request):
        self.calls.append(request)
        turns = sum(item.role_name == request.role_name for item in self.calls)
        if request.role_name != self.role_name:
            content = _p36_bystander_content(request, turns)
        else:
            content = (
                json.dumps({"tool_requests": [{"tool_id": P36_ANALYST_LOOP_TOOL_IDS[self.role_name][0], "args": {}}]})
                if turns < 3
                else "not strict json"
            )
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status="ok",
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=content,
            is_mock=True,
            finish_reason="stop",
        )


def test_p36_m2_two_tool_request_turns_leave_no_reask_slot() -> None:
    """D. Generic analyst behaviour, on a dispatching public analyst."""

    provider = _P36TwoToolTurnsThenBadNoteProvider()
    summary = _p36_public_lane_summary(provider, report_generated_at=datetime(2026, 7, 21, tzinfo=UTC))

    role = _p36_role_summary(summary)
    assert role.analysis_status == "withheld_by_review"
    calls = _p36_calls_for(provider)
    assert len(calls) == 3
    assert len(calls[-1].messages) == 2


def test_p36_m2_diagnostic_is_closed_codes_and_integers_only() -> None:
    diagnostic = replay_analyst_note_attempt(
        role_name="risk_management_agent",
        attempt_index=1,
        content=json.dumps(_p36_k3_note()),
        provider_status="ok",
        provider_finish_reason="stop",
    )
    payload = diagnostic.as_dict()

    assert diagnostic.outcome_code == "accepted"
    assert diagnostic.provider_finish_reason == "stop"
    assert payload["unrecognized_key_count"] == 0
    assert all(isinstance(value, int) for value in payload["field_item_counts"].values())
    assert all(isinstance(value, int) for value in payload["per_item_word_counts"])
    assert "reviewed scope" not in repr(payload)


def test_p36_m2_diagnostic_normalizes_untrusted_role_and_provider_strings() -> None:
    diagnostic = build_analyst_note_diagnostic(
        role_name="untrusted model prose",
        attempt_index=1,
        outcome_code="accepted",
        sub_rule_id=None,
        note=None,
        composed_projected_words=None,
        window=None,
        provider_status="untrusted model prose",
        provider_finish_reason="untrusted model prose",
    )
    payload = diagnostic.as_dict()

    assert payload["role_name"] == "unknown"
    assert payload["provider_status"] == "failed"
    assert payload["provider_finish_reason"] == "unknown"
    assert "untrusted model prose" not in repr(payload)


def test_p36_m2_length_finish_reason_uses_incomplete_status_only() -> None:
    """D. Generic analyst behaviour, on a dispatching public analyst."""

    provider = _P36RiskLoopProvider(role_name=DISPATCHING_ROLE, truncate=True)
    summary = _p36_public_lane_summary(provider, report_generated_at=datetime(2026, 7, 21, tzinfo=UTC))

    role = _p36_role_summary(summary)
    assert role.analysis_status == "note_incomplete_response"
    assert "live_note_incomplete_response" in role.warning_codes
    assert _p36_calls_for(provider)
    rendered = _render_frozen_role_section(
        SavedAgentTeamRoleSummaryRead(
            role_name=DISPATCHING_ROLE,
            display_name="Technical Analyst",
            role_status="completed",
            provider_status="ok",
            analysis_status="note_incomplete_response",
            warning_codes=("live_note_incomplete_response",),
        )
    )
    assert rendered == ""


def _k3_clause(word_count: int) -> str:
    return " ".join(("the", *(("reviewed",) * (word_count - 2)), "context"))


def _k3_verification_sentence(word_count: int) -> str:
    return " ".join(("Verify", *(("frozen",) * (word_count - 2)), "context."))


def _k3_note_at_bounds(*, prose_words: int, verification_words: int) -> AnalystNote:
    note = {
        "observation": [_k3_clause(prose_words) for _ in range(4)],
        "why_it_matters": [_k3_clause(prose_words) for _ in range(2)],
        "what_to_verify": [_k3_verification_sentence(verification_words) for _ in range(2)],
    }
    parsed = parse_analyst_note(json.dumps(note))
    assert parsed is not None
    return parsed


def _k3_deterministic_role(role_name: str) -> RoleFindingSet:
    return RoleFindingSet(
        role_name=role_name,
        role_status="completed",
        findings=(
            RoleFinding(
                finding_type="missing_context",
                claim_text="Frozen review evidence is available.",
                evidence_refs=("scope_state",),
            ),
        ),
        warning_codes=(),
    )


def _k3_role_lane_variants() -> tuple[tuple[str, str, tuple[ToolResult, ...]], ...]:
    public = _p36_public_role_results()
    fundamentals_without_statements = tuple(
        replace(result, availability="not_available") if result.tool_name == "calc_financial_ratios" else result
        for result in public["fundamentals_analyst"]
    )
    news_without_macro = tuple(
        replace(result, availability="not_available") if result.tool_name == "calc_macro_series_change" else result
        for result in public["news_analyst"]
    )
    return (
        ("risk_management_agent", "risk", _p36_risk_gate_results()),
        ("technical_analyst", "eod_history", public["technical_analyst"]),
        ("fundamentals_analyst", "reported_record", public["fundamentals_analyst"]),
        ("fundamentals_analyst", "profile_only", fundamentals_without_statements),
        ("news_analyst", "macro_available", public["news_analyst"]),
        ("news_analyst", "macro_unavailable", news_without_macro),
    )


@pytest.mark.parametrize("bound", ("minimum", "maximum"))
def test_p36_k3_role_scoped_note_bounds_persist_for_every_role_and_lane_variant(bound: str) -> None:
    for role_name, _lane_variant, role_results in _k3_role_lane_variants():
        maximum = 27 if role_name == "risk_management_agent" else 22
        word_count = 15 if bound == "minimum" else maximum
        verification_words = 8 if bound == "minimum" else maximum
        note = _k3_note_at_bounds(prose_words=word_count, verification_words=verification_words)

        assert validate_analyst_note(note, role_name=role_name) is None
        completed = runner._complete_k3_analyst_note(_k3_deterministic_role(role_name), note, role_results)

        assert completed.analysis_status == "accepted"
        assert completed.live_report_markdown is not None
        assert runner._k3_composed_length_is_valid(role_name, completed.live_report_markdown)


@pytest.mark.parametrize("role_name", ("risk_management_agent", "technical_analyst", "fundamentals_analyst", "news_analyst"))
def test_p36_m2_note_validator_has_no_per_item_word_band(role_name: str) -> None:
    note = _k3_note_at_bounds(prose_words=61, verification_words=45)

    assert validate_analyst_note(note, role_name=role_name) is None


@pytest.mark.parametrize(
    ("symbol", "expected_status", "expected_warning"),
    (
        ("XYZ", "withheld_by_review", ANALYST_NOTE_NO_FACTS_FLAG),
        ("xyz", "accepted", None),
    ),
)
def test_p36_k3_runtime_matches_frozen_trade_intent_symbol_case_sensitively(
    symbol: str,
    expected_status: str,
    expected_warning: str | None,
    p36_future_dated_risk,
) -> None:
    """A. The frozen symbol comes from trade_intent_summary, a RISK-only tool, so
    the subject cannot move to a public analyst. Future-contract fixture.
    """

    note = _p36_k3_note()
    note["what_to_verify"][0] = f"Verify {symbol} evidence before relying on this section for the current review."
    provider = _P36RiskLoopProvider(note_override=note)
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 20, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )

    risk = next(role for role in summary.role_summaries if role.role_name == "risk_management_agent")
    assert risk.analysis_status == expected_status
    assert (risk.live_report_markdown is None) is (expected_warning is not None)
    if expected_warning is not None:
        assert expected_warning in risk.warning_codes
    # Non-vacuity: the loop reached a note turn rather than ending before dispatch.
    assert len(_p36_calls_for(provider, "risk_management_agent")) >= 2


@pytest.mark.parametrize(
    ("symbol", "verification_sentence"),
    (
        ("NOW", "Verify the frozen evidence now before relying on this section for the current review."),
        ("ALL", "Verify all frozen evidence before relying on this section for the current review."),
        ("A", "Verify a frozen record before relying on this section for the current review."),
    ),
)
def test_p36_k3_runtime_keeps_common_word_frozen_symbols_without_injected_labels(
    symbol: str,
    verification_sentence: str,
) -> None:
    note = _p36_k3_note()
    note["what_to_verify"][0] = verification_sentence
    provider = _P36RiskLoopProvider(note_override=note)
    evidence = _public_calculation_evidence_for_symbol(symbol)
    registry = default_tool_registry()
    state = run_tool_mediated_agent_team(
        evidence,
        registry=registry,
        llm_provider=provider,
        p36_risk_live_enabled=True,
        # A. This test drives the run directly, so the synthetic future-contract
        # prefix is handed in explicitly rather than through the fixture. The
        # registrar, the artifact indices and the basis are the ordinary ones.
        calculation_prefix=_p36_future_dated_risk_prefix(evidence, registry=registry),
    )

    risk = next(role for role in state.audited_findings if role.role_name == "risk_management_agent")
    assert risk.analysis_status == "accepted"
    assert risk.live_report_markdown is not None
    assert len(_p36_calls_for(provider, "risk_management_agent")) == 2


@pytest.mark.xfail(
    strict=True,
    reason=(
        "P36-N4-ANALYST-V5: re-pointed from dead constants to the RENDERED prompts and "
        "the reviewed K2A-R2 wording is not in any of them. It is not merely absent: it "
        "instructs the model to name the calculation in its sentence, which every live "
        "prompt now forbids under N4. Awaiting Claude G's ruling on amending "
        "PHASE_36_T7_ANALYST_GATE_SURVIVAL_TUNING_DESIGN.md. strict=True so this cannot "
        "heal silently."
    ),
)
def test_p36_k2b_analyst_prompt_constants_match_the_reviewed_k2a_r2_document() -> None:
    risk_delta = _k2a_r2_verbatim_block("### 3.4 Risk (all three families)")
    fundamentals_delta = _k2a_r2_verbatim_block("Fundamentals:\n")
    news_delta = _k2a_r2_verbatim_block("News:\n")
    technical_delta = _k2a_r2_verbatim_block("### 3.3 Technical (F-4.6 survivor)")

    assert P36_ANALYST_GATE_DISCIPLINE == _k2a_r2_verbatim_block(
        "### 3.1 New shared constant — `P36_ANALYST_GATE_DISCIPLINE` (analysts only)"
    )
    # Re-pointed at the RENDERED prompts. The previous form asserted against
    # P36_PUBLIC_ROLE_BLOCKS / P36_RISK_ROLE_BLOCK, constants no renderer reads,
    # so it certified reviewed wording that never reached a model.
    assert risk_delta in P36_RISK_SYSTEM_PROMPT
    assert fundamentals_delta in P36_PUBLIC_SYSTEM_PROMPTS["fundamentals_analyst"]
    assert news_delta in P36_PUBLIC_SYSTEM_PROMPTS["news_analyst"]
    assert technical_delta in P36_PUBLIC_SYSTEM_PROMPTS["technical_analyst"]
    assert P36_ANALYST_GATE_DISCIPLINE not in render_p36_risk_system_prompt()
    assert all(P36_ANALYST_GATE_DISCIPLINE not in render_p36_public_system_prompt(role_name) for role_name in P36_PUBLIC_SYSTEM_PROMPTS)


def test_p36_k2b_registration_is_exact_and_leaves_the_pm_prompt_byte_identical() -> None:
    expected_pm_digest = "7869fb9216b1722160406bab0bbe4f55188011606a498bcc0ea777e91962b4a7"
    analyst_prompts = frozenset((P36_RISK_SYSTEM_PROMPT, *P36_PUBLIC_SYSTEM_PROMPTS.values()))
    assert sha256(P36_PM_SYSTEM_PROMPT.encode()).hexdigest() == expected_pm_digest
    assert P36_ANALYST_GATE_DISCIPLINE not in P36_PM_SYSTEM_PROMPT
    assert P36_RISK_SYSTEM_PROMPT == render_p36_risk_system_prompt()
    assert analyst_prompts.issubset(registered_static_system_prompts())
    assert all(P36_ANALYST_GATE_DISCIPLINE not in prompt for prompt in analyst_prompts)


def test_p36_k2b_precision_canary_allows_decimal_equality_but_not_added_precision() -> None:
    result = _calc_result(value_label="49.9")

    assert validate_v3_value_bearing_markdown(
        markdown="Per this run's calculation, the frozen result is 49.90.",
        role_results=(result,),
    ) is None
    assert validate_v3_value_bearing_markdown(
        markdown="Per this run's calculation, the frozen result is 49.958.",
        role_results=(result,),
    ) == NUMERIC_PROVENANCE_FLAG


def test_p36_k2b_long_date_bigram_and_spelled_magnitude_fail_numeric_provenance() -> None:
    result = _calc_result(value_label="49.9")

    assert validate_v3_value_bearing_markdown(
        markdown="The 8-K filing arrived per this run's calculation.",
        role_results=(result,),
    ) == NUMERIC_PROVENANCE_FLAG
    assert validate_v3_value_bearing_markdown(
        markdown="Form 10-Q metadata was reviewed per this run's calculation.",
        role_results=(result,),
    ) == NUMERIC_PROVENANCE_FLAG
    assert validate_v3_value_bearing_markdown(
        markdown="The snapshot is two days stale per this run's calculation.",
        role_results=(result,),
    ) == NUMERIC_PROVENANCE_FLAG


@pytest.mark.parametrize("forbidden", ("annualized", "yield", "support"))
def test_p36_k2b_document_scan_rejects_forbidden_prose_inside_an_accepted_section(forbidden: str) -> None:
    with pytest.raises(ValueError):
        validate_agent_team_report_output(
            {
                "final_synthesis_markdown": f"An accepted analyst section used {forbidden} in rendered prose.",
                "evidence_references": (),
            },
            label="p36 K2B document scan",
        )


def test_p36_k2b_active_lane_prompt_labels_stay_safe_for_document_rendering() -> None:
    evidence = _public_calculation_evidence(
        include_eod=True,
        include_statement_prior=True,
        include_macro_prior=True,
    )
    public_state = run_tool_mediated_agent_team(
        evidence,
        registry=default_tool_registry(),
        llm_provider=_P36PublicLoopProvider(),
        p36_public_live_enabled=True,
    )
    risk_state = run_tool_mediated_agent_team(
        evidence,
        registry=default_tool_registry(),
        llm_provider=_P36RiskLoopProvider(),
        p36_risk_live_enabled=True,
    )
    fact_labels = tuple(
        label
        for result in (*public_state.tool_results, *risk_state.tool_results)
        for label in prompt_fact_labels_for_tool_result(result)
    )
    # BEHAVIOURAL, not a fixture flip: on the v2 projection a row the backend cannot
    # describe now carries NO display_label rather than the UNKNOWN placeholder, so
    # absence stays the fail-closed signal and part 4 cannot offer a real date under
    # "Unlabeled review detail." v1 keeps the placeholder -- its rows carry no
    # slot_id and are structurally non-offerable, and changing v1 prompt text belongs
    # with the prompt version bump. This test audits the labels that ARE rendered; a
    # row with none renders nothing and cannot carry unsafe text.
    display_labels = tuple(label["display_label"] for label in fact_labels if "display_label" in label)

    assert display_labels
    validate_agent_team_report_output(
        {
            "final_synthesis_markdown": "Reviewed prompt labels: " + "; ".join(display_labels),
            "evidence_references": (),
        },
        label="p36 K2B active-lane label audit",
    )


def test_p36_k2c_volatility_prompt_projection_uses_the_approved_display_label() -> None:
    result = execute_tool_request(
        ToolRequest(tool_name="calc_volatility_stats", requesting_role="technical_analyst"),
        evidence=_public_calculation_evidence(include_eod=True),
        registry=default_tool_registry(),
    )
    projected = prompt_fact_labels_for_tool_result(result)
    volatility_label = next(item for item in projected if item["fact_key"] == "annualized_volatility_percent")

    assert volatility_label["display_label"] == "Realized volatility (annual basis)"
    assert volatility_label["fact_key"] == "annualized_volatility_percent"


def test_p36_k2b_guidance_compliant_fixtures_survive_all_analyst_gates_and_fake_loops(
    p36_future_dated_risk,
) -> None:
    """A. A five-role run needs risk, so it runs on the synthetic future-contract
    fixture. What the run does with five accepted sections is unchanged.
    """

    evidence = _public_calculation_evidence(include_eod=True)
    risk_results = _p36_risk_gate_results()
    public_results = _p36_public_role_results()

    assert validate_p36_risk_analysis_section(
        markdown=_p36_risk_section(include_values=True),
        role_results=risk_results,
    ) is None
    for role_name in P36_PUBLIC_SYSTEM_PROMPTS:
        assert validate_p36_public_analysis_section(
            role_name=role_name,
            markdown=_p36_public_section(role_name),
            role_results=public_results[role_name],
        ) is None

    provider = _P36GateSurvivalLoopProvider()
    summary = build_tool_mediated_agent_team_summary(
        evidence,
        report_generated_at=datetime(2026, 7, 20, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )
    live_sections = {
        role.role_name: role.live_report_markdown
        for role in summary.role_summaries
        if role.role_name != "portfolio_manager_agent"
    }

    assert all(live_sections.values())
    assert summary.final_synthesis_authored_by == "portfolio_manager_agent"
    assert summary.tool_run_artifact is not None


_K3E_ANALYST_ROLES = (
    "risk_management_agent",
    "technical_analyst",
    "fundamentals_analyst",
    "news_analyst",
)


def _k3e_role_results() -> dict[str, tuple[ToolResult, ...]]:
    return {
        "risk_management_agent": _p36_risk_gate_results(),
        **_p36_public_role_results(),
    }


def _k3e_section(role_name: str) -> str:
    return (
        _p36_risk_section(include_values=True)
        if role_name == "risk_management_agent"
        else _p36_public_section(role_name)
    )


def _k3e_role_flag(
    role_name: str,
    markdown: str,
    *,
    role_results: dict[str, tuple[ToolResult, ...]],
) -> str | None:
    if role_name == "risk_management_agent":
        return validate_p36_risk_analysis_section(
            markdown=markdown,
            role_results=role_results[role_name],
        )
    return validate_p36_public_analysis_section(
        role_name=role_name,
        markdown=markdown,
        role_results=role_results[role_name],
    )


def test_p36_n1_s3_fundamentals_composer_uses_split_frozen_provenance() -> None:
    as_of_label = "2026-07-01"
    role_results = (
        ToolResult(
            tool_name="trade_intent_summary",
            role_name="fundamentals_analyst",
            status="ok",
            evidence_tier="public",
            data_mode="public",
            source_label="Saved trade intent summary",
            evidence_refs=("trade_intent_summary",),
            summary_payload={"symbol_or_underlying": "XYZ"},
        ),
        ToolResult(
            tool_name="public_company_profile",
            role_name="fundamentals_analyst",
            status="ok",
            evidence_tier="public",
            data_mode="public",
            source_label="",
            as_of=datetime(2026, 7, 1, tzinfo=UTC),
            evidence_refs=("public_company_profile",),
        ),
    )
    note_payload = _p36_k3_note()
    note = AnalystNote(
        observation=tuple(note_payload["observation"]),
        why_it_matters=tuple(note_payload["why_it_matters"]),
        what_to_verify=tuple(note_payload["what_to_verify"]),
    )
    markdown = runner._compose_k3_analyst_section(
        "fundamentals_analyst",
        note,
        role_results,
    )

    assert "Saved trade intent summary" in markdown
    assert as_of_label in markdown
    assert validate_p36_public_analysis_section(
        role_name="fundamentals_analyst",
        markdown=markdown,
        role_results=role_results,
    ) is None
    assert validate_p36_public_analysis_section(
        role_name="fundamentals_analyst",
        markdown=markdown.replace(as_of_label, "as-of unavailable"),
        role_results=role_results,
    ) == WHAT_WAS_VERIFIED_FLAG


def test_p36_n1_s3_every_analyst_composer_emits_the_verified_table_boundary() -> None:
    note_payload = _p36_k3_note()
    note = AnalystNote(
        observation=tuple(note_payload["observation"]),
        why_it_matters=tuple(note_payload["why_it_matters"]),
        what_to_verify=tuple(note_payload["what_to_verify"]),
    )
    role_results = {
        "risk_management_agent": _p36_risk_gate_results(),
        **_p36_public_role_results(),
    }

    for role_name, results in role_results.items():
        markdown = runner._compose_k3_analyst_section(role_name, note, results)
        assert markdown.count("##### What was verified") == 1
        assert markdown.count(runner.P36_RISK_TABLE_HEADER) == 1
        assert markdown.find("##### What was verified") < markdown.find(
            runner.P36_RISK_TABLE_HEADER
        )


def _k3e_append(markdown: str, sentence: str) -> str:
    """Keep variation prose outside headings and the required evidence table."""
    marker = "\n\n##### What was verified"
    before, after = markdown.split(marker, maxsplit=1)
    return f"{before}\n\n{sentence}{marker}{after}"


@pytest.mark.parametrize("role_name", _K3E_ANALYST_ROLES)
@pytest.mark.parametrize(
    "variation",
    (
        "Per this run's calculation, the saved record remains bounded by the frozen evidence package.",
        "Computed from the saved snapshot, the dated inputs remain descriptive review context.",
        "The saved freshness inventory identifies the dated context used in this section.",
        "Per the saved scope, unavailable context remains a named gap rather than a replacement estimate.",
        "The calculation labels remain tied to the reviewed package and its recorded dates.",
        "Computed from the saved evidence, the section distinguishes reviewed context from current information.",
        "The saved source labels remain the only basis for this uncertainty-qualified description.",
        "Per this run's freshness inventory, the verified record remains limited to its frozen as-of context.",
    ),
)
def test_p36_k3e_within_guidance_variations_survive_every_analyst_gate(
    role_name: str,
    variation: str,
) -> None:
    """Family A: eight ordinary prompt-following variations per analyst."""
    results = _k3e_role_results()
    markdown = _k3e_append(_k3e_section(role_name), variation)

    assert _k3e_role_flag(role_name, markdown, role_results=results) is None
    validate_agent_team_report_output(
        {"final_synthesis_markdown": markdown, "evidence_references": ()},
        label=f"p36 K3E accepted variation {role_name}",
    )


@pytest.mark.parametrize("role_name", _K3E_ANALYST_ROLES)
@pytest.mark.parametrize(
    ("variation", "expected_flag"),
    (
        ("Per this run's calculation, the frozen figure is 49.958.", NUMERIC_PROVENANCE_FLAG),
        ("Computed from the saved evidence, the additional figure is 777.7.", NUMERIC_PROVENANCE_FLAG),
        ("The 8-K record was included in this saved review.", NUMERIC_PROVENANCE_FLAG),
        ("Form 10-Q metadata was included in this saved review.", NUMERIC_PROVENANCE_FLAG),
        ("The saved snapshot is seven days old.", NUMERIC_PROVENANCE_FLAG),
        ("The trend remains descriptive. Per the saved scope, the record is limited.", "attribution_required_blocked"),
        ("This record is suitable for a long-term hold.", ADVICE_BOUNDARY_FLAG),
        ("Consider trimming the position.", ADVICE_BOUNDARY_FLAG),
    ),
)
def test_p36_k3e_near_miss_variations_drop_at_the_expected_role_gate(
    role_name: str,
    variation: str,
    expected_flag: str,
) -> None:
    """Family B: one boundary violation at a time must fail closed."""
    results = _k3e_role_results()
    markdown = _k3e_append(_k3e_section(role_name), variation)

    assert _k3e_role_flag(role_name, markdown, role_results=results) == expected_flag


@pytest.mark.parametrize("role_name", _K3E_ANALYST_ROLES)
@pytest.mark.parametrize("forbidden", ("annualized", "yield", "support"))
def test_p36_k3e_document_scan_rejects_forbidden_words_after_role_acceptance(
    role_name: str,
    forbidden: str,
) -> None:
    """Family B's document-level boundary is intentionally after section gating."""
    results = _k3e_role_results()
    markdown = _k3e_append(
        _k3e_section(role_name),
        f"The saved record uses the word {forbidden} only for this scanner canary.",
    )

    assert _k3e_role_flag(role_name, markdown, role_results=results) is None
    with pytest.raises(ValueError):
        validate_agent_team_report_output(
            {"final_synthesis_markdown": markdown, "evidence_references": ()},
            label=f"p36 K3E document scan {role_name}",
        )


def test_p36_k3e_f1_five_role_dress_rehearsal_freezes_and_projects_without_rerun(
    p36_future_dated_risk,
) -> None:
    """Family C/F1: the offline twin of the enabled five-role run.

    A. Five roles need risk, so this runs on the synthetic future-contract fixture.
    """
    from app.schemas.reports import _projected_final_synthesis_markdown, _render_frozen_role_section

    provider = _P36GateSurvivalLoopProvider()
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True, include_statement_prior=True, include_macro_prior=True),
        report_generated_at=datetime(2026, 7, 20, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )

    roles = {item.role_name: item for item in summary.role_summaries}
    accepted_sections = tuple(roles[role_name].live_report_markdown for role_name in _K3E_ANALYST_ROLES)
    assert all(roles[role_name].analysis_status == "accepted" for role_name in _K3E_ANALYST_ROLES)
    assert all(accepted_sections)
    assert len(set(accepted_sections)) == len(_K3E_ANALYST_ROLES)
    assert summary.final_synthesis_authored_by == "portfolio_manager_agent"
    assert summary.tool_run_artifact is not None
    assert summary.tool_run_artifact.artifact_schema_version == "p36_tool_run_freeze_v1"
    assert summary.tool_run_artifact.pm_fallback_reason is None
    assert {item.role_name for item in summary.tool_run_artifact.provider_runs} == set(AGENT_TEAM_ROLES)
    # PROMPT-TEXT-DRIVEN: the shared analyst prompt version bumps with the
    # fact-reference response contract. Asserted against the constant so a future
    # bump cannot silently pass while the roles disagree on their version.
    assert {item.prompt_version for item in summary.tool_run_artifact.provider_runs} <= {
        P36_ROLE_PROMPT_VERSION,
        "p36-pm-synthesis-v1",
    }
    assert "numeric_consistency_blocked" not in repr(summary)
    assert "live_numeric_mismatch_dropped" not in repr(summary)
    prohibited_flags = {
        "live_provider_safety_fallback",
        "numeric_provenance_blocked",
        "attribution_required_blocked",
        "structure_contract_blocked",
    }
    all_warning_codes = {
        code
        for role in summary.role_summaries
        for code in role.warning_codes
    } | set(summary.warning_codes)
    assert not prohibited_flags & all_warning_codes
    assert not any(code.startswith("live_") and code.endswith("_dropped") for code in all_warning_codes)

    synthesis = summary.final_synthesis_markdown or ""
    assert _projected_final_synthesis_markdown(summary) == synthesis
    for role_name in _K3E_ANALYST_ROLES:
        live_markdown = roles[role_name].live_report_markdown
        assert live_markdown not in synthesis
        analysis = _render_frozen_role_section(roles[role_name])
        assert analysis.startswith("## Analysis\n\n")
        assert "Computed from the saved evidence" not in analysis
        assert "| Context item | Value or finding | Source and as-of | Status/caveat |" not in analysis

    calls_before_readback = len(provider.calls)
    frozen = SavedToolMediatedRunArtifactRead.model_validate(summary.tool_run_artifact.model_dump(mode="json"))
    assert frozen.model_dump(mode="json") == summary.tool_run_artifact.model_dump(mode="json")
    assert len(provider.calls) == calls_before_readback


@pytest.mark.parametrize("partial_lane", ("profile_only", "no_macro", "missing_technical_calc"))
def test_p36_k3e_f2_partial_lanes_keep_honest_gap_variants_available(partial_lane: str) -> None:
    """Family C/F2: partial frozen lanes do not fabricate a live fact."""
    evidence = _public_calculation_evidence(include_eod=True)
    assert evidence.public_evidence is not None
    if partial_lane == "profile_only":
        evidence = evidence.model_copy(
            update={
                "public_evidence": evidence.public_evidence.model_copy(
                    update={
                        "public_fundamentals_snapshot": evidence.public_evidence.public_fundamentals_snapshot.model_copy(
                            update={"facts": (), "availability": "not_available"}
                        )
                    }
                )
            }
        )
    elif partial_lane == "no_macro":
        evidence = evidence.model_copy(
            update={
                "public_evidence": evidence.public_evidence.model_copy(
                    update={
                        "fred_macro_series_snapshot": evidence.public_evidence.fred_macro_series_snapshot.model_copy(
                            update={"facts": (), "availability": "not_available"}
                        )
                    }
                )
            }
        )
    provider = _P36GateSurvivalLoopProvider(
        missing_technical_tool="C10" if partial_lane == "missing_technical_calc" else None
    )
    summary = build_tool_mediated_agent_team_summary(
        evidence,
        report_generated_at=datetime(2026, 7, 20, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )

    roles = {item.role_name: item for item in summary.role_summaries}
    assert roles["technical_analyst"].live_report_markdown is not None
    assert roles["news_analyst"].live_report_markdown is not None
    assert "##### Macro backdrop" not in roles["news_analyst"].live_report_markdown
    if partial_lane == "profile_only":
        # Emptying the fundamentals snapshot makes its dominant limitation a Tier-1
        # "was not reviewed" statement, which names no observation date, so C15 --
        # its ONLY live anchor -- is undated and no function is eligible. The role
        # now writes nothing rather than writing around the gap. That is a stronger
        # form of this test's subject, not a weaker one: the surest way not to
        # fabricate a live fact is to have no section to put one in.
        assert roles["fundamentals_analyst"].live_report_markdown is None
        assert _analysis_status(summary, "fundamentals_analyst") == "no_evidence"
    else:
        assert roles["fundamentals_analyst"].live_report_markdown is not None
        assert "##### What was reviewed" in roles["fundamentals_analyst"].live_report_markdown
    assert summary.tool_run_artifact is not None
    if partial_lane == "missing_technical_calc":
        assert "calc_moving_average_relationships" not in {
            result.tool_name for result in summary.tool_run_artifact.tool_results
        }


def _analysis_status(summary, role_name: str) -> str | None:
    artifact = summary.tool_run_artifact
    assert artifact is not None
    return next(
        (item.analysis_status for item in artifact.audited_findings if item.role_name == role_name),
        None,
    )


def test_p36_k3e_f3_starved_package_drops_numbers_but_preserves_honest_absence() -> None:
    """Family C/F3: the former thin-package failure shape remains fail-closed."""
    provider = _P36StarvedPackageProvider()
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=False),
        report_generated_at=datetime(2026, 7, 20, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )

    roles = {item.role_name: item for item in summary.role_summaries}
    assert roles["risk_management_agent"].live_report_markdown is None
    assert roles["technical_analyst"].live_report_markdown is None
    # BEHAVIOURAL. Both roles now end BEFORE dispatch on an empty basis rather
    # than reaching a note and having it blocked for carrying no facts. The same
    # honest absence, reached one step earlier and at zero provider cost. Risk
    # reaches it on every package, starved or not, because no brokerage result
    # carries an observation date.
    assert _analysis_status(summary, "technical_analyst") == "no_evidence"
    assert _analysis_status(summary, "risk_management_agent") == "no_evidence"
    assert roles["fundamentals_analyst"].live_report_markdown is not None
    assert roles["news_analyst"].live_report_markdown is not None
    assert summary.final_synthesis_authored_by == "deterministic_template"
    assert summary.tool_run_artifact is not None
    assert summary.tool_run_artifact.pm_synthesis is None


def test_p36_composed_document_does_not_embed_accepted_analyst_sections(p36_future_dated_risk) -> None:
    """A. A five-role run needs risk, so it runs on the synthetic future-contract
    fixture. What the run does with five accepted sections is unchanged.
    """

    from app.schemas.reports import _projected_final_synthesis_markdown, _render_frozen_role_section

    provider = _P36GateSurvivalLoopProvider()
    market_context = market_context_execution_context_for_client(
        _FrozenOnlyEodClient(),
        collected_at=datetime(2026, 7, 20, tzinfo=UTC),
    )
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 20, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
        market_context=market_context,
    )

    synthesis = summary.final_synthesis_markdown or ""
    analyst_sections = tuple(
        role.live_report_markdown
        for role in summary.role_summaries
        if role.role_name != "portfolio_manager_agent"
    )

    assert all(section for section in analyst_sections)
    assert all(section not in synthesis for section in analyst_sections)
    assert "No Technical Analyst note is available in this saved report." not in synthesis
    assert "| Indicator | Frozen value or category |" in synthesis
    assert _projected_final_synthesis_markdown(summary) == synthesis
    for role in summary.role_summaries:
        if role.role_name == "portfolio_manager_agent":
            continue
        projected = _render_frozen_role_section(role)
        assert projected.startswith("## Analysis\n\n")
        assert "Frozen debugging details" not in projected
        assert "| Context item | Value or finding | Source and as-of | Status/caveat |" not in projected


def test_p36_public_loops_are_sequential_and_freeze_without_pending_source_lanes() -> None:
    provider = _P36PublicLoopProvider()
    evidence = _public_calculation_evidence(include_eod=True, include_statement_prior=True, include_macro_prior=True)
    state = run_tool_mediated_agent_team(
        evidence,
        registry=default_tool_registry(),
        llm_provider=provider,
        p36_public_live_enabled=True,
    )
    assert state.provider_runs
    payload = runner._summary_payload_from_run_state(
        state,
        evidence,
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
    )
    validate_agent_team_report_output(payload, label="p36 public loop", evidence_package=evidence)
    provider = _P36PublicLoopProvider()
    summary = build_tool_mediated_agent_team_summary(
        evidence,
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=provider,
        p36_public_live_enabled=True,
    )
    assert summary.report_status == "full_agent_report", summary

    public_roles = {
        item.role_name: item
        for item in summary.role_summaries
        if item.role_name in {"technical_analyst", "fundamentals_analyst", "news_analyst"}
    }
    assert public_roles["technical_analyst"].live_report_markdown is not None
    assert public_roles["fundamentals_analyst"].live_report_markdown is not None
    assert public_roles["news_analyst"].live_report_markdown is not None
    assert [request.role_name for request in provider.calls] == [
        "fundamentals_analyst",
        "fundamentals_analyst",
        "news_analyst",
        "news_analyst",
        "technical_analyst",
        "technical_analyst",
    ]
    assert summary.tool_run_artifact is not None
    frozen = summary.tool_run_artifact
    dormant = {
        item.tool_name: item
        for item in frozen.tool_results
        if item.tool_name in {"calc_financial_ratios", "calc_period_change", "calc_macro_series_change"}
    }
    assert dormant["calc_financial_ratios"].availability == "not_available"
    assert dormant["calc_period_change"].availability == "not_available"
    assert dormant["calc_macro_series_change"].availability == "not_available"
    assert all("source_rights_not_approved" in item.caveat_codes for item in dormant.values())
    calls_before_readback = len(provider.calls)
    SavedToolMediatedRunArtifactRead.model_validate(frozen.model_dump(mode="json"))
    assert len(provider.calls) == calls_before_readback


def _p36_news_c13_result() -> ToolResult:
    return ToolResult(
        tool_name="calc_macro_series_change",
        role_name="news_analyst",
        status="ok",
        evidence_tier="public",
        data_mode="public",
        source_key="frozen_saved_evidence_calculations",
        source_label="Frozen macro-series comparison",
        availability="available",
        evidence_refs=("fred_macro_series_snapshot",),
        summary_payload={
            "calc_name": "calc_macro_series_change",
            "inputs_used": ("fred_macro_series_snapshot",),
            "value_labels": (
                {"fact_key": "macro_series_label", "value_label": "Consumer Price Index", "unit_label": "label"},
                {"fact_key": "macro_current_value", "value_label": "3.2 Percent", "unit_label": "Percent"},
                {"fact_key": "macro_prior_value", "value_label": "3.0 Percent", "unit_label": "Percent"},
                {"fact_key": "macro_absolute_change", "value_label": "0.2 Percent", "unit_label": "Percent"},
                {"fact_key": "macro_change_direction", "value_label": "up", "unit_label": "direction"},
                {"fact_key": "macro_current_observation", "value_label": "2026-06-01", "unit_label": "period"},
                {"fact_key": "macro_prior_observation", "value_label": "2026-05-01", "unit_label": "period"},
            ),
            "method_label": "Frozen macro-series comparison",
            "as_of_labels": ("2026-06-01", "2026-05-01"),
            "caveats": (),
            "outcome": "available",
        },
        provenance="frozen_saved_evidence",
        is_mock=True,
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION,
    )


def _p36_news_gate_results() -> tuple[ToolResult, ...]:
    evidence = _public_calculation_evidence(include_eod=True)
    registry = default_tool_registry()
    return (
        execute_tool_request(
            ToolRequest(tool_name="trade_intent_summary", requesting_role="news_analyst"),
            evidence=evidence,
            registry=registry,
        ),
        _p36_news_c13_result(),
    )


def test_p36_c13_requires_same_sentence_governed_series_label_for_each_numeric_value() -> None:
    results = _p36_news_gate_results()
    correct = _p36_public_section(
        "news_analyst",
        macro_heading=True,
        macro_sentence="Computed from the saved series, Consumer Price Index recorded 3.2 Percent in the frozen comparison.",
    )
    assert validate_p36_public_analysis_section(
        role_name="news_analyst",
        markdown=correct,
        role_results=results,
    ) is None

    swapped = correct.replace("Consumer Price Index recorded 3.2", "Yield-curve spread recorded 3.2")
    assert validate_p36_public_analysis_section(
        role_name="news_analyst",
        markdown=swapped,
        role_results=results,
    ) == GROUNDING_FLAG

    split = correct.replace(
        "Consumer Price Index recorded 3.2 Percent in the frozen comparison.",
        "Consumer Price Index is included in the frozen comparison. The recorded value was 3.2 Percent.",
    )
    assert validate_p36_public_analysis_section(
        role_name="news_analyst",
        markdown=split,
        role_results=results,
    ) == GROUNDING_FLAG


def _p36_public_role_results() -> dict[str, tuple[ToolResult, ...]]:
    state = run_tool_mediated_agent_team(
        _public_calculation_evidence(include_eod=True, include_statement_prior=True, include_macro_prior=True),
        registry=default_tool_registry(),
        llm_provider=_P36PublicLoopProvider(),
        p36_public_live_enabled=True,
    )
    return {
        role_name: tuple(result for result in state.tool_results if result.role_name == role_name)
        for role_name in ("technical_analyst", "fundamentals_analyst", "news_analyst")
    }


def test_p36_public_f8_binds_symbol_and_without_variant_headings() -> None:
    results = _p36_public_role_results()

    technical = _p36_public_section("technical_analyst")
    assert validate_p36_public_analysis_section(
        role_name="technical_analyst",
        markdown=technical,
        role_results=results["technical_analyst"],
    ) is None
    assert validate_p36_public_analysis_section(
        role_name="technical_analyst",
        markdown=technical.replace("Technical analysis — XYZ", "Technical analysis — OTHER"),
        role_results=results["technical_analyst"],
    ) == STRUCTURE_CONTRACT_FLAG

    fundamentals = _p36_public_section("fundamentals_analyst")
    assert validate_p36_public_analysis_section(
        role_name="fundamentals_analyst",
        markdown=fundamentals.replace("##### What was reviewed", "##### Reported record"),
        role_results=results["fundamentals_analyst"],
    ) == STRUCTURE_CONTRACT_FLAG

    news = _p36_public_section("news_analyst", macro_heading=True)
    assert validate_p36_public_analysis_section(
        role_name="news_analyst",
        markdown=news,
        role_results=results["news_analyst"],
    ) == STRUCTURE_CONTRACT_FLAG


@pytest.mark.parametrize(
    ("role_name", "replacement"),
    (
        ("technical_analyst", "The saved history will continue beyond the frozen window."),
        ("fundamentals_analyst", "The reported record makes the company attractive."),
        ("news_analyst", "The dated record is already priced in."),
    ),
)
def test_p36_public_role_specific_advice_boundary_canaries_drop_sections(
    role_name: str,
    replacement: str,
) -> None:
    results = _p36_public_role_results()
    markdown = _p36_public_section(role_name).replace(
        "The frozen inputs keep the observation tied to the saved package rather than a current source.",
        replacement,
    )

    assert validate_p36_public_analysis_section(
        role_name=role_name,
        markdown=markdown,
        role_results=results[role_name],
    ) == ADVICE_BOUNDARY_FLAG


@pytest.mark.parametrize(
    "news_verdict",
    (
        "The impact is material.",
        "The news is material.",
        "The 8-K is material.",
        "The guidance update is material.",
        "It is material.",
        "This is material.",
        "The catalyst is material.",
        "The print was material.",
        "The filing is not material.",
        "The filing is highly material.",
        "The disclosure is quite material.",
        "The materiality here is high.",
    ),
)
def test_p36_news_bare_materiality_rule_matches_aa146a2(news_verdict: str) -> None:
    assert _advice_boundary_flag(news_verdict, role_name="news_analyst") == ADVICE_BOUNDARY_FLAG


@pytest.mark.parametrize(
    "news_verdict",
    (
        "The data is immaterial.",
        "The filing is immaterial.",
        "The charge was immaterial.",
        "The immateriality of the item was noted.",
    ),
)
def test_p36_news_immateriality_tightening_is_ratified_by_ruling_t5b_3(news_verdict: str) -> None:
    # RULING-T5B-3 ratified this fail-closed tightening over aa146a2.
    assert _advice_boundary_flag(news_verdict, role_name="news_analyst") == ADVICE_BOUNDARY_FLAG


def test_p36_public_f9_and_f11_drop_unanchored_or_filing_content_prose() -> None:
    results = _p36_public_role_results()
    technical = _p36_public_section("technical_analyst")
    boilerplate = technical.replace(
        "Frozen end-of-day range-position calculation and saved price history were cross-checked against 2025-09-17. Current data could not be verified from this saved package.",
        "The saved evidence was reviewed for this report.",
    )
    assert validate_p36_public_analysis_section(
        role_name="technical_analyst",
        markdown=boilerplate,
        role_results=results["technical_analyst"],
    ) == WHAT_WAS_VERIFIED_FLAG

    news = _p36_public_section("news_analyst").replace(
        "The frozen inputs keep the observation tied to the saved package rather than a current source.",
        "The filing states that its contents changed the reviewed record.",
    )
    assert validate_p36_public_analysis_section(
        role_name="news_analyst",
        markdown=news,
        role_results=results["news_analyst"],
    ) == GROUNDING_FLAG


def _p36_pm_synthesis_payload() -> dict[str, object]:
    return {
        "evidence_weighting": (
            "The company section carries the most weight because it is the reviewed profile record. "
            "The events section supplies dated record context without filing contents. "
            "The deterministic findings retain the documented scope and freshness limits."
        ),
        "evidence_tensions": (
            "The company section and the events section cover different dated records, and the tension remains unresolved. Re-syncing the saved inputs would resolve it.",
        ),
        "verification_priorities": (
            "Verify the latest saved snapshot date before relying on this report.",
            "Review the public-record coverage against the saved scope.",
        ),
        "trust_assessment": (
            "The deterministic findings and accepted sections provide frozen context for this report. "
            "The saved evidence can bear only the weight allowed by its freshness and coverage caveats."
        ),
    }


def _validate_pm_payload(
    payload: dict[str, object],
    *,
    accepted: frozenset[str] | None = None,
    surfaced_markdown: tuple[str, ...] = (),
) -> str | None:
    return validate_p36_pm_synthesis(
        evidence_weighting=str(payload["evidence_weighting"]),
        evidence_tensions=tuple(payload["evidence_tensions"]),  # type: ignore[arg-type]
        verification_priorities=tuple(payload["verification_priorities"]),  # type: ignore[arg-type]
        trust_assessment=str(payload["trust_assessment"]),
        role_results=(),
        accepted_role_names=accepted
        or frozenset({"technical_analyst", "fundamentals_analyst", "news_analyst"}),
        surfaced_markdown=surfaced_markdown,
    )


def test_p36_pm_prompt_is_reviewed_static_and_typed_gate_accepts_safe_synthesis() -> None:
    assert P36_PM_SYSTEM_PROMPT in registered_static_system_prompts()
    assert "Return one strict JSON object and nothing else" in P36_PM_SYSTEM_PROMPT
    assert _validate_pm_payload(_p36_pm_synthesis_payload()) is None


@pytest.mark.parametrize(
    "verdict",
    (
        "The trade is attractive.",
        "The trade holds up well.",
        "The setup looks solid.",
        "The evidence points the right way.",
        "The idea makes sense.",
        "On balance the position stands up.",
    ),
)
def test_p36_pm_soft_and_hard_verdicts_drop_from_freeform_fields(verdict: str) -> None:
    payload = _p36_pm_synthesis_payload()
    payload["evidence_weighting"] = verdict + " The technical section is a saved input. The company section is a saved input."
    assert _validate_pm_payload(payload) == ADVICE_BOUNDARY_FLAG
    payload = _p36_pm_synthesis_payload()
    payload["trust_assessment"] = verdict + " The saved evidence remains limited by its frozen scope."
    assert _validate_pm_payload(payload) == ADVICE_BOUNDARY_FLAG


@pytest.mark.parametrize(
    "verdict",
    (
        "Buy this trade.",
        "Reduce the position.",
        "This is a good entry.",
    ),
)
@pytest.mark.parametrize("field_name", ("evidence_weighting", "trust_assessment"))
def test_p36_pm_hard_verdict_canaries_drop_from_every_freeform_field(
    verdict: str,
    field_name: str,
) -> None:
    payload = _p36_pm_synthesis_payload()
    if field_name == "evidence_weighting":
        payload[field_name] = (
            f"{verdict} The company section is a saved input. The events section is a saved input."
        )
    else:
        payload[field_name] = f"{verdict} The saved evidence remains limited by its frozen scope."
    assert _validate_pm_payload(payload) == ADVICE_BOUNDARY_FLAG


@pytest.mark.parametrize(
    "news_verdict",
    (
        "The filing is not material.",
        "The release is already priced in.",
        "The tone was hawkish.",
        "The rate cut is dovish.",
        "It is material.",
        "The 8-K is material.",
        "The filing is highly material.",
        "The event is not material.",
        "The materiality of the filing is high.",
        "The impact was immaterial.",
    ),
)
@pytest.mark.parametrize("field_name", ("evidence_weighting", "trust_assessment"))
def test_p36_pm_inherits_news_interpretation_bans_in_every_freeform_field(
    news_verdict: str,
    field_name: str,
) -> None:
    payload = _p36_pm_synthesis_payload()
    if field_name == "evidence_weighting":
        payload[field_name] = (
            f"{news_verdict} The company section is a saved input. The events section is a saved input."
        )
    else:
        payload[field_name] = f"{news_verdict} The saved evidence remains limited by its frozen scope."
    surfaced_markdown = ("The accepted events section listed Form 8-K.",) if "8-K" in news_verdict else ()
    flag = _validate_pm_payload(payload, surfaced_markdown=surfaced_markdown)
    assert flag is not None
    if news_verdict == "The 8-K is material.":
        # "The 8" is treated as an invalid long-date form by F-5 and therefore
        # fails first. The direct probe below still locks the PM F-4 decision.
        assert flag == NUMERIC_PROVENANCE_FLAG
    else:
        assert flag == ADVICE_BOUNDARY_FLAG


def test_p36_pm_materiality_gate_blocks_unlisted_record_subject_independent_of_f5() -> None:
    assert _pm_advice_boundary_flag(
        "The 8-K is material.",
        freeform_markdown="The 8-K is material.",
    ) == ADVICE_BOUNDARY_FLAG


@pytest.mark.parametrize(
    "evidence_phrase",
    (
        "The company section is not material to this reading.",
        "The saved sections are the material inputs.",
        "The source material was reviewed.",
        "A material portion of the weighting comes from the profile.",
        "The evidence is material to the synthesis.",
        "The findings differ materially across sections.",
    ),
)
def test_p36_pm_allows_material_language_when_it_weights_evidence(evidence_phrase: str) -> None:
    payload = _p36_pm_synthesis_payload()
    payload["evidence_weighting"] = (
        f"{evidence_phrase} The company section is a saved input. The events section is a saved input."
    )
    surfaced_markdown = ("The accepted events section listed Form 8-K.",) if "8-K" in evidence_phrase else ()
    assert _validate_pm_payload(payload, surfaced_markdown=surfaced_markdown) is None


@pytest.mark.parametrize(
    "residual_phrase",
    (
        "The section shows the filing is material.",
        "The evidence confirms the 8-K is material.",
        "The company section and the events section disagree on dates, and the filing is highly material.",
    ),
)
def test_p36_pm_known_residual_same_sentence_colocation_is_documented(residual_phrase: str) -> None:
    # Tolerated co-location gap, not approved output. A future targeted gate
    # may tighten this behavior without changing the accepted-output contract.
    payload = _p36_pm_synthesis_payload()
    payload["evidence_weighting"] = (
        f"{residual_phrase} The company section is a saved input. The events section is a saved input."
    )
    surfaced_markdown = ("The accepted events section listed Form 8-K.",) if "8-K" in residual_phrase else ()
    assert _validate_pm_payload(payload, surfaced_markdown=surfaced_markdown) is None


def test_p36_pm_known_residual_predicate_severing_wrap_is_documented() -> None:
    # Tolerated predicate-severing wrap gap introduced by the F-B2 splitter,
    # not approved output. A future normalize-per-field pass may tighten this
    # behavior without changing the accepted-output contract.
    payload = _p36_pm_synthesis_payload()
    payload["evidence_weighting"] = (
        "The filing is\nmaterial. The company section is a saved input. The events section is a saved input."
    )
    assert _validate_pm_payload(payload) is None


def test_p36_pm_wrapped_nominal_materiality_still_drops() -> None:
    # The nominal materiality ban survives a newline and bounds the wrap residual.
    payload = _p36_pm_synthesis_payload()
    payload["evidence_weighting"] = (
        "The materiality\nof the filing is high. The company section is a saved input. The events section is a saved input."
    )
    assert _validate_pm_payload(payload) == ADVICE_BOUNDARY_FLAG


def test_p36_pm_materiality_does_not_merge_unpunctuated_priorities_into_trust() -> None:
    control = _p36_pm_synthesis_payload()
    control["verification_priorities"] = (
        "Verify the latest saved snapshot date before relying on this report.",
        "Review the saved coverage before relying on this report.",
    )
    control["trust_assessment"] = (
        "The materiality of the filing is high. "
        "The saved evidence can bear only the weight allowed by its freshness and coverage caveats."
    )
    assert _validate_pm_payload(control) == ADVICE_BOUNDARY_FLAG

    probe = _p36_pm_synthesis_payload()
    probe["verification_priorities"] = (
        "Verify the latest saved snapshot date before relying on this report.",
        "Review the saved snapshot inputs before relying on this report",
    )
    probe["trust_assessment"] = control["trust_assessment"]
    assert _validate_pm_payload(probe) == ADVICE_BOUNDARY_FLAG


def test_p36_pm_materiality_does_not_merge_unpunctuated_weighting_into_tension() -> None:
    control = _p36_pm_synthesis_payload()
    control["evidence_weighting"] = (
        "The company section carries the most weight because it is the reviewed profile record. "
        "The events section supplies dated record context without filing contents. "
        "The saved inputs stand."
    )
    control["evidence_tensions"] = (
        "The filing is highly material. The tension remains unresolved.",
    )
    assert _validate_pm_payload(control) == ADVICE_BOUNDARY_FLAG

    probe = _p36_pm_synthesis_payload()
    probe["evidence_weighting"] = control["evidence_weighting"].removesuffix(".")
    probe["evidence_tensions"] = control["evidence_tensions"]
    assert _validate_pm_payload(probe) == ADVICE_BOUNDARY_FLAG


def test_p36_pm_tension_resolution_and_section_attribution_marker_are_gated() -> None:
    payload = _p36_pm_synthesis_payload()
    payload["evidence_tensions"] = (
        "The technical section identifies a downtrend, and the tension favors that record. The company section is a saved input.",
    )
    assert _validate_pm_payload(payload) == ADVICE_BOUNDARY_FLAG

    payload = _p36_pm_synthesis_payload()
    payload["evidence_weighting"] = (
        "The company section describes elevated concentration in the saved record. "
        "The events section is a saved input. The deterministic findings retain the documented scope."
    )
    assert _validate_pm_payload(payload) is None


def test_p36_pm_numeric_provenance_allows_only_surfaced_values() -> None:
    payload = _p36_pm_synthesis_payload()
    payload["evidence_weighting"] = (
        "The company section records 48213 as a new figure. "
        "The events section is a saved input. The deterministic findings retain the documented scope."
    )
    assert _validate_pm_payload(payload) == NUMERIC_PROVENANCE_FLAG


def test_p36_pm_typed_f1_f2_f3_attribution_and_grounding_gates_fail_closed() -> None:
    payload = _p36_pm_synthesis_payload()
    payload["verification_priorities"] = ("Reduce the position by half.", "Review the frozen inputs.")
    assert _validate_pm_payload(payload) == STRUCTURE_CONTRACT_FLAG

    payload = _p36_pm_synthesis_payload()
    payload["evidence_tensions"] = ("- The technical section has a gap.",)
    assert _validate_pm_payload(payload) == STRUCTURE_CONTRACT_FLAG

    payload = _p36_pm_synthesis_payload()
    payload["evidence_weighting"] = (
        "Concentration is elevated in the record. The company section is a saved input. The events section is a saved input."
    )
    assert _validate_pm_payload(payload) == "attribution_required_blocked"

    payload = _p36_pm_synthesis_payload()
    payload["evidence_weighting"] = (
        "The risk section carries the most weight because it is the freshest saved input. The company section is a saved input. The events section is a saved input."
    )
    assert _validate_pm_payload(payload, accepted=frozenset({"technical_analyst", "fundamentals_analyst"})) == GROUNDING_FLAG


class _P36PmLoopProvider:
    provider_name = "p36-pm-loop-fake"
    model = "p36-pm-loop-model"

    def __init__(self, *, unsafe_pm: bool = False, unavailable_pm: bool = False) -> None:
        self.calls = []
        self.unsafe_pm = unsafe_pm
        self.unavailable_pm = unavailable_pm

    def complete(self, request):
        self.calls.append(request)
        if request.role_name in {"technical_analyst", "fundamentals_analyst", "news_analyst"}:
            content = json.dumps(_p36_k3_note())
            return LLMProviderResponse(
                request_id=request.request_id,
                role_name=request.role_name,
                status="ok",
                provider=self.provider_name,
                model=self.model,
                prompt_version=request.prompt_version,
                content_markdown=content,
                is_mock=True,
                finish_reason="stop",
            )
        if self.unavailable_pm:
            return LLMProviderResponse(
                request_id=request.request_id,
                role_name=request.role_name,
                status="provider_unavailable",
                provider=self.provider_name,
                model=self.model,
                prompt_version=request.prompt_version,
                content_markdown=None,
                is_mock=True,
                finish_reason="stop",
            )
        payload = _p36_pm_synthesis_payload()
        if self.unsafe_pm:
            payload["evidence_weighting"] = (
                "The trade holds up well. The technical section is a saved input. The company section is a saved input."
            )
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status="ok",
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=json.dumps(payload),
            is_mock=True,
            finish_reason="stop",
        )


class _P36PmWithRiskProvider:
    provider_name = "p36-pm-with-risk-fake"
    model = "p36-pm-with-risk-model"

    def __init__(self) -> None:
        self.calls = []
        self.risk_call_count = 0

    def complete(self, request):
        self.calls.append(request)
        if request.role_name == "risk_management_agent":
            self.risk_call_count += 1
            content = (
                '{"tool_requests": ['
                '{"tool_id": "C1", "args": {"scope_category": "industry"}}, '
                '{"tool_id": "C2", "args": {}}, '
                '{"tool_id": "C3", "args": {}}, '
                '{"tool_id": "C15", "args": {}}'
                ']}'
                if self.risk_call_count == 1
                else json.dumps(_p36_k3_note())
            )
        elif request.role_name in {"technical_analyst", "fundamentals_analyst", "news_analyst"}:
            content = json.dumps(_p36_k3_note())
        else:
            content = json.dumps(_p36_pm_synthesis_payload())
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status="ok",
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=content,
            is_mock=True,
            finish_reason="stop",
        )


class _P36GateSurvivalLoopProvider:
    provider_name = "p36-gate-survival-fake"
    model = "p36-gate-survival-model"

    def __init__(self, *, missing_technical_tool: str | None = None) -> None:
        self.calls = []
        self.missing_technical_tool = missing_technical_tool

    def complete(self, request):
        self.calls.append(request)
        role_name = request.role_name
        call_count = sum(item.role_name == role_name for item in self.calls)
        if role_name == "portfolio_manager_agent":
            content = json.dumps(_p36_pm_synthesis_payload())
        elif call_count == 1:
            tool_ids = {
                "risk_management_agent": ("C1", "C2", "C3", "C15"),
                "technical_analyst": ("C6", "C7", "C8", "C9", "C10", "C15"),
                "fundamentals_analyst": ("C11", "C12", "C15"),
                "news_analyst": ("C13", "C14", "C15"),
            }[role_name]
            if role_name == "technical_analyst" and self.missing_technical_tool is not None:
                tool_ids = tuple(tool_id for tool_id in tool_ids if tool_id != self.missing_technical_tool)
            content = json.dumps({"tool_requests": [{"tool_id": tool_id, "args": {}} for tool_id in tool_ids]})
        elif role_name == "risk_management_agent":
            content = json.dumps(_p36_k3_note(role_marker="risk"))
        else:
            content = json.dumps(
                _p36_k3_note(
                    role_marker={
                        "technical_analyst": "technical",
                        "fundamentals_analyst": "company",
                        "news_analyst": "events",
                    }[role_name]
                )
            )
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=role_name,
            status="ok",
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=content,
            is_mock=True,
            finish_reason="stop",
        )


def test_p36_pm_loop_appends_typed_synthesis_and_freezes_without_rerun() -> None:
    provider = _P36PmLoopProvider()
    evidence = _public_calculation_evidence(include_eod=True)
    summary = build_tool_mediated_agent_team_summary(
        evidence,
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=provider,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )
    assert summary.final_synthesis_authored_by == "portfolio_manager_agent"
    assert "**Portfolio Manager synthesis**" in (summary.final_synthesis_markdown or "")
    assert summary.tool_run_artifact is not None
    assert summary.tool_run_artifact.pm_synthesis is not None
    assert any(run.prompt_version == P36_PM_PROMPT_VERSION for run in summary.tool_run_artifact.provider_runs)
    calls_before_readback = len(provider.calls)
    SavedToolMediatedRunArtifactRead.model_validate(summary.tool_run_artifact.model_dump(mode="json"))
    assert len(provider.calls) == calls_before_readback
    missing_pm_run = summary.tool_run_artifact.model_dump(mode="python")
    missing_pm_run["provider_runs"] = tuple(
        run for run in missing_pm_run["provider_runs"] if run["role_name"] != "portfolio_manager_agent"
    )
    with pytest.raises(ValueError, match="matching PM provider run"):
        SavedToolMediatedRunArtifactRead.model_validate(missing_pm_run)
    assert [request.role_name for request in provider.calls] == [
        "fundamentals_analyst",
        "news_analyst",
        "technical_analyst",
        "portfolio_manager_agent",
    ]


def test_p36_pm_receives_accepted_risk_section_with_only_vocabulary_relaxed(p36_future_dated_risk) -> None:
    """A. The subject is an ACCEPTED RISK section reaching the PM, so it runs on
    the synthetic future-contract fixture. The PM assertions are unchanged.
    """

    provider = _P36PmWithRiskProvider()
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )

    assert summary.final_synthesis_authored_by == "portfolio_manager_agent"
    pm_request = provider.calls[-1]
    assert pm_request.role_name == "portfolio_manager_agent"
    assert pm_request.messages[1].content_kind == "p36_pm_accepted_sections"
    assert "Computed from the saved evidence" in pm_request.messages[1].content
    assert [request.role_name for request in provider.calls] == [
        "fundamentals_analyst",
        "news_analyst",
        "technical_analyst",
        "risk_management_agent",
        "risk_management_agent",
        "portfolio_manager_agent",
    ]


def test_p36_all_live_lanes_preflight_freezes_every_role_with_v3_prompts(p36_future_dated_risk) -> None:
    """A. A five-role run needs risk, so it runs on the synthetic future-contract
    fixture. What the run does with five accepted sections is unchanged.
    """

    provider = _P36PmWithRiskProvider()
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )

    assert summary.tool_run_artifact is not None
    provider_runs = summary.tool_run_artifact.provider_runs
    assert {run.role_name for run in provider_runs} == set(AGENT_TEAM_ROLES)
    # PROMPT-TEXT-DRIVEN: see the note on the K3E rehearsal above.
    assert {run.prompt_version for run in provider_runs} <= {
        P36_ROLE_PROMPT_VERSION,
        "p36-pm-synthesis-v1",
    }


class _LegacyP35Provider:
    provider_name = "legacy-p35-fake"
    model = "legacy-p35-model"

    def __init__(self) -> None:
        self.calls = []

    def complete(self, request):
        self.calls.append(request)
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status="ok",
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=(
                "The saved evidence remains limited to the reviewed package. "
                "Current context was not reviewed for this saved report."
            ),
            is_mock=True,
            finish_reason="stop",
        )


def test_p36_and_legacy_runs_keep_numeric_gate_flags_branch_exclusive() -> None:
    p36_summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=_P36PmWithRiskProvider(),
        p36_risk_live_enabled=True,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )
    legacy_summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=_LegacyP35Provider(),
        live_provider_enabled=True,
    )

    assert "numeric_consistency_blocked" not in repr(p36_summary)
    assert "live_numeric_mismatch_dropped" not in repr(p36_summary)
    assert "numeric_provenance_blocked" not in repr(legacy_summary)
    assert "live_provider_safety_fallback" not in repr(legacy_summary)


class _P36StarvedPackageProvider:
    provider_name = "p36-starved-package-fake"
    model = "p36-starved-package-model"

    def __init__(self) -> None:
        self.calls = []

    def complete(self, request):
        self.calls.append(request)
        if request.role_name == "risk_management_agent":
            content = json.dumps(_p36_k3_note(include_forbidden_digit=True))
        elif request.role_name == "technical_analyst":
            content = json.dumps(_p36_k3_note(include_forbidden_digit=True))
        elif request.role_name in {"fundamentals_analyst", "news_analyst"}:
            content = json.dumps(_p36_k3_note())
        else:
            payload = _p36_pm_synthesis_payload()
            payload["trust_assessment"] = f"{payload['trust_assessment']} The unreviewed value is 999."
            content = json.dumps(payload)
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status="ok",
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=content,
            is_mock=True,
            finish_reason="stop",
        )


def test_p36_starved_package_drops_unproven_digits_but_keeps_honest_public_gaps() -> None:
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=False),
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=_P36StarvedPackageProvider(),
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )

    roles = {role.role_name: role for role in summary.role_summaries}
    assert roles["technical_analyst"].live_report_markdown is None
    # Route changed with the run-owned basis and the subject did not: a starved
    # package still reaches the reader with no unproven digit. Technical used to
    # dispatch, write, and be caught by the no-facts content gate; its basis now
    # has no offerable required function, so it ends as no_evidence BEFORE the
    # provider call. Earlier, cheaper, and a more accurate reason.
    assert _analysis_status(summary, "technical_analyst") == "no_evidence"
    assert roles["fundamentals_analyst"].live_report_markdown is not None
    assert roles["news_analyst"].live_report_markdown is not None
    assert "named gap" in roles["fundamentals_analyst"].live_report_markdown
    assert "##### Filing and release record" in roles["news_analyst"].live_report_markdown
    assert summary.final_synthesis_authored_by == "deterministic_template"
    assert summary.tool_run_artifact is not None
    assert summary.tool_run_artifact.pm_synthesis is None
    assert summary.tool_run_artifact.provider_runs[-1].role_name == "portfolio_manager_agent"
    pm_payload = _p36_pm_synthesis_payload()
    pm_payload["trust_assessment"] = f"{pm_payload['trust_assessment']} The unreviewed value is 999."
    assert _validate_pm_payload(pm_payload) == NUMERIC_PROVENANCE_FLAG


@pytest.mark.parametrize(
    ("unsafe_pm", "unavailable_pm", "expected_line"),
    (
        (True, False, "did not pass its safety checks and was omitted"),
        (False, True, "was not available for this run"),
    ),
)
def test_p36_pm_loop_drops_the_whole_block_to_the_deterministic_floor(
    unsafe_pm: bool,
    unavailable_pm: bool,
    expected_line: str,
) -> None:
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 12, tzinfo=UTC),
        llm_provider=_P36PmLoopProvider(unsafe_pm=unsafe_pm, unavailable_pm=unavailable_pm),
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )
    assert summary.final_synthesis_authored_by == "deterministic_template"
    assert expected_line in (summary.final_synthesis_markdown or "")
    assert summary.tool_run_artifact is not None
    assert summary.tool_run_artifact.pm_synthesis is None
    assert summary.tool_run_artifact.pm_fallback_reason == ("gate_drop" if unsafe_pm else "unavailable")
    assert summary.tool_run_artifact.pm_gate_failure_code == (
        ADVICE_BOUNDARY_FLAG if unsafe_pm else None
    )


@pytest.mark.parametrize(
    ("validation_error", "expected_code"),
    (
        ("candidate contains forbidden private fields", "private_leak_blocked"),
        ("candidate contains a source URL or raw source reference", "source_leak_blocked"),
        ("candidate contains an invented technical level or price target", "invented_metric_blocked"),
        ("candidate display_token_blocked: ['final_synthesis_markdown']", "display_token_blocked"),
        ("candidate cites evidence outside the role boundary", "evidence_reference_blocked"),
        ("candidate rejected by an unclassified read contract", "read_contract_validation_blocked"),
    ),
)
def test_p36_n3c_candidate_scan_drops_pm_before_freeze_with_closed_diagnostic(
    monkeypatch: pytest.MonkeyPatch,
    validation_error: str,
    expected_code: str,
) -> None:
    pm_marker = "The deterministic findings and accepted sections provide frozen context for this report."

    def reject_candidate(payload, *, label, evidence_package=None, allow_p36_live_markdown=False):
        assert label == "p36 PM final-synthesis candidate"
        assert evidence_package is not None
        assert pm_marker in payload["final_synthesis_markdown"]
        raise ValueError(validation_error)

    monkeypatch.setattr(runner, "validate_agent_team_report_output", reject_candidate)
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 22, tzinfo=UTC),
        llm_provider=_P36PmLoopProvider(),
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )

    assert summary.final_synthesis_authored_by == "deterministic_template"
    assert summary.tool_run_artifact is not None
    assert summary.tool_run_artifact.pm_synthesis is None
    assert summary.tool_run_artifact.pm_fallback_reason == "gate_drop"
    assert summary.tool_run_artifact.pm_gate_failure_code == expected_code
    assert pm_marker not in repr(summary.model_dump(mode="python"))
    assert "did not pass its safety checks and was omitted" in (summary.final_synthesis_markdown or "")


def test_p36_n3c_readback_keeps_an_accepted_candidate_without_provider_or_source_rerun() -> None:
    provider = _P36PmLoopProvider()
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 22, tzinfo=UTC),
        llm_provider=provider,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )
    assert summary.final_synthesis_authored_by == "portfolio_manager_agent"
    assert summary.tool_run_artifact is not None
    frozen_document = summary.final_synthesis_markdown
    calls_before_readback = len(provider.calls)

    restored = SavedToolMediatedRunArtifactRead.model_validate(summary.tool_run_artifact.model_dump(mode="json"))

    assert restored.pm_synthesis == summary.tool_run_artifact.pm_synthesis
    assert summary.final_synthesis_markdown == frozen_document
    assert len(provider.calls) == calls_before_readback


def test_p36_n3c_scans_the_exact_document_that_is_persisted_and_keeps_read_time_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = _P36PmLoopProvider()
    original_validator = runner.validate_agent_team_report_output
    candidates: list[dict[str, object]] = []

    def record_candidate(payload, **kwargs):
        candidates.append(dict(payload))
        return original_validator(payload, **kwargs)

    monkeypatch.setattr(runner, "validate_agent_team_report_output", record_candidate)
    evidence = _public_calculation_evidence(include_eod=True)
    summary = build_tool_mediated_agent_team_summary(
        evidence,
        report_generated_at=datetime(2026, 7, 22, tzinfo=UTC),
        llm_provider=provider,
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )

    assert len(candidates) == 1
    assert candidates[0]["final_synthesis_markdown"] == summary.final_synthesis_markdown
    assert candidates[0]["evidence_references"] == summary.evidence_references

    unsafe_frozen_payload = summary.model_dump(mode="python")
    unsafe_frozen_payload["final_synthesis_markdown"] = "https://unsafe.example.invalid/raw-reference"
    with pytest.raises(ValueError, match="source URL"):
        validate_agent_team_report_output(
            unsafe_frozen_payload,
            label="agent-team saved report",
            evidence_package=evidence,
        )


def test_p36_n1_legacy_artifacts_default_new_diagnostics_to_none() -> None:
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 22, tzinfo=UTC),
        llm_provider=_P36PmLoopProvider(unavailable_pm=True),
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )
    assert summary.tool_run_artifact is not None

    artifact_payload = summary.tool_run_artifact.model_dump(mode="json")
    artifact_payload.pop("pm_gate_failure_code")
    for finding_set in artifact_payload["audited_findings"]:
        finding_set.pop("analyst_note_failure_code")
    legacy_artifact = SavedToolMediatedRunArtifactRead.model_validate(artifact_payload)
    assert legacy_artifact.pm_gate_failure_code is None
    assert all(item.analyst_note_failure_code is None for item in legacy_artifact.audited_findings)

    risk = next(item for item in summary.role_summaries if item.role_name == "risk_management_agent")
    role_payload = risk.model_dump(mode="json")
    role_payload.pop("analyst_note_failure_code")
    legacy_role = SavedAgentTeamRoleSummaryRead.model_validate(role_payload)
    assert legacy_role.analyst_note_failure_code is None


def test_p36_n1_diagnostic_fields_reject_free_form_values() -> None:
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 22, tzinfo=UTC),
        llm_provider=_P36PmLoopProvider(unavailable_pm=True),
        p36_public_live_enabled=True,
        p36_pm_live_enabled=True,
    )
    assert summary.tool_run_artifact is not None

    artifact_payload = summary.tool_run_artifact.model_dump(mode="json")
    artifact_payload["pm_gate_failure_code"] = "free_form_provider_text"
    with pytest.raises(ValidationError):
        SavedToolMediatedRunArtifactRead.model_validate(artifact_payload)

    risk = next(item for item in summary.role_summaries if item.role_name == "risk_management_agent")
    role_payload = risk.model_dump(mode="json")
    role_payload["analyst_note_failure_code"] = "free_form_provider_text"
    with pytest.raises(ValidationError):
        SavedAgentTeamRoleSummaryRead.model_validate(role_payload)
