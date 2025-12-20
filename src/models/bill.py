"""Bill model"""

from datetime import datetime
from decimal import Decimal
from sqlalchemy import (
    Column,
    String,
    DateTime,
    ForeignKey,
    Numeric,
    Text,
    Integer,
    Boolean,
)
from sqlalchemy.dialects.postgresql import UUID
import uuid

from src.db.base import Base
from src.core.config import settings


class Bill(Base):
    """MSEDCL Bill model"""

    __tablename__ = "bills"
    __table_args__ = (
        {"schema": settings.DATABASE_SCHEMA}
        if settings.DATABASE_SCHEMA != "public"
        else None
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    consumer_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            f"{settings.DATABASE_SCHEMA}.consumers.id"
            if settings.DATABASE_SCHEMA != "public"
            else "consumers.id"
        ),
        nullable=False,
        index=True,
    )

    # Bill information
    bill_number = Column(String(50), unique=True, nullable=False, index=True)
    bill_date = Column(DateTime, nullable=False)
    due_date = Column(DateTime, nullable=False)

    # Billing period
    billing_period_start = Column(DateTime, nullable=False)
    billing_period_end = Column(DateTime, nullable=False)

    # Amounts
    energy_charges = Column(Numeric(10, 2), nullable=False)
    fixed_charges = Column(Numeric(10, 2), nullable=False)
    taxes = Column(Numeric(10, 2), nullable=False)
    total_amount = Column(Numeric(10, 2), nullable=False)

    # Readings
    previous_reading = Column(Integer, nullable=True)
    current_reading = Column(Integer, nullable=True)
    units_consumed = Column(Integer, nullable=True)

    # Status
    status = Column(
        String(20), default="pending", nullable=False
    )  # pending, processed, failed, downloaded

    # Parsing status
    parsing_status = Column(
        String(20), default="pending", nullable=False, index=True
    )  # pending, processing, completed, failed

    # PDF storage
    pdf_url = Column(String(500), nullable=True)  # Cloudflare R2 URL
    pdf_size = Column(Integer, nullable=True)

    # Metadata
    raw_data = Column(Text, nullable=True)  # JSON data extracted from bill
    notes = Column(Text, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    def __repr__(self) -> str:
        return f"<Bill {self.bill_number}>"
