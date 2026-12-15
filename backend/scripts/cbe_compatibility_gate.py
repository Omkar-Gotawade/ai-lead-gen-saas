"""Safely transition an approved database from revision 2326 to cbe.

Operational prerequisite: stop the API, Celery Worker, and Celery Beat, and
serialize all migration activity. The gate's advisory lock serializes only
invocations of this gate; ordinary Alembic commands do not acquire it.

Identity verification requires a superuser or EXECUTE permission on
pg_catalog.pg_control_system(); the gate does not assume pg_monitor grants it.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Connection, Engine, URL, make_url
from sqlalchemy.exc import SQLAlchemyError


START_REVISION = "2326ddfccc49"
TARGET_REVISION = "cbe53f97b98e"
FORBIDDEN_DATABASE = "leadgen_db"
AI_SESSION_TABLE = "ai_discovery_sessions"
DISCOVERED_DOMAINS_TABLE = "discovered_domains"

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")

_VERIFICATION_COLUMNS = {
    "send_eligibility": ("character varying", "varchar", 50),
    "eligibility_reason": ("character varying", "varchar", 1000),
    "confidence_reasons": ("jsonb", "jsonb", None),
    "validation_data": ("jsonb", "jsonb", None),
}

_AI_SESSION_COLUMNS = {
    "id": ("uuid", None, "NO"),
    "user_id": ("uuid", None, "YES"),
    "business_description": ("text", None, "NO"),
    "status": ("character varying", 50, "NO"),
    "error_message": ("character varying", 1000, "YES"),
    "created_at": ("timestamp without time zone", None, "NO"),
    "org_id": ("uuid", None, "YES"),
    "max_leads": ("integer", None, "NO"),
    "icp_json": ("jsonb", None, "YES"),
    "strategies_json": ("jsonb", None, "YES"),
    "discovery_job_ids": ("jsonb", None, "YES"),
    "qualified_leads_json": ("jsonb", None, "YES"),
    "leads_found": ("integer", None, "YES"),
    "leads_scored": ("integer", None, "YES"),
    "completed_at": ("timestamp without time zone", None, "YES"),
}

_AI_SESSION_INDEXES = {
    "ai_discovery_sessions_pkey": (
        ("id",),
        (("pg_catalog.uuid_ops",),),
        True,
        True,
    ),
    "ix_ai_discovery_sessions_org_id": (
        ("org_id",),
        (("pg_catalog.uuid_ops",),),
        False,
        False,
    ),
    "ix_ai_discovery_sessions_status": (
        ("status",),
        (("pg_catalog.text_ops",), ("pg_catalog.varchar_ops",)),
        False,
        False,
    ),
    "ix_ai_discovery_sessions_user_id": (
        ("user_id",),
        (("pg_catalog.uuid_ops",),),
        False,
        False,
    ),
}

_OPERATIONAL_WARNING = (
    "Before running: stop the API, Celery Worker, and Celery Beat, and serialize all "
    "migration activity. The gate advisory lock does not coordinate ordinary Alembic commands."
)

_CONTROL_SYSTEM_PERMISSION_ERROR = (
    "Database identity verification requires EXECUTE permission on "
    "pg_catalog.pg_control_system(); grant that function permission to the gate role."
)


class GateError(Exception):
    """A safe, non-sensitive explanation for refusing the transition."""


@dataclass(frozen=True)
class GateConfig:
    mode: str
    database_url: URL = field(repr=False)
    approved_database_name: str
    approved_schema: str
    approved_server_id: str
    test_run_id: str | None = None
    approved_server_host: str | None = None


def _validate_config(config: GateConfig) -> None:
    if config.mode not in {"test", "production"}:
        raise GateError("PROSARIO_GATE_MODE must be 'test' or 'production'.")

    if config.database_url.get_backend_name() != "postgresql":
        raise GateError("The explicit gate URL must use PostgreSQL.")

    if not config.database_url.database:
        raise GateError("The explicit gate URL must name a database.")

    if config.approved_database_name.casefold() == FORBIDDEN_DATABASE:
        raise GateError("The gate refuses to operate on the protected development database.")

    if config.database_url.database != config.approved_database_name:
        raise GateError("The URL database does not match the approved database name.")

    if not _IDENTIFIER.fullmatch(config.approved_schema):
        raise GateError("The approved schema must be a simple PostgreSQL identifier.")

    if not config.approved_server_id.isdigit():
        raise GateError("An approved PostgreSQL server system identifier is required.")

    if config.mode == "test":
        if not config.test_run_id:
            raise GateError("PROSARIO_GATE_TEST_RUN_ID is required in test mode.")
        try:
            run_uuid = UUID(config.test_run_id)
        except ValueError:
            raise GateError("PROSARIO_GATE_TEST_RUN_ID must be a UUID.") from None

        run_hex = run_uuid.hex
        expected_database = f"prosario_cbe_gate_test_{run_hex}"
        if config.approved_database_name != expected_database:
            raise GateError("The test database name must include the unique test-run identity.")
        if not config.approved_schema.startswith(f"prosario_gate_{run_hex}_"):
            raise GateError("The test schema name must include the unique test-run identity.")

    if config.mode == "production":
        url_host = config.database_url.host
        if not url_host or not config.approved_server_host:
            raise GateError("Production mode requires an approved server hostname.")
        if url_host.casefold() != config.approved_server_host.casefold():
            raise GateError("The production URL hostname does not match the approved server.")

        query = config.database_url.query
        root_certificate = query.get("sslrootcert")
        if query.get("sslmode", "").casefold() != "verify-full":
            raise GateError("Production mode requires PostgreSQL sslmode=verify-full.")
        if not root_certificate or not Path(root_certificate).is_file():
            raise GateError("Production mode requires an existing trusted CA certificate file.")


def load_config(environ: dict[str, str] | None = None) -> GateConfig:
    """Load only explicit gate settings; never consult application settings."""
    values = os.environ if environ is None else environ
    required = (
        "PROSARIO_GATE_MODE",
        "PROSARIO_GATE_DATABASE_URL",
        "PROSARIO_GATE_APPROVED_DATABASE_NAME",
        "PROSARIO_GATE_APPROVED_SCHEMA",
        "PROSARIO_GATE_APPROVED_SERVER_ID",
    )
    missing = [key for key in required if not values.get(key)]
    if missing:
        raise GateError("Missing required gate configuration: " + ", ".join(missing) + ".")

    try:
        url = make_url(values["PROSARIO_GATE_DATABASE_URL"])
    except (SQLAlchemyError, TypeError, ValueError):
        raise GateError("PROSARIO_GATE_DATABASE_URL is invalid.") from None

    config = GateConfig(
        mode=values["PROSARIO_GATE_MODE"].casefold(),
        database_url=url,
        approved_database_name=values["PROSARIO_GATE_APPROVED_DATABASE_NAME"],
        approved_schema=values["PROSARIO_GATE_APPROVED_SCHEMA"],
        approved_server_id=values["PROSARIO_GATE_APPROVED_SERVER_ID"],
        test_run_id=values.get("PROSARIO_GATE_TEST_RUN_ID"),
        approved_server_host=values.get("PROSARIO_GATE_APPROVED_SERVER_HOST"),
    )
    _validate_config(config)
    return config


def _quote_identifier(connection: Connection, value: str) -> str:
    return connection.dialect.identifier_preparer.quote(value)


def verify_database_identity(
    connection: Connection,
    config: GateConfig,
    *,
    require_schema: bool = True,
) -> None:
    """Fail closed unless the connected PostgreSQL server matches explicit approval."""
    _validate_config(config)
    try:
        identity = connection.execute(
            text(
                """
                SELECT current_database() AS database_name,
                       current_schema() AS schema_name,
                       inet_server_addr()::text AS server_address,
                       (SELECT system_identifier::text FROM pg_control_system())
                           AS server_identifier,
                       (SELECT ssl FROM pg_stat_ssl
                        WHERE pid = pg_backend_pid()) AS connection_ssl
                """
            )
        ).mappings().one()
    except SQLAlchemyError as exc:
        original_error = getattr(exc, "orig", None)
        sqlstate = (
            getattr(original_error, "sqlstate", None)
            or getattr(original_error, "pgcode", None)
        )
        if sqlstate == "42501":
            raise GateError(_CONTROL_SYSTEM_PERMISSION_ERROR) from None
        raise GateError("PostgreSQL identity verification failed.") from None

    if identity["database_name"] != config.approved_database_name:
        raise GateError("The connected database does not match the approved database name.")
    if str(identity["server_identifier"]) != config.approved_server_id:
        raise GateError("The connected PostgreSQL server does not match the approved identity.")
    if not identity["server_address"]:
        raise GateError("The PostgreSQL server address could not be verified.")
    if identity["database_name"].casefold() == FORBIDDEN_DATABASE:
        raise GateError("The gate refuses to operate on the protected development database.")
    if require_schema and identity["schema_name"] != config.approved_schema:
        raise GateError("The active schema does not match the approved schema.")
    if config.mode == "production" and identity["connection_ssl"] is not True:
        raise GateError("Production database connections must use verified TLS.")


def _qualified_table(connection: Connection, schema: str, table: str) -> str:
    return f"{_quote_identifier(connection, schema)}.{_quote_identifier(connection, table)}"


def _lock_table(connection: Connection, schema: str, table: str) -> None:
    connection.exec_driver_sql(
        f"LOCK TABLE {_qualified_table(connection, schema, table)} IN ACCESS EXCLUSIVE MODE"
    )


def _column_rows(connection: Connection, schema: str, table: str) -> dict[str, dict[str, object]]:
    rows = connection.execute(
        text(
            """
            SELECT column_name, data_type, udt_name, character_maximum_length,
                   is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = :schema AND table_name = :table
            """
        ),
        {"schema": schema, "table": table},
    ).mappings()
    return {str(row["column_name"]): dict(row) for row in rows}


def _default_is_zero(default: str) -> bool:
    normalized = re.sub(
        r"::\s*(?:character varying|varchar(?:\s*\(\s*\d+\s*\))?|integer|int4|smallint|bigint|numeric)\b",
        "",
        default,
        flags=re.IGNORECASE,
    )
    normalized = normalized.strip()
    while normalized.startswith("(") and normalized.endswith(")"):
        normalized = normalized[1:-1].strip()
    return normalized in {"0", "'0'"}


def _confidence_distribution(
    connection: Connection, schema: str
) -> dict[str | None, int]:
    table = _qualified_table(connection, schema, DISCOVERED_DOMAINS_TABLE)
    rows = connection.execute(
        text(
            f"""
            SELECT email_confidence::text AS value, count(*) AS row_count
            FROM {table}
            GROUP BY email_confidence::text
            """
        )
    ).all()
    return {row.value: int(row.row_count) for row in rows}


def _validate_confidence_values(connection: Connection, schema: str) -> None:
    table = _qualified_table(connection, schema, DISCOVERED_DOMAINS_TABLE)
    invalid = connection.execute(
        text(
            f"""
            SELECT EXISTS (
                SELECT 1
                FROM {table}
                WHERE email_confidence IS NOT NULL
                  AND (
                    length(email_confidence::text) > 10
                    OR email_confidence::text !~ '^[0-9]{{1,3}}$'
                    OR CASE
                        WHEN email_confidence::text ~ '^[0-9]{{1,3}}$'
                        THEN email_confidence::text::integer > 100
                        ELSE TRUE
                    END
                  )
            )
            """
        )
    ).scalar_one()
    if invalid:
        raise GateError("discovered_domains.email_confidence contains unsupported values.")


def _validate_confidence_default(column: dict[str, object]) -> bool:
    default = column["column_default"]
    if default is None:
        return False
    if not _default_is_zero(str(default)):
        raise GateError("discovered_domains.email_confidence has an unexpected server default.")
    return True


def _validate_ai_session_structure(
    connection: Connection, schema: str
) -> None:
    columns = _column_rows(connection, schema, AI_SESSION_TABLE)
    if set(columns) != set(_AI_SESSION_COLUMNS):
        raise GateError("ai_discovery_sessions has an unexpected column structure.")

    for name, (expected_type, expected_length, expected_nullable) in _AI_SESSION_COLUMNS.items():
        column = columns[name]
        if (
            column["data_type"] != expected_type
            or column["character_maximum_length"] != expected_length
            or column["is_nullable"] != expected_nullable
            or column["column_default"] is not None
        ):
            raise GateError("ai_discovery_sessions has an unexpected column structure.")

    inspector = inspect(connection)
    primary_key = inspector.get_pk_constraint(AI_SESSION_TABLE, schema=schema)
    if (
        primary_key.get("name") != "ai_discovery_sessions_pkey"
        or primary_key.get("constrained_columns") != ["id"]
    ):
        raise GateError("ai_discovery_sessions has an unexpected primary key.")
    if inspector.get_unique_constraints(AI_SESSION_TABLE, schema=schema):
        raise GateError("ai_discovery_sessions has unexpected unique constraints.")
    if inspector.get_check_constraints(AI_SESSION_TABLE, schema=schema):
        raise GateError("ai_discovery_sessions has unexpected check constraints.")
    if inspector.get_foreign_keys(AI_SESSION_TABLE, schema=schema):
        raise GateError("ai_discovery_sessions has unexpected foreign keys.")
    has_exclusion_constraint = connection.execute(
        text(
            """
            SELECT EXISTS (
                SELECT 1
                FROM pg_constraint
                WHERE conrelid = (
                    SELECT c.oid
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = :schema AND c.relname = :table
                )
                AND contype = 'x'
            )
            """
        ),
        {"schema": schema, "table": AI_SESSION_TABLE},
    ).scalar_one()
    if has_exclusion_constraint:
        raise GateError("ai_discovery_sessions has an unexpected exclusion constraint.")

    relation_oid = connection.execute(
        text(
            """
            SELECT c.oid
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = :schema AND c.relname = :table AND c.relkind = 'r'
            """
        ),
        {"schema": schema, "table": AI_SESSION_TABLE},
    ).scalar_one()
    index_rows = connection.execute(
        text(
            """
            SELECT index_namespace.nspname AS index_schema,
                   index_relation.relname AS index_name,
                   access_method.amname AS access_method,
                   index_data.indisunique AS is_unique,
                   index_data.indisprimary AS is_primary,
                   index_data.indisexclusion AS is_exclusion,
                   index_data.indisvalid AS is_valid,
                   index_data.indisready AS is_ready,
                   index_data.indislive AS is_live,
                   index_data.indimmediate AS is_immediate,
                   index_data.indisclustered AS is_clustered,
                   index_data.indisreplident AS is_replica_identity,
                   index_data.indnkeyatts AS key_count,
                   index_data.indnatts AS attribute_count,
                   pg_get_expr(index_data.indexprs, index_data.indrelid)
                       AS expressions,
                   pg_get_expr(index_data.indpred, index_data.indrelid)
                       AS predicate,
                   ARRAY(
                       SELECT pg_get_indexdef(
                           index_data.indexrelid, positions.position, TRUE
                       )
                       FROM generate_series(1, index_data.indnatts)
                           AS positions(position)
                       ORDER BY positions.position
                   ) AS indexed_items,
                   ARRAY(
                       SELECT operator_namespace.nspname || '.' || operator_class.opcname
                       FROM unnest(index_data.indclass) WITH ORDINALITY
                           AS classes(operator_class_oid, position)
                       JOIN pg_opclass operator_class
                         ON operator_class.oid = classes.operator_class_oid
                       JOIN pg_namespace operator_namespace
                         ON operator_namespace.oid = operator_class.opcnamespace
                       ORDER BY classes.position
                   ) AS operator_classes,
                   ARRAY(
                       SELECT operator_class.opcdefault
                       FROM unnest(index_data.indclass) WITH ORDINALITY
                           AS classes(operator_class_oid, position)
                       JOIN pg_opclass operator_class
                         ON operator_class.oid = classes.operator_class_oid
                       ORDER BY classes.position
                   ) AS default_operator_classes,
                   ARRAY(
                       SELECT options.option_value
                       FROM unnest(index_data.indoption) WITH ORDINALITY
                           AS options(option_value, position)
                       ORDER BY options.position
                   ) AS key_options,
                   ARRAY(
                       SELECT (string_to_array(index_data.indcollation::text, ' ')::oid[])[positions.position]
                           = attribute.attcollation
                       FROM generate_series(1, index_data.indnkeyatts)
                           AS positions(position)
                       JOIN pg_attribute attribute
                         ON attribute.attrelid = index_data.indrelid
                        AND attribute.attnum = (string_to_array(index_data.indkey::text, ' ')::int2[])[positions.position]
                       ORDER BY positions.position
                   ) AS column_collations_match
            FROM pg_index index_data
            JOIN pg_class index_relation
              ON index_relation.oid = index_data.indexrelid
            JOIN pg_namespace index_namespace
              ON index_namespace.oid = index_relation.relnamespace
            JOIN pg_am access_method ON access_method.oid = index_relation.relam
            WHERE index_data.indrelid = :relation_oid
            """
        ),
        {"relation_oid": relation_oid},
    ).mappings()
    actual_indexes = {}
    for row in index_rows:
        actual_indexes[row["index_name"]] = {
            "schema": row["index_schema"],
            "access_method": row["access_method"],
            "unique": bool(row["is_unique"]),
            "primary": bool(row["is_primary"]),
            "exclusion": bool(row["is_exclusion"]),
            "valid": bool(row["is_valid"]),
            "ready": bool(row["is_ready"]),
            "live": bool(row["is_live"]),
            "immediate": bool(row["is_immediate"]),
            "clustered": bool(row["is_clustered"]),
            "replica_identity": bool(row["is_replica_identity"]),
            "key_count": int(row["key_count"]),
            "attribute_count": int(row["attribute_count"]),
            "expressions": row["expressions"],
            "predicate": row["predicate"],
            "indexed_items": tuple(row["indexed_items"] or ()),
            "operator_classes": tuple(row["operator_classes"] or ()),
            "default_operator_classes": tuple(
                bool(is_default)
                for is_default in (row["default_operator_classes"] or ())
            ),
            "key_options": tuple(
                None if option is None else int(option)
                for option in (row["key_options"] or ())
            ),
            "column_collations_match": tuple(
                bool(match) for match in (row["column_collations_match"] or ())
            ),
        }
    expected_indexes = {
        name: {
            "schema": schema,
            "access_method": "btree",
            "unique": _AI_SESSION_INDEXES[name][2],
            "primary": _AI_SESSION_INDEXES[name][3],
            "exclusion": False,
            "valid": True,
            "ready": True,
            "live": True,
            "immediate": True,
            "clustered": False,
            "replica_identity": False,
            "key_count": len(_AI_SESSION_INDEXES[name][0]),
            "attribute_count": len(_AI_SESSION_INDEXES[name][0]),
            "expressions": None,
            "predicate": None,
            "indexed_items": _AI_SESSION_INDEXES[name][0],
            "default_operator_classes": (True,) * len(_AI_SESSION_INDEXES[name][0]),
            "key_options": (0,) * len(_AI_SESSION_INDEXES[name][0]),
            "column_collations_match": (True,) * len(_AI_SESSION_INDEXES[name][0]),
        }
        for name in _AI_SESSION_INDEXES
    }
    if set(actual_indexes) != set(expected_indexes):
        raise GateError("ai_discovery_sessions has unexpected indexes.")
    for name, expected in expected_indexes.items():
        actual = actual_indexes[name]
        allowed_operator_classes = _AI_SESSION_INDEXES[name][1]
        if (
            actual["operator_classes"] not in allowed_operator_classes
            or {
                key: value
                for key, value in actual.items()
                if key != "operator_classes"
            }
            != expected
        ):
            raise GateError("ai_discovery_sessions has unexpected indexes.")

    has_inbound_foreign_key = connection.execute(
        text("SELECT EXISTS (SELECT 1 FROM pg_constraint WHERE contype = 'f' AND confrelid = :oid)"),
        {"oid": relation_oid},
    ).scalar_one()
    has_dependent_view = connection.execute(
        text(
            """
            SELECT EXISTS (
                SELECT 1
                FROM pg_depend d
                JOIN pg_rewrite r
                  ON d.classid = 'pg_rewrite'::regclass AND d.objid = r.oid
                JOIN pg_class dependent ON dependent.oid = r.ev_class
                WHERE d.refclassid = 'pg_class'::regclass
                  AND d.refobjid = :oid
                  AND dependent.oid <> :oid
            )
            """
        ),
        {"oid": relation_oid},
    ).scalar_one()
    if has_inbound_foreign_key or has_dependent_view:
        raise GateError("ai_discovery_sessions has dependent database objects.")
    relation_settings = connection.execute(
        text(
            """
            SELECT relpersistence, relrowsecurity, relforcerowsecurity
            FROM pg_class
            WHERE oid = :oid
            """
        ),
        {"oid": relation_oid},
    ).mappings().one()
    has_trigger = connection.execute(
        text(
            """
            SELECT EXISTS (
                SELECT 1 FROM pg_trigger
                WHERE tgrelid = :oid AND NOT tgisinternal
            )
            """
        ),
        {"oid": relation_oid},
    ).scalar_one()
    has_policy = connection.execute(
        text("SELECT EXISTS (SELECT 1 FROM pg_policy WHERE polrelid = :oid)"),
        {"oid": relation_oid},
    ).scalar_one()
    if (
        relation_settings["relpersistence"] != "p"
        or relation_settings["relrowsecurity"]
        or relation_settings["relforcerowsecurity"]
        or has_trigger
        or has_policy
    ):
        raise GateError("ai_discovery_sessions has unexpected database behavior or dependencies.")


def _validate_verification_columns(columns: dict[str, dict[str, object]]) -> set[str]:
    missing: set[str] = set()
    for name, (expected_data_type, expected_udt, expected_length) in _VERIFICATION_COLUMNS.items():
        column = columns.get(name)
        if column is None:
            missing.add(name)
            continue
        if (
            column["data_type"] != expected_data_type
            or column["udt_name"] != expected_udt
            or column["character_maximum_length"] != expected_length
            or column["is_nullable"] != "YES"
            or column["column_default"] is not None
        ):
            raise GateError(f"discovered_domains.{name} has an incompatible definition.")
    return missing


def _inspect_ai_sessions(connection: Connection, schema: str) -> bool:
    inspector = inspect(connection)
    if not inspector.has_table(AI_SESSION_TABLE, schema=schema):
        return False

    relation_kind = connection.execute(
        text(
            """
            SELECT c.relkind
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = :schema AND c.relname = :table
            """
        ),
        {"schema": schema, "table": AI_SESSION_TABLE},
    ).scalar_one_or_none()
    if relation_kind != "r":
        raise GateError("ai_discovery_sessions is not a regular PostgreSQL table.")

    _lock_table(connection, schema, AI_SESSION_TABLE)
    _validate_ai_session_structure(connection, schema)
    count = connection.execute(
        text(f"SELECT count(*) FROM {_qualified_table(connection, schema, AI_SESSION_TABLE)}")
    ).scalar_one()
    if count:
        raise GateError("ai_discovery_sessions contains records; no changes were made.")
    return True


def _verify_postconditions(
    connection: Connection,
    schema: str,
    original_confidence_distribution: dict[str | None, int],
) -> None:
    inspector = inspect(connection)
    if inspector.has_table(AI_SESSION_TABLE, schema=schema):
        raise GateError("The ai_discovery_sessions table was not removed.")

    columns = _column_rows(connection, schema, DISCOVERED_DOMAINS_TABLE)
    confidence = columns.get("email_confidence")
    if (
        confidence is None
        or confidence["data_type"] != "character varying"
        or confidence["udt_name"] != "varchar"
        or confidence["character_maximum_length"] != 10
        or confidence["is_nullable"] != "YES"
        or confidence["column_default"] is not None
    ):
        raise GateError("email_confidence does not match the approved target definition.")
    _validate_confidence_values(connection, schema)

    for name, (expected_data_type, expected_udt, expected_length) in _VERIFICATION_COLUMNS.items():
        column = columns.get(name)
        if (
            column is None
            or column["data_type"] != expected_data_type
            or column["udt_name"] != expected_udt
            or column["character_maximum_length"] != expected_length
            or column["is_nullable"] != "YES"
            or column["column_default"] is not None
        ):
            raise GateError(f"Postcondition failed for discovered_domains.{name}.")

    if _confidence_distribution(connection, schema) != original_confidence_distribution:
        raise GateError("email_confidence values or NULLs changed during conversion.")


def _script_directory() -> ScriptDirectory:
    backend_dir = Path(__file__).resolve().parents[1]
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "alembic"))
    return ScriptDirectory.from_config(config)


def _perform_transition(connection: Connection, config: GateConfig) -> None:
    schema = config.approved_schema
    quoted_schema = _quote_identifier(connection, schema)
    connection.exec_driver_sql(f"SET LOCAL search_path TO {quoted_schema}")
    verify_database_identity(connection, config)

    connection.execute(text("SELECT pg_advisory_xact_lock(193735, 2326)"))

    inspector = inspect(connection)
    if not inspector.has_table("alembic_version", schema=schema):
        raise GateError("The approved schema has no Alembic version table.")
    if not inspector.has_table(DISCOVERED_DOMAINS_TABLE, schema=schema):
        raise GateError("The approved schema has no discovered_domains table.")

    _lock_table(connection, schema, "alembic_version")
    _lock_table(connection, schema, DISCOVERED_DOMAINS_TABLE)

    migration_context = MigrationContext.configure(
        connection,
        opts={"version_table_schema": schema},
    )
    current_heads = list(migration_context.get_current_heads())
    if current_heads == [TARGET_REVISION]:
        raise GateError("The database is already recorded at cbe; the gate will not rerun.")
    if current_heads != [START_REVISION]:
        raise GateError("The database must have exactly the approved 2326 Alembic revision.")

    ai_table_present = _inspect_ai_sessions(connection, schema)
    discovered_columns = _column_rows(connection, schema, DISCOVERED_DOMAINS_TABLE)
    confidence = discovered_columns.get("email_confidence")
    table = _qualified_table(connection, schema, DISCOVERED_DOMAINS_TABLE)
    if confidence is None:
        existing_row_count = int(
            connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
        )
        original_distribution = (
            {None: existing_row_count} if existing_row_count else {}
        )
        remove_default = False
    else:
        if confidence["udt_name"] not in {"int4", "varchar"}:
            raise GateError("discovered_domains.email_confidence has an unsupported type.")
        if confidence["udt_name"] == "varchar":
            length = confidence["character_maximum_length"]
            if length is not None and int(length) < 1:
                raise GateError("discovered_domains.email_confidence has an unsupported type.")

        remove_default = _validate_confidence_default(confidence)
        _validate_confidence_values(connection, schema)
        original_distribution = _confidence_distribution(connection, schema)

    missing_verification_columns = _validate_verification_columns(discovered_columns)

    if ai_table_present:
        connection.exec_driver_sql(
            f"DROP TABLE {_qualified_table(connection, schema, AI_SESSION_TABLE)} RESTRICT"
        )

    for name in sorted(missing_verification_columns):
        if name in {"send_eligibility", "eligibility_reason"}:
            sql_type = "VARCHAR(50)" if name == "send_eligibility" else "VARCHAR(1000)"
        else:
            sql_type = "JSONB"
        connection.exec_driver_sql(
            f"ALTER TABLE {table} ADD COLUMN {_quote_identifier(connection, name)} {sql_type} NULL"
        )

    if confidence is None:
        connection.exec_driver_sql(
            f"ALTER TABLE {table} ADD COLUMN email_confidence VARCHAR(10) NULL"
        )
    else:
        if remove_default:
            connection.exec_driver_sql(
                f"ALTER TABLE {table} ALTER COLUMN email_confidence DROP DEFAULT"
            )

        if (
            confidence["udt_name"] != "varchar"
            or confidence["character_maximum_length"] != 10
        ):
            connection.exec_driver_sql(
                f"ALTER TABLE {table} ALTER COLUMN email_confidence "
                "TYPE VARCHAR(10) USING email_confidence::text"
            )
        if confidence["is_nullable"] == "NO":
            connection.exec_driver_sql(
                f"ALTER TABLE {table} ALTER COLUMN email_confidence DROP NOT NULL"
            )

    _verify_postconditions(connection, schema, original_distribution)

    stamp_context = MigrationContext.configure(
        connection,
        opts={"version_table_schema": schema},
    )
    stamp_context.stamp(_script_directory(), TARGET_REVISION)
    if list(stamp_context.get_current_heads()) != [TARGET_REVISION]:
        raise GateError("Alembic did not record the expected compatibility revision.")


def run_gate(config: GateConfig | None = None) -> None:
    """Apply the compatibility transition and stamp atomically on one connection."""
    selected_config = load_config() if config is None else config
    _validate_config(selected_config)

    engine: Engine | None = None
    try:
        engine = create_engine(selected_config.database_url, pool_pre_ping=True)
        with engine.connect() as connection:
            with connection.begin():
                _perform_transition(connection, selected_config)
    except GateError:
        raise
    except SQLAlchemyError:
        raise GateError(
            "The database operation failed; the transaction was rolled back or its outcome must be verified."
        ) from None
    finally:
        if engine is not None:
            engine.dispose()


def main() -> int:
    print(_OPERATIONAL_WARNING, file=sys.stderr)
    try:
        run_gate()
    except GateError as error:
        print(f"Compatibility gate refused: {error}", file=sys.stderr)
        return 1
    print("Compatibility gate completed and cbe was stamped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
