"""Public profile lookup and authenticated user profile endpoints."""

import logging
from typing import Annotated

from fastapi import APIRouter, File, Form, Path, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from skillfolio_api.api.dependencies import CurrentUser, DatabaseSession
from skillfolio_api.core.api_errors import COMMON_ERROR_RESPONSES, ApiException
from skillfolio_api.core.error_messages import ErrorCode, ErrorMessages
from skillfolio_api.models.llm_credential import LlmCredential
from skillfolio_api.models.user import User
from skillfolio_api.schemas.auth import PublicUserResponse, UserResponse
from skillfolio_api.schemas.validators import (
    USERNAME_PATTERN,
    validate_person_name,
    validate_user_name,
)
from skillfolio_api.services.supabase_storage import (
    SupabaseStorageError,
    create_profile_picture_url,
    delete_profile_picture,
    upload_profile_picture,
)

logger = logging.getLogger(__name__)
router = APIRouter(responses=COMMON_ERROR_RESPONSES)

MAX_PROFILE_PICTURE_SIZE = 5 * 1024 * 1024
SUPPORTED_IMAGE_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}


@router.get("/users/me", response_model=UserResponse)
async def get_current_user_data(current_user: CurrentUser) -> User:
    """Return the signed-in user's private profile and assistant status."""
    return current_user


@router.get("/users/public/{user_name}", response_model=PublicUserResponse)
async def get_public_user(
    user_name: Annotated[str, Path(min_length=4, max_length=64, pattern=USERNAME_PATTERN)],
    session: DatabaseSession,
) -> PublicUserResponse:
    """Return public profile fields without requiring a bearer token."""
    normalized_user_name = validate_user_name(user_name)
    user = await session.scalar(
        select(User).where(func.lower(User.user_name) == normalized_user_name.lower())
    )
    if user is None:
        raise ApiException(status.HTTP_404_NOT_FOUND, ErrorCode.NOT_FOUND, ErrorMessages.NOT_FOUND)

    profile_pic_url = None
    if user.profile_pic:
        try:
            profile_pic_url = await run_in_threadpool(
                create_profile_picture_url, user.profile_pic
            )
        except SupabaseStorageError as exc:
            if exc.not_configured:
                raise ApiException(
                    status.HTTP_503_SERVICE_UNAVAILABLE,
                    ErrorCode.STORAGE_NOT_CONFIGURED,
                    ErrorMessages.STORAGE_NOT_CONFIGURED,
                ) from exc
            raise ApiException(
                status.HTTP_502_BAD_GATEWAY,
                ErrorCode.STORAGE_OPERATION_FAILED,
                ErrorMessages.STORAGE_OPERATION_FAILED,
            ) from exc

    credential_id = await session.scalar(
        select(LlmCredential.id)
        .where(
            LlmCredential.user_id == user.id,
            LlmCredential.provider.in_(["openai", "groq"]),
        )
        .limit(1)
    )

    return PublicUserResponse(
        user_name=user.user_name,
        first_name=user.first_name,
        last_name=user.last_name,
        profile_pic=profile_pic_url,
        api_key_configure=credential_id is not None,
    )


@router.put("/users", response_model=UserResponse)
async def update_user(
    current_user: CurrentUser,
    session: DatabaseSession,
    user_name: Annotated[
        str | None,
        Form(min_length=4, max_length=64, pattern=USERNAME_PATTERN),
    ] = None,
    first_name: Annotated[str | None, Form(min_length=2, max_length=100)] = None,
    last_name: Annotated[str | None, Form(min_length=2, max_length=100)] = None,
    profile_pic: Annotated[UploadFile | None, File()] = None,
    remove_profile_pic: Annotated[bool, Form()] = False,
) -> User:
    """Update profile fields and optionally upload or remove the profile picture."""
    no_profile_fields = all(
        value is None for value in (user_name, first_name, last_name, profile_pic)
    )
    if no_profile_fields and not remove_profile_pic:
        raise ApiException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            ErrorCode.EMPTY_PROFILE_UPDATE,
            ErrorMessages.EMPTY_PROFILE_UPDATE,
        )
    if profile_pic is not None and remove_profile_pic:
        raise ApiException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            ErrorCode.PROFILE_PICTURE_CONFLICT,
            ErrorMessages.PROFILE_PICTURE_CONFLICT,
        )

    if user_name is not None:
        try:
            normalized_user_name = validate_user_name(user_name)
        except ValueError as exc:
            raise ApiException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                ErrorCode.VALIDATION_ERROR,
                ErrorMessages.VALIDATION_ERROR,
                details=[{"field": "user_name", "message": str(exc)}],
            ) from exc
        existing_user_id = await session.scalar(
            select(User.id).where(
                func.lower(User.user_name) == normalized_user_name.lower(),
                User.id != current_user.id,
            )
        )
        if existing_user_id is not None:
            raise ApiException(409, ErrorCode.USERNAME_TAKEN, ErrorMessages.USERNAME_TAKEN)
        current_user.user_name = normalized_user_name

    if first_name is not None:
        try:
            current_user.first_name = validate_person_name(first_name, "First name")
        except ValueError as exc:
            raise ApiException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                ErrorCode.VALIDATION_ERROR,
                ErrorMessages.VALIDATION_ERROR,
                details=[{"field": "first_name", "message": str(exc)}],
            ) from exc

    if last_name is not None:
        try:
            current_user.last_name = validate_person_name(last_name, "Last name")
        except ValueError as exc:
            raise ApiException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                ErrorCode.VALIDATION_ERROR,
                ErrorMessages.VALIDATION_ERROR,
                details=[{"field": "last_name", "message": str(exc)}],
            ) from exc

    old_profile_pic = current_user.profile_pic
    uploaded_profile_pic: str | None = None
    if profile_pic is not None:
        content_type = profile_pic.content_type or ""
        extension = SUPPORTED_IMAGE_TYPES.get(content_type)
        if extension is None:
            raise ApiException(
                status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                ErrorCode.INVALID_PROFILE_PICTURE_TYPE,
                ErrorMessages.INVALID_PROFILE_PICTURE_TYPE,
            )
        content = await profile_pic.read(MAX_PROFILE_PICTURE_SIZE + 1)
        if len(content) > MAX_PROFILE_PICTURE_SIZE:
            raise ApiException(
                status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                ErrorCode.PROFILE_PICTURE_TOO_LARGE,
                ErrorMessages.PROFILE_PICTURE_TOO_LARGE,
            )
        try:
            uploaded_profile_pic = await run_in_threadpool(
                upload_profile_picture,
                current_user.id,
                content,
                content_type,
                extension,
            )
        except SupabaseStorageError as exc:
            if exc.not_configured:
                raise ApiException(
                    status.HTTP_503_SERVICE_UNAVAILABLE,
                    ErrorCode.STORAGE_NOT_CONFIGURED,
                    ErrorMessages.STORAGE_NOT_CONFIGURED,
                ) from exc
            raise ApiException(
                status.HTTP_502_BAD_GATEWAY,
                ErrorCode.STORAGE_OPERATION_FAILED,
                ErrorMessages.STORAGE_OPERATION_FAILED,
            ) from exc
        current_user.profile_pic = uploaded_profile_pic

    if remove_profile_pic:
        current_user.profile_pic = None

    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        if uploaded_profile_pic is not None:
            await _remove_uploaded_profile_picture(uploaded_profile_pic)
        raise ApiException(409, ErrorCode.USERNAME_TAKEN, ErrorMessages.USERNAME_TAKEN) from exc
    except Exception:
        await session.rollback()
        if uploaded_profile_pic is not None:
            await _remove_uploaded_profile_picture(uploaded_profile_pic)
        raise

    profile_picture_was_replaced = uploaded_profile_pic is not None or remove_profile_pic
    if old_profile_pic and profile_picture_was_replaced:
        await _delete_old_profile_picture(old_profile_pic)

    await session.refresh(current_user)
    return current_user


async def _remove_uploaded_profile_picture(object_key: str) -> None:
    """Best-effort cleanup for an upload whose database update did not commit."""
    try:
        await run_in_threadpool(delete_profile_picture, object_key)
    except SupabaseStorageError:
        logger.exception("Could not clean up profile picture upload %s", object_key)


async def _delete_old_profile_picture(object_key: str) -> None:
    """Best-effort cleanup after a new profile picture key has committed."""
    try:
        await run_in_threadpool(delete_profile_picture, object_key)
    except SupabaseStorageError:
        logger.exception("Could not delete replaced profile picture %s", object_key)
