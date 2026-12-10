"""HTTP exception helpers and handlers for consistent API errors."""

import logging
from collections.abc import Mapping

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from skillfolio_api.core.error_messages import ErrorCode, ErrorMessages, VALIDATION_MESSAGES
from skillfolio_api.schemas.errors import ErrorResponse

logger = logging.getLogger(__name__)
COMMON_ERROR_RESPONSES: dict[int, dict[str, object]] = {
    status: {"model": ErrorResponse, "description": "Standard API error response."}
    for status in (400, 401, 403, 404, 405, 409, 413, 415, 422, 429, 500, 502, 503, 504)
}


class ApiException(StarletteHTTPException):
    """An expected API error with a stable code and user-facing message."""

    def __init__(
        self,
        status_code: int,
        code: ErrorCode,
        message: str,
        *,
        details: list[dict[str, str]] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(
            status_code=status_code,
            detail={"code": code.value, "message": message, "details": details},
            headers=headers,
        )


def _error_response(
    status_code: int,
    code: ErrorCode,
    message: str,
    details: list[dict[str, str]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Build the standard JSON error response envelope."""
    body = ErrorResponse(
        error={"code": code.value, "message": message, "details": details}
    )
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(mode="json"),
        headers=dict(headers or {}),
    )


def install_error_handlers(application: FastAPI) -> None:
    """Register shared handlers for validation, HTTP, and unexpected errors."""

    @application.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _: Request, exception: RequestValidationError
    ) -> JSONResponse:
        details: list[dict[str, str]] = []
        for error in exception.errors():
            location = error.get("loc", ())
            if location and location[0] in {"body", "query", "path", "header"}:
                location = location[1:]
            field = ".".join(str(part) for part in location) or "request"
            error_type = str(error.get("type", "value_error"))
            message = VALIDATION_MESSAGES.get(error_type, "Enter a valid value.")
            if error_type == "value_error":
                message = str(error.get("msg", message))
                if message.startswith("Value error, "):
                    message = message.removeprefix("Value error, ")
            details.append(
                {
                    "field": field,
                    "message": message,
                }
            )
        return _error_response(
            422,
            ErrorCode.VALIDATION_ERROR,
            ErrorMessages.VALIDATION_ERROR,
            details,
        )

    @application.exception_handler(StarletteHTTPException)
    async def handle_http_error(_: Request, exception: StarletteHTTPException) -> JSONResponse:
        if isinstance(exception, ApiException):
            return _error_response(
                exception.status_code,
                ErrorCode(exception.detail["code"]),
                exception.detail["message"],
                exception.detail.get("details"),
                exception.headers,
            )

        defaults = {
            400: (ErrorCode.BAD_REQUEST, ErrorMessages.BAD_REQUEST),
            401: (ErrorCode.AUTHENTICATION_REQUIRED, ErrorMessages.AUTHENTICATION_REQUIRED),
            403: (ErrorCode.FORBIDDEN, ErrorMessages.FORBIDDEN),
            404: (ErrorCode.NOT_FOUND, ErrorMessages.NOT_FOUND),
            405: (ErrorCode.METHOD_NOT_ALLOWED, ErrorMessages.METHOD_NOT_ALLOWED),
            409: (ErrorCode.CONFLICT, ErrorMessages.CONFLICT),
            413: (ErrorCode.PAYLOAD_TOO_LARGE, ErrorMessages.PAYLOAD_TOO_LARGE),
            415: (ErrorCode.UNSUPPORTED_MEDIA_TYPE, ErrorMessages.UNSUPPORTED_MEDIA_TYPE),
            422: (ErrorCode.VALIDATION_ERROR, ErrorMessages.VALIDATION_ERROR),
            429: (ErrorCode.TOO_MANY_REQUESTS, ErrorMessages.TOO_MANY_REQUESTS),
            500: (ErrorCode.INTERNAL_SERVER_ERROR, ErrorMessages.INTERNAL_SERVER_ERROR),
            502: (ErrorCode.BAD_GATEWAY, ErrorMessages.BAD_GATEWAY),
            503: (ErrorCode.SERVICE_UNAVAILABLE, ErrorMessages.SERVICE_UNAVAILABLE),
            504: (ErrorCode.GATEWAY_TIMEOUT, ErrorMessages.GATEWAY_TIMEOUT),
        }
        code, message = defaults.get(
            exception.status_code,
            (ErrorCode.BAD_REQUEST, ErrorMessages.BAD_REQUEST),
        )
        return _error_response(exception.status_code, code, message, headers=exception.headers)

    @application.exception_handler(Exception)
    async def handle_unexpected_error(_: Request, exception: Exception) -> JSONResponse:
        logger.exception("Unhandled API error", exc_info=exception)
        return _error_response(
            500,
            ErrorCode.INTERNAL_SERVER_ERROR,
            ErrorMessages.INTERNAL_SERVER_ERROR,
        )
