# Prosario Database Environments Guide

## 1. Development vs Production Architecture

Prosario strictly separates development and production databases, credentials, environment files, and Docker Compose projects/volumes:

| Concern | Development | Production |
|---|---|---|
| Compose file | `docker-compose.yml` | `docker-compose.prod.yml` |
| Compose project name | Default (`lead-gen`) | `prosario-prod` (`name: prosario-prod`) |
| Env file | `./backend/.env` + root `.env` | `.env.production` (copied from `.env.production.example`, never committed) |
| Database name | `leadgen_db` | `prosario_production` |
| PostgreSQL volume | `postgres_data` | `prosario_prod_postgres_data` |
| Redis volume | `redis_data` | `prosario_prod_redis_data` |
| Alembic target | `018_reconcile_schema` (current dev DB) | `021_atomic_quotas` (`head`, fresh schema) |
| Startup DDL | Disabled (Alembic-only) | Disabled (Alembic-only) |

## 2. Environment Variable Names (Never Commit Values)

- **Database & Cache**: `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `DATABASE_URL`, `REDIS_URL`
- **Security & App**: `ENVIRONMENT`, `DEBUG`, `SECRET_KEY`, `ENCRYPTION_KEY`, `BACKEND_CORS_ORIGINS`, `FRONTEND_URL`
- **Early Access & Admin**: `OPEN_REGISTRATION_ENABLED`, `EARLY_ACCESS_ONLY`, `EARLY_ACCESS_INVITE_EXPIRE_HOURS`, `ADMIN_EMAILS`
- **Providers & AI**: `SENDGRID_API_KEY`, `SENDGRID_SIGNING_KEY`, `WEBHOOK_SECRET`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`

Production **must** use an independently generated `POSTGRES_PASSWORD`, `SECRET_KEY`, `ENCRYPTION_KEY`, and a dedicated non-default `POSTGRES_USER` (never reuse development credentials).

## 3. Production Database Initialization Procedure

Production must start from a **fresh, empty database**—never copy development user data (`leadgen_db`) into production.

1. **Provision a fresh PostgreSQL 15 instance** (managed PostgreSQL or isolated `docker-compose.prod.yml` `postgres` service).
2. **Create dedicated production user & empty database**:
   ```sql
   CREATE USER <POSTGRES_USER> WITH PASSWORD '<GENERATED_URL_SAFE_PASSWORD>';
   CREATE DATABASE prosario_production OWNER <POSTGRES_USER>;
   ```
3. **Configure `.env.production`** (excluded by `.gitignore`) from `.env.production.example` with production-only secrets, `POSTGRES_DB=prosario_production`, `ENVIRONMENT=production`, and `DEBUG=false`.
4. **Take an initial baseline backup** of the empty `prosario_production` database before running migrations:
   ```bash
   pg_dump -Fc --no-owner --no-privileges -h <HOST> -U <POSTGRES_USER> -d prosario_production -f prosario_production_pre_init.dump
   ```
5. **Run migrations only after explicit approval** (using an explicit production `DATABASE_URL`):
   ```bash
   alembic -x target_env=production -x "database_url=postgresql://<POSTGRES_USER>:<POSTGRES_PASSWORD>@<HOST>:5432/prosario_production" upgrade head
   ```
6. **Verify final schema**:
   ```bash
   alembic -x target_env=production -x "database_url=postgresql://<POSTGRES_USER>:<POSTGRES_PASSWORD>@<HOST>:5432/prosario_production" current
   alembic -x target_env=production -x "database_url=postgresql://<POSTGRES_USER>:<POSTGRES_PASSWORD>@<HOST>:5432/prosario_production" check
   ```
   Confirm `current` is `021_atomic_quotas (head)` and `check` reports `No new upgrade operations detected.`
7. **Start production services**:
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.production up -d
   ```
   Verify `GET /health` (`200`) and `GET /health/ready` (`200`).

## 4. Preventing Accidental Migrations Against Development (`leadgen_db`)

- `backend/alembic/env.py` checks `-x target_env=production` and `ENVIRONMENT=production`:
  - It **refuses** to fall back to `settings.DATABASE_URL` (`backend/.env`) when running in production mode.
  - It **aborts** with a `RuntimeError` if the resolved target database name is `leadgen_db`.
- Always pass `-x target_env=production -x "database_url=..."` explicitly for production migration commands.
- `docker-compose.prod.yml` sets `name: prosario-prod`, `env_file: .env.production`, and uses dedicated `prosario_prod_postgres_data` / `prosario_prod_redis_data` volumes so it cannot mount development volumes or read `backend/.env`.

## 5. Backup & Restore Procedures

- **Backup**:
  ```bash
  pg_dump -Fc --no-owner --no-privileges -h <HOST> -U <POSTGRES_USER> -d prosario_production -f prosario_production_$(date -u +%Y%m%dT%H%M%SZ).dump
  pg_restore --list prosario_production_<ts>.dump > /dev/null
  ```
- **Restore**:
  ```bash
  pg_restore --single-transaction --exit-on-error --no-owner --no-privileges -h <HOST> -U <POSTGRES_USER> -d prosario_production prosario_production_<ts>.dump
  ```
- Stop `celery-beat`, `celery-worker`, and `backend` before running schema migrations or restores, and never run `docker compose down -v` or `docker volume prune`.
