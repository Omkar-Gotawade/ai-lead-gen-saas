"""Reconcile SQLAlchemy models and Alembic schema across fresh and existing databases.

Revision ID: 018_reconcile_schema
Revises: 017_email_delivery_metrics
"""
from __future__ import annotations

import re

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "018_reconcile_schema"
down_revision = "017_email_delivery_metrics"
branch_labels = None
depends_on = None


_ENUM_DEFINITIONS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "campaignstatus": ("campaigns", "status", ("DRAFT", "ACTIVE", "PAUSED", "COMPLETED")),
    "sendstatus": (
        "sending_logs",
        "status",
        ("QUEUED", "CLAIMED", "SENDING", "SENT", "FAILED", "AMBIGUOUS"),
    ),
    "providertype": ("email_provider_settings", "provider_type", ("SMTP", "SENDGRID")),
}

_COMPANIES_COLUMNS = {
    "id": ("uuid", None, "NO"),
    "name": ("varchar", 255, "NO"),
    "domain": ("varchar", 255, "NO"),
    "website": ("varchar", 500, "YES"),
    "industry": ("varchar", 255, "YES"),
    "location": ("varchar", 255, "YES"),
    "employee_range": ("varchar", 100, "YES"),
    "description": ("text", None, "YES"),
    "source": ("varchar", 100, "YES"),
    "source_url": ("varchar", 1000, "YES"),
    "created_at": ("timestamp", None, "NO"),
    "updated_at": ("timestamp", None, "NO"),
}

_CONTACT_EMAILS_COLUMNS = {
    "id": ("uuid", None, "NO"),
    "contact_id": ("uuid", None, "NO"),
    "email": ("varchar", 255, "NO"),
    "source": ("varchar", 100, "NO"),
    "status": ("varchar", 50, "NO"),
    "confidence": ("varchar", 10, "YES"),
    "is_generic": ("bool", None, "NO"),
    "is_disposable": ("bool", None, "NO"),
    "domain_exists": ("bool", None, "YES"),
    "mx_exists": ("bool", None, "YES"),
    "verification_status": ("varchar", 100, "YES"),
    "verification_reason": ("varchar", 1000, "YES"),
    "verified_at": ("timestamp", None, "YES"),
    "normalized_email": ("varchar", 255, "YES"),
    "syntax_valid": ("bool", None, "YES"),
    "hunter_used": ("bool", None, "NO"),
    "hunter_credit_used": ("bool", None, "NO"),
    "hunter_checked_at": ("timestamp", None, "YES"),
    "created_at": ("timestamp", None, "NO"),
    "updated_at": ("timestamp", None, "NO"),
}

_LEAD_SCORES_COLUMNS = {
    "id": ("uuid", None, "NO"),
    "contact_id": ("uuid", None, "NO"),
    "person_confidence": ("int4", None, "NO"),
    "email_confidence": ("int4", None, "NO"),
    "overall_confidence": ("int4", None, "NO"),
    "send_eligibility": ("varchar", 50, "NO"),
    "reason": ("varchar", 500, "YES"),
    "created_at": ("timestamp", None, "NO"),
    "updated_at": ("timestamp", None, "NO"),
}

_LEADS_EXTRA_COLUMNS = (
    ("company_id", "uuid", None, "YES", sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=True)),
    ("source_url", "varchar", 1000, "YES", sa.Column("source_url", sa.String(length=1000), nullable=True)),
    ("email_status", "varchar", 50, "YES", sa.Column("email_status", sa.String(length=50), nullable=True)),
    ("email_confidence", "int4", None, "YES", sa.Column("email_confidence", sa.Integer(), nullable=True, server_default="0")),
    ("email_source", "varchar", 100, "YES", sa.Column("email_source", sa.String(length=100), nullable=True)),
    ("contact_phone", "varchar", 100, "YES", sa.Column("contact_phone", sa.String(length=100), nullable=True)),
    ("linkedin_profile", "varchar", 1000, "YES", sa.Column("linkedin_profile", sa.String(length=1000), nullable=True)),
    ("last_verified_at", "timestamp", None, "YES", sa.Column("last_verified_at", sa.DateTime(), nullable=True)),
    ("confidence_reasons", "jsonb", None, "YES", sa.Column("confidence_reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=True)),
    ("send_eligibility", "varchar", 50, "YES", sa.Column("send_eligibility", sa.String(length=50), nullable=True)),
    ("eligibility_reason", "varchar", 1000, "YES", sa.Column("eligibility_reason", sa.String(length=1000), nullable=True)),
)

_DISCOVERY_JOBS_EXTRA_COLUMNS = (
    ("job_title", "varchar", 200, "YES", sa.Column("job_title", sa.String(length=200), nullable=True)),
    ("company_size", "varchar", 100, "YES", sa.Column("company_size", sa.String(length=100), nullable=True)),
    ("leads_sendable", "int4", None, "YES", sa.Column("leads_sendable", sa.Integer(), nullable=True, server_default="0")),
    ("leads_verify_required", "int4", None, "YES", sa.Column("leads_verify_required", sa.Integer(), nullable=True, server_default="0")),
    ("leads_rejected", "int4", None, "YES", sa.Column("leads_rejected", sa.Integer(), nullable=True, server_default="0")),
    ("hunter_credits_used", "int4", None, "YES", sa.Column("hunter_credits_used", sa.Integer(), nullable=True, server_default="0")),
)

_DISCOVERED_DOMAINS_ENRICHMENT_COLUMNS = (
    ("industry", "varchar", 255, "YES", sa.Column("industry", sa.String(length=255), nullable=True)),
    ("employee_count", "varchar", 100, "YES", sa.Column("employee_count", sa.String(length=100), nullable=True)),
    ("headquarters", "varchar", 500, "YES", sa.Column("headquarters", sa.String(length=500), nullable=True)),
    ("logo_url", "varchar", 1000, "YES", sa.Column("logo_url", sa.String(length=1000), nullable=True)),
    ("linkedin_company_url", "varchar", 1000, "YES", sa.Column("linkedin_company_url", sa.String(length=1000), nullable=True)),
    ("phone", "varchar", 100, "YES", sa.Column("phone", sa.String(length=100), nullable=True)),
    ("social_links", "text", None, "YES", sa.Column("social_links", sa.Text(), nullable=True)),
    ("decision_maker_name", "varchar", 255, "YES", sa.Column("decision_maker_name", sa.String(length=255), nullable=True)),
    ("decision_maker_title", "varchar", 255, "YES", sa.Column("decision_maker_title", sa.String(length=255), nullable=True)),
    ("decision_maker_linkedin", "varchar", 1000, "YES", sa.Column("decision_maker_linkedin", sa.String(length=1000), nullable=True)),
    ("decision_maker_source", "varchar", 255, "YES", sa.Column("decision_maker_source", sa.String(length=255), nullable=True)),
    ("best_email", "varchar", 255, "YES", sa.Column("best_email", sa.String(length=255), nullable=True)),
    ("email_status", "varchar", 50, "YES", sa.Column("email_status", sa.String(length=50), nullable=True)),
    ("email_source", "varchar", 100, "YES", sa.Column("email_source", sa.String(length=100), nullable=True)),
)

_DISCOVERED_DOMAINS_VERIFICATION_COLUMNS = (
    ("send_eligibility", "varchar", 50, "YES"),
    ("eligibility_reason", "varchar", 1000, "YES"),
    ("confidence_reasons", "jsonb", None, "YES"),
    ("validation_data", "jsonb", None, "YES"),
)


def _current_schema(conn) -> str:
    return conn.execute(sa.text("SELECT current_schema()")).scalar_one()


def _column_map(conn, schema: str, table_name: str) -> dict[str, dict]:
    rows = conn.execute(
        sa.text(
            """
            SELECT column_name, data_type, udt_name, character_maximum_length,
                   is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = :schema AND table_name = :table_name
            """
        ),
        {"schema": schema, "table_name": table_name},
    ).mappings().all()
    return {row["column_name"]: dict(row) for row in rows}


def _default_is_zero(default: str) -> bool:
    normalized = re.sub(
        r"::\s*(?:character varying|varchar(?:\s*\(\s*\d+\s*\))?|integer|int4|smallint|bigint|numeric)\b",
        "",
        default,
        flags=re.IGNORECASE,
    ).strip()
    while normalized.startswith("(") and normalized.endswith(")"):
        normalized = normalized[1:-1].strip()
    return normalized in {"0", "'0'"}


def _validate_columns(
    conn, schema: str, table_name: str, expected: dict[str, tuple[str, int | None, str]]
) -> dict[str, dict]:
    actual = _column_map(conn, schema, table_name)
    if set(actual) != set(expected):
        raise RuntimeError(f"{table_name} has an unexpected column set.")
    for col_name, (exp_udt, exp_len, exp_null) in expected.items():
        col = actual[col_name]
        if (
            col["udt_name"] != exp_udt
            or col["character_maximum_length"] != exp_len
            or col["is_nullable"] != exp_null
        ):
            raise RuntimeError(f"{table_name}.{col_name} has an incompatible definition.")
    return actual


def _reconcile_enums(conn, schema: str) -> None:
    # Step 1: Extend any existing native enum types in an autocommit block so
    # new labels commit immediately and reruns are idempotent.
    pending_additions: list[tuple[str, str]] = []
    for enum_name, (table_name, column_name, expected_labels) in _ENUM_DEFINITIONS.items():
        cols = _column_map(conn, schema, table_name)
        col = cols.get(column_name)
        if col is None:
            raise RuntimeError(f"Missing {table_name}.{column_name}.")
        if col["udt_name"] == enum_name:
            existing_labels = conn.execute(
                sa.text(
                    """
                    SELECT e.enumlabel
                    FROM pg_type t
                    JOIN pg_namespace n ON n.oid = t.typnamespace
                    JOIN pg_enum e ON e.enumtypid = t.oid
                    WHERE n.nspname = :schema AND t.typname = :enum_name
                    """
                ),
                {"schema": schema, "enum_name": enum_name},
            ).scalars().all()
            for label in expected_labels:
                if label not in existing_labels:
                    pending_additions.append((enum_name, label))

    if pending_additions:
        quoted_schema = conn.dialect.identifier_preparer.quote(schema)
        with op.get_context().autocommit_block():
            for enum_name, label in pending_additions:
                op.execute(
                    sa.text(
                        f"ALTER TYPE {quoted_schema}.{enum_name} ADD VALUE IF NOT EXISTS '{label}'"
                    )
                )
        op.execute(sa.text(f"SET LOCAL search_path TO {quoted_schema}"))

    # Step 2: Convert fresh-install VARCHAR enum columns to native enums,
    # failing closed on NULL or unexpected values.
    for enum_name, (table_name, column_name, expected_labels) in _ENUM_DEFINITIONS.items():
        cols = _column_map(conn, schema, table_name)
        col = cols[column_name]
        if col["udt_name"] == enum_name:
            continue
        if col["udt_name"] != "varchar":
            raise RuntimeError(
                f"{table_name}.{column_name} has unexpected type {col['udt_name']}."
            )

        placeholders = ", ".join(f":lbl_{i}" for i in range(len(expected_labels)))
        params = {f"lbl_{i}": lbl for i, lbl in enumerate(expected_labels)}
        invalid_rows = conn.execute(
            sa.text(
                f"""
                SELECT DISTINCT {column_name}::text
                FROM {table_name}
                WHERE {column_name} IS NULL
                   OR UPPER({column_name}::text) NOT IN ({placeholders})
                """
            ),
            params,
        ).scalars().all()
        if invalid_rows:
            raise RuntimeError(
                f"{table_name}.{column_name} contains unsupported enum values."
            )

        type_exists = conn.execute(
            sa.text(
                """
                SELECT EXISTS (
                    SELECT 1 FROM pg_type t
                    JOIN pg_namespace n ON n.oid = t.typnamespace
                    WHERE n.nspname = :schema AND t.typname = :enum_name
                )
                """
            ),
            {"schema": schema, "enum_name": enum_name},
        ).scalar_one()
        if not type_exists:
            labels_sql = ", ".join(f"'{lbl}'" for lbl in expected_labels)
            op.execute(sa.text(f"CREATE TYPE {enum_name} AS ENUM ({labels_sql})"))

        if col["column_default"] is not None:
            op.execute(
                sa.text(f"ALTER TABLE {table_name} ALTER COLUMN {column_name} DROP DEFAULT")
            )
        op.execute(
            sa.text(
                f"ALTER TABLE {table_name} ALTER COLUMN {column_name} "
                f"TYPE {enum_name} USING UPPER({column_name}::text)::{enum_name}"
            )
        )


def _validate_fk(
    inspector,
    schema: str,
    table_name: str,
    column_name: str,
    referred_table: str,
    expected_ondelete: str | None,
) -> None:
    fks = [
        fk
        for fk in inspector.get_foreign_keys(table_name, schema=schema)
        if fk["constrained_columns"] == [column_name]
    ]
    if len(fks) != 1:
        raise RuntimeError(f"{table_name}.{column_name} must have exactly one foreign key.")
    fk = fks[0]
    actual_ondelete = (fk.get("options") or {}).get("ondelete")
    if fk["referred_table"] != referred_table or fk["referred_columns"] != ["id"]:
        raise RuntimeError(f"{table_name}.{column_name} has an unexpected FK target.")
    if actual_ondelete != expected_ondelete:
        raise RuntimeError(f"{table_name}.{column_name} has an unexpected ON DELETE rule.")


def _reconcile_companies(conn, inspector, schema: str) -> None:
    if not inspector.has_table("companies", schema=schema):
        op.create_table(
            "companies",
            sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("domain", sa.String(length=255), nullable=False),
            sa.Column("website", sa.String(length=500), nullable=True),
            sa.Column("industry", sa.String(length=255), nullable=True),
            sa.Column("location", sa.String(length=255), nullable=True),
            sa.Column("employee_range", sa.String(length=100), nullable=True),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("source", sa.String(length=100), nullable=True),
            sa.Column("source_url", sa.String(length=1000), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_companies_name", "companies", ["name"], unique=False)
        op.create_index("ix_companies_domain", "companies", ["domain"], unique=True)
        return

    _validate_columns(conn, schema, "companies", _COMPANIES_COLUMNS)
    pk = inspector.get_pk_constraint("companies", schema=schema)
    if pk.get("constrained_columns") != ["id"]:
        raise RuntimeError("companies has an unexpected primary key.")

    indexes = {idx["name"]: idx for idx in inspector.get_indexes("companies", schema=schema)}
    if "ix_companies_name" in indexes:
        if indexes["ix_companies_name"]["column_names"] != ["name"]:
            raise RuntimeError("ix_companies_name has an unexpected definition.")
    else:
        op.create_index("ix_companies_name", "companies", ["name"], unique=False)

    if "ix_companies_domain" in indexes:
        idx = indexes["ix_companies_domain"]
        if idx["column_names"] != ["domain"] or not idx["unique"]:
            raise RuntimeError("ix_companies_domain has an unexpected definition.")
    else:
        op.create_index("ix_companies_domain", "companies", ["domain"], unique=True)


def _reconcile_contact_emails(conn, inspector, schema: str) -> None:
    if not inspector.has_table("contact_emails", schema=schema):
        op.create_table(
            "contact_emails",
            sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("contact_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("source", sa.String(length=100), nullable=False),
            sa.Column("status", sa.String(length=50), nullable=False),
            sa.Column("confidence", sa.String(length=10), nullable=True),
            sa.Column("is_generic", sa.Boolean(), nullable=False),
            sa.Column("is_disposable", sa.Boolean(), nullable=False),
            sa.Column("domain_exists", sa.Boolean(), nullable=True),
            sa.Column("mx_exists", sa.Boolean(), nullable=True),
            sa.Column("verification_status", sa.String(length=100), nullable=True),
            sa.Column("verification_reason", sa.String(length=1000), nullable=True),
            sa.Column("verified_at", sa.DateTime(), nullable=True),
            sa.Column("normalized_email", sa.String(length=255), nullable=True),
            sa.Column("syntax_valid", sa.Boolean(), nullable=True),
            sa.Column("hunter_used", sa.Boolean(), nullable=False),
            sa.Column("hunter_credit_used", sa.Boolean(), nullable=False),
            sa.Column("hunter_checked_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["contact_id"], ["leads.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_contact_emails_contact_id", "contact_emails", ["contact_id"], unique=False)
        op.create_index("ix_contact_emails_email", "contact_emails", ["email"], unique=False)
        return

    _validate_columns(conn, schema, "contact_emails", _CONTACT_EMAILS_COLUMNS)
    pk = inspector.get_pk_constraint("contact_emails", schema=schema)
    if pk.get("constrained_columns") != ["id"]:
        raise RuntimeError("contact_emails has an unexpected primary key.")
    _validate_fk(inspector, schema, "contact_emails", "contact_id", "leads", "CASCADE")

    indexes = {idx["name"]: idx for idx in inspector.get_indexes("contact_emails", schema=schema)}
    for idx_name, col_name in (
        ("ix_contact_emails_contact_id", "contact_id"),
        ("ix_contact_emails_email", "email"),
    ):
        if idx_name in indexes:
            if indexes[idx_name]["column_names"] != [col_name] or indexes[idx_name]["unique"]:
                raise RuntimeError(f"{idx_name} has an unexpected definition.")
        else:
            op.create_index(idx_name, "contact_emails", [col_name], unique=False)


def _reconcile_lead_scores(conn, inspector, schema: str) -> None:
    if not inspector.has_table("lead_scores", schema=schema):
        op.create_table(
            "lead_scores",
            sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("contact_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("person_confidence", sa.Integer(), nullable=False),
            sa.Column("email_confidence", sa.Integer(), nullable=False),
            sa.Column("overall_confidence", sa.Integer(), nullable=False),
            sa.Column("send_eligibility", sa.String(length=50), nullable=False),
            sa.Column("reason", sa.String(length=500), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["contact_id"], ["leads.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_lead_scores_contact_id", "lead_scores", ["contact_id"], unique=False)
        return

    _validate_columns(conn, schema, "lead_scores", _LEAD_SCORES_COLUMNS)
    pk = inspector.get_pk_constraint("lead_scores", schema=schema)
    if pk.get("constrained_columns") != ["id"]:
        raise RuntimeError("lead_scores has an unexpected primary key.")
    _validate_fk(inspector, schema, "lead_scores", "contact_id", "leads", "CASCADE")

    indexes = {idx["name"]: idx for idx in inspector.get_indexes("lead_scores", schema=schema)}
    if "ix_lead_scores_contact_id" in indexes:
        idx = indexes["ix_lead_scores_contact_id"]
        if idx["column_names"] != ["contact_id"] or idx["unique"]:
            raise RuntimeError("ix_lead_scores_contact_id has an unexpected definition.")
    else:
        op.create_index("ix_lead_scores_contact_id", "lead_scores", ["contact_id"], unique=False)


def _reconcile_extra_columns(
    conn,
    schema: str,
    table_name: str,
    column_specs: tuple[tuple[str, str, int | None, str, sa.Column], ...],
) -> dict[str, dict]:
    existing = _column_map(conn, schema, table_name)
    for col_name, exp_udt, exp_len, exp_null, sa_col in column_specs:
        col = existing.get(col_name)
        if col is None:
            op.add_column(table_name, sa_col)
        elif (
            col["udt_name"] != exp_udt
            or col["character_maximum_length"] != exp_len
            or col["is_nullable"] != exp_null
        ):
            raise RuntimeError(f"{table_name}.{col_name} has an incompatible definition.")
    return _column_map(conn, schema, table_name)


def _reconcile_leads(conn, inspector, schema: str) -> None:
    _reconcile_extra_columns(conn, schema, "leads", _LEADS_EXTRA_COLUMNS)

    fks = [
        fk
        for fk in inspector.get_foreign_keys("leads", schema=schema)
        if fk["constrained_columns"] == ["company_id"]
    ]
    if not fks:
        op.create_foreign_key("leads_company_id_fkey", "leads", "companies", ["company_id"], ["id"])
    else:
        _validate_fk(inspector, schema, "leads", "company_id", "companies", None)

    indexes = {idx["name"]: idx for idx in inspector.get_indexes("leads", schema=schema)}
    if "ix_leads_company_id" not in indexes:
        op.create_index("ix_leads_company_id", "leads", ["company_id"], unique=False)
    elif indexes["ix_leads_company_id"]["column_names"] != ["company_id"]:
        raise RuntimeError("ix_leads_company_id has an unexpected definition.")

    if "idx_leads_do_not_contact" in indexes and "ix_leads_do_not_contact" not in indexes:
        op.create_index("ix_leads_do_not_contact", "leads", ["do_not_contact"], unique=False)
        op.drop_index("idx_leads_do_not_contact", table_name="leads")
    elif "idx_leads_do_not_contact" in indexes and "ix_leads_do_not_contact" in indexes:
        op.drop_index("idx_leads_do_not_contact", table_name="leads")
    elif "ix_leads_do_not_contact" not in indexes:
        op.create_index("ix_leads_do_not_contact", "leads", ["do_not_contact"], unique=False)


def _reconcile_discovered_domains(conn, inspector, schema: str) -> None:
    _reconcile_extra_columns(conn, schema, "discovered_domains", _DISCOVERED_DOMAINS_ENRICHMENT_COLUMNS)
    cols = _column_map(conn, schema, "discovered_domains")

    for col_name, exp_udt, exp_len, exp_null in _DISCOVERED_DOMAINS_VERIFICATION_COLUMNS:
        col = cols.get(col_name)
        if (
            col is None
            or col["udt_name"] != exp_udt
            or col["character_maximum_length"] != exp_len
            or col["is_nullable"] != exp_null
            or col["column_default"] is not None
        ):
            raise RuntimeError(f"discovered_domains.{col_name} has an incompatible definition.")

    conf = cols.get("email_confidence")
    if conf is None:
        op.add_column("discovered_domains", sa.Column("email_confidence", sa.String(length=10), nullable=True))
    else:
        if conf["udt_name"] != "varchar" or conf["character_maximum_length"] != 10:
            raise RuntimeError("discovered_domains.email_confidence has an incompatible type.")
        if conf["is_nullable"] != "YES":
            op.alter_column(
                "discovered_domains",
                "email_confidence",
                existing_type=sa.String(length=10),
                nullable=True,
                existing_nullable=False,
            )
        if conf["column_default"] is not None:
            if not _default_is_zero(str(conf["column_default"])):
                raise RuntimeError("discovered_domains.email_confidence has an unexpected default.")
            op.execute(
                sa.text("ALTER TABLE discovered_domains ALTER COLUMN email_confidence DROP DEFAULT")
            )

    fks = [
        fk
        for fk in inspector.get_foreign_keys("discovered_domains", schema=schema)
        if fk["constrained_columns"] == ["discovery_job_id"]
    ]
    if len(fks) != 1 or fks[0]["referred_table"] != "lead_discovery_jobs":
        raise RuntimeError("discovered_domains.discovery_job_id has an unexpected foreign key.")
    actual_ondelete = (fks[0].get("options") or {}).get("ondelete")
    if actual_ondelete is not None:
        fk_name = fks[0]["name"]
        op.drop_constraint(fk_name, "discovered_domains", type_="foreignkey")
        op.create_foreign_key(
            "discovered_domains_discovery_job_id_fkey",
            "discovered_domains",
            "lead_discovery_jobs",
            ["discovery_job_id"],
            ["id"],
        )


def _index_signature(conn, schema: str, table_name: str, index_name: str):
    row = conn.execute(
        sa.text(
            """
            SELECT am.amname AS access_method,
                   idx.indisunique AS is_unique,
                   idx.indisprimary AS is_primary,
                   idx.indisexclusion AS is_exclusion,
                   idx.indisvalid AS is_valid,
                   idx.indnkeyatts AS key_count,
                   idx.indnatts AS attribute_count,
                   pg_get_expr(idx.indexprs, idx.indrelid) AS expressions,
                   pg_get_expr(idx.indpred, idx.indrelid) AS predicate,
                   ARRAY(
                       SELECT pg_get_indexdef(idx.indexrelid, pos.p, TRUE)
                       FROM generate_series(1, idx.indnatts) AS pos(p)
                       ORDER BY pos.p
                   ) AS indexed_items,
                   ARRAY(
                       SELECT op_ns.nspname || '.' || opc.opcname
                       FROM unnest(idx.indclass) WITH ORDINALITY AS c(opc_oid, p)
                       JOIN pg_opclass opc ON opc.oid = c.opc_oid
                       JOIN pg_namespace op_ns ON op_ns.oid = opc.opcnamespace
                       ORDER BY c.p
                   ) AS operator_classes,
                   ARRAY(
                       SELECT o.opt_val
                       FROM unnest(idx.indoption) WITH ORDINALITY AS o(opt_val, p)
                       ORDER BY o.p
                   ) AS key_options
            FROM pg_index idx
            JOIN pg_class idx_rel ON idx_rel.oid = idx.indexrelid
            JOIN pg_class tbl_rel ON tbl_rel.oid = idx.indrelid
            JOIN pg_namespace ns ON ns.oid = tbl_rel.relnamespace
            JOIN pg_am am ON am.oid = idx_rel.relam
            WHERE ns.nspname = :schema
              AND tbl_rel.relname = :table_name
              AND idx_rel.relname = :index_name
            """
        ),
        {"schema": schema, "table_name": table_name, "index_name": index_name},
    ).mappings().one_or_none()
    if row is None:
        return None
    return (
        row["access_method"],
        bool(row["is_unique"]),
        bool(row["is_primary"]),
        bool(row["is_exclusion"]),
        bool(row["is_valid"]),
        int(row["key_count"]),
        int(row["attribute_count"]),
        row["expressions"],
        row["predicate"],
        tuple(row["indexed_items"] or ()),
        tuple(row["operator_classes"] or ()),
        tuple(row["key_options"] or ()),
    )


def _reconcile_inbound_events(conn, schema: str) -> None:
    cols = _column_map(conn, schema, "inbound_events")

    payload = cols["provider_payload"]
    if payload["udt_name"] == "jsonb":
        op.execute(
            sa.text(
                "ALTER TABLE inbound_events ALTER COLUMN provider_payload "
                "TYPE json USING provider_payload::json"
            )
        )
    elif payload["udt_name"] != "json":
        raise RuntimeError("inbound_events.provider_payload has an incompatible type.")

    if cols["processed"]["is_nullable"] == "NO":
        op.execute(sa.text("ALTER TABLE inbound_events ALTER COLUMN processed DROP NOT NULL"))

    for text_col in ("parsed_body_text", "processing_error"):
        col = cols[text_col]
        if col["udt_name"] not in {"varchar", "text"}:
            raise RuntimeError(f"inbound_events.{text_col} has an incompatible type.")
        if col["udt_name"] != "text":
            op.execute(sa.text(f"ALTER TABLE inbound_events ALTER COLUMN {text_col} TYPE text"))

    canonical_sig = _index_signature(conn, schema, "inbound_events", "idx_inbound_events_parsed_to")
    dup_sig = _index_signature(conn, schema, "inbound_events", "ix_inbound_events_parsed_to")
    if canonical_sig is not None and dup_sig is not None:
        if canonical_sig != dup_sig:
            raise RuntimeError(
                "ix_inbound_events_parsed_to is not equivalent to idx_inbound_events_parsed_to."
            )
        op.drop_index("ix_inbound_events_parsed_to", table_name="inbound_events")
    elif canonical_sig is None and dup_sig is not None:
        op.create_index("idx_inbound_events_parsed_to", "inbound_events", ["parsed_to"], unique=False)
        op.drop_index("ix_inbound_events_parsed_to", table_name="inbound_events")
    elif canonical_sig is None and dup_sig is None:
        op.create_index("idx_inbound_events_parsed_to", "inbound_events", ["parsed_to"], unique=False)


def _reconcile_other_tables(conn, inspector, schema: str) -> None:
    ep_cols = _column_map(conn, schema, "email_provider_settings")
    for ts_col in ("created_at", "updated_at"):
        if ep_cols[ts_col]["is_nullable"] == "NO":
            op.execute(
                sa.text(f"ALTER TABLE email_provider_settings ALTER COLUMN {ts_col} DROP NOT NULL")
            )

    cl_indexes = {idx["name"]: idx for idx in inspector.get_indexes("campaign_leads", schema=schema)}
    if "ix_campaign_leads_status" not in cl_indexes:
        op.create_index("ix_campaign_leads_status", "campaign_leads", ["status"], unique=False)
    elif cl_indexes["ix_campaign_leads_status"]["column_names"] != ["status"]:
        raise RuntimeError("ix_campaign_leads_status has an unexpected definition.")

    sl_indexes = {idx["name"]: idx for idx in inspector.get_indexes("sending_logs", schema=schema)}
    for idx_name, cols_list in (
        ("ix_sending_logs_user_delivered_at", ["user_id", "delivered_at"]),
        ("ix_sending_logs_user_bounced_at", ["user_id", "bounced_at"]),
    ):
        if idx_name not in sl_indexes:
            op.create_index(idx_name, "sending_logs", cols_list, unique=False)
        elif sl_indexes[idx_name]["column_names"] != cols_list:
            raise RuntimeError(f"{idx_name} has an unexpected definition.")


def upgrade() -> None:
    if op.get_context().as_sql:
        raise RuntimeError("018_reconcile_schema requires online database inspection.")

    conn = op.get_bind()
    inspector = sa.inspect(conn)
    schema = _current_schema(conn)

    _reconcile_enums(conn, schema)
    _reconcile_companies(conn, inspector, schema)
    _reconcile_leads(conn, inspector, schema)
    _reconcile_contact_emails(conn, inspector, schema)
    _reconcile_lead_scores(conn, inspector, schema)
    _reconcile_extra_columns(conn, schema, "lead_discovery_jobs", _DISCOVERY_JOBS_EXTRA_COLUMNS)
    _reconcile_discovered_domains(conn, inspector, schema)
    _reconcile_inbound_events(conn, schema)
    _reconcile_other_tables(conn, inspector, schema)


def downgrade() -> None:
    raise NotImplementedError(
        "018_reconcile_schema refuses automatic downgrade because it reconciles "
        "pre-existing tables and extends PostgreSQL enum types."
    )
