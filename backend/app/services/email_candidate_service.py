"""Evidence-gated Email Candidate Service — Sprint 2.

IMPORTANT EMAIL QUALITY RULES (from Sprint 2 spec):
  - MX record existing ≠ mailbox existing.
  - Pattern inference ≠ verified email.
  - Candidates are ONLY generated when evidence exists from observed company emails.
  - If only generic emails (info@, contact@) were found — no personal candidates.

Pipeline:
  1. Collect observed emails from the crawled company pages.
  2. Detect the dominant pattern used by that company.
  3. If evidence is strong enough, generate candidates for the target person.
  4. Label every candidate accurately: source=pattern_inference, unverified.

Never generates candidates just because MX exists.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import List, Optional


# ── Generic/role email prefixes — never count as evidence ─────────────────────
_ROLE_PREFIXES = frozenset({
    "info", "contact", "hello", "support", "admin", "noreply", "no-reply",
    "team", "sales", "marketing", "hr", "help", "office", "enquiries",
    "enquiry", "inquiry", "mail", "postmaster", "webmaster", "abuse",
    "unsubscribe", "newsletter", "billing", "accounts", "press", "media",
    "general", "service", "jobs", "careers", "recruitment",
})


def _is_generic(email: str) -> bool:
    local = email.split("@")[0].lower() if "@" in email else email.lower()
    return local in _ROLE_PREFIXES


def _ascii_clean(s: str) -> str:
    """Convert accented characters to ASCII and strip non-alphanumeric (except -)."""
    normalized = unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9-]", "", normalized.lower())


@dataclass
class PatternEvidence:
    """Describes a detected email format pattern with evidence."""
    pattern: str          # e.g. "first.last"
    template: str         # e.g. "{first}.{last}@{domain}"
    examples: list[str] = field(default_factory=list)
    confidence: int = 0   # 0–100


@dataclass
class EmailCandidate:
    """A single candidate email address with metadata."""
    email: str
    pattern: str
    evidence: list[str]
    confidence: int
    source: str = "pattern_inference"
    verification_status: str = "UNVERIFIED"
    send_eligibility: str = "VERIFY_REQUIRED"
    is_generic: bool = False


# ── Pattern templates ──────────────────────────────────────────────────────────
_PATTERNS: list[tuple[str, str, re.Pattern]] = [
    # (pattern_name, template, detection_regex)
    ("first.last",  "{first}.{last}",  re.compile(r"^([a-z]+)\.([a-z]+)$")),
    ("firstlast",   "{first}{last}",   re.compile(r"^([a-z]+)([a-z]{4,})$")),
    ("first_last",  "{first}_{last}",  re.compile(r"^([a-z]+)_([a-z]+)$")),
    ("flast",       "{fi}{last}",      re.compile(r"^([a-z])([a-z]{3,})$")),
    ("f.last",      "{fi}.{last}",     re.compile(r"^([a-z])\.([a-z]+)$")),
    ("first",       "{first}",         re.compile(r"^([a-z]{3,})$")),
    ("last.first",  "{last}.{first}",  re.compile(r"^([a-z]+)\.([a-z]+)$")),
]

# Minimum number of personal (non-generic) email addresses needed before
# we consider the pattern evidence strong enough to generate a candidate.
MIN_EVIDENCE_EMAILS = 2


def _detect_patterns(personal_emails: list[str]) -> list[PatternEvidence]:
    """Detect the email format pattern(s) used by a set of observed personal emails."""
    if len(personal_emails) < 1:
        return []

    votes: dict[str, PatternEvidence] = {}

    for email in personal_emails:
        local = email.split("@")[0].lower()

        for pat_name, template, regex in _PATTERNS:
            m = regex.fullmatch(local)
            if not m:
                continue
            if pat_name not in votes:
                votes[pat_name] = PatternEvidence(
                    pattern=pat_name,
                    template=template,
                    examples=[email],
                    confidence=0,
                )
            else:
                if email not in votes[pat_name].examples:
                    votes[pat_name].examples.append(email)

    # Score: more examples → higher confidence.  Cap at 95.
    for ev in votes.values():
        n = len(ev.examples)
        ev.confidence = min(95, 40 + (n - 1) * 15)

    # Return sorted by confidence desc
    return sorted(votes.values(), key=lambda e: -e.confidence)


def _apply_template(template: str, first: str, last: str, domain: str) -> Optional[str]:
    """Build an email address from a template."""
    f = _ascii_clean(first)
    l = _ascii_clean(last)
    fi = f[0] if f else ""
    li = l[0] if l else ""

    if not f or not domain:
        return None

    try:
        local = (
            template
            .replace("{first}", f)
            .replace("{last}", l)
            .replace("{fi}", fi)
            .replace("{li}", li)
        )
        if not local or local.startswith(".") or local.endswith("."):
            return None
        return f"{local}@{domain}"
    except Exception:
        return None


class EmailCandidateService:
    """Evidence-gated email candidate generator.

    Only generates candidates when actual personal email evidence exists.
    """

    def generate(
        self,
        *,
        first_name: str,
        last_name: str,
        domain: str,
        observed_emails: list[str],
        max_candidates: int = 3,
    ) -> list[EmailCandidate]:
        """Generate candidate emails for a person given observed company emails.

        Args:
            first_name:      Target person's given name.
            last_name:       Target person's family name.
            domain:          Company domain (e.g. 'acme.com').
            observed_emails: All emails found on the company website (incl. generic).
            max_candidates:  Maximum number of candidates to return.

        Returns:
            List of EmailCandidate objects.  Empty list if insufficient evidence.
        """
        if not first_name or not domain:
            return []

        # Separate personal from generic
        personal = [e for e in observed_emails if not _is_generic(e) and "@" in e]
        # Filter to same domain
        personal = [e for e in personal if e.split("@")[1].lower() == domain.lower()]

        # RULE: only generate if we have evidence from ≥1 personal email.
        # The target person's own email (if it happens to be in observed_emails) doesn't count.
        target_candidates = {
            _apply_template(t, first_name, last_name, domain)
            for _, t, _ in _PATTERNS
            if _apply_template(t, first_name, last_name, domain)
        }
        evidence_emails = [e for e in personal if e not in target_candidates]

        if not evidence_emails:
            # No personal email evidence → cannot generate justified candidates
            return []

        patterns = _detect_patterns(evidence_emails)
        if not patterns:
            return []

        candidates: list[EmailCandidate] = []
        seen: set[str] = set()

        for ev in patterns[:max_candidates]:
            email = _apply_template(ev.template, first_name, last_name, domain)
            if not email or email in seen:
                continue
            seen.add(email)

            # Confidence: pattern confidence penalized if evidence is thin
            conf = ev.confidence
            if len(evidence_emails) < MIN_EVIDENCE_EMAILS:
                conf = max(0, conf - 20)   # thin evidence penalty

            candidates.append(EmailCandidate(
                email=email,
                pattern=ev.pattern,
                evidence=ev.examples,
                confidence=conf,
                source="pattern_inference",
                verification_status="UNVERIFIED",
                send_eligibility="VERIFY_REQUIRED",
                is_generic=False,
            ))

        return candidates[:max_candidates]

    def has_sufficient_evidence(self, observed_emails: list[str], domain: str) -> bool:
        """Return True if there's enough evidence to justify pattern inference."""
        personal = [
            e for e in observed_emails
            if not _is_generic(e) and "@" in e
            and e.split("@")[1].lower() == domain.lower()
        ]
        return len(personal) >= 1
