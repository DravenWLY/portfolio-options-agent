"""The privacy allowlists must hold CLOSED vocabulary, not strings that looked constant.

The exemption in _CLOSED_VOCABULARY_VALUE_PATHS / _CLOSED_VOCABULARY_LIST_PATHS is
safe only if every allowlisted string is genuinely fixed backend vocabulary. The
literals were authored by observing what the calculations emit, which cannot by
itself distinguish "constant" from "constant in the fixtures I happened to run".

A string that varies with input is not closed vocabulary, and exempting it would
exempt data. This makes that assumption fail loudly instead of holding by luck --
the same shape as the import-time materiality validator, which found gaps in all
four ranking roles the moment it was asked.
"""

from __future__ import annotations

import re

import pytest

from tests.services.agent_team import test_p36_calculation_foundation as foundation
from tests.services.agent_team import test_tools as tool_fixtures

from app.services.agent_eval.tool_mediated_checks import (
    _CLOSED_VOCABULARY_LIST_PATHS,
    _CLOSED_VOCABULARY_VALUE_PATHS,
)
from app.services.agent_team.orchestration.calculation_prefix import build_p36_calculation_prefix

# Deliberately different shapes: bare, end-of-day present, statement history
# present, macro history present, and an unrelated package built by another
# fixture entirely. A label that embeds input will differ across at least one pair.
DISTINCT_EVIDENCE = (
    ("bare", lambda: foundation._public_calculation_evidence()),
    ("eod", lambda: foundation._public_calculation_evidence(include_eod=True)),
    ("statement", lambda: foundation._public_calculation_evidence(include_eod=True, include_statement_prior=True)),
    ("macro", lambda: foundation._public_calculation_evidence(include_eod=True, include_macro_prior=True)),
    ("full", lambda: foundation._public_calculation_evidence(
        include_eod=True, include_statement_prior=True, include_macro_prior=True)),
    ("other_package", tool_fixtures._evidence_package),
)
CLOSED_TOKEN_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def _emissions() -> tuple[dict[str, set[str]], set[str]]:
    method_labels_by_tool: dict[str, set[str]] = {}
    caveats: set[str] = set()
    for _name, build in DISTINCT_EVIDENCE:
        for result in build_p36_calculation_prefix(build()):
            label = result.summary_payload.get("method_label")
            if isinstance(label, str):
                method_labels_by_tool.setdefault(result.tool_name, set()).add(label)
            caveats.update(str(code) for code in (result.summary_payload.get("caveats") or ()))
            caveats.update(result.caveat_codes or ())
    return method_labels_by_tool, caveats


def test_each_method_label_is_byte_identical_across_every_evidence_shape() -> None:
    """One tool, one label. Two labels means the string carries input."""

    method_labels_by_tool, _caveats = _emissions()

    assert method_labels_by_tool, "no calculation emitted a method label; the probe is vacuous"
    varying = {tool: sorted(labels) for tool, labels in method_labels_by_tool.items() if len(labels) > 1}
    assert not varying, f"method_label varies with input and is not closed vocabulary: {varying}"


def test_every_emitted_method_label_is_allowlisted() -> None:
    """Drift the other way: a new label must not be silently exempt-adjacent."""

    method_labels_by_tool, _caveats = _emissions()
    allowlist = _CLOSED_VOCABULARY_VALUE_PATHS[".summary_payload.method_label"]
    observed = {label for labels in method_labels_by_tool.values() for label in labels}

    assert observed <= allowlist, f"emitted method labels outside the allowlist: {sorted(observed - allowlist)}"


def test_every_emitted_caveat_is_a_closed_token_and_allowlisted() -> None:
    """A caveat set may differ per fixture -- availability drives it. Each CODE
    must still be a fixed token rather than a string built from the input.
    """

    _labels, caveats = _emissions()
    allowlist = _CLOSED_VOCABULARY_LIST_PATHS[".summary_payload.caveats"]

    assert caveats, "no calculation emitted a caveat; the probe is vacuous"
    for code in sorted(caveats):
        assert CLOSED_TOKEN_RE.fullmatch(code), f"{code!r} is not a closed token shape"
    assert caveats <= allowlist, f"emitted caveats outside the allowlist: {sorted(caveats - allowlist)}"


@pytest.mark.parametrize("path", sorted(_CLOSED_VOCABULARY_VALUE_PATHS))
def test_no_allowlist_is_empty(path: str) -> None:
    """An empty allowlist would exempt the path unconditionally on a falsy check."""

    assert _CLOSED_VOCABULARY_VALUE_PATHS[path]
