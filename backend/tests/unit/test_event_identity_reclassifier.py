"""DFIG-T0: the identity containment must not destroy the cause it wraps.

The previous wrapper replaced ANY validation failure in an alias-bearing payload
with "normalized event identity validation failed". That is a state label
asserting something the system does not know -- it reported an identity failure for
causes that had nothing to do with identity.

It is not a hypothetical. It survived scrutiny across three review rounds and
produced four wrong conclusions between two reviewers, while both were auditing for
exactly this class of defect elsewhere, and it destroyed the evidence that would
have settled the question in round one.

Two properties must hold together, and the old behaviour bought the second by
sacrificing the first:

  1. distinct safe causes stay distinguishable; and
  2. no raw evcar_/evslot_ value appears in str(), errors(include_input=True), or
     json(include_input=True).
"""

from __future__ import annotations

import re

import pytest
from pydantic import ValidationError

from app.schemas import reports

ALIAS = "evslot_" + "0" * 32
CARRIER_ALIAS = "evcar_" + "a" * 32
ALIAS_RE = re.compile(r"ev(?:car|slot)_[a-z0-9]", re.IGNORECASE)


def _every_representation(error: ValidationError) -> tuple[str, ...]:
    return (str(error), repr(error.errors(include_input=True)), error.json(include_input=True))


def _raise_through_reclassifier(cause: Exception) -> ValidationError:
    with pytest.raises(ValidationError) as excinfo:
        reports._raise_identity_safe_validation_error(cause, title="TestModel")
    return excinfo.value


def test_distinct_safe_causes_remain_distinguishable() -> None:
    """The whole point. Two different failures must not read as the same failure."""

    first = _raise_through_reclassifier(ValueError("frozen artifact v3 gate rejected live report: structure_contract_blocked"))
    second = _raise_through_reclassifier(ValueError("p36 frozen artifact must use only the v3 gate contract"))

    assert "structure_contract_blocked" in str(first)
    assert "must use only the v3 gate contract" in str(second)
    assert str(first) != str(second)
    for error in (first, second):
        assert "normalized event identity validation failed" not in str(error)


def test_the_cause_survives_with_its_identities_redacted() -> None:
    """Message preserved, identity VALUES removed -- not the other way round."""

    error = _raise_through_reclassifier(ValueError(f"slot {ALIAS} failed its window check"))

    assert "failed its window check" in str(error)
    for representation in _every_representation(error):
        assert not ALIAS_RE.search(representation), representation
    assert reports._REDACTED_EVENT_IDENTITY_TOKEN in str(error)


def test_location_and_category_are_preserved() -> None:
    """A cause without its location sends the next reader to the wrong module."""

    original = ValidationError.from_exception_data(
        "Origin",
        [
            {
                "type": "value_error",
                "loc": ("tool_results", 37, "summary_payload"),
                "msg": f"bad slot {ALIAS}",
                "input": None,
                "ctx": {"error": ValueError("bad slot")},
            }
        ],
    )
    error = _raise_through_reclassifier(original)
    entry = error.errors(include_input=True)[0]

    assert entry["loc"] == ("tool_results", 37, "summary_payload")
    assert entry["type"] == "value_error"
    assert "bad slot" in entry["msg"]
    assert not ALIAS_RE.search(repr(entry))


def test_a_multi_error_cause_keeps_every_distinct_entry() -> None:
    original = ValidationError.from_exception_data(
        "Origin",
        [
            {"type": "value_error", "loc": ("a",), "msg": "first cause", "input": None, "ctx": {"error": ValueError("first cause")}},
            {"type": "value_error", "loc": ("b",), "msg": "second cause", "input": None, "ctx": {"error": ValueError("second cause")}},
        ],
    )
    error = _raise_through_reclassifier(original)
    messages = [entry["msg"] for entry in error.errors(include_input=True)]

    assert any("first cause" in message for message in messages)
    assert any("second cause" in message for message in messages)


def test_the_generic_label_survives_only_when_no_cause_survives() -> None:
    """It was always correct for this case, and only this case."""

    error = _raise_through_reclassifier(ValueError("   "))

    assert "normalized event identity validation failed" in str(error)


def test_input_is_never_echoed_even_when_the_cause_carried_one() -> None:
    """Preserving the cause does not authorize echoing the payload."""

    original = ValidationError.from_exception_data(
        "Origin",
        [
            {
                "type": "value_error",
                "loc": ("normalized_events", 0),
                "msg": "carrier rejected",
                "input": {"carrier_ref": CARRIER_ALIAS, "calculation_slot_ref": ALIAS},
                "ctx": {"error": ValueError("carrier rejected")},
            }
        ],
    )
    error = _raise_through_reclassifier(original)

    assert "carrier rejected" in str(error)
    for representation in _every_representation(error):
        assert not ALIAS_RE.search(representation), representation
        assert "carrier_ref" not in representation
