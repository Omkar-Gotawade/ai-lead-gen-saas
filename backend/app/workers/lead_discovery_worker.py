"""Celery worker for Lead Discovery.

Pipeline (v2 — Prosario MVP):
  1. CompanySearchService (DuckDuckGo) → find companies
  2. JinaScraper            → read website text
  3. CompanyEnrichmentService (Gemini) → enrich company
  4. PainSignalMinerService  → score pain-keyword matches (intent_score)
  5. TeamPageMinerService (Gemini) → extract people from team/about page
  6. EmailPatternMiner       → mine/guess candidate emails
  7. TieredEmailVerifierService (SMTP) → assign Tier 1/2/3/INVALID
  8. SendGate                → Tier 1+2 → Lead row; Tier 3 → needs_review only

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
from ..services.domain_crawler import DomainCrawler
from ..services.jina_scraper import JinaScraper
from ..services.serp_scraper import SerpScraper
from ..services.company_enrichment import CompanyEnrichmentService
from ..services.email_pattern_miner import EmailPatternMiner
# ── New pipeline services (v2) ──────────────────────────────────────────────
from ..services.company_search_service import CompanySearchService
from ..services.team_page_miner_service import TeamPageMinerService
from ..services.tiered_email_verifier_service import (
    verify_email_tiered, Tier, new_catch_all_cache,
)
from ..services.pain_signal_miner_service import score_pain_signal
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
    """Persist a person dict as a Lead. Returns True if a new lead was created.

    SendGate enforcement:
      Tier.TIER_1_FOUND     → saved as Lead (outreach-ready)
      Tier.TIER_2_VERIFIED  → saved as Lead (outreach-ready)
      Tier.TIER_3_UNCERTAIN → rejected here; caller saves to DiscoveredDomain only
      Tier.INVALID / blank  → rejected
    """
    email = (person.get("email") or "").strip().lower()
    if not email:
        return False

    # ── SendGate: hard block on Tier 3 and INVALID ──────────────────────────────
    email_tier = person.get("email_confidence_tier", "")
    if email_tier == Tier.TIER_3_UNCERTAIN:
        logger.info(
            "SendGate: rejecting Tier-3 email %s (needs_review, not saved to leads)", email
        )
        return False
    if email_tier == Tier.INVALID:
        logger.debug("SendGate: rejecting INVALID email %s", email)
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
        # ── New v2 fields ──
        "email_confidence_tier": person.get("email_confidence_tier") or None,
        "intent_score": person.get("intent_score"),  # 0-100 from PainSignalMiner
        "pain_matched_phrases": person.get("pain_matched_phrases") or None,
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

        # Extract pain_keywords from the ICP stored on the job (may be None for
        # jobs started before this deploy).
        pain_keywords: list = []
        if hasattr(job, "icp_json") and job.icp_json:
            try:
                raw_icp = job.icp_json if isinstance(job.icp_json, dict) else json.loads(job.icp_json)
                pain_keywords = raw_icp.get("pain_keywords") or []
            except Exception:
                pass

        people = None
        pipeline = "serp_crawl"

        # --- Pipeline v2: CompanySearch → Jina → Gemini → PainSignal → TeamPage → EmailMiner → TieredSMTP ---
        result = _serp_business_leads_pipeline(
            job=job,
            max_results=max(30, max_results * 3),
            jina_api_key=jina_key,
            pain_keywords=pain_keywords,
            db=db,
        )
        if result:
            people, pipeline = result, "ddg_teampage_tiered_smtp"
        else:
            logger.warning("Business lead pipeline returned 0 leads -- falling through")
            people, pipeline = [], "ddg_teampage_tiered_smtp"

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
    jina_api_key,
    pain_keywords,
    db,
):
    """Discover real person leads with tiered-verified work emails.

    Flow:
    1) CompanySearchService (DuckDuckGo) → find company domains
    2) JinaScraper → read website text
    3) CompanyEnrichmentService (Gemini) → enrich company insight
    4) PainSignalMiner → score pain keyword matches (intent_score)
    5) TeamPageMinerService (Gemini) → extract people from team/about page
    6) EmailPatternMiner → mine on-site emails + generate pattern candidates
    7) TieredEmailVerifier → assign Tier 1/2/3/INVALID
    8) SendGate → Tier 3 → DiscoveredDomain only; Tier 1/2 → people list
    """
    # ── Step 1: Company discovery (DuckDuckGo) ────────────────────────────────
    company_searcher = CompanySearchService()

    # Build the set of domains already in the DB so DDG search excludes them.
    existing_companies = [
        c[0] for c in db.query(Lead.company)
        .filter(Lead.org_id == job.org_id, Lead.company.isnot(None))
        .all()
    ]
    existing_normalized = {_normalize_company_name(ec) for ec in existing_companies}
    existing_domains_set = {
        c[0] for c in db.query(Lead.enriched_data["company_domain"].astext)
        .filter(Lead.org_id == job.org_id)
        .all()
        if c[0]
    }

    domain_rows = company_searcher.search(
        keywords=job.keywords,
        existing_domains=existing_domains_set,
        max_results=100,
    )
    if not domain_rows:
        logger.warning("CompanySearchService returned 0 domains for keywords=%r", job.keywords)
        return []

    # Secondary filter: drop names already in DB (company_search handles domain dedup,
    # but company_name matching needs the normalized comparison we do here).
    filtered_rows = []
    for d in domain_rows:
        norm_name = _normalize_company_name(d.get("company_name", ""))
        norm_domain = _normalize_company_name(d.get("domain", ""))
        if (norm_name and norm_name in existing_normalized) or \
           (norm_domain and norm_domain in existing_normalized):
            logger.info("Skipping already-mined company: %s", d.get("domain"))
            continue
        filtered_rows.append(d)

    domain_rows = filtered_rows
    if not domain_rows:
        logger.warning("All found domains already exist in the DB. No new leads.")
        return []

    # ── Initialise shared services ────────────────────────────────────────────────
    jina = JinaScraper(api_key=jina_api_key)
    email_miner = EmailPatternMiner(jina_key=jina_api_key)
    team_miner = TeamPageMinerService()
    catch_all_cache = new_catch_all_cache()  # shared across the whole run

    enrichment = None
    gemini_key = (getattr(settings, "GEMINI_API_KEY", "") or "").strip()
    if gemini_key:
        try:
            enrichment = CompanyEnrichmentService(
                api_key=gemini_key,
                model=getattr(settings, "GEMINI_MODEL", "gemini-1.5-flash"),
            )
        except Exception as exc:
            logger.warning("Could not initialise CompanyEnrichmentService: %s", exc)

    people = []

    import concurrent.futures
    import threading

    people = []
    people_lock = threading.Lock()

    def process_domain(domain_row):
        with people_lock:
            if len(people) >= max_results:
                return

        domain = (domain_row.get("domain") or "").strip().lower()
        if not domain:
            return

        # ── Step 2: Scrape website text ──────────────────────────────────────────
        scraped = jina.scrape_company(domain)
        company_name = scraped.get("company_name") or domain_row.get("company_name") or domain
        company_description = scraped.get("company_description") or ""
        raw_content = scraped.get("raw_content") or ""

        # ── Step 3: AI company enrichment ───────────────────────────────────────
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

        # ── Step 4: Pain signal scoring (reuses raw_content — no extra HTTP call) ─
        pain_result = score_pain_signal(
            site_text=raw_content or company_description,
            pain_keywords=pain_keywords,
        )
        intent_score = pain_result.score
        pain_matched = pain_result.matched_phrases
        logger.info(
            "PainSignal: domain=%s intent_score=%d matched=%r",
            domain, intent_score, pain_matched,
        )

        # ── Step 5: Team page mining (replaces Apify LinkedIn scraping) ────────
        raw_people = team_miner.find_people_for_company(
            domain=domain,
            company_name=company_name,
            location=job.location or "",
        )

        # ── Step 6: Mine real emails from the company website ──────────────────
        mined = email_miner.mine(domain)
        email_pattern = mined.get("pattern")
        pattern_conf = mined.get("pattern_confidence", 0)
        real_emails_found = set(mined.get("real_emails", []))

        # Boost people list with anyone whose real email we scraped from the site.
        for real_email in real_emails_found:
            local = real_email.split("@")[0]
            if local in _GENERIC_LOCAL_PARTS:
                continue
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
                    "_was_found_on_site": True,  # flag for Tier 1 assignment
                })

        # ── Step 7 + 8: Tiered email verification + SendGate ──────────────────
        domain_people = []
        for person in raw_people:
            email = (person.get("email") or "").strip().lower()
            was_found_on_site = bool(person.pop("_was_found_on_site", False))

            # If no email yet, try to generate one from the discovered name pattern.
            if not email:
                candidates = email_miner.generate_candidates(
                    first_name=person.get("first_name") or "",
                    last_name=person.get("last_name") or "",
                    domain=domain,
                    pattern=email_pattern,
                )
                for candidate in candidates:
                    tier_result = verify_email_tiered(
                        email=candidate,
                        was_directly_found_on_site=False,
                        catch_all_cache=catch_all_cache,
                    )
                    if tier_result.tier in (Tier.TIER_1_FOUND, Tier.TIER_2_VERIFIED):
                        email = candidate
                        person["email"] = email
                        person["email_confidence_tier"] = tier_result.tier
                        break
                    elif tier_result.tier == Tier.TIER_3_UNCERTAIN:
                        # Save first uncertain candidate; keep looping in case a
                        # later pattern is verifiable.
                        if not email:
                            email = candidate
                            person["email"] = email
                            person["email_confidence_tier"] = tier_result.tier
                    # INVALID → try next candidate

            else:
                # We already have an email (site-found or previously resolved).
                tier_result = verify_email_tiered(
                    email=email,
                    was_directly_found_on_site=was_found_on_site,
                    catch_all_cache=catch_all_cache,
                )
                person["email_confidence_tier"] = tier_result.tier

            final_email = (person.get("email") or "").strip().lower()
            if not final_email or not _is_business_email(final_email):
                continue

            tier = person.get("email_confidence_tier", "")

            # SendGate pre-filter: INVALID never reaches the people list at all.
            if tier == Tier.INVALID:
                continue

            # Attach enrichment, pain signal, and company info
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
            person["intent_score"] = intent_score
            person["pain_matched_phrases"] = pain_matched if pain_matched else None
            person["source"] = "ddg+teampage+tiered_smtp"
            
            domain_people.append(person)

        # Merge safely into the global people list
        with people_lock:
            for person in domain_people:
                if len(people) >= max_results:
                    break
                
                final_email = person.get("email")
                # Dedup by email within this run
                existing_emails_in_run = {p.get("email", "").lower() for p in people}
                if final_email in existing_emails_in_run:
                    logger.debug("Skipping duplicate email in run: %s", final_email)
                    continue

                # Cap: max 2 leads per domain per campaign
                domain_count = sum(1 for p in people if p.get("company_domain") == domain)
                if domain_count >= 2:
                    logger.debug(
                        "Domain cap reached for %s (%d leads), skipping %s",
                        domain, domain_count, final_email,
                    )
                    continue

                people.append(person)

    # Run in parallel with ThreadPoolExecutor
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        futures = [executor.submit(process_domain, row) for row in domain_rows]
        for future in concurrent.futures.as_completed(futures):
            # Check length to exit early if we've found enough leads
            with people_lock:
                if len(people) >= max_results:
                    break

    return people

