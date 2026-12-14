"""Upload and delete profile pictures in Supabase Storage using its S3 API."""

from typing import Any
from uuid import UUID, uuid4

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]
from botocore.exceptions import BotoCoreError, ClientError  # type: ignore[import-untyped]

from skillfolio_api.core.config import get_settings


class SupabaseStorageError(Exception):
    """Raised when a profile picture cannot be stored or removed."""

    def __init__(self, message: str, *, not_configured: bool = False) -> None:
        super().__init__(message)
        self.not_configured = not_configured


def _storage_client() -> Any:
    """Create an S3 client configured for Supabase Storage."""
    settings = get_settings()
    required_values = (
        settings.supabase_access_key_id,
        settings.supabase_secret_access_key,
        settings.supabase_endpoint,
        settings.supabase_region,
        settings.supabase_bucket_name,
    )
    if not all(required_values):
        raise SupabaseStorageError(
            "Supabase Storage is not fully configured",
            not_configured=True,
        )

    return boto3.client(
        "s3",
        endpoint_url=settings.supabase_endpoint,
        region_name=settings.supabase_region,
        aws_access_key_id=settings.supabase_access_key_id,
        aws_secret_access_key=settings.supabase_secret_access_key,
        config=Config(s3={"addressing_style": "path"}, signature_version="s3v4"),
    )


def upload_profile_picture(user_id: UUID, content: bytes, content_type: str, extension: str) -> str:
    """Upload picture bytes and return their stable object key."""
    settings = get_settings()
    object_key = f"users/{user_id}/profile/{uuid4().hex}.{extension}"
    try:
        _storage_client().put_object(
            Bucket=settings.supabase_bucket_name,
            Key=object_key,
            Body=content,
            ContentType=content_type,
            CacheControl="public, max-age=3600",
        )
    except (BotoCoreError, ClientError) as exc:
        raise SupabaseStorageError("Could not upload profile picture") from exc
    return object_key


def upload_knowledge_document(
    user_id: UUID, source_id: UUID, content: bytes, content_type: str, file_name: str
) -> str:
    """Upload an original knowledge document and return its object key."""
    settings = get_settings()
    suffix = file_name.rsplit(".", 1)[-1].lower()
    object_key = f"users/{user_id}/knowledge/{source_id}.{suffix}"
    try:
        _storage_client().put_object(
            Bucket=settings.supabase_bucket_name,
            Key=object_key,
            Body=content,
            ContentType=content_type,
        )
    except (BotoCoreError, ClientError) as exc:
        raise SupabaseStorageError("Could not upload knowledge document") from exc
    return object_key


def download_knowledge_document(object_key: str) -> bytes:
    """Download an original knowledge document from Supabase Storage."""
    settings = get_settings()
    try:
        response = _storage_client().get_object(
            Bucket=settings.supabase_bucket_name, Key=object_key
        )
        return response["Body"].read()
    except (BotoCoreError, ClientError, KeyError) as exc:
        raise SupabaseStorageError("Could not download knowledge document") from exc


def delete_knowledge_document(object_key: str) -> None:
    """Delete an uploaded knowledge document during upload rollback."""
    settings = get_settings()
    try:
        _storage_client().delete_object(Bucket=settings.supabase_bucket_name, Key=object_key)
    except (BotoCoreError, ClientError) as exc:
        raise SupabaseStorageError("Could not delete knowledge document") from exc


def delete_profile_picture(object_key: str) -> None:
    """Delete a stored profile picture by its object key."""
    settings = get_settings()
    try:
        _storage_client().delete_object(Bucket=settings.supabase_bucket_name, Key=object_key)
    except (BotoCoreError, ClientError) as exc:
        raise SupabaseStorageError("Could not delete profile picture") from exc


def create_profile_picture_url(object_key: str, expires_in: int = 3600) -> str:
    """Create a temporary read URL for a profile picture stored in Supabase."""
    settings = get_settings()
    try:
        return _storage_client().generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.supabase_bucket_name, "Key": object_key},
            ExpiresIn=expires_in,
        )
    except (BotoCoreError, ClientError) as exc:
        raise SupabaseStorageError("Could not create a profile picture URL") from exc
