"""Request and response schemas for account authentication."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from skillfolio_api.schemas.validators import (
    USERNAME_PATTERN,
    validate_person_name,
    validate_user_name,
)


class RegisterRequest(BaseModel):
    """Details required to create an account."""

    user_name: str = Field(min_length=4, max_length=64, pattern=USERNAME_PATTERN)
    first_name: str = Field(min_length=2, max_length=100)
    last_name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("user_name")
    @classmethod
    def validate_user_name_rules(cls, value: str) -> str:
        """Apply the shared username rules and normalize surrounding whitespace."""
        return validate_user_name(value)

    @field_validator("first_name")
    @classmethod
    def validate_first_name(cls, value: str) -> str:
        """Require a first name made of at least two letters."""
        return validate_person_name(value, "First name")

    @field_validator("last_name")
    @classmethod
    def validate_last_name(cls, value: str) -> str:
        """Require a last name made of at least two letters."""
        return validate_person_name(value, "Last name")


class UserResponse(BaseModel):
    """Public account fields returned after registration."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_name: str
    first_name: str
    last_name: str
    profile_pic: str | None
    llm_error: str | None = None


class PublicUserResponse(BaseModel):
    """Public profile details safe to return without authentication."""

    user_name: str
    first_name: str
    last_name: str
    profile_pic: str | None
    api_key_configure: bool


class LoginRequest(BaseModel):
    """Credentials used to create an access token."""

    user_name: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    """Bearer token and its lifetime in seconds."""

    model_config = ConfigDict(populate_by_name=True)

    access_token: str = Field(alias="accessToken")
    token_type: str = "bearer"
    expires_in: int
