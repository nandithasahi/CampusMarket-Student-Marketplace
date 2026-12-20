from abc import ABC, abstractmethod
from dataclasses import dataclass
import uuid

import boto3
from botocore.config import Config

from app.core.config import get_settings

ALLOWED_IMAGE_CONTENT_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})


class StorageValidationError(ValueError):
    """Raised when an upload request violates type or size constraints."""


@dataclass(frozen=True)
class PresignedUpload:
    object_key: str
    upload_url: str
    expires_in: int


class StorageProvider(ABC):
    """Interface for object storage (MinIO locally, Cloudflare R2 in production)."""

    @abstractmethod
    def create_presigned_upload(
        self, listing_id: uuid.UUID, content_type: str, size_bytes: int
    ) -> PresignedUpload:
        """Validate upload constraints and return an expiring presigned PUT URL."""

    @abstractmethod
    def create_presigned_download(self, object_key: str) -> str:
        """Return an expiring presigned GET URL for viewing an image."""


def validate_image_upload(content_type: str, size_bytes: int, max_bytes: int) -> None:
    """Enforce allowed image MIME types and maximum file size."""
    if content_type not in ALLOWED_IMAGE_CONTENT_TYPES:
        allowed = ", ".join(sorted(ALLOWED_IMAGE_CONTENT_TYPES))
        raise StorageValidationError(f"Unsupported image type '{content_type}'. Allowed: {allowed}.")
    if size_bytes <= 0 or size_bytes > max_bytes:
        raise StorageValidationError(
            f"Image size must be between 1 byte and {max_bytes} bytes."
        )


def build_object_key(listing_id: uuid.UUID, content_type: str) -> str:
    ext = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[content_type]
    return f"listings/{listing_id}/{uuid.uuid4()}.{ext}"


class S3StorageProvider(StorageProvider):
    """S3-compatible storage provider for MinIO, AWS S3, and Cloudflare R2."""

    def __init__(
        self,
        endpoint_url: str | None,
        access_key: str,
        secret_key: str,
        bucket_name: str,
        region: str,
        expire_seconds: int,
        max_upload_bytes: int,
    ) -> None:
        self.bucket_name = bucket_name
        self.expire_seconds = expire_seconds
        self.max_upload_bytes = max_upload_bytes
        client_kwargs: dict[str, object] = {
            "region_name": region,
            "config": Config(signature_version="s3v4", connect_timeout=3, read_timeout=5),
        }
        if endpoint_url:
            client_kwargs["endpoint_url"] = endpoint_url
        if access_key and secret_key:
            client_kwargs["aws_access_key_id"] = access_key
            client_kwargs["aws_secret_access_key"] = secret_key
        self.client = boto3.client("s3", **client_kwargs)

    def create_presigned_upload(
        self, listing_id: uuid.UUID, content_type: str, size_bytes: int
    ) -> PresignedUpload:
        validate_image_upload(content_type, size_bytes, self.max_upload_bytes)
        object_key = build_object_key(listing_id, content_type)
        url = self.client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.bucket_name,
                "Key": object_key,
                "ContentType": content_type,
                "ContentLength": size_bytes,
            },
            ExpiresIn=self.expire_seconds,
        )
        return PresignedUpload(
            object_key=object_key,
            upload_url=url,
            expires_in=self.expire_seconds,
        )

    def create_presigned_download(self, object_key: str) -> str:
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket_name, "Key": object_key},
            ExpiresIn=self.expire_seconds,
        )


class InMemoryStorageProvider(StorageProvider):
    """In-memory storage provider for fast, deterministic tests."""

    def __init__(self, expire_seconds: int = 600, max_upload_bytes: int = 5 * 1024 * 1024) -> None:
        self.expire_seconds = expire_seconds
        self.max_upload_bytes = max_upload_bytes
        self.generated_uploads: list[PresignedUpload] = []

    def create_presigned_upload(
        self, listing_id: uuid.UUID, content_type: str, size_bytes: int
    ) -> PresignedUpload:
        validate_image_upload(content_type, size_bytes, self.max_upload_bytes)
        object_key = build_object_key(listing_id, content_type)
        upload = PresignedUpload(
            object_key=object_key,
            upload_url=f"https://storage.test/upload/{object_key}?expires={self.expire_seconds}",
            expires_in=self.expire_seconds,
        )
        self.generated_uploads.append(upload)
        return upload

    def create_presigned_download(self, object_key: str) -> str:
        return f"https://storage.test/download/{object_key}?expires={self.expire_seconds}"


def get_storage_provider() -> StorageProvider:
    """Factory returning the configured StorageProvider."""
    settings = get_settings()
    if settings.storage_provider == "memory":
        return InMemoryStorageProvider(
            expire_seconds=settings.presign_expire_seconds,
            max_upload_bytes=settings.max_upload_bytes,
        )
    return S3StorageProvider(
        endpoint_url=settings.s3_endpoint_url or None,
        access_key=settings.s3_access_key,
        secret_key=settings.s3_secret_key,
        bucket_name=settings.s3_bucket_name,
        region=settings.s3_region,
        expire_seconds=settings.presign_expire_seconds,
        max_upload_bytes=settings.max_upload_bytes,
    )
