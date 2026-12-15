"""Phase C2 isolated PostgreSQL integration tests for Early Access & Admin Approval."""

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
from app.config import settings
from app.database import get_db
from app.models.early_access import EarlyAccessApplication
from app.models.lead import Lead
from app.models.org_quota import OrgQuota
from app.models.user import User
from app.services.auth import AuthService
from app.services.early_access_service import hash_invite_token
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
def c2_pg_env(monkeypatch):
    configured = [os.environ.get(name) for name in _TEST_ENV_VARS]
    if not any(configured):
        pytest.skip("PostgreSQL C2 tests require PROSARIO_GATE_* env vars.")

    config = gate.load_config()
    assert config.mode == "test"
    assert config.approved_database_name.casefold() != gate.FORBIDDEN_DATABASE

    base_engine = create_engine(config.database_url, pool_pre_ping=True)
    with base_engine.connect() as conn:
        with conn.begin():
            gate.verify_database_identity(conn, config, require_schema=False)

    run_hex = UUID(config.test_run_id).hex
    schema = f"prosario_c2_{run_hex}_{uuid4().hex[:10]}"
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

    # Seed existing normal user, active admin, and suspended admin
    seed_db = SessionLocal()
    auth = AuthService(seed_db)
    pw_hash = auth.get_password_hash("StrongPass123!")
    existing_user = User(
        id=uuid4(),
        email="existing@example.com",
        hashed_password=pw_hash,
        full_name="Existing User",
        role="user",
        is_active=True,
    )
    admin_user = User(
        id=uuid4(),
        email="admin@example.com",
        hashed_password=pw_hash,
        full_name="Active Admin",
        role="admin",
        is_active=True,
    )
    suspended_admin = User(
        id=uuid4(),
        email="suspended-admin@example.com",
        hashed_password=pw_hash,
        full_name="Suspended Admin",
        role="admin",
        is_active=False,
    )
    seed_db.add_all([existing_user, admin_user, suspended_admin])
    seed_db.commit()
    seed_db.refresh(existing_user)
    seed_db.refresh(admin_user)
    seed_db.refresh(suspended_admin)
    seed_db.close()

    def _override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr("app.routes.auth.enforce_rate_limit", lambda *_args, **_kwargs: None)
    monkeypatch.setattr("app.routes.early_access.enforce_rate_limit", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "OPEN_REGISTRATION_ENABLED", False)
    monkeypatch.setattr(settings, "EARLY_ACCESS_ONLY", True)

    app.dependency_overrides[get_db] = _override_get_db
    client = TestClient(app)

    try:
        yield {
            "client": client,
            "SessionLocal": SessionLocal,
            "existing_user": existing_user,
            "admin_user": admin_user,
            "suspended_admin": suspended_admin,
        }
    finally:
        app.dependency_overrides.clear()
        schema_engine.dispose()
        with base_engine.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        base_engine.dispose()


def _login_headers(client: TestClient, email: str, password: str = "StrongPass123!") -> dict:
    resp = client.post("/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_public_application_validation_duplicates_and_existing_user(c2_pg_env) -> None:
    client = c2_pg_env["client"]

    # Invalid input: short name
    bad_name = client.post(
        "/api/early-access/apply",
        json={"email": "new@acme.example", "full_name": "A"},
    )
    assert bad_name.status_code == 422

    # Extra forbidden fields (privilege escalation / status tampering)
    tamper = client.post(
        "/api/early-access/apply",
        json={
            "email": "new@acme.example",
            "full_name": "Alice Founder",
            "status": "approved",
        },
    )
    assert tamper.status_code == 422

    # Valid submission with mixed-case email
    ok = client.post(
        "/api/early-access/apply",
        json={
            "email": "  Alice@Acme.Example ",
            "full_name": "Alice Founder",
            "company_name": "Acme Inc",
            "role": "CEO",
            "use_case": "B2B outbound",
        },
    )
    assert ok.status_code == 201, ok.text
    body = ok.json()
    assert body["status"] == "pending"
    status_token = body["status_token"]
    assert status_token and len(status_token) >= 16

    # Duplicate application (case-insensitive)
    dup = client.post(
        "/api/early-access/apply",
        json={"email": "alice@acme.example", "full_name": "Alice Again"},
    )
    assert dup.status_code == 409

    # Existing registered user cannot apply, and response matches duplicate message
    existing = client.post(
        "/api/early-access/apply",
        json={"email": "existing@example.com", "full_name": "Existing User"},
    )
    assert existing.status_code == 409
    assert existing.json()["detail"] == dup.json()["detail"]

    # Email-only status lookup is rejected (requires opaque status token)
    email_only = client.get("/api/early-access/status", params={"email": "ALICE@acme.example"})
    assert email_only.status_code == 400

    # Public status lookup with opaque token returns minimal info
    st_found = client.get("/api/early-access/status", params={"token": status_token})
    assert st_found.status_code == 200
    assert st_found.json()["found"] is True
    assert st_found.json()["status"] == "pending"
    assert "full_name" not in st_found.json()
    assert "use_case" not in st_found.json()

    st_unknown = client.get("/api/early-access/status", params={"token": "unknown-status-token-123456"})
    assert st_unknown.status_code == 200
    assert st_unknown.json()["found"] is False
    assert st_unknown.json()["status"] == "not_found"


def test_admin_access_control_and_review_lifecycle(c2_pg_env, monkeypatch) -> None:
    client = c2_pg_env["client"]
    SessionLocal = c2_pg_env["SessionLocal"]
    admin_user = c2_pg_env["admin_user"]
    suspended_admin = c2_pg_env["suspended_admin"]

    app_resp = client.post(
        "/api/early-access/apply",
        json={"email": "bob@beta.example", "full_name": "Bob Builder", "company_name": "Beta"},
    )
    assert app_resp.status_code == 201
    app_id = app_resp.json()["id"]

    # Non-admin user gets 403
    user_headers = _login_headers(client, "existing@example.com")
    assert client.get("/api/admin/early-access", headers=user_headers).status_code == 403
    assert client.post(f"/api/admin/early-access/{app_id}/approve", headers=user_headers).status_code == 403
    assert client.post(f"/api/admin/early-access/{app_id}/reject", headers=user_headers).status_code == 403

    # Suspended admin cannot even log in or use an issued token
    susp_login = client.post(
        "/auth/login",
        json={"email": "suspended-admin@example.com", "password": "StrongPass123!"},
    )
    assert susp_login.status_code == 403

    db = SessionLocal()
    forged_susp_token = AuthService(db).create_access_token(data={"sub": suspended_admin.email})
    db.close()
    assert (
        client.get(
            "/api/admin/early-access",
            headers={"Authorization": f"Bearer {forged_susp_token}"},
        ).status_code
        == 403
    )

    admin_headers = _login_headers(client, "admin@example.com")

    # List with status filter
    listed = client.get("/api/admin/early-access", params={"status": "pending"}, headers=admin_headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert "invite_token_hash" not in listed.json()["items"][0]

    # Production mode must NOT return dev_invite_link
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    approved = client.post(f"/api/admin/early-access/{app_id}/approve", headers=admin_headers)
    assert approved.status_code == 200, approved.text
    approved_body = approved.json()
    assert approved_body["application"]["status"] == "approved"
    assert approved_body["application"]["reviewed_by"] == str(admin_user.id)
    assert approved_body["dev_invite_link"] is None
    assert "invite_token_hash" not in approved_body["application"]

    # Duplicate approval and rejecting an already-approved app both return 409
    assert client.post(f"/api/admin/early-access/{app_id}/approve", headers=admin_headers).status_code == 409
    assert client.post(f"/api/admin/early-access/{app_id}/reject", headers=admin_headers).status_code == 409

    # Reject a second application with reason
    app2 = client.post(
        "/api/early-access/apply",
        json={"email": "carol@gamma.example", "full_name": "Carol Test"},
    )
    assert app2.status_code == 201
    app2_id = app2.json()["id"]
    rejected = client.post(
        f"/api/admin/early-access/{app2_id}/reject",
        json={"rejection_reason": "Out of alpha scope"},
        headers=admin_headers,
    )
    assert rejected.status_code == 200
    assert rejected.json()["application"]["status"] == "rejected"
    assert rejected.json()["application"]["rejection_reason"] == "Out of alpha scope"


def test_registration_gating_and_invite_acceptance_flow(c2_pg_env) -> None:
    client = c2_pg_env["client"]
    SessionLocal = c2_pg_env["SessionLocal"]

    # Open registration is disabled
    reg = client.post(
        "/auth/register",
        json={"email": "bypass@example.com", "password": "StrongPass123!", "full_name": "Bypass"},
    )
    assert reg.status_code == 403

    cfg = client.get("/auth/registration-config")
    assert cfg.status_code == 200
    assert cfg.json() == {"open_registration_enabled": False, "early_access_only": True}

    # Existing user login still works
    assert client.post(
        "/auth/login",
        json={"email": "existing@example.com", "password": "StrongPass123!"},
    ).status_code == 200

    # Apply + approve in dev mode to obtain dev_invite_link
    apply_resp = client.post(
        "/api/early-access/apply",
        json={"email": "dave@delta.example", "full_name": "Dave Alpha"},
    )
    assert apply_resp.status_code == 201
    app_id = apply_resp.json()["id"]

    admin_headers = _login_headers(client, "admin@example.com")
    approve_resp = client.post(f"/api/admin/early-access/{app_id}/approve", headers=admin_headers)
    assert approve_resp.status_code == 200
    dev_link = approve_resp.json()["dev_invite_link"]
    assert dev_link and "token=" in dev_link
    raw_token = dev_link.split("token=")[1]

    # DB stores only hash, not raw token
    db = SessionLocal()
    row = db.query(EarlyAccessApplication).filter(EarlyAccessApplication.id == UUID(app_id)).one()
    assert row.invite_token_hash == hash_invite_token(raw_token)
    assert row.invite_token_hash != raw_token
    db.close()

    # Invalid token fails
    bad_tok = client.post(
        "/auth/accept-invite",
        json={
            "token": "invalid-token-value-123456",
            "password": "NewUserPass123!",
            "password_confirm": "NewUserPass123!",
        },
    )
    assert bad_tok.status_code == 400

    # Valid acceptance creates User (role='user') + OrgQuota, marks activated, issues JWT
    accepted = client.post(
        "/auth/accept-invite",
        json={
            "token": raw_token,
            "password": "NewUserPass123!",
            "password_confirm": "NewUserPass123!",
        },
    )
    assert accepted.status_code == 201, accepted.text
    token_data = accepted.json()
    new_user_id = UUID(token_data["user_id"])

    db = SessionLocal()
    new_user = db.query(User).filter(User.id == new_user_id).one()
    assert new_user.email == "dave@delta.example"
    assert new_user.role == "user"
    assert new_user.is_active is True

    quota = db.query(OrgQuota).filter(OrgQuota.org_id == new_user_id).one()
    assert quota.email_limit_per_period == 30
    assert quota.emails_sent_this_period == 0

    app_after = db.query(EarlyAccessApplication).filter(EarlyAccessApplication.id == UUID(app_id)).one()
    assert app_after.status == "activated"
    assert app_after.user_id == new_user_id
    assert app_after.invite_token_hash is None
    db.close()

    # Single-use: reusing token fails
    reuse = client.post(
        "/auth/accept-invite",
        json={
            "token": raw_token,
            "password": "NewUserPass123!",
            "password_confirm": "NewUserPass123!",
        },
    )
    assert reuse.status_code == 400

    # Tenant isolation: newly activated user cannot access existing_user's lead or admin routes
    db = SessionLocal()
    foreign_lead = Lead(
        id=uuid4(),
        org_id=c2_pg_env["existing_user"].id,
        email="secret-lead@other.example",
        first_name="Secret",
        last_name="Lead",
        full_name="Secret Lead",
    )
    db.add(foreign_lead)
    db.commit()
    foreign_lead_id = foreign_lead.id
    db.close()

    dave_headers = {"Authorization": f"Bearer {token_data['access_token']}"}
    assert client.get(f"/leads/{foreign_lead_id}", headers=dave_headers).status_code in (403, 404)
    assert client.get("/api/admin/early-access", headers=dave_headers).status_code == 403


def test_expired_duplicate_and_concurrent_invite_acceptance(c2_pg_env) -> None:
    client = c2_pg_env["client"]
    SessionLocal = c2_pg_env["SessionLocal"]
    admin_headers = _login_headers(client, "admin@example.com")

    # 1. Expired token
    r1 = client.post(
        "/api/early-access/apply",
        json={"email": "expired@example.com", "full_name": "Expired User"},
    )
    assert r1.status_code == 201
    app1_id = UUID(r1.json()["id"])
    a1 = client.post(f"/api/admin/early-access/{app1_id}/approve", headers=admin_headers)
    exp_token = a1.json()["dev_invite_link"].split("token=")[1]

    db = SessionLocal()
    row1 = db.query(EarlyAccessApplication).filter(EarlyAccessApplication.id == app1_id).one()
    row1.invite_expires_at = datetime.utcnow() - timedelta(minutes=5)
    db.commit()
    db.close()

    exp_resp = client.post(
        "/auth/accept-invite",
        json={"token": exp_token, "password": "NewUserPass123!", "password_confirm": "NewUserPass123!"},
    )
    assert exp_resp.status_code == 400
    assert "expired" in exp_resp.json()["detail"].lower()

    # 2. Duplicate account conflict if a user with that email already exists
    r2 = client.post(
        "/api/early-access/apply",
        json={"email": "raceuser@example.com", "full_name": "Race User"},
    )
    assert r2.status_code == 201
    app2_id = UUID(r2.json()["id"])
    a2 = client.post(f"/api/admin/early-access/{app2_id}/approve", headers=admin_headers)
    dup_token = a2.json()["dev_invite_link"].split("token=")[1]

    db = SessionLocal()
    db.add(
        User(
            id=uuid4(),
            email="raceuser@example.com",
            hashed_password=AuthService(db).get_password_hash("StrongPass123!"),
            full_name="Already Created",
        )
    )
    db.commit()
    db.close()

    dup_resp = client.post(
        "/auth/accept-invite",
        json={"token": dup_token, "password": "NewUserPass123!", "password_confirm": "NewUserPass123!"},
    )
    assert dup_resp.status_code == 409

    # 3. Concurrent invite acceptance: exactly 1 succeeds, 1 fails
    r3 = client.post(
        "/api/early-access/apply",
        json={"email": "concurrent@example.com", "full_name": "Concurrent User"},
    )
    assert r3.status_code == 201
    app3_id = UUID(r3.json()["id"])
    a3 = client.post(f"/api/admin/early-access/{app3_id}/approve", headers=admin_headers)
    conc_token = a3.json()["dev_invite_link"].split("token=")[1]

    def _accept_once():
        with TestClient(app) as local_client:
            return local_client.post(
                "/auth/accept-invite",
                json={
                    "token": conc_token,
                    "password": "NewUserPass123!",
                    "password_confirm": "NewUserPass123!",
                },
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _i: _accept_once(), range(2)))

    assert sorted(statuses) == [201, 400], f"Unexpected concurrent statuses: {statuses}"

    db = SessionLocal()
    assert db.query(User).filter(User.email == "concurrent@example.com").count() == 1
    created_u = db.query(User).filter(User.email == "concurrent@example.com").one()
    assert db.query(OrgQuota).filter(OrgQuota.org_id == created_u.id).count() == 1
    db.close()


def test_c2_fail_closed_rate_limit_and_invite_rotation(c2_pg_env, monkeypatch) -> None:
    from app.services.rate_limiter import enforce_rate_limit

    client = c2_pg_env["client"]
    admin_headers = _login_headers(client, "admin@example.com")

    # Redis outage must fail closed (HTTP 503) on sensitive C2 endpoints
    monkeypatch.setattr("app.services.rate_limiter.RedisService.get_client", staticmethod(lambda: None))
    monkeypatch.setattr("app.routes.early_access.enforce_rate_limit", enforce_rate_limit)
    monkeypatch.setattr("app.routes.auth.enforce_rate_limit", enforce_rate_limit)

    assert (
        client.post(
            "/api/early-access/apply",
            json={"email": "outage@example.com", "full_name": "Outage Test"},
        ).status_code
        == 503
    )
    assert client.get("/api/early-access/status", params={"token": "some-valid-length-token-123"}).status_code == 503
    assert (
        client.post(
            "/auth/accept-invite",
            json={"token": "some-valid-length-token-123", "password": "StrongPass123!", "password_confirm": "StrongPass123!"},
        ).status_code
        == 503
    )

    # Restore rate limiter mock for invite rotation test
    monkeypatch.setattr("app.routes.early_access.enforce_rate_limit", lambda *_a, **_kw: None)
    monkeypatch.setattr("app.routes.auth.enforce_rate_limit", lambda *_a, **_kw: None)

    app_resp = client.post(
        "/api/early-access/apply",
        json={"email": "rotate@example.com", "full_name": "Rotate User"},
    )
    assert app_resp.status_code == 201
    app_id = app_resp.json()["id"]

    first_approve = client.post(f"/api/admin/early-access/{app_id}/approve", headers=admin_headers)
    assert first_approve.status_code == 200
    first_token = first_approve.json()["dev_invite_link"].split("token=")[1]

    # Resend/rotate in production must NOT return dev_invite_link and must invalidate old token
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    resent = client.post(f"/api/admin/early-access/{app_id}/resend-invite", headers=admin_headers)
    assert resent.status_code == 200
    assert resent.json()["dev_invite_link"] is None
    assert resent.json()["delivery_status"] == "delivery_unavailable"
    assert resent.json()["application"]["invite_delivery_status"] == "delivery_unavailable"

    # Old token is now invalidated
    assert (
        client.post(
            "/auth/accept-invite",
            json={"token": first_token, "password": "StrongPass123!", "password_confirm": "StrongPass123!"},
        ).status_code
        == 400
    )
