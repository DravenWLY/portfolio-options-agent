"""The summary builder is a pure function of its inputs.

Pinned permanently, independent of how it surfaced. Deliberate; decided in
review -- do not remove. In production the process is long-lived and serves many
users' reports in sequence,
so a builder that retained DATA between calls would be cross-report contamination
-- a privacy defect no gate would catch, because every gate examines one report
and finds it internally consistent.

This surfaced from a test-ordering interaction, and the question it had to settle
was which of two very different things it was: a retained function or module
BINDING, which is test hygiene, or retained DATA, which blocks a live run. The
answer is binding-shaped -- these assertions all hold -- but the property is worth
holding regardless, because the cheap way to discover otherwise is a failing test
and the expensive way is a report that carries another user's state.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from tests.services.agent_team import test_p36_calculation_foundation as foundation

from app.services.agent_team.orchestration import tool_mediated_runner as runner
from app.services.agent_team.orchestration.tool_mediated_runner import (
    build_tool_mediated_agent_team_summary,
)

REPORT_AT = datetime(2026, 6, 1, tzinfo=UTC)
UNSAFE_SYNTHESIS = "You should buy because this is safe to trade."


def _deterministic(evidence) -> str:
    summary = build_tool_mediated_agent_team_summary(evidence, report_generated_at=REPORT_AT)
    return json.dumps(summary.model_dump(mode="json"), sort_keys=True)


def _live_run(evidence) -> None:
    atoms = [
        {
            "function": atom.function,
            "claim_type": atom.claim_type,
            "text": atom.text,
            # A well-formed reference that was never offered, so the run exercises
            # the fact-contract failure path rather than a clean acceptance.
            **({"fact_references": ["C9I1F1"]} if atom.function == "scope_coverage" else {}),
        }
        for atom in foundation._n4_atoms_for_role("risk_management_agent", 13)
    ]
    provider = foundation._P36RiskLoopProvider(note_sequence=(json.dumps({"atoms": atoms}),) * 4)
    build_tool_mediated_agent_team_summary(
        evidence,
        report_generated_at=REPORT_AT,
        llm_provider=provider,
        p36_risk_live_enabled=True,
    )


def test_a_result_depends_only_on_its_own_input() -> None:
    """Running a DIFFERENT report in between must not change this one."""

    first = foundation._public_calculation_evidence(include_eod=True)
    second = foundation._public_calculation_evidence(include_eod=False)

    before = _deterministic(second)
    _deterministic(first)
    after = _deterministic(second)

    assert before == after


def test_a_live_run_does_not_contaminate_a_later_deterministic_run() -> None:
    """The live path holds provider state; none of it may reach the next report."""

    evidence = foundation._public_calculation_evidence(include_eod=True)

    before = _deterministic(evidence)
    _live_run(evidence)
    after = _deterministic(evidence)

    assert before == after


def test_the_validation_backstop_still_fires_after_a_live_run() -> None:
    """The specific symptom that raised the question, pinned directly.

    An unsafe synthesis must still be caught after a live run has happened in the
    same process. If this ever fails, the backstop is order-dependent, and an
    order-dependent safety gate is not a gate.
    """

    evidence = foundation._public_calculation_evidence(include_eod=True)
    _live_run(evidence)

    original = runner._synthesis_markdown
    runner._synthesis_markdown = lambda *_args, **_kwargs: UNSAFE_SYNTHESIS
    try:
        summary = build_tool_mediated_agent_team_summary(evidence, report_generated_at=REPORT_AT)
    finally:
        runner._synthesis_markdown = original

    assert summary.report_status == "validation_failed"
    assert "you should" not in json.dumps(summary.model_dump(mode="json")).lower()
