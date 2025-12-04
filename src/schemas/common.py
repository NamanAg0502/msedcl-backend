"""Common schemas for API request/response validation"""

from datetime import datetime
from typing import Generic, TypeVar, Optional
from pydantic import BaseModel, Field, computed_field

from src.schemas.base import BaseSchema

# Generic type for paginated response items
T = TypeVar("T")


class PaginationParams(BaseModel):
    """Pagination parameters for list endpoints"""

    page: int = Field(default=1, ge=1, description="Page number (1-indexed)")
    per_page: int = Field(
        default=20, ge=1, le=100, description="Number of items per page (1-100)"
    )


class PaginatedResponse(BaseSchema, Generic[T]):
    """Generic paginated response wrapper"""

    items: list[T]
    total: int
    page: int
    per_page: int

    @computed_field
    @property
    def pages(self) -> int:
        """Calculate total number of pages"""
        if self.per_page <= 0:
            return 0
        return (self.total + self.per_page - 1) // self.per_page


class ErrorResponse(BaseSchema):
    """Standard error response"""

    error: str
    error_code: str
    details: Optional[dict] = None


class HealthResponse(BaseSchema):
    """Health check response"""

    status: str = Field(
        ..., description="Service status (healthy, degraded, unhealthy)"
    )
    database: bool = Field(..., description="Database connectivity status")
    storage: bool = Field(..., description="Storage connectivity status")
    timestamp: datetime = Field(..., description="Health check timestamp")
