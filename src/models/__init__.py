"""SQLAlchemy Core tables and metadata exports"""

# SQLAlchemy Core metadata and tables
from src.models.tables import (
    metadata,
    consumers,
    consumer_sessions,
    bills,
    jobs,
    failure_logs,
)

# ENUMs
from src.models.enums import ConsumerStatus, JobType, JobStatus, ErrorType

__all__ = [
    # Metadata (required for Alembic)
    "metadata",
    # Tables
    "consumers",
    "consumer_sessions",
    "bills",
    "jobs",
    "failure_logs",
    # ENUMs
    "ConsumerStatus",
    "JobType",
    "JobStatus",
    "ErrorType",
]
