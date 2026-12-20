# CampusMarket

A production-quality student marketplace where college students **buy, sell, and lend** items safely using verified college emails.

> **Status:** All Stages 0–8 Complete (see [docs/progress.md](docs/progress.md) and [docs/learning/](docs/learning/))

## Architecture

```mermaid
flowchart LR
    Browser["React + TypeScript (Vite)<br/>Vercel (Free)"] -->|HTTPS / WSS| API["FastAPI Backend<br/>Render (Free Web Service)"]
    Browser -->|Presigned PUT / GET| Storage["Object Storage<br/>MinIO (local) / Cloudflare R2 (prod)"]
    API -->|SQLAlchemy 2.x / Alembic| DB["PostgreSQL 16 + pgvector + pg_trgm<br/>Docker (local) / Neon (prod)"]
    API -->|EmailProvider| Email["Mailpit SMTP (local)<br/>Brevo HTTP API (prod)"]
    API -->|LLMProvider optional| LLM["Disabled / Gemini / Ollama<br/>(Public listing data ONLY)"]
    API -->|Presign URLs| Storage
```

## Stack Summary

| Layer | Local Development | Production (Free Tier) |
| --- | --- | --- |
| Frontend | React 18, TypeScript, Vite, React Router, React Query | Vercel |
| Backend | FastAPI, SQLAlchemy 2.x, Alembic, pytest | Render (Docker) |
| Database | PostgreSQL 16 + `pgvector` + `pg_trgm` (Docker) | Neon (1 GB free) |
| Images | MinIO (S3-compatible) | Cloudflare R2 |
| Email | Mailpit (SMTP + Web UI) | Brevo (300 emails/day) |
| AI (optional) | Disabled (`LLM_PROVIDER=none`) or Ollama | Gemini (public listing data only) |
| CI/CD | Local `pytest` / `vitest` | GitHub Actions |

## Key Engineering Highlights

- **Security:** Argon2id password hashing, 15-min JWT access tokens + rotating opaque refresh tokens with family reuse detection, sliding-window rate limiting on login & chat, CORS locked to frontend origin, defensive HTTP security headers, presigned URL expiration & MIME/size checks.
- **Data Integrity:** Centralized listing finite state machine (`transition_listing_status`), row-level `SELECT ... FOR UPDATE` reservation lock (concurrency-tested), keyset cursor pagination, `Idempotency-Key` support on listing creation.
- **Realtime & Moderation:** JWT-authenticated WebSocket chat + REST history, `sold`-only post-sale reviews, user reports, `require_admin` RBAC, and transactional immutable `audit_log`.
- **AI Safety & Fallbacks:** Swappable `LLMProvider` and `EmbeddingProvider` interfaces (`all-MiniLM-L6-v2` + `pgvector` HNSW index) with strict timeouts, deterministic non-AI fallbacks, an offline eval harness, and a privacy boundary excluding private chats from external LLMs.
- **Free-Tier Resilience:** Images live only in object storage (never Postgres), cold-start *"Waking up server..."* UI banner, zero extra paid services.

## Repository Structure

```text
campus_market/
├── backend/              # FastAPI app, Alembic migrations, pytest suite, evals, Dockerfile
├── frontend/             # React + TypeScript (Vite), OpenAPI types, Vitest, Playwright spec
├── infra/                # Postgres init.sql and backup/restore drill scripts
├── docs/
│   ├── learning/         # Stage-by-stage learning guides (00 through 08)
│   ├── decisions.md      # Architecture Decision Records (ADRs)
│   ├── glossary.md       # Plain-English web & systems glossary
│   ├── progress.md       # Stage checklist
│   └── runbook.md        # Day-2 operations & incident runbook
├── .github/workflows/    # GitHub Actions CI (backend, Postgres migrations, frontend)
├── docker-compose.yml    # Local Postgres+pgvector, MinIO, Mailpit
├── render.yaml           # Render staging/prod Blueprint
└── .env.example          # Environment variable template
```

## Quick Start (Local)

1. **Copy env templates and start infrastructure:**
   ```powershell
   Copy-Item .env.example .env
   Copy-Item frontend\.env.example frontend\.env
   docker compose up -d
   ```
2. **Backend (Terminal 1):**
   ```powershell
   Push-Location backend
   .\.venv\Scripts\alembic.exe upgrade head
   .\.venv\Scripts\uvicorn.exe app.main:app --reload
   Pop-Location
   ```
   - API Docs: http://127.0.0.1:8000/docs
   - Health: http://127.0.0.1:8000/health
   - Metrics: http://127.0.0.1:8000/metrics
3. **Frontend (Terminal 2):**
   ```powershell
   Push-Location frontend
   npm run dev
   Pop-Location
   ```
   - App: http://localhost:5173
   - MinIO Console: http://localhost:9001 (`minioadmin` / `minioadmin`)
   - Mailpit Inbox: http://localhost:8025

## Running Tests & Evals

```powershell
# Backend tests (coverage gate: 80%+)
Push-Location backend; .\.venv\Scripts\pytest.exe; Pop-Location

# Offline AI eval harness
Push-Location backend; .\.venv\Scripts\python.exe evals\run_eval.py; Pop-Location

# Frontend unit tests & production build
Push-Location frontend; npm test; npm run build; Pop-Location
```

## Learning Notes

- [00 — Setup](docs/learning/00-setup.md)
- [01 — Foundation & Auth](docs/learning/01-foundation-auth.md)
- [02 — Marketplace Core](docs/learning/02-marketplace-core.md)
- [03 — Frontend](docs/learning/03-frontend.md)
- [04 — Chat, Reviews & Moderation](docs/learning/04-chat-reviews-moderation.md)
- [05 — AI Features](docs/learning/05-ai-features.md)
- [06 — Hardening](docs/learning/06-hardening.md)
- [07 — CI/CD & Deployment](docs/learning/07-cicd-deployment.md)
- [08 — Launch Notes](docs/learning/08-launch-notes.md)
