"""A multi-instance fact is labeled per instance, never per fact key.

Three tools emit the same fact several times in one result -- every macro series,
every filing in the window, every freshness inventory item -- separated only by
the slot_id discriminator. display_label_for_code keys on fact_key alone, so all
three macro series arrive as three identical "macro current value" labels. The
digit is real and its provenance is intact; only the description is wrong. That is
the failure the reference grammar does not touch, and it survives an opaque
reference untouched.

It is also the sharpest instance of the positional-identity class: unlike the
earlier four, the discriminator EXISTS. It is withheld from the model for opacity,
so the information that would disambiguate reaches neither the model nor the
reader -- the evidence table renders through the same fact_key-only lookup
(deterministic_standalone.py:210) and cannot distinguish them either.
"""

import pytest

from tests.services.agent_team import test_p36_calculation_foundation as foundation

from app.services.agent_team.auditing.live_report_gates import (
    p36_offerable_fact_rows,
    prompt_fact_labels_for_tool_result,
)
from app.services.agent_team.tools import ToolRequest, default_tool_registry, execute_tool_request
from app.services.agent_team.tools.envelopes import (
    P36_CALC_MULTI_INSTANCE_SLOT_FACT_KEYS,
    P36_CALC_SLOT_FACT_KEYS,
    P36_CALC_TOOL_CONTRACT_VERSION_V1,
    P36_CALC_TOOL_CONTRACT_VERSION_V2,
)
from app.services.reports.display_labels import (
    INTERNAL_DISPLAY_TOKEN_RE,
    UNKNOWN_DISPLAY_LABEL,
    P36_CALC_INSTANCE_DESCRIPTOR_FACT_KEYS,
    P36_CALC_INSTANCE_ORDER_FACT_KEYS,
    p36_instance_display_labels,
)


def _row(fact_key: str, value: str, discriminator: str | None = None) -> dict[str, str]:
    slot_id = fact_key if discriminator is None else f"{fact_key}__{discriminator}"
    return {"slot_id": slot_id, "fact_key": fact_key, "value_label": value}


def _live_fact_labels(role_name: str, tool: str) -> tuple[dict[str, str], ...]:
    result = execute_tool_request(
        ToolRequest(tool_name=tool, requesting_role=role_name),
        evidence=foundation._public_calculation_evidence(include_eod=True),
        registry=default_tool_registry(),
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )
    return prompt_fact_labels_for_tool_result(result)


def test_every_multi_instance_tool_declares_a_descriptor() -> None:
    """A tool that can emit two of a fact must own the value that tells them apart."""

    assert set(P36_CALC_INSTANCE_DESCRIPTOR_FACT_KEYS) == set(P36_CALC_MULTI_INSTANCE_SLOT_FACT_KEYS)
    for tool, descriptor in P36_CALC_INSTANCE_DESCRIPTOR_FACT_KEYS.items():
        assert descriptor in P36_CALC_SLOT_FACT_KEYS[tool], f"{tool} descriptor is not one of its declared slots"
        assert descriptor in P36_CALC_MULTI_INSTANCE_SLOT_FACT_KEYS[tool], (
            f"{tool} descriptor is single-instance and cannot separate instances"
        )


def test_two_series_never_share_a_display_label() -> None:
    """Claude G's case: three macro series, three identical labels, model guesses CPI."""

    rows = [
        _row("macro_series_label", "CPI", "cpi"),
        _row("macro_current_value", "2.4", "cpi"),
        _row("macro_series_label", "Unemployment rate", "unrate"),
        _row("macro_current_value", "4.1", "unrate"),
    ]
    labels = p36_instance_display_labels("calc_macro_series_change", rows)

    current_value_labels = [labels[row["slot_id"]] for row in rows if row["fact_key"] == "macro_current_value"]
    assert len(set(current_value_labels)) == 2, f"instances collapsed to one label: {current_value_labels}"
    assert labels["macro_current_value__cpi"] == "macro current value (CPI)"
    assert labels["macro_current_value__unrate"] == "macro current value (Unemployment rate)"


def test_identical_descriptor_values_get_a_stable_ordinal() -> None:
    """Two 8-K filings in one window: the labels stay true but stop being unique."""

    rows = [
        _row("event_name", "8-K", "evslot_" + "b" * 32),
        _row("event_date", "2026-05-29", "evslot_" + "b" * 32),
        _row("event_name", "8-K", "evslot_" + "a" * 32),
        _row("event_date", "2026-06-02", "evslot_" + "a" * 32),
    ]
    labels = p36_instance_display_labels("calc_event_window", rows)

    date_labels = [labels[row["slot_id"]] for row in rows if row["fact_key"] == "event_date"]
    assert len(set(date_labels)) == 2, f"same-named instances collapsed: {date_labels}"
    # Ordinal follows sorted discriminator order, so it is stable for one result
    # rather than dependent on emission order.
    assert labels["event_date__evslot_" + "a" * 32] == "event date (8-K #1)"
    assert labels["event_date__evslot_" + "b" * 32] == "event date (8-K #2)"


def test_a_group_without_its_descriptor_fails_closed() -> None:
    """No descriptor means no honest description, so the row is dropped, not guessed."""

    rows = [_row("macro_current_value", "2.4", "cpi")]
    assert p36_instance_display_labels("calc_macro_series_change", rows) == {}


def test_an_unreviewed_fact_key_fails_closed() -> None:
    rows = [_row("event_name", "8-K", "evslot_" + "a" * 32), _row("not_a_reviewed_fact", "x", "evslot_" + "a" * 32)]
    labels = p36_instance_display_labels("calc_event_window", rows)
    assert "not_a_reviewed_fact__evslot_" + "a" * 32 not in labels


def test_single_instance_rows_keep_their_plain_label() -> None:
    """Only the ambiguous facts are qualified; the rest must not gain noise."""

    rows = [
        _row("dominant_limitation", "market quote freshness is the oldest input"),
        _row("freshness_inventory_item", "Public market context", "public_market_context"),
    ]
    labels = p36_instance_display_labels("calc_freshness_inventory", rows)
    assert labels["dominant_limitation"] == "dominant limitation"
    assert labels["freshness_inventory_item__public_market_context"] == (
        "freshness inventory item (Public market context)"
    )


@pytest.mark.parametrize(
    ("role_name", "tool"),
    (("news_analyst", "calc_event_window"), ("risk_management_agent", "calc_freshness_inventory")),
)
def test_live_emission_labels_every_instance_distinctly(role_name: str, tool: str) -> None:
    """The invariant on real rows: two slots of one fact never share a label."""

    fact_labels = _live_fact_labels(role_name, tool)
    multi_instance = P36_CALC_MULTI_INSTANCE_SLOT_FACT_KEYS[tool]

    by_fact_key: dict[str, list[str]] = {}
    for row in fact_labels:
        if not row.get("slot_id") or row["fact_key"] not in multi_instance:
            continue
        assert "display_label" in row, f"{row['fact_key']} lost its label on the live path"
        by_fact_key.setdefault(row["fact_key"], []).append(row["display_label"])

    assert by_fact_key, f"{tool} emitted no multi-instance rows; the fixture no longer covers this"
    for fact_key, labels in by_fact_key.items():
        assert len(set(labels)) == len(labels), f"{fact_key} instances share a display label: {labels}"


def test_composed_labels_carry_no_internal_token() -> None:
    """The qualifier is a reader-safe VALUE. Composing must not smuggle a fact key
    or slot discriminator into text the model and the reader both see.
    """

    for role_name, tool in (("news_analyst", "calc_event_window"), ("risk_management_agent", "calc_freshness_inventory")):
        for row in _live_fact_labels(role_name, tool):
            label = row.get("display_label")
            if not label:
                continue
            assert INTERNAL_DISPLAY_TOKEN_RE.search(label) is None, f"{label!r} carries an internal token"
            assert "evslot_" not in label and "__" not in label


def test_a_synthetic_projection_key_is_never_offerable() -> None:
    """calculation_as_of_label_N is added with no slot_id, so it took the
    not-a-slot branch and carried the UNKNOWN placeholder as its description --
    present, not absent. Part 4 is what makes the projection model-facing, and the
    obvious wiring reuses it, which would hand the model a placeholder description
    attached to a real date.

    Excluded by CONSTRUCTION rather than by name: the _N family is unbounded, so a
    prefix denylist would miss the next synthetic key.
    """

    fact_labels = _live_fact_labels("risk_management_agent", "calc_freshness_inventory")
    synthetic = [row for row in fact_labels if row["fact_key"].startswith("calculation_as_of_label_")]
    assert synthetic, "fixture no longer emits the synthetic as-of keys; this guard is now vacuous"

    for row in synthetic:
        assert "display_label" not in row, f"{row['fact_key']} carries a placeholder description"
        assert "slot_id" not in row

    offerable = p36_offerable_fact_rows(fact_labels)
    assert offerable, "no offerable rows at all; the rule is over-selecting"
    for row in offerable:
        assert not row["fact_key"].startswith("calculation_as_of_label_")


@pytest.mark.parametrize(
    ("role_name", "tool"),
    (("news_analyst", "calc_event_window"), ("risk_management_agent", "calc_freshness_inventory")),
)
def test_offerable_rows_are_declared_slots_carrying_a_description(role_name: str, tool: str) -> None:
    fact_labels = _live_fact_labels(role_name, tool)
    offerable = p36_offerable_fact_rows(fact_labels)

    assert offerable
    for row in offerable:
        assert row["slot_id"], "an offerable row must carry its declared slot"
        assert row["display_label"], "an offerable row must carry a description the backend stands behind"
        assert row["fact_key"] in P36_CALC_SLOT_FACT_KEYS[tool]

    # Every synthetic key the projection adds is outside the declared vocabulary,
    # so the structural rule and the declared vocabulary agree without either
    # naming the other.
    excluded = {row["fact_key"] for row in fact_labels} - {row["fact_key"] for row in offerable}
    assert excluded, "nothing was excluded; the fixture no longer exercises synthetic keys"
    assert not excluded & set(P36_CALC_SLOT_FACT_KEYS[tool])


def test_the_ordinal_asserts_distinctness_and_not_order() -> None:
    """Sorted-discriminator order is arbitrary BY DESIGN so nothing can build
    chronology or rank on "#1"/"#2". Naming an order fact key is the documented
    opt-in to reader-meaningful order, and it is Claude H's call, not the
    renderer's -- so the map ships empty.
    """

    assert P36_CALC_INSTANCE_ORDER_FACT_KEYS == {}, (
        "an order source was populated; the ordinal now asserts order and the "
        "contract wording must say so"
    )

    early, late = "evslot_" + "f" * 32, "evslot_" + "a" * 32
    rows = [
        _row("event_name", "8-K", early),
        _row("event_date", "2026-01-04", early),
        _row("event_name", "8-K", late),
        _row("event_date", "2026-09-30", late),
    ]
    labels = p36_instance_display_labels("calc_event_window", rows)

    # The EARLIER date sorts second here. That is the point: the ordinal follows
    # slot identity, not the calendar, so a reader who infers chronology is wrong
    # and the contract must not let them.
    assert labels[f"event_date__{late}"] == "event date (8-K #1)"
    assert labels[f"event_date__{early}"] == "event date (8-K #2)"


def test_v2_never_carries_the_unknown_placeholder_and_v1_still_does() -> None:
    """The placeholder survives on v1, and that asymmetry is deliberate.

    v1 rows carry no slot_id, so p36_offerable_fact_rows rejects every one of them
    and the part 4 leak cannot occur through v1 -- the v1 precondition already
    blocks Track 3a there outright. Changing v1 projection text would move prompt
    bytes on the currently active lane, which belongs with the prompt version bump.
    Pinned here so the asymmetry is a recorded decision rather than an oversight.
    """

    request = ToolRequest(tool_name="calc_freshness_inventory", requesting_role="risk_management_agent")
    evidence = foundation._public_calculation_evidence(include_eod=True)
    registry = default_tool_registry()

    v2_rows = prompt_fact_labels_for_tool_result(
        execute_tool_request(request, evidence=evidence, registry=registry, contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2)
    )
    v1_rows = prompt_fact_labels_for_tool_result(
        execute_tool_request(request, evidence=evidence, registry=registry, contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V1)
    )

    assert not any(row.get("display_label") == UNKNOWN_DISPLAY_LABEL for row in v2_rows)
    assert any(row.get("display_label") == UNKNOWN_DISPLAY_LABEL for row in v1_rows), (
        "v1 stopped carrying the placeholder; if that was intended, the prompt "
        "version bump and byte parity must be re-established with it"
    )
    assert p36_offerable_fact_rows(v1_rows) == (), "a v1 row became offerable without a declared slot"
