# Stage 0: Repository & Local Infrastructure Setup

## 1. Goal

Stage 0 sets up the **foundation of the CampusMarket repository** before we write a single line of application code:
- A clean monorepo directory layout (`backend/`, `frontend/`, `infra/`, `docs/`).
- Git version control with `.gitignore` so secrets and build artifacts are never committed.
- A `.env.example` template documenting all configuration variables.
- A `docker-compose.yml` file that spins up our three local infrastructure dependencies in one command: **PostgreSQL 16 (with `pgvector` + `pg_trgm`)**, **MinIO** (local S3-compatible object storage), and **Mailpit** (local email testing inbox).

**Why this matters:** In real engineering teams, "works on my machine" is a classic time-waster. By defining databases, storage, and email in `docker-compose.yml` from day one, anyone (or any CI runner) can boot the exact same environment in seconds, and you can develop offline for \$0 without touching production cloud quotas.

---

## 2. Concepts Explained

### Monorepo vs. Polyrepo
- **Monorepo** = keeping backend, frontend, infra, and docs in **one Git repository**.
- **Polyrepo** = separate repositories for backend, frontend, etc.
- **Analogy:** A monorepo is like keeping your kitchen, pantry, and dining room in one house—walking between them is instant. For a solo or small-team full-stack project, a monorepo makes it trivial to generate the frontend's TypeScript API client directly from the backend's OpenAPI schema and keep changes in sync.

### Containers & Docker Compose
- A **container** packages a program and all its OS dependencies (e.g., Postgres 16 + the `pgvector` C extension) into an isolated unit that runs identically on Windows, macOS, and Linux.
- **Docker Compose** is an orchestrator for local multi-container apps: instead of typing three long `docker run ...` commands, you declare all services, ports, and volumes in `docker-compose.yml` and start them together with `docker compose up -d`.

### Named Volumes (Persistence)
- Containers are **ephemeral** (temporary) by default: if you delete a container, everything written inside its filesystem disappears.
- A **named volume** (`postgres_data`, `minio_data`) is a managed folder on your host machine that Docker attaches to the container's data directory. You can destroy and recreate the Postgres container and your database tables/rows survive.

### Healthchecks & `depends_on`
- Starting a container does **not** mean the server inside it is ready to accept connections (Postgres takes a couple of seconds to initialize).
- A **healthcheck** is a small probe command (`pg_isready` for Postgres, `mc ready local` for MinIO) that Docker runs every few seconds.
- `depends_on: condition: service_healthy` tells `minio-init` to wait until MinIO is actually ready before trying to create our image bucket.

### Environment Variables & `.env.example`
- **Twelve-Factor App rule:** Never hardcode passwords, API keys, or environment-specific URLs in source code. Read them from **environment variables**.
- `.env` holds your real local secrets and is **git-ignored** (never committed).
- `.env.example` holds placeholder/dev defaults and **is committed** so teammates know every variable the app expects.

### Local Emulators (MinIO & Mailpit)
- **MinIO** speaks the exact **Amazon S3 API** that Cloudflare R2 speaks in production. Our backend will use one S3 client; switching from local to production is just changing `S3_ENDPOINT_URL` and credentials.
- **Mailpit** runs a fake **SMTP** (Simple Mail Transfer Protocol) server on port `1025` and a web inbox on port `8025`. Every verification email our backend sends locally lands in Mailpit's web UI instead of spamming real email addresses or burning Brevo's 300/day free quota.

### PostgreSQL Extensions (`pgvector` & `pg_trgm`)
- Postgres supports plug-in extensions that add new data types and index types:
  - `pgvector`: adds a `vector` column type and **HNSW** indexes so Postgres can store 384-dimensional embeddings and run fast similarity search.
  - `pg_trgm` (trigram): breaks text into 3-character chunks so Postgres can do fast fuzzy/substring search on listing titles (e.g., matching `"caluclator"` or `"calc"` to `"TI-84 Calculator"`).

---

## 3. Step-by-Step Log

1. **Initialized Git & Stage 0 branch** (`git init -b main; git checkout -b stage-0/repo-setup`): Set up version control and our feature-branch workflow.
2. **Created `.gitignore`**: Ignored `.env`, Python virtualenvs (`.venv/`), caches, `node_modules/`, and OS/IDE files so secrets and junk never enter Git history.
3. **Created `backend/.gitkeep` and `frontend/.gitkeep`**: Git doesn't track empty folders, so `.gitkeep` reserves the folder structure for Stage 1 and Stage 3.
4. **Created `.env.example`**: Documented all environment variables for App, Postgres, JWT auth, S3/MinIO/R2, Email/Mailpit/Brevo, and LLM providers.
5. **Created `infra/postgres/init.sql`**: Added `CREATE EXTENSION IF NOT EXISTS vector;` and `CREATE EXTENSION IF NOT EXISTS pg_trgm;` so extensions are enabled automatically on first boot.
6. **Created `docker-compose.yml`**: Configured `postgres` (`pgvector/pgvector:pg16`), `minio`, `minio-init` (bucket creation), and `mailpit` with ports, healthchecks, and named volumes.
7. **Created `README.md`**: Added project overview, stack summary, repo tree, and quick-start instructions.
8. **Created learning & tracking docs** (`docs/learning/00-setup.md`, `docs/decisions.md`, `docs/glossary.md`, `docs/progress.md`).

---

## 4. Key Code Walkthrough

### A. `docker-compose.yml` (Postgres & MinIO Init)
```yaml
services:
  postgres:
    image: pgvector/pgvector:pg16          # Official Postgres 16 image pre-built with pgvector
    container_name: campus_market_postgres
    restart: unless-stopped                # Auto-restart if Docker Desktop reboots
    environment:
      POSTGRES_USER: ${POSTGRES_USER:-campus}  # Reads .env or falls back to "campus"
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-campus_dev_password}
      POSTGRES_DB: ${POSTGRES_DB:-campus_market}
    ports:
      - "5432:5432"                        # Host port 5432 -> Container port 5432
    volumes:
      - postgres_data:/var/lib/postgresql/data               # Persist DB data across restarts
      - ./infra/postgres/init.sql:/docker-entrypoint-initdb.d/init.sql:ro  # Run SQL on 1st boot (:ro = read-only)
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ${POSTGRES_USER:-campus} -d ${POSTGRES_DB:-campus_market}"]
      interval: 5s
      timeout: 5s
      retries: 10
```
- Notice `/docker-entrypoint-initdb.d/`: the official Postgres Docker image automatically executes any `.sql` file placed in this folder **only when the data volume is empty** (first boot).

```yaml
  minio-init:
    image: minio/mc:latest                 # MinIO Client CLI container
    depends_on:
      minio:
        condition: service_healthy         # Wait until MinIO passes its healthcheck
    entrypoint: >
      /bin/sh -c "
      mc alias set local http://minio:9000 ${S3_ACCESS_KEY:-minioadmin} ${S3_SECRET_KEY:-minioadmin};
      mc mb --ignore-existing local/${S3_BUCKET_NAME:-campus-market-images};
      exit 0;
      "
```
- Notice `http://minio:9000` (not `localhost:9000`): inside Docker Compose's internal network, containers reach each other by **service name** (`minio`, `postgres`), whereas your host machine (and FastAPI running locally) uses `localhost`.
- `--ignore-existing` makes the init script **idempotent**—running it multiple times won't fail if the bucket already exists.

### B. `infra/postgres/init.sql`
```sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
```
- Simple, idempotent SQL that prepares Postgres for Stage 2 (trigram title search) and Stage 5 (vector embeddings).

---

## 5. Decisions and Trade-offs

1. **Monorepo (`backend/`, `frontend/`, `docs/`) vs. Separate Repos**
   - *Choice:* Monorepo.
   - *Why:* Easy to keep backend OpenAPI schema and frontend TypeScript client in sync, single `docker-compose.yml`, single PR history per stage.
   - *Trade-off:* CI workflows will need path filters or separate jobs later (Stage 7) so frontend-only changes don't slow down backend tests.
2. **MinIO + Mailpit in Docker vs. Using Cloud Free Tiers During Dev**
   - *Choice:* Local containers (MinIO + Mailpit).
   - *Why:* Zero internet dependency, instant feedback, zero risk of hitting Brevo's 300 emails/day limit or polluting R2 buckets with test images.
   - *Trade-off:* Uses ~300–500 MB of local RAM while Docker Compose is running.
3. **`pgvector/pgvector:pg16` vs. Installing `pgvector` Manually**
   - *Choice:* Pre-built `pgvector/pgvector:pg16` image.
   - *Why:* Matches Neon's PostgreSQL 16 environment without needing C compilers inside our container.

*(Recorded in [docs/decisions.md](../decisions.md).)*

---

## 6. How to Run and Test It Yourself

1. **Copy `.env.example` to `.env`:**
   ```powershell
   Copy-Item .env.example .env
   ```
2. **Validate the Compose file syntax:**
   ```powershell
   docker compose config --quiet
   ```
   *(Expected: exits with code 0 and no error output.)*
3. **Start all local services (requires Docker Desktop running):**
   ```powershell
   docker compose up -d
   docker compose ps
   ```
   *(Expected: `campus_market_postgres` and `campus_market_minio` show `healthy`, `campus_market_mailpit` shows `running`, and `campus_market_minio_init` exits with `Exited (0)`.)*
4. **Verify Postgres extensions:**
   ```powershell
   docker compose exec postgres psql -U campus -d campus_market -c "\dx"
   ```
   *(Expected: lists `plpgsql`, `pg_trgm`, and `vector`.)*
5. **Open local UIs in your browser:**
   - MinIO Console: http://localhost:9001 (`minioadmin` / `minioadmin`) → you should see the `campus-market-images` bucket.
   - Mailpit UI: http://localhost:8025 → empty inbox ready for Stage 1.

---

## 7. Common Mistakes and Debugging Tips

- **Mistake 1: Port `5432` already in use.**
  - *Symptom:* `Bind for 0.0.0.0:5432 failed: port is already allocated.`
  - *Fix:* You probably have a local Windows Postgres service running. Stop it (`Stop-Service postgresql*` or Services app), or change the host port in `docker-compose.yml` to `"5433:5432"` and update `DATABASE_URL` in `.env`.
- **Mistake 2: `init.sql` didn't run after you edited it.**
  - *Symptom:* Extensions aren't created even though you updated `init.sql`.
  - *Why:* `/docker-entrypoint-initdb.d/` only runs when the `postgres_data` volume is **brand new/empty**.
  - *Fix:* Either run the `CREATE EXTENSION` command manually with `psql`, or reset the local volume (`docker compose down -v`, which **deletes local DB data**—never do this in production!).
- **Mistake 3: Using `localhost` between two Docker containers.**
  - *Symptom:* `minio-init` fails with `connection refused` if pointed at `localhost:9000`.
  - *Fix:* Inside a container, `localhost` means *that container itself*. Use the Compose service name (`http://minio:9000`).

---

## 8. Check Your Understanding

1. Why do we commit `.env.example` to Git, but add `.env` to `.gitignore`?
2. What happens to your PostgreSQL data if you run `docker compose down` vs. `docker compose down -v`?
3. Why does `minio-init` connect to `http://minio:9000` while your FastAPI backend (running on your Windows host) will connect to `http://localhost:9000`?
4. Why is `condition: service_healthy` important in `depends_on`?
5. Why do we use Mailpit locally instead of connecting directly to Brevo during development?

<details>
<summary>Answers</summary>

1. `.env.example` documents all required variable names and safe local defaults for the team, while `.env` contains real secrets/credentials that must never be leaked in Git history.
2. `docker compose down` stops and removes containers, but preserves the named volume (`postgres_data`), so your data stays intact. Adding `-v` deletes the named volumes and wipes all data.
3. Inside Docker's bridge network, containers resolve each other by service name (`minio`). From outside Docker (your host OS), ports are mapped to `localhost`.
4. Without `service_healthy`, Docker only waits for the container process to *start*, not for the server inside to finish booting and start listening—causing `minio-init` to fail with connection refused.
5. Mailpit catches all outgoing SMTP emails in a local web UI so we don't send accidental emails to real addresses, don't need internet access, and don't burn Brevo's 300 emails/day free quota.

</details>

---

## 9. Resume / Interview Angle

> "I designed a reproducible local development environment for CampusMarket using Docker Compose with PostgreSQL (`pgvector` and `pg_trgm`), MinIO for S3-compatible object storage, and Mailpit for SMTP email testing. By abstracting cloud services behind standard protocols (S3 and SMTP) and environment variables, the app runs identically offline and in production on Neon, Cloudflare R2, and Brevo. Automated healthchecks and init scripts ensure new developers can bootstrap the full stack and database extensions in a single command."
