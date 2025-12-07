from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional


class RegisterRequest(BaseModel):
    """Register HTTP request schema."""

    consumer_number: str = Field(..., description="MSEDCL consumer number")


class RegisterResponse(BaseModel):
    """Register HTTP response schema."""

    success: bool = Field(..., description="Whether registration was successful")
    message: str = Field(..., description="Response message")
    consumer_id: Optional[str] = Field(
        None, description="Consumer ID if registration successful"
    )
    timestamp: datetime = Field(
        default_factory=datetime.utcnow, description="Response timestamp"
    )
