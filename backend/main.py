"""FastAPI application entry point."""
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from app.config import settings
from app.database import SessionLocal
from app.services.redis_service import RedisService
from app.routes import (
    auth_router,
    leads_router,
    email_ai_router,
    email_reviews_router,
    email_provider_router,
    email_send_router,
    campaigns_router,
    sequence_steps_router,
    lead_discovery_router,
    ai_config_router,
    spam_check_router,
    early_access_router,
    admin_router,
    usage_router,
)
from app.routes.companies import router as companies_router
from app.routes.contacts import router as contacts_router
from app.routes.verification import router as verification_router
from app.routes.webhooks import router as webhooks_router
from app.routes.metrics import router as metrics_router
from app.routes.deliverability import router as deliverability_router
from app.routes.onboarding import router as onboarding_router
from app.middleware import RateLimitMiddleware

# Create FastAPI application
_debug = os.getenv("DEBUG", "false").lower() == "true"
app = FastAPI(
    title="AI Lead Generation SaaS",
    description="Lead generation and outreach platform API",
    version="1.0.0",
    docs_url="/docs" if _debug else None,
    redoc_url="/redoc" if _debug else None,
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add rate limiting (600 requests per minute per IP)
app.add_middleware(RateLimitMiddleware, requests_per_minute=600)

# Include routers
app.include_router(auth_router)
app.include_router(leads_router)
app.include_router(email_ai_router, prefix="/api", tags=["email_ai"])
app.include_router(email_reviews_router, prefix="/api", tags=["email_reviews"])
app.include_router(email_provider_router, prefix="/api", tags=["email_provider"])
app.include_router(email_send_router, prefix="/api", tags=["email_send"])
app.include_router(campaigns_router, prefix="/api", tags=["campaigns"])
app.include_router(sequence_steps_router, prefix="/api", tags=["sequence_steps"])
app.include_router(webhooks_router, prefix="/api", tags=["webhooks"])
app.include_router(metrics_router, prefix="/api", tags=["metrics"])
app.include_router(deliverability_router, prefix="/api", tags=["deliverability"])
app.include_router(lead_discovery_router, tags=["lead_discovery"])
app.include_router(companies_router)
app.include_router(contacts_router)
app.include_router(verification_router)
app.include_router(ai_config_router, prefix="/api", tags=["ai_config"])
app.include_router(spam_check_router, prefix="/api", tags=["spam_check"])
app.include_router(onboarding_router)
app.include_router(early_access_router)
app.include_router(admin_router)
app.include_router(usage_router)


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "message": "AI Lead Generation SaaS API",
        "version": "1.0.0",
        "status": "running"
    }


@app.get("/health")
async def health_check():
    """Liveness health check endpoint."""
    return {"status": "healthy"}


@app.get("/health/ready")
async def readiness_check():
    """Readiness check verifying PostgreSQL and Redis connectivity without exposing secrets."""
    db_ok = False
    redis_ok = False

    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    finally:
        db.close()

    try:
        client = RedisService.get_client()
        redis_ok = bool(client and client.ping())
    except Exception:
        redis_ok = False

    payload = {
        "status": "ready" if (db_ok and redis_ok) else "degraded",
        "checks": {
            "database": "ok" if db_ok else "unavailable",
            "redis": "ok" if redis_ok else "unavailable",
        },
    }
    return JSONResponse(status_code=200 if (db_ok and redis_ok) else 503, content=payload)
