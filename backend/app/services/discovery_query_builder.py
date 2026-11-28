"""Discovery Query Builder — Sprint 2.

Converts a structured ICP (Ideal Customer Profile) into a set of search
query strings suitable for SERP / company search APIs.

Rules:
  - Fully deterministic — no LLM calls.
  - Queries are ranked by specificity (most specific first).
  - Company-level queries only; person-search queries are handled separately
    by the DM discovery layer inside keyword_search_worker.
"""
from __future__ import annotations

from typing import List, Optional


# ── Role synonym groups ────────────────────────────────────────────────────────
# Used to expand a user's requested job title into natural search variants.
_ROLE_SYNONYMS: dict[str, list[str]] = {
    "founder":        ["Founder", "Co-Founder", "Owner"],
    "ceo":            ["CEO", "Chief Executive"],
    "cto":            ["CTO", "Chief Technology Officer"],
    "coo":            ["COO", "Chief Operating Officer"],
    "cmo":            ["CMO", "Chief Marketing Officer"],
    "vp sales":       ["VP Sales", "Head of Sales", "Sales Director"],
    "vp marketing":   ["VP Marketing", "Head of Marketing", "Marketing Director"],
    "product":        ["Product Manager", "Head of Product", "VP Product"],
    "engineering":    ["Engineering Manager", "Head of Engineering", "VP Engineering"],
    "growth":         ["Growth Lead", "Head of Growth", "Growth Manager"],
    "hr":             ["HR Director", "Head of HR", "VP People"],
    "finance":        ["CFO", "Finance Director", "Head of Finance"],
    "legal":          ["General Counsel", "Legal Director", "Head of Legal"],
}

# ── Company size descriptor words ─────────────────────────────────────────────
_SIZE_WORDS: dict[str, list[str]] = {
    "1-10":   ["startup", "boutique"],
    "11-50":  ["startup", "small company"],
    "51-200": ["company", "mid-size company"],
    "201-500":["company", "mid-size company"],
    "501+":   ["enterprise", "large company"],
    "1-100":  ["startup", "SMB"],
    "10-100": ["startup", "SMB"],
    "100-500":["company", "mid-market company"],
}


def _role_terms(job_title: Optional[str]) -> list[str]:
    """Return natural title variants for a requested role."""
    if not job_title:
        return []
    normalized = job_title.strip().lower()
    for key, variants in _ROLE_SYNONYMS.items():
        if key in normalized or any(v.lower() in normalized for v in variants):
            return variants
    # Fallback: use verbatim
    return [job_title.strip()]


def _size_descriptors(company_size: Optional[str]) -> list[str]:
    """Return descriptive words for a company size range."""
    if not company_size:
        return []
    for key, words in _SIZE_WORDS.items():
        if key in company_size:
            return words
    return []


class DiscoveryQueryBuilder:
    """Converts an ICP into a ranked list of company-search query strings.

    Usage::

        qb = DiscoveryQueryBuilder()
        queries = qb.build(
            industry="SaaS",
            location="Mumbai",
            company_size="10-100",
            job_title="Founder",
            keywords="B2B",
        )
        # → ["B2B SaaS companies Mumbai", "B2B SaaS startups Mumbai", ...]
    """

    def build(
        self,
        *,
        industry: Optional[str] = None,
        location: Optional[str] = None,
        company_size: Optional[str] = None,
        job_title: Optional[str] = None,
        keywords: Optional[str] = None,
        max_queries: int = 6,
    ) -> List[str]:
        """Return a deduplicated, ranked list of search queries."""

        industry_str  = (industry or "").strip()
        location_str  = (location or "").strip()
        keywords_str  = (keywords or "").strip()

        role_terms  = _role_terms(job_title)
        size_descs  = _size_descriptors(company_size)

        queries: list[str] = []

        # ── Template layer 1: keywords + industry + location (core) ───────────
        core_parts = [keywords_str, industry_str]
        core = " ".join(p for p in core_parts if p)

        if core and location_str:
            queries.append(f"{core} companies {location_str}")

        if core:
            queries.append(f"{core} companies")

        # ── Template layer 2: size descriptors ────────────────────────────────
        for size in size_descs[:1]:          # one size word is enough
            if core and location_str:
                queries.append(f"{core} {size} {location_str}")
            if core:
                queries.append(f"{core} {size}")

        # ── Template layer 3: role-targeted queries ───────────────────────────
        for role in role_terms[:2]:          # top 2 role variants
            if core and location_str:
                queries.append(f"{core} {role} {location_str}")
            if core:
                queries.append(f"{core} {role}")

        # ── Template layer 4: industry-only fallback ──────────────────────────
        if industry_str and location_str:
            queries.append(f"{industry_str} companies {location_str}")
        if industry_str:
            queries.append(f"{industry_str} companies")

        # ── Deduplicate, strip, filter blanks ─────────────────────────────────
        seen: set[str] = set()
        unique: list[str] = []
        for q in queries:
            q = " ".join(q.split())          # normalise whitespace
            if q and q not in seen:
                seen.add(q)
                unique.append(q)

        return unique[:max_queries]

    def build_from_job_keywords(self, keywords: str) -> List[str]:
        """Wrap a raw keywords string as a single-query list (legacy compat)."""
        return [keywords.strip()] if keywords.strip() else []
