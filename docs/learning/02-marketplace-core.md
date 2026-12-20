# Stage 2: Marketplace Core

## 1. Goal

Stage 2 builds the **core marketplace engine** in FastAPI and PostgreSQL:
- Database tables for `categories`, `listings`, `listing_images`, and `favorites` (Alembic migration `0002_marketplace_core`), with composite B-tree, GIN full-text, and `pg_trgm` trigram indexes.
- A **single-function finite state machine** (`transition_listing_status`) governing all listing status changes and ownership checks.
- A **swappable `StorageProvider` interface** (`S3StorageProvider` for MinIO/R2 + `InMemoryStorageProvider` for tests) that issues expiring **presigned upload & download URLs** with strict MIME type and size validation.
- Listings CRUD, search + filters with **cursor-based pagination**, favorites, and **atomic reservations** using `SELECT ... FOR UPDATE`.
- Unit, API, negative-authorization, and **multi-threaded concurrency tests**.

**Why this matters:** A marketplace fails immediately if two buyers can reserve the same item, if a stranger can edit someone else's listing, if images bloat the database, or if pagination slows to a crawl as listings grow.

---

## 2. Concepts Explained

### Finite State Machine (FSM) in One Function
- A listing moves through strict states: `draft` → `active` → `reserved` → `sold` → `archived` (with `reserved` → `active` on cancellation, and `archived` → `draft` on reopen).
- Instead of scattering `if listing.status == ...` checks across five endpoints, we put **every allowed transition and actor check** in one pure function: `transition_listing_status(listing, target_status, actor)`.
- **Analogy:** Like a subway turnstile—you can only go from "locked" to "unlocked" with a valid ticket, and no endpoint can secretly teleport a `sold` item back to `active`.

### Database Transactions & Row Locks (`SELECT ... FOR UPDATE`)
- **Race condition:** If Buyer A and Buyer B click "Reserve" at the exact same millisecond, both requests could read `status == 'active'` and both think they won!
- **Row-level lock:** `SELECT ... FROM listings WHERE id = ... FOR UPDATE` tells PostgreSQL to lock that specific listing row inside the current transaction. Buyer B's query **waits** until Buyer A commits (or rolls back). When Buyer B's query unblocks, it reads the freshly committed `status == 'reserved'` and cleanly returns `409 Conflict`.
- **Analogy:** A single bathroom key on a hook—whoever grabs the key locks the door until they're done; the second person waits outside and then sees the room is occupied.

### Cursor-Based vs. Offset Pagination
- **Offset pagination (`OFFSET 1000 LIMIT 20`):** Postgres still has to scan and discard the first 1,000 rows, getting slower on deep pages. Worse, if a new listing is inserted while you're on page 1, page 2 shifts and shows duplicates!
- **Cursor pagination:** We sort by `(created_at DESC, id DESC)` and encode the last item's `(created_at, id)` into an opaque base64 `next_cursor`. The next page asks: *"give me 20 rows strictly older than `(cursor_dt, cursor_id)`"*. Using our B-tree index, this stays fast at any depth and never duplicates items.

### Presigned S3 URLs (Direct-to-Storage Uploads)
- **Never store images in Postgres** (especially with Neon's 1 GB limit!) and **don't proxy megabytes of image bytes through FastAPI** if you don't have to.
- Instead:
  1. The frontend asks FastAPI `POST /listings/{id}/images/presign` with `content_type` and `size_bytes`.
  2. FastAPI validates type (`jpeg`/`png`/`webp`) and size (`<= 5 MB`), then uses `boto3` + our S3 secret key to sign a temporary **presigned PUT URL** (expires in 10 minutes).
  3. The browser uploads the image **directly to MinIO/R2** using that URL, then calls `POST /listings/{id}/images` to save the `object_key` metadata in Postgres.

### PostgreSQL Indexes (B-tree, GIN Full-Text, `pg_trgm`)
- **Composite B-tree `(status, category_id, created_at)`:** Accelerates filtered browsing (`WHERE status = 'active' AND category_id = ... ORDER BY created_at DESC`).
- **GIN Full-Text (`to_tsvector`):** Tokenizes and stems words (`"calculators"` matches `"calculator"`) for fast keyword search.
- **`pg_trgm` GIN (`gin_trgm_ops`):** Splits titles into 3-letter trigrams so partial/typo queries (`"calc"`) match `"TI-84 Calculator"` fast.

---

## 3. Step-by-Step Log

1. **Added `boto3` & storage config** (`backend/pyproject.toml`, `app/core/config.py`): Configured S3 endpoint, bucket, 600s presign expiry, and 5 MB max upload limit.
2. **Created marketplace models & migration `0002_marketplace_core`** (`app/models/marketplace.py`, `alembic/versions/0002_marketplace_core.py`): Added `categories`, `listings`, `listing_images`, `favorites`, Postgres GIN/trigram indexes, and seeded 7 default campus categories.
3. **Implemented state machine** (`app/services/listing_state.py`): Single `transition_listing_status` function with `ALLOWED_TRANSITIONS` map and ownership/buyer rules.
4. **Implemented `StorageProvider` interface** (`app/services/storage.py`): `S3StorageProvider` (MinIO/R2) + `InMemoryStorageProvider` (tests) + MIME/size validation.
5. **Built schemas & API routes** (`app/schemas/marketplace.py`, `app/api/v1/categories.py`, `app/api/v1/listings.py`, `app/main.py`): Categories, Listings CRUD, search + filters + cursor pagination, presigned upload + confirm, favorites, and `SELECT ... FOR UPDATE` reservation.
6. **Wrote & ran tests** (`tests/test_listing_state.py`, `tests/test_listings.py`, `tests/test_reservation_concurrency.py`).

---

## 4. Key Code Walkthrough

### A. `backend/app/services/listing_state.py` (Central FSM)
```python
ALLOWED_TRANSITIONS: dict[ListingStatus, set[ListingStatus]] = {
    ListingStatus.DRAFT: {ListingStatus.ACTIVE, ListingStatus.ARCHIVED},
    ListingStatus.ACTIVE: {ListingStatus.RESERVED, ListingStatus.ARCHIVED},
    ListingStatus.RESERVED: {ListingStatus.ACTIVE, ListingStatus.SOLD, ListingStatus.ARCHIVED},
    ListingStatus.SOLD: {ListingStatus.ARCHIVED},
    ListingStatus.ARCHIVED: {ListingStatus.DRAFT},
}
```
- Every transition first checks `target in ALLOWED_TRANSITIONS[current]`, then enforces *who* can do it (e.g., seller cannot reserve their own listing; either seller or reserving buyer can cancel a reservation; only seller can mark `sold`).

### B. `backend/app/api/v1/listings.py` (Atomic Reservation)
```python
    listing = db.scalar(
        select(Listing)
        .options(selectinload(Listing.images))
        .where(Listing.id == listing_id)
        .with_for_update()
    )
```
- `.with_for_update()` emits `SELECT ... FOR UPDATE` in PostgreSQL, locking the row for the duration of the transaction until `db.commit()` or `db.rollback()`.

### C. `backend/app/api/v1/listings.py` (Cursor Pagination)
```python
    if cursor is not None:
        cursor_dt, cursor_id = _decode_cursor(cursor)
        stmt = stmt.where(
            or_(
                Listing.created_at < cursor_dt,
                and_(Listing.created_at == cursor_dt, Listing.id < cursor_id),
            )
        )
    stmt = stmt.order_by(Listing.created_at.desc(), Listing.id.desc()).limit(limit + 1)
```
- Using `(created_at, id)` as a tie-breaker guarantees deterministic ordering even when two listings share the exact same timestamp, and `limit + 1` tells us whether a `next_cursor` exists without running a separate `COUNT(*)` query.

---

## 5. Decisions and Trade-offs

1. **Single-function FSM (`transition_listing_status`) vs. Per-Endpoint Status Checks**
   - *Choice:* One central function.
   - *Why:* Impossible for one endpoint to forget a rule; easy to unit-test exhaustively.
2. **Presigned S3 PUT URLs vs. Multipart Upload Through FastAPI**
   - *Choice:* Presigned PUT URLs directly to MinIO/R2.
   - *Why:* Saves FastAPI RAM/bandwidth on Render's free tier and keeps image bytes completely out of Postgres.
3. **Cursor Pagination vs. Offset Pagination**
   - *Choice:* `(created_at, id)` keyset cursor.
   - *Why:* Constant-time performance on deep pages and no duplicate/skipped items when new listings are posted. Trade-off: you can't jump directly to "Page 7" by number (which infinite-scroll / "Load more" marketplaces don't need).

---

## 6. How to Run and Test It Yourself

1. **Run the full backend test suite:**
   ```powershell
   Push-Location backend
   .\.venv\Scripts\pytest.exe
   Pop-Location
   ```
2. **Apply migration `0002` to Docker Postgres and inspect seeded categories:**
   ```powershell
   docker compose up -d
   Push-Location backend
   .\.venv\Scripts\alembic.exe upgrade head
   .\.venv\Scripts\uvicorn.exe app.main:app --reload
   Pop-Location
   ```
   - Visit http://127.0.0.1:8000/docs and try `GET /api/v1/categories`!

---

## 7. Common Mistakes and Debugging Tips

- **Mistake 1: Running `alembic upgrade head` before `docker compose up -d` finishes booting Postgres.**
  - *Fix:* Wait until `docker compose ps` shows `campus_market_postgres` as `healthy`.
- **Mistake 2: `Object key does not belong to this listing` on `POST /listings/{id}/images`.**
  - *Why:* We enforce `object_key.startswith(f"listings/{listing.id}/")` so a user can't attach someone else's S3 object key to their listing.
- **Mistake 3: Forgetting `expire_in` / `ContentType` match on presigned PUT.**
  - *Why:* S3 signatures include `ContentType`. When the browser uploads to `upload_url`, it must send the exact same `Content-Type` header it passed to `/images/presign`.

---

## 8. Check Your Understanding

1. Why do we use `SELECT ... FOR UPDATE` on `/reserve` instead of a normal `SELECT` followed by `UPDATE`?
2. Why does `list_listings` fetch `limit + 1` rows?
3. What happens if a seller tries to call `POST /listings/{id}/reserve` on their own listing?
4. Why do we store `price_cents` as an integer (`2500` for \$25.00) instead of a `float`?
5. Why does `S3StorageProvider` set `connect_timeout=3, read_timeout=5` on the `boto3` client?

<details>
<summary>Answers</summary>

1. Without `FOR UPDATE`, two concurrent transactions can both read `status == 'active'` before either commits, causing a double-reservation. `FOR UPDATE` serializes access to that row.
2. Fetching one extra row lets us know whether another page exists (`has_more = len(rows) > limit`) without running an expensive `SELECT COUNT(*)` query.
3. `transition_listing_status` raises `ListingPermissionError` (`403 Forbidden`), blocking sellers from reserving their own items.
4. Floating-point numbers have binary rounding errors (e.g., `0.1 + 0.2 = 0.30000000000000004`); storing integer cents guarantees exact arithmetic.
5. External calls must always have timeouts so a hung storage endpoint cannot tie up FastAPI worker threads indefinitely.

</details>

---

## 9. Resume / Interview Angle

> "I engineered the core marketplace backend in FastAPI and PostgreSQL with a centralized finite state machine for listing lifecycles, keyset cursor-based pagination, and S3-compatible presigned image uploads (MinIO/Cloudflare R2). To prevent race conditions during concurrent reservations, I used row-level pessimistic locking (`SELECT ... FOR UPDATE`) inside database transactions and verified it with a multi-threaded contention test. Search combines composite B-tree filtering with PostgreSQL GIN full-text and `pg_trgm` trigram indexes."
