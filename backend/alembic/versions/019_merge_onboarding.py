"""Merge onboarding and schema reconciliation branches.

Revision ID: 019_merge_onboarding
Revises: 018_reconcile_schema, 015_onboarding
"""
from __future__ import annotations


revision = "019_merge_onboarding"
down_revision = ("018_reconcile_schema", "015_onboarding")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
