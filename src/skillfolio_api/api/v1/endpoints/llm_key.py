"""Authenticated endpoint for configuring a user's LLM API key."""

from fastapi import APIRouter, status
from sqlalchemy import delete, select

from skillfolio_api.api.dependencies import CurrentUser, DatabaseSession
from skillfolio_api.core.api_errors import ApiException, COMMON_ERROR_RESPONSES
from skillfolio_api.core.error_messages import ErrorCode, ErrorMessages
from skillfolio_api.core.security import encrypt_llm_key
from skillfolio_api.models.llm_credential import LlmCredential
from skillfolio_api.schemas.llm import LlmKeyRequest, LlmKeyResponse

router = APIRouter(responses=COMMON_ERROR_RESPONSES)
SUPPORTED_PROVIDERS = {"openai", "groq"}


@router.put("/llmkey", response_model=LlmKeyResponse)
async def configure_llm_key(
    payload: LlmKeyRequest, current_user: CurrentUser, session: DatabaseSession
) -> LlmKeyResponse:
    """Save an encrypted provider key, or clear it when the value is empty."""
    provider = payload.provider.strip().lower()
    if provider not in SUPPORTED_PROVIDERS:
        raise ApiException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            ErrorCode.INVALID_PROVIDER,
            ErrorMessages.INVALID_PROVIDER,
        )
    if not payload.api_key:
        credential = await session.scalar(
            select(LlmCredential).where(
                LlmCredential.user_id == current_user.id,
                LlmCredential.provider == provider,
            )
        )
        if credential is not None:
            await session.delete(credential)
        current_user.llm_error = None
        await session.commit()
        return LlmKeyResponse(provider=provider, configured=False)

    encrypted_key, key_version = encrypt_llm_key(payload.api_key)
    # A user can configure only one provider key. Replacing it also switches
    # providers when the incoming key uses a different provider.
    await session.execute(
        delete(LlmCredential).where(LlmCredential.user_id == current_user.id)
    )
    session.add(
        LlmCredential(
            user_id=current_user.id,
            provider=provider,
            encrypted_api_key=encrypted_key,
            encryption_key_version=key_version,
        )
    )
    current_user.llm_error = None
    await session.commit()
    return LlmKeyResponse(provider=provider, configured=True)
