"""Pure onboarding rules: validation, ICP parsing, readiness, and demo isolation.

These functions do not touch the database or external providers. Routes and
services apply their results after the user confirms them.
"""
from __future__ import annotations

import ipaddress
import json
import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse

from app.services.domain_crawler import _is_safe_url
from app.services.spam_check_service import analyze_email


ONBOARDING_VERSION = 1

ROLES = (
    "founder",
    "sales",
    "agency",
    "freelancer",
    "business_development",
    "startup_team",
    "other",
)

GOALS = (
    "book_meetings",
    "qualified_leads",
    "acquire_customers",
    "partnerships",
    "promote_offer",
    "other",
)

VOLUME_RANGES = (
    "1-50",
    "51-200",
    "201-500",
    "501-1000",
    "1000+",
)

TONES = ("professional", "friendly", "casual", "direct", "consultative")

FEEDBACK_CATEGORIES = (
    "bug",
    "feature_request",
    "user_experience",
    "lead_quality",
    "ai_content",
    "general",
)

MILESTONE_EVENTS = (
    "onboarding_completed",
    "onboarding_skipped",
    "business_profile_created",
    "demo_campaign_viewed",
    "first_campaign_created",
    "first_leads_discovered",
    "first_research_completed",
    "first_email_generated",
    "mailbox_connected",
    "first_preflight_completed",
    "first_campaign_launched",
)

SENSITIVE_CONTEXT_KEYS = {
    "password",
    "token",
    "access_token",
    "refresh_token",
    "api_key",
    "apikey",
    "authorization",
    "secret",
    "smtp_password",
    "sendgrid_api_key",
    "credential",
    "credentials",
    "email_body",
    "body",
    "subject",
    "cookie",
    "set-cookie",
}

_LOCATION_PATTERNS = (
    (r"\bunited states\b|\bu\.s\.a\.?\b|\busa\b|\bu\.s\.\b", "United States"),
    (r"\bunited kingdom\b|\buk\b|\bbritain\b", "United Kingdom"),
    (r"\bcanada\b", "Canada"),
    (r"\bindia\b", "India"),
    (r"\bgermany\b", "Germany"),
    (r"\bfrance\b", "France"),
    (r"\baustralia\b", "Australia"),
    (r"\beurope\b", "Europe"),
    (r"\bnorth america\b", "North America"),
)

_TITLE_PATTERNS = (
    (r"\bfounders?\b", "Founder"),
    (r"\bceos?\b|\bchief executive\b", "CEO"),
    (r"\bctos?\b", "CTO"),
    (r"\bvp(?:\s+of)?\s+sales\b|\bhead of sales\b", "VP Sales"),
    (r"\bsales directors?\b", "Sales Director"),
    (r"\bmarketing (?:directors?|managers?)\b", "Marketing Leader"),
    (r"\brevenue (?:leaders?|officers?)\b", "Revenue Leader"),
)

_INDUSTRY_PATTERNS = (
    (r"\bb2b saas\b", "B2B SaaS"),
    (r"\bsaas\b", "SaaS"),
    (r"\bsoftware\b", "Software"),
    (r"\bfintech\b", "Fintech"),
    (r"\bhealthcare\b|\bhealth tech\b", "Healthcare"),
    (r"\be-?commerce\b", "Ecommerce"),
    (r"\bagenc(?:y|ies)\b", "Agency"),
    (r"\bmanufactur\w*", "Manufacturing"),
)

_SIZE_PATTERNS = (
    (r"\b1\s*[-–to]{1,3}\s*10\b", "1-10"),
    (r"\b10\s*[-–to]{1,3}\s*50\b", "10-50"),
    (r"\b11\s*[-–to]{1,3}\s*50\b", "11-50"),
    (r"\b51\s*[-–to]{1,3}\s*200\b", "51-200"),
    (r"\b201\s*[-–to]{1,3}\s*500\b", "201-500"),
    (r"\b501\s*[-–to]{1,3}\s*1[,.]?000\b", "501-1000"),
    (r"\bsmb\b|\bsmall business", "11-50"),
)

_BLOCKED_HOST_SUFFIXES = (".local", ".internal", ".localhost", ".localdomain")


def milestone_key(user_id: str, event_name: str) -> Optional[str]:
    """One-time events use a stable key so refreshes do not double-count them."""
    if event_name in MILESTONE_EVENTS:
        return f"{user_id}:{event_name}"
    return None


def step_event_key(user_id: str, step: int) -> str:
    return f"{user_id}:onboarding_step_completed:{step}"


def show_welcome(status: str, enabled: bool) -> bool:
    return bool(enabled) and status == "not_started"


def initial_status_for_account(has_existing_activity: bool) -> str:
    """Existing workspaces are not forced through the welcome screen."""
    return "skipped" if has_existing_activity else "not_started"


def apply_onboarding_action(state: Dict[str, Any], action: str, step: Optional[int] = None) -> Dict[str, Any]:
    """Return the next onboarding state. Does not persist it."""
    status = state.get("status") or "not_started"
    completed = list(state.get("completed_steps") or [])
    current = int(state.get("current_step") or 1)

    if action == "start":
        if status == "completed":
            return state
        status = "in_progress"
        current = current if status else 1
        if current < 1:
            current = 1
    elif action == "save_step":
        if step not in (1, 2, 3, 4):
            raise ValueError("Onboarding step must be between 1 and 4.")
        status = "completed" if status == "completed" else "in_progress"
        if step not in completed:
            completed.append(step)
        current = min(step + 1, 4)
    elif action == "draft":
        pass
    elif action == "back":
        current = max(1, (step or current) - 1)
    elif action == "skip":
        if status != "completed":
            status = "skipped"
    elif action == "complete":
        status = "completed"
        for value in (1, 2, 3, 4):
            if value not in completed:
                completed.append(value)
        current = 4
    elif action == "resume":
        if status == "completed":
            current = 4
        else:
            status = "in_progress"
            current = current or 1
    else:
        raise ValueError("Unsupported onboarding action.")

    return {
        **state,
        "status": status,
        "current_step": current,
        "completed_steps": completed,
        "version": ONBOARDING_VERSION,
    }


def validate_public_http_url(raw: str) -> str:
    """Normalize a public http(s) URL or raise ValueError. Does not fetch it."""
    value = (raw or "").strip()
    if not value:
        raise ValueError("Enter a website URL or continue with manual details.")
    if any(char.isspace() for char in value):
        raise ValueError("Website URL cannot contain spaces.")
    if "\\" in value:
        raise ValueError("Website URL is not valid.")
    if not re.match(r"^https?://", value, flags=re.IGNORECASE):
        value = "https://" + value
    parsed = urlparse(value)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Only public http and https websites can be analyzed.")
    if parsed.username or parsed.password:
        raise ValueError("Website URL cannot include credentials.")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in {"localhost"} or host.endswith(_BLOCKED_HOST_SUFFIXES):
        raise ValueError("That address is not a public website.")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip and (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
        raise ValueError("Private, loopback, and metadata addresses are blocked.")
    port = parsed.port
    if port not in (None, 80, 443):
        raise ValueError("Website analysis only follows public web ports.")
    if not _is_safe_url(value):
        raise ValueError("That website address is blocked because it is not a public destination.")
    path = parsed.path or ""
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{parsed.scheme.lower()}://{host}{path}{query}"


def suggest_filters_from_description(description: str) -> Dict[str, Any]:
    """Turn a natural-language customer description into reviewable filters.

    Suggestions are extracted from the user's own words. Missing details stay
    empty instead of being invented.
    """
    text = (description or "").strip()
    lowered = text.lower()
    locations = _unique(_match_patterns(lowered, _LOCATION_PATTERNS))
    titles = _unique(_match_patterns(lowered, _TITLE_PATTERNS))
    industries = _unique(_match_patterns(lowered, _INDUSTRY_PATTERNS))
    sizes = _unique(_match_patterns(lowered, _SIZE_PATTERNS))
    pain_points = _pain_points(text)
    unknown = []
    if not industries:
        unknown.append("target_industries")
    if not titles:
        unknown.append("target_job_titles")
    if not sizes:
        unknown.append("target_company_sizes")
    if not locations:
        unknown.append("target_locations")
    if not pain_points:
        unknown.append("customer_pain_points")
    return {
        "target_industries": industries,
        "target_job_titles": titles,
        "target_company_sizes": sizes,
        "target_locations": locations,
        "customer_pain_points": pain_points,
        "ideal_customer_description": text,
        "unknown_fields": unknown,
        "source": "extracted_from_description",
        "requires_review": True,
    }


def explain_lead_match(lead: Dict[str, Any], targeting: Dict[str, Any]) -> Dict[str, Any]:
    """Explain overlap using only fields that exist on the prospect."""
    matched: List[str] = []
    title = _clean(lead.get("title") or lead.get("job_title"))
    industry = _clean(lead.get("industry"))
    location = _clean(lead.get("location"))
    size = _clean(lead.get("company_size"))
    company = _clean(lead.get("company"))

    title_hit = _overlaps(title, targeting.get("target_job_titles") or [])
    industry_hit = _overlaps(industry, targeting.get("target_industries") or [])
    location_hit = _overlaps(location, targeting.get("target_locations") or [])
    size_hit = _overlaps(size, targeting.get("target_company_sizes") or [])

    if title_hit and title:
        matched.append(f"their role is {title}")
    if industry_hit and industry:
        matched.append(f"their company is in {industry}")
    if location_hit and location:
        matched.append(f"they are located in {location}")
    if size_hit and size:
        matched.append(f"their company size is {size}")

    if not matched:
        return {
            "matched": [],
            "explanation": (
                "There is not enough matching prospect data to explain why this lead fits the saved targeting."
            ),
        }

    company_clause = f" of {company}" if company else ""
    explanation = "This prospect matches your campaign because " + _join_reasons(matched)
    if company_clause and title_hit:
        explanation = (
            f"This prospect matches your campaign because they are a {title}{company_clause}"
            + _and_tail(matched, title_reason=True)
            + "."
        )
    elif not explanation.endswith("."):
        explanation += "."
    return {"matched": matched, "explanation": explanation}


def build_checklist(signals: Dict[str, Any]) -> Dict[str, Any]:
    """Checklist completion comes from application state, not user-toggled boxes."""
    items = [
        _item("profile", "Complete your business profile", "Save who you sell to so later steps can reuse it.", bool(signals.get("profile_complete")), "/onboarding", "Edit profile"),
        _item("campaign", "Create your first campaign", "Start a draft campaign. Creating it does not send email.", int(signals.get("campaign_count") or 0) > 0, "/campaigns/guided", "Create campaign"),
        _item("discover", "Discover your first prospects", "Run discovery and save the contacts you want to keep.", int(signals.get("lead_count") or 0) > 0, "/discover-leads", "Discover prospects"),
        _item("research", "Research selected prospects", "Review saved research before it is used in outreach.", int(signals.get("researched_lead_count") or 0) > 0, "/leads", "Review research"),
        _item("email", "Generate personalized emails", "Draft or save outreach copy. Drafts are not sent automatically.", bool(signals.get("email_ready")), "/campaigns/guided", "Prepare email"),
        _item("mailbox", "Connect your email account", "Connect a mailbox before any live sending.", bool(signals.get("mailbox_connected")), "/mailboxes", "Connect mailbox"),
        _item("preflight", "Review campaign readiness", "Resolve critical checks. Readiness is not an inbox guarantee.", bool(signals.get("preflight_ready")), "/campaigns/guided", "Review readiness"),
        _item("launch", "Launch your first campaign", "Launch only after you explicitly confirm.", bool(signals.get("campaign_launched")), "/campaigns", "Review campaigns"),
    ]
    completed = sum(1 for item in items if item["complete"])
    total = len(items)
    pending = [item for item in items if not item["complete"]]
    return {
        "items": items,
        "completed_count": completed,
        "total": total,
        "percent": round((completed / total) * 100) if total else 0,
        "complete": completed == total,
        "recommended_next": pending[0] if pending else None,
    }


def profile_is_complete(profile: Dict[str, Any]) -> bool:
    required = ("company_name", "industry", "business_description", "value_proposition")
    if any(not _clean(profile.get(field)) for field in required):
        return False
    has_customer = _clean(profile.get("ideal_customer_description")) or any(
        profile.get(field) for field in ("target_industries", "target_job_titles", "target_locations")
    )
    return bool(has_customer and profile.get("outreach_goals"))


def generation_context_from_profile(profile: Optional[Dict[str, Any]], explicit: Optional[str]) -> str:
    """Campaign text wins. The profile fills only an empty or generic description."""
    provided = _clean(explicit)
    if provided and provided.lower() not in {"our product or service", "our product"}:
        return provided
    if not profile:
        return provided or "our product or service"
    parts = [
        _clean(profile.get("value_proposition")),
        _clean(profile.get("business_description")),
        _clean(profile.get("company_name")),
    ]
    text = ". ".join(part for part in parts if part)
    return text or provided or "our product or service"


def content_readiness_findings(
    campaign_id: str,
    steps: Iterable[Any],
    leads: Iterable[Any],
    spf_configured: Optional[bool] = None,
    dkim_configured: Optional[bool] = None,
) -> List[Dict[str, Any]]:
    """Additional readiness findings from existing content and audience data."""
    findings: List[Dict[str, Any]] = []
    ordered = sorted(list(steps), key=lambda step: getattr(step, "step_index", 0))
    emails = []
    for lead in leads:
        email = _clean(getattr(lead, "email", None))
        if email:
            emails.append(email.lower())
    duplicates = sorted(email for email, count in Counter(emails).items() if count > 1)
    if duplicates:
        findings.append({
            "check": "duplicate_recipients",
            "title": "Duplicate recipients",
            "severity": "blocker",
            "category": "critical",
            "message": "These recipient addresses are enrolled more than once: " + ", ".join(duplicates) + ".",
            "action_label": "Review contacts",
            "action_path": "/leads",
        })

    if ordered:
        effective_spf = bool(spf_configured) if spf_configured is not None else False
        effective_dkim = bool(dkim_configured) if dkim_configured is not None else False
        step_issues: List[str] = []
        has_critical_spam = False
        for step in ordered:
            step_num = getattr(step, "step_index", 1)
            subject = getattr(step, "subject_template", "") or ""
            body = getattr(step, "body_template", "") or ""
            if not (subject.strip() or body.strip()):
                continue
            analysis = analyze_email(
                email_body=f"{subject}\n{body}".strip(),
                company_name=None,
                bounce_rate=0.0,
                spam_rate=0.0,
                spf_configured=effective_spf,
                dkim_configured=effective_dkim,
            )
            issues = list(analysis.get("issues") or [])
            # Filter DNS-only issues from content check when DNS is evaluated separately
            content_issues = [
                issue for issue in issues
                if "SPF" not in issue and "DKIM" not in issue
            ]
            if content_issues:
                if analysis.get("level") == "critical":
                    has_critical_spam = True
                step_issues.append(f"Step {step_num}: " + "; ".join(content_issues))

        if step_issues:
            severity = "blocker" if has_critical_spam else "warning"
            findings.append({
                "check": "spam_content",
                "title": "Spam & link content analysis",
                "severity": severity,
                "category": "critical" if severity == "blocker" else "warning",
                "message": "Sequence content checks flagged: " + " | ".join(step_issues) + ". This is not a guarantee of inbox placement.",
                "action_label": "Edit sequence",
                "action_path": f"/campaigns/{campaign_id}",
            })
        else:
            findings.append({
                "check": "spam_content",
                "title": "Spam & link content analysis",
                "severity": "pass",
                "category": "passed",
                "message": f"All {len(ordered)} sequence step(s) passed the configured spam and link checks. This does not guarantee inbox placement.",
                "action_label": "Review sequence",
                "action_path": f"/campaigns/{campaign_id}",
            })

        combined = " ".join(
            f"{getattr(step, 'subject_template', '') or ''} {getattr(step, 'body_template', '') or ''}"
            for step in ordered
        ).lower()
        if "unsubscribe" in combined or "opt out" in combined or "opt-out" in combined:
            findings.append({
                "check": "unsubscribe",
                "title": "Opt-out language",
                "severity": "pass",
                "category": "passed",
                "message": "The sequence includes opt-out language.",
                "action_label": "Review sequence",
                "action_path": f"/campaigns/{campaign_id}",
            })
        else:
            findings.append({
                "check": "unsubscribe",
                "title": "Opt-out language was not found",
                "severity": "warning",
                "category": "warning",
                "message": "Add a visible way for recipients to opt out where your sending policy requires it.",
                "action_label": "Edit sequence",
                "action_path": f"/campaigns/{campaign_id}",
            })

        if all(getattr(step, "stop_on_reply", True) for step in ordered):
            findings.append({
                "check": "stop_on_reply",
                "title": "Reply-based stopping",
                "severity": "pass",
                "category": "passed",
                "message": "Follow-ups are set to stop when a recipient replies.",
                "action_label": "Review sequence",
                "action_path": f"/campaigns/{campaign_id}",
            })
        else:
            findings.append({
                "check": "stop_on_reply",
                "title": "Reply-based stopping is not enabled on every step",
                "severity": "warning",
                "category": "warning",
                "message": "Enable stop-on-reply so later steps do not continue after a response.",
                "action_label": "Edit sequence",
                "action_path": f"/campaigns/{campaign_id}",
            })
    return findings


def merge_preflight(result: Dict[str, Any], extra: List[Dict[str, Any]]) -> Dict[str, Any]:
    findings = list(result.get("findings") or []) + list(extra or [])
    blocker_count = sum(1 for finding in findings if finding.get("severity") == "blocker")
    warning_count = sum(1 for finding in findings if finding.get("severity") == "warning")
    merged = dict(result)
    merged["findings"] = findings
    merged["blocker_count"] = blocker_count
    merged["warning_count"] = warning_count
    merged["ready"] = blocker_count == 0
    return merged


def categorize_finding(severity: str) -> str:
    if severity == "blocker":
        return "critical"
    if severity == "warning":
        return "warning"
    if severity == "pass":
        return "passed"
    return "not_checked"


def present_preflight(result: Dict[str, Any]) -> Dict[str, Any]:
    findings = []
    for finding in result.get("findings") or []:
        item = dict(finding)
        item["category"] = item.get("category") or categorize_finding(item.get("severity"))
        findings.append(item)
    return {
        **result,
        "findings": findings,
        "guarantee": False,
        "disclaimer": "Readiness checks do not guarantee inbox placement.",
    }


def sanitize_feedback_context(context: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Drop credentials, mailbox secrets, and email content from feedback context."""
    if not isinstance(context, dict):
        return {}
    return _sanitize_value(context)


def extract_json_object(raw: str) -> Dict[str, Any]:
    text = (raw or "").strip()
    text = re.sub(r"^```[a-z]*\n?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\n?```$", "", text).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("The analysis did not return structured data.")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("The analysis did not return a JSON object.")
    return data


def empty_business_analysis(source_urls: Optional[List[str]] = None) -> Dict[str, Any]:
    unknown = [
        "company_name",
        "industry",
        "business_model",
        "business_description",
        "products_and_services",
        "value_proposition",
        "target_industries",
        "target_job_titles",
        "target_company_sizes",
        "target_locations",
        "customer_pain_points",
        "suggested_outreach_goals",
        "suggested_email_tone",
        "suggested_call_to_action",
    ]
    return {
        "company_name": "",
        "industry": "",
        "business_model": "",
        "business_description": "",
        "products_and_services": [],
        "value_proposition": "",
        "target_industries": [],
        "target_job_titles": [],
        "target_company_sizes": [],
        "target_locations": [],
        "customer_pain_points": [],
        "suggested_outreach_goals": [],
        "suggested_email_tone": "",
        "suggested_call_to_action": "",
        "source_urls": source_urls or [],
        "unknown_fields": unknown,
        "fact_fields": [],
        "recommendation_fields": [
            "suggested_outreach_goals",
            "suggested_email_tone",
            "suggested_call_to_action",
        ],
    }


def coerce_analysis(payload: Dict[str, Any], source_urls: List[str], observed_text: str) -> Dict[str, Any]:
    """Keep only supported fields and mark values the page text does not contain."""
    base = empty_business_analysis(source_urls)
    observed = (observed_text or "").lower()
    fact_fields = []
    string_fields = (
        "company_name",
        "industry",
        "business_model",
        "business_description",
        "value_proposition",
        "suggested_email_tone",
        "suggested_call_to_action",
    )
    list_fields = (
        "products_and_services",
        "target_industries",
        "target_job_titles",
        "target_company_sizes",
        "target_locations",
        "customer_pain_points",
        "suggested_outreach_goals",
    )
    unknown = set(base["unknown_fields"])
    for field in string_fields:
        value = _clean(payload.get(field))
        if not value:
            continue
        if field.startswith("suggested_") or _supported_by_text(value, observed):
            base[field] = value[:2000]
            unknown.discard(field)
            if not field.startswith("suggested_"):
                fact_fields.append(field)
    for field in list_fields:
        values = payload.get(field) or []
        if not isinstance(values, list):
            continue
        kept = []
        for item in values:
            text = _clean(item)
            if not text:
                continue
            if field.startswith("suggested_") or _supported_by_text(text, observed):
                kept.append(text[:300])
        if kept:
            base[field] = _unique(kept)[:12]
            unknown.discard(field)
            if not field.startswith("suggested_"):
                fact_fields.append(field)
    base["unknown_fields"] = sorted(unknown)
    base["fact_fields"] = fact_fields
    base["source_urls"] = source_urls
    return base


def heuristic_analysis(title: str, description: str, source_urls: List[str]) -> Dict[str, Any]:
    """Use visible page metadata only. Everything else stays unknown."""
    payload = empty_business_analysis(source_urls)
    name = _clean(re.split(r"[|\-–—]", title or "")[0])
    summary = _clean(description)
    observed = f"{title}\n{description}"
    if name:
        payload["company_name"] = name[:200]
    if summary:
        payload["business_description"] = summary[:2000]
    return coerce_analysis(payload, source_urls, observed)


def demo_payload() -> Dict[str, Any]:
    return {
        "label": "Demonstration data",
        "isolated": True,
        "sends_email": False,
        "uses_external_credits": False,
        "business_profile": {
            "company_name": "Northwind Outreach Demo",
            "industry": "B2B SaaS",
            "value_proposition": "Helps revenue teams find relevant accounts.",
            "example": True,
        },
        "campaign": {
            "name": "Demo: first outbound campaign",
            "status": "demonstration",
            "objective": "Book sales meetings",
        },
        "prospects": [
            {
                "name": "Avery Quinn",
                "title": "Founder",
                "company": "Example Signal Co",
                "email": "avery.quinn@example.com",
                "location": "United States",
                "industry": "B2B SaaS",
                "company_size": "10-50",
                "source": "demonstration",
                "why": "This sample prospect is a founder of a B2B SaaS company in the United States with 10-50 employees.",
            }
        ],
        "research": [
            {
                "prospect": "Avery Quinn",
                "summary": "Sample research: the company describes itself as a B2B SaaS product for sales teams.",
                "sources": ["https://example.com"],
            }
        ],
        "emails": [
            {
                "subject": "Idea for Example Signal Co",
                "body": "Hi Avery,\n\nThis is sample copy for the demonstration campaign. It will not be sent.\n\nBest,\nDemo sender",
                "approved": False,
            }
        ],
        "preflight": {
            "ready": False,
            "disclaimer": "Sample checks only. Demo mode cannot launch or send email.",
            "findings": [
                {
                    "check": "demo_isolation",
                    "title": "Demonstration campaign",
                    "severity": "blocker",
                    "category": "critical",
                    "message": "This campaign is synthetic. Launch stays disabled so no email is sent and no external credit is used.",
                }
            ],
        },
        "analytics": {
            "sent": 0,
            "replies": 0,
            "label": "Sample analytics. These numbers are not written to campaign reporting.",
        },
    }


def assert_demo_action_allowed(action: str) -> None:
    blocked = {"send", "launch", "discover", "research", "generate"}
    if action in blocked:
        raise PermissionError(
            "Demo mode cannot send email, contact prospects, or consume external lead and AI credits."
        )


def _item(item_id, title, description, complete, path, action):
    return {
        "id": item_id,
        "title": title,
        "description": description,
        "complete": bool(complete),
        "action_path": path,
        "action_label": action,
    }


def _match_patterns(text: str, patterns) -> List[str]:
    found = []
    for pattern, label in patterns:
        if re.search(pattern, text, flags=re.IGNORECASE):
            found.append(label)
    return found


def _pain_points(text: str) -> List[str]:
    found = []
    for match in re.finditer(r"\b(?:need|needs|struggling with|challenge with|problem with)\s+([^.]{8,120})", text, flags=re.IGNORECASE):
        found.append(re.sub(r"\s+", " ", match.group(0)).strip())
    return _unique(found)[:5]


def _unique(values: Iterable[str]) -> List[str]:
    seen = set()
    result = []
    for value in values:
        key = value.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def _overlaps(value: str, options: Iterable[str]) -> bool:
    if not value:
        return False
    haystack = value.lower()
    for option in options:
        needle = _clean(option).lower()
        if needle and (needle in haystack or haystack in needle):
            return True
    return False


def _join_reasons(reasons: List[str]) -> str:
    if len(reasons) == 1:
        return reasons[0]
    return ", ".join(reasons[:-1]) + f" and {reasons[-1]}"


def _and_tail(reasons: List[str], title_reason: bool) -> str:
    rest = reasons[1:] if title_reason else reasons
    if not rest:
        return ""
    return ", and " + _join_reasons(rest)


def _supported_by_text(value: str, observed: str) -> bool:
    token = _clean(value).lower()
    if len(token) < 3:
        return False
    return token in observed


def _sanitize_value(value: Any, depth: int = 0) -> Any:
    if depth > 4:
        return None
    if isinstance(value, dict):
        cleaned = {}
        for key, item in value.items():
            if str(key).lower().replace("-", "_") in SENSITIVE_CONTEXT_KEYS:
                continue
            cleaned[str(key)[:80]] = _sanitize_value(item, depth + 1)
        return cleaned
    if isinstance(value, list):
        return [_sanitize_value(item, depth + 1) for item in value[:20]]
    if isinstance(value, str):
        return value[:500]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)[:200]
