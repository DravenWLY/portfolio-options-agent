"""Track 3a fact-reference primitives, after the inline-sentinel path was cut.

The superseded design placed {{...}} spans inside model-authored text, masked
them before validation, and substituted afterwards. Its four tests are removed
here as BEHAVIOURAL, not because they were wrong -- the no-laundering rule and the
delimiter-based totality scan were both correct for that design -- but because the
ratified response contract removes the surface they defended. References are now
immutable atom metadata in a separate fact_references key, so there is no span in
the text to mask, and the no-facts family, the advice checks and the
self-containment guard all run on the model's unchanged prose.

What survives is the property that mattered: nothing reference-shaped may reach
rendered output. The scan now looks for the ratified reference grammar rather than
sentinel delimiters, because that is what could leak.
"""

from app.services.agent_team.auditing import analyst_note
from app.services.agent_team.orchestration import tool_mediated_runner as runner


def test_the_inline_sentinel_path_is_gone() -> None:
    """A reference must never be placed in, masked within, or substituted into
    model-authored text. Keeping the helpers around would leave that path one
    call site away from returning.
    """

    for removed in (
        "n4_extract_fact_sentinels",
        "n4_mask_fact_sentinels",
        "n4_contains_fact_sentinel_residue",
    ):
        assert not hasattr(runner, removed), f"{removed} survived the contract change"


def test_references_live_outside_text_so_gates_see_unchanged_prose() -> None:
    """The atom carries its references as metadata; text is untouched."""

    atom = analyst_note.AnalystAtom(
        function="scope_coverage",
        claim_type="evidential",
        text="the saved end-of-day window covers the review period without gaps",
        fact_references=("C1I1F1",),
    )
    assert "C1I1F1" not in atom.text
    assert atom.fact_references == ("C1I1F1",)
    # No digit, no markup, nothing for the no-facts family to catch -- exactly the
    # prose the model wrote, with no backend rewrite in between.
    assert not any(character.isdigit() for character in atom.text)
    assert not analyst_note._MARKDOWN_RE.search(atom.text)


def test_rendered_output_is_scanned_for_the_reference_grammar() -> None:
    """Totality post-condition, restated for the surviving leak shape.

    An unsubstituted reference would sit inside a sentence, so the scan is
    unanchored. Ordinary prose containing capital letters and digits must not
    trip it, or the guard would fire on legitimate composed figures.
    """

    assert runner.n4_markdown_reference_residue("the average C1I1F1 held through the window")
    assert runner.n4_markdown_reference_residue("C15I2F30")
    assert not runner.n4_markdown_reference_residue("the fifty-day average was 58.06 on 2026-05-29")
    assert not runner.n4_markdown_reference_residue("clean composed prose with no residue")
    # Near-misses must not be treated as references: a false positive here would
    # withhold a correct note.
    assert not runner.n4_markdown_reference_residue("C0I1F1")
    assert not runner.n4_markdown_reference_residue("C16I1F1")
    assert not runner.n4_markdown_reference_residue("C1I0F1")
