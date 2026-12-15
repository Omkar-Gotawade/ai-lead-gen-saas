"""Redis-backed rate limiting utilities."""
from datetime import datetime
from fastapi import HTTPException, status

from app.services.redis_service import RedisService


LIMITS = {
    "login": (5, 60),
    "email_generation": (20, 60),
    "campaign_send": (10, 60),
    # Sprint 4: discovery rate limits (per user per window)
    "discovery_start": (10, 60),      # 10 starts per minute per user
    "discovery_import": (20, 60),     # 20 imports per minute per user
    "website_analysis": (5, 3600),    # 5 public website analyses per user per hour
    "feedback": (10, 3600),
    "early_access_apply": (5, 3600),
    "early_access_status": (20, 60),
    "accept_invite": (10, 3600),
}

FAIL_CLOSED_SCOPES = {
    "early_access_apply",
    "early_access_status",
    "accept_invite",
}


def _bucket_key(scope: str, identity: str) -> str:
    now = int(datetime.utcnow().timestamp())
    window = LIMITS[scope][1]
    bucket = now // window
    return f"rate:{scope}:{identity}:{bucket}"


def enforce_rate_limit(scope: str, identity: str, *, fail_closed: bool = False) -> None:
    """Enforce fixed-window rate limits backed by Redis."""
    if scope not in LIMITS:
        return

    must_fail_closed = fail_closed or scope in FAIL_CLOSED_SCOPES
    limit, ttl = LIMITS[scope]
    client = RedisService.get_client()

    if not client:
        if must_fail_closed:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiting service is temporarily unavailable. Please try again shortly.",
            )
        return

    key = _bucket_key(scope, identity)
    try:
        count = client.incr(key)
        if count == 1:
            client.expire(key, ttl)
    except Exception:
        if must_fail_closed:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiting service is temporarily unavailable. Please try again shortly.",
            )
        return

    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded for {scope}. Limit is {limit} per {ttl} seconds.",
        )


def get_discovery_rate_info(identity: str) -> dict:
    """Return current rate usage for discovery_start scope."""
    client = RedisService.get_client()
    if not client:
        return {"used": 0, "limit": LIMITS["discovery_start"][0]}
    key = _bucket_key("discovery_start", identity)
    try:
        used = int(client.get(key) or 0)
    except Exception:
        used = 0
    return {"used": used, "limit": LIMITS["discovery_start"][0]}
