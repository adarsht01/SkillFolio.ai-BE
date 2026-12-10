"""Request and response schemas for LLM credentials."""

from pydantic import BaseModel, Field


class LlmKeyRequest(BaseModel):
    """API key for a supported LLM provider; an empty value clears it."""

    api_key: str = Field(default="", max_length=1400)
    provider: str = Field(default="openai", min_length=1, max_length=64)


class LlmKeyResponse(BaseModel):
    """Safe status response that never returns a stored key."""

    provider: str
    configured: bool
