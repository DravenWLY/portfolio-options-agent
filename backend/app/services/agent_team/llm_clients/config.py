"""Backend-owned provider configuration for the LLM provider gate.

Normal tests should pass explicit mappings/secrets and never depend on process
environment, ``.env`` files, or real API keys. Live tests remain opt-in and
external.
"""

from dataclasses import asdict, dataclass, field
import os
from typing import Literal, Mapping

from app.services.agent_team.llm_clients.contracts import validate_llm_provider_payload


LLMMode = Literal["mock", "live"]
LLMProviderName = Literal["mock", "google", "openai"]
LLMRateLimitFallback = Literal["partial_report"]

# The model-selection catalog is allowed to mention future providers, but all
# credential-name knowledge remains in this one backend-owned map.  It is
# metadata only; it never exposes values or constructs a provider.
PROVIDER_API_KEY_ENV: Mapping[str, str] = {
    "google": "GOOGLE_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}

DEFAULT_MOCK_MODEL = "mock-agent-team-v1"
# Verified against the official Gemini API model list
# (https://ai.google.dev/gemini-api/docs/models) on 2026-07-06 as a current
# stable generateContent id. The live model and the ordered fallback chain
# (POA_LLM_MODEL / POA_LLM_MODEL_CANDIDATES) stay env-configured — do not
# hardcode candidate ids here. Note `gemini-3-flash` is NOT a stable bare id
# on that page (it is `gemini-3-flash-preview`); founder should verify any
# candidate list against the current stable ids before relying on it.
DEFAULT_LIVE_MODEL = "gemini-2.5-flash-lite"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
MAX_MODEL_CANDIDATES = 4


class LLMProviderConfigurationError(ValueError):
    """Safe provider configuration error that never carries secret values."""


@dataclass(frozen=True)
class LLMRuntimeSnapshot:
    """Provider-call-free runtime facts safe for backend decision seams.

    This intentionally contains only mode/configuration booleans and credential
    presence.  It never carries a model value, candidate text, endpoint, or
    secret.
    """

    mode: str
    provider: str
    candidate_chain_configured: bool
    configuration_conflict: bool
    google_credential_available: bool
    openai_credential_available: bool
    anthropic_credential_available: bool

    def credential_available(self, provider: str) -> bool:
        return {
            "google": self.google_credential_available,
            "openai": self.openai_credential_available,
            "anthropic": self.anthropic_credential_available,
        }.get(provider, False)


@dataclass(frozen=True)
class LLMProviderConfig:
    """Sanitized provider config safe to pass around backend services."""

    mode: LLMMode = "mock"
    provider: LLMProviderName = "mock"
    model: str = DEFAULT_MOCK_MODEL
    model_candidates: tuple[str, ...] = ()
    timeout_seconds: int = 30
    max_retries: int = 0
    token_budget_per_run: int = 4000
    rate_limit_fallback: LLMRateLimitFallback = "partial_report"
    live_tests_enabled: bool = False
    google_credential_available: bool = False
    openai_credential_available: bool = False

    def __post_init__(self) -> None:
        if self.mode not in {"mock", "live"}:
            raise LLMProviderConfigurationError("POA_LLM_MODE must be mock or live")
        if self.provider not in {"mock", "google", "openai"}:
            raise LLMProviderConfigurationError("POA_LLM_PROVIDER must be mock, google, or openai")
        if not self.model.strip():
            raise LLMProviderConfigurationError("POA_LLM_MODEL must not be empty")
        if len(self.model_candidates) > MAX_MODEL_CANDIDATES:
            raise LLMProviderConfigurationError(
                f"POA_LLM_MODEL_CANDIDATES supports at most {MAX_MODEL_CANDIDATES} models"
            )
        if any(not candidate.strip() for candidate in self.model_candidates):
            raise LLMProviderConfigurationError("POA_LLM_MODEL_CANDIDATES entries must not be empty")
        if len(set(self.model_candidates)) != len(self.model_candidates):
            raise LLMProviderConfigurationError("POA_LLM_MODEL_CANDIDATES entries must be unique")
        if self.model_candidates and self.mode != "live":
            raise LLMProviderConfigurationError("POA_LLM_MODEL_CANDIDATES requires live mode")
        if self.model_candidates and self.model != self.model_candidates[0]:
            raise LLMProviderConfigurationError(
                "model must equal the first POA_LLM_MODEL_CANDIDATES entry when candidates are set"
            )
        if self.timeout_seconds <= 0:
            raise LLMProviderConfigurationError("POA_LLM_TIMEOUT_SECONDS must be positive")
        if self.max_retries < 0:
            raise LLMProviderConfigurationError("POA_LLM_MAX_RETRIES must be non-negative")
        if self.token_budget_per_run <= 0:
            raise LLMProviderConfigurationError("POA_LLM_TOKEN_BUDGET_PER_RUN must be positive")
        if self.rate_limit_fallback != "partial_report":
            raise LLMProviderConfigurationError("POA_LLM_RATE_LIMIT_FALLBACK must be partial_report")
        if self.mode == "mock" and self.provider != "mock":
            raise LLMProviderConfigurationError("mock mode requires mock provider")
        if self.mode == "live" and self.provider not in {"google", "openai"}:
            raise LLMProviderConfigurationError("live mode supports google or openai provider only")
        if self.mode == "live" and self.provider == "google" and not self.google_credential_available:
            raise LLMProviderConfigurationError("live google mode requires backend Google API key")
        if self.mode == "live" and self.provider == "openai" and not self.openai_credential_available:
            raise LLMProviderConfigurationError("live openai mode requires backend OpenAI API key")
        validate_llm_provider_payload(asdict(self), label="LLM provider config")

    def public_snapshot(self) -> dict[str, object]:
        """Return non-secret config metadata safe for diagnostics/tests."""

        return {
            "mode": self.mode,
            "provider": self.provider,
            "model": self.model,
            "model_candidates": list(self.model_candidates),
            "timeout_seconds": self.timeout_seconds,
            "max_retries": self.max_retries,
            "token_budget_per_run": self.token_budget_per_run,
            "rate_limit_fallback": self.rate_limit_fallback,
            "live_tests_enabled": self.live_tests_enabled,
            "google_credential_configured": self.google_credential_available,
            "openai_credential_configured": self.openai_credential_available,
        }


@dataclass(frozen=True)
class LLMProviderSecrets:
    """Secret provider values kept out of repr/public snapshots.

    Tests may construct this with fake values such as ``"test-key-not-real"``.
    The object is intentionally separate from ``LLMProviderConfig`` so safe
    diagnostics/config snapshots never contain credential values.
    """

    google_api_key: str | None = field(default=None, repr=False)
    openai_api_key: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "google_api_key", _optional_secret(self.google_api_key))
        object.__setattr__(self, "openai_api_key", _optional_secret(self.openai_api_key))

    @property
    def google_credential_available(self) -> bool:
        return self.google_api_key is not None

    @property
    def openai_credential_available(self) -> bool:
        return self.openai_api_key is not None

    def public_snapshot(self) -> dict[str, bool]:
        return {
            "google_credential_configured": self.google_credential_available,
            "openai_credential_configured": self.openai_credential_available,
        }


def load_llm_provider_config(env: Mapping[str, str] | None = None) -> LLMProviderConfig:
    """Build provider config from an explicit environment mapping.

    The returned object stores only key availability, never the key value.
    """

    values = env or {}
    mode = _text(values.get("POA_LLM_MODE"), default="mock").lower()
    provider = _text(values.get("POA_LLM_PROVIDER"), default="mock" if mode == "mock" else "google").lower()
    if mode == "mock":
        default_model = DEFAULT_MOCK_MODEL
    elif provider == "openai":
        default_model = DEFAULT_OPENAI_MODEL
    else:
        default_model = DEFAULT_LIVE_MODEL
    model = _text(values.get("POA_LLM_MODEL"), default=default_model)
    candidates = _model_candidates(values.get("POA_LLM_MODEL_CANDIDATES")) if mode == "live" else ()
    if candidates:
        model = candidates[0]
    return LLMProviderConfig(
        mode=mode,  # type: ignore[arg-type]
        provider=provider,  # type: ignore[arg-type]
        model=model,
        model_candidates=candidates,
        timeout_seconds=_int(values.get("POA_LLM_TIMEOUT_SECONDS"), default=30),
        max_retries=_int(values.get("POA_LLM_MAX_RETRIES"), default=0),
        token_budget_per_run=_int(values.get("POA_LLM_TOKEN_BUDGET_PER_RUN"), default=4000),
        rate_limit_fallback=_text(values.get("POA_LLM_RATE_LIMIT_FALLBACK"), default="partial_report"),  # type: ignore[arg-type]
        live_tests_enabled=live_llm_tests_enabled(values),
        google_credential_available=bool(
            _text(values.get(PROVIDER_API_KEY_ENV["google"]), default="")
        ),
        openai_credential_available=bool(
            _text(values.get(PROVIDER_API_KEY_ENV["openai"]), default="")
        ),
    )


def runtime_snapshot_from_config(config: LLMProviderConfig) -> LLMRuntimeSnapshot:
    """Adapt an explicit sanitized config for unit/test decision seams."""

    return LLMRuntimeSnapshot(
        mode=config.mode,
        provider=config.provider,
        candidate_chain_configured=bool(config.model_candidates),
        configuration_conflict=False,
        google_credential_available=config.google_credential_available,
        openai_credential_available=config.openai_credential_available,
        anthropic_credential_available=False,
    )


def load_llm_runtime_snapshot(
    env: Mapping[str, str] | None = None,
) -> LLMRuntimeSnapshot:
    """Read current process configuration without constructing a provider.

    Passing ``env`` remains the explicit deterministic test seam.  The default
    reads only the process configuration; no model/provider client is built.
    """

    values = dict(os.environ if env is None else env)
    mode = (values.get("POA_LLM_MODE") or "mock").strip().lower()
    provider = (values.get("POA_LLM_PROVIDER") or ("mock" if mode == "mock" else "google")).strip().lower()
    candidate_chain_configured = bool((values.get("POA_LLM_MODEL_CANDIDATES") or "").strip())
    configuration_conflict = (
        mode not in {"mock", "live"}
        or provider not in {"mock", "google", "openai"}
        or (candidate_chain_configured and mode != "live")
    )
    return LLMRuntimeSnapshot(
        mode=mode,
        provider=provider,
        candidate_chain_configured=candidate_chain_configured,
        configuration_conflict=configuration_conflict,
        google_credential_available=bool((values.get(PROVIDER_API_KEY_ENV["google"]) or "").strip()),
        openai_credential_available=bool((values.get(PROVIDER_API_KEY_ENV["openai"]) or "").strip()),
        anthropic_credential_available=bool((values.get(PROVIDER_API_KEY_ENV["anthropic"]) or "").strip()),
    )


def load_llm_provider_secrets(env: Mapping[str, str] | None = None) -> LLMProviderSecrets:
    """Load provider secrets from an explicit mapping.

    Passing ``None`` returns an empty secret set. Process environment access is
    centralized in provider_factory's ``*_from_env`` boundary.
    """

    values = env or {}
    return LLMProviderSecrets(
        google_api_key=values.get(PROVIDER_API_KEY_ENV["google"]),
        openai_api_key=values.get(PROVIDER_API_KEY_ENV["openai"]),
    )


def live_llm_tests_enabled(env: Mapping[str, str] | None = None) -> bool:
    """Return whether live LLM tests are explicitly enabled.

    ``RUN_LIVE_LLM_TESTS`` is the generic test flag; ``POA_LLM_LIVE_TESTS`` is
    kept as the existing project-specific alias.
    """

    values = env or {}
    return _bool(values.get("RUN_LIVE_LLM_TESTS"), default=False) or _bool(
        values.get("POA_LLM_LIVE_TESTS"), default=False
    )


def _model_candidates(value: str | None) -> tuple[str, ...]:
    """Parse the ordered live model chain: trim, drop empties, dedupe in order."""

    if value is None or not value.strip():
        return ()
    ordered = tuple(dict.fromkeys(item.strip() for item in value.split(",") if item.strip()))
    # Cap applies to the deduplicated chain: duplicated ids collapse first, so
    # "m1,m1,m2,m3,m4" is a valid 4-model chain rather than a config error.
    if len(ordered) > MAX_MODEL_CANDIDATES:
        raise LLMProviderConfigurationError(
            f"POA_LLM_MODEL_CANDIDATES supports at most {MAX_MODEL_CANDIDATES} models"
        )
    return ordered


def _text(value: str | None, *, default: str) -> str:
    if value is None:
        return default
    text = value.strip()
    return text or default


def _int(value: str | None, *, default: int) -> int:
    if value is None or not value.strip():
        return default
    try:
        return int(value.strip())
    except ValueError as exc:
        raise LLMProviderConfigurationError("LLM provider numeric config must be an integer") from exc


def _bool(value: str | None, *, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _optional_secret(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None
