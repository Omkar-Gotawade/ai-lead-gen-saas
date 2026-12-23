"""Application configuration using Pydantic Settings."""
from typing import List
from pydantic_settings import BaseSettings
from pydantic import validator
import json


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # Database
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/leadgen_db"
    
    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    
    # JWT
    SECRET_KEY: str = "your-secret-key-change-this-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Lead duplicate handling
    LEAD_DUPLICATE_STRATEGY: str = "skip"  # skip|update
    
    # CORS
    BACKEND_CORS_ORIGINS: List[str] = ["http://localhost:5173", "http://localhost:3000"]
    
    # Google Gemini - READ FROM .env FILE
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-1.5-flash"
    GEMINI_RESEARCH_MODEL: str = ""
    GEMINI_RESEARCH_ENABLE_WEB_SEARCH: bool = True

    # Groq (production AI email provider)
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-20b"

    # OpenRouter (used for AI email generation)
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_MODEL: str = "google/gemma-4-31b-it:free"
    OPENROUTER_FALLBACK_MODELS: str = "openai/gpt-oss-20b:free,google/gemma-3-4b-it:free"
    OPENROUTER_HTTP_REFERER: str = ""
    OPENROUTER_APP_NAME: str = "lead-gen"
    
    # Encryption (for sensitive data like SMTP passwords) - READ FROM .env FILE
    ENCRYPTION_KEY: str = ""
    
    # Week 3: Webhook configuration - READ FROM .env FILE
    SENDGRID_API_KEY: str = ""  # SendGrid API key for sending emails
    SENDGRID_SIGNING_KEY: str = ""  # SendGrid webhook verification key
    WEBHOOK_SECRET: str = ""
    DEFAULT_ORG_ID: str = "00000000-0000-0000-0000-000000000000"
    
    # v1: Lead Discovery & Enrichment - READ FROM .env FILE
    SERP_API_KEY: str = ""  # Optional: SerpAPI key for better search results
    ZENROWS_API_KEY: str = ""  # Optional: ZenRows key for website scraping
    APIFY_API_TOKEN: str = ""  # Optional: Apify token for LinkedIn/profile enrichment
    HUNTER_API_KEY: str = ""  # Optional: Hunter.io key for business email discovery
    PDL_API_KEY: str = ""  # Optional: People Data Labs key for decision maker discovery
    ICYPEAS_API_KEY: str = ""  # Added Icepeas
    ABSTRACT_API_KEY: str = ""  # Optional: Abstract email validation key
    ENRICHMENT_API_KEY: str = ""  # For LinkedIn enrichment (Clearbit/Apollo/Snov)
    ENRICHMENT_PROVIDER: str = "clearbit"  # clearbit, apollo, or snov
    # Note: Company enrichment uses GEMINI_API_KEY (already configured above)

    # People Search APIs - READ FROM .env FILE
    PDL_API_KEY: str = ""         # People Data Labs (primary, free 1k/mo) - https://app.peopledatalabs.com/signup
    ICYPEAS_API_KEY: str = ""     # Icypeas (free 5k/mo, Gmail OK) - https://app.icypeas.com → Settings → API
    APOLLO_API_KEY: str = ""      # Apollo.io people search (paid API plan needed)
    SNOV_CLIENT_ID: str = ""      # Snov.io OAuth2 client ID (secondary) - https://app.snov.io
    SNOV_CLIENT_SECRET: str = ""  # Snov.io OAuth2 client secret

    # ── Sprint 4: Production Discovery Settings ───────────────────────────────
    # Discovery limits
    DISCOVERY_MAX_COMPANIES_PER_JOB: int = 100    # Hard cap per job
    DISCOVERY_MAX_PAGES_PER_DOMAIN: int = 5       # Max pages to crawl per company website
    DISCOVERY_MAX_CONTACTS_PER_COMPANY: int = 3   # Max contacts saved per company
    DISCOVERY_MAX_CONCURRENT_JOBS_PER_USER: int = 2  # No runaway jobs per user
    DISCOVERY_MAX_RESULTS_HARD_CAP: int = 100     # Max max_results a user can request

    # Crawler safety
    CRAWLER_TIMEOUT: int = 12              # seconds per page request
    CRAWLER_MAX_RESPONSE_SIZE: int = 500000  # 500 KB per page
    CRAWLER_DELAY_SECONDS: float = 0.5     # politeness delay between page fetches

    # Retry strategy
    DISCOVERY_MAX_RETRIES: int = 3         # Max Celery task retries
    DISCOVERY_RETRY_BACKOFF: int = 60      # Base backoff seconds

    # Rate limits (requests per window)
    DISCOVERY_RATE_LIMIT_PER_MINUTE: int = 10  # Discovery start requests per user per minute
    HUNTER_DAILY_LIMIT: int = 50           # Max Hunter calls per day across all jobs
    HUNTER_ENABLED: bool = True            # Set False to disable Hunter fallback entirely

    # DNS timeout
    DNS_TIMEOUT: float = 5.0

    # Onboarding can be disabled without changing campaign, discovery, or sending.
    ONBOARDING_ENABLED: bool = True

    # Explicit comma-separated emails eligible for admin bootstrap CLI.
    ADMIN_EMAILS: str = ""

    # Environment & Frontend URL
    ENVIRONMENT: str = "development"
    FRONTEND_URL: str = "http://localhost:5173"

    # Phase C2: Controlled Alpha Registration & Early Access
    OPEN_REGISTRATION_ENABLED: bool = False
    EARLY_ACCESS_ONLY: bool = True
    EARLY_ACCESS_INVITE_EXPIRE_HOURS: int = 72

    # Phase C3: Configurable Alpha Quota Defaults
    DEFAULT_MAX_ACTIVE_CAMPAIGNS: int = 2
    DEFAULT_MAX_STORED_LEADS: int = 500
    DEFAULT_MONTHLY_DISCOVERY_LIMIT: int = 200
    DEFAULT_DAILY_EMAIL_LIMIT: int = 30
    DEFAULT_MAX_SEQUENCE_STEPS: int = 4
    DEFAULT_DAILY_AI_GENERATION_LIMIT: int = 50
    DISCOVERY_STALE_JOB_MINUTES: int = 60
    DISCOVERY_RECOVERY_INTERVAL_SECONDS: float = 300.0
    
    @validator("BACKEND_CORS_ORIGINS", pre=True)
    def assemble_cors_origins(cls, v):
        """Parse CORS origins from string or list."""
        if isinstance(v, str):
            return json.loads(v)
        return v
    
    class Config:
        env_file = ".env"
        case_sensitive = True
        extra = "ignore"


settings = Settings()
