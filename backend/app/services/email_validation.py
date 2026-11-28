"""Email validation service."""
import re
import dns.resolver
from typing import Tuple, Dict, Any

# A predefined list of generic email prefixes (configurable later)
GENERIC_PREFIXES = {
    "info", "contact", "hello", "support", "admin", "sales",
    "marketing", "careers", "jobs", "billing", "help", "office"
}

# A simple predefined list of disposable domains (for demonstration)
DISPOSABLE_DOMAINS = {
    "mailinator.com", "10minutemail.com", "guerrillamail.com", "tempmail.com", "yopmail.com"
}

def is_valid_syntax(email: str) -> bool:
    """Check if the email has valid syntax."""
    if not email or "@" not in email:
        return False
    # Simple regex for email validation
    pattern = r"^[\w\.-]+@[\w\.-]+\.\w+$"
    return bool(re.match(pattern, email.lower()))

def is_generic_email(email: str) -> bool:
    """Check if the email belongs to a generic/role-based mailbox."""
    if not is_valid_syntax(email):
        return False
    local_part = email.lower().split("@")[0]
    return local_part in GENERIC_PREFIXES

def is_disposable_domain(domain: str) -> bool:
    """Check if the domain is a known disposable email provider."""
    return domain.lower() in DISPOSABLE_DOMAINS

def check_domain_exists(domain: str) -> bool:
    """Check if the domain exists by querying its A or AAAA records."""
    try:
        answers = dns.resolver.resolve(domain, 'A')
        return True
    except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.exception.Timeout, Exception):
        pass
    try:
        answers = dns.resolver.resolve(domain, 'AAAA')
        return True
    except Exception:
        pass
    return False

def check_mx_records(domain: str) -> bool:
    """Check if the domain has MX records."""
    try:
        answers = dns.resolver.resolve(domain, 'MX')
        return len(answers) > 0
    except Exception:
        return False

def validate_email_address(email: str) -> Dict[str, Any]:
    """
    Perform all validation checks on an email address.
    Does NOT do SMTP mailbox probing.
    """
    email = email.lower().strip()
    
    result = {
        "email": email,
        "is_valid_syntax": False,
        "is_generic": False,
        "is_disposable": False,
        "domain_exists": False,
        "mx_exists": False,
        "domain": ""
    }
    
    if not is_valid_syntax(email):
        return result
        
    result["is_valid_syntax"] = True
    result["is_generic"] = is_generic_email(email)
    
    domain = email.split("@")[1]
    result["domain"] = domain
    
    result["is_disposable"] = is_disposable_domain(domain)
    result["domain_exists"] = check_domain_exists(domain)
    
    if result["domain_exists"]:
        result["mx_exists"] = check_mx_records(domain)
        
    return result
