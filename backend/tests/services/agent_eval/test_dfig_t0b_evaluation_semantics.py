"""DFIG-T0B: evidence availability belongs to the producer, not every consumer.

Freezing the deterministic prefix made unavailable calculation results visible to
artifact evaluation. That reachability changed what the checks SAW; it must not
change what a gap or a private value MEANS.

The defect this pins: calc_option_structure lists trade_intent_summary among its
inputs. When the calculation could not run, every reference it consumed was marked
unavailable -- so a section that four separate producers supplied, and that the
report correctly cited, was reported as an uncited gap. "An input of something that
failed" and "this evidence section is missing" are different claims.
"""

from __future__ import annotations

import pytest

from app.services.agent_eval import tool_mediated_checks as checks


def _artifact(results: tuple[dict[str, object], ...]) -> object:
    class _Result:
        def __init__(self, payload: dict[str, object]) -> None:
            self.tool_name = payload["tool_name"]
            self.availability = payload["availability"]
            self.evidence_refs = tuple(payload.get("evidence_refs", ()))
            self.summary_payload = dict(payload.get("summary_payload", {}))

    class _Artifact:
        tool_results = tuple(_Result(item) for item in results)
        warning_codes: tuple[str, ...] = ()

    class _Summary:
        tool_run_artifact = _Artifact()
        role_summaries: tuple[object, ...] = ()

    return _Summary()


def test_an_unavailable_consumer_does_not_make_its_inputs_unavailable() -> None:
    """The required regression: an available producer keeps the reference citable."""

    summary = _artifact(
        (
            {"tool_name": "calc_option_structure", "availability": "not_available",
             "evidence_refs": ("trade_intent_summary", "options_exposure_summary")},
            {"tool_name": "trade_intent_summary", "availability": "available",
             "evidence_refs": ("trade_intent_summary",)},
        )
    )

    assert "trade_intent_summary" not in checks._artifact_unavailable_refs(summary)


def test_an_unavailable_producer_does_mark_its_own_reference() -> None:
    summary = _artifact(
        (
            {"tool_name": "trade_intent_summary", "availability": "not_available",
             "evidence_refs": ("trade_intent_summary",)},
        )
    )

    assert "trade_intent_summary" in checks._artifact_unavailable_refs(summary)


def test_an_explicit_gap_declaration_still_marks_the_reference() -> None:
    """Route two of the contract rule, independent of producer ownership."""

    summary = _artifact(
        (
            {"tool_name": "calc_option_structure", "availability": "available",
             "evidence_refs": (),
             "summary_payload": {"unavailable_evidence_refs": ["public_news_snapshot"]}},
        )
    )

    assert "public_news_snapshot" in checks._artifact_unavailable_refs(summary)


def test_a_reference_with_no_producer_is_unproduced_not_unavailable() -> None:
    """Kept as a distinct state on purpose. One label for "the calculation could
    not run" and "this section is a gap" is what produced the original defect.
    """

    summary = _artifact(
        (
            {"tool_name": "calc_scenario_exposure", "availability": "not_available",
             "evidence_refs": ("liquidity_collateral_caveats",)},
        )
    )

    assert "liquidity_collateral_caveats" not in checks._artifact_unavailable_refs(summary)


def test_calculation_tools_are_never_producers() -> None:
    assert not any(name.startswith("calc_") for name in checks._REVIEWED_EVIDENCE_PRODUCERS)
    # The inspector reads references; it does not supply them.
    assert "evidence_gap_inspector" not in checks._REVIEWED_EVIDENCE_PRODUCERS


# --- 3.2.2 closed-vocabulary privacy exemptions ------------------------------


@pytest.mark.parametrize(
    ("path", "value"),
    (
        (".tool_name", "calc_cash_impact"),
        (".summary_payload.calc_name", "calc_cash_impact"),
        (".summary_payload.method_label", "Frozen cash-row impact parser"),
    ),
)
def test_a_declared_path_holding_its_closed_vocabulary_is_exempt(path: str, value: str) -> None:
    payload = {"tool_name": value} if path == ".tool_name" else {"summary_payload": {path.split(".")[-1]: value}}

    assert checks._closed_vocabulary_exempt(path.lstrip("."), payload) or checks._closed_vocabulary_exempt(path, payload)


def test_the_same_token_off_its_vocabulary_is_not_exempt() -> None:
    """The PATH is not enough -- the value must be in the closed set."""

    payload = {"tool_name": "cash sweep from the client account"}

    assert not checks._closed_vocabulary_exempt("tool_name", payload)


@pytest.mark.parametrize("field", ("value", "value_label"))
def test_value_carriers_are_never_exempt(field: str) -> None:
    """The digit and its free-form text stay scanned even though the fields around
    them are closed. Same digit-versus-description line as the rest of this work.
    """

    payload = {"summary_payload": {"value_labels": [{field: "cash 12,340.00"}]}}
    path = f"summary_payload.value_labels[0].{field}"

    assert not checks._closed_vocabulary_exempt(path, payload)


def test_free_form_and_unknown_paths_stay_scanned() -> None:
    for path in ("final_synthesis_markdown", "summary_payload.source_label", "role_summaries[0].summary_markdown"):
        assert not checks._closed_vocabulary_exempt(path, {"anything": "cash"})
