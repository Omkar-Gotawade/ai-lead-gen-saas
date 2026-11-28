import os
import logging
from sqlalchemy.orm import Session
from datetime import datetime

from app.celery_app import celery_app
from app.database import SessionLocal
from app.models.lead import Lead
from app.models.contact_email import ContactEmail, EmailSource
from app.services.verification_pipeline import VerificationPipeline, SendEligibility
from app.services.hunter_service import HunterService

logger = logging.getLogger(__name__)

@celery_app.task(name="verify_lead", bind=True, max_retries=3)
def verify_lead_task(self, lead_id: str) -> dict:
    """Run Sprint 3 Verification Pipeline on a specific lead."""
    db: Session = SessionLocal()
    try:
        pipeline = VerificationPipeline()
        lead = db.query(Lead).filter(Lead.id == lead_id).first()
        
        if not lead:
            return {"status": "error", "message": "Lead not found"}

        emails = db.query(ContactEmail).filter(ContactEmail.contact_id == lead.id).all()
        
        has_sendable_email = False
        best_email_result = None
        best_score = -1
        best_ce = None

        # Verify all existing discovered emails
        for ce in emails:
            result = pipeline.verify_email(ce.email, ce.source)
            ce.normalized_email = result["normalized_email"]
            ce.syntax_valid = result["syntax_valid"]
            ce.domain_exists = result["domain_status"] == "DOMAIN_EXISTS"
            ce.mx_exists = result["mx_status"] == "MX_FOUND"
            ce.is_disposable = result["is_disposable"]
            ce.is_generic = result["is_generic"]
            ce.verification_status = result["verification_status"]
            ce.verification_reason = result["eligibility_reason"]
            ce.confidence = str(result["confidence_score"])
            ce.verified_at = datetime.utcnow()
            
            if result["send_eligibility"] == SendEligibility.SENDABLE.value:
                has_sendable_email = True
            
            if result["confidence_score"] > best_score:
                best_score = result["confidence_score"]
                best_email_result = result
                best_ce = ce

        # Hunter Fallback
        hunter_api_key = os.environ.get("HUNTER_API_KEY")
        if not has_sendable_email and hunter_api_key and lead.first_name and lead.last_name:
            company_obj = lead.company_relation
            target_domain = None
            if company_obj and company_obj.domain:
                target_domain = company_obj.domain
            elif lead.email and "@" in lead.email:
                target_domain = lead.email.split("@")[1]
                
            if target_domain:
                hunter = HunterService(api_key=hunter_api_key)
                hunter_email = hunter.email_finder(
                    domain=target_domain,
                    first_name=lead.first_name,
                    last_name=lead.last_name
                )
                
                if hunter_email:
                    # Verify hunter email
                    result = pipeline.verify_email(hunter_email, EmailSource.HUNTER.value)
                    
                    new_ce = ContactEmail(
                        contact_id=lead.id,
                        email=hunter_email,
                        source=EmailSource.HUNTER.value,
                        normalized_email=result["normalized_email"],
                        syntax_valid=result["syntax_valid"],
                        domain_exists=result["domain_status"] == "DOMAIN_EXISTS",
                        mx_exists=result["mx_status"] == "MX_FOUND",
                        is_disposable=result["is_disposable"],
                        is_generic=result["is_generic"],
                        verification_status=result["verification_status"],
                        verification_reason=result["eligibility_reason"],
                        confidence=str(result["confidence_score"]),
                        hunter_used=True,
                        hunter_credit_used=True,
                        hunter_checked_at=datetime.utcnow(),
                        verified_at=datetime.utcnow()
                    )
                    db.add(new_ce)
                    db.flush()
                    
                    if result["confidence_score"] > best_score:
                        best_score = result["confidence_score"]
                        best_email_result = result
                        best_ce = new_ce
                        
        # Update Lead stats with best email
        if best_email_result and best_ce:
            lead.email = best_ce.normalized_email or best_ce.email
            lead.email_confidence = best_email_result["confidence_score"]
            lead.confidence_reasons = best_email_result["confidence_reasons"]
            lead.send_eligibility = best_email_result["send_eligibility"]
            lead.eligibility_reason = best_email_result["eligibility_reason"]
            lead.last_verified_at = datetime.utcnow()
            
        db.commit()
        return {
            "status": "success", 
            "lead_id": str(lead_id), 
            "eligibility": lead.send_eligibility if lead else None,
            "score": lead.email_confidence if lead else None
        }
    except Exception as exc:
        db.rollback()
        logger.error(f"Verification failed for lead {lead_id}: {exc}")
        raise self.retry(exc=exc)
    finally:
        db.close()

@celery_app.task(name="bulk_verify_leads")
def bulk_verify_leads_task(lead_ids: list[str]) -> dict:
    """Queue verification for multiple leads."""
    results = []
    for lid in lead_ids:
        verify_lead_task.delay(lid)
        results.append(lid)
    return {"queued": len(results)}
