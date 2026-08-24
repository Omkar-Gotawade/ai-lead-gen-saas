"""Quick test: Hunter email verification pipeline.

Tests:
  1. Hunter verify_email on known good / bad addresses
  2. Hunter domain_search on a real company
  3. Full _find_dm_with_email pipeline on a test domain
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.hunter_service import HunterService
from app.services.icypeas_service import IcypeasService
from app.config import settings

HUNTER_KEY  = settings.HUNTER_API_KEY.strip()
ICYPEAS_KEY = settings.ICYPEAS_API_KEY.strip()

# ── Colours ────────────────────────────────────────────────────────────────────
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
RESET  = "\033[0m"
BOLD   = "\033[1m"

def ok(msg):   print(f"  {GREEN}[OK]{RESET}    {msg}")
def fail(msg):  print(f"  {RED}[FAIL]{RESET}  {msg}")
def warn(msg):  print(f"  {YELLOW}[WARN]{RESET}  {msg}")
def hdr(msg):   print(f"\n{BOLD}{CYAN}{msg}{RESET}")

# ── 1. Verify known deliverable email ─────────────────────────────────────────
hdr("TEST 1 — Hunter verify_email (known deliverable)")
if not HUNTER_KEY:
    warn("HUNTER_API_KEY not set — skipping")
else:
    svc = HunterService(api_key=HUNTER_KEY)

    # Use a public company email that should always verify as deliverable
    test_cases = [
        ("tim@apple.com",               "deliverable"),   # apple.com catch-all but should come back
        ("support@hunter.io",           "deliverable"),   # hunter's own domain
        ("noone_xyz_fake@hunter.io",    "undeliverable"), # definitely fake
    ]

    for email, expected_class in test_cases:
        v = svc.verify_email(email)
        result      = v.get("result", "unknown")
        deliverable = v.get("is_deliverable", False)
        score       = v.get("score", 0)
        catch_all   = v.get("catch_all", False)
        msg = (
            f"{email:<40}  result={result:<15} "
            f"deliverable={str(deliverable):<6}  score={score:<4}  catch_all={catch_all}"
        )
        if result in ("deliverable", "risky") or catch_all:
            ok(msg)
        elif result == "undeliverable":
            ok(msg) if expected_class == "undeliverable" else fail(msg)
        else:
            warn(msg)

# ── 2. Domain search — real company ───────────────────────────────────────────
hdr("TEST 2 — Hunter domain_search (stripe.com)")
if not HUNTER_KEY:
    warn("HUNTER_API_KEY not set — skipping")
else:
    svc = HunterService(api_key=HUNTER_KEY)
    people = svc.domain_search("stripe.com", company="Stripe", limit=5)
    if not people:
        fail("No people returned from domain search")
    else:
        ok(f"Found {len(people)} people:")
        for p in people:
            print(f"       {p['first_name']:<12} {p['last_name']:<15}  "
                  f"{p['email']:<35}  title={p.get('title','')[:30]}")

# ── 3. Full pipeline: _find_dm_with_email ─────────────────────────────────────
hdr("TEST 3 — Full pipeline: _find_dm_with_email on stripe.com")
if not HUNTER_KEY:
    warn("HUNTER_API_KEY not set — skipping")
else:
    from app.workers.keyword_search_worker import _find_dm_with_email
    from app.services.apify_linkedin_service import ApifyLinkedInService

    apify_token = settings.APIFY_API_TOKEN.strip()
    linkedin_svc = ApifyLinkedInService(api_token=apify_token) if apify_token else None
    icypeas_svc  = IcypeasService(api_key=ICYPEAS_KEY) if ICYPEAS_KEY else None

    company = {
        "domain":       "stripe.com",
        "company_name": "Stripe",
    }
    dm = _find_dm_with_email(company, svc, icypeas_svc, linkedin_svc)
    if dm:
        ok(f"Decision maker found!")
        print(f"       Name:         {dm['name']}")
        print(f"       Title:        {dm.get('title','(none)')}")
        print(f"       Email:        {dm['email']}")
        print(f"       Source:       {dm.get('email_source','?')}")
        print(f"       Status:       {dm.get('email_status','?')}")
        print(f"       Deliverable:  {dm.get('is_deliverable','?')}")
        print(f"       Hunter score: {dm.get('hunter_score','?')}")
        print(f"       Catch-all:    {dm.get('catch_all','?')}")
        print(f"       LinkedIn:     {dm.get('linkedin','(none)')}")
    else:
        fail("No decision maker found for stripe.com — check API credits")

# ── 4. Verify a domain that is likely to have no results ──────────────────────
hdr("TEST 4 — _find_dm_with_email on a small local business (should gracefully return None)")
if not HUNTER_KEY:
    warn("HUNTER_API_KEY not set — skipping")
else:
    from app.workers.keyword_search_worker import _find_dm_with_email
    company2 = {
        "domain":       "xyzunknownlocal12345.com",
        "company_name": "XYZ Unknown Local",
    }
    dm2 = _find_dm_with_email(company2, svc, None, None)
    if dm2 is None:
        ok("Correctly returned None for unknown domain (no crash)")
    else:
        warn(f"Unexpectedly found: {dm2}")

print(f"\n{BOLD}Done.{RESET}")
