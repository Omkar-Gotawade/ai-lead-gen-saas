"""Phase C1 tests: User RBAC, suspended-account rejection, EarlyAccessApplication model, admin bootstrap, and migration 020."""

from __future__ import annotations

import argparse
import os
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.database import Base, get_db
from app.models.early_access import EarlyAccessApplication
from app.models.user import User
from app.services.auth import AuthService, get_current_user, require_admin
from main import app
from scripts import cbe_compatibility_gate as gate
from scripts.bootstrap_admins import bootstrap_admin_users

_BACKEND_DIR = Path(__file__).resolve().parents[1]
_TEST_ENV_VARS = (
    "PROSARIO_GATE_MODE",
    "PROSARIO_GATE_DATABASE_URL",
    "PROSARIO_GATE_APPROVED_DATABASE_NAME",
    "PROSARIO_GATE_APPROVED_SCHEMA",
    "PROSARIO_GATE_APPROVED_SERVER_ID",
    "PROSARIO_GATE_TEST_RUN_ID",
)


@compiles(PG_UUID, "sqlite")
def _compile_pg_uuid_sqlite(_element, _compiler, **_kw) -> str:
    return "CHAR(36)"


@compiles(JSONB, "sqlite")
def _compile_pg_jsonb_sqlite(_element, _compiler, **_kw) -> str:
    return "JSON"


@pytest.fixture
def c1_env():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    User.__table__.create(bind=engine)
    EarlyAccessApplication.__table__.create(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()

    auth = AuthService(db)
    pw_hash = auth.get_password_hash("StrongPass123!")
    normal_user = User(id=uuid4(), email="user@example.com", hashed_password=pw_hash, full_name="Normal User")
    admin_user = User(id=uuid4(), email="admin@example.com", hashed_password=pw_hash, full_name="Admin User", role="admin")
    suspended_user = User(id=uuid4(), email="suspended@example.com", hashed_password=pw_hash, full_name="Suspended", is_active=False)
    suspended_admin = User(id=uuid4(), email="sadmin@example.com", hashed_password=pw_hash, full_name="Susp Admin", role="admin", is_active=False)
    db.add_all([normal_user, admin_user, suspended_user, suspended_admin])
    db.commit()

    def _override_get_db():
        try:
            yield db
        finally:
            pass

    @app.get("/_test/c1-admin-only")
    def _test_admin_route(admin: User = Depends(require_admin)):
        return {"id": str(admin.id), "role": admin.role}

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "db": db,
                "auth": auth,
                "normal_user": normal_user,
                "admin_user": admin_user,
                "suspended_user": suspended_user,
                "suspended_admin": suspended_admin,
            }
    finally:
        app.routes[:] = [r for r in app.routes if getattr(r, "path", None) != "/_test/c1-admin-only"]
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_user_defaults_and_admin_rbac(c1_env) -> None:
    client = c1_env["client"]
    auth = c1_env["auth"]
    normal_user = c1_env["normal_user"]
    admin_user = c1_env["admin_user"]
    suspended_user = c1_env["suspended_user"]
    suspended_admin = c1_env["suspended_admin"]

    assert normal_user.role == "user"
    assert normal_user.is_active is True

    # Active admin permitted
    admin_tok = auth.create_access_token({"sub": admin_user.email})
    ok = client.get("/_test/c1-admin-only", headers={"Authorization": f"Bearer {admin_tok}"})
    assert ok.status_code == 200
    assert ok.json()["role"] == "admin"

    # Normal user gets 403 on admin dependency
    user_tok = auth.create_access_token({"sub": normal_user.email})
    assert client.get("/_test/c1-admin-only", headers={"Authorization": f"Bearer {user_tok}"}).status_code == 403
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {user_tok}"}).status_code == 200

    # Suspended admin and suspended user rejected everywhere
    susp_admin_tok = auth.create_access_token({"sub": suspended_admin.email})
    assert client.get("/_test/c1-admin-only", headers={"Authorization": f"Bearer {susp_admin_tok}"}).status_code == 403
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {susp_admin_tok}"}).status_code == 403

    susp_user_tok = auth.create_access_token({"sub": suspended_user.email})
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {susp_user_tok}"}).status_code == 403

    login_resp = client.post("/auth/login", json={"email": suspended_user.email, "password": "StrongPass123!"})
    assert login_resp.status_code == 403

    refresh_tok = auth.create_refresh_token({"sub": suspended_user.email})
    refresh_resp = client.post("/auth/refresh", json={"refresh_token": refresh_tok})
    assert refresh_resp.status_code == 403


def test_early_access_model_uniqueness_and_nullable_fks(c1_env) -> None:
    db = c1_env["db"]
    admin_user = c1_env["admin_user"]
    normal_user = c1_env["normal_user"]

    app1 = EarlyAccessApplication(
        id=uuid4(),
        email="  Founder@Acme.Example ",
        full_name="Founder One",
        company_name="Acme",
        role="CEO",
        use_case="Outbound sales",
    )
    db.add(app1)
    db.commit()
    db.refresh(app1)

    assert app1.email == "founder@acme.example"
    assert app1.status == "pending"
    assert app1.reviewed_by is None
    assert app1.user_id is None

    # Duplicate normalized email rejected
    dup = EarlyAccessApplication(id=uuid4(), email="founder@acme.example", full_name="Dup")
    db.add(dup)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    # Nullable reviewer and user FKs link cleanly
    app1.status = "activated"
    app1.reviewed_by = admin_user.id
    app1.reviewed_at = datetime.utcnow()
    app1.user_id = normal_user.id
    db.commit()
    db.refresh(app1)
    assert app1.reviewed_by == admin_user.id
    assert app1.user_id == normal_user.id


def test_admin_bootstrap_idempotent_and_existing_users_only(c1_env) -> None:
    db = c1_env["db"]
    res1 = bootstrap_admin_users(db, " User@Example.com , missing@example.com , admin@example.com ")
    assert res1["promoted"] == ["user@example.com"]
    assert res1["already_admin"] == ["admin@example.com"]
    assert res1["not_found"] == ["missing@example.com"]

    # Idempotent re-run
    res2 = bootstrap_admin_users(db, "user@example.com")
    assert res2["promoted"] == []
    assert res2["already_admin"] == ["user@example.com"]
    assert db.query(User).filter(User.email == "missing@example.com").first() is None


def _pg_alembic_cfg(config: gate.GateConfig, schema: str) -> Config:
    raw_url = config.database_url.render_as_string(hide_password=False)
    cmd_opts = argparse.Namespace(x=[f"database_url={raw_url}", f"schema={schema}"])
    cfg = Config(str(_BACKEND_DIR / "alembic.ini"), cmd_opts=cmd_opts)
    cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", raw_url.replace("%", "%%"))
    return cfg


@pytest.fixture
def isolated_020_schema():
    configured = [os.environ.get(name) for name in _TEST_ENV_VARS]
    if not any(configured):
        pytest.skip("PostgreSQL 020 migration tests require PROSARIO_GATE_* env vars.")
    config = gate.load_config()
    assert config.mode == "test"
    assert config.approved_database_name.casefold() != gate.FORBIDDEN_DATABASE

    engine = create_engine(config.database_url, pool_pre_ping=True)
    with engine.connect() as conn:
        with conn.begin():
            gate.verify_database_identity(conn, config, require_schema=False)

    run_hex = UUID(config.test_run_id).hex
    schema = f"prosario_gate_{run_hex}_{uuid4().hex[:10]}"
    with engine.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    try:
        yield engine, config, schema
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        engine.dispose()


def test_postgres_019_to_020_and_fresh_install_zero_drift(isolated_020_schema) -> None:
    engine, config, schema = isolated_020_schema
    cfg = _pg_alembic_cfg(config, schema)

    # 1. Upgrade fresh schema to 019, insert an existing user, then upgrade to 020
    command.upgrade(cfg, "019_merge_onboarding")
    existing_id = uuid4()
    with engine.begin() as conn:
        conn.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        conn.execute(
            text(
                "INSERT INTO users (id, email, hashed_password, full_name, created_at) "
                "VALUES (:id, 'legacy@example.com', 'hash', 'Legacy User', now())"
            ),
            {"id": existing_id},
        )

    command.upgrade(cfg, "020_early_access_and_quotas")

    with engine.connect() as conn:
        conn.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        row = conn.execute(
            text("SELECT role, is_active FROM users WHERE id = :id"),
            {"id": existing_id},
        ).one()
        assert row == ("user", True)

        tables = set(inspect(conn).get_table_names(schema=schema)) - {"alembic_version"}
        assert "early_access_applications" in tables
        assert tables == set(Base.metadata.tables)

    command.upgrade(cfg, "021_atomic_quotas")
    with engine.connect() as conn2:
        conn2.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        ctx = MigrationContext.configure(
            conn2,
            opts={
                "version_table_schema": schema,
                "include_object": lambda _o, name, type_, _r, _c: not (type_ == "table" and name == "alembic_version"),
            },
        )
        assert compare_metadata(ctx, Base.metadata) == []
