"""Phase C3 isolated PostgreSQL integration tests for atomic quota enforcement."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from types import SimpleNamespace
import os
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.database import Base, get_db
from app.models.campaign import Campaign, CampaignStatus
from app.models.discovered_domain import DiscoveredDomain
from app.models.email_provider import EmailProviderSettings, ProviderType
from app.models.lead import Lead
from app.models.lead_discovery_job import LeadDiscoveryJob
from app.models.org_quota import OrgQuota
from app.models.sending_log import SendingLog, SendStatus
from app.models.sequence_step import SequenceStep
from app.models.user import User
from app.services.auth import AuthService
from app.services.quota import (
    QuotaExceededError,
    commit_ai_generation_quota,
    effective_daily_email_limit,
    lock_org_quota,
    release_ai_generation_quota,
    reserve_ai_generation_quota,
    reserve_discovery_quota,
    reserve_email_send_capacity,
    settle_discovery_quota,
)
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


def _get_gate_config() -> gate.GateConfig:
    configured = [os.environ.get(name) for name in _TEST_ENV_VARS]
    if not any(configured):
        pytest.skip("PostgreSQL C3 tests require PROSARIO_GATE_* env vars.")
    config = gate.load_config()
    assert config.mode == "test"
    assert config.approved_database_name.casefold() != gate.FORBIDDEN_DATABASE
    return config


@pytest.fixture
def c3_pg_env(monkeypatch):
    config = _get_gate_config()
    base_engine = create_engine(config.database_url, pool_pre_ping=True)
    with base_engine.connect() as conn:
        with conn.begin():
            gate.verify_database_identity(conn, config, require_schema=False)

    run_hex = UUID(config.test_run_id).hex
    schema = f"prosario_c3_{run_hex}_{uuid4().hex[:10]}"
    with base_engine.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')

    cfg = _pg_alembic_cfg(config, schema)
    command.upgrade(cfg, "021_atomic_quotas")

    schema_engine = create_engine(config.database_url, pool_pre_ping=True)

    @event.listens_for(schema_engine, "connect")
    def _set_search_path(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute(f'SET search_path TO "{schema}"')
        cursor.close()
        dbapi_conn.commit()

    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=schema_engine)
    db = SessionLocal()
    auth = AuthService(db)
    pw_hash = auth.get_password_hash("StrongPass123!")
    user = User(
        id=uuid4(),
        email="alpha@example.com",
        hashed_password=pw_hash,
        full_name="Alpha User",
        role="user",
        is_active=True,
    )
    other_user = User(
        id=uuid4(),
        email="other@example.com",
        hashed_password=pw_hash,
        full_name="Other User",
        role="user",
        is_active=True,
    )
    db.add_all([user, other_user])
    db.commit()
    db.refresh(user)
    db.refresh(other_user)
    db.close()

    def _override_get_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    # Disable Redis rate limits and external task/AI/email calls in C3 quota tests
    monkeypatch.setattr("app.routes.auth.enforce_rate_limit", lambda *_a, **_kw: None)
    monkeypatch.setattr("app.routes.campaigns.enforce_rate_limit", lambda *_a, **_kw: None)
    monkeypatch.setattr("app.routes.email_ai.enforce_rate_limit", lambda *_a, **_kw: None)
    monkeypatch.setattr("app.routes.email_send.enforce_rate_limit", lambda *_a, **_kw: None)
    monkeypatch.setattr("app.routes.lead_discovery.enforce_rate_limit", lambda *_a, **_kw: None)
    monkeypatch.setattr("app.services.onboarding_service.enforce_rate_limit", lambda *_a, **_kw: None)
    monkeypatch.setattr("app.routes.email_send.send_email_task", SimpleNamespace(delay=lambda **_kw: None))
    monkeypatch.setattr("app.routes.lead_discovery.run_keyword_search", SimpleNamespace(delay=lambda *_a, **_kw: None))
    monkeypatch.setattr("app.routes.lead_discovery.run_lead_discovery", SimpleNamespace(delay=lambda *_a, **_kw: None))

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)

    try:
        yield {
            "client": client,
            "SessionLocal": SessionLocal,
            "user": user,
            "other_user": other_user,
            "schema_engine": schema_engine,
            "schema": schema,
        }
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


def test_migration_020_to_021_preserves_usage_and_has_zero_drift() -> None:
    config = _get_gate_config()
    engine = create_engine(config.database_url, pool_pre_ping=True)
    with engine.connect() as conn:
        with conn.begin():
            gate.verify_database_identity(conn, config, require_schema=False)

    run_hex = UUID(config.test_run_id).hex
    schema = f"prosario_c3_mig_{run_hex}_{uuid4().hex[:8]}"
    with engine.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')

    try:
        cfg = _pg_alembic_cfg(config, schema)
        command.upgrade(cfg, "020_early_access_and_quotas")

        existing_org_id = uuid4()
        with engine.begin() as conn:
            conn.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
            conn.execute(
                text(
                    "INSERT INTO org_quotas (id, org_id, emails_sent_this_period, period_start, email_limit_per_period, period_type, created_at, updated_at) "
                    "VALUES (:id, :org_id, 17, '2026-12-13', 25, 'daily', now(), now())"
                ),
                {"id": uuid4(), "org_id": existing_org_id},
            )

        command.upgrade(cfg, "021_atomic_quotas")

        with engine.connect() as conn:
            conn.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
            row = conn.execute(
                text(
                    "SELECT emails_sent_this_period, email_limit_per_period, max_active_campaigns, "
                    "max_stored_leads, monthly_discovery_limit, max_sequence_steps, daily_ai_generation_limit "
                    "FROM org_quotas WHERE org_id = :org_id"
                ),
                {"org_id": existing_org_id},
            ).one()
            assert row == (17, 25, 2, 500, 200, 4, 50)

            ctx = MigrationContext.configure(
                conn,
                opts={
                    "version_table_schema": schema,
                    "include_object": lambda _o, name, type_, _r, _c: not (type_ == "table" and name == "alembic_version"),
                },
            )
            assert compare_metadata(ctx, Base.metadata) == []
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        engine.dispose()


def test_active_campaign_quota_concurrency_and_preflight_parity(c3_pg_env, monkeypatch) -> None:
    client = c3_pg_env["client"]
    SessionLocal = c3_pg_env["SessionLocal"]
    user = c3_pg_env["user"]
    headers = _auth_headers(client, user.email)

    monkeypatch.setattr(
        "app.routes.campaigns._require_campaign_preflight_ready",
        lambda *_a, **_kw: {"ready": True, "warning_count": 0, "blocker_count": 0},
    )

    db = SessionLocal()
    # 1 already-active campaign + 2 draft campaigns (default limit = 2, so 1 slot left)
    c1 = Campaign(id=uuid4(), user_id=user.id, name="Active 1", status=CampaignStatus.ACTIVE)
    c2 = Campaign(id=uuid4(), user_id=user.id, name="Draft 2", status=CampaignStatus.DRAFT)
    c3 = Campaign(id=uuid4(), user_id=user.id, name="Draft 3", status=CampaignStatus.DRAFT)
    db.add_all([c1, c2, c3])
    db.commit()
    c1_id, c2_id, c3_id = c1.id, c2.id, c3.id
    db.close()

    # Re-activating already-active campaign is idempotent and does not consume an extra slot
    re_act = client.post(f"/api/{c1_id}/activate", headers=headers)
    assert re_act.status_code == 200
    assert re_act.json()["already_active"] is True

    # Concurrent activation of c2 and c3 when only 1 slot remains
    def _activate(cid):
        with TestClient(app) as local_client:
            return local_client.post(f"/api/{cid}/activate", headers=headers).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(_activate, [c2_id, c3_id]))
    assert sorted(statuses) == [200, 429], f"Unexpected concurrent statuses: {statuses}"

    # Preflight on remaining draft campaign reports active_campaign_quota blocker and real counts
    db = SessionLocal()
    c4 = Campaign(id=uuid4(), user_id=user.id, name="Draft 4", status=CampaignStatus.DRAFT)
    db.add(c4)
    db.commit()
    c4_id = c4.id
    db.close()

    preflight = client.get(f"/api/campaigns/{c4_id}/preflight", headers=headers)
    assert preflight.status_code == 200
    pdata = preflight.json()
    assert pdata["quotas"]["active_campaigns"] == 2
    assert pdata["quotas"]["max_active_campaigns"] == 2
    assert any(f["check"] == "active_campaign_quota" and f["severity"] == "blocker" for f in pdata["findings"])


def test_stored_lead_quota_partial_import_duplicates_and_concurrency(c3_pg_env) -> None:
    client = c3_pg_env["client"]
    SessionLocal = c3_pg_env["SessionLocal"]
    user = c3_pg_env["user"]
    headers = _auth_headers(client, user.email)

    db = SessionLocal()
    quota = lock_org_quota(db, user.id)
    quota.max_stored_leads = 3
    db.commit()
    db.close()

    # Create 1st lead
    r1 = client.post(
        "/leads",
        json={"first_name": "One", "last_name": "Lead", "email": "one@example.com"},
        headers=headers,
    )
    assert r1.status_code == 201

    # Bulk add 1 duplicate + 2 new when 2 slots remain -> 1 added, 1 skipped_duplicate, 0 rejected;
    # Wait: add 3 items: 1 duplicate + 2 new? Let's test partial: 1 duplicate + 3 new when 2 slots remain -> 2 added, 1 dup, 1 rejected_quota
    bulk = client.post(
        "/leads/bulk-add",
        json=[
            {"first_name": "Dup", "last_name": "Lead", "email": "ONE@example.com"},
            {"first_name": "Two", "last_name": "Lead", "email": "two@example.com"},
            {"first_name": "Three", "last_name": "Lead", "email": "three@example.com"},
            {"first_name": "Four", "last_name": "Lead", "email": "four@example.com"},
        ],
        headers=headers,
    )
    assert bulk.status_code == 201
    assert bulk.json()["added"] == 2
    assert bulk.json()["skipped_duplicate"] == 1
    assert bulk.json()["rejected_quota"] == 1

    # Single creation now blocked with 429
    over = client.post(
        "/leads",
        json={"first_name": "Five", "last_name": "Lead", "email": "five@example.com"},
        headers=headers,
    )
    assert over.status_code == 429
    assert over.json()["detail"]["resource"] == "stored_leads"

    # CSV upload with 1 duplicate + 1 new when 0 slots remain -> 0 added, 1 duplicate, 1 rejected_quota
    csv_resp = client.post(
        "/leads/upload_csv",
        files={"file": ("leads.csv", b"first_name,last_name,email\nOne,Lead,one@example.com\nSix,Lead,six@example.com\n", "text/csv")},
        headers=headers,
    )
    assert csv_resp.status_code == 201
    assert csv_resp.json()["added"] == 0
    assert csv_resp.json()["duplicates"] == 1
    assert csv_resp.json()["rejected_quota"] == 1

    # Raise limit to 4 and test concurrent single lead creation (1 succeeds, 1 gets 429)
    db = SessionLocal()
    quota = lock_org_quota(db, user.id)
    quota.max_stored_leads = 4
    db.commit()
    db.close()

    def _create(idx):
        with TestClient(app) as local_client:
            return local_client.post(
                "/leads",
                json={"first_name": "Conc", "last_name": str(idx), "email": f"conc{idx}@example.com"},
                headers=headers,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(_create, [1, 2]))
    assert sorted(statuses) == [201, 429]


def test_discovery_reservation_settlement_and_concurrency(c3_pg_env) -> None:
    client = c3_pg_env["client"]
    SessionLocal = c3_pg_env["SessionLocal"]
    user = c3_pg_env["user"]
    headers = _auth_headers(client, user.email)

    db = SessionLocal()
    quota = lock_org_quota(db, user.id)
    quota.monthly_discovery_limit = 30
    db.commit()
    db.close()

    # Concurrent start of two 20-lead jobs when limit is 30 -> only one succeeds, other gets 429
    def _start_job(kw):
        with TestClient(app) as local_client:
            resp = local_client.post(
                "/api/lead-discovery/start",
                json={"keywords": kw, "max_results": 20},
                headers=headers,
            )
            return resp.status_code, resp.text

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_start_job, ["saas fintech", "b2b logistics"]))
    statuses = [r[0] for r in results]
    assert sorted(statuses) == [201, 429], f"Unexpected discovery concurrent results: {results}"

    # Check reserved = 20, used = 0; cancel releases unused reservation
    db = SessionLocal()
    job = db.query(LeadDiscoveryJob).filter(LeadDiscoveryJob.user_id == user.id).one()
    job_id = job.id
    q = db.query(OrgQuota).filter(OrgQuota.org_id == user.id).one()
    assert q.discovery_reserved_this_month == 20
    assert q.discovery_used_this_month == 0
    db.close()

    cancel = client.post(f"/api/lead-discovery/{job_id}/cancel", headers=headers)
    assert cancel.status_code == 200

    db = SessionLocal()
    q = db.query(OrgQuota).filter(OrgQuota.org_id == user.id).one()
    assert q.discovery_reserved_this_month == 0
    assert q.discovery_used_this_month == 0

    # Settle idempotency check
    j2 = LeadDiscoveryJob(
        id=uuid4(),
        user_id=user.id,
        org_id=user.id,
        keywords="ai tools",
        status="running",
        quota_reserved=15,
        quota_settled=False,
    )
    db.add(j2)
    db.flush()
    reserve_discovery_quota(db, user.id, 15)
    db.commit()

    settle_discovery_quota(db, j2.id, 7, failed=False)
    settle_discovery_quota(db, j2.id, 7, failed=False)  # duplicate retry must not double-count
    db.commit()
    q = db.query(OrgQuota).filter(OrgQuota.org_id == user.id).one()
    assert q.discovery_reserved_this_month == 0
    assert q.discovery_used_this_month == 7
    db.close()


def test_sequence_step_and_ai_generation_quotas(c3_pg_env, monkeypatch) -> None:
    client = c3_pg_env["client"]
    SessionLocal = c3_pg_env["SessionLocal"]
    user = c3_pg_env["user"]
    headers = _auth_headers(client, user.email)

    db = SessionLocal()
    camp = Campaign(id=uuid4(), user_id=user.id, name="Seq Camp", status=CampaignStatus.DRAFT)
    lead = Lead(
        id=uuid4(),
        org_id=user.id,
        first_name="Sam",
        last_name="Prospect",
        full_name="Sam Prospect",
        email="sam@prospect.example",
        research_notes="Existing notes",
    )
    db.add_all([camp, lead])
    db.commit()
    camp_id, lead_id = camp.id, lead.id
    db.close()

    # Create 4 sequence steps (allowed), 5th blocked (429), update existing step allowed
    step_ids = []
    for idx in range(1, 5):
        r = client.post(
            f"/api/campaigns/{camp_id}/steps",
            json={"step_index": idx, "delay_days": idx, "subject_template": f"Sub {idx}", "body_template": f"Body {idx}"},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        step_ids.append(r.json()["id"])

    r5 = client.post(
        f"/api/campaigns/{camp_id}/steps",
        json={"step_index": 5, "delay_days": 5, "subject_template": "Sub 5", "body_template": "Body 5"},
        headers=headers,
    )
    assert r5.status_code == 429

    upd = client.put(
        f"/api/sequence-steps/{step_ids[0]}",
        json={"subject_template": "Updated Sub 1"},
        headers=headers,
    )
    assert upd.status_code == 200

    # AI generation: set limit=1, mock generate_email, test concurrency + release on failure
    db = SessionLocal()
    quota = lock_org_quota(db, user.id)
    quota.daily_ai_generation_limit = 1
    db.commit()
    db.close()

    async def _fake_generate_email(**_kw):
        return SimpleNamespace(
            subject="Hello",
            body="World",
            email_angle="direct",
            word_count=2,
            selected_subject="Hello",
            alternative_subjects=[],
            quality_report={},
        )

    monkeypatch.setattr("app.routes.email_ai.generate_email", _fake_generate_email)

    def _gen_ai(_i):
        with TestClient(app) as local_client:
            return local_client.post(
                "/api/generate-email",
                json={"lead_id": str(lead_id), "tone": "professional"},
                headers=headers,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        ai_statuses = list(pool.map(_gen_ai, range(2)))
    assert sorted(ai_statuses) == [200, 429]

    # Definite failure releases reservation
    db = SessionLocal()
    quota = lock_org_quota(db, user.id)
    quota.daily_ai_generation_limit = 5
    db.commit()
    reserve_ai_generation_quota(db, user.id, count=1)
    assert lock_org_quota(db, user.id).ai_reserved_today == 1
    release_ai_generation_quota(db, user.id, count=1)
    assert lock_org_quota(db, user.id).ai_reserved_today == 0
    commit_ai_generation_quota(db, user.id, count=0)
    db.close()


def test_email_quota_unified_cap_bypasses_and_concurrency(c3_pg_env) -> None:
    client = c3_pg_env["client"]
    SessionLocal = c3_pg_env["SessionLocal"]
    user = c3_pg_env["user"]
    headers = _auth_headers(client, user.email)

    db = SessionLocal()
    quota = lock_org_quota(db, user.id)
    quota.email_limit_per_period = 2
    lead = Lead(
        id=uuid4(),
        org_id=user.id,
        first_name="E",
        last_name="Target",
        full_name="E Target",
        email="target@example.com",
    )
    db.add(lead)
    db.commit()
    lead_id = lead.id
    assert effective_daily_email_limit(db, user.id, quota) == 2

    # Insert 1 AMBIGUOUS log today -> 1 slot left
    db.add(
        SendingLog(
            id=uuid4(),
            user_id=user.id,
            lead_id=lead_id,
            provider_type=ProviderType.SMTP,
            to_email="ambig@example.com",
            subject="Ambig",
            body="Body",
            status=SendStatus.AMBIGUOUS,
            failed_at=datetime.utcnow(),
        )
    )
    db.commit()
    db.close()

    # Concurrent test-send + direct email/send when 1 slot left -> 1 succeeds, 1 gets 429
    def _send_test():
        with TestClient(app) as local_client:
            return local_client.post(
                "/api/campaigns/test-send",
                json={"to": "qa@example.com"},
                headers=headers,
            ).status_code

    def _send_direct():
        with TestClient(app) as local_client:
            return local_client.post(
                "/api/email/send",
                json={"lead_id": str(lead_id), "subject": "Hi", "body": "There"},
                headers=headers,
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_send_test)
        f2 = pool.submit(_send_direct)
        res = sorted([f1.result(), f2.result()])
    assert res == [200, 429], f"Expected one 200 and one 429, got {res}"

    # /api/email/send-test is also gated
    db = SessionLocal()
    quota = lock_org_quota(db, user.id)
    quota.email_limit_per_period = 1
    db.commit()
    db.close()
    assert (
        client.post(
            "/api/email/send-test",
            json={"to_email": "qa@example.com", "subject": "T", "body": "B"},
            headers=headers,
        ).status_code
        == 429
    )
