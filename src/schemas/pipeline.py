"""Pipeline schemas for request/response models."""

from datetime import datetime
from enum import Enum
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field


class PipelineStatus(str, Enum):
    """Pipeline processing status."""

    # Consumer not found, registration needed
    NEW = "new"

    # Registration job created, waiting for worker
    REGISTRATION_PENDING = "registration_pending"

    # Registration in progress
    REGISTRATION_IN_PROGRESS = "registration_in_progress"

    # Registration failed
    REGISTRATION_FAILED = "registration_failed"

    # Consumer active, bills being downloaded
    DOWNLOADING = "downloading"

    # Bills downloaded, ready for parsing
    READY_TO_PARSE = "ready_to_parse"

    # Parsing in progress
    PARSING = "parsing"

    # All bills parsed, CSV ready
    COMPLETED = "completed"

    # No bills found for consumer
    NO_BILLS = "no_bills"


class ProcessBillsRequest(BaseModel):
    """Request to process bills for a consumer."""

    consumer_number: str = Field(
        ...,
        description="MSEDCL consumer number (12 digits)",
        min_length=12,
        max_length=12,
        examples=["110019003442"],
    )
    force_reparse: bool = Field(
        False,
        description="Re-parse bills even if already parsed",
    )

    class Config:
        json_schema_extra = {
            "example": {
                "consumer_number": "110019003442",
                "force_reparse": False,
            }
        }


class BillSummary(BaseModel):
    """Summary of a parsed bill."""

    bill_id: UUID
    bill_month: Optional[str] = None
    amount: Optional[float] = None
    parsing_status: str
    fields_extracted: Optional[int] = None


class ProcessBillsResponse(BaseModel):
    """Response from bill processing pipeline."""

    # Status
    status: PipelineStatus
    message: str

    # Consumer info
    consumer_id: Optional[UUID] = None
    consumer_number: str

    # Job info (for async operations)
    job_id: Optional[UUID] = None
    job_status: Optional[str] = None

    # Bill counts
    bills_total: int = 0
    bills_downloaded: int = 0
    bills_parsed: int = 0
    bills_failed: int = 0

    # Export info
    csv_download_url: Optional[str] = None
    csv_file_size: Optional[int] = None

    # Metadata
    latest_bill_month: Optional[str] = None
    total_fields_extracted: int = 0
    timestamp: datetime = Field(default_factory=datetime.utcnow)

    class Config:
        json_schema_extra = {
            "example": {
                "status": "completed",
                "message": "Successfully parsed 12 bills. CSV ready for download.",
                "consumer_id": "666f8a51-cf1e-4df5-96b4-4ea82ce6a5e4",
                "consumer_number": "110019003442",
                "job_id": None,
                "job_status": None,
                "bills_total": 12,
                "bills_downloaded": 12,
                "bills_parsed": 12,
                "bills_failed": 0,
                "csv_download_url": "https://storage.example.com/exports/110019003442/bills_20241214.csv",
                "csv_file_size": 45678,
                "latest_bill_month": "Dec-2024",
                "total_fields_extracted": 2148,
                "timestamp": "2024-12-14T03:45:00Z",
            }
        }
