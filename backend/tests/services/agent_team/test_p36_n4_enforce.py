from datetime import datetime, timezone

from app.schemas.reports import SavedN4RoleEvidenceBasisRead
from app.services.agent_team.auditing.analyst_note import AnalystAtom
from app.services.agent_team.auditing import v3_value_gates
from app.services.agent_team.orchestration import tool_mediated_runner as runner
from app.services.agent_team.orchestration.models import RoleFinding, RoleFindingSet
from app.services.agent_team.tools import P36_CALC_TOOL_CONTRACT_VERSION_V2
from app.services.agent_team.tools.envelopes import ToolResult


def _text() -> str:
    return (
        "The reviewed evidence remains within the saved scope and this statement "
        "describes the requested context without adding a new factual value"
    )


def _finding_set(role_name: str) -> RoleFindingSet:
    return RoleFindingSet(
        role_name=role_name,
        role_status="completed",
        findings=(
            RoleFinding(
                finding_type="missing_context",
                claim_text="saved context",
                evidence_refs=("saved_evidence",),
            ),
        ),
        warning_codes=(),
    )


def _calculation_result(*, role_name: str, tool_name: str, fact_key: str, value: str) -> ToolResult:
    return ToolResult(
        tool_name=tool_name,
        role_name=role_name,
        status="ok",
        evidence_tier="public",
        data_mode="public",
        availability="available",
        freshness="fresh",
        as_of=datetime(2026, 8, 20, tzinfo=timezone.utc),
        evidence_refs=("saved_evidence",),
        summary_payload={
            "calc_name": tool_name,
            "inputs_used": ("saved_evidence",),
            "value_labels": (
                {
                    "fact_key": fact_key,
                    "slot_id": fact_key,
                    "value_label": value,
                    "unit_label": "synthetic",
                },
            ),
            "method_label": "Frozen calculation",
            "as_of_labels": ("2026-08-20",),
            "caveats": (),
            "outcome": "available",
            "invocation_args": {},
        },
        contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
    )


def _trade_intent_result() -> ToolResult:
    return ToolResult(
        tool_name="trade_intent_summary",
        role_name="technical_analyst",
        status="ok",
        evidence_tier="public",
        data_mode="public",
        evidence_refs=("saved_evidence",),
        summary_payload={"symbol_or_underlying": "SYNTH"},
    )


def _offered_technical_result() -> tuple[ToolResult, dict[str, runner.N4OfferedFact], str]:
    result = _calculation_result(
        role_name="technical_analyst",
        tool_name="calc_return_windows",
        fact_key="return_one_week_percent",
        value="reviewed context",
    )
    aliases = runner.n4_role_request_alias_registry((result,))
    offered = runner.n4_offered_facts("technical_analyst", (result,), aliases)
    return result, offered, next(iter(offered))


def _atoms(
    *,
    claim_type: str,
    reference: str | None,
    functions: tuple[str, ...] | None = None,
    repetitions: int = 2,
    text_value: str | None = None,
) -> tuple[AnalystAtom, ...]:
    atoms: list[AnalystAtom] = []
    for function in functions or tuple(runner.N4_ROLE_FUNCTIONS["technical_analyst"]):
        for _ in range(repetitions):
            atoms.append(
                AnalystAtom(
                    function=function,
                    claim_type=claim_type,
                    text=text_value or _text(),
                    fact_references=(reference,) if reference and function == "window_adequacy" else (),
                )
            )
    return tuple(atoms)


def test_run_basis_subset_is_authoritative_for_acceptance() -> None:
    result, offered, reference = _offered_technical_result()
    frozen_required = ("window_adequacy",)
    atoms = _atoms(
        claim_type="evidential",
        reference=reference,
        functions=frozen_required,
        repetitions=8,
        text_value=" ".join((_text(), _text(), _text(), _text(), _text())),
    )
    assert atoms and {atom.function for atom in atoms} == set(frozen_required)
    completed, recovery_code = runner._complete_n4_analyst_atoms(
        _finding_set("technical_analyst"),
        atoms,
        (_trade_intent_result(), result),
        offered_facts=offered,
        required_functions=frozen_required,
    )

    assert recovery_code is None
    assert completed.analysis_status == "accepted"
    # Ignoring the frozen subset and consulting the wider static manifest would
    # require the unserved functions and must fail this exact fixture.
    legacy_completed, legacy_code = runner._complete_n4_analyst_atoms(
        _finding_set("technical_analyst"),
        atoms,
        (_trade_intent_result(), result),
        offered_facts=offered,
        required_functions=None,
    )
    assert legacy_code == "note_redundancy_floor"
    assert legacy_completed.analysis_status == "withheld_by_review"


def test_run_basis_rejects_connective_only_required_function() -> None:
    result, offered, _reference = _offered_technical_result()
    completed, recovery_code = runner._complete_n4_analyst_atoms(
        _finding_set("technical_analyst"),
        _atoms(claim_type="connective", reference=None),
        (_trade_intent_result(), result),
        offered_facts=offered,
        required_functions=("window_adequacy",),
    )

    assert recovery_code == "note_field_empty"
    assert completed.analysis_status == "withheld_by_review"


def test_run_basis_requires_an_authorized_evidential_reference() -> None:
    result, offered, reference = _offered_technical_result()
    atoms = _atoms(claim_type="evidential", reference=reference)
    unauthorized = tuple(
        atom if atom.function != "window_adequacy" else atom.__class__(
            function=atom.function,
            claim_type=atom.claim_type,
            text=atom.text,
            fact_references=("C7I1F99",),
        )
        for atom in atoms
    )
    completed, recovery_code = runner._complete_n4_analyst_atoms(
        _finding_set("technical_analyst"),
        unauthorized,
        (_trade_intent_result(), result),
        offered_facts=offered,
        required_functions=("window_adequacy",),
    )

    assert recovery_code == "note_fact_contract"
    assert completed.analysis_status == "withheld_by_review"


def test_reference_yield_counts_the_frozen_required_subset() -> None:
    result, offered, reference = _offered_technical_result()
    frozen_required = ("window_adequacy",)
    atoms = _atoms(
        claim_type="evidential",
        reference=reference,
        functions=frozen_required,
    )
    observed: dict[str, object] = {}

    original = runner.log_reference_yield
    runner.log_reference_yield = lambda **values: observed.update(values)
    try:
        resolved, cause = runner.n4_validate_atom_fact_contract(
            "technical_analyst",
            atoms,
            (_trade_intent_result(), result),
            offered,
            required_functions=frozen_required,
        )
    finally:
        runner.log_reference_yield = original

    assert cause is None
    assert resolved is not None
    assert observed["required_function_count"] == 1
    assert observed["grounded_required_count"] == 1


def test_computed_but_unserved_result_cannot_change_public_headings() -> None:
    unserved = _calculation_result(
        role_name="fundamentals_analyst",
        tool_name="calc_financial_ratios",
        fact_key="gross_margin_percent",
        value="reviewed context",
    )
    # C11 is deliberately adversarial and remains unserved: a source-rights-
    # dormant available result must never become the basis. C15 is the valid
    # active served anchor used to make the heading projection meaningful.
    served = _calculation_result(
        role_name="fundamentals_analyst",
        tool_name="calc_freshness_inventory",
        fact_key="dominant_limitation",
        value="reviewed context",
    )
    role_results = (unserved, served)
    basis = SavedN4RoleEvidenceBasisRead(
        role_name="fundamentals_analyst",
        served_tool_result_indices=(1,),
        eligible_functions=("dominant_limitation",),
        required_functions=("dominant_limitation",),
    )

    class Registrar:
        def index_of(self, result: ToolResult) -> int | None:
            return {id(unserved): 0, id(served): 1}.get(id(result))

    served_projection = runner._p36_served_role_results(role_results, basis, Registrar())
    headings = v3_value_gates.p36_public_content_headings(
        role_name="fundamentals_analyst",
        role_results=role_results,
        served_role_results=served_projection,
    )
    expected = v3_value_gates._public_expected_headings(
        role_name="fundamentals_analyst",
        role_results=role_results,
        title="#### Company context — SYNTH",
        served_role_results=served_projection,
    )

    assert served_projection == (served,)
    assert "##### Reported record" not in headings
    assert "##### What was reviewed" in headings
    assert expected[1:-1] == headings
