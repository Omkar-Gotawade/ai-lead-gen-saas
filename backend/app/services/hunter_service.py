"""Hunter.io email finder service.

Uses the Hunter.io API to find real, verified email addresses for people
at a given company domain. This is the most reliable free-tier option for
getting genuine business emails without guessing.

Free tier: 25 searches/month.
"""
import logging
from typing import Optional, List, Dict

import requests

logger = logging.getLogger(__name__)


class HunterService:
    """Find real verified emails using Hunter.io."""

    BASE_URL = "https://api.hunter.io/v2"

    def __init__(self, api_key: str):
        self.api_key = (api_key or "").strip()

    def find_email(
        self,
        first_name: str,
        last_name: str,
        domain: str,
    ) -> Optional[Dict]:
        """Find and verify an email for a specific person at a domain.

        Returns a dict with email, score, status or None if not found.
        Hunter confidence score: 0-100. Scores >= 50 are reliable.
        """
        if not self.api_key or not first_name or not domain:
            return None

        try:
            response = requests.get(
                f"{self.BASE_URL}/email-finder",
                params={
                    "domain": domain,
                    "first_name": first_name,
                    "last_name": last_name or "",
                    "api_key": self.api_key,
                },
                timeout=15,
            )
            response.raise_for_status()
            data = response.json() or {}
            d = data.get("data", {})

            email = (d.get("email") or "").strip().lower()
            score = int(d.get("score") or 0)
            verification = d.get("verification") or {}
            status = (verification.get("status") or d.get("status") or "").lower()

            if not email or score < 30:
                return None

            is_deliverable = status in ("valid",) or (status == "accept_all" and score >= 50)

            return {
                "email": email,
                "score": score,
                "status": status,
                "is_deliverable": is_deliverable,
                "source": "hunter.io",
            }

        except Exception as exc:
            logger.warning("Hunter email-finder failed for %s %s @ %s: %s", first_name, last_name, domain, exc)
            return None

    def domain_search(
        self,
        domain: str,
        limit: int = 10,
    ) -> List[Dict]:
        """Search all known emails for a domain.

        Returns a list of person dicts with real emails. Useful when we want to
        find anyone at a company without knowing their name first.
        """
        if not self.api_key or not domain:
            return []

        try:
            params = {
                "domain": domain,
                "limit": min(limit, 100),
                "api_key": self.api_key,
                "type": "personal",
            }

            response = requests.get(
                f"{self.BASE_URL}/domain-search",
                params=params,
                timeout=20,
            )
            response.raise_for_status()
            data = response.json() or {}
            emails_data = (data.get("data") or {}).get("emails") or []

            results = []
            for item in emails_data:
                email = (item.get("value") or "").strip().lower()
                confidence = int(item.get("confidence") or 0)
                if not email or confidence < 30:
                    continue

                first_name = (item.get("first_name") or "").strip()
                last_name = (item.get("last_name") or "").strip()
                position = (item.get("position") or "").strip()
                verification = item.get("verification") or {}
                status = (verification.get("status") or "").lower()

                if not first_name:
                    continue

                results.append({
                    "email": email,
                    "first_name": first_name,
                    "last_name": last_name,
                    "title": position,
                    "confidence": confidence,
                    "status": status,
                    "is_deliverable": status == "valid" or (status == "accept_all" and confidence >= 50),
                    "source": "hunter.io",
                    "domain": domain,
                })

            logger.info("Hunter domain search for %s found %d people", domain, len(results))
            return results[:limit]

        except Exception as exc:
            logger.warning("Hunter domain search failed for %s: %s", domain, exc)
            return []
