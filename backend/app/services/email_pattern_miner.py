"""In-house email pattern miner.

How it works (same as Hunter.io/Snov.io internally):
1. Scrape the company website (home, /about, /team, /contact pages)
2. Find any real email addresses already published publicly
3. Infer the email pattern (e.g. john.doe@company.com -> firstname.lastname)
4. Apply that pattern to generate candidate emails for specific people
5. Caller then runs SMTP validation to confirm existence

No external API needed. 100% free.
"""
import re
import logging
from typing import Optional, List, Tuple, Dict
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# Pages most likely to have staff emails
_CONTACT_PATHS = [
    "", "/contact", "/about", "/team"
]

# Only match emails whose domain looks like a real email domain (not image files)
# Rejects: name@2x-v2-scaled.jpg  name@0.75x.png  name@image.gif
_REAL_EMAIL_TLD = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9\-]+(?:\.[a-zA-Z0-9\-]+)*"
    r"\.(?!jpg|jpeg|png|gif|svg|webp|ico|bmp|mp4|mov|pdf|zip|tar|gz|js|css|html|xml|json|txt|md|yml|yaml|sh|rb|py|go|ts|tsx|jsx|php|java|cpp|c|h)"  # noqa
    r"[a-zA-Z]{2,6}$",
    re.IGNORECASE
)

_EMAIL_RE = re.compile(
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"
)

def _is_real_email(email: str) -> bool:
    """Additional check beyond the regex: reject image filenames masquerading as emails."""
    domain_part = email.split("@", 1)[1] if "@" in email else ""
    # Reject if TLD is a file extension
    file_exts = {
        "jpg", "jpeg", "png", "gif", "svg", "webp", "ico", "bmp",
        "mp4", "mov", "avi", "pdf", "zip", "tar", "gz", "js", "css",
        "html", "xml", "json", "txt", "md", "yml", "yaml", "sh",
        "rb", "py", "go", "ts", "tsx", "jsx", "php", "java",
    }
    tld = domain_part.rsplit(".", 1)[-1].lower() if "." in domain_part else ""
    if tld in file_exts:
        return False
    # Reject if the domain part starts with a digit (e.g. @0.75x, @2x)
    domain_root = domain_part.split(".")[0]
    if domain_root and domain_root[0].isdigit():
        return False
    # Reject if domain part contains underscores or uppercase (not valid email domains)
    if "_" in domain_part:
        return False
    return True


# Words in email local parts that indicate a role/alias/dept, NOT a real person
_ROLE_WORDS = frozenset({
    "founder", "design", "designer", "ceo", "cto", "coo", "cfo", "vp",
    "director", "manager", "head", "lead", "dev", "developer", "engineer",
    "editor", "writer", "creator", "owner", "partner", "associate",
    "consultant", "advisor", "analyst", "executive", "president",
    "info", "contact", "support", "admin", "hello", "team", "sales",
    "hr", "office", "billing", "noreply", "no-reply", "help", "service",
    "general", "enquiries", "mail", "webmaster", "privacy", "legal",
    "press", "media", "careers", "jobs", "marketing", "business",
    "studio", "agency", "digital", "creative", "brand", "tech",
    "operations", "growth", "product", "strategy", "innovation",
    # Institutional / department
    "admissions", "grad", "undergraduate", "graduate", "alumni", "enrollment",
    "registrar", "bursar", "dean", "academic", "research", "faculty",
    "department", "dept", "reception", "secretary", "assistant",
    "coordinator", "administrator", "representative", "specialist",
    "recruitment", "talent", "hiring", "people", "culture",
    # Web/image artifact words (prevents srcset filenames leaking through)
    "hero", "banner", "thumbnail", "image", "video", "photo", "icon",
    "logo", "homepage", "home", "page", "news", "blog", "post",
})

_GENERIC_LOCAL_PARTS = frozenset({
    "info", "contact", "support", "admin", "hello", "team", "sales",
    "hr", "office", "billing", "noreply", "no-reply", "help",
    "service", "general", "enquiries", "mail", "webmaster", "privacy",
    "legal", "press", "media", "careers", "jobs", "marketing",
})


class EmailPatternMiner:
    """Discover real emails from a company website and infer their email pattern."""

    def __init__(self, jina_key: str = ""):
        self.jina_key = (jina_key or "").strip()
        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            )
        })

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def mine(self, domain: str) -> Dict:
        """Scrape the company website and return discovered emails + pattern."""
        raw_emails = self._scrape_all_pages(domain)
        # Filter 1: reject image filenames masquerading as emails
        raw_emails = [e for e in raw_emails if _is_real_email(e)]
        # Filter 2: reject role/department/generic local parts
        real_emails = [e for e in raw_emails if self._looks_like_person_email(e)]
        pattern, confidence = self._infer_pattern(real_emails, domain)

        logger.info(
            "EmailPatternMiner for %s: found %d raw emails -> %d person emails, pattern=%s (conf=%d)",
            domain, len(raw_emails), len(real_emails), pattern, confidence
        )
        return {
            "real_emails": real_emails,
            "pattern": pattern,
            "pattern_confidence": confidence,
        }

    def generate_candidates(
        self,
        first_name: str,
        last_name: str,
        domain: str,
        pattern: Optional[str] = None,
    ) -> List[str]:
        """Generate email candidates for a person using their name + pattern.

        If pattern is provided (e.g. "firstname.lastname"), that pattern is
        tried first. Always falls back to common patterns.
        """
        first = (first_name or "").strip().lower()
        last = (last_name or "").strip().lower()

        if not first or not domain:
            return []

        candidates = []

        # Use discovered pattern first
        if pattern:
            email = self._apply_pattern(pattern, first, last, domain)
            if email:
                candidates.append(email)

        # Always add common fallback patterns (deduplicated)
        fallbacks = []
        if last:
            fallbacks = [
                f"{first}.{last}@{domain}",
                f"{first}{last}@{domain}",
                f"{first[0]}{last}@{domain}",
                f"{first}.{last[0]}@{domain}",
                f"{first}@{domain}",
            ]
        else:
            fallbacks = [f"{first}@{domain}"]

        for fb in fallbacks:
            if fb not in candidates:
                candidates.append(fb)

        return candidates

    # ------------------------------------------------------------------
    # Internal: scraping
    # ------------------------------------------------------------------

    @staticmethod
    def _looks_like_person_email(email: str) -> bool:
        """Return True only if the email local part looks like a real human name.
        
        Rejects: founder.design@, info@, ceo@, director.marketing@, etc.
        Accepts: john.doe@, camila.brugger@, james.houston@
        """
        local = email.split("@")[0].lower()
        # Split on separators
        parts = re.split(r"[._\-+]", local)
        # Every part of the local must NOT be a pure role word
        for part in parts:
            if part in _ROLE_WORDS:
                return False
        # Must have at least one alphabetic part that looks like a name token
        # (not all-digits, not very short)
        name_parts = [p for p in parts if p.isalpha() and len(p) >= 2]
        if len(name_parts) < 1:
            return False
        # The parts should look like words that could be names (no numbers)
        if any(char.isdigit() for char in local):
            return False
        return True

    def _scrape_all_pages(self, domain: str) -> List[str]:
        """Scrape common pages and return unique personal email addresses."""
        found = set()
        
        import concurrent.futures

        def fetch_path(path):
            url = f"https://{domain}{path}"
            return self._scrape_page(url, domain)

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            futures = [executor.submit(fetch_path, path) for path in _CONTACT_PATHS]
            for future in concurrent.futures.as_completed(futures):
                try:
                    emails = future.result()
                    found.update(emails)
                except Exception:
                    pass
                if len(found) >= 20:
                    break

        # Deduplicate, prefer personal over generic
        personal = [e for e in found if e.split("@")[0].lower() not in _GENERIC_LOCAL_PARTS]
        generic = [e for e in found if e.split("@")[0].lower() in _GENERIC_LOCAL_PARTS]

        return personal + generic

    def _scrape_page(self, url: str, domain: str) -> List[str]:
        """Fetch a page and extract email addresses belonging to the domain."""
        try:
            # Try Jina AI first for better content extraction
            if self.jina_key:
                headers = {
                    "Authorization": f"Bearer {self.jina_key}",
                    "X-Return-Format": "text",
                }
                resp = requests.get(
                    f"https://r.jina.ai/{url}",
                    headers=headers,
                    timeout=15,
                )
                text = resp.text if resp.ok else ""
            else:
                resp = self._session.get(url, timeout=10)
                text = resp.text if resp.ok else ""

            if not text:
                return []

            emails = _EMAIL_RE.findall(text)
            # Only keep emails that belong to this domain
            return [
                e.lower() for e in emails
                if e.lower().endswith(f"@{domain}") or e.lower().endswith(f"@www.{domain}")
            ]

        except Exception:
            return []

    # ------------------------------------------------------------------
    # Internal: pattern inference
    # ------------------------------------------------------------------

    def _infer_pattern(
        self, emails: List[str], domain: str
    ) -> Tuple[Optional[str], int]:
        """Infer the company email pattern from real found addresses."""
        personal = [
            e for e in emails
            if e.split("@")[0].lower() not in _GENERIC_LOCAL_PARTS
        ]
        if not personal:
            return None, 0

        pattern_votes: Dict[str, int] = {}

        for email in personal:
            local = email.split("@")[0].lower()
            # Detect patterns by shape of local part
            p = self._classify_local(local)
            if p:
                pattern_votes[p] = pattern_votes.get(p, 0) + 1

        if not pattern_votes:
            return None, 0

        best_pattern = max(pattern_votes, key=lambda k: pattern_votes[k])
        total = sum(pattern_votes.values())
        confidence = int(pattern_votes[best_pattern] / total * 100)

        return best_pattern, confidence

    @staticmethod
    def _classify_local(local: str) -> Optional[str]:
        """Classify an email local part into a pattern name."""
        # e.g. "john.doe" -> firstname.lastname
        if re.match(r"^[a-z]+\.[a-z]+$", local):
            return "firstname.lastname"
        # e.g. "johndoe"
        if re.match(r"^[a-z]{4,}$", local):
            return "firstnamelastname"
        # e.g. "jdoe" or "jsmith"
        if re.match(r"^[a-z][a-z]{2,}$", local) and len(local) <= 7:
            return "flastname"
        # e.g. "john.d"
        if re.match(r"^[a-z]+\.[a-z]$", local):
            return "firstname.l"
        # e.g. "john_doe"
        if re.match(r"^[a-z]+_[a-z]+$", local):
            return "firstname_lastname"
        return None

    @staticmethod
    def _apply_pattern(pattern: str, first: str, last: str, domain: str) -> Optional[str]:
        """Apply a named pattern to produce an email."""
        if not first:
            return None
        l = last or ""
        l0 = last[0] if last else ""
        f0 = first[0] if first else ""

        mapping = {
            "firstname.lastname":    f"{first}.{l}@{domain}" if l else None,
            "firstnamelastname":     f"{first}{l}@{domain}" if l else None,
            "flastname":             f"{f0}{l}@{domain}" if l else None,
            "firstname.l":           f"{first}.{l0}@{domain}" if l else None,
            "firstname_lastname":    f"{first}_{l}@{domain}" if l else None,
        }
        return mapping.get(pattern)
