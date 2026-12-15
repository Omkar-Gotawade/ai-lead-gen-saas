"""Early access application model."""
from datetime import datetime
import uuid

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import validates

from ..database import Base


class EarlyAccessApplication(Base):
    """Stores alpha early-access requests, review outcomes, and invite token hashes."""

    __tablename__ = "early_access_applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'activated')",
            name="ck_early_access_status",
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(320), unique=True, index=True, nullable=False)
    full_name = Column(String(255), nullable=False)
    company_name = Column(String(255), nullable=True)
    role = Column(String(120), nullable=True)
    use_case = Column(Text, nullable=True)
    status = Column(String(32), default="pending", server_default="pending", nullable=False, index=True)
    reviewed_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    reviewed_at = Column(DateTime, nullable=True)
    rejection_reason = Column(Text, nullable=True)
    invite_token_hash = Column(String(128), nullable=True, unique=True)
    invite_expires_at = Column(DateTime, nullable=True)
    invite_delivery_status = Column(String(32), nullable=True)
    status_token_hash = Column(String(128), nullable=True, unique=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, unique=True)
    created_at = Column(DateTime, default=datetime.utcnow, server_default=text("now()"), nullable=False)

    @validates("email")
    def _normalize_email(self, _key: str, value: str) -> str:
        return (value or "").strip().lower()
