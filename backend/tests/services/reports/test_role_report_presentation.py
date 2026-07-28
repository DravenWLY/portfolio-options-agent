from __future__ import annotations

import pytest

from app.schemas.reports import _render_reader_facing_live_analysis


pytestmark = [pytest.mark.unit]


def test_reader_projection_removes_internal_table_framing_and_keeps_real_attribution() -> None:
    projected = _render_reader_facing_live_analysis(
        "#### Technical analysis - AAPL\n\n"
        "The provided trend context remains relevant.\n\n"
        "| Context item | Value or finding | Source and as-of | Status/caveat |\n"
        "| Trend context | Above long-term average | FMP, close 2026-07-25 | available |\n"
        "| Coverage note | No reviewed evidence was available | Computed from the saved evidence; as-of unavailable | unavailable |"
    )

    assert "Context item" not in projected
    assert "Computed from the saved evidence" not in projected
    assert "No reviewed evidence was available" not in projected
    assert "as-of unavailable" not in projected
    assert "- Trend context: Above long-term average (FMP, close 2026-07-25)" in projected


def test_reader_projection_omits_empty_internal_tables() -> None:
    projected = _render_reader_facing_live_analysis(
        "A fact-free analyst observation.\n\n"
        "| Context item | Value or finding | Source and as-of | Status/caveat |\n"
        "| Coverage note | No reviewed evidence was available | Computed from the saved evidence; as-of unavailable | unavailable |"
    )

    assert projected == "A fact-free analyst observation."


def test_reader_projection_removes_internal_provenance_vocabulary_from_legacy_prose() -> None:
    projected = _render_reader_facing_live_analysis(
        "Computed from the saved evidence, this frozen reviewed record remains descriptive."
    )

    assert projected == "this record remains descriptive."
    assert "frozen" not in projected.lower()
    assert "saved evidence" not in projected.lower()
    assert "reviewed record" not in projected.lower()
