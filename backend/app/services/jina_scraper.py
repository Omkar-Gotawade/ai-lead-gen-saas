"""Jina AI website scrape adapter with domain-crawler fallback."""
import logging
from typing import Dict

import requests

from .domain_crawler import DomainCrawler

logger = logging.getLogger(__name__)


class JinaScraper:
    """Scrape company website content using Jina AI."""

    API_URL = "https://r.jina.ai/"

    def __init__(self, api_key: str = ""):
        self.api_key = (api_key or "").strip()
        self._fallback = DomainCrawler()

    def scrape_company(self, domain: str) -> Dict[str, object]:
        url = f"https://{domain}"
        if not self.api_key:
            return self._fallback.crawl_domain(domain)

        try:
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "X-Return-Format": "text"
            }
            response = requests.get(
                f"{self.API_URL}{url}",
                headers=headers,
                timeout=25,
            )
            response.raise_for_status()
            html_or_text = response.text or ""
            text = " ".join(html_or_text.split())
            short = text[:5000]

            # Keep interface similar to DomainCrawler output.
            return {
                "success": True,
                "domain": domain,
                "company_name": domain.split(".")[0].replace("-", " ").title(),
                "company_description": short[:300],
                "raw_content": short,
                "emails": [],
                "linkedin_urls": self._extract_linkedin_urls(html_or_text),
            }
        except Exception as exc:
            logger.warning("Jina AI scrape failed for %s, fallback to DomainCrawler: %s", domain, exc)
            return self._fallback.crawl_domain(domain)

    @staticmethod
    def _extract_linkedin_urls(text: str):
        linkedin_urls = []
        for token in text.split():
            if "linkedin.com/in/" in token and token.startswith("http"):
                linkedin_urls.append(token.strip())
        # de-duplicate while preserving order
        seen = set()
        unique = []
        for url in linkedin_urls:
            # Strip common punctuation from end
            clean_url = url.rstrip('"',).rstrip("'").rstrip(",")
            if clean_url not in seen:
                seen.add(clean_url)
                unique.append(clean_url)
        return unique[:10]
