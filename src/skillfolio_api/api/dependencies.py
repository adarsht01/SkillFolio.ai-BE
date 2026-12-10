"""Shared API dependencies for authenticated routes."""

from typing import Annotated, TypeAlias

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from skillfolio_api.core.security import decode_access_token
from skillfolio_api.db.session import get_db_session
from skillfolio_api.models.user import User

bearer_scheme = HTTPBearer()
DatabaseSession: TypeAlias = Annotated[AsyncSession, Depends(get_db_session)]


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer_scheme)],
    session: DatabaseSession,
) -> User:
    """Resolve the user represented by the bearer token."""
    user_id = decode_access_token(credentials.credentials)
    user = await session.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


CurrentUser: TypeAlias = Annotated[User, Depends(get_current_user)]
