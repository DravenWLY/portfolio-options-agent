from datetime import datetime
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.trade_review_workspace import TradeReviewPortfolioPreviewRequest


PreTradeCheckReaderPhase = Literal[
    "preparing_review",
    "specialists_reviewing",
    "finalizing_report",
    "terminal",
]
PreTradeCheckSaveState = Literal["saving", "saved", "not_saved"]
PreTradeCheckWorkItemState = Literal["queued", "claimed", "frozen", "replaced"]
PreTradeCheckModelTier = Literal["cheap", "deep"]
PreTradeCheckModelOptionAvailability = Literal[
    "available",
    "environment_unavailable",
    "configuration_conflict",
]
PreTradeCheckModelUsageDisclosure = Literal[
    "provider_limits_apply",
    "provider_billing_may_apply",
]

_OPAQUE_IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._~-]{7,127}$")
_OPAQUE_REFERENCE_RE = re.compile(r"^(?:ptrun|rptth|svrev)_[a-f0-9]{32}$")


class PreTradeCheckCommand(TradeReviewPortfolioPreviewRequest):
    """Strict public command; all trade semantics come from the existing schema."""

    model_config = ConfigDict(extra="forbid")
    # Nullable for the pre-picker operator path.  The user-facing picker
    # admission seam requires this object explicitly; omission never selects a
    # backend default.
    model_selection: "PreTradeCheckModelSelection | None" = None


class PreTradeCheckModelSelection(BaseModel):
    """Opaque, backend-issued cheap/deep model selectors."""

    model_config = ConfigDict(extra="forbid")

    cheap_model_option_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^mopt_[a-z0-9]{8,32}$",
    )
    deep_model_option_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^mopt_[a-z0-9]{8,32}$",
    )


PreTradeCheckCommand.model_rebuild()


class PreTradeCheckModelOptionRead(BaseModel):
    """Lossy current option metadata; provider model IDs stay private."""

    model_config = ConfigDict(extra="forbid")

    model_option_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^mopt_[a-z0-9]{8,32}$",
    )
    display_name: str = Field(min_length=1, max_length=120)
    provider_label: str = Field(min_length=1, max_length=80)
    tier: PreTradeCheckModelTier
    availability: PreTradeCheckModelOptionAvailability
    usage_disclosure: PreTradeCheckModelUsageDisclosure


class PreTradeCheckModelOptionsRead(BaseModel):
    """Static picker metadata with no credentials or raw provider identity."""

    model_config = ConfigDict(extra="forbid")

    contract_version: Literal["p36_pre_trade_check_model_options_v1"]
    default_selection: PreTradeCheckModelSelection | None = None
    options: tuple[PreTradeCheckModelOptionRead, ...] = ()
    quota_state: Literal["unknown"] = "unknown"


class PreTradeCheckVersionBundle(BaseModel):
    """Reviewed versions that define the deterministic review basis."""

    model_config = ConfigDict(extra="forbid")

    evidence_snapshot_version: str | None = Field(default=None, max_length=160)
    prompt_version: str = Field(min_length=1, max_length=160)
    gate_version: str = Field(min_length=1, max_length=160)
    contract_version: str = Field(min_length=1, max_length=160)


class PreTradeCheckCommandWorkItem(BaseModel):
    """Private, strict command payload used by the future background worker."""

    model_config = ConfigDict(extra="forbid")

    command: PreTradeCheckCommand
    command_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    lifecycle_state: PreTradeCheckWorkItemState


class PreTradeCheckAcceptedRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_reference: str
    thread_reference: str
    report_reference: str
    reader_phase: PreTradeCheckReaderPhase
    progress_url: str
    report_url: str | None = None
    reused_existing_run: bool
    revision: int = Field(ge=1)
    updated_at: datetime

    @field_validator("run_reference", "thread_reference", "report_reference")
    @classmethod
    def references_must_be_opaque(cls, value: str) -> str:
        if _OPAQUE_REFERENCE_RE.fullmatch(value) is None:
            raise ValueError("reference must be opaque")
        return value


class PreTradeCheckProgressRead(PreTradeCheckAcceptedRead):
    """The same safe projection is used for polling; no internal run fields."""


def validate_idempotency_key(value: str) -> str:
    if _OPAQUE_IDEMPOTENCY_KEY_RE.fullmatch(value) is None:
        raise ValueError("invalid idempotency key")
    return value
