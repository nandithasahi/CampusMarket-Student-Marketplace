# Stage 1: Foundation & Authentication

## 1. Goal

Stage 1 builds the **FastAPI backend skeleton, database layer, and full authentication system**:
- Application configuration (`Settings` from `.env`), structured JSON logging with `X-Request-ID`, CORS locked to our frontend origin, and a `/health` endpoint.
- SQLAlchemy 2.x models (`User`, `RefreshToken`) and an **Alembic** migration to create the tables cleanly in PostgreSQL.
- An `EmailProvider` interface with a local SMTP/Mailpit implementation and an in-memory test implementation.
- Complete auth endpoints: `register` (college-email check), `verify-email`, `login` (rate-limited), `refresh` (rotating refresh tokens + reuse detection), `logout`, and `me`.
- Automated `pytest` suite covering positive and negative cases with **92% coverage**.

**Why this matters:** Every marketplace action—posting a listing, chatting, leaving a review—depends on knowing *who* the user is and trusting that only verified college students can participate. Getting password hashing, token rotation, and migrations right upfront prevents painful security rewrites later.

---

## 2. Concepts Explained

### Argon2id Password Hashing (vs. SHA-256)
- **Never store plaintext passwords** and **never use fast hashes like SHA-256** for passwords. Fast hashes can be brute-forced at billions of guesses per second on a GPU.
- **Argon2id** (winner of the Password Hashing Competition) is deliberately **slow and memory-hard**, and automatically embeds a random **salt** (unique random bytes per user) so two users with the same password get completely different hashes.
- **Analogy:** SHA-256 is a paper lock you can pick in microseconds; Argon2id is a heavy vault door that forces an attacker to spend real time and RAM per guess.

### Short-Lived JWT Access Tokens + Rotating Refresh Tokens
- **JWT (JSON Web Token) Access Token (15 min):** A signed, self-contained JSON payload (`sub`, `role`, `exp`). Any route can verify it *without* a database query just by checking the signature with `JWT_SECRET_KEY`. Because it's stateless, you can't easily revoke it mid-flight—so we keep its lifetime short (15 minutes).
- **Opaque Refresh Token (7 days, stored as SHA-256 hash in DB):** Used *only* at `POST /auth/refresh` to get a new access token. When used, it is **rotated**: the old refresh token is marked `revoked_at`, and a brand-new refresh token is issued in the same `family_id`.
- **Reuse Detection:** If an attacker steals a refresh token and uses it *after* the legitimate user already rotated it (or vice versa), our server sees a revoked token being presented again and **immediately revokes the entire `family_id`**, forcing a clean re-login.
- **Analogy:** The JWT is a 15-minute visitor wristband; the refresh token is a one-time-use ticket at the front desk that gets torn in half and replaced with a fresh ticket every time you renew your wristband.

### SQLAlchemy 2.x & Alembic Migrations
- **SQLAlchemy 2.x ORM** maps Python classes (`User`, `RefreshToken`) to PostgreSQL tables using `Mapped[...]` type annotations.
- **Alembic** is version control for your database schema. Instead of manually running `CREATE TABLE` in pgAdmin, migrations (`0001_stage1_auth`) record every schema change in Python so dev, staging, and production databases stay identical.

### FastAPI Dependency Injection (`Depends`)
- Instead of opening a DB session or decoding a JWT inside every route function, you write small reusable dependencies (`get_db`, `get_current_user`, `get_email_service`) and declare them with `Depends(...)`.
- Bonus: in `pytest`, `app.dependency_overrides` lets us swap Postgres for an in-memory SQLite DB and swap SMTP for `InMemoryEmailProvider` without changing a single line of route code.

### CORS (Cross-Origin Resource Sharing)
- Browsers block JavaScript on `http://localhost:5173` (our future React app) from reading responses from `http://localhost:8000` (our API) unless the API explicitly sends `Access-Control-Allow-Origin` headers.
- We lock `allow_origins` to `CORS_ORIGINS` from `.env` (never `"*"` with credentials).

### Sliding-Window Rate Limiting & Structured JSON Logs
- **Rate Limiting:** `SlidingWindowRateLimiter` tracks recent login timestamps per `(IP, email)` and returns `429 Too Many Requests` after 5 attempts in 60 seconds, slowing down credential-stuffing attacks.
- **Structured JSON Logs + `X-Request-ID`:** Every HTTP request gets a unique UUID (`request_id`) attached to both the response header and every log line emitted during that request, making debugging in production trivial.

---

## 3. Step-by-Step Log

1. **Created `backend/pyproject.toml` & virtualenv (`backend/.venv`)**: Declared FastAPI, SQLAlchemy 2.x, psycopg, Alembic, pydantic-settings, `pwdlib[argon2]`, `pyjwt`, and `pytest`/`pytest-cov`/`httpx`.
2. **Created `backend/app/core/config.py`**: Typed `Settings` class reading `.env` with `CORS_ORIGINS`, `DATABASE_URL`, JWT expiry, and allowed college email suffixes.
3. **Created `backend/app/core/logging.py`**: JSON log formatter pulling `request_id` from a `contextvars.ContextVar`.
4. **Created `backend/app/core/security.py`**: Argon2id password hashing, JWT creation/decoding, opaque token generation, and SHA-256 token hashing.
5. **Created `backend/app/core/rate_limit.py`**: Thread-safe sliding-window rate limiter raising HTTP 429.
6. **Created `backend/app/db/base.py` & `session.py`**: SQLAlchemy `Base`, engine with `pool_pre_ping=True`, and `get_db` generator.
7. **Created `backend/app/models/user.py` & `alembic/`**: `User` and `RefreshToken` models + initial Alembic migration `0001_stage1_auth`.
8. **Created `backend/app/services/email.py`**: `EmailProvider` interface, `SMTPEmailProvider` (Mailpit), and `InMemoryEmailProvider` (tests).
9. **Created `backend/app/schemas/auth.py`, `app/api/deps.py`, `app/api/v1/auth.py`, `app/main.py`**: Auth routes, `get_current_user`, CORS, request-ID middleware, and `/health`.
10. **Created `backend/tests/`** (`conftest.py`, `test_health.py`, `test_security.py`, `test_auth.py`) and ran `pytest` (12 passed, 92% coverage).

---

## 4. Key Code Walkthrough

### A. `backend/app/core/security.py` (Hashing & Tokens)
```python
_password_hash = PasswordHash((Argon2Hasher(),))

def hash_token(raw_token: str) -> str:
    """Return a SHA-256 hex digest for storing opaque tokens safely."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
```
- Notice the difference: **passwords** use `Argon2Hasher` (slow, salted), while **high-entropy random tokens** (refresh tokens, verification tokens) use `SHA-256` (`hash_token`) because 32 random bytes already have 256 bits of entropy—an attacker cannot brute-force them, and hashing them means even a database leak doesn't expose usable tokens.

### B. `backend/app/api/v1/auth.py` (Refresh Token Rotation & Reuse Detection)
```python
    if stored.revoked_at is not None:
        # Reuse of an already-rotated token indicates theft: revoke entire family.
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == stored.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token reuse detected. Please log in again.",
        )
```
- When `refresh_tokens` receives a valid token, it sets `stored.revoked_at = now` and creates a new token with the **same `family_id`**.
- If that old token is ever submitted *again*, the `if stored.revoked_at is not None` branch catches it and revokes every token in `family_id`.

### C. `backend/app/api/deps.py` (`get_current_user`)
```python
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(str(payload["sub"]))
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, ...)
```
- Extracts the `Authorization: Bearer <token>` header, verifies the JWT signature and expiry, parses the `sub` UUID, and loads the `User` from the database to confirm `is_active` is still `True`.

---

## 5. Decisions and Trade-offs

1. **Refresh Tokens in Database vs. Stateless Long-Lived JWTs**
   - *Choice:* Opaque refresh tokens stored hashed in Postgres + short-lived (15 min) JWT access tokens.
   - *Why:* Enables instant logout, refresh token rotation, and theft reuse detection, while keeping normal API calls fast with JWTs.
2. **SQLite In-Memory for Unit/API Tests vs. Requiring Postgres for Every Test**
   - *Choice:* SQLite in-memory in `conftest.py` for Stage 1 auth tests (while using portable `sa.Uuid` and Alembic for Postgres).
   - *Why:* Runs the full suite in ~2 seconds with zero external dependencies. In Stage 2 (when we use `SELECT ... FOR UPDATE`, `pg_trgm`, and GIN indexes), we will run Postgres-specific tests against Docker Postgres.
3. **In-Memory Sliding-Window Rate Limiter vs. Redis**
   - *Choice:* In-memory `SlidingWindowRateLimiter` behind a clean class.
   - *Why:* Fits Render's single free web service with \$0 extra infra. Trade-off: state resets on server restart and isn't shared across multiple workers.

---

## 6. How to Run and Test It Yourself

1. **Run the automated test suite & coverage report:**
   ```powershell
   Push-Location backend
   .\.venv\Scripts\pytest.exe
   Pop-Location
   ```
   *(Expected: `12 passed`, ~92% total coverage.)*

2. **Start Docker Compose (Postgres, MinIO, Mailpit) and run Alembic migrations:**
   ```powershell
   Copy-Item .env.example .env -ErrorAction SilentlyContinue
   docker compose up -d
   Push-Location backend
   .\.venv\Scripts\alembic.exe upgrade head
   .\.venv\Scripts\uvicorn.exe app.main:app --reload
   Pop-Location
   ```
   - Open http://127.0.0.1:8000/docs for interactive Swagger API docs!
   - Register a `.edu` user in Swagger, then open http://localhost:8025 (Mailpit) to see the verification email and copy the token.

---

## 7. Common Mistakes and Debugging Tips

- **Mistake 1: `Invalid or expired verification token` because of naive vs. aware datetimes.**
  - *Why:* SQLite strips timezone info (`tzinfo=None`), whereas `datetime.now(timezone.utc)` is timezone-aware. Comparing them directly raises `TypeError: can't compare offset-naive and offset-aware datetimes`.
  - *Fix:* Our `_as_utc()` helper normalizes naive datetimes to UTC before comparing.
- **Mistake 2: Running `alembic` from the repo root instead of `backend/`.**
  - *Symptom:* `FAILED: No config file 'alembic.ini' found`.
  - *Fix:* Always run `alembic` and `uvicorn` from inside `backend/`.
- **Mistake 3: Forgetting `Bearer ` prefix in Swagger's Authorize box or `curl`.**
  - *Fix:* FastAPI's `HTTPBearer` expects `Authorization: Bearer <access_token>`.

---

## 8. Check Your Understanding

1. Why do we hash passwords with Argon2id, but hash refresh tokens with SHA-256?
2. What is the difference between a `401 Unauthorized` and a `403 Forbidden` response in our `/login` endpoint?
3. Explain what happens if an attacker steals a refresh token and uses it *after* the real user already rotated it.
4. Why does `get_db()` use `yield` inside a `try ... finally: db.close()` block?
5. Why is `CORS` configured with an explicit `CORS_ORIGINS` list instead of `["*"]`?

<details>
<summary>Answers</summary>

1. Passwords have low entropy (humans pick memorable words), so they need a slow, memory-hard, salted hash (Argon2id) to resist brute force. Refresh tokens are 256-bit cryptographically random strings, so fast SHA-256 is sufficient to protect them at rest in the DB.
2. `401` means invalid credentials/authentication failed (wrong email or password). `403` means we know who you are, but you are not allowed to log in yet (e.g., email not verified or account deactivated).
3. The server detects that the presented refresh token already has `revoked_at` set, revokes all active tokens sharing that `family_id`, and returns `401`, locking out both the stolen token and its rotated sibling until the user logs in again.
4. FastAPI treats a `yield` dependency as a context manager: it hands the session to the route, and the `finally` block guarantees the DB connection is returned to the pool even if the route raises an exception.
5. Browsers forbid `allow_origins=["*"]` when `allow_credentials=True`, and locking CORS to your exact frontend domain prevents arbitrary third-party websites from making authenticated browser requests to your API.

</details>

---

## 9. Resume / Interview Angle

> "I built a production-grade authentication service in FastAPI and SQLAlchemy 2.x featuring Argon2id password hashing, college-domain email verification via a swappable `EmailProvider` interface, and short-lived JWT access tokens paired with rotating refresh tokens. To defend against token theft and brute-force attacks, I implemented refresh-token family reuse detection and sliding-window rate limiting on login. The service ships with Alembic migrations, structured JSON logging with `X-Request-ID` tracing, and a `pytest` suite achieving 92% coverage."
