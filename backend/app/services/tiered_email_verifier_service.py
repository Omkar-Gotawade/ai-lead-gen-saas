"""
TieredEmailVerifierService
---------------------------
Adapter exposing tiered_email_verifier.py to the Celery worker.

Key additions over the raw module:
  - Reads SMTP_VERIFY_FROM_ADDRESS from settings.
  - Exports the Tier enum and VerificationResult so the worker can branch
    on them without importing the underlying module directly.
  - Provides a module-level DomainCatchAllCache that should be shared
    across all verify_email() calls within a single pipeline run.

Usage in worker:
    from ..services.tiered_email_verifier_service import (
        verify_email_tiered, Tier, new_catch_all_cache,
    )

    cache = new_catch_all_cache()
    result = verify_email_tiered(
        email="jane.doe@acme.com",
        was_directly_found_on_site=False,
        catch_all_cache=cache,
    )
    if result.tier == Tier.TIER_3_UNCERTAIN:
        # save to discovered_domains only, never to leads
        ...
"""
from __future__ import annotations

import logging
from typing import Optional

from .tiered_email_verifier import (
    verify_email,
    Tier,
    VerificationResult,
    DomainCatchAllCache,
)
from ..config import settings

logger = logging.getLogger(__name__)


def _get_from_address() -> str:
    """Read SMTP_VERIFY_FROM_ADDRESS from settings.

    Returns empty string if not configured — callers should skip SMTP
    probing when the address is blank.
    """
    addr = (getattr(settings, "SMTP_VERIFY_FROM_ADDRESS", "") or "").strip()
    if not addr:
        logger.warning(
            "SMTP_VERIFY_FROM_ADDRESS is not set. "
            "SMTP verification will be skipped; only Tier 1 (site-found) "
            "emails will be confirmed."
        )
    return addr


def new_catch_all_cache() -> DomainCatchAllCache:
    """Create a fresh per-run catch-all cache."""
    return DomainCatchAllCache()


def verify_email_tiered(
    email: str,
    was_directly_found_on_site: bool = False,
    catch_all_cache: Optional[DomainCatchAllCache] = None,
) -> VerificationResult:
    """Run an email through the full tier pipeline.

    When SMTP_VERIFY_FROM_ADDRESS is not configured, pattern-guessed emails
    cannot be SMTP-probed and will always fall to TIER_3_UNCERTAIN or INVALID
    (based on syntax / role / MX alone). Site-found emails still get TIER_1.

    Args:
        email:                     Candidate email address.
        was_directly_found_on_site: True → Tier 1 automatically, no SMTP probe.
        catch_all_cache:           Shared cache for this pipeline run.

    Returns:
        VerificationResult with .tier, .reason, .mx_host, .is_catch_all.
    """
    from_address = _get_from_address()

    # If we have no from_address and this is NOT a site-found email, we
    # cannot SMTP-probe. Treat as TIER_3_UNCERTAIN so the lead is saved
    # for review rather than discarded.
    if not from_address and not was_directly_found_on_site:
        # Still run syntax / role / MX checks via verify_email with a dummy
        # from_address — the probe itself will fail gracefully at SMTP level
        # and return TIER_3_UNCERTAIN. This is intentional.
        from_address = "noprobe@localhost"

    return verify_email(
        email=email,
        from_address=from_address,
        was_directly_found_on_site=was_directly_found_on_site,
        catch_all_cache=catch_all_cache,
    )


# Re-export Tier and VerificationResult so callers have one import point.
__all__ = [
    "verify_email_tiered",
    "Tier",
    "VerificationResult",
    "DomainCatchAllCache",
    "new_catch_all_cache",
]
