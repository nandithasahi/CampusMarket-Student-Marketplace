from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str


class ListingImageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    object_key: str
    content_type: str
    size_bytes: int
    position: int
    url: str


class ListingCreateRequest(BaseModel):
    category_id: uuid.UUID
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=5, max_length=5000)
    price_cents: int = Field(ge=0, le=10_000_000)
    listing_type: Literal["sell", "lend"] = "sell"
    publish: bool = True

    @field_validator("title", "description")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


class ListingUpdateRequest(BaseModel):
    category_id: uuid.UUID | None = None
    title: str | None = Field(default=None, min_length=3, max_length=160)
    description: str | None = Field(default=None, min_length=5, max_length=5000)
    price_cents: int | None = Field(default=None, ge=0, le=10_000_000)
    listing_type: Literal["sell", "lend"] | None = None


class ListingTransitionRequest(BaseModel):
    target_status: Literal["draft", "active", "reserved", "sold", "archived"]


class ListingResponse(BaseModel):
    id: uuid.UUID
    seller_id: uuid.UUID
    category_id: uuid.UUID
    title: str
    description: str
    price_cents: int
    listing_type: str
    status: str
    reserved_by_id: uuid.UUID | None
    reserved_at: datetime | None
    sold_at: datetime | None
    created_at: datetime
    updated_at: datetime
    images: list[ListingImageResponse] = []


class ListingPageResponse(BaseModel):
    items: list[ListingResponse]
    next_cursor: str | None = None


class PresignUploadRequest(BaseModel):
    content_type: str
    size_bytes: int = Field(gt=0)


class PresignUploadResponse(BaseModel):
    object_key: str
    upload_url: str
    expires_in: int


class AttachImageRequest(BaseModel):
    object_key: str = Field(min_length=5, max_length=512)
    content_type: str
    size_bytes: int = Field(gt=0)
    position: int = Field(default=0, ge=0, le=10)
