import uuid

from pydantic import BaseModel, Field

from app.schemas.marketplace import ListingResponse


class DraftListingRequest(BaseModel):
    hint: str = Field(default="", max_length=300)
    category_slug: str = Field(default="other", max_length=80)
    image_base64: str | None = Field(default=None, max_length=7_000_000)
    content_type: str | None = Field(default=None, max_length=64)


class PriceSuggestionRequest(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=2000)
    category_id: uuid.UUID | None = None
    category_slug: str = Field(default="other", max_length=80)


class ModerationCheckRequest(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=5000)


class SemanticSearchResponse(BaseModel):
    items: list[ListingResponse]
    mode: str  # "semantic" | "keyword_fallback"
