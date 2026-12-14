"""Shared API error codes and user-facing messages."""

from enum import StrEnum


class ErrorCode(StrEnum):
    """Stable machine-readable error codes returned by the API."""

    VALIDATION_ERROR = "validation_error"
    BAD_REQUEST = "bad_request"
    AUTHENTICATION_REQUIRED = "authentication_required"
    INVALID_CREDENTIALS = "invalid_credentials"
    INVALID_TOKEN = "invalid_token"
    USERNAME_TAKEN = "username_taken"
    EMPTY_PROFILE_UPDATE = "empty_profile_update"
    PROFILE_PICTURE_CONFLICT = "profile_picture_conflict"
    INVALID_PROFILE_PICTURE_TYPE = "invalid_profile_picture_type"
    PROFILE_PICTURE_TOO_LARGE = "profile_picture_too_large"
    STORAGE_NOT_CONFIGURED = "storage_not_configured"
    STORAGE_OPERATION_FAILED = "storage_operation_failed"
    LLM_ENCRYPTION_NOT_CONFIGURED = "llm_encryption_not_configured"
    DATABASE_UNAVAILABLE = "database_unavailable"
    NOT_FOUND = "not_found"
    INTERNAL_SERVER_ERROR = "internal_server_error"
    INVALID_PROVIDER = "invalid_provider"
    FORBIDDEN = "forbidden"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    CONFLICT = "conflict"
    PAYLOAD_TOO_LARGE = "payload_too_large"
    UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"
    TOO_MANY_REQUESTS = "too_many_requests"
    BAD_GATEWAY = "bad_gateway"
    SERVICE_UNAVAILABLE = "service_unavailable"
    GATEWAY_TIMEOUT = "gateway_timeout"
    INVALID_USERNAME = "invalid_username"
    INVALID_PERSON_NAME = "invalid_person_name"


class ErrorMessages:
    """Canonical user-facing API error messages."""

    VALIDATION_ERROR = "The request contains invalid or missing fields."
    BAD_REQUEST = "The request could not be processed."
    AUTHENTICATION_REQUIRED = "A valid bearer token is required."
    INVALID_CREDENTIALS = "The username or password is incorrect."
    INVALID_TOKEN = "The access token is invalid or has expired."
    USERNAME_TAKEN = "That username is already registered."
    EMPTY_PROFILE_UPDATE = "Provide at least one profile field to update."
    PROFILE_PICTURE_CONFLICT = "Upload a profile picture or remove it, but not both."
    INVALID_PROFILE_PICTURE_TYPE = "Profile pictures must be JPEG, PNG, or WebP."
    PROFILE_PICTURE_TOO_LARGE = "The profile picture must be 5 MB or smaller."
    STORAGE_NOT_CONFIGURED = "Profile picture storage is not configured."
    STORAGE_OPERATION_FAILED = "The profile picture could not be stored. Please try again."
    LLM_ENCRYPTION_NOT_CONFIGURED = "LLM key encryption is not configured."
    DATABASE_UNAVAILABLE = "The database is temporarily unavailable."
    NOT_FOUND = "The requested resource was not found."
    INTERNAL_SERVER_ERROR = "An unexpected error occurred. Please try again."
    INVALID_PROVIDER = "Provider must be one of: openai, groq."
    FORBIDDEN = "You do not have permission to perform this action."
    METHOD_NOT_ALLOWED = "This method is not allowed for the requested resource."
    CONFLICT = "The request conflicts with the current resource state."
    PAYLOAD_TOO_LARGE = "The request payload is too large."
    UNSUPPORTED_MEDIA_TYPE = "The request media type is not supported."
    TOO_MANY_REQUESTS = "Too many requests. Please try again later."
    BAD_GATEWAY = "A required service returned an invalid response."
    SERVICE_UNAVAILABLE = "The service is temporarily unavailable."
    GATEWAY_TIMEOUT = "A required service did not respond in time."
    INVALID_USERNAME = (
        "User name must be 4-64 characters, contain no spaces, and not start with a digit."
    )
    INVALID_PERSON_NAME = "{field_name} must contain at least two letters and no special characters."


VALIDATION_MESSAGES = {
    "missing": "This field is required.",
    "string_too_short": "Enter a longer value.",
    "string_too_long": "Enter a shorter value.",
    "string_pattern_mismatch": "Use the required format for this field.",
    "value_error": "Enter a valid value.",
    "type_error": "The value has an invalid type.",
}
