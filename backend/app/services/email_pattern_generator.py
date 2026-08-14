"""Email Pattern Generator — Sprint 2.

Given a person's full name and company domain, produces candidate email
address patterns in priority order. These are *candidates only* and must
be verified before being used as a lead's email.

No API calls, no external dependencies beyond Python stdlib.
"""
from __future__ import annotations
import re
import unicodedata
from typing import List


def _ascii(s: str) -> str:
    """Convert accented characters to their ASCII equivalents."""
    return unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode("ascii")


def _clean(part: str) -> str:
    """Lowercase, ASCII-ise, strip non-alphanumeric except hyphens."""
    return re.sub(r"[^a-z0-9-]", "", _ascii(part).lower())


def generate_patterns(first_name: str, last_name: str, domain: str) -> List[str]:
    """Return email candidate patterns in descending probability order.

    Args:
        first_name: Given name of the decision maker.
        last_name: Family name of the decision maker.
        domain: Company domain (e.g. 'acme.com').

    Returns:
        Ordered list of candidate email addresses. Empty list if inputs are
        insufficient to generate meaningful patterns.
    """
    f = _clean(first_name)
    l = _clean(last_name)
    d = domain.lower().strip()

    if not f or not d:
        return []

    # First initial
    fi = f[0] if f else ""
    li = l[0] if l else ""

    patterns: List[str] = []

    if l:
        patterns = [
            f"{f}@{d}",                    # john@acme.com        (most common)
            f"{f}.{l}@{d}",               # john.smith@acme.com
            f"{fi}{l}@{d}",               # jsmith@acme.com
            f"{fi}.{l}@{d}",              # j.smith@acme.com
            f"{f}_{l}@{d}",               # john_smith@acme.com
            f"{l}.{f}@{d}",               # smith.john@acme.com
            f"{l}@{d}",                   # smith@acme.com
            f"{f}{l}@{d}",                # johnsmith@acme.com
            f"{fi}{li}@{d}",              # js@acme.com           (rare)
        ]
    else:
        # Only first name available
        patterns = [f"{f}@{d}"]

    # Deduplicate while preserving order
    seen = set()
    unique = []
    for p in patterns:
        if p not in seen:
            seen.add(p)
            unique.append(p)
    return unique


def generate_generic_patterns(domain: str) -> List[str]:
    """Return common generic/role email addresses for a domain.

    These are lower priority and should only be used when no decision maker
    email can be discovered or verified.
    """
    d = domain.lower().strip()
    return [
        f"info@{d}",
        f"hello@{d}",
        f"contact@{d}",
        f"sales@{d}",
        f"team@{d}",
    ]
