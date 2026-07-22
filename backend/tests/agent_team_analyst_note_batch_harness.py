"""Offline-only AnalystNote batch diagnostics.

This harness deliberately mirrors the runtime note rules without calling the
short-circuiting validator. It exists only under ``tests`` so production
validation, runner behavior, and persisted artifacts remain unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal

from app.services.agent_team.auditing import analyst_note as note_rules
from app.services.agent_team.auditing.v3_value_gates import ADVICE_BOUNDARY_FLAG, _advice_boundary_flag
from app.services.agent_team.llm_clients.contracts import LLM_PROVIDER_STATUSES, find_secret_like_values


_ROLE_CODES = frozenset(
    {"risk_management_agent", "technical_analyst", "fundamentals_analyst", "news_analyst", "unknown"}
)
_FINISH_REASONS = frozenset({"none", "stop", "length", "unknown"})
_ITEM_OUTCOME_CODES = frozenset({"accepted", *note_rules._NOTE_FAILURE_CODES})
_WORD_RE = re.compile(r"[A-Za-z]+(?:-[A-Za-z]+)?")


@dataclass(frozen=True)
class AnalystNoteBatchDiagnostic:
    """Closed-code/integer-only output for the offline variation batch."""

    role_name: str
    attempt_index: int
    item_count: int
    per_item_outcome_codes: tuple[str, ...]
    failed_item_count: int
    composed_words_pre_drop: int | None
    composed_words_post_drop: int | None
    window_low: int | None
    window_high: int | None
    provider_status: str
    provider_finish_reason: Literal["none", "stop", "length", "unknown"]

    def as_dict(self) -> dict[str, object]:
        return {
            "role_name": self.role_name,
            "attempt_index": self.attempt_index,
            "item_count": self.item_count,
            "per_item_outcome_codes": self.per_item_outcome_codes,
            "failed_item_count": self.failed_item_count,
            "composed_words_pre_drop": self.composed_words_pre_drop,
            "composed_words_post_drop": self.composed_words_post_drop,
            "window_low": self.window_low,
            "window_high": self.window_high,
            "provider_status": self.provider_status,
            "provider_finish_reason": self.provider_finish_reason,
        }


def evaluate_analyst_note_batch(
    note: note_rules.AnalystNote,
    *,
    role_name: str,
    attempt_index: int,
    provider_status: str,
    provider_finish_reason: object,
    frozen_symbol: str | None = None,
    composed_words_pre_drop: int | None = None,
    composed_words_post_drop: int | None = None,
    window: tuple[int, int] | None = None,
) -> AnalystNoteBatchDiagnostic:
    """Evaluate every item in document order without changing runtime behavior."""

    outcomes = tuple(
        _item_outcome_code(field_name, item, frozen_symbol=frozen_symbol)
        for field_name, items in (
            ("observation", note.observation),
            ("why_it_matters", note.why_it_matters),
            ("what_to_verify", note.what_to_verify),
        )
        for item in items
    )
    return AnalystNoteBatchDiagnostic(
        role_name=role_name if role_name in _ROLE_CODES else "unknown",
        attempt_index=_nonnegative_integer(attempt_index),
        item_count=len(outcomes),
        per_item_outcome_codes=outcomes,
        failed_item_count=sum(outcome != "accepted" for outcome in outcomes),
        composed_words_pre_drop=_nonnegative_optional_integer(composed_words_pre_drop),
        composed_words_post_drop=_nonnegative_optional_integer(composed_words_post_drop),
        window_low=_nonnegative_optional_integer(window[0]) if window else None,
        window_high=_nonnegative_optional_integer(window[1]) if window else None,
        provider_status=provider_status if provider_status in LLM_PROVIDER_STATUSES else "failed",
        provider_finish_reason=_finish_reason(provider_finish_reason),
    )


def _item_outcome_code(field_name: str, item: str, *, frozen_symbol: str | None) -> str:
    if field_name == "what_to_verify":
        if not note_rules._is_verification_sentence(item):
            return "note_verify_form"
    elif not note_rules._is_clause(item):
        return "note_clause_punctuation"
    if any(character.isdigit() for character in item) or note_rules._SPELLED_MAGNITUDE_RE.search(item):
        return "no_facts_number"
    if note_rules._MONTH_OR_PERIOD_RE.search(item):
        return "no_facts_date"
    if note_rules._SOURCE_OR_ID_RE.search(item) or note_rules._URL_OR_PATH_RE.search(item) or find_secret_like_values(item):
        return "no_facts_internal_token"
    if note_rules._LOWERCASE_TICKER_RE.search(item) or note_rules._contains_frozen_symbol(item, frozen_symbol):
        return "no_facts_identity"
    if note_rules._MARKDOWN_RE.search(item):
        return "no_facts_markup"
    if note_rules._DOCUMENT_FATAL_VOCABULARY_RE.search(item):
        return "no_facts_vocabulary"
    if field_name != "what_to_verify" and note_rules._has_noninitial_proper_noun(item):
        return "no_facts_identity"
    if _advice_boundary_flag(f"Computed from the saved evidence, {item}") == ADVICE_BOUNDARY_FLAG:
        return "advice_boundary"
    return "accepted"


def _finish_reason(value: object) -> Literal["none", "stop", "length", "unknown"]:
    if value is None:
        return "none"
    return value if isinstance(value, str) and value in _FINISH_REASONS else "unknown"


def _nonnegative_integer(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def _nonnegative_optional_integer(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def closed_batch_diagnostic_values(diagnostic: AnalystNoteBatchDiagnostic) -> tuple[object, ...]:
    """Expose only the finite value sets used by the no-prose canary."""

    return (
        diagnostic.role_name,
        diagnostic.attempt_index,
        diagnostic.item_count,
        *diagnostic.per_item_outcome_codes,
        diagnostic.failed_item_count,
        diagnostic.composed_words_pre_drop,
        diagnostic.composed_words_post_drop,
        diagnostic.window_low,
        diagnostic.window_high,
        diagnostic.provider_status,
        diagnostic.provider_finish_reason,
    )


def is_closed_batch_diagnostic_value(value: object) -> bool:
    """Return whether a diagnostic value belongs to its contract's finite domain."""

    return (
        value is None
        or (isinstance(value, int) and not isinstance(value, bool))
        or value in _ROLE_CODES
        or value in _ITEM_OUTCOME_CODES
        or value in LLM_PROVIDER_STATUSES
        or value in _FINISH_REASONS
    )
