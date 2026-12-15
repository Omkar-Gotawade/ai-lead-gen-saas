"""Redis-backed rate limiting utilities and trusted proxy IP resolution."""
from datetime import datetime
from functools import lru_cache
import ipaddress
import os
from fastapi import HTTPException, Request, status

from app.services.redis_service import RedisService


LIMITS = {
    "login": (5, 60),
    "login_ip": (20, 60),
    "login_account": (10, 60),
    "login_ip_account": (5, 60),
    "email_generation": (20, 60),
    "ai_generate": (10, 60),
    "lead_enrich": (20, 60),
    "lead_verify": (20, 60),
    "email_provider_test": (3, 60),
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
    "login",
    "login_ip",
    "login_account",
    "login_ip_account",
    "email_provider_test",
}


_CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")

# Published Cloudflare proxy IPv4/IPv6 ranges (override via TRUSTED_CLOUDFLARE_PROXIES env var).
_DEFAULT_CLOUDFLARE_CIDRS = (
    "173.245.48.0/20",
    "103.21.244.0/22",
    "103.22.200.0/22",
    "103.31.4.0/22",
    "141.101.64.0/18",
    "108.162.192.0/18",
    "190.93.240.0/20",
    "188.114.96.0/20",
    "197.234.240.0/22",
    "198.41.128.0/17",
    "162.158.0.0/15",
    "104.16.0.0/13",
    "104.24.0.0/14",
    "172.64.0.0/13",
    "131.0.72.0/22",
    "2400:cb00::/32",
    "2606:4700::/32",
    "2803:f800::/32",
    "2405:b500::/32",
    "2405:8100::/32",
    "2a06:98c0::/29",
    "2c0f:f248::/32",
)


@lru_cache(maxsize=8)
def _parse_cidr_list(raw_cidrs: str) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    networks = []
    for item in raw_cidrs.split(","):
        candidate = item.strip()
        if not candidate:
            continue
        try:
            networks.append(ipaddress.ip_network(candidate, strict=False))
        except ValueError:
            continue
    return tuple(networks)


def _get_cloudflare_networks() -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    configured = os.getenv("TRUSTED_CLOUDFLARE_PROXIES")
    if configured is not None:
        return _parse_cidr_list(configured)
    return _parse_cidr_list(",".join(_DEFAULT_CLOUDFLARE_CIDRS))


def _is_trusted_proxy_ip(ip_str: str) -> bool:
    """Return True only when the immediate peer is a loopback/private/link-local/CGNAT proxy hop."""
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    if addr.is_loopback or addr.is_private or addr.is_link_local:
        return True
    return addr.version == 4 and addr in _CGNAT_NETWORK


def _is_cloudflare_proxy_ip(ip_str: str) -> bool:
    """Return True only when ip_str belongs to a configured Cloudflare proxy CIDR."""
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return any(addr in net for net in _get_cloudflare_networks() if addr.version == net.version)


def _valid_ip(candidate: str) -> str | None:
    try:
        return str(ipaddress.ip_address(candidate.strip()))
    except ValueError:
        return None


def get_client_ip(request: Request) -> str:
    """
    Resolve client IP safely behind Railway and Cloudflare.

    - Direct untrusted peers cannot spoof proxy headers.
    - CF-Connecting-IP is only trusted when the immediate peer (or the closest
      external hop appended by Railway's internal/CGNAT edge proxy) is a
      verified Cloudflare proxy IP.
    - X-Forwarded-For is walked right-to-left skipping only trusted proxy hops.
    """
    peer_ip = request.client.host if request.client and request.client.host else "unknown"
    is_internal_peer = _is_trusted_proxy_ip(peer_ip)
    is_cf_peer = _is_cloudflare_proxy_ip(peer_ip)

    if not is_internal_peer and not is_cf_peer:
        return peer_ip

    xff = request.headers.get("x-forwarded-for") or ""
    xff_parts = [p.strip() for p in xff.split(",") if p.strip()]

    # Determine whether the request actually arrived from a verified Cloudflare proxy.
    via_cloudflare = is_cf_peer
    if not via_cloudflare and is_internal_peer:
        for part in reversed(xff_parts):
            valid = _valid_ip(part)
            if not valid or _is_trusted_proxy_ip(valid):
                continue
            via_cloudflare = _is_cloudflare_proxy_ip(valid)
            break

    if via_cloudflare:
        cf_ip = request.headers.get("cf-connecting-ip")
        if cf_ip:
            parsed_cf = _valid_ip(cf_ip)
            if parsed_cf and not _is_trusted_proxy_ip(parsed_cf) and not _is_cloudflare_proxy_ip(parsed_cf):
                return parsed_cf

    for part in reversed(xff_parts):
        valid = _valid_ip(part)
        if not valid:
            continue
        if _is_trusted_proxy_ip(valid) or (via_cloudflare and _is_cloudflare_proxy_ip(valid)):
            continue
        return valid

    return peer_ip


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
