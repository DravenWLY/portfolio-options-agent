"""Google/Gemini provider adapter boundary with lazy SDK construction.

Default tests use injected fake clients. The Google SDK is imported only if a
live Google provider is explicitly configured and no client was injected.
"""

from dataclasses import dataclass
from importlib import import_module
from typing import Protocol

from app.services.agent_team.llm_clients.contracts import (
    LLMProviderFinishReason,
    LLMProviderRequest,
    LLMProviderResponse,
    LLMProviderStatus,
)
from app.services.agent_team.llm_clients.provider_logging import (
    ProviderFailureCause,
    log_provider_failure,
)


@dataclass(frozen=True)
class GoogleGeminiGeneration:
    """Normalized Google generation content and an optional safe finish signal."""

    content: str
    finish_reason: LLMProviderFinishReason | None = None

    def __post_init__(self) -> None:
        if self.finish_reason not in (None, "length", "stop", "unknown"):
            raise ValueError(f"unsupported Google finish reason: {self.finish_reason}")


class GoogleGeminiClient(Protocol):
    def generate(self, request: LLMProviderRequest) -> str | GoogleGeminiGeneration:
        """Return generated text for a provider request."""


@dataclass(frozen=True)
class GoogleGeminiProviderError(Exception):
    status: LLMProviderStatus
    safe_message: str = "Google provider request failed safely."
    # Set at the raise site, where what went wrong is still known. By the time the
    # status is mapped, a missing SDK and a refused call look identical.
    cause: ProviderFailureCause = "provider_rejected_call"


class GoogleGeminiLLMProvider:
    """Google/Gemini implementation behind the app-owned provider protocol."""

    provider_name = "google"

    def __init__(
        self,
        *,
        model: str,
        api_key: str | None = None,
        client: GoogleGeminiClient | None = None,
        timeout_seconds: int = 30,
        max_retries: int = 0,
    ) -> None:
        self.model = model
        self._api_key = api_key
        self._client = client
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    def complete(self, request: LLMProviderRequest) -> LLMProviderResponse:
        """Call an injected or lazy Google client and map output into a safe response."""

        try:
            client = self._client or self._build_default_client()
            generated = client.generate(request)
            if isinstance(generated, GoogleGeminiGeneration):
                content = generated.content
                finish_reason = generated.finish_reason
            else:
                content = generated
                finish_reason = None
            if not isinstance(content, str) or not content.strip():
                return self._failure_response(request, status="invalid_response", cause="empty_content")
            return LLMProviderResponse(
                request_id=request.request_id,
                role_name=request.role_name,
                status="ok",
                provider=self.provider_name,
                model=self.model,
                prompt_version=request.prompt_version,
                content_markdown=content,
                is_mock=False,
                finish_reason=finish_reason,
                tokens_in=None,
                tokens_out=None,
                estimated_cost=None,
                metadata={"provider_mode": "live_google"},
            )
        except GoogleGeminiProviderError as exc:
            return self._failure_response(
                request,
                status=_safe_status(exc.status),
                safe_message=exc.safe_message,
                cause=exc.cause,
            )
        except TimeoutError:
            return self._failure_response(request, status="provider_timeout", cause="timeout")
        except ValueError:
            return self._failure_response(request, status="safety_validation_failed", cause="output_rejected")
        except Exception as exc:
            # The exception is mapped here and discarded here. It is never passed
            # to the logger: Google SDK errors carry the request body, and the
            # request body is the prompt.
            return self._failure_response(
                request,
                status=_google_client_error_status(exc),
                cause="provider_rejected_call",
            )

    def _build_default_client(self) -> GoogleGeminiClient:
        if not self._api_key:
            raise GoogleGeminiProviderError(status="provider_auth_error", cause="api_key_not_configured")
        try:
            genai = import_module("google.genai")
        except Exception as exc:
            # google-genai is an optional extra (live-llm) and was absent from the
            # backend image, so every live call failed here, silently, for the life
            # of the project. This cause exists so that never recurs unnoticed.
            raise GoogleGeminiProviderError(status="provider_unavailable", cause="sdk_not_installed") from exc
        return _GoogleGenAIClient(genai=genai, api_key=self._api_key, model=self.model)

    def _failure_response(
        self,
        request: LLMProviderRequest,
        *,
        status: LLMProviderStatus,
        safe_message: str | None = None,
        cause: ProviderFailureCause,
    ) -> LLMProviderResponse:
        log_provider_failure(
            role_name=request.role_name,
            provider=self.provider_name,
            model=self.model,
            status=status,
            cause=cause,
        )
        return LLMProviderResponse(
            request_id=request.request_id,
            role_name=request.role_name,
            status=status,
            provider=self.provider_name,
            model=self.model,
            prompt_version=request.prompt_version,
            content_markdown=None,
            is_mock=False,
            error_code=status,
            error_message=safe_message or _safe_error_message(status),
            tokens_in=None,
            tokens_out=None,
            estimated_cost=None,
            metadata={"safe_partial_output": "true"},
        )


class _GoogleGenAIClient:
    """Lazy google-genai client; constructed only for live Gemini use."""

    def __init__(self, *, genai, api_key: str, model: str) -> None:  # noqa: ANN001
        self._client = genai.Client(api_key=api_key)
        self._model = model

    def generate(self, request: LLMProviderRequest) -> GoogleGeminiGeneration:
        prompt = "\n\n".join(message.content for message in request.messages)
        response = self._client.models.generate_content(model=self._model, contents=prompt)
        text = getattr(response, "text", None)
        if not isinstance(text, str):
            raise GoogleGeminiProviderError(status="invalid_response")
        return GoogleGeminiGeneration(content=text, finish_reason=_google_finish_reason(response))


def _google_finish_reason(response: object) -> LLMProviderFinishReason | None:
    """Reduce provider-specific completion metadata to a safe truncation signal."""

    candidates = getattr(response, "candidates", None)
    if not isinstance(candidates, (list, tuple)) or not candidates:
        return None
    raw_finish_reason = str(getattr(candidates[0], "finish_reason", "") or "").strip().lower()
    if not raw_finish_reason:
        return None
    if any(marker in raw_finish_reason for marker in ("length", "max_token", "max token", "token_limit")):
        return "length"
    if "stop" in raw_finish_reason:
        return "stop"
    return "unknown"


def _safe_status(status: str) -> LLMProviderStatus:
    allowed: set[str] = {
        "rate_limited",
        "quota_exceeded",
        "provider_timeout",
        "provider_auth_error",
        "provider_unavailable",
        "invalid_response",
        "safety_validation_failed",
        "failed",
    }
    return status if status in allowed else "failed"  # type: ignore[return-value]


def _google_client_error_status(exc: Exception) -> LLMProviderStatus:
    """Map Google SDK errors to approved safe provider statuses."""

    status = str(getattr(exc, "status", "") or "").strip().upper()
    code = getattr(exc, "code", None)
    if status == "RESOURCE_EXHAUSTED" or code == 429:
        return "quota_exceeded"
    if status in {"UNAUTHENTICATED", "PERMISSION_DENIED"} or code in {401, 403}:
        return "provider_auth_error"
    if status in {"DEADLINE_EXCEEDED", "CANCELLED"} or code == 504:
        return "provider_timeout"
    if status == "INVALID_ARGUMENT" or code == 400:
        return "invalid_response"
    return "provider_unavailable"


def _safe_error_message(status: str) -> str:
    messages = {
        "rate_limited": "Google provider rate limit reached; deterministic evidence remains available.",
        "quota_exceeded": "Google provider quota exceeded; deterministic evidence remains available.",
        "provider_timeout": "Google provider timed out; deterministic evidence remains available.",
        "provider_auth_error": "Google provider is not authorized; deterministic evidence remains available.",
        "provider_unavailable": "Google provider is unavailable; deterministic evidence remains available.",
        "invalid_response": "Google provider returned an invalid response; deterministic evidence remains available.",
        "safety_validation_failed": "Google provider output failed safety validation; deterministic evidence remains available.",
    }
    return messages.get(status, "Google provider request failed; deterministic evidence remains available.")
