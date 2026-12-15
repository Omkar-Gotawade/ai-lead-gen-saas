"""Isolated PostgreSQL tests for Mailboxes credential handling, SMTP test flow, and invite diagnostics."""

from __future__ import annotations

import argparse
import logging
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
from app.models.user import User
from app.services.auth import AuthService
from app.services.crypto_service import decrypt_value
from app.services.early_access_service import _deliver_invite_email
from app.services.email_sender import EmailSendResult, ProviderOutcome, ProviderSendError
from app.services.quota import lock_org_quota
from app.services import rate_limiter
from main import app
from scripts import cbe_compatibility_gate as gate


class _FakeRedis:
    def __init__(self):
        self.store: dict[str, str] = {}

    def incr(self, key: str, amount: int = 1) -> int:
        val = int(self.store.get(key, "0")) + amount
        self.store[key] = str(val)
        return val

    def expire(self, key: str, seconds: int) -> bool:
        return True

    def get(self, key: str):
        return self.store.get(key)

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
        pytest.skip("PostgreSQL Mailboxes tests require PROSARIO_GATE_* env vars.")
    config = gate.load_config()
    assert config.mode == "test"
    assert config.approved_database_name.casefold() != gate.FORBIDDEN_DATABASE
    return config


@pytest.fixture
def mailbox_pg_env(monkeypatch):
    config = _get_gate_config()
    base_engine = create_engine(config.database_url, pool_pre_ping=True)
    with base_engine.connect() as conn:
        with conn.begin():
            gate.verify_database_identity(conn, config, require_schema=False)

    run_hex = UUID(config.test_run_id).hex
    schema = f"prosario_mb_{run_hex}_{uuid4().hex[:10]}"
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

    SessionLocal = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=schema_engine)
    monkeypatch.setattr("app.routes.email_provider.SessionLocal", SessionLocal)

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


def _create_admin(db, *, email: str = "admin-mailbox@example.com") -> User:
    user = User(
        id=uuid4(),
        email=email,
        full_name="Admin User",
        hashed_password=AuthService(db).get_password_hash("StrongPassword123!"),
        role="admin",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    lock_org_quota(db, user.id)
    return user


def _auth_header(user: User) -> dict[str, str]:
    token = AuthService(None).create_access_token(data={"sub": user.email})
    return {"Authorization": f"Bearer {token}"}


def test_smtp_config_requires_initial_password_and_preserves_or_replaces_on_edit(mailbox_pg_env):
    SessionLocal = mailbox_pg_env
    with SessionLocal() as db:
        admin = _create_admin(db)

    client = TestClient(app)
    headers = _auth_header(admin)

    # 1. Initial SMTP configuration without password is rejected
    r_missing_pw = client.post(
        "/api/email-provider/connect",
        headers=headers,
        json={
            "provider_type": "smtp",
            "from_name": "Admin Sender",
            "from_email": "admin-mailbox@example.com",
            "smtp_host": "smtp.gmail.com",
            "smtp_port": 587,
            "smtp_username": "admin-mailbox@example.com",
            "smtp_password": "",
        },
    )
    assert r_missing_pw.status_code == 400

    # 2. Initial SMTP configuration with password succeeds and returns non-sensitive fields only
    initial_secret = "initial-app-pass-123"
    r_create = client.post(
        "/api/email-provider/connect",
        headers=headers,
        json={
            "provider_type": "smtp",
            "from_name": "Admin Sender",
            "from_email": "admin-mailbox@example.com",
            "smtp_host": "smtp.gmail.com",
            "smtp_port": 587,
            "smtp_username": "admin-mailbox@example.com",
            "smtp_password": initial_secret,
        },
    )
    assert r_create.status_code == 200
    body = r_create.json()
    assert body["smtp_host"] == "smtp.gmail.com"
    assert body["smtp_port"] == 587
    assert body["smtp_username"] == "admin-mailbox@example.com"
    assert body["configured"] is True
    assert "smtp_password" not in body
    assert "smtp_password_encrypted" not in body

    # 3. GET /api/email-provider/me populates host, port, username without exposing password
    r_me = client.get("/api/email-provider/me", headers=headers)
    assert r_me.status_code == 200
    me_body = r_me.json()
    assert me_body["smtp_host"] == "smtp.gmail.com"
    assert me_body["smtp_port"] == 587
    assert me_body["smtp_username"] == "admin-mailbox@example.com"
    assert "smtp_password" not in me_body
    assert "smtp_password_encrypted" not in me_body

    # 4. Editing with empty/omitted password preserves existing encrypted password
    r_edit_keep = client.post(
        "/api/email-provider/connect",
        headers=headers,
        json={
            "provider_type": "smtp",
            "from_name": "Updated Sender",
            "from_email": "admin-mailbox@example.com",
            "smtp_host": "smtp.office365.com",
            "smtp_port": 587,
            "smtp_username": "updated-user@example.com",
        },
    )
    assert r_edit_keep.status_code == 200
    assert r_edit_keep.json()["smtp_host"] == "smtp.office365.com"
    assert r_edit_keep.json()["smtp_username"] == "updated-user@example.com"

    with SessionLocal() as db:
        saved = db.query(EmailProviderSettings).filter(EmailProviderSettings.user_id == admin.id).one()
        assert decrypt_value(saved.smtp_password_encrypted) == initial_secret

    # 5. Editing with a new password replaces the encrypted password
    new_secret = "rotated-app-pass-456"
    r_edit_replace = client.post(
        "/api/email-provider/connect",
        headers=headers,
        json={
            "provider_type": "smtp",
            "from_name": "Updated Sender",
            "from_email": "admin-mailbox@example.com",
            "smtp_host": "smtp.office365.com",
            "smtp_port": 587,
            "smtp_username": "updated-user@example.com",
            "smtp_password": new_secret,
        },
    )
    assert r_edit_replace.status_code == 200

    with SessionLocal() as db:
        saved = db.query(EmailProviderSettings).filter(EmailProviderSettings.user_id == admin.id).one()
        assert decrypt_value(saved.smtp_password_encrypted) == new_secret


def test_smtp_test_email_endpoint_success_and_failure_with_mocked_smtp(mailbox_pg_env, monkeypatch):
    SessionLocal = mailbox_pg_env
    fake_redis = _FakeRedis()
    monkeypatch.setattr("app.services.rate_limiter.RedisService.get_client", staticmethod(lambda: fake_redis))
    monkeypatch.setattr("app.services.rate_limiter._bucket_key", lambda scope, identity: f"rate:{scope}:{identity}:fixed")

    with SessionLocal() as db:
        admin = _create_admin(db, email="smtp-test-admin@example.com")

    client = TestClient(app)
    headers = _auth_header(admin)

    assert client.post(
        "/api/email-provider/connect",
        headers=headers,
        json={
            "provider_type": "smtp",
            "from_name": "Admin",
            "from_email": "smtp-test-admin@example.com",
            "smtp_host": "smtp.gmail.com",
            "smtp_port": 587,
            "smtp_username": "smtp-test-admin@example.com",
            "smtp_password": "secret-app-password",
        },
    ).status_code == 200

    # Failure path: mocked send_email raises ProviderSendError
    def _fail_send(**_kwargs):
        raise ProviderSendError(
            ProviderOutcome.PRE_REQUEST_FAILURE,
            "SMTP rejected the operation with status 535",
        )

    monkeypatch.setattr("app.routes.email_provider.send_email", _fail_send)
    r_fail = client.post(
        "/api/email-provider/test",
        headers=headers,
        json={
            "to_email": "smtp-test-admin@example.com",
            "subject": "Test",
            "body": "Hello",
        },
    )
    assert r_fail.status_code == 502
    assert "pre_request_failure" in r_fail.json()["detail"]
    assert "secret-app-password" not in r_fail.text

    # Success path: mocked send_email returns EmailSendResult
    monkeypatch.setattr(
        "app.routes.email_provider.send_email",
        lambda **_kwargs: EmailSendResult(rfc_message_id="<test-msg@example.com>"),
    )
    r_ok = client.post(
        "/api/email-provider/test",
        headers=headers,
        json={
            "to_email": "smtp-test-admin@example.com",
            "subject": "Test",
            "body": "Hello",
        },
    )
    assert r_ok.status_code == 200


def test_smtp_test_email_restricts_recipient_rate_limits_and_fails_closed(mailbox_pg_env, monkeypatch):
    SessionLocal = mailbox_pg_env
    fake_redis = _FakeRedis()
    monkeypatch.setattr("app.services.rate_limiter.RedisService.get_client", staticmethod(lambda: fake_redis))
    monkeypatch.setattr("app.services.rate_limiter._bucket_key", lambda scope, identity: f"rate:{scope}:{identity}:fixed")

    with SessionLocal() as db:
        admin = _create_admin(db, email="owner-only@example.com")

    client = TestClient(app)
    headers = _auth_header(admin)

    assert client.post(
        "/api/email-provider/connect",
        headers=headers,
        json={
            "provider_type": "smtp",
            "from_name": "Admin",
            "from_email": "owner-only@example.com",
            "smtp_host": "smtp.gmail.com",
            "smtp_port": 587,
            "smtp_username": "owner-only@example.com",
            "smtp_password": "secret-app-password",
        },
    ).status_code == 200

    sent_recipients: list[str] = []

    def _capture_send(**kwargs):
        sent_recipients.append(kwargs["to_email"])
        return EmailSendResult(rfc_message_id="<test-msg@example.com>")

    monkeypatch.setattr("app.routes.email_provider.send_email", _capture_send)

    # 1. Arbitrary external recipient is rejected with 403 and never sent
    r_arbitrary = client.post(
        "/api/email-provider/test",
        headers=headers,
        json={"to_email": "victim@external.com", "subject": "Test", "body": "Hi"},
    )
    assert r_arbitrary.status_code == 403
    assert sent_recipients == []

    # 2. 3 requests to authenticated user's own email succeed (rate limit = 3/60s)
    # Note: the rejected 403 above already consumed 1 of the 3 rate-limit slots, so 2 more succeed, then 4th -> 429
    for _ in range(2):
        r_ok = client.post(
            "/api/email-provider/test",
            headers=headers,
            json={"to_email": "owner-only@example.com", "subject": "Test", "body": "Hi"},
        )
        assert r_ok.status_code == 200
    assert sent_recipients == ["owner-only@example.com", "owner-only@example.com"]

    # 3. 4th request within 60s returns 429 without sending
    r_limited = client.post(
        "/api/email-provider/test",
        headers=headers,
        json={"to_email": "owner-only@example.com", "subject": "Test", "body": "Hi"},
    )
    assert r_limited.status_code == 429
    assert len(sent_recipients) == 2

    # 4. Redis unavailable fails closed with 503 without sending
    monkeypatch.setattr("app.services.rate_limiter.RedisService.get_client", staticmethod(lambda: None))
    r_redis_down = client.post(
        "/api/email-provider/test",
        headers=headers,
        json={"to_email": "owner-only@example.com", "subject": "Test", "body": "Hi"},
    )
    assert r_redis_down.status_code == 503
    assert len(sent_recipients) == 2


def test_invite_failure_diagnostics_log_safe_metadata_without_secrets(mailbox_pg_env, monkeypatch, caplog):
    SessionLocal = mailbox_pg_env
    secret_password = "super-secret-smtp-password"
    secret_invite_token = "raw-invite-token-must-never-appear-in-logs"

    with SessionLocal() as db:
        admin = _create_admin(db, email="diag-admin@example.com")
        provider = EmailProviderSettings(
            user_id=admin.id,
            provider_type=ProviderType.SMTP,
            from_name="Admin",
            from_email="diag-admin@example.com",
            smtp_host="smtp.gmail.com",
            smtp_port=587,
            smtp_username="diag-admin@example.com",
            smtp_password_encrypted=secret_password,
        )
        db.add(provider)
        db.commit()

        monkeypatch.setattr("app.config.settings.ENVIRONMENT", "production")

        def _raise_smtp_error(**_kwargs):
            try:
                raise TimeoutError("timed out")
            except TimeoutError as inner:
                raise ProviderSendError(
                    ProviderOutcome.PRE_REQUEST_FAILURE,
                    "SMTP transport failed: timed out",
                    retryable=True,
                ) from inner

        monkeypatch.setattr("app.services.early_access_service.send_email", _raise_smtp_error)

        from app.services import early_access_service

        logged_messages: list[str] = []
        monkeypatch.setattr(
            early_access_service.logger,
            "warning",
            lambda msg, *args, **_kw: logged_messages.append(msg % args if args else str(msg)),
        )
        delivery_status, dev_link = _deliver_invite_email(
            db=db,
            admin_user=admin,
            recipient_email="applicant@example.com",
            recipient_name="Applicant",
            invite_url=f"https://app.example.com/accept-invite?token={secret_invite_token}",
            expires_hours=72,
        )

    assert delivery_status == "delivery_failed"
    assert dev_link is None
    log_text = "\n".join(logged_messages)
    assert "outcome=pre_request_failure" in log_text
    assert "cause=TimeoutError" in log_text
    assert secret_password not in log_text
    assert secret_invite_token not in log_text
