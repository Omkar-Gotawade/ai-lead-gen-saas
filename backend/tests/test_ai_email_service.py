"""Unit tests for AI email generation, factuality enforcement, and bounded rewrite pipeline."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.config import settings
from app.services import ai_email_service


def _make_lead(**overrides):
    defaults = {
        "id": uuid4(),
        "first_name": "Alice",
        "last_name": "Chen",
        "full_name": "Alice Chen",
        "email": "alice@acmecorp.com",
        "company": "AcmeCorp",
        "title": "VP Sales",
        "job_title": "VP Sales",
        "industry": "B2B SaaS",
        "company_size": "51-200",
        "location": "",
        "seniority": "VP",
        "linkedin_url": None,
        "linkedin_headline": None,
        "research_notes": "AcmeCorp launched a new partner portal in Q1.",
        "enriched_data": None,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _subject_json():
    return json.dumps([
        {"subject": "partner portal question", "curiosity_score": 9, "human_score": 9, "reason": "direct"},
        {"subject": "quick question", "curiosity_score": 7, "human_score": 8, "reason": "short"},
        {"subject": "idea for acmecorp", "curiosity_score": 8, "human_score": 8, "reason": "relevant"},
        {"subject": "outbound workflow", "curiosity_score": 6, "human_score": 7, "reason": "clear"},
        {"subject": "quick thought", "curiosity_score": 7, "human_score": 7, "reason": "casual"},
    ])


def _qc_json(
    *,
    human_score: int = 90,
    personalization_score: int = 80,
    spam_risk: int = 10,
    sounds_ai_generated: bool = False,
    factuality_passed: bool = True,
    unsupported_claims: list[str] | None = None,
    email_angle: str = "curiosity",
    needs_rewrite: bool = False,
    rewrite_reason: str = "",
) -> str:
    return json.dumps({
        "human_score": human_score,
        "personalization_score": personalization_score,
        "spam_risk": spam_risk,
        "sounds_ai_generated": sounds_ai_generated,
        "factuality_passed": factuality_passed,
        "unsupported_claims": unsupported_claims or [],
        "email_angle": email_angle,
        "needs_rewrite": needs_rewrite,
        "rewrite_reason": rewrite_reason,
    })


GOOD_BODY = (
    "Hi Alice,\n\n"
    "Saw AcmeCorp launched a new partner portal in Q1.\n\n"
    "Managing outbound across partner teams can get messy fast.\n\n"
    "We help B2B teams automate outbound sequences with verified data.\n\n"
    "Worth a quick chat?\n\n"
    "Omkar"
)

UNGROUNDED_BODY = (
    "Hi Alice,\n\n"
    "Congrats on the Series B funding round and opening your new office in Berlin.\n\n"
    "We boost reply rates by 45% for SaaS teams.\n\n"
    "Worth a quick chat?\n\n"
    "Omkar"
)


@pytest.fixture(autouse=True)
def _set_openrouter_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "test-openrouter-key")


def test_initial_email_passes_all_checks_returns_ai_email_no_fallback(
    monkeypatch: pytest.MonkeyPatch,
):
    lead = _make_lead()
    calls: list[str] = []

    def fake_completion(prompt: str) -> str:
        calls.append(prompt)
        if "Subject Line Specialist" in prompt:
            return _subject_json()
        if "Quality Checker and Factuality Auditor" in prompt:
            return _qc_json()
        if "experienced SDR editor" in prompt:
            raise AssertionError("Rewrite agent should not be called when initial email passes")
        return GOOD_BODY

    monkeypatch.setattr(ai_email_service, "_request_openrouter_completion", fake_completion)

    result = asyncio.run(
        ai_email_service.generate_email(
            lead=lead,
            sender_name="Omkar Kulkarni",
            product_description="automated outbound sequences with verified data",
        )
    )

    assert result.body == GOOD_BODY
    assert result.fallback_used is False
    assert result.review_required is False
    assert result.review_reasons == []
    assert result.unsupported_claims == []
    assert result.subject == "partner portal question"
    assert result.selected_subject == "partner portal question"
    assert result.alternative_subjects == [
        "idea for acmecorp",
        "quick question",
        "quick thought",
        "outbound workflow",
    ]
    assert result.email_angle == "curiosity"
    assert result.quality_report is not None
    assert result.quality_report["human_score"] == 90
    assert result.quality_report["factuality_passed"] is True
    assert len(calls) == 3  # Subject + Copywriter + Quality Checker


def test_initial_factuality_failure_first_rewrite_passes(
    monkeypatch: pytest.MonkeyPatch,
):
    lead = _make_lead()
    qc_calls = 0
    rewrite_calls = 0

    def fake_completion(prompt: str) -> str:
        nonlocal qc_calls, rewrite_calls
        if "Subject Line Specialist" in prompt:
            return _subject_json()
        if "Quality Checker and Factuality Auditor" in prompt:
            qc_calls += 1
            if qc_calls == 1:
                return _qc_json(
                    human_score=86,
                    factuality_passed=False,
                    unsupported_claims=["Series B funding round", "45% reply rate boost"],
                    needs_rewrite=True,
                    rewrite_reason="Contains unverified funding and metric claims",
                )
            return _qc_json(human_score=91, factuality_passed=True, unsupported_claims=[])
        if "experienced SDR editor" in prompt:
            rewrite_calls += 1
            assert "Series B funding round" in prompt
            assert "45% reply rate boost" in prompt
            return GOOD_BODY
        return UNGROUNDED_BODY

    monkeypatch.setattr(ai_email_service, "_request_openrouter_completion", fake_completion)

    result = asyncio.run(
        ai_email_service.generate_email(
            lead=lead,
            sender_name="Omkar Kulkarni",
            product_description="automated outbound sequences with verified data",
        )
    )

    assert rewrite_calls == 1
    assert qc_calls == 2
    assert result.body == GOOD_BODY
    assert result.fallback_used is False
    assert result.review_required is False
    assert result.review_reasons == []
    assert result.unsupported_claims == []


def test_first_rewrite_fails_second_rewrite_passes(
    monkeypatch: pytest.MonkeyPatch,
):
    lead = _make_lead()
    qc_calls = 0
    rewrite_calls = 0

    def fake_completion(prompt: str) -> str:
        nonlocal qc_calls, rewrite_calls
        if "Subject Line Specialist" in prompt:
            return _subject_json()
        if "Quality Checker and Factuality Auditor" in prompt:
            qc_calls += 1
            if qc_calls <= 2:
                return _qc_json(
                    human_score=78,
                    factuality_passed=False,
                    unsupported_claims=["Unverified metric claim"],
                    needs_rewrite=True,
                    rewrite_reason="Still contains unsupported claim",
                )
            return _qc_json(human_score=92, factuality_passed=True, unsupported_claims=[])
        if "experienced SDR editor" in prompt:
            rewrite_calls += 1
            if rewrite_calls == 1:
                return UNGROUNDED_BODY
            return GOOD_BODY
        return UNGROUNDED_BODY

    monkeypatch.setattr(ai_email_service, "_request_openrouter_completion", fake_completion)

    result = asyncio.run(
        ai_email_service.generate_email(
            lead=lead,
            sender_name="Omkar Kulkarni",
            product_description="automated outbound sequences with verified data",
        )
    )

    assert rewrite_calls == 2
    assert qc_calls == 3
    assert result.body == GOOD_BODY
    assert result.fallback_used is False
    assert result.review_required is False


def test_both_rewrites_fail_returns_deterministic_fallback_and_review_required(
    monkeypatch: pytest.MonkeyPatch,
):
    lead = _make_lead()
    rewrite_calls = 0

    def fake_completion(prompt: str) -> str:
        nonlocal rewrite_calls
        if "Subject Line Specialist" in prompt:
            return _subject_json()
        if "Quality Checker and Factuality Auditor" in prompt:
            return _qc_json(
                human_score=72,
                factuality_passed=False,
                unsupported_claims=["Invented Series B funding"],
                needs_rewrite=True,
                rewrite_reason="Unsupported funding claim",
            )
        if "experienced SDR editor" in prompt:
            rewrite_calls += 1
            return UNGROUNDED_BODY
        return UNGROUNDED_BODY

    monkeypatch.setattr(ai_email_service, "_request_openrouter_completion", fake_completion)

    result = asyncio.run(
        ai_email_service.generate_email(
            lead=lead,
            sender_name="Omkar Kulkarni",
            product_description="automated outbound sequences",
        )
    )

    assert rewrite_calls == 2  # Bounded: never exceeds 2 rewrite calls
    assert result.fallback_used is True
    assert result.review_required is True
    assert len(result.review_reasons) >= 1
    assert "2 rewrite attempts" in result.review_reasons[0]
    assert "Hi Alice," in result.body
    assert "AcmeCorp" in result.body
    assert result.subject == "partner portal question"
    assert len(result.alternative_subjects) == 4


def test_quality_checker_unavailable_triggers_safe_fallback_and_review(
    monkeypatch: pytest.MonkeyPatch,
):
    lead = _make_lead()

    def fake_completion(prompt: str) -> str:
        if "Subject Line Specialist" in prompt:
            return _subject_json()
        if "Quality Checker and Factuality Auditor" in prompt:
            raise ValueError("OpenRouter timeout")
        return GOOD_BODY

    monkeypatch.setattr(ai_email_service, "_request_openrouter_completion", fake_completion)

    result = asyncio.run(
        ai_email_service.generate_email(
            lead=lead,
            sender_name="Omkar Kulkarni",
            product_description="automated outbound sequences",
        )
    )

    assert result.fallback_used is True
    assert result.review_required is True
    assert any("Quality checker unavailable" in r for r in result.review_reasons)
    assert "Hi Alice," in result.body
    assert result.subject == "partner portal question"


def test_rewrite_api_failure_triggers_safe_fallback_and_review(
    monkeypatch: pytest.MonkeyPatch,
):
    lead = _make_lead()

    def fake_completion(prompt: str) -> str:
        if "Subject Line Specialist" in prompt:
            return _subject_json()
        if "Quality Checker and Factuality Auditor" in prompt:
            return _qc_json(
                human_score=70,
                factuality_passed=False,
                unsupported_claims=["Invented partnership"],
                needs_rewrite=True,
                rewrite_reason="Unsupported partnership claim",
            )
        if "experienced SDR editor" in prompt:
            raise ValueError("OpenRouter 503 during rewrite")
        return UNGROUNDED_BODY

    monkeypatch.setattr(ai_email_service, "_request_openrouter_completion", fake_completion)

    result = asyncio.run(
        ai_email_service.generate_email(
            lead=lead,
            sender_name="Omkar Kulkarni",
            product_description="automated outbound sequences",
        )
    )

    assert result.fallback_used is True
    assert result.review_required is True
    assert any("rewrite attempt 1 failed" in r.lower() for r in result.review_reasons)
    assert "Hi Alice," in result.body


def test_deterministic_factuality_cannot_be_overridden_by_llm_approval(
    monkeypatch: pytest.MonkeyPatch,
):
    lead = _make_lead(research_notes="")
    rewrite_calls = 0

    def fake_completion(prompt: str) -> str:
        nonlocal rewrite_calls
        if "Subject Line Specialist" in prompt:
            return _subject_json()
        if "Quality Checker and Factuality Auditor" in prompt:
            # LLM falsely claims factuality_passed=True and high scores!
            return _qc_json(
                human_score=95,
                personalization_score=90,
                spam_risk=5,
                sounds_ai_generated=False,
                factuality_passed=True,
                unsupported_claims=[],
                needs_rewrite=False,
            )
        if "experienced SDR editor" in prompt:
            rewrite_calls += 1
            return UNGROUNDED_BODY
        return UNGROUNDED_BODY

    monkeypatch.setattr(ai_email_service, "_request_openrouter_completion", fake_completion)

    result = asyncio.run(
        ai_email_service.generate_email(
            lead=lead,
            sender_name="Omkar Kulkarni",
            product_description="automated outbound sequences",
        )
    )

    # Deterministic check must reject UNGROUNDED_BODY even though LLM approved it
    assert rewrite_calls == 2
    assert result.fallback_used is True
    assert result.review_required is True
    assert len(result.unsupported_claims) > 0
    assert any("series b" in c.lower() or "45%" in c.lower() for c in result.unsupported_claims)


def test_max_two_rewrite_calls_enforced(
    monkeypatch: pytest.MonkeyPatch,
):
    lead = _make_lead()
    rewrite_spy = MagicMock(return_value=UNGROUNDED_BODY)

    monkeypatch.setattr(ai_email_service, "_run_subject_agent", lambda *_a, **_kw: ("subj", ["alt1"]))
    monkeypatch.setattr(ai_email_service, "_run_copywriter_agent", lambda *_a, **_kw: UNGROUNDED_BODY)
    monkeypatch.setattr(
        ai_email_service,
        "_run_quality_checker",
        lambda *_a, **_kw: {
            "human_score": 60,
            "personalization_score": 50,
            "spam_risk": 20,
            "sounds_ai_generated": False,
            "factuality_passed": False,
            "unsupported_claims": ["Invented Series B"],
            "email_angle": "curiosity",
            "needs_rewrite": True,
            "rewrite_reason": "Unsupported claim",
        },
    )
    monkeypatch.setattr(ai_email_service, "_run_rewrite_agent", rewrite_spy)

    result = asyncio.run(
        ai_email_service.generate_email(
            lead=lead,
            sender_name="Omkar Kulkarni",
            product_description="automated outbound sequences",
        )
    )

    assert rewrite_spy.call_count == 2
    assert result.fallback_used is True
    assert result.review_required is True
    assert result.subject == "subj"
    assert result.selected_subject == "subj"
    assert result.alternative_subjects == ["alt1"]


def test_generic_research_notes_do_not_authorize_recent_event_openers():
    lead = _make_lead(
        research_notes="AcmeCorp builds workflow software for mid-market operations teams."
    )
    body = (
        "Hi Alice,\n\n"
        "Saw your recent expansion and congrats on the momentum at AcmeCorp.\n\n"
        "We help teams automate outbound sequences.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert len(claims) >= 1
    assert any("unverified activity opener" in c.lower() or "expansion" in c.lower() for c in claims)


@pytest.mark.parametrize("raw_value", ["false", "true"])
def test_string_factuality_values_fail_closed_and_trigger_rewrite(
    raw_value: str,
    monkeypatch: pytest.MonkeyPatch,
):
    lead = _make_lead()
    qc_calls = 0
    rewrite_calls = 0

    def fake_completion(prompt: str) -> str:
        nonlocal qc_calls, rewrite_calls
        if "Subject Line Specialist" in prompt:
            return _subject_json()
        if "Quality Checker and Factuality Auditor" in prompt:
            qc_calls += 1
            if qc_calls == 1:
                return json.dumps({
                    "human_score": 92,
                    "personalization_score": 85,
                    "spam_risk": 5,
                    "sounds_ai_generated": False,
                    "factuality_passed": raw_value,
                    "unsupported_claims": [],
                    "email_angle": "curiosity",
                    "needs_rewrite": False,
                    "rewrite_reason": "",
                })
            return _qc_json(human_score=92, factuality_passed=True)
        if "experienced SDR editor" in prompt:
            rewrite_calls += 1
            return GOOD_BODY
        return GOOD_BODY

    monkeypatch.setattr(ai_email_service, "_request_openrouter_completion", fake_completion)

    result = asyncio.run(
        ai_email_service.generate_email(
            lead=lead,
            sender_name="Omkar Kulkarni",
            product_description="automated outbound sequences with verified data",
        )
    )

    assert rewrite_calls == 1
    assert qc_calls == 2
    assert result.fallback_used is False
    assert result.review_required is False


def test_missing_factuality_field_fails_closed_and_triggers_rewrite(
    monkeypatch: pytest.MonkeyPatch,
):
    lead = _make_lead()
    qc_calls = 0
    rewrite_calls = 0

    def fake_completion(prompt: str) -> str:
        nonlocal qc_calls, rewrite_calls
        if "Subject Line Specialist" in prompt:
            return _subject_json()
        if "Quality Checker and Factuality Auditor" in prompt:
            qc_calls += 1
            if qc_calls == 1:
                return json.dumps({
                    "human_score": 92,
                    "personalization_score": 85,
                    "spam_risk": 5,
                    "sounds_ai_generated": False,
                    "email_angle": "curiosity",
                })
            return _qc_json(human_score=92, factuality_passed=True)
        if "experienced SDR editor" in prompt:
            rewrite_calls += 1
            return GOOD_BODY
        return GOOD_BODY

    monkeypatch.setattr(ai_email_service, "_request_openrouter_completion", fake_completion)

    result = asyncio.run(
        ai_email_service.generate_email(
            lead=lead,
            sender_name="Omkar Kulkarni",
            product_description="automated outbound sequences with verified data",
        )
    )

    assert rewrite_calls == 1
    assert qc_calls == 2
    assert result.fallback_used is False


def test_personal_location_does_not_validate_company_headquarters():
    lead = _make_lead(
        location="Austin, TX",
        research_notes="AcmeCorp sells workflow software.",
    )
    body = (
        "Hi Alice,\n\n"
        "Since AcmeCorp is headquartered in Austin, TX, wanted to connect.\n\n"
        "We help teams automate outbound sequences.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified location/hq claim" in c.lower() for c in claims)


def test_fallback_empty_product_description_and_no_customer_relationship_claims():
    lead = _make_lead(first_name="Alice", company="AcmeCorp")

    neutral_body = ai_email_service._build_fallback_email_body(
        lead=lead,
        sender_name="Omkar Kulkarni",
        product_description="   ",
    )
    assert "Hi Alice," in neutral_body
    assert "AcmeCorp" in neutral_body
    assert "we work with teams at companies like" not in neutral_body.lower()
    assert "our product" not in neutral_body.lower()
    assert "Omkar" in neutral_body
    assert ai_email_service._check_deterministic_factuality(
        neutral_body, lead=lead, product_description=""
    ) == []

    with_offer_body = ai_email_service._build_fallback_email_body(
        lead=lead,
        sender_name="Omkar Kulkarni",
        product_description="outbound deliverability monitoring",
    )
    assert "outbound deliverability monitoring" in with_offer_body
    assert "we work with teams at companies like" not in with_offer_body.lower()
    assert ai_email_service._check_deterministic_factuality(
        with_offer_body, lead=lead, product_description="outbound deliverability monitoring"
    ) == []


def test_generic_keywords_in_research_notes_do_not_authorize_event_claims():
    lead = _make_lead(
        research_notes=(
            "AcmeCorp builds software for startup funding workflows, hiring managers, "
            "and product launch checklists. No recent funding or hiring announced."
        )
    )
    body = (
        "Hi Alice,\n\n"
        "Congrats on the recent funding and hiring push at AcmeCorp.\n\n"
        "We help teams automate outbound sequences.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("funding" in c.lower() for c in claims)
    assert any("hiring" in c.lower() for c in claims)
    assert any("unverified activity opener" in c.lower() for c in claims)


def test_unrelated_city_mention_fails_hq_but_explicit_hq_evidence_passes():
    lead_unrelated_city = _make_lead(
        location="Berlin",
        research_notes="Alice spoke at a conference in Berlin last fall.",
    )
    hq_body = (
        "Hi Alice,\n\n"
        "Since AcmeCorp is headquartered in Berlin, wanted to connect.\n\n"
        "We help teams automate outbound sequences.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims_unrelated = ai_email_service._check_deterministic_factuality(
        hq_body,
        lead=lead_unrelated_city,
        product_description="outbound automation",
        research_notes=lead_unrelated_city.research_notes,
    )
    assert any("unverified location/hq claim" in c.lower() for c in claims_unrelated)

    lead_explicit_hq = _make_lead(
        location="Austin, TX",
        research_notes="AcmeCorp is headquartered in Berlin.",
    )
    claims_verified = ai_email_service._check_deterministic_factuality(
        hq_body,
        lead=lead_explicit_hq,
        product_description="outbound automation",
        research_notes=lead_explicit_hq.research_notes,
    )
    assert claims_verified == []


@pytest.mark.parametrize(
    "override_payload",
    [
        {"sounds_ai_generated": "false"},
        {"sounds_ai_generated": "true"},
        {"needs_rewrite": "false"},
        {"needs_rewrite": "true"},
        {"omit_sounds_ai": True},
        {"omit_needs_rewrite": True},
    ],
)
def test_invalid_or_missing_quality_booleans_fail_closed_and_trigger_rewrite(
    override_payload: dict,
    monkeypatch: pytest.MonkeyPatch,
):
    lead = _make_lead()
    qc_calls = 0
    rewrite_calls = 0

    def fake_completion(prompt: str) -> str:
        nonlocal qc_calls, rewrite_calls
        if "Subject Line Specialist" in prompt:
            return _subject_json()
        if "Quality Checker and Factuality Auditor" in prompt:
            qc_calls += 1
            if qc_calls == 1:
                payload = {
                    "human_score": 92,
                    "personalization_score": 85,
                    "spam_risk": 5,
                    "sounds_ai_generated": False,
                    "factuality_passed": True,
                    "unsupported_claims": [],
                    "email_angle": "curiosity",
                    "needs_rewrite": False,
                    "rewrite_reason": "",
                }
                if override_payload.get("omit_sounds_ai"):
                    payload.pop("sounds_ai_generated")
                elif override_payload.get("omit_needs_rewrite"):
                    payload.pop("needs_rewrite")
                else:
                    payload.update(override_payload)
                return json.dumps(payload)
            return _qc_json(human_score=92, factuality_passed=True)
        if "experienced SDR editor" in prompt:
            rewrite_calls += 1
            return GOOD_BODY
        return GOOD_BODY

    monkeypatch.setattr(ai_email_service, "_request_openrouter_completion", fake_completion)

    result = asyncio.run(
        ai_email_service.generate_email(
            lead=lead,
            sender_name="Omkar Kulkarni",
            product_description="automated outbound sequences with verified data",
        )
    )

    assert rewrite_calls == 1
    assert qc_calls == 2
    assert result.fallback_used is False
    assert result.review_required is False


def test_generic_enrichment_signals_do_not_authorize_event_claims():
    lead = _make_lead(
        research_notes="",
        enriched_data={
            "funding": "Bootstrapped",
            "hiring": "N/A",
            "signals": "B2B SaaS growth",
        },
    )
    body = (
        "Hi Alice,\n\n"
        "Congrats on the recent funding and hiring push at AcmeCorp.\n\n"
        "We help teams automate outbound sequences.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body, lead=lead, product_description="outbound automation"
    )
    assert any("funding" in c.lower() for c in claims)
    assert any("hiring" in c.lower() for c in claims)


def test_negative_enrichment_signals_reject_positive_event_claims():
    lead = _make_lead(
        research_notes="",
        enriched_data={
            "funding": "No funding raised",
            "hiring": "Not hiring for sales roles",
            "recent_news": "No recent partnership or launch announced",
        },
    )
    body = (
        "Hi Alice,\n\n"
        "Saw AcmeCorp just raised a seed round and is hiring.\n\n"
        "We help teams automate outbound sequences.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body, lead=lead, product_description="outbound automation"
    )
    assert any("funding" in c.lower() for c in claims)
    assert any("hiring" in c.lower() for c in claims)


def test_unrelated_news_does_not_authorize_funding_hiring_partnership_or_launch():
    lead = _make_lead(
        research_notes="AcmeCorp CEO spoke on a podcast about remote culture.",
        enriched_data={"recent_news": "Attended SaaS Annual Conference in Chicago"},
    )
    body = (
        "Hi Alice,\n\n"
        "Congrats on the Series A, hiring, partnership with Stripe, and recent launch.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("series a" in c.lower() for c in claims)
    assert any("hiring" in c.lower() for c in claims)
    assert any("partnership with" in c.lower() for c in claims)
    assert any("recent launch" in c.lower() for c in claims)


def test_based_in_and_partial_hq_matches_are_rejected():
    lead_based_in = _make_lead(
        research_notes="AcmeCorp has a sales team based in Austin, TX.",
    )
    hq_body = (
        "Hi Alice,\n\n"
        "Since AcmeCorp is headquartered in Austin, TX, wanted to connect.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims_based_in = ai_email_service._check_deterministic_factuality(
        hq_body,
        lead=lead_based_in,
        product_description="outbound automation",
        research_notes=lead_based_in.research_notes,
    )
    assert any("unverified location/hq claim" in c.lower() for c in claims_based_in)

    lead_partial = _make_lead(
        research_notes="AcmeCorp is headquartered in Austin, TX.",
        enriched_data={"headquarters": "Austin, TX"},
    )
    partial_body = (
        "Hi Alice,\n\n"
        "Since AcmeCorp is headquartered in Austin, wanted to connect.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims_partial = ai_email_service._check_deterministic_factuality(
        partial_body,
        lead=lead_partial,
        product_description="outbound automation",
        research_notes=lead_partial.research_notes,
    )
    assert any("unverified location/hq claim" in c.lower() for c in claims_partial)


@pytest.mark.parametrize(
    "score_override",
    [
        {"omit_field": "human_score"},
        {"omit_field": "personalization_score"},
        {"omit_field": "spam_risk"},
        {"human_score": "90"},
        {"personalization_score": "85"},
        {"spam_risk": "10"},
        {"human_score": True},
        {"personalization_score": False},
        {"spam_risk": True},
        {"human_score": -1},
        {"personalization_score": -5},
        {"spam_risk": -1},
        {"human_score": 101},
        {"personalization_score": 150},
        {"spam_risk": 101},
    ],
)
def test_invalid_quality_scores_fail_closed_and_trigger_rewrite(
    score_override: dict,
    monkeypatch: pytest.MonkeyPatch,
):
    lead = _make_lead()
    qc_calls = 0
    rewrite_calls = 0

    def fake_completion(prompt: str) -> str:
        nonlocal qc_calls, rewrite_calls
        if "Subject Line Specialist" in prompt:
            return _subject_json()
        if "Quality Checker and Factuality Auditor" in prompt:
            qc_calls += 1
            if qc_calls == 1:
                payload = {
                    "human_score": 92,
                    "personalization_score": 85,
                    "spam_risk": 5,
                    "sounds_ai_generated": False,
                    "factuality_passed": True,
                    "unsupported_claims": [],
                    "email_angle": "curiosity",
                    "needs_rewrite": False,
                    "rewrite_reason": "",
                }
                if "omit_field" in score_override:
                    payload.pop(score_override["omit_field"])
                else:
                    payload.update(score_override)
                return json.dumps(payload)
            return _qc_json(human_score=92, factuality_passed=True)
        if "experienced SDR editor" in prompt:
            rewrite_calls += 1
            return GOOD_BODY
        return GOOD_BODY

    monkeypatch.setattr(ai_email_service, "_request_openrouter_completion", fake_completion)

    result = asyncio.run(
        ai_email_service.generate_email(
            lead=lead,
            sender_name="Omkar Kulkarni",
            product_description="automated outbound sequences with verified data",
        )
    )

    assert rewrite_calls == 1
    assert qc_calls == 2
    assert result.fallback_used is False
    assert result.review_required is False


def test_long_product_description_produces_concise_fallback():
    lead = _make_lead(first_name="Alice", company="AcmeCorp")
    long_offer = (
        "an end-to-end AI-powered outbound revenue intelligence platform with native "
        "Salesforce, HubSpot, Slack, and Zapier integrations that boosts reply rates by 300% "
        "and automates multi-channel prospecting across email, LinkedIn, and phone"
    )
    body = ai_email_service._build_fallback_email_body(
        lead=lead,
        sender_name="Omkar Kulkarni",
        product_description=long_offer,
    )
    assert long_offer not in body
    assert "300%" not in body
    assert "Salesforce" not in body
    assert "Hi Alice," in body
    assert "AcmeCorp" in body
    assert body.endswith("\nOmkar")
    assert len(body.split()) <= 45
    assert ai_email_service._check_deterministic_factuality(
        body, lead=lead, product_description=long_offer
    ) == []


def test_generated_best_email_opener_cannot_authorize_event_claim():
    lead = _make_lead(
        research_notes="",
        enriched_data={
            "buying_signals_result": {
                "best_email_opener": "Congrats on AcmeCorp raising $15M Series A.",
                "best_email_openers": ["Saw AcmeCorp just launched a new AI suite."],
            }
        },
    )
    body = (
        "Hi Alice,\n\n"
        "Congrats on the Series A and recent launch at AcmeCorp.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body, lead=lead, product_description="outbound automation"
    )
    assert any("series a" in c.lower() for c in claims)
    assert any("recent launch" in c.lower() for c in claims)


def test_unverified_recommended_signal_headline_cannot_authorize_event_claim():
    lead = _make_lead(
        research_notes="",
        enriched_data={
            "buying_signals_result": {
                "recommended_signal": {
                    "headline": "AcmeCorp raised $20M Series B",
                    "source": "llm",
                    "verified": True,
                    "source_url": "https://news.example.com/acmecorp-series-b",
                }
            }
        },
    )
    body = (
        "Hi Alice,\n\n"
        "Congrats on the Series B at AcmeCorp.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body, lead=lead, product_description="outbound automation"
    )
    assert any("series b" in c.lower() for c in claims)


def test_verified_hiring_evidence_cannot_authorize_funding_claim():
    lead = _make_lead(
        research_notes="AcmeCorp is actively hiring engineers in Q1.",
    )
    body = (
        "Hi Alice,\n\n"
        "Congrats on the recent funding at AcmeCorp.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("recent funding" in c.lower() for c in claims)


def test_verified_funding_evidence_cannot_authorize_hiring_claim():
    lead = _make_lead(
        research_notes="AcmeCorp raised $10M Series A.",
    )
    body = (
        "Hi Alice,\n\n"
        "Noticed AcmeCorp is hiring across sales.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("hiring" in c.lower() for c in claims)


def test_event_for_another_company_cannot_authorize_acmecorp_claim():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="BetaCo raised $12M Series A and partnered with Stripe.",
    )
    body = (
        "Hi Alice,\n\n"
        "Congrats on the Series A and partnership with Stripe at AcmeCorp.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("series a" in c.lower() for c in claims)
    assert any("partnership with" in c.lower() for c in claims)


def test_unrelated_event_cannot_authorize_partnership_or_launch_claim():
    lead = _make_lead(
        research_notes="AcmeCorp is expanding into Europe with a new office.",
    )
    body = (
        "Hi Alice,\n\n"
        "Saw AcmeCorp partnered with NVIDIA and had a recent launch.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("partnered with" in c.lower() for c in claims)
    assert any("recent launch" in c.lower() for c in claims)


def test_correctly_sourced_company_associated_event_evidence_passes():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp raised $10M Series A and AcmeCorp launched a new partner portal in Q1.",
    )
    body = (
        "Hi Alice,\n\n"
        "Congrats on the Series A and the recent launch at AcmeCorp.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert claims == []


def test_negative_evidence_remains_fail_closed():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="No recent funding or hiring announced at AcmeCorp.",
        enriched_data={"funding": "No funding raised", "hiring": "Not hiring"},
    )
    body = (
        "Hi Alice,\n\n"
        "Congrats on the recent funding and hiring at AcmeCorp.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("recent funding" in c.lower() for c in claims)
    assert any("hiring" in c.lower() for c in claims)


def test_competitor_relative_clause_does_not_authorize_acmecorp_funding():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp competes with BetaCo, which raised $12M in a Series A.",
    )
    body = (
        "Hi Alice,\n\n"
        "Congrats on the Series A at AcmeCorp.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("series a" in c.lower() for c in claims)


def test_while_clause_other_company_partnership_rejected_but_acmecorp_expansion_passes():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="BetaCo partnered with Stripe while AcmeCorp expanded into Europe.",
    )
    bad_body = (
        "Hi Alice,\n\n"
        "Saw AcmeCorp partnered with Stripe.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    bad_claims = ai_email_service._check_deterministic_factuality(
        bad_body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("partnered with" in c.lower() for c in bad_claims)

    good_body = (
        "Hi Alice,\n\n"
        "Noticed AcmeCorp is expanding into Europe.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    good_claims = ai_email_service._check_deterministic_factuality(
        good_body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert good_claims == []


def test_hiring_role_detail_mismatch_is_rejected():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp is hiring engineers for its core platform team.",
    )
    body = (
        "Hi Alice,\n\n"
        "Noticed AcmeCorp is hiring salespeople this quarter.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified hiring role detail" in c.lower() for c in claims)


def test_launch_product_detail_mismatch_is_rejected():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp launched a partner portal in Q1.",
    )
    body = (
        "Hi Alice,\n\n"
        "Congrats on AcmeCorp having launched an AI product recently.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified launch detail" in c.lower() for c in claims)


def test_expansion_region_detail_mismatch_is_rejected():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp opened a new office in Europe.",
    )
    body = (
        "Hi Alice,\n\n"
        "Noticed AcmeCorp expanded into Asia recently.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified expansion region detail" in c.lower() for c in claims)


def test_general_hiring_evidence_allows_general_claim_but_rejects_specific_role():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp has open roles across multiple departments.",
    )
    general_body = (
        "Hi Alice,\n\n"
        "Noticed AcmeCorp has open roles right now.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    assert ai_email_service._check_deterministic_factuality(
        general_body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    ) == []

    specific_body = (
        "Hi Alice,\n\n"
        "Noticed AcmeCorp has open roles for engineers.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        specific_body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified hiring role detail" in c.lower() for c in claims)

    lead_eng = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp is actively hiring engineers.",
    )
    synonym_body = (
        "Hi Alice,\n\n"
        "Noticed AcmeCorp is hiring developers.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    assert ai_email_service._check_deterministic_factuality(
        synonym_body,
        lead=lead_eng,
        product_description="outbound automation",
        research_notes=lead_eng.research_notes,
    ) == []


def test_launch_detail_matching_rejects_partial_and_generic_but_allows_valid_paraphrase():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp launched an AI analytics dashboard in Q1.",
    )

    partial_body = (
        "Hi Alice,\n\n"
        "Congrats on AcmeCorp having launched an AI chatbot recently.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    partial_claims = ai_email_service._check_deterministic_factuality(
        partial_body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified launch detail" in c.lower() for c in partial_claims)

    generic_body = (
        "Hi Alice,\n\n"
        "Congrats on AcmeCorp having launched a new product recently.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    generic_claims = ai_email_service._check_deterministic_factuality(
        generic_body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified generic launch detail" in c.lower() for c in generic_claims)

    valid_body = (
        "Hi Alice,\n\n"
        "Saw AcmeCorp launched its analytics dashboard recently.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    assert ai_email_service._check_deterministic_factuality(
        valid_body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    ) == []


def test_expansion_region_normalization_and_partial_match_rejection():
    lead_eu = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp opened a new office in Europe.",
    )
    eu_paraphrase_body = (
        "Hi Alice,\n\n"
        "Noticed AcmeCorp is expanding into European markets.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    assert ai_email_service._check_deterministic_factuality(
        eu_paraphrase_body,
        lead=lead_eu,
        product_description="outbound automation",
        research_notes=lead_eu.research_notes,
    ) == []

    lead_indiana = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp opened a new office in Indiana.",
    )
    india_body = (
        "Hi Alice,\n\n"
        "Noticed AcmeCorp expanded into India recently.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        india_body,
        lead=lead_indiana,
        product_description="outbound automation",
        research_notes=lead_indiana.research_notes,
    )
    assert any("unverified expansion region detail" in c.lower() for c in claims)


def test_semantic_funding_paraphrases_pass_when_event_is_verified():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp raised $10M Series A.",
    )
    paraphrases = [
        (
            "Hi Alice,\n\n"
            "Congratulations on your recent Series A.\n\n"
            "Worth a quick chat?\n\n"
            "Omkar"
        ),
        (
            "Hi Alice,\n\n"
            "Saw the news about AcmeCorp's $10M raise.\n\n"
            "Worth a quick chat?\n\n"
            "Omkar"
        ),
        (
            "Hi Alice,\n\n"
            "Congratulations on your recent funding.\n\n"
            "Worth a quick chat?\n\n"
            "Omkar"
        ),
    ]
    for body in paraphrases:
        claims = ai_email_service._check_deterministic_factuality(
            body,
            lead=lead,
            product_description="outbound automation",
            research_notes=lead.research_notes,
        )
        assert claims == []


def test_funding_round_and_amount_mismatches_are_rejected():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp raised $10M Series A.",
    )

    wrong_round_body = (
        "Hi Alice,\n\n"
        "Congratulations on your recent Series B.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    round_claims = ai_email_service._check_deterministic_factuality(
        wrong_round_body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified funding round" in c.lower() for c in round_claims)

    wrong_amount_body = (
        "Hi Alice,\n\n"
        "Saw the news about AcmeCorp's $25M raise.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    amount_claims = ai_email_service._check_deterministic_factuality(
        wrong_amount_body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified funding amount" in c.lower() for c in amount_claims)


def test_generic_funding_investment_capital_mentions_do_not_authorize_funding_claim():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp builds software for venture capital and investment funding workflows.",
    )
    body = (
        "Hi Alice,\n\n"
        "Congratulations on your recent funding.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    claims = ai_email_service._check_deterministic_factuality(
        body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified funding claim" in c.lower() for c in claims)


def test_multiple_funding_events_associated_round_amount_and_currency_validation():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp raised $10M Series A.\nAcmeCorp raised $25M Series B.",
    )

    # 1. Correct round and amount combinations (including equivalent formats)
    valid_bodies = [
        "Hi Alice,\n\nAcmeCorp raised $10M in Series A.\n\nWorth a quick chat?\n\nOmkar",
        "Hi Alice,\n\nAcmeCorp raised $10 million in Series A.\n\nWorth a quick chat?\n\nOmkar",
        "Hi Alice,\n\nAcmeCorp raised $10,000,000 in Series A.\n\nWorth a quick chat?\n\nOmkar",
        "Hi Alice,\n\nAcmeCorp raised $25M in Series B.\n\nWorth a quick chat?\n\nOmkar",
        "Hi Alice,\n\nCongratulations on your recent funding.\n\nWorth a quick chat?\n\nOmkar",
        "Hi Alice,\n\nCongratulations on your recent Series A.\n\nWorth a quick chat?\n\nOmkar",
        "Hi Alice,\n\nSaw the news about AcmeCorp's $25M raise.\n\nWorth a quick chat?\n\nOmkar",
    ]
    for body in valid_bodies:
        assert ai_email_service._check_deterministic_factuality(
            body,
            lead=lead,
            product_description="outbound automation",
            research_notes=lead.research_notes,
        ) == []

    # 2. Incorrect round and amount combination ($25M + Series A)
    cross_combo_body = (
        "Hi Alice,\n\n"
        "AcmeCorp raised $25M in Series A.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    cross_claims = ai_email_service._check_deterministic_factuality(
        cross_combo_body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified funding claim combination" in c.lower() for c in cross_claims)

    # 3. Different currency (€10M vs $10M) must be rejected
    eur_body = (
        "Hi Alice,\n\n"
        "AcmeCorp raised €10M in Series A.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    eur_claims = ai_email_service._check_deterministic_factuality(
        eur_body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified funding amount" in c.lower() for c in eur_claims)

    # 4. Correct round with incorrect amount ($50M + Series A)
    wrong_amt_body = (
        "Hi Alice,\n\n"
        "AcmeCorp raised $50M in Series A.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    wrong_amt_claims = ai_email_service._check_deterministic_factuality(
        wrong_amt_body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified funding amount" in c.lower() for c in wrong_amt_claims)

    # 5. Correct amount with incorrect round ($10M + Series C)
    wrong_rnd_body = (
        "Hi Alice,\n\n"
        "AcmeCorp raised $10M in Series C.\n\n"
        "Worth a quick chat?\n\n"
        "Omkar"
    )
    wrong_rnd_claims = ai_email_service._check_deterministic_factuality(
        wrong_rnd_body,
        lead=lead,
        product_description="outbound automation",
        research_notes=lead.research_notes,
    )
    assert any("unverified funding round" in c.lower() for c in wrong_rnd_claims)


def test_multi_event_funding_sentences_reversed_and_separate_clauses():
    lead = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp raised $10M Series A.\nAcmeCorp raised $25M Series B.",
    )

    valid_multi = [
        "Hi Alice,\n\nAcmeCorp raised $10M in Series A and $25M in Series B.\n\nWorth a quick chat?\n\nOmkar",
        "Hi Alice,\n\nAcmeCorp raised $25M in Series B and $10M in Series A.\n\nWorth a quick chat?\n\nOmkar",
        "Hi Alice,\n\nAcmeCorp raised $10M in Series A, and later closed $25M in Series B.\n\nWorth a quick chat?\n\nOmkar",
    ]
    for body in valid_multi:
        assert ai_email_service._check_deterministic_factuality(
            body,
            lead=lead,
            product_description="outbound automation",
            research_notes=lead.research_notes,
        ) == []

    invalid_multi = [
        "Hi Alice,\n\nAcmeCorp raised $25M in Series A and $10M in Series B.\n\nWorth a quick chat?\n\nOmkar",
        "Hi Alice,\n\nAcmeCorp raised $10M in Series B, and later closed $25M in Series A.\n\nWorth a quick chat?\n\nOmkar",
    ]
    for body in invalid_multi:
        claims = ai_email_service._check_deterministic_factuality(
            body,
            lead=lead,
            product_description="outbound automation",
            research_notes=lead.research_notes,
        )
        assert any("unverified funding claim combination" in c.lower() for c in claims)


def test_coordinated_amount_and_round_phrase_preserves_event_association():
    # Cross-event loophole case: $10M is Series B, $25M is Series A
    lead_mismatched = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp raised $10M Series B.\nAcmeCorp raised $25M Series A.",
    )
    invalid_coordinated = [
        "Hi Alice,\n\nAcmeCorp raised $10M and closed a Series A.\n\nWorth a quick chat?\n\nOmkar",
        "Hi Alice,\n\nAcmeCorp closed a Series A and raised $10M.\n\nWorth a quick chat?\n\nOmkar",
    ]
    for body in invalid_coordinated:
        claims = ai_email_service._check_deterministic_factuality(
            body,
            lead=lead_mismatched,
            product_description="outbound automation",
            research_notes=lead_mismatched.research_notes,
        )
        assert any("unverified funding claim combination" in c.lower() for c in claims)

    # Same coordinated phrasing MUST pass when evidence supports that exact event
    lead_exact = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp raised $10M Series A.",
    )
    for body in invalid_coordinated:
        assert ai_email_service._check_deterministic_factuality(
            body,
            lead=lead_exact,
            product_description="outbound automation",
            research_notes=lead_exact.research_notes,
        ) == []


def test_extract_funding_events_preserves_coordinated_evidence_and_multi_events():
    events_forward = ai_email_service._extract_funding_events(
        "acmecorp raised $10m and closed a series a", "AcmeCorp"
    )
    assert len(events_forward) == 1
    assert events_forward[0]["currency"] == "USD"
    assert events_forward[0]["amount"] == 10_000_000.0
    assert events_forward[0]["round"] == "series a"

    events_reversed = ai_email_service._extract_funding_events(
        "acmecorp closed a series a and raised $10m", "AcmeCorp"
    )
    assert len(events_reversed) == 1
    assert events_reversed[0]["currency"] == "USD"
    assert events_reversed[0]["amount"] == 10_000_000.0
    assert events_reversed[0]["round"] == "series a"

    lead_two_events = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp raised $10M in Series B and later closed a $25M Series A.",
    )
    assert ai_email_service._check_deterministic_factuality(
        "Hi Alice,\n\nAcmeCorp raised $10M in Series B and $25M in Series A.\n\nWorth a quick chat?\n\nOmkar",
        lead=lead_two_events,
        product_description="outbound automation",
        research_notes=lead_two_events.research_notes,
    ) == []

    cross_claims = ai_email_service._check_deterministic_factuality(
        "Hi Alice,\n\nAcmeCorp raised $10M in Series A.\n\nWorth a quick chat?\n\nOmkar",
        lead=lead_two_events,
        product_description="outbound automation",
        research_notes=lead_two_events.research_notes,
    )
    assert any("unverified funding claim combination" in c.lower() for c in cross_claims)

    eur_claims = ai_email_service._check_deterministic_factuality(
        "Hi Alice,\n\nAcmeCorp raised €10M in Series B.\n\nWorth a quick chat?\n\nOmkar",
        lead=lead_two_events,
        product_description="outbound automation",
        research_notes=lead_two_events.research_notes,
    )
    assert any("unverified funding amount" in c.lower() for c in eur_claims)

    # Coordinated evidence in research_notes validates email claim
    lead_coord = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp closed a Series A and raised $10M.",
    )
    assert ai_email_service._check_deterministic_factuality(
        "Hi Alice,\n\nCongrats on AcmeCorp's $10M Series A.\n\nWorth a quick chat?\n\nOmkar",
        lead=lead_coord,
        product_description="outbound automation",
        research_notes=lead_coord.research_notes,
    ) == []


def test_fallback_runs_through_deterministic_factuality_and_records_failures(
    monkeypatch: pytest.MonkeyPatch,
):
    lead = _make_lead(research_notes="")
    monkeypatch.setattr(ai_email_service, "_run_subject_agent", lambda *_a, **_kw: ("subj", []))
    monkeypatch.setattr(ai_email_service, "_run_copywriter_agent", lambda *_a, **_kw: UNGROUNDED_BODY)
    monkeypatch.setattr(
        ai_email_service,
        "_run_quality_checker",
        lambda *_a, **_kw: (_ for _ in ()).throw(ValueError("QC down")),
    )
    monkeypatch.setattr(
        ai_email_service,
        "_build_fallback_email_body",
        lambda *_a, **_kw: "Hi Alice,\n\nCongrats on the Series B at AcmeCorp.\n\nWorth a quick chat?\n\nOmkar",
    )

    result = asyncio.run(
        ai_email_service.generate_email(
            lead=lead,
            sender_name="Omkar Kulkarni",
            product_description="outbound automation",
        )
    )

    assert result.fallback_used is True
    assert result.review_required is True
    assert any("Fallback validation failed:" in r and "series b" in r.lower() for r in result.review_reasons)


def test_alternate_currency_and_amount_formats_in_funding_claims():
    lead_usd = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp raised $10M Series A.",
    )
    assert ai_email_service._check_deterministic_factuality(
        "Hi Alice,\n\nAcmeCorp raised 10M USD in Series A.\n\nWorth a quick chat?\n\nOmkar",
        lead=lead_usd,
        product_description="outbound automation",
        research_notes=lead_usd.research_notes,
    ) == []

    eur_mismatch = ai_email_service._check_deterministic_factuality(
        "Hi Alice,\n\nAcmeCorp raised EUR 10M in Series A.\n\nWorth a quick chat?\n\nOmkar",
        lead=lead_usd,
        product_description="outbound automation",
        research_notes=lead_usd.research_notes,
    )
    assert any("unverified funding amount" in c.lower() for c in eur_mismatch)

    usd_mismatch = ai_email_service._check_deterministic_factuality(
        "Hi Alice,\n\nAcmeCorp's 25M USD raise in Series A was impressive.\n\nWorth a quick chat?\n\nOmkar",
        lead=lead_usd,
        product_description="outbound automation",
        research_notes=lead_usd.research_notes,
    )
    assert any("unverified funding amount" in c.lower() for c in usd_mismatch)

    lead_eur = _make_lead(
        company="AcmeCorp",
        research_notes="AcmeCorp raised EUR 10M Series A.",
    )
    assert ai_email_service._check_deterministic_factuality(
        "Hi Alice,\n\nAcmeCorp raised €10M in Series A.\n\nWorth a quick chat?\n\nOmkar",
        lead=lead_eur,
        product_description="outbound automation",
        research_notes=lead_eur.research_notes,
    ) == []


def test_groq_selected_when_groq_api_key_configured(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "test-groq-key")
    monkeypatch.setattr(settings, "GROQ_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "test-openrouter-key")

    captured = {}

    def _mock_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {}
        resp.json.return_value = {
            "choices": [{"finish_reason": "stop", "message": {"content": "Groq response"}}]
        }
        return resp

    monkeypatch.setattr(ai_email_service.requests, "post", _mock_post)
    openrouter_impl_spy = MagicMock()
    monkeypatch.setattr(ai_email_service, "_request_openrouter_completion_impl", openrouter_impl_spy)

    result = ai_email_service._request_openrouter_completion("hello", task="quality")
    assert result == "Groq response"
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["json"]["model"] == "openai/gpt-oss-20b"
    assert "max_tokens" not in captured["json"]
    assert captured["json"]["max_completion_tokens"] == 1200
    assert captured["json"]["temperature"] == 0.2
    assert captured["json"]["reasoning_effort"] == "low"
    openrouter_impl_spy.assert_not_called()

    ai_email_service._request_openrouter_completion("hello", task="subject")
    assert captured["json"]["max_completion_tokens"] == 1800
    assert captured["json"]["temperature"] == 0.4
    assert captured["json"]["reasoning_effort"] == "low"

    ai_email_service._request_openrouter_completion("hello", task="email")
    assert captured["json"]["max_completion_tokens"] == 4000
    assert captured["json"]["temperature"] == 0.4
    assert captured["json"]["reasoning_effort"] == "low"


def test_openrouter_selected_when_only_openrouter_key_configured(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "test-openrouter-key")
    monkeypatch.setattr(settings, "OPENROUTER_MODEL", "google/gemma-4-31b-it:free")

    captured = {}

    def _mock_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {}
        resp.json.return_value = {
            "choices": [{"message": {"content": "OpenRouter response"}}]
        }
        return resp

    monkeypatch.setattr(ai_email_service.requests, "post", _mock_post)

    result = ai_email_service._request_openrouter_completion("hello", task="subject")
    assert result == "OpenRouter response"
    assert captured["url"] == "https://openrouter.ai/api/v1/chat/completions"


def test_missing_provider_configuration_raises(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "")

    with pytest.raises(ValueError, match="No AI email provider configured"):
        ai_email_service._request_openrouter_completion("hello")

    lead = _make_lead()
    with pytest.raises(ValueError, match="No AI email provider configured"):
        asyncio.run(
            ai_email_service.generate_email(
                lead=lead,
                sender_name="Omkar",
                product_description="outbound automation",
            )
        )

    with pytest.raises(ValueError, match="No AI email provider configured"):
        asyncio.run(
            ai_email_service.generate_followup_email(
                lead=lead,
                sender_name="Omkar",
                original_email="Hi Alice",
            )
        )


def test_groq_failure_does_not_silently_fall_back_to_openrouter(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "test-groq-key")
    monkeypatch.setattr(settings, "GROQ_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "test-openrouter-key")
    monkeypatch.setattr(ai_email_service.time, "sleep", lambda _s: None)

    call_count = {"n": 0}

    def _mock_post_500(url, headers=None, json=None, timeout=None):
        call_count["n"] += 1
        resp = MagicMock()
        resp.status_code = 500
        resp.headers = {}
        return resp

    monkeypatch.setattr(ai_email_service.requests, "post", _mock_post_500)
    openrouter_impl_spy = MagicMock()
    monkeypatch.setattr(ai_email_service, "_request_openrouter_completion_impl", openrouter_impl_spy)

    with pytest.raises(ValueError, match="Groq server error after 2 attempts"):
        ai_email_service._request_openrouter_completion("hello", task="email")

    assert call_count["n"] == 2
    openrouter_impl_spy.assert_not_called()

    # HTTP 429 and truncated response also fail without falling back to OpenRouter
    def _mock_post_429(url, headers=None, json=None, timeout=None):
        resp = MagicMock()
        resp.status_code = 429
        resp.headers = {"Retry-After": "5"}
        return resp

    monkeypatch.setattr(ai_email_service.requests, "post", _mock_post_429)
    with pytest.raises(ValueError, match="HTTP 429"):
        ai_email_service._request_openrouter_completion("hello", task="followup")
    openrouter_impl_spy.assert_not_called()

    def _mock_post_truncated(url, headers=None, json=None, timeout=None):
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {}
        resp.json.return_value = {
            "choices": [{"finish_reason": "length", "message": {"content": "partial"}}]
        }
        return resp

    monkeypatch.setattr(ai_email_service.requests, "post", _mock_post_truncated)
    with pytest.raises(ValueError, match="truncated"):
        ai_email_service._request_openrouter_completion("hello", task="email")
    openrouter_impl_spy.assert_not_called()
