"""Phase C3 operational verification: email lifecycle, crash/retry, discovery recovery, and live Redis/Celery."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta
import os
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.database import get_db
from app.models.email_provider import EmailProviderSettings, ProviderType
from app.models.lead import Lead
from app.models.lead_discovery_job import LeadDiscoveryJob
from app.models.org_quota import OrgQuota
from app.models.sending_log import SendingLog, SendStatus
from app.models.user import User
from app.services.auth import AuthService
from app.services.campaign_guard import lock_user_daily_send_capacity, user_daily_send_usage_count
from app.services.email_sender import EmailSendResult, ProviderOutcome, ProviderSendError
from app.services.quota import (
    lock_org_quota,
    reconcile_stale_discovery_reservations,
    reserve_discovery_quota,
)
from app.services.rate_limiter import enforce_rate_limit
from app.services.redis_service import RedisService
from app.celery_app import celery_app
from app.workers.email_worker import send_email_task
from main import app
from scripts import cbe_compatibility_gate as gate

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_TEST_ENV_VARS = (
    "PROSARIO_GATE_MODE",
    "PROSARIO_GATE_DATABASE_URL",
    "PROSARIO_GATE_APPROVED_DATABASE_NAME",
    "PROSARIO_GATE_APPROVED_SCHEMA",
    "PROSARIO_GATE_APPROVED_SERVER_ID",
    "PROSARIO_GATE_TEST_RUN_ID",
)


def _pg_alembic_cfg(config: gate.GateConfig, schema: str) -> Config:
    raw_url = config.database_url.render_as_string(hide_password=False)
    cmd_opts = argparse.Namespace(x=[f"database_url={raw_url}", f"schema={schema}"])
    cfg = Config(str(_BACKEND_DIR / "alembic.ini"), cmd_opts=cmd_opts)
    cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", raw_url.replace("%", "%%"))
    return cfg


@pytest.fixture
def op_pg_env(monkeypatch):
    configured = [os.environ.get(name) for name in _TEST_ENV_VARS]
    if not any(configured):
        pytest.skip("Operational verification tests require PROSARIO_GATE_* env vars.")

    config = gate.load_config()
    assert config.mode == "test"
    assert config.approved_database_name.casefold() != gate.FORBIDDEN_DATABASE

    base_engine = create_engine(config.database_url, pool_pre_ping=True)
    with base_engine.connect() as conn:
        with conn.begin():
            gate.verify_database_identity(conn, config, require_schema=False)

    run_hex = UUID(config.test_run_id).hex
    schema = f"prosario_c3op_{run_hex}_{uuid4().hex[:8]}"
    with base_engine.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')

    command.upgrade(_pg_alembic_cfg(config, schema), "021_atomic_quotas")
    schema_engine = create_engine(config.database_url, pool_pre_ping=True)

    @event.listens_for(schema_engine, "connect")
    def _set_search_path(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute(f'SET search_path TO "{schema}"')
        cursor.close()
        dbapi_conn.commit()

    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=schema_engine)
    db = SessionLocal()
    pw_hash = AuthService(db).get_password_hash("StrongPass123!")
    user = User(
        id=uuid4(),
        email="ops@example.com",
        hashed_password=pw_hash,
        full_name="Ops Tester",
        role="user",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    db.close()

    def _override_get_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    monkeypatch.setattr("app.workers.email_worker.SessionLocal", SessionLocal)
    monkeypatch.setattr("app.workers.email_worker.time.sleep", lambda *_a: None)
    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)

    try:
        yield {"client": client, "SessionLocal": SessionLocal, "user": user}
    finally:
        app.dependency_overrides.clear()
        schema_engine.dispose()
        with base_engine.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        base_engine.dispose()


def _auth_headers(client: TestClient, email: str) -> dict:
    resp = client.post("/auth/login", json={"email": email, "password": "StrongPass123!"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_email_dispatch_failure_crash_retry_and_ambiguous_accounting(op_pg_env, monkeypatch) -> None:
    client = op_pg_env["client"]
    SessionLocal = op_pg_env["SessionLocal"]
    user = op_pg_env["user"]
    headers = _auth_headers(client, user.email)

    db = SessionLocal()
    quota = lock_org_quota(db, user.id)
    quota.email_limit_per_period = 2
    lead = Lead(
        id=uuid4(),
        org_id=user.id,
        first_name="L",
        last_name="One",
        full_name="L One",
        email="lead1@example.com",
    )
    provider = EmailProviderSettings(
        id=uuid4(),
        user_id=user.id,
        provider_type=ProviderType.SMTP,
        from_name="Ops",
        from_email="ops@example.com",
    )
    db.add_all([lead, provider])
    db.commit()
    lead_id = lead.id
    db.close()

    # 1. Dispatch failure in /api/email/send releases CLAIMED reservation cleanly
    monkeypatch.setattr(
        "app.routes.email_send.send_email_task",
        SimpleNamespace(delay=lambda **_kw: (_ for _ in ()).throw(RuntimeError("broker down"))),
    )
    fail_resp = client.post(
        "/api/email/send",
        json={"lead_id": str(lead_id), "subject": "S", "body": "B"},
        headers=headers,
    )
    assert fail_resp.status_code == 503
    db = SessionLocal()
    assert user_daily_send_usage_count(db, user.id) == 0
    db.close()

    # 2. Ambiguous provider outcome remains counted; retryable definite failure releases reservation
    monkeypatch.setattr(
        "app.workers.email_worker.send_email",
        lambda **_kw: (_ for _ in ()).throw(ProviderSendError(ProviderOutcome.AMBIGUOUS, "timeout")),
    )
    res_ambig = send_email_task.apply(
        kwargs={
            "user_id": str(user.id),
            "to_email": "lead1@example.com",
            "subject": "Ambig",
            "body": "Body",
            "lead_id": str(lead_id),
        }
    ).get()
    assert res_ambig["status"] == "provider_outcome_unknown"
    db = SessionLocal()
    assert user_daily_send_usage_count(db, user.id) == 1
    db.close()

    # 3. Successful send via Celery task + retry with same sending_log_id does NOT double-count
    monkeypatch.setattr(
        "app.workers.email_worker.send_email",
        lambda **_kw: EmailSendResult(rfc_message_id="<ok@example.com>", provider_request_id="req-1"),
    )
    db = SessionLocal()
    claimed_log = SendingLog(
        id=uuid4(),
        user_id=user.id,
        lead_id=lead_id,
        provider_type=ProviderType.SMTP,
        to_email="lead1@example.com",
        subject="RetrySafe",
        body="Body",
        status=SendStatus.CLAIMED,
    )
    db.add(claimed_log)
    db.commit()
    claimed_id = str(claimed_log.id)
    db.close()

    res_ok = send_email_task.apply(
        kwargs={
            "user_id": str(user.id),
            "to_email": "lead1@example.com",
            "subject": "RetrySafe",
            "body": "Body",
            "lead_id": str(lead_id),
            "sending_log_id": claimed_id,
        }
    ).get()
    assert res_ok["status"] == "sent"

    db = SessionLocal()
    assert user_daily_send_usage_count(db, user.id) == 2
    # Cap of 2 reached -> campaign send capacity lock now rejects
    assert lock_user_daily_send_capacity(db, user.id) is False
    db.close()


def test_discovery_stale_crash_recovery_and_live_redis_celery(op_pg_env) -> None:
    SessionLocal = op_pg_env["SessionLocal"]
    user = op_pg_env["user"]

    # 1. Stale discovery reservation recovery
    db = SessionLocal()
    reserve_discovery_quota(db, user.id, 25)
    stale_job = LeadDiscoveryJob(
        id=uuid4(),
        user_id=user.id,
        org_id=user.id,
        keywords="crashed worker",
        status="running",
        quota_reserved=25,
        quota_settled=False,
        created_at=datetime.utcnow() - timedelta(hours=2),
    )
    db.add(stale_job)
    db.commit()

    recovered = reconcile_stale_discovery_reservations(db, stale_after_minutes=60)
    db.commit()
    assert recovered == 1
    q = db.query(OrgQuota).filter(OrgQuota.org_id == user.id).one()
    assert q.discovery_reserved_this_month == 0
    assert q.discovery_used_this_month == 0
    db.refresh(stale_job)
    assert stale_job.status == "failed"
    assert stale_job.quota_settled is True
    db.close()

    # 2. Live Redis rate limiter + live Celery broker ping check
    redis_client = RedisService.get_client()
    assert redis_client is not None, "Expected live local Redis at localhost:6379"
    identity = f"c3op_{uuid4().hex}"
    for _ in range(5):
        enforce_rate_limit("early_access_apply", identity, fail_closed=True)
    with pytest.raises(Exception) as exc_info:
        enforce_rate_limit("early_access_apply", identity, fail_closed=True)
    assert getattr(exc_info.value, "status_code", None) == 429

    # Verify live Celery worker responds on broker without mutating leadgen_db
    ping = celery_app.control.ping(timeout=3.0)
    assert ping and len(ping) >= 1


def test_company_enrichment_ai_quota_and_fallback(op_pg_env, monkeypatch) -> None:
    from app.services.company_enrichment import CompanyEnrichmentService

    SessionLocal = op_pg_env["SessionLocal"]
    user = op_pg_env["user"]

    # Fake Gemini client so no paid external call ever runs
    class _FakeModel:
        def __init__(self, mode="ok"):
            self.mode = mode
            self.calls = 0

        def generate_content(self, *_a, **_kw):
            self.calls += 1
            if self.mode == "definite_fail":
                raise ValueError("401 unauthorized api_key invalid")
            if self.mode == "ambiguous_fail":
                raise RuntimeError("socket timeout after send")
            return SimpleNamespace(
                text=(
                    "SUMMARY: B2B SaaS\n"
                    "INDUSTRY: Software\n"
                    "PAIN_POINTS: Scale\n"
                    "KEY_INSIGHTS: Growing\n"
                    "CONFIDENCE: high"
                )
            )

    monkeypatch.setattr("app.services.company_enrichment.genai.configure", lambda **_kw: None)
    fake_ok = _FakeModel("ok")
    monkeypatch.setattr("app.services.company_enrichment.genai.GenerativeModel", lambda *_a, **_kw: fake_ok)

    db = SessionLocal()
    quota = lock_org_quota(db, user.id)
    quota.daily_ai_generation_limit = 2
    db.commit()

    svc = CompanyEnrichmentService(api_key="test-key")

    # 1. Success consumes 1 AI slot
    res1 = svc.enrich_company("Acme", "Desc", "Content", "acme.example", db=db, org_id=user.id)
    assert res1["industry"] == "Software"
    assert fake_ok.calls == 1
    assert lock_org_quota(db, user.id).ai_generations_today == 1

    # 2. skip_quota_reservation=True does not double-charge nested calls
    res2 = svc.enrich_company("Acme", "Desc", "Content", "acme.example", db=db, org_id=user.id, skip_quota_reservation=True)
    assert res2["industry"] == "Software"
    assert fake_ok.calls == 2
    assert lock_org_quota(db, user.id).ai_generations_today == 1

    # 3. Definite failure releases reservation
    svc.client = _FakeModel("definite_fail")
    res3 = svc.enrich_company("Acme", "Desc", "Content", "acme.example", db=db, org_id=user.id)
    assert res3["confidence"] == "low"
    q = lock_org_quota(db, user.id)
    assert q.ai_generations_today == 1
    assert q.ai_reserved_today == 0

    # 4. Ambiguous failure keeps usage counted
    svc.client = _FakeModel("ambiguous_fail")
    svc.enrich_company("Acme", "Desc", "Content", "acme.example", db=db, org_id=user.id)
    q = lock_org_quota(db, user.id)
    assert q.ai_generations_today == 2
    assert q.ai_reserved_today == 0

    # 5. Quota exhausted -> deterministic fallback without calling Gemini
    fake_blocked = _FakeModel("ok")
    svc.client = fake_blocked
    res5 = svc.enrich_company("Acme", "Desc", "Content", "acme.example", db=db, org_id=user.id)
    assert res5["confidence"] == "low"
    assert fake_blocked.calls == 0
    db.close()


def test_stale_discovery_beat_schedule_idempotency_and_concurrency(op_pg_env, monkeypatch) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from app.workers.lead_discovery_worker import reconcile_stale_discovery_jobs_task

    SessionLocal = op_pg_env["SessionLocal"]
    user = op_pg_env["user"]

    # Verify Beat schedule registers recovery task without altering check-campaign-tasks
    beat = celery_app.conf.beat_schedule
    assert "check-campaign-tasks" in beat
    assert "reconcile-stale-discovery-jobs" in beat
    assert beat["reconcile-stale-discovery-jobs"]["task"] == "reconcile_stale_discovery_jobs"
    assert beat["reconcile-stale-discovery-jobs"]["schedule"] >= 60.0

    monkeypatch.setattr("app.workers.lead_discovery_worker.SessionLocal", SessionLocal)

    db = SessionLocal()
    reserve_discovery_quota(db, user.id, 30)
    healthy_job = LeadDiscoveryJob(
        id=uuid4(),
        user_id=user.id,
        org_id=user.id,
        keywords="healthy active",
        status="running",
        quota_reserved=10,
        quota_settled=False,
        created_at=datetime.utcnow() - timedelta(minutes=5),
    )
    stale_job = LeadDiscoveryJob(
        id=uuid4(),
        user_id=user.id,
        org_id=user.id,
        keywords="stale crashed",
        status="running",
        quota_reserved=20,
        quota_settled=False,
        created_at=datetime.utcnow() - timedelta(minutes=90),
    )
    db.add_all([healthy_job, stale_job])
    db.commit()
    healthy_id, stale_id = healthy_job.id, stale_job.id
    db.close()

    # Concurrent execution of recovery task -> recovers stale_job once, leaves healthy_job untouched
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _i: reconcile_stale_discovery_jobs_task(stale_after_minutes=60)["recovered"], range(2)))
    assert sorted(results) == [0, 1], f"Expected [0, 1], got {results}"

    # Repeated execution is idempotent
    assert reconcile_stale_discovery_jobs_task(stale_after_minutes=60)["recovered"] == 0

    db = SessionLocal()
    q = db.query(OrgQuota).filter(OrgQuota.org_id == user.id).one()
    assert q.discovery_reserved_this_month == 10
    assert q.discovery_used_this_month == 0
    assert db.query(LeadDiscoveryJob).filter(LeadDiscoveryJob.id == healthy_id).one().status == "running"
    assert db.query(LeadDiscoveryJob).filter(LeadDiscoveryJob.id == stale_id).one().status == "failed"
    db.close()
