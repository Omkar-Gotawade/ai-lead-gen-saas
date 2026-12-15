"""Celery worker for Lead Discovery.

Pipeline priority:
  1. Apollo.io People Search   - if APOLLO_API_KEY is set (falls through if 403/0 results)
  2. Snov.io Domain Search     - if SNOV_CLIENT_ID + SNOV_CLIENT_SECRET are set
  3. SERP + website crawl      - legacy fallback (finds emails on company home pages)

Person data is stored as a JSON blob in DiscoveredDomain.company_description so the
frontend can render rich person cards without a DB migration.
"""
from celery import shared_task
from sqlalchemy.orm import Session
from datetime import datetime
from typing import Optional
import uuid
import json
import logging
import re

from ..database import SessionLocal
from ..models.lead_discovery_job import LeadDiscoveryJob
from ..models.discovered_domain import DiscoveredDomain
from ..models.lead import Lead
from ..services.apollo_service import ApolloService
from ..services.icypeas_service import IcypeasService
from ..services.pdl_service import PDLService
from ..services.snov_service import SnovService
from ..services.serp_scraper import SerpScraper
from ..services.domain_crawler import DomainCrawler
from ..services.hunter_service import HunterService
from ..services.abstract_email_validator import AbstractEmailValidator
from ..services.zenrows_scraper import ZenRowsScraper
from ..services.apify_linkedin_service import ApifyLinkedInService
from ..services.company_enrichment import CompanyEnrichmentService
from ..config import settings

logger = logging.getLogger(__name__)


def _is_cancelled(db, job_id) -> bool:
    """Return True if the job has been marked 'cancelled' in the DB."""
    from ..models.lead_discovery_job import LeadDiscoveryJob as _J
    j = db.query(_J).filter(_J.id == job_id).first()
    if j:
        db.refresh(j)
    return j is not None and j.status == "cancelled"

_GENERIC_LOCAL_PARTS = frozenset({
    "info", "contact", "support", "admin", "hello", "team", "sales", "hr",
    "office", "billing", "noreply", "no-reply", "help", "service", "general",
    "enquiries", "enquiry", "mail", "webmaster", "postmaster",
})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalize_company_name(name: str) -> str:
    if not name:
        return ""
    name = name.lower()
    suffixes = [
        r'\bllc\b', r'\bpvt\s+ltd\b', r'\binc\b', r'\blimited\b', 
        r'\btechnologies\b', r'\bsolutions\b', r'\bcorp\b', r'\bgroup\b',
        r'\bco\b', r'\bltd\b'
    ]
    for suffix in suffixes:
        name = re.sub(suffix, '', name)
    name = re.sub(r'[^a-z0-9]', '', name)
    return name

def _get_title_priority(title: str) -> int:
    if not title:
        return 99
    title = title.lower()
    if 'founder' in title and 'co' not in title: return 1
    if 'co-founder' in title or 'cofounder' in title: return 2
    if 'ceo' in title or 'chief executive' in title: return 3
    if 'owner' in title: return 4
    if 'president' in title: return 5
    if 'vp' in title or 'vice president' in title: return 6
    if 'director' in title: return 7
    if 'head' in title: return 8
    if 'manager' in title: return 9
    return 10

def _deduplicate_and_filter_leads(people: list, max_results: int) -> list:
    """Group by company, select highest authority, limit to max_results."""
    company_groups = {}
    
    for person in people:
        company = person.get("company") or person.get("company_domain") or ""
        normalized_company = _normalize_company_name(company)
        key = normalized_company if normalized_company else company.lower()
        
        if key not in company_groups:
            company_groups[key] = []
        company_groups[key].append(person)
        
    unique_leads = []
    for key, group in company_groups.items():
        group.sort(key=lambda p: _get_title_priority(p.get("title", "")))
        unique_leads.append(group[0])
        
    return unique_leads[:max_results]

def _person_to_lead(db, person, job):
    """Persist a person dict as a Lead. Returns True if a new lead was created."""
    email = (person.get("email") or "").strip().lower()
    if not email:
        return False
    if db.query(Lead).filter(Lead.email == email).first():
        logger.debug("Lead already exists for %s", email)
        return False
        
    company_name = person.get("company") or person.get("company_domain") or ""
    company_domain = person.get("company_domain") or ""
    normalized_company = _normalize_company_name(company_name)
    
    # 1. Company
    from ..models.company import Company
    company_obj = None
    if company_domain:
        company_obj = db.query(Company).filter(Company.domain == company_domain).first()
        if not company_obj:
            company_obj = Company(
                name=company_name,
                domain=company_domain,
                industry=person.get("industry") or job.industry,
                location=person.get("location")
            )
            db.add(company_obj)
            db.flush()
            
    first = person.get("first_name") or email.split("@")[0].split(".")[0].capitalize()
    last = person.get("last_name") or ""
    enriched_data = {
        "seniority": person.get("seniority"),
        "company_domain": company_domain,
        "discovery_source": person.get("source"),
        "location": person.get("location"),
        "email_validation": person.get("email_validation") or None,
        "company_summary": person.get("company_summary") or None,
        "key_insights": person.get("key_insights") or None,
        "pain_points": person.get("pain_points") or None,
    }

    # 2. Lead
    lead = Lead(
        id=uuid.uuid4(),
        org_id=job.org_id,
        first_name=first,
        last_name=last,
        full_name=(first + " " + last).strip(),
        email=email,
        title=person.get("title") or None,
        company=company_name,
        company_id=company_obj.id if company_obj else None,
        industry=person.get("industry") or job.industry or None,
        phone=person.get("phone") or None,
        linkedin_url=person.get("linkedin_url") or None,
        source="lead_discovery",
        enriched_data={k: v for k, v in enriched_data.items() if v is not None},
    )
    db.add(lead)
    db.flush()
    
    # 3. Contact Email and Validation
    from ..models.contact_email import ContactEmail, EmailStatus
    from ..services.email_validation import validate_email_address
    
    email_source = person.get("source") or "pattern_inference"
    validation_data = validate_email_address(email)
    
    contact_email = ContactEmail(
        contact_id=lead.id,
        email=email,
        source=email_source,
        is_generic=validation_data.get("is_generic", False),
        is_disposable=validation_data.get("is_disposable", False),
        domain_exists=validation_data.get("domain_exists"),
        mx_exists=validation_data.get("mx_exists"),
        status=EmailStatus.VALIDATED.value if validation_data.get("is_valid_syntax") else EmailStatus.INVALID.value,
        verification_status="checked",
        verified_at=datetime.utcnow()
    )
    db.add(contact_email)
    
    # 4. Lead Score
    from ..models.lead_score import LeadScore
    from ..services.lead_scoring import calculate_lead_score
    
    score_data = calculate_lead_score(
        contact=lead,
        email_data=validation_data,
        email_source=email_source
    )
    
    lead_score = LeadScore(
        contact_id=lead.id,
        person_confidence=score_data["person_confidence"],
        email_confidence=score_data["email_confidence"],
        overall_confidence=score_data["overall_confidence"],
        send_eligibility=score_data["send_eligibility"],
        reason=score_data["reason"]
    )
    db.add(lead_score)

    return True


def _store_person_as_domain_row(db, person, job_id):
    """Store a discovered person in the DiscoveredDomain table for UI preview.

    Repurposes existing columns (no DB migration needed):
      domain              = company_domain
      company_name        = "FirstName LastName"
      source_url          = linkedin_url
      company_description = JSON with full person metadata
      emails_found        = email
    """
    meta = {
        "first_name": person.get("first_name", ""),
        "last_name":  person.get("last_name", ""),
        "title":      person.get("title", ""),
        "seniority":  person.get("seniority", ""),
        "location":   person.get("location", ""),
        "industry":   person.get("industry", ""),
        "source":     person.get("source", ""),
        "company":    person.get("company", ""),
        "phone":      person.get("phone", ""),
        "email_validation": person.get("email_validation") or {},
        "company_summary": person.get("company_summary", ""),
    }
    fn = person.get("first_name", "")
    ln = person.get("last_name", "")
    name = (fn + " " + ln).strip()
    db.add(DiscoveredDomain(
        id=uuid.uuid4(),
        discovery_job_id=job_id,
        domain=person.get("company_domain") or person.get("company") or "unknown",
        source_url=person.get("linkedin_url") or None,
        status="crawled",
        company_name=name or person.get("company", ""),
        company_description=json.dumps(meta),
        emails_found=person.get("email", ""),
        crawled_at=datetime.utcnow(),
    ))


def _is_business_email(email: str) -> bool:
    email = (email or "").strip().lower()
    if "@" not in email:
        return False
    local = email.split("@", 1)[0]
    return local not in _GENERIC_LOCAL_PARTS


def _generate_candidate_emails(first_name: str, last_name: str, domain: str):
    first = (first_name or "").strip().lower()
    last = (last_name or "").strip().lower()
    if not first or not domain:
        return []

    candidates = []
    base_patterns = [
        f"{first}@{domain}",
        f"{first}.{last}@{domain}" if last else "",
        f"{first[0]}{last}@{domain}" if last else "",
        f"{first}{last[0]}@{domain}" if last else "",
    ]
    for email in base_patterns:
        if email and email not in candidates and _is_business_email(email):
            candidates.append(email)
    return candidates


# ---------------------------------------------------------------------------
# Main Celery task
# ---------------------------------------------------------------------------

@shared_task(bind=True, max_retries=3)
def run_lead_discovery(self, job_id: str, max_results: int = 25):
    """Execute the full lead discovery pipeline for a job."""
    db = SessionLocal()
    try:
        job = db.query(LeadDiscoveryJob).filter(
            LeadDiscoveryJob.id == uuid.UUID(job_id)
        ).first()
        if not job:
            logger.error("Job %s not found", job_id)
            return {"error": "Job not found"}

        job.status = "running"
        job.started_at = datetime.utcnow()
        db.commit()
        logger.info("Starting job %s  keywords=%r", job_id, job.keywords)

        pdl_key = (getattr(settings, "PDL_API_KEY", "") or "").strip()
        icypeas_key = (getattr(settings, "ICYPEAS_API_KEY", "") or "").strip()
        apollo_key = (getattr(settings, "APOLLO_API_KEY", "") or "").strip()
        snov_id = (getattr(settings, "SNOV_CLIENT_ID", "") or "").strip()
        snov_secret = (getattr(settings, "SNOV_CLIENT_SECRET", "") or "").strip()
        serp_key = (getattr(settings, "SERP_API_KEY", "") or "").strip()
        hunter_key = (getattr(settings, "HUNTER_API_KEY", "") or "").strip()
        zenrows_key = (getattr(settings, "ZENROWS_API_KEY", "") or "").strip()
        abstract_key = (getattr(settings, "ABSTRACT_API_KEY", "") or "").strip()
        apify_token = (getattr(settings, "APIFY_API_TOKEN", "") or "").strip()

        people = None
        pipeline = "serp_crawl"

        # --- Pipeline 0: SERP -> ZenRows -> Gemini -> (Hunter or Apify) -> Abstract ---
        if serp_key and (hunter_key or apify_token):
            if _is_cancelled(db, job.id):
                logger.info("Job %s cancelled before pipeline start", job_id)
                job.status = "cancelled"
                db.commit()
                return {"job_id": job_id, "status": "cancelled"}
            result = _serp_business_leads_pipeline(
                job=job,
                max_results=max(30, max_results * 3),
                serp_api_key=serp_key,
                hunter_api_key=hunter_key,
                zenrows_api_key=zenrows_key,
                abstract_api_key=abstract_key,
                apify_token=apify_token,
            )
            if result:
                people, pipeline = result, "serp_zenrows_hunter_abstract"
            else:
                logger.warning("Business lead pipeline returned 0 leads -- falling through")

        # --- Pipeline 1: People Data Labs ---
        if pdl_key:
            result = _pdl_pipeline(job, pdl_key, max(30, max_results * 3))
            if result:
                people, pipeline = result, "pdl"
            else:
                logger.warning("PDL returned 0 results -- falling through")

        # --- Pipeline 2: Icypeas (Gmail OK, 5k free/mo) ---
        if people is None and icypeas_key:
            result = _icypeas_pipeline(job, icypeas_key, max(30, max_results * 3))
            if result:
                people, pipeline = result, "icypeas"
            else:
                logger.warning("Icypeas returned 0 results -- falling through")

        # --- Pipeline 3: Apollo.io (paid API plan) ---
        if people is None and apollo_key:
            result = _apollo_pipeline(job, apollo_key, max(30, max_results * 3))
            if result:
                people, pipeline = result, "apollo"
            else:
                logger.warning("Apollo returned 0 results -- falling through to next pipeline")

        # --- Pipeline 4: Snov.io ---
        if people is None and snov_id and snov_secret:
            result = _snov_pipeline(job, snov_id, snov_secret, max(30, max_results * 3))
            if result:
                people, pipeline = result, "snov"

        # --- Pipeline 5: SERP + crawl fallback ---
        if people is None:
            _serp_crawl_pipeline(job, max_results, db)
            db.refresh(job)
            job.status = "completed"
            job.completed_at = datetime.utcnow()
            from app.services.quota import settle_discovery_quota
            settle_discovery_quota(db, job.id, job.leads_created or 0, failed=False)
            db.commit()
            logger.info("Job %s done via serp_crawl -- leads=%d", job_id, job.leads_created)
            return {"job_id": job_id, "pipeline": "serp_crawl",
                    "leads_created": job.leads_created, "status": "completed"}

        # --- People-based pipeline: store previews + create leads ---
        logger.info("Pipeline %r returned %d people", pipeline, len(people))
        
        if _is_cancelled(db, job.id):
            logger.info("Job %s cancelled after pipeline fetch", job_id)
            job.status = "cancelled"
            job.completed_at = datetime.utcnow()
            from app.services.quota import settle_discovery_quota
            settle_discovery_quota(db, job.id, 0, failed=False)
            db.commit()
            return {"job_id": job_id, "status": "cancelled"}

        people = _deduplicate_and_filter_leads(people, max_results)
        logger.info("After deduplication: %d unique companies", len(people))
        
        job.domains_found = len(people)
        db.commit()

        leads_created = 0
        for person in people:
            _store_person_as_domain_row(db, person, job.id)
            if _person_to_lead(db, person, job):
                leads_created += 1
        db.commit()

        job.domains_crawled = len(people)
        job.leads_created = leads_created
        job.status = "completed"
        job.completed_at = datetime.utcnow()
        from app.services.quota import settle_discovery_quota
        settle_discovery_quota(db, job.id, leads_created, failed=False)
        db.commit()

        logger.info("Job %s done via %s -- people=%d leads=%d", job_id, pipeline, len(people), leads_created)
        return {"job_id": job_id, "pipeline": pipeline,
                "people_found": len(people), "leads_created": leads_created, "status": "completed"}

    except Exception as exc:
        logger.error("Job %s failed: %s", job_id, exc)
        try:
            j = db.query(LeadDiscoveryJob).filter(LeadDiscoveryJob.id == uuid.UUID(job_id)).first()
            if j:
                j.status = "failed"
                j.error_message = str(exc)[:900]
                j.completed_at = datetime.utcnow()
                if self.request.retries >= self.max_retries:
                    from app.services.quota import settle_discovery_quota
                    settle_discovery_quota(db, j.id, 0, failed=True)
                db.commit()
        except Exception as inner:
            logger.error("Could not update job status: %s", inner)
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=60)
        return {"error": str(exc)}
    finally:
        db.close()


@shared_task(name="reconcile_stale_discovery_jobs")
def reconcile_stale_discovery_jobs_task(stale_after_minutes: Optional[int] = None) -> dict:
    """Periodic Celery task to recover stale discovery quota reservations."""
    from app.services.quota import reconcile_stale_discovery_reservations

    db = SessionLocal()
    try:
        minutes = stale_after_minutes or getattr(settings, "DISCOVERY_STALE_JOB_MINUTES", 60)
        recovered = reconcile_stale_discovery_reservations(db, stale_after_minutes=minutes)
        db.commit()
        return {"recovered": recovered}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Pipeline implementations
# ---------------------------------------------------------------------------

def _icypeas_pipeline(job, api_key, max_results):
    scraper = SerpScraper(serp_api_key=(getattr(settings, "SERP_API_KEY", "") or None))
    domains = scraper.search_companies(
        keywords=job.keywords,
        location=job.location,
        industry=job.industry,
        max_results=100,
    )
    icypeas = IcypeasService(api_key=api_key)
    people = []
    per_domain = max(3, max_results // max(len(domains), 1))
    for d in domains:
        unique_domains_found = len(set(p.get("company_domain") or p.get("company", "") for p in people))
        if unique_domains_found >= max_results:
            break
        domain = d.get("domain", "")
        if domain:
            people.extend(icypeas.domain_search(
                domain=domain,
                company=d.get("company_name", ""),
                limit=per_domain,
            ))
    return people


def _pdl_pipeline(job, api_key, max_results):
    svc = PDLService(api_key=api_key)
    return svc.search_multiple_pages(
        keywords=job.keywords,
        location=job.location or None,
        industry=job.industry or None,
        job_title=getattr(job, "job_title", None),
        seniority=getattr(job, "seniority", None),
        max_results=max_results,
    )


def _apollo_pipeline(job, api_key, max_results):
    svc = ApolloService(api_key=api_key)
    return svc.search_multiple_pages(
        keywords=job.keywords,
        location=job.location or None,
        industry=job.industry or None,
        job_title=getattr(job, "job_title", None),
        seniority=getattr(job, "seniority", None),
        max_results=max_results,
    )


def _snov_pipeline(job, client_id, client_secret, max_results):
    scraper = SerpScraper(serp_api_key=(getattr(settings, "SERP_API_KEY", "") or None))
    domains = scraper.search_companies(
        keywords=job.keywords,
        location=job.location,
        industry=job.industry,
        max_results=100,
    )
    snov = SnovService(client_id=client_id, client_secret=client_secret)
    people = []
    per_domain = max(3, max_results // max(len(domains), 1))
    for d in domains:
        unique_domains_found = len(set(p.get("company_domain") or p.get("company", "") for p in people))
        if unique_domains_found >= max_results:
            break
        domain = d.get("domain", "")
        if domain:
            people.extend(snov.domain_search(domain=domain, limit=per_domain))
    return people


def _serp_crawl_pipeline(job, max_results, db):
    """Legacy pipeline. Mutates job stats directly and commits to db."""
    serp_api_key = (getattr(settings, "SERP_API_KEY", "") or None)
    scraper = SerpScraper(serp_api_key=serp_api_key)
    domains = scraper.search_companies(
        keywords=job.keywords, location=job.location,
        industry=job.industry, max_results=max_results,
    )
    if not domains:
        job.error_message = "No companies found for these search terms."
        db.commit()
        return

    for d in domains:
        db.add(DiscoveredDomain(
            id=uuid.uuid4(), discovery_job_id=job.id,
            domain=d["domain"], source_url=d.get("source_url"), status="pending",
        ))
    job.domains_found = len(domains)
    db.commit()

    crawler = DomainCrawler()


    leads_created = 0
    crawled = 0
    for dd in db.query(DiscoveredDomain).filter(
        DiscoveredDomain.discovery_job_id == job.id,
        DiscoveredDomain.status == "pending",
    ).all():
        try:
            result = crawler.crawl_domain(dd.domain)
            if result["success"]:
                dd.status = "crawled"
                dd.company_name = result.get("company_name")
                dd.company_description = result.get("company_description")
                dd.emails_found = ",".join(result.get("emails", []))
                dd.raw_content = result.get("raw_content", "")[:5000]
                dd.crawled_at = datetime.utcnow()
                crawled += 1

                enriched = {}

                for email in result.get("emails", [])[:5]:
                    if not _is_business_email(email):
                        continue
                    if db.query(Lead).filter(Lead.email == email).first():
                        continue
                    local = email.split("@")[0]
                    parts = local.replace(".", " ").replace("_", " ").split()
                    if len(parts) < 2:
                        # Skip aliases like "hello@" that do not represent a person.
                        continue
                    first = parts[0].capitalize() if parts else "Unknown"
                    last = parts[-1].capitalize() if len(parts) > 1 else ""
                    db.add(Lead(
                        id=uuid.uuid4(), org_id=job.org_id,
                        first_name=first, last_name=last,
                        full_name=(first + " " + last).strip(), email=email,
                        company=dd.company_name or dd.domain,
                        industry=enriched.get("industry") if enriched else job.industry,
                        source="lead_discovery", enriched_data=enriched or None,
                    ))
                    leads_created += 1
            else:
                dd.status = "failed"
                dd.error_message = result.get("error", "Crawl failed")
            db.commit()
            job.domains_crawled = crawled
            job.leads_created = leads_created
            db.commit()
        except Exception as e:
            logger.error("Domain %s failed: %s", dd.domain, e)
            dd.status = "failed"
            dd.error_message = str(e)
            db.commit()


def _serp_business_leads_pipeline(
    job,
    max_results,
    serp_api_key,
    hunter_api_key,
    zenrows_api_key,
    abstract_api_key,
    apify_token,
):
    """Discover real person leads with validated work emails.

    Flow (with Hunter key):
      1) SERP → company domains
      2) Hunter → verified person emails per domain
      3) Abstract → email quality validation
      4) Apify → LinkedIn URL enrichment for found people

    Flow (without Hunter key — Apify + Abstract only):
      1) SERP → company domains
      2) DomainCrawler → scrape emails directly from company website
      3) If no emails found on site → Apify Google Search → person names/titles
      4) Generate email candidates (first.last@domain.com patterns)
      5) Abstract API → validate each candidate; keep first deliverable one
      6) Apify → LinkedIn URL enrichment for confirmed people
    """
    scraper = SerpScraper(serp_api_key=serp_api_key)
    domains = scraper.search_companies(
        keywords=job.keywords,
        location=job.location,
        industry=job.industry,
        max_results=100,
    )
    if not domains:
        return []

    hunter = HunterService(api_key=hunter_api_key) if hunter_api_key else None
    zenrows = ZenRowsScraper(api_key=zenrows_api_key)
    validator = AbstractEmailValidator(api_key=abstract_api_key) if abstract_api_key else None
    apify = ApifyLinkedInService(api_token=apify_token) if apify_token else None
    crawler = DomainCrawler()

    people = []
    per_domain_limit = max(2, min(8, (max_results // max(len(domains), 1)) + 1))

    for domain_row in domains:
        unique_domains_found = len(set(
            p.get("company_domain") or p.get("company", "") for p in people
        ))
        if unique_domains_found >= max_results:
            break

        domain = (domain_row.get("domain") or "").strip().lower()
        if not domain:
            continue

        company_name = domain_row.get("company_name") or domain
        company_description = ""
        enriched = {}

        # ── Path A: Hunter.io (has verified emails in its database) ──────────
        if hunter:
            raw_people = hunter.domain_search(
                domain=domain, company=company_name, limit=per_domain_limit * 2
            )
            source_tag = "serp+hunter"

        else:
            # ── Path B: No Hunter — try website crawl first, then Apify ──────
            source_tag = "serp+crawl+abstract"

            # Step B1: Scrape company website for any emails listed on-site.
            try:
                crawl_result = crawler.crawl_domain(domain)
                site_emails = [
                    e for e in crawl_result.get("emails", [])
                    if _is_business_email(e)
                ]
                company_name = crawl_result.get("company_name") or company_name
                company_description = crawl_result.get("company_description") or ""
            except Exception as crawl_exc:
                logger.debug("Crawl failed for %s: %s", domain, crawl_exc)
                site_emails = []

            # Step B2: Convert site emails → person dicts (best effort name parse).
            raw_people_from_site = []
            for email in site_emails[:per_domain_limit * 2]:
                local = email.split("@")[0]
                parts = local.replace(".", " ").replace("_", " ").split()
                if len(parts) < 2:
                    continue  # skip generics like 'hello@'
                raw_people_from_site.append({
                    "first_name": parts[0].capitalize(),
                    "last_name": parts[-1].capitalize(),
                    "email": email,
                    "title": "",
                    "seniority": "",
                    "company": company_name,
                    "company_domain": domain,
                    "industry": "",
                    "linkedin_url": "",
                    "location": job.location or "",
                    "source": "site_crawl",
                })

            # Step B3: If website had no personal emails, use Apify to find
            # people by name, then generate + validate email patterns.
            apify_people = []
            if not raw_people_from_site and apify:
                found = apify.find_people_for_company(
                    company=company_name,
                    domain=domain,
                    job_title=getattr(job, "job_title", None),
                    location=job.location,
                    limit=per_domain_limit * 2,
                )
                for person in found:
                    first_name = (person.get("first_name") or "").strip()
                    last_name = (person.get("last_name") or "").strip()
                    if not first_name:
                        continue
                    resolved_email = ""
                    for candidate in _generate_candidate_emails(first_name, last_name, domain):
                        if validator:
                            verdict = validator.validate(candidate)
                            if verdict.get("is_deliverable"):
                                resolved_email = candidate
                                person["email_validation"] = verdict
                                logger.info(
                                    "Abstract validated %s for %s %s @ %s",
                                    candidate, first_name, last_name, domain
                                )
                                break
                        else:
                            # No validator — accept first candidate pattern
                            resolved_email = candidate
                            break
                    if resolved_email:
                        person["email"] = resolved_email
                        apify_people.append(person)
                source_tag = "serp+apify+abstract"

            raw_people = raw_people_from_site or apify_people

        # ── Common: process raw_people → validated lead dicts ──────────────
        for person in raw_people:
            email = (person.get("email") or "").strip().lower()

            if not _is_business_email(email):
                continue

            # Validate with Abstract if not already done
            if validator and not person.get("email_validation"):
                verdict = validator.validate(email)
                if not verdict.get("is_deliverable"):
                    logger.debug("Abstract rejected %s", email)
                    continue
                person["email_validation"] = verdict

            person["email"] = email

            # Enrich LinkedIn URL via Apify if missing (only for Hunter path)
            first_name = (person.get("first_name") or "").strip()
            last_name = (person.get("last_name") or "").strip()
            full_name = (first_name + " " + last_name).strip()
            if apify and not person.get("linkedin_url") and full_name and hunter:
                profile_url = apify.find_linkedin_profile(
                    full_name=full_name, company=company_name
                )
                if profile_url:
                    person["linkedin_url"] = profile_url

            person["company"] = company_name
            person["company_domain"] = domain
            person["industry"] = (
                person.get("industry")
                or enriched.get("industry")
                or job.industry
                or ""
            )
            person["company_summary"] = enriched.get("summary") or company_description
            person["key_insights"] = enriched.get("key_insights")
            person["pain_points"] = enriched.get("pain_points")
            person["source"] = source_tag
            person["phone"] = domain_row.get("phone") or person.get("phone") or ""
            people.append(person)

    return people
