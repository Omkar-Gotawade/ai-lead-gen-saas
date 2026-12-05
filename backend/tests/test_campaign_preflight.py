import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.models.campaign import CampaignStatus
from app.models.campaign_lead import CampaignLead
from app.routes import campaigns as campaign_routes
from app.schemas.campaign import CampaignResponse, CampaignUpdate
from app.services.campaign_preflight import evaluate_campaign_preflight
from app.workers.campaign_worker import render_template_with_sender


def _step(
    index=1,
    subject="A useful idea",
    body="Hi {{first_name}}, I noticed {{company}} is growing. Open to a short chat?",
    ai=False,
    product_description=None,
):
    return SimpleNamespace(
        step_index=index,
        subject_template=subject,
        body_template=body,
        use_ai_generation=ai,
        product_description=product_description,
        delay_days=0,
    )


def _lead(email="prospect@example.com", eligibility="SENDABLE", dnc=False, bounced_at=None, bounce_reason=None):
    return SimpleNamespace(
        id=uuid4(),
        email=email,
        send_eligibility=eligibility,
        do_not_contact=dnc,
        is_do_not_contact=False,
        bounced_at=bounced_at,
        bounce_reason=bounce_reason,
    )


def _campaign_lead(status="pending"):
    return SimpleNamespace(status=status)


def _evaluate(**overrides):
    values = {
        "campaign_id": uuid4(),
        "steps": [_step()],
        "enrolled_leads": [(_campaign_lead(), _lead())],
        "has_mailbox": True,
        "sending_behavior": {"bounce_rate": 0.0, "spam_rate": 0.0, "total_sent": 5},
        "sent_today": 0,
        "daily_limit": 30,
    }
    values.update(overrides)
    return evaluate_campaign_preflight(**values)


def test_preflight_ready_with_advisory_warning():
    result = _evaluate(sending_behavior={"bounce_rate": 0.0, "spam_rate": 0.0, "total_sent": 0})

    assert result["ready"] is True
    assert result["blocker_count"] == 0
    assert result["warning_count"] == 1
    assert result["sendable_count"] == 1


def test_preflight_blocks_missing_setup_and_unsafe_audience():
    result = _evaluate(
        steps=[],
        enrolled_leads=[(_campaign_lead(), _lead(eligibility="VERIFY_REQUIRED", dnc=True))],
        has_mailbox=False,
    )

    assert result["ready"] is False
    assert result["blocker_count"] == 3
    assert {finding["check"] for finding in result["findings"] if finding["severity"] == "blocker"} == {
        "sequence",
        "audience_eligibility",
        "mailbox",
    }


def test_preflight_blocks_behavior_above_worker_safety_threshold():
    result = _evaluate(
        sending_behavior={"bounce_rate": 0.021, "spam_rate": 0.0, "total_sent": 100}
    )

    assert result["ready"] is False
    assert any(finding["check"] == "deliverability" and finding["severity"] == "blocker" for finding in result["findings"])


def test_preflight_reports_partial_audience_as_warning():
    result = _evaluate(
        enrolled_leads=[
            (_campaign_lead(), _lead()),
            (_campaign_lead(), _lead("blocked@example.com", eligibility="REJECTED")),
        ]
    )

    audience = next(finding for finding in result["findings"] if finding["check"] == "audience_eligibility")
    assert result["ready"] is True
    assert result["sendable_count"] == 1
    assert audience["severity"] == "warning"


def test_preflight_uses_latest_lead_score_eligibility():
    lead = _lead()
    result = _evaluate(
        enrolled_leads=[(_campaign_lead(), lead)],
        lead_score_eligibilities={lead.id: "REJECTED"},
    )

    audience = next(finding for finding in result["findings"] if finding["check"] == "audience_eligibility")
    assert result["ready"] is False
    assert result["sendable_count"] == 0
    assert audience["severity"] == "blocker"


def test_campaign_response_includes_sequence_step_count():
    now = datetime.now(timezone.utc)
    campaign = SimpleNamespace(
        id=uuid4(),
        user_id=uuid4(),
        name="Starter",
        description=None,
        status="draft",
        steps_count=2,
        created_at=now,
        updated_at=now,
    )

    response = CampaignResponse.model_validate(campaign)

    assert response.steps_count == 2


def test_preflight_blocks_unsupported_template_variables():
    result = _evaluate(steps=[_step(body="Hello {{first_name}}, reference {{custom_field}}.")])

    finding = next(finding for finding in result["findings"] if finding["check"] == "template_variables")
    assert finding["severity"] == "blocker"
    assert "{{custom_field}}" in finding["message"]


def test_worker_renders_all_advertised_template_variables():
    lead = SimpleNamespace(
        first_name="Sam",
        last_name="Lee",
        company="Northwind",
        title="Director",
        email="sam@example.com",
        phone=None,
        contact_phone="555-0100",
    )

    rendered = render_template_with_sender(
        "Hi {{ first_name }} {{last_name}} at {{company}} ({{title}}), {{email}}, {{phone}}, {{sender_name}}",
        lead,
        "Alex",
    )

    assert rendered == "Hi Sam Lee at Northwind (Director), sam@example.com, 555-0100, Alex"


def test_activation_route_rejects_critical_preflight_blockers(monkeypatch):
    campaign = SimpleNamespace(status=CampaignStatus.DRAFT)

    class Query:
        def filter(self, *args):
            return self

        def first(self):
            return campaign

    class Database:
        def query(self, model):
            return Query()

        def commit(self):
            raise AssertionError("Campaign must not be activated when blockers exist")

    monkeypatch.setattr(
        campaign_routes,
        "_campaign_preflight",
        lambda *_: {
            "findings": [{"severity": "blocker", "message": "Connect a mailbox"}],
        },
    )

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(campaign_routes.activate_campaign(str(uuid4()), SimpleNamespace(id=uuid4()), Database()))

    assert exc_info.value.status_code == 409
    assert campaign.status == CampaignStatus.DRAFT


def test_campaign_update_cannot_bypass_preflight(monkeypatch):
    campaign = SimpleNamespace(status=CampaignStatus.DRAFT)

    class Query:
        def filter(self, *args):
            return self

        def first(self):
            return campaign

    class Database:
        def query(self, model):
            return Query()

        def commit(self):
            raise AssertionError("Campaign must not be activated when blockers exist")

    monkeypatch.setattr(
        campaign_routes,
        "_campaign_preflight",
        lambda *_: {"findings": [{"severity": "blocker", "message": "Connect a mailbox"}]},
    )

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(campaign_routes.update_campaign(
            uuid4(),
            CampaignUpdate(status="active"),
            SimpleNamespace(id=uuid4()),
            Database(),
        ))

    assert exc_info.value.status_code == 409
    assert campaign.status == CampaignStatus.DRAFT


def test_campaign_update_allows_advisory_preflight_warnings(monkeypatch):
    campaign = SimpleNamespace(status=CampaignStatus.DRAFT)

    class Query:
        def filter(self, *args):
            return self

        def first(self):
            return campaign

    class Database:
        committed = False

        def query(self, model):
            return Query()

        def commit(self):
            self.committed = True

        def refresh(self, instance):
            pass

    database = Database()
    monkeypatch.setattr(
        campaign_routes,
        "_campaign_preflight",
        lambda *_: {"findings": [{"severity": "warning", "message": "Daily limit reached"}]},
    )

    result = asyncio.run(campaign_routes.update_campaign(
        uuid4(),
        CampaignUpdate(status="active"),
        SimpleNamespace(id=uuid4()),
        database,
    ))

    assert result is campaign
    assert campaign.status == CampaignStatus.ACTIVE
    assert database.committed
