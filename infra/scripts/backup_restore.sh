#!/usr/bin/env bash
set -euo pipefail

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_FILE="campus_market_${TIMESTAMP}.sql"

echo "1/4 Dumping database to ${BACKUP_FILE}..."
docker compose exec -T postgres pg_dump -U campus -d campus_market > "${BACKUP_FILE}"

echo "2/4 Recreating temporary verification DB..."
docker compose exec -T postgres psql -U campus -d postgres -c "DROP DATABASE IF EXISTS campus_market_restore_test;"
docker compose exec -T postgres psql -U campus -d postgres -c "CREATE DATABASE campus_market_restore_test;"

echo "3/4 Restoring backup into campus_market_restore_test..."
docker compose exec -T postgres psql -U campus -d campus_market_restore_test < "${BACKUP_FILE}"

echo "4/4 Verifying row counts..."
docker compose exec -T postgres psql -U campus -d campus_market_restore_test -c "SELECT count(*) AS users_count FROM users; SELECT count(*) AS listings_count FROM listings;"
echo "Drill complete! Backup file saved at ${BACKUP_FILE}"
