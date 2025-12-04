"""Bill schemas for API request/response validation"""

from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field, field_validator

from src.schemas.base import BaseSchema, UUIDMixin


def validate_bill_month(value: date) -> date:
    """Validator for bill_month: must be first day of month"""
    if value.day != 1:
        raise ValueError("bill_month must be the first day of the month")
    return value


def validate_amount(value: Decimal) -> Decimal:
    """Validator for amount: max 2 decimal places, positive"""
    if isinstance(value, str):
        value = Decimal(value)
    if value < 0:
        raise ValueError("amount must be positive")
    # Check decimal places (exponent < -2 means more than 2 decimal places)
    if value.as_tuple().exponent < -2:
        raise ValueError("amount must have at most 2 decimal places")
    return value


class BillResponse(BaseSchema, UUIDMixin):
    """Schema for bill response"""

    bill_month: date
    bill_number: Optional[str] = None
    amount: Optional[Decimal] = None
    due_date: Optional[date] = None
    download_url: str = Field(..., description="Storage URL for the bill PDF")
    downloaded_at: datetime

    @field_validator("bill_month")
    @classmethod
    def validate_bill_month(cls, v: date) -> date:
        """Validate bill_month is first day of month"""
        return validate_bill_month(v)

    @field_validator("amount", mode="before")
    @classmethod
    def validate_amount_field(cls, v: Optional[Decimal]) -> Optional[Decimal]:
        """Validate amount if provided"""
        if v is None:
            return None
        return validate_amount(v)


class BillListResponse(BaseSchema):
    """Schema for bill list response"""

    bills: list[BillResponse]
    total: int


class BillCreate(BaseSchema):
    """Schema for creating a bill (internal use)"""

    consumer_id: UUID
    bill_number: str
    bill_date: datetime
    due_date: datetime
    billing_period_start: datetime
    billing_period_end: datetime
    energy_charges: Decimal
    fixed_charges: Decimal
    taxes: Decimal
    total_amount: Decimal
    previous_reading: Optional[int] = None
    current_reading: Optional[int] = None
    units_consumed: Optional[int] = None
    status: str = "pending"
