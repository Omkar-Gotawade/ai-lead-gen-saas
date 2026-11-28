import enum
import re
import dns.resolver
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime
from ..models.lead_score import SendEligibility
from ..models.contact_email import EmailSource

class DomainStatus(str, enum.Enum):
    DOMAIN_EXISTS = "DOMAIN_EXISTS"
    DOMAIN_NOT_FOUND = "DOMAIN_NOT_FOUND"
    DNS_ERROR = "DNS_ERROR"
    UNKNOWN = "UNKNOWN"

class MXStatus(str, enum.Enum):
    MX_FOUND = "MX_FOUND"
    NO_MX = "NO_MX"
    MX_LOOKUP_ERROR = "MX_LOOKUP_ERROR"
    UNKNOWN = "UNKNOWN"

class VerificationStatus(str, enum.Enum):
    UNVERIFIED = "UNVERIFIED"
    VALID = "VALID"
    RISKY = "RISKY"
    INVALID = "INVALID"
    REJECTED = "REJECTED"

GENERIC_PREFIXES = frozenset({
    "info", "contact", "hello", "support", "admin", "sales", "marketing", 
    "careers", "jobs", "billing", "help", "office", "enquiries", "team", "press",
    "enquiry", "inquiry", "mail", "postmaster", "webmaster", "abuse"
})

DISPOSABLE_DOMAINS = frozenset({
    "mailinator.com", "10minutemail.com", "guerrillamail.com", "tempmail.com", "yopmail.com",
    "dropmail.me", "throwawaymail.com", "getnada.com", "maildrop.cc", "sharklasers.com"
})

class VerificationPipeline:
    """Sprint 3 Email Verification Pipeline."""
    
    def __init__(self, dns_timeout: int = 5):
        self.dns_timeout = dns_timeout

    def normalize_email(self, email: str) -> Optional[str]:
        if not email:
            return None
        normalized = email.strip().lower()
        if not normalized or "@" not in normalized:
            return None
        return normalized

    def validate_syntax(self, email: str) -> bool:
        if not email:
            return False
        pattern = r"^[\w\.-]+@[\w\.-]+\.\w+$"
        return bool(re.match(pattern, email))

    def check_domain(self, domain: str) -> DomainStatus:
        resolver = dns.resolver.Resolver()
        resolver.timeout = self.dns_timeout
        resolver.lifetime = self.dns_timeout
        try:
            resolver.resolve(domain, 'A')
            return DomainStatus.DOMAIN_EXISTS
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            pass
        except dns.exception.Timeout:
            return DomainStatus.DNS_ERROR
        except Exception:
            return DomainStatus.UNKNOWN

        try:
            resolver.resolve(domain, 'AAAA')
            return DomainStatus.DOMAIN_EXISTS
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            return DomainStatus.DOMAIN_NOT_FOUND
        except dns.exception.Timeout:
            return DomainStatus.DNS_ERROR
        except Exception:
            return DomainStatus.UNKNOWN

    def check_mx(self, domain: str) -> MXStatus:
        resolver = dns.resolver.Resolver()
        resolver.timeout = self.dns_timeout
        resolver.lifetime = self.dns_timeout
        try:
            answers = resolver.resolve(domain, 'MX')
            if len(answers) > 0:
                return MXStatus.MX_FOUND
            return MXStatus.NO_MX
        except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
            return MXStatus.NO_MX
        except Exception:
            return MXStatus.MX_LOOKUP_ERROR

    def evaluate_evidence(
        self, 
        email: str, 
        syntax_valid: bool, 
        domain_status: DomainStatus, 
        mx_status: MXStatus, 
        is_disposable: bool, 
        is_generic: bool, 
        source: str
    ) -> Tuple[int, List[str]]:
        reasons = []
        score = 0
        
        if not syntax_valid:
            reasons.append("INVALID_SYNTAX")
            return 0, reasons
        else:
            reasons.append("VALID_SYNTAX")
            
        if domain_status == DomainStatus.DOMAIN_EXISTS:
            reasons.append("DOMAIN_EXISTS")
            score += 20
        elif domain_status == DomainStatus.DOMAIN_NOT_FOUND:
            reasons.append("DOMAIN_DOES_NOT_EXIST")
            return 0, reasons
            
        if mx_status == MXStatus.MX_FOUND:
            reasons.append("MX_EXISTS")
            score += 30
        elif mx_status == MXStatus.NO_MX:
            reasons.append("NO_MX_RECORDS")
            return 0, reasons
            
        if is_disposable:
            reasons.append("DISPOSABLE_EMAIL_DOMAIN")
            return 0, reasons
        else:
            reasons.append("NON_DISPOSABLE")
            
        if is_generic:
            reasons.append("GENERIC_EMAIL")
            score -= 50  # Heavy penalty for generic
        else:
            reasons.append("NON_GENERIC")
            score += 10
            
        if source in [EmailSource.PUBLIC_PAGE.value, EmailSource.WEBSITE.value]:
            reasons.append("PUBLIC_WEBSITE_SOURCE")
            score += 40
        elif source == EmailSource.SEARCH_RESULT.value:
            reasons.append("SEARCH_RESULT_SOURCE")
            score += 30
        elif source == EmailSource.PATTERN_INFERENCE.value:
            reasons.append("PATTERN_MATCH")
            score += 10
        elif source == EmailSource.HUNTER.value:
            reasons.append("HUNTER_SOURCE")
            score += 15
            
        score = max(0, min(100, score))
        return score, reasons

    def determine_eligibility(self, score: int, reasons: List[str]) -> Tuple[SendEligibility, str, VerificationStatus]:
        if "INVALID_SYNTAX" in reasons or "DOMAIN_DOES_NOT_EXIST" in reasons or "NO_MX_RECORDS" in reasons:
            return SendEligibility.REJECTED, "Failed critical technical checks.", VerificationStatus.INVALID
            
        if "DISPOSABLE_EMAIL_DOMAIN" in reasons:
            return SendEligibility.REJECTED, "Disposable email domain.", VerificationStatus.REJECTED
            
        if "GENERIC_EMAIL" in reasons:
            return SendEligibility.REJECTED, "Generic/role-based email address.", VerificationStatus.REJECTED
            
        if score >= 90:
            return SendEligibility.SENDABLE, "High confidence verified lead.", VerificationStatus.VALID
        elif score >= 70:
            return SendEligibility.VERIFY_REQUIRED, "Moderate confidence, requires human review.", VerificationStatus.RISKY
        else:
            return SendEligibility.REJECTED, "Low confidence score.", VerificationStatus.INVALID

    def verify_email(self, email: str, source: str) -> Dict[str, Any]:
        normalized = self.normalize_email(email)
        if not normalized:
            return {
                "email": email, "normalized_email": None, "syntax_valid": False,
                "confidence_score": 0, "confidence_reasons": ["MALFORMED_EMAIL"],
                "send_eligibility": SendEligibility.REJECTED.value,
                "eligibility_reason": "Email is malformed or missing.",
                "verification_status": VerificationStatus.INVALID.value,
                "is_disposable": False, "is_generic": False
            }
            
        syntax_valid = self.validate_syntax(normalized)
        
        domain = normalized.split("@")[1] if "@" in normalized else ""
        is_generic = normalized.split("@")[0] in GENERIC_PREFIXES if "@" in normalized else False
        is_disposable = domain in DISPOSABLE_DOMAINS
        
        domain_status = self.check_domain(domain) if syntax_valid else DomainStatus.UNKNOWN
        mx_status = self.check_mx(domain) if domain_status == DomainStatus.DOMAIN_EXISTS else MXStatus.UNKNOWN
        
        score, reasons = self.evaluate_evidence(
            email=normalized,
            syntax_valid=syntax_valid,
            domain_status=domain_status,
            mx_status=mx_status,
            is_disposable=is_disposable,
            is_generic=is_generic,
            source=source
        )
        
        eligibility, eligibility_reason, verification_status = self.determine_eligibility(score, reasons)
        
        return {
            "email": email,
            "normalized_email": normalized,
            "syntax_valid": syntax_valid,
            "domain_status": domain_status.value,
            "mx_status": mx_status.value,
            "is_disposable": is_disposable,
            "is_generic": is_generic,
            "confidence_score": score,
            "confidence_reasons": reasons,
            "send_eligibility": eligibility.value,
            "eligibility_reason": eligibility_reason,
            "verification_status": verification_status.value
        }
