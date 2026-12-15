# Prosario Alpha Operations Runbook

## 1. Required Production Environment Variables (Names Only)

Never commit `.env` or secret values to version control. Configure the following variables in the production environment:

- **Database & Cache**: `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `DATABASE_URL`, `REDIS_URL`
- **Security & Auth**: `SECRET_KEY`, `ENCRYPTION_KEY`, `ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`, `BACKEND_CORS_ORIGINS`, `FRONTEND_URL`, `ENVIRONMENT`, `DEBUG`
- **Early Access & Admin**: `OPEN_REGISTRATION_ENABLED`, `EARLY_ACCESS_ONLY`, `EARLY_ACCESS_INVITE_EXPIRE_HOURS`, `ADMIN_EMAILS`
- **Alpha Quotas & Recovery**: `DEFAULT_MAX_ACTIVE_CAMPAIGNS`, `DEFAULT_MAX_STORED_LEADS`, `DEFAULT_MONTHLY_DISCOVERY_LIMIT`, `DEFAULT_DAILY_EMAIL_LIMIT`, `DEFAULT_MAX_SEQUENCE_STEPS`, `DEFAULT_DAILY_AI_GENERATION_LIMIT`, `DISCOVERY_STALE_JOB_MINUTES`, `DISCOVERY_RECOVERY_INTERVAL_SECONDS`
- **Email & Webhooks**: `SENDGRID_API_KEY`, `SENDGRID_SIGNING_KEY`, `WEBHOOK_SECRET`
- **AI & Enrichment (as enabled)**: `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `SERP_API_KEY`, `HUNTER_API_KEY`, `PDL_API_KEY`, `ICYPEAS_API_KEY`, `APOLLO_API_KEY`

## 2. Health-Check Endpoints

- **Liveness**: `GET /health` — returns `200 {"status": "healthy"}` when the FastAPI process is up.
- **Readiness**: `GET /health/ready` — executes `SELECT 1` against PostgreSQL and `PING` against Redis; returns `200 {"status": "ready", ...}` or `503 {"status": "degraded", ...}` without exposing connection strings or credentials.

## 3. Worker & Beat Startup

Run from `backend/` with the same `DATABASE_URL`, `REDIS_URL`, `SECRET_KEY`, and `ENCRYPTION_KEY` as the API:

- **Celery Worker**:
  `celery -A app.celery_app worker --loglevel=info --concurrency=2`
- **Celery Beat** (run exactly one Beat instance):
  `celery -A app.celery_app beat --loglevel=info`

Periodic Beat tasks:
- `check_pending_campaigns` (every 60s)
- `reconcile_stale_discovery_jobs` (every `DISCOVERY_RECOVERY_INTERVAL_SECONDS`, default `300s`)

## 4. Database Backup & Restore Procedure

- **Recommended Backup Schedule**: Automated daily `pg_dump -Fc` backups plus a pre-migration snapshot before every Alembic upgrade; retain daily backups for at least 14 days and pre-migration snapshots for 30 days.
- **Create Backup**:
  `pg_dump -Fc --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f prosario_backup_$(date -u +%Y%m%dT%H%M%SZ).dump`
- **Verify Archive**:
  `pg_restore --list prosario_backup_<ts>.dump > /dev/null`
- **Restore Procedure** (into a fresh or target database):
  `pg_restore --single-transaction --exit-on-error --no-owner --no-privileges -U "$POSTGRES_USER" -d "$TARGET_DB" prosario_backup_<ts>.dump`
- **Migrations**: Run `alembic upgrade head` only after taking a verified backup and stopping Celery Beat/Worker and FastAPI during schema transitions.

## 5. Recovery for Failed or Stale Background Tasks

- **Stale Discovery Jobs**: `reconcile_stale_discovery_jobs` automatically settles reservations for `pending`/`running` jobs older than `DISCOVERY_STALE_JOB_MINUTES` (default `60`). It can also be triggered manually via Celery if needed.
- **Stuck Campaign Leads**: `check_pending_campaigns` reclaims `processing` rows older than 31 minutes without duplicating already-logged `SendingLog` `(campaign_lead_id, step_index)` entries.
- **Ambiguous Email Outcomes (`SendStatus.AMBIGUOUS`)**: Ambiguous provider outcomes remain counted against daily quota and are **not** automatically retried to prevent duplicate sends. Operators must inspect provider logs before manual intervention.

## 6. Email Deliverability Readiness (SPF / DKIM / DMARC)

Before enabling live sending for any sender domain:
1. Verify **SPF** TXT record authorizes your SMTP relay or SendGrid (`include:sendgrid.net`).
2. Verify **DKIM** CNAME/TXT records are published and active for the sending domain.
3. Verify **DMARC** TXT record (`_dmarc.<domain>`) is published (start with `p=none` or `p=quarantine` + `rua=`).
4. Confirm in Prosario **Deliverability** and **Campaign Preflight** that DNS checks pass for the active mailbox domain.
