import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.marketplace import Listing
from app.models.social import Review
from app.models.user import User
from app.schemas.social import ReviewCreateRequest, ReviewResponse

router = APIRouter(prefix="/api/v1", tags=["reviews"])


@router.post(
    "/listings/{listing_id}/reviews",
    response_model=ReviewResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_review(
    listing_id: uuid.UUID,
    payload: ReviewCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Review:
    """Leave a 1-5 star review for a completed (sold) listing."""
    listing = db.get(Listing, listing_id)
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")
    if listing.status != "sold":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reviews can only be submitted for sold listings.",
        )

    if current_user.id == listing.seller_id:
        if listing.reserved_by_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No recorded buyer to review for this listing.",
            )
        reviewee_id = listing.reserved_by_id
    elif current_user.id == listing.reserved_by_id:
        reviewee_id = listing.seller_id
    else:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the buyer or seller of this listing can leave a review.",
        )

    existing = db.scalar(
        select(Review).where(
            Review.listing_id == listing_id, Review.reviewer_id == current_user.id
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You have already reviewed this transaction.",
        )

    review = Review(
        listing_id=listing_id,
        reviewer_id=current_user.id,
        reviewee_id=reviewee_id,
        rating=payload.rating,
        comment=payload.comment.strip(),
    )
    db.add(review)
    db.commit()
    db.refresh(review)
    return review


@router.get("/users/{user_id}/reviews", response_model=list[ReviewResponse])
def list_user_reviews(user_id: uuid.UUID, db: Session = Depends(get_db)) -> list[Review]:
    """List all reviews received by a user."""
    stmt = (
        select(Review)
        .where(Review.reviewee_id == user_id)
        .order_by(Review.created_at.desc())
    )
    return list(db.scalars(stmt).all())
