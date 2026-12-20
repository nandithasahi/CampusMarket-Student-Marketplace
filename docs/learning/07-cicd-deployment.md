# Stage 7: CI/CD and Deployment

## 1. Goal

Stage 7 automates quality checks and prepares **staging and production** deployment across our free-tier cloud stack:
- **GitHub Actions CI** (`.github/workflows/ci.yml`): runs backend tests (80%+ coverage gate), offline AI evals, **real PostgreSQL + `pgvector` Alembic migration checks** (`upgrade -> downgrade -> upgrade`), and frontend tests + production build on every push/PR.
- **Production Dockerfile** (`backend/Dockerfile` + `.dockerignore`): runs `alembic upgrade head` then `uvicorn` bound to `$PORT`.
- **Render Blueprint** (`render.yaml`): defines `campus-market-api-staging` and `campus-market-api-prod` free web services with `/health` check and secret placeholders (`sync: false`).
- **Vercel Config** (`frontend/vercel.json`): SPA rewrite rule + security headers.
- **`BrevoEmailProvider`** (`backend/app/services/email.py` + `tests/test_email_brevo.py`): swaps Mailpit SMTP for Brevo's HTTP API via `EMAIL_PROVIDER=brevo`.

**Why this matters:** CI catches broken tests, type errors, and bad migrations *before* code hits `main`. And having staging separate from production lets you verify real cloud env vars, CORS, R2 uploads, and Brevo emails safely before students see changes.

---

## 2. Concepts Explained

### CI vs. CD
- **CI (Continuous Integration):** Automatically building and testing every commit/PR in a clean Linux VM (`ubuntu-latest`) so "it worked on my laptop" never breaks `main`.
- **CD (Continuous Deployment):** Automatically deploying passing commits from `main` to Render (backend) and Vercel (frontend).

### SPA Rewrite Rule (`vercel.json`)
- React Router handles routes like `/listings/abc-123` *inside the browser*.
- If a user refreshes that URL, the browser asks Vercel's CDN for a file named `/listings/abc-123`—which doesn't exist!
- `{"source": "/(.*)", "destination": "/index.html"}` tells Vercel to serve `index.html` for all paths so React Router takes over cleanly.

### Safe Migration Rollbacks (`expand/contract`)
- Code deploys on Render/Vercel roll back in 1 click.
- **Database rollbacks are trickier:** If you drop a column in a migration and roll back the old app, it crashes!
- That's why our CI tests `alembic upgrade head -> downgrade base -> upgrade head`, and why in production you prefer **expand/contract**: add new nullable columns first, deploy code that writes both, and only remove old columns in a later release.

---

## 3. Step-by-Step Log

1. **Created `.github/workflows/ci.yml`**: Three parallel CI jobs (Backend + coverage gate + AI eval, Postgres+pgvector Alembic migration check, Frontend Vitest + Vite build).
2. **Created `backend/Dockerfile` & `.dockerignore`**: Slim Python 3.13 container running Alembic migrations on startup.
3. **Created `render.yaml` & `frontend/vercel.json`**: Staging/prod Blueprint and SPA rewrites/headers.
4. **Added `BrevoEmailProvider`** (`app/core/config.py`, `app/services/email.py`, `tests/test_email_brevo.py`): HTTP API email provider for Brevo (300/day free tier).

---

## 4. Key Code Walkthrough

### A. `.github/workflows/ci.yml` (Coverage Gate & Postgres Service)
```yaml
      - name: Run pytest with coverage gate (80%+)
        run: pytest --cov=app --cov-fail-under=80
```
- `--cov-fail-under=80` fails the PR check automatically if test coverage ever slips below our engineering rule of 80%.

### B. `backend/Dockerfile` (Startup Command)
```dockerfile
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
```
- Notice `0.0.0.0` (not `127.0.0.1`): inside a container, binding to `127.0.0.1` rejects traffic from outside the container!
- `${PORT:-8000}` respects Render's injected `PORT` env var while defaulting to `8000` locally.

---

## 5. Free-Tier Deployment Checklist (Staging → Production)

1. **Neon (Postgres):** Create two branches/databases (`staging` and `prod`). Run `CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm;` in Neon SQL Editor.
2. **Cloudflare R2:** Create buckets `campus-market-staging` and `campus-market-prod`. Create S3 API tokens and configure bucket CORS to allow `PUT` from your Vercel domain.
3. **Brevo:** Verify your sender email and copy the API key (`BREVO_API_KEY`).
4. **Render:** Connect the GitHub repo → Blueprint deploy using `render.yaml` → fill in `sync: false` secrets (`DATABASE_URL`, `CORS_ORIGINS`, `S3_*`, `BREVO_API_KEY`, `EMAIL_FROM`, `FRONTEND_BASE_URL`).
5. **Vercel:** Import `frontend/` as the root directory, set `VITE_API_BASE_URL` to your Render API URL, and deploy.

---

## 6. Rollback Practice Drill

Practice this on **staging** before launch:
1. **Frontend (Vercel):** Open Deployments → click the previous green deployment → **Instant Rollback**.
2. **Backend (Render):** Open Service → Events/Deploys → click **Rollback to this deploy** on the last healthy commit.
3. **Database (Alembic, only if a bad migration must be reversed):**
   ```powershell
   Push-Location backend
   .\.venv\Scripts\alembic.exe downgrade -1
   Pop-Location
   ```
   *(Always run `infra/scripts/backup_restore.ps1` before rolling back a production database migration!)*

---

## 7. Common Mistakes and Debugging Tips

- **Mistake 1: Binding Uvicorn to `127.0.0.1` inside Docker.**
  - *Symptom:* Render health check fails with connection refused.
  - *Fix:* Always bind `--host 0.0.0.0 --port ${PORT:-8000}`.
- **Mistake 2: `404 Not Found` when refreshing `/listings/123` on Vercel.**
  - *Fix:* Ensure `frontend/vercel.json` is committed in the Vercel project root (`frontend/`).
- **Mistake 3: Forgetting R2 CORS rules for presigned `PUT`.**
  - *Symptom:* Photo upload fails in browser even though `/images/presign` returned `200`.
  - *Fix:* Add your Vercel origin to the R2 bucket's CORS policy allowing `PUT` and `Content-Type` header.

---

## 8. Check Your Understanding

1. Why does CI spin up a real `pgvector/pgvector:pg16` service container to test Alembic migrations even though unit tests run on SQLite?
2. Why does `frontend/vercel.json` rewrite `/(.*)` to `/index.html`?
3. Why must Uvicorn listen on `0.0.0.0` instead of `127.0.0.1` inside Docker?
4. What does `sync: false` mean in `render.yaml`?
5. Why should you prefer `expand/contract` migrations over dropping a column immediately?

<details>
<summary>Answers</summary>

1. Because SQLite doesn't support PostgreSQL-only features like `vector(384)`, HNSW indexes, GIN full-text indexes, or `pg_trgm`—testing against real Postgres catches SQL syntax errors before deployment.
2. So deep links like `/listings/123` serve the React app on page refresh instead of returning a static 404 from Vercel.
3. `127.0.0.1` only accepts connections from inside the same container; `0.0.0.0` accepts incoming traffic routed by Render/Docker.
4. It marks a secret environment variable that must be entered manually in the Render dashboard and never committed to Git.
5. So rolling back the application code to the previous release won't crash on a missing database column.

</details>

---

## 9. Resume / Interview Angle

> "I built a three-job GitHub Actions CI pipeline enforcing an 80%+ backend coverage gate, automated AI evals, real PostgreSQL + `pgvector` Alembic migration verification (`upgrade/downgrade/upgrade`), and frontend TypeScript/Vitest checks. I containerized the FastAPI backend with a slim Docker image and defined staging/production blueprints for Render, Vercel (with SPA rewrites and security headers), Neon, Cloudflare R2, and Brevo."
