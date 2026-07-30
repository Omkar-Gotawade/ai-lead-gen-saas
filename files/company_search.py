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

SEARCH_URL = "https://html.duckduckgo.com/html/"
REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; ProsarioBot/1.0; +https://prosario.example/bot)"
}

EXCLUDED_DOMAIN_SUFFIXES = (".edu", ".gov")
EXCLUDED_DOMAINS = {
    "google.com", "facebook.com", "linkedin.com", "youtube.com",
    "wikipedia.org", "twitter.com", "x.com", "instagram.com",
    "amazon.com", "reddit.com",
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


def _unwrap_ddg_redirect(href: str) -> str:
    """
    DuckDuckGo HTML result links are sometimes wrapped in a redirect
    (/l/?uddg=<encoded_url>). Unwrap to the real target URL.
    """
    if href.startswith("/l/"):
        parsed = urlparse(href)
        qs = parse_qs(parsed.query)
        if "uddg" in qs:
            return unquote(qs["uddg"][0])
    return href


def search_companies(
    query: str,
    existing_domains: Set[str],
    max_results: int = 20,
    request_delay_seconds: float = 2.0,
) -> List[CompanyResult]:
    """
    Runs a single search query and returns filtered, deduped company results.

    Args:
        query: a search strategy string from AiStrategyService,
            e.g. '"VP Sales" SaaS fintech -jobs'.
        existing_domains: set of domains you already have leads for --
            these get filtered out (mirrors the original SerpScraper's
            DB dedup behavior).
        max_results: cap on returned results for this query.
        request_delay_seconds: pause before the request, as light
            self-throttling for a single-query call. If you're issuing
            many queries in a loop, keep this delay between each call.
    """
    time.sleep(request_delay_seconds)

    try:
        resp = requests.post(
            SEARCH_URL,
            data={"q": query},
            headers=REQUEST_HEADERS,
            timeout=10,
        )
    except requests.RequestException:
        return []

    if resp.status_code != 200:
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    results = []
    seen_domains: Set[str] = set()

    for result in soup.select(".result__a"):
        href = result.get("href")
        title = result.get_text(strip=True)
        if not href:
            continue

        real_url = _unwrap_ddg_redirect(href)
        domain = _extract_domain(real_url)

        if not domain or domain in seen_domains:
            continue
        if domain in existing_domains:
            continue
        if _is_excluded(domain):
            continue

        seen_domains.add(domain)
        results.append(CompanyResult(domain=domain, result_url=real_url, title=title))

        if len(results) >= max_results:
            break

    return results


if __name__ == "__main__":
    # Parsing logic smoke test against a static sample of DDG's result markup
    # (no live network call in this environment).
    sample_html = """
    <div class="result">
      <a class="result__a" href="/l/?uddg=https%3A%2F%2Facme-saas.com%2Fabout">
        Acme SaaS - About Us
      </a>
    </div>
    <div class="result">
      <a class="result__a" href="https://stanford.edu/some-page">Stanford Page</a>
    </div>
    <div class="result">
      <a class="result__a" href="https://another-startup.io/">Another Startup</a>
    </div>
    """
    soup = BeautifulSoup(sample_html, "html.parser")
    for result in soup.select(".result__a"):
        href = result.get("href")
        real_url = _unwrap_ddg_redirect(href)
        domain = _extract_domain(real_url)
        print(f"{href} -> {real_url} -> domain={domain}, excluded={_is_excluded(domain)}")
