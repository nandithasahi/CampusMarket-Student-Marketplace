# Stage 8: Launch Notes & Retrospective

## 1. Goal

Stage 8 wraps up **CampusMarket** with production launch documentation:
- Final [README.md](../../README.md) with Mermaid architecture diagram, local vs. cloud stack table, and quick-start commands.
- Day-2 operations [runbook.md](../runbook.md) covering health checks, `/metrics`, cold starts, R2 CORS, Brevo quota, LLM outages, and backup/rollback playbooks.
- Consolidated **measured numbers** and full-stack capstone review.

**Why this matters:** Real engineering projects aren't finished when tests pass—they're finished when another engineer can understand the architecture, run it locally, debug incidents at 2 AM, and roll back safely.

---

## 2. Measured Numbers (Recorded Locally)

| Check | Result |
| --- | --- |
| Backend `pytest` suite (Stages 1–7) | **34 passed** in 9.54s |
| Backend code coverage | **89%** (80%+ CI gate) |
| Offline AI eval (`evals/run_eval.py`) | Moderation accuracy: `1.0` (6/6), Price in-bounds: `1.0` (2/2) |
| Frontend `npm run build` | `tsc -b && vite build`, 0 errors, `96 modules transformed`, ~`260 kB` JS (`~82 kB` gzip) |
| Frontend `npm test` | Vitest unit tests passing (`src/test/app.test.tsx`) |
| Concurrency test (`SELECT ... FOR UPDATE`) | 2 simultaneous buyers → `[200, 409]` (exactly 1 winner) |

*(Tip: Run `backend/scripts/load_test.py` against your running local or staging server and record your measured `rps`, `p50_ms`, `p95_ms`, and `p99_ms` here!)*

---

## 3. Concepts Explained

### Documentation as Infrastructure
- An **architecture diagram** shows *where data flows* (notice images bypass Postgres completely and go Browser → MinIO/R2).
- A **runbook** turns tribal knowledge ("oh yeah, check R2 CORS if uploads fail") into a repeatable checklist.
- **ADRs (`docs/decisions.md`)** capture *why* choices were made so you don't re-argue them 6 months later.

---

## 4. Step-by-Step Log

1. Updated `README.md` with Mermaid architecture diagram, full stack comparison table, highlights, and quick-start guide.
2. Created `docs/runbook.md` with health checks and 5 incident playbooks.
3. Created `docs/learning/08-launch-notes.md` with measured numbers and capstone review.
4. Marked Stage 8 complete in `docs/progress.md`.

---

## 5. Key Code Walkthrough

*(Refer to the full walkthroughs in Stages 0–7 for each subsystem:)*
- Auth & token rotation: `backend/app/core/security.py`, `backend/app/api/v1/auth.py`
- State machine & row lock: `backend/app/services/listing_state.py`, `backend/app/api/v1/listings.py`
- OpenAPI client & cold-start banner: `frontend/src/api/client.ts`
- Real-time chat & audit log: `backend/app/api/v1/chat.py`, `backend/app/api/v1/moderation.py`
- AI interfaces & fallbacks: `backend/app/services/ai/llm.py`, `backend/app/services/ai/embeddings.py`
- CI pipeline & Docker: `.github/workflows/ci.yml`, `backend/Dockerfile`, `render.yaml`

---

## 6. Decisions and Trade-offs

All 12 Architecture Decision Records are logged in [docs/decisions.md](../decisions.md) (ADR-001 through ADR-012).

---

## 7. How to Run the Final Verification

```powershell
# 1. Backend tests + coverage
Push-Location backend; .\.venv\Scripts\pytest.exe; Pop-Location

# 2. Offline AI evals
Push-Location backend; .\.venv\Scripts\python.exe evals\run_eval.py; Pop-Location

# 3. Frontend unit tests + build
Push-Location frontend; npm test; npm run build; Pop-Location
```

---

## 8. Common Mistakes and Debugging Tips

- Never forget to update `.env` when switching between local emulators (`minio`/`mailpit`) and production (`r2`/`brevo`).
- Always verify `alembic upgrade head` on staging before promoting a release to production.

---

## 9. Capstone Check Your Understanding

1. Trace the complete lifecycle of a listing photo from the user's laptop to appearing on `BrowsePage`.
2. How does CampusMarket guarantee that two students clicking "Reserve" at the same millisecond can't both reserve the item?
3. What happens if Gemini goes down during peak traffic?
4. Why are private chat messages never sent to the free-tier Gemini API?
5. How does CI catch a Postgres-only bug before it breaks production?

<details>
<summary>Answers</summary>

1. Browser asks FastAPI `POST /listings/{id}/images/presign` → FastAPI validates MIME/size and returns an expiring presigned PUT URL → Browser `PUT`s bytes directly to MinIO/R2 → Browser calls `POST /listings/{id}/images` to save only the `object_key` metadata in Postgres → `BrowsePage` receives expiring presigned `GET` URLs.
2. `POST /listings/{id}/reserve` opens a transaction and selects the row with `SELECT ... FOR UPDATE`, serializing concurrent buyers so the second sees `status == 'reserved'` and gets `409 Conflict`.
3. `GeminiLLMProvider` hits its timeout, logs a warning, and returns the deterministic fallback (`used_fallback: true`) so listing creation, pricing, and moderation continue working.
4. Free-tier Gemini prompts may be used by Google to improve its models; excluding private chat messages protects student privacy.
5. The `postgres-migrations` job in `.github/workflows/ci.yml` boots a real `pgvector/pgvector:pg16` container and runs `alembic upgrade head -> downgrade base -> upgrade head`.

</details>

---

## 10. Resume / Interview Pitch (Whole Project)

> "I built **CampusMarket**, a full-stack student marketplace using FastAPI, React + TypeScript, PostgreSQL (`pgvector` + `pg_trgm`), MinIO/Cloudflare R2, and Mailpit/Brevo, architected for zero-cost cloud hosting. It features Argon2id auth with rotating refresh-token reuse detection, a centralized listing state machine with `SELECT ... FOR UPDATE` reservation locks, presigned S3 uploads, cursor pagination, JWT WebSocket chat, RBAC moderation with an immutable audit log, and optional Gemini/Ollama AI features with deterministic fallbacks and an eval harness. Every stage ships with automated tests (89%+ backend coverage), a 3-job GitHub Actions CI pipeline, Docker/Render/Vercel configs, and an operations runbook."
