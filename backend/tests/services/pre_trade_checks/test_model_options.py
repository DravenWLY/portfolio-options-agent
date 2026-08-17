from dataclasses import replace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.pre_trade_checks import PreTradeCheckCommand, PreTradeCheckModelSelection
from app.services.pre_trade_checks import admission, model_options
from app.services.agent_team.llm_clients.config import load_llm_runtime_snapshot


def _command(*, selection: PreTradeCheckModelSelection | None = None) -> PreTradeCheckCommand:
    return PreTradeCheckCommand.model_validate(
        {
            "supported_flow": "stock_buy",
            "symbol": "XYZ",
            "quantity": "2",
            "price_assumption": "10",
            "portfolio_context_selection": {"mode": "latest_available"},
            "review_account_selection": {"mode": "unselected"},
            **({"model_selection": selection.model_dump()} if selection is not None else {}),
        }
    )


def _disabled_selection() -> PreTradeCheckModelSelection:
    cheap = next(entry for entry in model_options.MODEL_REGISTRY if entry.tier == "cheap")
    deep = next(entry for entry in model_options.MODEL_REGISTRY if entry.tier == "deep")
    return PreTradeCheckModelSelection(
        cheap_model_option_id=cheap.model_option_id,
        deep_model_option_id=deep.model_option_id,
    )


def test_registry_is_static_closed_and_capabilities_are_complete() -> None:
    assert model_options.MODEL_REGISTRY_VERSION == "p36-model-registry-v1"
    assert all(not entry.enabled for entry in model_options.MODEL_REGISTRY)
    assert all(
        (entry.provider, entry.model_id) in model_options.MODEL_CAPABILITIES
        for entry in model_options.MODEL_REGISTRY
    )
    assert {
        entry.model_id
        for entry in model_options.MODEL_REGISTRY
    } == {
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-2.5-flash-lite",
        "gemini-3.7-flash",
        "gemini-3.5-flash",
        "gpt-4o-mini",
        "claude-sonnet-5",
    }
    assert all(
        entry.entitlement_state == "confirmed"
        for entry in model_options.MODEL_REGISTRY
        if entry.provider == "google"
    )
    retiring = next(
        entry for entry in model_options.MODEL_REGISTRY if entry.model_id == "gemini-3.1-flash-lite"
    )
    assert retiring.announced_shutdown_date.isoformat() == "2027-05-07"
    assert all(entry.model_option_id not in {entry.provider, entry.model_id} for entry in model_options.MODEL_REGISTRY)


def test_registry_manifest_pins_every_opaque_binding() -> None:
    manifest = {
        entry.model_option_id: (
            entry.provider,
            entry.model_id,
            entry.tier,
            entry.enabled,
            entry.entitlement_state,
            entry.announced_shutdown_date.isoformat() if entry.announced_shutdown_date else None,
            entry.registry_version,
        )
        for entry in model_options.MODEL_REGISTRY
    }
    assert manifest == {
        "mopt_7f3c1a9e": ("google", "gemini-3.5-flash-lite", "cheap", False, "confirmed", None, "p36-model-registry-v1"),
        "mopt_91c4a6d2": ("google", "gemini-3.1-flash-lite", "cheap", False, "confirmed", "2027-05-07", "p36-model-registry-v1"),
        "mopt_2e8a5c47": ("google", "gemini-2.5-flash-lite", "cheap", False, "confirmed", None, "p36-model-registry-v1"),
        "mopt_3a7e5c19": ("google", "gemini-3.7-flash", "deep", False, "confirmed", None, "p36-model-registry-v1"),
        "mopt_6f2c8d41": ("google", "gemini-3.5-flash", "deep", False, "confirmed", None, "p36-model-registry-v1"),
        "mopt_8a4e2c71": ("openai", "gpt-4o-mini", "cheap", False, "unconfirmed", None, "p36-model-registry-v1"),
        "mopt_5c9d7b13": ("anthropic", "claude-sonnet-5", "deep", False, "unavailable", None, "p36-model-registry-v1"),
    }


def test_registry_excludes_floating_google_aliases() -> None:
    assert model_options.PROHIBITED_FLOATING_MODEL_ALIASES == {
        "gemini-flash-latest",
        "gemini-flash-lite-latest",
        "gemini-pro-latest",
    }
    assert {
        entry.model_id for entry in model_options.MODEL_REGISTRY
    }.isdisjoint(model_options.PROHIBITED_FLOATING_MODEL_ALIASES)


def test_registry_has_closed_role_tiers_and_single_provider_key_map() -> None:
    assert model_options.MODEL_TIER_BY_ROLE == {
        "fundamentals_analyst": "cheap",
        "news_analyst": "cheap",
        "technical_analyst": "cheap",
        "risk_management_agent": "deep",
        "portfolio_manager_agent": "deep",
    }
    assert {entry.tier for entry in model_options.MODEL_REGISTRY} == {"cheap", "deep"}
    assert model_options.PROVIDER_API_KEY_ENV == {
        "google": "GOOGLE_API_KEY",
        "openai": "OPENAI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
    }
    assert model_options.PROVIDER_API_KEY_ENV is not None


def test_options_projection_is_lossy_and_default_requires_both_available_tiers() -> None:
    response = model_options.read_model_options(
        {
            "POA_LLM_MODE": "live",
            "POA_LLM_PROVIDER": "google",
            "GOOGLE_API_KEY": "synthetic-secret-must-not-leak",
        }
    )
    serialized = response.model_dump_json()
    assert response.default_selection is None
    assert response.quota_state == "unknown"
    assert "gemini-" not in serialized
    assert "gpt-4o-mini" not in serialized
    assert "claude-sonnet-5" not in serialized
    assert "GOOGLE_API_KEY" not in serialized
    assert "synthetic-secret-must-not-leak" not in serialized
    assert all(option.model_option_id.startswith("mopt_") for option in response.options)


def test_candidate_chain_snapshot_is_a_configuration_conflict_without_leaking_values() -> None:
    snapshot = load_llm_runtime_snapshot(
        {
            "POA_LLM_MODE": "live",
            "POA_LLM_PROVIDER": "google",
            "POA_LLM_MODEL_CANDIDATES": "secret-model-a,secret-model-b",
            "GOOGLE_API_KEY": "synthetic-secret",
        }
    )
    with pytest.raises(model_options.ModelSelectionError) as exc_info:
        model_options.resolve_model_selection(
            {"cheap_model_option_id": "mopt_7f3c1a9e", "deep_model_option_id": "mopt_3a7e5c19"},
            runtime_snapshot=snapshot,
        )
    assert exc_info.value.code == "model_selection_configuration_conflict"
    assert "secret-model" not in str(exc_info.value)
    assert "synthetic-secret" not in str(exc_info.value)
    assert "secret-model" not in model_options.read_model_options(runtime_snapshot=snapshot).model_dump_json()


def test_enabled_confirmed_pair_requires_live_mode_and_each_provider_credential(monkeypatch: pytest.MonkeyPatch) -> None:
    google_deep = next(entry for entry in model_options.MODEL_REGISTRY if entry.model_option_id == "mopt_3a7e5c19")
    openai_cheap = next(entry for entry in model_options.MODEL_REGISTRY if entry.model_option_id == "mopt_8a4e2c71")
    patched = tuple(
        replace(
            entry,
            enabled=True,
            entitlement_state="confirmed",
        )
        if entry.model_option_id in {google_deep.model_option_id, openai_cheap.model_option_id}
        else entry
        for entry in model_options.MODEL_REGISTRY
    )
    monkeypatch.setattr(model_options, "MODEL_REGISTRY", patched)
    selection = {
        "cheap_model_option_id": openai_cheap.model_option_id,
        "deep_model_option_id": google_deep.model_option_id,
    }
    live_env = {
        "POA_LLM_MODE": "live",
        "POA_LLM_PROVIDER": "google",
        "OPENAI_API_KEY": "openai-presence-only",
        "GOOGLE_API_KEY": "google-presence-only",
    }
    resolved = model_options.resolve_model_selection(selection, env=live_env)
    assert resolved.cheap.provider == "openai"
    assert resolved.deep.provider == "google"
    with pytest.raises(model_options.ModelSelectionError) as missing_credential:
        model_options.resolve_model_selection(
            selection,
            env={"POA_LLM_MODE": "live", "OPENAI_API_KEY": "openai-presence-only"},
        )
    assert missing_credential.value.code == "model_option_unavailable"
    with pytest.raises(model_options.ModelSelectionError) as mock_mode:
        model_options.resolve_model_selection(
            selection,
            env={"POA_LLM_MODE": "mock", "OPENAI_API_KEY": "openai-presence-only", "GOOGLE_API_KEY": "google-presence-only"},
        )
    assert mock_mode.value.code == "model_option_unavailable"


def test_explicit_default_pair_does_not_follow_registry_order(monkeypatch: pytest.MonkeyPatch) -> None:
    patched = tuple(
        replace(entry, enabled=True, entitlement_state="confirmed")
        if entry.model_option_id in {"mopt_7f3c1a9e", "mopt_3a7e5c19"}
        else entry
        for entry in reversed(model_options.MODEL_REGISTRY)
    )
    monkeypatch.setattr(model_options, "MODEL_REGISTRY", patched)
    response = model_options.read_model_options(
        {"POA_LLM_MODE": "live", "GOOGLE_API_KEY": "google-presence-only"}
    )
    assert response.default_selection is not None
    assert response.default_selection.cheap_model_option_id == "mopt_7f3c1a9e"
    assert response.default_selection.deep_model_option_id == "mopt_3a7e5c19"


def test_anthropic_capability_record_is_unavailable_without_provider_branch() -> None:
    capability = model_options.MODEL_CAPABILITIES[("anthropic", "claude-sonnet-5")]
    assert capability.adapter_available is False
    assert capability.supports_tool_mediated_requests is False


@pytest.mark.parametrize(
    ("selection", "code"),
    [
        (None, "model_option_not_allowed"),
        ({"cheap_model_option_id": "mopt_unknown1", "deep_model_option_id": "mopt_unknown2"}, "model_option_not_allowed"),
        ({"cheap_model_option_id": "gemini-3.5-flash-lite", "deep_model_option_id": "claude-sonnet-5"}, "model_option_not_allowed"),
    ],
)
def test_unknown_missing_and_raw_model_selectors_fail_closed(selection: object, code: str) -> None:
    with pytest.raises(model_options.ModelSelectionError) as exc_info:
        model_options.resolve_model_selection(selection)
    assert exc_info.value.code == code


def test_disabled_and_unentitled_entries_never_resolve_or_fall_back() -> None:
    with pytest.raises(model_options.ModelSelectionError) as exc_info:
        model_options.resolve_model_selection(_disabled_selection())
    assert exc_info.value.code == "model_option_not_allowed"

    command = _command()
    with pytest.raises(model_options.ModelSelectionError) as missing_info:
        admission.admit_pre_trade_check(
            None,  # validation must finish before any DB access
            uuid4(),
            command,
            "synthetic-idempotency-key",
            digest_key=b"test-only-key",
            require_model_selection=True,
        )
    assert missing_info.value.code == "model_option_not_allowed"


def test_client_raw_model_string_is_rejected_before_any_provider_boundary() -> None:
    with pytest.raises(ValidationError):
        PreTradeCheckModelSelection.model_validate(
            {
                "cheap_model_option_id": "gemini-3.5-flash-lite",
                "deep_model_option_id": "mopt_3a7e5c19",
            }
        )
    with pytest.raises(ValidationError):
        PreTradeCheckCommand.model_validate(
            {
                **_command().model_dump(),
                "model_selection": {
                    "cheap_model_option_id": "mopt_7f3c1a9e",
                    "deep_model_option_id": "mopt_3a7e5c19",
                    "live_enabled": True,
                },
            }
        )


def test_model_selection_is_in_full_digest_but_not_suppression_projection() -> None:
    from app.services.pre_trade_checks.admission import (
        canonical_command,
        canonical_suppression_command,
        suppression_command_digest,
    )

    selection = _disabled_selection()
    command_without = _command()
    command_with = _command(selection=selection)
    user_id = uuid4()
    assert canonical_command(command_without) != canonical_command(command_with)
    assert canonical_suppression_command(command_without) == canonical_suppression_command(command_with)
    assert suppression_command_digest(user_id, command_without, digest_key=b"test-only-key") == suppression_command_digest(
        user_id, command_with, digest_key=b"test-only-key"
    )
