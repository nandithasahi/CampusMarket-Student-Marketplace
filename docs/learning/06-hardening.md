# Stage 6: Hardening & Production Readiness

## 1. Goal

Stage 6 hardens CampusMarket for real users and flaky campus networks:
- **Security headers** on every HTTP response (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Content-Security-Policy`).
- **Lightweight observability** (`GET /metrics` returning request totals, 4xx/5xx counts, average and **p95 latency**).
- **Idempotency keys** (`Idempotency-Key` header on `POST /api/v1/listings`) to prevent duplicate listings on retried requests.
- **Privacy policy & account deletion** (`DELETE /api/v1/auth/me` + `PrivacyPage.tsx`).
- **Operational tooling**: repeatable Postgres backup/restore drill scripts (`infra/scripts/backup_restore.*`), an async load test (`backend/scripts/load_test.py`), and a Playwright E2E test spec (`frontend/e2e/marketplace.spec.ts`).

**Why this matters:** Shipping features is only half of engineering. Hardening protects users against common web attacks, prevents duplicate writes, verifies backups actually restore, and gives you measurable latency numbers.

---

## 2. Concepts Explained

### Defensive HTTP Security Headers
- `X-Content-Type-Options: nosniff` stops browsers from guessing file MIME types.
- `X-Frame-Options: DENY` & `frame-ancestors 'none'` prevent **clickjacking** (embedding your site inside a hidden iframe).
- `Referrer-Policy: strict-origin-when-cross-origin` prevents leaking full URLs (like tokens in query params) to external sites.
- `Permissions-Policy` disables unneeded browser sensors (geolocation, camera, mic) by default.

### Idempotency Keys
- On flaky Wi-Fi, a student clicks "Publish", the request succeeds on the server, the response drops, and the client retries—creating two duplicate listings.
- With an `Idempotency-Key` header, the server caches the first response under `(user_id, key)`. Any retry returns the **exact same listing** instead of inserting a duplicate.

### p95 / p99 Latency (Why Averages Lie)
- If 95 requests take `20ms` and 5 take `2000ms`, the average looks calm (`119ms`), while 1 in 20 users waits 2 full seconds.
- **p95 latency** is the time below which 95% of requests finish—much better for spotting real user pain.

### Backup & Restore Drills
- An untested backup is just hope. Our `backup_restore.ps1`/`.sh` script runs `pg_dump`, creates a *separate* `campus_market_restore_test` database, runs `psql` to restore, and verifies row counts without ever touching your real database.

---

## 3. Step-by-Step Log

1. **Added `metrics.py` & `idempotency.py`** (`backend/app/core/`): Thread-safe in-memory request/latency tracker and TTL idempotency cache.
2. **Added security headers & `/metrics`** (`backend/app/main.py`): Attached defensive headers in middleware and exposed `GET /metrics`.
3. **Added `Idempotency-Key` & `DELETE /api/v1/auth/me`** (`listings.py`, `auth.py`): Safe retries for listing creation and self-service account deletion.
4. **Added operational scripts & E2E spec** (`infra/scripts/backup_restore.*`, `backend/scripts/load_test.py`, `frontend/playwright.config.ts`, `frontend/e2e/marketplace.spec.ts`).
5. **Added `PrivacyPage.tsx` & footer link** (`Layout.tsx`, `App.tsx`).
6. **Added hardening tests** (`backend/tests/test_hardening.py`).

---

## 4. Key Code Walkthrough

### A. `backend/app/api/v1/listings.py` (Idempotency Check)
```python
    if idempotency_key:
        cached = idempotency_store.get(f"create_listing:{current_user.id}", idempotency_key)
        if cached is not None:
            return cached
```
- Scoped by `current_user.id` so User B can never retrieve User A's cached listing even if both pick the same key string.

### B. `backend/app/api/v1/auth.py` (Account Deletion)
```python
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == current_user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.delete(current_user)
    db.commit()
```
- Revokes tokens and cascades user deletion so subsequent requests with the old JWT immediately return `401`.

---

## 5. Decisions and Trade-offs

1. **In-Memory `/metrics` & `IdempotencyStore` vs. Redis/Prometheus**
   - *Choice:* Thread-safe in-memory structures for free-tier single-instance deployment.
   - *Trade-off:* Resets on restart; swap to Redis/Prometheus if scaling horizontally.
2. **Temp DB Restore Drill vs. Restoring Over Active DB**
   - *Choice:* Restore into `campus_market_restore_test`.
   - *Why:* Safe to run regularly without risking live data loss.

---

## 6. How to Run and Test It Yourself

1. **Run all backend tests (32 total):**
   ```powershell
   Push-Location backend
   .\.venv\Scripts\pytest.exe
   Pop-Location
   ```
2. **Run the load test (while Uvicorn is running):**
   ```powershell
   Push-Location backend
   .\.venv\Scripts\python.exe scripts\load_test.py --path /health --requests 100 --concurrency 10
   Pop-Location
   ```
3. **Run the Postgres backup & restore drill (while Docker Compose is up):**
   ```powershell
   .\infra\scripts\backup_restore.ps1
   ```
4. **Run Playwright E2E test (after installing browsers once):**
   ```powershell
   Push-Location frontend
   npm install -D @playwright/test
   npx playwright install chromium
   npx playwright test
   Pop-Location
   ```

---

## 7. Common Mistakes and Debugging Tips

- **Mistake 1: Sharing idempotency keys across users.**
  - *Fix:* Always namespace the store key by `user_id` (`create_listing:{user_id}`).
- **Mistake 2: Running `pg_restore` against your live database during testing.**
  - *Fix:* Always restore into a disposable database like `campus_market_restore_test`.

---

## 8. Check Your Understanding

1. What attack does `X-Frame-Options: DENY` prevent?
2. Why should an `Idempotency-Key` cache be scoped per user?
3. Why is **p95 latency** more informative than average latency?
4. Why does `backup_restore.ps1` create `campus_market_restore_test`?
5. What happens if a deleted user replays their still-unexpired JWT on `GET /api/v1/auth/me`?

<details>
<summary>Answers</summary>

1. Clickjacking (embedding the app in an invisible iframe to trick users into clicking unintended buttons).
2. Otherwise another user guessing the same key could receive someone else's cached response payload.
3. Averages hide slow tail outliers; p95 shows the worst-case latency experienced by 1 in 20 requests.
4. So you can verify the backup actually restores cleanly without overwriting or risking the primary database.
5. `get_current_user` fetches `db.get(User, user_id)`, gets `None`, and returns `401 Unauthorized`.

</details>

---

## 9. Resume / Interview Angle

> "I hardened CampusMarket for production by adding defensive HTTP security headers, request-level latency metrics (avg/p95) at `/metrics`, user-scoped `Idempotency-Key` deduplication on writes, and self-service account deletion. I also built automated PostgreSQL backup/restore drill scripts, an async `httpx` load-testing harness, and Playwright end-to-end test specs."
