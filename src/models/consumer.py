"""Consumer model"""

from datetime import datetime
from sqlalchemy import Column, String, DateTime, Integer, Boolean, Date, Text, TypeDecorator
from sqlalchemy.dialects.postgresql import UUID, ENUM, TIMESTAMP, JSONB
import uuid

from src.db.base import Base
from src.core.config import settings
from src.models.enums import ConsumerStatus


class SafeEnum(TypeDecorator):
    """Custom enum that safely handles corrupted database values"""
    impl = String
    cache_ok = True

    def __init__(self, enum_class, *args, **kwargs):
        self.enum_class = enum_class
        super().__init__(*args, **kwargs)

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, self.enum_class):
            return value.value
        return str(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        # Strip quotes if they exist (database corruption fix)
        cleaned_value = value.strip("'\"") if isinstance(value, str) else value
        try:
            return self.enum_class(cleaned_value)
        except (ValueError, KeyError):
            # Fallback to PENDING if value is invalid
            return ConsumerStatus.PENDING


class Consumer(Base):
    """MSEDCL Consumer model"""

    __tablename__ = "consumers"
    __table_args__ = (
        {"schema": settings.DATABASE_SCHEMA}
        if settings.DATABASE_SCHEMA != "public"
        else None
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, server_default="gen_random_uuid()")
    msedcl_consumer_id = Column(String(50), unique=True, nullable=False, index=True)
    login_name = Column(String(100), nullable=False, unique=True, index=True)
    password_encrypted = Column(Text, nullable=False)
    email_assigned = Column(String(255), nullable=False, unique=True, index=True)

    # Status and tracking
    status = Column(SafeEnum(ConsumerStatus), nullable=False, default=ConsumerStatus.PENDING)
    last_bill_date = Column(Date, nullable=True)
    last_sync_at = Column(TIMESTAMP(timezone=True), nullable=True)
    failure_reason = Column(Text, nullable=True)

    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default="now()")
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default="now()")

    def __repr__(self) -> str:
        return f"<Consumer {self.msedcl_consumer_id}>"
