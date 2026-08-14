"""Keyword Search Worker — Sprint 2 (Contact Enrichment + Email Discovery).

Full pipeline:
  1. Company Search     — Apify Google Maps Scraper
  2. Website Crawling   — Parallel DomainCrawler (8 threads)
  3. Decision Makers    — Apify LinkedIn Google Search (4 threads, top 15)
  4. Contact Enrichment — Public emails from crawled pages + social links
  5. Email Verification — Free SMTP/MX verifier (6 threads)
  6. Score & Persist    — Confidence engine → save DiscoveredDomain + Lead

Progress labels are written to job.error_message during the run and cleared
on completion so the frontend step-indicator can track them.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Dict, List, Optional

from celery import shared_task
from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models.discovered_domain import DiscoveredDomain
from ..models.lead import Lead
from ..models.lead_discovery_job import LeadDiscoveryJob
from ..services.apify_linkedin_service import ApifyLinkedInService
from ..services.confidence_engine import calculate_confidence, is_role_address
from ..services.domain_crawler import DomainCrawler
from ..services.email_pattern_generator import generate_patterns, generate_generic_patterns
from ..services.free_email_verifier import verify as verify_email, verify_batch
from ..services.serp_scraper import SerpScraper
from ..config import settings

logger = logging.getLogger(__name__)

# ─── Title priority ───────────────────────────────────────────────────────────
_PRIORITY_TERMS = [
    ("founder", 1), ("co-founder", 2), ("cofounder", 2),
    ("ceo", 3), ("chief executive", 3),
    ("owner", 4), ("president", 5),
    ("managing director", 6), ("md", 6),
    ("vp", 7), ("vice president", 7),
    ("head of sales", 8), ("sales director", 9),
    ("marketing director", 10), ("head of marketing", 10),
    ("operations manager", 11), ("project manager", 12),
    ("director", 13), ("manager", 14),
]

# Emails that look like real public contacts (not crawlers / CI)
_IGNORE_EMAIL_PATTERNS = re.compile(
    r"(example\.|@example\.|sentry\.|noreply|no-reply|@sentry\.|privacy@|legal@"
    r"|dpo@|gdpr@|@w3|@schemas|@purl|@dublincore)", re.IGNORECASE
)


def _title_priority(title: str) -> int:
    t = (title or "").lower()
    for term, prio in _PRIORITY_TERMS:
        if term in t:
            return prio
    return 99


def _is_cancelled(db: Session, job_id: str) -> bool:
    j = db.query(LeadDiscoveryJob).filter(LeadDiscoveryJob.id == job_id).first()
    if j:
        db.refresh(j)
    return j is not None and j.status == "cancelled"


def _set_progress(db: Session, job: LeadDiscoveryJob, label: str) -> None:
    """Write current pipeline step name to job.error_message for the UI."""
    job.error_message = label
    db.commit()


def _extract_social_links(text: str) -> dict:
    socials: dict[str, str] = {}
    patterns = {
        "linkedin": r"https?://(?:www\.)?linkedin\.com/company/[^\s\"'<>]+",
        "twitter":  r"https?://(?:www\.)?(?:twitter|x)\.com/[^\s\"'<>]+",
        "facebook": r"https?://(?:www\.)?facebook\.com/[^\s\"'<>]+",
        "instagram": r"https?://(?:www\.)?instagram\.com/[^\s\"'<>]+",
    }
    for name, pat in patterns.items():
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            socials[name] = m.group(0).rstrip(".,;)")
    return socials


def _filter_emails(emails: list[str], domain: str) -> list[str]:
    """Remove clearly invalid or irrelevant emails from a crawled list."""
    clean: list[str] = []
    for e in emails:
        e = e.strip().lower()
        if not e or "@" not in e:
            continue
        if _IGNORE_EMAIL_PATTERNS.search(e):
            continue
        clean.append(e)
    # Deduplicate preserving order
    seen: set[str] = set()
    return [e for e in clean if not (e in seen or seen.add(e))]  # type: ignore[func-returns-value]


# ─── Step helpers ─────────────────────────────────────────────────────────────

def _crawl_company(company: dict, crawler: DomainCrawler) -> dict:
    """Crawl company website; merges findings back into company dict."""
    domain = company.get("domain", "")
    if not domain:
        return company
    try:
        result = crawler.crawl_domain(domain)
        if result.get("success"):
            raw = result.get("raw_content", "")
            company["crawled_description"] = (
                result.get("company_description") or company.get("description", "")
            )
            raw_emails = result.get("emails", [])
            company["crawled_emails"] = _filter_emails(raw_emails, domain)
            company["social_links"]   = _extract_social_links(raw)
            company["website_crawled"] = True
            if not company.get("company_name") and result.get("company_name"):
                company["company_name"] = result["company_name"]
        else:
            company.setdefault("crawled_emails", [])
            company.setdefault("social_links", {})
            company["website_crawled"] = False
    except Exception as exc:
        logger.warning("Crawl failed for %s: %s", domain, exc)
        company.setdefault("crawled_emails", [])
        company.setdefault("social_links", {})
        company["website_crawled"] = False
    return company


def _find_decision_maker(
    company: dict,
    linkedin_svc: ApifyLinkedInService,
) -> Optional[dict]:
    """Highest-priority decision maker via Apify Google Search."""
    company_name = company.get("company_name") or company.get("domain", "")
    domain = company.get("domain", "")
    if not company_name:
        return None
    try:
        people = linkedin_svc.find_people_for_company(
            company=company_name, domain=domain, limit=8
        )
    except Exception as exc:
        logger.warning("LinkedIn search failed for %s: %s", domain, exc)
        return None

    if not people:
        return None

    people.sort(key=lambda p: _title_priority(p.get("title", "")))
    best = people[0]
    full_name = f"{best.get('first_name', '')} {best.get('last_name', '')}".strip()
    if not full_name:
        return None
    return {
        "name":     full_name,
        "title":    best.get("title", ""),
        "linkedin": best.get("linkedin_url", ""),
        "source":   best.get("source", "apify_linkedin"),
        "first":    best.get("first_name", ""),
        "last":     best.get("last_name", ""),
    }


def _discover_contacts(company: dict, dm: Optional[dict]) -> dict:
    """Step 4: build full candidate email list from crawled + pattern sources.

    Returns augmented company dict with:
      public_emails   — emails found on the public website (highest priority)
      pattern_emails  — pattern-generated candidates (for DM if available)
      generic_emails  — generic company emails (lowest priority)
    """
    domain = company.get("domain", "")
    crawled = list(company.get("crawled_emails", []))

    # Classify crawled emails as public (non-role) or generic
    public: list[str] = []
    generic: list[str] = []
    for e in crawled:
        if is_role_address(e):
            generic.append(e)
        else:
            public.append(e)

    # Generate decision-maker patterns
    patterns: list[str] = []
    if dm:
        first = dm.get("first") or dm["name"].split()[0]
        last_parts = dm["name"].split()[1:]
        last = last_parts[-1] if last_parts else ""
        patterns = generate_patterns(first, last, domain)

    # Fallback generic patterns if absolutely nothing found
    fallback_generics = generate_generic_patterns(domain) if not public and not patterns else []

    company["public_emails"]  = public
    company["pattern_emails"] = patterns
    company["generic_emails"] = generic + fallback_generics
    return company


def _pick_best_email(
    public_emails: list[str],
    pattern_emails: list[str],
    generic_emails: list[str],
    verdicts: dict[str, dict],
) -> tuple[str, str, int, str]:
    """Choose the single best email from verified results.

    Returns (email, status, confidence, source) tuple.
    Priority: verified public > verified pattern > catch_all public > likely > role/generic
    """
    def score_verdict(v: dict, source_type: str) -> int:
        s = v.get("status", "unknown")
        base = {
            "verified": 100, "catch_all": 60, "likely": 50,
            "public": 70, "risky": 20, "invalid": 0, "unknown": 10,
        }.get(s, 10)
        if source_type == "public" and not v.get("is_role"):
            base += 20
        elif source_type == "pattern":
            base += 5
        return base

    best_email  = ""
    best_status = "unknown"
    best_conf   = 0
    best_src    = "unknown"

    candidates = (
        [(e, "public")  for e in public_emails] +
        [(e, "pattern") for e in pattern_emails] +
        [(e, "generic") for e in generic_emails]
    )

    best_score = -1
    for email, src_type in candidates:
        v = verdicts.get(email)
        if not v:
            continue
        if v.get("status") == "invalid":
            continue
        sc = score_verdict(v, src_type)
        if sc > best_score:
            best_score  = sc
            best_email  = email
            best_status = v.get("status", "unknown")
            best_conf   = v.get("confidence", 0)
            best_src    = "crawled_public" if src_type == "public" else \
                          "pattern_mx"    if src_type == "pattern" else "crawled_generic"

    return best_email, best_status, best_conf, best_src


# ─── Main task ────────────────────────────────────────────────────────────────

@shared_task(bind=True, name="run_keyword_search")
def run_keyword_search(self, job_id: str, max_results: int = 25) -> None:
    """Keyword search Celery task — Sprint 2 full pipeline."""
    db: Session = SessionLocal()
    job: Optional[LeadDiscoveryJob] = None

    try:
        job = db.query(LeadDiscoveryJob).filter(LeadDiscoveryJob.id == job_id).first()
        if not job:
            logger.error("KeywordSearch job %s not found", job_id)
            return

        job.status = "running"
        job.started_at = datetime.utcnow()
        _set_progress(db, job, "Searching Companies…")
        logger.info("Keyword search %s  keywords=%r", job_id, job.keywords)

        # ── Step 1: Company search ────────────────────────────────────────────
        serp_api_key = getattr(settings, "SERP_API_KEY", "").strip()
        scraper = SerpScraper(serp_api_key=serp_api_key or None)

        companies: List[dict] = scraper.search_companies(
            keywords=job.keywords,
            location=job.location,
            industry=job.industry,
            max_results=max_results,
        )

        if not companies:
            job.status = "completed"
            job.completed_at = datetime.utcnow()
            job.error_message = None
            db.commit()
            return

        job.domains_found = len(companies)
        db.commit()

        if _is_cancelled(db, job_id):
            return

        # ── Step 2: Parallel website crawling ─────────────────────────────────
        _set_progress(db, job, "Reading Websites…")
        crawler = DomainCrawler(timeout=12)
        enriched: List[dict] = []

        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = {pool.submit(_crawl_company, c.copy(), crawler): c for c in companies}
            for future in as_completed(futures):
                if _is_cancelled(db, job_id):
                    pool.shutdown(wait=False, cancel_futures=True)
                    return
                try:
                    enriched.append(future.result())
                except Exception as exc:
                    logger.warning("Crawl task error: %s", exc)
                    enriched.append(futures[future])

        job.domains_crawled = len(enriched)
        db.commit()

        if _is_cancelled(db, job_id):
            return

        # ── Step 3: Decision maker discovery ──────────────────────────────────
        _set_progress(db, job, "Finding Decision Makers…")
        apify_token = getattr(settings, "APIFY_API_TOKEN", "").strip()
        linkedin_svc = ApifyLinkedInService(api_token=apify_token) if apify_token else None

        dm_map: Dict[str, Optional[dict]] = {}
        dm_candidates = enriched[:15]  # cap to conserve credits

        if linkedin_svc:
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = {
                    pool.submit(_find_decision_maker, c, linkedin_svc): c["domain"]
                    for c in dm_candidates if c.get("domain")
                }
                for future in as_completed(futures):
                    key = futures[future]
                    if _is_cancelled(db, job_id):
                        pool.shutdown(wait=False, cancel_futures=True)
                        return
                    try:
                        dm_map[key] = future.result()
                    except Exception as exc:
                        logger.warning("DM lookup error for %s: %s", key, exc)
                        dm_map[key] = None

        if _is_cancelled(db, job_id):
            return

        # ── Step 4: Contact enrichment ────────────────────────────────────────
        _set_progress(db, job, "Finding Contacts…")
        for company in enriched:
            dm = dm_map.get(company.get("domain", ""))
            _discover_contacts(company, dm)

        if _is_cancelled(db, job_id):
            return

        # ── Step 5: Email verification ────────────────────────────────────────
        _set_progress(db, job, "Verifying Emails…")

        # Collect ALL candidate emails across all companies for batch verification
        all_candidates: list[str] = []
        for company in enriched:
            all_candidates += company.get("public_emails", [])
            all_candidates += company.get("pattern_emails", [])[:3]  # top-3 patterns only
            all_candidates += company.get("generic_emails", [])[:2]  # top-2 generics

        # Deduplicate
        seen_emails: set[str] = set()
        unique_candidates = [e for e in all_candidates if e not in seen_emails and not seen_emails.add(e)]  # type: ignore

        verdicts_list = verify_batch(unique_candidates, max_workers=6)
        verdicts: dict[str, dict] = {v["email"]: v for v in verdicts_list}

        if _is_cancelled(db, job_id):
            return

        # ── Step 6: Score & Persist ───────────────────────────────────────────
        _set_progress(db, job, "Preparing Results…")
        leads_created = 0

        for company in enriched:
            domain   = company.get("domain", "")
            dm       = dm_map.get(domain)

            # Pick best email
            best_email, email_status, email_conf, email_src = _pick_best_email(
                public_emails   = company.get("public_emails", []),
                pattern_emails  = company.get("pattern_emails", []),
                generic_emails  = company.get("generic_emails", []),
                verdicts        = verdicts,
            )

            # Confidence score for this lead card
            email_v = verdicts.get(best_email, {})
            confidence = calculate_confidence(
                has_company       = bool(company.get("company_name")),
                website_crawled   = company.get("website_crawled", False),
                has_decision_maker = bool(dm),
                email_found       = bool(best_email),
                email_is_public   = email_src == "crawled_public",
                mx_found          = email_v.get("mx_found", False),
                smtp_verified     = email_v.get("smtp_valid", False),
                is_role           = email_v.get("is_role", False),
                is_disposable     = email_v.get("is_disposable", False),
            )

            # All public emails for the card (comma-sep)
            all_public = list({
                e for e in (
                    company.get("public_emails", []) +
                    ([best_email] if best_email and email_src != "pattern_mx" else [])
                ) if e
            })

            # Persist DiscoveredDomain row
            dd = DiscoveredDomain(
                id=uuid.uuid4(),
                discovery_job_id   = job.id,
                domain             = domain,
                source_url         = company.get("source_url", f"https://{domain}"),
                status             = "crawled",
                company_name       = company.get("company_name", ""),
                company_description = company.get("crawled_description") or company.get("description", ""),
                emails_found       = ",".join(all_public) or None,
                # Sprint 1 enrichment
                industry           = company.get("industry", ""),
                employee_count     = company.get("employee_count", ""),
                headquarters       = company.get("headquarters", ""),
                logo_url           = company.get("logo_url", ""),
                linkedin_company_url = company.get("linkedin_company_url", ""),
                phone              = company.get("phone", ""),
                social_links       = json.dumps(company.get("social_links", {})),
                # Sprint 1 decision maker
                decision_maker_name    = dm["name"]    if dm else None,
                decision_maker_title   = dm["title"]   if dm else None,
                decision_maker_linkedin = dm["linkedin"] if dm else None,
                decision_maker_source  = dm["source"]  if dm else None,
                # Sprint 2 email verdict
                best_email       = best_email or None,
                email_status     = email_status if best_email else "unknown",
                email_confidence = str(confidence),
                email_source     = email_src if best_email else "unknown",
                crawled_at       = datetime.utcnow(),
            )
            db.add(dd)

            # Create or update Lead
            if dm and dm.get("name"):
                name_parts = dm["name"].split(" ", 1)
                first = name_parts[0]
                last  = name_parts[1] if len(name_parts) > 1 else ""

                # Determine lead email — prefer real verified/likely email, then best pattern
                if best_email:
                    lead_email = best_email
                else:
                    # Try to generate a clean pattern email (not verified, but real-looking)
                    first_n = dm.get("first") or first
                    last_n  = dm.get("last") or last
                    patterns = generate_patterns(first_n, last_n, domain)
                    lead_email = patterns[0] if patterns else f"{first.lower()}@{domain}"
                    email_status  = "likely"
                    email_conf    = 20
                    email_src     = "pattern_generated"

                existing = db.query(Lead).filter(
                    Lead.org_id == job.org_id,
                    Lead.email  == lead_email,
                ).first()

                if not existing:
                    lead = Lead(
                        id          = uuid.uuid4(),
                        org_id      = job.org_id,
                        first_name  = first,
                        last_name   = last,
                        full_name   = dm["name"],
                        email       = lead_email,
                        company     = company.get("company_name", domain),
                        title       = dm["title"],
                        industry    = company.get("industry", ""),
                        phone       = company.get("phone", ""),
                        location    = company.get("headquarters", ""),
                        linkedin_url = dm["linkedin"],
                        source      = "keyword_search",
                        # Sprint 2 enrichment
                        email_status     = email_status if best_email else "unknown",
                        email_confidence = str(confidence),
                        email_source     = email_src if best_email else "unknown",
                        contact_phone    = company.get("phone", ""),
                        linkedin_profile = dm.get("linkedin", ""),
                        last_verified_at = datetime.utcnow() if email_status == "verified" else None,
                    )
                    db.add(lead)
                    leads_created += 1

        db.commit()
        job.leads_created = leads_created
        job.status        = "completed"
        job.completed_at  = datetime.utcnow()
        job.error_message = None   # Clear progress label
        db.commit()
        logger.info(
            "Keyword search %s done: %d companies, %d leads",
            job_id, len(enriched), leads_created,
        )

    except Exception as exc:
        logger.exception("Keyword search %s crashed: %s", job_id, exc)
        if job:
            job.status       = "failed"
            job.error_message = str(exc)[:900]
            job.completed_at  = datetime.utcnow()
            try:
                db.commit()
            except Exception:
                db.rollback()
    finally:
        db.close()
