"""Shared API dependencies for authenticated routes."""

from typing import Annotated, TypeAlias

from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from skillfolio_api.core.api_errors import ApiException
from skillfolio_api.core.error_messages import ErrorCode, ErrorMessages
from skillfolio_api.core.security import decode_access_token
from skillfolio_api.db.session import get_db_session
from skillfolio_api.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)
DatabaseSession: TypeAlias = Annotated[AsyncSession, Depends(get_db_session)]


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: DatabaseSession,
) -> User:
    """Resolve the user represented by the bearer token."""
    if credentials is None:
        raise ApiException(
            status.HTTP_401_UNAUTHORIZED,
            ErrorCode.AUTHENTICATION_REQUIRED,
            ErrorMessages.AUTHENTICATION_REQUIRED,
            headers={"WWW-Authenticate": "Bearer"},
        )
    user_id = decode_access_token(credentials.credentials)
    user = await session.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise ApiException(
            status.HTTP_401_UNAUTHORIZED,
            ErrorCode.INVALID_TOKEN,
            ErrorMessages.INVALID_TOKEN,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


CurrentUser: TypeAlias = Annotated[User, Depends(get_current_user)]
