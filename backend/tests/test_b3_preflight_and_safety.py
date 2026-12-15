"""Phase B3 tests: Campaign Preflight parity, DNS/quota/follow-up checks, idempotent activation, and cross-tenant reply matching."""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.database import Base, get_db
from app.models.campaign import Campaign, CampaignStatus
from app.models.campaign_lead import CampaignLead, CampaignLeadStatus
from app.models.email_provider import EmailProviderSettings, ProviderType
from app.models.email_warmup_domain import EmailWarmupDomain
from app.models.inbound_event import InboundEvent
from app.models.lead import Lead
from app.models.org_quota import OrgQuota
from app.models.sequence_step import SequenceStep
from app.models.user import User
from app.services.auth import get_current_user
from app.services.campaign_preflight import evaluate_campaign_preflight, is_lead_sendable
from app.services.onboarding_logic import content_readiness_findings
from main import app


@compiles(PG_UUID, "sqlite")
def _compile_pg_uuid_sqlite(_element, _compiler, **_kw) -> str:
    return "CHAR(36)"


@compiles(JSONB, "sqlite")
def _compile_pg_jsonb_sqlite(_element, _compiler, **_kw) -> str:
    return "JSON"


def _make_lead(**overrides):
    defaults = dict(
        id=uuid4(),
        email="alex@acme.example",
        send_eligibility="SENDABLE",
        do_not_contact=False,
        is_do_not_contact=False,
        unsubscribed_at=None,
        bounced_at=None,
        bounce_reason=None,
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _make_step(step_index=1, delay_days=0, subject="Quick question", body="Hi {{first_name}},\n\nOpt out anytime."):
    return SimpleNamespace(
        id=uuid4(),
        step_index=step_index,
        delay_days=delay_days,
        subject_template=subject,
        body_template=body,
        use_ai_generation=False,
        product_description=None,
        stop_on_reply=True,
    )


def test_recipient_safety_unsubscribed_dnc_bounced_and_unverified() -> None:
    unsub = _make_lead(email="u@acme.example", unsubscribed_at=datetime.utcnow())
    dnc = _make_lead(email="d@acme.example", do_not_contact=True)
    bounced = _make_lead(email="b@acme.example", bounced_at=datetime.utcnow())
    unverified = _make_lead(email="v@acme.example", send_eligibility="UNVERIFIED")
    no_email = _make_lead(email="")
    good = _make_lead(email="good@acme.example")

    assert not is_lead_sendable(unsub)
    assert not is_lead_sendable(dnc)
    assert not is_lead_sendable(bounced)
    assert not is_lead_sendable(unverified)
    assert not is_lead_sendable(no_email)
    assert is_lead_sendable(good)

    res = evaluate_campaign_preflight(
        campaign_id=uuid4(),
        steps=[_make_step()],
        enrolled_leads=[
            (SimpleNamespace(status="pending"), unsub),
            (SimpleNamespace(status="pending"), dnc),
            (SimpleNamespace(status="pending"), bounced),
            (SimpleNamespace(status="pending"), unverified),
            (SimpleNamespace(status="pending"), good),
        ],
        has_mailbox=True,
        sending_behavior={"bounce_rate": 0.0, "spam_rate": 0.0, "total_sent": 10},
        sent_today=0,
        daily_limit=30,
        dns_check={
            "domain": "sender.example",
            "spf": {"exists": True, "valid": True},
            "dkim": {"exists": True},
            "dmarc": {"exists": True, "valid": True},
        },
    )
    assert res["sendable_count"] == 1
    assert any(
        f["check"] == "audience_eligibility" and f["severity"] == "warning" and "unsubscribed" in f["message"]
        for f in res["findings"]
    )


def test_dns_spf_dkim_dmarc_and_lookup_failure() -> None:
    step = _make_step()
    lead = _make_lead()

    # Valid SPF, DKIM, DMARC
    passed = evaluate_campaign_preflight(
        campaign_id=uuid4(),
        steps=[step],
        enrolled_leads=[(SimpleNamespace(status="pending"), lead)],
        has_mailbox=True,
        sending_behavior={"bounce_rate": 0.0, "spam_rate": 0.0, "total_sent": 5},
        sent_today=0,
        daily_limit=30,
        dns_check={
            "domain": "sender.example",
            "spf": {"exists": True, "valid": True},
            "dkim": {"exists": True},
            "dmarc": {"exists": True, "valid": True},
        },
    )
    dns_finding = next(f for f in passed["findings"] if f["check"] == "dns_authentication")
    assert dns_finding["severity"] == "pass"
    assert dns_finding["category"] == "passed"

    # Missing DMARC and DKIM
    missing = evaluate_campaign_preflight(
        campaign_id=uuid4(),
        steps=[step],
        enrolled_leads=[(SimpleNamespace(status="pending"), lead)],
        has_mailbox=True,
        sending_behavior={"bounce_rate": 0.0, "spam_rate": 0.0, "total_sent": 5},
        sent_today=0,
        daily_limit=30,
        dns_check={
            "domain": "sender.example",
            "spf": {"exists": True, "valid": True},
            "dkim": {"exists": False},
            "dmarc": {"exists": False, "valid": False},
        },
    )
    dns_missing = next(f for f in missing["findings"] if f["check"] == "dns_authentication")
    assert dns_missing["severity"] == "warning"
    assert "DKIM" in dns_missing["message"] and "DMARC" in dns_missing["message"]

    # DNS lookup failure -> warning / not_checked (never pass)
    failed = evaluate_campaign_preflight(
        campaign_id=uuid4(),
        steps=[step],
        enrolled_leads=[(SimpleNamespace(status="pending"), lead)],
        has_mailbox=True,
        sending_behavior={"bounce_rate": 0.0, "spam_rate": 0.0, "total_sent": 5},
        sent_today=0,
        daily_limit=30,
        dns_check={"domain": "sender.example", "error": "DNS timeout"},
    )
    dns_err = next(f for f in failed["findings"] if f["check"] == "dns_authentication")
    assert dns_err["severity"] == "warning"
    assert dns_err["category"] == "not_checked"


def test_followup_spam_and_link_checks() -> None:
    step1 = _make_step(step_index=1, delay_days=0, subject="Hello {{company}}", body="Hi {{first_name}}, quick note. Opt out anytime.")
    step2_spam_links = _make_step(
        step_index=2,
        delay_days=3,
        subject="FREE MONEY ACT NOW",
        body="Click https://a.example https://b.example https://c.example for a guaranteed 100% free deal!",
    )
    findings = content_readiness_findings(
        str(uuid4()),
        [step1, step2_spam_links],
        [_make_lead()],
        spf_configured=True,
        dkim_configured=True,
    )
    spam_finding = next(f for f in findings if f["check"] == "spam_content")
    assert spam_finding["severity"] in {"warning", "blocker"}
    assert "Step 2" in spam_finding["message"]


def test_org_quota_and_warmup_limits() -> None:
    res = evaluate_campaign_preflight(
        campaign_id=uuid4(),
        steps=[_make_step()],
        enrolled_leads=[(SimpleNamespace(status="pending"), _make_lead())],
        has_mailbox=True,
        sending_behavior={"bounce_rate": 0.0, "spam_rate": 0.0, "total_sent": 5},
        sent_today=0,
        daily_limit=30,
        dns_check={
            "domain": "sender.example",
            "spf": {"exists": True, "valid": True},
            "dkim": {"exists": True},
            "dmarc": {"exists": True, "valid": True},
        },
        org_quota={"used": 500, "limit": 500},
        warmup_status={"domain": "sender.example", "daily_limit": 10, "emails_sent_today": 10},
    )
    assert res["ready"] is False
    assert any(f["check"] == "org_quota" and f["severity"] == "blocker" for f in res["findings"])
    assert any(f["check"] == "warmup_limit" and f["severity"] == "warning" for f in res["findings"])


@pytest.fixture
def b3_api_env(monkeypatch: pytest.MonkeyPatch):
    from app.config import settings
    import app.routes.campaigns as campaigns_route

    monkeypatch.setattr(settings, "ONBOARDING_ENABLED", True)
    monkeypatch.setattr(
        campaigns_route,
        "_get_cached_dns_check",
        lambda domain: {
            "domain": domain,
            "spf": {"exists": True, "valid": True},
            "dkim": {"exists": True},
            "dmarc": {"exists": True, "valid": True},
        },
    )

    orig_bind = PG_UUID.bind_processor

    def _sqlite_safe_bind(self, dialect):
        proc = orig_bind(self, dialect)
        if dialect.name != "sqlite":
            return proc

        def _process(value):
            if isinstance(value, str):
                value = UUID(value)
            return proc(value) if proc else value

        return _process

    monkeypatch.setattr(PG_UUID, "bind_processor", _sqlite_safe_bind)

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()

    user_a = User(id=uuid4(), email="a@sender.example", hashed_password="x", full_name="User A", created_at=datetime.utcnow())
    user_b = User(id=uuid4(), email="b@other.example", hashed_password="x", full_name="User B", created_at=datetime.utcnow())
    db.add_all([user_a, user_b])
    db.flush()

    mailbox_a = EmailProviderSettings(
        id=uuid4(),
        user_id=user_a.id,
        provider_type=ProviderType.SENDGRID,
        from_name="User A",
        from_email="a@sender.example",
        sendgrid_api_key_encrypted="enc",
    )
    lead_a = Lead(
        id=uuid4(),
        org_id=user_a.id,
        first_name="Alice",
        last_name="One",
        full_name="Alice One",
        email="shared@prospect.example",
        send_eligibility="SENDABLE",
        created_at=datetime.utcnow(),
    )
    lead_b = Lead(
        id=uuid4(),
        org_id=user_b.id,
        first_name="Bob",
        last_name="Two",
        full_name="Bob Two",
        email="shared@prospect.example",
        send_eligibility="SENDABLE",
        created_at=datetime.utcnow(),
    )
    db.add_all([mailbox_a, lead_a, lead_b])
    db.commit()

    def _override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_current_user] = lambda: user_a

    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "db": db,
                "SessionLocal": TestingSession,
                "user_a": user_a,
                "user_b": user_b,
                "lead_a": lead_a,
                "lead_b": lead_b,
            }
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_activation_blocker_warning_ack_and_idempotent_repeat(b3_api_env) -> None:
    client = b3_api_env["client"]
    db = b3_api_env["db"]
    lead_a = b3_api_env["lead_a"]

    # Create guided campaign -> has Step 1, 0 enrolled leads -> blocker
    g_resp = client.post(
        "/api/onboarding/guided-campaigns",
        json={"name": "Parity Campaign", "offering": "CRM", "objective": "demo", "target_audience": "VP Sales"},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert g_resp.status_code == 200
    guided_id = g_resp.json()["id"]
    campaign_id = g_resp.json()["campaign_id"]

    # Blocker prevents normal and guided activation
    assert client.post(f"/api/{campaign_id}/activate", json={"acknowledge_warnings": True}).status_code == 409
    assert client.post(
        f"/api/onboarding/guided-campaigns/{guided_id}/launch",
        json={"confirm": True, "acknowledge_warnings": True},
    ).status_code == 409

    # Enroll lead_a -> no blockers, but warnings exist (no sending history / unsubscribe)
    assert client.post(f"/api/{campaign_id}/enqueue", json={"lead_ids": [str(lead_a.id)]}).status_code == 200

    # Without acknowledge_warnings=True, both normal and guided activation return 409
    assert client.post(f"/api/{campaign_id}/activate", json={"acknowledge_warnings": False}).status_code == 409
    assert client.post(
        f"/api/onboarding/guided-campaigns/{guided_id}/launch",
        json={"confirm": True, "acknowledge_warnings": False},
    ).status_code == 409

    # With acknowledge_warnings=True, activation succeeds
    act1 = client.post(f"/api/{campaign_id}/activate", json={"acknowledge_warnings": True})
    assert act1.status_code == 200
    assert act1.json()["already_active"] is False

    # Simulate delayed follow-up schedule on CampaignLead
    cl = db.query(CampaignLead).filter(CampaignLead.campaign_id == UUID(campaign_id)).one()
    future_run = datetime.utcnow() + timedelta(days=3)
    cl.next_run_at = future_run
    cl.status = CampaignLeadStatus.IN_PROGRESS.value
    db.commit()

    # Repeated activation is idempotent and does NOT reset next_run_at
    act2 = client.post(f"/api/{campaign_id}/activate", json={"acknowledge_warnings": True})
    assert act2.status_code == 200
    assert act2.json()["already_active"] is True
    db.refresh(cl)
    assert abs((cl.next_run_at - future_run).total_seconds()) < 2


def test_cross_tenant_reply_matching_isolation(b3_api_env, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.workers.tasks as tasks_mod

    db = b3_api_env["db"]
    user_a = b3_api_env["user_a"]
    user_b = b3_api_env["user_b"]
    lead_a = b3_api_env["lead_a"]
    lead_b = b3_api_env["lead_b"]

    monkeypatch.setattr(tasks_mod, "SessionLocal", b3_api_env["SessionLocal"])

    camp_b = Campaign(
        id=uuid4(),
        user_id=user_b.id,
        name="Tenant B Campaign",
        status=CampaignStatus.ACTIVE,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db.add(camp_b)
    db.flush()

    cl_b = CampaignLead(
        id=uuid4(),
        campaign_id=camp_b.id,
        lead_id=lead_b.id,
        status=CampaignLeadStatus.IN_PROGRESS.value,
        created_at=datetime.utcnow() - timedelta(hours=2),
    )
    # Tenant A receives a reply from the same email address -> must NOT stop Tenant B's campaign
    event_a = InboundEvent(
        id=uuid4(),
        org_id=user_a.id,
        provider="sendgrid",
        event_type="reply",
        parsed_from=lead_a.email,
        provider_payload={},
        created_at=datetime.utcnow() - timedelta(minutes=10),
    )
    db.add_all([cl_b, event_a])
    db.commit()

    res1 = tasks_mod.check_campaign_replies_task(str(camp_b.id))
    assert res1["stopped_leads"] == 0
    db.refresh(cl_b)
    assert cl_b.status == CampaignLeadStatus.IN_PROGRESS.value

    # Now Tenant B receives its own reply -> MUST stop Tenant B's campaign lead
    event_b = InboundEvent(
        id=uuid4(),
        org_id=user_b.id,
        provider="sendgrid",
        event_type="reply",
        parsed_from=lead_b.email,
        provider_payload={},
        created_at=datetime.utcnow() - timedelta(minutes=5),
    )
    db.add(event_b)
    db.commit()

    res2 = tasks_mod.check_campaign_replies_task(str(camp_b.id))
    assert res2["stopped_leads"] == 1
    db.refresh(cl_b)
    assert cl_b.status == "stopped"
    assert cl_b.stop_reason == "replied"
