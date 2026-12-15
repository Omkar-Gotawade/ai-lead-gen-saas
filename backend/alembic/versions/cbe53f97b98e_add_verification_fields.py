"""add_verification_fields

Revision ID: cbe53f97b98e
Revises: 2326ddfccc49
Create Date: 2026-10-06 19:47:38.930346

"""
import re

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'cbe53f97b98e'
down_revision = '2326ddfccc49'
branch_labels = None
depends_on = None

_AI_SESSION_COLUMNS = {
    'id': ('uuid', None, 'NO'),
    'user_id': ('uuid', None, 'YES'),
    'business_description': ('text', None, 'NO'),
    'status': ('character varying', 50, 'NO'),
    'error_message': ('character varying', 1000, 'YES'),
    'created_at': ('timestamp without time zone', None, 'NO'),
    'org_id': ('uuid', None, 'YES'),
    'max_leads': ('integer', None, 'NO'),
    'icp_json': ('jsonb', None, 'YES'),
    'strategies_json': ('jsonb', None, 'YES'),
    'discovery_job_ids': ('jsonb', None, 'YES'),
    'qualified_leads_json': ('jsonb', None, 'YES'),
    'leads_found': ('integer', None, 'YES'),
    'leads_scored': ('integer', None, 'YES'),
    'completed_at': ('timestamp without time zone', None, 'YES'),
}

_AI_SESSION_INDEXES = {
    'ai_discovery_sessions_pkey': (('id',), (('pg_catalog.uuid_ops',),), True, True),
    'ix_ai_discovery_sessions_org_id': (('org_id',), (('pg_catalog.uuid_ops',),), False, False),
    'ix_ai_discovery_sessions_status': (('status',), (('pg_catalog.text_ops',), ('pg_catalog.varchar_ops',)), False, False),
    'ix_ai_discovery_sessions_user_id': (('user_id',), (('pg_catalog.uuid_ops',),), False, False),
}

_VERIFICATION_COLUMNS = {
    'send_eligibility': ('character varying', 'varchar', 50, sa.String(length=50)),
    'eligibility_reason': ('character varying', 'varchar', 1000, sa.String(length=1000)),
    'confidence_reasons': ('jsonb', 'jsonb', None, postgresql.JSONB(astext_type=sa.Text())),
    'validation_data': ('jsonb', 'jsonb', None, postgresql.JSONB(astext_type=sa.Text())),
}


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


def _validate_and_drop_ai_discovery_sessions(conn, inspector) -> None:
    if not inspector.has_table('ai_discovery_sessions'):
        return

    schema = conn.execute(sa.text("SELECT current_schema()")).scalar_one()
    relation_oid = conn.execute(
        sa.text(
            """
            SELECT c.oid
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = :schema AND c.relname = 'ai_discovery_sessions' AND c.relkind = 'r'
            """
        ),
        {"schema": schema},
    ).scalar_one_or_none()
    if relation_oid is None:
        raise RuntimeError("ai_discovery_sessions is not a regular PostgreSQL table.")

    col_rows = conn.execute(
        sa.text(
            """
            SELECT column_name, data_type, character_maximum_length, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = :schema AND table_name = 'ai_discovery_sessions'
            """
        ),
        {"schema": schema},
    ).mappings().all()
    actual_cols = {row['column_name']: row for row in col_rows}
    if set(actual_cols) != set(_AI_SESSION_COLUMNS):
        raise RuntimeError("ai_discovery_sessions has an unexpected column structure.")
    for name, (exp_type, exp_len, exp_null) in _AI_SESSION_COLUMNS.items():
        col = actual_cols[name]
        if (
            col['data_type'] != exp_type
            or col['character_maximum_length'] != exp_len
            or col['is_nullable'] != exp_null
            or col['column_default'] is not None
        ):
            raise RuntimeError(f"ai_discovery_sessions.{name} has an unexpected definition.")

    pk = inspector.get_pk_constraint('ai_discovery_sessions', schema=schema)
    if pk.get('name') != 'ai_discovery_sessions_pkey' or pk.get('constrained_columns') != ['id']:
        raise RuntimeError("ai_discovery_sessions has an unexpected primary key.")
    if (
        inspector.get_unique_constraints('ai_discovery_sessions', schema=schema)
        or inspector.get_check_constraints('ai_discovery_sessions', schema=schema)
        or inspector.get_foreign_keys('ai_discovery_sessions', schema=schema)
    ):
        raise RuntimeError("ai_discovery_sessions has unexpected constraints.")

    has_blocking_deps = conn.execute(
        sa.text(
            """
            SELECT (
                EXISTS (SELECT 1 FROM pg_constraint WHERE contype IN ('x') AND conrelid = :oid)
                OR EXISTS (SELECT 1 FROM pg_constraint WHERE contype = 'f' AND confrelid = :oid)
                OR EXISTS (
                    SELECT 1 FROM pg_depend d
                    JOIN pg_rewrite r ON d.classid = 'pg_rewrite'::regclass AND d.objid = r.oid
                    JOIN pg_class dep ON dep.oid = r.ev_class
                    WHERE d.refclassid = 'pg_class'::regclass AND d.refobjid = :oid AND dep.oid <> :oid
                )
                OR EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid = :oid AND NOT tgisinternal)
                OR EXISTS (SELECT 1 FROM pg_policy WHERE polrelid = :oid)
            )
            """
        ),
        {"oid": relation_oid},
    ).scalar_one()
    if has_blocking_deps:
        raise RuntimeError("ai_discovery_sessions has dependent objects, triggers, or policies.")

    index_rows = conn.execute(
        sa.text(
            """
            SELECT idx_rel.relname AS index_name,
                   am.amname AS access_method,
                   idx.indisunique AS is_unique,
                   idx.indisprimary AS is_primary,
                   idx.indisexclusion AS is_exclusion,
                   idx.indisvalid AS is_valid,
                   idx.indisready AS is_ready,
                   idx.indislive AS is_live,
                   idx.indimmediate AS is_immediate,
                   idx.indisclustered AS is_clustered,
                   idx.indisreplident AS is_replica_identity,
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
            JOIN pg_am am ON am.oid = idx_rel.relam
            WHERE idx.indrelid = :oid
            """
        ),
        {"oid": relation_oid},
    ).mappings().all()

    actual_indexes = {}
    for row in index_rows:
        actual_indexes[row['index_name']] = row
    if set(actual_indexes) != set(_AI_SESSION_INDEXES):
        raise RuntimeError("ai_discovery_sessions has unexpected indexes.")
    for idx_name, (exp_cols, allowed_opclasses, exp_unique, exp_primary) in _AI_SESSION_INDEXES.items():
        row = actual_indexes[idx_name]
        key_opts = tuple(None if v is None else int(v) for v in (row['key_options'] or ()))
        if (
            row['access_method'] != 'btree'
            or bool(row['is_unique']) != exp_unique
            or bool(row['is_primary']) != exp_primary
            or bool(row['is_exclusion'])
            or not (row['is_valid'] and row['is_ready'] and row['is_live'] and row['is_immediate'])
            or bool(row['is_clustered'])
            or bool(row['is_replica_identity'])
            or int(row['key_count']) != len(exp_cols)
            or int(row['attribute_count']) != len(exp_cols)
            or row['expressions'] is not None
            or row['predicate'] is not None
            or tuple(row['indexed_items'] or ()) != exp_cols
            or tuple(row['operator_classes'] or ()) not in allowed_opclasses
            or key_opts != (0,) * len(exp_cols)
        ):
            raise RuntimeError(f"ai_discovery_sessions index {idx_name} has an unexpected definition.")

    row_count = conn.execute(sa.text("SELECT count(*) FROM ai_discovery_sessions")).scalar_one()
    if row_count:
        raise RuntimeError("ai_discovery_sessions contains records; aborting without dropping.")

    op.drop_index('ix_ai_discovery_sessions_org_id', table_name='ai_discovery_sessions')
    op.drop_index('ix_ai_discovery_sessions_status', table_name='ai_discovery_sessions')
    op.drop_index('ix_ai_discovery_sessions_user_id', table_name='ai_discovery_sessions')
    op.drop_table('ai_discovery_sessions')


def upgrade() -> None:
    if op.get_context().as_sql:
        op.drop_index('ix_ai_discovery_sessions_org_id', table_name='ai_discovery_sessions')
        op.drop_index('ix_ai_discovery_sessions_status', table_name='ai_discovery_sessions')
        op.drop_index('ix_ai_discovery_sessions_user_id', table_name='ai_discovery_sessions')
        op.drop_table('ai_discovery_sessions')
        op.add_column('discovered_domains', sa.Column('send_eligibility', sa.String(length=50), nullable=True))
        op.add_column('discovered_domains', sa.Column('eligibility_reason', sa.String(length=1000), nullable=True))
        op.add_column('discovered_domains', sa.Column('confidence_reasons', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
        op.add_column('discovered_domains', sa.Column('validation_data', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
        op.alter_column('discovered_domains', 'email_confidence',
                   existing_type=sa.INTEGER(),
                   server_default=None,
                   existing_nullable=True,
                   existing_server_default=sa.text('0'))
        op.alter_column('discovered_domains', 'email_confidence',
                   existing_type=sa.INTEGER(),
                   type_=sa.String(length=10),
                   existing_nullable=True,
                   postgresql_using='email_confidence::text')
        return

    conn = op.get_bind()
    inspector = sa.inspect(conn)

    _validate_and_drop_ai_discovery_sessions(conn, inspector)

    schema = conn.execute(sa.text("SELECT current_schema()")).scalar_one()
    dd_col_rows = conn.execute(
        sa.text(
            """
            SELECT column_name, data_type, udt_name, character_maximum_length,
                   is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = :schema AND table_name = 'discovered_domains'
            """
        ),
        {"schema": schema},
    ).mappings().all()
    dd_cols = {row['column_name']: row for row in dd_col_rows}

    for col_name, (exp_data_type, exp_udt, exp_len, sa_type) in _VERIFICATION_COLUMNS.items():
        existing = dd_cols.get(col_name)
        if existing is None:
            op.add_column('discovered_domains', sa.Column(col_name, sa_type, nullable=True))
        elif (
            existing['data_type'] != exp_data_type
            or existing['udt_name'] != exp_udt
            or existing['character_maximum_length'] != exp_len
            or existing['is_nullable'] != 'YES'
            or existing['column_default'] is not None
        ):
            raise RuntimeError(f"discovered_domains.{col_name} has an incompatible definition.")

    confidence = dd_cols.get('email_confidence')
    if confidence is None:
        op.add_column('discovered_domains', sa.Column('email_confidence', sa.String(length=10), nullable=True))
    else:
        if confidence['udt_name'] not in {'int4', 'varchar'}:
            raise RuntimeError("discovered_domains.email_confidence has an unsupported type.")
        if confidence['udt_name'] == 'varchar' and confidence['character_maximum_length'] is not None and int(confidence['character_maximum_length']) < 1:
            raise RuntimeError("discovered_domains.email_confidence has an unsupported length.")

        invalid_values = conn.execute(
            sa.text(
                """
                SELECT EXISTS (
                    SELECT 1 FROM discovered_domains
                    WHERE email_confidence IS NOT NULL
                      AND (
                        length(email_confidence::text) > 10
                        OR email_confidence::text !~ '^[0-9]{1,3}$'
                        OR CASE
                            WHEN email_confidence::text ~ '^[0-9]{1,3}$'
                            THEN email_confidence::text::integer > 100
                            ELSE TRUE
                        END
                      )
                )
                """
            )
        ).scalar_one()
        if invalid_values:
            raise RuntimeError("discovered_domains.email_confidence contains unsupported values.")

        existing_nullable = confidence['is_nullable'] == 'YES'
        existing_sa_type = sa.INTEGER() if confidence['udt_name'] == 'int4' else sa.String(length=confidence['character_maximum_length'])
        default_val = confidence['column_default']
        if default_val is not None:
            if not _default_is_zero(str(default_val)):
                raise RuntimeError("discovered_domains.email_confidence has an unexpected server default.")
            op.alter_column(
                'discovered_domains',
                'email_confidence',
                existing_type=existing_sa_type,
                server_default=None,
                existing_nullable=existing_nullable,
                existing_server_default=sa.text('0'),
            )

        if confidence['udt_name'] != 'varchar' or confidence['character_maximum_length'] != 10:
            op.alter_column(
                'discovered_domains',
                'email_confidence',
                existing_type=existing_sa_type,
                type_=sa.String(length=10),
                existing_nullable=existing_nullable,
                postgresql_using='email_confidence::text',
            )

        if not existing_nullable:
            op.alter_column(
                'discovered_domains',
                'email_confidence',
                existing_type=sa.String(length=10),
                nullable=True,
                existing_nullable=False,
            )


def downgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.alter_column('discovered_domains', 'email_confidence',
               existing_type=sa.String(length=10),
               type_=sa.INTEGER(),
               existing_nullable=True,
               postgresql_using='email_confidence::integer')
    op.alter_column('discovered_domains', 'email_confidence',
               existing_type=sa.INTEGER(),
               server_default=sa.text('0'),
               existing_nullable=True,
               existing_server_default=None)
    op.drop_column('discovered_domains', 'validation_data')
    op.drop_column('discovered_domains', 'confidence_reasons')
    op.drop_column('discovered_domains', 'eligibility_reason')
    op.drop_column('discovered_domains', 'send_eligibility')
    op.create_table('ai_discovery_sessions',
    sa.Column('id', sa.UUID(), autoincrement=False, nullable=False),
    sa.Column('user_id', sa.UUID(), autoincrement=False, nullable=True),
    sa.Column('business_description', sa.TEXT(), autoincrement=False, nullable=False),
    sa.Column('status', sa.VARCHAR(length=50), autoincrement=False, nullable=False),
    sa.Column('error_message', sa.VARCHAR(length=1000), autoincrement=False, nullable=True),
    sa.Column('created_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=False),
    sa.Column('org_id', sa.UUID(), autoincrement=False, nullable=True),
    sa.Column('max_leads', sa.INTEGER(), autoincrement=False, nullable=False),
    sa.Column('icp_json', postgresql.JSONB(astext_type=sa.Text()), autoincrement=False, nullable=True),
    sa.Column('strategies_json', postgresql.JSONB(astext_type=sa.Text()), autoincrement=False, nullable=True),
    sa.Column('discovery_job_ids', postgresql.JSONB(astext_type=sa.Text()), autoincrement=False, nullable=True),
    sa.Column('qualified_leads_json', postgresql.JSONB(astext_type=sa.Text()), autoincrement=False, nullable=True),
    sa.Column('leads_found', sa.INTEGER(), autoincrement=False, nullable=True),
    sa.Column('leads_scored', sa.INTEGER(), autoincrement=False, nullable=True),
    sa.Column('completed_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=True),
    sa.PrimaryKeyConstraint('id', name='ai_discovery_sessions_pkey')
    )
    op.create_index('ix_ai_discovery_sessions_user_id', 'ai_discovery_sessions', ['user_id'], unique=False)
    op.create_index('ix_ai_discovery_sessions_status', 'ai_discovery_sessions', ['status'], unique=False)
    op.create_index('ix_ai_discovery_sessions_org_id', 'ai_discovery_sessions', ['org_id'], unique=False)
    # ### end Alembic commands ###
