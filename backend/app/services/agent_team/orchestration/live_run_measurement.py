"""Private live-run measurement carrier assembly (MEASURE-2).

Instrumentation OBSERVES reviewed execution. It does not change the prompt, the
offered facts, the resolver, gate order, the recovery budget, provider routing,
role order or the report outcome, and nothing here is ever consulted to make a
dispatch, re-ask, retry, gate, routing, recovery, composition or persistence
decision.

Two properties carry that, and both are structural rather than procedural.

FAIL-SAFE BY ENTRY POINT. No recorder method raises into its caller. A defect in
measurement code that could propagate would put instrumentation on the report's
critical path -- the loop would take an exception handler it would not otherwise
take, and a measured run would end differently from an unmeasured one. Each entry
point swallows, self-disables, and returns something harmless; a disabled recorder
omits the carrier at freeze. The containment lives HERE, in three methods, and not
at the call sites: call-site guards are correct until the ninth call site is added
without one.

SEPARATION OF WRITE FROM ASSEMBLY. The bounded loops hold a
:class:`P36LiveRunMeasurementRecorder`, which is four write closures and nothing
else -- no store, no records, no bound receiver that reaches either. Assembly
lives on :class:`P36LiveRunMeasurementStore`, which the loops never see. Python
offers no true privacy and a determined caller could still walk a closure cell;
what this buys is that reaching measured content from inside a loop cannot happen
by accident or by a plausible-looking refactor.

The carrier is assembled ONCE, after the run, from the same in-memory objects that
produced the provider attempts and the final role findings. It is never
reconstructed from prose or from a saved report.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from app.schemas.reports import (
    P36_MEASURED_ANALYST_ROLE_ORDER,
    P36_MEASUREMENT_INVALID_RESPONSE_OUTCOME_CODES,
    P36_MEASUREMENT_RUN_HEALTH_OUTCOME_CODES,
    SavedP36LiveRunMeasurementRead,
)


@dataclass(frozen=True)
class P36ReferenceCounts:
    """One attempt's model-reference funnel, in the contract's own terms (5).

    ``omitted`` is DEFINED as eligible minus selected: an eligible offered fact the
    model did not select. It does not mean "not consumed". A selected reference can
    fail resolution or whole-note acceptance without being relabelled as omitted,
    and relabelling it would charge the model for a backend rejection.
    """

    eligible: int = 0
    submitted_occurrence: int = 0
    submitted_distinct: int = 0
    selected_eligible_distinct: int = 0
    resolved_occurrence: int = 0
    resolved_distinct: int = 0
    consumed_distinct: int = 0
    omitted_distinct: int = 0


def p36_reference_counts(
    *,
    eligible_refs: frozenset[str],
    submitted_refs: tuple[str, ...],
    resolved_refs: frozenset[str],
    accepted: bool,
) -> P36ReferenceCounts:
    """Count one attempt's funnel from the offered, submitted and resolved sets.

    ``consumed`` is nonzero only for an ACCEPTED attempt. Consumption is defined
    against the accepted role composition, and a rejected note has no accepted
    composition to be inserted into. For an accepted attempt consumed equals
    resolved as a consequence of contract 6 totality, which already required every
    resolved reference to appear exactly once in the composed section -- it is a
    theorem of acceptance, not an assumption made here.
    """

    submitted_distinct = frozenset(submitted_refs)
    selected_eligible = submitted_distinct & eligible_refs
    resolved_distinct = resolved_refs & submitted_distinct
    return P36ReferenceCounts(
        eligible=len(eligible_refs),
        submitted_occurrence=len(submitted_refs),
        submitted_distinct=len(submitted_distinct),
        selected_eligible_distinct=len(selected_eligible),
        resolved_occurrence=sum(1 for reference in submitted_refs if reference in resolved_distinct),
        resolved_distinct=len(resolved_distinct),
        consumed_distinct=len(resolved_distinct) if accepted else 0,
        omitted_distinct=len(eligible_refs) - len(selected_eligible),
    )


P36_MEASUREMENT_PROVIDER_STATUS_CODES: frozenset[str] = (
    P36_MEASUREMENT_RUN_HEALTH_OUTCOME_CODES | P36_MEASUREMENT_INVALID_RESPONSE_OUTCOME_CODES
)


def p36_measurement_provider_status_code(status: str) -> str:
    """Map a non-ok provider status onto its outcome code (MEASURE-2 4.4, 4.5).

    The reviewed provider-status vocabulary and the run-health/invalid-response
    outcome classes are the same words, so a status IS its outcome code and needs
    no translation table that could drift. Anything outside the vocabulary lands on
    the residual ``failed``, which is excluded from every model denominator: an
    unrecognised status establishes no model-analyzable output, and guessing which
    class it belongs to would put unknown behaviour into a measured population.
    """

    return status if status in P36_MEASUREMENT_PROVIDER_STATUS_CODES else "failed"


@dataclass(frozen=True)
class _RecordedAttempt:
    role_name: str
    attempt_index: int
    role_attempt_number: int
    outcome_code: str
    # None means the funnel could not be observed for this attempt. It is NOT
    # zero: a carrier that turned an unobserved attempt into zeroes would report
    # a model that submitted nothing, which is a claim about model behaviour the
    # run never made.
    counts: P36ReferenceCounts | None
    fact_contract_failure_counts: tuple[tuple[str, int], ...]


@dataclass
class _MeasurementState:
    attempts: list[_RecordedAttempt] = field(default_factory=list)
    role_outcomes: dict[str, str] = field(default_factory=dict)
    next_attempt_index: int = 0
    disabled: bool = False
    sealed: bool = False


class P36MeasurementSealedError(RuntimeError):
    """Signals a write after the carrier was assembled.

    Internal to instrumentation. It never reaches a caller: the recorder entry
    point swallows it and disables measurement, because a late write means the
    record would describe an attempt the frozen artifact never carried.
    """


def _allocate_attempt_index(state: _MeasurementState, role_name: str) -> int:
    if state.sealed:
        raise P36MeasurementSealedError("the measurement carrier is already assembled")
    attempt_index = state.next_attempt_index
    state.next_attempt_index += 1
    return attempt_index


def _append_attempt(
    state: _MeasurementState,
    role_name: str,
    attempt_index: int,
    outcome_code: str,
    counts: P36ReferenceCounts | None,
    fact_contract_failure_counts: tuple[tuple[str, int], ...],
) -> None:
    if state.sealed:
        raise P36MeasurementSealedError("the measurement carrier is already assembled")
    state.attempts.append(
        _RecordedAttempt(
            role_name=role_name,
            attempt_index=attempt_index,
            role_attempt_number=sum(1 for attempt in state.attempts if attempt.role_name == role_name) + 1,
            outcome_code=outcome_code,
            counts=counts,
            fact_contract_failure_counts=fact_contract_failure_counts,
        )
    )


def _record_role_outcome(state: _MeasurementState, role_name: str, outcome_code: str) -> None:
    if state.sealed:
        raise P36MeasurementSealedError("the measurement carrier is already assembled")
    state.role_outcomes[role_name] = outcome_code


class P36LiveRunMeasurementRecorder:
    """Write-only measurement sink handed to the bounded analyst loops.

    Every public method WRITES and every one of them is fail-safe. ``begin_attempt``
    returns the freshly allocated index because the provider run has to be stamped
    with it at construction, and an allocation is not a reading of measured
    behaviour: the number exists before any outcome does. It returns None when
    measurement is disabled, which the callers already treat as "not measured".

    The recorder holds four closures. It has no attribute that is the store, the
    records, or a bound method of either.
    """

    __slots__ = ("_allocate", "_append", "_role_outcome", "_disable")

    def __init__(
        self,
        allocate: Callable[[str], int],
        append: Callable[[str, int, str, P36ReferenceCounts | None, tuple[tuple[str, int], ...]], None],
        role_outcome: Callable[[str, str], None],
        disable: Callable[[], None],
    ) -> None:
        self._allocate = allocate
        self._append = append
        self._role_outcome = role_outcome
        self._disable = disable

    def begin_attempt(self, role_name: str) -> int | None:
        """Allocate the index for a note-evaluating attempt, or None if disabled."""

        try:
            return self._allocate(role_name)
        except Exception:  # noqa: BLE001 - instrumentation must never reach the loop
            self._self_disable()
            return None

    def record_attempt(
        self,
        role_name: str,
        attempt_index: int,
        *,
        outcome_code: str,
        counts: P36ReferenceCounts | None = None,
        fact_contract_failure_counts: tuple[tuple[str, int], ...] = (),
    ) -> None:
        """Freeze one attempt's outcome and funnel counts."""

        try:
            self._append(role_name, attempt_index, outcome_code, counts, fact_contract_failure_counts)
        except Exception:  # noqa: BLE001 - instrumentation must never reach the loop
            self._self_disable()

    def record_role_outcome(self, role_name: str, *, outcome_code: str) -> None:
        """Freeze the role-final outcome the run actually concluded with."""

        try:
            self._role_outcome(role_name, outcome_code)
        except Exception:  # noqa: BLE001 - instrumentation must never reach the loop
            self._self_disable()

    def _self_disable(self) -> None:
        # Even the disable path is contained. If it fails there is nothing further
        # to do about it here, and raising would defeat the whole point.
        try:
            self._disable()
        except Exception:  # noqa: BLE001 - pragma: no cover
            pass


class P36LiveRunMeasurementStore:
    """Holds the recorded run and assembles the carrier. The loops never hold it."""

    __slots__ = ("_state",)

    def __init__(self) -> None:
        self._state = _MeasurementState()

    def recorder(self) -> P36LiveRunMeasurementRecorder:
        """A write-only handle bound to this store's state by closure, not reference."""

        state = self._state

        def allocate(role_name: str) -> int:
            return _allocate_attempt_index(state, role_name)

        def append(
            role_name: str,
            attempt_index: int,
            outcome_code: str,
            counts: P36ReferenceCounts | None,
            fact_contract_failure_counts: tuple[tuple[str, int], ...],
        ) -> None:
            _append_attempt(state, role_name, attempt_index, outcome_code, counts, fact_contract_failure_counts)

        def role_outcome(role_name: str, outcome_code: str) -> None:
            _record_role_outcome(state, role_name, outcome_code)

        def disable() -> None:
            state.disabled = True

        return P36LiveRunMeasurementRecorder(allocate, append, role_outcome, disable)


def p36_build_live_run_measurement(
    store: P36LiveRunMeasurementStore,
    *,
    floor_eligible_figure_count: int,
) -> SavedP36LiveRunMeasurementRead | None:
    """Assemble and validate the carrier once, or return None (MEASURE-2 9).

    A missing counter, outcome, attempt join or final-role match prevents the
    carrier from being ATTACHED. It must not invent zeroes and must not drop only
    the bad role: a carrier holding three honest roles and one invented one reads
    exactly like a complete measurement, and the reader cannot tell them apart.

    Returning None means NOT MEASURED. The report itself is untouched -- a
    measurement failure never mutates, fails, or blocks an otherwise valid report,
    it only makes that run ineligible for measurement acceptance.
    """

    state = store._state
    state.sealed = True
    if state.disabled:
        # Something in instrumentation failed and was swallowed so the run could
        # continue untouched. What it did NOT do is leave a record worth trusting.
        return None
    roles = []
    for role_name in P36_MEASURED_ANALYST_ROLE_ORDER:
        final_outcome = state.role_outcomes.get(role_name)
        if final_outcome is None:
            # A role the instrumented lane never concluded cannot be described. The
            # carrier is all four roles or nothing.
            return None
        attempts = tuple(attempt for attempt in state.attempts if attempt.role_name == role_name)
        if any(attempt.counts is None for attempt in attempts):
            # A missing counter prevents attachment. It is not filled in.
            return None
        final_attempt = attempts[-1] if attempts else None
        accepted = final_outcome == "accepted"
        consumed = (
            final_attempt.counts.consumed_distinct
            if accepted and final_attempt is not None and final_attempt.counts is not None
            else 0
        )
        roles.append(
            {
                "role_name": role_name,
                "final_outcome_code": final_outcome,
                "final_attempt_index": final_attempt.attempt_index if final_attempt else None,
                "final_model_reference_consumed_count": consumed,
                "final_role_section_figure_count": consumed,
                "attempts": tuple(_attempt_payload(attempt) for attempt in attempts),
            }
        )
    try:
        return SavedP36LiveRunMeasurementRead(
            floor_eligible_figure_count=floor_eligible_figure_count,
            roles=tuple(roles),
        )
    except (ValueError, TypeError):
        return None


def _attempt_payload(attempt: _RecordedAttempt) -> dict[str, object]:
    counts = attempt.counts or P36ReferenceCounts()
    return {
        "attempt_index": attempt.attempt_index,
        "role_attempt_number": attempt.role_attempt_number,
        "outcome_code": attempt.outcome_code,
        "model_reference_eligible_count": counts.eligible,
        "model_reference_submitted_occurrence_count": counts.submitted_occurrence,
        "model_reference_submitted_distinct_count": counts.submitted_distinct,
        "model_reference_selected_eligible_distinct_count": counts.selected_eligible_distinct,
        "model_reference_resolved_occurrence_count": counts.resolved_occurrence,
        "model_reference_resolved_distinct_count": counts.resolved_distinct,
        "model_reference_consumed_distinct_count": counts.consumed_distinct,
        "model_reference_omitted_distinct_count": counts.omitted_distinct,
        "fact_contract_failure_counts": tuple(
            {"cause": cause, "count": count} for cause, count in attempt.fact_contract_failure_counts
        ),
    }
