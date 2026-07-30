"""
CompanySearch
-------------
Minimal replacement for SerpScraper, scoped for MVP speed.

Uses DuckDuckGo's HTML results endpoint via plain `requests` -- no
Playwright/browser dependency to install and manage. This trades some
robustness (no JS-rendered results, more fragile if DDG changes markup)
for a much faster path to a working first version.

The self-maintained directory index and Bing fallback from the full v2
architecture are intentionally deferred -- add them once this simpler
version proves the concept and volume needs grow.

IMPORTANT: DuckDuckGo's terms discourage automated querying at scale.
This is fine for the low query volume a single client's first test
needs, but do not scale this up without re-checking their terms and
adding proper rate limiting / proxy rotation, per the earlier
discussion of the v2 crawler.
"""

import time
from dataclasses import dataclass
from typing import List, Set
from urllib.parse import urlparse, parse_qs, unquote

import requests
from bs4 import BeautifulSoup

SEARCH_URL = "https://lite.duckduckgo.com/lite/"
REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
}

EXCLUDED_DOMAIN_SUFFIXES = (".edu", ".gov")
EXCLUDED_DOMAINS = {
    "google.com", "facebook.com", "linkedin.com", "youtube.com",
    "wikipedia.org", "twitter.com", "x.com", "instagram.com",
    "amazon.com", "reddit.com", "forbes.com", "g2.com", "capterra.com",
    "softwareadvice.com",
}


@dataclass
class CompanyResult:
    domain: str
    result_url: str
    title: str


def _extract_domain(url: str) -> str:
    parsed = urlparse(url)
    return parsed.netloc.lower().replace("www.", "")


def _is_excluded(domain: str) -> bool:
    if domain in EXCLUDED_DOMAINS:
        return True
    return any(domain.endswith(suffix) for suffix in EXCLUDED_DOMAIN_SUFFIXES)


import random

def search_companies(
    query: str,
    existing_domains: Set[str],
    max_results: int = 20,
    request_delay_seconds: float = 2.0,
) -> List[CompanyResult]:
    """
    Runs a search query (with pagination) and returns filtered, deduped company results.
    """
    results = []
    seen_domains: Set[str] = set()
    
    # Initial request data
    post_data = {"q": query}

    while len(results) < max_results:
        # Add jitter to base delay to avoid thundering herd on concurrent Celery tasks
        time.sleep(request_delay_seconds + random.uniform(0.5, 2.0))

        # Retry loop for HTTP 202 (DuckDuckGo bot protection on concurrent requests)
        resp = None
        for attempt in range(4):
            try:
                resp = requests.post(
                    SEARCH_URL,
                    data=post_data,
                    headers=REQUEST_HEADERS,
                    timeout=10,
                )
                if resp.status_code == 202:
                    # 202 means DDG blocked the request (usually due to concurrency)
                    # Backoff and retry
                    time.sleep(2 ** attempt + random.uniform(1.0, 3.0))
                    continue
                else:
                    break
            except requests.RequestException:
                if attempt == 3:
                    break
                time.sleep(2 ** attempt + random.uniform(1.0, 3.0))

        if not resp or resp.status_code != 200:
            break

        soup = BeautifulSoup(resp.text, "html.parser")
        
        # Parse links
        page_added = False
        for result in soup.select("a.result-link"):
            href = result.get("href")
            title = result.get_text(strip=True)
            if not href:
                continue

            domain = _extract_domain(href)

            if not domain or domain in seen_domains:
                continue
            if domain in existing_domains:
                continue
            if _is_excluded(domain):
                continue

            seen_domains.add(domain)
            results.append(CompanyResult(domain=domain, result_url=href, title=title))
            page_added = True

            if len(results) >= max_results:
                break
                
        if len(results) >= max_results:
            break
            
        # Find pagination form for "Next Page >"
        next_form = None
        for f in soup.select("form"):
            for inp in f.select("input"):
                if inp.get("value") == "Next Page >":
                    next_form = f
                    break
            if next_form:
                break
                
        if not next_form:
            break  # No more pages
            
        # Prepare post_data for the next page
        post_data = {}
        for inp in next_form.select("input"):
            name = inp.get("name")
            value = inp.get("value", "")
            if name:
                post_data[name] = value

    return results


if __name__ == "__main__":
    # Parsing logic smoke test against a static sample of DDG's result markup
    # (no live network call in this environment).
    sample_html = """
    <div class="result">
      <a class="result-link" href="https://acme-saas.com/about">
        Acme SaaS - About Us
      </a>
    </div>
    <div class="result">
      <a class="result-link" href="https://stanford.edu/some-page">Stanford Page</a>
    </div>
    <div class="result">
      <a class="result-link" href="https://another-startup.io/">Another Startup</a>
    </div>
    """
    soup = BeautifulSoup(sample_html, "html.parser")
    for result in soup.select("a.result-link"):
        href = result.get("href")
        domain = _extract_domain(href)
        print(f"{href} -> domain={domain}, excluded={_is_excluded(domain)}")
