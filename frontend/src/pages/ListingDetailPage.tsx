import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../api/client";
import { chatApi, marketplaceApi, moderationApi, reviewsApi } from "../api/endpoints";
import { useAuth } from "../auth/AuthContext";
import { ErrorState, LoadingState } from "../components/StateViews";
import { formatPrice } from "./BrowsePage";

export function ListingDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");

  const listingQuery = useQuery({
    queryKey: ["listing", id],
    queryFn: () => marketplaceApi.getListing(id!),
    enabled: Boolean(id),
  });

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ["listing", id] });
    await queryClient.invalidateQueries({ queryKey: ["listings"] });
  };

  const reserveMutation = useMutation({
    mutationFn: () => marketplaceApi.reserveListing(id!),
    onSuccess: invalidate,
    onError: (err) => setActionError(err instanceof ApiError ? err.detail : "Could not reserve."),
  });

  const transitionMutation = useMutation({
    mutationFn: (targetStatus: "active" | "sold" | "archived" | "draft") =>
      marketplaceApi.transitionListing(id!, targetStatus),
    onSuccess: invalidate,
    onError: (err) =>
      setActionError(err instanceof ApiError ? err.detail : "Could not update status."),
  });

  if (listingQuery.isLoading) return <LoadingState message="Loading listing..." />;
  if (listingQuery.isError) {
    return (
      <ErrorState
        message={(listingQuery.error as Error).message || "Listing not found."}
        onRetry={() => void listingQuery.refetch()}
      />
    );
  }

  const listing = listingQuery.data!;
  const isOwner = user?.id === listing.seller_id;
  const isReserver = user?.id === listing.reserved_by_id;

  return (
    <div style={{ maxWidth: 760, margin: "1rem auto" }}>
      <p>
        <Link to="/">&larr; Back to browse</Link>
      </p>

      <div className="card">
        {listing.images.length > 0 ? (
          <div style={{ display: "flex", gap: "0.75rem", overflowX: "auto", marginBottom: "1rem" }}>
            {listing.images.map((img) => (
              <img
                key={img.id}
                src={img.url}
                alt={listing.title}
                style={{ maxHeight: 320, borderRadius: 8, objectFit: "cover" }}
              />
            ))}
          </div>
        ) : (
          <div className="listing-thumb" style={{ height: 220, marginBottom: "1rem" }}>
            No photos uploaded
          </div>
        )}

        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "0.5rem" }}>
          <h1 style={{ margin: 0 }}>{listing.title}</h1>
          <span className={`badge badge-${listing.status}`}>{listing.status}</span>
        </div>

        <p className="price" style={{ margin: "0.5rem 0 1rem" }}>
          {formatPrice(listing.price_cents, listing.listing_type)}
        </p>

        <p style={{ whiteSpace: "pre-wrap" }}>{listing.description}</p>

        {actionError && <div className="error-box">{actionError}</div>}
        {notice && (
          <div className="card" style={{ background: "#dcfce7", color: "#166534", marginBottom: "1rem" }}>
            {notice}
          </div>
        )}

        <div style={{ display: "flex", flexWrap: "wrap", gap: "0.6rem", marginTop: "1rem" }}>
          {!user && (
            <Link to="/login" className="btn">
              Log in to Reserve
            </Link>
          )}

          {user && !isOwner && (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={async () => {
                try {
                  const convo = await chatApi.startConversation(listing.id);
                  navigate(`/chat/${convo.id}`);
                } catch (err) {
                  setActionError(err instanceof ApiError ? err.detail : "Could not open chat.");
                }
              }}
            >
              Message Seller
            </button>
          )}

          {user && !isOwner && (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={async () => {
                const reason = window.prompt("Why are you reporting this listing?");
                if (!reason || reason.trim().length < 5) return;
                try {
                  await moderationApi.submitReport("listing", listing.id, reason.trim());
                  setNotice("Report submitted for admin review.");
                } catch (err) {
                  setActionError(err instanceof ApiError ? err.detail : "Could not submit report.");
                }
              }}
            >
              Report
            </button>
          )}

          {user && !isOwner && listing.status === "active" && (
            <button
              type="button"
              className="btn"
              disabled={reserveMutation.isPending}
              onClick={() => {
                setActionError(null);
                reserveMutation.mutate();
              }}
            >
              {reserveMutation.isPending ? "Reserving..." : "Reserve Item"}
            </button>
          )}

          {user && (isOwner || isReserver) && listing.status === "reserved" && (
            <button
              type="button"
              className="btn btn-secondary"
              disabled={transitionMutation.isPending}
              onClick={() => {
                setActionError(null);
                transitionMutation.mutate("active");
              }}
            >
              Cancel Reservation
            </button>
          )}

          {isOwner && listing.status === "reserved" && (
            <button
              type="button"
              className="btn"
              disabled={transitionMutation.isPending}
              onClick={() => {
                setActionError(null);
                transitionMutation.mutate("sold");
              }}
            >
              Mark as Sold
            </button>
          )}

          {isOwner && listing.status !== "sold" && (
            <Link to={`/listings/${listing.id}/edit`} className="btn btn-secondary">
              Edit Listing
            </Link>
          )}

          {isOwner && listing.status !== "archived" && (
            <button
              type="button"
              className="btn btn-danger"
              disabled={transitionMutation.isPending}
              onClick={() => {
                setActionError(null);
                transitionMutation.mutate("archived");
              }}
            >
              Archive
            </button>
          )}
        </div>

        {user && (isOwner || isReserver) && listing.status === "sold" && (
          <form
            style={{ marginTop: "1.25rem", paddingTop: "1rem", borderTop: "1px solid var(--border)" }}
            onSubmit={async (e) => {
              e.preventDefault();
              setActionError(null);
              try {
                await reviewsApi.createReview(listing.id, rating, comment);
                setNotice("Review submitted! Thank you.");
                setComment("");
              } catch (err) {
                setActionError(err instanceof ApiError ? err.detail : "Could not submit review.");
              }
            }}
          >
            <h3 style={{ marginTop: 0 }}>Leave a Review</h3>
            <div className="field">
              <label htmlFor="review-rating">Rating (1–5)</label>
              <select
                id="review-rating"
                className="select"
                value={rating}
                onChange={(e) => setRating(Number(e.target.value))}
              >
                {[5, 4, 3, 2, 1].map((n) => (
                  <option key={n} value={n}>
                    {n} stars
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="review-comment">Comment</label>
              <input
                id="review-comment"
                className="input"
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder="How was the handoff?"
              />
            </div>
            <button type="submit" className="btn">
              Submit Review
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
