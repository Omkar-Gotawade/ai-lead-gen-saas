"""Human SDR Copywriter Agent — AI email generation service.

Three-stage pipeline:
  1. Subject Agent   → generates 5 subject options, scores each, picks best
  2. Copywriter Agent → writes a 70–110 word SDR-style cold email body
  3. Quality Checker  → scores human/spam/AI risk; rewrites if thresholds fail

OpenRouter infrastructure (headers, retry, fallback models) is unchanged.
The existing Lead Research Agent (Gemini) is called upstream by the route layer
and its notes arrive here via lead.research_notes — completely untouched.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import re
import time
from typing import Any, Dict, List, Optional

import requests
from pydantic import BaseModel, Field

from app.config import settings
from app.models.lead import Lead

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

class SubjectCandidate(BaseModel):
    """A single subject line candidate with scoring."""
    subject: str
    curiosity_score: int  # 0–10
    human_score: int      # 0–10
    reason: str


class EmailQualityReport(BaseModel):
    """Quality assessment from the Quality Checker Agent."""
    human_score: int            # 0–100
    personalization_score: int  # 0–100
    spam_risk: int              # 0–100
    sounds_ai_generated: bool
    factuality_passed: bool = True
    unsupported_claims: List[str] = Field(default_factory=list)


class GeneratedEmail(BaseModel):
    """Generated email with body, subject and A/B metadata."""
    subject: str
    body: str
    # A/B test metadata
    email_angle: Optional[str] = None          # pain_point|curiosity|question|case_study|direct
    word_count: Optional[int] = None
    tone: Optional[str] = None
    selected_subject: Optional[str] = None
    alternative_subjects: Optional[List[str]] = None
    quality_report: Optional[Dict[str, Any]] = None
    unsupported_claims: List[str] = Field(default_factory=list)
    fallback_used: bool = False
    review_required: bool = False
    review_reasons: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Banned content lists
# ---------------------------------------------------------------------------

# Phrases that make emails feel generic or AI-written
BANNED_PHRASES = [
    "i came across your profile",
    "i came across your company",
    "i hope this email finds you well",
    "wanted to reach out",
    "my aim is to",
    "explore how we might",
    "align with your objectives",
    "thought i'd reach out",
    "i'd love to chat",
    "cutting-edge",
    "industry-leading",
    "revolutionize",
    "game-changing",
    "leverage",
    "synergy",
    "paradigm shift",
    "best-in-class",
    "must be a huge undertaking",
    "must be challenging",
    "are you ever finding it difficult",
    "ensuring consistent messaging",
    "optimizing campaign performance",
    "resonates and delivers",
    "measurable results",
    "fragmented effort",
    "unified brand voice",
    # New additions from spec
    "given your focus on",
    "i was impressed by",
    "in today's competitive landscape",
    "revolutionary",
    "transform",
    "unlock",
    "seamless",
    "enhance",
    "optimize",
    "maximize",
    "powerful solution",
    "tailored solution",
]

# Corporate jargon that inflates spam risk
CORPORATE_JARGON = [
    "ensuring consistent",
    "measurable results",
    "fragmented effort",
    "unified brand voice",
    "must be a huge",
    "must be challenging",
    "resonate and deliver",
    "massive scale",
    "huge undertaking",
]


# ---------------------------------------------------------------------------
# OpenRouter infrastructure (unchanged from original)
# ---------------------------------------------------------------------------

def _normalize_text_for_match(value: str) -> str:
    """Normalize text for robust fuzzy containment checks."""
    if not value:
        return ""
    normalized = value.lower()
    return re.sub(r"[^a-z0-9]", "", normalized)


def _body_mentions_company(body: str, company: str) -> bool:
    """Return True when the body references the company despite punctuation/spacing variance."""
    body_lower = (body or "").lower()
    company_lower = (company or "").lower().strip()
    if not company_lower:
        return True
    if company_lower in body_lower:
        return True
    body_norm = _normalize_text_for_match(body_lower)
    company_norm = _normalize_text_for_match(company_lower)
    return bool(company_norm and company_norm in body_norm)


def _strip_postscript(body: str) -> str:
    """Remove trailing postscript (P.S.) blocks from generated content."""
    if not body:
        return body
    return re.sub(r"\n\s*(p\.?\s*s\.?\s*:?).*$", "", body, flags=re.IGNORECASE | re.DOTALL).strip()


def _build_openrouter_headers() -> Dict[str, str]:
    headers = {
        "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    if settings.OPENROUTER_HTTP_REFERER:
        headers["HTTP-Referer"] = settings.OPENROUTER_HTTP_REFERER
    if settings.OPENROUTER_APP_NAME:
        headers["X-Title"] = settings.OPENROUTER_APP_NAME
    return headers


def _parse_retry_delay(response: requests.Response, attempt: int) -> float:
    retry_after = response.headers.get("Retry-After")
    if retry_after:
        try:
            return max(1.0, float(retry_after))
        except ValueError:
            pass
    return min(20.0, 2.0 ** attempt)


_GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

_GROQ_TASK_CONFIG: Dict[str, Dict[str, Any]] = {
    "subject": {"max_completion_tokens": 1800, "temperature": 0.4},
    "email": {"max_completion_tokens": 4000, "temperature": 0.4},
    "quality": {"max_completion_tokens": 1200, "temperature": 0.2},
    "followup": {"max_completion_tokens": 4000, "temperature": 0.4},
    "sequence": {"max_completion_tokens": 4000, "temperature": 0.4},
    "website": {"max_completion_tokens": 2000, "temperature": 0.2},
}


def _request_groq_completion(prompt: str, task: str = "email") -> str:
    """Request a chat completion from Groq with task-specific parameters."""
    api_key = (settings.GROQ_API_KEY or "").strip()
    if not api_key:
        raise ValueError("GROQ_API_KEY not configured")

    model_id = (settings.GROQ_MODEL or "openai/gpt-oss-20b").strip()
    task_cfg = _GROQ_TASK_CONFIG.get(task, _GROQ_TASK_CONFIG["email"])
    payload = {
        "model": model_id,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": task_cfg["temperature"],
        "max_completion_tokens": task_cfg["max_completion_tokens"],
        "reasoning_effort": "low",
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    max_attempts = 2
    last_error: Optional[str] = None

    for attempt in range(max_attempts):
        try:
            response = requests.post(
                _GROQ_API_URL,
                headers=headers,
                json=payload,
                timeout=60,
            )

            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                remaining = response.headers.get("x-ratelimit-remaining-requests")
                logger.warning(
                    "Groq rate limit hit (HTTP 429) for model=%s task=%s retry_after=%s remaining_requests=%s",
                    model_id,
                    task,
                    retry_after,
                    remaining,
                )
                raise ValueError(f"Groq rate limit hit (HTTP 429) for model '{model_id}'")

            if response.status_code >= 500:
                last_error = f"HTTP {response.status_code}"
                logger.warning(
                    "Groq server error (%s) for model=%s task=%s (attempt %d/%d)",
                    response.status_code,
                    model_id,
                    task,
                    attempt + 1,
                    max_attempts,
                )
                if attempt < max_attempts - 1:
                    time.sleep(1.0)
                    continue
                raise ValueError(f"Groq server error after {max_attempts} attempts: {last_error}")

            response.raise_for_status()
            data = response.json()
            choices = data.get("choices") or []
            if not choices:
                raise ValueError("Groq returned no choices")

            choice = choices[0]
            finish_reason = choice.get("finish_reason")
            if finish_reason == "length":
                raise ValueError(f"Groq response truncated (finish_reason=length) for task={task}")

            message = choice.get("message") or {}
            content = (message.get("content") or "").strip()
            if not content:
                raise ValueError("Groq returned empty content")
            return content

        except requests.RequestException as exc:
            last_error = str(exc)
            logger.warning(
                "Groq request error for model=%s task=%s (attempt %d/%d): %s",
                model_id,
                task,
                attempt + 1,
                max_attempts,
                exc,
            )
            if attempt < max_attempts - 1:
                time.sleep(1.0)
                continue
            raise ValueError(f"Groq request failed after {max_attempts} attempts: {last_error}") from exc

    raise ValueError(f"Groq request failed after {max_attempts} attempts: {last_error}")


def _request_openrouter_completion_impl(prompt: str) -> str:
    url = "https://openrouter.ai/api/v1/chat/completions"
    candidate_models: List[str] = []
    if settings.OPENROUTER_MODEL and settings.OPENROUTER_MODEL.strip():
        candidate_models.append(settings.OPENROUTER_MODEL.strip())

    fallback_raw = (settings.OPENROUTER_FALLBACK_MODELS or "").strip()
    if fallback_raw:
        for model in fallback_raw.split(","):
            model_id = model.strip()
            if model_id and model_id not in candidate_models:
                candidate_models.append(model_id)

    if not candidate_models:
        raise ValueError("No OpenRouter models configured. Set OPENROUTER_MODEL.")

    max_retries = 4
    last_error: Optional[str] = None
    rate_limited_models: List[str] = []

    for model_id in candidate_models:
        payload = {
            "model": model_id,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.75,
        }

        model_rate_limited = False
        for attempt in range(max_retries):
            try:
                response = requests.post(
                    url,
                    headers=_build_openrouter_headers(),
                    json=payload,
                    timeout=60,
                )

                if response.status_code == 404:
                    response_text = (response.text or "").lower()
                    if "no endpoints found" in response_text:
                        last_error = f"OpenRouter model '{model_id}' is unavailable for this account."
                        logger.warning(last_error)
                        break

                if response.status_code == 429:
                    model_rate_limited = True
                    delay_seconds = _parse_retry_delay(response, attempt)
                    logger.warning(
                        "OpenRouter rate limited model %s (attempt %s/%s). Retrying in %.1fs.",
                        model_id, attempt + 1, max_retries, delay_seconds,
                    )
                    if attempt < max_retries - 1:
                        time.sleep(delay_seconds)
                    continue

                response.raise_for_status()
                data = response.json()
                choices = data.get("choices") or []
                if not choices:
                    raise ValueError("OpenRouter returned no choices")
                message = choices[0].get("message") or {}
                content = (message.get("content") or "").strip()
                if not content:
                    raise ValueError("OpenRouter returned empty content")
                return content

            except requests.RequestException as exc:
                last_error = f"{model_id}: {exc}"
                if attempt >= max_retries - 1:
                    break
                time.sleep(min(20.0, 2.0 ** attempt))

        if model_rate_limited:
            rate_limited_models.append(model_id)
            continue

    if rate_limited_models:
        raise ValueError(
            "OpenRouter rate limit hit for all configured models: "
            + ", ".join(rate_limited_models)
        )

    raise ValueError(f"OpenRouter request failed after {max_retries} attempts: {last_error}")


def _request_openrouter_completion(prompt: str, task: str = "email") -> str:
    """Dispatch LLM completion to Groq (when configured) or OpenRouter without silent fallback."""
    if (settings.GROQ_API_KEY or "").strip():
        return _request_groq_completion(prompt, task=task)
    if (settings.OPENROUTER_API_KEY or "").strip():
        return _request_openrouter_completion_impl(prompt)
    raise ValueError("No AI email provider configured (set GROQ_API_KEY or OPENROUTER_API_KEY)")


def _call_completion(prompt: str, task: str = "email") -> str:
    """Invoke _request_openrouter_completion while preserving 1-arg test mocks."""
    try:
        sig = inspect.signature(_request_openrouter_completion)
        accepts_task = "task" in sig.parameters or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )
    except (TypeError, ValueError):
        accepts_task = False

    if accepts_task:
        return _request_openrouter_completion(prompt, task=task)
    return _request_openrouter_completion(prompt)


# ---------------------------------------------------------------------------
# Existing quality helpers (unchanged — used as final rule-based safety net)
# ---------------------------------------------------------------------------

def _extract_lead_research_signals(lead: Lead) -> List[str]:
    """Collect concrete research signals from lead fields and enrichment JSON."""
    signals: List[str] = []

    if lead.linkedin_url:
        signals.append(f"LinkedIn URL: {lead.linkedin_url}")
    if lead.linkedin_headline:
        signals.append(f"LinkedIn headline: {lead.linkedin_headline}")
    if lead.job_title:
        signals.append(f"Job title: {lead.job_title}")
    if lead.seniority:
        signals.append(f"Seniority: {lead.seniority}")
    if lead.company_size:
        signals.append(f"Company size: {lead.company_size}")

    enriched = lead.enriched_data if isinstance(lead.enriched_data, dict) else None
    if enriched:
        preferred_keys = [
            "company_domain", "company_summary", "industry", "pain_points",
            "key_insights", "funding", "hiring", "tech_stack", "tools",
            "recent_news", "signals",
        ]
        for key in preferred_keys:
            value = enriched.get(key)
            if not value:
                continue
            if isinstance(value, list):
                cleaned = [str(v).strip() for v in value if str(v).strip()]
                if cleaned:
                    signals.append(f"{key}: {', '.join(cleaned[:5])}")
            elif isinstance(value, (str, int, float)):
                text = str(value).strip()
                if text:
                    signals.append(f"{key}: {text}")

    deduped: List[str] = []
    seen = set()
    for signal in signals:
        norm = signal.lower()
        if norm not in seen:
            seen.add(norm)
            deduped.append(signal)

    return deduped


def _check_email_quality(email: GeneratedEmail, lead: Lead) -> List[str]:
    """
    Rule-based quality validation. Returns list of issues (empty = passes).
    Used as the final safety net after the LLM Quality Checker stage.
    """
    issues = []
    body_lower = email.body.lower()

    for phrase in BANNED_PHRASES:
        if phrase in body_lower:
            issues.append(f"Contains banned phrase: '{phrase}'")

    if re.search(r"(^|\n)\s*p\.?\s*s\.?\s*:?,?", email.body, flags=re.IGNORECASE):
        issues.append("Contains postscript (P.S.) which is not allowed")

    body_without_sig = re.sub(r"Best regards,.*$", "", email.body, flags=re.DOTALL | re.IGNORECASE)
    word_count = len(body_without_sig.split())
    if word_count < 30:
        issues.append(f"Too short: {word_count} words (minimum 30)")
    elif word_count > 150:
        issues.append(f"Too long: {word_count} words (maximum 150)")

    if lead.first_name and lead.first_name.lower() not in body_lower:
        issues.append(f"Lead's first name '{lead.first_name}' not used in email body")

    if lead.company and not _body_mentions_company(email.body, lead.company):
        issues.append(f"Company name '{lead.company}' not mentioned in email")

    research_signals = _extract_lead_research_signals(lead)
    research_corpus = "\n".join([lead.research_notes or ""] + research_signals).strip()
    if research_corpus:
        research_lower = research_corpus.lower()
        has_specific_reference = False

        numbers_in_research = re.findall(r"\b\d+\b", research_corpus)
        for num in numbers_in_research:
            if num in email.body:
                has_specific_reference = True
                break

        tools = ["salesforce", "outreach", "sendgrid", "linkedin", "series a", "series b",
                 "hiring", "raised", "funding"]
        for tool in tools:
            if tool in research_lower and tool in body_lower:
                has_specific_reference = True
                break

        if not has_specific_reference:
            issues.append(
                "Research context available but email doesn't reference specific details "
                "(numbers, tools, events)"
            )

    has_question = "?" in email.body
    action_words = ["call", "chat", "meeting", "discuss", "talk", "connect", "demo",
                    "walkthrough", "conversation"]
    has_action = any(word in body_lower for word in action_words)
    if not has_question and not has_action:
        issues.append("Missing clear call-to-action (no question or action words)")

    sentences = [s.strip() for s in email.body.replace("?", ".").replace("!", ".").split(".") if s.strip()]
    if sentences:
        avg_words_per_sentence = sum(len(s.split()) for s in sentences) / len(sentences)
        if avg_words_per_sentence > 18:
            issues.append(f"Sentences too long (avg {avg_words_per_sentence:.1f} words, keep under 18)")

    for jargon in CORPORATE_JARGON:
        if jargon in body_lower:
            issues.append(f"Contains corporate jargon: '{jargon}'")

    return issues


# ---------------------------------------------------------------------------
# Stage 1 — Subject Agent
# ---------------------------------------------------------------------------

_SUBJECT_AGENT_PROMPT_TEMPLATE = """\
You are a Subject Line Specialist writing cold email subjects for a B2B SaaS SDR.

LEAD CONTEXT:
- Name: {first_name} {last_name}
- Company: {company}
- Title: {title}
- Research notes: {research_snippet}

YOUR TASK:
Generate exactly 5 subject line options for this cold email.

STRICT RULES:
- 2 to 5 words only
- Under 50 characters
- Lowercase preferred
- Curiosity-focused — make the recipient want to open
- No clickbait, no emojis, no exclamation marks
- Zero sales words (no: offer, deal, pricing, solution, ROI, revenue, growth, boost, scale)
- Sound like a real person sending from Gmail, not a marketing blast

BAD EXAMPLES (never write like this):
- "Increase Sales With AI"
- "Transform Your Outreach Process"
- "TCS NVIDIA Partnership Update"
- "Unlock Your Revenue Potential"

GOOD EXAMPLES (write like this):
- "quick question"
- "idea for {company}"
- "noticed the expansion"
- "scaling your team?"
- "quick thought"
- "saw this about {company}"
- "curious about your stack"

RESPOND IN THIS EXACT JSON FORMAT (no markdown, no extra text):
[
  {{"subject": "...", "curiosity_score": 8, "human_score": 9, "reason": "..."}},
  {{"subject": "...", "curiosity_score": 7, "human_score": 8, "reason": "..."}},
  {{"subject": "...", "curiosity_score": 9, "human_score": 9, "reason": "..."}},
  {{"subject": "...", "curiosity_score": 6, "human_score": 7, "reason": "..."}},
  {{"subject": "...", "curiosity_score": 8, "human_score": 8, "reason": "..."}}
]
"""


def _parse_subject_candidates(raw: str) -> List[SubjectCandidate]:
    """Parse JSON array of subject candidates, tolerating markdown fences."""
    text = raw.strip()
    # Strip markdown code fences if present
    text = re.sub(r"^```[a-z]*\n?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\n?```$", "", text)
    text = text.strip()

    # Extract first JSON array found
    match = re.search(r"\[.*\]", text, flags=re.DOTALL)
    if not match:
        raise ValueError(f"Subject Agent returned no JSON array: {raw[:200]}")

    data = json.loads(match.group())
    candidates = []
    for item in data:
        candidates.append(SubjectCandidate(
            subject=str(item.get("subject", "")).strip(),
            curiosity_score=int(item.get("curiosity_score", 5)),
            human_score=int(item.get("human_score", 5)),
            reason=str(item.get("reason", "")),
        ))
    return candidates


def _run_subject_agent(
    lead: Lead,
    product_description: str,
    research_notes: Optional[str],
) -> tuple[str, List[str]]:
    """
    Stage 1: Generate 5 subject candidates, score them, return best + alternatives.

    Returns:
        (selected_subject, alternative_subjects)
    """
    company = lead.company or "your company"
    first_name = lead.first_name or ""
    last_name = lead.last_name or ""
    title = lead.title or lead.job_title or ""

    # Give the Subject Agent a short research snippet (first 200 chars)
    research_snippet = ""
    if research_notes:
        for line in research_notes.splitlines():
            cleaned = line.strip().lstrip("- ").strip()
            if cleaned and not cleaned.lower().startswith("research fallback"):
                research_snippet = cleaned[:200]
                break

    prompt = _SUBJECT_AGENT_PROMPT_TEMPLATE.format(
        first_name=first_name,
        last_name=last_name,
        company=company,
        title=title,
        research_snippet=research_snippet or "No specific recent activity found.",
    )

    raw = _call_completion(prompt, task="subject")
    candidates = _parse_subject_candidates(raw)

    if not candidates:
        # Deterministic fallback
        return f"quick question for {company}", []

    # Pick highest combined score
    candidates.sort(key=lambda c: c.curiosity_score + c.human_score, reverse=True)
    selected = candidates[0].subject
    alternatives = [c.subject for c in candidates[1:] if c.subject and c.subject != selected]

    return selected, alternatives


# ---------------------------------------------------------------------------
# Stage 2 — Human SDR Copywriter Agent
# ---------------------------------------------------------------------------

_COPYWRITER_AGENT_PROMPT_TEMPLATE = """\
You are an experienced SDR. You write every cold email yourself. \
You never use templates. \
You write the way you'd text a colleague: direct, natural, no fluff.

EVIDENCE HIERARCHY (strictly obey this order of truth):
1. RESEARCH NOTES: Primary source of truth for prospect-specific facts, events, and signals.
2. EXPLICITLY VERIFIED ENRICHMENT SIGNALS: Usable ONLY when directly supported by the supplied enrichment fields.
3. PRODUCT DESCRIPTION: Source of truth for all offering, feature, and capability claims.
4. COMPANY NAME, JOB TITLE, INDUSTRY, LOCATION, COMPANY SIZE: Context only — NOT evidence of recent events, priorities, or pain points.

STRICT FACTUALITY RULES — NEVER INVENT:
- Company location or headquarters (unless explicitly stated in LEAD CONTEXT or RESEARCH NOTES).
- Funding rounds, hiring, product launches, or partnerships.
- Business challenges, internal priorities, or buying intent.
- Product features, integrations, or performance results (e.g. ROI percentages, time saved, customer metrics) not in PRODUCT DESCRIPTION.
- When evidence is limited, write a natural, concise, honest email instead of fabricating personalization.

LEAD CONTEXT (context only):
Name: {first_name} {last_name}
Company: {company}
Title: {title}
Industry: {industry}
Company size: {company_size}
Location: {location}

RESEARCHED BUYING SIGNAL (use ONLY if specific and supported by research notes):
{best_email_opener}

BUYING SIGNAL TYPE: {recommended_email_angle}

RESEARCH NOTES (source of truth for prospect-specific facts):
{research_notes}

ENRICHMENT SIGNALS (verified enrichment fields):
{enrichment_signals}

EMAIL CONTEXT (source of truth for offering claims):
Product/Service: {product_description}
Your name (sign off with FIRST NAME ONLY): {sender_first_name}
Selected subject line: {subject}

EMAIL STRUCTURE — follow this exactly:
Hi {first_name},
[blank line]
Line 1: Use the RESEARCHED BUYING SIGNAL or a specific verified fact from RESEARCH NOTES if available. \
If no specific signal or research note exists, open honestly and naturally based on their role/company context \
without inventing any recent event, news, or pain point. \
NEVER start with "I noticed your company" or generic openers.
[blank line]
Line 2: Connect naturally to a relevant workflow or problem without fabricating internal company challenges. One sentence.
[blank line]
Line 3: What you offer — describe it in plain words based ONLY on: "{product_description}". One or two sentences max. Do NOT invent features, integrations, or metrics.
[blank line]
Line 4: Low-pressure CTA. One short question. Examples: "Worth a quick chat?", "Open to a 10-min call?", "Curious to hear your take?"
[blank line]
{sender_first_name}

WORD COUNT RULE: Total email body must be 70–110 words (or shorter and concise if evidence is limited). Count carefully.

WRITING STYLE:
- Sound like you typed this in Gmail, not built it in a tool
- Short sentences (10–15 words ideal, 20 max)
- Casual but not sloppy
- Slightly imperfect is fine — perfect grammar feels AI-written
- No paragraphs longer than 2 sentences

NEVER USE:
- "I hope this email finds you well"
- "I noticed your company"
- "Given your focus on"
- "I was impressed by"
- "I came across"
- "In today's competitive landscape"
- revolutionary / cutting-edge / transform / unlock / leverage / seamless
- game-changing / enhance / optimize / maximize / powerful solution / tailored solution
- Any corporate jargon or marketing language
- Long paragraphs
- P.S. sections

BAD EMAIL (never write like this):
Hi John,
Given your company's focus on revolutionary AI transformation, I thought you might be \
interested in our cutting-edge platform that can optimize your workflow and leverage your \
existing data to seamlessly enhance team performance.
Let me know if you'd like to connect!
Best,
Alex

GOOD EMAIL (write like this - note how natural and casual it is):
Hi John,
Saw TCS recently partnered with NVIDIA to build an industrial metaverse center.
At that scale, coordinating logistics across a growing team gets messy fast.
We help companies automate their supply chain data so you aren't doing manual data entry.
Worth a quick chat?
Omkar

CRITICAL RULE: The GOOD EMAIL above is just an example of the casual TONE and FORMAT. \
You MUST pitch the actual product described in your EMAIL CONTEXT: "{product_description}". \
DO NOT copy the product pitched in the GOOD EMAIL example or its facts.

OUTPUT ONLY THE EMAIL BODY — no subject line, no JSON, no explanation. \
Start with "Hi {first_name}," and end with just your first name on its own line.
"""


def _count_body_words(body: str) -> int:
    """Count words in body excluding the final signature line."""
    sig_pattern = re.compile(r"\n\s*\w+\s*$")
    cleaned = sig_pattern.sub("", body).strip()
    return len(cleaned.split())


def _get_buying_signal_context(lead: Lead) -> tuple[str, str]:
    """Extract best_email_opener and recommended_email_angle from structured research.

    Priority:
        1. recommended_signal (4-dimension weighted rank #1) — highest quality
        2. best_email_openers[0] (Gemini-generated, pre-ranked)
        3. best_email_opener (legacy single field)

    Returns:
        (best_email_opener, recommended_email_angle)
        Both may be empty strings if not available.
    """
    try:
        enriched = lead.enriched_data if isinstance(lead.enriched_data, dict) else {}
        bsr = enriched.get("buying_signals_result")
        if not isinstance(bsr, dict):
            return "", ""

        angle = (bsr.get("recommended_email_angle") or "").strip()

        # Prefer the headline of the weighted rank-#1 recommended_signal
        rec = bsr.get("recommended_signal")
        if isinstance(rec, dict):
            # Use the pre-built openers list whose #1 is calibrated to recommended_signal
            openers = bsr.get("best_email_openers") or []
            opener = (openers[0] if openers else "").strip()
            if not opener:
                # Build a quick opener from the signal headline
                headline = (rec.get("headline") or "").strip()
                if headline:
                    opener = f"Saw {headline}"
            if opener:
                return opener, angle

        # Fallback: plain best_email_opener (backward-compat)
        opener = (bsr.get("best_email_opener") or "").strip()
        return opener, angle

    except Exception:
        pass
    return "", ""


def _run_copywriter_agent(
    lead: Lead,
    sender_name: str,
    product_description: str,
    subject: str,
    research_notes: Optional[str],
) -> str:
    """
    Stage 2: Write the email body. Returns raw body string.
    """
    first_name = lead.first_name or "there"
    last_name = lead.last_name or ""
    company = lead.company or "your company"
    title = lead.title or lead.job_title or "your role"
    industry = lead.industry or ""
    company_size = lead.company_size or ""
    location = lead.location or ""

    # First name only for signature (feels more human)
    sender_first_name = sender_name.split()[0] if sender_name else sender_name

    notes_text = (research_notes or "No research notes available.").strip()

    enrichment_signals = _extract_lead_research_signals(lead)
    enrichment_text = (
        "\n".join(f"- {s}" for s in enrichment_signals) if enrichment_signals
        else "No enrichment signals available."
    )

    # Pull the structured buying signal opener (highest priority context)
    best_email_opener, recommended_email_angle = _get_buying_signal_context(lead)

    # If no structured opener, extract the best line from research notes as fallback
    if not best_email_opener and research_notes:
        for line in research_notes.splitlines():
            cleaned = line.strip()
            # Skip meta-lines like "BUYING SIGNALS:" or "COMPANY:" headers
            if cleaned and not cleaned.startswith(("BEST OPENER:", "EMAIL ANGLE:", "BUYING SIGNALS", "COMPANY:", "PRODUCTS", "Research fallback", "[", "-")):
                best_email_opener = cleaned[:300]
                break
        # Also check for explicitly labelled BEST OPENER line
        for line in research_notes.splitlines():
            if line.strip().startswith("BEST OPENER:"):
                best_email_opener = line.strip().removeprefix("BEST OPENER:").strip()
                break

    prompt = _COPYWRITER_AGENT_PROMPT_TEMPLATE.format(
        first_name=first_name,
        last_name=last_name,
        company=company,
        title=title,
        industry=industry,
        company_size=company_size,
        location=location,
        best_email_opener=best_email_opener or "No specific buying signal found — use research notes to create a natural opener.",
        recommended_email_angle=recommended_email_angle or "general",
        research_notes=notes_text,
        enrichment_signals=enrichment_text,
        product_description=product_description,
        sender_first_name=sender_first_name,
        subject=subject,
    )

    return _call_completion(prompt, task="email")


# ---------------------------------------------------------------------------
# Deterministic Factuality & Safe Fallback Helpers
# ---------------------------------------------------------------------------

MAX_REWRITE_ATTEMPTS = 2
HUMAN_SCORE_THRESHOLD = 85
SPAM_RISK_THRESHOLD = 60


_EVENT_CATEGORY_PATTERNS: Dict[str, tuple[str, ...]] = {
    "funding": (
        r"\b(?:closed|raised|secured)\s+(?:a\s+)?(?:seed|series\s+[a-e]|[$€£]\s*[\d,.]+(?:\s*(?:k|m|b|thousand|million|billion))?|[\d,.]+\s*(?:k|m|b|thousand|million|billion)?\s*(?:usd|eur|gbp)|(?:usd|eur|gbp)\s*[\d,.]+(?:\s*(?:k|m|b|thousand|million|billion))?)\b",
        r"\bseries\s+[a-e]\s+(?:funding|round)\b",
        r"\bseed\s+round\b",
        r"\bannounced\s+(?:a|an|its|their|the|new)\s+(?:series\s+[a-e]|seed|funding)\b",
    ),
    "hiring": (
        r"\b(?:actively\s+)?hiring\s+(?:for|multiple|new|\d+|engineers|developers|reps|sdrs|sales|a\s+team)\b",
        r"\bopen\s+roles\s+(?:in|for|across)\b",
        r"\bannounced\s+(?:a|an|its|their|the|new)\s+hiring\b",
    ),
    "expansion": (
        r"\bexpand(?:ing|ed)\s+(?:into|to)\s+[a-z0-9]",
        r"\bopened\s+(?:a\s+)?new\s+office\b",
        r"\bannounced\s+(?:a|an|its|their|the|new)\s+expansion\b",
    ),
    "partnership": (
        r"\bpartnered\s+with\s+[a-z0-9]",
        r"\bpartnership\s+with\s+[a-z0-9]",
        r"\bannounced\s+(?:a|an|its|their|the|new)\s+partnership\b",
    ),
    "launch": (
        r"\b(?:just\s+)?launched\s+(?:a|an|its|their|the|new)\s+[a-z0-9]",
        r"\bannounced\s+(?:a|an|its|their|the|new)\s+launch\b",
    ),
    "acquisition": (
        r"\bacquired\s+[a-z0-9]",
        r"\bannounced\s+(?:a|an|its|their|the|new)\s+acquisition\b",
    ),
}

_NEGATIVE_EVENT_CONTEXT = (
    "no funding",
    "no hiring",
    "not hiring",
    "no recent",
    "none found",
    "without funding",
    "no partnership",
    "no launch",
    "no acquisition",
    "not expanding",
    "no open roles",
    "bootstrapped",
)

_GENERIC_SUBJECT_WORDS = {
    "the", "they", "their", "company", "team", "startup", "firm", "org", "organization",
    "recently", "just", "actively", "currently", "now", "we", "it", "its",
}


_REGION_ALIASES: Dict[str, str] = {
    "european": "europe",
    "asian": "asia",
    "north american": "north america",
    "latin american": "latin america",
    "united kingdom": "uk",
    "u.k.": "uk",
    "united states": "us",
    "u.s.": "us",
    "u.s.a.": "us",
    "usa": "us",
}


def _normalize_region(value: str) -> str:
    """Normalize a region/market name for exact comparison."""
    if not value:
        return ""
    cleaned = re.sub(r"\s+", " ", value.strip().lower()).strip(" .,;")
    cleaned = re.sub(r"^(?:the)\s+", "", cleaned)
    cleaned = re.sub(r"\s+(?:markets?|regions?|areas?)$", "", cleaned).strip()
    return _REGION_ALIASES.get(cleaned, cleaned)


def _normalize_launch_token(word: str) -> str:
    """Normalize a launch object token (simple singularization)."""
    if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _extract_funding_amount_records(text: str) -> List[tuple[str, float]]:
    """Extract normalized (currency, amount) pairs from text (e.g. $10M, $10 million, $10,000,000, €10M)."""
    multipliers = {
        "k": 1_000.0,
        "thousand": 1_000.0,
        "m": 1_000_000.0,
        "million": 1_000_000.0,
        "b": 1_000_000_000.0,
        "billion": 1_000_000_000.0,
    }
    symbol_to_currency = {"$": "USD", "€": "EUR", "£": "GBP"}
    records: List[tuple[str, float]] = []
    pattern = re.compile(
        r"([$€£])\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*(k|m|b|thousand|million|billion)?\b"
        r"|\b(\d+(?:,\d{3})*(?:\.\d+)?)\s*(k|m|b|thousand|million|billion)?\s*(usd|eur|gbp)\b"
        r"|\b(usd|eur|gbp)\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*(k|m|b|thousand|million|billion)?\b",
        flags=re.IGNORECASE,
    )
    for match in pattern.finditer(text):
        if match.group(1):
            currency = symbol_to_currency[match.group(1)]
            num_str = match.group(2)
            unit = (match.group(3) or "").lower()
        elif match.group(4):
            num_str = match.group(4)
            unit = (match.group(5) or "").lower()
            currency = match.group(6).upper()
        else:
            currency = match.group(7).upper()
            num_str = match.group(8)
            unit = (match.group(9) or "").lower()
        try:
            base = float(num_str.replace(",", ""))
        except ValueError:
            continue
        records.append((currency, base * multipliers.get(unit, 1.0)))
    return records


def _split_funding_clauses(sentence: str) -> List[str]:
    """Split a sentence containing multiple funding events into local event clauses."""
    round_regex = r"\b(?:series\s+[a-e]|seed(?=\s+(?:round|funding)))\b"
    raw_parts = re.split(r"\s*(?:,\s+|;\s*)|\s+\band\b\s+", sentence, flags=re.IGNORECASE)
    if len(raw_parts) <= 1:
        return [sentence]

    merged: List[str] = [raw_parts[0]]
    for part in raw_parts[1:]:
        prev = merged[-1]
        prev_has_round = bool(re.search(round_regex, prev, flags=re.IGNORECASE))
        prev_has_amt = bool(_extract_funding_amount_records(prev))
        part_has_round = bool(re.search(round_regex, part, flags=re.IGNORECASE))
        part_has_amt = bool(_extract_funding_amount_records(part))
        part_has_verb = bool(re.search(r"\b(?:raised|closed|secured)\b", part, flags=re.IGNORECASE))

        starts_new_event = (
            (prev_has_round and part_has_round)
            or (prev_has_amt and part_has_amt)
            or (prev_has_round and prev_has_amt and (part_has_round or part_has_amt or part_has_verb))
        )
        if starts_new_event:
            merged.append(part)
        else:
            merged[-1] = f"{prev} and {part}"
    return merged


def _extract_funding_events(
    funding_corpus: str,
    company: Optional[str],
) -> List[Dict[str, Any]]:
    """Extract associated funding event records (company, round, amount, currency)."""
    events: List[Dict[str, Any]] = []
    if not funding_corpus:
        return events

    round_regex = r"\b(series\s+[a-e]|seed(?=\s+(?:round|funding)))\b"
    for line in funding_corpus.splitlines():
        for sub in _split_funding_clauses(line):
            sub_clean = sub.strip()
            if not sub_clean:
                continue
            round_match = re.search(round_regex, sub_clean, flags=re.IGNORECASE)
            round_name = round_match.group(1).lower() if round_match else None
            amount_records = _extract_funding_amount_records(sub_clean)
            if amount_records:
                for currency, amount in amount_records:
                    events.append({
                        "company": company,
                        "round": round_name,
                        "amount": amount,
                        "currency": currency,
                        "raw": sub_clean,
                    })
            else:
                events.append({
                    "company": company,
                    "round": round_name,
                    "amount": None,
                    "currency": None,
                    "raw": sub_clean,
                })
    return events


def _normalize_location(value: str) -> str:
    """Normalize a location string for complete-value comparison."""
    if not value:
        return ""
    cleaned = re.sub(r"\s*,\s*", ", ", value.strip().lower())
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip(" .,;")


def _split_event_clauses(block: str) -> List[str]:
    """Split text into event clauses, attributing relative ', which/who' clauses safely."""
    clauses: List[str] = []
    for sentence in re.split(r"[\n.;]+", block):
        for sub in re.split(r"\b(?:while|whereas|although)\b", sentence, flags=re.IGNORECASE):
            rel_parts = re.split(r",\s*(?:which|who)\b", sub, flags=re.IGNORECASE)
            if len(rel_parts) == 1:
                if sub.strip():
                    clauses.append(sub.strip())
                continue
            head = rel_parts[0].strip()
            if head:
                clauses.append(head)
            # Check if the noun phrase immediately preceding ', which/who' is another entity
            antecedent_match = re.search(r"([A-Z][A-Za-z0-9&.-]*(?:\s+(?:Inc|Corp|LLC|Ltd|Co|AI|Labs))?)\s*$", head)
            antecedent = antecedent_match.group(1).strip() if antecedent_match else ""
            for tail in rel_parts[1:]:
                tail_clean = tail.strip()
                if not tail_clean:
                    continue
                if antecedent:
                    clauses.append(f"{antecedent} {tail_clean}")
                else:
                    clauses.append(tail_clean)
    return clauses


def _segment_belongs_to_company(segment_raw: str, company: Optional[str]) -> bool:
    """Return False if segment attributes the event to a different named company."""
    company_clean = (company or "").strip()
    if not company_clean:
        return True
    if _body_mentions_company(segment_raw, company_clean):
        return True

    actor_match = re.match(
        r"^\s*([A-Z][A-Za-z0-9&.-]*(?:\s+(?:Inc|Corp|LLC|Ltd|Co|AI|Labs|Tech|Technologies|Software|Systems|Group))?)"
        r"\s+(?:has\s+|have\s+|is\s+|are\s+|was\s+)?(?:just\s+|recently\s+|actively\s+)?"
        r"(?:raised|closed|secured|launched|partnered|acquired|announced|hiring|opened|expanded)\b",
        segment_raw.strip(),
    )
    if actor_match:
        actor = actor_match.group(1).strip()
        if actor.lower() not in _GENERIC_SUBJECT_WORDS and not _body_mentions_company(actor, company_clean):
            return False
    return True


def _extract_verified_event_texts(
    notes: str,
    enriched: Optional[Dict[str, Any]],
    company: Optional[str] = None,
) -> Dict[str, List[str]]:
    """Extract concrete, non-negative, company-associated event statements by category."""
    candidate_blocks: List[str] = []
    if notes:
        candidate_blocks.append(notes)

    if enriched:
        for key in ("funding", "hiring", "recent_news", "signals"):
            val = enriched.get(key)
            if isinstance(val, list):
                candidate_blocks.extend(str(item) for item in val if str(item).strip())
            elif isinstance(val, str) and val.strip():
                candidate_blocks.append(val.strip())
        # Fail closed on buying_signals_result (best_email_opener, best_email_openers,
        # and recommended_signal.headline): do not treat generated/summarized signals
        # as verified factual evidence without trusted pipeline provenance.

    categorized: Dict[str, List[str]] = {cat: [] for cat in _EVENT_CATEGORY_PATTERNS}
    for block in candidate_blocks:
        for seg_raw in _split_event_clauses(block):
            seg_clean = seg_raw.lower()
            if not seg_clean:
                continue
            if any(neg in seg_clean for neg in _NEGATIVE_EVENT_CONTEXT):
                continue
            if not _segment_belongs_to_company(seg_raw, company):
                continue
            for category, patterns in _EVENT_CATEGORY_PATTERNS.items():
                if any(re.search(pattern, seg_clean) for pattern in patterns):
                    categorized[category].append(seg_clean)
    return categorized


def _extract_explicit_hq_locations(
    notes: str,
    enriched: Optional[Dict[str, Any]],
) -> List[str]:
    """Extract only explicitly identified company headquarters locations (normalized)."""
    locations: List[str] = []
    if enriched:
        for key in ("headquarters", "hq", "hq_location", "company_hq"):
            val = enriched.get(key)
            if isinstance(val, str) and val.strip():
                norm = _normalize_location(val)
                if norm:
                    locations.append(norm)

    if notes:
        hq_pattern = re.compile(
            r"\b(?:headquartered\s+in|headquarters\s+(?:is\s+|are\s+)?in|hq\s+(?:is\s+)?in|headquarters\s*:)\s+"
            r"([a-z][a-z\s,.-]{1,40}?)(?=\s+(?:and|with|where|which|that)\b|[.;\n]|$)",
            flags=re.IGNORECASE,
        )
        for match in hq_pattern.finditer(notes):
            norm = _normalize_location(match.group(1))
            if norm:
                locations.append(norm)

    return locations


def _build_evidence_corpus(
    lead: Lead,
    product_description: str = "",
    research_notes: Optional[str] = None,
) -> tuple[str, Dict[str, str], List[str], bool]:
    """Build general corpus, categorized event corpora, normalized HQ locations, and event flag."""
    research_signals = _extract_lead_research_signals(lead)
    notes = (research_notes or lead.research_notes or "").strip()
    notes_lower = notes.lower()
    has_non_placeholder_notes = bool(
        notes
        and not notes_lower.startswith("no research notes")
        and not notes_lower.startswith("research fallback")
    )

    enriched = lead.enriched_data if isinstance(lead.enriched_data, dict) else None
    categorized_events = _extract_verified_event_texts(
        notes if has_non_placeholder_notes else "",
        enriched,
        company=lead.company,
    )
    event_corpora = {cat: "\n".join(lines) for cat, lines in categorized_events.items()}
    has_event_evidence = any(bool(lines) for lines in categorized_events.values())

    # Personal lead.location is excluded from general_parts and explicit HQ locations
    # so a lead's personal location never validates company headquarters claims.
    general_parts = [
        lead.company or "",
        lead.title or lead.job_title or "",
        lead.industry or "",
        lead.company_size or "",
        lead.linkedin_headline or "",
        notes if has_non_placeholder_notes else "",
        "\n".join(research_signals),
        product_description or "",
    ]
    explicit_hq_locations = _extract_explicit_hq_locations(
        notes if has_non_placeholder_notes else "",
        enriched,
    )
    return (
        "\n".join(p for p in general_parts if p).lower(),
        event_corpora,
        explicit_hq_locations,
        has_event_evidence,
    )


def _check_deterministic_factuality(
    email_body: str,
    lead: Lead,
    product_description: str = "",
    research_notes: Optional[str] = None,
) -> List[str]:
    """
    Deterministic factuality validation that cannot be bypassed by LLM approval.
    Returns a list of unsupported claim descriptions (empty = passes).
    """
    if not email_body or not email_body.strip():
        return ["Email body is empty."]

    body_lower = email_body.lower()
    corpus, event_corpora, explicit_hq_locations, has_event_evidence = _build_evidence_corpus(
        lead, product_description=product_description, research_notes=research_notes
    )
    funding_corpus = event_corpora.get("funding", "")
    hiring_corpus = event_corpora.get("hiring", "")
    expansion_corpus = event_corpora.get("expansion", "")
    partnership_corpus = event_corpora.get("partnership", "")
    launch_corpus = event_corpora.get("launch", "")
    acquisition_corpus = event_corpora.get("acquisition", "")
    unsupported: List[str] = []

    # 1. Funding claims (associated event-record matching for company, round, amount, currency)
    _amt_expr = (
        r"(?:[$€£]\s*[\d,.]+(?:\s*(?:k|m|b|thousand|million|billion))?"
        r"|[\d,.]+\s*(?:k|m|b|thousand|million|billion)?\s*(?:usd|eur|gbp)"
        r"|(?:usd|eur|gbp)\s*[\d,.]+(?:\s*(?:k|m|b|thousand|million|billion))?)"
    )
    funding_claim_patterns = [
        r"\bseries\s+[a-e]\b",
        r"\bseed\s+(?:round|funding)\b",
        rf"\b(?:raised|closed|secured)\s+{_amt_expr}\b",
        rf"{_amt_expr}\s+(?:raise|funding|round)\b",
        r"\bfunding\s+round\b",
        r"\brecent\s+funding\b",
        r"\bnew\s+funding\b",
        r"\brecent\s+raise\b",
        r"\bjust\s+raised\b",
    ]
    funding_events = _extract_funding_events(funding_corpus, lead.company)
    funding_matches = [m.group(0) for p in funding_claim_patterns if (m := re.search(p, body_lower))]
    if funding_matches:
        if not funding_events:
            for claim_text in funding_matches:
                unsupported.append(f"Unverified funding claim: '{claim_text}'")
        else:
            round_regex = r"\b(series\s+[a-e]|seed(?=\s+(?:round|funding)))\b"
            for sent in re.split(r"[\n.!?]+", body_lower):
                if not any(re.search(p, sent) for p in funding_claim_patterns):
                    continue
                for clause in _split_funding_clauses(sent):
                    if not any(re.search(p, clause) for p in funding_claim_patterns):
                        continue
                    claimed_rounds = set(re.findall(round_regex, clause))
                    claimed_amounts = _extract_funding_amount_records(clause)

                    if len(claimed_rounds) > 1 or len(claimed_amounts) > 1:
                        for rnd in (claimed_rounds or {None}):
                            for cur, amt in (claimed_amounts or [(None, None)]):
                                matched = any(
                                    (rnd is None or ev["round"] == rnd)
                                    and (amt is None or (ev["currency"] == cur and ev["amount"] == amt))
                                    for ev in funding_events
                                )
                                if not matched:
                                    if rnd and rnd not in {ev["round"] for ev in funding_events}:
                                        unsupported.append(f"Unverified funding round: '{rnd}'")
                                    elif amt is not None and (cur, amt) not in {(ev["currency"], ev["amount"]) for ev in funding_events}:
                                        unsupported.append(f"Unverified funding amount: '{cur} {amt:,.0f}'")
                                    else:
                                        unsupported.append(f"Unverified funding claim combination in: '{clause.strip()}'")
                    else:
                        rnd = next(iter(claimed_rounds), None)
                        cur, amt = next(iter(claimed_amounts), (None, None))
                        matched = any(
                            (rnd is None or ev["round"] == rnd)
                            and (amt is None or (ev["currency"] == cur and ev["amount"] == amt))
                            for ev in funding_events
                        )
                        if not matched:
                            if rnd and rnd not in {ev["round"] for ev in funding_events}:
                                unsupported.append(f"Unverified funding round: '{rnd}'")
                            elif amt is not None and (cur, amt) not in {(ev["currency"], ev["amount"]) for ev in funding_events}:
                                unsupported.append(f"Unverified funding amount: '{cur} {amt:,.0f}'")
                            else:
                                unsupported.append(f"Unverified funding claim combination in: '{clause.strip()}'")

    # 2. Hiring / expansion claims (require category-specific verified evidence + detail match)
    hiring_patterns = [
        (r"\bhiring\b", hiring_corpus),
        (r"\bopen\s+roles\b", hiring_corpus),
        (r"\bexpanding\s+(?:into|to|your\s+team)\b", expansion_corpus),
        (r"\bexpanded\s+(?:into|to)\b", expansion_corpus),
        (r"\bnew\s+office\b", expansion_corpus),
        (r"\brecent\s+expansion\b", expansion_corpus),
    ]
    for pattern, cat_corpus in hiring_patterns:
        match = re.search(pattern, body_lower)
        if match:
            if not cat_corpus:
                unsupported.append(f"Unverified hiring/expansion claim: '{match.group(0)}'")
            elif pattern in (r"\bhiring\b", r"\bopen\s+roles\b") and not re.search(pattern, cat_corpus):
                unsupported.append(f"Unverified hiring/expansion claim: '{match.group(0)}'")

    if re.search(r"\bhiring\b|\bopen\s+roles\b", body_lower):
        role_groups = {
            "engineering": (r"\bengineer(?:s|ing)?\b", r"\bdeveloper(?:s)?\b", r"\bswe\b", r"\bdevops\b"),
            "sales": (r"\bsalespeople\b", r"\bsalesperson\b", r"\bsales\s+reps?\b", r"\bsdrs?\b", r"\bbdrs?\b", r"\baccount\s+executives?\b", r"\bsales\b"),
            "marketing": (r"\bmarketing\b", r"\bmarketers?\b"),
            "product": (r"\bproduct\s+managers?\b", r"\bdesigners?\b"),
        }
        hiring_sentences = [
            sent for sent in re.split(r"[\n.!?]+", body_lower)
            if re.search(r"\bhiring\b|\bopen\s+roles\b", sent)
        ]
        hiring_text = " ".join(hiring_sentences)
        claimed_groups = [
            grp for grp, pats in role_groups.items()
            if any(re.search(p, hiring_text) for p in pats)
        ]
        evidenced_groups = [
            grp for grp, pats in role_groups.items()
            if any(re.search(p, hiring_corpus) for p in pats)
        ]
        if claimed_groups and not all(g in evidenced_groups for g in claimed_groups):
            unsupported.append(f"Unverified hiring role detail: '{', '.join(claimed_groups)}'")

    if expansion_corpus:
        exp_pattern = re.compile(
            r"\b(?:expand(?:ing|ed)\s+(?:into|to)|(?:new|opened\s+(?:an|a)?)\s+office\s+in)\s+"
            r"(?:the\s+)?([a-z][a-z\s.-]{1,30}?)(?=[.,;\n]|$|\s+(?:with|and|to|for|recently)\b)"
        )
        evidenced_regions = {
            _normalize_region(m.group(1))
            for m in exp_pattern.finditer(expansion_corpus)
            if _normalize_region(m.group(1))
        }
        for exp_region_match in exp_pattern.finditer(body_lower):
            claimed_region = _normalize_region(exp_region_match.group(1))
            if claimed_region and claimed_region not in evidenced_regions:
                unsupported.append(f"Unverified expansion region detail: '{exp_region_match.group(1).strip()}'")

    # 3. Partnership / launch / acquisition claims (require category-specific verified evidence + detail match)
    event_patterns = [
        (r"\bpartnered\s+with\b", partnership_corpus),
        (r"\bpartnership\s+with\b", partnership_corpus),
        (r"\brecent\s+launch\b", launch_corpus),
        (r"\bjust\s+launched\b", launch_corpus),
        (r"\blaunched\b", launch_corpus),
        (r"\bacquired\b", acquisition_corpus),
        (r"\bacquisition\b", acquisition_corpus),
    ]
    for pattern, cat_corpus in event_patterns:
        match = re.search(pattern, body_lower)
        if match:
            if not cat_corpus:
                unsupported.append(f"Unverified event claim: '{match.group(0)}'")
            elif pattern in (r"\bpartnered\s+with\b", r"\bpartnership\s+with\b", r"\bacquired\b", r"\bacquisition\b"):
                if not re.search(pattern, cat_corpus):
                    unsupported.append(f"Unverified event claim: '{match.group(0)}'")
    partner_target_match = re.search(
        r"\bpartner(?:ed|ship)\s+with\s+([a-z0-9][a-z0-9\s.-]{0,30}?)(?=[.,;\n]|$|\s+(?:to|for|on|in|and)\b)",
        body_lower,
    )
    if partner_target_match and partnership_corpus:
        partner_target = partner_target_match.group(1).strip()
        if partner_target and partner_target not in partnership_corpus:
            unsupported.append(f"Unverified partnership target: '{partner_target}'")

    if launch_corpus:
        launch_obj_pattern = re.compile(
            r"\blaunched\s+(?:a|an|the|its|their|new\s+)*([a-z0-9][a-z0-9\s.-]{1,35}?)(?=[.,;\n]|$|\s+(?:to|for|in|on|with|and|at|recently)\b)"
        )
        launch_stopwords = {
            "a", "an", "the", "its", "their", "new", "recent", "product",
            "feature", "platform", "tool", "solution", "system", "suite",
            "service", "app", "software", "update", "version", "release",
        }
        evidenced_launch_words: set[str] = set()
        for m in launch_obj_pattern.finditer(launch_corpus):
            for w in re.findall(r"[a-z0-9]+", m.group(1).lower()):
                if w not in launch_stopwords and len(w) >= 2:
                    evidenced_launch_words.add(_normalize_launch_token(w))

        launch_obj_match = launch_obj_pattern.search(body_lower)
        if launch_obj_match:
            obj_words = [
                _normalize_launch_token(w)
                for w in re.findall(r"[a-z0-9]+", launch_obj_match.group(1).lower())
                if w not in launch_stopwords and len(w) >= 2
            ]
            if not obj_words:
                unsupported.append(f"Unverified generic launch detail: '{launch_obj_match.group(1).strip()}'")
            else:
                matches_count = sum(1 for w in obj_words if w in evidenced_launch_words)
                required = len(obj_words) if len(obj_words) <= 2 else max(2, (len(obj_words) + 1) // 2)
                if matches_count < required:
                    unsupported.append(f"Unverified launch detail: '{launch_obj_match.group(1).strip()}'")

    # 4. Unverified company headquarters / location claims (normalized complete-value comparison)
    location_match = re.search(
        r"\b(?:based\s+in|headquartered\s+in|hq\s+in|headquarters\s+in)\s+"
        r"([a-z][a-z\s.-]{1,30}?(?:,\s*[a-z]{2}\b)?)(?=\s+(?:and|with|where|which|that)\b|[.,;\n]|$)",
        body_lower,
    )
    if location_match:
        claimed_norm = _normalize_location(location_match.group(1))
        if claimed_norm and claimed_norm not in explicit_hq_locations:
            unsupported.append(f"Unverified location/HQ claim: '{location_match.group(0).strip()}'")

    # 5. Specific numeric performance/ROI claims not in evidence or product description
    verified_funding_amount_set = {
        (ev["currency"], ev["amount"])
        for ev in funding_events
        if ev["amount"] is not None
    }
    for metric_match in re.finditer(r"\b(\d+(?:\.\d+)?%|\d+x|[$€£]\d+(?:,\d{3})*(?:\.\d+)?[kmb]?)\b", body_lower):
        token = metric_match.group(1)
        if token not in corpus:
            amt_recs = _extract_funding_amount_records(body_lower[metric_match.start():metric_match.end() + 10])
            if amt_recs and all(rec in verified_funding_amount_set for rec in amt_recs):
                continue
            unsupported.append(f"Unverified metric/performance claim: '{token}'")

    # 6. Fabricated recent-activity opener when no explicit event evidence exists
    if not has_event_evidence:
        fake_opener_patterns = [
            r"\bsaw\s+(?:your|the)\s+recent\b",
            r"\bnoticed\s+(?:your|the)\s+recent\b",
            r"\bcongrats\s+on\b",
            r"\bwas\s+reading\s+your\b",
        ]
        for pattern in fake_opener_patterns:
            match = re.search(pattern, body_lower)
            if match:
                unsupported.append(f"Unverified activity opener with no research evidence: '{match.group(0)}'")

    # Deduplicate while preserving order
    deduped: List[str] = []
    seen = set()
    for item in unsupported:
        if item not in seen:
            seen.add(item)
            deduped.append(item)
    return deduped


def _build_fallback_email_body(
    lead: Lead,
    sender_name: str,
    product_description: str,
) -> str:
    """Build a safe, neutral deterministic fallback email body using only verified lead fields."""
    first_name = (lead.first_name or "there").strip()
    company = (lead.company or "your team").strip()
    sender_first_name = (sender_name.split()[0] if sender_name else "Alex").strip()
    offer = re.sub(r"\s+", " ", (product_description or "").strip()).rstrip(".")

    if offer and len(offer) <= 80 and len(offer.split()) <= 12:
        intro = (
            f"I'm reaching out to {company} to share a quick note about {offer} "
            f"and see if it is relevant to your role."
        )
    elif offer:
        intro = (
            f"I'm reaching out to {company} to share a brief note and see if a quick "
            f"conversation is relevant to your role."
        )
    else:
        intro = (
            f"I'm reaching out to connect with you at {company} and see if a quick "
            f"conversation makes sense for your team."
        )

    return (
        f"Hi {first_name},\n\n"
        f"{intro}\n\n"
        f"Would you be open to a brief 10-minute chat this week?\n\n"
        f"{sender_first_name}"
    )


# ---------------------------------------------------------------------------
# Stage 3 — Quality Checker Agent
# ---------------------------------------------------------------------------

_QUALITY_CHECKER_PROMPT_TEMPLATE = """\
You are a Quality Checker and Factuality Auditor for a cold email SDR system. \
Assess both whether this email sounds like a real human SDR AND whether every claim \
is strictly supported by the supplied evidence.

SUPPLIED EVIDENCE:
- Lead: {first_name} {last_name}, {title} at {company} (industry: {industry}, size: {company_size}, location: {location})
- Research notes: {research_notes}
- Enrichment signals: {enrichment_signals}
- Product description: {product_description}

EMAIL TO EVALUATE:
---
{email_body}
---

Check carefully:
1. Does it sound like a busy human SDR typed it, with no AI giveaway patterns or corporate jargon?
2. Is every company fact, location/HQ, funding, hiring, launch, partnership, challenge, or metric \
supported by the SUPPLIED EVIDENCE above? If ANY claim is invented or unsupported, set factuality_passed=false \
and list each exact unsupported claim in unsupported_claims.
3. Are product claims faithful to the Product description without inventing features or integrations?

SCORE THE EMAIL:
- human_score: 0–100 (100 = reads exactly like a real SDR wrote it)
- personalization_score: 0–100 (100 = references specific, verified detail about this person/company)
- spam_risk: 0–100 (100 = will definitely hit spam)
- sounds_ai_generated: true or false
- factuality_passed: true or false
- unsupported_claims: list of exact unsupported claims (empty [] if none)

IMPORTANT THRESHOLDS:
- human_score < 85 → needs_rewrite = true
- sounds_ai_generated = true → needs_rewrite = true
- spam_risk > 60 → needs_rewrite = true
- factuality_passed = false → needs_rewrite = true

Also classify the email angle:
- pain_point: opens by touching a pain/problem
- curiosity: opens with an interesting observation
- question: opens with a direct question
- case_study: references a similar company result
- direct: goes straight to what you offer

RESPOND IN THIS EXACT JSON FORMAT (no markdown, no extra text):
{{
  "human_score": 88,
  "personalization_score": 75,
  "spam_risk": 12,
  "sounds_ai_generated": false,
  "factuality_passed": true,
  "unsupported_claims": [],
  "email_angle": "curiosity",
  "needs_rewrite": false,
  "rewrite_reason": ""
}}
"""


def _validate_quality_score(value: Any) -> Optional[float]:
    """Validate that a quality score is a finite number in [0, 100] (rejecting booleans/strings)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    if value < 0 or value > 100:
        return None
    return value


def _parse_quality_report(raw: str) -> Dict[str, Any]:
    """Parse the quality checker JSON response, tolerating markdown fences."""
    text = raw.strip()
    text = re.sub(r"^```[a-z]*\n?", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\n?```$", "", text)
    text = text.strip()

    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        raise ValueError(f"Quality Checker returned no JSON: {raw[:200]}")

    parsed = json.loads(match.group())
    if not isinstance(parsed, dict):
        raise ValueError("Quality Checker JSON must be an object")

    raw_claims = parsed.get("unsupported_claims") or []
    if not isinstance(raw_claims, list):
        raw_claims = [str(raw_claims)]
    claims = [str(c).strip() for c in raw_claims if str(c).strip()]

    raw_factuality = parsed.get("factuality_passed")
    if isinstance(raw_factuality, bool):
        factuality_passed = raw_factuality and len(claims) == 0
    else:
        factuality_passed = False

    raw_sounds_ai = parsed.get("sounds_ai_generated")
    sounds_ai_generated = raw_sounds_ai if isinstance(raw_sounds_ai, bool) else True

    raw_needs_rewrite = parsed.get("needs_rewrite")
    needs_rewrite = raw_needs_rewrite if isinstance(raw_needs_rewrite, bool) else True

    parsed["human_score"] = _validate_quality_score(parsed.get("human_score"))
    parsed["personalization_score"] = _validate_quality_score(parsed.get("personalization_score"))
    parsed["spam_risk"] = _validate_quality_score(parsed.get("spam_risk"))
    parsed["unsupported_claims"] = claims
    parsed["factuality_passed"] = factuality_passed
    parsed["sounds_ai_generated"] = sounds_ai_generated
    parsed["needs_rewrite"] = needs_rewrite
    parsed["rewrite_reason"] = str(parsed.get("rewrite_reason") or "").strip()
    return parsed


def _run_quality_checker(
    email_body: str,
    lead: Optional[Lead] = None,
    product_description: str = "",
    research_notes: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Stage 3: Score the email and audit factuality. Returns a quality report dict.
    """
    if lead is not None:
        first_name = lead.first_name or ""
        last_name = lead.last_name or ""
        company = lead.company or ""
        title = lead.title or lead.job_title or ""
        industry = lead.industry or ""
        company_size = lead.company_size or ""
        location = lead.location or ""
        enrichment_signals = _extract_lead_research_signals(lead)
        enrichment_text = ", ".join(enrichment_signals) if enrichment_signals else "None"
        notes_text = (research_notes or lead.research_notes or "None").strip()
    else:
        first_name = last_name = company = title = industry = company_size = location = ""
        enrichment_text = "None"
        notes_text = (research_notes or "None").strip()

    prompt = _QUALITY_CHECKER_PROMPT_TEMPLATE.format(
        first_name=first_name,
        last_name=last_name,
        company=company,
        title=title,
        industry=industry,
        company_size=company_size,
        location=location,
        research_notes=notes_text,
        enrichment_signals=enrichment_text,
        product_description=product_description or "Not specified",
        email_body=email_body,
    )
    raw = _call_completion(prompt, task="quality")
    return _parse_quality_report(raw)


# ---------------------------------------------------------------------------
# Stage 3b — AI Rewrite Agent
# ---------------------------------------------------------------------------

_REWRITE_AGENT_PROMPT_TEMPLATE = """\
You are an experienced SDR editor. Rewrite the rejected cold email below so that it is \
100% factually grounded, natural, and concise.

LEAD CONTEXT (context only — do NOT invent facts beyond what is written here):
Name: {first_name} {last_name}
Company: {company}
Title: {title}
Industry: {industry}
Company size: {company_size}
Location: {location}

RESEARCH NOTES (source of truth for prospect-specific facts):
{research_notes}

ENRICHMENT SIGNALS (verified enrichment fields):
{enrichment_signals}

PRODUCT DESCRIPTION (source of truth for what you are selling):
{product_description}

ORIGINAL REJECTED EMAIL:
---
{original_email}
---

QUALITY CHECKER SCORES:
{quality_scores}

EXACT UNSUPPORTED CLAIMS TO REMOVE OR CORRECT:
{unsupported_claims}

REWRITE REASON:
{rewrite_reason}

STRICT REWRITE INSTRUCTIONS:
- Correct every unsupported claim listed above.
- Remove any claim that cannot be verified from the supplied evidence.
- Use ONLY the supplied lead context, research notes, enrichment signals, and product description.
- Preserve the actual product/service being sold: "{product_description}".
- Keep the email conversational, human, and concise (under 110 words).
- Avoid adding ANY new unsupported claims (no invented locations/HQ, funding, hiring, launches, partnerships, challenges, integrations, or metrics).
- Start with "Hi {first_name}," and end with just "{sender_first_name}" on its own line.
- Return ONLY the email body — no subject line, no JSON, no explanation.
"""


def _run_rewrite_agent(
    lead: Lead,
    sender_name: str,
    product_description: str,
    original_email: str,
    quality_report: Dict[str, Any],
    unsupported_claims: List[str],
    rewrite_reason: str,
    research_notes: Optional[str] = None,
) -> str:
    """Rewrite a rejected email to eliminate unsupported claims and fix quality issues."""
    first_name = lead.first_name or "there"
    last_name = lead.last_name or ""
    company = lead.company or "your company"
    title = lead.title or lead.job_title or "your role"
    industry = lead.industry or ""
    company_size = lead.company_size or ""
    location = lead.location or ""
    sender_first_name = sender_name.split()[0] if sender_name else "Alex"

    notes_text = (research_notes or lead.research_notes or "No research notes available.").strip()
    enrichment_signals = _extract_lead_research_signals(lead)
    enrichment_text = (
        "\n".join(f"- {s}" for s in enrichment_signals)
        if enrichment_signals
        else "No enrichment signals available."
    )

    claims_text = (
        "\n".join(f"- {c}" for c in unsupported_claims)
        if unsupported_claims
        else "None explicitly listed; ensure all claims strictly match supplied evidence."
    )

    scores_text = json.dumps(
        {
            "human_score": quality_report.get("human_score"),
            "personalization_score": quality_report.get("personalization_score"),
            "spam_risk": quality_report.get("spam_risk"),
            "sounds_ai_generated": quality_report.get("sounds_ai_generated"),
            "factuality_passed": quality_report.get("factuality_passed"),
        }
    )

    prompt = _REWRITE_AGENT_PROMPT_TEMPLATE.format(
        first_name=first_name,
        last_name=last_name,
        company=company,
        title=title,
        industry=industry,
        company_size=company_size,
        location=location,
        research_notes=notes_text,
        enrichment_signals=enrichment_text,
        product_description=product_description,
        original_email=original_email,
        quality_scores=scores_text,
        unsupported_claims=claims_text,
        rewrite_reason=rewrite_reason or "Failed factuality or quality thresholds.",
        sender_first_name=sender_first_name,
    )

    rewritten = _call_completion(prompt, task="email")
    return _strip_postscript(rewritten)


def _evaluate_quality_and_factuality(
    body: str,
    lead: Lead,
    product_description: str,
    research_notes: Optional[str],
) -> tuple[Dict[str, Any], List[str], bool, str]:
    """Run AI quality checker and deterministic factuality check on a candidate body."""
    report = _run_quality_checker(
        body,
        lead=lead,
        product_description=product_description,
        research_notes=research_notes,
    )
    det_claims = _check_deterministic_factuality(
        body,
        lead=lead,
        product_description=product_description,
        research_notes=research_notes,
    )

    llm_claims = report.get("unsupported_claims") or []
    combined_claims: List[str] = []
    seen = set()
    for claim in list(llm_claims) + list(det_claims):
        if claim and claim not in seen:
            seen.add(claim)
            combined_claims.append(claim)

    human_score = _validate_quality_score(report.get("human_score"))
    personalization_score = _validate_quality_score(report.get("personalization_score"))
    spam_risk = _validate_quality_score(report.get("spam_risk"))
    scores_valid = (
        human_score is not None
        and personalization_score is not None
        and spam_risk is not None
    )

    raw_sounds_ai = report.get("sounds_ai_generated")
    sounds_ai_valid = isinstance(raw_sounds_ai, bool)
    sounds_ai = (raw_sounds_ai is True) if sounds_ai_valid else True
    raw_factuality = report.get("factuality_passed")
    llm_factuality = (raw_factuality is True) and not llm_claims
    det_factuality = len(det_claims) == 0
    raw_needs_rewrite = report.get("needs_rewrite")
    needs_rewrite_valid = isinstance(raw_needs_rewrite, bool)
    needs_rewrite_flag = (raw_needs_rewrite is True) if needs_rewrite_valid else True

    reasons: List[str] = []
    if not llm_factuality:
        reasons.append("AI quality checker flagged unsupported claims")
    if not det_factuality:
        reasons.append("Deterministic factuality validation failed")
    if not scores_valid:
        reasons.append("Invalid or out-of-range quality score(s)")
    else:
        if human_score < HUMAN_SCORE_THRESHOLD:
            reasons.append(f"human_score {human_score} < {HUMAN_SCORE_THRESHOLD}")
        if spam_risk > SPAM_RISK_THRESHOLD:
            reasons.append(f"spam_risk {spam_risk} > {SPAM_RISK_THRESHOLD}")
    if not sounds_ai_valid:
        reasons.append("sounds_ai_generated missing or not a boolean")
    elif sounds_ai:
        reasons.append("sounds_ai_generated=true")
    if not needs_rewrite_valid:
        reasons.append("needs_rewrite missing or not a boolean")
    elif needs_rewrite_flag and report.get("rewrite_reason"):
        reasons.append(str(report["rewrite_reason"]))

    passed = (
        llm_factuality
        and det_factuality
        and scores_valid
        and human_score >= HUMAN_SCORE_THRESHOLD
        and spam_risk <= SPAM_RISK_THRESHOLD
        and not sounds_ai
        and not needs_rewrite_flag
    )
    return report, combined_claims, passed, "; ".join(reasons)


# ---------------------------------------------------------------------------
# Main orchestrator
# ---------------------------------------------------------------------------

async def generate_email(
    lead: Lead,
    sender_name: str,
    tone: str = "professional",
    goal: str = "schedule a meeting",
    product_description: str = "our product",
) -> GeneratedEmail:
    """
    Human SDR Copywriter Agent — generate a cold email that reads like
    a real person wrote it, with factuality enforcement and bounded AI rewrites.

    Pipeline:
        Stage 1 → Subject Agent  (1 LLM call)
        Stage 2 → Copywriter Agent  (1 LLM call)
        Stage 3 → Quality Checker + Deterministic Factuality
        [bounded] Up to 2 AI Rewrite attempts + re-validation
        Fallback → Deterministic _build_fallback_email_body() if validation/APIs fail
        Final → Rule-based _check_email_quality() safety net
    """
    if not (settings.GROQ_API_KEY or "").strip() and not (settings.OPENROUTER_API_KEY or "").strip():
        raise ValueError("No AI email provider configured (set GROQ_API_KEY or OPENROUTER_API_KEY)")

    research_notes = lead.research_notes or None

    # -----------------------------------------------------------------------
    # Stage 1 + 2 — Subject Agent & Copywriter Agent run IN PARALLEL
    # -----------------------------------------------------------------------
    async def _subject_task():
        try:
            return await asyncio.to_thread(
                _run_subject_agent, lead, product_description, research_notes
            )
        except Exception as exc:
            logger.warning("Subject Agent failed for lead %s, using fallback: %s", lead.id, exc)
            company = lead.company or "your company"
            return (f"quick question for {company}", [])

    async def _copy_task(subject: str):
        for attempt in range(2):
            try:
                body = await asyncio.to_thread(
                    _run_copywriter_agent,
                    lead, sender_name, product_description, subject, research_notes,
                )
                body = _strip_postscript(body)
                if body and len(body.strip()) > 20:
                    return body
            except Exception as exc:
                logger.warning(
                    "Copywriter Agent attempt %d failed for lead %s: %s",
                    attempt + 1, lead.id, exc,
                )
        return None

    company_fallback = lead.company or "your company"
    placeholder_subject = f"quick question for {company_fallback}"

    subject_coro = _subject_task()
    copy_coro = _copy_task(placeholder_subject)

    (selected_subject, alternative_subjects), raw_body = await asyncio.gather(
        subject_coro, copy_coro
    )

    logger.info(
        "Subject Agent selected '%s' for lead %s (alternatives=%d)",
        selected_subject, lead.id, len(alternative_subjects),
    )

    quality_report: Dict[str, Any] = {}
    email_angle: Optional[str] = None
    unsupported_claims: List[str] = []
    fallback_used = False
    review_required = False
    review_reasons: List[str] = []
    final_body = ""

    if not raw_body:
        logger.warning("Initial Copywriter generation failed for lead %s; using deterministic fallback.", lead.id)
        final_body = _build_fallback_email_body(lead, sender_name, product_description)
        fallback_used = True
        review_required = True
        review_reasons = ["Initial AI email generation failed; deterministic fallback used."]
    else:
        logger.info("Initial Copywriter generation succeeded for lead %s (%d chars).", lead.id, len(raw_body))
        current_body = raw_body
        passed = False
        rewrite_reason = ""

        try:
            quality_report, unsupported_claims, passed, rewrite_reason = await asyncio.to_thread(
                _evaluate_quality_and_factuality,
                current_body,
                lead,
                product_description,
                research_notes,
            )
            email_angle = quality_report.get("email_angle")
            logger.info(
                "Initial quality check for lead %s: passed=%s human=%s spam=%s ai=%s factuality=%s unsupported=%d",
                lead.id,
                passed,
                quality_report.get("human_score"),
                quality_report.get("spam_risk"),
                quality_report.get("sounds_ai_generated"),
                quality_report.get("factuality_passed"),
                len(unsupported_claims),
            )
        except Exception as qc_exc:
            logger.warning(
                "Quality Checker unavailable for lead %s; using deterministic fallback: %s",
                lead.id, qc_exc,
            )
            final_body = _build_fallback_email_body(lead, sender_name, product_description)
            fallback_used = True
            review_required = True
            review_reasons = ["Quality checker unavailable; deterministic fallback used."]

        if not fallback_used and passed:
            final_body = current_body
        elif not fallback_used:
            for rewrite_attempt in range(1, MAX_REWRITE_ATTEMPTS + 1):
                logger.info(
                    "Starting AI rewrite attempt %d/%d for lead %s (reason: %s)",
                    rewrite_attempt, MAX_REWRITE_ATTEMPTS, lead.id, rewrite_reason,
                )
                try:
                    rewritten_body = await asyncio.to_thread(
                        _run_rewrite_agent,
                        lead,
                        sender_name,
                        product_description,
                        current_body,
                        quality_report,
                        unsupported_claims,
                        rewrite_reason,
                        research_notes,
                    )
                    if not rewritten_body or len(rewritten_body.strip()) <= 20:
                        raise ValueError("Rewrite agent returned empty or too-short body")
                    current_body = rewritten_body
                except Exception as rw_exc:
                    logger.warning(
                        "AI rewrite attempt %d/%d failed for lead %s: %s",
                        rewrite_attempt, MAX_REWRITE_ATTEMPTS, lead.id, rw_exc,
                    )
                    fallback_used = True
                    review_required = True
                    review_reasons = [
                        f"AI rewrite attempt {rewrite_attempt} failed; deterministic fallback used."
                    ]
                    break

                try:
                    quality_report, unsupported_claims, passed, rewrite_reason = await asyncio.to_thread(
                        _evaluate_quality_and_factuality,
                        current_body,
                        lead,
                        product_description,
                        research_notes,
                    )
                    email_angle = quality_report.get("email_angle") or email_angle
                    logger.info(
                        "Rewrite %d/%d quality check for lead %s: passed=%s human=%s spam=%s ai=%s factuality=%s unsupported=%d",
                        rewrite_attempt,
                        MAX_REWRITE_ATTEMPTS,
                        lead.id,
                        passed,
                        quality_report.get("human_score"),
                        quality_report.get("spam_risk"),
                        quality_report.get("sounds_ai_generated"),
                        quality_report.get("factuality_passed"),
                        len(unsupported_claims),
                    )
                except Exception as qc_exc:
                    logger.warning(
                        "Quality Checker unavailable on rewrite %d/%d for lead %s: %s",
                        rewrite_attempt, MAX_REWRITE_ATTEMPTS, lead.id, qc_exc,
                    )
                    fallback_used = True
                    review_required = True
                    review_reasons = [
                        "Quality checker unavailable during rewrite validation; deterministic fallback used."
                    ]
                    break

                if passed:
                    final_body = current_body
                    break

            if not fallback_used and not passed:
                logger.warning(
                    "All %d AI rewrite attempts failed validation for lead %s; selecting deterministic fallback.",
                    MAX_REWRITE_ATTEMPTS, lead.id,
                )
                final_body = _build_fallback_email_body(lead, sender_name, product_description)
                fallback_used = True
                review_required = True
                review_reasons = [
                    f"Email failed factuality/quality validation after {MAX_REWRITE_ATTEMPTS} rewrite attempts; deterministic fallback used."
                ]
                if rewrite_reason:
                    review_reasons.append(rewrite_reason)
            elif fallback_used:
                logger.warning(
                    "Selecting deterministic fallback for lead %s: %s",
                    lead.id, "; ".join(review_reasons),
                )
                final_body = _build_fallback_email_body(lead, sender_name, product_description)

    if fallback_used:
        fallback_issues = _check_deterministic_factuality(
            final_body,
            lead=lead,
            product_description=product_description,
            research_notes=research_notes,
        )
        if fallback_issues:
            review_required = True
            for issue in fallback_issues:
                reason = f"Fallback validation failed: {issue}"
                if reason not in review_reasons:
                    review_reasons.append(reason)
            logger.warning(
                "Deterministic fallback validation flagged %d issue(s) for lead %s: %s",
                len(fallback_issues), lead.id, fallback_issues,
            )

    # -----------------------------------------------------------------------
    # Final — rule-based safety net (existing _check_email_quality)
    # -----------------------------------------------------------------------
    email_obj = GeneratedEmail(subject=selected_subject, body=final_body)
    issues = _check_email_quality(email_obj, lead)
    if issues:
        logger.info(
            "Rule-based quality check found %d issue(s) for lead %s: %s",
            len(issues), lead.id, issues,
        )

    # -----------------------------------------------------------------------
    # Build enriched response with A/B and factuality metadata
    # -----------------------------------------------------------------------
    word_count = _count_body_words(final_body)

    return GeneratedEmail(
        subject=selected_subject,
        body=final_body,
        email_angle=email_angle,
        word_count=word_count,
        tone=tone,
        selected_subject=selected_subject,
        alternative_subjects=alternative_subjects,
        quality_report={
            "human_score": quality_report.get("human_score"),
            "personalization_score": quality_report.get("personalization_score"),
            "spam_risk": quality_report.get("spam_risk"),
            "sounds_ai_generated": quality_report.get("sounds_ai_generated"),
            "factuality_passed": quality_report.get("factuality_passed"),
        } if quality_report else None,
        unsupported_claims=unsupported_claims,
        fallback_used=fallback_used,
        review_required=review_required,
        review_reasons=review_reasons,
    )

# ---------------------------------------------------------------------------
# FollowUp Agent
# ---------------------------------------------------------------------------

_FOLLOWUP_AGENT_PROMPT_TEMPLATE = """\
You are an experienced SDR writing a follow-up email to a cold prospect.
You NEVER use templates. You write naturally, like sending a quick reply in Gmail.

LEAD CONTEXT:
Name: {first_name} {last_name}
Company: {company}
Title: {title}

PREVIOUS EMAIL (Sent by you):
{original_email}

PREVIOUS FOLLOW-UPS (If any):
{previous_followups}

YOUR TASK:
Write a SHORT, natural follow-up email. It should thread directly onto the previous email.

STRICT RULES:
- Length: 20-50 words MAXIMUM.
- Do NOT repeat the product pitch.
- Just a quick bump, a new angle, or a short question.
- Sound casual but polite.
- NO corporate jargon.
- Do NOT use: "I hope this email finds you well", "Just bubbling this up", "Just wanted to follow up", "Checking in".

GOOD EXAMPLES (write like this):
"Hi {first_name} - any thoughts on this?"
"Hi {first_name}, just bringing this to the top of your inbox in case you missed it. Worth a brief chat?"
"Hi {first_name}, wanted to see if {company} is still prioritizing this right now?"

OUTPUT ONLY THE EMAIL BODY — no subject line, no JSON, no explanation.
Start with "Hi {first_name}," and end with your first name on its own line:
{sender_first_name}
"""

def _run_followup_agent(
    lead: Lead,
    sender_name: str,
    original_email: str,
    previous_followups: str,
) -> str:
    first_name = lead.first_name or "there"
    last_name = lead.last_name or ""
    company = lead.company or "your company"
    title = lead.title or lead.job_title or "your role"
    sender_first_name = sender_name.split()[0] if sender_name else sender_name

    prompt = _FOLLOWUP_AGENT_PROMPT_TEMPLATE.format(
        first_name=first_name,
        last_name=last_name,
        company=company,
        title=title,
        original_email=original_email,
        previous_followups=previous_followups or "None",
        sender_first_name=sender_first_name,
    )
    return _call_completion(prompt, task="followup")


async def generate_followup_email(
    lead: Lead,
    sender_name: str,
    original_email: str,
    previous_followups: str = "",
) -> GeneratedEmail:
    if not (settings.GROQ_API_KEY or "").strip() and not (settings.OPENROUTER_API_KEY or "").strip():
        raise ValueError("No AI email provider configured (set GROQ_API_KEY or OPENROUTER_API_KEY)")

    raw_body: Optional[str] = None
    for copy_attempt in range(2):
        try:
            raw_body = await asyncio.to_thread(
                _run_followup_agent,
                lead, sender_name, original_email, previous_followups,
            )
            raw_body = _strip_postscript(raw_body)
            if raw_body and len(raw_body.strip()) > 5:
                break
        except Exception as exc:
            logger.warning(
                "FollowUp Agent attempt %d failed for lead %s: %s",
                copy_attempt + 1, lead.id, exc,
            )
            raw_body = None

    if not raw_body:
        raise ValueError("FollowUp Agent failed to produce an email body.")
    
    return GeneratedEmail(
        subject="", # Threaded reply, no subject needed
        body=raw_body,
    )

