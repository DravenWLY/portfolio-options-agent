"""N4 fact-reference response contract (PHASE_36_T7_N4_FACT_REFERENCE_RESPONSE_CONTRACT).

Every test names the contract section 8 proof it discharges.

The property under test throughout: the reference protects the PROVENANCE of a
figure, and the backend-owned display label is the only thing protecting its
DESCRIPTION. A real digit under a guessed description passes every provenance
gate we have and is believed by the reader, so the contract makes an
undescribable fact an unofferable one and withholds the whole note rather than
compose from a reference it cannot stand behind.
"""

from __future__ import annotations

import dataclasses
import json

import pytest

from tests.services.agent_team import test_p36_calculation_foundation as foundation

from app.schemas.reports import SavedToolMediatedRoleFindingSetRead
from app.services.agent_team.auditing.analyst_note import (
    FACT_CONTRACT_CAUSES,
    AnalystAtom,
    parse_analyst_note,
    parse_analyst_note_diagnostic,
)
from app.services.agent_team.auditing.live_report_gates import (
    p36_offerable_fact_rows,
    prompt_fact_labels_for_tool_result,
)
from app.services.agent_team.auditing.v3_value_gates import P36_ROLE_PROMPT_VERSION
from app.services.agent_team.orchestration import tool_mediated_runner as runner
from app.services.agent_team.orchestration.p36_public_prompts import P36_PUBLIC_SYSTEM_PROMPTS
from app.services.agent_team.orchestration.p36_risk_prompt import P36_RISK_SYSTEM_PROMPT
from app.services.agent_team.tools import ToolRequest, default_tool_registry, execute_tool_request
from app.services.agent_team.tools.envelopes import (
    P36_CALC_TOOL_CONTRACT_VERSION_V1,
    P36_CALC_TOOL_CONTRACT_VERSION_V2,
)

RISK_ROLE = "risk_management_agent"
RISK_CALC_TOOLS = (
    "calc_exposure_delta",
    "calc_concentration_metrics",
    "calc_cash_impact",
    "calc_freshness_inventory",
)
PROHIBITED_INTERNAL_FIELDS = (
    "fact_key",
    "slot_id",
    "carrier_ref",
    "calculation_slot_ref",
    "invocation_args",
    "tool_name",
)


def _risk_results(version: str = P36_CALC_TOOL_CONTRACT_VERSION_V2) -> tuple:
    evidence = foundation._public_calculation_evidence(include_eod=True)
    registry = default_tool_registry()
    return tuple(
        execute_tool_request(
            ToolRequest(tool_name=tool, requesting_role=RISK_ROLE),
            evidence=evidence,
            registry=registry,
            contract_version=version,
        )
        for tool in RISK_CALC_TOOLS
    )


def _offered(results=None) -> dict[str, runner.N4OfferedFact]:
    results = results if results is not None else _risk_results()
    return runner.n4_offered_facts(RISK_ROLE, results, runner.n4_role_request_alias_registry(results))


def _atom(function: str, references: tuple[str, ...] = (), text: str | None = None) -> AnalystAtom:
    return AnalystAtom(
        function=function,
        claim_type="evidential",
        text=text or foundation._k3_clause(25),
        fact_references=references,
    )


def _reference_for(function: str, offered: dict[str, runner.N4OfferedFact]) -> str:
    """An offered reference the given risk function is authorized to cite."""

    binding = runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS[(RISK_ROLE, function)]
    for value_ref, fact in sorted(offered.items()):
        if fact.tool_name == binding.tool_name and fact.fact_key in binding.fact_keys:
            return value_ref
    raise AssertionError(f"no offered reference is authorized for {function}; fixture no longer covers this")


# --- 1-3: parsing -----------------------------------------------------------


def test_atom_without_references_is_byte_compatible_with_the_three_key_parser() -> None:
    """Contract 8.1."""

    payload = {"atoms": [{"function": "scope_coverage", "claim_type": "evidential", "text": "A statement."}]}
    note = parse_analyst_note(json.dumps(payload))

    assert note is not None
    atom = note.atoms[0]
    assert (atom.function, atom.claim_type, atom.text) == ("scope_coverage", "evidential", "A statement.")
    assert atom.fact_references == ()
    # Omission, not an empty list, is how "no offered fact" is said.
    assert "fact_references" not in payload["atoms"][0]


@pytest.mark.parametrize("references", (["C1I1F1"], ["C1I1F1", "C2I1F3"]))
def test_offered_references_parse_as_immutable_atom_metadata(references: list[str]) -> None:
    """Contract 8.2. Metadata, and outside text: the prose is untouched."""

    payload = {
        "atoms": [
            {
                "function": "scope_coverage",
                "claim_type": "evidential",
                "text": "A statement.",
                "fact_references": references,
            }
        ]
    }
    note = parse_analyst_note(json.dumps(payload))

    assert note is not None
    atom = note.atoms[0]
    assert atom.fact_references == tuple(references)
    assert all(reference not in atom.text for reference in references)
    with pytest.raises(dataclasses.FrozenInstanceError):
        atom.fact_references = ()  # type: ignore[misc]


@pytest.mark.parametrize(
    ("name", "value", "expected_cause"),
    (
        ("null", None, "malformed"),
        ("empty", [], "malformed"),
        ("scalar", "C1I1F1", "malformed"),
        ("nested", [{"value_ref": "C1I1F1"}], "malformed"),
        ("non_string", [1], "malformed"),
        ("blank", ["  "], "malformed"),
        ("duplicate", ["C1I1F1", "C1I1F1"], "duplicate_within_atom"),
    ),
)
def test_invalid_reference_forms_fail_closed_with_their_cause(name: str, value: object, expected_cause: str) -> None:
    """Contract 8.3. Each shape gets the cause that describes it, because 7.1
    requires an ATTRIBUTED cause and a single generic code would make the frozen
    record say only that something failed.
    """

    payload = {
        "atoms": [
            {
                "function": "scope_coverage",
                "claim_type": "evidential",
                "text": "A statement.",
                "fact_references": value,
            }
        ]
    }
    result = parse_analyst_note_diagnostic(json.dumps(payload))

    assert result.note is None, name
    assert result.failure_code == "note_fact_contract", name
    assert result.fact_contract_cause == expected_cause, name


def test_an_unknown_atom_key_is_rejected_not_discarded() -> None:
    """Contract 8.3. Once an atom can carry metadata that authorizes a backend
    figure, silently dropping a key the model sent means composing from an atom
    nobody validated.
    """

    payload = {
        "atoms": [
            {
                "function": "scope_coverage",
                "claim_type": "evidential",
                "text": "A statement.",
                "why_it_matters": "smuggled",
            }
        ]
    }
    assert parse_analyst_note(json.dumps(payload)) is None


def test_the_same_reference_may_support_two_redundant_atoms() -> None:
    """Contract 2. N4 redundancy produces two independently validated statements
    that may rest on one fact; only duplication INSIDE one atom is forbidden.
    """

    payload = {
        "atoms": [
            {"function": "scope_coverage", "claim_type": "evidential", "text": "One.", "fact_references": ["C1I1F1"]},
            {"function": "scope_coverage", "claim_type": "evidential", "text": "Two.", "fact_references": ["C1I1F1"]},
        ]
    }
    note = parse_analyst_note(json.dumps(payload))

    assert note is not None
    assert [atom.fact_references for atom in note.atoms] == [("C1I1F1",), ("C1I1F1",)]


# --- 4-7: authorization and resolution --------------------------------------


@pytest.mark.parametrize("reference", ("not-a-reference", "C0I1F1", "C16I1F1", "C1I0F1", "c1i1f1", "C1I1F1 "))
def test_a_malformed_reference_is_rejected_by_shape(reference: str) -> None:
    """Contract 8.4."""

    facts, cause = runner.n4_authorized_atom_facts(RISK_ROLE, _atom("scope_coverage", (reference,)), _offered())

    assert facts is None
    assert cause == "malformed"


def test_a_well_formed_but_unoffered_reference_is_unknown() -> None:
    """Contract 8.4. Well-formed is not offered; the registry is the authority."""

    offered = _offered()
    unoffered = next(f"C{index}I1F1" for index in range(1, 16) if f"C{index}I1F1" not in offered)
    facts, cause = runner.n4_authorized_atom_facts(RISK_ROLE, _atom("scope_coverage", (unoffered,)), offered)

    assert facts is None
    assert cause == "unknown"


def test_a_reference_offered_to_the_role_but_not_to_this_function_is_unauthorized() -> None:
    """Contract 8.5. Role-level offer is not atom-level authorization."""

    offered = _offered()
    scope_reference = _reference_for("scope_coverage", offered)
    scope_binding = runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS[(RISK_ROLE, "scope_coverage")]
    other_function = next(
        function
        for (role, function), binding in runner._N4_ROLE_FUNCTION_EVIDENCE_BINDINGS.items()
        if role == RISK_ROLE and binding.tool_name != scope_binding.tool_name
    )
    facts, cause = runner.n4_authorized_atom_facts(RISK_ROLE, _atom(other_function, (scope_reference,)), offered)

    assert facts is None
    assert cause == "unauthorized"


def test_a_cross_role_reference_cannot_resolve() -> None:
    """Contract 8.6. Resolution may never reach another role's result."""

    offered = _offered()
    reference = _reference_for("scope_coverage", offered)
    foreign = {reference: dataclasses.replace(offered[reference], role_name="technical_analyst")}
    facts, cause = runner.n4_authorized_atom_facts(RISK_ROLE, _atom("scope_coverage", (reference,)), foreign)

    assert facts is None
    assert cause == "unauthorized"


def test_zero_match_reverse_resolution_is_unavailable_after_offer() -> None:
    """Contract 8.7. Offered, then gone from the frozen results."""

    results = _risk_results()
    offered = _offered(results)
    fact = offered[_reference_for("scope_coverage", offered)]
    survivors = tuple(result for result in results if result.tool_name != fact.tool_name)

    assert runner.n4_reference_availability_cause((fact,), survivors) == "unavailable_after_offer"


def test_multi_match_reverse_resolution_is_multiply_resolved() -> None:
    """Contract 8.7. Two live instances of one slot cannot be told apart."""

    results = _risk_results()
    offered = _offered(results)
    fact = offered[_reference_for("scope_coverage", offered)]
    duplicated = tuple(result for result in results if result.tool_name == fact.tool_name) * 2

    assert runner.n4_reference_availability_cause((fact,), duplicated) == "multiply_resolved"


def test_a_changed_value_after_offer_fails_closed() -> None:
    """Contract 8.7. The offer is re-read, never trusted."""

    results = _risk_results()
    offered = _offered(results)
    fact = offered[_reference_for("scope_coverage", offered)]
    drifted = dataclasses.replace(fact, value="999.99 percent")

    assert runner.n4_reference_availability_cause((drifted,), results) == "unavailable_after_offer"


def test_an_accepted_reference_resolves_to_exactly_one_live_fact() -> None:
    """Contract 8.7, positive case: the happy path is reachable."""

    results = _risk_results()
    offered = _offered(results)
    reference = _reference_for("scope_coverage", offered)
    facts, cause = runner.n4_authorized_atom_facts(RISK_ROLE, _atom("scope_coverage", (reference,)), offered)

    assert cause is None
    assert facts is not None and len(facts) == 1
    assert runner.n4_reference_availability_cause(facts, results) is None


# --- 8-12: the offered envelope ---------------------------------------------


def test_a_row_without_a_display_label_is_absent_rather_than_offered_unlabelled() -> None:
    """Contract 8.8. The load-bearing rule: an undescribable fact is not offered."""

    results = _risk_results()
    for result in results:
        rows = prompt_fact_labels_for_tool_result(result)
        unlabelled = [row for row in rows if row.get("slot_id") and not row.get("display_label")]
        for row in unlabelled:
            assert row not in p36_offerable_fact_rows(rows)

    for fact in _offered(results).values():
        assert fact.display_label.strip()
        assert fact.value.strip()


def test_the_model_facing_row_carries_exactly_three_keys_and_no_internal_identity() -> None:
    """Contract 8.12."""

    results = _risk_results()
    registry = runner.n4_role_request_alias_registry(results)
    for result in results:
        envelope = runner._p36_calculation_prompt_envelope(result, registry)
        for row in envelope["values"]:
            assert set(row) == {"value_ref", "display_label", "value"}
            serialized = json.dumps(row)
            for field in PROHIBITED_INTERNAL_FIELDS:
                assert field not in serialized
            assert "evslot_" not in serialized
            assert result.tool_name not in serialized


def test_the_same_registry_builds_the_offer_under_reordered_results_and_rows() -> None:
    """Contract 8.13. Allocation is over sorted identities and sorted slots, so
    reordering the inputs cannot change which fact a reference names.
    """

    results = _risk_results()
    reordered = tuple(reversed(results))

    assert {ref: fact.slot_id for ref, fact in _offered(results).items()} == {
        ref: fact.slot_id for ref, fact in _offered(reordered).items()
    }


# --- 14-17, 20: composition and totality ------------------------------------


def _accepted_risk_atoms(offered: dict[str, runner.N4OfferedFact]) -> tuple[AnalystAtom, ...]:
    atoms = list(foundation._n4_atoms_for_role(RISK_ROLE, 13))
    reference = _reference_for("scope_coverage", offered)
    for index, atom in enumerate(atoms):
        if atom.function == "scope_coverage":
            atoms[index] = dataclasses.replace(atom, fact_references=(reference,))
            break
    return tuple(atoms)


def test_each_accepted_reference_is_consumed_exactly_once() -> None:
    """Contract 8.14."""

    results = _risk_results()
    offered = _offered(results)
    atoms = _accepted_risk_atoms(offered)
    resolved, cause = runner.n4_validate_atom_fact_contract(RISK_ROLE, atoms, results, offered)

    assert cause is None
    markdown = runner._compose_n4_analyst_section(RISK_ROLE, atoms, results)
    assert runner.n4_fact_consumption_cause(RISK_ROLE, atoms, resolved or {}, markdown) is None


def test_missing_substitution_returns_note_fact_contract_without_evidence_absence_prose() -> None:
    """Contract 8.15. The reader is never told evidence was absent -- the evidence
    may exist and the reference contract may have failed instead.
    """

    results = _risk_results()
    offered = _offered(results)
    atoms = _accepted_risk_atoms(offered)
    resolved, _cause = runner.n4_validate_atom_fact_contract(RISK_ROLE, atoms, results, offered)
    markdown_without_the_figure = "#### Heading\n\nProse with no evidence table."

    assert runner.n4_fact_consumption_cause(RISK_ROLE, atoms, resolved or {}, markdown_without_the_figure) == (
        "unsubstituted"
    )

    withheld, code = runner._n4_fact_contract_withheld(foundation._k3_deterministic_role(RISK_ROLE), "unsubstituted")
    assert code == "note_fact_contract"
    assert withheld.live_report_markdown is None
    assert "evidence was absent" not in repr(withheld)
    assert "no evidence" not in (withheld.unavailable_reason or "").lower()


def test_a_residual_reference_in_rendered_markdown_fails_closed() -> None:
    """Contract 8.15/8.16."""

    assert runner.n4_markdown_reference_residue("the average C1I1F1 held")
    results = _risk_results()
    offered = _offered(results)
    atoms = _accepted_risk_atoms(offered)
    resolved, _cause = runner.n4_validate_atom_fact_contract(RISK_ROLE, atoms, results, offered)

    assert runner.n4_fact_consumption_cause(RISK_ROLE, atoms, resolved or {}, "| x | C1I1F1 |") == "unsubstituted"


def test_no_reference_or_internal_identity_reaches_composed_markdown() -> None:
    """Contract 8.16."""

    results = _risk_results()
    atoms = _accepted_risk_atoms(_offered(results))
    markdown = runner._compose_n4_analyst_section(RISK_ROLE, atoms, results)

    assert not runner.n4_markdown_reference_residue(markdown)
    for field in ("slot_id", "carrier_ref", "evslot_", "invocation_args", "calculation_slot_ref"):
        assert field not in markdown


def test_model_text_stays_digit_free_while_composed_figures_carry_the_digits() -> None:
    """Contract 8.17. The model writes no digits; the backend supplies them."""

    results = _risk_results()
    atoms = _accepted_risk_atoms(_offered(results))
    markdown = runner._compose_n4_analyst_section(RISK_ROLE, atoms, results)
    table = "\n".join(line for line in markdown.splitlines() if line.startswith("|"))

    # MODEL-authored text only. The backend's own verified line legitimately
    # carries an as-of date; the rule is that the MODEL writes no digits, not that
    # the composed section contains none -- the whole point is that the backend
    # supplies every figure.
    for atom in atoms:
        assert not any(character.isdigit() for character in atom.text)
        assert atom.text in markdown, "an atom's text was rewritten before composition"
    assert any(character.isdigit() for character in table)


def test_one_fact_across_redundant_atoms_renders_one_figure_row() -> None:
    """Contract 8.20. Redundancy must not duplicate a reader-visible row."""

    results = _risk_results()
    offered = _offered(results)
    reference = _reference_for("scope_coverage", offered)
    atoms = tuple(
        dataclasses.replace(atom, fact_references=(reference,)) if atom.function == "scope_coverage" else atom
        for atom in foundation._n4_atoms_for_role(RISK_ROLE, 13)
    )
    markdown = runner._compose_n4_analyst_section(RISK_ROLE, atoms, results)
    rows = [line for line in markdown.splitlines() if line.startswith("|")]

    assert len(rows) == len(set(rows))
    resolved, cause = runner.n4_validate_atom_fact_contract(RISK_ROLE, atoms, results, offered)
    assert cause is None
    assert runner.n4_fact_consumption_cause(RISK_ROLE, atoms, resolved or {}, markdown) is None


# --- 19, 21-23: redundancy, prompts, v1 -------------------------------------


def test_redundancy_floor_behaviour_is_unchanged_by_references() -> None:
    """Contract 8.19. References are metadata; the floor counts atoms."""

    from app.services.agent_team.auditing.analyst_note import check_n4_redundancy_floor

    plain = foundation._n4_atoms_for_role(RISK_ROLE, 13)
    referenced = tuple(dataclasses.replace(atom, fact_references=("C1I1F1",)) for atom in plain)

    assert check_n4_redundancy_floor(plain, role_name=RISK_ROLE) is None
    assert check_n4_redundancy_floor(referenced, role_name=RISK_ROLE) is None
    thin = tuple(atom for atom in plain if atom.function == "scope_coverage")[:1]
    assert check_n4_redundancy_floor(thin, role_name=RISK_ROLE) == "note_redundancy_floor"


def test_all_four_analyst_prompts_carry_one_response_contract_and_one_version() -> None:
    """Contract 8.21."""

    prompts = {"risk_management_agent": P36_RISK_SYSTEM_PROMPT, **P36_PUBLIC_SYSTEM_PROMPTS}

    assert len(prompts) == 4
    assert P36_ROLE_PROMPT_VERSION == "p36-role-analysis-v4"
    for role_name, prompt in prompts.items():
        assert '"fact_references":["<offered value_ref>"]' in prompt, role_name
        assert "Omit fact_references when the" in prompt, role_name
        assert "Do not list the same reference twice" in prompt, role_name
        # The source wraps, so assert on spans that do not cross a line break.
        assert "it does not authorize copying the" in prompt, role_name
        assert "only for the atom function they" in prompt, role_name


def test_v1_results_fail_before_provider_request_construction_with_no_offered_references() -> None:
    """Contract 8.23."""

    v1_results = _risk_results(P36_CALC_TOOL_CONTRACT_VERSION_V1)

    # Its OWN structural code. Borrowing note_fact_contract said a fact contract
    # failed when nothing was ever offered or submitted.
    assert runner.n4_track3_v1_precondition(v1_results) == "fact_namespace_not_addressable"
    assert _offered(v1_results) == {}


# --- 24-28: private frozen attribution --------------------------------------


def _finding_set_payload(**overrides: object) -> dict[str, object]:
    payload = {
        "role_name": RISK_ROLE,
        "role_status": "validation_failed",
        "findings": (),
        "warning_codes": (),
        "analysis_status": "withheld_by_review",
    }
    payload.update(overrides)
    return payload


def test_each_cause_is_attributable_and_the_vocabulary_is_closed() -> None:
    """Contract 8.24."""

    assert FACT_CONTRACT_CAUSES == (
        "malformed",
        "unknown",
        "unauthorized",
        "duplicate_within_atom",
        "multiply_resolved",
        "unavailable_after_offer",
        "unsubstituted",
    )
    for cause in FACT_CONTRACT_CAUSES:
        frozen = SavedToolMediatedRoleFindingSetRead(
            **_finding_set_payload(
                analyst_note_failure_code="note_fact_contract",
                fact_contract_failure_counts=({"cause": cause, "count": 1},),
            )
        )
        assert frozen.fact_contract_failure_counts[0].cause == cause

    with pytest.raises(ValueError):
        SavedToolMediatedRoleFindingSetRead(
            **_finding_set_payload(
                analyst_note_failure_code="note_fact_contract",
                fact_contract_failure_counts=({"cause": "not_a_reviewed_cause", "count": 1},),
            )
        )


def test_repeated_causes_aggregate_and_distinct_causes_stay_separate() -> None:
    """Contract 8.25."""

    frozen = SavedToolMediatedRoleFindingSetRead(
        **_finding_set_payload(
            analyst_note_failure_code="note_fact_contract",
            fact_contract_failure_counts=({"cause": "unknown", "count": 3}, {"cause": "unauthorized", "count": 1}),
        )
    )
    assert {(entry.cause, entry.count) for entry in frozen.fact_contract_failure_counts} == {
        ("unknown", 3),
        ("unauthorized", 1),
    }

    with pytest.raises(ValueError):
        SavedToolMediatedRoleFindingSetRead(
            **_finding_set_payload(
                analyst_note_failure_code="note_fact_contract",
                fact_contract_failure_counts=({"cause": "unknown", "count": 1}, {"cause": "unknown", "count": 2}),
            )
        )
    with pytest.raises(ValueError):
        SavedToolMediatedRoleFindingSetRead(
            **_finding_set_payload(
                analyst_note_failure_code="note_fact_contract",
                fact_contract_failure_counts=({"cause": "unknown", "count": 0},),
            )
        )


def test_every_response_path_fact_contract_withhold_carries_a_cause() -> None:
    """Contract 8.26. The SCHEMA now enforces the total biconditional.

    The interim arrangement is gone: while the envelope precondition also froze
    note_fact_contract, enforcing "that code implies a cause" at the schema would
    have forced a borrowed, false cause onto a path where nothing was ever offered.
    The precondition carries fact_namespace_not_addressable now, so the rule is
    true for every instance however built and lives at the boundary.

    What remains worth pinning here is narrower and still real: the construction
    site cannot be called without an explicit cause, so a response-path withhold
    can never reach the schema uncaused in the first place.
    """

    import inspect

    signature = inspect.signature(runner._n4_fact_contract_withheld)
    assert signature.parameters["cause"].default is inspect.Parameter.empty

    for cause in FACT_CONTRACT_CAUSES:
        withheld, code = runner._n4_fact_contract_withheld(foundation._k3_deterministic_role(RISK_ROLE), cause)
        assert code == "note_fact_contract"
        assert withheld.fact_contract_failure_counts == ({"cause": cause, "count": 1},)


def test_the_precondition_carries_its_own_code_and_no_cause() -> None:
    """Nothing about the fact contract was violated, so no cause is attributed --
    and the code now says that rather than borrowing one that does.

    Borrowing note_fact_contract forced a choice between two wrong things: freeze
    it uncaused, which the schema invariant must forbid, or attribute a cause that
    did not happen. Its own code removes the choice, which is why the invariant
    could finally be made total.
    """

    v1_results = _risk_results(P36_CALC_TOOL_CONTRACT_VERSION_V1)
    withheld = runner._k3_note_withheld(
        foundation._k3_deterministic_role(RISK_ROLE),
        runner.ANALYST_NOTE_STRUCTURE_FLAG,
        analyst_note_failure_code=runner.n4_track3_v1_precondition(v1_results),
    )

    assert withheld.analyst_note_failure_code == "fact_namespace_not_addressable"
    assert withheld.fact_contract_failure_counts == ()
    frozen = SavedToolMediatedRoleFindingSetRead(
        **_finding_set_payload(analyst_note_failure_code="fact_namespace_not_addressable")
    )
    assert frozen.fact_contract_failure_counts == ()
    # unavailable_after_offer never appears here: nothing was offered.
    assert "unavailable_after_offer" not in repr(withheld)


def test_a_cause_cannot_attach_to_another_failure_code() -> None:
    """Contract 8.26. A cause on another code attributes a failure that did not
    happen, which is the half of the rule that CAN be enforced at the schema.
    """

    with pytest.raises(ValueError, match="only valid for note_fact_contract"):
        SavedToolMediatedRoleFindingSetRead(
            **_finding_set_payload(
                analyst_note_failure_code="note_field_empty",
                fact_contract_failure_counts=({"cause": "unknown", "count": 1},),
            )
        )


def test_historical_artifacts_read_as_an_empty_tuple() -> None:
    """Contract 8.27. Additive: no migration, no backfill, no inference."""

    frozen = SavedToolMediatedRoleFindingSetRead(
        **_finding_set_payload(analysis_status="accepted", role_status="completed")
    )
    assert frozen.fact_contract_failure_counts == ()


def test_causes_and_counts_stay_out_of_every_reader_safe_surface() -> None:
    """Contract 8.28. Private frozen audit metadata only."""

    from app.schemas.reports import SavedAgentTeamRoleSummaryRead

    assert "fact_contract_failure_counts" not in SavedAgentTeamRoleSummaryRead.model_fields
    withheld = runner._n4_fact_contract_withheld(foundation._k3_deterministic_role(RISK_ROLE), "unknown")[0]
    summary = runner._role_summary_from_findings(withheld)
    serialized = json.dumps(summary.model_dump(mode="json"))

    # analyst_note_failure_code itself is pre-existing on this summary and is out
    # of scope here. What must never leave the private frozen boundary is the
    # ATTRIBUTION: the counts field and its causes.
    assert "fact_contract_failure_counts" not in serialized
    assert '"cause"' not in serialized and '"count"' not in serialized
    for cause in FACT_CONTRACT_CAUSES:
        assert f'"cause": "{cause}"' not in serialized


def test_a_fault_injected_foreign_number_still_fails_the_unchanged_numeric_gate() -> None:
    """Contract 8.18. The fact-reference contract adds a labelling guarantee; it
    does not replace provenance. A digit that never came from a frozen result must
    still be rejected by the gate that already rejected it, with no relaxation.
    """

    from app.services.agent_team.auditing.v3_value_gates import (
        NUMERIC_PROVENANCE_FLAG,
        validate_p36_risk_analysis_section,
    )

    results = _risk_results()
    atoms = _accepted_risk_atoms(_offered(results))
    markdown = runner._compose_n4_analyst_section(RISK_ROLE, atoms, results)

    assert validate_p36_risk_analysis_section(markdown=markdown, role_results=results) is None

    poisoned = markdown.replace(
        "##### What was verified",
        "##### What was verified\n\nThe reviewed exposure reached 4173.62 dollars.",
    )
    assert validate_p36_risk_analysis_section(markdown=poisoned, role_results=results) == NUMERIC_PROVENANCE_FLAG


# --- behavioural pins: kept permanently ---------------------------------------


def _risk_note_with_references(references: list[str]) -> str:
    atoms = [
        {
            "function": atom.function,
            "claim_type": atom.claim_type,
            "text": atom.text,
            **({"fact_references": references} if atom.function == "scope_coverage" else {}),
        }
        for atom in foundation._n4_atoms_for_role(RISK_ROLE, 13)
    ]
    return json.dumps({"atoms": atoms})



def test_dispatch_path_failure_carries_its_cause_and_never_re_asks() -> None:
    """Behavioural, over the real dispatch path. Retained after the schema
    invariant became total -- the schema proves the shape is impossible, this
    proves the dispatch path actually produces the right one.

    A well-formed reference that was never offered must withhold the whole note
    under note_fact_contract WITH an attributed cause, through _complete_k3_
    analyst_note_with_outcome rather than a direct constructor call.

    This is the shape that caught the SECOND latent KeyError: the completion-level
    recovery lookup at the risk and public loops also indexed
    _N4_RECOVERY_INSTRUCTIONS with the returned code, and note_fact_contract is
    deliberately absent from that map because contract 7 forbids the re-ask.
    """

    results = _risk_results()
    offered = _offered(results)
    unoffered = next(f"C{index}I1F1" for index in range(1, 16) if f"C{index}I1F1" not in offered)
    atoms = tuple(
        dataclasses.replace(atom, fact_references=(unoffered,)) if atom.function == "scope_coverage" else atom
        for atom in foundation._n4_atoms_for_role(RISK_ROLE, 13)
    )
    note = foundation.AnalystNote(observation=(), why_it_matters=(), what_to_verify=(), atoms=atoms)

    completed, recovery_code = runner._complete_k3_analyst_note_with_outcome(
        foundation._k3_deterministic_role(RISK_ROLE), note, results
    )

    assert recovery_code == "note_fact_contract"
    assert completed.fact_contract_failure_counts == ({"cause": "unknown", "count": 1},)
    assert completed.live_report_markdown is None
    # The re-ask map must NOT gain an entry for this code: an entry is how the
    # ungrounded retry gets reintroduced.
    assert "note_fact_contract" not in runner._N4_RECOVERY_INSTRUCTIONS


def test_the_auditor_rebuild_preserves_the_attributed_cause() -> None:
    """Retained permanently. A schema invariant is worthless if a
    downstream rebuild drops the carrier.

    The auditor rebuilds RoleFindingSet field by field, so a new carrier vanishes
    unless named. Before this was fixed the failure CODE survived to the frozen
    artifact and its cause did not -- an audit record saying "something about facts
    failed", which is precisely what per-cause attribution replaces.
    """

    from app.services.agent_team.auditing.evidence_auditor import audit_findings

    withheld = runner._n4_fact_contract_withheld(foundation._k3_deterministic_role(RISK_ROLE), "unauthorized")[0]
    _record, audited = audit_findings(
        (withheld,),
        {RISK_ROLE: _risk_results()},
        {RISK_ROLE: frozenset(finding.evidence_refs[0] for finding in withheld.findings if finding.evidence_refs)},
        p36_risk_mode=True,
    )

    assert audited
    for finding_set in audited:
        if finding_set.analyst_note_failure_code == "note_fact_contract":
            assert finding_set.fact_contract_failure_counts == ({"cause": "unauthorized", "count": 1},)
            break
    else:
        raise AssertionError("the auditor dropped the withheld role entirely; the pin no longer covers this")


# --- ratified readings preserved through the precondition change ---------------


def test_the_other_ratified_readings_are_unchanged() -> None:
    """The precondition rename must not quietly move anything else.

    Each of these was decided separately and is easy to disturb from here, so they
    are asserted together rather than trusted.
    """

    # Unknown atom key stays note_field_empty: an atom-shape violation with no
    # reference involved must not be attributed to the fact contract.
    payload = {
        "atoms": [
            {
                "function": "scope_coverage",
                "claim_type": "evidential",
                "text": "A statement.",
                "why_it_matters": "smuggled",
            }
        ]
    }
    assert parse_analyst_note_diagnostic(json.dumps(payload)).failure_code == "note_field_empty"

    results = _risk_results()
    passed_registry = _offered(results)
    rebuilt_registry = runner.n4_offered_facts(
        RISK_ROLE, results, runner.n4_role_request_alias_registry(results)
    )

    # A passed registry and a rebuilt one resolve equivalently.
    assert {ref: fact.slot_id for ref, fact in passed_registry.items()} == {
        ref: fact.slot_id for ref, fact in rebuilt_registry.items()
    }

    # Consumption stays once per distinct (function display label, frozen value),
    # so redundant atoms grounded in one fact still render a single row.
    reference = _reference_for("scope_coverage", passed_registry)
    atoms = tuple(
        dataclasses.replace(atom, fact_references=(reference,)) if atom.function == "scope_coverage" else atom
        for atom in foundation._n4_atoms_for_role(RISK_ROLE, 13)
    )
    resolved, cause = runner.n4_validate_atom_fact_contract(RISK_ROLE, atoms, results, passed_registry)
    markdown = runner._compose_n4_analyst_section(RISK_ROLE, atoms, results)

    assert cause is None
    assert runner.n4_fact_consumption_cause(RISK_ROLE, atoms, resolved or {}, markdown) is None
    rows = [line for line in markdown.splitlines() if line.startswith("|")]
    assert len(rows) == len(set(rows))
