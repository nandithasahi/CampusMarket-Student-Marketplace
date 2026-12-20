import uuid

import pytest

from app.models.marketplace import Listing
from app.models.user import User
from app.services.listing_state import (
    InvalidListingTransitionError,
    ListingPermissionError,
    ListingStatus,
    transition_listing_status,
)


def _make_user(email: str = "user@stanford.edu") -> User:
    return User(
        id=uuid.uuid4(),
        email=email,
        full_name="Test User",
        password_hash="hashed",
        is_verified=True,
        is_active=True,
    )


def _make_listing(seller_id: uuid.UUID, status: str = "draft") -> Listing:
    return Listing(
        id=uuid.uuid4(),
        seller_id=seller_id,
        category_id=uuid.uuid4(),
        title="TI-84 Calculator",
        description="Barely used graphing calculator",
        price_cents=4500,
        listing_type="sell",
        status=status,
    )


def test_valid_owner_lifecycle_draft_to_active_to_reserved_to_sold_to_archived() -> None:
    seller = _make_user("seller@stanford.edu")
    buyer = _make_user("buyer@stanford.edu")
    listing = _make_listing(seller.id, status="draft")

    transition_listing_status(listing, ListingStatus.ACTIVE, seller)
    assert listing.status == "active"

    transition_listing_status(listing, ListingStatus.RESERVED, buyer)
    assert listing.status == "reserved"
    assert listing.reserved_by_id == buyer.id
    assert listing.reserved_at is not None

    transition_listing_status(listing, ListingStatus.SOLD, seller)
    assert listing.status == "sold"
    assert listing.sold_at is not None

    transition_listing_status(listing, ListingStatus.ARCHIVED, seller)
    assert listing.status == "archived"

    transition_listing_status(listing, ListingStatus.DRAFT, seller)
    assert listing.status == "draft"
    assert listing.reserved_by_id is None


def test_invalid_transitions_raise_error() -> None:
    seller = _make_user("seller@stanford.edu")
    listing = _make_listing(seller.id, status="draft")

    with pytest.raises(InvalidListingTransitionError):
        transition_listing_status(listing, ListingStatus.SOLD, seller)

    with pytest.raises(InvalidListingTransitionError):
        transition_listing_status(listing, ListingStatus.DRAFT, seller)

    listing.status = "sold"
    with pytest.raises(InvalidListingTransitionError):
        transition_listing_status(listing, ListingStatus.ACTIVE, seller)


def test_authorization_rules_enforced_in_state_machine() -> None:
    seller = _make_user("seller@stanford.edu")
    buyer = _make_user("buyer@stanford.edu")
    stranger = _make_user("stranger@stanford.edu")
    listing = _make_listing(seller.id, status="draft")

    # Non-owner cannot publish draft
    with pytest.raises(ListingPermissionError):
        transition_listing_status(listing, ListingStatus.ACTIVE, stranger)

    transition_listing_status(listing, ListingStatus.ACTIVE, seller)

    # Seller cannot reserve their own listing
    with pytest.raises(ListingPermissionError):
        transition_listing_status(listing, ListingStatus.RESERVED, seller)

    # Buyer reserves
    transition_listing_status(listing, ListingStatus.RESERVED, buyer)

    # Stranger cannot cancel reservation or mark sold
    with pytest.raises(ListingPermissionError):
        transition_listing_status(listing, ListingStatus.ACTIVE, stranger)
    with pytest.raises(ListingPermissionError):
        transition_listing_status(listing, ListingStatus.SOLD, buyer)

    # Reserving buyer CAN cancel their own reservation
    transition_listing_status(listing, ListingStatus.ACTIVE, buyer)
    assert listing.status == "active"
    assert listing.reserved_by_id is None
