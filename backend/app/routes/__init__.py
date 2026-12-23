"""API routes."""
from .auth import router as auth_router
from .leads import router as leads_router
from .email_ai import router as email_ai_router
from .email_reviews import router as email_reviews_router
from .email_provider import router as email_provider_router
from .email_send import router as email_send_router
from .campaigns import router as campaigns_router
from .sequence_steps import router as sequence_steps_router
from .lead_discovery import router as lead_discovery_router
from .ai_config import router as ai_config_router
from .spam_check import router as spam_check_router
from .early_access import router as early_access_router
from .admin import router as admin_router
from .usage import router as usage_router

__all__ = [
    "auth_router",
    "leads_router",
    "email_ai_router",
    "email_reviews_router",
    "email_provider_router",
    "email_send_router",
    "campaigns_router",
    "sequence_steps_router",
    "lead_discovery_router",
    "ai_config_router",
    "spam_check_router",
    "early_access_router",
    "admin_router",
    "usage_router",
]
