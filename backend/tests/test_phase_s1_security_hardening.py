"""Phase S1 isolated PostgreSQL integration & unit tests for Security Hardening."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from starlette.datastructures import Headers

import app.models  # noqa: F401
from app.database import get_db
from app.models.lead import Lead
from app.models.org_quota import OrgQuota
from app.models.user import User
from app.services.auth import AuthService
from app.services.quota import lock_org_quota
from app.services import rate_limiter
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


class _FakePipeline:
    def __init__(self, client: "_FakeRedis"):
        self._client = client
        self._ops = []

    def incr(self, key: str, amount: int = 1):
        self._ops.append(("incr", key, amount))
        return self

    def expire(self, key: str, seconds: int, nx: bool = False):
        self._ops.append(("expire", key, seconds, nx))
        return self

    def execute(self):
        results = []
        for op in self._ops:
            if op[0] == "incr":
                results.append(self._client.incr(op[1], op[2]))
            elif op[0] == "expire":
                results.append(self._client.expire(op[1], op[2], nx=op[3]))
        self._ops.clear()
        return results


class _FakeRedis:
    def __init__(self):
        self.store: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    def get(self, key: str):
        return self.store.get(key)

    def set(self, key: str, value: str, ex: int | None = None, nx: bool = False):
        if nx and key in self.store:
            return False
        self.store[key] = str(value)
        if ex is not None:
            self.ttls[key] = ex
        return True

    def incr(self, key: str, amount: int = 1) -> int:
        val = int(self.store.get(key, "0")) + amount
        self.store[key] = str(val)
        return val

    def expire(self, key: str, seconds: int, nx: bool = False) -> bool:
        if nx and key in self.ttls:
            return False
        self.ttls[key] = seconds
        return True

    def delete(self, *keys: str) -> int:
        removed = 0
        for key in keys:
            if key in self.store:
                del self.store[key]
                self.ttls.pop(key, None)
                removed += 1
        return removed

    def pipeline(self):
        return _FakePipeline(self)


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
        pytest.skip("PostgreSQL Phase S1 tests require PROSARIO_GATE_* env vars.")
    config = gate.load_config()
    assert config.mode == "test"
    assert config.approved_database_name.casefold() != gate.FORBIDDEN_DATABASE
    return config


@pytest.fixture
def s1_pg_env():
    config = _get_gate_config()
    base_engine = create_engine(config.database_url, pool_pre_ping=True)
    with base_engine.connect() as conn:
        with conn.begin():
            gate.verify_database_identity(conn, config, require_schema=False)

    run_hex = UUID(config.test_run_id).hex
    schema = f"prosario_s1_{run_hex}_{uuid4().hex[:10]}"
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


def _create_user(
    db,
    *,
    email: str,
    full_name: str = "Test User",
    password: str = "StrongPassword123!",
    daily_ai_generation_limit: int = 10,
) -> User:
    user = User(
        id=uuid4(),
        email=email,
        full_name=full_name,
        hashed_password=AuthService(db).get_password_hash(password),
        role="user",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    quota = lock_org_quota(db, user.id)
    quota.daily_ai_generation_limit = daily_ai_generation_limit
    db.commit()
    db.refresh(user)
    return user


def _create_lead(db, *, org_id: UUID, full_name: str = "Prospect Name", email: str | None = None) -> Lead:
    parts = full_name.split(" ", 1)
    lead = Lead(
        id=uuid4(),
        org_id=org_id,
        first_name=parts[0],
        last_name=parts[1] if len(parts) > 1 else "User",
        full_name=full_name,
        email=email or f"{uuid4().hex[:8]}@example.com",
        company="Example Corp",
        linkedin_url="https://linkedin.com/in/example",
    )
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return lead


def _auth_header(user: User) -> dict[str, str]:
    token = AuthService(None).create_access_token(data={"sub": user.email})
    return {"Authorization": f"Bearer {token}"}


def test_enrichment_and_linkedin_enrich_exhaust_quota_and_prevent_duplicates(s1_pg_env, monkeypatch):
    SessionLocal = s1_pg_env
    fake_redis = _FakeRedis()
    monkeypatch.setattr("app.services.rate_limiter.RedisService.get_client", staticmethod(lambda: fake_redis))
    monkeypatch.setattr("app.routes.leads.RedisService.get_client", staticmethod(lambda: fake_redis))

    enrich_delay = MagicMock()
    monkeypatch.setattr("app.routes.leads.enrich_lead_task.delay", enrich_delay)
    monkeypatch.setattr("app.config.settings.ENRICHMENT_API_KEY", "test-enrichment-key", raising=False)
    monkeypatch.setattr(
        "app.services.linkedin_enrichment.enrich_linkedin_profile",
        lambda *_args, **_kwargs: {"success": True, "job_title": "Founder", "linkedin_headline": "Building Prosario"},
    )

    with SessionLocal() as db:
        user = _create_user(db, email="enrich-limit@example.com", daily_ai_generation_limit=2)
        lead_1 = _create_lead(db, org_id=user.id, full_name="Lead One")
        lead_2 = _create_lead(db, org_id=user.id, full_name="Lead Two")
        lead_3 = _create_lead(db, org_id=user.id, full_name="Lead Three")
        other_user = _create_user(db, email="other-owner@example.com", daily_ai_generation_limit=5)
        foreign_lead = _create_lead(db, org_id=other_user.id, full_name="Foreign Lead")

    client = TestClient(app)

    # Ownership check before quota consumption
    resp_foreign = client.post(f"/leads/{foreign_lead.id}/enrich", headers=_auth_header(user))
    assert resp_foreign.status_code == 404

    # First enrich succeeds and consumes 1 AI generation
    resp1 = client.post(f"/leads/{lead_1.id}/enrich", headers=_auth_header(user))
    assert resp1.status_code == 202
    assert enrich_delay.call_count == 1

    # Duplicate enrich on same lead within 60s returns 409 without consuming extra quota
    resp_dup = client.post(f"/leads/{lead_1.id}/enrich", headers=_auth_header(user))
    assert resp_dup.status_code == 409
    assert enrich_delay.call_count == 1

    # LinkedIn enrich on lead_2 consumes the 2nd (final) AI generation
    resp2 = client.post(
        f"/leads/{lead_2.id}/linkedin-enrich?linkedin_url=https://linkedin.com/in/example",
        headers=_auth_header(user),
    )
    assert resp2.status_code == 200
    assert enrich_delay.call_count == 1

    # 3rd enrichment is blocked by quota (429)
    resp3 = client.post(f"/leads/{lead_3.id}/enrich", headers=_auth_header(user))
    assert resp3.status_code == 429
    assert enrich_delay.call_count == 1

    with SessionLocal() as db:
        quota = db.query(OrgQuota).filter(OrgQuota.org_id == user.id).one()
        assert quota.ai_generations_today == 2
        assert quota.ai_reserved_today == 0


def test_verification_and_bulk_verify_quota_accounting_and_ownership(s1_pg_env, monkeypatch):
    SessionLocal = s1_pg_env
    fake_redis = _FakeRedis()
    monkeypatch.setattr("app.services.rate_limiter.RedisService.get_client", staticmethod(lambda: fake_redis))
    monkeypatch.setattr("app.routes.verification.RedisService.get_client", staticmethod(lambda: fake_redis))

    verify_delay = MagicMock()
    bulk_delay = MagicMock()
    monkeypatch.setattr("app.workers.verification_worker.verify_lead_task.delay", verify_delay)
    monkeypatch.setattr("app.workers.verification_worker.bulk_verify_leads_task.delay", bulk_delay)

    with SessionLocal() as db:
        user = _create_user(db, email="verify-limit@example.com", daily_ai_generation_limit=3)
        lead_1 = _create_lead(db, org_id=user.id, full_name="Verify One")
        lead_2 = _create_lead(db, org_id=user.id, full_name="Verify Two")
        lead_3 = _create_lead(db, org_id=user.id, full_name="Verify Three")
        lead_4 = _create_lead(db, org_id=user.id, full_name="Verify Four")

    client = TestClient(app)

    # Single verify consumes 1
    r1 = client.post(f"/api/leads/{lead_1.id}/verify", headers=_auth_header(user))
    assert r1.status_code == 200
    assert verify_delay.call_count == 1

    # Duplicate single verify within 60s returns 409
    r_dup = client.post(f"/api/leads/{lead_1.id}/verify", headers=_auth_header(user))
    assert r_dup.status_code == 409

    # Bulk verify with 3 unique leads (and 1 duplicate ID) needs 3, but only 2 remain -> 429
    r_bulk_over = client.post(
        "/api/leads/bulk-verify",
        headers=_auth_header(user),
        json={"lead_ids": [str(lead_2.id), str(lead_3.id), str(lead_4.id), str(lead_2.id)]},
    )
    assert r_bulk_over.status_code == 429
    assert bulk_delay.call_count == 0

    # Bulk verify with 2 unique leads (plus 1 duplicate in payload) consumes exactly 2
    r_bulk_ok = client.post(
        "/api/leads/bulk-verify",
        headers=_auth_header(user),
        json={"lead_ids": [str(lead_2.id), str(lead_3.id), str(lead_2.id)]},
    )
    assert r_bulk_ok.status_code == 200
    assert r_bulk_ok.json()["message"] == "Queued 2 leads for verification"
    assert bulk_delay.call_count == 1

    with SessionLocal() as db:
        quota = db.query(OrgQuota).filter(OrgQuota.org_id == user.id).one()
        assert quota.ai_generations_today == 3
        assert quota.ai_reserved_today == 0


def test_celery_enqueue_failure_rolls_back_quota_and_clears_dedup(s1_pg_env, monkeypatch):
    SessionLocal = s1_pg_env
    fake_redis = _FakeRedis()
    monkeypatch.setattr("app.services.rate_limiter.RedisService.get_client", staticmethod(lambda: fake_redis))
    monkeypatch.setattr("app.routes.leads.RedisService.get_client", staticmethod(lambda: fake_redis))
    monkeypatch.setattr("app.routes.verification.RedisService.get_client", staticmethod(lambda: fake_redis))

    def _boom(*_args, **_kwargs):
        raise RuntimeError("broker down")

    monkeypatch.setattr("app.routes.leads.enrich_lead_task.delay", _boom)
    monkeypatch.setattr("app.workers.verification_worker.bulk_verify_leads_task.delay", _boom)

    with SessionLocal() as db:
        user = _create_user(db, email="rollback@example.com", daily_ai_generation_limit=2)
        lead_1 = _create_lead(db, org_id=user.id, full_name="Rollback Lead 1")
        lead_2 = _create_lead(db, org_id=user.id, full_name="Rollback Lead 2")

    client = TestClient(app)

    resp_enrich = client.post(f"/leads/{lead_1.id}/enrich", headers=_auth_header(user))
    assert resp_enrich.status_code == 503

    # Dedup key must be cleared on enqueue failure so immediate retry works once broker recovers
    resp_bulk = client.post(
        "/api/leads/bulk-verify",
        headers=_auth_header(user),
        json={"lead_ids": [str(lead_1.id), str(lead_2.id)]},
    )
    assert resp_bulk.status_code == 503

    with SessionLocal() as db:
        quota = db.query(OrgQuota).filter(OrgQuota.org_id == user.id).one()
        assert quota.ai_generations_today == 0
        assert quota.ai_reserved_today == 0

    # Now broker recovers -> retry on lead_1 succeeds
    ok_delay = MagicMock()
    monkeypatch.setattr("app.routes.leads.enrich_lead_task.delay", ok_delay)
    resp_retry = client.post(f"/leads/{lead_1.id}/enrich", headers=_auth_header(user))
    assert resp_retry.status_code == 202
    assert ok_delay.call_count == 1


def test_concurrent_enrichment_requests_do_not_exceed_quota(s1_pg_env, monkeypatch):
    SessionLocal = s1_pg_env
    fake_redis = _FakeRedis()
    monkeypatch.setattr("app.services.rate_limiter.RedisService.get_client", staticmethod(lambda: fake_redis))
    monkeypatch.setattr("app.routes.leads.RedisService.get_client", staticmethod(lambda: fake_redis))
    monkeypatch.setattr("app.routes.leads.enrich_lead_task.delay", MagicMock())

    with SessionLocal() as db:
        user = _create_user(db, email="concurrent-s1@example.com", daily_ai_generation_limit=2)
        leads = [_create_lead(db, org_id=user.id, full_name=f"Concurrent {i}") for i in range(6)]
        headers = _auth_header(user)
        lead_ids = [str(l.id) for l in leads]

    def _hit(lid: str) -> int:
        with TestClient(app) as c:
            return c.post(f"/leads/{lid}/enrich", headers=headers).status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        statuses = list(pool.map(_hit, lead_ids))

    assert statuses.count(202) == 2
    assert statuses.count(429) == 4

    with SessionLocal() as db:
        quota = db.query(OrgQuota).filter(OrgQuota.org_id == user.id).one()
        assert quota.ai_generations_today == 2
        assert quota.ai_reserved_today == 0


def test_ai_generate_scope_defined_and_enforced(s1_pg_env, monkeypatch):
    assert "ai_generate" in rate_limiter.LIMITS
    SessionLocal = s1_pg_env
    fake_redis = _FakeRedis()
    monkeypatch.setattr("app.services.rate_limiter.RedisService.get_client", staticmethod(lambda: fake_redis))
    monkeypatch.setattr("app.services.rate_limiter._bucket_key", lambda scope, identity: f"rate:{scope}:{identity}:fixed")
    monkeypatch.setattr("app.routes.campaigns.enforce_rate_limit", rate_limiter.enforce_rate_limit)

    with SessionLocal() as db:
        user = _create_user(db, email="ai-gen@example.com", daily_ai_generation_limit=50)

    # Pre-fill the ai_generate bucket to its limit so the next call returns 429
    limit, _ = rate_limiter.LIMITS["ai_generate"]
    for _ in range(limit):
        rate_limiter.enforce_rate_limit("ai_generate", str(user.id))

    client = TestClient(app)
    resp = client.post(
        "/api/campaigns/generate-sequence",
        headers=_auth_header(user),
        json={
            "campaign_name": "Test Campaign",
            "product_name": "Prosario",
            "product_description": "B2B outreach",
            "target_audience": "Founders",
            "campaign_goal": "Book demos",
            "tone": "professional",
            "number_of_steps": 3,
        },
    )
    assert resp.status_code == 429


def test_login_rate_limiting_ip_account_and_trusted_proxy_extraction(s1_pg_env, monkeypatch):
    SessionLocal = s1_pg_env
    fake_redis = _FakeRedis()
    monkeypatch.setattr("app.services.rate_limiter.RedisService.get_client", staticmethod(lambda: fake_redis))
    monkeypatch.setattr("app.services.rate_limiter._bucket_key", lambda scope, identity: f"rate:{scope}:{identity}:fixed")

    with SessionLocal() as db:
        _create_user(db, email="login-target@example.com", password="CorrectPassword123!")

    client = TestClient(app)

    # 5 failed logins from same client/account hit login_ip_account (5/60) -> 6th returns 429
    for _ in range(5):
        r = client.post(
            "/auth/login",
            json={"email": "login-target@example.com", "password": "WrongPassword!"},
        )
        assert r.status_code == 401

    r_limited = client.post(
        "/auth/login",
        json={"email": "login-target@example.com", "password": "CorrectPassword123!"},
    )
    assert r_limited.status_code == 429

    # Untrusted public peer cannot spoof X-Forwarded-For to bypass IP rate limit
    untrusted_req = SimpleNamespace(
        client=SimpleNamespace(host="8.8.8.8"),
        headers=Headers({"X-Forwarded-For": "198.51.100.1", "CF-Connecting-IP": "198.51.100.2"}),
    )
    assert rate_limiter.get_client_ip(untrusted_req) == "8.8.8.8"

    # Trusted proxy peer honors X-Forwarded-For right-to-left skipping internal hops
    trusted_req = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers=Headers({"X-Forwarded-For": "9.9.9.9, 10.0.0.1"}),
    )
    assert rate_limiter.get_client_ip(trusted_req) == "9.9.9.9"


def test_trusted_proxy_cgnat_and_cloudflare_header_validation(monkeypatch):
    # 1. CGNAT range (100.64.0.0/10) is recognized as an internal trusted proxy hop
    assert rate_limiter._is_trusted_proxy_ip("100.64.0.1") is True
    assert rate_limiter._is_trusted_proxy_ip("100.127.255.254") is True
    assert rate_limiter._is_trusted_proxy_ip("100.63.255.254") is False
    assert rate_limiter._is_trusted_proxy_ip("8.8.8.8") is False

    # 2. Ordinary private/loopback proxy addresses extract rightmost non-proxy XFF IP
    for proxy_ip in ("127.0.0.1", "10.0.0.5", "172.16.0.1", "100.64.12.34"):
        req = SimpleNamespace(
            client=SimpleNamespace(host=proxy_ip),
            headers=Headers({"X-Forwarded-For": "1.2.3.4, 9.9.9.9, 10.0.0.2"}),
        )
        assert rate_limiter.get_client_ip(req) == "9.9.9.9"

    # 3. Private/CGNAT proxy (Railway without Cloudflare) MUST NOT trust forged CF-Connecting-IP
    railway_direct_req = SimpleNamespace(
        client=SimpleNamespace(host="100.64.0.10"),
        headers=Headers({
            "CF-Connecting-IP": "1.1.1.1",
            "X-Forwarded-For": "2.2.2.2, 9.9.9.9",
        }),
    )
    assert rate_limiter.get_client_ip(railway_direct_req) == "9.9.9.9"

    # 4. Public untrusted peer forging CF-Connecting-IP and X-Forwarded-For is ignored
    public_spoof_req = SimpleNamespace(
        client=SimpleNamespace(host="8.8.4.4"),
        headers=Headers({
            "CF-Connecting-IP": "1.1.1.1",
            "X-Forwarded-For": "2.2.2.2",
        }),
    )
    assert rate_limiter.get_client_ip(public_spoof_req) == "8.8.4.4"

    # 5. Verified Cloudflare direct peer trusts valid CF-Connecting-IP
    cf_direct_req = SimpleNamespace(
        client=SimpleNamespace(host="173.245.48.10"),
        headers=Headers({
            "CF-Connecting-IP": "9.9.9.9",
            "X-Forwarded-For": "2.2.2.2, 9.9.9.9",
        }),
    )
    assert rate_limiter.get_client_ip(cf_direct_req) == "9.9.9.9"

    # 6. Cloudflare -> Railway (CGNAT internal peer, Cloudflare hop in XFF) trusts CF-Connecting-IP
    cf_via_railway_req = SimpleNamespace(
        client=SimpleNamespace(host="100.64.0.25"),
        headers=Headers({
            "CF-Connecting-IP": "9.9.9.9",
            "X-Forwarded-For": "2.2.2.2, 9.9.9.9, 104.16.1.5",
        }),
    )
    assert rate_limiter.get_client_ip(cf_via_railway_req) == "9.9.9.9"

    # 7. Configurable TRUSTED_CLOUDFLARE_PROXIES env override works cleanly
    monkeypatch.setenv("TRUSTED_CLOUDFLARE_PROXIES", "45.67.89.0/24")
    custom_cf_req = SimpleNamespace(
        client=SimpleNamespace(host="100.64.0.25"),
        headers=Headers({
            "CF-Connecting-IP": "9.9.9.9",
            "X-Forwarded-For": "9.9.9.9, 45.67.89.12",
        }),
    )
    assert rate_limiter.get_client_ip(custom_cf_req) == "9.9.9.9"
    monkeypatch.delenv("TRUSTED_CLOUDFLARE_PROXIES", raising=False)

    # 8. Missing or malformed proxy headers fail safely back to peer_ip
    malformed_req = SimpleNamespace(
        client=SimpleNamespace(host="100.64.0.25"),
        headers=Headers({
            "CF-Connecting-IP": "not-an-ip",
            "X-Forwarded-For": "garbage, 10.0.0.1",
        }),
    )
    assert rate_limiter.get_client_ip(malformed_req) == "100.64.0.25"

    missing_req = SimpleNamespace(client=SimpleNamespace(host="100.64.0.25"), headers=Headers({}))
    assert rate_limiter.get_client_ip(missing_req) == "100.64.0.25"


def test_login_fails_closed_503_when_redis_unavailable(s1_pg_env, monkeypatch):
    SessionLocal = s1_pg_env
    monkeypatch.setattr("app.services.rate_limiter.RedisService.get_client", staticmethod(lambda: None))

    with SessionLocal() as db:
        _create_user(db, email="redis-down@example.com", password="CorrectPassword123!")

    client = TestClient(app)
    resp = client.post(
        "/auth/login",
        json={"email": "redis-down@example.com", "password": "CorrectPassword123!"},
    )
    assert resp.status_code == 503


def test_change_password_rejects_short_password_server_side(s1_pg_env):
    SessionLocal = s1_pg_env
    with SessionLocal() as db:
        user = _create_user(db, email="pw-min@example.com", password="StrongPassword123!")

    client = TestClient(app)
    resp = client.post(
        "/auth/change-password",
        headers=_auth_header(user),
        json={"old_password": "StrongPassword123!", "new_password": "short7"},
    )
    assert resp.status_code == 422
