#!/usr/bin/env python3
"""Run one authorized P36-T7 generation and reconcile against frozen readback.

The wrapper never decides whether generation happened from its own exit path.
After the one POST returns or raises, it reads the saved artifact from the
database and treats the P36 frozen marker as authoritative. Target identifiers
are supplied through a temporary JSON file and are never printed or archived.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import sys
from time import monotonic
from typing import Callable, Mapping
from urllib import error, request
from uuid import UUID


P36_ARTIFACT_SCHEMA_VERSION = "p36_tool_run_freeze_v1"
_TARGET_KEYS = frozenset({"user_id", "thread_id", "archive_dir", "run_metadata"})
_SEED_KEYS = frozenset(
    {
        "run_id",
        "git_revision",
        "compose_files",
        "selected_lanes",
        "configured_modes",
        "generation_attempt_count",
        "scope_gate",
    }
)


@dataclass(frozen=True)
class GenerationAttemptResult:
    http_status: int
    exit_code: int


def frozen_generation_observed(payload: Mapping[str, object] | None) -> bool:
    if not isinstance(payload, Mapping):
        return False
    summary = payload.get("agent_summary")
    if not isinstance(summary, Mapping):
        return False
    artifact = summary.get("tool_run_artifact")
    return bool(
        isinstance(artifact, Mapping)
        and artifact.get("artifact_schema_version") == P36_ARTIFACT_SCHEMA_VERSION
    )


def run_generation_with_frozen_reconciliation(
    *,
    generation_attempt: Callable[[], GenerationAttemptResult],
    frozen_readback: Callable[[], Mapping[str, object] | None],
    archive_dir: Path,
    metadata_seed: Mapping[str, object],
    export_frozen_artifact: Callable[[Mapping[str, object], Path], None] | None = None,
) -> dict[str, object]:
    """Execute once, read back regardless of exit, and write one final record."""

    safe_seed = _safe_metadata_seed(metadata_seed)
    started_at = datetime.now(tz=UTC)
    started = monotonic()
    wrapper_exit_status = "clean"
    attempt = GenerationAttemptResult(http_status=0, exit_code=1)
    try:
        attempt = generation_attempt()
    except Exception:
        wrapper_exit_status = "exception"

    readback_resolved = True
    frozen_payload: Mapping[str, object] | None = None
    try:
        frozen_payload = frozen_readback()
    except Exception:
        readback_resolved = False

    marker_observed = frozen_generation_observed(frozen_payload)
    if marker_observed and frozen_payload is not None and export_frozen_artifact is not None:
        try:
            export_frozen_artifact(frozen_payload, archive_dir)
        except Exception:
            wrapper_exit_status = "exception"

    elapsed_seconds = round(monotonic() - started, 6)
    metadata = reconcile_run_metadata(
        archive_dir=archive_dir,
        metadata_seed=safe_seed,
        frozen_payload=frozen_payload,
        readback_resolved=readback_resolved,
        wrapper_exit_status=wrapper_exit_status,
        http_status=attempt.http_status,
        exit_code=attempt.exit_code,
        generation_started_at_utc=started_at.isoformat().replace("+00:00", "Z"),
        elapsed_seconds=elapsed_seconds,
    )
    return metadata


def reconcile_run_metadata(
    *,
    archive_dir: Path,
    metadata_seed: Mapping[str, object],
    frozen_payload: Mapping[str, object] | None,
    readback_resolved: bool,
    wrapper_exit_status: str,
    http_status: int,
    exit_code: int,
    generation_started_at_utc: str,
    elapsed_seconds: float,
) -> dict[str, object]:
    seed = _safe_metadata_seed(metadata_seed)
    marker_observed = frozen_generation_observed(frozen_payload)
    artifact_archived = (archive_dir / "agent-team-artifact.json").is_file()
    markdown_archived = (archive_dir / "agent-team-report.md").is_file()

    if marker_observed:
        archive_complete = artifact_archived and markdown_archived
        status = "generation_completed" if archive_complete else "generation_observed_archive_incomplete"
        next_action = "complete_no_regeneration" if archive_complete else "reconcile_archive_no_regeneration"
    elif not readback_resolved:
        status = "readback_unresolved"
        next_action = "stop_readback_unresolved"
    elif wrapper_exit_status == "exception":
        status = "wrapper_failure_no_frozen_generation"
        next_action = "retry_only_after_confirmed_no_frozen_artifact"
    else:
        status = "generation_not_observed"
        next_action = "retry_only_after_confirmed_no_frozen_artifact"

    metadata: dict[str, object] = {
        **seed,
        **_frozen_artifact_metadata(frozen_payload),
        "status": status,
        "wrapper_exit_status": wrapper_exit_status,
        "readback_resolved": readback_resolved,
        "generation_marker_observed": marker_observed,
        "report_artifact_archived": artifact_archived,
        "report_markdown_archived": markdown_archived,
        "next_action": next_action,
        "generation_started_at_utc": generation_started_at_utc,
        "generation_recorded_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "elapsed_seconds": elapsed_seconds,
        "http_status": http_status,
        "exit_code": exit_code,
    }
    metadata = json.loads(json.dumps(metadata))
    authoritative, write_refused = _write_final_metadata(archive_dir, metadata)
    if write_refused:
        return {**authoritative, "archive_write_refused": True}
    return authoritative


def _safe_metadata_seed(seed: Mapping[str, object]) -> dict[str, object]:
    unknown = set(seed) - _SEED_KEYS
    if unknown:
        raise ValueError("run metadata seed contains unsupported fields")
    return json.loads(json.dumps(dict(seed)))


def _frozen_artifact_metadata(payload: Mapping[str, object] | None) -> dict[str, object]:
    if not frozen_generation_observed(payload) or payload is None:
        return {}
    summary = payload["agent_summary"]
    assert isinstance(summary, Mapping)
    artifact = summary["tool_run_artifact"]
    assert isinstance(artifact, Mapping)
    provider_runs = artifact.get("provider_runs")
    provider_rows = provider_runs if isinstance(provider_runs, (list, tuple)) else ()
    role_summaries = summary.get("role_summaries")
    role_rows = role_summaries if isinstance(role_summaries, (list, tuple)) else ()
    roles = []
    for role in role_rows:
        if not isinstance(role, Mapping):
            continue
        roles.append(
            {
                "role_name": role.get("role_name"),
                "role_status": role.get("role_status"),
                "provider_status": role.get("provider_status"),
                "analysis_status": role.get("analysis_status"),
                "warning_codes": role.get("warning_codes", ()),
                "unavailable_reason": role.get("unavailable_reason"),
                "analyst_note_failure_code": role.get("analyst_note_failure_code"),
            }
        )
    prompt_versions = tuple(
        row.get("prompt_version")
        for row in provider_rows
        if isinstance(row, Mapping) and isinstance(row.get("prompt_version"), str)
    )
    return {
        "artifact_schema_version": artifact.get("artifact_schema_version"),
        "run_status": summary.get("run_status"),
        "report_status": summary.get("report_status"),
        "provider_mode": summary.get("provider_mode"),
        "provider_run_count": len(provider_rows),
        "provider_prompt_versions": prompt_versions,
        "roles": roles,
        "final_synthesis_authored_by": summary.get("final_synthesis_authored_by"),
        "pm_fallback_reason": artifact.get("pm_fallback_reason"),
        "pm_gate_failure_code": artifact.get("pm_gate_failure_code"),
    }


def _write_final_metadata(
    archive_dir: Path,
    metadata: Mapping[str, object],
) -> tuple[dict[str, object], bool]:
    archive_dir.mkdir(parents=True, exist_ok=True)
    destination = archive_dir / "run-metadata.json"
    existing: object | None = None
    if destination.is_file():
        try:
            existing = json.loads(destination.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            # Legacy unreadable metadata is overwritten; the behavior is pinned by test.
            existing = None
    if (
        isinstance(existing, dict)
        and existing.get("generation_marker_observed") is True
        and existing.get("run_id") != metadata.get("run_id")
    ):
        return existing, True

    temporary = archive_dir / ".run-metadata.json.tmp"
    temporary.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(destination)
    for conflicting in archive_dir.glob("run-metadata*.json"):
        if conflicting != destination:
            conflicting.unlink()
    return dict(metadata), False


def _export_frozen_artifact(payload: Mapping[str, object], archive_dir: Path) -> None:
    from app.schemas.reports import AgentTeamReportRead, SavedReviewArtifactRead

    artifact = SavedReviewArtifactRead.model_validate(payload)
    report = AgentTeamReportRead.from_saved_review_artifact(artifact)
    artifact_path = archive_dir / "agent-team-artifact.json"
    markdown_path = archive_dir / "agent-team-report.md"
    archive_dir.mkdir(parents=True, exist_ok=True)
    artifact_path.write_text(
        json.dumps(artifact.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    sections = tuple(
        f"## {section.display_name}\n\n{section.section_markdown or ''}" for section in report.role_sections
    )
    synthesis = (
        f"## Portfolio Manager synthesis\n\n{report.final_synthesis.synthesis_markdown or ''}"
        if report.final_synthesis is not None
        else ""
    )
    markdown_path.write_text("\n\n".join((*sections, synthesis)).rstrip() + "\n", encoding="utf-8")


def _read_frozen_artifact(user_id: UUID, thread_id: UUID) -> Mapping[str, object] | None:
    import app.main  # noqa: F401
    from app.db.session import SessionLocal
    from app.services.reports import crud as report_service

    with SessionLocal() as db:
        thread = report_service.get_report_thread(db, user_id, thread_id)
        if thread is None:
            return None
        artifact = report_service.saved_review_artifact_for_thread(thread)
        return artifact.model_dump(mode="python")


def _post_generation(user_id: UUID, thread_id: UUID) -> GenerationAttemptResult:
    token = os.environ.get("LOCAL_DEV_ACCESS_TOKEN", "")
    if not token:
        raise RuntimeError("LOCAL_DEV_ACCESS_TOKEN is required")
    url = f"http://127.0.0.1:8000/users/{user_id}/reports/{thread_id}/agent-team-report"
    outgoing = request.Request(
        url,
        method="POST",
        headers={"X-Local-Access-Token": token},
    )
    try:
        with request.urlopen(outgoing, timeout=540) as response:
            response.read()
            status = response.status
    except error.HTTPError as exc:
        exc.close()
        return GenerationAttemptResult(http_status=exc.code, exit_code=1)
    return GenerationAttemptResult(http_status=status, exit_code=0 if status == 201 else 1)


def _load_target(path: Path) -> tuple[UUID, UUID, Path, dict[str, object]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or set(payload) != _TARGET_KEYS:
        raise ValueError("target file has unsupported fields")
    metadata = payload.get("run_metadata")
    if not isinstance(metadata, dict):
        raise ValueError("run_metadata must be an object")
    return (
        UUID(str(payload["user_id"])),
        UUID(str(payload["thread_id"])),
        Path(str(payload["archive_dir"])),
        metadata,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one authorized P36-T7 generation with frozen reconciliation.")
    parser.add_argument("--target-file", type=Path, required=True)
    args = parser.parse_args()
    user_id, thread_id, archive_dir, metadata_seed = _load_target(args.target_file)
    metadata = run_generation_with_frozen_reconciliation(
        generation_attempt=lambda: _post_generation(user_id, thread_id),
        frozen_readback=lambda: _read_frozen_artifact(user_id, thread_id),
        archive_dir=archive_dir,
        metadata_seed=metadata_seed,
        export_frozen_artifact=_export_frozen_artifact,
    )
    print(
        json.dumps(
            {
                key: metadata.get(key)
                for key in (
                    "status",
                    "generation_marker_observed",
                    "report_artifact_archived",
                    "report_markdown_archived",
                    "next_action",
                    "http_status",
                    "exit_code",
                )
            }
            | {"archive_write_refused": bool(metadata.get("archive_write_refused", False))},
            sort_keys=True,
        )
    )
    if metadata.get("archive_write_refused") is True:
        return 2
    return 0 if metadata.get("generation_marker_observed") is True else 1


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    raise SystemExit(main())
