import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.database import Base
from app.models import (
    Campaign,
    CampaignLead,
    CampaignLeadStatus,
    EmailProviderSettings,
    InboundEvent,
    Lead,
    ProviderType,
    SendingLog,
    SequenceStep,
    User,
)
from app.models.campaign import CampaignStatus
from app.models.sending_log import SendStatus
from app.workers import campaign_worker, email_worker
from app.routes import email_provider as provider_routes
from app.routes import metrics as metrics_routes
from app.routes import webhooks as webhook_routes
from app.services import campaign_guard
from app.services import email_sender
from app.services.email_sender import EmailSendResult
from app.services.webhook_parser import parse_sendgrid_event


@compiles(JSONB, "sqlite")
def _compile_jsonb_for_sqlite(type_, compiler, **kwargs):
    return "JSON"


@compiles(UUID, "sqlite")
def _compile_uuid_for_sqlite(type_, compiler, **kwargs):
    return "CHAR(32)"


@pytest.fixture
def db_factory(tmp_path, monkeypatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'campaign-tests.sqlite'}",
        connect_args={"check_same_thread": False, "timeout": 20},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(campaign_worker, "SessionLocal", factory)
    monkeypatch.setattr(email_worker, "SessionLocal", factory)
    monkeypatch.setattr(email_worker.time, "sleep", lambda _: None)
    yield factory
    engine.dispose()


def _seed_campaign(
    db_factory,
    *,
    steps=2,
    status=CampaignLeadStatus.PENDING.value,
    due_at=None,
    provider_type=ProviderType.SMTP,
):
    db = db_factory()
    org_id = uuid4()
    user = User(email=f"{uuid4()}@example.test", hashed_password="test-hash", full_name="Test Sender")
    lead = Lead(
        org_id=org_id,
        first_name="Ari",
        last_name="Lee",
        full_name="Ari Lee",
        email="ari@example.test",
        do_not_contact=False,
        is_do_not_contact=False,
    )
    db.add_all([user, lead])
    db.flush()
    campaign = Campaign(user_id=user.id, name="Test", status=CampaignStatus.ACTIVE)
    db.add(campaign)
    db.flush()
    now = datetime.utcnow()
    campaign_lead = CampaignLead(
        campaign_id=campaign.id,
        lead_id=lead.id,
        status=status,
        current_step_index=0,
        last_step_index=0,
        next_run_at=due_at or now - timedelta(seconds=1),
    )
    db.add(campaign_lead)
    for index in range(1, steps + 1):
        db.add(
            SequenceStep(
                campaign_id=campaign.id,
                step_index=index,
                delay_days=3 if index > 1 else 0,
                subject_template=f"Subject {index}",
                body_template=f"Body {index}",
            )
        )
    provider = EmailProviderSettings(
        user_id=user.id,
        provider_type=provider_type,
        from_name="Test",
        from_email="sender@example.test",
        sendgrid_webhook_public_key=(
            "test-public-key" if provider_type == ProviderType.SENDGRID else None
        ),
    )
    db.add(provider)
    db.commit()
    data = {
        "campaign_id": campaign.id,
        "campaign_lead_id": campaign_lead.id,
        "lead_id": lead.id,
        "user_id": user.id,
        "org_id": org_id,
        "provider_settings_id": provider.id,
    }
    db.close()
    return data


def _configure_campaign_worker(monkeypatch):
    monkeypatch.setattr(campaign_worker, "enforce_campaign_send_limit", lambda **kwargs: None)
    monkeypatch.setattr(
        campaign_worker,
        "get_user_sending_behavior",
        lambda **kwargs: {"bounce_rate": 0.0, "spam_rate": 0.0},
    )
    monkeypatch.setattr(campaign_worker, "enforce_behavior_safety", lambda **kwargs: False)
    monkeypatch.setattr(
        campaign_worker,
        "get_user_domain_authentication",
        lambda **kwargs: {"spf_configured": True, "dkim_configured": True},
    )
    monkeypatch.setattr(
        campaign_worker,
        "analyze_email",
        lambda **kwargs: {"level": "safe", "issues": []},
    )
    monkeypatch.setattr(campaign_worker, "can_send_email", lambda analysis: True)


def _save_sent_step(db_factory, data, step_index, sent_at):
    db = db_factory()
    db.add(
        SendingLog(
            user_id=data["user_id"],
            lead_id=data["lead_id"],
            campaign_id=data["campaign_id"],
            campaign_lead_id=data["campaign_lead_id"],
            provider_settings_id=data.get("provider_settings_id"),
            step_index=step_index,
            provider_type="smtp",
            to_email="ari@example.test",
            subject=f"Subject {step_index}",
            message_id=f"sent-{data['campaign_lead_id']}-{step_index}",
            status=SendStatus.SENT,
            sent_at=sent_at,
        )
    )
    db.commit()
    db.close()


def _campaign_send_args(data):
    return {
        "user_id": str(data["user_id"]),
        "to_email": "ari@example.test",
        "subject": "Subject 1",
        "body": "Body 1",
        "lead_id": str(data["lead_id"]),
        "campaign_id": str(data["campaign_id"]),
        "campaign_lead_id": str(data["campaign_lead_id"]),
        "step_index": 1,
    }


def _sendgrid_custom_args(data, sending_log_id=None):
    custom_args = {
        "prosario_provider_settings_id": str(data["provider_settings_id"]),
        "prosario_user_id": str(data["user_id"]),
        "prosario_lead_id": str(data["lead_id"]),
        "prosario_org_id": str(data["org_id"]),
    }
    if sending_log_id is not None:
        custom_args["prosario_sending_log_id"] = str(sending_log_id)
    return custom_args


def _sendgrid_event(
    data,
    sending_log_id=None,
    *,
    event_type="delivered",
    event_id="event-1",
    sendgrid_message_id="sendgrid-message-id.filter0001",
    rfc_message_id="<rfc-message-id@example.test>",
    recipient="ari@example.test",
    from_email="sender@example.test",
    custom_args=None,
):
    payload = {
        "event": event_type,
        "email": recipient,
        "from": from_email,
        "sg_event_id": event_id,
        "sg_message_id": sendgrid_message_id,
        "smtp-id": rfc_message_id,
        "timestamp": int(datetime.utcnow().timestamp()),
        "custom_args": custom_args or _sendgrid_custom_args(data, sending_log_id),
    }
    return parse_sendgrid_event(payload)[0]


def _create_campaign_sending_log(
    db_factory,
    data,
    *,
    step_index=1,
    status=SendStatus.SENDING,
    rfc_message_id="<rfc-message-id@example.test>",
):
    db = db_factory()
    sending_log = SendingLog(
        user_id=data["user_id"],
        lead_id=data["lead_id"],
        campaign_id=data["campaign_id"],
        campaign_lead_id=data["campaign_lead_id"],
        provider_settings_id=data["provider_settings_id"],
        step_index=step_index,
        provider_message_id=rfc_message_id,
        provider_type="sendgrid",
        to_email="ari@example.test",
        subject=f"Subject {step_index}",
        message_id=f"log-{data['campaign_lead_id']}-{step_index}",
        status=status,
    )
    db.add(sending_log)
    db.commit()
    sending_log_id = sending_log.id
    db.close()
    return sending_log_id


def _exhaust_quota(monkeypatch):
    monkeypatch.setattr(campaign_guard, "strict_safe_mode_daily_cap", lambda db, user_id: 1)
    monkeypatch.setattr(
        campaign_guard,
        "user_daily_send_usage_count",
        lambda db, user_id, **kwargs: 1,
    )


def _defer_for_quota(db_factory, data):
    db = db_factory()
    try:
        return campaign_guard.enforce_campaign_send_limit(
            db,
            data["campaign_id"],
            data["campaign_lead_id"],
            data["user_id"],
        )
    finally:
        db.close()


def test_followup_is_not_dispatched_before_configured_delay(db_factory, monkeypatch):
    delay_days = 3
    now = datetime.utcnow()
    due_at = now + timedelta(days=delay_days)
    data = _seed_campaign(
        db_factory,
        status=CampaignLeadStatus.IN_PROGRESS.value,
        due_at=due_at,
    )
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    campaign_lead.last_step_index = 1
    campaign_lead.current_step_index = 1
    db.commit()
    db.close()
    _save_sent_step(db_factory, data, 1, now)

    _configure_campaign_worker(monkeypatch)
    send_task = Mock()
    monkeypatch.setattr(campaign_worker.send_email_task, "delay", send_task)

    class FrozenDateTime(datetime):
        current = due_at - timedelta(microseconds=1)

        @classmethod
        def utcnow(cls):
            return cls.current

    monkeypatch.setattr(campaign_worker, "datetime", FrozenDateTime)
    campaign_worker.run_sequence_step.run(str(data["campaign_lead_id"]), 2)
    send_task.assert_not_called()


def test_followup_becomes_eligible_at_due_time(db_factory, monkeypatch):
    due_at = datetime.utcnow() + timedelta(days=3)
    data = _seed_campaign(
        db_factory,
        status=CampaignLeadStatus.IN_PROGRESS.value,
        due_at=due_at,
    )
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    campaign_lead.last_step_index = 1
    campaign_lead.current_step_index = 1
    db.commit()
    db.close()
    _save_sent_step(db_factory, data, 1, due_at - timedelta(days=3))
    _configure_campaign_worker(monkeypatch)
    send_task = Mock()
    monkeypatch.setattr(campaign_worker.send_email_task, "delay", send_task)

    class FrozenDateTime(datetime):
        current = due_at

        @classmethod
        def utcnow(cls):
            return cls.current

    monkeypatch.setattr(campaign_worker, "datetime", FrozenDateTime)
    campaign_worker.run_sequence_step.run(str(data["campaign_lead_id"]), 2)

    send_task.assert_called_once()
    db = db_factory()
    lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert lead.status == CampaignLeadStatus.PROCESSING.value
    assert lead.next_run_at == due_at
    db.close()


def test_beat_and_eta_duplicate_dispatches_are_serialized(db_factory, monkeypatch):
    due_at = datetime.utcnow() - timedelta(seconds=1)
    data = _seed_campaign(
        db_factory,
        status=CampaignLeadStatus.IN_PROGRESS.value,
        due_at=due_at,
    )
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    campaign_lead.last_step_index = 1
    campaign_lead.current_step_index = 1
    db.commit()
    db.close()
    _save_sent_step(db_factory, data, 1, due_at - timedelta(days=3))
    _configure_campaign_worker(monkeypatch)
    send_task = Mock()
    monkeypatch.setattr(campaign_worker.send_email_task, "delay", send_task)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda _: campaign_worker.run_sequence_step.run(
                    str(data["campaign_lead_id"]), 2
                ),
                range(2),
            )
        )

    assert results == [None, None]
    assert send_task.call_count == 1


def test_reply_prevents_followup_dispatch(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    campaign_lead.last_step_index = 1
    campaign_lead.current_step_index = 1
    db.commit()
    event = SimpleNamespace(
        to_email="sender@example.test",
        from_email="ari@example.test",
        event_type="reply",
        timestamp=datetime.utcnow(),
        message_id=None,
        raw_data={},
    )
    asyncio.run(
        webhook_routes.process_webhook_event(
            provider="test",
            event_data=event,
            org_id=data["org_id"],
            db=db,
        )
    )
    db.close()
    _configure_campaign_worker(monkeypatch)
    send_task = Mock()
    monkeypatch.setattr(campaign_worker.send_email_task, "delay", send_task)

    campaign_worker.run_sequence_step.run(str(data["campaign_lead_id"]), 2)

    send_task.assert_not_called()


@pytest.mark.parametrize("campaign_status", [CampaignStatus.PAUSED, CampaignStatus.COMPLETED])
def test_inactive_campaign_does_not_send(db_factory, monkeypatch, campaign_status):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    db = db_factory()
    campaign = db.get(Campaign, data["campaign_id"])
    campaign.status = campaign_status
    expected_next_run_at = db.get(
        CampaignLead, data["campaign_lead_id"]
    ).next_run_at
    db.commit()
    db.close()

    monkeypatch.setattr(email_worker.time, "sleep", lambda _: None)
    provider_send = Mock()
    monkeypatch.setattr(email_worker, "send_email", provider_send)
    email_worker.send_email_task.run(
        user_id=str(data["user_id"]),
        to_email="ari@example.test",
        subject="Subject 1",
        body="Body 1",
        lead_id=str(data["lead_id"]),
        campaign_id=str(data["campaign_id"]),
        campaign_lead_id=str(data["campaign_lead_id"]),
        step_index=1,
    )

    provider_send.assert_not_called()
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert campaign_lead.status == CampaignLeadStatus.PENDING.value
    assert campaign_lead.next_run_at == expected_next_run_at
    db.close()


def test_deleted_campaign_does_not_send(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    db = db_factory()
    db.delete(db.get(Campaign, data["campaign_id"]))
    db.commit()
    db.close()

    monkeypatch.setattr(email_worker.time, "sleep", lambda _: None)
    provider_send = Mock()
    monkeypatch.setattr(email_worker, "send_email", provider_send)
    result = email_worker.send_email_task.run(
        user_id=str(data["user_id"]),
        to_email="ari@example.test",
        subject="Subject 1",
        body="Body 1",
        lead_id=str(data["lead_id"]),
        campaign_id=str(data["campaign_id"]),
        campaign_lead_id=str(data["campaign_lead_id"]),
        step_index=1,
    )

    assert result["status"] == "campaign_step_missing"
    provider_send.assert_not_called()


def test_completed_sequence_does_not_schedule_another_step(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, steps=1, status=CampaignLeadStatus.PROCESSING.value)
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    campaign_lead.current_step_index = 1
    db.commit()
    db.close()

    monkeypatch.setattr(email_worker.time, "sleep", lambda _: None)
    monkeypatch.setattr(email_worker, "send_email", lambda **kwargs: "<provider-message-id>")
    eta_task = Mock()
    monkeypatch.setattr(campaign_worker.run_sequence_step, "apply_async", eta_task)
    result = email_worker.send_email_task.run(
        user_id=str(data["user_id"]),
        to_email="ari@example.test",
        subject="Subject 1",
        body="Body 1",
        lead_id=str(data["lead_id"]),
        campaign_id=str(data["campaign_id"]),
        campaign_lead_id=str(data["campaign_lead_id"]),
        step_index=1,
    )

    assert result["status"] == "sent"
    eta_task.assert_not_called()
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert campaign_lead.status == CampaignLeadStatus.COMPLETED.value
    assert campaign_lead.next_run_at is None
    db.close()


def test_retry_does_not_duplicate_an_accepted_send(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    monkeypatch.setattr(campaign_worker.run_sequence_step, "apply_async", Mock())
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    campaign_lead.current_step_index = 1
    db.commit()
    db.close()
    monkeypatch.setattr(email_worker.time, "sleep", lambda _: None)
    provider_send = Mock(return_value="<provider-message-id>")
    monkeypatch.setattr(email_worker, "send_email", provider_send)

    arguments = dict(
        user_id=str(data["user_id"]),
        to_email="ari@example.test",
        subject="Subject 1",
        body="Body 1",
        lead_id=str(data["lead_id"]),
        campaign_id=str(data["campaign_id"]),
        campaign_lead_id=str(data["campaign_lead_id"]),
        step_index=1,
    )
    first = email_worker.send_email_task.run(**arguments)
    second = email_worker.send_email_task.run(**arguments)

    assert first["status"] == "sent"
    assert second["status"] == "duplicate_db"
    assert provider_send.call_count == 1
    db = db_factory()
    assert db.query(SendingLog).filter(
        SendingLog.campaign_lead_id == data["campaign_lead_id"],
        SendingLog.step_index == 1,
        SendingLog.status == SendStatus.SENT,
    ).count() == 1
    db.close()


def test_concurrent_campaign_deliveries_share_one_provider_request(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    provider_started = Event()
    release_provider = Event()
    monkeypatch.setattr(campaign_worker.run_sequence_step, "apply_async", Mock())

    def blocked_provider_send(**kwargs):
        provider_started.set()
        assert release_provider.wait(timeout=5)
        return "<provider-message-id>"

    provider_send = Mock(side_effect=blocked_provider_send)
    monkeypatch.setattr(email_worker, "send_email", provider_send)
    arguments = _campaign_send_args(data)

    with ThreadPoolExecutor(max_workers=1) as pool:
        first_delivery = pool.submit(email_worker.send_email_task.run, **arguments)
        assert provider_started.wait(timeout=5)
        second_result = email_worker.send_email_task.run(**arguments)
        release_provider.set()
        first_result = first_delivery.result(timeout=5)

    assert first_result["status"] == "sent"
    assert second_result["status"] == "send_in_progress"
    assert provider_send.call_count == 1


def test_provider_timeout_is_ambiguous_and_not_retried(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    provider_send = Mock(side_effect=TimeoutError("provider timed out"))
    monkeypatch.setattr(email_worker, "send_email", provider_send)
    arguments = _campaign_send_args(data)

    first_result = email_worker.send_email_task.run(**arguments)
    second_result = email_worker.send_email_task.run(**arguments)

    assert first_result["status"] == "provider_outcome_unknown"
    assert second_result["status"] == "provider_outcome_unknown"
    assert provider_send.call_count == 1
    db = db_factory()
    sending_log = db.query(SendingLog).filter(
        SendingLog.campaign_lead_id == data["campaign_lead_id"],
        SendingLog.step_index == 1,
    ).one()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert sending_log.status == SendStatus.AMBIGUOUS
    assert campaign_lead.status == CampaignLeadStatus.STOPPED.value
    assert campaign_lead.stop_reason == "provider_outcome_unknown"
    db.close()


def test_worker_interruption_stale_claim_becomes_ambiguous(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)

    class WorkerInterrupted(BaseException):
        pass

    provider_send = Mock(side_effect=WorkerInterrupted())
    monkeypatch.setattr(email_worker, "send_email", provider_send)
    arguments = _campaign_send_args(data)

    with pytest.raises(WorkerInterrupted):
        email_worker.send_email_task.run(**arguments)

    db = db_factory()
    sending_log = db.query(SendingLog).filter(
        SendingLog.campaign_lead_id == data["campaign_lead_id"],
        SendingLog.step_index == 1,
    ).one()
    assert sending_log.status == SendStatus.SENDING
    sending_log.created_at = datetime.utcnow() - timedelta(minutes=32)
    db.commit()
    db.close()

    result = email_worker.send_email_task.run(**arguments)

    assert result["status"] == "provider_outcome_unknown"
    assert provider_send.call_count == 1
    db = db_factory()
    assert db.query(SendingLog).filter(
        SendingLog.campaign_lead_id == data["campaign_lead_id"],
        SendingLog.step_index == 1,
        SendingLog.status == SendStatus.AMBIGUOUS,
    ).count() == 1
    db.close()


def test_pause_after_claim_blocks_provider_request(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    original_revalidate = email_worker._mark_campaign_send_started

    def pause_then_revalidate(**kwargs):
        db = db_factory()
        db.get(Campaign, data["campaign_id"]).status = CampaignStatus.PAUSED
        db.commit()
        db.close()
        return original_revalidate(**kwargs)

    monkeypatch.setattr(email_worker, "_mark_campaign_send_started", pause_then_revalidate)
    provider_send = Mock()
    monkeypatch.setattr(email_worker, "send_email", provider_send)

    result = email_worker.send_email_task.run(**_campaign_send_args(data))

    assert result["status"] == "campaign_inactive"
    provider_send.assert_not_called()
    db = db_factory()
    campaign = db.get(Campaign, data["campaign_id"])
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert campaign.status == CampaignStatus.PAUSED
    assert campaign_lead.status == CampaignLeadStatus.PENDING.value
    db.close()


def test_reply_after_claim_blocks_provider_request(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    original_revalidate = email_worker._mark_campaign_send_started

    def reply_then_revalidate(**kwargs):
        db = db_factory()
        campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
        campaign_lead.replied_at = datetime.utcnow()
        campaign_lead.status = CampaignLeadStatus.STOPPED.value
        campaign_lead.stop_reason = "reply_received"
        db.commit()
        db.close()
        return original_revalidate(**kwargs)

    monkeypatch.setattr(email_worker, "_mark_campaign_send_started", reply_then_revalidate)
    provider_send = Mock()
    monkeypatch.setattr(email_worker, "send_email", provider_send)

    result = email_worker.send_email_task.run(**_campaign_send_args(data))

    assert result["status"] == "campaign_replied"
    provider_send.assert_not_called()
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert campaign_lead.status == CampaignLeadStatus.STOPPED.value
    assert campaign_lead.stop_reason == "reply_received"
    db.close()


def test_provider_acceptance_commit_failure_is_not_retried(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    provider_send = Mock(return_value="<provider-message-id>")
    monkeypatch.setattr(email_worker, "send_email", provider_send)
    factory = email_worker.SessionLocal
    injected = {"failed": False}

    def session_with_one_failed_commit():
        session = factory()
        commit = session.commit

        def fail_post_provider_commit():
            if provider_send.called and not injected["failed"]:
                injected["failed"] = True
                raise SQLAlchemyError("injected provider-acceptance commit failure")
            commit()

        session.commit = fail_post_provider_commit
        return session

    monkeypatch.setattr(email_worker, "SessionLocal", session_with_one_failed_commit)
    arguments = _campaign_send_args(data)

    first_result = email_worker.send_email_task.run(**arguments)
    second_result = email_worker.send_email_task.run(**arguments)

    assert first_result["status"] == "provider_outcome_unknown"
    assert second_result["status"] == "provider_outcome_unknown"
    assert provider_send.call_count == 1
    db = db_factory()
    sending_log = db.query(SendingLog).filter(
        SendingLog.campaign_lead_id == data["campaign_lead_id"],
        SendingLog.step_index == 1,
        SendingLog.status == SendStatus.AMBIGUOUS,
    ).one()
    assert sending_log.provider_message_id == "<provider-message-id>"
    db.close()


def test_webhook_resolves_ambiguous_send_with_scoped_sendgrid_ids(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, provider_type=ProviderType.SENDGRID)
    db = db_factory()
    sending_log = SendingLog(
        user_id=data["user_id"],
        lead_id=data["lead_id"],
        campaign_id=data["campaign_id"],
        campaign_lead_id=data["campaign_lead_id"],
        provider_settings_id=data["provider_settings_id"],
        step_index=1,
        provider_message_id="<rfc-message-id@example.test>",
        provider_type="sendgrid",
        to_email="ari@example.test",
        subject="Subject 1",
        status=SendStatus.AMBIGUOUS,
    )
    db.add(sending_log)
    db.commit()
    sending_log_id = sending_log.id
    event = _sendgrid_event(data, sending_log_id)
    enqueue = Mock()
    monkeypatch.setattr(
        webhook_routes,
        "enqueue_finalized_campaign_step",
        enqueue,
    )

    asyncio.run(
        webhook_routes.process_webhook_event(
            provider="sendgrid",
            event_data=event,
            org_id=str(data["org_id"]),
            db=db,
            provider_settings_id=data["provider_settings_id"],
        )
    )

    db.refresh(sending_log)
    assert sending_log.status == SendStatus.SENT
    assert sending_log.provider_message_id == "<rfc-message-id@example.test>"
    assert sending_log.provider_event_message_id == "sendgrid-message-id.filter0001"
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert campaign_lead.last_step_index == 1
    assert campaign_lead.next_run_at is not None
    enqueue.assert_called_once()
    db.close()


def test_sendgrid_payload_keeps_event_sendgrid_and_rfc_ids_separate():
    event = _sendgrid_event(
        {
            "provider_settings_id": uuid4(),
            "user_id": uuid4(),
            "lead_id": uuid4(),
            "org_id": uuid4(),
        },
        event_id="rWVYmVk90MjZJ9iohOBa3w==",
        sendgrid_message_id="14c5d75ce93.dfd.filter0001.16648.5515E0B88.0",
        rfc_message_id="<14c5d75ce93@example.test>",
    )

    assert event.event_id == "rWVYmVk90MjZJ9iohOBa3w=="
    assert event.sendgrid_message_id.startswith("14c5d75ce93.")
    assert event.message_id == "<14c5d75ce93@example.test>"


def test_sendgrid_signature_uses_account_ecdsa_public_key():
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_key_pem = private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    public_key = b"".join(public_key_pem.splitlines()[1:-1]).decode("ascii")
    payload = b'[{"event":"delivered"}]'
    timestamp = "1700000000"
    signature = base64.b64encode(
        private_key.sign(
            timestamp.encode("utf-8") + payload,
            ec.ECDSA(hashes.SHA256()),
        )
    ).decode("ascii")

    assert webhook_routes.verify_sendgrid_signature(
        payload,
        signature,
        timestamp,
        public_key,
    )
    assert not webhook_routes.verify_sendgrid_signature(
        payload,
        None,
        timestamp,
        public_key,
    )


def test_sendgrid_response_id_and_custom_args_are_preserved(monkeypatch):
    provider = EmailProviderSettings(
        user_id=uuid4(),
        provider_type=ProviderType.SENDGRID,
        from_name="Sender",
        from_email="sender@example.test",
        sendgrid_api_key_encrypted="encrypted",
    )
    client = Mock()
    client.send.return_value = SimpleNamespace(
        status_code=202,
        headers={"X-Message-Id": "sendgrid-response-id"},
    )
    monkeypatch.setattr(email_sender, "decrypt_value", lambda _: "api-key")
    monkeypatch.setattr(
        email_sender,
        "SendGridAPIClient",
        lambda _: client,
    )

    result = email_sender.send_sendgrid_email(
        provider,
        "ari@example.test",
        "Subject",
        "Body",
        custom_args={"prosario_sending_log_id": str(uuid4())},
    )
    request_payload = client.send.call_args.args[0].get()

    assert result.rfc_message_id.startswith("<")
    assert result.provider_request_id == "sendgrid-response-id"
    assert request_payload["custom_args"]["prosario_sending_log_id"]


def test_webhook_before_worker_acceptance_advances_once(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, provider_type=ProviderType.SENDGRID)
    sending_log_id = _create_campaign_sending_log(db_factory, data)
    event = _sendgrid_event(data, sending_log_id, event_id="early-delivery")
    enqueue = Mock()
    monkeypatch.setattr(webhook_routes, "enqueue_finalized_campaign_step", enqueue)
    db = db_factory()

    asyncio.run(
        webhook_routes.process_webhook_event(
            "sendgrid",
            event,
            str(data["org_id"]),
            db,
            provider_settings_id=data["provider_settings_id"],
        )
    )
    webhook_due_at = db.get(
        CampaignLead, data["campaign_lead_id"]
    ).next_run_at
    db.close()

    worker_result = email_worker._record_campaign_send_acceptance(
        sending_log_id=sending_log_id,
        provider_message_id=event.message_id,
        provider_request_id="sendgrid-response-id",
    )
    assert worker_result.recorded
    assert not worker_result.advanced
    enqueue.assert_called_once()

    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    sending_log = db.get(SendingLog, sending_log_id)
    assert campaign_lead.last_step_index == 1
    assert campaign_lead.next_run_at == webhook_due_at
    assert sending_log.status == SendStatus.SENT
    assert sending_log.provider_request_id == "sendgrid-response-id"
    db.close()


def test_repeated_and_out_of_order_delivery_events_do_not_advance_twice(
    db_factory, monkeypatch
):
    data = _seed_campaign(
        db_factory,
        steps=3,
        status=CampaignLeadStatus.IN_PROGRESS.value,
        provider_type=ProviderType.SENDGRID,
    )
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    campaign_lead.last_step_index = 1
    campaign_lead.current_step_index = 2
    db.commit()
    db.close()
    first_log_id = _create_campaign_sending_log(
        db_factory,
        data,
        step_index=1,
        status=SendStatus.SENT,
        rfc_message_id="<step-1@example.test>",
    )
    second_log_id = _create_campaign_sending_log(
        db_factory,
        data,
        step_index=2,
        rfc_message_id="<step-2@example.test>",
    )
    enqueue = Mock()
    monkeypatch.setattr(webhook_routes, "enqueue_finalized_campaign_step", enqueue)
    step_two_event = _sendgrid_event(
        data,
        second_log_id,
        event_id="step-two-delivered",
        rfc_message_id="<step-2@example.test>",
    )
    step_one_event = _sendgrid_event(
        data,
        first_log_id,
        event_id="late-step-one-delivered",
        rfc_message_id="<step-1@example.test>",
    )

    for event in (step_two_event, step_two_event, step_one_event):
        db = db_factory()
        asyncio.run(
            webhook_routes.process_webhook_event(
                "sendgrid",
                event,
                str(data["org_id"]),
                db,
                provider_settings_id=data["provider_settings_id"],
            )
        )
        db.close()

    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert campaign_lead.last_step_index == 2
    assert campaign_lead.current_step_index == 2
    expected_next_run = campaign_lead.next_run_at
    assert expected_next_run is not None
    assert enqueue.call_count == 1
    db.close()


def test_reply_before_finalization_is_preserved(db_factory):
    data = _seed_campaign(db_factory, provider_type=ProviderType.SENDGRID)
    sending_log_id = _create_campaign_sending_log(db_factory, data)
    reply_event = _sendgrid_event(
        data,
        event_type="inbound",
        event_id="reply-before-finalize",
        recipient="sender@example.test",
        from_email="ari@example.test",
        rfc_message_id="",
        sendgrid_message_id="",
    )
    db = db_factory()
    asyncio.run(
        webhook_routes.process_webhook_event(
            "sendgrid",
            reply_event,
            str(data["org_id"]),
            db,
            provider_settings_id=data["provider_settings_id"],
        )
    )
    db.close()

    finalization = email_worker._record_campaign_send_acceptance(
        sending_log_id=sending_log_id,
        provider_message_id="<accepted-rfc-id@example.test>",
    )
    assert finalization.recorded
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert campaign_lead.status == CampaignLeadStatus.STOPPED.value
    assert campaign_lead.stop_reason == "reply_received"
    assert campaign_lead.last_step_index == 1
    assert campaign_lead.next_run_at is None
    db.close()


def test_unsubscribe_before_followup_blocks_campaign_dispatch(db_factory, monkeypatch):
    data = _seed_campaign(
        db_factory,
        status=CampaignLeadStatus.IN_PROGRESS.value,
        provider_type=ProviderType.SENDGRID,
    )
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    campaign_lead.last_step_index = 1
    campaign_lead.current_step_index = 1
    campaign_lead.next_run_at = datetime.utcnow() - timedelta(seconds=1)
    db.commit()
    db.close()
    event = _sendgrid_event(
        data,
        event_type="unsubscribe",
        event_id="unsubscribe-before-followup",
        rfc_message_id="",
        sendgrid_message_id="",
    )
    db = db_factory()
    asyncio.run(
        webhook_routes.process_webhook_event(
            "sendgrid",
            event,
            str(data["org_id"]),
            db,
            provider_settings_id=data["provider_settings_id"],
        )
    )
    db.close()
    send_task = Mock()
    monkeypatch.setattr(campaign_worker.send_email_task, "delay", send_task)

    campaign_worker.run_sequence_step.run(str(data["campaign_lead_id"]), 2)

    send_task.assert_not_called()
    db = db_factory()
    lead = db.get(Lead, data["lead_id"])
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert lead.unsubscribed_at is not None
    assert campaign_lead.status == CampaignLeadStatus.STOPPED.value
    assert campaign_lead.stop_reason == "unsubscribed"
    db.close()


@pytest.mark.parametrize(
    ("event_type", "expected_reason"),
    [("unsubscribe", "unsubscribed"), ("spam_report", "spam_complaint")],
)
def test_suppression_during_provider_dispatch_is_not_overwritten(
    db_factory, monkeypatch, event_type, expected_reason
):
    data = _seed_campaign(
        db_factory,
        status=CampaignLeadStatus.PROCESSING.value,
        provider_type=ProviderType.SENDGRID,
    )
    enqueue = Mock()
    monkeypatch.setattr(campaign_worker.run_sequence_step, "apply_async", enqueue)

    def provider_send(**kwargs):
        custom_args = dict(kwargs["custom_args"])
        custom_args.pop("prosario_sending_log_id")
        event = _sendgrid_event(
            data,
            event_type=event_type,
            event_id=f"{event_type}-during-dispatch",
            rfc_message_id="",
            sendgrid_message_id="",
            custom_args=custom_args,
        )
        db = db_factory()
        asyncio.run(
            webhook_routes.process_webhook_event(
                "sendgrid",
                event,
                str(data["org_id"]),
                db,
                provider_settings_id=data["provider_settings_id"],
            )
        )
        db.close()
        return EmailSendResult("<accepted-rfc-id@example.test>", "sg-response-id")

    monkeypatch.setattr(email_worker, "send_email", provider_send)
    result = email_worker.send_email_task.run(**_campaign_send_args(data))

    assert result["status"] == "sent"
    enqueue.assert_not_called()
    db = db_factory()
    lead = db.get(Lead, data["lead_id"])
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    sending_log = db.query(SendingLog).filter(
        SendingLog.campaign_lead_id == data["campaign_lead_id"]
    ).one()
    if expected_reason == "unsubscribed":
        assert lead.unsubscribed_at is not None
    else:
        assert lead.is_do_not_contact
    assert campaign_lead.status == CampaignLeadStatus.STOPPED.value
    assert campaign_lead.stop_reason == expected_reason
    assert campaign_lead.last_step_index == 1
    assert sending_log.status == SendStatus.SENT
    db.close()


def test_duplicate_message_ids_across_accounts_are_provider_scoped(
    db_factory, monkeypatch
):
    owner_a = _seed_campaign(db_factory, provider_type=ProviderType.SENDGRID)
    owner_b = _seed_campaign(db_factory, provider_type=ProviderType.SENDGRID)
    log_a_id = _create_campaign_sending_log(
        db_factory,
        owner_a,
        rfc_message_id="<duplicate@example.test>",
    )
    log_b_id = _create_campaign_sending_log(
        db_factory,
        owner_b,
        rfc_message_id="<duplicate@example.test>",
    )
    db = db_factory()
    log_a = db.get(SendingLog, log_a_id)
    log_b = db.get(SendingLog, log_b_id)
    log_a.provider_event_message_id = "same-sendgrid-id.filter"
    log_b.provider_event_message_id = "same-sendgrid-id.filter"
    db.commit()
    db.close()
    enqueue = Mock()
    monkeypatch.setattr(webhook_routes, "enqueue_finalized_campaign_step", enqueue)
    event = _sendgrid_event(
        owner_a,
        sending_log_id=None,
        event_id="account-a-event",
        sendgrid_message_id="same-sendgrid-id.filter",
        rfc_message_id="<duplicate@example.test>",
        custom_args=_sendgrid_custom_args(owner_a),
    )
    db = db_factory()
    asyncio.run(
        webhook_routes.process_webhook_event(
            "sendgrid",
            event,
            str(owner_a["org_id"]),
            db,
            provider_settings_id=owner_a["provider_settings_id"],
        )
    )
    db.close()

    db = db_factory()
    assert db.get(SendingLog, log_a_id).status == SendStatus.SENT
    assert db.get(SendingLog, log_b_id).status == SendStatus.SENDING
    assert db.get(CampaignLead, owner_a["campaign_lead_id"]).last_step_index == 1
    assert db.get(CampaignLead, owner_b["campaign_lead_id"]).last_step_index == 0
    enqueue.assert_called_once()
    db.close()


def test_ambiguous_sending_log_candidates_are_recorded_without_updates(db_factory):
    data = _seed_campaign(db_factory, provider_type=ProviderType.SENDGRID)
    first_log_id = _create_campaign_sending_log(
        db_factory,
        data,
        rfc_message_id="<ambiguous@example.test>",
    )
    db = db_factory()
    campaign = Campaign(
        user_id=data["user_id"],
        name="Second campaign",
        status=CampaignStatus.ACTIVE,
    )
    db.add(campaign)
    db.flush()
    second_enrollment = CampaignLead(
        campaign_id=campaign.id,
        lead_id=data["lead_id"],
        status=CampaignLeadStatus.PROCESSING.value,
        current_step_index=0,
        last_step_index=0,
        next_run_at=datetime.utcnow(),
    )
    db.add(second_enrollment)
    db.flush()
    second_log = SendingLog(
        user_id=data["user_id"],
        lead_id=data["lead_id"],
        campaign_id=campaign.id,
        campaign_lead_id=second_enrollment.id,
        provider_settings_id=data["provider_settings_id"],
        step_index=1,
        provider_message_id="<ambiguous@example.test>",
        provider_event_message_id="ambiguous-sendgrid-id",
        provider_type="sendgrid",
        to_email="ari@example.test",
        subject="Subject 1",
        status=SendStatus.SENDING,
    )
    db.add(second_log)
    db.commit()
    second_log_id = second_log.id
    db.close()
    db = db_factory()
    first_log = db.get(SendingLog, first_log_id)
    first_log.provider_event_message_id = "ambiguous-sendgrid-id"
    db.commit()
    db.close()
    event = _sendgrid_event(
        data,
        event_id="ambiguous-correlation",
        rfc_message_id="<ambiguous@example.test>",
        sendgrid_message_id="ambiguous-sendgrid-id",
        custom_args=_sendgrid_custom_args(data),
    )
    db = db_factory()
    asyncio.run(
        webhook_routes.process_webhook_event(
            "sendgrid",
            event,
            str(data["org_id"]),
            db,
            provider_settings_id=data["provider_settings_id"],
        )
    )

    assert db.get(SendingLog, first_log_id).status == SendStatus.SENDING
    assert db.get(SendingLog, second_log_id).status == SendStatus.SENDING
    inbound_event = db.query(InboundEvent).filter(
        InboundEvent.provider_event_id == "ambiguous-correlation"
    ).one()
    assert inbound_event.processed == "failed"
    assert inbound_event.processing_error == "Ambiguous sending-log correlation"
    db.close()


def test_sendgrid_delivery_updates_one_correlated_non_campaign_log(db_factory):
    data = _seed_campaign(db_factory, provider_type=ProviderType.SENDGRID)
    db = db_factory()
    sending_log = SendingLog(
        user_id=data["user_id"],
        lead_id=data["lead_id"],
        provider_settings_id=data["provider_settings_id"],
        provider_type="sendgrid",
        to_email="ari@example.test",
        subject="Standalone",
        message_id=f"standalone-{uuid4()}",
        status=SendStatus.QUEUED,
    )
    db.add(sending_log)
    db.commit()
    sending_log_id = sending_log.id
    db.close()
    event = _sendgrid_event(data, sending_log_id)
    db = db_factory()

    asyncio.run(
        webhook_routes.process_webhook_event(
            "sendgrid",
            event,
            str(data["org_id"]),
            db,
            provider_settings_id=data["provider_settings_id"],
        )
    )

    sending_log = db.get(SendingLog, sending_log_id)
    assert sending_log.status == SendStatus.SENT
    assert sending_log.provider_message_id == event.message_id
    assert sending_log.provider_event_message_id == event.sendgrid_message_id
    db.close()


def test_worker_restart_recovers_a_stale_processing_followup(db_factory, monkeypatch):
    due_at = datetime.utcnow() - timedelta(days=3)
    data = _seed_campaign(
        db_factory,
        status=CampaignLeadStatus.PROCESSING.value,
        due_at=due_at,
    )
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    campaign_lead.last_step_index = 1
    campaign_lead.current_step_index = 2
    campaign_lead.updated_at = datetime.utcnow() - timedelta(minutes=32)
    db.commit()
    db.close()
    enqueue = Mock()
    monkeypatch.setattr(campaign_worker.run_sequence_step, "apply_async", enqueue)

    campaign_worker.check_pending_campaigns()

    enqueue.assert_called_once()
    assert enqueue.call_args.kwargs["args"] == [str(data["campaign_lead_id"]), 2]
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert campaign_lead.status == CampaignLeadStatus.QUEUED.value
    assert campaign_lead.next_run_at == due_at
    db.close()


def test_followup_due_time_is_based_on_provider_acceptance(db_factory, monkeypatch):
    sent_at = datetime.utcnow()
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    campaign_lead.current_step_index = 1
    db.commit()
    db.close()

    class FrozenDateTime(datetime):
        @classmethod
        def utcnow(cls):
            return sent_at

    monkeypatch.setattr(email_worker, "datetime", FrozenDateTime)
    monkeypatch.setattr(email_worker.time, "sleep", lambda _: None)
    monkeypatch.setattr(email_worker, "send_email", lambda **kwargs: "<provider-message-id>")
    eta_task = Mock()
    monkeypatch.setattr(campaign_worker.run_sequence_step, "apply_async", eta_task)

    email_worker.send_email_task.run(
        user_id=str(data["user_id"]),
        to_email="ari@example.test",
        subject="Subject 1",
        body="Body 1",
        lead_id=str(data["lead_id"]),
        campaign_id=str(data["campaign_id"]),
        campaign_lead_id=str(data["campaign_lead_id"]),
        step_index=1,
    )

    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    expected_due = sent_at + timedelta(days=3)
    assert campaign_lead.last_sent_at == sent_at
    assert campaign_lead.next_run_at == expected_due
    db.close()
    eta_task.assert_called_once()
    assert eta_task.call_args.kwargs["eta"] == expected_due


def test_missing_customer_provider_never_uses_another_customers_provider(
    db_factory, monkeypatch
):
    data = _seed_campaign(db_factory)
    db = db_factory()
    customer_provider = db.query(EmailProviderSettings).filter(
        EmailProviderSettings.user_id == data["user_id"]
    ).one()
    db.delete(customer_provider)
    db.add(
        EmailProviderSettings(
            user_id=uuid4(),
            provider_type=ProviderType.SMTP,
            from_name="Other customer",
            from_email="other@example.test",
        )
    )
    db.commit()
    db.close()

    monkeypatch.setattr(email_worker.RedisService, "check_and_mark_sent", lambda _: True)
    provider_send = Mock()
    monkeypatch.setattr(email_worker, "send_email", provider_send)

    result = email_worker.send_email_task.run(
        user_id=str(data["user_id"]),
        to_email="ari@example.test",
        subject="Standalone",
        body="Message",
    )

    assert result["status"] == "pre_request_failure"
    assert result["reason"] == "email_provider_not_configured"
    provider_send.assert_not_called()


def test_incomplete_campaign_context_fails_closed(monkeypatch):
    provider_send = Mock()
    monkeypatch.setattr(email_worker, "send_email", provider_send)

    result = email_worker.send_email_task.run(
        user_id=str(uuid4()),
        to_email="ari@example.test",
        subject="Incomplete campaign context",
        body="Message",
        campaign_id=str(uuid4()),
    )

    assert result["status"] == "invalid_campaign_context"
    provider_send.assert_not_called()


def test_campaign_owner_mismatch_blocks_sending(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    monkeypatch.setattr(email_worker.time, "sleep", lambda _: None)
    provider_send = Mock()
    monkeypatch.setattr(email_worker, "send_email", provider_send)
    arguments = _campaign_send_args(data)
    arguments["user_id"] = str(uuid4())

    result = email_worker.send_email_task.run(**arguments)

    assert result["status"] == "campaign_owner_mismatch"
    provider_send.assert_not_called()


def test_campaign_lead_from_another_campaign_blocks_sending(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    db = db_factory()
    other_campaign = Campaign(
        user_id=data["user_id"],
        name="Other campaign",
        status=CampaignStatus.ACTIVE,
    )
    db.add(other_campaign)
    db.commit()
    other_campaign_id = other_campaign.id
    db.close()
    monkeypatch.setattr(email_worker.time, "sleep", lambda _: None)
    provider_send = Mock()
    monkeypatch.setattr(email_worker, "send_email", provider_send)
    arguments = _campaign_send_args(data)
    arguments["campaign_id"] = str(other_campaign_id)

    result = email_worker.send_email_task.run(**arguments)

    assert result["status"] == "campaign_lead_mismatch"
    provider_send.assert_not_called()


def test_lead_not_linked_to_campaign_enrollment_blocks_sending(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    db = db_factory()
    other_lead = Lead(
        org_id=data["org_id"],
        first_name="Other",
        last_name="Lead",
        full_name="Other Lead",
        email="other@example.test",
        do_not_contact=False,
        is_do_not_contact=False,
    )
    db.add(other_lead)
    db.commit()
    other_lead_id = other_lead.id
    db.close()
    monkeypatch.setattr(email_worker.time, "sleep", lambda _: None)
    provider_send = Mock()
    monkeypatch.setattr(email_worker, "send_email", provider_send)
    arguments = _campaign_send_args(data)
    arguments["lead_id"] = str(other_lead_id)
    arguments["to_email"] = "other@example.test"

    result = email_worker.send_email_task.run(**arguments)

    assert result["status"] == "lead_enrollment_mismatch"
    provider_send.assert_not_called()


def test_recipient_not_matching_enrolled_lead_blocks_sending(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.PROCESSING.value)
    monkeypatch.setattr(email_worker.time, "sleep", lambda _: None)
    provider_send = Mock()
    monkeypatch.setattr(email_worker, "send_email", provider_send)
    arguments = _campaign_send_args(data)
    arguments["to_email"] = "wrong-recipient@example.test"

    result = email_worker.send_email_task.run(**arguments)

    assert result["status"] == "recipient_mismatch"
    provider_send.assert_not_called()


def test_quota_deferral_does_not_unpause_campaign(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.IN_PROGRESS.value)
    db = db_factory()
    campaign = db.get(Campaign, data["campaign_id"])
    campaign.status = CampaignStatus.PAUSED
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    campaign_lead.last_step_index = 1
    campaign_lead.current_step_index = 1
    db.commit()
    db.close()
    _exhaust_quota(monkeypatch)

    deferred_until = _defer_for_quota(db_factory, data)

    db = db_factory()
    assert db.get(Campaign, data["campaign_id"]).status == CampaignStatus.PAUSED
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert campaign_lead.status == CampaignLeadStatus.IN_PROGRESS.value
    assert campaign_lead.last_step_index == 1
    assert campaign_lead.current_step_index == 1
    assert campaign_lead.next_run_at == deferred_until
    db.close()


@pytest.mark.parametrize("next_step", [2, 3])
def test_quota_deferral_preserves_followup_sequence_position(
    db_factory, monkeypatch, next_step
):
    data = _seed_campaign(
        db_factory,
        steps=next_step,
        status=CampaignLeadStatus.IN_PROGRESS.value,
    )
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    campaign_lead.last_step_index = next_step - 1
    campaign_lead.current_step_index = next_step - 1
    db.commit()
    db.close()
    _exhaust_quota(monkeypatch)

    deferred_until = _defer_for_quota(db_factory, data)

    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert campaign_lead.status == CampaignLeadStatus.IN_PROGRESS.value
    assert campaign_lead.last_step_index == next_step - 1
    assert campaign_lead.current_step_index == next_step - 1
    assert campaign_lead.next_run_at == deferred_until
    db.close()


@pytest.mark.parametrize(
    "terminal_status",
    [CampaignLeadStatus.COMPLETED.value, CampaignLeadStatus.STOPPED.value],
)
def test_quota_deferral_does_not_restart_terminal_enrollment(
    db_factory, monkeypatch, terminal_status
):
    due_at = datetime.utcnow() - timedelta(minutes=1)
    data = _seed_campaign(
        db_factory,
        status=terminal_status,
        due_at=due_at,
    )
    _exhaust_quota(monkeypatch)

    deferred_until = _defer_for_quota(db_factory, data)

    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert deferred_until is None
    assert campaign_lead.status == terminal_status
    assert campaign_lead.next_run_at == due_at
    db.close()


def test_beat_recovers_quota_deferred_followup_when_eligible(db_factory, monkeypatch):
    data = _seed_campaign(db_factory, status=CampaignLeadStatus.IN_PROGRESS.value)
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    campaign_lead.last_step_index = 1
    campaign_lead.current_step_index = 1
    db.commit()
    db.close()
    _exhaust_quota(monkeypatch)

    deferred_until = _defer_for_quota(db_factory, data)
    enqueue = Mock()
    monkeypatch.setattr(campaign_worker.run_sequence_step, "apply_async", enqueue)

    class FrozenDateTime(datetime):
        @classmethod
        def utcnow(cls):
            return deferred_until

    monkeypatch.setattr(campaign_worker, "datetime", FrozenDateTime)
    campaign_worker.check_pending_campaigns()

    enqueue.assert_called_once()
    assert enqueue.call_args.kwargs["args"] == [str(data["campaign_lead_id"]), 2]
    db = db_factory()
    campaign_lead = db.get(CampaignLead, data["campaign_lead_id"])
    assert campaign_lead.status == CampaignLeadStatus.QUEUED.value
    assert campaign_lead.current_step_index == 2
    assert campaign_lead.last_step_index == 1
    assert campaign_lead.next_run_at == deferred_until
    db.close()


def test_daily_quota_counts_accepted_ambiguous_and_inflight_only(
    db_factory, monkeypatch
):
    data = _seed_campaign(db_factory)
    now = datetime.utcnow()
    db = db_factory()
    for index, status in enumerate(
        (
            SendStatus.SENT,
            SendStatus.AMBIGUOUS,
            SendStatus.CLAIMED,
            SendStatus.SENDING,
            SendStatus.FAILED,
            SendStatus.QUEUED,
        )
    ):
        db.add(
            SendingLog(
                user_id=data["user_id"],
                provider_type="smtp",
                to_email=f"recipient-{index}@example.test",
                subject="Quota test",
                message_id=f"quota-log-{index}-{uuid4()}",
                status=status,
                sent_at=now if status == SendStatus.SENT else None,
                failed_at=now if status in (
                    SendStatus.AMBIGUOUS,
                    SendStatus.FAILED,
                ) else None,
                created_at=now,
            )
        )
    db.commit()
    assert campaign_guard.sent_today_count(db, data["user_id"]) == 1
    assert campaign_guard.user_daily_send_usage_count(
        db, data["user_id"], now=now
    ) == 4
    monkeypatch.setattr(
        campaign_guard, "strict_safe_mode_daily_cap", lambda *_: 4
    )
    assert not campaign_guard.lock_user_daily_send_capacity(
        db, data["user_id"], now=now
    )
    db.close()


def test_metrics_exclude_pending_failed_and_ambiguous_from_delivery(
    db_factory,
):
    data = _seed_campaign(db_factory)
    now = datetime.utcnow()
    statuses = (
        SendStatus.SENT,
        SendStatus.SENDING,
        SendStatus.AMBIGUOUS,
        SendStatus.FAILED,
        SendStatus.QUEUED,
    )
    db = db_factory()
    for index, status in enumerate(statuses):
        db.add(
            SendingLog(
                user_id=data["user_id"],
                campaign_id=data["campaign_id"],
                provider_type="sendgrid",
                to_email=f"metrics-{index}@example.test",
                subject="Metrics test",
                message_id=f"metrics-log-{index}-{uuid4()}",
                status=status,
                sent_at=now if status == SendStatus.SENT else None,
                delivered_at=now,
                bounced_at=now,
                failed_at=now if status in (
                    SendStatus.AMBIGUOUS,
                    SendStatus.FAILED,
                ) else None,
                created_at=now,
            )
        )
    db.commit()
    user = db.get(User, data["user_id"])
    overview = asyncio.run(
        metrics_routes.get_metrics_overview(
            org_id=user.id,
            since=date.today(),
            until=date.today(),
            current_user=user,
            db=db,
        )
    )
    campaign_stats = asyncio.run(
        metrics_routes.get_campaign_stats(
            campaign_id=data["campaign_id"],
            current_user=user,
            db=db,
        )
    )

    assert overview.emails_sent == 1
    assert overview.emails_accepted == 1
    assert overview.emails_delivered == 1
    assert overview.bounces == 1
    assert overview.emails_failed == 1
    assert overview.emails_pending == 2
    assert overview.emails_ambiguous == 1
    assert campaign_stats["emails_sent"] == 1
    assert campaign_stats["emails_delivered"] == 1
    assert campaign_stats["bounces"] == 1
    assert campaign_stats["emails_failed"] == 1
    assert campaign_stats["emails_pending"] == 2
    assert campaign_stats["emails_ambiguous"] == 1
    db.close()


def test_webhook_debug_filters_ambiguous_and_pending_logs(db_factory):
    data = _seed_campaign(db_factory)
    db = db_factory()
    for index, status in enumerate(
        (SendStatus.AMBIGUOUS, SendStatus.CLAIMED, SendStatus.FAILED)
    ):
        db.add(
            SendingLog(
                user_id=data["user_id"],
                provider_type="smtp",
                to_email=f"debug-{index}@example.test",
                subject="Debug filter",
                message_id=f"debug-log-{index}-{uuid4()}",
                status=status,
            )
        )
    db.commit()
    user = db.get(User, data["user_id"])

    ambiguous = asyncio.run(
        webhook_routes.get_webhook_events(
            event_type="ambiguous", current_user=user, db=db
        )
    )["events"]
    pending = asyncio.run(
        webhook_routes.get_webhook_events(
            event_type="pending", current_user=user, db=db
        )
    )["events"]

    assert [event["event_type"] for event in ambiguous] == ["ambiguous"]
    assert [event["event_type"] for event in pending] == ["pending"]
    db.close()


def test_repeated_delivery_and_bounce_events_count_one_sending_log(
    db_factory, monkeypatch
):
    data = _seed_campaign(db_factory, provider_type=ProviderType.SENDGRID)
    sending_log_id = _create_campaign_sending_log(db_factory, data)
    enqueue = Mock()
    monkeypatch.setattr(
        webhook_routes, "enqueue_finalized_campaign_step", enqueue
    )
    db = db_factory()
    user = db.get(User, data["user_id"])

    for event_type in ("delivered", "delivered", "bounce", "bounce"):
        event = _sendgrid_event(
            data,
            sending_log_id,
            event_type=event_type,
            event_id=f"{event_type}-{uuid4()}",
        )
        asyncio.run(
            webhook_routes.process_webhook_event(
                "sendgrid",
                event,
                str(data["org_id"]),
                db,
                provider_settings_id=data["provider_settings_id"],
            )
        )

    sending_log = db.get(SendingLog, sending_log_id)
    assert sending_log.status == SendStatus.SENT
    assert sending_log.delivered_at is not None
    assert sending_log.bounced_at is not None
    stats = asyncio.run(
        metrics_routes.get_campaign_stats(
            campaign_id=data["campaign_id"],
            current_user=user,
            db=db,
        )
    )
    assert stats["emails_delivered"] == 1
    assert stats["bounces"] == 1
    enqueue.assert_called_once()
    db.close()


def test_provider_test_send_closes_database_session_and_records_acceptance(
    db_factory, monkeypatch
):
    data = _seed_campaign(db_factory)
    db = db_factory()
    user = db.get(User, data["user_id"])
    closed = {"value": False}
    original_close = db.close

    def close_and_mark():
        closed["value"] = True
        original_close()

    db.close = close_and_mark
    monkeypatch.setattr(provider_routes, "SessionLocal", db_factory)
    provider_send = Mock(
        side_effect=lambda **kwargs: (
            pytest.fail("database session remained open during provider request")
            if not closed["value"]
            else EmailSendResult(
                "<test-rfc-id@example.test>",
                "sendgrid-request-id",
            )
        )
    )
    monkeypatch.setattr(provider_routes, "send_email", provider_send)

    response = asyncio.run(
        provider_routes.test_email_provider(
            provider_routes.EmailTestRequest(
                to_email="test-recipient@example.com",
                subject="Provider test",
                body="No real email is sent in this test",
            ),
            current_user=user,
            db=db,
        )
    )

    assert response["success"]
    provider_send.assert_called_once()
    db = db_factory()
    sending_log = db.query(SendingLog).filter(
        SendingLog.user_id == data["user_id"],
        SendingLog.to_email == "test-recipient@example.com",
    ).one()
    assert sending_log.status == SendStatus.SENT
    assert sending_log.provider_message_id == "<test-rfc-id@example.test>"
    assert sending_log.provider_request_id == "sendgrid-request-id"
    db.close()


def test_standalone_worker_closes_session_before_provider_request(
    db_factory, monkeypatch
):
    data = _seed_campaign(db_factory)
    original_factory = email_worker.SessionLocal
    sessions = []
    first_session_closed = {"value": False}

    def tracking_factory():
        session = original_factory()
        original_close = session.close

        def close_and_track():
            if sessions and session is sessions[0]:
                first_session_closed["value"] = True
            original_close()

        session.close = close_and_track
        sessions.append(session)
        return session

    monkeypatch.setattr(email_worker, "SessionLocal", tracking_factory)
    monkeypatch.setattr(
        email_worker.RedisService, "check_and_mark_sent", lambda _: True
    )
    monkeypatch.setattr(
        email_worker.RedisService, "clear_sent_message", lambda _: None
    )
    provider_send = Mock(
        side_effect=lambda **kwargs: (
            pytest.fail("database session remained open during provider request")
            if not first_session_closed["value"]
            else EmailSendResult("<standalone-rfc-id@example.test>")
        )
    )
    monkeypatch.setattr(email_worker, "send_email", provider_send)

    result = email_worker.send_email_task.run(
        user_id=str(data["user_id"]),
        to_email="ari@example.test",
        subject="Standalone session lifecycle",
        body="No real email is sent in this test",
    )

    assert result["status"] == "sent"
    provider_send.assert_called_once()
    db = db_factory()
    sending_log = db.query(SendingLog).filter(
        SendingLog.user_id == data["user_id"],
        SendingLog.subject == "Standalone session lifecycle",
    ).one()
    assert sending_log.status == SendStatus.SENT
    db.close()
