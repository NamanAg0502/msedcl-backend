from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional


class LoginRequest(BaseModel):
    """Login HTTP request schema."""

    login_name: str = Field(..., description="Login username")
    password: str = Field(..., description="Login password")


class LoginResponse(BaseModel):
    """Login HTTP response schema."""

    success: bool = Field(..., description="Whether login was successful")
    message: str = Field(..., description="Response message")
    session_id: Optional[str] = Field(
        None, description="Session ID if login successful"
    )
    timestamp: datetime = Field(
        default_factory=datetime.utcnow, description="Response timestamp"
    )
