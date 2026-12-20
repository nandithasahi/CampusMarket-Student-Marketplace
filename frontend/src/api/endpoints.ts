import { apiFetch } from "./client";
import type { components } from "./schema";

export type UserResponse = components["schemas"]["UserResponse"];
export type TokenResponse = components["schemas"]["TokenResponse"];
export type MessageResponse = components["schemas"]["MessageResponse"];
export type CategoryResponse = components["schemas"]["CategoryResponse"];
export type ListingResponse = components["schemas"]["ListingResponse"];
export type ListingPageResponse = components["schemas"]["ListingPageResponse"];
export type ListingImageResponse = components["schemas"]["ListingImageResponse"];
export type PresignUploadResponse = components["schemas"]["PresignUploadResponse"];
export type ListingCreateRequest = components["schemas"]["ListingCreateRequest"];
export type ListingUpdateRequest = components["schemas"]["ListingUpdateRequest"];
export type ConversationResponse = components["schemas"]["ConversationResponse"];
export type MessageItemResponse = components["schemas"]["MessageItemResponse"];
export type MessagePageResponse = components["schemas"]["MessagePageResponse"];
export type ReviewResponse = components["schemas"]["ReviewResponse"];
export type ReportResponse = components["schemas"]["ReportResponse"];
export type AuditLogResponse = components["schemas"]["AuditLogResponse"];
export type ListingDraftResult = components["schemas"]["ListingDraftResult"];
export type PriceSuggestionResult = components["schemas"]["PriceSuggestionResult"];
export type ModerationCheckResult = components["schemas"]["ModerationCheckResult"];
export type SemanticSearchResponse = components["schemas"]["SemanticSearchResponse"];

export const authApi = {
  register: (body: components["schemas"]["RegisterRequest"]) =>
    apiFetch<MessageResponse>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  verifyEmail: (token: string) =>
    apiFetch<MessageResponse>("/api/v1/auth/verify-email", {
      method: "POST",
      body: JSON.stringify({ token }),
    }),

  login: (body: components["schemas"]["LoginRequest"]) =>
    apiFetch<TokenResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  logout: (refreshToken: string) =>
    apiFetch<MessageResponse>("/api/v1/auth/logout", {
      method: "POST",
      body: JSON.stringify({ refresh_token: refreshToken }),
    }),

  me: () => apiFetch<UserResponse>("/api/v1/auth/me", { auth: true }),
};

export interface ListingSearchParams {
  q?: string;
  category_id?: string;
  listing_type?: "sell" | "lend" | "";
  status?: string;
  min_price?: number;
  max_price?: number;
  cursor?: string | null;
  limit?: number;
}

export const marketplaceApi = {
  listCategories: () => apiFetch<CategoryResponse[]>("/api/v1/categories"),

  listListings: (params: ListingSearchParams = {}) => {
    const qs = new URLSearchParams();
    if (params.q) qs.set("q", params.q);
    if (params.category_id) qs.set("category_id", params.category_id);
    if (params.listing_type) qs.set("listing_type", params.listing_type);
    if (params.status) qs.set("status", params.status);
    if (params.min_price !== undefined) qs.set("min_price", String(params.min_price));
    if (params.max_price !== undefined) qs.set("max_price", String(params.max_price));
    if (params.cursor) qs.set("cursor", params.cursor);
    if (params.limit) qs.set("limit", String(params.limit));
    const query = qs.toString();
    return apiFetch<ListingPageResponse>(`/api/v1/listings${query ? `?${query}` : ""}`);
  },

  getListing: (id: string) => apiFetch<ListingResponse>(`/api/v1/listings/${id}`),

  createListing: (body: ListingCreateRequest) =>
    apiFetch<ListingResponse>("/api/v1/listings", {
      method: "POST",
      auth: true,
      body: JSON.stringify(body),
    }),

  updateListing: (id: string, body: ListingUpdateRequest) =>
    apiFetch<ListingResponse>(`/api/v1/listings/${id}`, {
      method: "PATCH",
      auth: true,
      body: JSON.stringify(body),
    }),

  transitionListing: (
    id: string,
    targetStatus: components["schemas"]["ListingTransitionRequest"]["target_status"]
  ) =>
    apiFetch<ListingResponse>(`/api/v1/listings/${id}/transition`, {
      method: "POST",
      auth: true,
      body: JSON.stringify({ target_status: targetStatus }),
    }),

  reserveListing: (id: string) =>
    apiFetch<ListingResponse>(`/api/v1/listings/${id}/reserve`, {
      method: "POST",
      auth: true,
    }),

  presignImage: (listingId: string, contentType: string, sizeBytes: number) =>
    apiFetch<PresignUploadResponse>(`/api/v1/listings/${listingId}/images/presign`, {
      method: "POST",
      auth: true,
      body: JSON.stringify({ content_type: contentType, size_bytes: sizeBytes }),
    }),

  attachImage: (
    listingId: string,
    body: components["schemas"]["AttachImageRequest"]
  ) =>
    apiFetch<ListingImageResponse>(`/api/v1/listings/${listingId}/images`, {
      method: "POST",
      auth: true,
      body: JSON.stringify(body),
    }),

  addFavorite: (id: string) =>
    apiFetch<MessageResponse>(`/api/v1/listings/${id}/favorite`, {
      method: "POST",
      auth: true,
    }),

  removeFavorite: (id: string) =>
    apiFetch<MessageResponse>(`/api/v1/listings/${id}/favorite`, {
      method: "DELETE",
      auth: true,
    }),
};

export const chatApi = {
  startConversation: (listingId: string) =>
    apiFetch<ConversationResponse>("/api/v1/conversations", {
      method: "POST",
      auth: true,
      body: JSON.stringify({ listing_id: listingId }),
    }),

  listConversations: () =>
    apiFetch<ConversationResponse[]>("/api/v1/conversations", { auth: true }),

  listMessages: (conversationId: string, cursor?: string) => {
    const qs = cursor ? `?cursor=${encodeURIComponent(cursor)}` : "";
    return apiFetch<MessagePageResponse>(
      `/api/v1/conversations/${conversationId}/messages${qs}`,
      { auth: true }
    );
  },

  sendMessage: (conversationId: string, body: string) =>
    apiFetch<MessageItemResponse>(`/api/v1/conversations/${conversationId}/messages`, {
      method: "POST",
      auth: true,
      body: JSON.stringify({ body }),
    }),
};

export const reviewsApi = {
  createReview: (listingId: string, rating: number, comment: string) =>
    apiFetch<ReviewResponse>(`/api/v1/listings/${listingId}/reviews`, {
      method: "POST",
      auth: true,
      body: JSON.stringify({ rating, comment }),
    }),
};

export const moderationApi = {
  submitReport: (targetType: "listing" | "user", targetId: string, reason: string) =>
    apiFetch<ReportResponse>("/api/v1/reports", {
      method: "POST",
      auth: true,
      body: JSON.stringify({ target_type: targetType, target_id: targetId, reason }),
    }),

  listReports: () => apiFetch<ReportResponse[]>("/api/v1/admin/reports", { auth: true }),

  resolveReport: (
    reportId: string,
    body: components["schemas"]["ReportResolveRequest"]
  ) =>
    apiFetch<ReportResponse>(`/api/v1/admin/reports/${reportId}/resolve`, {
      method: "POST",
      auth: true,
      body: JSON.stringify(body),
    }),

  listAuditLogs: () =>
    apiFetch<AuditLogResponse[]>("/api/v1/admin/audit-logs", { auth: true }),
};

export const aiApi = {
  draftListing: (body: components["schemas"]["DraftListingRequest"]) =>
    apiFetch<ListingDraftResult>("/api/v1/ai/draft", {
      method: "POST",
      auth: true,
      body: JSON.stringify(body),
    }),

  suggestPrice: (body: components["schemas"]["PriceSuggestionRequest"]) =>
    apiFetch<PriceSuggestionResult>("/api/v1/ai/price-suggestion", {
      method: "POST",
      auth: true,
      body: JSON.stringify(body),
    }),

  checkModeration: (title: string, description: string) =>
    apiFetch<ModerationCheckResult>("/api/v1/ai/moderation-check", {
      method: "POST",
      auth: true,
      body: JSON.stringify({ title, description }),
    }),

  semanticSearch: (q: string, limit = 12) =>
    apiFetch<SemanticSearchResponse>(
      `/api/v1/ai/semantic-search?q=${encodeURIComponent(q)}&limit=${limit}`
    ),
};
