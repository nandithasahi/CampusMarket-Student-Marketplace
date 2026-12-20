# Stage 4: Chat, Reviews, and Moderation

## 1. Goal

Stage 4 adds **real-time buyer-seller communication, post-sale trust, and moderation**:
- Database tables for `conversations` (unique per `(listing_id, buyer_id)`), `messages` (indexed on `(conversation_id, created_at)`), `reviews`, `reports`, and `audit_log` (Alembic migration `0003_chat_reviews_moderation`).
- Real-time **WebSocket chat** (`/api/v1/ws/conversations/{id}`) + cursor-paginated REST history and **rate limiting** (30 messages/minute).
- **Post-sale reviews** (only participants of a `sold` listing, one review per transaction).
- **Reporting & Admin Moderation** with `require_admin` RBAC and immutable `audit_log` entries.
- Frontend **ChatPage**, **AdminPage**, and Review/Report/Message controls on `ListingDetailPage`.

**Why this matters:** A student marketplace needs safe, fast coordination before a meetup, reputation after a sale, and an admin safety valve when spam or bad actors appear.

---

## 2. Concepts Explained

### WebSockets vs. HTTP Polling
- **HTTP** is request/response: the client asks, the server answers, and the connection closes. To see new chat messages with HTTP alone, the browser would have to poll `GET /messages` every 2 seconds (wasting bandwidth and battery).
- **WebSockets (`ws://` / `wss://`)** upgrade one HTTP connection into a **persistent, two-way (full-duplex) pipe**. When Buyer A sends a message, our `ConnectionManager` immediately pushes it to Seller B's open socket in milliseconds.
- **Analogy:** HTTP is sending letters back and forth; a WebSocket is an open phone call.

### Role-Based Access Control (RBAC)
- Every user has a `role` (`"student"` or `"admin"`).
- `require_admin` is a FastAPI dependency that wraps `get_current_user` and raises `403 Forbidden` if `current_user.role != "admin"`. Every admin route declares `Depends(require_admin)`, so no route can accidentally forget the check.

### Immutable Audit Log
- When an admin resolves a report, archives a listing, or deactivates a user, we insert a row into `audit_log` (`actor_id`, `action`, `target_type`, `target_id`, `details`, `created_at`).
- We never update or delete `audit_log` rows—creating a permanent paper trail of who moderated what and when.

---

## 3. Step-by-Step Log

1. **Created social/moderation models & migration `0003`** (`app/models/social.py`, `alembic/versions/0003_chat_reviews_moderation.py`): Added `Conversation`, `Message`, `Review`, `Report`, and `AuditLog` with unique constraints and `(conversation_id, created_at)` index.
2. **Created `ConnectionManager` & `require_admin`** (`app/services/ws_manager.py`, `app/api/deps.py`): Room-based WebSocket broadcasting and admin RBAC guard.
3. **Built Chat, Reviews & Moderation APIs** (`app/schemas/social.py`, `app/api/v1/chat.py`, `reviews.py`, `moderation.py`, `app/main.py`): REST + WebSocket chat with 30/min rate limiting, `sold`-only reviews, reports, and admin resolution + audit log.
4. **Added Stage 4 backend tests** (`tests/test_chat.py`, `tests/test_reviews_moderation.py`): 25 total tests passing, 91% coverage.
5. **Updated Frontend** (`ChatPage.tsx`, `AdminPage.tsx`, `ListingDetailPage.tsx`, `Layout.tsx`, `App.tsx`, regenerated `schema.d.ts`).

---

## 4. Key Code Walkthrough

### A. `backend/app/api/v1/chat.py` (WebSocket Auth & Broadcast)
```python
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(str(payload["sub"]))
    except (jwt.PyJWTError, ValueError):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
```
- Browsers cannot set custom `Authorization` headers on `new WebSocket(...)`, so we pass the short-lived JWT in `?token=...`, verify it *and* verify the user is `buyer_id` or `seller_id` before calling `ws_manager.connect(...)`.

### B. `backend/app/api/v1/moderation.py` (Atomic Resolve + Audit Log)
```python
    audit = AuditLog(
        actor_id=admin.id,
        action=",".join(actions_taken),
        target_type=report.target_type,
        target_id=report.target_id,
        details=f"Report {report.id}: {report.resolution_note or 'no note'}",
    )
    db.add(audit)
    db.commit()
```
- Updating the report, archiving the listing, and inserting the `AuditLog` happen in **one database transaction**—so you can never have a moderation action without its audit record.

---

## 5. Decisions and Trade-offs

1. **In-Memory `ConnectionManager` vs. Redis Pub/Sub for WebSockets**
   - *Choice:* In-memory `ConnectionManager` keyed by `conversation_id`.
   - *Why:* Fits Render's single free web instance with zero extra services. Trade-off: if you later scale to multiple backend instances, you'd swap `ConnectionManager` to broadcast via Redis Pub/Sub.
2. **JWT in WebSocket Query String (`?token=...`) vs. First-Message Auth**
   - *Choice:* Short-lived (15 min) JWT in query string for simplicity in Stage 4; note in Stage 6/production to avoid logging full query strings in access logs.

---

## 6. How to Run and Test It Yourself

1. **Run all 25 backend tests:**
   ```powershell
   Push-Location backend
   .\.venv\Scripts\pytest.exe
   Pop-Location
   ```
2. **Run frontend tests & build:**
   ```powershell
   Push-Location frontend
   npm test
   npm run build
   Pop-Location
   ```
3. **Apply migration `0003` to Docker Postgres:**
   ```powershell
   Push-Location backend
   .\.venv\Scripts\alembic.exe upgrade head
   Pop-Location
   ```

---

## 7. Common Mistakes and Debugging Tips

- **Mistake 1: WebSocket closes immediately with code `1008`.**
  - *Why:* Either the JWT expired (>15 min) or the user is not the `buyer_id`/`seller_id` of that conversation.
- **Mistake 2: `400 Reviews can only be submitted for sold listings`.**
  - *Why:* The seller must mark the reserved listing as `sold` before either party can submit a review.

---

## 8. Check Your Understanding

1. Why does `conversations` have a `UNIQUE (listing_id, buyer_id)` constraint?
2. Why do we rate-limit chat messages on *both* the REST `POST` endpoint and the WebSocket handler?
3. Why does `reviews` enforce `listing.status == "sold"`?
4. What HTTP status code does `require_admin` return when a regular student calls `/api/v1/admin/reports`?
5. Why should `AuditLog` insertion happen in the same `db.commit()` as archiving the reported listing?

<details>
<summary>Answers</summary>

1. So a buyer and seller always share one continuous thread per listing instead of creating duplicate chat rooms every time they click "Message Seller".
2. Otherwise a spammer could bypass the REST rate limiter by flooding messages over an open WebSocket connection.
3. To prevent fake/drive-by reviews from users who never actually completed a transaction on that listing.
4. `403 Forbidden` (the user is authenticated, but lacks the `admin` role).
5. Atomicity: either both the moderation action and its audit trail succeed together, or neither is persisted.

</details>

---

## 9. Resume / Interview Angle

> "I implemented real-time buyer-seller messaging in FastAPI using JWT-authenticated WebSockets paired with cursor-paginated REST history and sliding-window rate limiting. I also built post-sale transaction reviews enforced at the database and API layers, user reporting, and an admin moderation queue backed by role-based access control (`require_admin`) and an immutable `audit_log`."
