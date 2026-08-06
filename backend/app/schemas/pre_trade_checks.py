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

_OPAQUE_IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._~-]{7,127}$")
_OPAQUE_REFERENCE_RE = re.compile(r"^(?:ptrun|rptth|svrev)_[a-f0-9]{32}$")


class PreTradeCheckCommand(TradeReviewPortfolioPreviewRequest):
    """Strict public command; all trade semantics come from the existing schema."""

    model_config = ConfigDict(extra="forbid")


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
