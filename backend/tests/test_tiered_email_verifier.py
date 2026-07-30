"""
Tests for TieredEmailVerifier — Task 8.

Covers:
1. TestCatchAllDetection  — catch-all probe logic and caching.
2. TestTierAssignment     — parametrised tier edge cases.
3. TestSendGateFiltering  — only Tier 1/2 pass the gate.

No live network calls are made. SMTP and DNS are fully mocked.
"""
from __future__ import annotations

import pytest
from unittest.mock import patch, MagicMock
import sys
import os

# Make sure the services package is importable when running from the backend dir.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services.tiered_email_verifier import (
    Tier,
    VerificationResult,
    DomainCatchAllCache,
    verify_email,
    check_catch_all,
    is_role_based,
    is_syntactically_valid,
    is_disposable,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_result(email: str, tier: Tier) -> VerificationResult:
    return VerificationResult(email=email, tier=tier, reason="test")


def sendgate_filter(
    results: list[VerificationResult],
) -> tuple[list[VerificationResult], list[VerificationResult]]:
    """Mirrors the SendGate logic in the worker.

    Returns:
        (outreach_ready, needs_review)
    """
    outreach_ready = [r for r in results if r.tier in (Tier.TIER_1_FOUND, Tier.TIER_2_VERIFIED)]
    needs_review = [r for r in results if r.tier == Tier.TIER_3_UNCERTAIN]
    return outreach_ready, needs_review


# ---------------------------------------------------------------------------
# 1. Catch-all detection
# ---------------------------------------------------------------------------

class TestCatchAllDetection:
    """Catch-all probe logic and cache behaviour."""

    def test_catch_all_returns_true_when_fake_address_accepted(self):
        """If the MX server accepts a random fake address, domain is catch-all."""
        cache = DomainCatchAllCache()
        with patch(
            "app.services.tiered_email_verifier._smtp_probe_with_retry",
            return_value=True,
        ):
            result = check_catch_all("example.com", "mail.example.com", "probe@verify.example.com", cache=cache)
        assert result is True

    def test_catch_all_returns_false_when_fake_address_rejected(self):
        """If the MX server rejects the fake address, domain is NOT catch-all."""
        cache = DomainCatchAllCache()
        with patch(
            "app.services.tiered_email_verifier._smtp_probe_with_retry",
            return_value=False,
        ):
            result = check_catch_all("example.com", "mail.example.com", "probe@verify.example.com", cache=cache)
        assert result is False

    def test_catch_all_result_is_cached(self):
        """Cache hit prevents a second SMTP probe for the same domain."""
        cache = DomainCatchAllCache()
        with patch(
            "app.services.tiered_email_verifier._smtp_probe_with_retry",
            return_value=True,
        ) as mock_probe:
            check_catch_all("cached.com", "mail.cached.com", "probe@verify.example.com", cache=cache)
            check_catch_all("cached.com", "mail.cached.com", "probe@verify.example.com", cache=cache)

        # Probe should only have been called once (the second call hits the cache).
        assert mock_probe.call_count == 1

    def test_cache_miss_for_different_domains(self):
        """Different domains each get their own SMTP probe."""
        cache = DomainCatchAllCache()
        with patch(
            "app.services.tiered_email_verifier._smtp_probe_with_retry",
            return_value=False,
        ) as mock_probe:
            check_catch_all("alpha.com", "mail.alpha.com", "probe@verify.example.com", cache=cache)
            check_catch_all("beta.com", "mail.beta.com", "probe@verify.example.com", cache=cache)

        assert mock_probe.call_count == 2


# ---------------------------------------------------------------------------
# 2. Tier assignment edge cases
# ---------------------------------------------------------------------------

class TestTierAssignment:
    """Parametrised tests for all tier paths in verify_email()."""

    @pytest.mark.parametrize("email,expected_tier,reason_fragment", [
        ("info@example.com",     Tier.INVALID, "role_based"),
        ("admin@example.com",    Tier.INVALID, "role_based"),
        ("not-an-email",         Tier.INVALID, "invalid_syntax"),
        ("john@mailinator.com",  Tier.INVALID, "disposable"),
    ])
    def test_pre_check_rejections(self, email, expected_tier, reason_fragment):
        """Syntax, role-based, and disposable checks all produce INVALID before any SMTP call."""
        result = verify_email(email, from_address="probe@verify.example.com")
        assert result.tier == expected_tier
        assert reason_fragment in result.reason

    def test_no_mx_record_produces_invalid(self):
        """A domain with no MX record → INVALID with reason no_mx_record."""
        with patch("app.services.tiered_email_verifier.get_mx_host", return_value=None):
            result = verify_email("jane@nomx-domain.com", from_address="probe@verify.example.com")
        assert result.tier == Tier.INVALID
        assert result.reason == "no_mx_record"

    def test_found_on_site_produces_tier1_without_smtp(self):
        """Directly-scraped emails get Tier 1 automatically — no SMTP call made."""
        with patch("app.services.tiered_email_verifier.get_mx_host", return_value="mail.example.com"), \
             patch("app.services.tiered_email_verifier._smtp_probe_with_retry") as mock_smtp:
            result = verify_email(
                "jane.doe@example.com",
                from_address="probe@verify.example.com",
                was_directly_found_on_site=True,
            )
        assert result.tier == Tier.TIER_1_FOUND
        mock_smtp.assert_not_called()

    def test_pattern_guessed_non_catch_all_smtp_confirmed_produces_tier2(self):
        """Pattern-guessed email, non-catch-all domain, SMTP confirms → Tier 2."""
        with patch("app.services.tiered_email_verifier.get_mx_host", return_value="mail.example.com"), \
             patch("app.services.tiered_email_verifier.check_catch_all", return_value=False), \
             patch("app.services.tiered_email_verifier._smtp_probe_with_retry", return_value=True):
            result = verify_email(
                "jane.doe@example.com",
                from_address="probe@verify.example.com",
                was_directly_found_on_site=False,
            )
        assert result.tier == Tier.TIER_2_VERIFIED
        assert result.is_catch_all is False

    def test_catch_all_domain_produces_tier3(self):
        """Pattern-guessed email on a catch-all domain → Tier 3 (never Tier 2)."""
        cache = DomainCatchAllCache()
        with patch("app.services.tiered_email_verifier.get_mx_host", return_value="mail.catchall.com"), \
             patch("app.services.tiered_email_verifier.check_catch_all", return_value=True):
            result = verify_email(
                "jane.doe@catchall.com",
                from_address="probe@verify.example.com",
                was_directly_found_on_site=False,
                catch_all_cache=cache,
            )
        assert result.tier == Tier.TIER_3_UNCERTAIN
        assert result.is_catch_all is True

    def test_smtp_inconclusive_produces_tier3(self):
        """Pattern-guessed, non-catch-all, but SMTP returns None → Tier 3."""
        with patch("app.services.tiered_email_verifier.get_mx_host", return_value="mail.example.com"), \
             patch("app.services.tiered_email_verifier.check_catch_all", return_value=False), \
             patch("app.services.tiered_email_verifier._smtp_probe_with_retry", return_value=None):
            result = verify_email(
                "jane.doe@example.com",
                from_address="probe@verify.example.com",
                was_directly_found_on_site=False,
            )
        assert result.tier == Tier.TIER_3_UNCERTAIN

    def test_smtp_rejected_produces_invalid(self):
        """SMTP returns False (hard reject) → INVALID."""
        with patch("app.services.tiered_email_verifier.get_mx_host", return_value="mail.example.com"), \
             patch("app.services.tiered_email_verifier.check_catch_all", return_value=False), \
             patch("app.services.tiered_email_verifier._smtp_probe_with_retry", return_value=False):
            result = verify_email(
                "ghost@example.com",
                from_address="probe@verify.example.com",
                was_directly_found_on_site=False,
            )
        assert result.tier == Tier.INVALID
        assert result.reason == "smtp_rejected"

    def test_catch_all_unknown_inconclusive_smtp_produces_tier3(self):
        """Catch-all check inconclusive AND SMTP inconclusive → Tier 3."""
        with patch("app.services.tiered_email_verifier.get_mx_host", return_value="mail.example.com"), \
             patch("app.services.tiered_email_verifier.check_catch_all", return_value=None), \
             patch("app.services.tiered_email_verifier._smtp_probe_with_retry", return_value=None):
            result = verify_email(
                "unknown@example.com",
                from_address="probe@verify.example.com",
                was_directly_found_on_site=False,
            )
        assert result.tier == Tier.TIER_3_UNCERTAIN


# ---------------------------------------------------------------------------
# 3. SendGate filtering
# ---------------------------------------------------------------------------

class TestSendGateFiltering:
    """Only Tier 1 and Tier 2 pass through. Tier 3 → needs_review. INVALID → dropped."""

    def test_tier1_and_tier2_pass(self):
        results = [
            _make_result("alice@example.com", Tier.TIER_1_FOUND),
            _make_result("bob@example.com",   Tier.TIER_2_VERIFIED),
        ]
        outreach_ready, needs_review = sendgate_filter(results)
        assert len(outreach_ready) == 2
        assert len(needs_review) == 0

    def test_tier3_goes_to_needs_review_not_outreach(self):
        results = [
            _make_result("uncertain@catchall.com", Tier.TIER_3_UNCERTAIN),
        ]
        outreach_ready, needs_review = sendgate_filter(results)
        assert len(outreach_ready) == 0
        assert len(needs_review) == 1
        assert needs_review[0].email == "uncertain@catchall.com"

    def test_invalid_is_excluded_from_both_lists(self):
        results = [
            _make_result("info@example.com", Tier.INVALID),
        ]
        outreach_ready, needs_review = sendgate_filter(results)
        assert len(outreach_ready) == 0
        assert len(needs_review) == 0

    def test_mixed_tiers_are_correctly_partitioned(self):
        results = [
            _make_result("t1@acme.com",      Tier.TIER_1_FOUND),
            _make_result("t2@acme.com",      Tier.TIER_2_VERIFIED),
            _make_result("t3@acme.com",      Tier.TIER_3_UNCERTAIN),
            _make_result("bad@acme.com",     Tier.INVALID),
        ]
        outreach_ready, needs_review = sendgate_filter(results)
        assert {r.email for r in outreach_ready} == {"t1@acme.com", "t2@acme.com"}
        assert {r.email for r in needs_review} == {"t3@acme.com"}

    def test_tier3_never_appears_in_outreach_ready(self):
        """Explicit: no Tier 3 email may ever be in the outreach-ready list."""
        results = [
            _make_result(f"lead{i}@catchall.com", Tier.TIER_3_UNCERTAIN)
            for i in range(10)
        ]
        outreach_ready, _ = sendgate_filter(results)
        assert outreach_ready == []
