"""
CompanySearchService
---------------------
Adapter wrapping company_search.py for use inside the Celery worker.

Provides the same dict-list return shape that SerpScraper used so the
worker call site needs minimal changes:
    [{"domain": str, "company_name": str, "source_url": str}, ...]
"""
from __future__ import annotations

import logging
from typing import List, Set

from .company_search import search_companies, CompanyResult

logger = logging.getLogger(__name__)


class CompanySearchService:
    """DuckDuckGo-backed company discovery. Replaces SerpScraper."""

    def search(
        self,
        keywords: str,
        existing_domains: Set[str],
        max_results: int = 20,
    ) -> List[dict]:
        """Run one search query and return filtered, deduped company results.

        Args:
            keywords:         Search strategy string from AiDiscoveryService.
            existing_domains: Normalised domains already in the DB — excluded
                              automatically so we always discover fresh companies.
            max_results:      Cap on returned results.

        Returns:
            List of dicts with keys: domain, company_name, source_url
        """
        try:
            results: List[CompanyResult] = search_companies(
                query=keywords,
                existing_domains=existing_domains,
                max_results=max_results,
                request_delay_seconds=2.0,
            )
        except Exception as exc:
            logger.warning("CompanySearchService.search failed: %s", exc)
            return []

        logger.info(
            "CompanySearchService: query=%r → %d results (after dedup)",
            keywords, len(results),
        )
        return [
            {
                "domain": r.domain,
                "company_name": r.title,  # DDG title used as best-effort name
                "source_url": r.result_url,
            }
            for r in results
        ]
