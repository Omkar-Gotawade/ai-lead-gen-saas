"""PostgreSQL integration tests for the cbe compatibility gate."""

from __future__ import annotations

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from scripts import cbe_compatibility_gate as gate


_GATE_ENV_VARS = (
    "PROSARIO_GATE_MODE",
    "PROSARIO_GATE_DATABASE_URL",
    "PROSARIO_GATE_APPROVED_DATABASE_NAME",
    "PROSARIO_GATE_APPROVED_SCHEMA",
    "PROSARIO_GATE_APPROVED_SERVER_ID",
    "PROSARIO_GATE_TEST_RUN_ID",
)


def _test_environment(run_id: str | None = None) -> dict[str, str]:
    run_uuid = UUID(run_id) if run_id else uuid4()
    run_hex = run_uuid.hex
    return {
        "PROSARIO_GATE_MODE": "test",
        "PROSARIO_GATE_DATABASE_URL": f"postgresql://127.0.0.1/prosario_cbe_gate_test_{run_hex}",
        "PROSARIO_GATE_APPROVED_DATABASE_NAME": f"prosario_cbe_gate_test_{run_hex}",
        "PROSARIO_GATE_APPROVED_SCHEMA": f"prosario_gate_{run_hex}_offline",
        "PROSARIO_GATE_APPROVED_SERVER_ID": "123456789",
        "PROSARIO_GATE_TEST_RUN_ID": str(run_uuid),
    }


def _clear_gate_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _GATE_ENV_VARS + ("PROSARIO_GATE_APPROVED_SERVER_HOST",):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(scope="session")
def isolated_postgres() -> Iterator[tuple[Engine, gate.GateConfig]]:
    configured = [os.environ.get(name) for name in _GATE_ENV_VARS]
    if not any(configured):
        pytest.skip(
            "PostgreSQL gate tests require an explicitly provisioned, empty test database "
            "and all PROSARIO_GATE_* test identity settings."
        )
    if not all(configured):
        pytest.fail("PostgreSQL gate test identity configuration is incomplete.")

    try:
        config = gate.load_config()
    except gate.GateError:
        pytest.fail("PostgreSQL gate test identity configuration is invalid.")
    if config.mode != "test":
        pytest.fail("PostgreSQL gate integration tests require PROSARIO_GATE_MODE=test.")

    engine = create_engine(config.database_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            with connection.begin():
                gate.verify_database_identity(connection, config, require_schema=False)
                extra_schemas = connection.execute(
                    text(
                        """
                        SELECT nspname
                        FROM pg_namespace
                        WHERE nspname NOT IN ('pg_catalog', 'information_schema', 'public')
                          AND nspname NOT LIKE 'pg_toast%'
                        """
                    )
                ).scalars().all()
                user_relations = connection.execute(
                    text(
                        """
                        SELECT c.relname
                        FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
                          AND n.nspname NOT LIKE 'pg_toast%'
                          AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
                        """
                    )
                ).scalars().all()
                if extra_schemas or user_relations:
                    pytest.fail("The approved PostgreSQL test database is not empty.")
    except (gate.GateError, SQLAlchemyError):
        engine.dispose()
        pytest.fail("The approved PostgreSQL test database identity could not be verified.")
    try:
        yield engine, config
    finally:
        engine.dispose()


@pytest.fixture
def postgres_case(
    isolated_postgres: tuple[Engine, gate.GateConfig],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[Engine, gate.GateConfig, str]]:
    engine, base_config = isolated_postgres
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
                CREATE TABLE "{schema}".alembic_version (
                    version_num VARCHAR(32) NOT NULL PRIMARY KEY
                )
                """
            )
            connection.execute(
                text(f'INSERT INTO "{schema}".alembic_version (version_num) VALUES (:revision)'),
                {"revision": gate.START_REVISION},
            )
            connection.exec_driver_sql(
                f"""
                CREATE TABLE "{schema}".discovered_domains (
                    id UUID PRIMARY KEY,
                    email_confidence INTEGER DEFAULT 0
                )
                """
            )
    except SQLAlchemyError:
        pytest.fail("Could not prepare the isolated PostgreSQL test schema.")

    try:
        yield engine, config, schema
    finally:
        try:
            with engine.begin() as connection:
                connection.exec_driver_sql(
                    f'DROP TABLE IF EXISTS "{schema}".ai_session_ref RESTRICT'
                )
                connection.exec_driver_sql(
                    f'DROP TABLE IF EXISTS "{schema}".ai_discovery_sessions RESTRICT'
                )
                connection.exec_driver_sql(
                    f'DROP TABLE IF EXISTS "{schema}".discovered_domains RESTRICT'
                )
                connection.exec_driver_sql(
                    f'DROP TABLE IF EXISTS "{schema}".alembic_version RESTRICT'
                )
                connection.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" RESTRICT')
        except SQLAlchemyError:
            pytest.fail("Could not clean up the isolated PostgreSQL test schema.")


def _create_ai_sessions(
    connection,
    schema: str,
    *,
    populated: bool = False,
    incorrect_structure: bool = False,
) -> None:
    status_length = 20 if incorrect_structure else 50
    connection.exec_driver_sql(
        f"""
        CREATE TABLE "{schema}".ai_discovery_sessions (
            id UUID NOT NULL PRIMARY KEY,
            user_id UUID NULL,
            business_description TEXT NOT NULL,
            status VARCHAR({status_length}) NOT NULL,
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
    if populated:
        connection.execute(
            text(
                f"""
                INSERT INTO "{schema}".ai_discovery_sessions
                    (id, business_description, status, created_at, max_leads)
                VALUES (:id, 'test row', 'pending', now(), 1)
                """
            ),
            {"id": uuid4()},
        )


def _add_verification_columns(connection, schema: str) -> None:
    connection.exec_driver_sql(
        f"""
        ALTER TABLE "{schema}".discovered_domains
            ADD COLUMN send_eligibility VARCHAR(50) NULL,
            ADD COLUMN eligibility_reason VARCHAR(1000) NULL,
            ADD COLUMN confidence_reasons JSONB NULL,
            ADD COLUMN validation_data JSONB NULL
        """
    )


def _current_heads(connection, schema: str) -> list[str]:
    return list(MigrationContext.configure(
        connection,
        opts={"version_table_schema": schema},
    ).get_current_heads())


def _revision_and_columns(
    engine: Engine, schema: str
) -> tuple[list[str], dict[str, dict[str, object]]]:
    with engine.connect() as connection:
        return _current_heads(connection, schema), gate._column_rows(
            connection, schema, gate.DISCOVERED_DOMAINS_TABLE
        )


def test_missing_identity_configuration_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_gate_environment(monkeypatch)
    with pytest.raises(gate.GateError):
        gate.load_config()


def test_invalid_database_identity_configuration_fails_closed() -> None:
    values = _test_environment()
    values["PROSARIO_GATE_APPROVED_SERVER_ID"] = "not-a-system-identifier"
    with pytest.raises(gate.GateError):
        gate.load_config(values)

    values = _test_environment()
    values["PROSARIO_GATE_APPROVED_SCHEMA"] = "public"
    with pytest.raises(gate.GateError):
        gate.load_config(values)


def test_control_system_permission_failure_is_clear_and_sanitized() -> None:
    config = gate.load_config(_test_environment())

    class PermissionDenied(SQLAlchemyError):
        def __init__(self) -> None:
            self.orig = type("DriverError", (), {"sqlstate": "42501"})()

    class ConnectionStub:
        def execute(self, *args, **kwargs) -> None:
            assert args or kwargs
            raise PermissionDenied()

    with pytest.raises(gate.GateError, match="EXECUTE permission") as error:
        gate.verify_database_identity(ConnectionStub(), config)

    assert "password" not in str(error.value).lower()
    assert "postgresql://" not in str(error.value).lower()


def test_leadgen_database_is_refused_before_connecting() -> None:
    values = _test_environment()
    values["PROSARIO_GATE_DATABASE_URL"] = "postgresql://127.0.0.1/leadgen_db"
    values["PROSARIO_GATE_APPROVED_DATABASE_NAME"] = "leadgen_db"
    with pytest.raises(gate.GateError):
        gate.load_config(values)


def test_production_requires_verified_tls_configuration() -> None:
    values = _test_environment()
    values.update(
        {
            "PROSARIO_GATE_MODE": "production",
            "PROSARIO_GATE_DATABASE_URL": "postgresql://db.example/prosario",
            "PROSARIO_GATE_APPROVED_DATABASE_NAME": "prosario",
            "PROSARIO_GATE_APPROVED_SCHEMA": "prosario",
            "PROSARIO_GATE_APPROVED_SERVER_HOST": "db.example",
        }
    )
    with pytest.raises(gate.GateError):
        gate.load_config(values)


def test_valid_clean_starting_state_and_absent_ai_table_are_allowed(postgres_case) -> None:
    engine, config, schema = postgres_case
    gate.run_gate(config)
    heads, columns = _revision_and_columns(engine, schema)
    assert heads == [gate.TARGET_REVISION]
    assert columns["email_confidence"]["udt_name"] == "varchar"
    assert columns["email_confidence"]["character_maximum_length"] == 10
    assert columns["email_confidence"]["column_default"] is None


def test_empty_correctly_structured_ai_table_is_removed(postgres_case) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        _create_ai_sessions(connection, schema)
        gate._validate_ai_session_structure(connection, schema)

    gate.run_gate(config)

    with engine.connect() as connection:
        assert not inspect(connection).has_table(gate.AI_SESSION_TABLE, schema=schema)
        assert _current_heads(connection, schema) == [gate.TARGET_REVISION]


def test_missing_email_confidence_is_added_nullable_without_backfill(
    postgres_case, monkeypatch
) -> None:
    engine, config, schema = postgres_case
    expected_rows = [
        (uuid4(), "existing.example"),
        (uuid4(), "another.example"),
    ]
    with engine.begin() as connection:
        connection.exec_driver_sql(
            f'ALTER TABLE "{schema}".discovered_domains '
            "ADD COLUMN domain VARCHAR(500) NULL"
        )
        connection.execute(
            text(
                f"""
                INSERT INTO "{schema}".discovered_domains
                    (id, email_confidence, domain)
                VALUES (:id0, 0, :domain0), (:id1, 100, :domain1)
                """
            ),
            {
                "id0": expected_rows[0][0],
                "domain0": expected_rows[0][1],
                "id1": expected_rows[1][0],
                "domain1": expected_rows[1][1],
            },
        )
        connection.exec_driver_sql(
            f'ALTER TABLE "{schema}".discovered_domains DROP COLUMN email_confidence'
        )

    original_stamp = MigrationContext.stamp
    stamp_calls: list[str] = []

    def verify_postconditions_before_stamp(self, script_directory, revision):
        columns = gate._column_rows(
            self.connection, schema, gate.DISCOVERED_DOMAINS_TABLE
        )
        confidence = columns["email_confidence"]
        assert confidence["data_type"] == "character varying"
        assert confidence["udt_name"] == "varchar"
        assert confidence["character_maximum_length"] == 10
        assert confidence["is_nullable"] == "YES"
        assert confidence["column_default"] is None
        actual_rows = self.connection.execute(
            text(
                f'SELECT id, domain FROM "{schema}".discovered_domains ORDER BY domain'
            )
        ).all()
        assert [
            (row.id, row.domain) for row in actual_rows
        ] == sorted(expected_rows, key=lambda row: row[1])
        assert self.connection.execute(
            text(
                f'SELECT count(*) FROM "{schema}".discovered_domains '
                "WHERE email_confidence IS NULL"
            )
        ).scalar_one() == len(expected_rows)
        assert list(self.get_current_heads()) == [gate.START_REVISION]
        stamp_calls.append(revision)
        return original_stamp(self, script_directory, revision)

    monkeypatch.setattr(MigrationContext, "stamp", verify_postconditions_before_stamp)
    gate.run_gate(config)

    assert stamp_calls == [gate.TARGET_REVISION]
    heads, columns = _revision_and_columns(engine, schema)
    assert heads == [gate.TARGET_REVISION]
    assert columns["email_confidence"]["udt_name"] == "varchar"
    assert columns["email_confidence"]["is_nullable"] == "YES"
    assert columns["email_confidence"]["column_default"] is None


def test_nonempty_ai_table_aborts_without_changes(postgres_case) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        _create_ai_sessions(connection, schema, populated=True)

    with pytest.raises(gate.GateError):
        gate.run_gate(config)

    heads, columns = _revision_and_columns(engine, schema)
    assert heads == [gate.START_REVISION]
    assert "send_eligibility" not in columns
    with engine.connect() as connection:
        assert connection.execute(
            text(f'SELECT count(*) FROM "{schema}".ai_discovery_sessions')
        ).scalar_one() == 1


def test_incorrect_ai_structure_aborts_without_changes(postgres_case) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        _create_ai_sessions(connection, schema, incorrect_structure=True)

    with pytest.raises(gate.GateError):
        gate.run_gate(config)

    heads, columns = _revision_and_columns(engine, schema)
    assert heads == [gate.START_REVISION]
    assert "send_eligibility" not in columns
    with engine.connect() as connection:
        assert inspect(connection).has_table(gate.AI_SESSION_TABLE, schema=schema)


@pytest.mark.parametrize(
    "alteration",
    [
        "ALTER COLUMN status TYPE INTEGER USING 1",
        "ALTER COLUMN status DROP NOT NULL",
        "ALTER COLUMN status SET DEFAULT 'pending'",
    ],
)
def test_ai_column_type_nullability_and_default_are_validated(
    postgres_case, alteration
) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        _create_ai_sessions(connection, schema)
        connection.exec_driver_sql(
            f'ALTER TABLE "{schema}".ai_discovery_sessions {alteration}'
        )

    with pytest.raises(gate.GateError):
        gate.run_gate(config)

    heads, columns = _revision_and_columns(engine, schema)
    assert heads == [gate.START_REVISION]
    assert "send_eligibility" not in columns
    with engine.connect() as connection:
        assert inspect(connection).has_table(gate.AI_SESSION_TABLE, schema=schema)


def test_ai_table_with_inbound_foreign_key_is_not_removed(postgres_case) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        _create_ai_sessions(connection, schema)
        connection.exec_driver_sql(
            f"""
            CREATE TABLE "{schema}".ai_session_ref (
                session_id UUID REFERENCES "{schema}".ai_discovery_sessions (id)
            )
            """
        )

    with pytest.raises(gate.GateError):
        gate.run_gate(config)

    heads, columns = _revision_and_columns(engine, schema)
    assert heads == [gate.START_REVISION]
    assert "send_eligibility" not in columns
    with engine.connect() as connection:
        assert inspect(connection).has_table(gate.AI_SESSION_TABLE, schema=schema)


def test_ai_exclusion_constraint_is_rejected(postgres_case) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        _create_ai_sessions(connection, schema)
        connection.exec_driver_sql(
            f"""
            ALTER TABLE "{schema}".ai_discovery_sessions
            ADD CONSTRAINT unexpected_exclusion
            EXCLUDE USING btree (status WITH =)
            """
        )

    with pytest.raises(gate.GateError):
        gate.run_gate(config)

    heads, columns = _revision_and_columns(engine, schema)
    assert heads == [gate.START_REVISION]
    assert "send_eligibility" not in columns


@pytest.mark.parametrize(
    "index_variant",
    ["partial", "included", "operator_class", "desc", "nulls_first"],
)
def test_unexpected_ai_index_definition_is_rejected(postgres_case, index_variant) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        _create_ai_sessions(connection, schema)
        if index_variant == "operator_class":
            index_name = "ix_ai_discovery_sessions_status"
            index_column = "status text_pattern_ops"
        elif index_variant == "desc":
            index_name = "ix_ai_discovery_sessions_org_id"
            index_column = "org_id DESC"
        elif index_variant == "nulls_first":
            index_name = "ix_ai_discovery_sessions_org_id"
            index_column = "org_id NULLS FIRST"
        else:
            index_name = "ix_ai_discovery_sessions_org_id"
            index_column = "org_id"
        connection.exec_driver_sql(f'DROP INDEX "{schema}".{index_name}')
        suffix = {
            "partial": " WHERE org_id IS NOT NULL",
            "included": " INCLUDE (user_id)",
            "operator_class": "",
            "desc": "",
            "nulls_first": "",
        }[index_variant]
        connection.exec_driver_sql(
            f'CREATE INDEX {index_name} ON "{schema}".ai_discovery_sessions '
            f"USING btree ({index_column}){suffix}"
        )

    with pytest.raises(gate.GateError):
        gate.run_gate(config)

    heads, columns = _revision_and_columns(engine, schema)
    assert heads == [gate.START_REVISION]
    assert "send_eligibility" not in columns
    with engine.connect() as connection:
        assert inspect(connection).has_table(gate.AI_SESSION_TABLE, schema=schema)


def test_missing_verification_columns_are_added_nullable(postgres_case) -> None:
    engine, config, schema = postgres_case
    gate.run_gate(config)
    _, columns = _revision_and_columns(engine, schema)
    assert columns["send_eligibility"]["is_nullable"] == "YES"
    assert columns["eligibility_reason"]["is_nullable"] == "YES"
    assert columns["confidence_reasons"]["udt_name"] == "jsonb"
    assert columns["validation_data"]["udt_name"] == "jsonb"


def test_existing_correct_verification_columns_are_accepted(postgres_case) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        _add_verification_columns(connection, schema)

    gate.run_gate(config)

    heads, columns = _revision_and_columns(engine, schema)
    assert heads == [gate.TARGET_REVISION]
    assert columns["confidence_reasons"]["udt_name"] == "jsonb"


def test_incorrect_verification_column_type_aborts(postgres_case) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        connection.exec_driver_sql(
            f'ALTER TABLE "{schema}".discovered_domains '
            "ADD COLUMN send_eligibility INTEGER NULL"
        )

    with pytest.raises(gate.GateError):
        gate.run_gate(config)

    heads, columns = _revision_and_columns(engine, schema)
    assert heads == [gate.START_REVISION]
    assert columns["email_confidence"]["udt_name"] == "int4"


def test_integer_confidence_values_convert_and_nulls_are_preserved(postgres_case) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        connection.execute(
            text(
                f"""
                INSERT INTO "{schema}".discovered_domains (id, email_confidence)
                VALUES (:id0, 0), (:id100, 100), (:idnull, NULL)
                """
            ),
            {"id0": uuid4(), "id100": uuid4(), "idnull": uuid4()},
        )

    gate.run_gate(config)

    with engine.connect() as connection:
        values = connection.execute(
            text(
                f'SELECT email_confidence FROM "{schema}".discovered_domains '
                "ORDER BY email_confidence NULLS LAST"
            )
        ).scalars().all()
        assert values == ["0", "100", None]
        assert connection.execute(
            text(
                f'SELECT count(*) FROM "{schema}".discovered_domains '
                "WHERE email_confidence IS NULL"
            )
        ).scalar_one() == 1


def test_existing_null_confidence_values_remain_null(postgres_case) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        connection.exec_driver_sql(
            f'ALTER TABLE "{schema}".discovered_domains '
            "ALTER COLUMN email_confidence DROP DEFAULT"
        )
        connection.exec_driver_sql(
            f'ALTER TABLE "{schema}".discovered_domains '
            "ALTER COLUMN email_confidence TYPE VARCHAR(10) USING email_confidence::text"
        )
        connection.execute(
            text(
                f'INSERT INTO "{schema}".discovered_domains (id, email_confidence) '
                "VALUES (:id, NULL)"
            ),
            {"id": uuid4()},
        )

    gate.run_gate(config)

    with engine.connect() as connection:
        assert connection.execute(
            text(
                f'SELECT count(*) FROM "{schema}".discovered_domains '
                "WHERE email_confidence IS NULL"
            )
        ).scalar_one() == 1


def test_overlength_confidence_value_is_rejected(postgres_case) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        connection.exec_driver_sql(
            f'ALTER TABLE "{schema}".discovered_domains '
            "ALTER COLUMN email_confidence TYPE VARCHAR(20) USING email_confidence::text"
        )
        connection.exec_driver_sql(
            f'ALTER TABLE "{schema}".discovered_domains '
            "ALTER COLUMN email_confidence DROP DEFAULT"
        )
        connection.execute(
            text(
                f'INSERT INTO "{schema}".discovered_domains (id, email_confidence) '
                "VALUES (:id, '12345678901')"
            ),
            {"id": uuid4()},
        )

    with pytest.raises(gate.GateError):
        gate.run_gate(config)

    heads, columns = _revision_and_columns(engine, schema)
    assert heads == [gate.START_REVISION]
    assert columns["email_confidence"]["character_maximum_length"] == 20


def test_unexpected_confidence_default_is_rejected(postgres_case) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        connection.exec_driver_sql(
            f'ALTER TABLE "{schema}".discovered_domains '
            "ALTER COLUMN email_confidence TYPE VARCHAR(10) USING email_confidence::text"
        )
        connection.exec_driver_sql(
            f'ALTER TABLE "{schema}".discovered_domains '
            "ALTER COLUMN email_confidence SET DEFAULT 'unknown'"
        )

    with pytest.raises(gate.GateError):
        gate.run_gate(config)

    heads, columns = _revision_and_columns(engine, schema)
    assert heads == [gate.START_REVISION]
    assert columns["email_confidence"]["column_default"] is not None


def test_already_at_cbe_is_refused(postgres_case) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        connection.execute(
            text(f'DELETE FROM "{schema}".alembic_version')
        )
        connection.execute(
            text(f'INSERT INTO "{schema}".alembic_version (version_num) VALUES (:revision)'),
            {"revision": gate.TARGET_REVISION},
        )

    with pytest.raises(gate.GateError):
        gate.run_gate(config)

    with engine.connect() as connection:
        assert _current_heads(connection, schema) == [gate.TARGET_REVISION]
        columns = gate._column_rows(connection, schema, gate.DISCOVERED_DOMAINS_TABLE)
        assert "send_eligibility" not in columns


def test_unexpected_or_multiple_revisions_are_refused(postgres_case) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        connection.execute(
            text(
                f'INSERT INTO "{schema}".alembic_version (version_num) '
                "VALUES ('unexpected_revision')"
            )
        )

    with pytest.raises(gate.GateError):
        gate.run_gate(config)

    _, columns = _revision_and_columns(engine, schema)
    assert "send_eligibility" not in columns


def test_stamp_failure_rolls_back_schema_changes(postgres_case, monkeypatch) -> None:
    engine, config, schema = postgres_case
    with engine.begin() as connection:
        _create_ai_sessions(connection, schema)
        connection.execute(
            text(
                f"""
                INSERT INTO "{schema}".discovered_domains (id, email_confidence)
                VALUES (:id_value, 0), (:id_null, NULL)
                """
            ),
            {"id_value": uuid4(), "id_null": uuid4()},
        )

    def fail_stamp(self, script_directory, revision):
        assert isinstance(self, MigrationContext)
        assert script_directory.get_revision(revision) is not None
        raise gate.GateError("Injected stamp failure.")

    monkeypatch.setattr(MigrationContext, "stamp", fail_stamp)
    with pytest.raises(gate.GateError):
        gate.run_gate(config)

    heads, columns = _revision_and_columns(engine, schema)
    assert heads == [gate.START_REVISION]
    assert set(columns) == {"id", "email_confidence"}
    assert columns["email_confidence"]["udt_name"] == "int4"
    assert columns["email_confidence"]["is_nullable"] == "YES"
    assert columns["email_confidence"]["column_default"] == "0"
    assert "send_eligibility" not in columns
    with engine.connect() as connection:
        assert inspect(connection).has_table(gate.AI_SESSION_TABLE, schema=schema)
        ai_columns = gate._column_rows(connection, schema, gate.AI_SESSION_TABLE)
        assert set(ai_columns) == set(gate._AI_SESSION_COLUMNS)
        ai_indexes = {
            index["name"]
            for index in inspect(connection).get_indexes(gate.AI_SESSION_TABLE, schema=schema)
        }
        assert ai_indexes == set(gate._AI_SESSION_INDEXES) - {
            "ai_discovery_sessions_pkey"
        }
        values = connection.execute(
            text(
                f'SELECT email_confidence FROM "{schema}".discovered_domains '
                "ORDER BY email_confidence NULLS LAST"
            )
        ).scalars().all()
        assert values == [0, None]


def test_stamp_is_called_only_after_postconditions_pass(postgres_case, monkeypatch) -> None:
    _, config, schema = postgres_case
    original_stamp = MigrationContext.stamp
    observed_revisions: list[str] = []

    def verify_before_stamp(self, _script_directory, revision):
        columns = gate._column_rows(self.connection, schema, gate.DISCOVERED_DOMAINS_TABLE)
        assert columns["email_confidence"]["udt_name"] == "varchar"
        assert columns["email_confidence"]["character_maximum_length"] == 10
        assert columns["email_confidence"]["column_default"] is None
        assert all(
            columns[name]["is_nullable"] == "YES"
            for name in gate._VERIFICATION_COLUMNS
        )
        assert not inspect(self.connection).has_table(gate.AI_SESSION_TABLE, schema=schema)
        assert list(self.get_current_heads()) == [gate.START_REVISION]
        observed_revisions.append(revision)
        return original_stamp(self, _script_directory, revision)

    monkeypatch.setattr(MigrationContext, "stamp", verify_before_stamp)
    gate.run_gate(config)
    assert observed_revisions == [gate.TARGET_REVISION]


def test_concurrent_gate_runs_are_serialized(postgres_case) -> None:
    _, config, _ = postgres_case

    def invoke_gate() -> str:
        try:
            gate.run_gate(config)
            return "completed"
        except gate.GateError:
            return "refused"

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(invoke_gate) for _ in range(2)]
        results = [future.result() for future in futures]

    assert sorted(results) == ["completed", "refused"]
