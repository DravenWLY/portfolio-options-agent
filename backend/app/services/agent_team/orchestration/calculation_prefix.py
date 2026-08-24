"""The write-once deterministic calculation prefix (DFIG contract section 3).

One immutable tuple of v2 calculation results, built after the evidence package is
frozen and before any provider request exists. The SAME tuple composes the
Calculated figures section, seeds tool-mediated orchestration, and freezes
calculation provenance.

Why write-once matters more than the duplicated work it saves: two executions of
"the same" calculation are two chances to disagree. If the figures section and the
analyst evidence were computed separately, a reader could be shown one number
while the note reasoned about another, and every gate would pass because each half
is internally consistent. Executing once removes the possibility rather than
testing for it.

The builder receives the frozen evidence, the reviewed registry, and nothing else.
It reads no current account or market state, acquires no public evidence, calls no
provider, and inspects no model output.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.reports import SavedEvidencePackageRead
from app.services.agent_team.orchestration.deterministic_standalone import (
    _CALC_REQUESTING_ROLE,
    _CALC_TOOL_NAMES,
    _FRESHNESS_INVENTORY_ROLES,
)
from app.services.agent_team.dormant_rights import (
    P36_DORMANT_RIGHTS_POLICY,
    p36_dormant_rights_result,
)
from app.services.agent_team.tools import (
    ToolRegistryEntry,
    ToolRequest,
    ToolResult,
    default_tool_registry,
    execute_tool_request,
)
from app.services.agent_team.tools.envelopes import P36_CALC_TOOL_CONTRACT_VERSION_V2

P36_CALCULATION_PREFIX_CONTRACT_VERSION = "p36_calculation_prefix_v1"


@dataclass(frozen=True)
class P36CalculationInvocation:
    """One reviewed deterministic invocation, identified as the contract requires."""

    role_name: str
    tool_name: str
    invocation_args: tuple[tuple[str, str], ...] = ()

    @property
    def identity(self) -> tuple[str, str, tuple[tuple[str, str], ...]]:
        return (self.role_name, self.tool_name, self.invocation_args)


def p36_reviewed_calculation_invocations() -> tuple[P36CalculationInvocation, ...]:
    """Every calculation in the reviewed catalogue, plus per-role freshness.

    Taken from the standalone module's reviewed maps rather than retyped, so the
    catalogue cannot drift into two versions of "complete".
    """

    # calc_event_window IS included. It was excluded for a round on the reading
    # that a frozen tool result may never carry an evslot_ alias; that reading was
    # withdrawn once the four sites cited for it turned out to be reclassifiers
    # inside except blocks, not gates. No prohibition exists: a calc_event_window
    # result with evslot_ slot ids already reaches the frozen artifact on the live
    # path and validates. Excluding it cost the deterministic report its
    # instance-qualified event rows -- exactly the figures the label work exists to
    # make safe -- for a rule nobody had written.
    invocations = [
        P36CalculationInvocation(role_name=_CALC_REQUESTING_ROLE[tool_name], tool_name=tool_name)
        for tool_name in _CALC_TOOL_NAMES
    ]
    invocations.extend(
        P36CalculationInvocation(role_name=role_name, tool_name="calc_freshness_inventory")
        for role_name in _FRESHNESS_INVENTORY_ROLES
    )
    return tuple(invocations)


def build_p36_calculation_prefix(
    evidence: SavedEvidencePackageRead,
    *,
    registry: dict[str, ToolRegistryEntry] | None = None,
) -> tuple[ToolResult, ...]:
    """Execute the complete reviewed prefix once, at v2, from frozen evidence.

    v2 is passed EXPLICITLY. The execution seam downgrades to v1 by default, and a
    v1 envelope strips slot_id -- which silently removes instance identity, so a
    multi-instance fact could no longer be told from its siblings and would be
    dropped from the figures rather than labelled. Relying on a default here would
    make the figures section quietly incomplete.
    """

    active_registry = registry or default_tool_registry()
    results: list[ToolResult] = []
    for invocation in p36_reviewed_calculation_invocations():
        if invocation.tool_name in P36_DORMANT_RIGHTS_POLICY:
            results.append(
                p36_dormant_rights_result(
                    tool_name=invocation.tool_name,
                    role_name=invocation.role_name,
                )
            )
            continue
        results.append(
            execute_tool_request(
                ToolRequest(tool_name=invocation.tool_name, requesting_role=invocation.role_name),
                evidence=evidence,
                registry=active_registry,
                contract_version=P36_CALC_TOOL_CONTRACT_VERSION_V2,
            )
        )
    return tuple(results)


def p36_canonical_invocation_args(result: ToolResult) -> tuple[tuple[str, str], ...]:
    """The reviewed canonical invocation identity component of one result."""

    invocation_args = result.summary_payload.get("invocation_args")
    if not isinstance(invocation_args, dict):
        return ()
    return tuple(sorted((str(key), str(value)) for key, value in invocation_args.items()))


def p36_calculation_prefix_index(
    results: tuple[ToolResult, ...],
) -> dict[tuple[str, str, tuple[tuple[str, str], ...]], ToolResult]:
    """Index the prefix by reviewed invocation identity, failing closed on conflict.

    Two results sharing an identity but differing in payload cannot both be the
    answer, and picking either one would be position deciding identity -- the
    defect class this whole line of work exists to remove. It raises instead.
    """

    index: dict[tuple[str, str, tuple[tuple[str, str], ...]], ToolResult] = {}
    for result in results:
        if not result.tool_name.startswith("calc_"):
            continue
        identity = (result.role_name, result.tool_name, p36_canonical_invocation_args(result))
        existing = index.get(identity)
        if existing is not None and existing.summary_payload != result.summary_payload:
            raise ValueError("p36 calculation prefix holds conflicting duplicate invocations")
        index[identity] = result
    return index


def p36_prefix_result_for(
    index: dict[tuple[str, str, tuple[tuple[str, str], ...]], ToolResult],
    *,
    role_name: str,
    tool_name: str,
    invocation_args: tuple[tuple[str, str], ...] = (),
) -> ToolResult:
    """Resolve one precomputed result, or fail closed.

    There is no recompute fallback and no positional match. A caller that asks for
    an identity the prefix does not hold is asking for a calculation nobody froze,
    and answering it from current state would put an unfrozen number in a frozen
    report.
    """

    result = index.get((role_name, tool_name, invocation_args))
    if result is None:
        raise ValueError("p36 calculation prefix has no result for the requested reviewed identity")
    if result.contract_version != P36_CALC_TOOL_CONTRACT_VERSION_V2:
        raise ValueError("p36 calculation prefix result is not a v2 calculation envelope")
    return result
