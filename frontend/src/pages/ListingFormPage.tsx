import { useEffect, useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../api/client";
import { aiApi, marketplaceApi } from "../api/endpoints";
import { LoadingState } from "../components/StateViews";

export function ListingFormPage() {
  const { id } = useParams<{ id: string }>();
  const isEdit = Boolean(id);
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const categoriesQuery = useQuery({
    queryKey: ["categories"],
    queryFn: () => marketplaceApi.listCategories(),
  });

  const existingQuery = useQuery({
    queryKey: ["listing", id],
    queryFn: () => marketplaceApi.getListing(id!),
    enabled: isEdit,
  });

  const [categoryId, setCategoryId] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [priceDollars, setPriceDollars] = useState("0");
  const [listingType, setListingType] = useState<"sell" | "lend">("sell");
  const [photo, setPhoto] = useState<File | null>(null);
  const [aiNotice, setAiNotice] = useState<string | null>(null);
  const [aiBusy, setAiBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (existingQuery.data) {
      setCategoryId(existingQuery.data.category_id);
      setTitle(existingQuery.data.title);
      setDescription(existingQuery.data.description);
      setPriceDollars((existingQuery.data.price_cents / 100).toFixed(2));
      setListingType(existingQuery.data.listing_type as "sell" | "lend");
    } else if (!isEdit && categoriesQuery.data?.[0] && !categoryId) {
      setCategoryId(categoriesQuery.data[0].id);
    }
  }, [existingQuery.data, categoriesQuery.data, isEdit, categoryId]);

  if (isEdit && existingQuery.isLoading) {
    return <LoadingState message="Loading listing..." />;
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const priceCents = Math.round(Number(priceDollars) * 100);
      if (Number.isNaN(priceCents) || priceCents < 0) {
        setError("Please enter a valid non-negative price.");
        setSubmitting(false);
        return;
      }

      const saved = isEdit
        ? await marketplaceApi.updateListing(id!, {
            category_id: categoryId,
            title,
            description,
            price_cents: priceCents,
            listing_type: listingType,
          })
        : await marketplaceApi.createListing({
            category_id: categoryId,
            title,
            description,
            price_cents: priceCents,
            listing_type: listingType,
            publish: true,
          });

      if (photo) {
        const presign = await marketplaceApi.presignImage(
          saved.id,
          photo.type,
          photo.size
        );
        const putRes = await fetch(presign.upload_url, {
          method: "PUT",
          headers: { "Content-Type": photo.type },
          body: photo,
        });
        if (!putRes.ok) {
          throw new Error("Photo upload to storage failed.");
        }
        await marketplaceApi.attachImage(saved.id, {
          object_key: presign.object_key,
          content_type: photo.type,
          size_bytes: photo.size,
          position: 0,
        });
      }

      await queryClient.invalidateQueries({ queryKey: ["listings"] });
      await queryClient.invalidateQueries({ queryKey: ["listing", saved.id] });
      navigate(`/listings/${saved.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : (err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="card" style={{ maxWidth: 560, margin: "1rem auto" }}>
      <h1 style={{ marginTop: 0 }}>{isEdit ? "Edit Listing" : "Post a Listing"}</h1>
      {error && <div className="error-box">{error}</div>}
      {aiNotice && (
        <div className="card" style={{ background: "#eff6ff", color: "#1e40af", marginBottom: "1rem", fontSize: "0.9rem" }}>
          {aiNotice}
        </div>
      )}
      <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", marginBottom: "1rem" }}>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={aiBusy}
          onClick={async () => {
            setError(null);
            setAiNotice(null);
            setAiBusy(true);
            try {
              const selectedCat = categoriesQuery.data?.find((c) => c.id === categoryId);
              let imageBase64: string | undefined;
              let contentType: string | undefined;
              if (photo) {
                const buf = await photo.arrayBuffer();
                const bytes = new Uint8Array(buf);
                let binary = "";
                bytes.forEach((b) => {
                  binary += String.fromCharCode(b);
                });
                imageBase64 = btoa(binary);
                contentType = photo.type;
              }
              const draft = await aiApi.draftListing({
                hint: title,
                category_slug: selectedCat?.slug ?? "other",
                image_base64: imageBase64,
                content_type: contentType,
              });
              setTitle(draft.title);
              setDescription(draft.description);
              setPriceDollars((draft.suggested_price_cents / 100).toFixed(2));
              setAiNotice(
                draft.used_fallback
                  ? "Draft filled using non-AI template fallback (LLM is offline/disabled)."
                  : `Draft generated by ${draft.provider}. Please review before publishing.`
              );
            } catch (err) {
              setError(err instanceof ApiError ? err.detail : "Could not generate draft.");
            } finally {
              setAiBusy(false);
            }
          }}
        >
          Auto-fill Draft
        </button>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={aiBusy || title.trim().length < 2}
          onClick={async () => {
            setError(null);
            setAiNotice(null);
            setAiBusy(true);
            try {
              const selectedCat = categoriesQuery.data?.find((c) => c.id === categoryId);
              const res = await aiApi.suggestPrice({
                title: title.trim(),
                description,
                category_id: categoryId || undefined,
                category_slug: selectedCat?.slug ?? "other",
              });
              setPriceDollars((res.suggested_cents / 100).toFixed(2));
              setAiNotice(
                `${res.rationale} Range: $${(res.min_cents / 100).toFixed(2)}–$${(
                  res.max_cents / 100
                ).toFixed(2)}${res.used_fallback ? " (fallback)" : ""}`
              );
            } catch (err) {
              setError(err instanceof ApiError ? err.detail : "Could not suggest price.");
            } finally {
              setAiBusy(false);
            }
          }}
        >
          Suggest Price
        </button>
      </div>
      <form onSubmit={handleSubmit}>
        <div className="field">
          <label htmlFor="listing-category">Category</label>
          <select
            id="listing-category"
            className="select"
            required
            value={categoryId}
            onChange={(e) => setCategoryId(e.target.value)}
          >
            {categoriesQuery.data?.map((cat) => (
              <option key={cat.id} value={cat.id}>
                {cat.name}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label htmlFor="listing-title">Title</label>
          <input
            id="listing-title"
            className="input"
            required
            minLength={3}
            maxLength={160}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g. TI-84 Plus CE Calculator"
          />
        </div>

        <div className="field">
          <label htmlFor="listing-type">Type</label>
          <select
            id="listing-type"
            className="select"
            value={listingType}
            onChange={(e) => setListingType(e.target.value as "sell" | "lend")}
          >
            <option value="sell">Sell</option>
            <option value="lend">Lend</option>
          </select>
        </div>

        <div className="field">
          <label htmlFor="listing-price">Price (USD)</label>
          <input
            id="listing-price"
            className="input"
            type="number"
            min="0"
            step="0.01"
            required
            value={priceDollars}
            onChange={(e) => setPriceDollars(e.target.value)}
          />
        </div>

        <div className="field">
          <label htmlFor="listing-desc">Description</label>
          <textarea
            id="listing-desc"
            className="textarea"
            rows={4}
            required
            minLength={5}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </div>

        <div className="field">
          <label htmlFor="listing-photo">Photo (JPEG, PNG, or WebP, max 5 MB)</label>
          <input
            id="listing-photo"
            type="file"
            accept="image/jpeg,image/png,image/webp"
            onChange={(e) => setPhoto(e.target.files?.[0] ?? null)}
          />
        </div>

        <button type="submit" className="btn" disabled={submitting}>
          {submitting ? "Saving..." : isEdit ? "Save Changes" : "Publish Listing"}
        </button>
      </form>
    </div>
  );
}
