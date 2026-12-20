import base64
from datetime import datetime
import json
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user, get_storage_service
from app.core.config import get_settings
from app.core.idempotency import idempotency_store
from app.db.session import get_db
from app.models.marketplace import Category, Favorite, Listing, ListingImage
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.marketplace import (
    AttachImageRequest,
    ListingCreateRequest,
    ListingImageResponse,
    ListingPageResponse,
    ListingResponse,
    ListingTransitionRequest,
    ListingUpdateRequest,
    PresignUploadRequest,
    PresignUploadResponse,
)
from app.services.listing_state import (
    InvalidListingTransitionError,
    ListingPermissionError,
    ListingStatus,
    transition_listing_status,
)
from app.services.storage import (
    StorageProvider,
    StorageValidationError,
    validate_image_upload,
)

router = APIRouter(prefix="/api/v1/listings", tags=["listings"])


def _encode_cursor(created_at: datetime, listing_id: uuid.UUID) -> str:
    payload = {"created_at": created_at.isoformat(), "id": str(listing_id)}
    return base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        data = json.loads(raw)
        return datetime.fromisoformat(data["created_at"]), uuid.UUID(data["id"])
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid pagination cursor.",
        ) from exc


def _serialize_listing(listing: Listing, storage: StorageProvider) -> ListingResponse:
    images = [
        ListingImageResponse(
            id=img.id,
            object_key=img.object_key,
            content_type=img.content_type,
            size_bytes=img.size_bytes,
            position=img.position,
            url=storage.create_presigned_download(img.object_key),
        )
        for img in listing.images
    ]
    return ListingResponse(
        id=listing.id,
        seller_id=listing.seller_id,
        category_id=listing.category_id,
        title=listing.title,
        description=listing.description,
        price_cents=listing.price_cents,
        listing_type=listing.listing_type,
        status=listing.status,
        reserved_by_id=listing.reserved_by_id,
        reserved_at=listing.reserved_at,
        sold_at=listing.sold_at,
        created_at=listing.created_at,
        updated_at=listing.updated_at,
        images=images,
    )


def _get_listing_or_404(db: Session, listing_id: uuid.UUID) -> Listing:
    listing = db.scalar(
        select(Listing)
        .options(selectinload(Listing.images))
        .where(Listing.id == listing_id)
    )
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")
    return listing


@router.post("", response_model=ListingResponse, status_code=status.HTTP_201_CREATED)
def create_listing(
    payload: ListingCreateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage_service),
) -> ListingResponse:
    """Create a new marketplace listing (supports optional Idempotency-Key header)."""
    if idempotency_key:
        cached = idempotency_store.get(f"create_listing:{current_user.id}", idempotency_key)
        if cached is not None:
            return cached

    category = db.get(Category, payload.category_id)
    if category is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")

    listing = Listing(
        seller_id=current_user.id,
        category_id=payload.category_id,
        title=payload.title,
        description=payload.description,
        price_cents=payload.price_cents,
        listing_type=payload.listing_type,
        status=ListingStatus.ACTIVE.value if payload.publish else ListingStatus.DRAFT.value,
    )
    db.add(listing)
    db.commit()
    db.refresh(listing)
    result = _serialize_listing(listing, storage)
    if idempotency_key:
        idempotency_store.set(f"create_listing:{current_user.id}", idempotency_key, result)
    return result


@router.get("", response_model=ListingPageResponse)
def list_listings(
    q: str | None = Query(default=None, min_length=1, max_length=100),
    category_id: uuid.UUID | None = None,
    listing_type: str | None = Query(default=None, pattern="^(sell|lend)$"),
    status_filter: str = Query(default="active", alias="status"),
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, ge=0),
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage_service),
) -> ListingPageResponse:
    """Browse and search listings using cursor-based pagination."""
    stmt = (
        select(Listing)
        .options(selectinload(Listing.images))
        .where(Listing.status == status_filter)
    )

    if category_id is not None:
        stmt = stmt.where(Listing.category_id == category_id)
    if listing_type is not None:
        stmt = stmt.where(Listing.listing_type == listing_type)
    if min_price is not None:
        stmt = stmt.where(Listing.price_cents >= min_price)
    if max_price is not None:
        stmt = stmt.where(Listing.price_cents <= max_price)

    if q:
        dialect = db.bind.dialect.name if db.bind else "sqlite"
        if dialect == "postgresql":
            fts = func.to_tsvector(
                "english",
                func.coalesce(Listing.title, "") + " " + func.coalesce(Listing.description, ""),
            ).op("@@")(func.plainto_tsquery("english", q))
            trgm = func.similarity(Listing.title, q) > 0.2
            stmt = stmt.where(or_(fts, trgm, Listing.title.ilike(f"%{q}%")))
        else:
            stmt = stmt.where(
                or_(Listing.title.ilike(f"%{q}%"), Listing.description.ilike(f"%{q}%"))
            )

    if cursor is not None:
        cursor_dt, cursor_id = _decode_cursor(cursor)
        stmt = stmt.where(
            or_(
                Listing.created_at < cursor_dt,
                and_(Listing.created_at == cursor_dt, Listing.id < cursor_id),
            )
        )

    stmt = stmt.order_by(Listing.created_at.desc(), Listing.id.desc()).limit(limit + 1)
    rows = list(db.scalars(stmt).all())

    has_more = len(rows) > limit
    page_items = rows[:limit]
    next_cursor = (
        _encode_cursor(page_items[-1].created_at, page_items[-1].id) if has_more else None
    )
    return ListingPageResponse(
        items=[_serialize_listing(item, storage) for item in page_items],
        next_cursor=next_cursor,
    )


@router.get("/{listing_id}", response_model=ListingResponse)
def get_listing(
    listing_id: uuid.UUID,
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage_service),
) -> ListingResponse:
    """Fetch a single listing by ID."""
    listing = _get_listing_or_404(db, listing_id)
    return _serialize_listing(listing, storage)


@router.patch("/{listing_id}", response_model=ListingResponse)
def update_listing(
    listing_id: uuid.UUID,
    payload: ListingUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage_service),
) -> ListingResponse:
    """Update listing details (owner only)."""
    listing = _get_listing_or_404(db, listing_id)
    if listing.seller_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the listing owner can edit this listing.",
        )
    if listing.status == ListingStatus.SOLD.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Sold listings cannot be edited.",
        )

    updates = payload.model_dump(exclude_unset=True)
    if "category_id" in updates and db.get(Category, updates["category_id"]) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")

    for field, value in updates.items():
        setattr(listing, field, value)

    db.commit()
    db.refresh(listing)
    return _serialize_listing(listing, storage)


@router.post("/{listing_id}/transition", response_model=ListingResponse)
def transition_listing(
    listing_id: uuid.UUID,
    payload: ListingTransitionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage_service),
) -> ListingResponse:
    """Transition a listing status via the central state machine."""
    listing = _get_listing_or_404(db, listing_id)
    try:
        transition_listing_status(listing, payload.target_status, current_user)
    except ListingPermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except InvalidListingTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    db.commit()
    db.refresh(listing)
    return _serialize_listing(listing, storage)


@router.post("/{listing_id}/reserve", response_model=ListingResponse)
def reserve_listing(
    listing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage_service),
) -> ListingResponse:
    """Atomically reserve an active listing using a row-level SELECT ... FOR UPDATE lock."""
    listing = db.scalar(
        select(Listing)
        .options(selectinload(Listing.images))
        .where(Listing.id == listing_id)
        .with_for_update()
    )
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")

    try:
        transition_listing_status(listing, ListingStatus.RESERVED, current_user)
    except ListingPermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except InvalidListingTransitionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    db.commit()
    db.refresh(listing)
    return _serialize_listing(listing, storage)


@router.post("/{listing_id}/images/presign", response_model=PresignUploadResponse)
def presign_listing_image(
    listing_id: uuid.UUID,
    payload: PresignUploadRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage_service),
) -> PresignUploadResponse:
    """Generate an expiring presigned PUT URL for uploading a listing photo."""
    listing = _get_listing_or_404(db, listing_id)
    if listing.seller_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the listing owner can upload images.",
        )

    try:
        presigned = storage.create_presigned_upload(
            listing_id=listing.id,
            content_type=payload.content_type,
            size_bytes=payload.size_bytes,
        )
    except StorageValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return PresignUploadResponse(
        object_key=presigned.object_key,
        upload_url=presigned.upload_url,
        expires_in=presigned.expires_in,
    )


@router.post(
    "/{listing_id}/images",
    response_model=ListingImageResponse,
    status_code=status.HTTP_201_CREATED,
)
def attach_listing_image(
    listing_id: uuid.UUID,
    payload: AttachImageRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageProvider = Depends(get_storage_service),
) -> ListingImageResponse:
    """Record an uploaded image's metadata on a listing (owner only)."""
    listing = _get_listing_or_404(db, listing_id)
    if listing.seller_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the listing owner can attach images.",
        )
    if not payload.object_key.startswith(f"listings/{listing.id}/"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Object key does not belong to this listing.",
        )

    try:
        validate_image_upload(
            payload.content_type,
            payload.size_bytes,
            get_settings().max_upload_bytes,
        )
    except StorageValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    image = ListingImage(
        listing_id=listing.id,
        object_key=payload.object_key,
        content_type=payload.content_type,
        size_bytes=payload.size_bytes,
        position=payload.position,
    )
    db.add(image)
    db.commit()
    db.refresh(image)
    return ListingImageResponse(
        id=image.id,
        object_key=image.object_key,
        content_type=image.content_type,
        size_bytes=image.size_bytes,
        position=image.position,
        url=storage.create_presigned_download(image.object_key),
    )


@router.post("/{listing_id}/favorite", response_model=MessageResponse)
def add_favorite(
    listing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Bookmark a listing for the current user (idempotent)."""
    _get_listing_or_404(db, listing_id)
    existing = db.get(Favorite, (current_user.id, listing_id))
    if existing is None:
        db.add(Favorite(user_id=current_user.id, listing_id=listing_id))
        db.commit()
    return MessageResponse(message="Listing added to favorites.")


@router.delete("/{listing_id}/favorite", response_model=MessageResponse)
def remove_favorite(
    listing_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Remove a listing from the current user's favorites."""
    existing = db.get(Favorite, (current_user.id, listing_id))
    if existing is not None:
        db.delete(existing)
        db.commit()
    return MessageResponse(message="Listing removed from favorites.")
