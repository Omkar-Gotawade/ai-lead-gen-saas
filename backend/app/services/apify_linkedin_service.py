"""Optional Apify adapter for LinkedIn lead enrichment.

This service uses Apify's Google Search Scraper to find LinkedIn profile URLs
for people at a given company. Email discovery is handled separately via
pattern generation + Abstract API validation (no HarvestAPI scraper needed).

FIX (2026-08-20): Added company-match validation. LinkedIn SERP results are
validated to confirm the found person is actually AT the target company, not
just someone who mentioned it (e.g. past jobs, consulting, etc.).
"""
import logging
import re
from typing import Optional, List, Dict

import requests

logger = logging.getLogger(__name__)

# Minimum word-overlap ratio to consider a SERP company segment as matching
_COMPANY_MATCH_MIN_RATIO = 0.5


def _normalize_company(name: str) -> str:
    """Lowercase, strip punctuation, remove common suffixes for comparison."""
    name = name.lower().strip()
    # Remove common legal suffixes
    name = re.sub(
        r"\b(inc|ltd|llc|pvt|private|limited|corp|corporation|co|group|solutions"
        r"|technologies|services|consulting|tech|systems|global|international)\b",
        "",
        name,
    )
    # Keep only word characters
    name = re.sub(r"[^a-z0-9\s]", " ", name)
    return " ".join(name.split())


def _company_matches(serp_title: str, target_company: str, target_domain: str) -> bool:
    """Return True if the SERP title indicates the person works at the target company.

    LinkedIn SERP titles look like:
        "Jane Doe - VP Sales - AcmeCorp | LinkedIn"
        "John Smith - CEO at Acme Corp | LinkedIn"
        "Alice Lee | LinkedIn" (minimal info)

    Strategy:
    1. Strip the "| LinkedIn" tail.
    2. Split on " - " and " at " to get segments.
    3. The LAST segment (before the LinkedIn tail) is usually the employer.
    4. Compare that segment against target_company using word overlap.
    5. Also accept if the target domain appears anywhere in the title.
    """
    # Accept immediately if domain keyword appears in title (e.g. "acme.com")
    domain_keyword = target_domain.split(".")[0].lower() if target_domain else ""
    if domain_keyword and len(domain_keyword) > 2 and domain_keyword in serp_title.lower():
        return True

    # Strip "| LinkedIn" suffix
    title_clean = re.sub(r"\|\s*linkedin\s*$", "", serp_title, flags=re.IGNORECASE).strip()

    # Split on common separators to get segments
    # "Jane Doe - VP Sales - AcmeCorp"  →  ["Jane Doe", "VP Sales", "AcmeCorp"]
    # "John Smith - CEO at Acme Corp"   →  ["John Smith", "CEO at Acme Corp"]
    segments = [s.strip() for s in re.split(r"\s+-\s+", title_clean) if s.strip()]

    # Also handle " at " within a segment  ("CEO at Acme Corp" → ["CEO", "Acme Corp"])
    expanded: List[str] = []
    for seg in segments:
        at_parts = re.split(r"\s+at\s+", seg, flags=re.IGNORECASE)
        expanded.extend([p.strip() for p in at_parts if p.strip()])

    # The last non-name segment is typically the employer
    # The first segment is usually the person's name — skip it
    employer_candidates = expanded[1:] if len(expanded) > 1 else expanded

    if not employer_candidates:
        # Not enough info — allow with low confidence (caller can filter by other means)
        return True

    target_norm = _normalize_company(target_company)
    target_words = set(target_norm.split())

    for candidate in employer_candidates:
        candidate_norm = _normalize_company(candidate)
        candidate_words = set(candidate_norm.split())
        if not candidate_words or not target_words:
            continue
        overlap = len(target_words & candidate_words)
        ratio = overlap / max(len(target_words), len(candidate_words))
        if ratio >= _COMPANY_MATCH_MIN_RATIO:
            return True

    return False


class ApifyLinkedInService:
    """Use Apify Google Search Scraper actor to find LinkedIn profile URLs."""

    ACTOR_ID = "apify/google-search-scraper"

    def __init__(self, api_token: str):
        self.api_token = (api_token or "").strip()

    def find_linkedin_profile(self, full_name: str, company: str) -> Optional[str]:
        """Find a single person's LinkedIn profile URL via Google search."""
        if not self.api_token or not full_name or not company:
            return None

        query = f'site:linkedin.com/in "{full_name}" "{company}"'
        endpoint = (
            f"https://api.apify.com/v2/acts/{self._actor_id_path()}/run-sync-get-dataset-items"
            f"?token={self.api_token}"
        )
        payload = {
            "queries": query,
            "maxPagesPerQuery": 1,
            "resultsPerPage": 5,
            "mobileResults": False,
            "languageCode": "en",
        }

        try:
            response = requests.post(endpoint, json=payload, timeout=40)
            response.raise_for_status()
            items = response.json() or []
            for item in items:
                organic = item.get("organicResults") or []
                for result in organic:
                    link = (result.get("url") or "").strip()
                    if "linkedin.com/in/" in link:
                        return link
        except Exception as exc:
            logger.warning("Apify LinkedIn lookup failed for %s @ %s: %s", full_name, company, exc)
        return None

    def find_people_for_company(
        self,
        company: str,
        domain: str,
        job_title: Optional[str] = None,
        location: Optional[str] = None,
        limit: int = 8,
    ) -> List[Dict[str, str]]:
        """Discover decision makers at a company using Google search via Apify.

        Returns person dicts with name + LinkedIn URL.
        Only returns people confirmed to be at the target company (validated
        via SERP title company segment matching).

        Email is intentionally empty here — caller uses pattern generation
        + validation to find verified emails cheaply.
        """
        if not self.api_token or not company:
            return []

        role_hint = (job_title or "founder OR ceo OR vp sales OR head of sales OR director").strip()
        location_hint = f' "{location}"' if location else ""

        # Tighter query: require the company name to appear as a phrase,
        # OR the domain keyword. This reduces false positives significantly.
        domain_keyword = domain.split(".")[0] if domain else ""
        company_phrase = f'"{company}"'
        domain_phrase  = f'"{domain_keyword}"' if domain_keyword and domain_keyword.lower() != company.lower()[:len(domain_keyword)] else ""

        company_part = f"({company_phrase} OR {domain_phrase})" if domain_phrase else company_phrase

        query = (
            f"site:linkedin.com/in {company_part} "
            f"({role_hint}){location_hint}"
        )

        endpoint = (
            f"https://api.apify.com/v2/acts/{self._actor_id_path()}/run-sync-get-dataset-items"
            f"?token={self.api_token}"
        )
        payload = {
            "queries": query,
            "maxPagesPerQuery": 1,
            "resultsPerPage": min(max(limit * 2, 6), 20),  # fetch more, then filter
            "mobileResults": False,
            "languageCode": "en",
        }

        people: List[Dict[str, str]] = []
        seen_urls: set = set()

        try:
            response = requests.post(endpoint, json=payload, timeout=40)
            response.raise_for_status()
            items = response.json() or []

            for item in items:
                organic = item.get("organicResults") or []
                for result in organic:
                    if len(people) >= limit:
                        break

                    link    = (result.get("url") or "").strip()
                    title   = (result.get("title") or "").strip()
                    snippet = (result.get("description") or "").strip()

                    if not link or "linkedin.com/in/" not in link or link in seen_urls:
                        continue

                    # ── VALIDATION: confirm this person is at the target company ──
                    # Check both SERP title and snippet for company name / domain
                    title_ok   = _company_matches(title, company, domain)
                    snippet_ok = (
                        company.lower() in snippet.lower()
                        or (domain_keyword and domain_keyword.lower() in snippet.lower())
                    ) if snippet else False

                    if not title_ok and not snippet_ok:
                        logger.debug(
                            "Skipping LinkedIn result — company mismatch. "
                            "target=%r title=%r", company, title
                        )
                        continue

                    first_name, last_name = self._extract_name(title)
                    role = self._extract_role(title, snippet)

                    # Skip if we couldn't extract a usable name
                    if not first_name:
                        continue

                    people.append({
                        "first_name":     first_name,
                        "last_name":      last_name,
                        "email":          "",   # resolved later via pattern + validation
                        "title":          role,
                        "seniority":      "",
                        "company":        company,
                        "company_domain": domain,
                        "industry":       "",
                        "linkedin_url":   link,
                        "location":       location or "",
                        "source":         "apify_linkedin",
                    })
                    seen_urls.add(link)

        except Exception as exc:
            logger.warning("Apify company people lookup failed for %s: %s", company, exc)

        logger.info(
            "Apify found %d validated people for company=%s domain=%s",
            len(people), company, domain,
        )
        return people

    @staticmethod
    def _extract_name(title: str):
        """Parse 'Jane Doe - VP Sales - Company | LinkedIn' → ('Jane', 'Doe')."""
        head = title.split("|")[0].strip()
        name_part = head.split("-")[0].strip()
        tokens = [t for t in name_part.replace(".", " ").split() if t]
        if not tokens:
            return "", ""
        if len(tokens) == 1:
            return tokens[0], ""
        return tokens[0], tokens[-1]

    def _actor_id_path(self) -> str:
        # Apify API expects actor IDs in path form "owner~actor".
        return self.ACTOR_ID.replace("/", "~")

    @staticmethod
    def _extract_role(title: str, snippet: str) -> str:
        head = title.split("|")[0].strip()
        parts = [p.strip() for p in head.split("-") if p.strip()]
        if len(parts) >= 2:
            return parts[1]
        if snippet:
            return snippet[:120]
        return ""
