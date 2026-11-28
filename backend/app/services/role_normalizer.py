"""Role Normalizer — Sprint 2.

Maps discovered job titles to canonical role groups.
Used for:
  - Target role matching (user asks for "Founder", system finds "Co-Founder & CEO")
  - Title normalization for scoring and display

No LLM calls. Pure regex/string matching.
"""
from __future__ import annotations

import re
from typing import Optional


# ── Canonical role groups ─────────────────────────────────────────────────────
# Each group has a canonical label and a list of keyword patterns to match.
# Patterns are matched case-insensitively against the full title string.

ROLE_GROUPS: list[dict] = [
    {
        "group": "Founder",
        "label": "Founder / Executive",
        "patterns": [
            r"\bfounder\b", r"\bco[-\s]?founder\b", r"\bowner\b",
        ],
    },
    {
        "group": "CEO",
        "label": "CEO / Executive",
        "patterns": [
            r"\bceo\b", r"\bchief executive\b", r"\bpresident\b",
        ],
    },
    {
        "group": "CTO",
        "label": "CTO / Technology",
        "patterns": [
            r"\bcto\b", r"\bchief technology\b", r"\bchief technical\b",
        ],
    },
    {
        "group": "COO",
        "label": "COO / Operations",
        "patterns": [
            r"\bcoo\b", r"\bchief operating\b",
        ],
    },
    {
        "group": "CMO",
        "label": "CMO / Marketing",
        "patterns": [
            r"\bcmo\b", r"\bchief marketing\b",
        ],
    },
    {
        "group": "CFO",
        "label": "CFO / Finance",
        "patterns": [
            r"\bcfo\b", r"\bchief financial\b", r"\bfinance director\b",
        ],
    },
    {
        "group": "VP Sales",
        "label": "VP / Head of Sales",
        "patterns": [
            r"\bvp\s+sales\b", r"\bvice\s+president\s+sales\b",
            r"\bhead\s+of\s+sales\b", r"\bsales\s+director\b",
            r"\bsales\s+vp\b",
        ],
    },
    {
        "group": "VP Marketing",
        "label": "VP / Head of Marketing",
        "patterns": [
            r"\bvp\s+marketing\b", r"\bhead\s+of\s+marketing\b",
            r"\bmarketing\s+director\b",
        ],
    },
    {
        "group": "VP Engineering",
        "label": "VP / Head of Engineering",
        "patterns": [
            r"\bvp\s+engineering\b", r"\bhead\s+of\s+engineering\b",
            r"\bengineering\s+director\b",
        ],
    },
    {
        "group": "VP Product",
        "label": "VP / Head of Product",
        "patterns": [
            r"\bvp\s+product\b", r"\bhead\s+of\s+product\b",
            r"\bproduct\s+director\b",
        ],
    },
    {
        "group": "Managing Director",
        "label": "Managing Director",
        "patterns": [
            r"\bmanaging\s+director\b", r"\bmd\b",
        ],
    },
    {
        "group": "Director",
        "label": "Director",
        "patterns": [r"\bdirector\b"],
    },
    {
        "group": "Manager",
        "label": "Manager",
        "patterns": [r"\bmanager\b"],
    },
]

# ── Group equivalency map for matching ────────────────────────────────────────
# Maps user-requested role → list of group names that match it.
_EQUIVALENTS: dict[str, list[str]] = {
    "founder":      ["Founder", "CEO", "Managing Director"],
    "ceo":          ["CEO", "Founder", "Managing Director"],
    "cto":          ["CTO"],
    "coo":          ["COO"],
    "cmo":          ["CMO", "VP Marketing"],
    "cfo":          ["CFO"],
    "vp":           ["VP Sales", "VP Marketing", "VP Engineering", "VP Product"],
    "vp sales":     ["VP Sales"],
    "head of sales":["VP Sales"],
    "director":     ["Director", "VP Sales", "VP Marketing", "VP Engineering", "VP Product"],
    "manager":      ["Manager"],
    "executive":    ["Founder", "CEO", "COO", "CFO", "CMO", "CTO", "Managing Director"],
}


def normalize_title(title: str) -> Optional[str]:
    """Return the canonical role group label for a job title, or None."""
    t = (title or "").strip()
    if not t:
        return None
    for group in ROLE_GROUPS:
        for pat in group["patterns"]:
            if re.search(pat, t, re.IGNORECASE):
                return group["label"]
    return title.strip()   # Return verbatim if no group matched


def get_role_group(title: str) -> Optional[str]:
    """Return the role group key (e.g. 'Founder', 'VP Sales') or None."""
    t = (title or "").strip()
    for group in ROLE_GROUPS:
        for pat in group["patterns"]:
            if re.search(pat, t, re.IGNORECASE):
                return group["group"]
    return None


def title_matches_target(found_title: str, target_role: str) -> bool:
    """Return True if a discovered title matches the user's requested role.

    Examples:
        title_matches_target("Co-Founder & CEO", "Founder") → True
        title_matches_target("Head of Sales", "VP Sales")   → True
        title_matches_target("Marketing Intern", "Founder")  → False
    """
    if not found_title or not target_role:
        return False

    found_group = get_role_group(found_title)
    if not found_group:
        return False

    # Normalize target
    target_key = target_role.strip().lower()

    # Direct group match
    if target_key == found_group.lower():
        return True

    # Equivalency table
    for key, groups in _EQUIVALENTS.items():
        if key in target_key and found_group in groups:
            return True

    # Substring match as final fallback
    return target_key in found_title.lower()


def title_priority(title: str) -> int:
    """Return a numeric priority for sorting (lower = higher priority)."""
    group = get_role_group(title or "")
    order = [
        "Founder", "CEO", "COO", "CTO", "CMO", "CFO",
        "Managing Director", "VP Sales", "VP Marketing",
        "VP Engineering", "VP Product", "Director", "Manager",
    ]
    try:
        return order.index(group) + 1 if group else 99
    except ValueError:
        return 99
