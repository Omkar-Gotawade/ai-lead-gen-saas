"""Integration tests for AI email human-review enforcement, persistence, APIs, and send-worker gates."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.database import Base, get_db
from app.models import (
    Campaign,
    CampaignLead,
    CampaignLeadStatus,
    EmailProviderSettings,
    EmailReviewDraft,
    EmailReviewStatus,
    Lead,
    ProviderType,
    SendingLog,
    SequenceStep,
    User,
)
from app.models.campaign import CampaignStatus
from app.models.sending_log import SendStatus
from app.routes import email_ai as email_ai_route
from app.routes import email_reviews as email_reviews_route
from app.services.ai_email_service import GeneratedEmail
from app.services.auth import get_current_user
from app.services.email_sender import EmailSendResult
from app.workers import campaign_worker, email_worker
from main import app


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(_type, _compiler, **_kwargs):
    return "JSON"


@compiles(PG_UUID, "sqlite")
def _compile_uuid_sqlite(_type, _compiler, **_kwargs):
    return "CHAR(32)"


@pytest.fixture
def review_env(tmp_path, monkeypatch: pytest.MonkeyPatch):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'review-tests.sqlite'}",
        connect_args={"check_same_thread": False, "timeout": 20},
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    monkeypatch.setattr(campaign_worker, "SessionLocal", SessionLocal)
    monkeypatch.setattr(email_worker, "SessionLocal", SessionLocal)
    monkeypatch.setattr(email_worker.time, "sleep", lambda _s: None)
    monkeypatch.setattr(email_worker.RedisService, "check_and_mark_sent", lambda _mid: True)
    monkeypatch.setattr(email_worker.RedisService, "clear_sent_message", lambda _mid: None)
    monkeypatch.setattr(
        campaign_worker,
        "get_user_sending_behavior",
        lambda **_kw: {"bounce_rate": 0.0, "spam_rate": 0.0},
    )
    monkeypatch.setattr(
        campaign_worker,
        "enforce_campaign_send_limit",
        lambda **_kw: None,
    )
    monkeypatch.setattr(
        campaign_worker,
        "get_user_domain_authentication",
        lambda **_kw: {"spf_configured": True, "dkim_configured": True},
    )

    def _override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db

    try:
        yield SessionLocal
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _seed_tenant_campaign(
    SessionLocal,
    *,
    use_ai: bool = True,
    email_suffix: str = "a",
):
    db = SessionLocal()
    try:
        user = User(
            id=uuid4(),
            email=f"user-{email_suffix}-{uuid4()}@example.test",
            hashed_password="hash",
            full_name=f"Sender {email_suffix.upper()}",
        )
        db.add(user)
        db.flush()

        provider = EmailProviderSettings(
            id=uuid4(),
            user_id=user.id,
            provider_type=ProviderType.SMTP,
            from_name=f"Sender {email_suffix.upper()}",
            from_email=f"sender-{email_suffix}@example.test",
            smtp_host="smtp.example.test",
            smtp_port=587,
            smtp_username="user",
            smtp_password_encrypted="enc",
        )
        lead = Lead(
            id=uuid4(),
            org_id=user.id,
            first_name="Alice",
            last_name="Chen",
            full_name="Alice Chen",
            email=f"alice-{email_suffix}-{uuid4()}@acmecorp.test",
            company="AcmeCorp",
            title="VP Sales",
        )
        campaign = Campaign(
            id=uuid4(),
            user_id=user.id,
            name=f"Campaign {email_suffix}",
            status=CampaignStatus.ACTIVE,
        )
        db.add_all([provider, lead, campaign])
        db.flush()

        step1 = SequenceStep(
            id=uuid4(),
            campaign_id=campaign.id,
            step_index=1,
            delay_days=0,
            subject_template="Quick question for {{company}}",
            body_template=(
                "Hi {{first_name}},\n\n"
                "Reaching out to {{company}} to see if a brief conversation makes sense.\n\n"
                "Worth a quick chat?\n\n"
                "Sender"
            ),
            use_ai_generation=use_ai,
            product_description="outbound automation",
        )
        campaign_lead = CampaignLead(
            id=uuid4(),
            campaign_id=campaign.id,
            lead_id=lead.id,
            status=CampaignLeadStatus.PENDING.value,
            current_step_index=0,
            last_step_index=0,
            next_run_at=datetime.utcnow() - timedelta(minutes=1),
        )
        db.add_all([step1, campaign_lead])
        db.commit()
        return {
            "user": user,
            "lead": lead,
            "campaign": campaign,
            "campaign_lead": campaign_lead,
        }
    finally:
        db.close()


def test_api_generate_email_exposes_review_metadata(review_env, monkeypatch: pytest.MonkeyPatch):
    data = _seed_tenant_campaign(review_env, use_ai=True)
    user = data["user"]
    lead = data["lead"]

    app.dependency_overrides[get_current_user] = lambda: user
    monkeypatch.setattr(email_ai_route, "enforce_rate_limit", lambda *_a, **_kw: None)
    monkeypatch.setattr(email_ai_route, "research_lead_with_status", AsyncMock(return_value=(None, "none")))
    monkeypatch.setattr(
        email_ai_route,
        "generate_email",
        AsyncMock(
            return_value=GeneratedEmail(
                subject="quick question",
                body="Hi Alice,\n\nI'm reaching out to AcmeCorp.\n\nWorth a chat?\n\nSender",
                email_angle="direct",
                word_count=12,
                selected_subject="quick question",
                alternative_subjects=["alt subject"],
                quality_report={"human_score": 70, "factuality_passed": False},
                fallback_used=True,
                unsupported_claims=["Unverified funding claim: 'series b'"],
                review_required=True,
                review_reasons=["Email failed factuality validation after 2 rewrite attempts."],
            )
        ),
    )

    with TestClient(app) as client:
        resp = client.post(
            "/api/generate-email",
            json={"lead_id": str(lead.id), "tone": "professional"},
        )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["fallback_used"] is True
    assert payload["review_required"] is True
    assert payload["unsupported_claims"] == ["Unverified funding claim: 'series b'"]
    assert payload["review_reasons"] == ["Email failed factuality validation after 2 rewrite attempts."]


def test_fallback_email_saved_as_pending_review_and_not_enqueued(
    review_env, monkeypatch: pytest.MonkeyPatch
):
    data = _seed_tenant_campaign(review_env, use_ai=True)
    campaign_lead = data["campaign_lead"]

    send_spy = MagicMock()
    monkeypatch.setattr(campaign_worker.send_email_task, "delay", send_spy)
    monkeypatch.setattr(campaign_worker, "research_lead_with_status", AsyncMock(return_value=(None, "none")))
    monkeypatch.setattr(
        campaign_worker,
        "generate_email",
        AsyncMock(
            return_value=GeneratedEmail(
                subject="quick question",
                body="Hi Alice,\n\nSafe fallback body for AcmeCorp.\n\nWorth a chat?\n\nSender",
                fallback_used=True,
                unsupported_claims=["Unverified funding claim: 'series b'"],
                review_required=True,
                review_reasons=["Deterministic fallback used."],
            )
        ),
    )

    campaign_worker.run_sequence_step.run(str(campaign_lead.id), 1)

    send_spy.assert_not_called()

    db = review_env()
    try:
        refreshed_cl = db.query(CampaignLead).filter(CampaignLead.id == campaign_lead.id).first()
        assert refreshed_cl.status == CampaignLeadStatus.AWAITING_REVIEW.value
        assert refreshed_cl.last_step_index == 0
        assert refreshed_cl.next_run_at is None

        draft = db.query(EmailReviewDraft).filter(
            EmailReviewDraft.campaign_lead_id == campaign_lead.id
        ).first()
        assert draft is not None
        assert draft.status == EmailReviewStatus.PENDING.value
        assert draft.fallback_used is True
        assert draft.review_required is True
        assert draft.unsupported_claims == ["Unverified funding claim: 'series b'"]
        assert draft.review_reasons == ["Deterministic fallback used."]

        logs = db.query(SendingLog).filter(SendingLog.campaign_lead_id == campaign_lead.id).all()
        assert logs == []
    finally:
        db.close()


def test_approved_draft_enqueues_and_sends_while_rejected_cannot_send(
    review_env, monkeypatch: pytest.MonkeyPatch
):
    data_a = _seed_tenant_campaign(review_env, use_ai=True, email_suffix="approve")
    data_b = _seed_tenant_campaign(review_env, use_ai=True, email_suffix="reject")

    monkeypatch.setattr(campaign_worker, "research_lead_with_status", AsyncMock(return_value=(None, "none")))
    monkeypatch.setattr(
        campaign_worker,
        "generate_email",
        AsyncMock(
            return_value=GeneratedEmail(
                subject="quick question",
                body="Hi Alice,\n\nSafe fallback body for AcmeCorp.\n\nWorth a chat?\n\nSender",
                fallback_used=True,
                unsupported_claims=["Unverified claim"],
                review_required=True,
                review_reasons=["Needs review."],
            )
        ),
    )

    send_delay_a = MagicMock()
    monkeypatch.setattr(campaign_worker.send_email_task, "delay", send_delay_a)
    campaign_worker.run_sequence_step.run(str(data_a["campaign_lead"].id), 1)
    campaign_worker.run_sequence_step.run(str(data_b["campaign_lead"].id), 1)
    send_delay_a.assert_not_called()

    db = review_env()
    try:
        draft_a = db.query(EmailReviewDraft).filter(
            EmailReviewDraft.campaign_lead_id == data_a["campaign_lead"].id
        ).first()
        draft_b = db.query(EmailReviewDraft).filter(
            EmailReviewDraft.campaign_lead_id == data_b["campaign_lead"].id
        ).first()
    finally:
        db.close()

    # Approve draft A via API
    app.dependency_overrides[get_current_user] = lambda: data_a["user"]
    approve_delay_spy = MagicMock()
    monkeypatch.setattr(email_reviews_route.send_email_task, "delay", approve_delay_spy)
    with TestClient(app) as client:
        list_resp = client.get("/api/email-reviews")
        assert list_resp.status_code == 200
        assert len(list_resp.json()) == 1
        assert list_resp.json()[0]["id"] == str(draft_a.id)

        app_resp = client.post(f"/api/email-reviews/{draft_a.id}/approve")
        assert app_resp.status_code == 200
        assert app_resp.json()["status"] == EmailReviewStatus.APPROVED.value

        # Duplicate approval must fail with 409
        dup_resp = client.post(f"/api/email-reviews/{draft_a.id}/approve")
        assert dup_resp.status_code == 409

    assert approve_delay_spy.call_count == 1
    kwargs = approve_delay_spy.call_args.kwargs

    # Provider send is mocked — verify send_email_task.run succeeds for approved draft
    provider_send_mock = MagicMock(
        return_value=EmailSendResult(rfc_message_id="<msg-1@example.test>", provider_request_id="req-1")
    )
    monkeypatch.setattr(email_worker, "send_email", provider_send_mock)
    monkeypatch.setattr(email_worker, "finalize_campaign_step", MagicMock(return_value=MagicMock(recorded=True, advanced=True, next_run_at=None)))

    send_res = email_worker.send_email_task.run(**kwargs)
    assert send_res["status"] == "sent"
    assert provider_send_mock.call_count == 1

    # Reject draft B via API — must never enqueue send, and direct task invocation must refuse
    app.dependency_overrides[get_current_user] = lambda: data_b["user"]
    reject_delay_spy = MagicMock()
    monkeypatch.setattr(email_reviews_route.send_email_task, "delay", reject_delay_spy)
    with TestClient(app) as client:
        rej_resp = client.post(f"/api/email-reviews/{draft_b.id}/reject")
        assert rej_resp.status_code == 200
        assert rej_resp.json()["status"] == EmailReviewStatus.REJECTED.value

    reject_delay_spy.assert_not_called()

    provider_send_mock.reset_mock()
    direct_res = email_worker.send_email_task.run(
        user_id=str(data_b["user"].id),
        to_email=data_b["lead"].email,
        subject=draft_b.subject,
        body=draft_b.body,
        lead_id=str(data_b["lead"].id),
        campaign_id=str(data_b["campaign"].id),
        step_index=1,
        campaign_lead_id=str(data_b["campaign_lead"].id),
    )
    assert direct_res["status"] in ("email_review_not_approved", "campaign_lead_terminal")
    provider_send_mock.assert_not_called()


def test_direct_celery_invocation_cannot_bypass_pending_or_missing_review(
    review_env, monkeypatch: pytest.MonkeyPatch
):
    data_pending = _seed_tenant_campaign(review_env, use_ai=True, email_suffix="pending")
    data_missing = _seed_tenant_campaign(review_env, use_ai=True, email_suffix="missing")

    provider_send_mock = MagicMock()
    monkeypatch.setattr(email_worker, "send_email", provider_send_mock)

    # 1. Pending draft + awaiting_review cannot be bypassed by direct send_email_task.run
    monkeypatch.setattr(campaign_worker.send_email_task, "delay", MagicMock())
    monkeypatch.setattr(campaign_worker, "research_lead_with_status", AsyncMock(return_value=(None, "none")))
    monkeypatch.setattr(
        campaign_worker,
        "generate_email",
        AsyncMock(
            return_value=GeneratedEmail(
                subject="subj",
                body="Fallback body",
                fallback_used=True,
                review_required=True,
                review_reasons=["Needs review"],
            )
        ),
    )
    campaign_worker.run_sequence_step.run(str(data_pending["campaign_lead"].id), 1)

    res_pending = email_worker.send_email_task.run(
        user_id=str(data_pending["user"].id),
        to_email=data_pending["lead"].email,
        subject="subj",
        body="Fallback body",
        lead_id=str(data_pending["lead"].id),
        campaign_id=str(data_pending["campaign"].id),
        step_index=1,
        campaign_lead_id=str(data_pending["campaign_lead"].id),
    )
    assert res_pending["status"] == "email_review_not_approved"
    provider_send_mock.assert_not_called()

    # 2. Missing review record on PENDING AI step-1 fails closed
    res_missing = email_worker.send_email_task.run(
        user_id=str(data_missing["user"].id),
        to_email=data_missing["lead"].email,
        subject="Forged subj",
        body="Forged body",
        lead_id=str(data_missing["lead"].id),
        campaign_id=str(data_missing["campaign"].id),
        step_index=1,
        campaign_lead_id=str(data_missing["campaign_lead"].id),
    )
    assert res_missing["status"] == "email_review_record_missing"
    provider_send_mock.assert_not_called()


def test_tenant_isolation_blocks_cross_tenant_review_access_and_approval(
    review_env, monkeypatch: pytest.MonkeyPatch
):
    tenant_a = _seed_tenant_campaign(review_env, use_ai=True, email_suffix="ta")
    tenant_b = _seed_tenant_campaign(review_env, use_ai=True, email_suffix="tb")

    monkeypatch.setattr(campaign_worker.send_email_task, "delay", MagicMock())
    monkeypatch.setattr(campaign_worker, "research_lead_with_status", AsyncMock(return_value=(None, "none")))
    monkeypatch.setattr(
        campaign_worker,
        "generate_email",
        AsyncMock(
            return_value=GeneratedEmail(
                subject="subj",
                body="Fallback body",
                fallback_used=True,
                review_required=True,
                review_reasons=["Needs review"],
            )
        ),
    )
    campaign_worker.run_sequence_step.run(str(tenant_b["campaign_lead"].id), 1)

    db = review_env()
    try:
        draft_b = db.query(EmailReviewDraft).filter(
            EmailReviewDraft.campaign_lead_id == tenant_b["campaign_lead"].id
        ).first()
    finally:
        db.close()

    app.dependency_overrides[get_current_user] = lambda: tenant_a["user"]
    approve_spy = MagicMock()
    monkeypatch.setattr(email_reviews_route.send_email_task, "delay", approve_spy)

    with TestClient(app) as client:
        assert client.get("/api/email-reviews").json() == []
        assert client.get(f"/api/email-reviews/{draft_b.id}").status_code == 404
        assert client.post(f"/api/email-reviews/{draft_b.id}/approve").status_code == 404
        assert client.post(f"/api/email-reviews/{draft_b.id}/reject").status_code == 404

    approve_spy.assert_not_called()


def test_static_campaign_and_non_review_ai_workflows_unaffected(
    review_env, monkeypatch: pytest.MonkeyPatch
):
    static_data = _seed_tenant_campaign(review_env, use_ai=False, email_suffix="static")
    ai_ok_data = _seed_tenant_campaign(review_env, use_ai=True, email_suffix="aiok")

    send_delay = MagicMock()
    monkeypatch.setattr(campaign_worker.send_email_task, "delay", send_delay)
    monkeypatch.setattr(campaign_worker, "research_lead_with_status", AsyncMock(return_value=(None, "none")))
    monkeypatch.setattr(
        campaign_worker,
        "generate_email",
        AsyncMock(
            return_value=GeneratedEmail(
                subject="clean subject",
                body="Hi Alice,\n\nClean grounded AI email for AcmeCorp.\n\nWorth a chat?\n\nSender",
                fallback_used=False,
                review_required=False,
                review_reasons=[],
            )
        ),
    )

    campaign_worker.run_sequence_step.run(str(static_data["campaign_lead"].id), 1)
    campaign_worker.run_sequence_step.run(str(ai_ok_data["campaign_lead"].id), 1)

    assert send_delay.call_count == 2


def test_integrity_error_recovery_transitions_only_when_matching_pending_draft_exists(
    review_env, monkeypatch: pytest.MonkeyPatch
):
    from sqlalchemy.exc import IntegrityError

    data = _seed_tenant_campaign(review_env, use_ai=True, email_suffix="integ")
    cl = data["campaign_lead"]
    user = data["user"]
    lead = data["lead"]
    campaign = data["campaign"]

    send_spy = MagicMock()
    monkeypatch.setattr(campaign_worker.send_email_task, "delay", send_spy)
    monkeypatch.setattr(campaign_worker, "research_lead_with_status", AsyncMock(return_value=(None, "none")))
    monkeypatch.setattr(
        campaign_worker,
        "generate_email",
        AsyncMock(
            return_value=GeneratedEmail(
                subject="subj",
                body="Fallback body",
                fallback_used=True,
                review_required=True,
                review_reasons=["Needs review"],
            )
        ),
    )

    # Simulate a concurrent worker inserting the pending draft right before flush()
    original_factory = review_env

    def _racing_session_factory():
        sess = original_factory()
        orig_flush = sess.flush

        def _racing_flush(*args, **kwargs):
            if not any(isinstance(obj, EmailReviewDraft) for obj in sess.new):
                return orig_flush(*args, **kwargs)
            # Insert the competing draft on a separate session, then raise IntegrityError
            other = original_factory()
            try:
                other.add(
                    EmailReviewDraft(
                        org_id=user.id,
                        campaign_id=campaign.id,
                        campaign_lead_id=cl.id,
                        lead_id=lead.id,
                        step_index=1,
                        subject="subj",
                        body="Fallback body",
                        fallback_used=True,
                        unsupported_claims=[],
                        review_required=True,
                        review_reasons=["Needs review"],
                        status=EmailReviewStatus.PENDING.value,
                    )
                )
                other.commit()
            finally:
                other.close()
            raise IntegrityError("stmt", "params", Exception("uq_email_review_drafts_campaign_lead_step"))

        sess.flush = _racing_flush
        return sess

    monkeypatch.setattr(campaign_worker, "SessionLocal", _racing_session_factory)
    campaign_worker.run_sequence_step.run(str(cl.id), 1)
    send_spy.assert_not_called()

    db = original_factory()
    try:
        refreshed = db.query(CampaignLead).filter(CampaignLead.id == cl.id).first()
        assert refreshed.status == CampaignLeadStatus.AWAITING_REVIEW.value
        assert refreshed.next_run_at is None
    finally:
        db.close()


def test_approve_broker_enqueue_failure_recovers_via_reconciler_without_duplicates(
    review_env, monkeypatch: pytest.MonkeyPatch
):
    data = _seed_tenant_campaign(review_env, use_ai=True, email_suffix="broker")
    cl = data["campaign_lead"]
    user = data["user"]

    monkeypatch.setattr(campaign_worker.send_email_task, "delay", MagicMock())
    monkeypatch.setattr(campaign_worker, "research_lead_with_status", AsyncMock(return_value=(None, "none")))
    monkeypatch.setattr(
        campaign_worker,
        "generate_email",
        AsyncMock(
            return_value=GeneratedEmail(
                subject="Approved Subject",
                body="Hi Alice,\n\nApproved fallback body.\n\nWorth a chat?\n\nSender",
                fallback_used=True,
                review_required=True,
                review_reasons=["Needs review"],
            )
        ),
    )
    campaign_worker.run_sequence_step.run(str(cl.id), 1)

    db = review_env()
    try:
        draft = db.query(EmailReviewDraft).filter(EmailReviewDraft.campaign_lead_id == cl.id).first()
    finally:
        db.close()

    # Simulate Celery broker outage during approve_email_review
    app.dependency_overrides[get_current_user] = lambda: user
    monkeypatch.setattr(
        email_reviews_route.send_email_task,
        "delay",
        MagicMock(side_effect=ConnectionError("Broker unavailable")),
    )
    with TestClient(app) as client:
        resp = client.post(f"/api/email-reviews/{draft.id}/approve")
        assert resp.status_code == 200
        assert resp.json()["status"] == EmailReviewStatus.APPROVED.value

    db = review_env()
    try:
        refreshed_cl = db.query(CampaignLead).filter(CampaignLead.id == cl.id).first()
        assert refreshed_cl.status == CampaignLeadStatus.QUEUED.value
    finally:
        db.close()

    # Broker recovers -> reconciler dispatches the approved draft
    recovered_delay = MagicMock()
    monkeypatch.setattr(campaign_worker.send_email_task, "delay", recovered_delay)
    dispatched = campaign_worker.reconcile_approved_email_drafts()
    assert dispatched == 1
    assert recovered_delay.call_count == 1
    kwargs = recovered_delay.call_args.kwargs
    assert kwargs["subject"] == "Approved Subject"
    assert kwargs["body"] == draft.body

    # Execute send_email_task once -> marks SENT, subsequent reconciler runs do not duplicate
    monkeypatch.setattr(
        email_worker,
        "send_email",
        MagicMock(return_value=EmailSendResult(rfc_message_id="<rec-1@example.test>", provider_request_id="req-rec")),
    )
    monkeypatch.setattr(
        email_worker,
        "finalize_campaign_step",
        MagicMock(return_value=MagicMock(recorded=True, advanced=True, next_run_at=None)),
    )
    res = email_worker.send_email_task.run(**kwargs)
    assert res["status"] == "sent"

    recovered_delay.reset_mock()
    assert campaign_worker.reconcile_approved_email_drafts() == 0
    recovered_delay.assert_not_called()


def test_reconcile_simultaneous_executions_dispatch_only_once(review_env):
    import threading
    from unittest.mock import patch
    from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
    from app.models.email_review_draft import EmailReviewDraft, EmailReviewStatus
    from app.workers import campaign_worker

    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="sim-reconcile")

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.QUEUED.value
        cl.last_step_index = 0
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="Approved Subject",
            body="Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        db.add(draft)
        db.commit()
    finally:
        db.close()

    barrier = threading.Barrier(2)
    results = []
    lock = threading.Lock()

    def _run():
        barrier.wait()
        count = campaign_worker.reconcile_approved_email_drafts()
        with lock:
            results.append(count)

    with patch.object(campaign_worker.send_email_task, "delay") as mock_delay:
        t1 = threading.Thread(target=_run)
        t2 = threading.Thread(target=_run)
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

    assert len(results) == 2
    assert sum(results) == 1
    assert mock_delay.call_count == 1


def test_reconcile_repeated_calls_while_queued_do_not_redispatch(review_env):
    from unittest.mock import patch
    from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
    from app.models.email_review_draft import EmailReviewDraft, EmailReviewStatus
    from app.workers import campaign_worker

    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="rep-reconcile")

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.QUEUED.value
        cl.last_step_index = 0
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="Approved Subject",
            body="Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        db.add(draft)
        db.commit()
    finally:
        db.close()

    with patch.object(campaign_worker.send_email_task, "delay") as mock_delay:
        first_count = campaign_worker.reconcile_approved_email_drafts()
        second_count = campaign_worker.reconcile_approved_email_drafts()

    assert first_count == 1
    assert second_count == 0
    assert mock_delay.call_count == 1


def test_reconcile_broker_failure_restores_queued_and_recovers(review_env):
    from unittest.mock import patch
    from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
    from app.models.email_review_draft import EmailReviewDraft, EmailReviewStatus
    from app.workers import campaign_worker

    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="broker-fail")

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.QUEUED.value
        cl.last_step_index = 0
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="Approved Subject",
            body="Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        db.add(draft)
        db.commit()
        cl_id = cl.id
    finally:
        db.close()

    with patch.object(campaign_worker.send_email_task, "delay", side_effect=ConnectionError("broker down")):
        first_count = campaign_worker.reconcile_approved_email_drafts()

    assert first_count == 0
    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == cl_id).first()
        assert cl.status == CampaignLeadStatus.QUEUED.value
    finally:
        db.close()

    with patch.object(campaign_worker.send_email_task, "delay") as mock_delay:
        second_count = campaign_worker.reconcile_approved_email_drafts()

    assert second_count == 1
    assert mock_delay.call_count == 1


def test_reconcile_worker_crash_recovery_without_duplicate_send(review_env):
    from datetime import datetime, timedelta
    from unittest.mock import MagicMock, patch
    from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
    from app.models.email_review_draft import EmailReviewDraft, EmailReviewStatus
    from app.models.sending_log import SendingLog
    from app.workers import campaign_worker, email_worker

    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="crash-recover")

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.PROCESSING.value
        cl.last_step_index = 0
        cl.current_step_index = 1
        cl.updated_at = datetime.utcnow() - timedelta(minutes=16)
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="Approved Subject",
            body="Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        db.add(draft)
        db.commit()
        cl_id = cl.id
    finally:
        db.close()

    with patch.object(campaign_worker.send_email_task, "delay") as mock_delay:
        count = campaign_worker.reconcile_approved_email_drafts()

    assert count == 1
    assert mock_delay.call_count == 1
    kwargs = mock_delay.call_args.kwargs

    with patch.object(
        email_worker,
        "send_email",
        return_value=EmailSendResult(rfc_message_id="<crash-1@example.test>", provider_request_id="req-crash"),
    ), patch.object(
        email_worker,
        "finalize_campaign_step",
        return_value=MagicMock(recorded=True, advanced=True, next_run_at=None),
    ):
        res1 = email_worker.send_email_task.run(**kwargs)
        res2 = email_worker.send_email_task.run(**kwargs)

    assert res1["status"] == "sent"
    assert res2["status"] in ("skipped", "already_sent", "duplicate_step", "send_in_progress")
    db = SessionLocal()
    try:
        logs = db.query(SendingLog).filter(SendingLog.campaign_lead_id == cl_id).all()
        assert len(logs) == 1
    finally:
        db.close()


def test_mark_campaign_send_started_rejects_content_mismatch(review_env):
    from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
    from app.models.email_review_draft import EmailReviewDraft, EmailReviewStatus
    from app.models.sending_log import SendingLog, SendStatus
    from app.workers import email_worker

    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="content-mismatch")

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.PROCESSING.value
        cl.last_step_index = 0
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="Approved Subject",
            body="Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        db.add(draft)
        log = SendingLog(
            user_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            provider_type="smtp",
            to_email=seeded["lead"].email,
            subject="Tampered Subject",
            body="Approved factual body.",
            status=SendStatus.CLAIMED,
        )
        db.add(log)
        db.commit()
        log_id = log.id
    finally:
        db.close()

    ctx, err = email_worker._mark_campaign_send_started(
        user_id=seeded["user"].id,
        campaign_id=seeded["campaign"].id,
        campaign_lead_id=seeded["campaign_lead"].id,
        lead_id=seeded["lead"].id,
        to_email=seeded["lead"].email,
        step_index=1,
        sending_log_id=log_id,
    )

    assert ctx is None
    assert err == "email_review_content_mismatch"
    db = SessionLocal()
    try:
        log = db.query(SendingLog).filter(SendingLog.id == log_id).first()
        assert log.status == SendStatus.FAILED
    finally:
        db.close()


def test_reconcile_respects_dispatch_lease_for_queued_task(review_env):
    from unittest.mock import patch

    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="lease-active")

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.PROCESSING.value
        cl.last_step_index = 0
        cl.current_step_index = 1
        cl.updated_at = datetime.utcnow() - timedelta(minutes=5)
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="Approved Subject",
            body="Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        db.add(draft)
        db.commit()
    finally:
        db.close()

    with patch.object(campaign_worker.send_email_task, "delay") as mock_delay:
        count = campaign_worker.reconcile_approved_email_drafts()

    assert count == 0
    mock_delay.assert_not_called()


def test_check_pending_campaigns_skips_same_tick_fallback_after_broker_failure(review_env):
    from unittest.mock import patch

    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="same-tick-skip")

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.QUEUED.value
        cl.last_step_index = 0
        cl.current_step_index = 1
        cl.next_run_at = datetime.utcnow() - timedelta(minutes=1)
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="Approved Subject",
            body="Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        db.add(draft)
        db.commit()
    finally:
        db.close()

    with patch.object(
        campaign_worker.send_email_task,
        "delay",
        side_effect=ConnectionError("broker down"),
    ), patch.object(campaign_worker.run_sequence_step, "apply_async") as mock_run_step:
        campaign_worker.check_pending_campaigns.run()

    mock_run_step.assert_not_called()


def test_pg_concurrent_reconcile_and_send_validation(monkeypatch: pytest.MonkeyPatch):
    import os
    import threading
    from unittest.mock import patch
    from sqlalchemy import text

    pg_url = os.getenv("TEST_POSTGRES_URL")
    if not pg_url:
        pytest.skip("TEST_POSTGRES_URL not set")

    engine = create_engine(pg_url, pool_size=10, max_overflow=10)
    PgSession = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=engine)
    monkeypatch.setattr(campaign_worker, "SessionLocal", PgSession)
    monkeypatch.setattr(email_worker, "SessionLocal", PgSession)
    monkeypatch.setattr(email_worker.time, "sleep", lambda _s: None)
    monkeypatch.setattr(email_worker.RedisService, "check_and_mark_sent", lambda _mid: True)
    monkeypatch.setattr(email_worker.RedisService, "clear_sent_message", lambda _mid: None)

    seeded = _seed_tenant_campaign(PgSession, use_ai=True, email_suffix="pg-conc")
    db = PgSession()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.QUEUED.value
        cl.last_step_index = 0
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="PG Approved Subject",
            body="PG Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        db.add(draft)
        db.commit()
        cl_id = cl.id
    finally:
        db.close()

    barrier = threading.Barrier(2)
    results = []
    lock = threading.Lock()

    def _reconcile_worker():
        barrier.wait()
        count = campaign_worker.reconcile_approved_email_drafts()
        with lock:
            results.append(count)

    with patch.object(campaign_worker.send_email_task, "delay") as mock_delay:
        t1 = threading.Thread(target=_reconcile_worker)
        t2 = threading.Thread(target=_reconcile_worker)
        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)

        assert len(results) == 2
        assert sum(results) == 1
        assert mock_delay.call_count == 1
        kwargs = mock_delay.call_args.kwargs

    # Concurrent send_email_task execution on separate PostgreSQL sessions
    send_barrier = threading.Barrier(2)
    send_results = []

    def _send_worker():
        send_barrier.wait()
        res = email_worker.send_email_task.run(**kwargs)
        with lock:
            send_results.append(res["status"])

    with patch.object(
        email_worker,
        "send_email",
        return_value=EmailSendResult(rfc_message_id=f"<pg-{uuid4()}@example.test>", provider_request_id="req-pg"),
    ) as mock_send, patch.object(
        email_worker,
        "finalize_campaign_step",
        return_value=MagicMock(recorded=True, advanced=True, next_run_at=None),
    ):
        s1 = threading.Thread(target=_send_worker)
        s2 = threading.Thread(target=_send_worker)
        s1.start()
        s2.start()
        s1.join(timeout=15)
        s2.join(timeout=15)

    assert len(send_results) == 2
    assert send_results.count("sent") == 1
    assert mock_send.call_count == 1

    # Verify tampered SendingLog content fails closed on PostgreSQL
    db = PgSession()
    try:
        log = db.query(SendingLog).filter(SendingLog.campaign_lead_id == cl_id).first()
        log.status = SendStatus.CLAIMED
        log.subject = "Tampered PG Subject"
        db.commit()
        log_id = log.id
    finally:
        db.close()

    ctx, err = email_worker._mark_campaign_send_started(
        user_id=seeded["user"].id,
        campaign_id=seeded["campaign"].id,
        campaign_lead_id=cl_id,
        lead_id=seeded["lead"].id,
        to_email=seeded["lead"].email,
        step_index=1,
        sending_log_id=log_id,
    )
    assert ctx is None
    assert err == "email_review_content_mismatch"
    engine.dispose()


def test_pause_resume_recovers_approved_draft_without_duplicate(review_env):
    from unittest.mock import patch

    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="pause-resume")

    db = SessionLocal()
    try:
        campaign = db.query(Campaign).filter(Campaign.id == seeded["campaign"].id).first()
        campaign.status = CampaignStatus.PAUSED
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.QUEUED.value
        cl.last_step_index = 0
        cl.current_step_index = 1
        cl.next_run_at = datetime.utcnow() - timedelta(minutes=1)
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=campaign.id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="Approved Subject",
            body="Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        db.add(draft)
        db.commit()
        cl_id = cl.id
        camp_id = campaign.id
    finally:
        db.close()

    # Send while paused -> resets CampaignLead to PENDING
    res = email_worker.send_email_task.run(
        user_id=str(seeded["user"].id),
        to_email=seeded["lead"].email,
        subject="Approved Subject",
        body="Approved factual body.",
        lead_id=str(seeded["lead"].id),
        campaign_id=str(camp_id),
        step_index=1,
        campaign_lead_id=str(cl_id),
    )
    assert res["status"] == "campaign_inactive"

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == cl_id).first()
        assert cl.status == CampaignLeadStatus.PENDING.value
        # Resume campaign
        campaign = db.query(Campaign).filter(Campaign.id == camp_id).first()
        campaign.status = CampaignStatus.ACTIVE
        cl.next_run_at = datetime.utcnow()
        db.commit()
    finally:
        db.close()

    with patch.object(campaign_worker.send_email_task, "delay") as mock_delay:
        dispatched = campaign_worker.reconcile_approved_email_drafts()

    assert dispatched == 1
    assert mock_delay.call_count == 1


def test_reply_webhook_during_awaiting_review_stops_lead_and_blocks_send(review_env):
    import asyncio
    from types import SimpleNamespace
    from app.routes import webhooks

    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="reply-await")

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.AWAITING_REVIEW.value
        cl.current_step_index = 1
        cl.next_run_at = None
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="Pending Subject",
            body="Pending factual body.",
            review_required=True,
            status=EmailReviewStatus.PENDING.value,
        )
        db.add(draft)
        db.commit()
        cl_id = cl.id
        draft_id = draft.id
    finally:
        db.close()

    event_data = SimpleNamespace(
        event_id=f"evt-{uuid4()}",
        event_type="reply",
        from_email=seeded["lead"].email,
        to_email="sender@example.test",
        subject="Re: Pending Subject",
        body_text="Thanks, not interested.",
        message_id=f"<reply-{uuid4()}@acmecorp.test>",
        sendgrid_message_id=None,
        in_reply_to=None,
        timestamp=datetime.utcnow(),
        raw_data={"prosario_org_id": str(seeded["user"].id)},
    )
    db = SessionLocal()
    try:
        asyncio.run(
            webhooks.process_webhook_event(
                provider="sendgrid",
                event_data=event_data,
                org_id=str(seeded["user"].id),
                db=db,
                trusted=True,
            )
        )
    finally:
        db.close()

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == cl_id).first()
        assert cl.status == CampaignLeadStatus.STOPPED.value
        assert cl.replied_at is not None
        assert cl.stop_reason == "reply_received"
    finally:
        db.close()

    app.dependency_overrides[get_current_user] = lambda: seeded["user"]
    with TestClient(app) as client:
        resp = client.post(f"/api/email-reviews/{draft_id}/approve")
        assert resp.status_code == 409


def test_reconcile_stops_suppressed_dnc_and_unsubscribed_leads(review_env):
    from unittest.mock import patch

    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="dnc-cleanup")

    db = SessionLocal()
    try:
        lead = db.query(Lead).filter(Lead.id == seeded["lead"].id).first()
        lead.unsubscribed_at = datetime.utcnow()
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.QUEUED.value
        cl.last_step_index = 0
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=lead.id,
            step_index=1,
            subject="Approved Subject",
            body="Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        db.add(draft)
        db.commit()
        cl_id = cl.id
    finally:
        db.close()

    with patch.object(campaign_worker.send_email_task, "delay") as mock_delay:
        dispatched = campaign_worker.reconcile_approved_email_drafts()

    assert dispatched == 0
    mock_delay.assert_not_called()

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == cl_id).first()
        assert cl.status == CampaignLeadStatus.STOPPED.value
        assert cl.stop_reason == "unsubscribed"
        assert cl.next_run_at is None
    finally:
        db.close()


def test_ambiguous_provider_outcome_stops_lead_and_prevents_retry(review_env):
    from unittest.mock import patch
    from app.services.email_sender import ProviderOutcome, ProviderSendError

    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="ambig-stop")

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.PROCESSING.value
        cl.last_step_index = 0
        cl.current_step_index = 1
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="Approved Subject",
            body="Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        db.add(draft)
        db.commit()
        cl_id = cl.id
    finally:
        db.close()

    with patch.object(
        email_worker,
        "send_email",
        side_effect=ProviderSendError(ProviderOutcome.AMBIGUOUS, "socket timeout after DATA"),
    ):
        res1 = email_worker.send_email_task.run(
            user_id=str(seeded["user"].id),
            to_email=seeded["lead"].email,
            subject="Approved Subject",
            body="Approved factual body.",
            lead_id=str(seeded["lead"].id),
            campaign_id=str(seeded["campaign"].id),
            step_index=1,
            campaign_lead_id=str(cl_id),
        )
    assert res1["status"] == "provider_outcome_unknown"

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == cl_id).first()
        log = db.query(SendingLog).filter(SendingLog.campaign_lead_id == cl_id).first()
        assert cl.status == CampaignLeadStatus.STOPPED.value
        assert cl.stop_reason == "provider_outcome_unknown"
        assert log.status == SendStatus.AMBIGUOUS
    finally:
        db.close()

    # Subsequent send or reconciliation must never re-send
    with patch.object(email_worker, "send_email") as mock_send:
        res2 = email_worker.send_email_task.run(
            user_id=str(seeded["user"].id),
            to_email=seeded["lead"].email,
            subject="Approved Subject",
            body="Approved factual body.",
            lead_id=str(seeded["lead"].id),
            campaign_id=str(seeded["campaign"].id),
            step_index=1,
            campaign_lead_id=str(cl_id),
        )
        mock_send.assert_not_called()
    assert res2["status"] in ("campaign_lead_terminal", "provider_outcome_unknown")
    assert campaign_worker.reconcile_approved_email_drafts() == 0


def test_pg_concurrent_approve_and_send_no_deadlock(monkeypatch: pytest.MonkeyPatch):
    import os
    import threading
    from unittest.mock import patch

    pg_url = os.getenv("TEST_POSTGRES_URL")
    if not pg_url:
        pytest.skip("TEST_POSTGRES_URL not set")

    engine = create_engine(pg_url, pool_size=10, max_overflow=10)
    PgSession = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=engine)
    monkeypatch.setattr(campaign_worker, "SessionLocal", PgSession)
    monkeypatch.setattr(email_worker, "SessionLocal", PgSession)
    monkeypatch.setattr(email_worker.time, "sleep", lambda _s: None)
    monkeypatch.setattr(email_worker.RedisService, "check_and_mark_sent", lambda _mid: True)
    monkeypatch.setattr(email_worker.RedisService, "clear_sent_message", lambda _mid: None)

    seeded = _seed_tenant_campaign(PgSession, use_ai=True, email_suffix="pg-app-send")
    db = PgSession()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.AWAITING_REVIEW.value
        cl.last_step_index = 0
        cl.current_step_index = 1
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="PG Race Subject",
            body="PG Race factual body.",
            review_required=True,
            status=EmailReviewStatus.PENDING.value,
        )
        db.add(draft)
        db.commit()
        draft_id = draft.id
        cl_id = cl.id
    finally:
        db.close()

    barrier = threading.Barrier(2)
    approve_results = []
    send_results = []
    lock = threading.Lock()

    def _approve():
        s = PgSession()
        try:
            barrier.wait()
            with patch.object(email_reviews_route.send_email_task, "delay"):
                res = email_reviews_route.approve_email_review(
                    draft_id=draft_id,
                    current_user=seeded["user"],
                    db=s,
                )
            with lock:
                approve_results.append(res.status)
        finally:
            s.close()

    def _send():
        barrier.wait()
        with patch.object(
            email_worker,
            "send_email",
            return_value=EmailSendResult(rfc_message_id=f"<pg-race-{uuid4()}@example.test>", provider_request_id="req-race"),
        ), patch.object(
            email_worker,
            "finalize_campaign_step",
            return_value=MagicMock(recorded=True, advanced=True, next_run_at=None),
        ):
            res = email_worker.send_email_task.run(
                user_id=str(seeded["user"].id),
                to_email=seeded["lead"].email,
                subject="PG Race Subject",
                body="PG Race factual body.",
                lead_id=str(seeded["lead"].id),
                campaign_id=str(seeded["campaign"].id),
                step_index=1,
                campaign_lead_id=str(cl_id),
            )
        with lock:
            send_results.append(res["status"])

    t1 = threading.Thread(target=_approve)
    t2 = threading.Thread(target=_send)
    t1.start()
    t2.start()
    t1.join(timeout=15)
    t2.join(timeout=15)

    assert approve_results == [EmailReviewStatus.APPROVED.value]
    assert send_results[0] in ("sent", "email_review_not_approved")
    engine.dispose()


@pytest.mark.parametrize(
    "lead_status",
    [
        CampaignLeadStatus.PENDING.value,
        CampaignLeadStatus.QUEUED.value,
        CampaignLeadStatus.PROCESSING.value,
        CampaignLeadStatus.IN_PROGRESS.value,
    ],
)
def test_ai_step1_missing_review_draft_fails_closed_for_all_non_terminal_statuses(
    review_env, monkeypatch: pytest.MonkeyPatch, lead_status: str
):
    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix=f"missing-{lead_status}")

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = lead_status
        cl.last_step_index = 0
        cl.current_step_index = 1
        cl.next_run_at = datetime.utcnow() - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()

    provider_send_mock = MagicMock()
    monkeypatch.setattr(email_worker, "send_email", provider_send_mock)

    res = email_worker.send_email_task.run(
        user_id=str(seeded["user"].id),
        to_email=seeded["lead"].email,
        subject="Forged subj",
        body="Forged body",
        lead_id=str(seeded["lead"].id),
        campaign_id=str(seeded["campaign"].id),
        step_index=1,
        campaign_lead_id=str(seeded["campaign_lead"].id),
    )

    assert res["status"] == "email_review_record_missing"
    provider_send_mock.assert_not_called()


def test_ai_step1_with_valid_approved_draft_sends_successfully(
    review_env, monkeypatch: pytest.MonkeyPatch
):
    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="valid-approved")

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.PROCESSING.value
        cl.last_step_index = 0
        cl.current_step_index = 1
        cl.next_run_at = datetime.utcnow() - timedelta(minutes=1)
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="Approved Subject",
            body="Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        db.add(draft)
        db.commit()
    finally:
        db.close()

    provider_send_mock = MagicMock(
        return_value=EmailSendResult(rfc_message_id="<approved-1@example.test>", provider_request_id="req-app-1")
    )
    monkeypatch.setattr(email_worker, "send_email", provider_send_mock)
    monkeypatch.setattr(
        email_worker,
        "finalize_campaign_step",
        MagicMock(return_value=MagicMock(recorded=True, advanced=True, next_run_at=None)),
    )

    res = email_worker.send_email_task.run(
        user_id=str(seeded["user"].id),
        to_email=seeded["lead"].email,
        subject="Approved Subject",
        body="Approved factual body.",
        lead_id=str(seeded["lead"].id),
        campaign_id=str(seeded["campaign"].id),
        step_index=1,
        campaign_lead_id=str(seeded["campaign_lead"].id),
    )

    assert res["status"] == "sent"
    assert provider_send_mock.call_count == 1


def test_reconcile_skips_fresh_claimed_and_recovers_expired_or_null_claimed(
    review_env, tmp_path, monkeypatch: pytest.MonkeyPatch
):
    from unittest.mock import patch

    SessionLocal = review_env
    seeded = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="stale-claimed")

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.PROCESSING.value
        cl.last_step_index = 0
        cl.current_step_index = 1
        cl.updated_at = datetime.utcnow() - timedelta(minutes=32)
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="Approved Subject",
            body="Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        log = SendingLog(
            user_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            provider_type="smtp",
            to_email=seeded["lead"].email,
            subject="Approved Subject",
            body="Approved factual body.",
            status=SendStatus.CLAIMED,
            created_at=datetime.utcnow() - timedelta(minutes=10),
        )
        db.add_all([draft, log])
        db.commit()
        cl_id = cl.id
        log_id = log.id
    finally:
        db.close()

    # 1. Fresh CLAIMED (< 31m) must be skipped
    with patch.object(campaign_worker.send_email_task, "delay") as mock_delay:
        assert campaign_worker.reconcile_approved_email_drafts() == 0
        mock_delay.assert_not_called()

    # 2. Expired CLAIMED (>= 31m) is recovered and delayed duplicate never double-sends
    db = SessionLocal()
    try:
        log = db.query(SendingLog).filter(SendingLog.id == log_id).first()
        log.created_at = datetime.utcnow() - timedelta(minutes=32)
        db.commit()
    finally:
        db.close()

    with patch.object(campaign_worker.send_email_task, "delay") as mock_delay:
        assert campaign_worker.reconcile_approved_email_drafts() == 1
        assert mock_delay.call_count == 1
        kwargs = mock_delay.call_args.kwargs

    provider_send_mock = MagicMock(
        return_value=EmailSendResult(rfc_message_id="<claimed-rec-1@example.test>", provider_request_id="req-clm-1")
    )
    monkeypatch.setattr(email_worker, "send_email", provider_send_mock)
    monkeypatch.setattr(
        email_worker,
        "finalize_campaign_step",
        MagicMock(return_value=MagicMock(recorded=True, advanced=True, next_run_at=None)),
    )

    res1 = email_worker.send_email_task.run(**kwargs)
    res2 = email_worker.send_email_task.run(**kwargs)
    assert res1["status"] == "sent"
    assert res2["status"] != "sent"
    assert provider_send_mock.call_count == 1

    # 3. NULL created_at on CLAIMED is also treated as expired and recovered
    from sqlalchemy import text

    orig_nullable = SendingLog.__table__.c.created_at.nullable
    SendingLog.__table__.c.created_at.nullable = True
    null_engine = create_engine(
        f"sqlite:///{tmp_path / 'null-claimed.sqlite'}",
        connect_args={"check_same_thread": False, "timeout": 20},
    )
    try:
        Base.metadata.create_all(null_engine)
        NullSession = sessionmaker(bind=null_engine, expire_on_commit=False)
        monkeypatch.setattr(campaign_worker, "SessionLocal", NullSession)
        seeded_null = _seed_tenant_campaign(NullSession, use_ai=True, email_suffix="null-claimed")
        db = NullSession()
        try:
            cl2 = db.query(CampaignLead).filter(CampaignLead.id == seeded_null["campaign_lead"].id).first()
            cl2.status = CampaignLeadStatus.PROCESSING.value
            cl2.last_step_index = 0
            cl2.current_step_index = 1
            cl2.updated_at = datetime.utcnow() - timedelta(minutes=32)
            draft2 = EmailReviewDraft(
                org_id=seeded_null["user"].id,
                campaign_id=seeded_null["campaign"].id,
                campaign_lead_id=cl2.id,
                lead_id=seeded_null["lead"].id,
                step_index=1,
                subject="Approved Null Subject",
                body="Approved Null factual body.",
                review_required=True,
                status=EmailReviewStatus.APPROVED.value,
            )
            log2 = SendingLog(
                user_id=seeded_null["user"].id,
                campaign_id=seeded_null["campaign"].id,
                campaign_lead_id=cl2.id,
                lead_id=seeded_null["lead"].id,
                step_index=1,
                provider_type="smtp",
                to_email=seeded_null["lead"].email,
                subject="Approved Null Subject",
                body="Approved Null factual body.",
                status=SendStatus.CLAIMED,
            )
            db.add_all([draft2, log2])
            db.commit()
            db.execute(
                text("UPDATE sending_logs SET created_at = NULL WHERE id = :id"),
                {"id": log2.id.hex},
            )
            db.commit()
            assert db.execute(
                text("SELECT created_at FROM sending_logs WHERE id = :id"),
                {"id": log2.id.hex},
            ).scalar() is None
            cl2_id = cl2.id
        finally:
            db.close()

        with patch.object(campaign_worker.send_email_task, "delay") as mock_delay_null:
            assert campaign_worker.reconcile_approved_email_drafts() == 1
            assert mock_delay_null.call_count == 1
            assert mock_delay_null.call_args.kwargs["campaign_lead_id"] == str(cl2_id)
            assert mock_delay_null.call_args.kwargs["subject"] == "Approved Null Subject"
    finally:
        SendingLog.__table__.c.created_at.nullable = orig_nullable
        null_engine.dispose()


@pytest.mark.parametrize(
    "terminal_or_active_status",
    [SendStatus.SENDING, SendStatus.SENT, SendStatus.AMBIGUOUS],
)
def test_reconcile_never_redispatches_expired_sending_sent_or_ambiguous_logs(
    review_env, terminal_or_active_status: SendStatus
):
    from unittest.mock import patch

    SessionLocal = review_env
    seeded = _seed_tenant_campaign(
        SessionLocal, use_ai=True, email_suffix=f"no-rec-{terminal_or_active_status.value}"
    )

    db = SessionLocal()
    try:
        cl = db.query(CampaignLead).filter(CampaignLead.id == seeded["campaign_lead"].id).first()
        cl.status = CampaignLeadStatus.PROCESSING.value
        cl.last_step_index = 0
        cl.current_step_index = 1
        cl.updated_at = datetime.utcnow() - timedelta(minutes=60)
        draft = EmailReviewDraft(
            org_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            subject="Approved Subject",
            body="Approved factual body.",
            review_required=True,
            status=EmailReviewStatus.APPROVED.value,
        )
        log = SendingLog(
            user_id=seeded["user"].id,
            campaign_id=seeded["campaign"].id,
            campaign_lead_id=cl.id,
            lead_id=seeded["lead"].id,
            step_index=1,
            provider_type="smtp",
            to_email=seeded["lead"].email,
            subject="Approved Subject",
            body="Approved factual body.",
            status=terminal_or_active_status,
            created_at=datetime.utcnow() - timedelta(minutes=60),
        )
        db.add_all([draft, log])
        db.commit()
    finally:
        db.close()

    with patch.object(campaign_worker.send_email_task, "delay") as mock_delay:
        assert campaign_worker.reconcile_approved_email_drafts() == 0
        mock_delay.assert_not_called()


def test_reconcile_multi_draft_batch_partial_broker_failure(review_env):
    from unittest.mock import patch

    SessionLocal = review_env
    s1 = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="batch-1")
    s2 = _seed_tenant_campaign(SessionLocal, use_ai=True, email_suffix="batch-2")

    db = SessionLocal()
    try:
        for s in (s1, s2):
            cl = db.query(CampaignLead).filter(CampaignLead.id == s["campaign_lead"].id).first()
            cl.status = CampaignLeadStatus.QUEUED.value
            cl.last_step_index = 0
            draft = EmailReviewDraft(
                org_id=s["user"].id,
                campaign_id=s["campaign"].id,
                campaign_lead_id=cl.id,
                lead_id=s["lead"].id,
                step_index=1,
                subject="Batch Subject",
                body="Batch factual body.",
                review_required=True,
                status=EmailReviewStatus.APPROVED.value,
            )
            db.add(draft)
        db.commit()
    finally:
        db.close()

    calls = {"n": 0}

    def _flaky_delay(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("broker transient failure")
        return None

    with patch.object(campaign_worker.send_email_task, "delay", side_effect=_flaky_delay):
        dispatched = campaign_worker.reconcile_approved_email_drafts()

    assert dispatched == 1
    db = SessionLocal()
    try:
        cl1 = db.query(CampaignLead).filter(CampaignLead.id == s1["campaign_lead"].id).first()
        cl2 = db.query(CampaignLead).filter(CampaignLead.id == s2["campaign_lead"].id).first()
        statuses = {cl1.status, cl2.status}
        assert statuses == {CampaignLeadStatus.QUEUED.value, CampaignLeadStatus.PROCESSING.value}
    finally:
        db.close()

    with patch.object(campaign_worker.send_email_task, "delay") as mock_delay_recover:
        recovered = campaign_worker.reconcile_approved_email_drafts()
    assert recovered == 1
    assert mock_delay_recover.call_count == 1
