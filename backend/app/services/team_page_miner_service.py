"""
TeamPageMinerService
---------------------
Adapter wrapping team_page_miner.py for use inside the Celery worker.

Wires the `llm_extract_people` callable to the existing LlmClient — the
same client used by CompanyEnrichmentService — so no second Gemini client
is created.

Returns people in the same dict shape the old ApifyLinkedInService used:
    [{"first_name", "last_name", "title", "email", "company", ...}, ...]
"""
from __future__ import annotations

import json
import logging
from typing import List

from .team_page_miner import mine_team_page, Person
from .llm_client import LlmClient

logger = logging.getLogger(__name__)

# Module-level singleton so we don't re-instantiate LlmClient per call.
_llm_client = LlmClient()


def _build_llm_extractor():
    """Return a callable that feeds a prompt to LlmClient and returns a list of dicts."""

    def llm_extract_people(prompt: str) -> List[dict]:
        messages = [{"role": "user", "content": prompt}]
        try:
            raw = _llm_client.chat(messages, json_mode=True, temperature=0.1)
            # Strip markdown fences if the model wrapped JSON in them
            raw = raw.strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            parsed = json.loads(raw.strip())
            # Model may return a dict with a top-level array key
            if isinstance(parsed, list):
                return parsed
            for val in parsed.values():
                if isinstance(val, list):
                    return val
            return []
        except Exception as exc:
            logger.warning("llm_extract_people failed: %s", exc)
            return []

    return llm_extract_people


class TeamPageMinerService:
    """Team-page-based employee discovery. Replaces ApifyLinkedInService."""

    def find_people_for_company(
        self,
        domain: str,
        company_name: str,
        location: str = "",
    ) -> List[dict]:
        """Scrape the company's own team/about page and extract people.

        Args:
            domain:       e.g. "acme.com"
            company_name: Display name used to populate the company field.
            location:     Propagated from the job, stored on each person.

        Returns:
            List of person dicts compatible with the worker's existing shape.
        """
        base_url = f"https://{domain}"
        try:
            people: List[Person] = mine_team_page(
                base_url=base_url,
                llm_extract_people=_build_llm_extractor(),
            )
        except Exception as exc:
            logger.warning(
                "TeamPageMinerService: mine_team_page failed for %s: %s",
                domain, exc,
            )
            return []

        logger.info(
            "TeamPageMinerService: %s → %d people from team page",
            domain, len(people),
        )

        results = []
        for person in people:
            name_parts = person.name.strip().split()
            first = name_parts[0] if name_parts else ""
            last = " ".join(name_parts[1:]) if len(name_parts) > 1 else ""
            results.append({
                "first_name": first,
                "last_name": last,
                "email": "",
                "title": person.role or "",
                "seniority": "",
                "company": company_name,
                "company_domain": domain,
                "industry": "",
                "linkedin_url": "",
                "location": location,
                "source": "team_page",
            })
        return results
