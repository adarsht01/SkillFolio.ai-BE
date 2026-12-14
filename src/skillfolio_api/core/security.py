"""Password, access-token, and credential-encryption helpers."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from cryptography.fernet import Fernet
from fastapi import status
from pwdlib import PasswordHash

from skillfolio_api.core.api_errors import ApiException
from skillfolio_api.core.config import get_settings
from skillfolio_api.core.error_messages import ErrorCode, ErrorMessages

ACCESS_TOKEN_LIFETIME = timedelta(days=7)
password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """Hash a password with the recommended Argon2 configuration."""
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    """Check a password against its stored hash."""
    return password_hash.verify(password, hashed_password)


def create_access_token(user_id: UUID) -> tuple[str, int]:
    """Create a signed JWT that expires exactly one week after issuance."""
    now = datetime.now(timezone.utc)
    expires_at = now + ACCESS_TOKEN_LIFETIME
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": expires_at},
        get_settings().jwt_secret_key,
        algorithm="HS256",
    )
    return token, int(ACCESS_TOKEN_LIFETIME.total_seconds())


def decode_access_token(token: str) -> UUID:
    """Validate an access token and return its subject user ID."""
    try:
        payload = jwt.decode(token, get_settings().jwt_secret_key, algorithms=["HS256"])
        return UUID(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError) as exc:
        raise ApiException(
            status.HTTP_401_UNAUTHORIZED,
            ErrorCode.INVALID_TOKEN,
            ErrorMessages.INVALID_TOKEN,
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def _credential_cipher() -> Fernet:
    """Create the configured Fernet cipher or report a server configuration error."""
    key = get_settings().llm_encryption_key
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise ApiException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            ErrorCode.LLM_ENCRYPTION_NOT_CONFIGURED,
            ErrorMessages.LLM_ENCRYPTION_NOT_CONFIGURED,
        ) from exc


def encrypt_llm_key(api_key: str) -> tuple[str, str]:
    """Encrypt a provider key before it is persisted."""
    encrypted = _credential_cipher().encrypt(api_key.encode("utf-8")).decode("ascii")
    return encrypted, "fernet-v1"


def decrypt_llm_key(encrypted_api_key: str) -> str:
    """Decrypt a user's stored provider key for an outbound provider request."""
    try:
        return _credential_cipher().decrypt(encrypted_api_key.encode("ascii")).decode("utf-8")
    except Exception as exc:
        raise ApiException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            ErrorCode.LLM_ENCRYPTION_NOT_CONFIGURED,
            ErrorMessages.LLM_ENCRYPTION_NOT_CONFIGURED,
        ) from exc
