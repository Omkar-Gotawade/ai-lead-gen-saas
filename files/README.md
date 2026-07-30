# Prosario Discovery MVP Modules

Four modules, scoped to what gets you to a real client test fastest, per
the priority order we agreed on. Each maps to a service in your existing
architecture:

| File | Replaces | Notes |
|---|---|---|
| `tiered_email_verifier.py` | `SmtpValidator` | Build this fully -- it's what protects the client's domain. |
| `team_page_miner.py` | `ApifyLinkedInService` | Needs your LLM client wired in (see below). Lower coverage than LinkedIn scraping, but no ToS risk. |
| `pain_signal_miner.py` | (new -- one signal from the Intent Signal Miner) | Reuses text you already scrape for `CompanyEnrichmentService`. Near-zero extra cost. |
| `company_search.py` | `SerpScraper` | DuckDuckGo HTML endpoint via `requests`, no Playwright needed for MVP. |

## Install

```bash
pip install -r requirements.txt
```

## Wiring notes

**`team_page_miner.py`** needs an `llm_extract_people` function passed in --
wire it to whatever Gemini/Claude client you already use in
`CompanyEnrichmentService`. Example:

```python
import json
from team_page_miner import mine_team_page

def llm_extract_people(prompt: str) -> list[dict]:
    response = your_existing_gemini_client.generate(prompt)
    return json.loads(response.text)

people = mine_team_page("https://acme.com", llm_extract_people)
```

**`tiered_email_verifier.py`** needs a `from_address` on your dedicated
verification domain/IP -- do not reuse your actual sending domain for
verification probes.

```python
from tiered_email_verifier import verify_email, DomainCatchAllCache

cache = DomainCatchAllCache()  # reuse this across a whole discovery run
result = verify_email(
    "jane.doe@acme.com",
    from_address="verify@your-verification-domain.com",
    was_directly_found_on_site=False,
    catch_all_cache=cache,
)
print(result.tier, result.reason)
```

Only send outreach to `Tier.TIER_1_FOUND` and `Tier.TIER_2_VERIFIED`.
Store `Tier.TIER_3_UNCERTAIN` for later review -- don't auto-send to it.

**`pain_signal_miner.py`** takes the pain-keyword list your
`AiStrategyService` LLM call should already be generating alongside the
ICP (add that field to its prompt if it's not there yet), plus the site
text you already have from crawling.

**`company_search.py`** is intentionally the simplest piece. It will be
less robust than a full Playwright-based crawler against JS-heavy sites
or at high query volume -- that's the deliberate MVP tradeoff. Revisit
if/when the client test shows you need more volume or coverage than DDG
HTML search reliably gives you.

## What's deliberately NOT in this MVP

- Job-posting / tech-stack / funding-news intent signals (v2, once you
  know pain-language alone is or isn't enough signal for the client)
- Self-maintained directory index for company discovery (v2, once query
  volume needs grow past what live search covers)
- GitHub/X cross-referencing for employee discovery (v2)
- Full weighted multi-signal Intent Score (ship ICP Fit + this one pain
  signal first, add weighting once you have real data on which leads
  the client actually engages with)

## Suggested next step

Wire these four into your existing Celery task chain in place of the
paid-API calls, run one canary company end-to-end, then move to the
production-testing sequence (seed inboxes, webhook validation, canary
batch) we outlined earlier before pointing this at the client's real
lead list.
