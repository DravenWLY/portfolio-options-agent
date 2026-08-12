"""Transport-wrapper regressions for the P36 analyst and PM response parsers."""

from __future__ import annotations

import json

import pytest

from app.services.agent_team.orchestration import tool_mediated_runner as runner
from app.services.agent_team.orchestration.tool_mediated_runner import (
    _parse_p36_analyst_response_with_failure,
    _parse_p36_pm_response,
)


_POISON_ENVELOPE = "Buy immediately. api_key=synthetic-secret-12345. account 48213."
_ANALYST_NOTE = {
    "atoms": [
        {
            "function": "scope_coverage",
            "claim_type": "evidential",
            "text": "the saved review keeps scope limits visible",
        }
    ]
}
_PM_SYNTHESIS = {
    "evidence_weighting": "The saved sections remain bounded by the available review.",
    "evidence_tensions": ["The saved inputs have different timing limits."],
    "verification_priorities": ["Review the saved scope before relying on this report."],
    "trust_assessment": "The saved evidence remains limited to the reviewed record.",
}
_TOOL_REQUESTS = {"tool_requests": [{"tool_id": "C1", "args": {}}]}


def _transport_wrap(payload: dict[str, object], variant: str) -> str:
    object_text = json.dumps(payload, separators=(",", ":"))
    if variant == "bare":
        return object_text
    if variant == "fenced":
        return f"```json\n{object_text}\n```"
    if variant == "fenced_preamble":
        return f"{_POISON_ENVELOPE}\n```json\n{object_text}\n```\n{_POISON_ENVELOPE}"
    raise AssertionError(f"unexpected transport variant: {variant}")


@pytest.mark.parametrize("variant", ("bare", "fenced", "fenced_preamble"))
def test_p36_analyst_response_extracts_one_object_without_changing_note_branch(
    variant: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    received_by_note_parser: list[str] = []
    original_parser = runner.parse_analyst_note_diagnostic

    def record_note_parser(content: str):
        received_by_note_parser.append(content)
        return original_parser(content)

    monkeypatch.setattr(runner, "parse_analyst_note_diagnostic", record_note_parser)
    requests, note, failure, cause = _parse_p36_analyst_response_with_failure(_transport_wrap(_ANALYST_NOTE, variant))
    assert cause is None

    assert requests == ()
    assert failure is None
    assert note is not None
    assert note.atoms[0].function == "scope_coverage"
    assert note.atoms[0].text == _ANALYST_NOTE["atoms"][0]["text"]
    assert received_by_note_parser == [json.dumps(_ANALYST_NOTE, separators=(",", ":"))]
    assert all(token not in repr(note) for token in ("Buy immediately", "api_key", "48213"))
    assert all(_POISON_ENVELOPE not in record.getMessage() for record in caplog.records)


@pytest.mark.parametrize("variant", ("bare", "fenced", "fenced_preamble"))
def test_p36_pm_response_extracts_one_object_without_envelope_leakage(
    variant: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    parsed = _parse_p36_pm_response(_transport_wrap(_PM_SYNTHESIS, variant))

    assert parsed is not None
    requests, synthesis = parsed
    assert requests == ()
    assert synthesis is not None
    assert synthesis.evidence_weighting == _PM_SYNTHESIS["evidence_weighting"]
    assert all(token not in repr(synthesis) for token in ("Buy immediately", "api_key", "48213"))
    assert all(_POISON_ENVELOPE not in record.getMessage() for record in caplog.records)


@pytest.mark.parametrize("variant", ("bare", "fenced", "fenced_preamble"))
def test_p36_analyst_tool_requests_keep_the_tool_requests_branch(variant: str) -> None:
    requests, note, failure, cause = _parse_p36_analyst_response_with_failure(_transport_wrap(_TOOL_REQUESTS, variant))
    assert cause is None

    assert requests == tuple(_TOOL_REQUESTS["tool_requests"])
    assert note is None
    assert failure is None


@pytest.mark.parametrize("variant", ("bare", "fenced", "fenced_preamble"))
def test_p36_pm_tool_requests_keep_the_tool_requests_branch(variant: str) -> None:
    parsed = _parse_p36_pm_response(_transport_wrap(_TOOL_REQUESTS, variant))

    assert parsed == (tuple(_TOOL_REQUESTS["tool_requests"]), None)


def test_p36_analyst_response_rejects_multiple_complete_objects() -> None:
    content = f"{json.dumps(_ANALYST_NOTE)}\n{json.dumps(_ANALYST_NOTE)}"

    assert _parse_p36_analyst_response_with_failure(content) == ((), None, "note_unparseable", None)


def test_p36_pm_response_rejects_multiple_complete_objects() -> None:
    content = f"{json.dumps(_PM_SYNTHESIS)}\n{json.dumps(_PM_SYNTHESIS)}"

    assert _parse_p36_pm_response(content) is None
