"""Static, backend-owned model options for the Pre-Trade Check picker.

This module is deliberately provider-call free.  The registry is code-owned,
opaque option identity is retained across registry versions, and the concrete
provider model IDs never cross the browser/admission error boundary.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Final, Literal, Mapping

from app.services.agent_team.llm_clients.config import (
    LLMProviderConfig,
    LLMRuntimeSnapshot,
    PROVIDER_API_KEY_ENV,
    load_llm_runtime_snapshot,
    runtime_snapshot_from_config,
)
from app.schemas.pre_trade_checks import (
    PreTradeCheckModelOptionAvailability,
    PreTradeCheckModelOptionRead,
    PreTradeCheckModelOptionsRead,
    PreTradeCheckModelSelection,
    PreTradeCheckModelTier,
    PreTradeCheckModelUsageDisclosure,
)


ModelProvider = Literal["google", "openai", "anthropic"]
EntitlementState = Literal["unconfirmed", "confirmed", "unavailable"]
ModelSelectionErrorCode = Literal[
    "model_option_not_allowed",
    "model_option_unavailable",
    "model_selection_configuration_conflict",
]

MODEL_REGISTRY_VERSION: Final[str] = "p36-model-registry-v1"
MODEL_OPTIONS_CONTRACT_VERSION: Final[str] = "p36_pre_trade_check_model_options_v1"
REVIEWED_DEFAULT_CHEAP_MODEL_OPTION_ID: Final[str] = "mopt_7f3c1a9e"
REVIEWED_DEFAULT_DEEP_MODEL_OPTION_ID: Final[str] = "mopt_3a7e5c19"
PROHIBITED_FLOATING_MODEL_ALIASES: Final[frozenset[str]] = frozenset(
    {
        "gemini-flash-latest",
        "gemini-flash-lite-latest",
        "gemini-pro-latest",
    }
)

MODEL_TIER_BY_ROLE: Final[Mapping[str, PreTradeCheckModelTier]] = {
    "fundamentals_analyst": "cheap",
    "news_analyst": "cheap",
    "technical_analyst": "cheap",
    "risk_management_agent": "deep",
    "portfolio_manager_agent": "deep",
}


@dataclass(frozen=True)
class ModelCapability:
    """Declarative provider/model behavior; no model-name conditionals."""

    provider: ModelProvider
    model_id: str
    adapter_available: bool
    request_transport: str
    supports_tool_mediated_requests: bool
    structured_output_mode: str
    output_token_parameter: str
    accepts_sampling_parameters: bool
    thinking_control_mode: str
    response_normalization: str


@dataclass(frozen=True)
class ModelOption:
    """One stable registry identity and its backend-only binding."""

    model_option_id: str
    provider: ModelProvider
    model_id: str
    display_name: str
    provider_label: str
    tier: PreTradeCheckModelTier
    enabled: bool
    entitlement_state: EntitlementState
    announced_shutdown_date: date | None
    usage_disclosure: PreTradeCheckModelUsageDisclosure
    registry_version: str = MODEL_REGISTRY_VERSION


@dataclass(frozen=True)
class ResolvedModelSelection:
    """Internal selection result; never use this object as a reader schema."""

    registry_version: str
    cheap: ModelOption
    deep: ModelOption


class ModelSelectionError(ValueError):
    """Closed, input-free selector refusal."""

    def __init__(self, code: ModelSelectionErrorCode) -> None:
        self.code = code
        super().__init__(code)


def _capability(
    provider: ModelProvider,
    model_id: str,
    *,
    adapter_available: bool = True,
    supports_tool_mediated_requests: bool = True,
    thinking_control_mode: str = "none",
) -> ModelCapability:
    return ModelCapability(
        provider=provider,
        model_id=model_id,
        adapter_available=adapter_available,
        request_transport="common_llm_provider",
        supports_tool_mediated_requests=supports_tool_mediated_requests,
        structured_output_mode="validated_json_schema",
        output_token_parameter="max_tokens",
        accepts_sampling_parameters=True,
        thinking_control_mode=thinking_control_mode,
        response_normalization="common_provider_response_v1",
    )


MODEL_CAPABILITIES: Final[Mapping[tuple[ModelProvider, str], ModelCapability]] = {
    ("google", "gemini-3.5-flash-lite"): _capability("google", "gemini-3.5-flash-lite", thinking_control_mode="provider_default"),
    ("google", "gemini-3.1-flash-lite"): _capability("google", "gemini-3.1-flash-lite", thinking_control_mode="provider_default"),
    ("google", "gemini-2.5-flash-lite"): _capability("google", "gemini-2.5-flash-lite", thinking_control_mode="provider_default"),
    ("google", "gemini-3.7-flash"): _capability("google", "gemini-3.7-flash", thinking_control_mode="provider_default"),
    ("google", "gemini-3.5-flash"): _capability("google", "gemini-3.5-flash", thinking_control_mode="provider_default"),
    ("openai", "gpt-4o-mini"): _capability("openai", "gpt-4o-mini", thinking_control_mode="unsupported"),
    ("anthropic", "claude-sonnet-5"): _capability(
        "anthropic",
        "claude-sonnet-5",
        adapter_available=False,
        supports_tool_mediated_requests=False,
        thinking_control_mode="unsupported",
    ),
}


# IDs are app-owned opaque values.  They are intentionally not hashes or
# transformations of provider/model strings, and changing configuration text
# cannot rename a retained registry identity.
MODEL_REGISTRY: Final[tuple[ModelOption, ...]] = (
    ModelOption(
        model_option_id="mopt_7f3c1a9e",
        provider="google",
        model_id="gemini-3.5-flash-lite",
        display_name="Fast analysis",
        provider_label="Google",
        tier="cheap",
        enabled=False,
        entitlement_state="confirmed",
        announced_shutdown_date=None,
        usage_disclosure="provider_limits_apply",
    ),
    ModelOption(
        model_option_id="mopt_91c4a6d2",
        provider="google",
        model_id="gemini-3.1-flash-lite",
        display_name="Fast analysis (retiring control)",
        provider_label="Google",
        tier="cheap",
        enabled=False,
        entitlement_state="confirmed",
        announced_shutdown_date=date(2027, 5, 7),
        usage_disclosure="provider_limits_apply",
    ),
    ModelOption(
        model_option_id="mopt_2e8a5c47",
        model_id="gemini-2.5-flash-lite",
        provider="google",
        display_name="Fast analysis (legacy control)",
        provider_label="Google",
        tier="cheap",
        enabled=False,
        entitlement_state="confirmed",
        announced_shutdown_date=None,
        usage_disclosure="provider_limits_apply",
    ),
    ModelOption(
        model_option_id="mopt_3a7e5c19",
        provider="google",
        model_id="gemini-3.7-flash",
        display_name="Deep analysis",
        provider_label="Google",
        tier="deep",
        enabled=False,
        entitlement_state="confirmed",
        announced_shutdown_date=None,
        usage_disclosure="provider_limits_apply",
    ),
    ModelOption(
        model_option_id="mopt_6f2c8d41",
        provider="google",
        model_id="gemini-3.5-flash",
        display_name="Deep analysis (alternate)",
        provider_label="Google",
        tier="deep",
        enabled=False,
        entitlement_state="confirmed",
        announced_shutdown_date=None,
        usage_disclosure="provider_limits_apply",
    ),
    ModelOption(
        model_option_id="mopt_8a4e2c71",
        model_id="gpt-4o-mini",
        provider="openai",
        display_name="Fast analysis (OpenAI control)",
        provider_label="OpenAI",
        tier="cheap",
        enabled=False,
        entitlement_state="unconfirmed",
        announced_shutdown_date=None,
        usage_disclosure="provider_billing_may_apply",
    ),
    ModelOption(
        model_option_id="mopt_5c9d7b13",
        model_id="claude-sonnet-5",
        provider="anthropic",
        display_name="Deep analysis (Anthropic control)",
        provider_label="Anthropic",
        tier="deep",
        enabled=False,
        entitlement_state="unavailable",
        announced_shutdown_date=None,
        usage_disclosure="provider_billing_may_apply",
    ),
)


def _entry_by_id(model_option_id: str) -> ModelOption | None:
    return next((entry for entry in MODEL_REGISTRY if entry.model_option_id == model_option_id), None)


def _runtime_snapshot(
    env: Mapping[str, str] | None,
    config: LLMProviderConfig | None,
    runtime_snapshot: LLMRuntimeSnapshot | None,
) -> LLMRuntimeSnapshot:
    if runtime_snapshot is not None:
        return runtime_snapshot
    if config is not None:
        return runtime_snapshot_from_config(config)
    return load_llm_runtime_snapshot(env)


def _capability_for(entry: ModelOption) -> ModelCapability | None:
    return MODEL_CAPABILITIES.get((entry.provider, entry.model_id))


def _availability(
    entry: ModelOption,
    *,
    runtime_snapshot: LLMRuntimeSnapshot,
) -> PreTradeCheckModelOptionAvailability:
    if runtime_snapshot.configuration_conflict or runtime_snapshot.candidate_chain_configured:
        return "configuration_conflict"
    if not entry.enabled or entry.entitlement_state != "confirmed":
        return "environment_unavailable"
    capability = _capability_for(entry)
    if capability is None:
        return "configuration_conflict"
    if not capability.adapter_available or not capability.supports_tool_mediated_requests:
        return "environment_unavailable"
    if runtime_snapshot.mode != "live" or not runtime_snapshot.credential_available(entry.provider):
        return "environment_unavailable"
    return "available"


def read_model_options(
    env: Mapping[str, str] | None = None,
    *,
    config: LLMProviderConfig | None = None,
    runtime_snapshot: LLMRuntimeSnapshot | None = None,
) -> PreTradeCheckModelOptionsRead:
    """Build the safe options response without database/provider work."""

    snapshot = _runtime_snapshot(env, config, runtime_snapshot)
    options = tuple(
        PreTradeCheckModelOptionRead(
            model_option_id=entry.model_option_id,
            display_name=entry.display_name,
            provider_label=entry.provider_label,
            tier=entry.tier,
            availability=_availability(
                entry,
                runtime_snapshot=snapshot,
            ),
            usage_disclosure=entry.usage_disclosure,
        )
        for entry in MODEL_REGISTRY
    )
    default_cheap = _entry_by_id(REVIEWED_DEFAULT_CHEAP_MODEL_OPTION_ID)
    default_deep = _entry_by_id(REVIEWED_DEFAULT_DEEP_MODEL_OPTION_ID)
    if (
        default_cheap is None
        or default_deep is None
        or default_cheap.tier != "cheap"
        or default_deep.tier != "deep"
        or default_cheap.registry_version != MODEL_REGISTRY_VERSION
        or default_deep.registry_version != MODEL_REGISTRY_VERSION
    ):
        raise RuntimeError("invalid reviewed model default pair")
    default_selection = None
    if (
        _availability(default_cheap, runtime_snapshot=snapshot) == "available"
        and _availability(default_deep, runtime_snapshot=snapshot) == "available"
    ):
        default_selection = PreTradeCheckModelSelection(
            cheap_model_option_id=default_cheap.model_option_id,
            deep_model_option_id=default_deep.model_option_id,
        )
    return PreTradeCheckModelOptionsRead(
        contract_version=MODEL_OPTIONS_CONTRACT_VERSION,
        default_selection=default_selection,
        options=options,
    )


def resolve_model_selection(
    selection: PreTradeCheckModelSelection | Mapping[str, object] | None,
    *,
    env: Mapping[str, str] | None = None,
    config: LLMProviderConfig | None = None,
    runtime_snapshot: LLMRuntimeSnapshot | None = None,
) -> ResolvedModelSelection:
    """Resolve both opaque IDs or fail closed before a run shell exists."""

    try:
        requested = PreTradeCheckModelSelection.model_validate(selection)
    except Exception:
        raise ModelSelectionError("model_option_not_allowed") from None

    snapshot = _runtime_snapshot(env, config, runtime_snapshot)
    if snapshot.configuration_conflict or snapshot.candidate_chain_configured:
        raise ModelSelectionError("model_selection_configuration_conflict")

    cheap = _entry_by_id(requested.cheap_model_option_id)
    deep = _entry_by_id(requested.deep_model_option_id)
    if cheap is None or deep is None or cheap.tier != "cheap" or deep.tier != "deep":
        raise ModelSelectionError("model_option_not_allowed")
    if cheap.model_option_id == deep.model_option_id:
        raise ModelSelectionError("model_option_not_allowed")
    if not cheap.enabled or not deep.enabled:
        raise ModelSelectionError("model_option_not_allowed")
    for entry in (cheap, deep):
        if entry.entitlement_state != "confirmed":
            raise ModelSelectionError("model_option_unavailable")
        capability = _capability_for(entry)
        if capability is None:
            raise ModelSelectionError("model_selection_configuration_conflict")
        if not capability.adapter_available or not capability.supports_tool_mediated_requests:
            raise ModelSelectionError("model_option_unavailable")
        if snapshot.mode != "live" or not snapshot.credential_available(entry.provider):
            raise ModelSelectionError("model_option_unavailable")
    return ResolvedModelSelection(
        registry_version=MODEL_REGISTRY_VERSION,
        cheap=cheap,
        deep=deep,
    )


def validate_model_selection_for_admission(
    selection: PreTradeCheckModelSelection | Mapping[str, object] | None,
    *,
    env: Mapping[str, str] | None = None,
    config: LLMProviderConfig | None = None,
    runtime_snapshot: LLMRuntimeSnapshot | None = None,
) -> ResolvedModelSelection:
    """Named admission seam used before any shell/database mutation."""

    return resolve_model_selection(
        selection,
        env=env,
        config=config,
        runtime_snapshot=runtime_snapshot,
    )


__all__ = [
    "MODEL_CAPABILITIES",
    "MODEL_OPTIONS_CONTRACT_VERSION",
    "MODEL_REGISTRY",
    "MODEL_REGISTRY_VERSION",
    "MODEL_TIER_BY_ROLE",
    "PROHIBITED_FLOATING_MODEL_ALIASES",
    "REVIEWED_DEFAULT_CHEAP_MODEL_OPTION_ID",
    "REVIEWED_DEFAULT_DEEP_MODEL_OPTION_ID",
    "ModelCapability",
    "ModelOption",
    "ModelSelectionError",
    "PROVIDER_API_KEY_ENV",
    "ResolvedModelSelection",
    "read_model_options",
    "resolve_model_selection",
    "validate_model_selection_for_admission",
]
