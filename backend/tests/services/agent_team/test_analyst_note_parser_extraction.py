from __future__ import annotations

import json

import pytest

from app.services.agent_team.auditing.analyst_note import (
    AnalystAtom,
    extract_one_object,
    parse_analyst_note_diagnostic,
)


_CLEAN_PAYLOAD = {
    "atoms": [
        {
            "function": "dominant_limitation",
            "claim_type": "connective",
            "text": "the vintage gap most limits reading these figures",
        }
    ]
}
_CLEAN = json.dumps(_CLEAN_PAYLOAD, separators=(",", ":"))
_EXPECTED_ATOMS = (
    AnalystAtom(
        function="dominant_limitation",
        claim_type="connective",
        text="the vintage gap most limits reading these figures",
    ),
)


def _parsed_atoms(content: str) -> tuple[AnalystAtom, ...]:
    result = parse_analyst_note_diagnostic(content)
    assert result.failure_code is None
    assert result.note is not None
    return result.note.atoms


def _naive_extractor_accepts(content: str) -> bool:
    spans: list[str] = []
    depth = 0
    start: int | None = None
    in_string = False
    for index, character in enumerate(content):
        if character == '"':
            in_string = not in_string
        elif not in_string and character == "{":
            if depth == 0:
                start = index
            depth += 1
        elif not in_string and character == "}" and depth > 0:
            depth -= 1
            if depth == 0 and start is not None:
                spans.append(content[start : index + 1])
                start = None
    if len(spans) != 1:
        return False
    try:
        return isinstance(json.loads(spans[0]), dict)
    except json.JSONDecodeError:
        return False


def test_extract_one_object_preserves_bare_json_parser_path() -> None:
    payload, failure_code = extract_one_object(_CLEAN)

    assert payload == _CLEAN_PAYLOAD
    assert failure_code is None
    assert _parsed_atoms(_CLEAN) == _EXPECTED_ATOMS


@pytest.mark.parametrize(
    "content",
    (
        f"```json\n{_CLEAN}\n```",
        f"Here is the note you requested:\n\n{_CLEAN}",
        f"{_CLEAN}\n\nLet me know if you'd like changes.",
        f"Sure! Here's the analysis:\n```json\n{_CLEAN}\n```",
    ),
)
def test_extract_one_object_recovers_one_wrapped_object(content: str) -> None:
    assert _parsed_atoms(content) == _EXPECTED_ATOMS


def test_extract_one_object_rejects_multiple_top_level_objects() -> None:
    content = f'Example: {{"a":1}}\n```json\n{_CLEAN}\n```'

    result = parse_analyst_note_diagnostic(content)

    assert result.note is None
    assert result.failure_code == "note_unparseable"


@pytest.mark.parametrize(
    "content",
    (
        "```json\n{not valid json,,}\n```",
        "I could not complete this request.",
        "[1,2,3]",
    ),
)
def test_extract_one_object_rejects_malformed_missing_and_non_dict_content(content: str) -> None:
    result = parse_analyst_note_diagnostic(content)

    assert result.note is None
    assert result.failure_code == "note_unparseable"


def test_extract_one_object_ignores_braces_inside_bare_json_strings() -> None:
    content = (
        '{"atoms":[{"function":"input_vintage","claim_type":"evidential",'
        '"text":"the set {a,b} was reviewed"}]}'
    )

    atoms = _parsed_atoms(content)

    assert atoms[0].text == "the set {a,b} was reviewed"


def test_extract_one_object_tracks_paired_escaped_quotes_and_braces_in_fenced_json() -> None:
    content = (
        '```json\n{"atoms":[{"function":"input_vintage","claim_type":"evidential",'
        r'"text":"he said \"done\" and left } here"}]}'
        "\n```"
    )

    atoms = _parsed_atoms(content)

    assert atoms[0].text == 'he said "done" and left } here'


def test_extract_one_object_escape_aware_scanner_recovers_single_escaped_quote() -> None:
    content = (
        '```json\n{"atoms":[{"function":"input_vintage","claim_type":"evidential",'
        r'"text":"she said \" then } done"}]}'
        "\n```"
    )

    atoms = _parsed_atoms(content)

    assert atoms[0].text == 'she said " then } done'
    assert _naive_extractor_accepts(content) is False


def test_extract_one_object_discards_poisoned_envelope_without_leakage(
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    preamble = (
        "Certainly. You should reduce the position now. "
        "auth token sk-ABCD1234SECRETVALUE99 for account 48213-99. Here is the note:\n```json\n"
    )
    content = preamble + _CLEAN + "\n```\nHope that helps!"

    result = parse_analyst_note_diagnostic(content)

    assert result.failure_code is None
    assert result.note is not None
    assert result.note.atoms == _EXPECTED_ATOMS
    retained = repr(result)
    captured = capsys.readouterr()
    for token in ("should reduce", "sk-ABCD1234", "48213-99", "Certainly", "Hope that helps"):
        assert token not in retained
        assert token not in captured.out
        assert token not in captured.err
        assert token not in caplog.text


def test_extract_one_object_recovers_actual_fenced_surrounding_text_shape() -> None:
    content = f"Here is the requested response:\n```json\n{_CLEAN}\n```\nGenerated as requested."

    assert _parsed_atoms(content) == _EXPECTED_ATOMS


@pytest.mark.parametrize(
    "content",
    (
        "raw rejected content with no object",
        f"raw accepted preamble\n```json\n{_CLEAN}\n```\nraw accepted postamble",
    ),
)
def test_extract_one_object_never_echoes_raw_content(
    content: str,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    result = parse_analyst_note_diagnostic(content)
    captured = capsys.readouterr()

    assert content not in repr(result)
    assert content not in captured.out
    assert content not in captured.err
    assert content not in caplog.text
