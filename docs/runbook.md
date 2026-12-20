# CampusMarket Operations Runbook

## 1. Routine Health Checks

- **API + DB Readiness:** `GET /health` → expects `200 {"status":"ok","database":"ok"}`.
- **Metrics Snapshot:** `GET /metrics` → inspect `total_requests`, `errors_4xx`, `errors_5xx`, `avg_latency_ms`, `p95_latency_ms`.
- **Structured Logs:** Every response includes `X-Request-ID`; filter Render logs by `request_id` to trace a single request end-to-end.

## 2. Common Incident Playbooks

### A. Cold-Start Delay (First Request Takes 20–40s)
- **Cause:** Render free web service sleeps after ~15 min idle; Neon scales to zero after ~5 min.
- **Action:** Expected on free tier. The frontend automatically displays the *"Waking up the CampusMarket server..."* banner after 2.5s. If latency stays high after warming, check Render CPU/memory and Neon connection status.

### B. Presigned Image Upload Fails in Browser
- **Check:** Does `/api/v1/listings/{id}/images/presign` return `200`?
  - If `422`: MIME type isn't `jpeg/png/webp` or file exceeds 5 MB.
  - If `200` but browser `PUT` fails with CORS: update MinIO / Cloudflare R2 bucket CORS to allow `PUT` and header `Content-Type` from the frontend origin.

### C. Verification Emails Not Arriving
- **Local:** Check Mailpit at http://localhost:8025.
- **Production (Brevo):** Check Brevo dashboard for daily quota (300/day free limit), sender verification, and `BREVO_API_KEY` env var on Render.

### D. AI Provider Timeout / Quota Exhausted
- **Impact:** None on core marketplace flows. `LLMProvider` logs a warning and returns deterministic fallbacks (`used_fallback: true`).
- **Action:** If an external provider stays degraded, set `LLM_PROVIDER=none` in Render env vars to disable outbound calls cleanly.

### E. Database Outage or Bad Migration
1. Roll back the Render deploy to the last known good image.
2. Restore from the latest backup using `infra/scripts/backup_restore.ps1` (or `.sh`) into a verification DB first before touching prod.
3. For reversible schema issues: `alembic downgrade -1` (only after verifying backup).

## 3. Backup & Restore Verification Cadence

Run the restore drill locally/on staging before every major schema change:
```powershell
.\infra\scripts\backup_restore.ps1
```
