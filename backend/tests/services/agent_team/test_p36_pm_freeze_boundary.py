"""The PM gate failure code is checked where it becomes a frozen fact.

p36_pm_gate_failure_code protects only callers that choose to use it. A code
reaching _tool_run_artifact_payload has already escaped every one of them, so the
check exists there too -- the last point before the value stops being a variable
and becomes something a reader will be shown forever.

Historical DESERIALIZATION is deliberately untouched and pinned elsewhere:
rejecting the old value on read would make a saved review unreadable, which is a
worse failure than the one this prevents.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime

import pytest

from tests.services.agent_team import test_p36_calculation_foundation as foundation

from app.services.agent_team.orchestration import tool_mediated_runner as runner
from app.services.agent_team.orchestration.tool_mediated_runner import _tool_run_artifact_payload

_FROZEN_AT = datetime(2026, 6, 1, tzinfo=UTC)


def _minimal_run_state():
    """A run state assembled from primitives, NOT from the full orchestrator.

    Calling run_tool_mediated_agent_team here reintroduces a cross-test
    interaction that breaks the validation backstop in another module when the
    whole suite runs. Building the state directly exercises the freeze boundary
    just as well and leaves no residue.
    """

    from app.services.agent_team.auditing.evidence_auditor import audit_findings
    from app.services.agent_team.orchestration.models import ToolMediatedRunState
    from app.services.agent_team.tools import default_tool_registry

    evidence = foundation._public_calculation_evidence(include_eod=True)
    registry = default_tool_registry()
    catalog = runner.build_evidence_catalog(evidence, registry)
    auditor, _audited = audit_findings((), {}, {})
    return ToolMediatedRunState(
        catalog=catalog,
        plan=runner.build_planner_plan(catalog),
        tool_results=(),
        audited_findings=(),
        auditor=auditor,
        open_questions=(),
    )

def test_the_artifact_freeze_boundary_rejects_the_historical_pm_code() -> None:
    """NEW EMISSION is stopped where it becomes a frozen fact.

    p36_pm_gate_failure_code protects only callers that choose to use it. A code
    reaching _tool_run_artifact_payload has already escaped every one of them, so
    the check has to exist here too -- this is the last point before the value
    stops being a variable and becomes something a reader will be shown forever.

    Historical DESERIALIZATION is deliberately untouched and pinned separately:
    rejecting the old value on read would make a saved review unreadable, which is
    a worse failure than the one this prevents.
    """

    run_state = _minimal_run_state()

    with pytest.raises(ValueError, match="historical-only"):
        _tool_run_artifact_payload(
            dataclasses.replace(run_state, pm_gate_failure_code="note_fact_contract"),
            synthesis_refs=(),
            warning_codes=(),
            frozen_at=_FROZEN_AT,
        )


@pytest.mark.parametrize("code", (None, "fact_namespace_not_addressable", "structure_contract_blocked"))
def test_the_artifact_freeze_boundary_accepts_approved_codes(code: str | None) -> None:
    """The boundary must not be a blanket refusal: absent and approved codes freeze."""

    artifact = _tool_run_artifact_payload(
        dataclasses.replace(_minimal_run_state(), pm_gate_failure_code=code),
        synthesis_refs=(),
        warning_codes=(),
        frozen_at=_FROZEN_AT,
    )

    assert artifact.pm_gate_failure_code == code
