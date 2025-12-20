"""SQLAlchemy Core tables and metadata exports"""

# SQLAlchemy Core metadata and tables
# ENUMs
from src.models.enums import ConsumerStatus, ErrorType, JobStatus, JobType
from src.models.tables import (
    bill_parsed_data,
    bills,
    consumers,
    failure_logs,
    jobs,
    metadata,
)

__all__ = [
    # Metadata (required for Alembic)
    "metadata",
    # Tables
    "consumers",
    "bills",
    "jobs",
    "failure_logs",
    "bill_parsed_data",
    # ENUMs
    "ConsumerStatus",
    "JobType",
    "JobStatus",
    "ErrorType",
]
