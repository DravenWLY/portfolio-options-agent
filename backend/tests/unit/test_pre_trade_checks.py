from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.models.pre_trade_check import PreTradeCheckRun
from app.schemas.pre_trade_checks import (
    PreTradeCheckAcceptedRead,
    PreTradeCheckCommand,
    PreTradeCheckCommandWorkItem,
    PreTradeCheckVersionBundle,
    validate_idempotency_key,
)
from app.schemas.reports import SavedReviewArtifactRead
from app.services.pre_trade_checks.admission import (
    CURRENT_REVIEW_BASIS_VERSION_BUNDLE,
    SUPPRESSION_COMMAND_FIELD_PATH_ALLOWLIST,
    SUPPRESSION_COMMAND_PROJECTION_VERSION,
    canonical_command,
    canonical_suppression_command,
    command_digests,
    review_account_digest,
    suppression_command_digest,
)


def _command(*, quantity: str = "2") -> PreTradeCheckCommand:
    return PreTradeCheckCommand.model_validate(
        {
            "supported_flow": "stock_buy",
            "symbol": "XYZ",
            "quantity": quantity,
            "price_assumption": "10",
            "portfolio_context_selection": {"mode": "latest_available"},
            "review_account_selection": {"mode": "unselected"},
        }
    )


def _option_command() -> PreTradeCheckCommand:
    return PreTradeCheckCommand.model_validate(
        {
            "supported_flow": "cash_secured_put",
            "option_leg": {
                "underlying_symbol": "XYZ",
                "option_type": "put",
                "leg_action": "sell_to_open",
                "expiration_date": "2026-06-19",
                "strike": "50",
                "quantity": "1",
                "premium": "2",
                "multiplier": "100",
                "support_status": "supported",
            },
            "portfolio_context_selection": {"mode": "latest_available"},
            "review_account_selection": {"mode": "unselected"},
        }
    )


def test_command_reuses_existing_strict_trade_semantics_and_forbids_private_fields() -> None:
    command = _command()
    assert command.supported_flow == "stock_buy"
    with pytest.raises(ValidationError):
        PreTradeCheckCommand.model_validate({**command.model_dump(), "provider": "google"})


def test_idempotency_key_is_opaque_and_never_part_of_digest_output() -> None:
    validate_idempotency_key("client-key-123456")
    with pytest.raises(ValueError):
        validate_idempotency_key("short")
    with pytest.raises(ValueError):
        validate_idempotency_key("client/key-123456")

    digest = command_digests(uuid4(), _command(), "client-key-123456", digest_key=b"test-only-key")
    assert len(digest) == 3
    assert all(len(item) == 64 for item in digest)
    assert "client-key-123456" not in " ".join(digest)


def test_model_independent_projection_matches_historical_command_bytes_and_digest() -> None:
    for command in (_command(), _option_command()):
        user_id = uuid4()
        assert canonical_suppression_command(command) == canonical_command(command)
        assert suppression_command_digest(user_id, command, digest_key=b"test-only-key") == command_digests(
            user_id, command, "client-key-123456", digest_key=b"test-only-key"
        )[1]


def test_suppression_projection_allowlist_is_literal_and_versioned() -> None:
    assert SUPPRESSION_COMMAND_PROJECTION_VERSION == "upc-suppression-command-v1"
    assert SUPPRESSION_COMMAND_FIELD_PATH_ALLOWLIST == (
        "supported_flow",
        "symbol",
        "quantity",
        "price_assumption",
        "option_leg",
        "option_leg.underlying_symbol",
        "option_leg.option_type",
        "option_leg.leg_action",
        "option_leg.expiration_date",
        "option_leg.strike",
        "option_leg.quantity",
        "option_leg.premium",
        "option_leg.multiplier",
        "option_leg.occ_symbol",
        "option_leg.support_status",
        "option_leg.unsupported_reason",
        "portfolio_context_selection",
        "portfolio_context_selection.mode",
        "portfolio_context_selection.context_reference",
        "review_account_selection",
        "review_account_selection.mode",
        "review_account_selection.account_reference",
    )


def test_suppression_digest_carrier_is_nullable_and_not_globally_unique() -> None:
    column = PreTradeCheckRun.__table__.c.suppression_command_digest
    index = next(
        index
        for index in PreTradeCheckRun.__table__.indexes
        if index.name == "ix_pre_trade_check_suppression_command"
    )

    assert column.nullable is True
    assert index.unique is False
    assert tuple(column.name for column in index.columns) == ("user_id", "suppression_command_digest")


def test_future_command_fields_are_excluded_from_suppression_projection() -> None:
    stock = _command()
    future_stock = stock.model_copy(update={"future_top_level": "must-not-hash"})
    option = _option_command()
    future_leg = option.option_leg.model_copy(update={"future_nested": "must-not-hash"})
    future_option = option.model_copy(update={"option_leg": future_leg})

    assert canonical_suppression_command(future_stock) == canonical_suppression_command(stock)
    assert canonical_suppression_command(future_option) == canonical_suppression_command(option)


def test_suppression_digest_is_absent_from_public_and_frozen_reader_schemas() -> None:
    digest = suppression_command_digest(uuid4(), _command(), digest_key=b"test-only-key")
    assert "suppression_command_digest" not in PreTradeCheckAcceptedRead.model_fields
    assert "suppression_command_digest" not in SavedReviewArtifactRead.model_fields
    assert digest not in PreTradeCheckAcceptedRead.model_json_schema().__repr__()


def test_review_basis_digest_uses_current_reviewed_prompt_and_changes_with_versions() -> None:
    command = _command()
    user_id = uuid4()
    first = command_digests(user_id, command, "client-key-123456", digest_key=b"test-only-key")
    changed_evidence = PreTradeCheckVersionBundle(
        evidence_snapshot_version="snapshot-2026-08-05",
        prompt_version=CURRENT_REVIEW_BASIS_VERSION_BUNDLE.prompt_version,
        gate_version=CURRENT_REVIEW_BASIS_VERSION_BUNDLE.gate_version,
        contract_version=CURRENT_REVIEW_BASIS_VERSION_BUNDLE.contract_version,
    )
    second = command_digests(
        user_id, command, "client-key-123456", digest_key=b"test-only-key", version_bundle=changed_evidence
    )
    changed_prompt = PreTradeCheckVersionBundle(
        evidence_snapshot_version=None,
        prompt_version="p36-role-analysis-reviewed-next",
        gate_version=CURRENT_REVIEW_BASIS_VERSION_BUNDLE.gate_version,
        contract_version=CURRENT_REVIEW_BASIS_VERSION_BUNDLE.contract_version,
    )
    changed_gate = PreTradeCheckVersionBundle(
        evidence_snapshot_version=None,
        prompt_version=CURRENT_REVIEW_BASIS_VERSION_BUNDLE.prompt_version,
        gate_version="v3-reviewed-next",
        contract_version=CURRENT_REVIEW_BASIS_VERSION_BUNDLE.contract_version,
    )
    prompt_digest = command_digests(
        user_id, command, "client-key-123456", digest_key=b"test-only-key", version_bundle=changed_prompt
    )
    gate_digest = command_digests(
        user_id, command, "client-key-123456", digest_key=b"test-only-key", version_bundle=changed_gate
    )
    # PROMPT-TEXT-DRIVEN: the shared analyst prompt version bumps with the N4
    # fact-reference response contract. The bundle carries prompt_version, so the
    # review-basis digest changes with it -- a new prompt IS a new review basis,
    # which is the intended behaviour and not a suppression bypass.
    # Imported locally so this change stays one self-contained hunk: the module
    # import block currently holds another agent's in-flight work.
    from app.services.agent_team.auditing.v3_value_gates import P36_ROLE_PROMPT_VERSION

    assert CURRENT_REVIEW_BASIS_VERSION_BUNDLE.prompt_version == P36_ROLE_PROMPT_VERSION
    assert first[2] != second[2]
    assert first[2] != prompt_digest[2]
    assert first[2] != gate_digest[2]


def test_private_command_work_item_is_strict_and_not_a_public_projection() -> None:
    work_item = PreTradeCheckCommandWorkItem(
        command=_command(),
        command_digest="a" * 64,
        lifecycle_state="queued",
    )
    assert set(work_item.model_dump()) == {"command", "command_digest", "lifecycle_state"}
    with pytest.raises(ValidationError):
        PreTradeCheckCommandWorkItem.model_validate({**work_item.model_dump(), "trace": "secret"})


def test_command_and_user_digest_domains_are_distinct() -> None:
    first = uuid4()
    second = uuid4()
    command = _command()
    first_digests = command_digests(first, command, "client-key-123456", digest_key=b"test-only-key")
    second_digests = command_digests(second, command, "client-key-123456", digest_key=b"test-only-key")
    changed_command = command_digests(
        first,
        _command(quantity="3"),
        "client-key-123456",
        digest_key=b"test-only-key",
    )
    assert first_digests != second_digests
    assert first_digests[1:] != changed_command[1:]
    assert first_digests[0] == command_digests(
        first, command, "client-key-123456", digest_key=b"test-only-key"
    )[0]


def test_selected_account_digest_is_keyed_domain_separated_and_non_reversible() -> None:
    user_id = uuid4()
    account_reference = "acctref_0123456789abcdef0123"

    digest = review_account_digest(user_id, account_reference, digest_key=b"test-only-key")

    assert len(digest) == 64
    assert account_reference not in digest
    assert digest != command_digests(
        user_id,
        _command(),
        "client-key-123456",
        digest_key=b"test-only-key",
    )[1]
    assert digest == review_account_digest(user_id, account_reference, digest_key=b"test-only-key")


def test_accepted_projection_is_strict_and_contains_only_opaque_references() -> None:
    projection = PreTradeCheckAcceptedRead(
        run_reference="ptrun_0123456789abcdef0123456789abcdef",
        thread_reference="rptth_0123456789abcdef0123456789abcdef",
        report_reference="svrev_0123456789abcdef0123456789abcdef",
        reader_phase="preparing_review",
        progress_url="/pre-trade-checks/ptrun_0123456789abcdef0123456789abcdef",
        report_url=None,
        reused_existing_run=False,
        revision=1,
        updated_at=datetime.now(timezone.utc),
    )
    assert set(projection.model_dump()) == {
        "run_reference",
        "thread_reference",
        "report_reference",
        "reader_phase",
        "progress_url",
        "report_url",
        "reused_existing_run",
        "revision",
        "updated_at",
    }
    with pytest.raises(ValidationError):
        PreTradeCheckAcceptedRead.model_validate({**projection.model_dump(), "suppression_marker": "content_withhold"})


def test_pre_trade_http_route_is_not_registered_without_acting_user_resolver() -> None:
    from app.main import app

    assert not any(route.path == "/users/{user_id}/pre-trade-checks" for route in app.routes)
