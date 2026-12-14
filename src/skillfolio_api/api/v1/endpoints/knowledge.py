"""Knowledge document upload, status, retry, and public query endpoints."""

import logging
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, File, Form, UploadFile, status
from openai import RateLimitError
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from skillfolio_api.api.dependencies import CurrentUser, DatabaseSession
from skillfolio_api.core.api_errors import COMMON_ERROR_RESPONSES, ApiException
from skillfolio_api.core.config import get_settings
from skillfolio_api.core.error_messages import ErrorCode, ErrorMessages
from skillfolio_api.models.knowledge_enums import KnowledgeSourceStatus, KnowledgeSourceType
from skillfolio_api.models.knowledge_source import KnowledgeSource
from skillfolio_api.models.user import User
from skillfolio_api.schemas.knowledge import (
    KnowledgeQueryRequest,
    KnowledgeQueryResponse,
    KnowledgeSourceActiveUpdate,
    KnowledgeSourceResponse,
)
from skillfolio_api.services.document_pipeline import process_document
from skillfolio_api.services.knowledge_query import (
    QueryProviderNotConfigured,
    QueryTargetNotFound,
    query_candidate_knowledge,
)
from skillfolio_api.services.supabase_storage import (
    SupabaseStorageError,
    delete_knowledge_document,
    upload_knowledge_document,
)

logger = logging.getLogger(__name__)
router = APIRouter(responses=COMMON_ERROR_RESPONSES)
MAX_DOCUMENT_SIZE = 20 * 1024 * 1024
LLM_RATE_LIMIT_MESSAGE = (
    "Your AI provider has reached its usage limit. Change your API key or upgrade your "
    "provider plan to restore AI responses."
)
SUPPORTED_DOCUMENTS = {".pdf", ".docx"}


@router.post("/knowledge/query", response_model=KnowledgeQueryResponse)
async def query_knowledge(
    payload: KnowledgeQueryRequest, session: DatabaseSession
) -> KnowledgeQueryResponse:
    """Public endpoint that answers a question about the supplied candidate id."""
    try:
        result = await query_candidate_knowledge(payload.user_name, payload.query)
    except QueryTargetNotFound as exc:
        raise ApiException(
            status.HTTP_404_NOT_FOUND,
            ErrorCode.NOT_FOUND,
            "The requested candidate was not found.",
        ) from exc
    except QueryProviderNotConfigured as exc:
        raise ApiException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            ErrorCode.SERVICE_UNAVAILABLE,
            "The candidate has not configured an available LLM provider.",
        ) from exc
    except RateLimitError as exc:
        error_body = exc.body if isinstance(exc.body, dict) else {}
        provider_error = error_body.get("error", {})
        provider_code = exc.code or (
            provider_error.get("code") if isinstance(provider_error, dict) else None
        )
        if provider_code == "rate_limit_exceeded":
            try:
                user = await session.scalar(
                    select(User).where(func.lower(User.user_name) == payload.user_name.lower())
                )
                if user is not None:
                    user.llm_error = LLM_RATE_LIMIT_MESSAGE
                    await session.commit()
            except Exception:
                await session.rollback()
                logger.exception(
                    "Could not persist provider rate-limit status for username %s",
                    payload.user_name,
                )
            logger.warning(
                "LLM provider rate limit reached for username %s (code=%s)",
                payload.user_name,
                provider_code,
                exc_info=True,
            )
        raise ApiException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            ErrorCode.SERVICE_UNAVAILABLE,
            "The candidate's assistant is temporarily unavailable. Please try again later.",
        ) from exc
    except Exception as exc:
        logger.exception("Candidate knowledge query failed for username %s", payload.user_name)
        raise ApiException(
            status.HTTP_502_BAD_GATEWAY,
            ErrorCode.BAD_GATEWAY,
            ErrorMessages.BAD_GATEWAY,
        ) from exc
    if result.get("status") in {"answered", "conversation"}:
        try:
            user = await session.scalar(
                select(User).where(func.lower(User.user_name) == payload.user_name.lower())
            )
            if user is not None and user.llm_error is not None:
                user.llm_error = None
                await session.commit()
        except Exception:
            await session.rollback()
            logger.exception(
                "Could not clear stale provider status for username %s", payload.user_name
            )
    return KnowledgeQueryResponse(
        status=result["status"],
        answer=result["answer"],
        matched_types=result.get("matched_types", []),
    )


@router.post(
    "/knowledge/sources/upload",
    response_model=KnowledgeSourceResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_knowledge_source(
    background_tasks: BackgroundTasks,
    current_user: CurrentUser,
    session: DatabaseSession,
    file: Annotated[UploadFile | None, File()] = None,
    text: Annotated[str | None, Form()] = None,
) -> KnowledgeSource:
    """Accept a PDF/DOCX or manually entered text and enqueue extraction."""
    has_file = file is not None and bool(file.filename)
    manual_text = (text or "").strip()
    if has_file == bool(manual_text):
        raise ApiException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            ErrorCode.VALIDATION_ERROR,
            "Provide either a document file or additional information text.",
        )
    if manual_text and len(manual_text.split()) > 100:
        raise ApiException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            ErrorCode.VALIDATION_ERROR,
            "Additional information must be 100 words or fewer.",
        )

    source_id = uuid4()
    if manual_text:
        source = KnowledgeSource(
            id=source_id,
            user_id=current_user.id,
            source_type=KnowledgeSourceType.MANUAL,
            raw_text=manual_text,
            status=KnowledgeSourceStatus.UPLOADED,
        )
        session.add(source)
        await session.commit()
        await session.refresh(source)
        background_tasks.add_task(process_document, source.id, current_user.id, None, None)
        logger.info("Knowledge source accepted source_id=%s user_id=%s source_type=manual task=queued", source.id, current_user.id)
        return source

    assert file is not None
    file_name = Path(file.filename or "").name
    extension = Path(file_name).suffix.lower()
    if extension not in SUPPORTED_DOCUMENTS:
        raise ApiException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            ErrorCode.UNSUPPORTED_MEDIA_TYPE,
            "Only PDF and DOCX documents are supported.",
        )
    content = await file.read(MAX_DOCUMENT_SIZE + 1)
    if len(content) > MAX_DOCUMENT_SIZE:
        raise ApiException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            ErrorCode.PAYLOAD_TOO_LARGE,
            "Documents must be 20 MB or smaller.",
        )
    if not content:
        raise ApiException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            ErrorCode.VALIDATION_ERROR,
            "The uploaded document is empty.",
        )

    content_type = (
        "application/pdf" if extension == ".pdf" else
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    try:
        object_key = await run_in_threadpool(
            upload_knowledge_document,
            current_user.id,
            source_id,
            content,
            content_type,
            file_name,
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

    source = KnowledgeSource(
        id=source_id,
        user_id=current_user.id,
        source_type=KnowledgeSourceType.FILE,
        file_name=file_name[:255],
        s3_object_key=object_key,
        bucket_name=get_settings().supabase_bucket_name,
        status=KnowledgeSourceStatus.UPLOADED,
    )
    session.add(source)
    try:
        await session.commit()
        await session.refresh(source)
    except Exception:
        await session.rollback()
        try:
            await run_in_threadpool(delete_knowledge_document, object_key)
        except SupabaseStorageError:
            logger.exception("Could not clean up document upload %s", source_id)
        raise

    background_tasks.add_task(process_document, source.id, current_user.id, file_name, object_key)
    logger.info(
        "Knowledge source accepted source_id=%s user_id=%s source_type=file file_name=%s file_size_bytes=%d task=queued",
        source.id,
        current_user.id,
        file_name,
        len(content),
    )
    return source


@router.get("/knowledge/sources", response_model=list[KnowledgeSourceResponse])
async def list_knowledge_sources(
    current_user: CurrentUser,
    session: DatabaseSession,
) -> list[KnowledgeSource]:
    """List knowledge sources owned by the signed-in user, including inactive ones."""
    sources = (
        await session.scalars(
            select(KnowledgeSource)
            .where(KnowledgeSource.user_id == current_user.id)
            .order_by(KnowledgeSource.created_at.desc())
        )
    ).all()
    return list(sources)


@router.patch(
    "/knowledge/sources/{source_id}",
    response_model=KnowledgeSourceResponse,
)
async def update_knowledge_source_active(
    source_id: UUID,
    payload: KnowledgeSourceActiveUpdate,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> KnowledgeSource:
    """Activate or deactivate a source belonging to the signed-in user."""
    source = await session.scalar(
        select(KnowledgeSource).where(
            KnowledgeSource.id == source_id,
            KnowledgeSource.user_id == current_user.id,
        )
    )
    if source is None:
        raise ApiException(status.HTTP_404_NOT_FOUND, ErrorCode.NOT_FOUND, ErrorMessages.NOT_FOUND)
    source.is_active = payload.is_active
    await session.commit()
    await session.refresh(source)
    return source


@router.delete(
    "/knowledge/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_knowledge_source(
    source_id: UUID,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> None:
    """Delete an owned source, its extracted rows, and its stored document."""
    source = await session.scalar(
        select(KnowledgeSource).where(
            KnowledgeSource.id == source_id,
            KnowledgeSource.user_id == current_user.id,
        )
    )
    if source is None:
        raise ApiException(status.HTTP_404_NOT_FOUND, ErrorCode.NOT_FOUND, ErrorMessages.NOT_FOUND)
    if source.s3_object_key:
        try:
            await run_in_threadpool(delete_knowledge_document, source.s3_object_key)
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
    await session.delete(source)
    await session.commit()


@router.get(
    "/knowledge/sources/{source_id}",
    response_model=KnowledgeSourceResponse,
)
async def get_knowledge_source(
    source_id: UUID,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> KnowledgeSource:
    """Return processing status for one of the current user's sources."""
    source = await session.scalar(
        select(KnowledgeSource).where(
            KnowledgeSource.id == source_id,
            KnowledgeSource.user_id == current_user.id,
        )
    )
    if source is None:
        raise ApiException(status.HTTP_404_NOT_FOUND, ErrorCode.NOT_FOUND, ErrorMessages.NOT_FOUND)
    return source


@router.post(
    "/knowledge/sources/{source_id}/retry",
    response_model=KnowledgeSourceResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_knowledge_source(
    source_id: UUID,
    background_tasks: BackgroundTasks,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> KnowledgeSource:
    """Requeue a failed file or manually entered text source."""
    source = await session.scalar(
        select(KnowledgeSource).where(
            KnowledgeSource.id == source_id,
            KnowledgeSource.user_id == current_user.id,
        )
    )
    if source is None:
        raise ApiException(status.HTTP_404_NOT_FOUND, ErrorCode.NOT_FOUND, ErrorMessages.NOT_FOUND)
    if source.status != KnowledgeSourceStatus.FAILED:
        raise ApiException(status.HTTP_409_CONFLICT, ErrorCode.CONFLICT, ErrorMessages.CONFLICT)
    if source.source_type == KnowledgeSourceType.MANUAL:
        if not source.raw_text:
            raise ApiException(status.HTTP_409_CONFLICT, ErrorCode.CONFLICT, ErrorMessages.CONFLICT)
    elif not source.file_name or not source.s3_object_key:
        raise ApiException(status.HTTP_409_CONFLICT, ErrorCode.CONFLICT, ErrorMessages.CONFLICT)

    source.status = KnowledgeSourceStatus.UPLOADED
    source.processing_error = None
    await session.commit()
    await session.refresh(source)
    background_tasks.add_task(
        process_document,
        source.id,
        current_user.id,
        source.file_name,
        source.s3_object_key,
    )
    logger.info(
        "Knowledge source retry accepted source_id=%s user_id=%s source_type=%s task=queued",
        source.id,
        current_user.id,
        source.source_type.value,
    )
    return source
