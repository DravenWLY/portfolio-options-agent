from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json

import pytest

from app.services.agent_team.measurement.n4_atom_measurement import build_synthetic_n4_cases
from app.services.agent_team.measurement.n4_synthetic_prose_capture import (
    N4_PROSE_CAPTURE_ENV,
    N4_PROSE_CAPTURE_RECORD_FIELDS,
    N4_PROSE_CAPTURE_SPLIT_SEED,
    N4FounderSampleMetadata,
    N4SyntheticProseCaptureRun,
    build_n4_development_founder_sample,
    build_n4_synthetic_prose_capture_run,
    capture_n4_synthetic_prose,
    expire_n4_synthetic_prose_capture,
    n4_prose_capture_assignments,
    teardown_n4_synthetic_prose_capture,
)


def _reports_root(tmp_path):
    root = tmp_path / "reports"
    root.mkdir()
    return root


def _run():
    return build_n4_synthetic_prose_capture_run(build_synthetic_n4_cases(), batch_id="p36-n4m-test")


def _capture(run, reports_root, *, atom_texts=("the synthetic review remains bounded",), composed_section="## Analysis\nThe synthetic review remains bounded.", env=None):
    return capture_n4_synthetic_prose(
        run,
        note_index=0,
        atom_texts=atom_texts,
        composed_section=composed_section,
        reports_root=reports_root,
        environ=env,
    )


def test_n4_prose_capture_is_inert_without_the_explicit_opt_in(monkeypatch, tmp_path) -> None:
    reports_root = _reports_root(tmp_path)
    run = _run()
    monkeypatch.setattr("app.services.agent_team.measurement.n4_synthetic_prose_capture._prose_record", lambda **_: (_ for _ in ()).throw(AssertionError("record constructed")))

    receipt = _capture(run, reports_root, env={})

    assert receipt.outcome_code == "capture_disabled"
    assert not tuple(reports_root.rglob("*.json"))


def test_n4_prose_capture_requires_the_private_synthetic_attestation(tmp_path) -> None:
    reports_root = _reports_root(tmp_path)
    forged = object.__new__(N4SyntheticProseCaptureRun)

    receipt = _capture(forged, reports_root, env={N4_PROSE_CAPTURE_ENV: "1"})

    assert receipt.outcome_code == "synthetic_attestation_missing"
    assert not tuple(reports_root.rglob("*.json"))


def test_n4_prose_capture_rejects_any_non_fixture_or_persisted_context_shape(tmp_path) -> None:
    reports_root = _reports_root(tmp_path)

    with pytest.raises(ValueError, match="synthetic fixture cases"):
        build_n4_synthetic_prose_capture_run((object(),), batch_id="p36-n4m-test")
    receipt = _capture(object(), reports_root, env={N4_PROSE_CAPTURE_ENV: "1"})

    assert receipt.outcome_code == "synthetic_attestation_missing"
    with pytest.raises(AttributeError):
        object.__setattr__(_run(), "saved_review_id", "forbidden")
    assert not tuple(reports_root.rglob("*.json"))


def test_n4_prose_capture_writes_only_the_allowlisted_record_in_the_designated_partition(tmp_path) -> None:
    reports_root = _reports_root(tmp_path)
    run = _run()

    receipt = _capture(run, reports_root, env={N4_PROSE_CAPTURE_ENV: "1"})
    written = tuple(reports_root.rglob("*.json"))

    assert receipt.outcome_code == "captured"
    assert len(written) == 1
    assert written[0].parent.parts[-2:] == ("development", "p36-n4m-test")
    record = json.loads(written[0].read_text(encoding="utf-8"))
    assert tuple(record) == N4_PROSE_CAPTURE_RECORD_FIELDS
    assert record["atom_texts"] == ["the synthetic review remains bounded"]
    assert "outcome" not in record and "path" not in record and "provider" not in record


def test_n4_prose_capture_uses_a_deterministic_split_and_sealed_custody_path() -> None:
    first = build_n4_synthetic_prose_capture_run(
        build_synthetic_n4_cases(), batch_id="p36-n4m-first", split_seed=N4_PROSE_CAPTURE_SPLIT_SEED
    )
    second = build_n4_synthetic_prose_capture_run(
        build_synthetic_n4_cases(), batch_id="p36-n4m-second", split_seed=N4_PROSE_CAPTURE_SPLIT_SEED
    )

    assignments = n4_prose_capture_assignments(first)
    assert assignments == n4_prose_capture_assignments(second)
    assert sum(partition == "development" for _, partition in assignments) == 60
    assert sum(partition == "sealed" for _, partition in assignments) == 60


@pytest.mark.parametrize(
    ("text", "outcome"),
    (
        ("secret_key=abcdefghi", "safety_secret_like"),
        ("account_id: synthetic-value", "safety_private_or_identifier"),
        ("https://example.invalid/private", "safety_source_or_url"),
        ("raw reference filref_example", "safety_source_or_url"),
        ("the EDGAR source was named", "safety_source_or_url"),
    ),
)
def test_n4_prose_capture_discards_safety_hits_before_writing_any_bytes(tmp_path, capsys, text: str, outcome: str) -> None:
    reports_root = _reports_root(tmp_path)
    receipt = _capture(_run(), reports_root, atom_texts=(text,), composed_section=text, env={N4_PROSE_CAPTURE_ENV: "1"})

    captured = capsys.readouterr()
    assert receipt.outcome_code == outcome
    assert not tuple(reports_root.rglob("*.json"))
    assert text not in captured.out
    assert text not in captured.err


def test_n4_prose_capture_retains_safe_prose_that_would_fail_note_or_advice_validation(tmp_path) -> None:
    reports_root = _reports_root(tmp_path)
    text = "You should change the position after reviewing the synthetic note."

    receipt = _capture(_run(), reports_root, atom_texts=(text,), composed_section=text, env={N4_PROSE_CAPTURE_ENV: "1"})

    assert receipt.outcome_code == "captured"
    assert text in next(reports_root.rglob("*.json")).read_text(encoding="utf-8")


def test_n4_prose_capture_injection_never_reaches_file_stream_or_receipt(tmp_path, capsys) -> None:
    reports_root = _reports_root(tmp_path)
    injected = "api_key=abcdefghijk https://example.invalid/hidden"

    receipt = _capture(_run(), reports_root, atom_texts=(injected,), composed_section=injected, env={N4_PROSE_CAPTURE_ENV: "1"})
    stream = capsys.readouterr()

    assert receipt.outcome_code == "safety_secret_like"
    assert injected not in stream.out + stream.err + repr(receipt)
    assert not tuple(reports_root.rglob("*"))


def test_n4_prose_capture_write_error_never_echoes_safe_candidate_text(monkeypatch, tmp_path, capsys) -> None:
    reports_root = _reports_root(tmp_path)
    text = "safe synthetic prose that must stay out of errors"

    def fail_write(*_args, **_kwargs) -> None:
        raise OSError(text)

    monkeypatch.setattr("app.services.agent_team.measurement.n4_synthetic_prose_capture._write_record", fail_write)
    receipt = _capture(_run(), reports_root, atom_texts=(text,), composed_section=text, env={N4_PROSE_CAPTURE_ENV: "1"})
    stream = capsys.readouterr()

    assert receipt.outcome_code == "capture_write_failed"
    assert text not in stream.out + stream.err + repr(receipt)
    assert not tuple(reports_root.rglob("*.json"))


def test_n4_prose_capture_teardown_and_expiry_remove_both_halves(tmp_path) -> None:
    reports_root = _reports_root(tmp_path)
    run = _run()
    _capture(run, reports_root, env={N4_PROSE_CAPTURE_ENV: "1"})
    sealed = capture_n4_synthetic_prose(
        run,
        note_index=60,
        atom_texts=("the synthetic review remains bounded",),
        composed_section="The synthetic review remains bounded.",
        reports_root=reports_root,
        environ={N4_PROSE_CAPTURE_ENV: "1"},
    )
    assert sealed.outcome_code == "captured"
    assert next(reports_root.rglob("note-060.json")).parent.parts[-2:] == ("sealed", "p36-n4m-test")
    assert teardown_n4_synthetic_prose_capture(reports_root, batch_id="p36-n4m-test") == "teardown_complete"
    assert not tuple(reports_root.rglob("*.json"))

    expired_run = build_n4_synthetic_prose_capture_run(
        build_synthetic_n4_cases(), batch_id="p36-n4m-expired", created_at=datetime.now(UTC) - timedelta(days=15)
    )
    _capture(expired_run, reports_root, env={N4_PROSE_CAPTURE_ENV: "1"})
    assert expire_n4_synthetic_prose_capture(reports_root) == ("p36-n4m-expired",)
    assert not tuple(reports_root.rglob("p36-n4m-expired"))


def test_n4_prose_capture_teardown_refuses_a_misplaced_batch_file(tmp_path) -> None:
    reports_root = _reports_root(tmp_path)
    misplaced = reports_root / "p36-n4m-1" / "misplaced" / "p36-n4m-test"
    misplaced.mkdir(parents=True)
    (misplaced / "note.json").write_text("safe synthetic text", encoding="utf-8")

    with pytest.raises(RuntimeError, match="teardown failed"):
        teardown_n4_synthetic_prose_capture(reports_root, batch_id="p36-n4m-test")

    assert (misplaced / "note.json").exists()


def test_n4_prose_capture_founder_sample_uses_development_only_and_safe_metadata(tmp_path) -> None:
    reports_root = _reports_root(tmp_path)
    run = _run()
    metadata = []
    for note_index, role_name in enumerate(("risk_management_agent", "technical_analyst", "fundamentals_analyst", "news_analyst")):
        for offset, outcome in ((0, "accepted"), (4, "withheld")):
            current_index = note_index + offset
            text = f"development prose {role_name} {outcome}"
            assert capture_n4_synthetic_prose(
                run,
                note_index=current_index,
                atom_texts=(text,),
                composed_section=text,
                reports_root=reports_root,
                environ={N4_PROSE_CAPTURE_ENV: "1"},
            ).outcome_code == "captured"
            metadata.append(
                N4FounderSampleMetadata(
                    note_index=current_index,
                    role_name=role_name,
                    atom_count=4,
                    dropped_atom_outcome_codes=("accepted",),
                    composed_word_count=4,
                    section_outcome=outcome,
                )
            )
    sealed_text = "sealed text must stay out"
    assert capture_n4_synthetic_prose(
        run,
        note_index=60,
        atom_texts=(sealed_text,),
        composed_section=sealed_text,
        reports_root=reports_root,
        environ={N4_PROSE_CAPTURE_ENV: "1"},
    ).outcome_code == "captured"

    sample = build_n4_development_founder_sample(reports_root, batch_id="p36-n4m-test", metadata=metadata)

    assert len(sample) == 8
    assert {item.role_name for item in sample} == {item.role_name for item in metadata}
    assert {item.section_outcome for item in sample} == {"accepted", "withheld"}
    assert all(set(item.__dict__) == {"role_name", "atom_count", "dropped_atom_outcome_codes", "composed_word_count", "section_outcome", "composed_section"} for item in sample)
    assert sealed_text not in repr(sample)


def test_n4_prose_capture_module_does_not_import_saved_artifact_or_report_generation_surfaces() -> None:
    import inspect
    from app.services.agent_team.measurement import n4_synthetic_prose_capture

    source = inspect.getsource(n4_synthetic_prose_capture)
    assert "app.schemas" not in source
    assert "app.services.reports" not in source
    assert "tool_mediated_runner" not in source
