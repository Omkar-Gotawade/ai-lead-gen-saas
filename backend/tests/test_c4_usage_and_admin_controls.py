"""Phase C4 isolated PostgreSQL integration tests for Usage Dashboard & Admin Quota Controls."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import os
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.database import get_db
from app.models.campaign import Campaign, CampaignStatus
from app.models.email_provider import EmailProviderSettings, ProviderType
from app.models.lead import Lead
from app.models.lead_discovery_job import LeadDiscoveryJob
from app.models.org_quota import OrgQuota
from app.models.sending_log import SendingLog, SendStatus
from app.models.sequence_step import SequenceStep
from app.models.user import User
from app.services.audit_logger import AuditLogger
from app.services.auth import AuthService
from app.services.quota import (
    QuotaExceededError,
    lock_org_quota,
    reserve_ai_generation_quota,
    reserve_discovery_quota,
    reserve_stored_lead_capacity,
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
        pytest.skip("PostgreSQL C4 tests require PROSARIO_GATE_* env vars.")
    config = gate.load_config()
    assert config.mode == "test"
    assert config.approved_database_name.casefold() != gate.FORBIDDEN_DATABASE
    return config


@pytest.fixture
def c4_pg_env():
    config = _get_gate_config()
    base_engine = create_engine(config.database_url, pool_pre_ping=True)
    with base_engine.connect() as conn:
        with conn.begin():
            gate.verify_database_identity(conn, config, require_schema=False)

    run_hex = UUID(config.test_run_id).hex
    schema = f"prosario_c4_{run_hex}_{uuid4().hex[:10]}"
    with base_engine.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')

    cfg = _pg_alembic_cfg(config, schema)
    command.upgrade(cfg, "021_atomic_quotas")

    schema_engine = create_engine(config.database_url, pool_pre_ping=True)

    @event.listens_for(schema_engine, "connect")
    def _set_search_path(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute(f'SET search_path TO "{schema}"')
        cursor.close()
        dbapi_conn.commit()

    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=schema_engine)

    def _override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield SessionLocal
    finally:
        app.dependency_overrides.clear()
        schema_engine.dispose()
        with base_engine.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        base_engine.dispose()


def _create_user(db, *, email: str, full_name: str = "Test User", role: str = "user", is_active: bool = True) -> User:
    user = User(
        id=uuid4(),
        email=email,
        full_name=full_name,
        hashed_password=AuthService(db).get_password_hash("StrongPassword123!"),
        role=role,
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _auth_header(user: User) -> dict[str, str]:
    token = AuthService(None).create_access_token(data={"sub": user.email})
    return {"Authorization": f"Bearer {token}"}


def test_usage_me_returns_real_db_backed_usage_and_isolates_users(c4_pg_env):
    SessionLocal = c4_pg_env
    with SessionLocal() as db:
        user_a = _create_user(db, email="user-a@example.com", full_name="Alice Alpha")
        user_b = _create_user(db, email="user-b@example.com", full_name="Bob Beta")

        # User A has no OrgQuota yet -> /api/usage/me should initialize defaults cleanly.
        lead_a = Lead(
            id=uuid4(),
            org_id=user_a.id,
            email="lead-a@prospect.com",
            first_name="Lead",
            last_name="A",
            full_name="Lead A",
        )
        db.add(lead_a)

        camp_a = Campaign(
            id=uuid4(),
            user_id=user_a.id,
            name="Alpha Launch",
            status=CampaignStatus.ACTIVE,
        )
        db.add(camp_a)
        db.flush()

        db.add_all(
            [
                SequenceStep(
                    id=uuid4(),
                    campaign_id=camp_a.id,
                    step_index=1,
                    subject_template="S1",
                    body_template="B1",
                ),
                SequenceStep(
                    id=uuid4(),
                    campaign_id=camp_a.id,
                    step_index=2,
                    subject_template="S2",
                    body_template="B2",
                ),
            ]
        )
        db.add(
            SendingLog(
                id=uuid4(),
                user_id=user_a.id,
                campaign_id=camp_a.id,
                lead_id=lead_a.id,
                provider_type="smtp",
                to_email="lead-a@prospect.com",
                subject="Hello",
                status=SendStatus.SENT,
                sent_at=datetime.utcnow(),
            )
        )
        db.add(
            LeadDiscoveryJob(
                id=uuid4(),
                user_id=user_a.id,
                org_id=user_a.id,
                keywords="SaaS",
                status="running",
                quota_reserved=5,
                quota_settled=False,
            )
        )
        reserve_discovery_quota(db, user_a.id, 5)

        # User B has separate data that must never appear in User A's summary.
        db.add(
            Lead(
                id=uuid4(),
                org_id=user_b.id,
                email="lead-b@prospect.com",
                first_name="Lead",
                last_name="B",
                full_name="Lead B",
            )
        )
        db.commit()

        client = TestClient(app)
        resp_a = client.get("/api/usage/me", headers=_auth_header(user_a))
        assert resp_a.status_code == 200
        data_a = resp_a.json()

        assert data_a["org_id"] == str(user_a.id)
        assert data_a["stored_leads"] == 1
        assert data_a["max_stored_leads"] == 500
        assert data_a["stored_leads_remaining"] == 499
        assert data_a["emails_sent"] == 1
        assert data_a["email_limit"] == 30
        assert data_a["emails_remaining"] == 29
        assert data_a["active_campaigns"] == 1
        assert data_a["max_active_campaigns"] == 2
        assert data_a["active_campaigns_remaining"] == 1
        assert data_a["max_campaign_steps_used"] == 2
        assert data_a["max_sequence_steps"] == 4
        assert data_a["discovery_committed"] == 0
        assert data_a["discovery_reserved"] == 5
        assert data_a["discovery_used"] == 5
        assert data_a["discovery_remaining"] == 195
        assert data_a["ai_generations_committed"] == 0
        assert data_a["ai_generations_reserved"] == 0
        assert data_a["ai_generations_used"] == 0
        assert data_a["email_reset_at"].endswith("Z")
        assert data_a["discovery_reset_at"].endswith("Z")
        assert data_a["ai_reset_at"].endswith("Z")


def test_admin_account_endpoints_require_admin_role(c4_pg_env):
    SessionLocal = c4_pg_env
    with SessionLocal() as db:
        regular = _create_user(db, email="regular@example.com", role="user")
        target = _create_user(db, email="target@example.com", role="user")

        client = TestClient(app)
        headers = _auth_header(regular)

        assert client.get("/api/admin/accounts", headers=headers).status_code == 403
        assert client.get(f"/api/admin/accounts/{target.id}", headers=headers).status_code == 403
        assert client.get(f"/api/admin/accounts/{target.id}/usage", headers=headers).status_code == 403
        assert (
            client.patch(
                f"/api/admin/accounts/{target.id}/quotas",
                headers=headers,
                json={"email_limit_per_period": 100},
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/admin/accounts/{target.id}/status",
                headers=headers,
                json={"is_active": False, "confirm": True},
            ).status_code
            == 403
        )


def test_admin_list_search_filter_and_detail(c4_pg_env):
    SessionLocal = c4_pg_env
    with SessionLocal() as db:
        admin = _create_user(db, email="admin@example.com", full_name="Admin One", role="admin")
        active_user = _create_user(db, email="alpha@example.com", full_name="Alpha User", role="user", is_active=True)
        suspended_user = _create_user(
            db, email="suspended@example.com", full_name="Suspended User", role="user", is_active=False
        )

        client = TestClient(app)
        headers = _auth_header(admin)

        res_all = client.get("/api/admin/accounts", headers=headers)
        assert res_all.status_code == 200
        body = res_all.json()
        assert body["total"] == 3
        for item in body["items"]:
            assert "hashed_password" not in item

        res_search = client.get("/api/admin/accounts", headers=headers, params={"search": "alpha"})
        assert res_search.status_code == 200
        assert res_search.json()["total"] == 1
        assert res_search.json()["items"][0]["id"] == str(active_user.id)

        res_susp = client.get("/api/admin/accounts", headers=headers, params={"status": "suspended"})
        assert res_susp.status_code == 200
        assert res_susp.json()["total"] == 1
        assert res_susp.json()["items"][0]["id"] == str(suspended_user.id)

        res_role = client.get("/api/admin/accounts", headers=headers, params={"role": "admin"})
        assert res_role.status_code == 200
        assert res_role.json()["total"] == 1
        assert res_role.json()["items"][0]["id"] == str(admin.id)

        res_detail = client.get(f"/api/admin/accounts/{active_user.id}", headers=headers)
        assert res_detail.status_code == 200
        assert res_detail.json()["account"]["email"] == "alpha@example.com"
        assert res_detail.json()["usage"]["org_id"] == str(active_user.id)


def test_admin_quota_override_validates_audits_and_enforces_immediately(c4_pg_env):
    SessionLocal = c4_pg_env
    with SessionLocal() as db:
        admin = _create_user(db, email="admin-q@example.com", role="admin")
        target = _create_user(db, email="target-q@example.com", role="user")

        client = TestClient(app)
        headers = _auth_header(admin)

        # Negative and empty payloads must fail validation
        assert (
            client.patch(
                f"/api/admin/accounts/{target.id}/quotas",
                headers=headers,
                json={"daily_ai_generation_limit": -1},
            ).status_code
            == 422
        )
        assert (
            client.patch(
                f"/api/admin/accounts/{target.id}/quotas",
                headers=headers,
                json={},
            ).status_code
            == 400
        )

        # Lower daily AI limit to 1 and verify immediate enforcement
        res_patch = client.patch(
            f"/api/admin/accounts/{target.id}/quotas",
            headers=headers,
            json={"daily_ai_generation_limit": 1, "email_limit_per_period": 15},
        )
        assert res_patch.status_code == 200
        updated = res_patch.json()
        assert updated["daily_ai_generation_limit"] == 1
        assert updated["email_limit"] == 15

    # Verify enforcement in a fresh DB session
    with SessionLocal() as db2:
        quota_row = db2.query(OrgQuota).filter(OrgQuota.org_id == target.id).first()
        assert quota_row is not None
        assert quota_row.daily_ai_generation_limit == 1

        reserve_ai_generation_quota(db2, target.id, count=1)
        with pytest.raises(QuotaExceededError):
            reserve_ai_generation_quota(db2, target.id, count=1)
        db2.rollback()


def test_admin_account_status_suspension_and_reactivation(c4_pg_env):
    SessionLocal = c4_pg_env
    with SessionLocal() as db:
        admin = _create_user(db, email="admin-s@example.com", role="admin")
        target = _create_user(db, email="target-s@example.com", role="user")

        client = TestClient(app)
        admin_headers = _auth_header(admin)
        target_headers = _auth_header(target)

        # Target initially works
        assert client.get("/api/usage/me", headers=target_headers).status_code == 200

        # Self-suspension is rejected
        assert (
            client.patch(
                f"/api/admin/accounts/{admin.id}/status",
                headers=admin_headers,
                json={"is_active": False, "confirm": True},
            ).status_code
            == 400
        )

        # Suspension without confirm=True is rejected
        assert (
            client.patch(
                f"/api/admin/accounts/{target.id}/status",
                headers=admin_headers,
                json={"is_active": False, "confirm": False},
            ).status_code
            == 400
        )

        # Confirmed suspension succeeds and immediately blocks target's token
        res_susp = client.patch(
            f"/api/admin/accounts/{target.id}/status",
            headers=admin_headers,
            json={"is_active": False, "confirm": True, "reason": "Alpha cap abuse"},
        )
        assert res_susp.status_code == 200
        assert res_susp.json()["is_active"] is False

        assert client.get("/api/usage/me", headers=target_headers).status_code in (401, 403)

        # Reactivate succeeds and restores access
        res_react = client.patch(
            f"/api/admin/accounts/{target.id}/status",
            headers=admin_headers,
            json={"is_active": True, "confirm": True},
        )
        assert res_react.status_code == 200
        assert res_react.json()["is_active"] is True
        assert client.get("/api/usage/me", headers=target_headers).status_code == 200


def test_suspended_admin_blocked_and_wildcard_search_escaped(c4_pg_env):
    SessionLocal = c4_pg_env
    with SessionLocal() as db:
        active_admin = _create_user(db, email="active-admin@example.com", role="admin", is_active=True)
        suspended_admin = _create_user(db, email="susp-admin@example.com", role="admin", is_active=False)
        _create_user(db, email="literal%user@example.com", full_name="Percent User", role="user")
        _create_user(db, email="normal@example.com", full_name="Normal User", role="user")

        client = TestClient(app)
        assert client.get("/api/admin/accounts", headers=_auth_header(suspended_admin)).status_code == 403

        # Escaped '%' search must only match the literal '%' email, not all users.
        res = client.get(
            "/api/admin/accounts",
            headers=_auth_header(active_admin),
            params={"search": "%"},
        )
        assert res.status_code == 200
        assert res.json()["total"] == 1
        assert res.json()["items"][0]["email"] == "literal%user@example.com"


def test_partial_quota_update_lowering_below_usage_and_audit_failure_rollback(c4_pg_env, monkeypatch):
    SessionLocal = c4_pg_env
    with SessionLocal() as db:
        admin = _create_user(db, email="admin-audit@example.com", role="admin")
        target = _create_user(db, email="target-audit@example.com", role="user")

        # Create 2 stored leads for target
        for idx in range(2):
            db.add(
                Lead(
                    id=uuid4(),
                    org_id=target.id,
                    email=f"lead-{idx}@prospect.com",
                    first_name="Lead",
                    last_name=str(idx),
                    full_name=f"Lead {idx}",
                )
            )
        db.commit()

        audit_calls = []
        original_log = AuditLogger.log_admin_action

        def _capture_audit(action, *, actor_id, target_user_id, details):
            audit_calls.append((action, actor_id, target_user_id, details))
            return original_log(action, actor_id=actor_id, target_user_id=target_user_id, details=details)

        monkeypatch.setattr(AuditLogger, "log_admin_action", staticmethod(_capture_audit))

        client = TestClient(app)
        headers = _auth_header(admin)

        # Null-only payload must fail 400 and emit no audit entry
        assert (
            client.patch(
                f"/api/admin/accounts/{target.id}/quotas",
                headers=headers,
                json={"email_limit_per_period": None},
            ).status_code
            == 400
        )
        assert len(audit_calls) == 0

        # Failed status change must emit no audit entry
        assert (
            client.patch(
                f"/api/admin/accounts/{target.id}/status",
                headers=headers,
                json={"is_active": False, "confirm": False},
            ).status_code
            == 400
        )
        assert len(audit_calls) == 0

        # Partial update: set email_limit_per_period=100 (above warmup cap 30) and lower max_stored_leads=1 (< 2)
        res = client.patch(
            f"/api/admin/accounts/{target.id}/quotas",
            headers=headers,
            json={"email_limit_per_period": 100, "max_stored_leads": 1},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["configured_email_limit"] == 100
        assert body["email_limit"] == 30  # Capped by warmup safety cap
        assert body["stored_leads"] == 2
        assert body["max_stored_leads"] == 1
        assert body["stored_leads_remaining"] == 0  # Never negative
        assert body["max_active_campaigns"] == 2  # Untouched default preserved
        assert len(audit_calls) == 1
        assert audit_calls[0][0] == "admin_quota_update"

        # New lead storage is blocked immediately when lowered below current usage
        with pytest.raises(QuotaExceededError):
            reserve_stored_lead_capacity(db, target.id, 1)
        db.rollback()

        # If audit logging fails, quota update must roll back (no unaudited mutation)
        def _failing_audit(*_args, **_kwargs):
            raise RuntimeError("Audit sink unavailable")

        monkeypatch.setattr(AuditLogger, "log_admin_action", staticmethod(_failing_audit))
        with pytest.raises(RuntimeError, match="Audit sink unavailable"):
            client.patch(
                f"/api/admin/accounts/{target.id}/quotas",
                headers=headers,
                json={"max_active_campaigns": 99},
            )

    with SessionLocal() as db_verify:
        quota = db_verify.query(OrgQuota).filter(OrgQuota.org_id == target.id).first()
        assert quota is not None
        assert quota.max_active_campaigns == 2


def test_utc_day_month_transitions_and_concurrent_missing_quota_init(c4_pg_env):
    SessionLocal = c4_pg_env
    with SessionLocal() as db:
        user = _create_user(db, email="reset-user@example.com", role="user")
        yesterday = datetime.utcnow().date() - timedelta(days=1)
        last_month = (datetime.utcnow().date().replace(day=1) - timedelta(days=1)).replace(day=1)

        db.add(
            OrgQuota(
                org_id=user.id,
                emails_sent_this_period=12,
                period_start=yesterday,
                email_limit_per_period=30,
                period_type="daily",
                max_active_campaigns=2,
                max_stored_leads=500,
                max_sequence_steps=4,
                monthly_discovery_limit=200,
                discovery_used_this_month=40,
                discovery_reserved_this_month=10,
                discovery_period_start=last_month,
                daily_ai_generation_limit=50,
                ai_generations_today=20,
                ai_reserved_today=5,
                ai_period_start=yesterday,
            )
        )
        db.commit()

        client = TestClient(app)
        res = client.get("/api/usage/me", headers=_auth_header(user))
        assert res.status_code == 200
        data = res.json()
        assert data["discovery_committed"] == 0
        assert data["discovery_reserved"] == 0
        assert data["discovery_used"] == 0
        assert data["ai_generations_committed"] == 0
        assert data["ai_generations_reserved"] == 0
        assert data["ai_generations_used"] == 0

        # Concurrent missing-OrgQuota initialization must create exactly one row
        concurrent_user = _create_user(db, email="conc-init@example.com", role="user")
        user_id = concurrent_user.id

    def _init_worker():
        with SessionLocal() as wdb:
            q = lock_org_quota(wdb, user_id)
            wdb.commit()
            return q.id

    with ThreadPoolExecutor(max_workers=4) as pool:
        quota_ids = list(pool.map(lambda _i: _init_worker(), range(4)))
    assert len(set(quota_ids)) == 1


def test_profile_email_change_security_and_preservation(c4_pg_env):
    SessionLocal = c4_pg_env
    with SessionLocal() as db:
        admin = _create_user(db, email="founder-old@example.com", full_name="Founder", role="admin")
        other = _create_user(db, email="existing@example.com", full_name="Other", role="user")
        lock_org_quota(db, admin.id)
        provider = EmailProviderSettings(
            id=uuid4(),
            user_id=admin.id,
            provider_type=ProviderType.SMTP,
            from_email="founder-old@example.com",
            from_name="Founder",
            smtp_host="smtp.example.com",
            smtp_port=587,
        )
        db.add(provider)
        db.commit()
        admin_id = admin.id
        original_hash = admin.hashed_password
        provider_id = provider.id

        client = TestClient(app)
        old_headers = _auth_header(admin)

        # 1. Missing current password -> 400
        res_missing = client.put(
            "/auth/profile",
            headers=old_headers,
            json={"email": "new-admin@example.com"},
        )
        assert res_missing.status_code == 400

        # 2. Incorrect current password -> 400
        res_wrong = client.put(
            "/auth/profile",
            headers=old_headers,
            json={"email": "new-admin@example.com", "current_password": "WrongPassword!"},
        )
        assert res_wrong.status_code == 400

        # 3. Invalid email format -> 422
        res_invalid = client.put(
            "/auth/profile",
            headers=old_headers,
            json={"email": "not-an-email", "current_password": "StrongPassword123!"},
        )
        assert res_invalid.status_code == 422

        # 4. Duplicate email -> 400
        res_dup = client.put(
            "/auth/profile",
            headers=old_headers,
            json={"email": other.email, "current_password": "StrongPassword123!"},
        )
        assert res_dup.status_code == 400

        # 5. Valid email change (mixed-case normalized to lowercase)
        res_ok = client.put(
            "/auth/profile",
            headers=old_headers,
            json={"email": "NewAdmin@Example.com", "current_password": "StrongPassword123!"},
        )
        assert res_ok.status_code == 200
        body = res_ok.json()
        assert body["id"] == str(admin_id)
        assert body["email"] == "newadmin@example.com"
        assert body["role"] == "admin"
        assert body["reauthentication_required"] is True
        assert "log in again" in body["message"].lower()

        # Old JWT token is immediately invalid (sub=old email)
        assert client.get("/auth/me", headers=old_headers).status_code == 401

        # Login with new email and original password succeeds
        res_login = client.post(
            "/auth/login",
            json={"email": "newadmin@example.com", "password": "StrongPassword123!"},
        )
        assert res_login.status_code == 200
        new_headers = {"Authorization": f"Bearer {res_login.json()['access_token']}"}
        assert client.get("/api/admin/accounts", headers=new_headers).status_code == 200

    with SessionLocal() as db_verify:
        refreshed = db_verify.query(User).filter(User.id == admin_id).one()
        assert refreshed.email == "newadmin@example.com"
        assert refreshed.role == "admin"
        assert refreshed.hashed_password == original_hash
        assert db_verify.query(OrgQuota).filter(OrgQuota.org_id == admin_id).count() == 1
        prov = db_verify.query(EmailProviderSettings).filter(EmailProviderSettings.id == provider_id).one()
        assert prov.user_id == admin_id
