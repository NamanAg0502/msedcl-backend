"""Consumer model"""

from datetime import datetime
from sqlalchemy import Column, String, DateTime, Integer, Boolean
from sqlalchemy.dialects.postgresql import UUID
import uuid

from src.db.base import Base


class Consumer(Base):
    """MSEDCL Consumer model"""

    __tablename__ = "consumers"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    consumer_number = Column(String(50), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    service_address = Column(String(500), nullable=True)
    phone = Column(String(20), nullable=True)
    email = Column(String(255), nullable=True)

    # MSEDCL portal credentials (encrypted in production)
    username = Column(String(255), nullable=False)
    password = Column(String(255), nullable=False)  # Should be encrypted

    # Status tracking
    is_active = Column(Boolean, default=True, nullable=False)
    last_bill_date = Column(DateTime, nullable=True)
    last_login_attempt = Column(DateTime, nullable=True)
    login_failure_count = Column(Integer, default=0, nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    def __repr__(self) -> str:
        return f"<Consumer {self.consumer_number}>"
