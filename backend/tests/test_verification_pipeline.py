import pytest
from app.services.verification_pipeline import VerificationPipeline, DomainStatus, MXStatus, SendEligibility, VerificationStatus
from app.models.contact_email import EmailSource

def test_normalization():
    pipeline = VerificationPipeline()
    assert pipeline.normalize_email(" Rahul@Example.COM ") == "rahul@example.com"
    assert pipeline.normalize_email("invalid") is None
    assert pipeline.normalize_email("") is None

def test_syntax_validation():
    pipeline = VerificationPipeline()
    assert pipeline.validate_syntax("rahul@example.com") is True
    assert pipeline.validate_syntax("rahul.sharma@example.com") is True
    assert pipeline.validate_syntax("rahul@") is False
    assert pipeline.validate_syntax("@example.com") is False
    assert pipeline.validate_syntax("rahul example.com") is False

def test_generic_email():
    pipeline = VerificationPipeline()
    result = pipeline.verify_email("info@example.com", EmailSource.WEBSITE.value)
    assert result["is_generic"] is True
    assert "GENERIC_EMAIL" in result["confidence_reasons"]

def test_disposable_email():
    pipeline = VerificationPipeline()
    result = pipeline.verify_email("user@mailinator.com", EmailSource.WEBSITE.value)
    assert result["is_disposable"] is True
    assert result["send_eligibility"] == SendEligibility.REJECTED.value
    assert "DISPOSABLE_EMAIL_DOMAIN" in result["confidence_reasons"]

def test_eligibility_confidence():
    pipeline = VerificationPipeline()
    # High confidence valid
    # To mock domain and mx check, we can just call evaluate_evidence
    score, reasons = pipeline.evaluate_evidence(
        email="ceo@stripe.com",
        syntax_valid=True,
        domain_status=DomainStatus.DOMAIN_EXISTS,
        mx_status=MXStatus.MX_FOUND,
        is_disposable=False,
        is_generic=False,
        source=EmailSource.PUBLIC_PAGE.value
    )
    eligibility, reason, status = pipeline.determine_eligibility(score, reasons)
    
    # 20 (domain) + 30 (mx) + 10 (non-generic) + 40 (public) = 100
    assert score == 100
    assert eligibility == SendEligibility.SENDABLE

    # Medium confidence pattern inferred
    score, reasons = pipeline.evaluate_evidence(
        email="ceo@stripe.com",
        syntax_valid=True,
        domain_status=DomainStatus.DOMAIN_EXISTS,
        mx_status=MXStatus.MX_FOUND,
        is_disposable=False,
        is_generic=False,
        source=EmailSource.PATTERN_INFERENCE.value
    )
    eligibility, reason, status = pipeline.determine_eligibility(score, reasons)
    # 20 + 30 + 10 + 10 (pattern) = 70
    assert score == 70
    assert eligibility == SendEligibility.VERIFY_REQUIRED

    # Invalid domain
    score, reasons = pipeline.evaluate_evidence(
        email="ceo@nonexistentdomain123.com",
        syntax_valid=True,
        domain_status=DomainStatus.DOMAIN_NOT_FOUND,
        mx_status=MXStatus.UNKNOWN,
        is_disposable=False,
        is_generic=False,
        source=EmailSource.PUBLIC_PAGE.value
    )
    eligibility, reason, status = pipeline.determine_eligibility(score, reasons)
    assert score == 0
    assert eligibility == SendEligibility.REJECTED

def test_full_pipeline_invalid():
    pipeline = VerificationPipeline()
    result = pipeline.verify_email("invalid@@email.com", EmailSource.WEBSITE.value)
    assert result["syntax_valid"] is False
    assert result["send_eligibility"] == SendEligibility.REJECTED.value

