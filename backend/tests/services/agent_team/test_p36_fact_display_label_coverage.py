"""Every fact key that can reach a reader carries a reviewed display label.

Track 3a hands the model opaque references (C1I1F1) plus a backend-owned label.
The reference protects the PROVENANCE of the digit; the label is the only thing
protecting its DESCRIPTION. A real number under a wrong description reads as
authoritative and is believed, so an unlabeled fact key is a mislabeling defect
even though every provenance gate passes.

Coverage is measured against P36_CALC_SLOT_FACT_KEYS -- the tool's own declared
slot vocabulary, enforced at envelope validation -- and NOT against fixture
emission or the Track 2 binding tables. Both of those under-count:

  declared slot keys      64
  emitted by the fixture  46   (18 declared keys the fixture never exercises)
  Track 2 bound keys      55   (bindings govern the evidence table, not the
                                offered reference set; three declared keys are
                                offerable and never bound)

Measuring coverage off the bindings is how classified_coverage_percent,
computed_ratio_count and quote_vs_latest_completed_close stayed invisible: all
three are declared and offerable, none of them is bound.
"""

from tests.services.agent_team import test_p36_calculation_foundation as foundation

from app.services.agent_team.orchestration import tool_mediated_runner as runner
from app.services.agent_team.tools import ToolRequest, default_tool_registry, execute_tool_request
from app.services.agent_team.tools.envelopes import (
    P36_CALC_SLOT_FACT_KEYS,
    P36_CALC_TOOL_CONTRACT_VERSION_V2,
)
from app.services.reports.display_labels import (
    FACT_DISPLAY_LABELS,
    UNKNOWN_DISPLAY_LABEL,
    _looks_like_internal_token,
    display_label_for_code,
)


def _declared_slot_fact_keys() -> frozenset[str]:
    return frozenset(key for keys in P36_CALC_SLOT_FACT_KEYS.values() for key in keys)


def _track2_bound_fact_keys() -> frozenset[str]:
    return frozenset(
        key
        for binding in runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS.values()
        for key in binding.fact_keys
    )


def _role_tool_pairs() -> tuple[tuple[str, str], ...]:
    pairs = [("risk_management_agent", tool) for tool in runner.P36_RISK_CALC_TOOL_IDS.values()]
    pairs.extend(
        (role_name, tool)
        for role_name, tool_ids in runner.P36_PUBLIC_ROLE_CALC_TOOL_IDS.items()
        for tool in tool_ids.values()
    )
    return tuple(pairs)


def test_every_offerable_calculation_fact_key_has_a_reviewed_label() -> None:
    """The offerable set is the declared slot vocabulary, and it must be fully labeled."""

    unlabeled = sorted(key for key in _declared_slot_fact_keys() if key not in FACT_DISPLAY_LABELS)
    assert not unlabeled, f"declared calculation fact keys with no reviewed display label: {unlabeled}"


def test_every_track2_bound_fact_key_has_a_reviewed_label() -> None:
    """The evidence table renders bound keys and is the reader's check on wrong prose."""

    unlabeled = sorted(key for key in _track2_bound_fact_keys() if key not in FACT_DISPLAY_LABELS)
    assert not unlabeled, f"Track 2 bound fact keys with no reviewed display label: {unlabeled}"


def test_emitted_fact_keys_stay_inside_the_declared_vocabulary() -> None:
    """Declaration is only a safe coverage basis while emission cannot escape it.

    Envelope validation rejects an undeclared v2 fact_key, so this asserts the
    property the coverage basis rests on rather than re-deriving it.
    """

    evidence = foundation._public_calculation_evidence(include_eod=True)
    registry = default_tool_registry()
    declared = _declared_slot_fact_keys()

    for role_name, tool in _role_tool_pairs():
        result = execute_tool_request(
            ToolRequest(tool_name=tool, requesting_role=role_name),
            evidence=evidence,
            registry=registry,
            contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
        )
        emitted = {
            row["fact_key"]
            for row in result.summary_payload.get("value_labels") or ()
            if isinstance(row, dict) and isinstance(row.get("fact_key"), str)
        }
        assert emitted <= declared, f"{role_name}/{tool} emitted undeclared fact keys: {sorted(emitted - declared)}"
        assert emitted <= set(P36_CALC_SLOT_FACT_KEYS[tool]), f"{tool} emitted another tool's fact keys"


def test_an_unlabeled_fact_key_degrades_to_unknown_rather_than_leaking_its_token() -> None:
    """display_label_for_code returns the RAW token for anything that does not
    match the internal-token shape, so a key such as sma50_usd -- digits glued to
    letters -- would hand the model its own fact key in readable form if it ever
    lost its entry. Every declared and bound key must sit on the side of that
    heuristic where a missing entry fails visibly instead.
    """

    assert not _looks_like_internal_token("sma50_usd"), "heuristic changed; the raw-token branch moved"

    leaky = sorted(key for key in _declared_slot_fact_keys() | _track2_bound_fact_keys() if not _looks_like_internal_token(key))
    assert not leaky, f"these fact keys would pass through as raw tokens if unlabeled: {leaky}"


def test_the_three_previously_unlabeled_keys_resolve_to_reviewed_text() -> None:
    """These are the gaps the declared-vocabulary sweep found. Named so a future
    regression points at the sweep basis rather than at an anonymous count.
    """

    for fact_key in ("classified_coverage_percent", "computed_ratio_count", "quote_vs_latest_completed_close"):
        label = display_label_for_code(fact_key)
        assert label != UNKNOWN_DISPLAY_LABEL, f"{fact_key} lost its reviewed label"
        assert label != fact_key, f"{fact_key} resolved to its own token"
