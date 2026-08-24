"""People Data Labs (PDL) service for discovering decision makers at a specific company domain."""

import logging
import requests
from typing import List, Optional, Dict, Any

logger = logging.getLogger(__name__)

class PDLService:
    """Service to interact with the People Data Labs API."""
    
    BASE_URL = "https://api.peopledatalabs.com/v5/person/search"
    
    def __init__(self, api_key: str):
        self.api_key = api_key
        
    def search_decision_makers(self, domain: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Search for decision makers at a given domain.
        
        Uses a SQL-like query to find people at the specified domain
        who hold decision-maker titles.
        """
        if not domain or not self.api_key:
            return []
            
        # SQL-style query for PDL
        # We look for people currently working at the domain and filter by seniority/title
        query = (
            f"SELECT * FROM person "
            f"WHERE job_company_website='{domain}' "
            f"AND job_title_levels IN ('cxo', 'owner', 'partner', 'director', 'vp')"
        )
        
        params = {
            "api_key": self.api_key,
            "sql": query,
            "size": limit,
            "pretty": "true"
        }
        
        try:
            logger.info(f"PDL Search for domain: {domain}")
            response = requests.get(self.BASE_URL, params=params, timeout=30)
            
            if response.status_code == 404:
                logger.info(f"PDL Search found 0 results for {domain} (404 Not Found)")
                return []
            elif response.status_code == 401:
                logger.error("PDL API Error: Unauthorized (Invalid API Key)")
                return []
            elif response.status_code == 402:
                logger.error("PDL API Error: Payment Required (Out of credits)")
                return []
                
            response.raise_for_status()
            data = response.json()
            
            results = []
            for person in data.get("data", []):
                # Extract work email if available
                work_email = person.get("work_email")
                if not isinstance(work_email, str):
                    work_email = None
                    
                if not work_email:
                    # Fallback to recommended email or first personal email if no work email
                    emails = person.get("emails", [])
                    if emails and isinstance(emails, list):
                        # Try to find an email ending with the domain
                        logger.info(f"Emails object: {emails} (type: {type(emails)})")
                        domain_emails = []
                        for e in emails:
                            if isinstance(e, dict):
                                address = e.get("address", "")
                                if isinstance(address, str) and address.endswith(domain):
                                    domain_emails.append(address)
                            elif isinstance(e, str) and e.endswith(domain):
                                domain_emails.append(e)
                                
                        if domain_emails:
                            work_email = domain_emails[0]
                        else:
                            # Just grab the first email available
                            first = emails[0]
                            work_email = first.get("address") if isinstance(first, dict) else (first if isinstance(first, str) else None)
                
                # We don't skip if work_email is missing because we can use Hunter to find it later
                # if not work_email:
                #     continue
                    
                first_name = person.get("first_name")
                first_name = first_name if isinstance(first_name, str) else ""
                
                last_name = person.get("last_name")
                last_name = last_name if isinstance(last_name, str) else ""
                
                job_title = person.get("job_title")
                job_title = job_title if isinstance(job_title, str) else ""
                
                linkedin_url = person.get("linkedin_url")
                linkedin_url = linkedin_url if isinstance(linkedin_url, str) else ""
                
                results.append({
                    "first_name": first_name,
                    "last_name": last_name,
                    "title": job_title,
                    "linkedin": linkedin_url,
                    "email": work_email,
                    "source": "pdl_search"
                })
                
            return results
            
        except requests.exceptions.RequestException as e:
            logger.error(f"PDL Request failed for {domain}: {e}")
        except Exception as e:
            import traceback
            logger.error(f"PDL unexpected error for {domain}: {e}\n{traceback.format_exc()}")
            
        return []
