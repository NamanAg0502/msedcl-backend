"""Task/Job schemas"""

from datetime import datetime
from enum import Enum as PyEnum
from typing import Any, Optional
from uuid import UUID
from pydantic import BaseModel, Field, field_validator

from src.schemas.base import BaseSchema, TimestampMixin, UUIDMixin


class JobType(str, PyEnum):
    """Job type enumeration - must match DB models/enums.py"""

    LOGIN = "login"
    FETCH_BILL = "fetch_bill"
    DOWNLOAD_PDF = "download_pdf"
    EXTRACT_DATA = "extract_data"
    OCR_PROCESS = "ocr_process"
    STORE_BILL = "store_bill"


class JobStatus(str, PyEnum):
    """Job status enumeration - must match DB models/enums.py"""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    RETRY = "retry"
    CANCELLED = "cancelled"


class JobCreate(BaseSchema):
    """Job creation schema"""

    consumer_id: Optional[UUID] = None
    task_type: JobType
    status: JobStatus = JobStatus.PENDING


class JobResponse(BaseSchema, TimestampMixin, UUIDMixin):
    """Job response schema"""

    consumer_id: Optional[UUID] = None
    task_type: JobType
    status: JobStatus
    start_time: datetime
    end_time: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    error_message: Optional[str] = None
    error_type: Optional[str] = None
    retry_count: int = 0


class JobDetailResponse(JobResponse):
    """Detailed job response with result data"""

    result_data: Optional[dict[str, Any]] = None


# Legacy alias for backwards compatibility
class TaskLogResponse(JobResponse):
    """Task log response schema (legacy)"""

    pass
