"""Tenant isolation / IDOR tests using an isolated in-memory SQLite DB (never leadgen_db)."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.database import get_db
from app.models.company import Company
from app.models.contact_email import ContactEmail
from app.models.lead import Lead
from app.models.lead_score import LeadScore
from app.models.lead_tag import LeadTag
from app.models.email_warmup_domain import EmailWarmupDomain
from app.models.org_quota import OrgQuota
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
def idor_env():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    for tbl in (
        User.__table__,
        Company.__table__,
        Lead.__table__,
        ContactEmail.__table__,
        LeadScore.__table__,
        LeadTag.__table__,
        EmailWarmupDomain.__table__,
        OrgQuota.__table__,
    ):
        tbl.create(bind=engine)

    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()

    user_a = User(
        id=uuid4(),
        email="usera@example.com",
        hashed_password="x",
        full_name="User A",
        created_at=datetime.utcnow(),
    )
    user_b = User(
        id=uuid4(),
        email="userb@example.com",
        hashed_password="x",
        full_name="User B",
        created_at=datetime.utcnow(),
    )
    shared_company = Company(
        id=uuid4(),
        name="Shared Corp",
        domain="shared.example",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    b_only_company = Company(
        id=uuid4(),
        name="Private B Corp",
        domain="privateb.example",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    lead_a = Lead(
        id=uuid4(),
        org_id=user_a.id,
        first_name="Alice",
        last_name="One",
        full_name="Alice One",
        email="alice@shared.example",
        company_id=shared_company.id,
        linkedin_url="https://linkedin.com/in/alice",
        research_notes="existing notes",
        created_at=datetime.utcnow(),
    )
    lead_b = Lead(
        id=uuid4(),
        org_id=user_b.id,
        first_name="Bob",
        last_name="Two",
        full_name="Bob Two",
        email="bob@shared.example",
        company_id=shared_company.id,
        linkedin_url="https://linkedin.com/in/bob",
        research_notes=None,
        created_at=datetime.utcnow(),
    )
    lead_b_private = Lead(
        id=uuid4(),
        org_id=user_b.id,
        first_name="Bob",
        last_name="Private",
        full_name="Bob Private",
        email="bob@privateb.example",
        company_id=b_only_company.id,
        created_at=datetime.utcnow(),
    )
    tag_b = LeadTag(id=uuid4(), lead_id=lead_b.id, tag="vip-b", created_at=datetime.utcnow())

    db.add_all([user_a, user_b, shared_company, b_only_company])
    db.flush()
    db.add_all([lead_a, lead_b, lead_b_private])
    db.flush()
    db.add(tag_b)
    db.commit()

    import app.routes.email_ai as email_ai_route
    monkeypatch_orig = (
        email_ai_route.reserve_ai_generation_quota,
        email_ai_route.commit_ai_generation_quota,
        email_ai_route.release_ai_generation_quota,
    )
    email_ai_route.reserve_ai_generation_quota = lambda *_a, **_kw: None
    email_ai_route.commit_ai_generation_quota = lambda *_a, **_kw: None
    email_ai_route.release_ai_generation_quota = lambda *_a, **_kw: None

    active_user = {"current": user_a}

    def _override_get_db():
        try:
            yield db
        finally:
            pass

    def _override_get_current_user():
        return active_user["current"]

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_current_user] = _override_get_current_user

    try:
        with TestClient(app) as client:
            yield {
                "client": client,
                "db": db,
                "user_a": user_a,
                "user_b": user_b,
                "active_user": active_user,
                "shared_company": shared_company,
                "b_only_company": b_only_company,
                "lead_a": lead_a,
                "lead_b": lead_b,
                "lead_b_private": lead_b_private,
            }
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_cross_tenant_lead_read_update_delete_blocked(idor_env) -> None:
    client = idor_env["client"]
    lead_b = idor_env["lead_b"]

    assert client.get(f"/leads/{lead_b.id}").status_code == 404
    assert client.put(f"/leads/{lead_b.id}", json={"first_name": "Hacked"}).status_code == 404
    assert client.delete(f"/leads/{lead_b.id}").status_code == 404

    refreshed = idor_env["db"].query(Lead).filter(Lead.id == lead_b.id).one()
    assert refreshed.first_name == "Bob"

    # Valid same-tenant list, read, and update work and exclude foreign leads
    list_resp = client.get("/leads")
    assert list_resp.status_code == 200
    returned_ids = {item["id"] for item in list_resp.json()["leads"]}
    assert str(idor_env["lead_a"].id) in returned_ids
    assert str(lead_b.id) not in returned_ids
    assert client.get(f"/leads/{idor_env['lead_a'].id}").status_code == 200
    assert (
        client.put(f"/leads/{idor_env['lead_a'].id}", json={"first_name": "AliceUpdated"}).status_code
        == 200
    )


def test_generate_email_for_foreign_lead_blocked_without_mutation(
    idor_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.routes.email_ai as email_ai_route

    mock_research = AsyncMock(return_value=(None, "none"))
    mock_generate = AsyncMock(
        return_value=SimpleNamespace(
            subject="Subject",
            body="Body",
            email_angle=None,
            word_count=2,
            selected_subject="Subject",
            alternative_subjects=[],
            quality_report=None,
        )
    )
    monkeypatch.setattr(email_ai_route, "enforce_rate_limit", lambda *_a, **_kw: None)
    monkeypatch.setattr(email_ai_route, "research_lead_with_status", mock_research)
    monkeypatch.setattr(email_ai_route, "generate_email", mock_generate)

    client = idor_env["client"]
    lead_a = idor_env["lead_a"]
    lead_b = idor_env["lead_b"]

    resp = client.post(
        "/api/generate-email",
        json={"lead_id": str(lead_b.id), "tone": "professional"},
    )
    assert resp.status_code == 404
    mock_research.assert_not_called()
    mock_generate.assert_not_called()

    ok_resp = client.post(
        "/api/generate-email",
        json={"lead_id": str(lead_a.id), "tone": "professional"},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["subject"] == "Subject"


def test_verification_and_bulk_verification_reject_foreign_leads_without_enqueueing(
    idor_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.routes.verification as ver_route

    single_delay = MagicMock(return_value=SimpleNamespace(id="task-1"))
    bulk_delay = MagicMock(return_value=SimpleNamespace(id="task-2"))
    monkeypatch.setattr(ver_route.verify_lead_task, "delay", single_delay)
    monkeypatch.setattr(ver_route.bulk_verify_leads_task, "delay", bulk_delay)

    client = idor_env["client"]
    lead_a = idor_env["lead_a"]
    lead_b = idor_env["lead_b"]

    assert client.post(f"/api/leads/{lead_b.id}/verify").status_code == 404
    assert client.get(f"/api/leads/{lead_b.id}/verification").status_code == 404
    single_delay.assert_not_called()

    # Pure-foreign and mixed owned + foreign IDs in bulk-verify must fail closed without enqueueing
    pure_foreign = client.post(
        "/api/leads/bulk-verify",
        json={"lead_ids": [str(lead_b.id)]},
    )
    assert pure_foreign.status_code == 404
    mixed = client.post(
        "/api/leads/bulk-verify",
        json={"lead_ids": [str(lead_a.id), str(lead_b.id)]},
    )
    assert mixed.status_code == 404
    bulk_delay.assert_not_called()

    # Valid same-tenant verification succeeds
    assert client.post(f"/api/leads/{lead_a.id}/verify").status_code == 200
    assert client.get(f"/api/leads/{lead_a.id}/verification").status_code == 200
    assert client.post("/api/leads/bulk-verify", json={"lead_ids": [str(lead_a.id)]}).status_code == 200
    assert single_delay.call_count == 1
    assert bulk_delay.call_count == 1


def test_enrichment_and_tag_operations_block_foreign_leads(
    idor_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.routes.leads as leads_route

    enrich_delay = MagicMock(return_value=SimpleNamespace(id="enrich-1"))
    monkeypatch.setattr(leads_route.enrich_lead_task, "delay", enrich_delay)

    client = idor_env["client"]
    lead_a = idor_env["lead_a"]
    lead_b = idor_env["lead_b"]

    assert client.post(f"/leads/{lead_b.id}/enrich").status_code == 404
    enrich_delay.assert_not_called()

    assert (
        client.post(
            f"/leads/{lead_b.id}/linkedin-enrich",
            params={"linkedin_url": "https://linkedin.com/in/bob"},
        ).status_code
        == 404
    )
    assert client.post(f"/leads/{lead_b.id}/tags", params={"tag": "hacked"}).status_code == 404
    assert client.delete(f"/leads/{lead_b.id}/tags/vip-b").status_code == 404
    assert client.get(f"/leads/{lead_b.id}/tags").status_code == 404

    # Mixed bulk tag must fail closed without mutating lead_a or lead_b
    bulk_resp = client.post(
        "/leads/bulk/tags",
        json={"lead_ids": [str(lead_a.id), str(lead_b.id)], "tags": ["shared-tag"]},
    )
    assert bulk_resp.status_code == 404, bulk_resp.text
    assert idor_env["db"].query(LeadTag).filter(LeadTag.lead_id == lead_a.id).count() == 0
    assert idor_env["db"].query(LeadTag).filter(LeadTag.lead_id == lead_b.id).count() == 1

    # Valid same-tenant enrichment & tag operations succeed
    assert client.post(f"/leads/{lead_a.id}/enrich").status_code == 202
    assert client.post(f"/leads/{lead_a.id}/tags", params={"tag": "hot"}).status_code == 201
    assert client.get(f"/leads/{lead_a.id}/tags").json()["tags"] == ["hot"]
    assert client.delete(f"/leads/{lead_a.id}/tags/hot").status_code == 200
    assert (
        client.post(
            "/leads/bulk/tags",
            json={"lead_ids": [str(lead_a.id)], "tags": ["bulk-owned"]},
        ).status_code
        == 202
    )
    assert "bulk-owned" in client.get(f"/leads/{lead_a.id}/tags").json()["tags"]
    # Verify foreign lead_b was never mutated
    refreshed_b = idor_env["db"].query(Lead).filter(Lead.id == lead_b.id).one()
    assert refreshed_b.job_title is None
    assert (
        idor_env["db"].query(LeadTag).filter(LeadTag.lead_id == lead_b.id, LeadTag.tag == "vip-b").count()
        == 1
    )


def test_contact_and_company_isolation(idor_env) -> None:
    client = idor_env["client"]
    lead_a = idor_env["lead_a"]
    lead_b = idor_env["lead_b"]
    shared_company = idor_env["shared_company"]
    b_only_company = idor_env["b_only_company"]

    assert client.get(f"/api/contacts/{lead_b.id}").status_code == 404
    assert client.get(f"/api/contacts/{lead_a.id}").status_code == 200

    # Company with no owned leads is inaccessible
    assert client.get(f"/api/companies/{b_only_company.id}").status_code == 404
    assert client.get(f"/api/companies/{b_only_company.id}/contacts").json() == []

    # Shared company is accessible, but contacts are filtered strictly to current_user
    assert client.get(f"/api/companies/{shared_company.id}").status_code == 200
    contacts = client.get(f"/api/companies/{shared_company.id}/contacts").json()
    assert [c["id"] for c in contacts] == [str(lead_a.id)]


def test_forged_warmup_domain_org_id_is_rejected(idor_env) -> None:
    client = idor_env["client"]
    user_a = idor_env["user_a"]
    user_b = idor_env["user_b"]

    forged = client.post(
        "/api/deliverability/warmup-domains",
        json={"domain": "forged.example", "org_id": str(user_b.id)},
    )
    assert forged.status_code == 403
    assert idor_env["db"].query(EmailWarmupDomain).count() == 0

    valid = client.post(
        "/api/deliverability/warmup-domains",
        json={"domain": "legit.example"},
    )
    assert valid.status_code == 200
    assert UUID(valid.json()["org_id"]) == user_a.id

    explicit_own = client.post(
        "/api/deliverability/warmup-domains",
        json={"domain": "explicit-own.example", "org_id": str(user_a.id)},
    )
    assert explicit_own.status_code == 200
    assert UUID(explicit_own.json()["org_id"]) == user_a.id


def test_missing_or_invalid_tenant_identity_rejected(idor_env) -> None:
    client = idor_env["client"]
    lead_a = idor_env["lead_a"]
    shared_company = idor_env["shared_company"]

    saved_override = app.dependency_overrides.pop(get_current_user, None)
    try:
        assert client.get(f"/leads/{lead_a.id}").status_code in (401, 403)
        assert client.post("/api/generate-email", json={"lead_id": str(lead_a.id)}).status_code in (401, 403)
        assert client.post(f"/api/leads/{lead_a.id}/verify").status_code in (401, 403)
        assert client.get(f"/api/contacts/{lead_a.id}").status_code in (401, 403)
        assert client.get(f"/api/companies/{shared_company.id}").status_code in (401, 403)
        assert (
            client.post(
                "/api/deliverability/warmup-domains",
                json={"domain": "unauth.example"},
            ).status_code
            in (401, 403)
        )
        assert idor_env["db"].query(EmailWarmupDomain).count() == 0
    finally:
        if saved_override is not None:
            app.dependency_overrides[get_current_user] = saved_override
