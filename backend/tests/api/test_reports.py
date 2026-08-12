from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
import json
from threading import Event, Lock
from time import sleep
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes import reports as report_routes
from app.api.routes.trade_reviews import _saved_review_safe_caveat_code_tuple
from app.config import Settings
from app.db.session import SessionLocal
from app.models.broker_account import BrokerAccount
from app.models.broker_connection import BrokerConnection
from app.models.report_message import ReportMessage
from app.models.report_thread import ReportThread
from app.models.saved_review_source import SavedReviewSource
from app.schemas.reports import (
    AgentTeamReportRead,
    AgentTeamReportRoleSectionRead,
    AgentTeamGenerationNotReadyDetailRead,
    SavedAgentTeamRoleSummaryRead,
    SavedAgentTeamSummaryRead,
    SavedEvidencePackageRead,
    SavedReviewArtifactCreateRequest,
    SavedReviewArtifactRead,
)
from app.schemas.trade_review_workspace import validate_trade_review_saved_source_reference
from app.services.agent_team import tool_mediated_report
from app.services.agent_team.llm_clients.contracts import (
    AGENT_TEAM_ROLES,
    LLMProviderRequest,
    LLMProviderResponse,
    LLMProviderStatus,
    find_secret_like_values,
)
from app.services.agent_team.llm_clients.factory import LLMProviderResolution
from app.services.agent_team.orchestration import tool_mediated_runner
from app.services.agent_team.orchestration.models import LIVE_PROMPT_VERSION
from app.services.market_data.eod_history import (
    MarketContextExecutionContext,
    MarketContextPolicy,
    market_context_execution_context_for_client,
)
from app.services.privacy import FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS, find_forbidden_keys
from app.services.reports import agent_team_report as agent_team_report_service
from app.services.reports import crud as report_service
from app.services.reports.public_evidence import (
    EdgarCompanyProfileSourcePolicy,
    EdgarRecentFilingsSourcePolicy,
)
from app.services.reports.source_snapshots import (
    FmpFundamentalsSourcePolicy,
    FredMacroSeriesSourcePolicy,
    fmp_fundamentals_execution_context_for_client,
    fred_macro_series_execution_context_for_client,
)
from app.services.trade_review import exposure_adapter as exposure_adapter_service


pytestmark = [pytest.mark.api, pytest.mark.db]


def test_create_list_and_get_report_thread_detail(client: TestClient, db_session: Session) -> None:
    user_response = client.post("/users", json={"display_name": "Demo Report API", "email": "report-api@example.com"})
    user_id = user_response.json()["id"]

    account_response = client.post(
        f"/users/{user_id}/accounts",
        json={
            "broker_name": "Demo Broker",
            "account_type": "taxable_individual",
            "display_name": "Demo Taxable",
            "base_currency": "USD",
        },
    )
    account_id = account_response.json()["id"]

    create_response = client.post(
        f"/users/{user_id}/reports",
        json={
            "account_id": account_id,
            "title": "Synthetic portfolio review",
            "report_type": "portfolio_review",
        },
    )

    assert create_response.status_code == 201
    created = create_response.json()
    assert created["user_id"] == user_id
    assert created["account_id"] == account_id
    assert created["title"] == "Synthetic portfolio review"
    assert created["deleted_at"] is None
    assert created["scope_metadata"] is None
    assert created["public_evidence_attribution"] is None
    assert created["projected_role_section_coverage"] is None

    db_session.add(
        ReportMessage(
            thread_id=created["id"],
            sender_type="system",
            message_type="markdown_report",
            content_markdown="# Synthetic",
            sequence=1,
        )
    )
    db_session.commit()

    list_response = client.get(f"/users/{user_id}/reports")
    assert list_response.status_code == 200
    listed = list_response.json()
    assert [thread["id"] for thread in listed] == [created["id"]]
    assert listed[0]["scope_metadata"] is None
    assert listed[0]["public_evidence_attribution"] is None
    assert listed[0]["projected_role_section_coverage"] is None

    detail_response = client.get(f"/users/{user_id}/reports/{created['id']}")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["id"] == created["id"]
    assert detail["scope_metadata"] is None
    assert detail["public_evidence_attribution"] is None
    assert detail["agent_team_report"] is None
    assert detail["agent_team_retry_eligible"] is None
    assert detail["messages"][0]["message_type"] == "markdown_report"
    assert detail["messages"][0]["content_markdown"] == "# Synthetic"
    assert not find_forbidden_keys(
        detail["scope_metadata"],
        forbidden_keys=FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS,
    )


def test_report_detail_retry_eligibility_uses_only_frozen_pre_provider_failure(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email="retry-eligibility@example.com",
        source_reference="workspace_retryeligibility1",
    )
    report_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(thread_id))
    assert report_thread is not None
    artifact = report_service.saved_review_artifact_for_thread(report_thread)
    summary = agent_team_report_service.build_agent_team_summary_from_evidence(
        SavedEvidencePackageRead.from_saved_review_artifact(artifact),
        mode="provider_unavailable",
        report_generated_at=datetime(2026, 7, 31, 12, tzinfo=UTC),
    )
    frozen_payload = dict(report_thread.saved_artifact_json or {})
    frozen_payload["agent_summary"] = summary.model_dump(mode="json")
    report_thread.saved_artifact_json = frozen_payload
    db_session.commit()

    def _unexpected_readback_work(*args: object, **kwargs: object) -> object:
        raise AssertionError("Frozen report detail readback must not resolve providers, sources, or generation")

    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_agent_team_report_provider_resolution",
        _unexpected_readback_work,
    )
    monkeypatch.setattr(
        agent_team_report_service,
        "generate_agent_team_report_for_thread",
        _unexpected_readback_work,
    )
    _install_unexpected_generation_source_resolvers(monkeypatch)

    response = client.get(f"/users/{user_id}/reports/{thread_id}")

    assert response.status_code == 200
    detail = response.json()
    assert detail["agent_team_retry_eligible"] is True
    assert detail["agent_team_report"] is not None


def test_create_saved_review_artifact_persists_generation_time_scope(client: TestClient, db_session: Session) -> None:
    user_response = client.post("/users", json={"display_name": "Saved Review User", "email": "saved@example.com"})
    user_id = user_response.json()["id"]
    generated_at = datetime(2026, 6, 13, 15, 30, tzinfo=UTC).isoformat()
    source_payload = {
        "source_kind": "trade_review_workspace",
        "source_reference": "workspace_savedreview1",
        "title": "Saved covered-call review",
        "report_type": "trade_review",
        "scope_metadata": _scope_metadata_payload("Primary reviewed account"),
        "deterministic_summary": _deterministic_summary_payload(),
        "generated_at": generated_at,
        "limitations": ("Generated from reviewed data available at the time.",),
        "caveat_codes": ("selected_context_scope",),
    }
    source = report_service.record_saved_review_source(
        db_session,
        UUID(user_id),
        SavedReviewArtifactCreateRequest(**source_payload),
    )
    assert source is not None

    response = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": "workspace_savedreview1",
            "title": "Saved covered-call review",
            "report_type": "trade_review",
            "scope_metadata": _scope_metadata_payload("Client supplied scope must be ignored"),
            "deterministic_summary": {
                **_deterministic_summary_payload(),
                "symbol_or_underlying": "MSFT",
            },
        },
    )

    assert response.status_code == 201
    saved = response.json()
    assert saved["status"] == "saved"
    assert saved["artifact_reference"].startswith("svrev_")
    assert saved["scope_metadata"]["scope_summary_label"] == (
        "Review account selected · Context scope: Selected reviewed context."
    )
    assert saved["deterministic_summary"]["review_actionability_status"] == "analysis_only"
    assert saved["deterministic_summary"]["symbol_or_underlying"] == "HOOD"
    assert saved["generated_at"] == generated_at.replace("+00:00", "Z")
    assert not find_forbidden_keys(saved, forbidden_keys=FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS)

    list_response = client.get(f"/users/{user_id}/reports")
    assert list_response.status_code == 200
    listed = list_response.json()
    assert len(listed) == 1
    assert listed[0]["scope_metadata"]["scope_summary_label"] == saved["scope_metadata"]["scope_summary_label"]
    assert listed[0]["projected_role_section_coverage"] == {
        "rendered_role_section_count": 0,
        "total_role_section_count": 0,
    }

    # Later mutable account/context state must not reinterpret the saved report scope.
    account_response = client.post(
        f"/users/{user_id}/accounts",
        json={
            "broker_name": "Later Broker",
            "account_type": "taxable_individual",
            "display_name": "Later Account",
            "base_currency": "USD",
        },
    )
    assert account_response.status_code == 201

    detail_response = client.get(f"/users/{user_id}/reports/{listed[0]['id']}")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["scope_metadata"] == listed[0]["scope_metadata"]
    assert detail["agent_team_retry_eligible"] is False
    assert detail["scope_metadata"]["scope_summary_label"] == (
        "Review account selected · Context scope: Selected reviewed context."
    )


def test_report_list_coverage_counts_only_nonempty_frozen_role_sections(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, _ = _create_saved_agent_report_thread(
        client,
        db_session,
        email="projected-coverage@example.com",
        source_reference="workspace_projectedcoverage1",
    )
    frozen_projection = AgentTeamReportRead.model_construct(
        role_sections=(
            AgentTeamReportRoleSectionRead.model_construct(section_markdown="## Analysis\nSynthetic frozen section."),
            AgentTeamReportRoleSectionRead.model_construct(section_markdown=""),
            AgentTeamReportRoleSectionRead.model_construct(section_markdown=" \n\t "),
            AgentTeamReportRoleSectionRead.model_construct(section_markdown=None),
        )
    )

    def _unexpected_readback_work(*args: object, **kwargs: object) -> object:
        raise AssertionError("Frozen report-list readback must not resolve providers, sources, or generation")

    with monkeypatch.context() as readback_monkeypatch:
        readback_monkeypatch.setattr(
            report_routes.AgentTeamReportRead,
            "from_saved_review_artifact",
            classmethod(lambda cls, artifact, **_: frozen_projection),
        )
        readback_monkeypatch.setattr(
            agent_team_report_service,
            "resolve_agent_team_report_provider_resolution",
            _unexpected_readback_work,
        )
        readback_monkeypatch.setattr(
            agent_team_report_service,
            "generate_agent_team_report_for_thread",
            _unexpected_readback_work,
        )
        readback_monkeypatch.setattr(
            report_routes,
            "_resolve_fmp_eod_history_generation_context",
            _unexpected_readback_work,
        )
        readback_monkeypatch.setattr(
            report_routes,
            "_resolve_fmp_fundamentals_generation_context",
            _unexpected_readback_work,
        )
        readback_monkeypatch.setattr(
            report_routes,
            "_resolve_edgar_report_evidence_generation_context",
            _unexpected_readback_work,
        )
        response = client.get(f"/users/{user_id}/reports")

    assert response.status_code == 200
    assert response.json()[0]["projected_role_section_coverage"] == {
        "rendered_role_section_count": 1,
        "total_role_section_count": 4,
    }


def test_reports_reader_routes_omit_invalid_legacy_synthesis_without_rerunning(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email="legacy-reader-projection@example.com",
        source_reference="workspace_legacyreaderprojection1",
    )
    report_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(thread_id))
    assert report_thread is not None
    base_artifact = report_service.saved_review_artifact_for_thread(report_thread)
    legacy_summary = SavedAgentTeamSummaryRead.model_construct(
        run_status="completed",
        provider_mode="tool_mediated_live",
        report_generated_at=None,
        role_summaries=(
            SavedAgentTeamRoleSummaryRead(
                role_name="risk_management_agent",
                display_name="Risk Manager",
                role_status="completed",
                provider_status="ok",
                summary_markdown="Frozen deterministic risk details.",
                warning_codes=(),
            ),
        ),
        warning_codes=(),
        report_status="full_agent_report",
        final_synthesis_markdown="Legacy synthesis contains an invented target $100.",
        final_synthesis_authored_by="portfolio_manager_agent",
        evidence_schema_version="p36_evidence_v1",
        evidence_references=(),
        tool_run_artifact=None,
    )
    legacy_artifact = base_artifact.model_copy(update={"agent_summary": legacy_summary})

    def _frozen_legacy_artifact(*args: object, **kwargs: object) -> SavedReviewArtifactRead:
        return legacy_artifact

    def _unexpected_readback_work(*args: object, **kwargs: object) -> object:
        raise AssertionError("Frozen reader routes must not resolve providers, sources, or generation")

    monkeypatch.setattr(report_routes.report_service, "saved_review_artifact_for_thread", _frozen_legacy_artifact)
    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_agent_team_report_provider_resolution",
        _unexpected_readback_work,
    )
    monkeypatch.setattr(agent_team_report_service, "generate_agent_team_report_for_thread", _unexpected_readback_work)
    _install_unexpected_generation_source_resolvers(monkeypatch)

    list_response = client.get(f"/users/{user_id}/reports")
    detail_response = client.get(f"/users/{user_id}/reports/{thread_id}")

    assert list_response.status_code == 200
    assert detail_response.status_code == 200
    assert detail_response.json()["agent_team_report"]["final_synthesis"] is None


def test_generate_agent_team_report_persists_summary_and_projects_on_reports(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_response = client.post("/users", json={"display_name": "Agent Report User", "email": "agent-report@example.com"})
    user_id = user_response.json()["id"]
    source_payload = SavedReviewArtifactCreateRequest(
        source_kind="trade_review_workspace",
        source_reference="workspace_agentreport1",
        title="Saved covered-call review",
        report_type="trade_review",
        scope_metadata=_scope_metadata_payload("Primary reviewed account"),
        deterministic_summary=_deterministic_summary_payload(),
        limitations=("Generated from reviewed data available at the time.",),
        caveat_codes=("selected_context_scope",),
    )
    assert report_service.record_saved_review_source(db_session, UUID(user_id), source_payload) is not None
    save_response = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": "workspace_agentreport1",
            "title": "Saved covered-call review",
            "report_type": "trade_review",
        },
    )
    thread_id = client.get(f"/users/{user_id}/reports").json()[0]["id"]

    first_generated_at = datetime(2026, 6, 15, 18, 0, tzinfo=UTC)
    monkeypatch.setattr(agent_team_report_service, "_now_utc", lambda: first_generated_at)
    response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")

    assert response.status_code == 201
    saved = response.json()
    assert saved["agent_summary"]["report_status"] == "full_agent_report"
    assert saved["agent_summary"]["report_generated_at"] == first_generated_at.isoformat().replace("+00:00", "Z")
    assert saved["public_evidence"]["public_evidence_mode"] == "not_reviewed"
    assert saved["public_evidence"]["public_company_profile"]["availability"] == "not_reviewed"
    assert saved["agent_summary"]["final_synthesis_markdown"] is not None
    assert saved["agent_summary"]["evidence_schema_version"] == "p29a_t1_v1"
    assert saved["agent_summary"]["role_summaries"]
    immutable_saved_source = {
        "source_reference": saved["source_reference"],
        "scope_metadata": saved["scope_metadata"],
        "deterministic_summary": saved["deterministic_summary"],
        "generated_at": saved["generated_at"],
    }
    agent_summary_rendered = repr(saved["agent_summary"]).lower()
    assert "primary reviewed account" not in agent_summary_rendered
    assert "acctref_savedreview1" not in agent_summary_rendered
    assert not find_forbidden_keys(saved, forbidden_keys=FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS)

    listed = client.get(f"/users/{user_id}/reports").json()
    assert listed[0]["agent_summary"]["report_status"] == "full_agent_report"
    assert listed[0]["public_evidence_attribution"] is None

    def _unexpected_readback_work(*args: object, **kwargs: object) -> object:
        raise AssertionError("Frozen report detail readback must not resolve providers, sources, or generation")

    with monkeypatch.context() as readback_monkeypatch:
        readback_monkeypatch.setattr(
            agent_team_report_service, "resolve_agent_team_report_provider_resolution", _unexpected_readback_work
        )
        readback_monkeypatch.setattr(agent_team_report_service, "generate_agent_team_report_for_thread", _unexpected_readback_work)
        readback_monkeypatch.setattr(report_routes, "_resolve_fmp_eod_history_generation_context", _unexpected_readback_work)
        readback_monkeypatch.setattr(report_routes, "_resolve_fmp_fundamentals_generation_context", _unexpected_readback_work)
        readback_monkeypatch.setattr(report_routes, "_resolve_edgar_report_evidence_generation_context", _unexpected_readback_work)
        list_readback = client.get(f"/users/{user_id}/reports")
        assert list_readback.status_code == 200
        detail = client.get(f"/users/{user_id}/reports/{thread_id}").json()
    coverage = list_readback.json()[0]["projected_role_section_coverage"]
    assert detail["agent_summary"] == listed[0]["agent_summary"]
    assert detail["public_evidence_attribution"] is None
    assert detail["agent_team_report"] is not None
    assert detail["agent_team_report"]["role_sections"]
    assert "tool_run_artifact" not in detail["agent_team_report"]
    assert detail["agent_team_retry_eligible"] is False
    assert coverage == {
        "rendered_role_section_count": sum(
            bool(section["section_markdown"])
            for section in detail["agent_team_report"]["role_sections"]
        ),
        "total_role_section_count": len(detail["agent_team_report"]["role_sections"]),
    }

    second_generated_at = datetime(2026, 6, 15, 18, 5, tzinfo=UTC)
    monkeypatch.setattr(agent_team_report_service, "_now_utc", lambda: second_generated_at)
    regenerated_response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")

    assert regenerated_response.status_code == 201
    regenerated = regenerated_response.json()
    assert regenerated["agent_summary"]["report_generated_at"] == second_generated_at.isoformat().replace("+00:00", "Z")
    assert regenerated["agent_summary"]["report_status"] == "full_agent_report"
    assert regenerated["public_evidence"] == saved["public_evidence"]
    assert {
        "source_reference": regenerated["source_reference"],
        "scope_metadata": regenerated["scope_metadata"],
        "deterministic_summary": regenerated["deterministic_summary"],
        "generated_at": regenerated["generated_at"],
    } == immutable_saved_source


def test_generate_agent_team_report_route_ignores_client_requested_tool_mode(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email="client-mode-ignored@example.com",
        source_reference="workspace_clientmode1",
    )

    def _unexpected_provider_resolution() -> LLMProviderResolution:
        raise AssertionError("Provider resolution should not run without backend tool-mediated opt-in")

    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_agent_team_report_provider_resolution",
        _unexpected_provider_resolution,
    )
    response = client.post(
        f"/users/{user_id}/reports/{thread_id}/agent-team-report",
        json={"mode": "tool_mediated", "provider": "fake_live_provider"},
    )

    assert response.status_code == 201
    saved = response.json()
    assert saved["agent_summary"]["provider_mode"] == "deterministic_template"
    assert "tool_run_artifact" not in saved["agent_summary"]


def test_prepare_evidence_operating_company_freezes_all_lanes_and_reuses_them_without_llm_or_source_calls(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email="prepare-ready@example.com",
        source_reference="workspace_prepareready1",
        deterministic_summary=_deterministic_summary_for_identity(
            resolved_instrument_kind="operating_company_equity",
            resolution_status="confirmed",
        ),
    )
    profile_client = _CountingEdgarProfileClient()
    filings_client = _CountingEdgarRecentFilingsClient()
    fundamentals_client = _CountingFmpFundamentalsClient()
    eod_client = _CountingFmpEodClient()
    monkeypatch.setattr(
        report_routes,
        "_resolve_edgar_report_evidence_generation_context",
        lambda: (
            EdgarCompanyProfileSourcePolicy(enabled=True),
            profile_client,
            EdgarRecentFilingsSourcePolicy(enabled=True),
            filings_client,
        ),
    )
    monkeypatch.setattr(
        report_routes,
        "_resolve_fmp_fundamentals_generation_context",
        lambda: (
            FmpFundamentalsSourcePolicy(enabled=True),
            fmp_fundamentals_execution_context_for_client(
                fundamentals_client,
                collected_at=datetime(2026, 7, 16, 12, tzinfo=UTC),
            ),
        ),
    )
    monkeypatch.setattr(
        report_routes,
        "_resolve_fmp_eod_history_generation_context",
        lambda: (
            MarketContextPolicy(mode="live"),
            market_context_execution_context_for_client(
                eod_client,
                collected_at=datetime(2026, 7, 16, 12, tzinfo=UTC),
            ),
        ),
    )

    def _unexpected_provider_resolution(*_: object, **__: object) -> LLMProviderResolution:
        raise AssertionError("prepare-evidence must not resolve an LLM provider")

    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_agent_team_report_provider_resolution",
        _unexpected_provider_resolution,
    )
    prepared_response = client.post(f"/users/{user_id}/reports/{thread_id}/prepare-evidence")

    assert prepared_response.status_code == 200
    prepared = prepared_response.json()
    assert set(prepared) == {
        "resolved_instrument_kind",
        "resolution_status",
        "readiness",
        "evidence_state",
        "lanes",
    }
    assert prepared["resolved_instrument_kind"] == "operating_company_equity"
    assert prepared["resolution_status"] == "confirmed"
    assert prepared["readiness"] == "ready"
    assert prepared["evidence_state"] == "prepared"
    assert {lane["lane_key"]: lane["availability"] for lane in prepared["lanes"]} == {
        "eod_history": "available",
        "company_profile": "available",
        "company_recent_filings": "available",
        "company_fundamentals": "available",
        "etf_profile": "not_applicable",
        "etf_holdings": "not_applicable",
        "etf_fund_events": "not_applicable",
    }
    assert all(set(lane) == {"lane_key", "requirement", "availability", "caveat_codes"} for lane in prepared["lanes"])
    assert profile_client.calls == ("fetch_company_tickers", "fetch_submissions:CIK 0000123456")
    assert filings_client.calls == ("fetch_company_tickers", "fetch_submissions:CIK 0000123456")
    assert fundamentals_client.calls == ("income", "balance", "cash_flow")
    assert eod_client.calls == (("HOOD", 260),)
    assert not find_forbidden_keys(prepared, forbidden_keys=FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS)
    assert not find_secret_like_values(prepared)
    rendered_readiness = repr(prepared).lower()
    for forbidden in (
        "hood",
            "source_label",
            "fact_key",
            "value_label",
            "account",
            "http",
        "prompt",
        "provider",
    ):
        assert forbidden not in rendered_readiness

    report_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(thread_id))
    assert report_thread is not None
    frozen_before = deepcopy(report_thread.saved_artifact_json["public_evidence"])
    raising_profile = _CountingEdgarProfileClient(raise_on_call=True)
    raising_filings = _CountingEdgarRecentFilingsClient(raise_on_call=True)
    raising_fundamentals = _CountingFmpFundamentalsClient(raise_on_call=True)
    raising_eod = _CountingFmpEodClient(raise_on_call=True)
    monkeypatch.setattr(
        report_routes,
        "_resolve_edgar_report_evidence_generation_context",
        lambda: (
            EdgarCompanyProfileSourcePolicy(enabled=True),
            raising_profile,
            EdgarRecentFilingsSourcePolicy(enabled=True),
            raising_filings,
        ),
    )
    monkeypatch.setattr(
        report_routes,
        "_resolve_fmp_fundamentals_generation_context",
        lambda: (
            FmpFundamentalsSourcePolicy(enabled=True),
            fmp_fundamentals_execution_context_for_client(raising_fundamentals),
        ),
    )
    monkeypatch.setattr(
        report_routes,
        "_resolve_fmp_eod_history_generation_context",
        lambda: (
            MarketContextPolicy(mode="live"),
            market_context_execution_context_for_client(raising_eod),
        ),
    )

    frozen_response = client.post(f"/users/{user_id}/reports/{thread_id}/prepare-evidence")
    assert frozen_response.status_code == 200
    assert frozen_response.json()["evidence_state"] == "frozen"
    assert client.get(f"/users/{user_id}/reports/{thread_id}").status_code == 200
    generated_response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")
    assert generated_response.status_code == 201
    assert raising_profile.calls == ()
    assert raising_filings.calls == ()
    assert raising_fundamentals.calls == ()
    assert raising_eod.calls == ()
    db_session.expire_all()
    refreshed_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(thread_id))
    assert refreshed_thread is not None
    assert refreshed_thread.saved_artifact_json["public_evidence"] == frozen_before


def test_prepare_evidence_and_generation_serialize_first_freeze_without_lost_artifact_fields(
    client: TestClient,
    db_session: Session,
) -> None:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email="prepare-concurrent@example.com",
        source_reference="workspace_prepareconcurrent1",
        deterministic_summary=_deterministic_summary_for_identity(
            resolved_instrument_kind="operating_company_equity",
            resolution_status="confirmed",
        ),
    )
    profile_client = _BlockingEdgarProfileClient()
    profile_policy = EdgarCompanyProfileSourcePolicy(enabled=True)
    generation_started = Event()

    def _prepare() -> object:
        with SessionLocal() as session:
            return agent_team_report_service.prepare_public_evidence_for_thread(
                session,
                UUID(user_id),
                UUID(thread_id),
                edgar_policy=profile_policy,
                edgar_client=profile_client,
            )

    def _generate() -> object:
        generation_started.set()
        with SessionLocal() as session:
            return agent_team_report_service.generate_agent_team_report_for_thread(
                session,
                UUID(user_id),
                UUID(thread_id),
                edgar_policy=profile_policy,
                edgar_client=profile_client,
            )

    with ThreadPoolExecutor(max_workers=2) as executor:
        prepared_future = executor.submit(_prepare)
        assert profile_client.first_source_call.wait(timeout=5)
        generated_future = executor.submit(_generate)
        assert generation_started.wait(timeout=5)
        # Give the second session time to reach the row lock while the first
        # source call is intentionally held open.
        sleep(0.1)
        profile_client.release_source_call.set()
        prepared = prepared_future.result(timeout=10)
        generated = generated_future.result(timeout=10)

    assert prepared is not None
    assert prepared.evidence_state == "prepared"
    assert generated is not None
    assert profile_client.calls == ("fetch_company_tickers", "fetch_submissions:CIK 0000123456")
    db_session.expire_all()
    report_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(thread_id))
    assert report_thread is not None
    artifact = report_service.saved_review_artifact_for_thread(report_thread)
    assert artifact.public_evidence is not None
    assert artifact.agent_summary is not None


def test_prepare_evidence_operating_company_reports_partial_and_not_ready_without_fabrication(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    partial_user_id, partial_thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email="prepare-partial@example.com",
        source_reference="workspace_preparepartial1",
        deterministic_summary=_deterministic_summary_for_identity(
            resolved_instrument_kind="operating_company_equity",
            resolution_status="mismatch_reconciled",
        ),
    )
    profile_client = _CountingEdgarProfileClient()
    unavailable_filings = _CountingEdgarRecentFilingsClient(raise_on_call=True)
    monkeypatch.setattr(
        report_routes,
        "_resolve_edgar_report_evidence_generation_context",
        lambda: (
            EdgarCompanyProfileSourcePolicy(enabled=True),
            profile_client,
            EdgarRecentFilingsSourcePolicy(enabled=True),
            unavailable_filings,
        ),
    )
    monkeypatch.setattr(report_routes, "_resolve_fmp_fundamentals_generation_context", lambda: (None, None))
    monkeypatch.setattr(report_routes, "_resolve_fmp_eod_history_generation_context", lambda: (None, None))

    partial_response = client.post(
        f"/users/{partial_user_id}/reports/{partial_thread_id}/prepare-evidence"
    )
    assert partial_response.status_code == 200
    assert partial_response.json()["readiness"] == "partial"
    assert partial_response.json()["resolution_status"] == "mismatch_reconciled"
    partial_lanes = {lane["lane_key"]: lane for lane in partial_response.json()["lanes"]}
    assert partial_lanes["company_recent_filings"]["caveat_codes"] == ["evidence_not_available"]
    assert "edgar" not in repr(partial_response.json()).lower()
    assert "fmp" not in repr(partial_response.json()).lower()
    assert sum(
        lane["availability"] in {"available", "limited"}
        for lane in partial_response.json()["lanes"]
    ) == 1

    none_user_id, none_thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email="prepare-none@example.com",
        source_reference="workspace_preparenone1",
        deterministic_summary=_deterministic_summary_for_identity(
            resolved_instrument_kind="operating_company_equity",
            resolution_status="confirmed",
        ),
    )
    monkeypatch.setattr(
        report_routes,
        "_resolve_edgar_report_evidence_generation_context",
        lambda: (None, None, None, None),
    )
    none_response = client.post(f"/users/{none_user_id}/reports/{none_thread_id}/prepare-evidence")
    assert none_response.status_code == 200
    assert none_response.json()["readiness"] == "not_ready"
    none_lanes = {lane["lane_key"]: lane for lane in none_response.json()["lanes"]}
    for lane_key in ("eod_history", "company_profile", "company_recent_filings", "company_fundamentals"):
        assert none_lanes[lane_key]["availability"] == "not_reviewed"
        assert none_lanes[lane_key]["caveat_codes"] == ["evidence_not_reviewed"]
    for lane_key in ("etf_profile", "etf_holdings", "etf_fund_events"):
        assert none_lanes[lane_key]["availability"] == "not_applicable"


def test_prepare_evidence_etf_calls_only_eod_and_keeps_etf_contract_not_ready(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email="prepare-etf@example.com",
        source_reference="workspace_prepareetf1",
        deterministic_summary=_deterministic_summary_for_identity(
            resolved_instrument_kind="etf_or_fund",
            resolution_status="confirmed",
            symbol="QQQ",
        ),
    )
    profile_client = _CountingEdgarProfileClient(raise_on_call=True)
    filings_client = _CountingEdgarRecentFilingsClient(raise_on_call=True)
    fundamentals_client = _CountingFmpFundamentalsClient(raise_on_call=True)
    eod_client = _CountingFmpEodClient()
    monkeypatch.setattr(
        report_routes,
        "_resolve_edgar_report_evidence_generation_context",
        lambda: (
            EdgarCompanyProfileSourcePolicy(enabled=True),
            profile_client,
            EdgarRecentFilingsSourcePolicy(enabled=True),
            filings_client,
        ),
    )
    monkeypatch.setattr(
        report_routes,
        "_resolve_fmp_fundamentals_generation_context",
        lambda: (
            FmpFundamentalsSourcePolicy(enabled=True),
            fmp_fundamentals_execution_context_for_client(fundamentals_client),
        ),
    )
    monkeypatch.setattr(
        report_routes,
        "_resolve_fmp_eod_history_generation_context",
        lambda: (
            MarketContextPolicy(mode="live"),
            market_context_execution_context_for_client(eod_client),
        ),
    )

    response = client.post(f"/users/{user_id}/reports/{thread_id}/prepare-evidence")
    assert response.status_code == 200
    readiness = response.json()
    assert readiness["readiness"] == "not_ready"
    by_lane = {lane["lane_key"]: lane for lane in readiness["lanes"]}
    assert by_lane["eod_history"]["availability"] == "available"
    for lane_key in ("company_profile", "company_recent_filings", "company_fundamentals"):
        assert by_lane[lane_key]["requirement"] == "not_applicable"
        assert by_lane[lane_key]["availability"] == "not_applicable"
    for lane_key in ("etf_profile", "etf_holdings"):
        assert by_lane[lane_key]["requirement"] == "required"
        assert by_lane[lane_key]["caveat_codes"] == ["etf_evidence_contract_not_available"]
    assert by_lane["etf_fund_events"]["requirement"] == "optional"
    assert by_lane["etf_fund_events"]["caveat_codes"] == ["etf_evidence_contract_not_available"]
    assert eod_client.calls == (("QQQ", 260),)
    assert profile_client.calls == ()
    assert filings_client.calls == ()
    assert fundamentals_client.calls == ()


@pytest.mark.parametrize(
    ("kind", "resolution_status", "source_reference", "email", "expected_caveat"),
    (
        (
            "operating_company_equity",
            "declared_only",
            "workspace_preparedeclared1",
            "prepare-declared@example.com",
            "instrument_kind_not_confirmed",
        ),
        (
            "unknown",
            "unresolved",
            "workspace_prepareunknown1",
            "prepare-unknown@example.com",
            "instrument_kind_unresolved",
        ),
    ),
)
def test_prepare_evidence_unconfirmed_identity_makes_no_source_calls(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    resolution_status: str,
    source_reference: str,
    email: str,
    expected_caveat: str,
) -> None:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email=email,
        source_reference=source_reference,
        deterministic_summary=_deterministic_summary_for_identity(
            resolved_instrument_kind=kind,
            resolution_status=resolution_status,
        ),
    )
    profile_client = _CountingEdgarProfileClient(raise_on_call=True)
    filings_client = _CountingEdgarRecentFilingsClient(raise_on_call=True)
    fundamentals_client = _CountingFmpFundamentalsClient(raise_on_call=True)
    eod_client = _CountingFmpEodClient(raise_on_call=True)
    monkeypatch.setattr(
        report_routes,
        "_resolve_edgar_report_evidence_generation_context",
        lambda: (
            EdgarCompanyProfileSourcePolicy(enabled=True),
            profile_client,
            EdgarRecentFilingsSourcePolicy(enabled=True),
            filings_client,
        ),
    )
    monkeypatch.setattr(
        report_routes,
        "_resolve_fmp_fundamentals_generation_context",
        lambda: (
            FmpFundamentalsSourcePolicy(enabled=True),
            fmp_fundamentals_execution_context_for_client(fundamentals_client),
        ),
    )
    monkeypatch.setattr(
        report_routes,
        "_resolve_fmp_eod_history_generation_context",
        lambda: (
            MarketContextPolicy(mode="live"),
            market_context_execution_context_for_client(eod_client),
        ),
    )

    response = client.post(f"/users/{user_id}/reports/{thread_id}/prepare-evidence")
    assert response.status_code == 200
    prepared = response.json()
    assert prepared["readiness"] == "not_ready"
    assert prepared["lanes"] == [
        {
            "lane_key": "instrument_identity",
            "requirement": "required",
            "availability": "not_available",
            "caveat_codes": [expected_caveat],
        }
    ]
    assert profile_client.calls == ()
    assert filings_client.calls == ()
    assert fundamentals_client.calls == ()
    assert eod_client.calls == ()


def test_prepare_evidence_missing_user_or_thread_returns_404(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(report_routes, "_resolve_fmp_eod_history_generation_context", lambda: (None, None))
    monkeypatch.setattr(report_routes, "_resolve_fmp_fundamentals_generation_context", lambda: (None, None))
    monkeypatch.setattr(
        report_routes,
        "_resolve_edgar_report_evidence_generation_context",
        lambda: (None, None, None, None),
    )
    response = client.post(f"/users/{uuid4()}/reports/{uuid4()}/prepare-evidence")
    assert response.status_code == 404
    assert response.json() == {"detail": "Saved review artifact not found"}


def test_generate_agent_team_report_route_wires_live_fmp_eod_history_context(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email="route-eod-history@example.com",
        source_reference="workspace_routeeod1",
    )
    policy = MarketContextPolicy(mode="live")
    context = MarketContextExecutionContext(policy=policy)
    monkeypatch.setattr(report_routes, "market_context_policy_from_environment", lambda: policy)
    monkeypatch.setattr(report_routes, "default_market_context_execution_context", lambda: context)

    captured: dict[str, object] = {}
    real_generate = agent_team_report_service.generate_agent_team_report_for_thread

    def _capture_generate(*args: object, **kwargs: object):
        captured.update(kwargs)
        return real_generate(*args, **kwargs)

    monkeypatch.setattr(agent_team_report_service, "generate_agent_team_report_for_thread", _capture_generate)

    response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")

    assert response.status_code == 201
    assert captured["fmp_eod_history_policy"] is policy
    assert captured["fmp_eod_history_context"] is context


def test_generate_agent_team_report_route_leaves_fmp_eod_history_unconfigured_when_mode_is_off(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email="route-eod-history-off@example.com",
        source_reference="workspace_routeeodoff1",
    )
    monkeypatch.setattr(report_routes, "market_context_policy_from_environment", lambda: MarketContextPolicy(mode="off"))

    def _unexpected_context() -> MarketContextExecutionContext:
        raise AssertionError("EOD context resolution must not run when the lane is disabled")

    monkeypatch.setattr(report_routes, "default_market_context_execution_context", _unexpected_context)

    captured: dict[str, object] = {}
    real_generate = agent_team_report_service.generate_agent_team_report_for_thread

    def _capture_generate(*args: object, **kwargs: object):
        captured.update(kwargs)
        return real_generate(*args, **kwargs)

    monkeypatch.setattr(agent_team_report_service, "generate_agent_team_report_for_thread", _capture_generate)

    response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")

    assert response.status_code == 201
    assert captured["fmp_eod_history_policy"] is None
    assert captured["fmp_eod_history_context"] is None


def test_generate_agent_team_report_route_freezes_live_fmp_fundamentals_snapshot(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email="route-fundamentals@example.com",
        source_reference="workspace_routefundamentals1",
    )
    fundamentals_client = _CountingFmpFundamentalsClient()
    settings = Settings(
        app_env="test",
        fmp_api_key="test-key-not-real",
        fmp_fundamentals_mode="live",
    )
    monkeypatch.setattr(report_routes, "get_settings", lambda: settings)
    monkeypatch.setattr(report_routes, "FmpFundamentalsHttpClient", lambda **_: fundamentals_client)
    monkeypatch.setattr(report_routes, "_resolve_fmp_eod_history_generation_context", lambda: (None, None))
    monkeypatch.setattr(
        report_routes,
        "_resolve_edgar_report_evidence_generation_context",
        lambda: (None, None, None, None),
    )

    response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")

    assert response.status_code == 201
    saved = response.json()
    fundamentals = saved["public_evidence"]["public_fundamentals_snapshot"]
    assert fundamentals["availability"] == "available"
    assert fundamentals["source_key"] == "fmp_reported_statement_facts"
    assert fundamentals_client.calls == ("income", "balance", "cash_flow")


@pytest.mark.parametrize(
    ("mode", "api_key", "app_env"),
    (
        ("off", "test-key-not-real", "test"),
        ("", "test-key-not-real", "test"),
        ("live", "", "test"),
        ("live", "test-key-not-real", "production"),
    ),
)
def test_fmp_fundamentals_route_resolution_fails_closed_before_client_construction(
    mode: str,
    api_key: str,
    app_env: str,
) -> None:
    construction_calls = 0

    def _unexpected_factory(**_: object) -> _CountingFmpFundamentalsClient:
        nonlocal construction_calls
        construction_calls += 1
        return _CountingFmpFundamentalsClient()

    policy, context = report_routes._resolve_fmp_fundamentals_generation_context(
        settings=Settings(
            app_env=app_env,
            fmp_api_key=api_key,
            fmp_fundamentals_mode=mode,
        ),
        client_factory=_unexpected_factory,
    )

    assert policy is None
    assert context is None
    assert construction_calls == 0


def test_fmp_fundamentals_route_resolution_fails_closed_on_client_construction_error() -> None:
    def _failing_factory(**_: object) -> _CountingFmpFundamentalsClient:
        raise RuntimeError("synthetic construction failure")

    policy, context = report_routes._resolve_fmp_fundamentals_generation_context(
        settings=Settings(
            app_env="test",
            fmp_api_key="test-key-not-real",
            fmp_fundamentals_mode="live",
        ),
        client_factory=_failing_factory,
    )

    assert policy is None
    assert context is None


def test_generate_agent_team_report_route_threads_backend_p36_live_lane_flags(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_ready_saved_agent_report_thread(
        client,
        db_session,
        email="route-p36-lanes@example.com",
        source_reference="workspace_routep36lanes1",
    )
    provider = _RouteFakeLiveProvider()
    monkeypatch.setattr(agent_team_report_service, "resolve_backend_agent_team_report_generation_mode", lambda: "tool_mediated")
    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_agent_team_report_provider_resolution",
        lambda: LLMProviderResolution(
            provider=provider,
            status="ok",
            provider_name="mock",
            model=provider.model,
        ),
    )
    monkeypatch.setattr(agent_team_report_service, "resolve_p36_live_lane_flags", lambda: (True, True, True))
    monkeypatch.setattr(report_routes, "_resolve_fmp_eod_history_generation_context", lambda: (None, None))

    captured: dict[str, object] = {}
    real_generate = agent_team_report_service.generate_agent_team_report_for_thread

    def _capture_generate(*args: object, **kwargs: object):
        captured.update(kwargs)
        return real_generate(*args, **kwargs)

    monkeypatch.setattr(agent_team_report_service, "generate_agent_team_report_for_thread", _capture_generate)

    response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")

    assert response.status_code == 201
    assert captured["p36_risk_live_enabled"] is True
    assert captured["p36_public_live_enabled"] is True
    assert captured["p36_pm_live_enabled"] is True


def test_generate_agent_team_report_route_wires_and_freezes_both_edgar_report_lanes(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email="route-edgar-lanes@example.com",
        source_reference="workspace_routeedgarlanes1",
    )
    profile_client = _CountingEdgarProfileClient()
    filings_client = _CountingEdgarRecentFilingsClient()
    monkeypatch.setattr(
        report_routes,
        "_resolve_edgar_report_evidence_generation_context",
        lambda: (
            EdgarCompanyProfileSourcePolicy(enabled=True),
            profile_client,
            EdgarRecentFilingsSourcePolicy(enabled=True),
            filings_client,
        ),
    )
    monkeypatch.setattr(report_routes, "_resolve_fmp_eod_history_generation_context", lambda: (None, None))

    saved_thread = db_session.get(ReportThread, UUID(thread_id))
    assert saved_thread is not None
    assert isinstance(saved_thread.saved_artifact_json, dict)
    deterministic_baseline = deepcopy(saved_thread.saved_artifact_json["deterministic_summary"])
    response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")

    assert response.status_code == 201
    generated = response.json()
    assert profile_client.calls == ("fetch_company_tickers", "fetch_submissions:CIK 0000123456")
    assert filings_client.calls == ("fetch_company_tickers", "fetch_submissions:CIK 0000123456")
    assert generated["deterministic_summary"] == deterministic_baseline
    profile = generated["public_evidence"]["public_company_profile"]
    filings = generated["public_evidence"]["public_events_calendar"]
    assert profile["availability"] == "available"
    assert filings["availability"] == "available"
    assert {fact["fact_key"] for fact in profile["facts"]}.isdisjoint({"sector", "industry", "subindustry", "peer_group"})
    public_rendered = repr(generated["public_evidence"]).lower()
    for forbidden in ("/archives/", "data.sec.gov", "raw_payload", "account_id", "provider_account_id"):
        assert forbidden not in public_rendered

    listed = client.get(f"/users/{user_id}/reports").json()
    detail = client.get(f"/users/{user_id}/reports/{thread_id}").json()
    assert listed[0]["agent_summary"] == generated["agent_summary"]
    assert detail["agent_summary"] == generated["agent_summary"]

    regenerated = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")
    assert regenerated.status_code == 201
    assert profile_client.calls == ("fetch_company_tickers", "fetch_submissions:CIK 0000123456")
    assert filings_client.calls == ("fetch_company_tickers", "fetch_submissions:CIK 0000123456")


def test_generate_agent_team_report_route_tool_mediated_mock_opt_in_persists_frozen_artifact(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_ready_saved_agent_report_thread(
        client,
        db_session,
        email="tool-mediated-mock@example.com",
        source_reference="workspace_toolmock1",
    )
    provider = _RouteFakeLiveProvider()
    monkeypatch.setattr(agent_team_report_service, "_now_utc", lambda: datetime(2026, 7, 2, 14, 0, tzinfo=UTC))
    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_backend_agent_team_report_generation_mode",
        lambda: "tool_mediated",
    )
    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_agent_team_report_provider_resolution",
        lambda: LLMProviderResolution(
            provider=provider,
            status="ok",
            provider_name="mock",
            model=provider.model,
        ),
    )
    _install_unexpected_generation_source_resolvers(monkeypatch)

    response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")

    assert response.status_code == 201
    saved = response.json()
    summary = saved["agent_summary"]
    assert provider.calls == []
    assert summary["provider_mode"] == "tool_mediated_mock"
    assert "tool_run_artifact" not in summary
    assert "evslot_" not in repr(saved)
    assert "evcar_" not in repr(saved)
    frozen_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(thread_id))
    frozen_artifact = report_service.saved_review_artifact_for_thread(frozen_thread)
    assert frozen_artifact is not None and frozen_artifact.agent_summary is not None
    assert frozen_artifact.agent_summary.tool_run_artifact is not None
    assert frozen_artifact.agent_summary.tool_run_artifact.artifact_schema_version == "p36_tool_run_freeze_v1"
    rendered = repr(saved).lower()
    for forbidden in (
        "raw_payload",
        "source_url",
        "https://",
        "prompt:",
        "api_key",
        "access_token",
        "buying_power",
        "safe to trade",
        "ready to trade",
        "i recommend",
        "place order",
        "execute trade",
    ):
        assert forbidden not in rendered

    def _unexpected_tool_execution(*args: object, **kwargs: object) -> object:
        raise AssertionError("Saved report readback should not rerun tool execution")

    def _unexpected_provider_completion(*args: object, **kwargs: object) -> object:
        raise AssertionError("Saved report readback should not rerun a provider")

    monkeypatch.setattr(tool_mediated_report, "execute_tool_request", _unexpected_tool_execution)
    monkeypatch.setattr(provider, "complete", _unexpected_provider_completion)
    detail_response = client.get(f"/users/{user_id}/reports/{thread_id}")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["agent_summary"] == summary
    assert "tool_run_artifact" not in detail["agent_summary"]
    assert "evslot_" not in repr(detail)
    assert "evcar_" not in repr(detail)
    assert detail["agent_team_report"] is not None
    assert detail["agent_team_report"]["role_sections"]
    assert "tool_run_artifact" not in detail["agent_team_report"]


def test_generate_agent_team_report_route_tool_mediated_live_opt_in_freezes_provider_runs(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_ready_saved_agent_report_thread(
        client,
        db_session,
        email="tool-mediated-live@example.com",
        source_reference="workspace_toollive1",
    )
    provider = _RouteP36FakeProvider()
    generation_calls = 0
    original_generate = agent_team_report_service.generate_agent_team_report_for_thread

    def _count_generation_attempt(*args: object, **kwargs: object) -> object:
        nonlocal generation_calls
        generation_calls += 1
        return original_generate(*args, **kwargs)

    monkeypatch.setattr(agent_team_report_service, "_now_utc", lambda: datetime(2026, 7, 2, 15, 0, tzinfo=UTC))
    monkeypatch.setattr(agent_team_report_service, "generate_agent_team_report_for_thread", _count_generation_attempt)
    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_backend_agent_team_report_generation_mode",
        lambda: "tool_mediated",
    )
    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_agent_team_report_provider_resolution",
        lambda: LLMProviderResolution(
            provider=provider,
            status="ok",
            provider_name=provider.provider_name,
            model=provider.model,
        ),
    )
    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_p36_live_lane_flags",
        lambda: (True, True, False),
    )
    _install_unexpected_generation_source_resolvers(monkeypatch)

    response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")

    assert response.status_code == 201
    assert generation_calls == 1
    saved = response.json()
    summary = saved["agent_summary"]
    assert summary["provider_mode"] == "tool_mediated_live"
    assert summary["report_status"] == "full_agent_report"
    assert provider.calls
    assert "tool_run_artifact" not in summary
    assert "evslot_" not in repr(saved)
    assert "evcar_" not in repr(saved)

    frozen_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(thread_id))
    assert frozen_thread is not None
    frozen_artifact = report_service.saved_review_artifact_for_thread(frozen_thread)
    assert frozen_artifact is not None and frozen_artifact.agent_summary is not None
    frozen_summary = frozen_artifact.agent_summary
    frozen_figures = frozen_summary.deterministic_figures
    assert frozen_figures is not None
    assert frozen_figures.figure_row_count > 0, "synthetic route must freeze calculated figure rows"
    assert frozen_figures.contributing_tool_result_count > 0
    assert frozen_summary.tool_run_artifact is not None
    assert frozen_summary.tool_run_artifact.artifact_schema_version == "p36_tool_run_freeze_v1"
    calculation_results = tuple(
        result
        for result in frozen_summary.tool_run_artifact.tool_results
        if result.tool_name.startswith("calc_")
    )
    assert calculation_results
    assert any(result.contract_version == "p36_calc_envelope_v2" for result in calculation_results)
    assert tuple(role.role_name for role in frozen_summary.role_summaries) == AGENT_TEAM_ROLES
    assert all(role.role_status in {"completed", "skipped"} for role in frozen_summary.role_summaries)

    provider.calls.clear()

    def _unexpected_readback_work(*args: object, **kwargs: object) -> object:
        raise AssertionError("Frozen report readback must not rerun calculations, providers, evidence, or sources")

    monkeypatch.setattr(tool_mediated_report, "execute_tool_request", _unexpected_readback_work)
    monkeypatch.setattr(tool_mediated_runner, "execute_tool_request", _unexpected_readback_work)
    monkeypatch.setattr(agent_team_report_service, "resolve_agent_team_report_provider_resolution", _unexpected_readback_work)
    monkeypatch.setattr(agent_team_report_service, "generate_agent_team_report_for_thread", _unexpected_readback_work)
    monkeypatch.setattr(agent_team_report_service, "prepare_public_evidence_for_thread", _unexpected_readback_work)
    monkeypatch.setattr(agent_team_report_service, "build_public_evidence_projection", _unexpected_readback_work)
    _install_unexpected_generation_source_resolvers(monkeypatch)
    monkeypatch.setattr(provider, "complete", _unexpected_readback_work)

    detail_response = client.get(f"/users/{user_id}/reports/{thread_id}")
    list_response = client.get(f"/users/{user_id}/reports")
    assert detail_response.status_code == 200
    assert list_response.status_code == 200
    assert provider.calls == []
    assert detail_response.json()["agent_summary"] == summary
    assert list_response.json()[0]["agent_summary"] == summary
    assert "tool_run_artifact" not in detail_response.json()["agent_summary"]
    detail = detail_response.json()
    projected_figures = detail["agent_team_report"]["calculated_figures"]
    assert projected_figures["section_markdown"] == frozen_figures.section_markdown
    assert projected_figures["figure_row_count"] == frozen_figures.figure_row_count
    assert sum(
        line.startswith("| ") and not line.startswith(("| Calculation |", "| --- |"))
        for line in projected_figures["section_markdown"].splitlines()
    ) == projected_figures["figure_row_count"]
    assert detail["agent_team_report"]["report_status"] == summary["report_status"]

    reader_payload = repr({"detail": detail, "list": list_response.json()}).lower()
    for forbidden in (
        "tool_run_artifact",
        "evslot_",
        "evcar_",
        "slot_id",
        "invocation_args",
        "calculation_slot_ref",
        "carrier_ref",
        "fact_key",
        "fact_references",
        "prompt_version",
        "provider_runs",
        "request_id",
        "raw_payload",
        "provider_account_id",
        "api_key",
        "access_token",
        "prompt",
        "trace",
        "you should",
        "safe to trade",
        "ready to trade",
        "i recommend",
        "place order",
        "execute trade",
    ):
        assert forbidden not in reader_payload


def test_generate_agent_team_report_route_unsafe_live_provider_output_fails_closed(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_ready_saved_agent_report_thread(
        client,
        db_session,
        email="tool-mediated-unsafe@example.com",
        source_reference="workspace_toolunsafe1",
    )
    provider = _RouteFakeLiveProvider(
        content_by_role={"risk_management_agent": "You should submit order at $123."}
    )
    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_backend_agent_team_report_generation_mode",
        lambda: "tool_mediated",
    )
    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_agent_team_report_provider_resolution",
        lambda: LLMProviderResolution(
            provider=provider,
            status="ok",
            provider_name=provider.provider_name,
            model=provider.model,
        ),
    )
    _install_unexpected_generation_source_resolvers(monkeypatch)

    response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")

    assert response.status_code == 201
    saved = response.json()
    rendered = repr(saved["agent_summary"]).lower()
    assert saved["agent_summary"]["provider_mode"] == "tool_mediated_live"
    assert "tool_run_artifact" not in saved["agent_summary"]
    assert "evslot_" not in repr(saved)
    assert "evcar_" not in repr(saved)
    assert "live_provider_safety_fallback" in rendered
    assert "you should" not in rendered
    assert "submit order" not in rendered
    assert "$123" not in rendered


@pytest.mark.parametrize(
    (
        "case_name",
        "resolved_instrument_kind",
        "resolution_status",
        "preparation_mode",
        "expected_readiness",
        "expected_reason",
    ),
    (
        (
            "not_prepared",
            "operating_company_equity",
            "confirmed",
            "skip",
            "not_ready",
            "public_evidence_not_prepared",
        ),
        (
            "declared_only",
            "operating_company_equity",
            "declared_only",
            "empty",
            "not_ready",
            "instrument_kind_not_confirmed",
        ),
        (
            "unresolved",
            "unknown",
            "unresolved",
            "empty",
            "not_ready",
            "instrument_kind_unresolved",
        ),
        (
            "partial",
            "operating_company_equity",
            "mismatch_reconciled",
            "profile_only",
            "partial",
            "required_evidence_unavailable",
        ),
        (
            "no_required_lanes",
            "operating_company_equity",
            "confirmed",
            "empty",
            "not_ready",
            "required_evidence_unavailable",
        ),
        (
            "etf_contract_missing",
            "etf_or_fund",
            "confirmed",
            "empty",
            "not_ready",
            "etf_evidence_contract_not_available",
        ),
        (
            "privacy_failure",
            "operating_company_equity",
            "confirmed",
            "poisoned",
            "not_ready",
            "evidence_privacy_validation_failed",
        ),
    ),
)
def test_tool_mediated_route_refuses_every_frozen_readiness_stop_before_provider_or_sources(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    case_name: str,
    resolved_instrument_kind: str,
    resolution_status: str,
    preparation_mode: str,
    expected_readiness: str,
    expected_reason: str,
) -> None:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email=f"generation-gate-{case_name}@example.com",
        source_reference=f"workspace_generationgate{case_name.replace('_', '')}1",
        deterministic_summary=_deterministic_summary_for_identity(
            resolved_instrument_kind=resolved_instrument_kind,
            resolution_status=resolution_status,
            symbol="QQQ" if resolved_instrument_kind == "etf_or_fund" else "HOOD",
        ),
    )
    if preparation_mode != "skip":
        profile_client = _CountingEdgarProfileClient()
        readiness = agent_team_report_service.prepare_public_evidence_for_thread(
            db_session,
            UUID(user_id),
            UUID(thread_id),
            edgar_policy=(
                EdgarCompanyProfileSourcePolicy(enabled=True)
                if preparation_mode == "profile_only"
                else None
            ),
            edgar_client=profile_client if preparation_mode == "profile_only" else None,
        )
        assert readiness is not None
        if preparation_mode == "profile_only":
            assert profile_client.calls == (
                "fetch_company_tickers",
                "fetch_submissions:CIK 0000123456",
            )
        if preparation_mode == "poisoned":
            report_thread = db_session.get(ReportThread, UUID(thread_id))
            assert report_thread is not None
            poisoned = deepcopy(report_thread.saved_artifact_json)
            poisoned["public_evidence"]["public_company_profile"]["raw_payload"] = "synthetic-private-value"
            report_thread.saved_artifact_json = poisoned
            db_session.add(report_thread)
            db_session.commit()

    report_thread = db_session.get(ReportThread, UUID(thread_id))
    assert report_thread is not None
    frozen_before = json.dumps(
        report_thread.saved_artifact_json,
        sort_keys=True,
        separators=(",", ":"),
    )

    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_backend_agent_team_report_generation_mode",
        lambda: "tool_mediated",
    )

    def _unexpected_provider_resolution(*_: object, **__: object) -> LLMProviderResolution:
        raise AssertionError("readiness refusal must happen before provider resolution")

    def _unexpected_lane_flags(*_: object, **__: object) -> tuple[bool, bool, bool]:
        raise AssertionError("readiness refusal must happen before live-lane resolution")

    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_agent_team_report_provider_resolution",
        _unexpected_provider_resolution,
    )
    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_p36_live_lane_flags",
        _unexpected_lane_flags,
    )
    _install_unexpected_generation_source_resolvers(monkeypatch)

    response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")

    assert response.status_code == 409
    assert response.json() == {
        "detail": {
            "code": "agent_team_generation_not_ready",
            "readiness": expected_readiness,
            "reason_codes": [expected_reason],
        }
    }
    assert set(response.json()["detail"]) == {"code", "readiness", "reason_codes"}
    db_session.expire_all()
    unchanged = db_session.get(ReportThread, UUID(thread_id))
    assert unchanged is not None
    assert json.dumps(
        unchanged.saved_artifact_json,
        sort_keys=True,
        separators=(",", ":"),
    ) == frozen_before
    assert unchanged.saved_artifact_json.get("agent_summary") is None


@pytest.mark.parametrize(
    ("provider_name", "source_reference"),
    (("mock", "workspace_servicegatemock1"), ("fake_live_provider", "workspace_servicegatelive1")),
)
def test_tool_mediated_service_gate_cannot_be_bypassed_by_mock_or_live_style_provider(
    client: TestClient,
    db_session: Session,
    provider_name: str,
    source_reference: str,
) -> None:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email=f"service-generation-gate-{provider_name}@example.com",
        source_reference=source_reference,
        deterministic_summary=_deterministic_summary_for_identity(
            resolved_instrument_kind="operating_company_equity",
            resolution_status="confirmed",
        ),
    )
    provider = _RouteFakeLiveProvider()

    with pytest.raises(agent_team_report_service.AgentTeamGenerationNotReadyError) as exc_info:
        agent_team_report_service.generate_agent_team_report_for_thread(
            db_session,
            UUID(user_id),
            UUID(thread_id),
            mode="tool_mediated",
            provider_resolution=LLMProviderResolution(
                provider=provider,
                status="ok",
                provider_name=provider_name,
                model=provider.model,
            ),
        )

    assert exc_info.value.detail.model_dump(mode="json") == {
        "code": "agent_team_generation_not_ready",
        "readiness": "not_ready",
        "reason_codes": ["public_evidence_not_prepared"],
    }
    assert provider.calls == []


def test_tool_mediated_service_rejects_source_arguments_without_replacing_frozen_evidence(
    client: TestClient,
    db_session: Session,
) -> None:
    user_id, thread_id = _create_ready_saved_agent_report_thread(
        client,
        db_session,
        email="service-generation-replacement@example.com",
        source_reference="workspace_servicereplacement1",
    )
    provider = _RouteFakeLiveProvider()
    edgar_client = _CountingEdgarProfileClient(raise_on_call=True)
    report_thread = db_session.get(ReportThread, UUID(thread_id))
    assert report_thread is not None
    frozen_before = deepcopy(report_thread.saved_artifact_json)

    with pytest.raises(agent_team_report_service.AgentTeamGenerationNotReadyError) as exc_info:
        agent_team_report_service.generate_agent_team_report_for_thread(
            db_session,
            UUID(user_id),
            UUID(thread_id),
            mode="tool_mediated",
            provider_resolution=LLMProviderResolution(
                provider=provider,
                status="ok",
                provider_name=provider.provider_name,
                model=provider.model,
            ),
            edgar_policy=EdgarCompanyProfileSourcePolicy(enabled=True),
            edgar_client=edgar_client,
        )

    assert exc_info.value.detail.model_dump(mode="json") == {
        "code": "agent_team_generation_not_ready",
        "readiness": "not_ready",
        "reason_codes": ["frozen_evidence_replacement_forbidden"],
    }
    assert provider.calls == []
    assert edgar_client.calls == ()
    db_session.expire_all()
    unchanged = db_session.get(ReportThread, UUID(thread_id))
    assert unchanged is not None
    assert unchanged.saved_artifact_json == frozen_before


def test_tool_mediated_route_translates_service_replacement_refusal_to_exact_409(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id, thread_id = _create_ready_saved_agent_report_thread(
        client,
        db_session,
        email="route-generation-replacement@example.com",
        source_reference="workspace_routereplacement1",
    )
    provider = _RouteFakeLiveProvider()
    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_backend_agent_team_report_generation_mode",
        lambda: "tool_mediated",
    )
    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_agent_team_report_provider_resolution",
        lambda: LLMProviderResolution(
            provider=provider,
            status="ok",
            provider_name=provider.provider_name,
            model=provider.model,
        ),
    )
    monkeypatch.setattr(agent_team_report_service, "resolve_p36_live_lane_flags", lambda: (False, False, False))
    _install_unexpected_generation_source_resolvers(monkeypatch)

    def _replacement_refusal(*_: object, **__: object) -> object:
        raise agent_team_report_service.AgentTeamGenerationNotReadyError(
            AgentTeamGenerationNotReadyDetailRead(
                readiness="not_ready",
                reason_codes=("frozen_evidence_replacement_forbidden",),
            )
        )

    monkeypatch.setattr(
        agent_team_report_service,
        "generate_agent_team_report_for_thread",
        _replacement_refusal,
    )

    response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")

    assert response.status_code == 409
    assert response.json() == {
        "detail": {
            "code": "agent_team_generation_not_ready",
            "readiness": "not_ready",
            "reason_codes": ["frozen_evidence_replacement_forbidden"],
        }
    }
    assert provider.calls == []


def test_tool_mediated_generation_missing_thread_preserves_existing_404_before_provider_or_sources(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        agent_team_report_service,
        "resolve_backend_agent_team_report_generation_mode",
        lambda: "tool_mediated",
    )

    def _unexpected(*_: object, **__: object) -> object:
        raise AssertionError("missing-thread refusal must not resolve providers or source contexts")

    monkeypatch.setattr(agent_team_report_service, "resolve_agent_team_report_provider_resolution", _unexpected)
    monkeypatch.setattr(agent_team_report_service, "resolve_p36_live_lane_flags", _unexpected)
    _install_unexpected_generation_source_resolvers(monkeypatch)

    response = client.post(f"/users/{uuid4()}/reports/{uuid4()}/agent-team-report")

    assert response.status_code == 404
    assert response.json() == {"detail": "Saved review artifact not found"}


@pytest.mark.parametrize(
    ("preview_payload", "expected_flow", "expected_symbol", "expected_preview_caveat"),
    (
        (
            {
                "supported_flow": "stock_buy",
                "symbol": "XYZ",
                "quantity": "3",
                "price_assumption": "50",
            },
            "stock_buy",
            "XYZ",
            None,
        ),
        (
            {
                "supported_flow": "cash_secured_put",
                "option_leg": {
                    "underlying_symbol": "XYZ",
                    "option_type": "put",
                    "leg_action": "sell_to_open",
                    "expiration_date": "2026-06-19",
                    "strike": "50",
                    "quantity": "1",
                    "premium": "2",
                },
            },
            "cash_secured_put",
            "XYZ",
            "cash_secured_put_collateral_generic",
        ),
    ),
    ids=("stock-buy", "cash-secured-put"),
)
def test_db_backed_golden_path_preview_save_generate_readback_and_regenerate(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    preview_payload: dict,
    expected_flow: str,
    expected_symbol: str,
    expected_preview_caveat: str,
) -> None:
    user_id, account_reference = _create_connected_broker_account_reference(client, db_session)
    preview_response = client.post(
        "/trade-reviews/portfolio-preview",
        headers={"X-User-Id": user_id},
        json={
            **preview_payload,
            "portfolio_context_selection": {"mode": "latest_available"},
            "review_account_selection": {
                "mode": "selected_account",
                "account_reference": account_reference,
            },
        },
    )

    assert preview_response.status_code == 200
    preview = preview_response.json()
    assert preview["supported_flow"] == expected_flow
    intent_symbol = preview["trade_intent_summary"].get("symbol") or preview["trade_intent_summary"].get(
        "underlying_symbol"
    )
    assert intent_symbol == expected_symbol
    assert "account_level_feasibility_not_evaluated" in preview["scope_metadata"]["scope_caveat_codes"]
    if expected_preview_caveat is not None:
        assert expected_preview_caveat in {caveat["code"] for caveat in preview["caveats"]}
    source_reference = preview["saved_review_source_reference"]
    assert source_reference is not None
    assert validate_trade_review_saved_source_reference(source_reference) == source_reference
    saved_source = db_session.scalar(
        select(SavedReviewSource).where(
            SavedReviewSource.user_id == UUID(user_id),
            SavedReviewSource.source_reference == source_reference,
            SavedReviewSource.deleted_at.is_(None),
        )
    )
    assert saved_source is not None
    assert saved_source.scope_metadata_json["scope_summary_label"] == preview["scope_metadata"]["scope_summary_label"]
    assert saved_source.deterministic_summary_json["supported_flow"] == expected_flow
    assert saved_source.deterministic_summary_json["symbol_or_underlying"] == expected_symbol
    derived_sections = saved_source.deterministic_summary_json.get("derived_exposure_sections") or []
    assert [section["section_key"] for section in derived_sections] == [
        "before_after_portfolio_impact",
        "concentration_risk_drift",
    ]

    save_response = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": source_reference,
            "title": f"Saved {expected_flow} golden-path review",
            "report_type": "trade_review",
            "scope_metadata": _scope_metadata_payload("Client supplied scope must be ignored"),
            "deterministic_summary": {
                **_deterministic_summary_payload(),
                "supported_flow": "covered_call",
                "symbol_or_underlying": "MSFT",
            },
        },
    )

    assert save_response.status_code == 201
    saved = save_response.json()
    assert saved["source_reference"] == source_reference
    _assert_saved_scope_preserves_review_selection_with_safe_caveats(
        saved["scope_metadata"],
        preview["scope_metadata"],
    )
    assert saved["deterministic_summary"]["supported_flow"] == expected_flow
    assert saved["deterministic_summary"]["symbol_or_underlying"] == expected_symbol
    assert saved["public_evidence"] is None
    evidence = SavedEvidencePackageRead.from_saved_review_artifact(SavedReviewArtifactRead.model_validate(saved))
    assert evidence.source_snapshot.source_reference == source_reference
    assert evidence.trade_intent_summary.supported_flow == expected_flow
    assert evidence.trade_intent_summary.symbol_or_underlying == expected_symbol
    assert evidence.scope_state.account_level_feasibility_evaluated is False
    assert evidence.before_after_portfolio_impact.availability == "not_available"
    assert evidence.concentration_risk_drift.availability == "not_available"
    assert "account_snapshot_unavailable" in evidence.before_after_portfolio_impact.caveat_codes
    assert "account_snapshot_unavailable" in evidence.concentration_risk_drift.caveat_codes
    monkeypatch.setattr(
        exposure_adapter_service,
        "build_trade_exposure_impact",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("readback must not recompute exposure impact")),
    )
    reread_evidence = SavedEvidencePackageRead.from_saved_review_artifact(SavedReviewArtifactRead.model_validate(saved))
    assert reread_evidence.before_after_portfolio_impact == evidence.before_after_portfolio_impact
    assert reread_evidence.concentration_risk_drift == evidence.concentration_risk_drift
    assert saved["scope_metadata"]["review_account"]["display_label"] == "Swing account"
    assert evidence.scope_state.review_account_display_label == "Swing account"
    assert repr(saved["scope_metadata"]).lower().count("swing account") == 1
    assert repr(evidence.model_dump(mode="python")).lower().count("swing account") == 1

    saved_scope_without_nickname = deepcopy(saved["scope_metadata"])
    saved_scope_without_nickname["review_account"].pop("display_label")
    assert "swing account" not in repr(saved_scope_without_nickname).lower()

    evidence_without_nickname = evidence.model_dump(mode="python")
    evidence_without_nickname["scope_state"].pop("review_account_display_label")
    evidence_rendered = repr(evidence_without_nickname).lower()
    for forbidden in (
        account_reference.lower(),
        "provider_account_id_secret",
        "provider_connection_id_secret",
        "taxable account ending",
        "buying_power",
    ):
        assert forbidden not in evidence_rendered

    listed = client.get(f"/users/{user_id}/reports").json()
    assert len(listed) == 1
    thread_id = listed[0]["id"]
    assert listed[0]["scope_metadata"] == saved["scope_metadata"]

    first_generated_at = datetime(2026, 6, 22, 14, 0, tzinfo=UTC)
    monkeypatch.setattr(agent_team_report_service, "_now_utc", lambda: first_generated_at)
    generated_response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")
    assert generated_response.status_code == 201
    generated = generated_response.json()
    assert generated["agent_summary"]["report_generated_at"] == first_generated_at.isoformat().replace("+00:00", "Z")
    assert generated["agent_summary"]["provider_mode"] == "deterministic_template"
    assert "tool_run_artifact" not in generated["agent_summary"]
    assert generated["source_reference"] == saved["source_reference"]
    assert generated["scope_metadata"] == saved["scope_metadata"]
    assert repr(generated["scope_metadata"]).lower().count("swing account") == 1
    assert generated["deterministic_summary"] == saved["deterministic_summary"]
    assert generated["generated_at"] == saved["generated_at"]
    assert generated["public_evidence"]["public_evidence_mode"] == "not_reviewed"
    generated_summary_rendered = repr(generated["agent_summary"]).lower()
    for forbidden in (
        account_reference.lower(),
        "provider_account_id_secret",
        "provider_connection_id_secret",
        "taxable account ending",
        "buying_power",
    ):
        assert forbidden not in generated_summary_rendered
    assert "tool_run_artifact" not in generated["agent_summary"]
    assert "swing account" not in repr(generated["agent_summary"]).lower()
    assert "swing account" not in repr(generated["public_evidence"]).lower()

    # Later mutable account state must not reinterpret the saved report scope or source snapshot.
    later_account_response = client.post(
        f"/users/{user_id}/accounts",
        json={
            "broker_name": "Later Broker",
            "account_type": "taxable_individual",
            "display_name": "Later Mutable Account",
            "base_currency": "USD",
        },
    )
    assert later_account_response.status_code == 201
    detail_after_mutation = client.get(f"/users/{user_id}/reports/{thread_id}").json()
    assert detail_after_mutation["scope_metadata"] == saved["scope_metadata"]
    assert detail_after_mutation["agent_summary"] == generated["agent_summary"]

    immutable_saved_source = {
        "source_reference": generated["source_reference"],
        "scope_metadata": generated["scope_metadata"],
        "deterministic_summary": generated["deterministic_summary"],
        "generated_at": generated["generated_at"],
        "public_evidence": generated["public_evidence"],
    }
    second_generated_at = datetime(2026, 6, 22, 14, 5, tzinfo=UTC)
    monkeypatch.setattr(agent_team_report_service, "_now_utc", lambda: second_generated_at)
    regenerated_response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")
    assert regenerated_response.status_code == 201
    regenerated = regenerated_response.json()
    assert regenerated["agent_summary"]["report_generated_at"] == second_generated_at.isoformat().replace("+00:00", "Z")
    assert {
        "source_reference": regenerated["source_reference"],
        "scope_metadata": regenerated["scope_metadata"],
        "deterministic_summary": regenerated["deterministic_summary"],
        "generated_at": regenerated["generated_at"],
        "public_evidence": regenerated["public_evidence"],
    } == immutable_saved_source
    assert repr(regenerated["scope_metadata"]).lower().count("swing account") == 1
    regenerated_summary_rendered = repr(regenerated["agent_summary"]).lower()
    for forbidden in (
        account_reference.lower(),
        "provider_account_id_secret",
        "provider_connection_id_secret",
        "taxable account ending",
        "buying_power",
    ):
        assert forbidden not in regenerated_summary_rendered
    assert "tool_run_artifact" not in regenerated["agent_summary"]
    assert "swing account" not in repr(regenerated["agent_summary"]).lower()
    assert "swing account" not in repr(regenerated["public_evidence"]).lower()

    saved_rendered = repr(
        {
            "saved": saved,
            "generated": generated,
            "regenerated": regenerated,
            "detail": detail_after_mutation,
        }
    ).lower()
    assert generated["scope_metadata"]["review_account"]["account_reference"] == account_reference
    assert regenerated["scope_metadata"]["review_account"]["account_reference"] == account_reference
    for forbidden in (
        "provider_account_id_secret",
        "provider_connection_id_secret",
        "taxable account ending",
        "raw_payload",
        "buying_power",
        "safe to trade",
        "ready to trade",
        "guaranteed return",
        "place order",
        "submit order",
        "execute trade",
        "i recommend",
    ):
        assert forbidden not in saved_rendered
    assert not find_forbidden_keys(saved, forbidden_keys=FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS)
    assert not find_forbidden_keys(generated, forbidden_keys=FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS)
    assert not find_forbidden_keys(regenerated, forbidden_keys=FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS)


def test_generate_agent_team_report_with_injected_edgar_profile_persists_and_reuses_saved_public_evidence(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_response = client.post(
        "/users", json={"display_name": "EDGAR Report User", "email": "edgar-report@example.com"}
    )
    user_id = user_response.json()["id"]
    source_payload = SavedReviewArtifactCreateRequest(
        source_kind="trade_review_workspace",
        source_reference="workspace_edgarprofile1",
        title="Saved EDGAR-backed review",
        report_type="trade_review",
        scope_metadata=_scope_metadata_payload("Primary reviewed account"),
        deterministic_summary=_deterministic_summary_payload(),
        limitations=("Generated from reviewed data available at the time.",),
        caveat_codes=("selected_context_scope",),
    )
    assert report_service.record_saved_review_source(db_session, UUID(user_id), source_payload) is not None
    save_response = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": "workspace_edgarprofile1",
            "title": "Saved EDGAR-backed review",
            "report_type": "trade_review",
        },
    )
    assert save_response.status_code == 201
    thread_id = client.get(f"/users/{user_id}/reports").json()[0]["id"]
    edgar_client = _CountingEdgarProfileClient()

    report_generated_at = datetime(2026, 6, 16, 14, 0, tzinfo=UTC)
    monkeypatch.setattr(agent_team_report_service, "_now_utc", lambda: report_generated_at)
    summary = agent_team_report_service.generate_agent_team_report_for_thread(
        db_session,
        UUID(user_id),
        UUID(thread_id),
        edgar_policy=EdgarCompanyProfileSourcePolicy(enabled=True),
        edgar_client=edgar_client,
    )

    assert summary is not None
    assert edgar_client.calls == ("fetch_company_tickers", "fetch_submissions:CIK 0000123456")
    report_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(thread_id))
    assert report_thread is not None
    artifact = report_service.saved_review_artifact_for_thread(report_thread)
    public_evidence = artifact.public_evidence
    assert public_evidence is not None
    profile = public_evidence.public_company_profile
    facts = {fact.fact_key: fact.value_label for fact in profile.facts}
    assert public_evidence.public_evidence_mode == "provider_reference"
    assert profile.availability == "available"
    assert facts == {
        "company_name": "Hood Example Markets, Inc.",
        "ticker": "HOOD",
        "exchange": "Nasdaq",
        "cik_reference": "CIK 0000123456",
        "sic_label": "Security Brokers, Dealers & Flotation Companies",
        "fiscal_year_end": "12/31",
    }
    assert "sector" not in facts
    assert "industry" not in facts
    assert "subindustry" not in facts
    assert "peer_group" not in facts
    assert artifact.agent_summary is not None
    fundamentals = next(
        role for role in artifact.agent_summary.role_summaries if role.role_name == "fundamentals_analyst"
    )
    assert fundamentals.role_status == "completed"
    assert fundamentals.evidence_references == ("trade_intent_summary", "public_company_profile")
    assert "SEC EDGAR metadata - company profile only" in (fundamentals.summary_markdown or "")
    assert "0000123456" not in (fundamentals.summary_markdown or "")
    assert "12/31" not in (fundamentals.summary_markdown or "")

    detail_response = client.get(f"/users/{user_id}/reports/{thread_id}")
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert "public_evidence" not in detail
    assert detail["public_evidence_attribution"] == {
        "section_key": "public_company_profile",
        "source_key": "sec_edgar_submissions",
        "source_label": "SEC EDGAR metadata - company profile only",
        "availability": "available",
        "has_sic_label": True,
    }
    rendered_detail = repr(detail).lower()
    assert "security brokers" not in rendered_detail
    assert "cik 0000123456" not in rendered_detail
    assert "12/31" not in rendered_detail
    assert "hood example markets" not in rendered_detail
    assert "investment advice" not in rendered_detail
    assert edgar_client.calls == ("fetch_company_tickers", "fetch_submissions:CIK 0000123456")

    raising_client = _CountingEdgarProfileClient(raise_on_call=True)
    second_generated_at = datetime(2026, 6, 16, 14, 5, tzinfo=UTC)
    monkeypatch.setattr(agent_team_report_service, "_now_utc", lambda: second_generated_at)
    regenerated = agent_team_report_service.generate_agent_team_report_for_thread(
        db_session,
        UUID(user_id),
        UUID(thread_id),
        edgar_policy=EdgarCompanyProfileSourcePolicy(enabled=True),
        edgar_client=raising_client,
    )

    assert regenerated is not None
    assert raising_client.calls == ()
    refreshed_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(thread_id))
    assert refreshed_thread is not None
    refreshed_artifact = report_service.saved_review_artifact_for_thread(refreshed_thread)
    assert refreshed_artifact.public_evidence == artifact.public_evidence
    assert refreshed_artifact.agent_summary is not None
    assert refreshed_artifact.agent_summary.report_generated_at == second_generated_at


def test_fresh_report_thread_acquires_all_approved_public_evidence_once_and_preserves_historical_thread(
    client: TestClient,
    db_session: Session,
) -> None:
    user_response = client.post(
        "/users",
        json={"display_name": "Fresh Frozen Source User", "email": "fresh-frozen-source@example.com"},
    )
    assert user_response.status_code == 201
    user_id = user_response.json()["id"]
    source_reference = "workspace_freshfrozen1"
    source_payload = SavedReviewArtifactCreateRequest(
        source_kind="trade_review_workspace",
        source_reference=source_reference,
        title="Saved frozen-source review",
        report_type="trade_review",
        scope_metadata=_scope_metadata_payload("Synthetic review account"),
        deterministic_summary=_deterministic_summary_payload(),
    )
    assert report_service.record_saved_review_source(db_session, UUID(user_id), source_payload) is not None

    historical_save = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": source_reference,
            "title": "Historical saved review",
            "report_type": "trade_review",
        },
    )
    assert historical_save.status_code == 201
    assert historical_save.json()["public_evidence"] is None
    historical_thread_id = client.get(f"/users/{user_id}/reports").json()[0]["id"]
    historical_thread = db_session.get(ReportThread, UUID(historical_thread_id))
    assert historical_thread is not None
    historical_artifact_json = deepcopy(historical_thread.saved_artifact_json)

    fresh_save = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": source_reference,
            "title": "Fresh saved review",
            "report_type": "trade_review",
        },
    )
    assert fresh_save.status_code == 201
    assert fresh_save.json()["public_evidence"] is None
    report_threads = client.get(f"/users/{user_id}/reports").json()
    fresh_thread_id = report_threads[0]["id"]
    assert fresh_thread_id != historical_thread_id
    fresh_thread = db_session.get(ReportThread, UUID(fresh_thread_id))
    assert fresh_thread is not None
    assert fresh_thread.saved_artifact_json["public_evidence"] is None

    profile_client = _CountingEdgarProfileClient()
    filings_client = _CountingEdgarRecentFilingsClient()
    fundamentals_client = _CountingFmpFundamentalsClient()
    eod_client = _CountingFmpEodClient()
    generated = agent_team_report_service.generate_agent_team_report_for_thread(
        db_session,
        UUID(user_id),
        UUID(fresh_thread_id),
        edgar_policy=EdgarCompanyProfileSourcePolicy(enabled=True),
        edgar_client=profile_client,
        edgar_recent_filings_policy=EdgarRecentFilingsSourcePolicy(enabled=True),
        edgar_recent_filings_client=filings_client,
        fmp_fundamentals_policy=FmpFundamentalsSourcePolicy(enabled=True),
        fmp_fundamentals_context=fmp_fundamentals_execution_context_for_client(
            fundamentals_client,
            collected_at=datetime(2026, 7, 16, 12, tzinfo=UTC),
        ),
        fmp_eod_history_policy=MarketContextPolicy(mode="live"),
        fmp_eod_history_context=market_context_execution_context_for_client(
            eod_client,
            collected_at=datetime(2026, 7, 16, 12, tzinfo=UTC),
        ),
    )

    assert generated is not None
    assert profile_client.calls == ("fetch_company_tickers", "fetch_submissions:CIK 0000123456")
    assert filings_client.calls == ("fetch_company_tickers", "fetch_submissions:CIK 0000123456")
    assert fundamentals_client.calls == ("income", "balance", "cash_flow")
    assert eod_client.calls == (("HOOD", 260),)
    generated_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(fresh_thread_id))
    assert generated_thread is not None
    generated_artifact = report_service.saved_review_artifact_for_thread(generated_thread)
    assert generated_artifact.public_evidence is not None
    public_evidence = generated_artifact.public_evidence
    assert public_evidence.public_company_profile.availability == "available"
    assert public_evidence.public_events_calendar.availability == "available"
    assert public_evidence.public_fundamentals_snapshot.availability == "available"
    assert public_evidence.public_market_context.availability == "available"
    assert public_evidence.fred_macro_series_snapshot is not None
    assert public_evidence.fred_macro_series_snapshot.availability == "not_reviewed"
    frozen_public_evidence_bytes = json.dumps(
        public_evidence.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    raising_profile_client = _CountingEdgarProfileClient(raise_on_call=True)
    raising_filings_client = _CountingEdgarRecentFilingsClient(raise_on_call=True)
    raising_fundamentals_client = _CountingFmpFundamentalsClient(raise_on_call=True)
    raising_eod_client = _CountingFmpEodClient(raise_on_call=True)
    regenerated = agent_team_report_service.generate_agent_team_report_for_thread(
        db_session,
        UUID(user_id),
        UUID(fresh_thread_id),
        edgar_policy=EdgarCompanyProfileSourcePolicy(enabled=True),
        edgar_client=raising_profile_client,
        edgar_recent_filings_policy=EdgarRecentFilingsSourcePolicy(enabled=True),
        edgar_recent_filings_client=raising_filings_client,
        fmp_fundamentals_policy=FmpFundamentalsSourcePolicy(enabled=True),
        fmp_fundamentals_context=fmp_fundamentals_execution_context_for_client(raising_fundamentals_client),
        fmp_eod_history_policy=MarketContextPolicy(mode="live"),
        fmp_eod_history_context=market_context_execution_context_for_client(raising_eod_client),
    )

    assert regenerated is not None
    assert raising_profile_client.calls == ()
    assert raising_filings_client.calls == ()
    assert raising_fundamentals_client.calls == ()
    assert raising_eod_client.calls == ()
    regenerated_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(fresh_thread_id))
    assert regenerated_thread is not None
    regenerated_artifact = report_service.saved_review_artifact_for_thread(regenerated_thread)
    assert regenerated_artifact.public_evidence is not None
    assert json.dumps(
        regenerated_artifact.public_evidence.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8") == frozen_public_evidence_bytes

    db_session.expire_all()
    unchanged_historical_thread = db_session.get(ReportThread, UUID(historical_thread_id))
    assert unchanged_historical_thread is not None
    assert unchanged_historical_thread.saved_artifact_json == historical_artifact_json


def test_generate_agent_team_report_freezes_fmp_and_fred_snapshots_without_regeneration_refetch(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_response = client.post(
        "/users", json={"display_name": "Source Snapshot User", "email": "source-snapshot@example.com"}
    )
    user_id = user_response.json()["id"]
    source_payload = SavedReviewArtifactCreateRequest(
        source_kind="trade_review_workspace",
        source_reference="workspace_sourcesnapshot1",
        title="Saved normalized-source review",
        report_type="trade_review",
        scope_metadata=_scope_metadata_payload("Synthetic review account"),
        deterministic_summary=_deterministic_summary_payload(),
    )
    assert report_service.record_saved_review_source(db_session, UUID(user_id), source_payload) is not None
    saved = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": "workspace_sourcesnapshot1",
            "title": "Saved normalized-source review",
            "report_type": "trade_review",
        },
    )
    assert saved.status_code == 201
    thread_id = client.get(f"/users/{user_id}/reports").json()[0]["id"]
    fmp_client = _CountingFmpFundamentalsClient()
    fred_client = _CountingFredMacroSeriesClient()
    fmp_context = fmp_fundamentals_execution_context_for_client(
        fmp_client,
        collected_at=datetime(2026, 7, 12, 12, tzinfo=UTC),
    )
    fred_context = fred_macro_series_execution_context_for_client(
        fred_client,
        collected_at=datetime(2026, 7, 12, 12, tzinfo=UTC),
    )

    summary = agent_team_report_service.generate_agent_team_report_for_thread(
        db_session,
        UUID(user_id),
        UUID(thread_id),
        fmp_fundamentals_policy=FmpFundamentalsSourcePolicy(enabled=True),
        fmp_fundamentals_context=fmp_context,
        fred_macro_series_policy=FredMacroSeriesSourcePolicy(enabled=True),
        fred_macro_series_context=fred_context,
    )

    assert summary is not None
    assert fmp_client.calls == ("income", "balance", "cash_flow")
    assert fred_client.calls == 6
    report_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(thread_id))
    assert report_thread is not None
    artifact = report_service.saved_review_artifact_for_thread(report_thread)
    assert artifact.public_evidence is not None
    assert artifact.public_evidence.public_fundamentals_snapshot.availability == "available"
    assert artifact.public_evidence.fred_macro_series_snapshot is not None
    assert artifact.public_evidence.fred_macro_series_snapshot.availability == "available"
    frozen_payload = artifact.public_evidence.model_dump(mode="python")
    assert not find_forbidden_keys(frozen_payload, forbidden_keys=FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS)
    for forbidden in ("raw_payload", "https://", "api_key", "prompt", "trace", "provider_account_id"):
        assert forbidden not in repr(frozen_payload).lower()

    regenerated = agent_team_report_service.generate_agent_team_report_for_thread(
        db_session,
        UUID(user_id),
        UUID(thread_id),
        fmp_fundamentals_policy=FmpFundamentalsSourcePolicy(enabled=True),
        fmp_fundamentals_context=fmp_fundamentals_execution_context_for_client(
            _CountingFmpFundamentalsClient(raise_on_call=True)
        ),
        fred_macro_series_policy=FredMacroSeriesSourcePolicy(enabled=True),
        fred_macro_series_context=fred_macro_series_execution_context_for_client(
            _CountingFredMacroSeriesClient(raise_on_call=True)
        ),
    )

    assert regenerated is not None
    refreshed_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(thread_id))
    assert refreshed_thread is not None
    refreshed_artifact = report_service.saved_review_artifact_for_thread(refreshed_thread)
    assert refreshed_artifact.public_evidence == artifact.public_evidence


def test_generate_agent_team_report_with_unavailable_edgar_degrades_safely(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_response = client.post(
        "/users", json={"display_name": "EDGAR Unavailable User", "email": "edgar-unavailable@example.com"}
    )
    user_id = user_response.json()["id"]
    source_payload = SavedReviewArtifactCreateRequest(
        source_kind="trade_review_workspace",
        source_reference="workspace_edgarprofile2",
        title="Saved EDGAR unavailable review",
        report_type="trade_review",
        scope_metadata=_scope_metadata_payload("Primary reviewed account"),
        deterministic_summary=_deterministic_summary_payload(),
    )
    assert report_service.record_saved_review_source(db_session, UUID(user_id), source_payload) is not None
    save_response = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": "workspace_edgarprofile2",
            "title": "Saved EDGAR unavailable review",
            "report_type": "trade_review",
        },
    )
    assert save_response.status_code == 201
    thread_id = client.get(f"/users/{user_id}/reports").json()[0]["id"]
    edgar_client = _CountingEdgarProfileClient(
        exception_message="https://data.sec.gov/submissions/raw_payload/account_id"
    )

    report_generated_at = datetime(2026, 6, 16, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(agent_team_report_service, "_now_utc", lambda: report_generated_at)
    summary = agent_team_report_service.generate_agent_team_report_for_thread(
        db_session,
        UUID(user_id),
        UUID(thread_id),
        edgar_policy=EdgarCompanyProfileSourcePolicy(enabled=True),
        edgar_client=edgar_client,
    )

    assert summary is not None
    report_thread = report_service.get_report_thread(db_session, UUID(user_id), UUID(thread_id))
    assert report_thread is not None
    artifact = report_service.saved_review_artifact_for_thread(report_thread)
    assert artifact.agent_summary is not None
    assert artifact.agent_summary.report_status == "full_agent_report"
    assert artifact.public_evidence is not None
    assert artifact.public_evidence.public_evidence_mode == "not_reviewed"
    assert artifact.public_evidence.public_company_profile.availability == "not_available"
    assert artifact.public_evidence.public_company_profile.caveat_codes == ("edgar_replay_unavailable",)
    detail_response = client.get(f"/users/{user_id}/reports/{thread_id}")
    assert detail_response.status_code == 200
    assert detail_response.json()["public_evidence_attribution"] is None
    rendered = repr(artifact.model_dump(mode="python")).lower()
    assert "data.sec.gov" not in rendered
    assert "raw_payload" not in rendered
    assert "account_id" not in rendered


def test_generate_agent_team_report_gates_blocked_actionability(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_response = client.post("/users", json={"display_name": "Gated Report User", "email": "gated-report@example.com"})
    user_id = user_response.json()["id"]
    deterministic = {
        **_deterministic_summary_payload(),
        "review_actionability_status": "blocked_stale_market_quote",
        "actionability_label": "Blocked by stale market quote",
    }
    source_payload = SavedReviewArtifactCreateRequest(
        source_kind="trade_review_workspace",
        source_reference="workspace_agentreport2",
        title="Saved blocked review",
        report_type="trade_review",
        scope_metadata=_scope_metadata_payload("Primary reviewed account"),
        deterministic_summary=deterministic,
    )
    assert report_service.record_saved_review_source(db_session, UUID(user_id), source_payload) is not None
    save_response = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": "workspace_agentreport2",
            "title": "Saved blocked review",
            "report_type": "trade_review",
        },
    )
    thread_id = client.get(f"/users/{user_id}/reports").json()[0]["id"]

    report_generated_at = datetime(2026, 6, 15, 19, 0, tzinfo=UTC)
    monkeypatch.setattr(agent_team_report_service, "_now_utc", lambda: report_generated_at)
    response = client.post(f"/users/{user_id}/reports/{thread_id}/agent-team-report")

    assert response.status_code == 201
    saved = response.json()
    assert saved["agent_summary"]["report_status"] == "deterministic_draft"
    assert saved["agent_summary"]["report_generated_at"] == report_generated_at.isoformat().replace("+00:00", "Z")
    assert saved["agent_summary"]["final_synthesis_markdown"] is not None
    assert "What you would be ignoring if you acted manually now" in saved["agent_summary"]["final_synthesis_markdown"]
    assert "Manual verification checklist" in saved["agent_summary"]["final_synthesis_markdown"]
    assert {role["role_status"] for role in saved["agent_summary"]["role_summaries"]} == {"gated"}
    assert "blocked_actionability_llm_roles_skipped" in saved["agent_summary"]["warning_codes"]


def test_saved_review_artifact_requires_resolved_scoped_review_source(
    client: TestClient,
    db_session: Session,
) -> None:
    user_response = client.post("/users", json={"display_name": "Missing Source", "email": "missing-source@example.com"})
    user_id = user_response.json()["id"]

    response = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": "workspace_savedreview1",
            "title": "Missing reviewed source",
            "scope_metadata": _scope_metadata_payload("Client supplied scope is not a source"),
            "deterministic_summary": _deterministic_summary_payload(),
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Saved review source not found"


def test_saved_review_artifact_source_resolution_is_user_scoped(
    client: TestClient,
    db_session: Session,
) -> None:
    owner_response = client.post("/users", json={"display_name": "Source Owner", "email": "source-owner@example.com"})
    owner_id = owner_response.json()["id"]
    other_response = client.post("/users", json={"display_name": "Source Other", "email": "source-other@example.com"})
    other_id = other_response.json()["id"]
    source_payload = SavedReviewArtifactCreateRequest(
        source_kind="trade_review_workspace",
        source_reference="workspace_savedreview2",
        title="Owner saved review",
        report_type="trade_review",
        scope_metadata=_scope_metadata_payload("Owner reviewed account"),
        deterministic_summary=_deterministic_summary_payload(),
    )
    assert report_service.record_saved_review_source(db_session, UUID(owner_id), source_payload) is not None

    response = client.post(
        f"/users/{other_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": "workspace_savedreview2",
            "title": "Cross-user save attempt",
            "scope_metadata": _scope_metadata_payload("Other reviewed account"),
            "deterministic_summary": _deterministic_summary_payload(),
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Saved review source not found"


def test_saved_review_artifact_malformed_source_fails_before_report_commit(
    client: TestClient,
    db_session: Session,
) -> None:
    user_response = client.post("/users", json={"display_name": "Malformed Source", "email": "malformed@example.com"})
    user_id = user_response.json()["id"]
    db_session.add(
        SavedReviewSource(
            user_id=UUID(user_id),
            source_kind="trade_review_workspace",
            source_reference="workspace_savedreview3",
            scope_metadata_json={},
            deterministic_summary_json={},
            generated_at=datetime.now(UTC),
            review_pipeline_label="Portfolio Copilot review pipeline",
            limitations_json=[],
            caveat_codes_json=[],
        )
    )
    db_session.commit()

    response = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": "workspace_savedreview3",
            "title": "Malformed source should not save",
        },
    )
    list_response = client.get(f"/users/{user_id}/reports")

    assert response.status_code == 404
    assert response.json()["detail"] == "Saved review source not found"
    assert list_response.status_code == 200
    assert list_response.json() == []


@pytest.mark.parametrize(
    "unsafe_source_fields",
    (
        {"limitations_json": ["You should buy after reading this snapshot."]},
        {"caveat_codes_json": ["raw_payload"]},
        {"review_pipeline_label": "provider_account_id pipeline"},
    ),
)
def test_saved_review_artifact_unsafe_source_metadata_fails_before_report_commit(
    client: TestClient,
    db_session: Session,
    unsafe_source_fields: dict,
) -> None:
    user_response = client.post("/users", json={"display_name": "Unsafe Source", "email": "unsafe-source@example.com"})
    user_id = user_response.json()["id"]
    source_fields = {
        "user_id": UUID(user_id),
        "source_kind": "trade_review_workspace",
        "source_reference": "workspace_savedreview4",
        "scope_metadata_json": _scope_metadata_payload("Primary reviewed account"),
        "deterministic_summary_json": _deterministic_summary_payload(),
        "generated_at": datetime.now(UTC),
        "review_pipeline_label": "Portfolio Copilot review pipeline",
        "limitations_json": ["Generated from reviewed data available at the time."],
        "caveat_codes_json": ["selected_context_scope"],
    }
    source_fields.update(unsafe_source_fields)
    db_session.add(SavedReviewSource(**source_fields))
    db_session.commit()

    response = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": "workspace_savedreview4",
            "title": "Unsafe source should not save",
        },
    )
    list_response = client.get(f"/users/{user_id}/reports")

    assert response.status_code == 404
    assert response.json()["detail"] == "Saved review source not found"
    assert list_response.status_code == 200
    assert list_response.json() == []


def test_saved_review_artifact_rejects_forbidden_private_fields_and_wording(
    client: TestClient,
    db_session: Session,
) -> None:
    user_response = client.post("/users", json={"display_name": "Unsafe Saved", "email": "unsafe-saved@example.com"})
    user_id = user_response.json()["id"]

    unsafe_ref_response = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": "workspace_provider123",
            "title": "Unsafe saved source",
            "scope_metadata": _scope_metadata_payload("Primary reviewed account"),
            "deterministic_summary": _deterministic_summary_payload(),
        },
    )
    assert unsafe_ref_response.status_code == 422

    unsafe_wording_response = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": "workspace_savedreview1",
            "title": "Unsafe wording",
            "scope_metadata": _scope_metadata_payload("Primary reviewed account"),
            "deterministic_summary": {
                **_deterministic_summary_payload(),
                "actionability_label": "I recommend buying after review.",
            },
        },
    )
    assert unsafe_wording_response.status_code == 422


def test_create_report_for_missing_user_returns_404(client: TestClient, db_session: Session) -> None:
    response = client.post(
        "/users/00000000-0000-0000-0000-000000000001/reports",
        json={"title": "Synthetic report"},
    )

    assert response.status_code == 404


def test_create_report_for_account_owned_by_another_user_returns_404(client: TestClient, db_session: Session) -> None:
    owner_response = client.post("/users", json={"display_name": "Owner", "email": "report-owner@example.com"})
    owner_id = owner_response.json()["id"]
    other_response = client.post("/users", json={"display_name": "Other", "email": "report-other@example.com"})
    other_id = other_response.json()["id"]
    account_response = client.post(
        f"/users/{owner_id}/accounts",
        json={
            "broker_name": "Demo Broker",
            "account_type": "taxable_individual",
            "display_name": "Owner Account",
            "base_currency": "USD",
        },
    )

    response = client.post(
        f"/users/{other_id}/reports",
        json={"account_id": account_response.json()["id"], "title": "Synthetic report"},
    )

    assert response.status_code == 404


def test_get_report_thread_for_wrong_user_returns_404(client: TestClient, db_session: Session) -> None:
    owner_response = client.post("/users", json={"display_name": "Owner", "email": "detail-owner@example.com"})
    owner_id = owner_response.json()["id"]
    other_response = client.post("/users", json={"display_name": "Other", "email": "detail-other@example.com"})
    other_id = other_response.json()["id"]
    report_response = client.post(f"/users/{owner_id}/reports", json={"title": "Synthetic report"})

    response = client.get(f"/users/{other_id}/reports/{report_response.json()['id']}")

    assert response.status_code == 404


def _create_saved_agent_report_thread(
    client: TestClient,
    db_session: Session,
    *,
    email: str,
    source_reference: str,
    deterministic_summary: dict | None = None,
) -> tuple[str, str]:
    user_response = client.post("/users", json={"display_name": "Tool-Mediated Report User", "email": email})
    assert user_response.status_code == 201
    user_id = user_response.json()["id"]
    source_payload = SavedReviewArtifactCreateRequest(
        source_kind="trade_review_workspace",
        source_reference=source_reference,
        title="Saved tool-mediated review",
        report_type="trade_review",
        scope_metadata=_scope_metadata_payload("Primary reviewed account"),
        deterministic_summary=deterministic_summary or _deterministic_summary_payload(),
        limitations=("Generated from reviewed data available at the time.",),
        caveat_codes=("selected_context_scope",),
    )
    assert report_service.record_saved_review_source(db_session, UUID(user_id), source_payload) is not None
    save_response = client.post(
        f"/users/{user_id}/reports/from-trade-review",
        json={
            "source_kind": "trade_review_workspace",
            "source_reference": source_reference,
            "title": "Saved tool-mediated review",
            "report_type": "trade_review",
        },
    )
    assert save_response.status_code == 201
    thread_id = client.get(f"/users/{user_id}/reports").json()[0]["id"]
    return user_id, thread_id


def _create_ready_saved_agent_report_thread(
    client: TestClient,
    db_session: Session,
    *,
    email: str,
    source_reference: str,
) -> tuple[str, str]:
    user_id, thread_id = _create_saved_agent_report_thread(
        client,
        db_session,
        email=email,
        source_reference=source_reference,
        deterministic_summary=_deterministic_summary_for_identity(
            resolved_instrument_kind="operating_company_equity",
            resolution_status="confirmed",
        ),
    )
    readiness = agent_team_report_service.prepare_public_evidence_for_thread(
        db_session,
        UUID(user_id),
        UUID(thread_id),
        edgar_policy=EdgarCompanyProfileSourcePolicy(enabled=True),
        edgar_client=_CountingEdgarProfileClient(),
        edgar_recent_filings_policy=EdgarRecentFilingsSourcePolicy(enabled=True),
        edgar_recent_filings_client=_CountingEdgarRecentFilingsClient(),
        fmp_fundamentals_policy=FmpFundamentalsSourcePolicy(enabled=True),
        fmp_fundamentals_context=fmp_fundamentals_execution_context_for_client(
            _CountingFmpFundamentalsClient(),
            collected_at=datetime(2026, 7, 16, 12, tzinfo=UTC),
        ),
        fmp_eod_history_policy=MarketContextPolicy(mode="live"),
        fmp_eod_history_context=market_context_execution_context_for_client(
            _CountingFmpEodClient(),
            collected_at=datetime(2026, 7, 16, 12, tzinfo=UTC),
        ),
    )
    assert readiness is not None
    assert readiness.readiness == "ready"
    assert readiness.evidence_state == "prepared"
    return user_id, thread_id


def _install_unexpected_generation_source_resolvers(monkeypatch: pytest.MonkeyPatch) -> None:
    def _unexpected(*_: object, **__: object) -> object:
        raise AssertionError("tool-mediated generation must not resolve source contexts")

    monkeypatch.setattr(report_routes, "_resolve_fmp_eod_history_generation_context", _unexpected)
    monkeypatch.setattr(report_routes, "_resolve_fmp_fundamentals_generation_context", _unexpected)
    monkeypatch.setattr(report_routes, "_resolve_edgar_report_evidence_generation_context", _unexpected)


class _RouteFakeLiveProvider:
    provider_name = "fake_live_provider"
    model = "fake-live-model"

    def __init__(
        self,
        *,
        status_by_role: dict[str, LLMProviderStatus] | None = None,
        content_by_role: dict[str, str] | None = None,
    ) -> None:
        self.status_by_role = dict(status_by_role or {})
        self.content_by_role = dict(content_by_role or {})
        self.calls: list[LLMProviderRequest] = []

    def complete(self, request: LLMProviderRequest) -> LLMProviderResponse:
        self.calls.append(request)
        status = self.status_by_role.get(request.role_name, "ok")
        if status != "ok":
            return LLMProviderResponse(
                request_id=request.request_id,
                role_name=request.role_name,
                status=status,
                provider=self.provider_name,
                model=self.model,
                prompt_version=request.prompt_version,
                content_markdown=None,
                is_mock=False,
                error_code=status,
                error_message="Provider unavailable; deterministic evidence remains available.",
                metadata={"safe_partial_output": "true"},
            )
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status="ok",
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=self.content_by_role.get(
                request.role_name,
                "Live role context cites supplied evidence as background for manual review.",
            ),
            is_mock=False,
            metadata={"safe_partial_output": "false"},
        )


def _route_p36_k3_note() -> dict[str, list[str]]:
    return {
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


class _RouteP36FakeProvider(_RouteFakeLiveProvider):
    """Structured offline provider for the route's active P36 lanes."""

    _TOOL_IDS_BY_ROLE = {
        "risk_management_agent": ("C1", "C2", "C3", "C15"),
        "technical_analyst": ("C6", "C7", "C8", "C9", "C10", "C15"),
        "fundamentals_analyst": ("C11", "C12", "C15"),
        "news_analyst": ("C13", "C14", "C15"),
    }

    def complete(self, request: LLMProviderRequest) -> LLMProviderResponse:
        self.calls.append(request)
        calls_for_role = sum(item.role_name == request.role_name for item in self.calls)
        if calls_for_role == 1 and request.role_name in self._TOOL_IDS_BY_ROLE:
            requests = []
            for tool_id in self._TOOL_IDS_BY_ROLE[request.role_name]:
                args = {"scope_category": "industry"} if tool_id == "C1" else {}
                requests.append({"tool_id": tool_id, "args": args})
            content = json.dumps({"tool_requests": requests})
        else:
            content = json.dumps(_route_p36_k3_note())
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status="ok",
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=content,
            is_mock=False,
            finish_reason="stop",
            metadata={"safe_partial_output": "false"},
        )


def _scope_metadata_payload(review_account_label: str) -> dict:
    return {
        "review_account": {
            "account_reference": "acctref_savedreview1",
            "display_label": review_account_label,
            "account_kind_label": "Taxable brokerage",
            "is_review_account": True,
            "is_included_in_portfolio_scope": True,
            "is_account_level_feasibility_source": True,
        },
        "portfolio_context_scope": {
            "scope_reference": "scope_savedreview1",
            "scope_mode": "selected_context",
            "display_label": "Selected reviewed context",
            "selection_mode": "latest_available",
            "context_reference": "ctx_savedreview1",
            "included_account_labels": (),
            "excluded_account_labels": (),
            "account_level_feasibility_evaluated": True,
            "account_level_feasibility_label": "Account-level feasibility evaluated for selected review account",
            "caveat_codes": ("selected_context_scope",),
        },
        "scope_summary_label": "Review account selected · Context scope: Selected reviewed context.",
        "account_level_feasibility_evaluated": True,
        "scope_caveat_codes": ("selected_context_scope",),
    }


def _deterministic_summary_payload() -> dict:
    return {
        "supported_flow": "covered_call",
        "review_flow_label": "Covered call",
        "symbol_or_underlying": "HOOD",
        "review_actionability_status": "analysis_only",
        "actionability_label": "Analysis-only review",
        "highest_severity": "warning",
        "report_status": "generated",
        "broker_snapshot_freshness_label": "Broker snapshot from generated review",
        "market_quote_freshness_label": "Market quote from generated review",
        "caveat_codes": ("selected_context_scope", "account_level_feasibility_not_evaluated"),
    }


def _deterministic_summary_for_identity(
    *,
    resolved_instrument_kind: str,
    resolution_status: str,
    symbol: str = "HOOD",
) -> dict:
    summary = _deterministic_summary_payload()
    if resolved_instrument_kind == "etf_or_fund":
        summary.update(supported_flow="etf_buy", review_flow_label="ETF buy")
    elif resolved_instrument_kind == "operating_company_equity":
        summary.update(supported_flow="stock_buy", review_flow_label="Stock buy")
    summary["symbol_or_underlying"] = symbol
    if resolution_status == "declared_only":
        source_label = "Submitted trade-review flow"
        as_of_label = "Declared for this saved review"
    elif resolution_status == "unresolved":
        source_label = "Instrument identity unavailable"
        as_of_label = "Instrument identity as-of unavailable"
    else:
        source_label = "Nasdaq Symbol Directory"
        as_of_label = "Nasdaq Symbol Directory as-of unavailable"
    summary["instrument_identity"] = {
        "resolved_instrument_kind": resolved_instrument_kind,
        "resolution_status": resolution_status,
        "source_label": source_label,
        "as_of_label": as_of_label,
    }
    return summary


def _create_connected_broker_account_reference(client: TestClient, db_session: Session) -> tuple[str, str]:
    user_response = client.post(
        "/users",
        json={"display_name": "Golden Path User", "email": "golden-path@example.com"},
    )
    assert user_response.status_code == 201
    user_id = user_response.json()["id"]
    connection = BrokerConnection(
        user_id=UUID(user_id),
        provider="snaptrade",
        broker_name="Fidelity raw name should not render",
        provider_connection_id="provider_connection_id_secret_golden",
        connection_status="connected",
        sync_status="idle",
        data_freshness_status="fresh",
    )
    db_session.add(connection)
    db_session.flush()
    db_session.add(
        BrokerAccount(
            broker_connection_id=connection.id,
            provider_account_id="provider_account_id_secret_golden",
            display_name="Taxable account ending 1234 should not render",
            user_nickname="Swing account",
            account_type="taxable_individual",
            sync_status="idle",
            data_freshness_status="fresh",
        )
    )
    db_session.commit()

    account_details_response = client.get(f"/users/{user_id}/account-details")
    assert account_details_response.status_code == 200
    account_details = account_details_response.json()
    assert account_details["data_mode"] == "private_real_source"
    assert account_details["portfolio_scope"]["account_level_feasibility_evaluated"] is False
    assert account_details["accounts"]
    account = account_details["accounts"][0]
    assert account["account_reference"].startswith("acctref_")
    assert account["display_label"] == "Swing account"
    assert account["source_kind"] == "snaptrade"
    assert account["source_label"] == "SnapTrade"
    assert account["connection_status_label"]
    assert account["account_level_feasibility_evaluated"] is False
    rendered = repr(account_details).lower()
    for forbidden in (
        "provider_account_id_secret",
        "provider_connection_id_secret",
        "taxable account ending",
        "raw_payload",
    ):
        assert forbidden not in rendered
    assert not find_forbidden_keys(account_details, forbidden_keys=FORBIDDEN_TRADE_REVIEW_WORKSPACE_KEYS)
    return user_id, account["account_reference"]


def _assert_saved_scope_preserves_review_selection_with_safe_caveats(
    saved_scope: dict,
    preview_scope: dict,
) -> None:
    assert saved_scope["review_account"] == preview_scope["review_account"]
    assert saved_scope["scope_summary_label"] == preview_scope["scope_summary_label"]
    assert (
        saved_scope["account_level_feasibility_evaluated"]
        == preview_scope["account_level_feasibility_evaluated"]
    )

    saved_portfolio_scope = dict(saved_scope["portfolio_context_scope"])
    preview_portfolio_scope = dict(preview_scope["portfolio_context_scope"])
    saved_portfolio_caveats = tuple(saved_portfolio_scope.pop("caveat_codes"))
    preview_portfolio_caveats = tuple(preview_portfolio_scope.pop("caveat_codes"))
    assert saved_portfolio_scope == preview_portfolio_scope

    saved_caveats = tuple(saved_scope["scope_caveat_codes"])
    expected_saved_caveats = _saved_review_safe_caveat_code_tuple(tuple(preview_scope["scope_caveat_codes"]))
    expected_saved_portfolio_caveats = _saved_review_safe_caveat_code_tuple(preview_portfolio_caveats)
    assert saved_caveats == expected_saved_caveats
    assert saved_portfolio_caveats == expected_saved_portfolio_caveats

    rendered_saved_caveats = repr((*saved_caveats, *saved_portfolio_caveats)).lower()
    assert "buying_power" not in rendered_saved_caveats
    assert "cash_collateral" not in rendered_saved_caveats
    assert "collateral_unverified" not in rendered_saved_caveats

    rendered_preview_caveats = repr((*preview_scope["scope_caveat_codes"], *preview_portfolio_caveats)).lower()
    if any(token in rendered_preview_caveats for token in ("buying_power", "cash_collateral", "collateral_unverified")):
        assert "liquidity_model_unverified" in saved_caveats or "liquidity_model_unverified" in saved_portfolio_caveats
        assert (
            "account_feasibility_not_evaluated" in saved_caveats
            or "account_feasibility_not_evaluated" in saved_portfolio_caveats
            or "account_level_feasibility_not_evaluated" in saved_caveats
            or "account_level_feasibility_not_evaluated" in saved_portfolio_caveats
        )


class _BlockingEdgarProfileClient:
    def __init__(self) -> None:
        self.first_source_call = Event()
        self.release_source_call = Event()
        self._lock = Lock()
        self._calls: list[str] = []

    @property
    def calls(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(self._calls)

    def fetch_company_tickers(self) -> dict:
        with self._lock:
            self._calls.append("fetch_company_tickers")
            is_first_call = self._calls.count("fetch_company_tickers") == 1
        if is_first_call:
            self.first_source_call.set()
            if not self.release_source_call.wait(timeout=5):
                raise AssertionError("timed out waiting to release the synthetic source call")
        return {"0": {"cik_str": 123456, "ticker": "HOOD", "title": "Hood Example Markets, Inc."}}

    def fetch_submissions(self, cik_reference: str) -> dict:
        with self._lock:
            self._calls.append(f"fetch_submissions:{cik_reference}")
        return {
            "name": "Hood Example Markets, Inc.",
            "tickers": ["HOOD"],
            "exchanges": ["Nasdaq"],
            "sicDescription": "Security Brokers, Dealers & Flotation Companies",
            "fiscalYearEnd": "1231",
        }


class _CountingEdgarProfileClient:
    def __init__(self, *, raise_on_call: bool = False, exception_message: str | None = None) -> None:
        self.raise_on_call = raise_on_call
        self.exception_message = exception_message
        self._calls: list[str] = []

    @property
    def calls(self) -> tuple[str, ...]:
        return tuple(self._calls)

    def fetch_company_tickers(self) -> dict:
        self._calls.append("fetch_company_tickers")
        if self.raise_on_call:
            raise AssertionError("EDGAR client should not be called for saved public evidence")
        if self.exception_message is not None:
            raise RuntimeError(self.exception_message)
        return {"0": {"cik_str": 123456, "ticker": "HOOD", "title": "Hood Example Markets, Inc."}}

    def fetch_submissions(self, cik_reference: str) -> dict:
        self._calls.append(f"fetch_submissions:{cik_reference}")
        if self.raise_on_call:
            raise AssertionError("EDGAR client should not be called for saved public evidence")
        return {
            "name": "Hood Example Markets, Inc.",
            "tickers": ["HOOD"],
            "exchanges": ["Nasdaq"],
            "sicDescription": "Security Brokers, Dealers & Flotation Companies",
            "fiscalYearEnd": "1231",
            "sector": "Financial Services",
            "industry": "Brokerage",
            "subindustry": "Retail Brokerage",
            "peer_group": "Trading Apps",
        }


class _CountingEdgarRecentFilingsClient:
    def __init__(self, *, raise_on_call: bool = False) -> None:
        self.raise_on_call = raise_on_call
        self._calls: list[str] = []

    @property
    def calls(self) -> tuple[str, ...]:
        return tuple(self._calls)

    def fetch_company_tickers(self) -> dict:
        self._calls.append("fetch_company_tickers")
        if self.raise_on_call:
            raise AssertionError("EDGAR recent-filings client should not be called for saved public evidence")
        return {"0": {"cik_str": 123456, "ticker": "HOOD", "title": "Hood Example Markets, Inc."}}

    def fetch_submissions(self, cik_reference: str) -> dict:
        self._calls.append(f"fetch_submissions:{cik_reference}")
        if self.raise_on_call:
            raise AssertionError("EDGAR recent-filings client should not be called for saved public evidence")
        return {
            "filings": {
                "recent": {
                    "form": ["8-K"],
                    "filingDate": ["2026-06-01"],
                    "accessionNumber": ["0000001234-26-000001"],
                }
            }
        }


class _CountingFmpFundamentalsClient:
    def __init__(self, *, raise_on_call: bool = False) -> None:
        self.raise_on_call = raise_on_call
        self._calls: list[str] = []

    @property
    def calls(self) -> tuple[str, ...]:
        return tuple(self._calls)

    def fetch_income_statement(self, *, symbol: str) -> list[dict]:
        self._calls.append("income")
        self._raise_if_needed()
        return [
            {
                "fiscal_period": "Q1 2026",
                "date": "2026-03-31",
                "report_date": "2026-05-01",
                "currency": "USD",
                "revenue": "1200",
                "grossProfit": "600",
                "operatingIncome": "210",
                "netIncome": "160",
                "eps": "1.25",
            }
        ]

    def fetch_balance_sheet(self, *, symbol: str) -> list[dict]:
        self._calls.append("balance")
        self._raise_if_needed()
        return [
            {
                "fiscal_period": "Q1 2026",
                "date": "2026-03-31",
                "report_date": "2026-05-01",
                "currency": "USD",
                "totalAssets": "5000",
                "totalLiabilities": "1900",
                "totalDebt": "800",
                "totalCurrentAssets": "1800",
                "totalCurrentLiabilities": "900",
            }
        ]

    def fetch_cash_flow(self, *, symbol: str) -> list[dict]:
        self._calls.append("cash_flow")
        self._raise_if_needed()
        return [
            {
                "fiscal_period": "Q1 2026",
                "date": "2026-03-31",
                "report_date": "2026-05-01",
                "currency": "USD",
                "operatingCashFlow": "310",
                "capitalExpenditure": "-75",
                "freeCashFlow": "235",
            }
        ]

    def _raise_if_needed(self) -> None:
        if self.raise_on_call:
            raise AssertionError("frozen public evidence must not re-fetch FMP statement facts")


class _CountingFmpEodClient:
    def __init__(self, *, raise_on_call: bool = False) -> None:
        self.raise_on_call = raise_on_call
        self._calls: list[tuple[str, int]] = []

    @property
    def calls(self) -> tuple[tuple[str, int], ...]:
        return tuple(self._calls)

    def fetch_eod_history(self, *, symbol: str, limit: int = 260) -> tuple[dict[str, object], ...]:
        self._calls.append((symbol, limit))
        if self.raise_on_call:
            raise AssertionError("frozen public evidence must not re-fetch FMP EOD history")
        start = date(2025, 1, 1)
        return tuple(
            {
                "date": (start + timedelta(days=index)).isoformat(),
                "open": str(index + 1),
                "high": str(index + 2),
                "low": str(index),
                "close": str(index + 1),
                "volume": 1000 + index,
            }
            for index in reversed(range(limit))
        )


class _CountingFredMacroSeriesClient:
    def __init__(self, *, raise_on_call: bool = False) -> None:
        self.raise_on_call = raise_on_call
        self.calls = 0

    def fetch_series_observation(self, *, series_id: str) -> dict:
        self.calls += 1
        if self.raise_on_call:
            raise AssertionError("frozen public evidence must not re-fetch FRED series")
        return {
            "observation_date": "2026-06-01",
            "value": "3.2",
            "unit": "Percent",
            "frequency": "Monthly",
        }
