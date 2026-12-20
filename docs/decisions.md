# Architecture Decision Records (ADRs)

A running log of key technical decisions, alternatives considered, and trade-offs.

---

## ADR-001: Monorepo Structure (`backend/`, `frontend/`, `infra/`, `docs/`)
- **Stage:** 0 (Repo Setup)
- **Decision:** Keep backend, frontend, infrastructure, and documentation in a single repository.
- **Alternatives:** Separate repositories for frontend and backend.
- **Why:** Simplifies cross-stack changes, keeps `docker-compose.yml` in one place, and makes generating the TypeScript API client from FastAPI's OpenAPI schema straightforward (Stage 3).
- **Trade-off:** CI/CD (Stage 7) should filter or separate jobs so backend changes don't unnecessarily rebuild the frontend and vice versa.

## ADR-002: Local Emulators (MinIO + Mailpit) via Docker Compose
- **Stage:** 0 (Repo Setup)
- **Decision:** Run PostgreSQL (`pgvector/pgvector:pg16`), MinIO, and Mailpit locally in Docker Compose rather than connecting to cloud dev instances.
- **Alternatives:** Using Neon/R2/Brevo free tiers directly during local development.
- **Why:** Works offline, avoids burning Brevo's 300 emails/day limit, keeps test uploads out of production/staging R2 buckets, and avoids Neon's cold-start latency during tight dev/test loops.
- **Trade-off:** Requires Docker Desktop locally (~300–500 MB RAM).

## ADR-003: Environment Variable Separation (`.env` ignored, `.env.example` committed)
- **Stage:** 0 (Repo Setup)
- **Decision:** Store all configuration and secrets in environment variables loaded from `.env` locally, with `.env.example` committed as documentation.
- **Alternatives:** Config files checked into Git (e.g. `config.dev.yaml`).
- **Why:** Prevents accidental secret leaks, follows Twelve-Factor App principles, and maps cleanly to Render/Vercel environment variable dashboards in production.

## ADR-004: Short-Lived JWT Access Tokens + Rotating DB Refresh Tokens
- **Stage:** 1 (Foundation & Auth)
- **Decision:** Issue 15-minute signed JWT access tokens paired with 7-day opaque refresh tokens stored as SHA-256 hashes in `refresh_tokens` with `family_id` tracking.
- **Alternatives:** Long-lived stateless JWTs (cannot be revoked) or server-side sessions for every request (requires DB hit on every API call).
- **Why:** Combines fast stateless JWT verification on API routes with instant logout and refresh-token reuse detection.

## ADR-005: `EmailProvider` Interface (Mailpit SMTP locally, Brevo in prod)
- **Stage:** 1 (Foundation & Auth)
- **Decision:** Wrap email sending behind an abstract `EmailProvider` class with `SMTPEmailProvider` and `InMemoryEmailProvider`.
- **Alternatives:** Calling `smtplib` or Brevo SDK directly inside route handlers.
- **Why:** Keeps routes clean, lets tests inspect sent verification emails in memory without a running SMTP server, and makes swapping in Brevo (Stage 7) a one-class addition.

## ADR-006: Single-Function Listing State Machine & Pessimistic Locking (`FOR UPDATE`)
- **Stage:** 2 (Marketplace Core)
- **Decision:** Enforce all listing status transitions in `transition_listing_status()` and lock rows with `SELECT ... FOR UPDATE` during `/reserve`.
- **Alternatives:** Optimistic locking with a `version` column, or scattered `if` checks per endpoint.
- **Why:** Centralizing transitions prevents illegal state jumps, and `FOR UPDATE` guarantees only one buyer wins a concurrent reservation race.

## ADR-007: Keyset Cursor Pagination & Presigned S3 Uploads
- **Stage:** 2 (Marketplace Core)
- **Decision:** Use `(created_at, id)` cursor pagination and direct-to-S3 presigned PUT URLs (`StorageProvider` interface) with integer `price_cents`.
- **Alternatives:** `OFFSET/LIMIT` pagination, proxying image uploads through FastAPI, float prices.
- **Why:** Cursor pagination avoids deep-page slowdowns and duplicates; presigned URLs keep image bytes off FastAPI and out of Postgres (Neon 1 GB limit).

## ADR-008: OpenAPI TypeScript Codegen & React Query
- **Stage:** 3 (Frontend)
- **Decision:** Generate `src/api/schema.d.ts` from FastAPI's OpenAPI JSON using `openapi-typescript`, and manage server state with React Query (`useQuery` / `useInfiniteQuery` / `useMutation`).
- **Alternatives:** Hand-written TypeScript interfaces and `useEffect` + `useState` fetching.
- **Why:** Guarantees compile-time alignment with FastAPI schemas and provides built-in caching, deduplication, and cursor pagination.

## ADR-009: In-Memory WebSocket `ConnectionManager` & Atomic Audit Logging
- **Stage:** 4 (Chat, Reviews, Moderation)
- **Decision:** Manage WebSocket rooms in-process (`ws_manager`) and write `AuditLog` rows in the same SQLAlchemy transaction as admin moderation actions.
- **Alternatives:** Redis Pub/Sub for multi-worker WebSockets; async background audit logging.
- **Why:** Fits Render's single free web service without extra infra, and transactional audit logging guarantees no unlogged moderation actions.

## ADR-010: Swappable `LLMProvider` & `EmbeddingProvider` with Deterministic Fallbacks
- **Stage:** 5 (AI Features)
- **Decision:** Abstract Gemini/Ollama behind `LLMProvider` (using `httpx` with strict timeouts) and `all-MiniLM-L6-v2` behind an optional `EmbeddingProvider`, returning deterministic fallbacks when disabled or failing.
- **Alternatives:** Direct Gemini SDK calls inside routes; mandatory AI dependency.
- **Why:** Keeps the app fully usable with `LLM_PROVIDER=none`, avoids multi-GB PyTorch deps on free-tier hosting, and enforces a privacy boundary (public listing data only, never private chats).

## ADR-011: In-Memory Observability & Idempotency Store (Free-Tier Fit)
- **Stage:** 6 (Hardening)
- **Decision:** Implement thread-safe in-memory `RequestMetrics` (`/metrics`) and TTL `IdempotencyStore` (`Idempotency-Key` on `POST /listings`) alongside defensive HTTP security headers and `DELETE /api/v1/auth/me`.
- **Alternatives:** Dedicated Redis + Prometheus/Grafana stack.
- **Why:** Zero extra hosting cost on Render's single free web instance while still preventing duplicate writes and surfacing p95 latency.

## ADR-012: Multi-Job GitHub Actions CI & `BrevoEmailProvider`
- **Stage:** 7 (CI/CD & Deployment)
- **Decision:** Enforce an 80%+ pytest coverage gate and real `pgvector/pgvector:pg16` migration round-trip checks in GitHub Actions, deploy backend via Docker/Render (`render.yaml`) and frontend via Vercel (`vercel.json`), and add `BrevoEmailProvider` behind `EmailProvider`.
- **Alternatives:** Single monolithic CI job using only SQLite; SMTP-only Brevo integration.
- **Why:** Catches Postgres-specific migration bugs before merging, and Brevo's HTTP API is cleaner and less blocked than raw SMTP on cloud free tiers.







