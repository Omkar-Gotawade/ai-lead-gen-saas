"""
TeamPageMiner
-------------
Drop-in replacement for ApifyLinkedInService for the MVP.

Instead of scraping LinkedIn search results (ToS risk, ban risk), this
scrapes the company's own published Team/About/Leadership pages -- public,
first-party data the company chose to publish -- and hands the cleaned
text to your existing LLM call to extract structured people records.

Lower coverage than LinkedIn scraping, but sustainable and low-risk,
which is the right tradeoff for a first client test.

Wire `llm_extract_people` up to whatever Gemini/Claude client you're
already using elsewhere in the pipeline -- it's left as a pluggable
function here so this module has no hard dependency on a specific SDK.
"""

import re
import time
from dataclasses import dataclass
from typing import Callable, List, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

CANDIDATE_PATHS = [
    "/team", "/our-team", "/about", "/about-us", "/leadership",
    "/company/team", "/people", "/who-we-are", "/meet-the-team",
]

REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; ProsarioBot/1.0; +https://prosario.example/bot)"
}

EXTRACTION_PROMPT_TEMPLATE = """You are extracting employee information from a company's team/about page.

Below is the raw text content of the page. Identify every person listed with
their name and job title/role, if present. Ignore navigation text, footer
boilerplate, and anything that isn't a specific named person.

Return ONLY a JSON array, nothing else, in this exact format:
[{{"name": "Jane Doe", "role": "VP of Sales"}}, ...]

If no people are clearly identifiable, return an empty array: []

PAGE TEXT:
{page_text}
"""


@dataclass
class Person:
    name: str
    role: Optional[str]
    source_url: str


def _fetch(url: str, timeout: int = 10) -> Optional[str]:
    try:
        resp = requests.get(url, headers=REQUEST_HEADERS, timeout=timeout)
        if resp.status_code == 200:
            return resp.text
        return None
    except requests.RequestException:
        return None


def _extract_readable_text(html: str, max_chars: int = 6000) -> str:
    """
    Strips scripts/styles/nav/footer and returns the main readable text,
    truncated so it stays cheap to feed into the LLM extraction prompt.
    """
    soup = BeautifulSoup(html, "html.parser")

    for tag in soup(["script", "style", "nav", "footer", "svg", "noscript"]):
        tag.decompose()

    text = soup.get_text(separator="\n")
    # Collapse excess whitespace/blank lines.
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    cleaned = "\n".join(lines)

    return cleaned[:max_chars]


def find_team_page(base_url: str, delay_seconds: float = 1.0) -> Optional[str]:
    """
    Tries a list of common team/about page paths against the domain and
    returns the first one that resolves with a 200. Rate-limited so a
    single company lookup doesn't hammer their server.
    """
    for path in CANDIDATE_PATHS:
        url = urljoin(base_url, path)
        html = _fetch(url)
        if html:
            return url
        time.sleep(delay_seconds)
    return None


def mine_team_page(
    base_url: str,
    llm_extract_people: Callable[[str], List[dict]],
) -> List[Person]:
    """
    Full pipeline: find the team page, extract readable text, call the
    LLM to pull structured people records.

    Args:
        base_url: the company's homepage URL, e.g. "https://acme.com"
        llm_extract_people: a function that takes a prompt string and
            returns a parsed list of {"name": ..., "role": ...} dicts.
            Wire this to your existing Gemini/Claude call -- e.g.:

                def llm_extract_people(prompt: str) -> list[dict]:
                    response = call_gemini(prompt)
                    return json.loads(response.text)
    """
    team_url = find_team_page(base_url)
    if not team_url:
        return []

    html = _fetch(team_url)
    if not html:
        return []

    page_text = _extract_readable_text(html)
    if not page_text:
        return []

    prompt = EXTRACTION_PROMPT_TEMPLATE.format(page_text=page_text)

    try:
        raw_people = llm_extract_people(prompt)
    except Exception:
        return []

    people = []
    for entry in raw_people:
        name = entry.get("name", "").strip()
        role = entry.get("role", "").strip() or None
        if name:
            people.append(Person(name=name, role=role, source_url=team_url))

    return people


if __name__ == "__main__":
    # Smoke test of the text-extraction step against a static HTML sample
    # (no live network call, since this environment can't reach arbitrary sites).
    sample_html = """
    <html><body>
    <nav>Home About Contact</nav>
    <h1>Meet the Team</h1>
    <div class="person"><h3>Jane Doe</h3><p>VP of Sales</p></div>
    <div class="person"><h3>John Smith</h3><p>Head of Engineering</p></div>
    <footer>Copyright 2026</footer>
    </body></html>
    """
    extracted = _extract_readable_text(sample_html)
    print(extracted)
    print("\n--- Prompt that would be sent to the LLM ---\n")
    print(EXTRACTION_PROMPT_TEMPLATE.format(page_text=extracted))
