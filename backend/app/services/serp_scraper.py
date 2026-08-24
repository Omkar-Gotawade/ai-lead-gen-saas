"""SERP Scraper service for finding company domains via Google search.

This service performs Google searches to find company websites based on:
- Keywords (e.g., "AI software")
- Location (e.g., "India")
- Industry (e.g., "SaaS")

IMPORTANT: This is a basic v1 implementation. For production, consider:
- Using SerpAPI for better reliability
- Implementing rate limiting
- Adding proxy rotation (not included in v1)
"""
import re
import time
from typing import List, Optional
from urllib.parse import quote_plus, urlparse
import requests
from bs4 import BeautifulSoup
import logging

logger = logging.getLogger(__name__)


class SerpScraper:
    """Simple SERP scraper for finding company domains."""
    
    def __init__(self, serp_api_key: Optional[str] = None):
        """Initialize SERP scraper.
        
        Args:
            serp_api_key: Optional SerpAPI key for better results
        """
        self.serp_api_key = serp_api_key
        self.user_agent = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        )
    
    def search_companies(
        self,
        keywords: str,
        location: Optional[str] = None,
        industry: Optional[str] = None,
        max_results: int = 20
    ) -> List[dict]:
        """Search for companies and return their domains."""
        # 1. Try Apify Google Places first (Best for B2B/local businesses, avoids listicles)
        from app.config import settings
        apify_token = getattr(settings, "APIFY_API_TOKEN", "")
        if apify_token:
            results = self._search_with_apify(keywords, location, industry, max_results)
            if results:
                return results

        # 2. Fallback to SerpAPI (Organic Google Search) - Prone to returning articles
        if self.serp_api_key:
            results = self._search_with_serpapi(keywords, location, industry, max_results)
            if results:
                return results
                
        # Final Fallback to demo domains
        return self._get_demo_domains(keywords, industry, max_results)

    def _search_with_serpapi(
        self,
        keywords: str,
        location: Optional[str],
        industry: Optional[str],
        max_results: int
    ) -> List[dict]:
        """Search using SerpAPI (more reliable but requires API key).
        
        Args:
            keywords: Search keywords
            location: Optional location
            industry: Optional industry
            max_results: Max results
            
        Returns:
            List of domain results
        """
        # Build search query
        query = self._build_search_query(keywords, location, industry)
        
        results = []
        
        # SerpAPI supports pagination using 'start' parameter
        start = 0
        while start < 500:
            try:
                # Call SerpAPI
                params = {
                    "q": query,
                    "api_key": self.serp_api_key,
                    "num": 100,  # Try to ask for 100
                    "start": start,
                    "engine": "google"
                }
                
                response = requests.get("https://serpapi.com/search", params=params, timeout=30)
                response.raise_for_status()
                data = response.json()
                
                organic_results = data.get("organic_results", [])
                if not organic_results:
                    # No more results
                    break
                    
                added_this_page = 0
                
                # Extract organic results
                for result in organic_results:
                    domain = self._extract_domain(result.get("link", ""))
                    if domain and not self._is_excluded_domain(domain):
                        if not any(r['domain'] == domain for r in results):
                            results.append({
                                "domain": domain,
                                "source_url": result.get("link", "")
                            })
                            added_this_page += 1
                            
                            if len(results) >= max_results:
                                break
                
                logger.info(f"SerpAPI page start={start} found {len(organic_results)} raw organic results, {added_this_page} valid domains. Total: {len(results)}/{max_results}")
                
                if len(results) >= max_results:
                    break
                    
                # Google might return fewer than requested (e.g. 8 or 10 even if num=100 is passed)
                # We need to advance start by the number of organic results we received, or at least 10
                # to prevent infinite loops on the same page.
                start += max(len(organic_results), 10)
                
            except Exception as e:
                logger.error(f"SerpAPI search failed at start={start}: {str(e)}")
                # Fallback handled in caller
                break
                
        return results
    
    def _search_with_apify(
        self,
        keywords: str,
        location: Optional[str],
        industry: Optional[str],
        max_results: int
    ) -> List[dict]:
        """Search using Apify Google Places Scraper as a reliable fallback.

        Returns rich company objects with name, website, phone, industry,
        description, logo, employee count, headquarters, and LinkedIn company URL.
        """
        from app.config import settings
        apify_token = getattr(settings, "APIFY_API_TOKEN", "")
        if not apify_token:
            logger.warning("No APIFY_API_TOKEN found for fallback company search. Falling back to demo domains.")
            return self._get_demo_domains(keywords, industry, max_results)

        query = self._build_search_query(keywords, location, industry)

        endpoint = (
            f"https://api.apify.com/v2/acts/compass~crawler-google-places/run-sync-get-dataset-items"
            f"?token={apify_token}"
        )
        payload = {
            "searchStringsArray": [query],
            "maxCrawledPlacesPerSearch": min(100, max(20, max_results)),
            "language": "en",
        }

        results = []
        try:
            logger.info(f"Apify Maps Scraper for company search: {query}")
            response = requests.post(endpoint, json=payload, timeout=120)
            response.raise_for_status()
            items = response.json() or []

            for item in items:
                url = item.get("website", "")
                domain = self._extract_domain(url)

                if not domain or self._is_excluded_domain(domain):
                    continue
                if any(r["domain"] == domain for r in results):
                    continue

                # Map Google Maps categories to industry string
                categories = item.get("categories", []) or []
                industry_str = ", ".join(categories[:3]) if categories else (industry or "")

                # Extract address → headquarters
                address_obj = item.get("address", "") or ""
                if isinstance(address_obj, dict):
                    parts = [
                        address_obj.get("city", ""),
                        address_obj.get("state", ""),
                        address_obj.get("country", ""),
                    ]
                    headquarters = ", ".join(p for p in parts if p)
                else:
                    headquarters = str(address_obj)

                # Description from Google snippet or editorial summary
                description = (
                    item.get("description")
                    or item.get("editorialSummary", {}).get("text", "")
                    if isinstance(item.get("editorialSummary"), dict)
                    else item.get("editorialSummary", "")
                ) or ""

                results.append({
                    "domain": domain,
                    "source_url": url,
                    "company_name": item.get("title", ""),
                    "phone": item.get("phone", "") or item.get("phoneUnformatted", ""),
                    "industry": industry_str,
                    "description": str(description)[:500] if description else "",
                    "logo_url": item.get("imageUrl", "") or "",
                    "employee_count": "",   # Google Maps doesn't provide this; left for crawler
                    "headquarters": headquarters,
                    "linkedin_company_url": "",  # Resolved by keyword_search_worker
                    "total_score": item.get("totalScore", 0),
                })

                if len(results) >= max_results:
                    break

            logger.info(f"Apify Maps company search found {len(results)} valid domains.")

        except Exception as e:
            logger.error(f"Apify Maps company search fallback failed: {str(e)}")

        if not results:
            logger.warning("Apify scraping yielded 0 results. Fallback to demo domains.")
            return self._get_demo_domains(keywords, industry, max_results)

        return results
    
    def _build_search_query(
        self,
        keywords: str,
        location: Optional[str],
        industry: Optional[str]
    ) -> str:
        """Build a Google search query from parameters.
        
        Args:
            keywords: Base keywords
            location: Optional location
            industry: Optional industry
            
        Returns:
            Formatted search query
        """
        # Start with keywords
        query_parts = [keywords]
        
        # Add location if provided
        if location:
            query_parts.append(location)
        
        # Add industry if provided
        if industry:
            query_parts.append(industry)
        
        # Add "company" to focus on company websites
        query_parts.append("company")
        
        return " ".join(query_parts)
    
    def _extract_domain(self, url: str) -> Optional[str]:
        """Extract clean domain from URL.
        
        Args:
            url: Full URL
            
        Returns:
            Domain name or None
        """
        try:
            if not url or not url.startswith('http'):
                return None
            
            parsed = urlparse(url)
            domain = parsed.netloc
            
            # Remove www. prefix
            if domain.startswith('www.'):
                domain = domain[4:]
            
            return domain if domain else None
            
        except Exception:
            return None
    
    def _is_excluded_domain(self, domain: str) -> bool:
        """Check if domain should be excluded from results.
        
        Args:
            domain: Domain to check
            
        Returns:
            True if should be excluded
        """
        # Exclude common non-company domains
        excluded = [
            'google.com', 'facebook.com', 'linkedin.com', 'twitter.com',
            'youtube.com', 'wikipedia.org', 'instagram.com', 'reddit.com',
            'amazon.com', 'apple.com', 'microsoft.com', 'github.com',
            'clutch.co', 'g2.com', 'capterra.com', 'crunchbase.com',
            'upwork.com', 'fiverr.com', 'indeed.com', 'glassdoor.com',
            'tiktok.com', 'medium.com', 'pinterest.com', 'quora.com',
            'yahoo.com', 'trustpilot.com', 'yelp.com', 'forbes.com', 'bloomberg.com'
        ]
        
        return any(domain.endswith(excluded_domain) for excluded_domain in excluded)
    
    def _get_demo_domains(
        self,
        keywords: str,
        industry: Optional[str],
        max_results: int
    ) -> List[dict]:
        """Return demo domains for testing when scraping fails.
        
        This is a fallback for development/testing purposes.
        """
        logger.warning("Using demo domains fallback mode")
        
        # Sample domains based on common industries
        demo_domains = {
            "marketing": ["hubspot.com", "mailchimp.com", "hootsuite.com", "buffer.com", "semrush.com"],
            "saas": ["salesforce.com", "slack.com", "zoom.us", "asana.com", "notion.so"],
            "agency": ["webflow.com", "wix.com", "squarespace.com", "wordpress.com", "shopify.com"],
            "software": ["atlassian.com", "jetbrains.com", "postman.com", "vercel.com", "netlify.com"],
            "tech": ["stripe.com", "twilio.com", "sendgrid.com", "auth0.com", "okta.com"],
            "ecommerce": ["shopify.com", "bigcommerce.com", "magento.com", "woocommerce.com"],
            "default": ["acmecompany.com", "techstartup.io", "innovatesoft.com", "digitalagency.com"]
        }
        
        # Try to match keywords/industry to demo category
        keywords_lower = keywords.lower()
        industry_lower = (industry or "").lower()
        
        selected_domains = []
        for category, domains in demo_domains.items():
            if category in keywords_lower or category in industry_lower:
                selected_domains = domains
                break
        
        if not selected_domains:
            selected_domains = demo_domains["default"]
        
        # Return limited results
        results = []
        for domain in selected_domains[:max_results]:
            results.append({
                "domain": domain,
                "source_url": f"https://{domain}"
            })
        
        logger.info(f"Demo mode: Generated {len(results)} sample domains")
        return results


# Convenience function for easy imports
def search_companies(
    keywords: str,
    location: Optional[str] = None,
    industry: Optional[str] = None,
    serp_api_key: Optional[str] = None,
    max_results: int = 20
) -> List[dict]:
    """Convenience function to search for companies.
    
    Args:
        keywords: Search keywords
        location: Optional location
        industry: Optional industry
        serp_api_key: Optional SerpAPI key
        max_results: Max results to return
        
    Returns:
        List of domain results
    """
    scraper = SerpScraper(serp_api_key=serp_api_key)
    return scraper.search_companies(keywords, location, industry, max_results)
