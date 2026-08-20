"""Explicit logging configuration for this application's own diagnostic loggers.

Nothing in this app called basicConfig, dictConfig or setLevel, so Python's
default applied: root at WARNING with no handlers, and only WARNING and above
reaching logging.lastResort. The provider-failure lines are WARNING and emitted;
the run-shape lines are INFO and were discarded before anyone could read them.
The diagnostics existed, were correct, and were unreadable -- the same shape as
the defects they were added to expose.

SCOPED ON PURPOSE. This raises the level and attaches a handler for exactly one
logger subtree, `app.agent_team`. It does not touch the root logger and does not
touch any third-party logger. This is a fintech application whose dependencies
handle holdings, account identifiers and provider payloads; raising a level
globally would start emitting from libraries nobody here has audited, and an
unaudited DEBUG line from an HTTP client is a data-exposure incident rather than
a diagnostic.

No environment variable gates this. Whether operator diagnostics are readable is
a reviewed property of the deployment, not a runtime toggle someone can flip
without review -- and a toggle would reintroduce exactly the failure being fixed,
where the code is correct and the output silently is not.
"""

from __future__ import annotations

import logging
import re
import sys
from typing import Literal

# A LOGGER namespace, not an import path: the package is app.services.agent_team.
# Both diagnostic loggers live under it -- app.agent_team.run for run shape and
# app.agent_team.provider for provider failures.
AGENT_TEAM_LOGGER_NAME = "app.agent_team"

_HANDLER_NAME = "app-agent-team-stdout"


def configure_agent_team_logging(*, level: int = logging.INFO) -> logging.Logger:
    """Make this application's agent-team diagnostics reach stdout.

    Idempotent: the handler is identified by name and never added twice, so
    repeated calls under `uvicorn --reload` cannot produce duplicate lines.

    Propagation is deliberately left enabled. Records still reach the root logger,
    so a deployment that later configures centralized logging collects these lines
    too. That cannot double-print today because root has no handlers, and
    lastResort only fires when no handler was found anywhere in the chain.
    """

    logger = logging.getLogger(AGENT_TEAM_LOGGER_NAME)
    logger.setLevel(level)
    if any(getattr(handler, "name", None) == _HANDLER_NAME for handler in logger.handlers):
        return logger
    handler = logging.StreamHandler(sys.stdout)
    handler.name = _HANDLER_NAME
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    logger.addHandler(handler)
    return logger


# --- pipeline trace ----------------------------------------------------------
#
# A ladder, not scaffolding. A pipeline that silently emits a fraction of what it
# produced is a defect whether or not someone is debugging it today, and the next
# person to hit one deserves the ladder rather than a week of bisecting. These
# lines are part of the product's traceability, not a temporary probe.

TRACE_LOGGER_NAME = "app.agent_team.trace"

_TRACE_LOGGER = logging.getLogger(TRACE_LOGGER_NAME)

# Closed. A stage is a position in the pipeline, never a caller-supplied label.
PipelineStage = Literal[
    "summary_composed",
    "artifact_frozen",
    "reader_model",
    "api_projection",
]

_STAGE_LINE = "agent_team.stage stage=%s roles_in=%d roles_out=%d roles=%s statuses=%s"
_FIGURES_LINE = "agent_team.figures rows=%d empty_reason=%s calc_results=%d calc_at_v2=%d"

_UNRECOGNISED = "unrecognised"


def _known_roles() -> frozenset[str]:
    # Imported lazily and only for MEMBERSHIP. Keeping it out of module import
    # keeps this module free of any dependency on the services layer, so schemas
    # and routes can both import it without a cycle.
    from app.services.agent_team.llm_clients.contracts import AGENT_TEAM_ROLES

    return frozenset(AGENT_TEAM_ROLES)


def _known_statuses() -> frozenset[str]:
    return frozenset({"completed", "unavailable", "skipped", "gated", "validation_failed"})


def _known_empty_reasons() -> frozenset[str]:
    return frozenset(
        {
            "no_calculation_results",
            "calculation_contract_version_mismatch",
            "all_rows_suppressed_by_identity_conflict",
            "no_renderable_rows",
        }
    )


def _safe_names(values: tuple[str, ...], allowed: frozenset[str]) -> str:
    """Membership, not sanitisation. A value that is not in the closed vocabulary
    is COUNTED, never echoed -- so a section body, a symbol or an amount reaching a
    call site by mistake cannot appear in a log line, only inflate a tally."""

    kept = tuple(value for value in values if value in allowed)
    unknown = len(values) - len(kept)
    parts = list(dict.fromkeys(kept))
    if unknown:
        parts.append(f"{_UNRECOGNISED}x{unknown}")
    return ",".join(parts) if parts else "none"


def log_pipeline_stage(
    *,
    stage: PipelineStage,
    roles_in: int,
    roles_out: int,
    role_names: tuple[str, ...] = (),
    status_counts: tuple[tuple[str, int], ...] = (),
) -> None:
    """One line per stage boundary: what it received, what it emitted.

    Counts and closed-vocabulary names only. There is no free-text parameter and
    no **kwargs, so no call site can pass prose, a section body, a holding, an
    amount or an account identifier -- the same discipline as log_provider_failure,
    for the same reason.
    """

    roles = _safe_names(tuple(role_names), _known_roles())
    allowed_statuses = _known_statuses()
    pairs = tuple(
        (status if status in allowed_statuses else _UNRECOGNISED, int(count))
        for status, count in status_counts
    )
    statuses = ",".join(f"{status}={count}" for status, count in pairs) if pairs else "none"
    _TRACE_LOGGER.info(_STAGE_LINE, stage, int(roles_in), int(roles_out), roles, statuses)


def log_deterministic_figures_outcome(
    *,
    figure_row_count: int,
    empty_reason: str | None,
    calc_result_count: int = 0,
    calc_at_contract_v2_count: int = 0,
) -> None:
    """The empty reason is already recorded in the frozen carrier, where only a
    code audit can read it. This puts it where an operator can.

    The two counts separate the causes that `no_calculation_results` cannot:
      calc_results=0                 no calculation tool ran on this path at all
      calc_results=N, calc_at_v2=0   they ran and were filtered by contract version
      calc_results=N, calc_at_v2=N   they ran, were kept, and produced no row
    """

    reason = (
        "none"
        if empty_reason is None
        else empty_reason
        if empty_reason in _known_empty_reasons()
        else _UNRECOGNISED
    )
    _TRACE_LOGGER.info(
        _FIGURES_LINE,
        int(figure_row_count),
        reason,
        int(calc_result_count),
        int(calc_at_contract_v2_count),
    )


# Closed, and complete as of this change: there are exactly three sites that build
# a skipped RoleFindingSet, and these are every reason they can carry.
#   role_not_planned                      the role was never planned for this run
#   live_provider_*                       a provider call failed or fell back
#   public_*_context_unavailable          a public role received nothing citable
#   public_evidence_* / no_reviewed_*     why that projection had nothing citable
_SKIP_REASONS = frozenset(
    {
        "role_not_planned",
        "live_provider_provider_auth_error",
        "live_provider_provider_timeout",
        "live_provider_rate_limited",
        "live_provider_quota_exceeded",
        "live_provider_safety_fallback",
        "live_provider_unavailable",
        "public_news_context_unavailable",
        "public_technical_context_unavailable",
        "public_fundamentals_context_unavailable",
        "public_evidence_not_available",
        "no_reviewed_public_evidence",
        "public_evidence_not_applicable",
        "public_evidence_unavailable",
    }
)

_SKIP_LINE = "agent_team.role_skipped role=%s reason=%s"

# Fact-contract CAUSE names are produced by the N4 rule set rather than by a single
# Literal, so they are admitted by shape instead of by list: lowercase snake_case
# identifiers only. That rejects prose, a symbol, an amount and an account
# identifier, which is what the constraint is for, while not silently blanking a
# cause the rule set adds later -- an `unrecognised` cause would cost the run the
# very attribution it was collected for.
_REASON_CODE_SHAPE = re.compile(r"^[a-z][a-z0-9_]{2,63}$")


def log_role_skipped(*, role_name: str, reason: str | None) -> None:
    """Why one role produced no analysis, at the point the run knows it.

    The reason was already computed into unavailable_reason and then rendered
    nowhere and logged nowhere, so a reader saw a missing section and an operator
    saw nothing at all.

    Membership, as everywhere else here. If a future skip path adds a reason not
    in the set above this prints `unrecognised` rather than echoing it -- the role
    name still identifies which path to look at, and the set gains one entry.
    """

    role = role_name if role_name in _known_roles() else _UNRECOGNISED
    if reason is None:
        safe = "none"
    else:
        safe = reason if reason in _SKIP_REASONS else _UNRECOGNISED
    _TRACE_LOGGER.info(_SKIP_LINE, role, safe)


_OUTCOME_LINE = "agent_team.role_outcome role=%s outcome=%s causes=%s"


def _known_outcomes() -> frozenset[str]:
    """The measurement carrier's own closed outcome vocabulary, reused rather than
    restated. It already enumerates every code an attempt resolution can produce
    -- accepted, the content-contract codes, the structural pre-dispatch codes,
    run health and the invalid/safety codes -- and _record_attempt_measurement
    already validates against it. A second list here could only drift from it.
    """

    from typing import get_args

    from app.schemas.reports import P36MeasurementOutcomeCode

    # Two additions, and both are role-level facts the ATTEMPT vocabulary has no
    # word for, rather than gaps in it:
    #   withheld_by_review   an analysis_status the note-attempt codes do not carry
    #   no_note_attempt      the role never reached a note attempt at all, which is
    #                        the ordinary deterministic path and must not be
    #                        reported as `unrecognised` -- an unreadable diagnostic
    #                        is the failure this whole ladder exists to end
    return frozenset(get_args(P36MeasurementOutcomeCode)) | {"withheld_by_review", "no_note_attempt"}


def log_role_outcome(
    *,
    role_name: str,
    outcome: str,
    causes: tuple[tuple[str, int], ...] = (),
) -> None:
    """What our own gates decided about one role's note.

    Emitted for EVERY role, accepted ones included. Only-failures cannot
    distinguish a role that passed from one that never reached the gate, and that
    ambiguity is what made three consecutive runs unreadable.

    `causes` carries fact-contract attribution as (cause, count) pairs: WHICH RULE
    failed and how many times, never a fact value and never note text. The cause
    names are closed by the same membership rule as everything else here.
    """

    role = role_name if role_name in _known_roles() else _UNRECOGNISED
    known = _known_outcomes()
    safe_outcome = outcome if outcome in known else _UNRECOGNISED
    pairs = tuple(
        (cause if cause in known or _REASON_CODE_SHAPE.fullmatch(str(cause)) else _UNRECOGNISED, int(count))
        for cause, count in causes
    )
    rendered = ",".join(f"{cause}={count}" for cause, count in pairs) if pairs else "none"
    _TRACE_LOGGER.info(_OUTCOME_LINE, role, safe_outcome, rendered)


# Shaped against the GRAMMAR, not against "looks like an identifier".
#
# The reviewed form is C<n>I<n>F<n>, so a near-miss is built from those three
# letters and digits: c1i2f3, C0I1F1, CI1F1, C1-I2-F3, CI1F1:. Admitting a general
# alphanumeric class instead lets CANARY-ACCT-9931 through verbatim -- it is short,
# has no whitespace, and is exactly the account identifier that must never appear.
# So the class is restricted to the grammar's own letters, and a candidate must
# carry at least one of them AND at least one digit. That drops an amount like
# 98765.43 (no grammar letter), a share count like 412, a symbol, and anything
# with a space, while every plausible near-miss still prints in full.
_SAFE_REFERENCE_SHAPE = re.compile(r"^[CIFcif0-9_.:-]{2,16}$")
_GRAMMAR_LETTERS = frozenset("CIFcif")


def _is_reference_shaped(value: str) -> bool:
    return bool(
        _SAFE_REFERENCE_SHAPE.fullmatch(value)
        and any(character in _GRAMMAR_LETTERS for character in value)
        and any(character.isdigit() for character in value)
    )

_REFERENCE_VERBATIM_LINE = "agent_team.reference_malformed role=%s reference=%s"
_REFERENCE_SHAPE_LINE = "agent_team.reference_malformed role=%s shape=len:%d classes:%s"


def _character_classes(value: str) -> str:
    classes = []
    if any(character.isupper() for character in value):
        classes.append("upper")
    if any(character.islower() for character in value):
        classes.append("lower")
    if any(character.isdigit() for character in value):
        classes.append("digit")
    if any(character.isspace() for character in value):
        classes.append("space")
    if any(not character.isalnum() and not character.isspace() for character in value):
        classes.append("punct")
    return "+".join(classes) if classes else "empty"


def log_malformed_fact_reference(*, role_name: str, reference: object) -> None:
    """What the model actually emitted, when it is safe to say so.

    A malformed reference is arbitrary model output, and Risk and the portfolio
    manager see portfolio evidence, so this is not an echo channel. A string is
    reproduced VERBATIM only if it matches a short, whitespace-free, alphanumeric
    plus [_.:-] shape -- which every near-miss of the grammar does, and which no
    holding, amount, account identifier or sentence does.

    Anything else is CHARACTERISED instead: length and which character classes
    were present, never the string. That still separates "the model wrote a
    sentence here" from "the model wrote a 40-character identifier" without
    reproducing either.
    """

    role = role_name if role_name in _known_roles() else _UNRECOGNISED
    if isinstance(reference, str) and _is_reference_shaped(reference):
        _TRACE_LOGGER.info(_REFERENCE_VERBATIM_LINE, role, reference)
        return
    if isinstance(reference, str):
        _TRACE_LOGGER.info(_REFERENCE_SHAPE_LINE, role, len(reference), _character_classes(reference))
        return
    # Not a string at all -- the contract permits none of null, a scalar, a nested
    # object or a list member of another type, and naming the shape is enough.
    _TRACE_LOGGER.info(_REFERENCE_SHAPE_LINE, role, 0, f"not_a_string:{type(reference).__name__}")


_YIELD_LINE = (
    "agent_team.reference_yield role=%s offered=%d atoms=%d referenced=%d resolved=%d "
    "grounded_required=%d/%d"
)


def log_reference_yield(
    *,
    role_name: str,
    offered_count: int,
    retained_atom_count: int,
    referenced_atom_count: int,
    resolved_reference_count: int,
    grounded_required_count: int,
    required_function_count: int,
) -> None:
    """Whether the model used the facts it was given.

    The gates guarantee the model never lies. Nothing guarantees it says anything:
    fact references are optional, so a note that cites nothing passes the fact
    contract trivially -- there is nothing to validate -- and can be fluent,
    truthful and entirely about the evidence container rather than the instrument.

    These three counts separate two opposite fixes:
      offered>0, referenced=0   the model ignores facts it was given
      offered=0                 no facts reach the role at all, upstream

    THESE ARE NOT A RATIO. `offered` counts FACTS and `referenced` counts ATOMS, so
    their ceiling is `atoms`, not `offered`. Without `atoms` a zero cannot separate
    a thirteen-atom note that cited nothing from a one-atom note that cited
    nothing, and those carry very different weight.

    `resolved` means PRESENT IN THE OFFERED MAPPING -- membership, and nothing
    more. Same-role ownership and function binding are checked later by
    n4_authorized_atom_facts, so a reference counted here can still be refused.
    The word means the stricter thing elsewhere in the runner; here it does not.

    `grounded_required` is required functions carrying at least one such reference,
    over the required count. It exists because every other count on this line is
    per ROLE while the redundancy floor operates per FUNCTION: six references piled
    on one function read as healthy role-level yield while three required functions
    rest on nothing. It uses the SAME membership meaning of resolved as the field
    above it -- one line may not spend one word two ways.

    Counts only. No fact key, no fact value, no atom text -- there is no parameter
    that could carry one.
    """

    _TRACE_LOGGER.info(
        _YIELD_LINE,
        role_name if role_name in _known_roles() else _UNRECOGNISED,
        int(offered_count),
        int(retained_atom_count),
        int(referenced_atom_count),
        int(resolved_reference_count),
        int(grounded_required_count),
        int(required_function_count),
    )
