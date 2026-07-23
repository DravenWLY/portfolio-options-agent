"""Private, synthetic-only N4 prose capture for a separately authorized batch.

This module is intentionally outside every saved-report, schema, and artifact
surface.  It writes only review prose to the gitignored ``reports/`` tree and
never serializes the text into the closed-code measurement export.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from typing import Iterable, Literal, Mapping

from app.services.agent_team.llm_clients.contracts import (
    RAW_SOURCE_PATH_PATTERNS,
    find_forbidden_string_values,
    find_secret_like_values,
)
from app.services.agent_team.measurement.n4_atom_measurement import (
    N4_MEASUREMENT_ROLES,
    N4SyntheticMeasurementCase,
)
from app.services.agent_team.auditing.p36_constants import P36_F6_VOCABULARY_ONLY_TOKENS


N4_PROSE_CAPTURE_ENV = "POA_N4M_PROSE_CAPTURE"
N4_PROSE_CAPTURE_RELATIVE_ROOT = Path("reports") / "p36-n4m-1" / "prose"
N4_PROSE_CAPTURE_SPLIT_SEED = "p36-n4m-prose-34"
N4_PROSE_CAPTURE_MAX_AGE = timedelta(days=14)
N4_PROSE_CAPTURE_RECORD_FIELDS = (
    "batch_id",
    "note_index",
    "role_name",
    "synthetic_fixture_id",
    "atom_texts",
    "composed_section",
)
N4_PROSE_CAPTURE_REJECTION_CODES = frozenset(
    {
        "capture_disabled",
        "synthetic_attestation_missing",
        "synthetic_context_forbidden",
        "safety_private_or_identifier",
        "safety_secret_like",
        "safety_source_or_url",
        "capture_write_failed",
    }
)

_CAPTURE_ATTESTATION = object()
_BATCH_ID_RE = re.compile(r"\Ap36-n4m-[a-z0-9-]{1,64}\Z")
_SOURCE_LEAK_RE = re.compile(
    r"(?:https?://|\bwww\.[a-z0-9.-]+|(?:^|[\s/])archives/edgar/|\b(?:sec|edgar|fred|fmp|nasdaq|nyse)\b|\bfilref_[a-z0-9_]+\b)",
    re.IGNORECASE,
)
_CAPTURE_VOCABULARY_ONLY_TOKENS = P36_F6_VOCABULARY_ONLY_TOKENS | frozenset({"threshold"})


@dataclass(frozen=True)
class N4ProseCaptureReceipt:
    """Closed metadata only; it deliberately contains no captured prose or path."""

    note_index: int
    corpus_partition: Literal["development", "sealed"]
    outcome_code: str


@dataclass(frozen=True)
class N4FounderSampleMetadata:
    """Closed metadata supplied from the metrics side for a later founder sample."""

    note_index: int
    role_name: str
    atom_count: int
    dropped_atom_outcome_codes: tuple[str, ...]
    composed_word_count: int
    section_outcome: Literal["accepted", "withheld"]


@dataclass(frozen=True)
class N4FounderReadabilitySample:
    """Development-only prose plus the contract's narrow founder-facing metadata."""

    role_name: str
    atom_count: int
    dropped_atom_outcome_codes: tuple[str, ...]
    composed_word_count: int
    section_outcome: Literal["accepted", "withheld"]
    composed_section: str


class N4SyntheticProseCaptureRun:
    """An attested synthetic corpus that cannot carry persisted-report bindings."""

    __slots__ = ("_attestation", "_batch_id", "_created_at", "_case_by_index", "_partition_by_index")

    def __init__(self) -> None:
        raise TypeError("synthetic prose capture runs are created by the fixture factory")


def build_n4_synthetic_prose_capture_run(
    cases: Iterable[N4SyntheticMeasurementCase],
    *,
    batch_id: str,
    split_seed: str = N4_PROSE_CAPTURE_SPLIT_SEED,
    created_at: datetime | None = None,
) -> N4SyntheticProseCaptureRun:
    """Attest an existing synthetic fixture corpus without accepting any saved state."""

    if not _BATCH_ID_RE.fullmatch(batch_id) or not isinstance(split_seed, str) or not split_seed:
        raise ValueError("invalid synthetic prose capture configuration")
    case_set = tuple(cases)
    if not case_set or any(type(case) is not N4SyntheticMeasurementCase for case in case_set):
        raise ValueError("synthetic prose capture requires synthetic fixture cases")
    if len({case.case_id for case in case_set}) != len(case_set):
        raise ValueError("synthetic prose capture requires unique fixture cases")

    partition_by_index = _assign_partitions(case_set, split_seed)
    run = object.__new__(N4SyntheticProseCaptureRun)
    object.__setattr__(run, "_attestation", _CAPTURE_ATTESTATION)
    object.__setattr__(run, "_batch_id", batch_id)
    object.__setattr__(run, "_created_at", (created_at or datetime.now(UTC)).astimezone(UTC))
    object.__setattr__(run, "_case_by_index", {case.case_id: case for case in case_set})
    object.__setattr__(run, "_partition_by_index", partition_by_index)
    return run


def capture_n4_synthetic_prose(
    run: N4SyntheticProseCaptureRun,
    *,
    note_index: int,
    atom_texts: Iterable[str],
    composed_section: str,
    reports_root: Path,
    environ: Mapping[str, str] | None = None,
) -> N4ProseCaptureReceipt:
    """Write one safe synthetic note only after opt-in, attestation, and safety scans.

    Note-quality and report-output validators are intentionally not called here:
    they decide whether a note is accepted, while this boundary decides only
    whether safe synthetic prose can be retained for readability review.
    """

    if not n4_prose_capture_enabled(environ):
        return N4ProseCaptureReceipt(note_index, "development", "capture_disabled")
    try:
        validated_run = _validated_run(run)
    except ValueError:
        return N4ProseCaptureReceipt(note_index, "development", "synthetic_attestation_missing")
    case = validated_run._case_by_index.get(note_index)
    if case is None:
        return N4ProseCaptureReceipt(note_index, "development", "synthetic_context_forbidden")
    partition = validated_run._partition_by_index[note_index]
    candidate_atom_texts = tuple(atom_texts)
    if not all(isinstance(text, str) and text for text in candidate_atom_texts) or not isinstance(composed_section, str) or not composed_section:
        return N4ProseCaptureReceipt(note_index, partition, "synthetic_context_forbidden")

    safety_rejection = _safety_rejection_code((*candidate_atom_texts, composed_section))
    if safety_rejection is not None:
        return N4ProseCaptureReceipt(note_index, partition, safety_rejection)

    record = _prose_record(
        batch_id=validated_run._batch_id,
        note_index=note_index,
        role_name=case.role_name,
        synthetic_fixture_id=f"n4-synthetic-fixture-{note_index:03d}",
        atom_texts=candidate_atom_texts,
        composed_section=composed_section,
    )
    try:
        _write_record(
            reports_root,
            partition,
            validated_run._batch_id,
            note_index,
            record,
            created_at=validated_run._created_at,
        )
    except OSError:
        return N4ProseCaptureReceipt(note_index, partition, "capture_write_failed")
    return N4ProseCaptureReceipt(note_index, partition, "captured")


def n4_prose_capture_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Read the inert opt-in only; this module never reads a dotenv file."""

    source = os.environ if environ is None else environ
    return source.get(N4_PROSE_CAPTURE_ENV, "") == "1"


def n4_prose_capture_assignments(run: N4SyntheticProseCaptureRun) -> tuple[tuple[int, str], ...]:
    """Return the deterministic, prose-free custody assignment for metrics-side recording."""

    validated_run = _validated_run(run)
    return tuple(sorted(validated_run._partition_by_index.items()))


def build_n4_development_founder_sample(
    reports_root: Path,
    *,
    batch_id: str,
    metadata: Iterable[N4FounderSampleMetadata],
) -> tuple[N4FounderReadabilitySample, ...]:
    """Select one accepted and one withheld development sample per role.

    This is a pure reader for a future explicit founder request.  It never reads
    the sealed directory, writes no file, and intentionally receives only the
    closed metadata permitted by the contract.
    """

    if not _BATCH_ID_RE.fullmatch(batch_id):
        raise ValueError("invalid synthetic prose capture batch")
    metadata_items = tuple(metadata)
    metadata_by_index = {item.note_index: item for item in metadata_items}
    if len(metadata_by_index) != len(metadata_items):
        raise ValueError("founder sample metadata must use unique note indices")
    for item in metadata_by_index.values():
        _validate_founder_sample_metadata(item)
    development_path = _prose_root(reports_root) / "development" / batch_id
    records = {
        int(path.stem.removeprefix("note-")): _load_prose_record(path)
        for path in sorted(development_path.glob("note-*.json"))
    }
    selected: list[N4FounderReadabilitySample] = []
    for role_name in N4_MEASUREMENT_ROLES:
        role_entries = [
            (note_index, item)
            for note_index, item in sorted(metadata_by_index.items())
            if item.role_name == role_name and note_index in records
        ]
        for outcome in ("accepted", "withheld"):
            match = next((item for item in role_entries if item[1].section_outcome == outcome), None)
            if match is None:
                raise ValueError("founder sample requires accepted and withheld development notes per role")
            note_index, item = match
            selected.append(
                N4FounderReadabilitySample(
                    role_name=item.role_name,
                    atom_count=item.atom_count,
                    dropped_atom_outcome_codes=item.dropped_atom_outcome_codes,
                    composed_word_count=item.composed_word_count,
                    section_outcome=item.section_outcome,
                    composed_section=str(records[note_index]["composed_section"]),
                )
            )
    return tuple(selected)


def expire_n4_synthetic_prose_capture(
    reports_root: Path,
    *,
    now: datetime | None = None,
) -> tuple[str, ...]:
    """Remove expired batches from both designated halves and return closed batch ids only."""

    prose_root = _prose_root(reports_root)
    if not prose_root.exists():
        return ()
    current = (now or datetime.now(UTC)).astimezone(UTC)
    removed: list[str] = []
    for batch_path in _batch_directories(prose_root):
        modified = datetime.fromtimestamp(batch_path.stat().st_mtime, tz=UTC)
        if current - modified > N4_PROSE_CAPTURE_MAX_AGE:
            shutil.rmtree(batch_path)
            removed.append(batch_path.name)
    return tuple(sorted(removed))


def teardown_n4_synthetic_prose_capture(reports_root: Path, *, batch_id: str) -> str:
    """Remove both halves for one batch and verify it cannot remain elsewhere in prose storage."""

    if not _BATCH_ID_RE.fullmatch(batch_id):
        raise ValueError("invalid synthetic prose capture batch")
    prose_root = _prose_root(reports_root)
    for partition in ("development", "sealed"):
        batch_path = prose_root / partition / batch_id
        if batch_path.exists():
            shutil.rmtree(batch_path)
    capture_root = prose_root.parent
    if any(path.name == batch_id for path in capture_root.rglob("*")):
        raise RuntimeError("synthetic prose capture teardown failed")
    return "teardown_complete"


def _validated_run(run: object) -> N4SyntheticProseCaptureRun:
    if type(run) is not N4SyntheticProseCaptureRun or getattr(run, "_attestation", None) is not _CAPTURE_ATTESTATION:
        raise ValueError("synthetic prose capture attestation is required")
    return run


def _assign_partitions(
    cases: tuple[N4SyntheticMeasurementCase, ...],
    split_seed: str,
) -> dict[int, Literal["development", "sealed"]]:
    offset = int(hashlib.sha256(split_seed.encode("utf-8")).hexdigest()[:8], 16)
    by_role: dict[str, list[N4SyntheticMeasurementCase]] = {role: [] for role in N4_MEASUREMENT_ROLES}
    for case in sorted(cases, key=lambda item: item.case_id):
        if case.role_name not in by_role:
            raise ValueError("synthetic prose capture received an unsupported role")
        by_role[case.role_name].append(case)
    assignments: dict[int, Literal["development", "sealed"]] = {}
    for role_cases in by_role.values():
        if len(role_cases) % 2:
            raise ValueError("synthetic prose capture requires an even per-role corpus")
        half = len(role_cases) // 2
        for position, case in enumerate(role_cases):
            assignments[case.case_id] = "development" if (position + offset) % len(role_cases) < half else "sealed"
    return assignments


def _safety_rejection_code(values: tuple[str, ...]) -> str | None:
    """Run only private/identifier, secret, source, and URL safety scans."""

    if find_secret_like_values(values):
        return "safety_secret_like"
    if find_forbidden_string_values(values, ignored_plain_tokens=_CAPTURE_VOCABULARY_ONLY_TOKENS):
        return "safety_private_or_identifier"
    if any(_SOURCE_LEAK_RE.search(value) or any(pattern.search(value) for pattern in RAW_SOURCE_PATH_PATTERNS) for value in values):
        return "safety_source_or_url"
    return None


def _prose_record(
    *,
    batch_id: str,
    note_index: int,
    role_name: str,
    synthetic_fixture_id: str,
    atom_texts: tuple[str, ...],
    composed_section: str,
) -> dict[str, object]:
    if role_name not in N4_MEASUREMENT_ROLES or note_index < 0:
        raise ValueError("invalid synthetic prose capture record")
    record = {
        "batch_id": batch_id,
        "note_index": note_index,
        "role_name": role_name,
        "synthetic_fixture_id": synthetic_fixture_id,
        "atom_texts": atom_texts,
        "composed_section": composed_section,
    }
    if tuple(record) != N4_PROSE_CAPTURE_RECORD_FIELDS:
        raise RuntimeError("synthetic prose capture record shape is invalid")
    return record


def _load_prose_record(path: Path) -> dict[str, object]:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("captured prose record is invalid") from exc
    if not isinstance(record, dict) or tuple(record) != N4_PROSE_CAPTURE_RECORD_FIELDS:
        raise ValueError("captured prose record is invalid")
    if not isinstance(record.get("composed_section"), str):
        raise ValueError("captured prose record is invalid")
    return record


def _validate_founder_sample_metadata(metadata: N4FounderSampleMetadata) -> None:
    if metadata.role_name not in N4_MEASUREMENT_ROLES or metadata.section_outcome not in {"accepted", "withheld"}:
        raise ValueError("founder sample metadata is invalid")
    if any(
        not isinstance(value, int) or isinstance(value, bool) or value < 0
        for value in (metadata.note_index, metadata.atom_count, metadata.composed_word_count)
    ):
        raise ValueError("founder sample metadata is invalid")
    if any(not re.fullmatch(r"[a-z_]+", code) for code in metadata.dropped_atom_outcome_codes):
        raise ValueError("founder sample metadata is invalid")


def _write_record(
    reports_root: Path,
    partition: Literal["development", "sealed"],
    batch_id: str,
    note_index: int,
    record: dict[str, object],
    *,
    created_at: datetime,
) -> None:
    destination = _prose_root(reports_root) / partition / batch_id
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / f"note-{note_index:03d}.json"
    path.write_text(json.dumps(record, ensure_ascii=True, separators=(",", ":")), encoding="utf-8")
    timestamp = created_at.timestamp()
    os.utime(destination, (timestamp, timestamp))


def _prose_root(reports_root: Path) -> Path:
    root = reports_root.resolve()
    if root.name != "reports":
        raise ValueError("synthetic prose capture requires the reports root")
    return root / "p36-n4m-1" / "prose"


def _batch_directories(prose_root: Path) -> tuple[Path, ...]:
    batches: list[Path] = []
    for partition in ("development", "sealed"):
        directory = prose_root / partition
        if directory.exists():
            batches.extend(path for path in directory.iterdir() if path.is_dir() and _BATCH_ID_RE.fullmatch(path.name))
    return tuple(batches)
