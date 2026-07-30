"""
TieredEmailVerifier
--------------------
Drop-in replacement for the original SmtpValidator.

Assigns every candidate email a confidence tier instead of a flat
verified/not-verified boolean. This is the core protection against
sending to bad addresses and damaging domain reputation.

Tiers:
  TIER_1_FOUND        - email was directly scraped from the company site (highest confidence)
  TIER_2_VERIFIED      - pattern-guessed, SMTP-confirmed, domain is NOT catch-all
  TIER_3_UNCERTAIN     - pattern-guessed on a catch-all domain, or SMTP check inconclusive
  INVALID              - syntax invalid, disposable, role-based, or MX lookup failed

Only TIER_1_FOUND and TIER_2_VERIFIED should be allowed into the SendGate
by default. TIER_3_UNCERTAIN should be stored but excluded from automatic
outreach.

IMPORTANT: run this module's SMTP checks from a dedicated verification IP,
never from the same IP/domain you use to actually send outreach email.
A noisy verification pattern (many rapid connect/RCPT attempts) can itself
trigger blocklisting, and you don't want that risk touching your sender
reputation.
"""

import re
import random
import smtplib
import socket
import string
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

import dns.resolver


class Tier(str, Enum):
    TIER_1_FOUND = "tier_1_found"
    TIER_2_VERIFIED = "tier_2_verified"
    TIER_3_UNCERTAIN = "tier_3_uncertain"
    INVALID = "invalid"


# Role-based / non-human prefixes we never want to send cold outreach to.
ROLE_BASED_PREFIXES = {
    "info", "admin", "support", "sales", "contact", "hello", "help",
    "noreply", "no-reply", "office", "team", "billing", "careers",
    "jobs", "press", "media", "webmaster", "postmaster", "abuse",
}

# Known disposable / throwaway email domains worth filtering (extend as needed).
DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "10minutemail.com",
    "tempmail.com", "yopmail.com", "trashmail.com",
}

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")


@dataclass
class VerificationResult:
    email: str
    tier: Tier
    is_catch_all: Optional[bool] = None
    reason: str = ""
    mx_host: Optional[str] = None


@dataclass
class DomainCatchAllCache:
    """
    Caches catch-all results per domain for the life of a discovery run
    (or longer, if you back this with a DB table) so you don't re-probe
    the same domain for every guessed email at that company.
    """
    _cache: dict = field(default_factory=dict)

    def get(self, domain: str) -> Optional[bool]:
        return self._cache.get(domain)

    def set(self, domain: str, is_catch_all: bool) -> None:
        self._cache[domain] = is_catch_all


def is_syntactically_valid(email: str) -> bool:
    return bool(EMAIL_REGEX.match(email))


def is_role_based(email: str) -> bool:
    local_part = email.split("@")[0].lower()
    return local_part in ROLE_BASED_PREFIXES


def is_disposable(email: str) -> bool:
    domain = email.split("@")[-1].lower()
    return domain in DISPOSABLE_DOMAINS


def get_mx_host(domain: str) -> Optional[str]:
    """Return the highest-priority MX host for a domain, or None if lookup fails."""
    try:
        answers = dns.resolver.resolve(domain, "MX")
        # Lower preference number = higher priority
        best = min(answers, key=lambda r: r.preference)
        return str(best.exchange).rstrip(".")
    except Exception:
        return None


def _random_fake_local_part(length: int = 20) -> str:
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=length))


def _smtp_probe(mx_host: str, from_address: str, to_address: str,
                 timeout: int = 8) -> Optional[bool]:
    """
    Connects to the MX host and asks whether `to_address` would be accepted,
    without actually sending a message (RCPT TO probe, then QUIT).

    Returns:
        True  - server indicates the mailbox is accepted (250)
        False - server indicates the mailbox is rejected (550/551/553 etc.)
        None  - inconclusive (timeout, greylisted, connection refused, etc.)
    """
    try:
        server = smtplib.SMTP(timeout=timeout)
        server.connect(mx_host, 25)
        server.helo(from_address.split("@")[-1])
        server.mail(from_address)
        code, _ = server.rcpt(to_address)
        server.quit()

        if code == 250:
            return True
        if code in (550, 551, 553, 554):
            return False
        # Anything else (450 greylisted, 421 temp fail, etc.) is inconclusive.
        return None
    except (smtplib.SMTPException, socket.error, socket.timeout):
        return None


def _smtp_probe_with_retry(mx_host: str, from_address: str, to_address: str,
                            retries: int = 1, retry_delay_seconds: int = 30) -> Optional[bool]:
    """
    Some servers greylist first-contact senders (soft-reject, then accept on
    retry after a delay) as an anti-spam measure. A single-attempt prober
    will misread this as "invalid." Retry once before giving up.
    """
    result = _smtp_probe(mx_host, from_address, to_address)
    if result is not None:
        return result

    if retries > 0:
        time.sleep(retry_delay_seconds)
        return _smtp_probe_with_retry(
            mx_host, from_address, to_address,
            retries=retries - 1, retry_delay_seconds=retry_delay_seconds,
        )
    return None


def check_catch_all(domain: str, mx_host: str, from_address: str,
                     cache: Optional[DomainCatchAllCache] = None) -> Optional[bool]:
    """
    Determines whether a domain is catch-all by probing a deliberately
    fake, near-impossible-to-collide local part. If the server accepts
    that too, every pattern-guessed address on this domain is untrustworthy
    on SMTP grounds alone.
    """
    if cache is not None:
        cached = cache.get(domain)
        if cached is not None:
            return cached

    fake_address = f"{_random_fake_local_part()}@{domain}"
    result = _smtp_probe_with_retry(mx_host, from_address, fake_address)

    # Inconclusive catch-all check -> treat as unknown, not as "not catch-all".
    if cache is not None and result is not None:
        cache.set(domain, result)

    return result


def verify_email(
    email: str,
    from_address: str,
    was_directly_found_on_site: bool = False,
    catch_all_cache: Optional[DomainCatchAllCache] = None,
) -> VerificationResult:
    """
    Main entry point. Runs an email through the full tiering pipeline.

    Args:
        email: the candidate email address.
        from_address: the MAIL FROM address to use for probes (use your
            dedicated verification domain here, not your sending domain).
        was_directly_found_on_site: True if this email was scraped verbatim
            from the company's website (not pattern-guessed). These get
            Tier 1 automatically without needing an SMTP probe.
        catch_all_cache: optional cache to avoid re-probing the same
            domain's catch-all status repeatedly within a run.
    """
    email = email.strip().lower()

    if not is_syntactically_valid(email):
        return VerificationResult(email, Tier.INVALID, reason="invalid_syntax")
    if is_role_based(email):
        return VerificationResult(email, Tier.INVALID, reason="role_based_address")
    if is_disposable(email):
        return VerificationResult(email, Tier.INVALID, reason="disposable_domain")

    domain = email.split("@")[-1]
    mx_host = get_mx_host(domain)
    if not mx_host:
        return VerificationResult(email, Tier.INVALID, reason="no_mx_record")

    # Directly-found emails skip guessing risk entirely -> Tier 1.
    if was_directly_found_on_site:
        return VerificationResult(
            email, Tier.TIER_1_FOUND, mx_host=mx_host,
            reason="found_published_on_site",
        )

    # From here on, this is a pattern-guessed address -> needs SMTP + catch-all check.
    is_catch_all = check_catch_all(domain, mx_host, from_address, cache=catch_all_cache)

    if is_catch_all is True:
        return VerificationResult(
            email, Tier.TIER_3_UNCERTAIN, is_catch_all=True, mx_host=mx_host,
            reason="domain_is_catch_all",
        )

    smtp_result = _smtp_probe_with_retry(mx_host, from_address, email)

    if smtp_result is True and is_catch_all is False:
        return VerificationResult(
            email, Tier.TIER_2_VERIFIED, is_catch_all=False, mx_host=mx_host,
            reason="smtp_confirmed_non_catch_all",
        )
    if smtp_result is False:
        return VerificationResult(
            email, Tier.INVALID, is_catch_all=is_catch_all, mx_host=mx_host,
            reason="smtp_rejected",
        )

    # Inconclusive SMTP result, or catch-all status itself unknown.
    return VerificationResult(
        email, Tier.TIER_3_UNCERTAIN, is_catch_all=is_catch_all, mx_host=mx_host,
        reason="inconclusive_smtp_or_catch_all_unknown",
    )


if __name__ == "__main__":
    # Quick smoke test against syntax/role/disposable filtering (no live SMTP calls).
    cache = DomainCatchAllCache()
    samples = ["info@example.com", "not-an-email", "john.doe@mailinator.com"]
    for s in samples:
        print(s, "->", "invalid" if not is_syntactically_valid(s) else
              ("role-based" if is_role_based(s) else
               ("disposable" if is_disposable(s) else "passes pre-checks")))
