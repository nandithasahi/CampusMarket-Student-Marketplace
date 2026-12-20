# CampusMarket PostgreSQL backup & restore drill (Docker Compose)
# Safely dumps campus_market and restores into a temporary campus_market_restore_test DB.

$ErrorActionPreference = "Stop"
$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$BackupFile = "campus_market_$Timestamp.sql"

Write-Host "1/4 Dumping database to $BackupFile..."
docker compose exec -T postgres pg_dump -U campus -d campus_market > $BackupFile

Write-Host "2/4 Recreating temporary verification DB (campus_market_restore_test)..."
docker compose exec -T postgres psql -U campus -d postgres -c "DROP DATABASE IF EXISTS campus_market_restore_test;"
docker compose exec -T postgres psql -U campus -d postgres -c "CREATE DATABASE campus_market_restore_test;"

Write-Host "3/4 Restoring backup into campus_market_restore_test..."
Get-Content $BackupFile | docker compose exec -T postgres psql -U campus -d campus_market_restore_test

Write-Host "4/4 Verifying row counts..."
docker compose exec -T postgres psql -U campus -d campus_market_restore_test -c "SELECT count(*) AS users_count FROM users; SELECT count(*) AS listings_count FROM listings;"

Write-Host "Drill complete! Backup file saved at $BackupFile"
