"""Consistent response schemas for API errors."""

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    """A field-level validation problem."""

    field: str
    message: str


class ErrorContent(BaseModel):
    """Machine-readable error code, readable message, and optional details."""

    code: str
    message: str
    details: list[ErrorDetail] | None = None


class ErrorResponse(BaseModel):
    """Top-level API error envelope."""

    error: ErrorContent
