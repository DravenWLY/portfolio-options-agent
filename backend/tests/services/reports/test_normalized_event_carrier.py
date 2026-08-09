from __future__ import annotations

from datetime import UTC, date, datetime
import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.reports import (
    SavedDeterministicReviewSummaryRead,
    SavedEvidencePackageRead,
    SavedEvidenceSectionRead,
    SavedNormalizedEventCarrierRead,
    SavedPublicEvidencePackageRead,
    SavedPublicEvidenceSectionRead,
    SavedReviewArtifactRead,
    SavedReviewReportMetadataRead,
    PublicEvidenceLaneRead,
    PublicEvidencePreparationRead,
)
from app.schemas.trade_review_workspace import PortfolioScopeRead, ReportScopeMetadataRead
from app.api.routes import reports as report_routes
from app.services.reports import agent_team_report as agent_team_report_service
from app.services.agent_team.tools.calculations import _calc_event_window
from app.services.agent_team.tools import default_tool_registry, ToolRequest
from app.services.economic_calendar import (
    EconomicCalendarEventRecord,
    EconomicCalendarSnapshot,
    FRED_SOURCE_LABEL,
)
from app.services.reports import public_evidence
from app.services.reports.public_evidence import (
    EdgarRecentFilingsSourcePolicy,
    _normalize_fred_economic_awareness_section,
    _normalize_sec_recent_filings_section,
    build_public_evidence_projection,
    build_public_role_evidence_projection,
)

pytestmark = pytest.mark.unit

NOW = datetime(2026, 8, 5, 12, tzinfo=UTC)


def _fred_record(
    *,
    event_date: str = "2026-08-01",
    title: str = "Synthetic release",
    event_reference: str = "econ_evt_synthetic_001",
    source_label: str = FRED_SOURCE_LABEL,
) -> EconomicCalendarEventRecord:
    return EconomicCalendarEventRecord(
        event_reference=event_reference,
        event_date_label=event_date,
        event_time_label="Time TBD",
        event_title=title,
        event_type="economic_release",
        importance="medium",
        importance_source="app_classified",
        country="US",
        currency="USD",
        source_label=source_label,
        freshness_label="Synthetic normalized FRED fixture",
        data_mode="provider_reference",
    )


def _fred_snapshot(
    records: tuple[EconomicCalendarEventRecord, ...] = (_fred_record(),),
    *,
    source_label: str = FRED_SOURCE_LABEL,
) -> EconomicCalendarSnapshot:
    return EconomicCalendarSnapshot(
        records=records,
        source_label=source_label,
        as_of_label="Synthetic frozen FRED fixture",
        freshness_label="Synthetic frozen FRED fixture",
        window_start=date(2026, 7, 1),
        window_end=date(2026, 8, 31),
        timezone="America/New_York",
        importance_source="app_classified",
        data_mode="provider_reference",
        imported_at=NOW,
    )


def _sec_section(
    *,
    forms: tuple[str, ...] = ("8-K",),
    dates: tuple[str, ...] = ("2026-08-01",),
) -> SavedPublicEvidenceSectionRead:
    return _normalize_sec_recent_filings_section(
        submissions={"filings": {"recent": {"form": list(forms), "filingDate": list(dates)}}},
        policy=EdgarRecentFilingsSourcePolicy(enabled=True),
    )


def _public_package(
    *,
    sec_section: SavedPublicEvidenceSectionRead | None = None,
    economic_section: SavedEvidenceSectionRead | None = None,
) -> SavedPublicEvidencePackageRead:
    base = SavedPublicEvidencePackageRead.not_reviewed("SYNTH")
    return SavedPublicEvidencePackageRead.model_validate(
        {
            **base.model_dump(mode="python"),
            "public_events_calendar": sec_section or base.public_events_calendar,
            "economic_awareness_snapshot": economic_section,
        }
    )


def _scope_metadata() -> ReportScopeMetadataRead:
    return ReportScopeMetadataRead(
        portfolio_context_scope=PortfolioScopeRead(
            scope_reference="scope_eventcarrier1",
            scope_mode="selected_context",
            display_label="Synthetic saved scope",
            selection_mode="latest_available",
            context_reference="ctx_eventcarrier1",
            included_account_labels=(),
            excluded_account_labels=(),
            account_level_feasibility_evaluated=False,
            account_level_feasibility_label="Synthetic account scope was not evaluated.",
            caveat_codes=("account_level_feasibility_not_evaluated",),
        ),
        scope_summary_label="Synthetic saved scope.",
        account_level_feasibility_evaluated=False,
        scope_caveat_codes=("account_level_feasibility_not_evaluated",),
    )


def _artifact(public_package: SavedPublicEvidencePackageRead | None) -> SavedReviewArtifactRead:
    return SavedReviewArtifactRead(
        artifact_reference="svrev_eventcarrier1",
        source_kind="trade_review_workspace",
        source_reference="trrev_eventcarrier1",
        status="saved",
        report=SavedReviewReportMetadataRead(
            report_reference="svrev_eventcarrier1",
            title="Synthetic event-carrier review",
            report_type="trade_review",
            status="completed",
            created_at=NOW,
            updated_at=NOW,
        ),
        scope_metadata=_scope_metadata(),
        deterministic_summary=SavedDeterministicReviewSummaryRead(
            supported_flow="covered_call",
            review_flow_label="Covered call",
            symbol_or_underlying="SYNTH",
            review_actionability_status="analysis_only",
            actionability_label="Analysis-only review",
            highest_severity="info",
            report_status="generated",
            broker_snapshot_freshness_label="Synthetic broker snapshot",
            market_quote_freshness_label="Synthetic market quote snapshot",
            caveat_codes=("account_level_feasibility_not_evaluated",),
        ),
        public_evidence=public_package,
        generated_at=NOW,
        saved_at=NOW,
        review_pipeline_label="Synthetic review pipeline",
        limitations=("Synthetic fixture only.",),
        caveat_codes=("account_level_feasibility_not_evaluated",),
    )


def _assert_carrier_fields_are_absent(exc_info: pytest.ExceptionInfo[ValidationError], *values: str) -> None:
    serialized_errors = repr(exc_info.value.errors(include_input=True))
    json_errors = exc_info.value.json(include_input=True)
    for value in values:
        assert value not in str(exc_info.value)
        assert value not in serialized_errors
        assert value not in json_errors


def test_same_date_and_label_retain_distinct_sec_carriers() -> None:
    section = _sec_section(forms=("8-K", "8-K"), dates=("2026-08-01", "2026-08-01"))

    assert len(section.normalized_events) == 2
    assert len({item.carrier_ref for item in section.normalized_events}) == 2
    assert len({item.calculation_slot_ref for item in section.normalized_events}) == 2
    assert {item.event_date for item in section.normalized_events} == {date(2026, 8, 1)}
    assert {item.event_label for item in section.normalized_events} == {"Form 8-K"}


def test_same_fred_snapshot_frozen_into_two_packages_gets_fresh_refs() -> None:
    first = _normalize_fred_economic_awareness_section(_fred_snapshot())
    second = _normalize_fred_economic_awareness_section(_fred_snapshot())

    assert first is not None and second is not None
    assert first.normalized_events[0].carrier_ref != second.normalized_events[0].carrier_ref
    assert first.normalized_events[0].calculation_slot_ref != second.normalized_events[0].calculation_slot_ref


def test_frozen_public_package_round_trip_preserves_carriers_without_reruns() -> None:
    package = _public_package(
        sec_section=_sec_section(),
        economic_section=_normalize_fred_economic_awareness_section(_fred_snapshot()),
    )
    payload = package.model_dump(mode="json")
    restored = SavedPublicEvidencePackageRead.model_validate(json.loads(json.dumps(payload)))

    assert restored.model_dump(mode="json") == payload


def test_historical_package_defaults_empty_and_is_not_backfilled() -> None:
    package = SavedPublicEvidencePackageRead.not_reviewed("SYNTH")
    historical_payload = package.model_dump(mode="python")
    historical_payload.pop("economic_awareness_snapshot", None)
    restored = SavedPublicEvidencePackageRead.model_validate(historical_payload)

    assert restored.public_events_calendar.normalized_events == ()
    assert restored.economic_awareness_snapshot is None


def test_historical_carrier_without_calculation_slot_alias_remains_readable() -> None:
    carrier = SavedNormalizedEventCarrierRead(
        carrier_ref="evcar_" + "a" * 32,
        event_date=date(2026, 8, 1),
        event_label="Historical event",
    )

    assert carrier.calculation_slot_ref is None


def test_duplicate_carriers_across_sec_and_fred_sections_fail_without_echo() -> None:
    carrier = SavedNormalizedEventCarrierRead(
        carrier_ref="evcar_" + "a" * 32,
        event_date=date(2026, 8, 1),
        event_label="Synthetic event",
    )
    sec = _sec_section().model_copy(update={"normalized_events": (carrier,)})
    fred = SavedEvidenceSectionRead(
        section_key="economic_awareness_snapshot",
        section_label="Economic awareness snapshot",
        availability="available",
        summary_label="Synthetic event metadata.",
        detail_labels=("event_name: Synthetic event", "event_date: 2026-08-01"),
        caveat_codes=("fred_economic_awareness_approved",),
        normalized_events=(carrier,),
    )

    with pytest.raises(ValidationError) as exc_info:
        _public_package(sec_section=sec, economic_section=fred)

    _assert_carrier_fields_are_absent(exc_info, carrier.carrier_ref)


def test_malformed_carrier_reference_fails_exact_shape_without_echo() -> None:
    malformed = "evcar_not_a_valid_reference"

    with pytest.raises(ValidationError) as exc_info:
        SavedNormalizedEventCarrierRead(
            carrier_ref=malformed,
            event_date=date(2026, 8, 1),
            event_label="Synthetic event",
        )

    _assert_carrier_fields_are_absent(exc_info, malformed)


def test_malformed_calculation_slot_reference_fails_without_echo() -> None:
    malformed = "evslot_not_a_valid_reference"

    with pytest.raises(ValidationError) as exc_info:
        SavedNormalizedEventCarrierRead(
            carrier_ref="evcar_" + "d" * 32,
            calculation_slot_ref=malformed,
            event_date=date(2026, 8, 1),
            event_label="Synthetic event",
        )

    _assert_carrier_fields_are_absent(exc_info, malformed, "evcar_" + "d" * 32)


def test_duplicate_calculation_slot_references_fail_without_echo() -> None:
    first = SavedNormalizedEventCarrierRead(
        carrier_ref="evcar_" + "e" * 32,
        calculation_slot_ref="evslot_" + "f" * 32,
        event_date=date(2026, 8, 1),
        event_label="First event",
    )
    second = SavedNormalizedEventCarrierRead(
        carrier_ref="evcar_" + "f" * 32,
        calculation_slot_ref="evslot_" + "f" * 32,
        event_date=date(2026, 8, 2),
        event_label="Second event",
    )
    sec = _sec_section().model_copy(update={"normalized_events": (first,)})
    fred = SavedEvidenceSectionRead(
        section_key="economic_awareness_snapshot",
        section_label="Economic awareness snapshot",
        availability="available",
        summary_label="Synthetic event metadata.",
        normalized_events=(second,),
    )

    with pytest.raises(ValidationError) as exc_info:
        _public_package(sec_section=sec, economic_section=fred)

    _assert_carrier_fields_are_absent(
        exc_info,
        first.carrier_ref,
        second.carrier_ref,
        first.calculation_slot_ref,
    )


@pytest.mark.parametrize(
    "unsafe_label",
    (
        "https://example.invalid/event",
        "/archives/filing/index.htm",
        "accession 0000000000-26-000001",
        "api_key secret-value",
        "econ_evt_external_001",
        "evslot_external_001",
    ),
)
def test_unsafe_carrier_labels_fail_without_echo(unsafe_label: str) -> None:
    with pytest.raises(ValidationError) as exc_info:
        SavedNormalizedEventCarrierRead(
            carrier_ref="evcar_" + "b" * 32,
            event_date=date(2026, 8, 1),
            event_label=unsafe_label,
        )

    _assert_carrier_fields_are_absent(exc_info, unsafe_label, "evcar_" + "b" * 32)


@pytest.mark.parametrize(
    ("section_key", "availability"),
    (
        ("public_company_profile", "available"),
        ("economic_awareness_snapshot", "not_reviewed"),
    ),
)
def test_carrier_wrong_section_or_availability_fails_without_serialized_echo(
    section_key: str,
    availability: str,
) -> None:
    carrier_ref = "evcar_" + "c" * 32

    with pytest.raises(ValidationError) as exc_info:
        SavedEvidenceSectionRead(
            section_key=section_key,
            section_label="Synthetic event section",
            availability=availability,
            summary_label="Synthetic event metadata.",
            normalized_events=(
                SavedNormalizedEventCarrierRead(
                    carrier_ref=carrier_ref,
                    event_date=date(2026, 8, 1),
                    event_label="Synthetic event",
                ),
            ),
        )

    _assert_carrier_fields_are_absent(exc_info, carrier_ref)


def test_unrelated_public_package_failure_does_not_echo_carrier() -> None:
    fred = _normalize_fred_economic_awareness_section(_fred_snapshot())
    package = _public_package(sec_section=_sec_section(), economic_section=fred)
    carrier_ref = package.economic_awareness_snapshot.normalized_events[0].carrier_ref
    calculation_slot_ref = package.economic_awareness_snapshot.normalized_events[0].calculation_slot_ref
    payload = package.model_dump(mode="python")
    payload["public_news_snapshot"]["summary_label"] = "You should execute trade"

    with pytest.raises(ValidationError) as exc_info:
        SavedPublicEvidencePackageRead.model_validate(payload)

    _assert_carrier_fields_are_absent(exc_info, carrier_ref, calculation_slot_ref)


def test_unrelated_outer_artifact_failure_does_not_echo_carrier() -> None:
    fred = _normalize_fred_economic_awareness_section(_fred_snapshot())
    artifact = _artifact(_public_package(sec_section=_sec_section(), economic_section=fred))
    carrier_ref = artifact.public_evidence.economic_awareness_snapshot.normalized_events[0].carrier_ref
    calculation_slot_ref = artifact.public_evidence.economic_awareness_snapshot.normalized_events[0].calculation_slot_ref
    payload = artifact.model_dump(mode="python")
    payload["review_pipeline_label"] = "You should execute trade"

    with pytest.raises(ValidationError) as exc_info:
        SavedReviewArtifactRead.model_validate(payload)

    _assert_carrier_fields_are_absent(exc_info, carrier_ref, calculation_slot_ref)


def test_unrelated_derived_package_failure_does_not_echo_carrier() -> None:
    fred = _normalize_fred_economic_awareness_section(_fred_snapshot())
    artifact = _artifact(_public_package(sec_section=_sec_section(), economic_section=fred))
    evidence = SavedEvidencePackageRead.from_saved_review_artifact(artifact)
    carrier_ref = evidence.public_evidence.economic_awareness_snapshot.normalized_events[0].carrier_ref
    calculation_slot_ref = evidence.public_evidence.economic_awareness_snapshot.normalized_events[0].calculation_slot_ref
    payload = evidence.model_dump(mode="python")
    payload["limitations"] = ("You should execute trade",)

    with pytest.raises(ValidationError) as exc_info:
        SavedEvidencePackageRead.model_validate(payload)

    _assert_carrier_fields_are_absent(exc_info, carrier_ref, calculation_slot_ref)


def test_sec_carriers_do_not_copy_filing_reference_or_position() -> None:
    section = _sec_section()
    carrier_ref = section.normalized_events[0].carrier_ref
    calculation_slot_ref = section.normalized_events[0].calculation_slot_ref

    assert carrier_ref.startswith("evcar_")
    assert calculation_slot_ref is not None and calculation_slot_ref.startswith("evslot_")
    assert "filref_recent_001" not in carrier_ref
    assert "filref_recent_001" not in calculation_slot_ref
    assert "2026-08-01" not in carrier_ref
    assert all(fact.fact_key != "carrier_ref" for fact in section.facts)


def test_fred_carriers_do_not_copy_event_reference() -> None:
    snapshot = _fred_snapshot(
        (_fred_record(event_reference="econ_evt_external_001", title="Synthetic release"),)
    )
    section = _normalize_fred_economic_awareness_section(snapshot)

    assert section is not None
    assert section.normalized_events[0].carrier_ref != "econ_evt_external_001"
    assert section.normalized_events[0].calculation_slot_ref is not None
    assert "econ_evt_external_001" not in section.model_dump_json()


def test_reusable_snapshot_cache_content_mints_fresh_refs_per_artifact() -> None:
    snapshot = _fred_snapshot()
    first = build_public_evidence_projection(symbol_or_underlying="SYNTH", economic_calendar_snapshot=snapshot)
    second = build_public_evidence_projection(symbol_or_underlying="SYNTH", economic_calendar_snapshot=snapshot)

    first_section = first.economic_awareness_snapshot
    second_section = second.economic_awareness_snapshot
    assert first_section is not None and second_section is not None
    assert first_section.normalized_events[0].carrier_ref != second_section.normalized_events[0].carrier_ref
    assert first_section.normalized_events[0].calculation_slot_ref != second_section.normalized_events[0].calculation_slot_ref


def test_carriers_are_not_in_role_projection() -> None:
    package = _public_package(
        sec_section=_sec_section(),
        economic_section=_normalize_fred_economic_awareness_section(_fred_snapshot()),
    )
    artifact = _artifact(package)
    evidence = SavedEvidencePackageRead.from_saved_review_artifact(artifact)
    projection = build_public_role_evidence_projection(evidence, role_name="news_analyst")

    assert all(not section.normalized_events for section in projection.sections)
    assert "evcar_" not in projection.model_dump_json()
    assert "evslot_" not in projection.model_dump_json()


def test_missing_carrier_is_not_treated_as_available_event_evidence() -> None:
    legacy_section = SavedEvidenceSectionRead(
        section_key="economic_awareness_snapshot",
        section_label="Economic awareness snapshot",
        availability="not_reviewed",
        detail_labels=("event_name: Legacy event", "event_date: 2026-08-01"),
        caveat_codes=(),
    )
    assert legacy_section.normalized_events == ()
    assert legacy_section.availability == "not_reviewed"


def test_fred_only_normalizer_rejects_absent_non_fred_empty_malformed_and_unsafe_snapshots() -> None:
    assert _normalize_fred_economic_awareness_section(None) is None
    assert _normalize_fred_economic_awareness_section(
        _fred_snapshot(source_label="Synthetic economic calendar fixture")
    ) is None
    assert _normalize_fred_economic_awareness_section(_fred_snapshot(records=())) is None
    assert _normalize_fred_economic_awareness_section(
        _fred_snapshot(records=(_fred_record(event_date="not-a-date"),))
    ) is None
    assert _normalize_fred_economic_awareness_section(
        _fred_snapshot(records=(_fred_record(title="https://example.invalid"),))
    ) is None


def test_only_us_macro_records_inside_the_frozen_window_are_retained() -> None:
    records = (
        _fred_record(event_date="2026-08-01", title="Inside"),
        _fred_record(event_date="2026-09-01", title="Outside"),
        EconomicCalendarEventRecord(
            event_reference="econ_evt_non_us_001",
            event_date_label="2026-08-02",
            event_time_label="Time TBD",
            event_title="Non US event",
            event_type="economic_release",
            importance="low",
            importance_source="app_classified",
            country="GB",
            currency="GBP",
            source_label=FRED_SOURCE_LABEL,
            freshness_label="Synthetic fixture",
            data_mode="provider_reference",
        ),
    )
    section = _normalize_fred_economic_awareness_section(_fred_snapshot(records))

    assert section is not None
    assert section.detail_labels == ("event_name: Inside", "event_date: 2026-08-01")


def test_frozen_bridge_projects_nested_economic_section_to_existing_consumer_field() -> None:
    nested = _normalize_fred_economic_awareness_section(_fred_snapshot())
    package = _public_package(economic_section=nested)

    evidence = SavedEvidencePackageRead.from_saved_review_artifact(_artifact(package))

    assert evidence.economic_awareness_snapshot is not None
    assert evidence.economic_awareness_snapshot.normalized_events == nested.normalized_events


def test_frozen_readback_is_byte_stable_without_any_runtime_rerun(monkeypatch: pytest.MonkeyPatch) -> None:
    nested = _normalize_fred_economic_awareness_section(_fred_snapshot())
    package = _public_package(sec_section=_sec_section(), economic_section=nested)
    artifact = _artifact(package)
    expected_refs = tuple(item.carrier_ref for item in nested.normalized_events)
    expected_calculation_slots = tuple(item.calculation_slot_ref for item in nested.normalized_events)

    def fail(*args: object, **kwargs: object) -> object:
        raise AssertionError("frozen readback attempted a runtime rerun")

    monkeypatch.setattr("app.services.economic_calendar.get_active_economic_calendar_snapshot", fail)
    monkeypatch.setattr(public_evidence, "build_public_evidence_projection", fail)
    monkeypatch.setattr(public_evidence, "_normalize_fred_economic_awareness_section", fail)
    monkeypatch.setattr(public_evidence, "_normalize_sec_recent_filings_section", fail)
    monkeypatch.setattr("app.services.agent_team.tools.calculations._calc_event_window", fail)
    monkeypatch.setattr(agent_team_report_service, "prepare_public_evidence_for_thread", fail)

    restored_artifact = SavedReviewArtifactRead.model_validate(json.loads(artifact.model_dump_json()))
    restored_evidence = SavedEvidencePackageRead.from_saved_review_artifact(restored_artifact)

    assert tuple(item.carrier_ref for item in restored_evidence.economic_awareness_snapshot.normalized_events) == expected_refs
    assert tuple(
        item.calculation_slot_ref for item in restored_evidence.economic_awareness_snapshot.normalized_events
    ) == expected_calculation_slots


def test_absent_nested_economic_section_projects_existing_placeholder() -> None:
    evidence = SavedEvidencePackageRead.from_saved_review_artifact(_artifact(None))

    assert evidence.economic_awareness_snapshot.availability == "not_reviewed"
    assert evidence.economic_awareness_snapshot.normalized_events == ()
    assert evidence.economic_awareness_snapshot.detail_labels == ()


def test_calc_event_window_uses_projected_nested_events_not_placeholder() -> None:
    nested = _normalize_fred_economic_awareness_section(_fred_snapshot())
    evidence = SavedEvidencePackageRead.from_saved_review_artifact(_artifact(_public_package(economic_section=nested)))
    evidence = evidence.model_copy(
        update={
            "economic_awareness_snapshot": SavedEvidenceSectionRead(
                section_key="economic_awareness_snapshot",
                section_label="Economic awareness snapshot",
                availability="not_reviewed",
                summary_label="Economic awareness was not included in this saved source.",
            )
        }
    )
    request = ToolRequest(tool_name="calc_event_window", requesting_role="news_analyst")

    result = _calc_event_window(
        request=request,
        evidence=evidence,
        entry=default_tool_registry()["calc_event_window"],
    )

    assert result.availability == "available"
    assert any(value["fact_key"] == "event_date" for value in result.summary_payload["value_labels"])


def test_calc_event_window_absent_nested_events_does_not_fabricate() -> None:
    evidence = SavedEvidencePackageRead.from_saved_review_artifact(_artifact(None))
    request = ToolRequest(tool_name="calc_event_window", requesting_role="news_analyst")

    result = _calc_event_window(
        request=request,
        evidence=evidence,
        entry=default_tool_registry()["calc_event_window"],
    )

    assert result.availability == "not_available"
    assert "event_window_not_available" in result.caveat_codes


def test_preparation_builder_uses_only_explicit_snapshot_injection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "app.services.economic_calendar.get_active_economic_calendar_snapshot",
        lambda: pytest.fail("normalization must not consult the ambient calendar store"),
    )

    public_evidence = build_public_evidence_projection(
        symbol_or_underlying="SYNTH",
        economic_calendar_snapshot=_fred_snapshot(),
    )

    assert public_evidence.economic_awareness_snapshot is not None


def test_prepare_route_injects_one_active_snapshot_without_service_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _fred_snapshot()
    calls: list[str] = []
    captured: dict[str, object] = {}

    def active_snapshot() -> EconomicCalendarSnapshot:
        calls.append("active_snapshot")
        return snapshot

    def fake_prepare(*args: object, **kwargs: object) -> PublicEvidencePreparationRead:
        captured.update(kwargs)
        return PublicEvidencePreparationRead(
            resolved_instrument_kind="unknown",
            resolution_status="unresolved",
            readiness="not_ready",
            evidence_state="prepared",
            lanes=(
                PublicEvidenceLaneRead(
                    lane_key="instrument_identity",
                    requirement="required",
                    availability="not_available",
                    caveat_codes=("instrument_kind_unresolved",),
                ),
            ),
        )

    monkeypatch.setattr(report_routes.economic_calendar, "get_active_economic_calendar_snapshot", active_snapshot)
    monkeypatch.setattr(agent_team_report_service, "prepare_public_evidence_for_thread", fake_prepare)
    monkeypatch.setattr(report_routes, "_resolve_fmp_eod_history_generation_context", lambda: (None, None))
    monkeypatch.setattr(report_routes, "_resolve_fmp_fundamentals_generation_context", lambda: (None, None))
    monkeypatch.setattr(
        report_routes,
        "_resolve_edgar_report_evidence_generation_context",
        lambda: (None, None, None, None),
    )

    result = report_routes.prepare_report_public_evidence(uuid4(), uuid4(), None)

    assert result.readiness == "not_ready"
    assert calls == ["active_snapshot"]
    assert captured["economic_calendar_snapshot"] is snapshot


def test_carrier_refs_are_not_returned_by_calculation_rows_or_serialized_report_projection() -> None:
    nested = _normalize_fred_economic_awareness_section(_fred_snapshot())
    package = _public_package(economic_section=nested)
    evidence = SavedEvidencePackageRead.from_saved_review_artifact(_artifact(package))
    request = ToolRequest(tool_name="calc_event_window", requesting_role="news_analyst")
    result = _calc_event_window(
        request=request,
        evidence=evidence,
        entry=default_tool_registry()["calc_event_window"],
    )

    assert "evcar_" not in repr(result)
    calculation_slot_ref = nested.normalized_events[0].calculation_slot_ref
    assert calculation_slot_ref is not None and calculation_slot_ref in repr(result)
    assert calculation_slot_ref not in json.dumps(build_public_role_evidence_projection(
        evidence,
        role_name="news_analyst",
    ).model_dump(mode="json"))
    assert "evcar_" not in json.dumps(build_public_role_evidence_projection(
        evidence,
        role_name="news_analyst",
    ).model_dump(mode="json"))


def test_carrier_generation_uses_independent_random_hex_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    tokens = iter(("a" * 32, "b" * 32, "c" * 32, "d" * 32, "e" * 32, "f" * 32))

    def token_hex(number_of_bytes: int) -> str:
        calls.append(number_of_bytes)
        return next(tokens)

    monkeypatch.setattr(public_evidence.secrets, "token_hex", token_hex)
    sec_section = _normalize_sec_recent_filings_section(
        submissions={"filings": {"recent": {"form": ["8-K", "10-Q"], "filingDate": ["2026-08-01", "2026-08-02"]}}},
        policy=EdgarRecentFilingsSourcePolicy(enabled=True),
    )
    fred_section = _normalize_fred_economic_awareness_section(
        _fred_snapshot(
            (
                _fred_record(event_reference="econ_evt_first", event_date="2026-08-01", title="First"),
            )
        )
    )

    assert fred_section is not None
    assert calls == [16, 16, 16, 16, 16, 16]
    assert tuple(item.carrier_ref for item in sec_section.normalized_events) == (
        "evcar_" + "a" * 32,
        "evcar_" + "c" * 32,
    )
    assert tuple(item.calculation_slot_ref for item in sec_section.normalized_events) == (
        "evslot_" + "b" * 32,
        "evslot_" + "d" * 32,
    )
    assert tuple(item.carrier_ref for item in fred_section.normalized_events) == ("evcar_" + "e" * 32,)
    assert tuple(item.calculation_slot_ref for item in fred_section.normalized_events) == ("evslot_" + "f" * 32,)
    assert all(
        item.carrier_ref.removeprefix("evcar_") != item.calculation_slot_ref.removeprefix("evslot_")
        for section in (sec_section, fred_section)
        for item in section.normalized_events
    )
    assert "econ_evt_first" not in fred_section.model_dump_json()
