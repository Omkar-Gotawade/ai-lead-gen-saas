"""Free Email Verifier — Sprint 2.

Verifies email addresses using only free, public methods:
  1. Syntax check (regex)
  2. Disposable domain check (known blocklist)
  3. Role address detection
  4. DNS MX record lookup  (requires dnspython)
  5. SMTP probe            (socket/smtplib — no email sent)

Returns a structured verdict dict:
  {
    "email": str,
    "status": "verified" | "catch_all" | "likely" | "risky" | "invalid" | "unknown",
    "confidence": int (0-100 contribution from verification alone),
    "mx_found": bool,
    "smtp_valid": bool,
    "is_role": bool,
    "is_disposable": bool,
    "source": "free_verifier",
  }

Never sends an actual email. Port 25 or 587 may be blocked on some hosts —
the code handles that gracefully and falls back to MX-only verdict.
"""
from __future__ import annotations

import logging
import re
import smtplib
import socket
from typing import Optional

logger = logging.getLogger(__name__)

# ── Disposable domain blocklist (top offenders) ───────────────────────────────
_DISPOSABLE_DOMAINS: frozenset[str] = frozenset({
    "mailinator.com", "guerrillamail.com", "10minutemail.com", "temp-mail.org",
    "throwaway.email", "yopmail.com", "sharklasers.com", "guerrillamailblock.com",
    "grr.la", "guerrillamail.info", "spam4.me", "trashmail.com", "trashmail.me",
    "trashmail.net", "dispostable.com", "mailnull.com", "spamgourmet.com",
    "spamgourmet.net", "spamgourmet.org", "maildrop.cc", "fakeinbox.com",
    "getairmail.com", "filzmail.com", "spamfree24.org", "discard.email",
    "tempr.email", "nwytg.com", "crazymailing.com", "mohmal.com", "bnckms.com",
    "binkmail.com", "bobmail.info", "cheatmail.de", "deadaddress.com",
    "emailondeck.com", "einrot.com", "fakemailgenerator.com", "gowikibooks.com",
    "spamoff.de", "throwam.com", "mailexpire.com", "mailscrap.com", "mytrashmail.com",
    "nowmymail.com", "objectmail.com", "pookmail.com", "rppkn.com", "sofort-mail.de",
    "spamthisplease.com", "supergreatmail.com", "tempinbox.com", "tempmail.de",
    "tempmailer.de", "thankyou2010.com", "trashdevil.com", "turual.com",
    "uggsrock.com", "willhackforfood.biz", "zippymail.info",
})

# ── Role/generic address local-parts ─────────────────────────────────────────
_ROLE_PREFIXES: frozenset[str] = frozenset({
    "info", "contact", "hello", "support", "admin", "noreply", "no-reply",
    "team", "sales", "marketing", "hr", "help", "office", "enquiries",
    "enquiry", "inquiry", "mail", "postmaster", "webmaster", "abuse",
    "unsubscribe", "newsletter", "billing", "accounts", "press", "media",
})

# ── Email syntax regex ────────────────────────────────────────────────────────
_EMAIL_RE = re.compile(
    r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$"
)

# ── SMTP probe settings ───────────────────────────────────────────────────────
_SMTP_TIMEOUT = 8          # seconds per connection
_SMTP_FROM    = "verify@prosario-check.com"
_SMTP_PORTS   = [25, 587]   # try 25 first (direct), then 587 (submission)


def _syntax_ok(email: str) -> bool:
    return bool(_EMAIL_RE.match(email.strip()))


def _get_domain(email: str) -> str:
    return email.split("@")[1].lower() if "@" in email else ""


def _is_disposable(domain: str) -> bool:
    return domain in _DISPOSABLE_DOMAINS


def _is_role(email: str) -> bool:
    local = email.split("@")[0].lower()
    return local in _ROLE_PREFIXES


def _mx_records(domain: str) -> tuple[list[str], str]:
    """Return (sorted MX hostnames, error_type) for domain.

    error_type values:
      ""           — success (mx_list may still be empty if domain has no MX)
      "nxdomain"   — domain does not exist
      "network"    — timeout or connection error (inconclusive)
    """
    try:
        import dns.resolver
        import dns.exception
        try:
            answers = dns.resolver.resolve(domain, "MX", lifetime=6)
            return ([str(r.exchange).rstrip(".") for r in sorted(answers, key=lambda r: r.preference)], "")
        except dns.resolver.NXDOMAIN:
            return ([], "nxdomain")
        except dns.resolver.NoAnswer:
            # Domain exists but has no MX record — check for A record as fallback
            try:
                a = dns.resolver.resolve(domain, "A", lifetime=4)
                # Domain is live but no dedicated MX — mail may still work via A record
                return ([domain], "no_mx")
            except Exception:
                return ([], "no_mx")
        except (dns.exception.Timeout, dns.resolver.NoNameservers, Exception) as e:
            logger.debug("MX DNS network error for %s: %s", domain, e)
            return ([], "network")
    except ImportError:
        logger.warning("dnspython not installed — skipping MX lookup")
        return ([], "network")


def _smtp_probe(mx_host: str, email: str) -> Optional[bool]:
    """Probe MX server for email existence. Returns True/False/None (catch-all/unknown).

    Connects to port 25 (then 587 as fallback), sends EHLO + MAIL FROM + RCPT TO.
    Never sends DATA — this is a handshake probe only.

    Returns:
        True  — 250 response to RCPT TO (address accepted)
        False — 5xx response (address rejected)
        None  — 2xx but likely a catch-all, or connection failed
    """
    for port in _SMTP_PORTS:
        try:
            with smtplib.SMTP(timeout=_SMTP_TIMEOUT) as smtp:
                smtp.connect(mx_host, port)
                smtp.ehlo("prosario-verify.com")
                smtp.mail(_SMTP_FROM)
                code, _ = smtp.rcpt(email)
                if code == 250:
                    return True
                elif code >= 500:
                    return False
                return None  # 4xx or unexpected — inconclusive
        except smtplib.SMTPRecipientsRefused:
            return False
        except (smtplib.SMTPConnectError, socket.timeout, ConnectionRefusedError, OSError):
            continue  # Try next port
        except Exception as exc:
            logger.debug("SMTP probe error for %s on port %d: %s", mx_host, port, exc)
            continue
    return None  # All ports failed — blocked or unreachable


def _detect_catch_all(mx_host: str, domain: str) -> bool:
    """Test if server accepts mail for a clearly non-existent address."""
    canary = f"__prosario_canary_xqz7@{domain}"
    result = _smtp_probe(mx_host, canary)
    return result is True  # Accepted a garbage address → catch-all


def verify(email: str) -> dict:
    """Full free verification pipeline for a single email address.

    Returns a verdict dict — see module docstring for fields.
    """
    email = email.strip().lower()

    base = {
        "email": email,
        "status": "unknown",
        "confidence": 0,
        "mx_found": False,
        "smtp_valid": False,
        "is_role": False,
        "is_disposable": False,
        "source": "free_verifier",
    }

    # 1. Syntax
    if not _syntax_ok(email):
        base["status"] = "invalid"
        return base

    domain = _get_domain(email)

    # 2. Disposable
    if _is_disposable(domain):
        base["status"] = "risky"
        base["is_disposable"] = True
        base["confidence"] = 5
        return base

    # 3. Role address — mark but continue verifying
    role = _is_role(email)
    base["is_role"] = role

    # 4. MX lookup
    mx_list, mx_error = _mx_records(domain)

    if mx_error == "nxdomain":
        # Domain provably does not exist — definitely invalid
        base["status"] = "invalid"
        base["confidence"] = 2
        return base

    if mx_error == "network" or mx_error == "":
        # Either a real network failure (Docker port block) OR we got results
        if mx_list:
            base["mx_found"] = True
        else:
            if mx_error == "network":
                # DNS itself is broken — can't verify, treat as unknown/likely
                base["status"] = "likely" if not role else "risky"
                base["confidence"] = 35 if not role else 15
                return base
            else:
                # No MX records found and domain exists — truly no mail server
                base["status"] = "invalid"
                base["confidence"] = 5
                return base

    if mx_error == "no_mx":
        # Has A record but no MX — might work with A-record routing
        base["mx_found"] = True
        base["status"] = "likely" if not role else "risky"
        base["confidence"] = 30 if not role else 10
        return base

    # 5. SMTP probe
    primary_mx = mx_list[0]
    catch_all = _detect_catch_all(primary_mx, domain)

    if catch_all:
        base["status"] = "catch_all"
        base["smtp_valid"] = False
        base["confidence"] = 40 if not role else 25
        return base

    smtp_result = _smtp_probe(primary_mx, email)

    if smtp_result is True:
        base["status"] = "verified"
        base["smtp_valid"] = True
        base["confidence"] = 90 if not role else 60
    elif smtp_result is False:
        base["status"] = "invalid"
        base["smtp_valid"] = False
        base["confidence"] = 5
    else:
        # SMTP unreachable (port blocked / timeout) — MX confirmed, fall back to "likely"
        if role:
            base["status"] = "risky"
            base["confidence"] = 30
        else:
            base["status"] = "likely"
            base["confidence"] = 55

    return base


def verify_batch(emails: list[str], max_workers: int = 6) -> list[dict]:
    """Verify a list of emails concurrently.

    Args:
        emails:      List of email addresses to verify.
        max_workers: Thread pool size (default 6).

    Returns:
        List of verdict dicts in the same order as input.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    if not emails:
        return []

    results_map: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(verify, e): e for e in emails}
        for future in as_completed(futures):
            email_key = futures[future]
            try:
                results_map[email_key] = future.result()
            except Exception as exc:
                logger.warning("verify_batch error for %s: %s", email_key, exc)
                results_map[email_key] = {
                    "email": email_key,
                    "status": "unknown",
                    "confidence": 0,
                    "mx_found": False,
                    "smtp_valid": False,
                    "is_role": False,
                    "is_disposable": False,
                    "source": "free_verifier",
                }

    return [results_map.get(e, {"email": e, "status": "unknown", "confidence": 0}) for e in emails]
