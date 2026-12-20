import base64
import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import (
    get_current_user,
    get_embedding_service,
    get_llm_service,
    get_storage_service,
)
from app.api.v1.listings import _serialize_listing
from app.db.session import get_db
from app.models.marketplace import Category, Listing
from app.models.user import User
from app.schemas.ai import (
    DraftListingRequest,
    ModerationCheckRequest,
    PriceSuggestionRequest,
    SemanticSearchResponse,
)
from app.services.ai import (
    EmbeddingProvider,
    LLMProvider,
    ListingDraftResult,
    ModerationCheckResult,
    PriceSuggestionResult,
    cosine_similarity,
)
from app.services.storage import ALLOWED_IMAGE_CONTENT_TYPES, StorageProvider

router = APIRouter(prefix="/api/v1/ai", tags=["ai"])


@router.post("/draft", response_model=ListingDraftResult)
def generate_listing_draft(
    payload: DraftListingRequest,
    _current_user: User = Depends(get_current_user),
    llm: LLMProvider = Depends(get_llm_service),
) -> ListingDraftResult:
    """Auto-generate a listing draft from a photo/hint (falls back cleanly if LLM is off)."""
    image_bytes: bytes | None = None
    if payload.image_base64:
        if payload.content_type not in ALLOWED_IMAGE_CONTENT_TYPES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Unsupported image content_type for draft generation.",
            )
        try:
            image_bytes = base64.b64decode(payload.image_base64, validate=True)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid base64 image payload.",
            ) from exc

    return llm.draft_listing(
        image_bytes=image_bytes,
        content_type=payload.content_type,
        hint=payload.hint,
        category_slug=payload.category_slug,
    )


@router.post("/price-suggestion", response_model=PriceSuggestionResult)
def suggest_listing_price(
    payload: PriceSuggestionRequest,
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: LLMProvider = Depends(get_llm_service),
) -> PriceSuggestionResult:
    """Suggest a price range using comparable DB listings and optional LLM refinement."""
    slug = payload.category_slug
    stmt = select(Listing.price_cents).where(Listing.status.in_(["active", "reserved", "sold"]))
    if payload.category_id is not None:
        cat = db.get(Category, payload.category_id)
        if cat is not None:
            slug = cat.slug
            stmt = stmt.where(Listing.category_id == payload.category_id)
    comparable_prices = list(db.scalars(stmt.limit(50)).all())

    return llm.suggest_price(
        title=payload.title,
        description=payload.description,
        category_slug=slug,
        comparable_prices=comparable_prices,
    )


@router.post("/moderation-check", response_model=ModerationCheckResult)
def check_listing_moderation(
    payload: ModerationCheckRequest,
    _current_user: User = Depends(get_current_user),
    llm: LLMProvider = Depends(get_llm_service),
) -> ModerationCheckResult:
    """Check public listing text for policy violations (never accepts private chat messages)."""
    return llm.check_moderation(title=payload.title, description=payload.description)


@router.get("/semantic-search", response_model=SemanticSearchResponse)
def semantic_search(
    q: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=12, ge=1, le=50),
    db: Session = Depends(get_db),
    embeddings: EmbeddingProvider = Depends(get_embedding_service),
    storage: StorageProvider = Depends(get_storage_service),
) -> SemanticSearchResponse:
    """
    Semantic vector search over active listings.
    Automatically falls back to keyword search when embeddings are disabled or absent.
    """
    query_vec = embeddings.embed(q)
    active_stmt = (
        select(Listing)
        .options(selectinload(Listing.images))
        .where(Listing.status == "active")
    )

    if query_vec is not None:
        candidates = list(db.scalars(active_stmt).all())
        scored: list[tuple[float, Listing]] = []
        for item in candidates:
            if not item.embedding_json:
                continue
            try:
                vec = [float(x) for x in json.loads(item.embedding_json)]
            except (TypeError, ValueError):
                continue
            scored.append((cosine_similarity(query_vec, vec), item))

        if scored:
            scored.sort(key=lambda pair: pair[0], reverse=True)
            top = [item for _score, item in scored[:limit]]
            return SemanticSearchResponse(
                items=[_serialize_listing(item, storage) for item in top],
                mode="semantic",
            )

    # Non-AI keyword fallback
    fallback_rows = list(
        db.scalars(
            active_stmt.where(
                or_(Listing.title.ilike(f"%{q}%"), Listing.description.ilike(f"%{q}%"))
            )
            .order_by(Listing.created_at.desc())
            .limit(limit)
        ).all()
    )
    return SemanticSearchResponse(
        items=[_serialize_listing(item, storage) for item in fallback_rows],
        mode="keyword_fallback",
    )
