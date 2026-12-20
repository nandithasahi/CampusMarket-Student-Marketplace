# Stage 3: Frontend (React + TypeScript + Vite)

## 1. Goal

Stage 3 builds the **mobile-first React + TypeScript frontend** in `frontend/`:
- **Typed API client** generated directly from FastAPI's OpenAPI schema (`npm run gen:api` → `src/api/schema.d.ts`).
- **Silent token refresh** & **"server waking up" banner** (`src/api/client.ts` + `Layout.tsx`) to handle Render/Neon free-tier cold starts gracefully.
- **AuthContext & ProtectedRoute** (`src/auth/AuthContext.tsx`) with Register, Verify Email, and Login pages.
- **BrowsePage** with search, category & `sell`/`lend` filters, and **"Load more" cursor pagination** powered by React Query's `useInfiniteQuery`.
- **ListingDetailPage** with photo gallery, Reserve / Cancel Reservation / Mark Sold / Archive actions, and Edit link.
- **ListingFormPage** with **direct-to-S3 presigned photo upload** (MinIO locally, Cloudflare R2 in production).
- Consistent **Loading / Empty / Error** state views (`src/components/StateViews.tsx`).

**Why this matters:** A great backend is unusable without a clear, resilient UI. Generating TypeScript types from OpenAPI eliminates frontend/backend drift, and handling cold starts + empty/error states makes a free-tier app feel trustworthy.

---

## 2. Concepts Explained

### TypeScript + OpenAPI Codegen (`openapi-typescript`)
- FastAPI automatically generates an **OpenAPI 3.x JSON schema** describing every endpoint, request body, and response shape.
- `openapi-typescript` reads `backend/openapi.json` and emits `src/api/schema.d.ts`.
- If we ever rename `price_cents` on the backend and regenerate `schema.d.ts`, `tsc -b` immediately highlights every frontend line that needs updating—before a user ever hits a runtime bug.

### React Query (`useQuery`, `useInfiniteQuery`, `useMutation`)
- **Why not `useEffect` + `fetch`?** Writing `useEffect` by hand forces you to manage `isLoading`, `error`, race conditions, caching, and refetching yourself.
- **React Query** treats server data as a **cache** keyed by `queryKey` (e.g. `["listings", { q, categoryId }]`):
  - `useQuery` fetches and caches single resources (`categories`, `listing`).
  - `useInfiniteQuery` manages cursor-based pagination pages automatically (`fetchNextPage`).
  - `useMutation` handles writes (`reserve`, `transition`), then calls `queryClient.invalidateQueries(...)` so the UI refreshes automatically.

### Silent Token Refresh on `401`
- Access tokens expire in **15 minutes**. When an authenticated request returns `401 Unauthorized`, `apiFetch` calls `/api/v1/auth/refresh` once (deduplicated via a shared `refreshPromise` so 5 parallel requests don't trigger 5 rotations!), saves the new tokens, and retries the original request transparently.

### Free-Tier Cold-Start UX ("Server Waking Up")
- Render's free web service sleeps after 15 minutes of inactivity; Neon scales to zero after 5 minutes.
- In `apiFetch`, we start a `2500ms` timer. If a request is still waiting after 2.5s, `subscribeServerWaking` flips on a friendly yellow banner in `Layout.tsx`: *"Waking up the CampusMarket server (free-tier cold start can take 20–40s)..."*, and hides it as soon as the response arrives.

### Direct-to-S3 Presigned Upload Flow
1. User picks a JPEG/PNG/WebP image in `ListingFormPage`.
2. Frontend calls `POST /api/v1/listings/{id}/images/presign` (FastAPI validates type & size and returns `upload_url` + `object_key`).
3. Frontend sends `fetch(upload_url, { method: "PUT", headers: { "Content-Type": photo.type }, body: photo })` directly to MinIO/R2.
4. Frontend calls `POST /api/v1/listings/{id}/images` to save the metadata in Postgres.

---

## 3. Step-by-Step Log

1. **Exported FastAPI OpenAPI schema** (`backend/openapi.json`): Captured all Stage 1 & Stage 2 endpoints and Pydantic schemas.
2. **Scaffolded `frontend/`** (`package.json`, `tsconfig.json`, `vite.config.ts`, `index.html`, `.env.example`) and installed React 18, React Router 7, React Query 5, `openapi-typescript`, and Vitest.
3. **Generated `src/api/schema.d.ts`** via `npm run gen:api`.
4. **Built `src/api/client.ts` & `src/api/endpoints.ts`**: Typed `apiFetch` with Bearer auth, deduplicated `/auth/refresh` retry, and 2.5s cold-start banner subscription.
5. **Built `src/auth/AuthContext.tsx`, `src/components/Layout.tsx`, `src/components/StateViews.tsx`, and `src/styles/global.css`**: Mobile-first responsive layout, protected routes, and reusable loading/empty/error states.
6. **Built pages & router** (`BrowsePage.tsx`, `ListingDetailPage.tsx`, `ListingFormPage.tsx`, `AuthPages.tsx`, `App.tsx`, `main.tsx`).
7. **Added tests** (`src/test/app.test.tsx`) and verified TypeScript compilation + Vite production build.

---

## 4. Key Code Walkthrough

### A. `frontend/src/api/client.ts` (Deduplicated Refresh & Cold-Start Timer)
```ts
    if (response.status === 401 && auth) {
      const nextToken = await tryRefreshAccessToken();
      if (nextToken) {
        finalHeaders.set("Authorization", `Bearer ${nextToken}`);
        response = await execute(finalHeaders);
      }
    }
```
- Notice `refreshPromise`: if two components mount at the same time and both get `401`, the second caller awaits the *same* in-flight refresh promise instead of sending a second `/auth/refresh` with the old token (which would trigger reuse detection!).

### B. `frontend/src/pages/BrowsePage.tsx` (Cursor Pagination with `useInfiniteQuery`)
```ts
  const listingsQuery = useInfiniteQuery({
    queryKey: ["listings", { q, categoryId, listingType }],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      marketplaceApi.listListings({ ..., cursor: pageParam, limit: 12 }),
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  });
```
- `getNextPageParam` tells React Query how to extract `next_cursor` from the previous page. When `next_cursor` is `null`, `hasNextPage` becomes `false` and the "Load more" button disappears.

---

## 5. Decisions and Trade-offs

1. **OpenAPI Type Generation (`openapi-typescript`) vs. Hand-Written Interfaces**
   - *Choice:* Generated `schema.d.ts` from FastAPI's OpenAPI JSON.
   - *Why:* Zero drift between Pydantic schemas and TypeScript types.
2. **Vanilla CSS with CSS Variables vs. Tailwind/UI Library**
   - *Choice:* Clean, lightweight mobile-first CSS (`global.css`).
   - *Why:* Zero build-tool complexity and easy to read for learning; can be swapped or extended anytime.
3. **`localStorage` for Tokens vs. `HttpOnly` Cookies (MVP)**
   - *Choice:* `localStorage` with short-lived (15 min) access tokens and rotating refresh tokens.
   - *Why:* Works cleanly across separate `localhost:5173` / `localhost:8000` and Vercel / Render domains without cross-site cookie `SameSite=None` headaches. Trade-off: XSS protection relies on React's automatic escaping and strict CSP (added in Stage 6).

---

## 6. How to Run and Test It Yourself

1. **Run frontend tests & production build:**
   ```powershell
   Push-Location frontend
   npm test
   npm run build
   Pop-Location
   ```
2. **Run full-stack locally (two terminals):**
   - Terminal 1 (Backend + Docker):
     ```powershell
     docker compose up -d
     Push-Location backend
     .\.venv\Scripts\alembic.exe upgrade head
     .\.venv\Scripts\uvicorn.exe app.main:app --reload
     Pop-Location
     ```
   - Terminal 2 (Frontend):
     ```powershell
     Copy-Item frontend\.env.example frontend\.env -ErrorAction SilentlyContinue
     Push-Location frontend
     npm run dev
     Pop-Location
     ```
   - Open http://localhost:5173 in your browser!

---

## 7. Common Mistakes and Debugging Tips

- **Mistake 1: CORS error in browser console.**
  - *Symptom:* `Access to fetch at 'http://localhost:8000/...' from origin 'http://localhost:5173' has been blocked by CORS policy.`
  - *Fix:* Verify `.env` has `CORS_ORIGINS=http://localhost:5173` and restart Uvicorn.
- **Mistake 2: `npm run gen:api` is stale after changing a FastAPI schema.**
  - *Fix:* Re-export `backend/openapi.json` and run `npm run gen:api` inside `frontend/`.

---

## 8. Check Your Understanding

1. Why does `tryRefreshAccessToken()` share a single `refreshPromise` across concurrent requests?
2. What happens in `BrowsePage` when `lastPage.next_cursor` is `null`?
3. Why does `ListingFormPage` send the image `PUT` directly to `presign.upload_url` instead of `POST`ing the file to FastAPI?
4. Why do we show a "server waking up" banner only after `2500ms` instead of immediately on every request?
5. What does `ProtectedRoute` do when `user` is `null`?

<details>
<summary>Answers</summary>

1. Because refresh tokens rotate on every use: if two parallel `401` responses both sent the same old refresh token, the second one would trigger reuse detection and revoke the whole session!
2. `getNextPageParam` returns `undefined`, so React Query sets `hasNextPage` to `false` and hides the "Load more" button.
3. Sending bytes directly to MinIO/R2 via a presigned URL keeps large uploads off FastAPI's memory/CPU on Render's free tier.
4. Normal warm requests finish in <300ms; waiting 2.5s avoids flashing a scary cold-start banner during normal browsing.
5. It redirects to `/login` while saving `location.pathname` in router `state` so the user is sent back to their intended page after logging in.

</details>

---

## 9. Resume / Interview Angle

> "I built a mobile-first React + TypeScript frontend for CampusMarket using Vite, React Router, and React Query, with TypeScript types auto-generated from FastAPI's OpenAPI schema. The API client implements deduplicated silent JWT refresh on `401`s, direct-to-S3 presigned image uploads, cursor-based infinite scrolling, and a cold-start detection banner tailored for free-tier cloud hosting."
