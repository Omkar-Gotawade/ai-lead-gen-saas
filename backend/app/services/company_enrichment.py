"""Company Enrichment service using AI to analyze and enrich company data.

Uses Google Gemini AI to:
- Summarize company information
- Detect industry
- Identify pain points
- Extract key insights
"""
from typing import Dict, Optional
from uuid import UUID
import logging
import google.generativeai as genai
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


class CompanyEnrichmentService:
    """Service for AI-powered company data enrichment."""
    
    def __init__(self, api_key: str, model: str = "gemini-1.5-flash"):
        """Initialize enrichment service.
        
        Args:
            api_key: Google Gemini API key
            model: Gemini model to use
        """
        self.api_key = api_key
        self.model = model
        genai.configure(api_key=api_key)
        self.client = genai.GenerativeModel(model)
    
    def enrich_company(
        self,
        company_name: Optional[str],
        company_description: Optional[str],
        raw_content: str,
        domain: str,
        *,
        db: Optional[Session] = None,
        org_id: Optional[UUID] = None,
        skip_quota_reservation: bool = False,
    ) -> Dict[str, any]:
        """Enrich company data using AI with atomic daily AI quota enforcement."""
        from app.database import SessionLocal
        from app.services.quota import (
            QuotaExceededError,
            commit_ai_generation_quota,
            release_ai_generation_quota,
            reserve_ai_generation_quota,
        )

        # Deterministic preparation before reserving quota
        content_sample = self._prepare_content(raw_content, company_name, company_description)
        prompt = self._build_enrichment_prompt(content_sample, domain)
        full_prompt = (
            "You are a business intelligence analyst specializing in B2B company research.\n\n"
            + prompt
        )

        own_session = False
        quota_db = db
        reserved = False
        committed = False

        if org_id is not None and not skip_quota_reservation:
            if quota_db is None:
                quota_db = SessionLocal()
                own_session = True
            try:
                reserve_ai_generation_quota(quota_db, org_id, count=1)
                reserved = True
            except QuotaExceededError as exc:
                logger.warning("AI quota exceeded during company enrichment for org %s: %s", org_id, exc)
                if own_session:
                    quota_db.close()
                return self._fallback_enrichment(company_name, company_description, domain)

        try:
            response = self.client.generate_content(
                full_prompt,
                generation_config=genai.types.GenerationConfig(
                    temperature=0.3,
                    max_output_tokens=500,
                )
            )
            if reserved and quota_db is not None and org_id is not None:
                commit_ai_generation_quota(quota_db, org_id, count=1)
                committed = True

            ai_response = response.text.strip()
            enriched_data = self._parse_ai_response(ai_response)

            logger.info(f"Successfully enriched company data for {domain}")
            return enriched_data

        except Exception as e:
            if reserved and not committed and quota_db is not None and org_id is not None:
                # Release only on definite pre-request/non-ambiguous failures; keep ambiguous outcomes counted.
                msg = str(e).lower()
                definite_markers = ("api_key", "invalid argument", "permission denied", "unauthorized", "400", "401", "403")
                if any(marker in msg for marker in definite_markers) or isinstance(e, ValueError):
                    release_ai_generation_quota(quota_db, org_id, count=1)
                else:
                    commit_ai_generation_quota(quota_db, org_id, count=1)
            logger.error(f"Failed to enrich company {domain}: {str(e)}")
            return self._fallback_enrichment(company_name, company_description, domain)
        finally:
            if own_session and quota_db is not None:
                quota_db.close()
    
    def _prepare_content(
        self,
        raw_content: str,
        company_name: Optional[str],
        company_description: Optional[str]
    ) -> str:
        """Prepare content for AI analysis.
        
        Args:
            raw_content: Raw scraped content
            company_name: Company name
            company_description: Company description
            
        Returns:
            Prepared content string
        """
        parts = []
        
        if company_name:
            parts.append(f"Company Name: {company_name}")
        
        if company_description:
            parts.append(f"Description: {company_description}")
        
        # Limit raw content to 2000 chars
        if raw_content:
            content_sample = raw_content[:2000]
            parts.append(f"Website Content:\n{content_sample}")
        
        return "\n\n".join(parts)
    
    def _build_enrichment_prompt(self, content: str, domain: str) -> str:
        """Build prompt for AI enrichment.
        
        Args:
            content: Prepared content
            domain: Company domain
            
        Returns:
            Prompt string
        """
        return f"""Analyze this company information and provide a structured analysis:

{content}

Domain: {domain}

Please provide:
1. SUMMARY: A concise 2-3 sentence summary of what this company does
2. INDUSTRY: The primary industry (e.g., "SaaS", "E-commerce", "Healthcare Tech", "Marketing Agency")
3. PAIN_POINTS: 2-3 likely business pain points this company might have (comma-separated)
4. KEY_INSIGHTS: One key insight about this company's market position or offering

Format your response EXACTLY as:
SUMMARY: [your summary]
INDUSTRY: [industry]
PAIN_POINTS: [point 1], [point 2], [point 3]
KEY_INSIGHTS: [your insight]
CONFIDENCE: [high/medium/low]
"""
    
    def _parse_ai_response(self, response: str) -> Dict[str, any]:
        """Parse structured AI response.
        
        Args:
            response: AI response text
            
        Returns:
            Parsed enrichment data
        """
        data = {
            'summary': '',
            'industry': 'Unknown',
            'pain_points': [],
            'key_insights': '',
            'confidence': 'low'
        }
        
        # Parse line by line
        for line in response.split('\n'):
            line = line.strip()
            
            if line.startswith('SUMMARY:'):
                data['summary'] = line.replace('SUMMARY:', '').strip()
            elif line.startswith('INDUSTRY:'):
                data['industry'] = line.replace('INDUSTRY:', '').strip()
            elif line.startswith('PAIN_POINTS:'):
                points_str = line.replace('PAIN_POINTS:', '').strip()
                data['pain_points'] = [p.strip() for p in points_str.split(',') if p.strip()]
            elif line.startswith('KEY_INSIGHTS:'):
                data['key_insights'] = line.replace('KEY_INSIGHTS:', '').strip()
            elif line.startswith('CONFIDENCE:'):
                confidence = line.replace('CONFIDENCE:', '').strip().lower()
                if confidence in ['high', 'medium', 'low']:
                    data['confidence'] = confidence
        
        return data
    
    def _fallback_enrichment(
        self,
        company_name: Optional[str],
        company_description: Optional[str],
        domain: str
    ) -> Dict[str, any]:
        """Provide fallback enrichment when AI fails.
        
        Args:
            company_name: Company name
            company_description: Company description
            domain: Domain
            
        Returns:
            Basic enrichment data
        """
        summary = company_description if company_description else f"Company website: {domain}"
        
        return {
            'summary': summary[:200],
            'industry': 'Unknown',
            'pain_points': [],
            'key_insights': 'Manual review required',
            'confidence': 'low'
        }


# Convenience function
def enrich_company_data(
    company_name: Optional[str],
    company_description: Optional[str],
    raw_content: str,
    domain: str,
    api_key: str,
    model: str = "gemini-1.5-flash",
    *,
    db: Optional[Session] = None,
    org_id: Optional[UUID] = None,
    skip_quota_reservation: bool = False,
) -> Dict[str, any]:
    """Convenience function to enrich company data."""
    service = CompanyEnrichmentService(api_key=api_key, model=model)
    return service.enrich_company(
        company_name,
        company_description,
        raw_content,
        domain,
        db=db,
        org_id=org_id,
        skip_quota_reservation=skip_quota_reservation,
    )
