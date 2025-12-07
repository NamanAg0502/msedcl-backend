"""Task execution log model"""

from datetime import datetime
from sqlalchemy import Column, String, DateTime, ForeignKey, Text, Float, Integer
from sqlalchemy.dialects.postgresql import UUID, JSONB
import uuid

from src.db.base import Base
from src.core.config import settings


class TaskLog(Base):
    """Task execution log for automation tracking"""

    __tablename__ = "task_logs"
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
        nullable=True,
        index=True,
    )

    # Task information
    task_type = Column(
        String(50), nullable=False, index=True
    )  # login, fetch_bill, download_pdf, etc.
    status = Column(String(20), nullable=False, index=True)  # running, success, failed

    # Execution details
    start_time = Column(DateTime, default=datetime.utcnow, nullable=False)
    end_time = Column(DateTime, nullable=True)
    duration_seconds = Column(Float, nullable=True)

    # Error tracking
    error_message = Column(Text, nullable=True)
    error_type = Column(String(100), nullable=True)
    retry_count = Column(Integer, default=0, nullable=False)

    # Results
    result_data = Column(JSONB, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    def __repr__(self) -> str:
        return f"<TaskLog {self.task_type} - {self.status}>"
