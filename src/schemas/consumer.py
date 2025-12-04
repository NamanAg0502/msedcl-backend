"""Consumer schemas for API request/response validation"""

from datetime import date, datetime
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field, field_validator

from src.schemas.base import BaseSchema, UUIDMixin
from src.models.enums import ConsumerStatus


# Re-export enum for convenience
__all__ = [
    "ConsumerStatus",
    "ConsumerCreate",
    "ConsumerUpdate",
    "ConsumerResponse",
    "ConsumerDetailResponse",
]


def validate_msedcl_consumer_id(value: str) -> str:
    """Validator for msedcl_consumer_id: alphanumeric only, strip whitespace, uppercase"""
    if not value:
        raise ValueError("msedcl_consumer_id cannot be empty")
    # Strip whitespace
    value = value.strip()
    # Check alphanumeric
    if not value.isalnum():
        raise ValueError("msedcl_consumer_id must be alphanumeric")
    # Convert to uppercase
    return value.upper()


class ConsumerCreate(BaseSchema):
    """Schema for creating a consumer"""

    msedcl_consumer_id: str = Field(
        ...,
        min_length=5,
        max_length=50,
        description="MSEDCL consumer number (alphanumeric, 5-50 chars)",
    )
    user_id: UUID = Field(..., description="User ID from auth system")

    @field_validator("msedcl_consumer_id", mode="before")
    @classmethod
    def validate_consumer_id(cls, v: str) -> str:
        """Validate and normalize msedcl_consumer_id"""
        return validate_msedcl_consumer_id(v)


class ConsumerResponse(BaseSchema, UUIDMixin):
    """Schema for consumer response"""

    msedcl_consumer_id: str
    status: ConsumerStatus
    last_bill_date: Optional[date] = None
    last_sync_at: Optional[datetime] = None
    created_at: datetime


class ConsumerDetailResponse(ConsumerResponse):
    """Detailed consumer response with additional counts"""

    bills_count: int = Field(
        default=0, description="Total number of bills for this consumer"
    )
    pending_jobs_count: int = Field(
        default=0, description="Number of pending/processing jobs for this consumer"
    )


class ConsumerUpdate(BaseSchema):
    """Schema for updating a consumer (all fields optional)"""

    name: Optional[str] = None
    service_address: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None
    is_active: Optional[bool] = None
