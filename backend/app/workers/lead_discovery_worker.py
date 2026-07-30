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
import uuid
import json
import logging
import re

from ..database import SessionLocal
from ..models.lead_discovery_job import LeadDiscoveryJob
from ..models.discovered_domain import DiscoveredDomain
from ..models.lead import Lead
from ..services.serp_scraper import SerpScraper
from ..services.domain_crawler import DomainCrawler
from ..services.abstract_email_validator import AbstractEmailValidator
from ..services.jina_scraper import JinaScraper
from ..services.apify_linkedin_service import ApifyLinkedInService
from ..services.company_enrichment import CompanyEnrichmentService
from ..services.email_pattern_miner import EmailPatternMiner
from ..services import smtp_validator as smtp_val
from ..config import settings

logger = logging.getLogger(__name__)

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
        
    company = person.get("company") or person.get("company_domain") or ""
    normalized_company = _normalize_company_name(company)
    
    if normalized_company:
        existing_companies = [c[0] for c in db.query(Lead.company).filter(Lead.org_id == job.org_id, Lead.company.isnot(None)).all()]
        for ec in existing_companies:
            if _normalize_company_name(ec) == normalized_company:
                logger.debug("Lead already exists for company %s", company)
                return False
    first = person.get("first_name") or email.split("@")[0].split(".")[0].capitalize()
    last = person.get("last_name") or ""
    enriched_data = {
        "seniority": person.get("seniority"),
        "company_domain": person.get("company_domain"),
        "discovery_source": person.get("source"),
        "location": person.get("location"),
        "email_validation": person.get("email_validation") or None,
        "company_summary": person.get("company_summary") or None,
        "key_insights": person.get("key_insights") or None,
        "pain_points": person.get("pain_points") or None,
    }

    db.add(Lead(
        id=uuid.uuid4(),
        org_id=job.org_id,
        first_name=first,
        last_name=last,
        full_name=(first + " " + last).strip(),
        email=email,
        title=person.get("title") or None,
        company=person.get("company") or None,
        industry=person.get("industry") or job.industry or None,
        linkedin_url=person.get("linkedin_url") or None,
        source="lead_discovery",
        enriched_data={k: v for k, v in enriched_data.items() if v is not None},
    ))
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

        serp_key = (getattr(settings, "SERP_API_KEY", "") or "").strip()
        jina_key = (getattr(settings, "JINA_API_KEY", "") or "").strip()
        abstract_key = (getattr(settings, "ABSTRACT_API_KEY", "") or "").strip()
        apify_token = (getattr(settings, "APIFY_API_TOKEN", "") or "").strip()

        people = None
        pipeline = "serp_crawl"

        # --- Pipeline 0: SERP -> Jina -> Gemini -> Apify -> EmailMiner -> SMTP ---
        if serp_key and apify_token:
            result = _serp_business_leads_pipeline(
                job=job,
                max_results=max(30, max_results * 3),
                serp_api_key=serp_key,
                jina_api_key=jina_key,
                abstract_api_key=abstract_key,
                apify_token=apify_token,
                db=db,
            )
            if result:
                people, pipeline = result, "serp_jina_apify_abstract"
            else:
                logger.warning("Business lead pipeline returned 0 leads -- falling through")

        # --- Pipeline 5: SERP + crawl fallback ---
        if people is None:
            _serp_crawl_pipeline(job, max_results, db)
            db.refresh(job)
            job.status = "completed"
            job.completed_at = datetime.utcnow()
            db.commit()
            logger.info("Job %s done via serp_crawl -- leads=%d", job_id, job.leads_created)
            return {"job_id": job_id, "pipeline": "serp_crawl",
                    "leads_created": job.leads_created, "status": "completed"}

        # --- People-based pipeline: store previews + create leads ---
        logger.info("Pipeline %r returned %d people", pipeline, len(people))
        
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
                db.commit()
        except Exception as inner:
            logger.error("Could not update job status: %s", inner)
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=60)
        return {"error": str(exc)}
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Pipeline implementations
# ---------------------------------------------------------------------------

def _serp_crawl_pipeline(job, max_results, db):
    """Legacy pipeline. Mutates job stats directly and commits to db."""
    serp_api_key = (getattr(settings, "SERP_API_KEY", "") or None)
    apify_token = (getattr(settings, "APIFY_API_TOKEN", "") or None)
    scraper = SerpScraper(serp_api_key=serp_api_key, apify_token=apify_token)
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
    enrichment_service = None
    gemini_key = (getattr(settings, "GEMINI_API_KEY", "") or "").strip()
    if gemini_key:
        try:
            enrichment_service = CompanyEnrichmentService(
                api_key=gemini_key,
                model=getattr(settings, "GEMINI_MODEL", "gemini-1.5-flash"),
            )
        except Exception as e:
            logger.warning("Could not init enrichment service: %s", e)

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
                if enrichment_service and dd.raw_content:
                    try:
                        enriched = enrichment_service.enrich_company(
                            company_name=dd.company_name,
                            company_description=dd.company_description,
                            raw_content=dd.raw_content, domain=dd.domain,
                        )
                    except Exception as e:
                        logger.warning("Enrichment failed for %s: %s", dd.domain, e)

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
    jina_api_key,
    abstract_api_key,
    apify_token,
    db,
):
    """Discover real person leads with validated work emails.

    Flow:
    1) SERP finds company domains
    2) Jina/DomainCrawler scrapes company website text
    3) Gemini enriches company summary/insights
    4) Apify enriches missing LinkedIn profile URLs & finds people
    5) Abstract validates emails
    """
    scraper = SerpScraper(serp_api_key=serp_api_key, apify_token=apify_token)
    domains = scraper.search_companies(
        keywords=job.keywords,
        location=job.location,
        industry=job.industry,
        max_results=100,
    )
    if not domains:
        return []

    # Filter out companies we already have leads for
    existing_companies = [c[0] for c in db.query(Lead.company).filter(Lead.org_id == job.org_id, Lead.company.isnot(None)).all()]
    existing_normalized = {_normalize_company_name(ec) for ec in existing_companies}
    
    filtered_domains = []
    for d in domains:
        norm_domain = _normalize_company_name(d.get("domain", ""))
        norm_name = _normalize_company_name(d.get("company_name", ""))
        
        # If the domain or company name matches one we already have, skip it
        if (norm_domain and norm_domain in existing_normalized) or (norm_name and norm_name in existing_normalized):
            logger.info("Skipping already-mined company: %s", d.get("domain"))
            continue
            
        filtered_domains.append(d)

    domains = filtered_domains
    if not domains:
        logger.warning("All found domains were already in the DB.")
        return []

    jina = JinaScraper(api_key=jina_api_key)
    validator = AbstractEmailValidator(api_key=abstract_api_key) if abstract_api_key else None
    apify = ApifyLinkedInService(api_token=apify_token) if apify_token else None
    email_miner = EmailPatternMiner(jina_key=jina_api_key)

    enrichment = None
    gemini_key = (getattr(settings, "GEMINI_API_KEY", "") or "").strip()
    if gemini_key:
        try:
            enrichment = CompanyEnrichmentService(
                api_key=gemini_key,
                model=getattr(settings, "GEMINI_MODEL", "gemini-1.5-flash"),
            )
        except Exception as exc:
            logger.warning("Could not initialize CompanyEnrichmentService: %s", exc)

    people = []
    
    for domain_row in domains:
        if len(people) >= max_results:
            break

        domain = (domain_row.get("domain") or "").strip().lower()
        if not domain:
            continue

        scraped = jina.scrape_company(domain)
        company_name = scraped.get("company_name") or domain_row.get("company_name") or domain
        company_description = scraped.get("company_description") or ""
        raw_content = scraped.get("raw_content") or ""

        enriched = {}
        if enrichment and raw_content:
            try:
                enriched = enrichment.enrich_company(
                    company_name=company_name,
                    company_description=company_description,
                    raw_content=raw_content,
                    domain=domain,
                )
            except Exception as exc:
                logger.warning("Gemini enrichment failed for %s: %s", domain, exc)

        if apify:
            raw_people = apify.find_people_for_company(
                company=company_name,
                domain=domain,
                job_title=getattr(job, "job_title", None),
                location=job.location,
                # Fetch plenty of raw Google results because the strict 
                # current-employment validation filters out ~80% of them.
                limit=30,
            )
        else:
            raw_people = []

        # --- Mine real emails from company website (in-house, free) ---
        mined = email_miner.mine(domain)
        email_pattern = mined.get("pattern")          # e.g. "firstname.lastname"
        pattern_conf = mined.get("pattern_confidence", 0)
        real_emails_found = mined.get("real_emails", [])

        # Boost raw_people with anyone whose real email we already found on-site
        found_names = set()
        for real_email in real_emails_found:
            local = real_email.split("@")[0]
            # Only add if it's a personal email (not generic)
            if local in _GENERIC_LOCAL_PARTS:
                continue
            # We can't reliably map email->name here, but we can surface as a lead directly
            # Append a stub person with the real email; name will be inferred from local part
            parts = local.replace(".", " ").replace("_", " ").split()
            if len(parts) >= 2:
                raw_people.append({
                    "first_name": parts[0].capitalize(),
                    "last_name": parts[-1].capitalize(),
                    "email": real_email,
                    "title": "",
                    "seniority": "",
                    "company": company_name,
                    "company_domain": domain,
                    "industry": "",
                    "linkedin_url": "",
                    "location": job.location or "",
                    "source": "website_crawl",
                    "email_validation": {"is_deliverable": True, "quality_score": 1.0},
                })
                found_names.add(local)

        for person in raw_people:
            email = (person.get("email") or "").strip().lower()

            # Step 1: Use discovered pattern + SMTP validation (in-house, 100% free)
            if not email:
                first_name = person.get("first_name") or ""
                last_name = person.get("last_name") or ""
                candidates = email_miner.generate_candidates(
                    first_name=first_name,
                    last_name=last_name,
                    domain=domain,
                    pattern=email_pattern,
                )
                for candidate in candidates:
                    smtp_result = smtp_val.validate(candidate)
                    code = smtp_result.get("smtp_code")
                    deliverable = smtp_result.get("is_deliverable")

                    if deliverable is True:
                        # SMTP confirmed: mailbox exists
                        email = candidate
                        person["email_validation"] = {
                            "is_deliverable": True,
                            "quality_score": 0.95,
                            "source": "smtp_verify",
                        }
                        logger.info("SMTP confirmed: %s", email)
                        break
                    elif deliverable is None and smtp_result.get("catch_all"):
                        # Catch-all server — accept pattern-based email if pattern confidence is high
                        if pattern_conf >= 60 or (not email_pattern and candidates.index(candidate) == 0):
                            email = candidate
                            person["email_validation"] = {
                                "is_deliverable": None,
                                "quality_score": pattern_conf / 100.0,
                                "source": "pattern_inference",
                                "note": "catch-all server",
                            }
                            break
                    # smtp_code 550/551 = definitely doesn't exist, try next candidate

            # Step 2: Fall back to Abstract API validator if available
            if not email and validator:
                first_name = person.get("first_name") or ""
                last_name = person.get("last_name") or ""
                for candidate in _generate_candidate_emails(first_name, last_name, domain):
                    verdict = validator.validate(candidate)
                    if verdict.get("is_deliverable"):
                        email = candidate
                        person["email_validation"] = verdict
                        break

            if not _is_business_email(email):
                continue
            person["email"] = email

            if validator and not person.get("email_validation"):
                verdict = validator.validate(email)
                if not verdict.get("is_deliverable"):
                    continue
                person["email_validation"] = verdict

            first_name = (person.get("first_name") or "").strip()
            last_name = (person.get("last_name") or "").strip()
            full_name = (first_name + " " + last_name).strip()

            if apify and not person.get("linkedin_url") and full_name:
                profile_url = apify.find_linkedin_profile(full_name=full_name, company=company_name)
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
            person["source"] = "serp+inhouse"

            # Dedup by email — never add the same email address twice
            existing_emails = {p.get("email", "").lower() for p in people}
            if email.lower() in existing_emails:
                logger.debug("Skipping duplicate email: %s", email)
                continue

            # Cap per-domain: at most 2 leads from the same company domain
            # to ensure diversity across companies
            domain_count = sum(1 for p in people if p.get("company_domain") == domain)
            if domain_count >= 2:
                logger.debug("Skipping %s: already have %d leads from %s", email, domain_count, domain)
                continue

            people.append(person)

    return people
