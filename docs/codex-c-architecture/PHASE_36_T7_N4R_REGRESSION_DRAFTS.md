# P36-T7-N4-R1 Permitted Regression Drafts

Status: INTERNAL / CODEX B REVIEWED / BLACKOUT DRAFT

Owner: Codex C

Scope: design-only drafts for N4-R1 regressions 1, 2, 4, 6, and 7. This
document is not executable test code and authorizes no production change.

## Blackout boundary

The following drafts describe future tests only. They do not authorize edits
to `app/`, prompts, validators, gates, regular expressions, schemas,
measurement code, or executable tests. Regression 5 is intentionally absent.
No sealed holdout data, provider call, measurement batch, or live report is
part of this draft.

The drafts assume the proposed N4-R1 API names:

- `check_n4_redundancy_floor(atoms, role_name) -> str | None`
- closed code `note_redundancy_floor`
- production recovery instruction stored in
  `runner._N4_RECOVERY_INSTRUCTIONS["note_redundancy_floor"]`

Those names remain provisional until N4-R1 clears its Claude gate.

Codex B review note: the five permitted regression shapes are suitable as
future executable-test drafts after the corrections recorded under Regression
6. This review does not clear B1-B5, approve Regression 5, or authorize any
implementation.

## Shared future test helpers

Intended target:
`backend/tests/services/agent_team/test_p36_calculation_foundation.py`

```python
def _n4_redundant_atoms_for_role(role_name: str) -> tuple[AnalystAtom, ...]:
    required = tuple(sorted(runner.N4_REQUIRED_ROLE_FUNCTIONS[role_name]))
    return tuple(
        AnalystAtom(
            function=function,
            claim_type="evidential",
            text=_k3_clause(25),
        )
        for function in required
        for _copy_index in range(2)
    )


def _n4_redundant_payload(role_name: str) -> dict[str, object]:
    return {
        "atoms": [
            {
                "function": atom.function,
                "claim_type": atom.claim_type,
                "text": atom.text,
            }
            for atom in _n4_redundant_atoms_for_role(role_name)
        ]
    }


def _n4_one_copy_payload(role_name: str) -> dict[str, object]:
    return {
        "atoms": [
            {
                "function": function,
                "claim_type": "evidential",
                "text": _k3_clause(25),
            }
            for function in sorted(runner.N4_REQUIRED_ROLE_FUNCTIONS[role_name])
        ]
    }
```

The redundant helper emits exactly two atoms for each required function and
no optional atoms. With the current four required functions per role, that is
eight model atoms. The existing backend frame makes the resulting prose long
enough for every role's unchanged lower word bound and short enough for every
unchanged upper bound.

## Regression 1: valid 2x notes pass all four unchanged role validators

Intended target:
`backend/tests/services/agent_team/test_p36_calculation_foundation.py`

```python
@pytest.mark.parametrize(
    "role_name",
    (
        "risk_management_agent",
        "technical_analyst",
        "fundamentals_analyst",
        "news_analyst",
    ),
)
def test_p36_n4r_two_copies_of_each_required_function_compose_and_pass(
    role_name: str,
) -> None:
    atoms = _n4_redundant_atoms_for_role(role_name)
    role_results = (
        _p36_risk_gate_results()
        if role_name == "risk_management_agent"
        else _p36_public_role_results()[role_name]
    )

    assert check_n4_redundancy_floor(atoms, role_name) is None

    completed, recovery_code = runner._complete_n4_analyst_atoms(
        _k3_deterministic_role(role_name),
        atoms,
        role_results,
    )

    assert recovery_code is None
    assert completed.analysis_status == "accepted"
    assert completed.live_report_markdown is not None
    assert len(completed.analyst_atom_outcomes) == len(atoms)
    assert tuple(
        outcome.function for outcome in completed.analyst_atom_outcomes
    ) == tuple(atom.function for atom in atoms)

    if role_name == "risk_management_agent":
        assert validate_p36_risk_analysis_section(
            markdown=completed.live_report_markdown,
            role_results=role_results,
        ) is None
    else:
        assert validate_p36_public_analysis_section(
            role_name=role_name,
            markdown=completed.live_report_markdown,
            role_results=role_results,
        ) is None
```

Assertions that cannot pass before N4-R1 wiring:

- import/call of `check_n4_redundancy_floor`
- any direct expectation that `_complete_n4_analyst_atoms` performs Stage 1

The remaining composition and unchanged-validator assertions should already
be green because duplicate atoms are currently preserved.

## Regression 2: one atom-local drop preserves accepted composition

Intended target:
`backend/tests/services/agent_team/test_p36_calculation_foundation.py`

Use a deterministic `no_facts_number` rejection rather than the
self-containment regex, which remains a separate held slice.

```python
def test_p36_n4r_one_rejected_duplicate_preserves_required_coverage() -> None:
    role_name = "risk_management_agent"
    required = tuple(sorted(runner.N4_REQUIRED_ROLE_FUNCTIONS[role_name]))
    dropped_function = required[0]
    atoms = list(_n4_redundant_atoms_for_role(role_name))
    dropped_index = next(
        index
        for index, atom in enumerate(atoms)
        if atom.function == dropped_function
    )
    rejected_text = "the saved scope contains 4 elements"
    atoms[dropped_index] = AnalystAtom(
        function=dropped_function,
        claim_type="evidential",
        text=rejected_text,
    )
    parsed_atoms = tuple(atoms)

    assert check_n4_redundancy_floor(parsed_atoms, role_name) is None

    completed, recovery_code = runner._complete_n4_analyst_atoms(
        _k3_deterministic_role(role_name),
        parsed_atoms,
        _p36_risk_gate_results(),
    )

    assert recovery_code is None
    assert completed.analysis_status == "accepted"
    assert completed.live_report_markdown is not None
    assert rejected_text not in completed.live_report_markdown
    assert sum(
        outcome.function == dropped_function
        and outcome.outcome_code == "no_facts_number"
        for outcome in completed.analyst_atom_outcomes
    ) == 1
    assert sum(
        outcome.function == dropped_function
        and outcome.outcome_code == "accepted"
        for outcome in completed.analyst_atom_outcomes
    ) == 1
```

The key distinction is deliberate:

- Stage 1 counts both raw parsed atoms and passes.
- Atom-local validation drops one copy.
- Stage 2 sees the surviving copy and permits composition.

Only the shared Stage-1 helper assertion is red before wiring. Current Stage 2
and atom-local outcome behavior should already satisfy the rest.

## Regression 4: loss of both copies withholds at Stage 2

Intended target:
`backend/tests/services/agent_team/test_p36_calculation_foundation.py`

```python
def test_p36_n4r_both_rejected_duplicates_withhold_without_hollow_section() -> None:
    role_name = "risk_management_agent"
    required = tuple(sorted(runner.N4_REQUIRED_ROLE_FUNCTIONS[role_name]))
    lost_function = required[0]
    rejected_texts = (
        "the saved scope contains 4 elements",
        "the saved scope contains 5 elements",
    )
    replacement_index = 0
    atoms: list[AnalystAtom] = []
    for atom in _n4_redundant_atoms_for_role(role_name):
        if atom.function == lost_function:
            atoms.append(
                AnalystAtom(
                    function=lost_function,
                    claim_type="evidential",
                    text=rejected_texts[replacement_index],
                )
            )
            replacement_index += 1
        else:
            atoms.append(atom)
    parsed_atoms = tuple(atoms)

    assert check_n4_redundancy_floor(parsed_atoms, role_name) is None

    completed, recovery_code = runner._complete_n4_analyst_atoms(
        _k3_deterministic_role(role_name),
        parsed_atoms,
        _p36_risk_gate_results(),
    )

    assert recovery_code == "no_facts_number"
    assert completed.analysis_status == "withheld_by_review"
    assert completed.analyst_note_failure_code == "no_facts_number"
    assert completed.live_report_markdown is None
    assert sum(
        outcome.function == lost_function
        and outcome.outcome_code == "no_facts_number"
        for outcome in completed.analyst_atom_outcomes
    ) == 2
    assert all(text not in repr(completed) for text in rejected_texts)
```

This test must not assert `note_redundancy_floor`: Stage 1 passed because both
copies were supplied. The failure belongs to the unchanged Stage-2 retained
coverage check.

The helper assertion is red before N4-R1. The safe Stage-2 withhold behavior
is expected to pass today.

## Regression 6: historical frozen artifacts are not re-evaluated

Primary intended target:
`backend/tests/unit/test_report_agent_schemas.py`

Supporting frozen-model assertion may live in:
`backend/tests/services/agent_team/test_p36_calculation_foundation.py`

The useful compatibility property is not that a Pydantic model omits default
fields when serialized. It is that a previously frozen one-copy artifact is
never sent through the new redundancy helper, migrated, backfilled, or
recomposed during readback.

```python
def test_p36_n4r_historical_one_copy_artifact_readback_is_byte_stable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifact = _historical_saved_review_artifact_with_tool_run(
        analyst_atom_outcomes=tuple(
            SavedN4AnalystAtomOutcomeRead(
                function=function,
                claim_type="evidential",
                outcome_code="accepted",
            )
            for function in sorted(
                runner.N4_REQUIRED_ROLE_FUNCTIONS["risk_management_agent"]
            )
        ),
        live_report_markdown="Frozen historical analyst prose.",
    )
    frozen_before = artifact.model_dump_json()

    monkeypatch.setattr(
        analyst_note,
        "check_n4_redundancy_floor",
        lambda *_args, **_kwargs: pytest.fail(
            "historical readback evaluated the new redundancy floor"
        ),
    )
    first = AgentTeamReportRead.from_saved_review_artifact(artifact)
    second = AgentTeamReportRead.from_saved_review_artifact(artifact)

    assert artifact.model_dump_json() == frozen_before
    assert first.model_dump(
        mode="json",
        exclude={"report_built_at"},
    ) == second.model_dump(
        mode="json",
        exclude={"report_built_at"},
    )
    assert first.role_sections == second.role_sections
```

If constructing `_historical_saved_review_artifact_with_tool_run` would add a
large new fixture, use the existing `_saved_review_artifact()` fixture and
copy in a `SavedToolMediatedRunArtifactRead` payload already used by the
foundation suite. Do not generate the historical artifact after N4-R1 lands,
because that would test the new writer rather than historical compatibility.

`SavedN4AnalystAtomOutcomeRead` is the current frozen outcome model. The
projection comparison deliberately excludes `report_built_at`, which is a new
read timestamp by contract and therefore is not byte-stable across two
projections. The frozen artifact, role sections, and every other projected
field remain stable.

Do not add disconnected provider/source monkeypatches merely to claim a
zero-rerun tripwire. `AgentTeamReportRead.from_saved_review_artifact` has no
provider or source dependency. Reuse the suite's existing provider/source call
counters at the route or service readback boundary if an end-to-end zero-call
assertion is needed; this unit regression owns the narrower guarantee that the
new redundancy helper is never evaluated during frozen projection.

No assertion in this test should be red before N4-R1 except the import and
monkeypatch of the proposed helper. The artifact and read projection must
remain byte-stable before and after the wiring.

## Regression 7: production and measurement share the Stage-1 predicate

Future targets:

- production half:
  `backend/tests/services/agent_team/test_p36_calculation_foundation.py`
- measurement half:
  `backend/tests/services/agent_team/test_n4_atom_measurement.py`

Use the same serialized one-copy payload in both halves. A small shared helper
may be duplicated between test modules rather than introducing production
test-support code.

### Production half

```python
def test_p36_n4r_under_supply_uses_existing_static_recovery_only() -> None:
    role_name = "risk_management_agent"
    one_copy = _n4_one_copy_payload(role_name)
    two_copy = _n4_redundant_payload(role_name)

    parsed = parse_analyst_note_diagnostic(json.dumps(one_copy))
    assert parsed.note is not None
    assert check_n4_redundancy_floor(
        parsed.note.atoms,
        role_name,
    ) == "note_redundancy_floor"

    provider = _P36RiskLoopProvider(
        note_sequence=(
            json.dumps(one_copy),
            json.dumps(two_copy),
        )
    )
    summary = build_tool_mediated_agent_team_summary(
        _public_calculation_evidence(include_eod=True),
        report_generated_at=datetime(2026, 7, 22, tzinfo=UTC),
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )

    risk = next(
        role
        for role in summary.role_summaries
        if role.role_name == role_name
    )
    assert risk.analysis_status == "accepted"
    assert risk.analyst_note_failure_code is None
    assert len(provider.calls) == 3
    assert (
        provider.calls[-1].messages[-1].content
        == runner._N4_RECOVERY_INSTRUCTIONS["note_redundancy_floor"]
    )
    assert json.dumps(one_copy) not in provider.calls[-1].messages[-1].content
```

The exact call count follows the existing risk loop: one mediated tool turn,
one under-supplied note, and one bounded static re-ask. If that fixture's tool
turn changes before implementation, assert the delta instead:
`calls_after == calls_before + 1`. Do not increase the three-call budget.

### Measurement half

```python
def test_n4_measurement_records_redundancy_floor_once_without_reask() -> None:
    one_copy = _one_copy_required_atom_response("risk_management_agent")
    provider = _FakeMeasurementProvider(one_copy)

    (record,) = run_n4_atom_measurement(
        (_case(),),
        provider=provider,
        execute=True,
    )

    assert len(provider.requests) == 1
    assert record.provider_status == "ok"
    assert record.section_outcome_code == "note_redundancy_floor"
    assert record.atom_count == 0
    assert record.per_atom_function_codes == ()
    assert record.per_atom_claim_types == ()
    assert record.per_atom_outcome_codes == ()
    assert record.failed_atom_count == 0
    assert record.composed_words_pre_drop is None
    assert record.composed_words_post_drop is None
    assert "note_redundancy_floor" in measurement._OUTCOME_CODES
    assert "atoms" not in serialize_n4_measurement_records((record,))
```

The final string assertion is illustrative only. The stronger existing export
allowlist and closed-string checks remain authoritative; do not add model
prose or the raw payload to the measurement record merely to make this test
more direct.

### Compliant parity companion

```python
def test_p36_n4r_compliant_two_copy_note_proceeds_in_both_paths() -> None:
    role_name = "risk_management_agent"
    payload = _n4_redundant_payload(role_name)
    parsed = parse_analyst_note_diagnostic(json.dumps(payload))
    assert parsed.note is not None
    assert check_n4_redundancy_floor(parsed.note.atoms, role_name) is None

    production, production_code = runner._complete_n4_analyst_atoms(
        _k3_deterministic_role(role_name),
        parsed.note.atoms,
        _p36_risk_gate_results(),
    )
    assert production_code is None
    assert production.analysis_status == "accepted"

    provider = _FakeMeasurementProvider(json.dumps(payload))
    (measurement_record,) = run_n4_atom_measurement(
        (_case(),),
        provider=provider,
        execute=True,
    )
    assert len(provider.requests) == 1
    assert measurement_record.section_outcome_code == "accepted"
    assert measurement_record.per_atom_outcome_codes == (
        "accepted",
    ) * len(parsed.note.atoms)
```

Assertions that cannot pass before wiring:

- the helper and new closed code
- production selection of the new static recovery instruction
- measurement short-circuit before `_evaluate_atoms`
- membership in measurement `_OUTCOME_CODES`

The compliant 2x production and measurement composition paths should already
pass once their fixtures supply enough prose.

## Privacy and retention assertions

Every future executable test must preserve these boundaries:

- Failed atom text never appears in a role summary, frozen artifact,
  measurement export, recovery message, log assertion, or readback.
- Measurement under-supply records closed codes and integers only. It does not
  retain the parsed atom list because atom-local validation did not run.
- Recovery text is the static reviewed instruction only; no model text,
  missing-function list derived from model output, identifiers, references,
  source labels, or payload fragments are echoed.
- Historical readback invokes neither provider nor source and does not
  re-evaluate the redundancy floor.

## Uncertainties held for later review

1. The helper's final import path, name, and return type are not implemented.
   Tests must follow the reviewed API rather than force this draft's example.
2. B1-B5 and the static prompt wording remain blocked. These drafts do not
   establish prompt byte parity.
3. Regression 5 is intentionally omitted. Its final form depends on B3 and
   must detect duplicate-row loss rather than pass despite it.
4. Existing measurement fixtures such as `_valid_atom_response()` currently
   supply one copy per required function. When implementation is authorized,
   affected pre-existing tests will need a reviewed fixture update or an
   explicit expectation of `note_redundancy_floor`; this document does not
   authorize that executable change.
5. The exact historical artifact constructor should reuse the smallest
   existing fixture available at implementation time. No new schema field or
   migration is expected or authorized.
6. The regex-narrowing work remains independent. Regressions 2 and 4 use
   numeric atom failures specifically to avoid coupling this draft to that
   held production change.

## HOLD

N4-R1 production wiring, static-prompt changes, executable regressions,
measurement changes, regex changes, and any live or paid run remain on HOLD.
This draft must not be treated as an acceptance contract until B1-B5 land and
a Claude agent clears the amended design and implementation scope. No sealed
holdout may be accessed or spent.
