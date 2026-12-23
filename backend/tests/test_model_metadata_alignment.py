"""Metadata-only tests verifying SQLAlchemy model alignment (no database connection)."""

from __future__ import annotations

from sqlalchemy import JSON, Text

import app.models  # noqa: F401
from app.database import Base


def test_all_23_mapped_tables_are_registered() -> None:
    expected_tables = {
        "users",
        "leads",
        "campaigns",
        "campaign_leads",
        "sequence_steps",
        "email_provider_settings",
        "sending_logs",
        "inbound_events",
        "org_quotas",
        "lead_tags",
        "lead_discovery_jobs",
        "discovered_domains",
        "email_warmup_domains",
        "companies",
        "contact_emails",
        "lead_scores",
        "business_profiles",
        "user_onboarding_states",
        "onboarding_events",
        "user_feedback",
        "website_analyses",
        "guided_campaign_states",
        "early_access_applications",
        "email_review_drafts",
    }
    assert set(Base.metadata.tables) == expected_tables


def test_inbound_event_metadata_alignment() -> None:
    table = Base.metadata.tables["inbound_events"]

    parsed_to_indexes = [
        idx for idx in table.indexes if [col.name for col in idx.columns] == ["parsed_to"]
    ]
    assert [idx.name for idx in parsed_to_indexes] == ["idx_inbound_events_parsed_to"]

    assert table.c.processed.nullable is True
    assert isinstance(table.c.provider_payload.type, JSON)
    assert type(table.c.provider_payload.type).__name__ == "JSON"
    assert isinstance(table.c.parsed_body_text.type, Text)
    assert isinstance(table.c.processing_error.type, Text)


def test_sending_log_delivery_metric_indexes_in_metadata() -> None:
    table = Base.metadata.tables["sending_logs"]
    indexes = {idx.name: [col.name for col in idx.columns] for idx in table.indexes}
    assert indexes["ix_sending_logs_user_delivered_at"] == ["user_id", "delivered_at"]
    assert indexes["ix_sending_logs_user_bounced_at"] == ["user_id", "bounced_at"]


def test_campaign_lead_status_index_in_metadata() -> None:
    table = Base.metadata.tables["campaign_leads"]
    indexes = {idx.name: [col.name for col in idx.columns] for idx in table.indexes}
    assert indexes["ix_campaign_leads_status"] == ["status"]


def test_email_provider_timestamps_remain_nullable() -> None:
    table = Base.metadata.tables["email_provider_settings"]
    assert table.c.created_at.nullable is True
    assert table.c.updated_at.nullable is True


def test_discovered_domain_discovery_job_fk_has_no_cascade() -> None:
    table = Base.metadata.tables["discovered_domains"]
    fks = [
        fk
        for fk in table.foreign_keys
        if fk.column.table.name == "lead_discovery_jobs" and fk.parent.name == "discovery_job_id"
    ]
    assert len(fks) == 1
    assert fks[0].ondelete is None
