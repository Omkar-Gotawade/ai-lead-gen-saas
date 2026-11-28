"""Hunter.io email finder + verifier service.

Hunter.io maintains a B2B email database built from public sources on the web.

Domain Search  - finds all known professional emails at a company domain.
Email Finder   - guesses a specific person's email given name + domain.
Email Verifier - checks if an email is deliverable (SMTP + MX + database).

Free tier  :  25 searches / month + 50 verifications / month
Paid       :  from $34 / month
API docs   :  https://hunter.io/api-documentation

Usage:
    service = HunterService(api_key="your_key")
    people = service.domain_search("stripe.com")
"""
import requests
import logging
from typing import Optional, List, Dict

logger = logging.getLogger(__name__)

_GENERIC_LOCAL_PARTS = frozenset({
    "info", "contact", "support", "admin", "hello", "team", "sales", "hr",
    "office", "billing", "noreply", "no-reply", "help", "service", "general",
    "enquiries", "enquiry", "mail", "webmaster", "postmaster",
})


class HunterService:
    """Email search and verification via Hunter.io API."""

    BASE_URL = "https://api.hunter.io/v2"

    def __init__(self, api_key: str):
        self.api_key = api_key

    # ──────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────

    def domain_search(
        self,
        domain: str,
        company: Optional[str] = None,
        limit: int = 10,
    ) -> List[Dict]:
        """Find all known professional email addresses at a domain.

        Args:
            domain   : Company domain, e.g. "stripe.com"
            company  : Human-readable company name (for display only)
            limit    : Max results to return

        Returns:
            List of normalised person dicts.
        """
        try:
            resp = requests.get(
                f"{self.BASE_URL}/domain-search",
                params={
                    "domain": domain,
                    "api_key": self.api_key,
                    "limit": min(limit, 100),
                    "type": "personal",  # prefer personal over generic addresses
                },
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json().get("data", {}) or {}
            raw_emails = data.get("emails") or []
            logger.info("Hunter: found %d emails at %s", len(raw_emails), domain)
            return [
                p for p in (self._normalize_email(e, domain, company or domain) for e in raw_emails)
                if p
            ]
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else "?"
            logger.error("Hunter HTTP error %s for domain %s", status, domain)
            return []
        except Exception as exc:
            logger.error("Hunter domain search failed for %s: %s", domain, exc)
            return []

    def email_finder(
        self,
        domain: str,
        first_name: str,
        last_name: str,
    ) -> Optional[str]:
        """Guess a specific person's work email.

        Args:
            domain      : Company domain, e.g. "stripe.com"
            first_name  : Person's first name
            last_name   : Person's last name

        Returns:
            Email address string if found and high-confidence, else None.
        """
        try:
            resp = requests.get(
                f"{self.BASE_URL}/email-finder",
                params={
                    "domain": domain,
                    "first_name": first_name,
                    "last_name": last_name,
                    "api_key": self.api_key,
                },
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json().get("data", {}) or {}
            result = data.get("result")
            # Only skip provably undeliverable addresses — 'risky' is often a valid
            # work email on a catch-all domain and should not be discarded.
            if result == "undeliverable":
                return None
            return data.get("email") or None
        except Exception as exc:
            logger.error("Hunter email finder failed: %s", exc)
            return None

    def verify_email(self, email: str) -> Dict:
        """Verify whether an email address is deliverable.

        Calls Hunter's /email-verifier endpoint which checks:
          - Valid format
          - MX record exists
          - SMTP connection + mailbox probe
          - Whether the domain is a catch-all

        Returns a dict:
            {
              "result":         "deliverable" | "risky" | "undeliverable" | "unknown",
              "is_deliverable": bool,
              "score":          int (0-100),
              "mx_found":       bool,
              "smtp_valid":     bool,
              "catch_all":      bool,
            }
        """
        empty = {
            "result": "unknown", "is_deliverable": False,
            "score": 0, "mx_found": False, "smtp_valid": False, "catch_all": False,
        }
        if not email or "@" not in email:
            return empty
        try:
            resp = requests.get(
                f"{self.BASE_URL}/email-verifier",
                params={"email": email, "api_key": self.api_key},
                timeout=20,
            )
            if resp.status_code == 429:
                logger.warning("Hunter verify: rate limit hit for %s", email)
                return empty
            resp.raise_for_status()
            data = resp.json().get("data", {}) or {}
            result    = data.get("result", "unknown")
            score     = data.get("score") or 0
            mx        = data.get("mx_records", False)
            smtp      = data.get("smtp_server", False) and data.get("smtp_check", False)
            catch_all = data.get("accept_all", False)
            logger.info(
                "Hunter verify %s -> %s (score=%s mx=%s smtp=%s catchall=%s)",
                email, result, score, mx, smtp, catch_all,
            )
            return {
                "result":         result,
                "is_deliverable": result == "deliverable",
                "score":          int(score),
                "mx_found":       bool(mx),
                "smtp_valid":     bool(smtp),
                "catch_all":      bool(catch_all),
            }
        except Exception as exc:
            logger.warning("Hunter verify failed for %s: %s", email, exc)
            return empty

    # ──────────────────────────────────────────────
    # Private helpers
    # ──────────────────────────────────────────────

    def _normalize_email(self, raw: Dict, domain: str, company: str) -> Optional[Dict]:
        email = (raw.get("value") or "").strip().lower()
        if not email or "@" not in email:
            return None

        local = email.split("@")[0]
        if local in _GENERIC_LOCAL_PARTS:
            return None

        confidence = raw.get("confidence") or 0
        # Lower threshold: Hunter confidence 10+ is enough to attempt verification.
        # Emails that don't pass SMTP/MX checks will be filtered out downstream.
        if confidence < 10:
            return None

        return {
            "first_name": (raw.get("first_name") or "").strip(),
            "last_name": (raw.get("last_name") or "").strip(),
            "email": email,
            "title": (raw.get("position") or "").strip(),
            "seniority": (raw.get("seniority") or "").strip(),
            "company": company,
            "company_domain": domain,
            "industry": "",
            "linkedin_url": (raw.get("linkedin") or "").strip(),
            "location": "",
            "source": "hunter",
        }
