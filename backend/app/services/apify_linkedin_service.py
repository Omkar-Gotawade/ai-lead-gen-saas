"""Optional Apify adapter for LinkedIn lead enrichment."""
import logging
from typing import Optional, List, Dict

import requests

logger = logging.getLogger(__name__)


class ApifyLinkedInService:
    """Use Apify Google Search Scraper actor to find LinkedIn profile URLs."""

    ACTOR_ID = "apify/google-search-scraper"

    def __init__(self, api_token: str):
        self.api_token = (api_token or "").strip()

    def find_linkedin_profile(self, full_name: str, company: str) -> Optional[str]:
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
        """Discover people who CURRENTLY work at a company via LinkedIn Google search.

        Uses a tight search query that anchors to the company domain/name and
        validates each result to ensure the person is a current employee,
        not just someone who mentioned the company in the past.
        """
        if not self.api_token or not company:
            return []

        role_hint = (job_title or "founder OR CEO OR director OR head OR manager OR VP").strip()
        location_hint = f' "{location}"' if location else ""

        # Use the domain as the primary anchor — more specific than company name.
        # Adding the company name as secondary option covers cases where they
        # write full company name on their profile instead of domain.
        clean_company = company.replace(".com", "").replace("-", " ")
        domain_root = domain.split(".")[0]  # e.g. "cadcrowd" from "cadcrowd.com"

        # Require the word to appear near their current title area
        query = (
            f'site:linkedin.com/in "{domain_root}" '
            f'({role_hint}){location_hint}'
        )

        endpoint = (
            f"https://api.apify.com/v2/acts/{self._actor_id_path()}/run-sync-get-dataset-items"
            f"?token={self.api_token}"
        )
        payload = {
            "queries": query,
            "maxPagesPerQuery": 1,
            "resultsPerPage": min(max(limit * 2, 6), 20),  # fetch more to filter down
            "mobileResults": False,
            "languageCode": "en",
        }

        people: List[Dict[str, str]] = []
        seen_urls = set()

        try:
            response = requests.post(endpoint, json=payload, timeout=40)
            response.raise_for_status()
            items = response.json() or []

            for item in items:
                organic = item.get("organicResults") or []
                for result in organic:
                    link = (result.get("url") or "").strip()
                    title = (result.get("title") or "").strip()
                    snippet = (result.get("description") or "").strip()

                    if not link or "linkedin.com/in/" not in link or link in seen_urls:
                        continue

                    first_name, last_name = self._extract_name(title)

                    # Must have a real extractable name
                    if not first_name or not last_name:
                        logger.debug("Skipping LinkedIn result with unparseable name: %s", title)
                        continue

                    # Must look like a real person (not company page, page of another co)
                    if not self._is_likely_person_profile(title):
                        logger.debug("Skipping non-person LinkedIn profile: %s", title)
                        continue

                    role, actual_company = self._extract_role_and_company(title, snippet)

                    # Verify the person currently works at the target company.
                    # The domain_root (e.g. 'cadcrowd') must appear in their title or snippet
                    # as their CURRENT role context, not just as a keyword match.
                    if not self._validates_current_employment(domain_root, clean_company, title, snippet):
                        logger.info(
                            "Skipping %s %s: cannot confirm current employment at %s",
                            first_name, last_name, company
                        )
                        continue

                    # If we DID extract an actual_company from their profile title,
                    # do a strict word-overlap check (same logic as before)
                    if actual_company:
                        target_words = set(clean_company.lower().split())
                        actual_words = set(actual_company.lower().replace(".com", "").split())
                        stop_words = {"inc", "ltd", "llc", "group", "the", "and", "of", "company", "co"}
                        target_sig = target_words - stop_words
                        actual_sig = actual_words - stop_words

                        if target_sig and actual_sig and not (target_sig & actual_sig):
                            logger.info(
                                "Skipping %s %s: profile company '%s' != target '%s'",
                                first_name, last_name, actual_company, company
                            )
                            continue

                    people.append({
                        "first_name": first_name,
                        "last_name": last_name,
                        "email": "",
                        "title": role,
                        "seniority": "",
                        "company": company,
                        "company_domain": domain,
                        "industry": "",
                        "linkedin_url": link,
                        "location": location or "",
                        "source": "apify_linkedin",
                    })
                    seen_urls.add(link)

                    if len(people) >= limit:
                        return people
        except Exception as exc:
            logger.warning("Apify company people lookup failed for %s: %s", company, exc)

        return people

    @staticmethod
    def _is_likely_person_profile(title: str) -> bool:
        """Check if the LinkedIn title looks like a real person's profile, not a company page."""
        # Company pages often have titles like 'Company Name | LinkedIn' with no dash-separated role
        head = title.split("|")[0].strip()
        parts = [p.strip() for p in head.split("-") if p.strip()]
        # A person profile has at least: Name - Role or Name - Role - Company
        # If no dash separator at all, it's likely a company page
        return len(parts) >= 2

    @staticmethod
    def _validates_current_employment(domain_root: str, company_name: str, title: str, snippet: str) -> bool:
        """Verify the person's LinkedIn result shows them currently at the target company.
        
        Checks that the company name/domain appears in a way that suggests current role,
        not just mentioned somewhere in the snippet (e.g. past employer, partner, client).
        """
        import re
        combined = (title + " " + snippet).lower()
        domain_root_lower = domain_root.lower()
        company_lower = company_name.lower()

        # Negative signals: if the snippet says "formerly", "ex-", "left", "past" near the company
        past_tense_pattern = re.compile(
            r'(formerly|ex[-\s]|previous|left|was\s+at|used\s+to)\s+.{0,30}' + re.escape(domain_root_lower),
            re.IGNORECASE
        )
        if past_tense_pattern.search(combined):
            return False

        # Positive signal: domain root appears in title (most reliable — title = current job)
        title_lower = title.lower()
        if domain_root_lower in title_lower or company_lower in title_lower:
            return True

        # Positive signal: snippet says "at [company]" or "@ [company]"
        current_pattern = re.compile(
            r'(\bat\b|@)\s*' + re.escape(domain_root_lower),
            re.IGNORECASE
        )
        if current_pattern.search(snippet.lower()):
            return True

        # If neither title nor snippet clearly shows current employment, reject
        return False

    @staticmethod
    def _extract_name(title: str):
        # Common format: "Jane Doe - VP Sales - Company | LinkedIn"
        head = title.split("|")[0].strip()
        name_part = head.split("-")[0].strip()
        tokens = [t for t in name_part.replace(".", " ").split() if t]
        if not tokens:
            return "", ""
        if len(tokens) == 1:
            return tokens[0], ""
        return tokens[0], tokens[-1]

    def _actor_id_path(self) -> str:
        return self.ACTOR_ID.replace("/", "~")

    @staticmethod
    def _extract_role_and_company(title: str, snippet: str) -> tuple[str, str]:
        """Extract both the job role and the current company from the LinkedIn title."""
        import re
        head = title.split("|")[0].strip()
        parts = [p.strip() for p in head.split("-") if p.strip()]
        
        role = ""
        company = ""
        
        if len(parts) >= 3:
            # Format: First Last - Role - Company
            role = parts[1]
            company = parts[2]
        elif len(parts) == 2:
            # Format: First Last - Role at Company  OR  First Last - Role
            role_text = parts[1]
            # Try to split by " at " or " of "
            match = re.search(r'\s+(at|of)\s+(.+)$', role_text, re.IGNORECASE)
            if match:
                role = role_text[:match.start()].strip()
                company = match.group(2).strip()
            else:
                role = role_text
                
        if not role and snippet:
            role = snippet[:120]
            
        return role, company
