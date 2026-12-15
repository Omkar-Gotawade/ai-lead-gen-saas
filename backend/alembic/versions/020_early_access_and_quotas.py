"""Add User RBAC columns and early_access_applications table.

Revision ID: 020_early_access_and_quotas
Revises: 019_merge_onboarding
Create Date: 2026-12-13
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "020_early_access_and_quotas"
down_revision = "019_merge_onboarding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    user_columns = {col["name"] for col in inspector.get_columns("users")}
    if "role" not in user_columns:
        op.add_column(
            "users",
            sa.Column("role", sa.String(length=32), nullable=False, server_default="user"),
        )
    if "is_active" not in user_columns:
        op.add_column(
            "users",
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        )

    existing_checks = {ck["name"] for ck in inspector.get_check_constraints("users")}
    if "ck_users_role" not in existing_checks:
        op.create_check_constraint("ck_users_role", "users", "role IN ('user', 'admin')")

    if "early_access_applications" not in inspector.get_table_names():
        op.create_table(
            "early_access_applications",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("email", sa.String(length=320), nullable=False),
            sa.Column("full_name", sa.String(length=255), nullable=False),
            sa.Column("company_name", sa.String(length=255), nullable=True),
            sa.Column("role", sa.String(length=120), nullable=True),
            sa.Column("use_case", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
            sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.Column("rejection_reason", sa.Text(), nullable=True),
            sa.Column("invite_token_hash", sa.String(length=128), nullable=True),
            sa.Column("invite_expires_at", sa.DateTime(), nullable=True),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
            sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
            sa.CheckConstraint(
                "status IN ('pending', 'approved', 'rejected', 'activated')",
                name="ck_early_access_status",
            ),
            sa.UniqueConstraint("invite_token_hash"),
            sa.UniqueConstraint("user_id"),
        )
        op.create_index(
            "ix_early_access_applications_email",
            "early_access_applications",
            ["email"],
            unique=True,
        )
        op.create_index(
            "ix_early_access_applications_status",
            "early_access_applications",
            ["status"],
            unique=False,
        )
        op.create_index(
            "ix_early_access_applications_reviewed_by",
            "early_access_applications",
            ["reviewed_by"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "early_access_applications" in tables:
        app_count = bind.execute(sa.text("SELECT COUNT(*) FROM early_access_applications")).scalar() or 0
        if app_count > 0:
            raise RuntimeError(
                "Refusing downgrade of 020_early_access_and_quotas: early_access_applications contains data."
            )

    user_cols = {col["name"] for col in inspector.get_columns("users")}
    if {"role", "is_active"}.issubset(user_cols):
        modified_users = bind.execute(
            sa.text("SELECT COUNT(*) FROM users WHERE role <> 'user' OR is_active = false")
        ).scalar() or 0
        if modified_users > 0:
            raise RuntimeError(
                "Refusing downgrade of 020_early_access_and_quotas: users have non-default role or is_active."
            )

    if "early_access_applications" in tables:
        op.drop_index("ix_early_access_applications_reviewed_by", table_name="early_access_applications")
        op.drop_index("ix_early_access_applications_status", table_name="early_access_applications")
        op.drop_index("ix_early_access_applications_email", table_name="early_access_applications")
        op.drop_table("early_access_applications")

    existing_checks = {ck["name"] for ck in inspector.get_check_constraints("users")}
    if "ck_users_role" in existing_checks:
        op.drop_constraint("ck_users_role", "users", type_="check")
    if "is_active" in user_cols:
        op.drop_column("users", "is_active")
    if "role" in user_cols:
        op.drop_column("users", "role")
