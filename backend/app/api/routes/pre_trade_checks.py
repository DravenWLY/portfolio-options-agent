from typing import Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Header, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.pre_trade_check import PreTradeCheckRun
from app.schemas.pre_trade_checks import PreTradeCheckAcceptedRead, PreTradeCheckCommand
from app.services.pre_trade_checks import admission


router = APIRouter(tags=["pre-trade-checks"])
_INVALID_COMMAND = "The pre-trade check command is invalid."
_INVALID_IDEMPOTENCY_KEY = "The idempotency key is invalid."
_STATIC_CONFLICT = "The pre-trade check conflicts with an existing command."
_NOT_FOUND = "Pre-trade check not found."
_SERVICE_UNAVAILABLE = "The pre-trade check is temporarily unavailable."


def _safe_json(response: object, status_code: int) -> JSONResponse:
    return JSONResponse(content=response.model_dump(mode="json"), status_code=status_code)


@router.post(
    "/users/{user_id}/pre-trade-checks",
    response_model=PreTradeCheckAcceptedRead,
)
def admit_pre_trade_check(
    user_id: UUID,
    body: Any = Body(default=None),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    if idempotency_key is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=_INVALID_IDEMPOTENCY_KEY)
    try:
        admission.validate_idempotency_key(idempotency_key)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=_INVALID_IDEMPOTENCY_KEY) from None
    try:
        payload = PreTradeCheckCommand.model_validate(body)
    except Exception:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=_INVALID_COMMAND) from None
    try:
        result = admission.admit_pre_trade_check(db, user_id, payload, idempotency_key)
    except admission.PreTradeCheckNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND) from None
    except admission.PreTradeCheckConflict:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_STATIC_CONFLICT) from None
    except Exception as exc:
        # Do not pass configuration, database, or internal details to the client.
        db.rollback()
        if isinstance(exc, admission.ConfigurationError):
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=_SERVICE_UNAVAILABLE) from None
        raise
    projection = admission.response_for_admission(result)
    return _safe_json(projection, status.HTTP_200_OK if result.reused_existing_run else status.HTTP_202_ACCEPTED)


@router.get("/users/{user_id}/pre-trade-checks/{run_reference}")
def get_pre_trade_check_progress(user_id: UUID, run_reference: str, db: Session = Depends(get_db)) -> JSONResponse:
    record = db.scalar(
        select(PreTradeCheckRun).where(
            PreTradeCheckRun.user_id == user_id,
            PreTradeCheckRun.run_reference == run_reference,
        )
    )
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    return _safe_json(admission._projection(record, reused_existing_run=False), status.HTTP_200_OK)
