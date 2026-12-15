"""PostgreSQL-only locking tests for campaign-step finalization."""
import asyncio
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from urllib.parse import urlparse
from uuid import uuid4
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

import app.models  # Ensure every mapped table is registered on Base.metadata.
from app.database import Base
from app.models import (
    Campaign,
    CampaignLead,
    CampaignLeadStatus,
    EmailProviderSettings,
    Lead,
    ProviderType,
    SendingLog,
    SequenceStep,
    User,
)
from app.models.campaign import CampaignStatus
from app.models.sending_log import SendStatus
from app.routes import webhooks
from app.services.campaign_step_finalizer import enqueue_finalized_campaign_step
from app.services import campaign_guard
from app.services.webhook_parser import parse_sendgrid_event
from app.workers import campaign_worker, email_worker


@pytest.fixture
def postgres_factory(monkeypatch):
    database_url = os.environ.get("TEST_POSTGRES_URL")
    if not database_url:
        pytest.skip("Set TEST_POSTGRES_URL to a local isolated PostgreSQL server")

    parsed_url = urlparse(database_url)
    if parsed_url.hostname not in ("localhost", "127.0.0.1", "::1"):
        pytest.fail("TEST_POSTGRES_URL must point to a local PostgreSQL server")

    schema_name = f"phase2a_{uuid4().hex}"
    admin_engine = create_engine(database_url, pool_pre_ping=True)
    with admin_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema_name}"'))

    engine = create_engine(
        database_url,
        connect_args={"options": f"-csearch_path={schema_name}"},
        pool_size=4,
        max_overflow=2,
    )
    try:
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        monkeypatch.setattr(email_worker, "SessionLocal", factory)
        yield factory
    finally:
        engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema_name}" CASCADE'))
        admin_engine.dispose()


def test_worker_and_webhook_finalize_concurrently_once(
    postgres_factory, monkeypatch
):
    factory = postgres_factory
    db = factory()
    user = User(
        email=f"{uuid4()}@example.test",
        hashed_password="test-hash",
        full_name="Postgres Test",
    )
    lead = Lead(
        org_id=uuid4(),
        first_name="Ari",
        last_name="Lee",
        full_name="Ari Lee",
        email="ari@example.test",
        do_not_contact=False,
        is_do_not_contact=False,
    )
    db.add_all([user, lead])
    db.flush()
    campaign = Campaign(
        user_id=user.id,
        name="Concurrent finalization",
        status=CampaignStatus.ACTIVE,
    )
    provider = EmailProviderSettings(
        user_id=user.id,
        provider_type=ProviderType.SENDGRID,
        from_name="Sender",
        from_email="sender@example.test",
        sendgrid_webhook_public_key="test-key",
    )
    db.add_all([campaign, provider])
    db.flush()
    campaign_lead = CampaignLead(
        campaign_id=campaign.id,
        lead_id=lead.id,
        status=CampaignLeadStatus.PROCESSING.value,
        current_step_index=1,
        last_step_index=0,
        next_run_at=datetime.utcnow() - timedelta(seconds=1),
    )
    db.add(campaign_lead)
    db.flush()
    db.add_all([
        SequenceStep(
            campaign_id=campaign.id,
            step_index=1,
            delay_days=0,
            subject_template="Subject 1",
            body_template="Body 1",
        ),
        SequenceStep(
            campaign_id=campaign.id,
            step_index=2,
            delay_days=2,
            subject_template="Subject 2",
            body_template="Body 2",
        ),
    ])
    sending_log = SendingLog(
        user_id=user.id,
        lead_id=lead.id,
        campaign_id=campaign.id,
        campaign_lead_id=campaign_lead.id,
        provider_settings_id=provider.id,
        step_index=1,
        provider_type=ProviderType.SENDGRID.value,
        to_email=lead.email,
        subject="Subject 1",
        message_id=f"postgres-{uuid4()}",
        provider_message_id="<postgres-rfc-id@example.test>",
        status=SendStatus.SENDING,
    )
    db.add(sending_log)
    db.commit()
    identifiers = {
        "campaign_lead_id": campaign_lead.id,
        "lead_id": lead.id,
        "org_id": lead.org_id,
        "provider_settings_id": provider.id,
        "sending_log_id": sending_log.id,
        "user_id": user.id,
    }
    db.close()

    enqueue = Mock()
    monkeypatch.setattr(campaign_worker.run_sequence_step, "apply_async", enqueue)
    barrier = threading.Barrier(2)

    def worker_finalization():
        barrier.wait()
        result = email_worker._record_campaign_send_acceptance(
            sending_log_id=identifiers["sending_log_id"],
            provider_message_id="<postgres-rfc-id@example.test>",
        )
        enqueue_finalized_campaign_step(
            campaign_lead_id=identifiers["campaign_lead_id"],
            step_index=1,
            result=result,
        )
        return result

    def webhook_finalization():
        payload = {
            "event": "delivered",
            "email": "ari@example.test",
            "from": "sender@example.test",
            "sg_event_id": "postgres-concurrent-event",
            "sg_message_id": "postgres-sendgrid-id.filter0001",
            "smtp-id": "<postgres-rfc-id@example.test>",
            "timestamp": int(datetime.utcnow().timestamp()),
            "custom_args": {
                "prosario_provider_settings_id": str(
                    identifiers["provider_settings_id"]
                ),
                "prosario_sending_log_id": str(identifiers["sending_log_id"]),
                "prosario_user_id": str(identifiers["user_id"]),
                "prosario_org_id": str(identifiers["org_id"]),
                "prosario_lead_id": str(identifiers["lead_id"]),
            },
        }
        event = parse_sendgrid_event(payload)[0]
        barrier.wait()
        session = factory()
        try:
            return asyncio.run(
                webhooks.process_webhook_event(
                    "sendgrid",
                    event,
                    str(identifiers["org_id"]),
                    session,
                    provider_settings_id=identifiers["provider_settings_id"],
                )
            )
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        worker_future = pool.submit(worker_finalization)
        webhook_future = pool.submit(webhook_finalization)
        worker_result = worker_future.result(timeout=30)
        webhook_result = webhook_future.result(timeout=30)

    db = factory()
    enrollment = db.get(CampaignLead, identifiers["campaign_lead_id"])
    saved_log = db.get(SendingLog, identifiers["sending_log_id"])
    assert worker_result.recorded
    assert webhook_result["status"] == "processed"
    assert enrollment.last_step_index == 1
    assert enrollment.current_step_index == 1
    assert enrollment.next_run_at is not None
    assert saved_log.status == SendStatus.SENT
    assert enqueue.call_count == 1
    db.close()


def test_concurrent_campaign_claims_reserve_daily_quota_once(
    postgres_factory, monkeypatch
):
    factory = postgres_factory
    monkeypatch.setattr(campaign_guard, "strict_safe_mode_daily_cap", lambda *_: 1)
    db = factory()
    user = User(
        email=f"{uuid4()}@example.test",
        hashed_password="test-hash",
        full_name="Quota Reservation Test",
    )
    db.add(user)
    db.flush()
    provider = EmailProviderSettings(
        user_id=user.id,
        provider_type=ProviderType.SENDGRID,
        from_name="Sender",
        from_email="sender@example.test",
    )
    db.add(provider)
    db.flush()
    claims = []
    for index in range(2):
        lead = Lead(
            org_id=uuid4(),
            first_name="Ari",
            last_name=f"Lead{index}",
            full_name=f"Ari Lead{index}",
            email=f"ari{index}@example.test",
            do_not_contact=False,
            is_do_not_contact=False,
        )
        db.add(lead)
        db.flush()
        campaign = Campaign(
            user_id=user.id,
            name=f"Quota campaign {index}",
            status=CampaignStatus.ACTIVE,
        )
        db.add(campaign)
        db.flush()
        enrollment = CampaignLead(
            campaign_id=campaign.id,
            lead_id=lead.id,
            status=CampaignLeadStatus.PENDING.value,
            current_step_index=0,
            last_step_index=0,
            next_run_at=datetime.utcnow() - timedelta(seconds=1),
        )
        db.add(enrollment)
        db.add(
            SequenceStep(
                campaign_id=campaign.id,
                step_index=1,
                delay_days=0,
                subject_template="Subject",
                body_template="Body",
            )
        )
        db.flush()
        claims.append(
            {
                "user_id": user.id,
                "campaign_id": campaign.id,
                "campaign_lead_id": enrollment.id,
                "lead_id": lead.id,
                "to_email": lead.email,
                "subject": "Subject",
                "body": "Body",
                "step_index": 1,
                "message_id": f"quota-{uuid4()}",
                "retry_count": 0,
            }
        )
    db.commit()
    db.close()

    barrier = threading.Barrier(2)

    def claim_step(claim):
        barrier.wait()
        return email_worker._claim_campaign_step(**claim)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(claim_step, claims))

    assert sorted(result["status"] for result in results) == [
        "claimed",
        "quota_deferred",
    ]
