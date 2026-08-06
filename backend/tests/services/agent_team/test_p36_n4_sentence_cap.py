"""Per-function composed-sentence cap.

Dedup collapses copies resting on the same facts. Once atoms carry their own
fact references, copies with disjoint fact subsets are legitimately distinct, so
without a cap the only bound left is the section word gate -- verbosity would
withhold a section rather than trim it.
"""

from app.services.agent_team.auditing.analyst_note import AnalystAtom
from app.services.agent_team.orchestration import tool_mediated_runner as runner


def _signature_stub(monkeypatch, signatures: dict[str, tuple[tuple[str, str], ...]]) -> None:
    """Give each atom a distinct fact signature keyed by its text.

    Today a signature is derived from the (role, function) binding, so two copies
    of one function necessarily share it. Under Track 3a it comes from the atom's
    own resolved references and copies can differ -- which is the case the cap
    exists for, so it is stubbed here rather than waiting for 3a to land.
    """

    def fake_signature(role_name, atom, role_results):
        return signatures.get(atom.text, ())

    monkeypatch.setattr(runner, "_n4_atom_fact_signature", fake_signature)


def test_distinct_fact_sets_are_capped_at_two_sentences_per_function(monkeypatch) -> None:
    signatures = {
        "alpha statement": (("a", "1"),),
        "bravo statement": (("b", "2"),),
        "charlie statement": (("c", "3"),),
        "delta statement": (("d", "4"),),
    }
    _signature_stub(monkeypatch, signatures)
    atoms = tuple(
        AnalystAtom(function="verification", claim_type="evidential", text=text)
        for text in signatures
    )

    markdown = runner._compose_n4_analyst_section("technical_analyst", atoms, ())
    kept = [text for text in signatures if text in markdown]

    assert len(kept) == runner._N4_MAX_SENTENCES_PER_FUNCTION
    # Lexicographic among that function's survivors, same rule as the dedup
    # tiebreak -- deterministic and backend-owned.
    assert kept == ["alpha statement", "bravo statement"]


def test_cap_is_per_function_not_per_section(monkeypatch) -> None:
    signatures = {
        "alpha verification": (("a", "1"),),
        "bravo verification": (("b", "2"),),
        "charlie verification": (("c", "3"),),
        "alpha limitation": (("d", "4"),),
        "bravo limitation": (("e", "5"),),
        "charlie limitation": (("f", "6"),),
    }
    _signature_stub(monkeypatch, signatures)
    atoms = (
        *(
            AnalystAtom(function="verification", claim_type="evidential", text=text)
            for text in ("alpha verification", "bravo verification", "charlie verification")
        ),
        *(
            AnalystAtom(function="dominant_limitation", claim_type="evidential", text=text)
            for text in ("alpha limitation", "bravo limitation", "charlie limitation")
        ),
    )

    markdown = runner._compose_n4_analyst_section("technical_analyst", atoms, ())

    assert sum(text in markdown for text in ("alpha verification", "bravo verification", "charlie verification")) == 2
    assert sum(text in markdown for text in ("alpha limitation", "bravo limitation", "charlie limitation")) == 2


def test_cap_selection_is_independent_of_atom_order(monkeypatch) -> None:
    signatures = {
        "alpha statement": (("a", "1"),),
        "bravo statement": (("b", "2"),),
        "charlie statement": (("c", "3"),),
    }
    _signature_stub(monkeypatch, signatures)
    forward = tuple(
        AnalystAtom(function="verification", claim_type="evidential", text=text)
        for text in ("charlie statement", "bravo statement", "alpha statement")
    )
    reverse = tuple(reversed(forward))

    kept_forward = [t for t in signatures if t in runner._compose_n4_analyst_section("technical_analyst", forward, ())]
    kept_reverse = [t for t in signatures if t in runner._compose_n4_analyst_section("technical_analyst", reverse, ())]

    assert kept_forward == kept_reverse == ["alpha statement", "bravo statement"]


def test_under_the_cap_nothing_is_dropped(monkeypatch) -> None:
    signatures = {"alpha statement": (("a", "1"),), "bravo statement": (("b", "2"),)}
    _signature_stub(monkeypatch, signatures)
    atoms = tuple(
        AnalystAtom(function="verification", claim_type="evidential", text=text)
        for text in signatures
    )

    markdown = runner._compose_n4_analyst_section("technical_analyst", atoms, ())

    assert all(text in markdown for text in signatures)
