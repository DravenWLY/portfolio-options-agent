import json
from collections.abc import Mapping
from uuid import uuid4

from app.schemas.pre_trade_checks import PreTradeCheckCommand, PreTradeCheckModelSelection
from app.services.pre_trade_checks import admission


_RESTORATION_REQUIREMENT = (
    "Adding or removing a PreTradeCheckCommand field requires restoring the held "
    "suppression_command_digest slice and migration 0026 first; otherwise two "
    "equivalent commands can differ and miss the equivalent-command suppression lookup."
)
_COMMAND_FIELDS = frozenset(
    {
        "supported_flow",
        "symbol",
        "quantity",
        "price_assumption",
        "option_leg",
        "portfolio_context_selection",
        "review_account_selection",
        "model_selection",
    }
)
_SUPPRESSION_PROJECTION_FIELD_PATHS = frozenset(
    {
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
    }
)
_MODEL_SELECTION_FIELD_PATHS = frozenset(
    {
        "model_selection",
        "model_selection.cheap_model_option_id",
        "model_selection.deep_model_option_id",
    }
)


def _stock_command() -> PreTradeCheckCommand:
    return PreTradeCheckCommand.model_validate(
        {
            "supported_flow": "stock_buy",
            "symbol": "XYZ",
            "quantity": "2",
            "price_assumption": "10",
            "portfolio_context_selection": {
                "mode": "selected_context",
                "context_reference": "ctx_abcdefgh",
            },
            "review_account_selection": {
                "mode": "selected_account",
                "account_reference": "acctref_abcdefgh",
            },
        }
    )


def _stock_command_with_model_selection() -> PreTradeCheckCommand:
    payload = _stock_command().model_dump(mode="json")
    payload["model_selection"] = PreTradeCheckModelSelection(
        cheap_model_option_id="mopt_7f3c1a9e",
        deep_model_option_id="mopt_3a7e5c19",
    ).model_dump(mode="json")
    return PreTradeCheckCommand.model_validate(payload)


def _option_command() -> PreTradeCheckCommand:
    return PreTradeCheckCommand.model_validate(
        {
            "supported_flow": "cash_secured_put",
            "option_leg": {
                "underlying_symbol": "XYZ",
                "option_type": "put",
                "leg_action": "sell_to_open",
                "expiration_date": "2026-12-18",
                "strike": "50",
                "quantity": "1",
                "premium": "2",
                "multiplier": "100",
                "occ_symbol": "XYZ261218P00050000",
                "support_status": "manual_review_required",
                "unsupported_reason": "synthetic fixture",
            },
            "portfolio_context_selection": {
                "mode": "selected_context",
                "context_reference": "ctx_abcdefgh",
            },
            "review_account_selection": {
                "mode": "selected_account",
                "account_reference": "acctref_abcdefgh",
            },
        }
    )


def _field_paths(value: Mapping[str, object], prefix: str = "") -> set[str]:
    paths: set[str] = set()
    for key, nested in value.items():
        path = f"{prefix}.{key}" if prefix else key
        paths.add(path)
        if isinstance(nested, Mapping):
            paths.update(_field_paths(nested, path))
    return paths


def _suppression_projection(command: PreTradeCheckCommand) -> Mapping[str, object]:
    projection = getattr(admission, "suppression_command_projection", None)
    if projection is not None:
        projected = projection(command)
        canonical = json.loads(admission.canonical_command(command))
        canonical_paths = _field_paths(canonical)
        projected_paths = _field_paths(projected)
        assert canonical_paths - _MODEL_SELECTION_FIELD_PATHS == projected_paths, _RESTORATION_REQUIREMENT
        assert projected_paths.isdisjoint(_MODEL_SELECTION_FIELD_PATHS), _RESTORATION_REQUIREMENT
        return projected
    # T1's committed command has no additive fields, so its complete canonical
    # shape is byte-equivalent to the future model-independent projection.
    return json.loads(admission.canonical_command(command))


def test_command_growth_requires_restoring_suppression_projection_first() -> None:
    assert frozenset(PreTradeCheckCommand.model_fields) == _COMMAND_FIELDS, _RESTORATION_REQUIREMENT

    projected_paths = frozenset(
        path
        for command in (
            _stock_command(),
            _stock_command_with_model_selection(),
            _option_command(),
        )
        for path in _field_paths(_suppression_projection(command))
    )
    assert projected_paths == _SUPPRESSION_PROJECTION_FIELD_PATHS, _RESTORATION_REQUIREMENT


def test_model_selection_is_excluded_only_from_suppression_digest() -> None:
    user_id = uuid4()
    base = _stock_command()
    selected = _stock_command_with_model_selection()
    base_active_digest = admission.command_digests(
        user_id,
        base,
        "client-key-123456",
        digest_key=b"test-only-key",
    )[1]
    selected_active_digest = admission.command_digests(
        user_id,
        selected,
        "client-key-123456",
        digest_key=b"test-only-key",
    )[1]

    assert admission.suppression_command_digest(
        user_id,
        base,
        digest_key=b"test-only-key",
    ) == admission.suppression_command_digest(
        user_id,
        selected,
        digest_key=b"test-only-key",
    )
    assert admission.canonical_command(base) != admission.canonical_command(selected)
    assert base_active_digest != selected_active_digest
