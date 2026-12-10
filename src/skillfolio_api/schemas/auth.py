"""Request and response schemas for account authentication."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RegisterRequest(BaseModel):
    """Details required to create an account."""

    user_name: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    """Public account fields returned after registration."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_name: str
    first_name: str
    last_name: str


class LoginRequest(BaseModel):
    """Credentials used to create an access token."""

    user_name: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    """Bearer token and its lifetime in seconds."""

    access_token: str = Field(alias="accessToken")
    token_type: str = "bearer"
    expires_in: int
