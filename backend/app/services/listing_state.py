from datetime import datetime, timezone
from enum import StrEnum

from app.models.marketplace import Listing
from app.models.user import User


class ListingStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    RESERVED = "reserved"
    SOLD = "sold"
    ARCHIVED = "archived"


class InvalidListingTransitionError(ValueError):
    """Raised when a listing status transition violates the state machine."""


class ListingPermissionError(PermissionError):
    """Raised when an actor is not permitted to perform a listing transition."""


ALLOWED_TRANSITIONS: dict[ListingStatus, set[ListingStatus]] = {
    ListingStatus.DRAFT: {ListingStatus.ACTIVE, ListingStatus.ARCHIVED},
    ListingStatus.ACTIVE: {ListingStatus.RESERVED, ListingStatus.ARCHIVED},
    ListingStatus.RESERVED: {ListingStatus.ACTIVE, ListingStatus.SOLD, ListingStatus.ARCHIVED},
    ListingStatus.SOLD: {ListingStatus.ARCHIVED},
    ListingStatus.ARCHIVED: {ListingStatus.DRAFT},
}


def transition_listing_status(
    listing: Listing,
    target_status: ListingStatus | str,
    actor: User,
) -> Listing:
    """
    Single source of truth for all listing status transitions and authorization rules.

    Raises:
        InvalidListingTransitionError: if the transition is not permitted by the FSM.
        ListingPermissionError: if the actor is not authorized for this transition.
    """
    current = ListingStatus(listing.status)
    target = ListingStatus(target_status)

    if current == target:
        raise InvalidListingTransitionError(f"Listing is already in '{current.value}' status.")

    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidListingTransitionError(
            f"Cannot transition listing from '{current.value}' to '{target.value}'."
        )

    is_owner = listing.seller_id == actor.id
    is_reserver = listing.reserved_by_id is not None and listing.reserved_by_id == actor.id
    now = datetime.now(timezone.utc)

    # Authorization + side-effects per target state
    if target == ListingStatus.RESERVED:
        if is_owner:
            raise ListingPermissionError("Sellers cannot reserve their own listing.")
        listing.reserved_by_id = actor.id
        listing.reserved_at = now
    elif current == ListingStatus.RESERVED and target == ListingStatus.ACTIVE:
        if not (is_owner or is_reserver):
            raise ListingPermissionError(
                "Only the seller or the reserving buyer can cancel a reservation."
            )
        listing.reserved_by_id = None
        listing.reserved_at = None
    else:
        if not is_owner:
            raise ListingPermissionError("Only the listing owner can perform this transition.")
        if target == ListingStatus.SOLD:
            listing.sold_at = now
        elif target == ListingStatus.DRAFT:
            listing.reserved_by_id = None
            listing.reserved_at = None

    listing.status = target.value
    return listing
