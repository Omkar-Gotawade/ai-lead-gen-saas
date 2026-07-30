"""SMTP email validator — verifies if an email mailbox exists WITHOUT sending any email.

How it works:
1. Look up the MX (mail exchange) record for the domain
2. Connect to the mail server on port 25
3. Send HELO handshake
4. Send MAIL FROM (with a dummy sender)
5. Send RCPT TO with the target email
6. If the server replies 250 -> mailbox exists and accepts mail
7. If it replies 550/551 -> mailbox does not exist
8. Disconnect immediately — no email is ever sent

Limitations:
- Some servers use "catch-all" (accept any address regardless)
- Some servers block port 25 or greylist unknown senders
- When uncertain, we return is_deliverable=None and let caller decide

No external API. 100% free. No rate limits from our side.
"""
import socket
import smtplib
import logging
import dns.resolver
from typing import Optional, Dict

logger = logging.getLogger(__name__)

_TIMEOUT = 10  # seconds per connection attempt


def validate(email: str) -> Dict:
    """Check if an email mailbox likely exists via SMTP handshake.

    Returns:
        {
            "email": str,
            "is_deliverable": bool | None,  # None = catch-all/uncertain
            "catch_all": bool,
            "smtp_code": int | None,
            "reason": str,
        }
    """
    result = {
        "email": email,
        "is_deliverable": None,
        "catch_all": False,
        "smtp_code": None,
        "reason": "",
    }

    if not email or "@" not in email:
        result["is_deliverable"] = False
        result["reason"] = "Invalid email format"
        return result

    domain = email.split("@", 1)[1].lower()

    # Step 1: Get MX records
    mx_hosts = _get_mx_hosts(domain)
    if not mx_hosts:
        result["is_deliverable"] = False
        result["reason"] = "No MX records found for domain"
        return result

    # Step 2: Try each MX host until one works
    for mx_host in mx_hosts[:3]:
        smtp_result = _smtp_check(mx_host, email, domain)
        if smtp_result["smtp_code"] is not None:
            result.update(smtp_result)
            break

    if result["smtp_code"] is None:
        result["reason"] = "Could not connect to any mail server"
        # Uncertain — do not mark as false, let caller use pattern confidence

    return result


def _get_mx_hosts(domain: str) -> list:
    """Return MX hostnames sorted by priority (lowest priority number = highest priority)."""
    try:
        answers = dns.resolver.resolve(domain, "MX")
        mx_records = sorted(answers, key=lambda r: r.preference)
        return [str(r.exchange).rstrip(".") for r in mx_records]
    except Exception as exc:
        logger.debug("MX lookup failed for %s: %s", domain, exc)
        return []


def _smtp_check(mx_host: str, email: str, domain: str) -> Dict:
    """Perform the SMTP RCPT TO check against a mail server."""
    result = {"smtp_code": None, "is_deliverable": None, "catch_all": False, "reason": ""}

    try:
        with smtplib.SMTP(timeout=_TIMEOUT) as smtp:
            smtp.connect(mx_host, 25)
            smtp.ehlo_or_helo_if_needed()

            # Use a plausible-looking sender to avoid rejection
            smtp.mail("verify@emailchecker.io")

            # Check target email
            code, msg = smtp.rcpt(email)
            result["smtp_code"] = code
            msg_str = (msg or b"").decode("utf-8", errors="ignore").lower()

            if code == 250:
                # Could still be catch-all — check with a garbage address
                dummy = f"zzz_no_one_here_abc123@{domain}"
                catch_code, _ = smtp.rcpt(dummy)
                if catch_code == 250:
                    # Server accepts everything -> catch-all
                    result["catch_all"] = True
                    result["is_deliverable"] = None   # uncertain
                    result["reason"] = "Server is catch-all (accepts all addresses)"
                else:
                    result["is_deliverable"] = True
                    result["reason"] = "Mailbox exists (250 OK, not catch-all)"

            elif code in (550, 551, 552, 553, 554):
                result["is_deliverable"] = False
                result["reason"] = f"Mailbox does not exist (SMTP {code})"
            else:
                result["reason"] = f"Inconclusive SMTP response {code}"

    except smtplib.SMTPConnectError as exc:
        result["reason"] = f"Could not connect to {mx_host}: {exc}"
    except smtplib.SMTPServerDisconnected as exc:
        result["reason"] = f"Server disconnected: {exc}"
    except socket.timeout:
        result["reason"] = f"Connection to {mx_host} timed out"
    except Exception as exc:
        result["reason"] = f"SMTP check error: {exc}"

    return result


def validate_batch(emails: list) -> Dict[str, Dict]:
    """Validate multiple emails. Returns a dict keyed by email address."""
    return {email: validate(email) for email in emails}
