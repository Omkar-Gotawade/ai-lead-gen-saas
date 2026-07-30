"""AI Discovery Service.

Responsible for two AI-powered steps in the AI Discovery pipeline:

1. analyze_business(description, max_leads)
   → Calls LlmClient to build an ICP and generate 3-5 search strategies.

2. qualify_leads(icp, leads)
   → Batches all discovered leads into a single LlmClient call and returns
     per-lead scores (0-100), reasons, buying signals, and outreach angles.

This service has NO provider-specific code. All LLM calls go through LlmClient.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from app.services.llm_client import LlmClient

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

_ANALYZE_SYSTEM = """You are an expert B2B growth strategist and ICP (Ideal Customer Profile) analyst.
Your task is to:
1. Understand a user's business description.
2. Build a precise ICP.
3. Generate concrete keyword search strategies to find those ideal customers.

Always respond with a single valid JSON object — no markdown, no explanation outside JSON."""

_ANALYZE_USER_TEMPLATE = """Business Description:
{description}

Requested leads: {max_leads}

Generate a JSON object with this exact structure:
{{
  "icp": {{
    "target_industries": ["list of 3-5 industries"],
    "target_titles": ["list of 5-8 decision-maker job titles"],
    "target_company_sizes": ["SMB", "Mid-Market"],
    "value_proposition": "one sentence why they need this product",
    "pain_points": ["3-5 specific pain points this product solves"],
    "pain_keywords": [
      "exact phrases or short sentences a prospect would use when actively",
      "struggling with the problem this product solves — e.g. 'spreadsheet chaos',",
      "'manual data entry', 'double booked', 'no visibility into pipeline'.",
      "Include 5-8 phrases. Be specific, not generic."
    ]
  }},
  "strategies": [
    {{
      "keywords": "search keywords string (e.g. 'VP Sales SaaS fintech')",
      "location": "location or null",
      "industry": "industry or null",
      "job_title": "specific job title or null",
      "seniority": "founder|c_suite|vp|director|manager|senior or null",
      "rationale": "one sentence explaining why this search finds ideal customers"
    }}
  ]
}}

Rules:
- Produce exactly 3 strategies if max_leads <= 30, else 4-5 strategies.
- Each strategy must target a DIFFERENT segment or angle.
- Keywords must be specific and searchable (not generic like 'business owner').
- pain_keywords must be specific phrases (2-4 words each), not single generic words.
- Return ONLY the JSON object."""


_QUALIFY_SYSTEM = """You are a senior sales development representative (SDR) expert.
Your task is to qualify a list of discovered leads against an Ideal Customer Profile (ICP)
and assign each a fit score.

Always respond with a single valid JSON object — no markdown, no explanation outside JSON."""

_QUALIFY_USER_TEMPLATE = """ICP:
{icp_json}

Leads to qualify:
{leads_json}

Return a JSON object with a single key "scored_leads" containing an array.
For each lead, the array element must be:
{{
  "lead_id": "the lead id",
  "score": 0-100,
  "reason": "one sentence explaining the score",
  "buying_signals": ["up to 3 short signals based on title/company/industry"],
  "outreach_angle": "one sentence personalized opening angle for cold outreach"
}}

Scoring guide:
- 80-100: Perfect ICP fit (title + industry + company size all match)
- 60-79:  Good fit (2 of 3 match)
- 40-59:  Partial fit (1 of 3 match)
- 0-39:   Poor fit

Return ONLY the JSON object. No text before or after."""


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

class AiDiscoveryService:
    """Orchestrates AI-powered business analysis and lead qualification."""

    def __init__(self) -> None:
        self._client = LlmClient()

    # ------------------------------------------------------------------
    # Step 1 — Analyze business & generate search strategies
    # ------------------------------------------------------------------

    def analyze_business(
        self,
        description: str,
        max_leads: int = 25,
    ) -> Dict[str, Any]:
        """Understand the user's business and produce search strategies.

        Returns:
            {
                "icp": { target_industries, target_titles, ... },
                "strategies": [ { keywords, location, industry, ... }, ... ]
            }

        Raises:
            RuntimeError: If the LLM call fails or returns malformed JSON.
        """
        if not description or not description.strip():
            raise ValueError("Business description cannot be empty.")

        messages = [
            {"role": "system", "content": _ANALYZE_SYSTEM},
            {
                "role": "user",
                "content": _ANALYZE_USER_TEMPLATE.format(
                    description=description.strip(),
                    max_leads=max_leads,
                ),
            },
        ]

        try:
            result = self._client.chat_json(messages, temperature=0.4)
        except Exception as exc:
            logger.error("AiDiscoveryService.analyze_business failed: %s", exc)
            raise RuntimeError(f"AI analysis failed: {exc}") from exc

        # Validate structure
        if "strategies" not in result or not result["strategies"]:
            raise RuntimeError("AI returned no search strategies.")
        if "icp" not in result:
            result["icp"] = {}

        logger.info(
            "analyze_business: %d strategies generated for description (%d chars)",
            len(result["strategies"]),
            len(description),
        )
        return result

    # ------------------------------------------------------------------
    # Step 2 — Qualify discovered leads against the ICP
    # ------------------------------------------------------------------

    def qualify_leads(
        self,
        icp: Dict[str, Any],
        leads: List[Dict[str, Any]],
        batch_size: int = 20,
    ) -> List[Dict[str, Any]]:
        """Score and qualify a list of discovered leads.

        Args:
            icp:        ICP dict returned by analyze_business().
            leads:      List of lead dicts with at minimum:
                        id, full_name, title, company, industry, email.
            batch_size: Max leads per LLM call (avoids token limits).

        Returns:
            List of qualification dicts:
            [ { lead_id, score, reason, buying_signals, outreach_angle }, ... ]
        """
        if not leads:
            return []

        qualifications: List[Dict[str, Any]] = []
        icp_json = json.dumps(icp, indent=2)

        # Process in batches to avoid token limits
        for i in range(0, len(leads), batch_size):
            batch = leads[i : i + batch_size]
            batch_slim = [
                {
                    "lead_id":  str(lead.get("id", "")),
                    "name":     lead.get("full_name", ""),
                    "title":    lead.get("title", ""),
                    "company":  lead.get("company", ""),
                    "industry": lead.get("industry", ""),
                    "email":    lead.get("email", ""),
                }
                for lead in batch
            ]
            leads_json = json.dumps(batch_slim, indent=2)

            messages = [
                {"role": "system", "content": _QUALIFY_SYSTEM},
                {
                    "role": "user",
                    "content": _QUALIFY_USER_TEMPLATE.format(
                        icp_json=icp_json,
                        leads_json=leads_json,
                    ),
                },
            ]

            try:
                batch_results = self._client.chat_json(messages, temperature=0.2)
                
                # If it's a dict, try to extract the list of leads
                if isinstance(batch_results, dict):
                    extracted = None
                    for val in batch_results.values():
                        if isinstance(val, list):
                            extracted = val
                            break
                    if extracted is not None:
                        batch_results = extracted
                    else:
                        batch_results = [batch_results]

                if isinstance(batch_results, list):
                    qualifications.extend(batch_results)
                else:
                    logger.warning(
                        "qualify_leads: unexpected response type %s for batch %d",
                        type(batch_results), i,
                    )
            except Exception as exc:
                logger.error(
                    "qualify_leads: batch %d failed: %s. Skipping batch.", i, exc
                )
                # Append low-score placeholders so UI always has an entry
                for lead in batch:
                    qualifications.append({
                        "lead_id":       str(lead.get("id", "")),
                        "score":         30,
                        "reason":        "Qualification unavailable (AI error).",
                        "buying_signals": [],
                        "outreach_angle": "",
                    })

        logger.info(
            "qualify_leads: %d leads qualified across %d batches",
            len(qualifications),
            (len(leads) + batch_size - 1) // batch_size,
        )
        return qualifications
