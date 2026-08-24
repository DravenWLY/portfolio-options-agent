"""K3 typed analyst-note parsing, fact-free checks, and offline diagnostics.

This module validates only model-authored note text. Backend composition remains
subject to the unchanged P36 markdown gates after a note is accepted.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Iterable, Literal

from app.services.agent_team.auditing.v3_value_gates import (
    ADVICE_BOUNDARY_FLAG,
    _SPELLED_MAGNITUDE_RE,
    _advice_boundary_flag,
)
from app.services.agent_team.llm_clients.contracts import LLM_PROVIDER_STATUSES, find_secret_like_values


ANALYST_NOTE_STRUCTURE_FLAG = "analyst_note_structure_blocked"
ANALYST_NOTE_NO_FACTS_FLAG = "analyst_note_no_facts_blocked"

_REQUIRED_KEYS = frozenset({"observation", "why_it_matters", "what_to_verify"})
_ATOM_REQUIRED_KEYS = frozenset({"function", "claim_type", "text"})
_ATOM_OPTIONAL_KEYS = frozenset({"fact_references"})
_ATOM_ALLOWED_KEYS = _ATOM_REQUIRED_KEYS | _ATOM_OPTIONAL_KEYS
_ATOM_CLAIM_TYPES = frozenset({"evidential", "connective"})
# Closed fact-contract causes (response contract 7.1). Attribution is private
# frozen audit metadata; it never reaches a reader, prompt, log, or error body.
FACT_CONTRACT_CAUSES = (
    "malformed",
    "unknown",
    "unauthorized",
    "duplicate_within_atom",
    "multiply_resolved",
    "unavailable_after_offer",
    "unsubstituted",
)
FACT_CONTRACT_CAUSE_CODES = frozenset(FACT_CONTRACT_CAUSES)
NOTE_FACT_CONTRACT_CODE = "note_fact_contract"
N4_ROLE_FUNCTIONS: dict[str, frozenset[str]] = {
    "risk_management_agent": frozenset(
        {"scope_coverage", "input_vintage", "dominant_limitation", "verification", "structure_shape", "concentration_context"}
    ),
    "technical_analyst": frozenset(
        {"window_adequacy", "recency_against_review", "dominant_limitation", "verification", "range_context", "volatility_context"}
    ),
    "fundamentals_analyst": frozenset(
        {"record_coverage", "record_recency", "dominant_limitation", "verification", "profile_statement_relation"}
    ),
    "news_analyst": frozenset(
        {"record_composition", "record_absence", "dominant_limitation", "verification", "timing_against_review"}
    ),
}
N4_REQUIRED_ROLE_FUNCTIONS: dict[str, frozenset[str]] = {
    "risk_management_agent": frozenset({"scope_coverage", "input_vintage", "dominant_limitation", "verification"}),
    "technical_analyst": frozenset({"window_adequacy", "recency_against_review", "dominant_limitation", "verification"}),
    "fundamentals_analyst": frozenset({"record_coverage", "record_recency", "dominant_limitation", "verification"}),
    "news_analyst": frozenset({"record_composition", "record_absence", "dominant_limitation", "verification"}),
}
_NOTE_FAILURE_CODES = frozenset(
    {
        "note_unparseable",
        "note_field_empty",
        "note_redundancy_floor",
        "note_fact_contract",
        "note_clause_punctuation",
        "note_verify_form",
        "no_facts_number",
        "no_facts_date",
        "no_facts_identity",
        "no_facts_internal_token",
        "no_facts_markup",
        "no_facts_vocabulary",
        "advice_boundary",
        "length_below_window",
        "length_above_window",
    }
)
_DIAGNOSTIC_OUTCOME_CODES = _NOTE_FAILURE_CODES | frozenset({"accepted", "provider_unavailable", "note_incomplete_response"})
_ANALYST_ROLE_CODES = frozenset(
    {"risk_management_agent", "technical_analyst", "fundamentals_analyst", "news_analyst"}
)
_MONTH_OR_PERIOD_RE = re.compile(
    r"\b(?:january|february|march|april|may|june|july|august|september|october|"
    r"november|december|q[1-4]|fy\s*\d{0,4}|fiscal\s+(?:year|quarter))\b",
    re.IGNORECASE,
)
_SOURCE_OR_ID_RE = re.compile(
    r"\b(?:sec|edgar|fred|fmp|nasdaq|nyse|form\s+[a-z0-9-]+|filref_[a-z0-9_]+|"
    r"[a-z][a-z0-9]*_[a-z0-9_]+|[a-z_]+(?:_snapshot|_summary|_calendar))\b",
    re.IGNORECASE,
)
_LOWERCASE_TICKER_RE = re.compile(
    r"\b(?:aapl|amzn|amd|avgo|brk[ab]|googl?|meta|msft|nvda|qqq|smh|soxx|spy|tsla|vti|voo|xle|xlk)\b",
    re.IGNORECASE,
)
_URL_OR_PATH_RE = re.compile(r"(?:https?://|www\.|(?:^|\s)/(?:[\w.-]+/)+[\w.-]+)", re.IGNORECASE)
_MARKDOWN_RE = re.compile(r"(?:^|\s)(?:#{1,6}\s|[-*+]\s|```|\|)")
_WORD_RE = re.compile(r"[A-Za-z]+(?:-[A-Za-z]+)?")
_DOCUMENT_FATAL_VOCABULARY_RE = re.compile(
    r"\b(?:annualized|yield|support|resistance|entry\s+point|pivot|breakout|breakdown|"
    r"return\s+on\s+collateral)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class AnalystNote:
    observation: tuple[str, ...]
    why_it_matters: tuple[str, ...]
    what_to_verify: tuple[str, ...]
    unrecognized_key_count: int = 0
    atoms: tuple["AnalystAtom", ...] = ()


@dataclass(frozen=True)
class AnalystAtom:
    function: str
    claim_type: str
    text: str
    # Immutable atom metadata, deliberately OUTSIDE text. References are never
    # placed in, masked within, or substituted into model-authored prose, so the
    # existing no-facts, advice and self-containment gates run on unchanged text.
    fact_references: tuple[str, ...] = ()


@dataclass(frozen=True)
class AnalystAtomOutcome:
    """Closed metadata for one N4 atom; model text is deliberately excluded."""

    function: str
    claim_type: str
    outcome_code: str


@dataclass(frozen=True)
class AnalystNoteParseResult:
    note: AnalystNote | None
    failure_code: str | None
    # Set only when failure_code is note_fact_contract. The caller must not infer
    # a cause from the code: 7.1 requires an ATTRIBUTED cause, and a guessed one
    # would make the private audit record describe a failure that did not happen.
    fact_contract_cause: str | None = None


@dataclass(frozen=True)
class AnalystNoteDiagnostic:
    """Closed-code/integer-only offline replay metadata; never frozen or rendered."""

    role_name: str
    attempt_index: int
    outcome_code: str
    sub_rule_id: str | None
    field_item_counts: tuple[int, int, int]
    per_item_word_counts: tuple[int, ...]
    composed_projected_words: int | None
    window_low: int | None
    window_high: int | None
    unrecognized_key_count: int
    provider_status: str
    provider_finish_reason: Literal["none", "stop", "length", "unknown"]

    def as_dict(self) -> dict[str, object]:
        return {
            "role_name": self.role_name,
            "attempt_index": self.attempt_index,
            "outcome_code": self.outcome_code,
            "sub_rule_id": self.sub_rule_id,
            "field_item_counts": {
                "observation": self.field_item_counts[0],
                "why_it_matters": self.field_item_counts[1],
                "what_to_verify": self.field_item_counts[2],
            },
            "per_item_word_counts": self.per_item_word_counts,
            "composed_projected_words": self.composed_projected_words,
            "window_low": self.window_low,
            "window_high": self.window_high,
            "unrecognized_key_count": self.unrecognized_key_count,
            "provider_status": self.provider_status,
            "provider_finish_reason": self.provider_finish_reason,
        }


def extract_one_object(content: str) -> tuple[dict[str, object] | None, str | None]:
    """Return exactly one JSON object, ignoring only an unambiguous envelope."""

    try:
        payload = json.loads(content)
    except (TypeError, json.JSONDecodeError):
        pass
    else:
        if isinstance(payload, dict):
            return payload, None
        return None, "note_unparseable"

    if not isinstance(content, str):
        return None, "note_unparseable"

    spans: list[tuple[int, int]] = []
    depth = 0
    start: int | None = None
    in_string = False
    escaped = False
    for index, character in enumerate(content):
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character == "{":
            if depth == 0:
                start = index
            depth += 1
        elif character == "}" and depth > 0:
            depth -= 1
            if depth == 0 and start is not None:
                spans.append((start, index + 1))
                start = None

    if len(spans) != 1:
        return None, "note_unparseable"
    span_start, span_end = spans[0]
    try:
        payload = json.loads(content[span_start:span_end])
    except (TypeError, json.JSONDecodeError):
        return None, "note_unparseable"
    if not isinstance(payload, dict):
        return None, "note_unparseable"
    return payload, None


def _parse_atom_fact_references(raw_atom: dict[str, object]) -> tuple[tuple[str, ...], str | None]:
    """Return this atom's declared references, or the closed cause that rejects it.

    The key is OMITTED when unused -- absence is the only way to say "no offered
    fact". Null, an empty array, a scalar, a nested object and a non-string member
    are all malformed rather than empty, because each is a shape the contract
    never permits and none of them means "none". A member repeated inside one atom
    is duplicate_within_atom; the SAME reference on two different atoms is legal,
    because N4 redundancy produces two independently validated statements that may
    rest on one fact.

    Shape only. Whether a well-formed reference was offered, is authorized for the
    atom's function, or resolves to exactly one fact belongs to the resolution
    stage, which owns the unknown/unauthorized/multiply_resolved causes.
    """

    if "fact_references" not in raw_atom:
        return (), None
    raw_references = raw_atom.get("fact_references")
    if not isinstance(raw_references, list) or not raw_references:
        return (), "malformed"
    references: list[str] = []
    for entry in raw_references:
        if not isinstance(entry, str) or not entry.strip():
            return (), "malformed"
        references.append(entry.strip())
    if len(set(references)) != len(references):
        return (), "duplicate_within_atom"
    return tuple(references), None


def parse_analyst_note_diagnostic(content: str) -> AnalystNoteParseResult:
    """Parse recognized fields only; unknown keys are counted then discarded."""

    payload, failure_code = extract_one_object(content)
    if payload is None:
        return AnalystNoteParseResult(None, failure_code or "note_unparseable")
    if "atoms" in payload:
        atoms_raw = payload.get("atoms")
        if not isinstance(atoms_raw, list) or not atoms_raw:
            return AnalystNoteParseResult(None, "note_field_empty")
        atoms: list[AnalystAtom] = []
        for raw_atom in atoms_raw:
            # An unknown atom key is an atom-SHAPE violation, not a fact-contract
            # failure: no reference was involved, and attributing a fact-contract
            # cause to it would put a fabricated cause in the frozen audit record.
            if not isinstance(raw_atom, dict) or set(raw_atom) - _ATOM_ALLOWED_KEYS:
                return AnalystNoteParseResult(None, "note_field_empty")
            if not _ATOM_REQUIRED_KEYS <= set(raw_atom):
                return AnalystNoteParseResult(None, "note_field_empty")
            function = raw_atom.get("function")
            claim_type = raw_atom.get("claim_type")
            text = raw_atom.get("text")
            if not all(isinstance(value, str) and value.strip() for value in (function, claim_type, text)):
                return AnalystNoteParseResult(None, "note_field_empty")
            if claim_type not in _ATOM_CLAIM_TYPES:
                return AnalystNoteParseResult(None, "note_field_empty")
            references, reference_cause = _parse_atom_fact_references(raw_atom)
            if reference_cause is not None:
                return AnalystNoteParseResult(None, NOTE_FACT_CONTRACT_CODE, reference_cause)
            atoms.append(
                AnalystAtom(
                    function=function,
                    claim_type=claim_type,
                    text=text.strip(),
                    fact_references=references,
                )
            )
        return AnalystNoteParseResult(
            AnalystNote(
                observation=(),
                why_it_matters=(),
                what_to_verify=(),
                # N4 unknown fields are discarded at the parse boundary. They
                # must not enter diagnostics or any later recovery path.
                unrecognized_key_count=0,
                atoms=tuple(atoms),
            ),
            None,
        )
    if not _REQUIRED_KEYS <= set(payload):
        return AnalystNoteParseResult(None, "note_field_empty")
    values = tuple(payload[key] for key in ("observation", "why_it_matters", "what_to_verify"))
    if not all(isinstance(value, list) and value and all(isinstance(item, str) for item in value) for value in values):
        return AnalystNoteParseResult(None, "note_field_empty")
    observation, why_it_matters, what_to_verify = (tuple(value) for value in values)
    if any(not _is_clause(item) for item in (*observation, *why_it_matters)):
        return AnalystNoteParseResult(None, "note_clause_punctuation")
    if any(not _is_verification_sentence(item) for item in what_to_verify):
        return AnalystNoteParseResult(None, "note_verify_form")
    return AnalystNoteParseResult(
        AnalystNote(
            observation=observation,
            why_it_matters=why_it_matters,
            what_to_verify=what_to_verify,
            unrecognized_key_count=len(set(payload) - _REQUIRED_KEYS),
        ),
        None,
    )


def parse_analyst_note(content: str) -> AnalystNote | None:
    """Compatibility wrapper returning only an accepted note."""

    return parse_analyst_note_diagnostic(content).note


def validate_analyst_note_diagnostic(
    note: AnalystNote,
    *,
    supplied_labels: Iterable[str] = (),
    frozen_symbol: str | None = None,
) -> tuple[str | None, str | None]:
    """Return the external flag and closed recovery code for one model note."""

    del supplied_labels  # Label copying is intentionally no longer a drop rule.
    for field_name, items in (("observation", note.observation), ("why_it_matters", note.why_it_matters), ("what_to_verify", note.what_to_verify)):
        for item in items:
            if any(character.isdigit() for character in item) or _SPELLED_MAGNITUDE_RE.search(item):
                return ANALYST_NOTE_NO_FACTS_FLAG, "no_facts_number"
            if _MONTH_OR_PERIOD_RE.search(item):
                return ANALYST_NOTE_NO_FACTS_FLAG, "no_facts_date"
            if _SOURCE_OR_ID_RE.search(item) or _URL_OR_PATH_RE.search(item) or find_secret_like_values(item):
                return ANALYST_NOTE_NO_FACTS_FLAG, "no_facts_internal_token"
            if _LOWERCASE_TICKER_RE.search(item) or _contains_frozen_symbol(item, frozen_symbol):
                return ANALYST_NOTE_NO_FACTS_FLAG, "no_facts_identity"
            if _MARKDOWN_RE.search(item):
                return ANALYST_NOTE_NO_FACTS_FLAG, "no_facts_markup"
            if _DOCUMENT_FATAL_VOCABULARY_RE.search(item):
                return ANALYST_NOTE_NO_FACTS_FLAG, "no_facts_vocabulary"
            if field_name != "what_to_verify" and _has_noninitial_proper_noun(item):
                return ANALYST_NOTE_NO_FACTS_FLAG, "no_facts_identity"
            # F-4.6 attribution belongs to the backend-composed sentence; this
            # note-scoped check retains only the underlying advice boundary.
            if _advice_boundary_flag(f"Computed from the saved evidence, {item}") == ADVICE_BOUNDARY_FLAG:
                return ADVICE_BOUNDARY_FLAG, "advice_boundary"
    return None, None


def validate_analyst_note(
    note: AnalystNote,
    *,
    role_name: str | None = None,
    supplied_labels: Iterable[str] = (),
    frozen_symbol: str | None = None,
) -> str | None:
    """Return a note-scoped failure before backend markdown is composed."""

    del role_name
    return validate_analyst_note_diagnostic(
        note,
        supplied_labels=supplied_labels,
        frozen_symbol=frozen_symbol,
    )[0]


def validate_analyst_atom(
    atom: AnalystAtom,
    *,
    role_name: str,
    frozen_symbol: str | None = None,
) -> tuple[str | None, str | None]:
    """Apply existing fact-free and advice checks to one atom without repair."""

    if atom.function not in N4_ROLE_FUNCTIONS.get(role_name, frozenset()):
        # N4 keeps the frozen failure vocabulary closed. The dedicated recovery
        # instruction explains the atom-function correction to the provider.
        return ANALYST_NOTE_STRUCTURE_FLAG, "note_field_empty"
    if _ATOM_EXTERNAL_REFERENCE_RE.search(atom.text):
        return ANALYST_NOTE_STRUCTURE_FLAG, "note_clause_punctuation"
    return validate_analyst_note_diagnostic(
        AnalystNote(observation=(atom.text,), why_it_matters=(), what_to_verify=()),
        frozen_symbol=frozen_symbol,
    )


def validate_n4_atoms(
    atoms: tuple[AnalystAtom, ...],
    *,
    role_name: str,
    frozen_symbol: str | None = None,
) -> tuple[tuple[AnalystAtom, ...], tuple[AnalystAtomOutcome, ...]]:
    """Retain passing atoms and retain only closed per-atom diagnostics."""

    retained: list[AnalystAtom] = []
    outcomes: list[AnalystAtomOutcome] = []
    allowed_functions = N4_ROLE_FUNCTIONS.get(role_name, frozenset())
    for atom in atoms:
        flag, failure_code = validate_analyst_atom(
            atom,
            role_name=role_name,
            frozen_symbol=frozen_symbol,
        )
        outcome_code = failure_code or "accepted"
        outcomes.append(
            AnalystAtomOutcome(
                function=atom.function if atom.function in allowed_functions else "unknown",
                claim_type=atom.claim_type if atom.claim_type in _ATOM_CLAIM_TYPES else "unknown",
                outcome_code=outcome_code,
            )
        )
        if flag is None:
            retained.append(atom)
    return tuple(retained), tuple(outcomes)


def check_n4_redundancy_floor(
    atoms: tuple[AnalystAtom, ...],
    *,
    role_name: str,
    required_functions: Iterable[str] | None = None,
) -> str | None:
    """Require two raw atoms for every run-required N4 function before local drops.

    The optional tuple is supplied by the frozen run basis on the live path. When
    omitted, the historical role-wide table remains the explicit direct-call
    default for offline and legacy callers.
    """

    required = (
        frozenset(required_functions)
        if required_functions is not None
        else N4_REQUIRED_ROLE_FUNCTIONS.get(role_name, frozenset())
    )
    supplied = {function: 0 for function in required}
    for atom in atoms:
        if atom.function in supplied:
            supplied[atom.function] += 1
    return None if all(count >= 2 for count in supplied.values()) else "note_redundancy_floor"


def build_analyst_note_diagnostic(
    *,
    role_name: str,
    attempt_index: int,
    outcome_code: str,
    sub_rule_id: str | None,
    note: AnalystNote | None,
    composed_projected_words: int | None,
    window: tuple[int, int] | None,
    provider_status: str,
    provider_finish_reason: object,
) -> AnalystNoteDiagnostic:
    """Build the contract's no-prose diagnostic record from sanitized shape data."""

    counts = (len(note.observation), len(note.why_it_matters), len(note.what_to_verify)) if note else (0, 0, 0)
    word_counts = tuple(_word_count(item) for item in (*note.observation, *note.why_it_matters, *note.what_to_verify)) if note else ()
    finish_reason: Literal["none", "stop", "length", "unknown"]
    if provider_finish_reason is None:
        finish_reason = "none"
    elif provider_finish_reason in {"stop", "length", "unknown"}:
        finish_reason = provider_finish_reason
    else:
        finish_reason = "unknown"
    return AnalystNoteDiagnostic(
        role_name=role_name if role_name in _ANALYST_ROLE_CODES else "unknown",
        attempt_index=attempt_index,
        outcome_code=outcome_code if outcome_code in _DIAGNOSTIC_OUTCOME_CODES else "note_unparseable",
        sub_rule_id=sub_rule_id if sub_rule_id in _NOTE_FAILURE_CODES else None,
        field_item_counts=counts,
        per_item_word_counts=word_counts,
        composed_projected_words=composed_projected_words,
        window_low=window[0] if window else None,
        window_high=window[1] if window else None,
        unrecognized_key_count=note.unrecognized_key_count if note else 0,
        provider_status=provider_status if provider_status in LLM_PROVIDER_STATUSES else "failed",
        provider_finish_reason=finish_reason,
    )


def replay_analyst_note_attempt(
    *,
    role_name: str,
    attempt_index: int,
    content: str,
    provider_status: str,
    provider_finish_reason: object,
    frozen_symbol: str | None = None,
) -> AnalystNoteDiagnostic:
    """Replay a synthetic/sanitized note shape without retaining its prose."""

    parsed = parse_analyst_note_diagnostic(content)
    if parsed.note is None:
        return build_analyst_note_diagnostic(
            role_name=role_name,
            attempt_index=attempt_index,
            outcome_code=parsed.failure_code or "note_unparseable",
            sub_rule_id=parsed.failure_code,
            note=None,
            composed_projected_words=None,
            window=None,
            provider_status=provider_status,
            provider_finish_reason=provider_finish_reason,
        )
    flag, sub_rule_id = validate_analyst_note_diagnostic(parsed.note, frozen_symbol=frozen_symbol)
    return build_analyst_note_diagnostic(
        role_name=role_name,
        attempt_index=attempt_index,
        outcome_code="accepted" if flag is None else sub_rule_id or "note_unparseable",
        sub_rule_id=sub_rule_id,
        note=parsed.note,
        composed_projected_words=None,
        window=None,
        provider_status=provider_status,
        provider_finish_reason=provider_finish_reason,
    )


def _word_count(value: str) -> int:
    return len(_WORD_RE.findall(value))


def _is_clause(value: str) -> bool:
    return bool(value.strip()) and not any(mark in value for mark in ".!?")


def _is_verification_sentence(value: str) -> bool:
    stripped = value.strip()
    marks = re.findall(r"[.!?]", stripped)
    return bool(stripped) and (not marks or (len(marks) == 1 and stripped.endswith((".", "!", "?"))))


def _has_noninitial_proper_noun(value: str) -> bool:
    tokens = re.findall(r"\b[A-Z][A-Za-z-]*\b", value)
    return bool(tokens and any(token != tokens[0] for token in tokens))


_ATOM_EXTERNAL_REFERENCE_RE = re.compile(
    r"(?:"
    r"\b(?:the\s+former|the\s+latter)\b|"
    r"\b(?:previous|preceding|prior|earlier|above|below|next|following)\s+"
    r"(?:atom|point|statement|section|item|observation)\b|"
    r"\b(?:first|second|third)\s+"
    r"(?:atom|point|statement|section|item|observation)\b|"
    r"\b(?:as\s+)?(?:noted|stated|mentioned|discussed|outlined|described)\s+"
    r"(?:above|below|earlier|previously)\b|"
    r"\b(?:atom|point|statement|section|item|observation)\s+"
    r"(?:above|below|earlier|previously)\b"
    r")",
    re.IGNORECASE,
)


def _contains_frozen_symbol(value: str, frozen_symbol: str | None) -> bool:
    """Match only the exact uppercase frozen ticker, never its English homograph."""

    if not frozen_symbol or not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,14}", frozen_symbol):
        return False
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(frozen_symbol)}(?![A-Za-z0-9])", value) is not None
