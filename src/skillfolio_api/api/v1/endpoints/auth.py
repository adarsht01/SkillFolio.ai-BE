"""Account registration and login endpoints."""

from fastapi import APIRouter, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from skillfolio_api.api.dependencies import DatabaseSession
from skillfolio_api.core.api_errors import ApiException, COMMON_ERROR_RESPONSES
from skillfolio_api.core.error_messages import ErrorCode, ErrorMessages
from skillfolio_api.core.security import create_access_token, hash_password, verify_password
from skillfolio_api.models.user import User
from skillfolio_api.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from skillfolio_api.schemas.validators import USERNAME_PATTERN, validate_user_name

router = APIRouter(responses=COMMON_ERROR_RESPONSES)


@router.get("/auth/check-username")
async def check_username_availability(
    session: DatabaseSession,
    username: str = Query(min_length=4, max_length=64, pattern=USERNAME_PATTERN),
) -> dict[str, str | bool]:
    """Report whether a username is already registered, ignoring case."""
    username = validate_user_name(username)
    existing_user_id = await session.scalar(
        select(User.id).where(func.lower(User.user_name) == username.lower())
    )
    return {"username": username, "exists": existing_user_id is not None}


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register_user(payload: RegisterRequest, session: DatabaseSession) -> User:
    """Create an account with a securely hashed password."""
    normalized_user_name = payload.user_name
    existing_user = await session.scalar(
        select(User.id).where(func.lower(User.user_name) == normalized_user_name.lower())
    )
    if existing_user is not None:
        raise ApiException(409, ErrorCode.USERNAME_TAKEN, ErrorMessages.USERNAME_TAKEN)

    user = User(
        user_name=normalized_user_name,
        first_name=payload.first_name,
        last_name=payload.last_name,
        hashed_password=hash_password(payload.password),
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ApiException(409, ErrorCode.USERNAME_TAKEN, ErrorMessages.USERNAME_TAKEN) from exc
    await session.refresh(user)
    return user


@router.post("/login", response_model=TokenResponse)
async def login_user(payload: LoginRequest, session: DatabaseSession) -> TokenResponse:
    """Verify account credentials and return a one-week JWT access token."""
    user = await session.scalar(
        select(User).where(func.lower(User.user_name) == payload.user_name.strip().lower())
    )
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise ApiException(
            status.HTTP_401_UNAUTHORIZED,
            ErrorCode.INVALID_CREDENTIALS,
            ErrorMessages.INVALID_CREDENTIALS,
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token, expires_in = create_access_token(user.id)
    return TokenResponse(access_token=access_token, expires_in=expires_in)
