"""Lead Confidence Scoring Engine."""
from typing import Dict, Any, Optional
from ..models.contact_email import EmailSource
from ..models.lead_score import SendEligibility

SENDABLE_THRESHOLD = 90
VERIFY_THRESHOLD = 70

def calculate_lead_score(
    contact: Any, 
    email_data: Dict[str, Any],
    email_source: str,
    allow_generic: bool = False
) -> Dict[str, Any]:
    """
    Calculate confidence score based on contact details and email validation results.
    Do NOT use an LLM for this.
    Returns a dictionary with score details and send eligibility.
    """
    person_score = 0
    
    # Person identified
    if contact.first_name and contact.last_name:
        person_score += 40
    elif contact.first_name or contact.last_name:
        person_score += 20
        
    if contact.job_title:
        person_score += 30
        
    if contact.linkedin_url:
        person_score += 30
        
    person_confidence = min(100, person_score)
    
    # Email score
    email_score = 100
    
    if not email_data.get("is_valid_syntax"):
        email_score = 0
    else:
        # Penalties
        if email_data.get("is_generic") and not allow_generic:
            email_score -= 100
            
        if email_data.get("is_disposable"):
            email_score -= 100
            
        if not email_data.get("domain_exists"):
            email_score -= 50
            
        if not email_data.get("mx_exists"):
            email_score -= 50
            
        # Source based adjustments
        if email_source == EmailSource.PATTERN_INFERENCE.value:
            email_score -= 20
        elif email_source == EmailSource.PUBLIC_PAGE.value or email_source == EmailSource.WEBSITE.value:
            email_score += 10
        elif email_source == EmailSource.HUNTER.value:
            email_score -= 10
            
    email_confidence = max(0, min(100, email_score))
    
    # Overall confidence is a weighted average
    overall_confidence = int((person_confidence * 0.4) + (email_confidence * 0.6))
    
    # Determine eligibility
    eligibility = SendEligibility.REJECTED.value
    reason = "Low confidence or invalid email."
    
    if email_confidence == 0:
        eligibility = SendEligibility.REJECTED.value
        reason = "Email is invalid, generic, or disposable."
    elif overall_confidence >= SENDABLE_THRESHOLD:
        eligibility = SendEligibility.SENDABLE.value
        reason = "High confidence lead."
    elif overall_confidence >= VERIFY_THRESHOLD:
        eligibility = SendEligibility.VERIFY_REQUIRED.value
        reason = "Moderate confidence. Verification required."
    else:
        eligibility = SendEligibility.REJECTED.value
        reason = "Score below threshold."
        
    return {
        "person_confidence": person_confidence,
        "email_confidence": email_confidence,
        "overall_confidence": overall_confidence,
        "send_eligibility": eligibility,
        "reason": reason
    }
