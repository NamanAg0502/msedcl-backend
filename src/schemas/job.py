"""Job schemas for API request/response validation"""

from datetime import datetime
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field

from src.schemas.base import BaseSchema, TimestampMixin, UUIDMixin
from src.models.enums import JobType, JobStatus


# Re-export enums for convenience
__all__ = [
    "JobType",
    "JobStatus",
    "JobCreate",
    "JobResponse",
    "JobDetailResponse",
]


class JobResponse(BaseSchema, UUIDMixin, TimestampMixin):
    """Schema for job response"""

    type: JobType
    status: JobStatus
    priority: int
    attempt: int
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class JobDetailResponse(JobResponse):
    """Detailed job response with additional fields"""

    consumer_id: UUID
    retry_after: Optional[datetime] = None
    claimed_by: Optional[str] = None
    bills_pending: Optional[list[str]] = None
    bills_completed: Optional[list[str]] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class JobCreate(BaseModel):
    """Internal schema for creating a job (not for API)"""

    type: JobType
    consumer_id: UUID
    priority: int = Field(
        default=1, ge=1, description="Job priority (higher = more important)"
    )
