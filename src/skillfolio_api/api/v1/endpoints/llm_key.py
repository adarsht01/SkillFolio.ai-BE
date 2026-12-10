"""Authenticated endpoint for configuring a user's LLM API key."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from skillfolio_api.api.dependencies import CurrentUser, DatabaseSession
from skillfolio_api.core.security import encrypt_llm_key
from skillfolio_api.models.llm_credential import LlmCredential
from skillfolio_api.schemas.llm import LlmKeyRequest, LlmKeyResponse

router = APIRouter()


@router.put("/llmkey", response_model=LlmKeyResponse)
async def configure_llm_key(
    payload: LlmKeyRequest, current_user: CurrentUser, session: DatabaseSession
) -> LlmKeyResponse:
    """Save an encrypted provider key, or clear it when the value is empty."""
    provider = payload.provider.strip().lower()
    if not provider:
        raise HTTPException(status_code=422, detail="Provider cannot be blank")
    credential = await session.scalar(
        select(LlmCredential).where(
            LlmCredential.user_id == current_user.id,
            LlmCredential.provider == provider,
        )
    )

    if not payload.api_key:
        if credential is not None:
            await session.delete(credential)
            await session.commit()
        return LlmKeyResponse(provider=provider, configured=False)

    encrypted_key, key_version = encrypt_llm_key(payload.api_key)
    if credential is None:
        credential = LlmCredential(
            user_id=current_user.id,
            provider=provider,
            encrypted_api_key=encrypted_key,
            encryption_key_version=key_version,
        )
        session.add(credential)
    else:
        credential.encrypted_api_key = encrypted_key
        credential.encryption_key_version = key_version
    await session.commit()
    return LlmKeyResponse(provider=provider, configured=True)
