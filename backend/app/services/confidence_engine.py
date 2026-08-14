"""Confidence Engine — Sprint 2.

Calculates a 0–100 confidence score for a company lead card based on
which signals are present. No API calls.

Signal weights:
  Company found (name + domain)  : 25
  Website successfully crawled   : 10
  Decision maker found           : 25
  Email found — public/crawled   : 20
  Email found — pattern-gen only :  8
  MX record confirmed            :  5
  SMTP probe succeeded           :  7
  Not a role/generic address     :  5
  Not a disposable address       :  3
                                   ---
  Max                            : 100
"""
from __future__ import annotations

_ROLE_PREFIXES = frozenset({
    "info", "contact", "hello", "support", "admin", "noreply", "no-reply",
    "team", "sales", "marketing", "hr", "help", "office", "enquiries",
    "enquiry", "inquiry", "mail", "postmaster", "webmaster",
})


def is_role_address(email: str) -> bool:
    """Return True if the email looks like a generic role address."""
    local = email.split("@")[0].lower() if "@" in email else email.lower()
    return local in _ROLE_PREFIXES


def calculate_confidence(
    *,
    has_company: bool = False,
    website_crawled: bool = False,
    has_decision_maker: bool = False,
    email_found: bool = False,
    email_is_public: bool = False,       # True = scraped from website; False = pattern-generated
    mx_found: bool = False,
    smtp_verified: bool = False,
    is_role: bool = False,
    is_disposable: bool = False,
) -> int:
    """Return an integer confidence score 0–100.

    Args:
        has_company:          Company name and domain discovered.
        website_crawled:      Website was successfully crawled.
        has_decision_maker:   A decision maker name/title was found.
        email_found:          An email address exists for this lead.
        email_is_public:      Email was found on the public website (vs. pattern-generated).
        mx_found:             DNS MX record confirmed for the email domain.
        smtp_verified:        SMTP RCPT TO probe returned 250.
        is_role:              Email is a generic role address (info@, sales@, etc.).
        is_disposable:        Email domain is a known disposable provider.
    """
    score = 0

    if has_company:
        score += 25
    if website_crawled:
        score += 10
    if has_decision_maker:
        score += 25
    if email_found:
        if email_is_public:
            score += 20
        else:
            score += 8
    if mx_found:
        score += 5
    if smtp_verified:
        score += 7
    if email_found and not is_role:
        score += 5
    if email_found and not is_disposable:
        score += 3

    return min(100, max(0, score))
