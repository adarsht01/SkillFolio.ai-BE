"""Account registration and login endpoints."""

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from skillfolio_api.api.dependencies import DatabaseSession
from skillfolio_api.core.security import create_access_token, hash_password, verify_password
from skillfolio_api.models.user import User
from skillfolio_api.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse

router = APIRouter()


@router.get("/auth/check-username")
async def check_username_availability(
    session: DatabaseSession,
    username: str = Query(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$"),
) -> dict[str, str | bool]:
    """Report whether a username is already registered, ignoring case."""
    existing_user_id = await session.scalar(
        select(User.id).where(func.lower(User.user_name) == username.strip().lower())
    )
    return {"username": username, "exists": existing_user_id is not None}


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register_user(payload: RegisterRequest, session: DatabaseSession) -> User:
    """Create an account with a securely hashed password."""
    normalized_user_name = payload.user_name.strip()
    first_name = payload.first_name.strip()
    last_name = payload.last_name.strip()
    if not first_name or not last_name:
        raise HTTPException(status_code=422, detail="First and last name cannot be blank")
    existing_user = await session.scalar(
        select(User.id).where(func.lower(User.user_name) == normalized_user_name.lower())
    )
    if existing_user is not None:
        raise HTTPException(status_code=409, detail="User name is already registered")

    user = User(
        user_name=normalized_user_name,
        first_name=first_name,
        last_name=last_name,
        hashed_password=hash_password(payload.password),
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="User name is already registered") from exc
    await session.refresh(user)
    return user


@router.post("/login", response_model=TokenResponse)
async def login_user(payload: LoginRequest, session: DatabaseSession) -> TokenResponse:
    """Verify account credentials and return a one-week JWT access token."""
    user = await session.scalar(
        select(User).where(func.lower(User.user_name) == payload.user_name.strip().lower())
    )
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect user name or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token, expires_in = create_access_token(user.id)
    return TokenResponse(access_token=access_token, expires_in=expires_in)
