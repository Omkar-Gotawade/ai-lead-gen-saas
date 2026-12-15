"""Isolated PostgreSQL 15 tests for migration 018_reconcile_schema."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import MetaData, create_engine, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import SQLAlchemyError

import app.models  # noqa: F401
from app.database import Base
from scripts import cbe_compatibility_gate as gate


_BACKEND_DIR = Path(__file__).resolve().parents[1]
_MIGRATION_018_PATH = _BACKEND_DIR / "alembic" / "versions" / "018_reconcile_schema.py"

_TEST_ENV_VARS = (
    "PROSARIO_GATE_MODE",
    "PROSARIO_GATE_DATABASE_URL",
    "PROSARIO_GATE_APPROVED_DATABASE_NAME",
    "PROSARIO_GATE_APPROVED_SCHEMA",
    "PROSARIO_GATE_APPROVED_SERVER_ID",
    "PROSARIO_GATE_TEST_RUN_ID",
)


def _load_018_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("m018_reconcile_schema", _MIGRATION_018_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _assert_isolated_alembic_target(alembic_cfg: Config, expected_config: gate.GateConfig) -> None:
    gate._validate_config(expected_config)
    raw_url = alembic_cfg.get_main_option("sqlalchemy.url")
    if not raw_url:
        raise ValueError("Alembic sqlalchemy.url is missing.")
    parsed_url = make_url(raw_url.replace("%%", "%"))
    if parsed_url.database and parsed_url.database.casefold() == gate.FORBIDDEN_DATABASE:
        raise ValueError("Refusing Alembic migration target: leadgen_db is forbidden.")
    if os.name == "nt" and (parsed_url.host or "").casefold() == "postgres":
        raise ValueError("Refusing Alembic migration target: host 'postgres' is invalid on Windows.")

    run_hex = UUID(expected_config.test_run_id or "").hex
    expected_db = f"prosario_cbe_gate_test_{run_hex}"
    if parsed_url.database != expected_db or parsed_url.database != expected_config.approved_database_name:
        raise ValueError("Alembic target database does not match the approved isolated test database.")

    cmd_opts = getattr(alembic_cfg, "cmd_opts", None)
    x_items = list(getattr(cmd_opts, "x", None) or [])
    x_map = dict(item.split("=", 1) for item in x_items if "=" in item)
    if x_map.get("database_url") != expected_config.database_url.render_as_string(hide_password=False):
        raise ValueError("Alembic -x database_url does not match the isolated test URL.")
    if x_map.get("schema") != expected_config.approved_schema:
        raise ValueError("Alembic -x schema does not match the isolated test schema.")


def _alembic_config(config: gate.GateConfig, schema: str) -> Config:
    raw_url = config.database_url.render_as_string(hide_password=False)
    cmd_opts = argparse.Namespace(x=[f"database_url={raw_url}", f"schema={schema}"])
    cfg = Config(str(_BACKEND_DIR / "alembic.ini"), cmd_opts=cmd_opts)
    cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", raw_url.replace("%", "%%"))
    _assert_isolated_alembic_target(cfg, config)
    return cfg


@pytest.fixture(scope="session")
def isolated_018_db() -> Iterator[tuple[Engine, gate.GateConfig]]:
    configured = [os.environ.get(name) for name in _TEST_ENV_VARS]
    if not any(configured):
        pytest.skip(
            "PostgreSQL 018 tests require an explicitly provisioned, empty "
            "isolated test database and all PROSARIO_GATE_* test identity settings."
        )
    if not all(configured):
        pytest.fail("PostgreSQL test identity configuration is incomplete.")

    try:
        config = gate.load_config()
    except gate.GateError:
        pytest.fail("PostgreSQL test identity configuration is invalid.")

    if config.mode != "test":
        pytest.fail("PostgreSQL 018 tests require PROSARIO_GATE_MODE=test.")
    if config.approved_database_name.casefold() == gate.FORBIDDEN_DATABASE:
        pytest.fail("Refusing to connect to leadgen_db.")

    run_hex = UUID(config.test_run_id or "").hex
    if config.approved_database_name != f"prosario_cbe_gate_test_{run_hex}":
        pytest.fail("Test database name must match prosario_cbe_gate_test_<run_hex>.")

    engine = create_engine(config.database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            with connection.begin():
                gate.verify_database_identity(connection, config, require_schema=False)
    except (gate.GateError, SQLAlchemyError):
        engine.dispose()
        pytest.fail("Isolated PostgreSQL test database identity could not be verified.")

    try:
        yield engine, config
    finally:
        engine.dispose()


@pytest.fixture
def isolated_018_schema(
    isolated_018_db: tuple[Engine, gate.GateConfig],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[Engine, gate.GateConfig, str]]:
    engine, base_config = isolated_018_db
    run_hex = UUID(base_config.test_run_id or "").hex
    schema = f"prosario_gate_{run_hex}_{uuid4().hex[:10]}"
    monkeypatch.setenv("PROSARIO_GATE_APPROVED_SCHEMA", schema)
    config = gate.load_config()

    try:
        with engine.begin() as connection:
            gate.verify_database_identity(connection, config, require_schema=False)
            connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    except SQLAlchemyError:
        pytest.fail("Could not prepare isolated PostgreSQL 018 test schema.")

    try:
        yield engine, config, schema
    finally:
        with engine.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def _upgrade_schema_to(engine: Engine, config: gate.GateConfig, schema: str, target: str) -> None:
    alembic_cfg = _alembic_config(config, schema)
    with engine.connect() as connection:
        with connection.begin():
            gate.verify_database_identity(connection, config, require_schema=False)
    command.upgrade(alembic_cfg, target)


def _create_create_all_like_cbe_schema(engine: Engine, schema: str) -> None:
    """Create a minimal create_all-originated schema at cbe53f97b98e without using create_all()."""
    with engine.begin() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        connection.exec_driver_sql(
            "CREATE TYPE campaignstatus AS ENUM ('DRAFT', 'ACTIVE', 'PAUSED', 'COMPLETED')"
        )
        connection.exec_driver_sql(
            "CREATE TYPE sendstatus AS ENUM ('QUEUED', 'SENT', 'FAILED')"
        )
        connection.exec_driver_sql(
            "CREATE TYPE providertype AS ENUM ('SMTP', 'SENDGRID')"
        )
        connection.exec_driver_sql(
            """
            CREATE TABLE alembic_version (
                version_num VARCHAR(32) NOT NULL PRIMARY KEY
            );
            INSERT INTO alembic_version (version_num) VALUES ('cbe53f97b98e');

            CREATE TABLE users (
                id UUID PRIMARY KEY,
                email VARCHAR NOT NULL UNIQUE,
                hashed_password VARCHAR NOT NULL,
                full_name VARCHAR NULL,
                created_at TIMESTAMP NOT NULL
            );
            CREATE TABLE companies (
                id UUID PRIMARY KEY,
                name VARCHAR(255) NOT NULL,
                domain VARCHAR(255) NOT NULL,
                website VARCHAR(500) NULL,
                industry VARCHAR(255) NULL,
                location VARCHAR(255) NULL,
                employee_range VARCHAR(100) NULL,
                description TEXT NULL,
                source VARCHAR(100) NULL,
                source_url VARCHAR(1000) NULL,
                created_at TIMESTAMP NOT NULL,
                updated_at TIMESTAMP NOT NULL
            );
            CREATE INDEX ix_companies_name ON companies (name);
            CREATE UNIQUE INDEX ix_companies_domain ON companies (domain);

            CREATE TABLE leads (
                id UUID PRIMARY KEY,
                org_id UUID NULL,
                first_name VARCHAR(100) NOT NULL,
                last_name VARCHAR(100) NOT NULL,
                full_name VARCHAR(200) NOT NULL,
                email VARCHAR(255) NOT NULL,
                company_id UUID NULL REFERENCES companies(id),
                company VARCHAR(255) NULL,
                title VARCHAR(255) NULL,
                industry VARCHAR(255) NULL,
                phone VARCHAR(50) NULL,
                source VARCHAR(100) NULL,
                source_url VARCHAR(1000) NULL,
                enriched_data JSONB NULL,
                linkedin_url VARCHAR(500) NULL,
                job_title VARCHAR(255) NULL,
                seniority VARCHAR(100) NULL,
                company_size VARCHAR(100) NULL,
                linkedin_headline VARCHAR(500) NULL,
                location VARCHAR(255) NULL,
                research_notes TEXT NULL,
                do_not_contact BOOLEAN NOT NULL,
                bounce_reason VARCHAR(255) NULL,
                bounced_at TIMESTAMP NULL,
                is_do_not_contact BOOLEAN NOT NULL DEFAULT false,
                dnc_reason VARCHAR(255) NULL,
                dnc_at TIMESTAMP NULL,
                email_status VARCHAR(50) NULL,
                email_confidence INTEGER NULL DEFAULT 0,
                email_source VARCHAR(100) NULL,
                contact_phone VARCHAR(100) NULL,
                linkedin_profile VARCHAR(1000) NULL,
                last_verified_at TIMESTAMP NULL,
                confidence_reasons JSONB NULL,
                send_eligibility VARCHAR(50) NULL,
                eligibility_reason VARCHAR(1000) NULL,
                created_at TIMESTAMP NOT NULL,
                CONSTRAINT uq_leads_org_email UNIQUE (org_id, email)
            );
            CREATE INDEX ix_leads_org_id ON leads (org_id);
            CREATE INDEX ix_leads_email ON leads (email);
            CREATE INDEX ix_leads_company_id ON leads (company_id);
            CREATE INDEX ix_leads_do_not_contact ON leads (do_not_contact);
            CREATE INDEX ix_leads_is_do_not_contact ON leads (is_do_not_contact);

            CREATE TABLE contact_emails (
                id UUID PRIMARY KEY,
                contact_id UUID NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
                email VARCHAR(255) NOT NULL,
                source VARCHAR(100) NOT NULL,
                status VARCHAR(50) NOT NULL,
                confidence VARCHAR(10) NULL,
                is_generic BOOLEAN NOT NULL,
                is_disposable BOOLEAN NOT NULL,
                domain_exists BOOLEAN NULL,
                mx_exists BOOLEAN NULL,
                verification_status VARCHAR(100) NULL,
                verification_reason VARCHAR(1000) NULL,
                verified_at TIMESTAMP NULL,
                normalized_email VARCHAR(255) NULL,
                syntax_valid BOOLEAN NULL,
                hunter_used BOOLEAN NOT NULL DEFAULT false,
                hunter_credit_used BOOLEAN NOT NULL DEFAULT false,
                hunter_checked_at TIMESTAMP NULL,
                created_at TIMESTAMP NOT NULL,
                updated_at TIMESTAMP NOT NULL
            );
            CREATE INDEX ix_contact_emails_contact_id ON contact_emails (contact_id);
            CREATE INDEX ix_contact_emails_email ON contact_emails (email);

            CREATE TABLE lead_scores (
                id UUID PRIMARY KEY,
                contact_id UUID NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
                person_confidence INTEGER NOT NULL,
                email_confidence INTEGER NOT NULL,
                overall_confidence INTEGER NOT NULL,
                send_eligibility VARCHAR(50) NOT NULL,
                reason VARCHAR(500) NULL,
                created_at TIMESTAMP NOT NULL,
                updated_at TIMESTAMP NOT NULL
            );
            CREATE INDEX ix_lead_scores_contact_id ON lead_scores (contact_id);

            CREATE TABLE campaigns (
                id UUID PRIMARY KEY,
                user_id UUID NOT NULL,
                name VARCHAR NOT NULL,
                description VARCHAR NULL,
                status campaignstatus NOT NULL,
                created_at TIMESTAMP NOT NULL,
                updated_at TIMESTAMP NOT NULL
            );
            CREATE TABLE campaign_leads (
                id UUID PRIMARY KEY,
                campaign_id UUID NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
                lead_id UUID NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
                status VARCHAR NOT NULL,
                current_step_index INTEGER NOT NULL,
                last_step_index INTEGER NOT NULL,
                last_sent_at TIMESTAMP NULL,
                next_run_at TIMESTAMP NULL,
                replied_at TIMESTAMP NULL,
                reply_message_id VARCHAR(255) NULL,
                stop_reason VARCHAR(100) NULL,
                created_at TIMESTAMP NOT NULL,
                updated_at TIMESTAMP NOT NULL
            );
            CREATE TABLE sequence_steps (
                id UUID PRIMARY KEY,
                campaign_id UUID NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
                step_index INTEGER NOT NULL,
                delay_days INTEGER NOT NULL,
                subject_template VARCHAR NOT NULL,
                body_template VARCHAR NOT NULL,
                stop_on_reply BOOLEAN NOT NULL,
                use_ai_generation BOOLEAN NOT NULL,
                ai_tone VARCHAR NULL,
                ai_goal VARCHAR NULL,
                product_description VARCHAR NULL,
                is_ai_generated BOOLEAN NOT NULL DEFAULT false,
                created_at TIMESTAMP NOT NULL,
                updated_at TIMESTAMP NOT NULL
            );
            CREATE TABLE email_provider_settings (
                id UUID PRIMARY KEY,
                user_id UUID NOT NULL,
                provider_type providertype NOT NULL,
                from_name VARCHAR NOT NULL,
                from_email VARCHAR NOT NULL,
                smtp_host VARCHAR NULL,
                smtp_port INTEGER NULL,
                smtp_username VARCHAR NULL,
                smtp_password_encrypted VARCHAR NULL,
                use_tls BOOLEAN NULL,
                use_ssl BOOLEAN NULL,
                sendgrid_api_key_encrypted VARCHAR NULL,
                created_at TIMESTAMP NULL,
                updated_at TIMESTAMP NULL
            );
            CREATE TABLE sending_logs (
                id UUID PRIMARY KEY,
                user_id UUID NOT NULL,
                lead_id UUID NULL,
                message_id VARCHAR NULL UNIQUE,
                campaign_id UUID NULL,
                step_index INTEGER NULL,
                provider_type VARCHAR NOT NULL,
                to_email VARCHAR NOT NULL,
                subject VARCHAR NOT NULL,
                body VARCHAR NULL,
                status sendstatus NOT NULL,
                error_message VARCHAR NULL,
                retry_count INTEGER NOT NULL DEFAULT 0,
                failed_at TIMESTAMP NULL,
                sent_at TIMESTAMP NULL,
                created_at TIMESTAMP NOT NULL
            );
            CREATE TABLE inbound_events (
                id UUID PRIMARY KEY,
                org_id UUID NOT NULL,
                provider VARCHAR(50) NOT NULL,
                event_type VARCHAR(50) NOT NULL,
                provider_payload JSON NOT NULL,
                parsed_from VARCHAR(255) NULL,
                parsed_to VARCHAR(255) NULL,
                parsed_subject VARCHAR(500) NULL,
                parsed_body_text VARCHAR NULL,
                parsed_message_id VARCHAR(255) NULL,
                parsed_in_reply_to VARCHAR(255) NULL,
                processed VARCHAR(20) NULL,
                processed_at TIMESTAMP NULL,
                processing_error VARCHAR NULL,
                created_at TIMESTAMP NOT NULL
            );
            CREATE INDEX idx_inbound_events_parsed_to ON inbound_events (parsed_to);
            CREATE INDEX ix_inbound_events_parsed_to ON inbound_events (parsed_to);

            CREATE TABLE org_quotas (
                id UUID PRIMARY KEY,
                org_id UUID NOT NULL UNIQUE,
                emails_sent_this_period INTEGER NOT NULL,
                period_start DATE NOT NULL,
                email_limit_per_period INTEGER NOT NULL,
                period_type VARCHAR(20) NOT NULL,
                created_at TIMESTAMP NOT NULL,
                updated_at TIMESTAMP NOT NULL
            );
            CREATE TABLE lead_tags (
                id UUID PRIMARY KEY,
                lead_id UUID NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
                tag VARCHAR(100) NOT NULL,
                created_at TIMESTAMP NOT NULL
            );
            CREATE TABLE lead_discovery_jobs (
                id UUID PRIMARY KEY,
                user_id UUID NULL,
                org_id UUID NULL,
                keywords VARCHAR(500) NOT NULL,
                location VARCHAR(200) NULL,
                industry VARCHAR(200) NULL,
                job_title VARCHAR(200) NULL,
                company_size VARCHAR(100) NULL,
                status VARCHAR(50) NOT NULL,
                domains_found INTEGER NULL,
                domains_crawled INTEGER NULL,
                leads_created INTEGER NULL,
                leads_sendable INTEGER NULL DEFAULT 0,
                leads_verify_required INTEGER NULL DEFAULT 0,
                leads_rejected INTEGER NULL DEFAULT 0,
                hunter_credits_used INTEGER NULL DEFAULT 0,
                error_message VARCHAR(1000) NULL,
                created_at TIMESTAMP NOT NULL,
                started_at TIMESTAMP NULL,
                completed_at TIMESTAMP NULL
            );
            CREATE TABLE discovered_domains (
                id UUID PRIMARY KEY,
                discovery_job_id UUID NOT NULL REFERENCES lead_discovery_jobs(id),
                domain VARCHAR(500) NOT NULL,
                source_url VARCHAR(1000) NULL,
                status VARCHAR(50) NOT NULL,
                company_name VARCHAR(500) NULL,
                company_description TEXT NULL,
                emails_found TEXT NULL,
                raw_content TEXT NULL,
                industry VARCHAR(255) NULL,
                employee_count VARCHAR(100) NULL,
                headquarters VARCHAR(500) NULL,
                logo_url VARCHAR(1000) NULL,
                linkedin_company_url VARCHAR(1000) NULL,
                phone VARCHAR(100) NULL,
                social_links TEXT NULL,
                decision_maker_name VARCHAR(255) NULL,
                decision_maker_title VARCHAR(255) NULL,
                decision_maker_linkedin VARCHAR(1000) NULL,
                decision_maker_source VARCHAR(255) NULL,
                best_email VARCHAR(255) NULL,
                email_status VARCHAR(50) NULL,
                email_confidence VARCHAR(10) NULL DEFAULT '0',
                email_source VARCHAR(100) NULL,
                send_eligibility VARCHAR(50) NULL,
                eligibility_reason VARCHAR(1000) NULL,
                confidence_reasons JSONB NULL,
                validation_data JSONB NULL,
                error_message VARCHAR(1000) NULL,
                created_at TIMESTAMP NOT NULL,
                crawled_at TIMESTAMP NULL
            );
            CREATE TABLE email_warmup_domains (
                id UUID PRIMARY KEY,
                org_id UUID NOT NULL,
                domain VARCHAR(500) NOT NULL,
                daily_limit INTEGER NOT NULL,
                warmup_day INTEGER NOT NULL,
                emails_sent_today INTEGER NOT NULL,
                last_reset_date TIMESTAMP NOT NULL,
                created_at TIMESTAMP NOT NULL,
                updated_at TIMESTAMP NOT NULL
            );
            """
        )


def test_alembic_config_rejects_leadgen_db_and_postgres_host_on_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_id = uuid4()
    run_hex = run_id.hex
    valid_url = f"postgresql://127.0.0.1:5432/prosario_cbe_gate_test_{run_hex}"
    schema = f"prosario_gate_{run_hex}_isolation"
    valid_config = gate.GateConfig(
        mode="test",
        database_url=make_url(valid_url),
        approved_database_name=f"prosario_cbe_gate_test_{run_hex}",
        approved_schema=schema,
        approved_server_id="123456789",
        test_run_id=str(run_id),
    )

    cfg = _alembic_config(valid_config, schema)
    assert cfg.get_main_option("sqlalchemy.url") == valid_url
    assert f"database_url={valid_url}" in cfg.cmd_opts.x
    assert f"schema={schema}" in cfg.cmd_opts.x

    # Deliberately supply leadgen_db
    bad_cfg = Config(
        str(_BACKEND_DIR / "alembic.ini"),
        cmd_opts=argparse.Namespace(x=[f"database_url=postgresql://127.0.0.1:5432/leadgen_db", f"schema={schema}"]),
    )
    bad_cfg.set_main_option("sqlalchemy.url", "postgresql://127.0.0.1:5432/leadgen_db")
    with pytest.raises(ValueError, match="leadgen_db is forbidden"):
        _assert_isolated_alembic_target(bad_cfg, valid_config)

    # Deliberately supply host 'postgres' on Windows
    monkeypatch.setattr(os, "name", "nt")
    pg_host_cfg = Config(
        str(_BACKEND_DIR / "alembic.ini"),
        cmd_opts=argparse.Namespace(
            x=[f"database_url=postgresql://postgres:5432/prosario_cbe_gate_test_{run_hex}", f"schema={schema}"]
        ),
    )
    pg_host_cfg.set_main_option(
        "sqlalchemy.url", f"postgresql://postgres:5432/prosario_cbe_gate_test_{run_hex}"
    )
    with pytest.raises(ValueError, match="host 'postgres'"):
        _assert_isolated_alembic_target(pg_host_cfg, valid_config)

    # Deliberately supply a mismatched database name
    other_cfg = Config(
        str(_BACKEND_DIR / "alembic.ini"),
        cmd_opts=argparse.Namespace(
            x=[f"database_url=postgresql://127.0.0.1:5432/other_db", f"schema={schema}"]
        ),
    )
    other_cfg.set_main_option("sqlalchemy.url", "postgresql://127.0.0.1:5432/other_db")
    with pytest.raises(ValueError, match="does not match"):
        _assert_isolated_alembic_target(other_cfg, valid_config)


def test_018_downgrade_refuses_destructive_rollback() -> None:
    module = _load_018_module()
    assert module.revision == "018_reconcile_schema"
    assert module.down_revision == "017_email_delivery_metrics"
    with pytest.raises(NotImplementedError):
        module.downgrade()


def _include_application_object(
    _obj,
    name: str | None,
    type_: str,
    _reflected: bool,
    _compare_to,
) -> bool:
    return not (type_ == "table" and name == "alembic_version")


_ONBOARDING_TABLES = frozenset(
    {
        "business_profiles",
        "user_onboarding_states",
        "onboarding_events",
        "user_feedback",
        "website_analyses",
        "guided_campaign_states",
    }
)


def _pre_onboarding_metadata() -> MetaData:
    pre_meta = MetaData()
    for name, table in Base.metadata.tables.items():
        if name not in _ONBOARDING_TABLES:
            table.to_metadata(pre_meta)
    return pre_meta


def test_fresh_install_001_to_018_has_zero_schema_drift(
    isolated_018_schema: tuple[Engine, gate.GateConfig, str],
) -> None:
    engine, config, schema = isolated_018_schema
    _upgrade_schema_to(engine, config, schema, "018_reconcile_schema")
    pre_meta = _pre_onboarding_metadata()

    with engine.connect() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        inspector = inspect(connection)
        actual_tables = set(inspector.get_table_names(schema=schema)) - {"alembic_version"}
        assert actual_tables == set(pre_meta.tables)
        ctx = MigrationContext.configure(
            connection,
            opts={
                "version_table_schema": schema,
                "include_object": _include_application_object,
            },
        )
        diff = compare_metadata(ctx, pre_meta)
        assert diff == []


def test_fresh_install_001_to_019_has_zero_schema_drift(
    isolated_018_schema: tuple[Engine, gate.GateConfig, str],
) -> None:
    engine, config, schema = isolated_018_schema
    _upgrade_schema_to(engine, config, schema, "019_merge_onboarding")

    with engine.connect() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        inspector = inspect(connection)
        actual_tables = set(inspector.get_table_names(schema=schema)) - {"alembic_version"}
        assert _ONBOARDING_TABLES.issubset(actual_tables)
        assert actual_tables == set(Base.metadata.tables)
        ctx = MigrationContext.configure(
            connection,
            opts={
                "version_table_schema": schema,
                "include_object": _include_application_object,
            },
        )
        diff = compare_metadata(ctx, Base.metadata)
        assert diff == []


def test_existing_create_all_schema_at_cbe_upgrades_to_018_preserving_data(
    isolated_018_schema: tuple[Engine, gate.GateConfig, str],
) -> None:
    engine, config, schema = isolated_018_schema
    _create_create_all_like_cbe_schema(engine, schema)

    event_null_id = uuid4()
    event_proc_id = uuid4()
    camp_id = uuid4()
    log_id = uuid4()
    prov_id = uuid4()
    with engine.begin() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        connection.execute(
            text(
                "INSERT INTO campaigns (id, user_id, name, status, created_at, updated_at) "
                "VALUES (:id, :uid, 'Test', 'ACTIVE', now(), now())"
            ),
            {"id": camp_id, "uid": uuid4()},
        )
        connection.execute(
            text(
                "INSERT INTO email_provider_settings (id, user_id, provider_type, from_name, from_email) "
                "VALUES (:id, :uid, 'SMTP', 'Sender', 'a@example.com')"
            ),
            {"id": prov_id, "uid": uuid4()},
        )
        connection.execute(
            text(
                "INSERT INTO sending_logs (id, user_id, provider_type, to_email, subject, status, created_at) "
                "VALUES (:id, :uid, 'smtp', 'b@example.com', 'Hi', 'SENT', now())"
            ),
            {"id": log_id, "uid": uuid4()},
        )
        connection.execute(
            text(
                "INSERT INTO inbound_events (id, org_id, provider, event_type, provider_payload, processed, created_at) "
                "VALUES (:id1, :org, 'sendgrid', 'bounce', CAST(:payload1 AS json), NULL, now()), "
                "(:id2, :org, 'sendgrid', 'delivered', CAST(:payload2 AS json), 'processed', now())"
            ),
            {
                "id1": event_null_id,
                "id2": event_proc_id,
                "org": uuid4(),
                "payload1": json.dumps({"a": 1}),
                "payload2": json.dumps({"b": 2}),
            },
        )

    _upgrade_schema_to(engine, config, schema, "018_reconcile_schema")

    with engine.connect() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        enum_labels = connection.execute(
            text(
                """
                SELECT e.enumlabel
                FROM pg_type t
                JOIN pg_namespace n ON n.oid = t.typnamespace
                JOIN pg_enum e ON e.enumtypid = t.oid
                WHERE n.nspname = :schema AND t.typname = 'sendstatus'
                """
            ),
            {"schema": schema},
        ).scalars().all()
        assert set(enum_labels) == {"QUEUED", "CLAIMED", "SENDING", "SENT", "FAILED", "AMBIGUOUS"}

        processed_rows = dict(
            connection.execute(text("SELECT id, processed FROM inbound_events")).all()
        )
        assert processed_rows == {event_null_id: None, event_proc_id: "processed"}

        idx_names = {idx["name"] for idx in inspect(connection).get_indexes("inbound_events", schema=schema)}
        assert "idx_inbound_events_parsed_to" in idx_names
        assert "ix_inbound_events_parsed_to" not in idx_names

        dd_cols = gate._column_rows(connection, schema, "discovered_domains")
        assert dd_cols["email_confidence"]["column_default"] is None


def test_db_already_at_017_upgrades_to_018_idempotently(
    isolated_018_schema: tuple[Engine, gate.GateConfig, str],
) -> None:
    engine, config, schema = isolated_018_schema
    _upgrade_schema_to(engine, config, schema, "017_email_delivery_metrics")
    _upgrade_schema_to(engine, config, schema, "018_reconcile_schema")
    _upgrade_schema_to(engine, config, schema, "018_reconcile_schema")
    pre_meta = _pre_onboarding_metadata()

    with engine.connect() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        ctx = MigrationContext.configure(
            connection,
            opts={
                "version_table_schema": schema,
                "include_object": _include_application_object,
            },
        )
        assert compare_metadata(ctx, pre_meta) == []


def test_enum_varchar_lowercase_conversion_and_unexpected_value_rejection(
    isolated_018_schema: tuple[Engine, gate.GateConfig, str],
) -> None:
    engine, config, schema = isolated_018_schema
    _upgrade_schema_to(engine, config, schema, "017_email_delivery_metrics")

    with engine.begin() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        connection.execute(
            text(
                "INSERT INTO campaigns (id, user_id, name, status, created_at, updated_at) "
                "VALUES (:id, :uid, 'Lower', 'draft', now(), now())"
            ),
            {"id": uuid4(), "uid": uuid4()},
        )
        connection.execute(
            text(
                "INSERT INTO email_provider_settings (id, user_id, provider_type, from_name, from_email) "
                "VALUES (:id, :uid, 'sendgrid', 'S', 's@example.com')"
            ),
            {"id": uuid4(), "uid": uuid4()},
        )
        connection.execute(
            text(
                "INSERT INTO sending_logs (id, user_id, provider_type, to_email, subject, status, created_at) "
                "VALUES (:id, :uid, 'sendgrid', 'x@example.com', 'Sub', 'ambiguous', now())"
            ),
            {"id": uuid4(), "uid": uuid4()},
        )

    _upgrade_schema_to(engine, config, schema, "018_reconcile_schema")

    with engine.connect() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        assert connection.execute(text("SELECT status::text FROM campaigns")).scalar_one() == "DRAFT"
        assert connection.execute(text("SELECT provider_type::text FROM email_provider_settings")).scalar_one() == "SENDGRID"
        assert connection.execute(text("SELECT status::text FROM sending_logs")).scalar_one() == "AMBIGUOUS"


def test_unexpected_enum_value_fails_closed_and_rolls_back(
    isolated_018_schema: tuple[Engine, gate.GateConfig, str],
) -> None:
    engine, config, schema = isolated_018_schema
    _upgrade_schema_to(engine, config, schema, "017_email_delivery_metrics")

    with engine.begin() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        connection.execute(
            text(
                "INSERT INTO campaigns (id, user_id, name, status, created_at, updated_at) "
                "VALUES (:id, :uid, 'Bad', 'not_a_status', now(), now())"
            ),
            {"id": uuid4(), "uid": uuid4()},
        )

    with pytest.raises(RuntimeError, match="unsupported enum values"):
        _upgrade_schema_to(engine, config, schema, "018_reconcile_schema")

    with engine.connect() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        rev = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == "017_email_delivery_metrics"


def test_non_equivalent_duplicate_parsed_to_index_fails_closed(
    isolated_018_schema: tuple[Engine, gate.GateConfig, str],
) -> None:
    engine, config, schema = isolated_018_schema
    _upgrade_schema_to(engine, config, schema, "017_email_delivery_metrics")

    with engine.begin() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        connection.exec_driver_sql(
            "CREATE INDEX ix_inbound_events_parsed_to ON inbound_events (parsed_to DESC)"
        )

    with pytest.raises(RuntimeError, match="not equivalent"):
        _upgrade_schema_to(engine, config, schema, "018_reconcile_schema")


def test_incompatible_existing_table_fails_closed(
    isolated_018_schema: tuple[Engine, gate.GateConfig, str],
) -> None:
    engine, config, schema = isolated_018_schema
    _upgrade_schema_to(engine, config, schema, "017_email_delivery_metrics")

    with engine.begin() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        connection.exec_driver_sql(
            "CREATE TABLE companies (id UUID PRIMARY KEY, name INTEGER NOT NULL)"
        )

    with pytest.raises(RuntimeError, match="unexpected column set"):
        _upgrade_schema_to(engine, config, schema, "018_reconcile_schema")


def test_interrupted_018_after_enum_autocommit_retries_safely(
    isolated_018_schema: tuple[Engine, gate.GateConfig, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, config, schema = isolated_018_schema
    _create_create_all_like_cbe_schema(engine, schema)
    _upgrade_schema_to(engine, config, schema, "017_email_delivery_metrics")

    module_018 = _load_018_module()
    original_reconcile_companies = module_018._reconcile_companies

    def fail_after_autocommit(conn, inspector, sch):
        raise RuntimeError("Injected mid-018 failure")

    monkeypatch.setattr(module_018, "_reconcile_companies", fail_after_autocommit)
    with pytest.raises(RuntimeError, match="Injected mid-018 failure"):
        with engine.connect() as connection:
            connection.exec_driver_sql(f'SET search_path TO "{schema}"')
            connection.commit()
            ctx = MigrationContext.configure(connection, opts={"version_table_schema": schema})
            with ctx.begin_transaction():
                with Operations.context(ctx):
                    module_018.upgrade()

    with engine.connect() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        rev = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == "017_email_delivery_metrics"
        enum_labels = connection.execute(
            text(
                """
                SELECT e.enumlabel
                FROM pg_type t
                JOIN pg_namespace n ON n.oid = t.typnamespace
                JOIN pg_enum e ON e.enumtypid = t.oid
                WHERE n.nspname = :schema AND t.typname = 'sendstatus'
                """
            ),
            {"schema": schema},
        ).scalars().all()
        assert {"CLAIMED", "SENDING", "AMBIGUOUS"} <= set(enum_labels)

    monkeypatch.setattr(module_018, "_reconcile_companies", original_reconcile_companies)
    _upgrade_schema_to(engine, config, schema, "018_reconcile_schema")

    with engine.connect() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        rev = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == "018_reconcile_schema"
