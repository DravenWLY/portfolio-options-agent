from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.manual.p36_t7_generation_wrapper import (
    GenerationAttemptResult,
    reconcile_run_metadata,
    run_generation_with_frozen_reconciliation,
)


pytestmark = [pytest.mark.unit]


def _frozen_payload() -> dict[str, object]:
    return {
        "agent_summary": {
            "run_status": "completed",
            "report_status": "full_agent_report",
            "provider_mode": "tool_mediated_live_google",
            "final_synthesis_authored_by": "portfolio_manager_agent",
            "role_summaries": (),
            "tool_run_artifact": {
                "artifact_schema_version": "p36_tool_run_freeze_v1",
                "provider_runs": (),
                "pm_fallback_reason": None,
                "pm_gate_failure_code": None,
            },
        }
    }


def _export_stub(_payload: object, archive_dir: Path) -> None:
    archive_dir.mkdir(parents=True, exist_ok=True)
    (archive_dir / "agent-team-artifact.json").write_text("{}\n", encoding="utf-8")
    (archive_dir / "agent-team-report.md").write_text("frozen report\n", encoding="utf-8")


@pytest.mark.parametrize("wrapper_exception", (False, True))
def test_frozen_marker_overrides_clean_or_exception_wrapper_exit(
    tmp_path: Path,
    wrapper_exception: bool,
) -> None:
    archive_dir = tmp_path / "run"
    archive_dir.mkdir()
    (archive_dir / "run-metadata-resolved.json").write_text("{}\n", encoding="utf-8")
    readback_calls = 0

    def generation_attempt() -> GenerationAttemptResult:
        if wrapper_exception:
            raise RuntimeError("synthetic wrapper failure")
        return GenerationAttemptResult(http_status=201, exit_code=0)

    def frozen_readback() -> dict[str, object]:
        nonlocal readback_calls
        readback_calls += 1
        return _frozen_payload()

    metadata = run_generation_with_frozen_reconciliation(
        generation_attempt=generation_attempt,
        frozen_readback=frozen_readback,
        archive_dir=archive_dir,
        metadata_seed={"run_id": "p36-test-run", "generation_attempt_count": 1},
        export_frozen_artifact=_export_stub,
    )

    assert readback_calls == 1
    assert metadata["generation_marker_observed"] is True
    assert metadata["status"] == "generation_completed"
    assert metadata["next_action"] == "complete_no_regeneration"
    assert metadata["next_action"] != "stop_no_retry"
    assert metadata["report_artifact_archived"] is True
    assert metadata["report_markdown_archived"] is True
    assert metadata["wrapper_exit_status"] == ("exception" if wrapper_exception else "clean")
    assert (archive_dir / "run-metadata.json").is_file()
    assert not (archive_dir / "run-metadata-resolved.json").exists()
    assert [path.name for path in archive_dir.glob("run-metadata*.json")] == ["run-metadata.json"]
    assert json.loads((archive_dir / "run-metadata.json").read_text(encoding="utf-8")) == metadata


def test_missing_frozen_marker_never_reports_generation_observed(tmp_path: Path) -> None:
    metadata = run_generation_with_frozen_reconciliation(
        generation_attempt=lambda: GenerationAttemptResult(http_status=500, exit_code=1),
        frozen_readback=lambda: {"agent_summary": None},
        archive_dir=tmp_path / "run",
        metadata_seed={"run_id": "p36-test-run", "generation_attempt_count": 1},
    )

    assert metadata["generation_marker_observed"] is False
    assert metadata["status"] == "generation_not_observed"
    assert metadata["next_action"] == "retry_only_after_confirmed_no_frozen_artifact"


def test_frozen_marker_survives_archive_export_failure(tmp_path: Path) -> None:
    def failed_export(_payload: object, _archive_dir: Path) -> None:
        raise OSError("synthetic archive failure")

    metadata = run_generation_with_frozen_reconciliation(
        generation_attempt=lambda: GenerationAttemptResult(http_status=201, exit_code=0),
        frozen_readback=_frozen_payload,
        archive_dir=tmp_path / "run",
        metadata_seed={"run_id": "p36-test-run", "generation_attempt_count": 1},
        export_frozen_artifact=failed_export,
    )

    assert metadata["generation_marker_observed"] is True
    assert metadata["wrapper_exit_status"] == "exception"
    assert metadata["status"] == "generation_observed_archive_incomplete"
    assert metadata["next_action"] == "reconcile_archive_no_regeneration"


def _reconcile(
    archive_dir: Path,
    *,
    run_id: str,
    frozen_payload: dict[str, object] | None = None,
) -> dict[str, object]:
    return reconcile_run_metadata(
        archive_dir=archive_dir,
        metadata_seed={"run_id": run_id, "generation_attempt_count": 1},
        frozen_payload=frozen_payload,
        readback_resolved=True,
        wrapper_exit_status="clean",
        http_status=201 if frozen_payload is not None else 500,
        exit_code=0 if frozen_payload is not None else 1,
        generation_started_at_utc="2026-07-21T00:00:00Z",
        elapsed_seconds=1.0,
    )


def test_completed_archive_refuses_different_run_and_preserves_bytes(tmp_path: Path) -> None:
    archive_dir = tmp_path / "run"
    archive_dir.mkdir()
    destination = archive_dir / "run-metadata.json"
    original = b'{\n  "generation_marker_observed": true,\n  "run_id": "earlier-run",\n  "status": "generation_completed"\n}\n'
    destination.write_bytes(original)

    metadata = _reconcile(archive_dir, run_id="later-run")

    assert destination.read_bytes() == original
    assert metadata["run_id"] == "earlier-run"
    assert metadata["generation_marker_observed"] is True
    assert metadata["archive_write_refused"] is True
    assert "archive_write_refused" not in json.loads(destination.read_text(encoding="utf-8"))


def test_completed_archive_allows_same_run_reconciliation(tmp_path: Path) -> None:
    archive_dir = tmp_path / "run"
    archive_dir.mkdir()
    destination = archive_dir / "run-metadata.json"
    destination.write_text(
        json.dumps({"generation_marker_observed": True, "run_id": "same-run"}) + "\n",
        encoding="utf-8",
    )

    metadata = _reconcile(archive_dir, run_id="same-run", frozen_payload=_frozen_payload())

    assert metadata["run_id"] == "same-run"
    assert metadata["generation_marker_observed"] is True
    assert "archive_write_refused" not in metadata
    assert json.loads(destination.read_text(encoding="utf-8")) == metadata


def test_archive_without_completed_marker_allows_overwrite(tmp_path: Path) -> None:
    archive_dir = tmp_path / "run"
    archive_dir.mkdir()
    destination = archive_dir / "run-metadata.json"
    destination.write_text(
        json.dumps({"generation_marker_observed": False, "run_id": "earlier-run"}) + "\n",
        encoding="utf-8",
    )

    metadata = _reconcile(archive_dir, run_id="later-run")

    assert metadata["run_id"] == "later-run"
    assert metadata["generation_marker_observed"] is False
    assert "archive_write_refused" not in metadata
    assert json.loads(destination.read_text(encoding="utf-8")) == metadata


def test_refused_archive_write_does_not_unlink_sibling_metadata(tmp_path: Path) -> None:
    archive_dir = tmp_path / "run"
    archive_dir.mkdir()
    destination = archive_dir / "run-metadata.json"
    destination.write_text(
        json.dumps({"generation_marker_observed": True, "run_id": "earlier-run"}) + "\n",
        encoding="utf-8",
    )
    sibling = archive_dir / "run-metadata-resolved.json"
    sibling.write_text('{"preserved": true}\n', encoding="utf-8")

    metadata = _reconcile(archive_dir, run_id="later-run")

    assert metadata["archive_write_refused"] is True
    assert sibling.read_text(encoding="utf-8") == '{"preserved": true}\n'


def test_unreadable_existing_metadata_is_explicitly_overwritten(tmp_path: Path) -> None:
    archive_dir = tmp_path / "run"
    archive_dir.mkdir()
    destination = archive_dir / "run-metadata.json"
    destination.write_text("not-json\n", encoding="utf-8")

    metadata = _reconcile(archive_dir, run_id="replacement-run")

    assert metadata["run_id"] == "replacement-run"
    assert json.loads(destination.read_text(encoding="utf-8")) == metadata
