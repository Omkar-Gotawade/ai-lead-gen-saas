"""Focused regression tests for the cbe53f97b98e email_confidence migration."""

from __future__ import annotations

import importlib.util
import io
import os
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from scripts import cbe_compatibility_gate as gate


_MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "cbe53f97b98e_add_verification_fields.py"
)

_TEST_ENV_VARS = (
    "PROSARIO_GATE_MODE",
    "PROSARIO_GATE_DATABASE_URL",
    "PROSARIO_GATE_APPROVED_DATABASE_NAME",
    "PROSARIO_GATE_APPROVED_SCHEMA",
    "PROSARIO_GATE_APPROVED_SERVER_ID",
    "PROSARIO_GATE_TEST_RUN_ID",
)


def _load_migration_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "cbe53f97b98e_add_verification_fields", _MIGRATION_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _render_offline_sql(action: str) -> str:
    migration = _load_migration_module()
    buffer = io.StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql",
        opts={"as_sql": True, "output_buffer": buffer},
    )
    with Operations.context(context):
        if action == "upgrade":
            migration.upgrade()
        elif action == "downgrade":
            migration.downgrade()
        else:
            raise ValueError(f"Unsupported action: {action}")
    return buffer.getvalue()


@pytest.fixture(scope="session")
def isolated_migration_db() -> Iterator[tuple[Engine, gate.GateConfig]]:
    configured = [os.environ.get(name) for name in _TEST_ENV_VARS]
    if not any(configured):
        pytest.skip(
            "PostgreSQL migration tests require an explicitly provisioned, empty "
            "isolated test database and all PROSARIO_GATE_* test identity settings."
        )
    if not all(configured):
        pytest.fail("PostgreSQL test identity configuration is incomplete.")

    try:
        config = gate.load_config()
    except gate.GateError:
        pytest.fail("PostgreSQL test identity configuration is invalid.")

    if config.mode != "test":
        pytest.fail("PostgreSQL migration tests require PROSARIO_GATE_MODE=test.")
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
def isolated_migration_schema(
    isolated_migration_db: tuple[Engine, gate.GateConfig],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[Engine, str]]:
    engine, base_config = isolated_migration_db
    run_hex = UUID(base_config.test_run_id or "").hex
    schema = f"prosario_gate_{run_hex}_{uuid4().hex[:10]}"
    monkeypatch.setenv("PROSARIO_GATE_APPROVED_SCHEMA", schema)
    config = gate.load_config()

    try:
        with engine.begin() as connection:
            gate.verify_database_identity(connection, config, require_schema=False)
            connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
            connection.exec_driver_sql(
                f"""
                CREATE TABLE "{schema}".discovered_domains (
                    id UUID PRIMARY KEY,
                    email_confidence INTEGER DEFAULT 0
                )
                """
            )
            connection.exec_driver_sql(
                f"""
                CREATE TABLE "{schema}".ai_discovery_sessions (
                    id UUID NOT NULL PRIMARY KEY,
                    user_id UUID NULL,
                    business_description TEXT NOT NULL,
                    status VARCHAR(50) NOT NULL,
                    error_message VARCHAR(1000) NULL,
                    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
                    org_id UUID NULL,
                    max_leads INTEGER NOT NULL,
                    icp_json JSONB NULL,
                    strategies_json JSONB NULL,
                    discovery_job_ids JSONB NULL,
                    qualified_leads_json JSONB NULL,
                    leads_found INTEGER NULL,
                    leads_scored INTEGER NULL,
                    completed_at TIMESTAMP WITHOUT TIME ZONE NULL
                )
                """
            )
            connection.exec_driver_sql(
                f'CREATE INDEX ix_ai_discovery_sessions_org_id '
                f'ON "{schema}".ai_discovery_sessions (org_id)'
            )
            connection.exec_driver_sql(
                f'CREATE INDEX ix_ai_discovery_sessions_status '
                f'ON "{schema}".ai_discovery_sessions (status)'
            )
            connection.exec_driver_sql(
                f'CREATE INDEX ix_ai_discovery_sessions_user_id '
                f'ON "{schema}".ai_discovery_sessions (user_id)'
            )
    except SQLAlchemyError:
        pytest.fail("Could not prepare isolated PostgreSQL migration test schema.")

    try:
        yield engine, schema
    finally:
        with engine.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def _run_migration_step(engine: Engine, schema: str, action: str) -> None:
    migration = _load_migration_module()
    with engine.begin() as connection:
        connection.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            if action == "upgrade":
                migration.upgrade()
            elif action == "downgrade":
                migration.downgrade()
            else:
                raise ValueError(f"Unsupported action: {action}")


def test_cbe_migration_revision_and_parent_are_unchanged() -> None:
    migration = _load_migration_module()
    assert migration.revision == "cbe53f97b98e"
    assert migration.down_revision == "2326ddfccc49"


def test_offline_postgresql_sql_ordering_for_upgrade_and_downgrade() -> None:
    upgrade_sql = _render_offline_sql("upgrade")
    drop_default_stmt = (
        "ALTER TABLE discovered_domains ALTER COLUMN email_confidence DROP DEFAULT;"
    )
    alter_to_varchar_stmt = (
        "ALTER TABLE discovered_domains ALTER COLUMN email_confidence "
        "TYPE VARCHAR(10) USING email_confidence::text;"
    )
    assert drop_default_stmt in upgrade_sql
    assert alter_to_varchar_stmt in upgrade_sql
    assert upgrade_sql.index(drop_default_stmt) < upgrade_sql.index(alter_to_varchar_stmt)

    downgrade_sql = _render_offline_sql("downgrade")
    alter_to_int_stmt = (
        "ALTER TABLE discovered_domains ALTER COLUMN email_confidence "
        "TYPE INTEGER USING email_confidence::integer;"
    )
    set_default_stmt = (
        "ALTER TABLE discovered_domains ALTER COLUMN email_confidence SET DEFAULT 0;"
    )
    assert alter_to_int_stmt in downgrade_sql
    assert set_default_stmt in downgrade_sql
    assert downgrade_sql.index(alter_to_int_stmt) < downgrade_sql.index(set_default_stmt)


def test_postgres_upgrade_round_trip_with_zero_hundred_and_null(
    isolated_migration_schema: tuple[Engine, str],
) -> None:
    engine, schema = isolated_migration_schema
    id_zero, id_hundred, id_null = uuid4(), uuid4(), uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                f"""
                INSERT INTO "{schema}".discovered_domains (id, email_confidence)
                VALUES (:id0, 0), (:id100, 100), (:idnull, NULL)
                """
            ),
            {"id0": id_zero, "id100": id_hundred, "idnull": id_null},
        )

    _run_migration_step(engine, schema, "upgrade")

    with engine.connect() as connection:
        assert not inspect(connection).has_table("ai_discovery_sessions", schema=schema)
        columns = gate._column_rows(connection, schema, "discovered_domains")
        confidence = columns["email_confidence"]
        assert confidence["data_type"] == "character varying"
        assert confidence["udt_name"] == "varchar"
        assert confidence["character_maximum_length"] == 10
        assert confidence["is_nullable"] == "YES"
        assert confidence["column_default"] is None
        for col_name in ("send_eligibility", "eligibility_reason", "confidence_reasons", "validation_data"):
            assert columns[col_name]["is_nullable"] == "YES"
            assert columns[col_name]["column_default"] is None

        rows = dict(
            connection.execute(
                text(f'SELECT id, email_confidence FROM "{schema}".discovered_domains')
            ).all()
        )
        assert rows == {id_zero: "0", id_hundred: "100", id_null: None}


def test_postgres_downgrade_round_trip_with_zero_hundred_and_null(
    isolated_migration_schema: tuple[Engine, str],
) -> None:
    engine, schema = isolated_migration_schema
    id_zero, id_hundred, id_null = uuid4(), uuid4(), uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                f"""
                INSERT INTO "{schema}".discovered_domains (id, email_confidence)
                VALUES (:id0, 0), (:id100, 100), (:idnull, NULL)
                """
            ),
            {"id0": id_zero, "id100": id_hundred, "idnull": id_null},
        )

    _run_migration_step(engine, schema, "upgrade")
    _run_migration_step(engine, schema, "downgrade")

    with engine.connect() as connection:
        assert inspect(connection).has_table("ai_discovery_sessions", schema=schema)
        columns = gate._column_rows(connection, schema, "discovered_domains")
        confidence = columns["email_confidence"]
        assert confidence["udt_name"] == "int4"
        assert confidence["is_nullable"] == "YES"
        assert confidence["column_default"] == "0"
        for col_name in ("send_eligibility", "eligibility_reason", "confidence_reasons", "validation_data"):
            assert col_name not in columns

        rows = dict(
            connection.execute(
                text(f'SELECT id, email_confidence FROM "{schema}".discovered_domains')
            ).all()
        )
        assert rows == {id_zero: 0, id_hundred: 100, id_null: None}


def test_non_numeric_varchar_causes_downgrade_failure_and_rollback(
    isolated_migration_schema: tuple[Engine, str],
) -> None:
    engine, schema = isolated_migration_schema
    id_valid, id_invalid = uuid4(), uuid4()
    with engine.begin() as connection:
        connection.execute(
            text(
                f'INSERT INTO "{schema}".discovered_domains (id, email_confidence) '
                "VALUES (:id_valid, 0)"
            ),
            {"id_valid": id_valid},
        )

    _run_migration_step(engine, schema, "upgrade")

    with engine.begin() as connection:
        connection.execute(
            text(
                f'INSERT INTO "{schema}".discovered_domains (id, email_confidence) '
                "VALUES (:id_invalid, 'invalid')"
            ),
            {"id_invalid": id_invalid},
        )

    with pytest.raises(SQLAlchemyError):
        _run_migration_step(engine, schema, "downgrade")

    with engine.connect() as connection:
        assert not inspect(connection).has_table("ai_discovery_sessions", schema=schema)
        columns = gate._column_rows(connection, schema, "discovered_domains")
        assert columns["email_confidence"]["udt_name"] == "varchar"
        assert columns["email_confidence"]["character_maximum_length"] == 10
        assert columns["email_confidence"]["column_default"] is None
        for col_name in ("send_eligibility", "eligibility_reason", "confidence_reasons", "validation_data"):
            assert col_name in columns

        rows = dict(
            connection.execute(
                text(f'SELECT id, email_confidence FROM "{schema}".discovered_domains')
            ).all()
        )
        assert rows == {id_valid: "0", id_invalid: "invalid"}


def test_postgres_fresh_install_without_ai_table_or_email_confidence(
    isolated_migration_schema: tuple[Engine, str],
) -> None:
    engine, schema = isolated_migration_schema
    with engine.begin() as connection:
        connection.exec_driver_sql(f'DROP TABLE "{schema}".ai_discovery_sessions RESTRICT')
        connection.exec_driver_sql(
            f'ALTER TABLE "{schema}".discovered_domains DROP COLUMN email_confidence'
        )

    _run_migration_step(engine, schema, "upgrade")

    with engine.connect() as connection:
        assert not inspect(connection).has_table("ai_discovery_sessions", schema=schema)
        columns = gate._column_rows(connection, schema, "discovered_domains")
        confidence = columns["email_confidence"]
        assert confidence["udt_name"] == "varchar"
        assert confidence["character_maximum_length"] == 10
        assert confidence["is_nullable"] == "YES"
        assert confidence["column_default"] is None
        for col_name in ("send_eligibility", "eligibility_reason", "confidence_reasons", "validation_data"):
            assert col_name in columns


def test_postgres_populated_ai_table_aborts_without_dropping(
    isolated_migration_schema: tuple[Engine, str],
) -> None:
    engine, schema = isolated_migration_schema
    with engine.begin() as connection:
        connection.execute(
            text(
                f"""
                INSERT INTO "{schema}".ai_discovery_sessions
                    (id, business_description, status, created_at, max_leads)
                VALUES (:id, 'keep me', 'pending', now(), 5)
                """
            ),
            {"id": uuid4()},
        )

    with pytest.raises(RuntimeError, match="contains records"):
        _run_migration_step(engine, schema, "upgrade")

    with engine.connect() as connection:
        assert inspect(connection).has_table("ai_discovery_sessions", schema=schema)
        assert connection.execute(
            text(f'SELECT count(*) FROM "{schema}".ai_discovery_sessions')
        ).scalar_one() == 1
        columns = gate._column_rows(connection, schema, "discovered_domains")
        assert "send_eligibility" not in columns
        assert columns["email_confidence"]["udt_name"] == "int4"


def test_postgres_incompatible_ai_index_aborts_without_dropping(
    isolated_migration_schema: tuple[Engine, str],
) -> None:
    engine, schema = isolated_migration_schema
    with engine.begin() as connection:
        connection.exec_driver_sql(f'DROP INDEX "{schema}".ix_ai_discovery_sessions_org_id')
        connection.exec_driver_sql(
            f'CREATE INDEX ix_ai_discovery_sessions_org_id '
            f'ON "{schema}".ai_discovery_sessions (org_id DESC)'
        )

    with pytest.raises(RuntimeError, match="unexpected definition"):
        _run_migration_step(engine, schema, "upgrade")

    with engine.connect() as connection:
        assert inspect(connection).has_table("ai_discovery_sessions", schema=schema)
        columns = gate._column_rows(connection, schema, "discovered_domains")
        assert "send_eligibility" not in columns
