"""Explicit, idempotent CLI for promoting existing users listed in ADMIN_EMAILS to admin."""

from __future__ import annotations

import logging
import sys
from typing import Dict, List

from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.user import User
from app.services.validation import normalize_email

logger = logging.getLogger(__name__)


def parse_admin_emails(raw_emails: str) -> List[str]:
    """Parse and normalize a comma-separated list of admin email addresses."""
    seen = set()
    normalized: List[str] = []
    for item in (raw_emails or "").split(","):
        cleaned = normalize_email(item)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            normalized.append(cleaned)
    return normalized


def bootstrap_admin_users(db: Session, raw_emails: str) -> Dict[str, List[str]]:
    """Promote existing users matching ADMIN_EMAILS to role='admin' idempotently."""
    target_emails = parse_admin_emails(raw_emails)
    if not target_emails:
        return {"promoted": [], "already_admin": [], "not_found": []}

    users = db.query(User).filter(User.email.in_(target_emails)).all()
    by_email = {normalize_email(u.email): u for u in users}

    promoted: List[str] = []
    already_admin: List[str] = []
    not_found: List[str] = []

    for email in target_emails:
        user = by_email.get(email)
        if not user:
            not_found.append(email)
            continue
        if getattr(user, "role", "user") == "admin":
            already_admin.append(email)
            continue
        user.role = "admin"
        promoted.append(email)
        logger.info("Admin role granted via bootstrap to user_id=%s", user.id)

    if promoted:
        db.commit()

    return {
        "promoted": promoted,
        "already_admin": already_admin,
        "not_found": not_found,
    }


def main() -> int:
    db = SessionLocal()
    try:
        result = bootstrap_admin_users(db, settings.ADMIN_EMAILS)
        print(
            f"Admin bootstrap complete: promoted={len(result['promoted'])}, "
            f"already_admin={len(result['already_admin'])}, "
            f"not_found={len(result['not_found'])}"
        )
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
