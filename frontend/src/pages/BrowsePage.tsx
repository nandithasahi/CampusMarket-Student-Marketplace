import { useState } from "react";
import { Link } from "react-router-dom";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { marketplaceApi } from "../api/endpoints";
import { EmptyState, ErrorState, LoadingState } from "../components/StateViews";

export function formatPrice(priceCents: number, listingType: string): string {
  if (priceCents === 0) return listingType === "lend" ? "Free to borrow" : "Free";
  const dollars = (priceCents / 100).toFixed(2);
  return listingType === "lend" ? `$${dollars} / lend` : `$${dollars}`;
}

export function BrowsePage() {
  const [searchInput, setSearchInput] = useState("");
  const [q, setQ] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [listingType, setListingType] = useState<"" | "sell" | "lend">("");

  const categoriesQuery = useQuery({
    queryKey: ["categories"],
    queryFn: () => marketplaceApi.listCategories(),
  });

  const listingsQuery = useInfiniteQuery({
    queryKey: ["listings", { q, categoryId, listingType }],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      marketplaceApi.listListings({
        q: q || undefined,
        category_id: categoryId || undefined,
        listing_type: listingType || undefined,
        cursor: pageParam,
        limit: 12,
      }),
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  });

  const items = listingsQuery.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <div>
      <h1 style={{ marginBottom: "0.75rem" }}>Campus Listings</h1>

      <form
        className="filters-bar"
        onSubmit={(e) => {
          e.preventDefault();
          setQ(searchInput.trim());
        }}
      >
        <input
          className="input"
          style={{ flex: "1 1 220px" }}
          aria-label="Search listings"
          placeholder="Search textbooks, calculators, bikes..."
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
        />
        <select
          className="select"
          style={{ flex: "0 1 180px" }}
          aria-label="Filter by category"
          value={categoryId}
          onChange={(e) => setCategoryId(e.target.value)}
        >
          <option value="">All categories</option>
          {categoriesQuery.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <select
          className="select"
          style={{ flex: "0 1 140px" }}
          aria-label="Filter by type"
          value={listingType}
          onChange={(e) => setListingType(e.target.value as "" | "sell" | "lend")}
        >
          <option value="">Buy &amp; Borrow</option>
          <option value="sell">For Sale</option>
          <option value="lend">To Borrow</option>
        </select>
        <button type="submit" className="btn">
          Search
        </button>
      </form>

      {listingsQuery.isLoading && <LoadingState message="Loading campus listings..." />}

      {listingsQuery.isError && (
        <ErrorState
          message={(listingsQuery.error as Error).message || "Failed to load listings."}
          onRetry={() => void listingsQuery.refetch()}
        />
      )}

      {!listingsQuery.isLoading && !listingsQuery.isError && items.length === 0 && (
        <EmptyState
          title="No listings found"
          description="Try clearing your filters or be the first to post an item!"
          action={
            <Link to="/sell" className="btn">
              Post a Listing
            </Link>
          }
        />
      )}

      {items.length > 0 && (
        <>
          <div className="grid">
            {items.map((item) => (
              <Link
                key={item.id}
                to={`/listings/${item.id}`}
                className="card listing-card"
                style={{ color: "inherit", textDecoration: "none" }}
              >
                {item.images[0] ? (
                  <img
                    src={item.images[0].url}
                    alt={item.title}
                    className="listing-thumb"
                  />
                ) : (
                  <div className="listing-thumb">No photo</div>
                )}
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span className="price">{formatPrice(item.price_cents, item.listing_type)}</span>
                  <span className={`badge badge-${item.status}`}>{item.status}</span>
                </div>
                <strong style={{ fontSize: "1rem" }}>{item.title}</strong>
                <span style={{ color: "var(--muted)", fontSize: "0.85rem" }}>
                  {item.description.slice(0, 80)}
                  {item.description.length > 80 ? "..." : ""}
                </span>
              </Link>
            ))}
          </div>

          {listingsQuery.hasNextPage && (
            <div style={{ textAlign: "center", marginTop: "1.25rem" }}>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={listingsQuery.isFetchingNextPage}
                onClick={() => void listingsQuery.fetchNextPage()}
              >
                {listingsQuery.isFetchingNextPage ? "Loading more..." : "Load more"}
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
