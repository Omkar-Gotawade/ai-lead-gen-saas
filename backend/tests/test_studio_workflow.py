"""End-to-end Unified Campaign Studio backend contract tests (isolated SQLite, no emails sent)."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.database import Base, get_db
from app.models.lead import Lead
from app.models.sending_log import SendingLog
from app.models.user import User
from app.services.auth import get_current_user
from main import app


@compiles(PG_UUID, "sqlite")
def _compile_pg_uuid_sqlite(_element, _compiler, **_kw) -> str:
    return "CHAR(36)"


@compiles(JSONB, "sqlite")
def _compile_pg_jsonb_sqlite(_element, _compiler, **_kw) -> str:
    return "JSON"


@pytest.fixture
def studio_env(monkeypatch: pytest.MonkeyPatch):
    from uuid import UUID
    from app.config import settings

    monkeypatch.setattr(settings, "ONBOARDING_ENABLED", True)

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

    user_a = User(
        id=uuid4(),
        email="studio_a@example.com",
        hashed_password="x",
        full_name="Studio A",
        created_at=datetime.utcnow(),
    )
    user_b = User(
        id=uuid4(),
        email="studio_b@example.com",
        hashed_password="x",
        full_name="Studio B",
        created_at=datetime.utcnow(),
    )
    lead_a_sendable = Lead(
        id=uuid4(),
        org_id=user_a.id,
        first_name="Alice",
        last_name="Studio",
        full_name="Alice Studio",
        email="alice@studio.example",
        company="StudioCo",
        send_eligibility="SENDABLE",
        created_at=datetime.utcnow(),
    )
    lead_b_foreign = Lead(
        id=uuid4(),
        org_id=user_b.id,
        first_name="Bob",
        last_name="Foreign",
        full_name="Bob Foreign",
        email="bob@foreign.example",
        company="ForeignCo",
        send_eligibility="SENDABLE",
        created_at=datetime.utcnow(),
    )
    db.add_all([user_a, user_b])
    db.flush()
    db.add_all([lead_a_sendable, lead_b_foreign])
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
                "user_a": user_a,
                "lead_a": lead_a_sendable,
                "lead_b": lead_b_foreign,
            }
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_unified_studio_end_to_end_persistence_and_safety(
    studio_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.routes.email_ai as email_ai_route
    import app.routes.verification as ver_route

    bulk_delay = MagicMock(return_value=SimpleNamespace(id="ver-job-1"))
    monkeypatch.setattr(ver_route.bulk_verify_leads_task, "delay", bulk_delay)
    monkeypatch.setattr(email_ai_route, "enforce_rate_limit", lambda *_a, **_kw: None)
    monkeypatch.setattr(email_ai_route, "research_lead_with_status", AsyncMock(return_value=(None, "none")))
    monkeypatch.setattr(email_ai_route, "generate_email", AsyncMock(side_effect=ValueError("429 quota exceeded")))

    client = studio_env["client"]
    db = studio_env["db"]
    lead_a = studio_env["lead_a"]
    lead_b = studio_env["lead_b"]

    # 1. Idempotent guided campaign creation
    idem = str(uuid4())
    payload = {
        "name": "Studio Alpha",
        "offering": "B2B outbound platform",
        "objective": "book intro calls",
        "target_audience": "VP Sales at SaaS",
        "requested_lead_quantity": 25,
    }
    first = client.post("/api/onboarding/guided-campaigns", json=payload, headers={"Idempotency-Key": idem})
    second = client.post("/api/onboarding/guided-campaigns", json=payload, headers={"Idempotency-Key": idem})
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    guided_id = first.json()["id"]
    campaign_id = first.json()["campaign_id"]

    # 2. Resume & CSV partial import (1 valid, 1 invalid email)
    patch_resp = client.patch(
        f"/api/onboarding/guided-campaigns/{guided_id}",
        json={"stage": "discovery", "payload": {"studio_step": 2}},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["stage"] == "discovery"

    csv_resp = client.post(
        "/leads/upload_csv",
        files={
            "file": (
                "leads.csv",
                b"email,first_name,last_name,company\ncsv@studio.example,Csv,User,CsvCo\n,Missing,Email,EmptyCo\nalice@studio.example,Alice,Dup,DupCo\n",
                "text/csv",
            )
        },
    )
    assert csv_resp.status_code == 201
    assert csv_resp.json()["added"] == 1
    assert csv_resp.json()["skipped"] == 1
    assert csv_resp.json()["duplicates"] == 1

    # 3. Bulk verification & enrollment (tenant-isolated, duplicate-safe)
    assert client.post("/api/leads/bulk-verify", json={"lead_ids": [str(lead_a.id)]}).status_code == 200
    assert bulk_delay.call_count == 1
    assert client.post(f"/api/{campaign_id}/enqueue", json={"lead_ids": [str(lead_b.id)]}).status_code == 400

    enq1 = client.post(f"/api/{campaign_id}/enqueue", json={"lead_ids": [str(lead_a.id)]})
    enq2 = client.post(f"/api/{campaign_id}/enqueue", json={"lead_ids": [str(lead_a.id)]})
    assert enq1.status_code == 200 and enq1.json()["enqueued_count"] == 1
    assert enq2.status_code == 200 and enq2.json()["skipped_count"] == 1

    # 4. AI generation fallback + persistent sequence steps reload
    ai_resp = client.post(
        "/api/generate-email",
        json={"lead_id": str(lead_a.id), "tone": "professional", "goal": "book intro calls"},
    )
    assert ai_resp.status_code == 200
    assert ai_resp.json()["subject"]

    steps_before = client.get(f"/api/campaigns/{campaign_id}/steps").json()
    assert len(steps_before) == 1
    step1_id = steps_before[0]["id"]

    upd = client.put(
        f"/api/sequence-steps/{step1_id}",
        json={
            "step_index": 1,
            "delay_days": 0,
            "subject_template": "Hello {{company}}",
            "body_template": "Hi {{first_name}}, quick note.",
            "stop_on_reply": True,
        },
    )
    assert upd.status_code == 200

    followup = client.post(
        f"/api/campaigns/{campaign_id}/steps",
        json={
            "step_index": 2,
            "delay_days": 3,
            "subject_template": "Re: Hello {{company}}",
            "body_template": "Following up {{first_name}}.",
            "stop_on_reply": True,
        },
    )
    assert followup.status_code == 200

    reloaded_steps = client.get(f"/api/campaigns/{campaign_id}/steps").json()
    assert [s["step_index"] for s in reloaded_steps] == [1, 2]
    assert reloaded_steps[0]["subject_template"] == "Hello {{company}}"
    assert reloaded_steps[1]["delay_days"] == 3

    # 5. Preflight reached with campaign still DRAFT and zero emails sent
    preflight = client.get(f"/api/campaigns/{campaign_id}/preflight")
    assert preflight.status_code == 200
    assert "findings" in preflight.json()
    camp = client.get(f"/api/campaigns/{campaign_id}").json()
    assert camp["status"].upper() == "DRAFT"
    assert db.query(SendingLog).count() == 0
