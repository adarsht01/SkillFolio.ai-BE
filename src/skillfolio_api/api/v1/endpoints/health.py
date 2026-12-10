"""Health probes for process and database availability."""

from typing import Literal

from fastapi import APIRouter, Depends, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from skillfolio_api.core.api_errors import ApiException, COMMON_ERROR_RESPONSES
from skillfolio_api.core.error_messages import ErrorCode, ErrorMessages
from skillfolio_api.db.session import get_db_session

router = APIRouter(responses=COMMON_ERROR_RESPONSES)


@router.get("/live", summary="Check that the API process is running")
async def liveness() -> dict[str, str]:
    """Liveness probe; does not depend on external services."""
    return {"status": "ok"}


@router.get("/ready", summary="Check that the API can reach its database")
async def readiness(
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Literal["ok"]]:
    """Readiness probe that checks the configured PostgreSQL connection."""
    try:
        await session.execute(text("SELECT 1"))
    except Exception as exc:
        raise ApiException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            ErrorCode.DATABASE_UNAVAILABLE,
            ErrorMessages.DATABASE_UNAVAILABLE,
        ) from exc
    return {"status": "ok"}
