from app.services.agent_team.auditing.analyst_note import (
    ANALYST_NOTE_NO_FACTS_FLAG,
    AnalystNote,
    validate_analyst_note_diagnostic,
)
from tests.agent_team_analyst_note_batch_harness import (
    closed_batch_diagnostic_values,
    evaluate_analyst_note_batch,
    is_closed_batch_diagnostic_value,
)


def test_p36_n4_batch_harness_records_every_item_failure_in_document_order() -> None:
    note = AnalystNote(
        observation=(
            "the amount is 45",
            "the review references january",
        ),
        why_it_matters=("the value uses source_key",),
        what_to_verify=("Verify # heading.",),
    )

    runtime_flag, runtime_code = validate_analyst_note_diagnostic(note)
    diagnostic = evaluate_analyst_note_batch(
        note,
        role_name="risk_management_agent",
        attempt_index=2,
        provider_status="ok",
        provider_finish_reason="stop",
        composed_words_pre_drop=147,
        composed_words_post_drop=0,
        window=(125, 450),
    )

    assert (runtime_flag, runtime_code) == (ANALYST_NOTE_NO_FACTS_FLAG, "no_facts_number")
    assert diagnostic.per_item_outcome_codes == (
        "no_facts_number",
        "no_facts_date",
        "no_facts_internal_token",
        "no_facts_markup",
    )
    assert diagnostic.item_count == 4
    assert diagnostic.failed_item_count == 4
    assert diagnostic.composed_words_pre_drop == 147
    assert diagnostic.composed_words_post_drop == 0
    assert (diagnostic.window_low, diagnostic.window_high) == (125, 450)


def test_p36_n4_batch_harness_record_is_closed_codes_and_integers_by_construction() -> None:
    note = AnalystNote(
        observation=("the private note says api_key is omitted",),
        why_it_matters=("the concentration remains descriptive",),
        what_to_verify=("Verify the frozen scope before relying on this section.",),
    )

    diagnostic = evaluate_analyst_note_batch(
        note,
        role_name="untrusted model authored role",
        attempt_index="not-an-integer",
        provider_status="untrusted model authored provider",
        provider_finish_reason={"untrusted"},
        composed_words_pre_drop="not-an-integer",
        composed_words_post_drop=-1,
        window=("not-an-integer", 450),
    )

    assert diagnostic.as_dict().keys() == {
        "role_name",
        "attempt_index",
        "item_count",
        "per_item_outcome_codes",
        "failed_item_count",
        "composed_words_pre_drop",
        "composed_words_post_drop",
        "window_low",
        "window_high",
        "provider_status",
        "provider_finish_reason",
    }
    assert all(is_closed_batch_diagnostic_value(value) for value in closed_batch_diagnostic_values(diagnostic))
    assert diagnostic.role_name == "unknown"
    assert diagnostic.provider_status == "failed"
    assert diagnostic.provider_finish_reason == "unknown"
