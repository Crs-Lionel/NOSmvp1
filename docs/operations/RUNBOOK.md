# Narrative OS Runbook

**Last updated:** March 21, 2026

## Purpose

This runbook is the operator-facing companion to [docs/INCIDENT_RESPONSE.md](docs/INCIDENT_RESPONSE.md). It covers routine verification, backup/restore, and deployment-like checks that should be run before a pilot environment is considered healthy.

## Daily Checks

Run the local health snapshot:

```powershell
.\scripts\health_check.ps1
```

Expected outcomes:
- database connectivity is `ok`
- collectors are loadable for configured sources
- monitoring snapshot is written successfully
- recent failure count is not trending upward unexpectedly

For shared or production-like environments, also verify:

```powershell
.\scripts\postgres_smoke_test.ps1 -AppEnv dev
```

This confirms the live Postgres write/read path, migrations, and connection configuration.

## Backup And Restore

Create and validate a backup:

```powershell
venv\Scripts\python.exe scripts\validate_backup.py
```

Validate the latest existing backup only:

```powershell
venv\Scripts\python.exe scripts\validate_backup.py --validate-latest
```

Dump without restore validation:

```powershell
venv\Scripts\python.exe scripts\validate_backup.py --dump-only
```

Notes:
- SQLite backups are restored automatically to a temporary database and validated by comparing row counts on core tables.
- PostgreSQL backups are created automatically, but full restore validation still depends on the target environment having the required restore tooling and credentials.
- Validation results are appended to `logs/backup_validation.jsonl`.

## SQLite Restore Procedure

1. Stop writers to the application.
2. Identify the latest backup in `logs/backups`.
3. Decompress and restore into a replacement database file:

```powershell
gzip -d -c logs\backups\backup_YYYYMMDDTHHMMSSZ.sql.gz > restore.sql
sqlite3 restored.db < restore.sql
```

4. Point `DATABASE_PATH` at `restored.db`.
5. Run:

```powershell
venv\Scripts\python.exe scripts\health_check.py
venv\Scripts\python.exe scripts\validate_backup.py --validate-latest
```

6. Confirm the API and dashboard come up cleanly.

## PostgreSQL Restore Procedure

1. Stop application writers.
2. Restore into an isolated database first, not directly into the live primary.
3. Use the platform-standard restore tooling for your environment.
4. After restore, run:

```powershell
venv\Scripts\python.exe scripts\postgres_smoke_test.py
venv\Scripts\python.exe scripts\health_check.py
```

5. Compare expected core-table counts and confirm worker heartbeat recovery before switching traffic.

## Pre-Deploy Verification

Before promoting changes:

```powershell
.\scripts\test.ps1
.\scripts\health_check.ps1
.\scripts\postgres_smoke_test.ps1 -AppEnv dev
venv\Scripts\python.exe scripts\validate_backup.py
```

## Pilot Readiness Gate

A pilot environment should not be considered healthy unless:
- tenant-critical schema validation passes at startup
- health check completes without fatal errors
- Postgres smoke test passes for Postgres-backed deployments
- latest backup validation is green
- CI is green on lint, pytest, smoke, and Postgres verification lanes
