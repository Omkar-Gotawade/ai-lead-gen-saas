"""Keyword Search Worker — with Hunter.io + IcyPeas Email Discovery.

Full pipeline:
  1. Company Search     — Apify Google Maps / SERP Scraper
  2. Website Crawling   — Parallel DomainCrawler (8 threads)
  3. Decision Maker + Email Discovery (priority order per company):
       A. Hunter Domain Search   → real people + verified emails at domain
       B. IcyPeas Domain Search  → fallback database of people + emails
       C. Apify LinkedIn Search  → name/LinkedIn only (last resort)
          └─ Hunter Email Finder → look up email by name+domain
  4. Email Verification — Free SMTP/MX verifier on any remaining candidates
  5. Score & Persist    — Confidence engine → save DiscoveredDomain + Lead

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
from ..services.audit_logger import AuditLogger
from ..services.confidence_engine import calculate_confidence, is_role_address
from ..services.domain_crawler import DomainCrawler
from ..services.email_pattern_generator import generate_generic_patterns
from ..services.email_candidate_service import EmailCandidateService
from ..services.discovery_query_builder import DiscoveryQueryBuilder
from ..services.role_normalizer import title_matches_target, title_priority as _title_priority
from ..services.free_email_verifier import verify as verify_email, verify_batch
from ..services.hunter_service import HunterService
from ..services.icypeas_service import IcypeasService
from ..services.pdl_service import PDLService
from ..services.serp_scraper import SerpScraper
from ..models.contact_email import ContactEmail, EmailStatus
from ..services.email_validation import validate_email_address
from ..models.lead_score import LeadScore
from ..services.lead_scoring import calculate_lead_score
from ..config import settings

logger = logging.getLogger(__name__)

# Emails that look like real public contacts (not crawlers / CI)
_IGNORE_EMAIL_PATTERNS = re.compile(
    r"(example\.|@example\.|sentry\.|noreply|no-reply|@sentry\.|privacy@|legal@"
    r"|dpo@|gdpr@|@w3|@schemas|@purl|@dublincore)", re.IGNORECASE
)

# Role / generic email local-parts that should NEVER be used as a decision-maker's email
_ROLE_LOCAL_PARTS = frozenset({
    "info", "contact", "hello", "support", "admin", "noreply", "no-reply",
    "team", "sales", "marketing", "hr", "help", "office", "enquiries",
    "enquiry", "inquiry", "mail", "postmaster", "webmaster", "abuse",
    "unsubscribe", "newsletter", "billing", "accounts", "press", "media",
    "general", "service", "jobs", "careers", "recruitment",
})


def _is_personal_email(email: str) -> bool:
    """Return True only if the email looks like a personal work address.

    Returns False for role/generic addresses (info@, contact@, etc.)
    that belong to the company inbox rather than an individual.
    """
    if not email or "@" not in email:
        return False
    local = email.split("@")[0].lower()
    return local not in _ROLE_LOCAL_PARTS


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


def _verify_with_hunter(email: str, hunter_svc: Optional["HunterService"]) -> dict:
    """Run Hunter email verifier if available, else return empty verdict."""
    if hunter_svc and email:
        return hunter_svc.verify_email(email)
    return {"result": "unknown", "is_deliverable": False, "score": 0,
            "mx_found": False, "smtp_valid": False, "catch_all": False}


def _find_dm_with_email(
    company: dict,
    pdl_svc: Optional["PDLService"],
    hunter_svc: Optional["HunterService"],
    icypeas_svc: Optional["IcypeasService"],
    linkedin_svc: Optional["ApifyLinkedInService"],
    target_role: Optional[str] = None,
) -> Optional[dict]:
    """Find the highest-priority decision maker WITH a real, verified email.

    Priority chain per company domain:
      A. PDL Domain Search      -- highest quality B2B data
      B. Hunter Domain Search   -- real people + verified emails at the domain
         (if nobody with title found, aggressive sweep: email_finder for top
          seniority-named people from a broader domain search)
      C. IcyPeas Domain Search  -- fallback database of people + emails
      D. Apify LinkedIn Search  -- name + LinkedIn URL only
         +-- Hunter Email Finder -- look up email for that person by name+domain

    Every email found is verified with Hunter's /email-verifier before returning.
    Undeliverable emails are skipped; risky ones are accepted with a lower score.

    Returns a dm dict with keys:
      name, first, last, title, linkedin, email,
      email_source, email_status, is_deliverable, hunter_score, catch_all
    or None if nothing usable found.
    """
    domain       = company.get("domain", "")
    company_name = company.get("company_name") or domain
    if not domain:
        return None

    def _make_dm(first, last, title, linkedin, email, source_label, base_status):
        """Build and verify a dm dict, skip if undeliverable."""
        if not email or not _is_personal_email(email):
            return None
        v = _verify_with_hunter(email, hunter_svc)
        if v["result"] == "undeliverable":
            logger.info("Skipping undeliverable email %s for %s", email, domain)
            return None
        # Map Hunter result to our status vocabulary
        status_map = {
            "deliverable":   "verified",
            "risky":         "likely",
            "unknown":       base_status,
        }
        status = status_map.get(v["result"], base_status)
        return {
            "name":          f"{first} {last}".strip(),
            "first":         first,
            "last":          last,
            "title":         title,
            "linkedin":      linkedin,
            "email":         email,
            "email_source":  source_label,
            "email_status":  status,
            "is_deliverable": v["is_deliverable"],
            "hunter_score":  v["score"],
            "catch_all":     v["catch_all"],
            "source":        source_label.split("_")[0],
        }

    # ── A: PDL Domain Search ───────────────────────────────────────────────────
    if pdl_svc:
        try:
            people = pdl_svc.search_decision_makers(domain, limit=5)
            if people:
                # PDL returns people pre-filtered for decision-maker titles
                # PDL returns people pre-filtered for decision-maker titles
                for p in people:
                    email = p.get("email")
                    if not email and hunter_svc and p.get("first_name") and p.get("last_name"):
                        logger.info("PDL email masked, using Hunter Email Finder for %s %s at %s", p["first_name"], p["last_name"], domain)
                        email = hunter_svc.email_finder(
                            domain=domain,
                            first_name=p["first_name"],
                            last_name=p["last_name"]
                        )
                        
                    dm = _make_dm(
                        p.get("first_name", ""),
                        p.get("last_name", ""),
                        p.get("title", ""),
                        p.get("linkedin", ""),
                        email,
                        "pdl_search",
                        "likely",
                    )
                    if dm:
                        logger.info("PDL found DM %s <%s> at %s", dm["name"], dm["email"], domain)
                        return dm
        except Exception as exc:
            logger.error("PDL search failed for %s: %s", domain, exc)

    # ── B: IcyPeas Domain Search (Primary Source) ──────────────────────────────
    if icypeas_svc:
        try:
            people = icypeas_svc.domain_search(domain=domain, company=company_name, limit=15)
            decision_makers = [
                p for p in people
                if p.get("email") and _is_personal_email(p["email"])
            ]
            if decision_makers:
                decision_makers.sort(key=lambda p: _title_priority(p.get("title", "")))
                for best in decision_makers:
                    first = best.get("first_name", "")
                    last  = best.get("last_name", "")
                    dm = _make_dm(
                        first, last,
                        best.get("title", ""),
                        best.get("linkedin_url", ""),
                        best["email"],
                        "icypeas_domain",
                        "likely",
                    )
                    if dm:
                        logger.info("IcyPeas found DM %s <%s> at %s", dm["name"], dm["email"], domain)
                        return dm
        except Exception as exc:
            logger.warning("IcyPeas domain search failed for %s: %s", domain, exc)

    # ── C: Hunter Domain Search (Fallback Source) ──────────────────────────────
    if hunter_svc:
        try:
            people = hunter_svc.domain_search(domain=domain, company=company_name, limit=20)
            
            # First pass: try to match the specific target role exactly
            if target_role:
                targeted = [
                    p for p in people
                    if p.get("email") and _is_personal_email(p["email"])
                    and title_matches_target(p.get("title", ""), target_role)
                ]
                if targeted:
                    decision_makers = targeted
                else:
                    # fallback to generic decision makers
                    decision_makers = [
                        p for p in people
                        if p.get("email") and _is_personal_email(p["email"])
                        and _title_priority(p.get("title", "")) < 99
                    ]
            else:
                decision_makers = [
                    p for p in people
                    if p.get("email") and _is_personal_email(p["email"])
                    and _title_priority(p.get("title", "")) < 99
                ]

            # Second pass: accept anyone with a personal email
            if not decision_makers:
                decision_makers = [
                    p for p in people if p.get("email") and _is_personal_email(p["email"])
                ]

            if decision_makers:
                decision_makers.sort(key=lambda p: _title_priority(p.get("title", "")))
                for best in decision_makers:
                    first = best.get("first_name", "")
                    last  = best.get("last_name", "")
                    dm = _make_dm(
                        first, last,
                        best.get("title", ""),
                        best.get("linkedin_url", ""),
                        best["email"],
                        "hunter_domain",
                        "verified",
                    )
                    if dm:
                        logger.info("Hunter found DM %s <%s> at %s", dm["name"], dm["email"], domain)
                        return dm

            # ── Aggressive fallback: no titled DM found via domain search.
            # Try seniority-filtered broader search then email_finder for top names.
            if hunter_svc and not decision_makers:
                # Re-fetch with seniority filter if supported
                for seniority in ("executive", "director", "manager"):
                    try:
                        s_people = hunter_svc.domain_search(
                            domain=domain, company=company_name, limit=10
                        )
                        s_dm = [
                            p for p in s_people
                            if p.get("seniority", "").lower() in (seniority, seniority[:3])
                            and p.get("first_name") and p.get("last_name")
                        ]
                        if s_dm:
                            for candidate in s_dm:
                                found = hunter_svc.email_finder(
                                    domain=domain,
                                    first_name=candidate["first_name"],
                                    last_name=candidate["last_name"],
                                )
                                if found:
                                    dm = _make_dm(
                                        candidate["first_name"],
                                        candidate["last_name"],
                                        candidate.get("title", ""),
                                        candidate.get("linkedin_url", ""),
                                        found,
                                        "hunter_finder",
                                        "likely",
                                    )
                                    if dm:
                                        logger.info(
                                            "Hunter aggressive found %s <%s> at %s",
                                            dm["name"], dm["email"], domain,
                                        )
                                        return dm
                            break
                    except Exception:
                        break

        except Exception as exc:
            logger.warning("Hunter domain search failed for %s: %s", domain, exc)


    # ── C: Apify LinkedIn --> Hunter Email Finder ──────────────────────────────
    # Last resort: get a verified name from LinkedIn, then look up their email.
    # Even if Hunter is rate-limited (429) we still preserve the DM's name and
    # LinkedIn URL — email will be resolved via the crawl/pattern fallback below.
    if linkedin_svc:
        try:
            people = linkedin_svc.find_people_for_company(
                company=company_name, domain=domain, limit=6
            )
            if people:
                people.sort(key=lambda p: _title_priority(p.get("title", "")))
                best_linkedin_dm: Optional[dict] = None  # save best LinkedIn DM in case no email found

                for candidate in people:
                    first = candidate.get("first_name", "")
                    last  = candidate.get("last_name", "")
                    if not first or not last:
                        continue

                    # Keep the best (highest priority title) LinkedIn DM as fallback
                    if best_linkedin_dm is None:
                        best_linkedin_dm = {
                            "name":     f"{first} {last}".strip(),
                            "first":    first,
                            "last":     last,
                            "title":    candidate.get("title", ""),
                            "linkedin": candidate.get("linkedin_url", ""),
                            "email":    "",       # filled in by crawl/pattern fallback
                            "email_source":  "pattern_mx",
                            "email_status":  "likely",
                            "is_deliverable": False,
                            "hunter_score":  0,
                            "catch_all":     False,
                            "source":        "apify_linkedin",
                        }

                    found_email = None
                    if hunter_svc:
                        try:
                            found_email = hunter_svc.email_finder(
                                domain=domain, first_name=first, last_name=last
                            )
                        except Exception as hef_exc:
                            logger.debug("Hunter email finder error for %s %s: %s", first, last, hef_exc)

                    if found_email:
                        dm = _make_dm(
                            first, last,
                            candidate.get("title", ""),
                            candidate.get("linkedin_url", ""),
                            found_email,
                            "hunter_finder",
                            "likely",
                        )
                        if dm:
                            logger.info(
                                "Apify+Hunter found DM %s <%s> at %s",
                                dm["name"], dm["email"], domain,
                            )
                            return dm

                # Hunter couldn't find email (rate limited / not in DB),
                # but we still have a real name + LinkedIn URL from Apify.
                # Return the partial DM so the card and lead are still created.
                if best_linkedin_dm:
                    logger.info(
                        "Returning LinkedIn-only DM %s at %s (no email yet — will use pattern/crawl)",
                        best_linkedin_dm["name"], domain,
                    )
                    return best_linkedin_dm

        except Exception as exc:
            logger.warning("LinkedIn+Hunter lookup failed for %s: %s", domain, exc)

    logger.info("No decision maker found for %s", domain)
    return None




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

    # Generate decision-maker candidates using evidence-gated service
    patterns: list[str] = []
    if dm:
        first = dm.get("first") or dm["name"].split()[0]
        last_parts = dm["name"].split()[1:]
        last = last_parts[-1] if last_parts else ""
        
        email_service = EmailCandidateService()
        candidates = email_service.generate(
            first_name=first,
            last_name=last,
            domain=domain,
            observed_emails=crawled,
            max_candidates=3
        )
        patterns = [c.email for c in candidates]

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
    """Choose the single best *personal* email from verified results.

    Returns (email, status, confidence, source) tuple.
    Priority: verified personal public > verified pattern > catch_all personal > likely personal

    Role/generic addresses (info@, contact@, etc.) are deliberately excluded
    — they belong to a company inbox, not an individual decision-maker.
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

    # Only consider personal emails for the decision-maker;
    # generic role emails are excluded here (still stored in emails_found on the card)
    candidates = (
        [(e, "public")  for e in public_emails  if _is_personal_email(e)] +
        [(e, "pattern") for e in pattern_emails if _is_personal_email(e)] +
        [(e, "generic") for e in generic_emails if _is_personal_email(e)]
    )

    best_score = -1
    for email, src_type in candidates:
        v = verdicts.get(email)
        if not v:
            continue
        if v.get("status") == "invalid":
            continue
        # Also skip if the verifier flagged it as a role address
        if v.get("is_role"):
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

@shared_task(
    bind=True,
    name="run_keyword_search",
    max_retries=3,
    default_retry_delay=60,
    acks_late=True,
    reject_on_worker_lost=True,
)
def run_keyword_search(self, job_id: str, max_results: int = 25) -> None:
    """Keyword search Celery task — Sprint 4 production hardening."""
    db: Session = SessionLocal()
    job: Optional[LeadDiscoveryJob] = None

    try:
        job = db.query(LeadDiscoveryJob).filter(LeadDiscoveryJob.id == job_id).first()
        if not job:
            logger.error("KeywordSearch job %s not found", job_id)
            return

        # Sprint 4: Guard against re-running a completed/cancelled job on retry
        if job.status in ("completed", "cancelled", "failed"):
            logger.warning(
                "Job %s is already in terminal state '%s', skipping re-run",
                job_id, job.status
            )
            return

        job.status = "running"
        job.started_at = datetime.utcnow()
        _set_progress(db, job, "Searching Companies…")
        logger.info("Keyword search %s  keywords=%r", job_id, job.keywords)

        # ── Step 1: Company search ────────────────────────────────────────────
        serp_api_key = getattr(settings, "SERP_API_KEY", "").strip()
        scraper = SerpScraper(serp_api_key=serp_api_key or None)

        query_builder = DiscoveryQueryBuilder()
        if job.job_title or job.company_size:
            queries = query_builder.build(
                industry=job.industry,
                location=job.location,
                company_size=job.company_size,
                job_title=job.job_title,
                keywords=job.keywords,
                max_queries=3,
            )
        else:
            queries = query_builder.build_from_job_keywords(job.keywords)
            
        if not queries:
            queries = [job.keywords]

        # Fetch more candidates to account for potential duplicates
        fetch_limit = max(50, max_results * 5)
        all_companies: List[dict] = []
        
        for q in queries:
            if len(all_companies) >= fetch_limit:
                break
            logger.info("Running SERP query: %r", q)
            # Pass only the query to search_companies; location/industry are in the query string now if applicable
            results = scraper.search_companies(
                keywords=q,
                location=None if (job.job_title or job.company_size) else job.location,
                industry=None if (job.job_title or job.company_size) else job.industry,
                max_results=fetch_limit - len(all_companies),
            )
            all_companies.extend(results)
            
        companies = all_companies

        if not companies:
            job.status = "completed"
            job.completed_at = datetime.utcnow()
            job.error_message = None
            from app.services.quota import settle_discovery_quota
            settle_discovery_quota(db, job.id, 0, failed=False)
            db.commit()
            return

        # ── Fetch Existing Leads for Deduplication ──
        from app.models.lead import Lead
        existing_leads = db.query(Lead.source_url, Lead.company, Lead.email).filter(
            Lead.org_id == job.user_id
        ).all()
        
        saved_domains = set()
        saved_names = set()
        for src_url, cmp_name, email in existing_leads:
            if src_url:
                clean_url = src_url.lower().replace("https://", "").replace("http://", "").replace("www.", "").split("/")[0]
                saved_domains.add(clean_url)
            if email and "@" in email:
                domain_part = email.lower().split("@")[-1].strip()
                saved_domains.add(domain_part)
            if cmp_name:
                saved_names.add(cmp_name.lower().strip())

        # ── Deduplicate within this result set and against existing leads ──
        seen_in_batch: set[str] = set()
        unique_companies: list[dict] = []
        for c in companies:
            d = c.get("domain", "").lower().strip()
            n = c.get("name", "").lower().strip()
            
            # Skip if already imported to leads table
            if d and d in saved_domains:
                continue
            if n and n in saved_names:
                continue

            if d and d not in seen_in_batch:
                seen_in_batch.add(d)
                unique_companies.append(c)
        companies = unique_companies[:max_results]

        if not companies:
            job.status = "completed"
            job.completed_at = datetime.utcnow()
            job.error_message = None
            job.domains_found = 0
            from app.services.quota import settle_discovery_quota
            settle_discovery_quota(db, job.id, 0, failed=False)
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

        # ── Step 3: Decision Maker + Email Discovery ──────────────────────────
        # Priority: Hunter Domain → IcyPeas Domain → Apify LinkedIn + Hunter Email Finder
        _set_progress(db, job, "Finding Decision Makers & Emails…")

        hunter_key   = getattr(settings, "HUNTER_API_KEY", "").strip()
        icypeas_key  = getattr(settings, "ICYPEAS_API_KEY", "").strip()
        apify_token  = getattr(settings, "APIFY_API_TOKEN", "").strip()
        pdl_key      = getattr(settings, "PDL_API_KEY", "").strip()

        hunter_svc   = HunterService(api_key=hunter_key)   if hunter_key  else None
        icypeas_svc  = IcypeasService(api_key=icypeas_key) if icypeas_key else None
        linkedin_svc = ApifyLinkedInService(api_token=apify_token) if apify_token else None
        pdl_svc      = PDLService(api_key=pdl_key) if pdl_key else None

        if not hunter_svc and not icypeas_svc and not linkedin_svc and not pdl_svc:
            logger.warning(
                "No email discovery APIs configured. "
                "Set HUNTER_API_KEY, ICYPEAS_API_KEY, APIFY_API_TOKEN, or PDL_API_KEY."
            )

        dm_map: Dict[str, Optional[dict]] = {}
        dm_candidates = enriched[:15]  # cap to conserve credits

        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {
                pool.submit(
                    _find_dm_with_email, c, pdl_svc, hunter_svc, icypeas_svc, linkedin_svc, job.job_title
                ): c["domain"]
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

        # ── Step 4: Crawled contact enrichment (supplement API results) ────────
        _set_progress(db, job, "Finding Contacts…")
        for company in enriched:
            dm = dm_map.get(company.get("domain", ""))
            _discover_contacts(company, dm)

        if _is_cancelled(db, job_id):
            return

        # ── Step 5: Email verification (for crawled candidates only) ──────────
        # API emails (Hunter/IcyPeas) are already trusted — only verify crawled ones
        _set_progress(db, job, "Verifying Emails…")

        all_candidates: list[str] = []
        for company in enriched:
            all_candidates += company.get("public_emails", [])
            all_candidates += company.get("pattern_emails", [])[:3]
            all_candidates += company.get("generic_emails", [])[:2]
            # Also verify the API email if it came from a non-Hunter source
            dm = dm_map.get(company.get("domain", ""))
            if dm and dm.get("email") and dm.get("email_source") not in ("hunter_domain", "hunter_finder"):
                all_candidates.append(dm["email"])

        seen_emails: set[str] = set()
        unique_candidates = [e for e in all_candidates if e not in seen_emails and not seen_emails.add(e)]  # type: ignore

        verdicts_list = verify_batch(unique_candidates, max_workers=6)
        verdicts: dict[str, dict] = {v["email"]: v for v in verdicts_list}

        if _is_cancelled(db, job_id):
            return

        # ── Step 6: Score & Persist ────────────────────────────────────────────
        _set_progress(db, job, "Preparing Results…")
        leads_created = 0
        leads_sendable = 0
        leads_verify_required = 0
        leads_rejected = 0
        hunter_credits = 0

        for company in enriched:
            domain = company.get("domain", "")
            dm     = dm_map.get(domain)

            # ── Determine best email ──────────────────────────────────────────
            # If the API already gave us a real email for the DM, use it directly.
            # Otherwise fall back to crawled/verified candidates.
            if dm and dm.get("email") and _is_personal_email(dm["email"]):
                best_email   = dm["email"]
                email_status = dm.get("email_status", "likely")
                email_conf   = 85 if dm.get("email_source") == "hunter_domain" else 70
                email_src    = dm.get("email_source", "api")
            else:
                best_email, email_status, email_conf, email_src = _pick_best_email(
                    public_emails  = company.get("public_emails", []),
                    pattern_emails = company.get("pattern_emails", []),
                    generic_emails = company.get("generic_emails", []),
                    verdicts       = verdicts,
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

            # Sprint 3: Verification tracking
            send_eligibility = "REJECTED"
            eligibility_reason = "No email discovered"
            if best_email:
                if confidence >= 90:
                    send_eligibility = "SENDABLE"
                    eligibility_reason = "High confidence discovered lead"
                elif confidence >= 70:
                    send_eligibility = "VERIFY_REQUIRED"
                    eligibility_reason = "Moderate confidence, requires verification"
                else:
                    send_eligibility = "REJECTED"
                    eligibility_reason = "Low confidence score"
            
            conf_reasons = []
            if dm:
                conf_reasons.append("Decision maker found")
            if best_email:
                conf_reasons.append(f"Email source: {email_src}")
                if email_v.get("smtp_valid"):
                    conf_reasons.append("SMTP verified")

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
                # Sprint 3 tracking
                send_eligibility   = send_eligibility,
                eligibility_reason = eligibility_reason,
                confidence_reasons = conf_reasons,
                validation_data    = email_v if best_email else None,
                crawled_at       = datetime.utcnow(),
            )
            db.add(dd)

            # Create or update Lead
            if dm and dm.get("name"):
                name_parts = dm["name"].split(" ", 1)
                first = name_parts[0]
                last  = name_parts[1] if len(name_parts) > 1 else ""

                # ── Email assignment rules ────────────────────────────────────
                # Priority:
                #   1. best_email from Hunter/IcyPeas/PDL (verified personal)
                #   2. Any personal email crawled from the company website
                #   3. Pattern-generated email (firstname@domain) as last resort
                #
                # catch_all and likely statuses are accepted — they are real
                # addresses that simply couldn't be SMTP-probed, not invalid ones.
                #
                # IMPORTANT: leads.email is NOT NULL in the DB schema.
                # ─────────────────────────────────────────────────────────────
                lead_email: Optional[str] = None

                if best_email and _is_personal_email(best_email):
                    lead_email = best_email
                else:
                    # Fallback 1: personal crawled email from website
                    crawled_personal = [
                        e for e in company.get("public_emails", [])
                        if _is_personal_email(e)
                    ]
                    if crawled_personal:
                        lead_email = crawled_personal[0]
                        email_status = verdicts.get(lead_email, {}).get("status", "likely")
                        email_src = "crawled_public"
                        logger.info(
                            "Using crawled public email %s for %s @ %s",
                            lead_email, dm["name"], domain,
                        )
                    else:
                        # Fallback 2: first pattern email (educated guess)
                        pattern_emails = company.get("pattern_emails", [])
                        if pattern_emails:
                            lead_email = pattern_emails[0]
                            email_status = "likely"
                            email_src = "pattern_mx"
                            logger.info(
                                "Using pattern email %s for %s @ %s",
                                lead_email, dm["name"], domain,
                            )
                        else:
                            logger.info(
                                "No email found for %s @ %s — lead row skipped",
                                dm["name"], domain,
                            )

                # Only create a Lead when we have a real email address
                if lead_email:
                    # Deduplicate by email first, then LinkedIn URL
                    existing = db.query(Lead).filter(
                        Lead.org_id == job.org_id,
                        Lead.email  == lead_email,
                    ).first()
                    if not existing and dm.get("linkedin"):
                        existing = db.query(Lead).filter(
                            Lead.org_id      == job.org_id,
                            Lead.linkedin_url == dm["linkedin"],
                        ).first()

                    if not existing:
                        # Map Hunter deliverability verdict to email_status
                        if dm.get("is_deliverable"):
                            final_status = "verified"
                        elif dm.get("catch_all"):
                            final_status = "catch_all"
                        elif email_status == "verified":
                            final_status = "verified"
                        else:
                            final_status = email_status

                        lead = Lead(
                            id           = uuid.uuid4(),
                            org_id       = job.org_id,
                            first_name   = first,
                            last_name    = last,
                            full_name    = dm["name"],
                            email        = lead_email,
                            company      = company.get("company_name", domain),
                            title        = dm["title"],
                            industry     = company.get("industry", ""),
                            phone        = company.get("phone", ""),
                            location     = company.get("headquarters", ""),
                            linkedin_url = dm["linkedin"],
                            source       = "keyword_search",
                            email_status     = final_status,
                            email_confidence = str(dm.get("hunter_score") or confidence),
                            email_source     = email_src,
                            contact_phone    = company.get("phone", ""),
                            linkedin_profile = dm.get("linkedin", ""),
                            last_verified_at = datetime.utcnow() if final_status in ("verified", "catch_all") else None,
                        )
                        db.add(lead)
                        db.flush()  # needed to get lead.id
                        
                        # ── Sprint 1: Validation and Scoring ──────────────────
                        validation_data = validate_email_address(lead_email)
                        contact_email = ContactEmail(
                            contact_id=lead.id,
                            email=lead_email,
                            source=email_src,
                            is_generic=validation_data.get("is_generic", False),
                            is_disposable=validation_data.get("is_disposable", False),
                            domain_exists=validation_data.get("domain_exists"),
                            mx_exists=validation_data.get("mx_exists"),
                            status=EmailStatus.VALIDATED.value if validation_data.get("is_valid_syntax") else EmailStatus.INVALID.value,
                            verification_status="checked",
                            verified_at=datetime.utcnow()
                        )
                        db.add(contact_email)
                        
                        score_data = calculate_lead_score(
                            contact=lead,
                            email_data=validation_data,
                            email_source=email_src
                        )
                        
                        # Sprint 3: Set eligibility directly on Lead model
                        lead.send_eligibility = score_data["send_eligibility"]
                        lead.eligibility_reason = score_data["reason"]
                        lead.confidence_reasons = [score_data["reason"]]

                        lead_score = LeadScore(
                            contact_id=lead.id,
                            person_confidence=score_data["person_confidence"],
                            email_confidence=score_data["email_confidence"],
                            overall_confidence=score_data["overall_confidence"],
                            send_eligibility=score_data["send_eligibility"],
                            reason=score_data["reason"]
                        )
                        db.add(lead_score)
                        
                        leads_created += 1
                        if score_data["send_eligibility"] == "SENDABLE":
                            leads_sendable += 1
                        elif score_data["send_eligibility"] == "VERIFY_REQUIRED":
                            leads_verify_required += 1
                        else:
                            leads_rejected += 1
                            
            if dm and dm.get("email_source", "").startswith("hunter"):
                hunter_credits += 1

        db.commit()
        job.leads_created = leads_created
        job.leads_sendable = leads_sendable
        job.leads_verify_required = leads_verify_required
        job.leads_rejected = leads_rejected
        job.hunter_credits_used = hunter_credits
        job.status        = "completed"
        job.completed_at  = datetime.utcnow()
        job.error_message = None   # Clear progress label
        from app.services.quota import settle_discovery_quota
        settle_discovery_quota(db, job.id, leads_created, failed=False)
        db.commit()
        logger.info(
            "Keyword search %s done: %d companies, %d leads",
            job_id, len(enriched), leads_created,
        )
        AuditLogger.log_discovery_event(
            "discovery_completed",
            job_id=job_id,
            user_id=str(job.user_id) if job.user_id else None,
            companies=len(enriched),
            leads_created=leads_created,
            sendable=leads_sendable,
            verify_required=leads_verify_required,
            rejected=leads_rejected,
            hunter_credits=hunter_credits,
        )

    except Exception as exc:
        logger.exception("Keyword search %s crashed: %s", job_id, exc)
        if job:
            job.status       = "failed"
            job.error_message = str(exc)[:900]
            job.completed_at  = datetime.utcnow()
            try:
                from app.services.quota import settle_discovery_quota
                settle_discovery_quota(db, job.id, 0, failed=True)
                db.commit()
                AuditLogger.log_discovery_event(
                    "discovery_failed",
                    job_id=job_id,
                    user_id=str(job.user_id) if job.user_id else None,
                    details=str(exc)[:200],
                )
            except Exception:
                db.rollback()
    finally:
        db.close()
