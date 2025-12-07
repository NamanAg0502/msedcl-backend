"""SQLAlchemy Core table definitions for MSEDCL automation system"""

from sqlalchemy import (
    Table,
    Column,
    String,
    Integer,
    DateTime,
    Date,
    Text,
    Numeric,
    ForeignKey,
    UniqueConstraint,
    Index,
    text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB, TIMESTAMP, ENUM

from src.db.base import metadata
from src.models.enums import ConsumerStatus, JobType, JobStatus, ErrorType


# ============================================================================
# CONSUMERS TABLE
# ============================================================================

consumers = Table(
    "consumers",
    metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    ),
    Column(
        "msedcl_consumer_id",
        String(50),
        nullable=False,
        unique=True,
        index=True,
        comment="MSEDCL consumer number",
    ),
    Column(
        "login_name",
        String(100),
        nullable=False,
        unique=True,
        comment="MSEDCL portal login username",
    ),
    Column(
        "password_encrypted",
        Text,
        nullable=False,
        comment="Encrypted password for MSEDCL portal",
    ),
    Column(
        "email_assigned",
        String(255),
        nullable=False,
        unique=True,
        index=True,
        comment="Email address assigned to this consumer account",
    ),
    Column(
        "mobile_number",
        String(20),
        nullable=True,
        comment="Mobile number for consumer account",
    ),
    Column(
        "status",
        ENUM(ConsumerStatus, name="consumer_status_enum", create_type=False),
        nullable=False,
        server_default=text("'pending'"),
        comment="Consumer account status",
    ),
    Column(
        "last_bill_date",
        Date,
        nullable=True,
        comment="Date of the last bill downloaded",
    ),
    Column(
        "last_sync_at",
        TIMESTAMP(timezone=True),
        nullable=True,
        comment="Timestamp of last successful sync",
    ),
    Column(
        "failure_reason",
        Text,
        nullable=True,
        comment="Reason for failure if status is failed",
    ),
    Column(
        "created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Record creation timestamp",
    ),
    Column(
        "updated_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
        comment="Record last update timestamp",
    ),
    comment="Consumer accounts for MSEDCL bill automation",
)


# ============================================================================
# CONSUMER SESSIONS TABLE
# ============================================================================

consumer_sessions = Table(
    "consumer_sessions",
    metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    ),
    Column(
        "consumer_id",
        UUID(as_uuid=True),
        ForeignKey("consumers.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        comment="Reference to consumer",
    ),
    Column(
        "session_data",
        JSONB,
        nullable=False,
        comment="Playwright storage state (cookies, localStorage, sessionStorage)",
    ),
    Column(
        "validated_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        comment="Timestamp when session was validated",
    ),
    Column(
        "created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Record creation timestamp",
    ),
    comment="Browser session storage for authenticated consumers",
)


# ============================================================================
# BILLS TABLE
# ============================================================================

bills = Table(
    "bills",
    metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    ),
    Column(
        "consumer_id",
        UUID(as_uuid=True),
        ForeignKey("consumers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Reference to consumer",
    ),
    Column(
        "bill_month",
        Date,
        nullable=False,
        comment="First day of the billing month (YYYY-MM-01)",
    ),
    Column("bill_number", String(50), nullable=True, comment="MSEDCL bill number"),
    Column("amount", Numeric(10, 2), nullable=True, comment="Bill amount in INR"),
    Column("due_date", Date, nullable=True, comment="Bill due date"),
    Column(
        "storage_path",
        Text,
        nullable=False,
        comment="Path to bill PDF in cloud storage (e.g., R2)",
    ),
    Column(
        "storage_url",
        Text,
        nullable=True,
        comment="Presigned URL for bill PDF (regenerated on demand)",
    ),
    Column(
        "metadata",
        JSONB,
        nullable=True,
        comment="Extra bill information (units, charges breakdown, etc.)",
    ),
    Column(
        "downloaded_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Timestamp when bill was downloaded",
    ),
    Column(
        "created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Record creation timestamp",
    ),
    UniqueConstraint("consumer_id", "bill_month", name="uq_bills_consumer_month"),
    comment="Downloaded bills for consumers",
)


# ============================================================================
# JOBS TABLE
# ============================================================================

jobs = Table(
    "jobs",
    metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    ),
    Column(
        "type",
        ENUM('registration', 'sync', name="job_type_enum", create_type=False),
        nullable=False,
        comment="Type of job (registration or sync)",
    ),
    Column(
        "consumer_id",
        UUID(as_uuid=True),
        ForeignKey("consumers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Reference to consumer",
    ),
    Column(
        "status",
        ENUM('pending', 'processing', 'waiting_retry', 'completed', 'failed', 'failed_permanent', name="job_status_enum", create_type=False),
        nullable=False,
        server_default=text("'pending'"),
        index=True,
        comment="Current job status",
    ),
    Column(
        "priority",
        Integer,
        nullable=False,
        server_default=text("1"),
        index=True,
        comment="Job priority (higher = more important)",
    ),
    Column(
        "attempt",
        Integer,
        nullable=False,
        server_default=text("0"),
        comment="Number of execution attempts",
    ),
    Column(
        "retry_after",
        TIMESTAMP(timezone=True),
        nullable=True,
        comment="Timestamp when job can be retried",
    ),
    Column(
        "claimed_at",
        TIMESTAMP(timezone=True),
        nullable=True,
        comment="Timestamp when job was claimed by worker",
    ),
    Column(
        "claimed_by",
        String(100),
        nullable=True,
        comment="Worker identifier that claimed job",
    ),
    Column("error_message", Text, nullable=True, comment="Error message if job failed"),
    Column(
        "error_code", String(50), nullable=True, comment="Error code for categorization"
    ),
    Column(
        "bills_pending",
        JSONB,
        nullable=True,
        comment="Array of bill months pending download",
    ),
    Column(
        "bills_completed",
        JSONB,
        nullable=True,
        comment="Array of bill months successfully downloaded",
    ),
    Column(
        "started_at",
        TIMESTAMP(timezone=True),
        nullable=True,
        comment="Timestamp when job execution started",
    ),
    Column(
        "completed_at",
        TIMESTAMP(timezone=True),
        nullable=True,
        comment="Timestamp when job execution completed",
    ),
    Column(
        "created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Record creation timestamp",
    ),
    Column(
        "updated_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
        comment="Record last update timestamp",
    ),
    Index(
        "ix_jobs_queue",
        "status",
        text("priority DESC"),
        "created_at",
    ),
    comment="Background jobs for registration and bill synchronization",
)


# ============================================================================
# FAILURE LOGS TABLE
# ============================================================================

failure_logs = Table(
    "failure_logs",
    metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    ),
    Column(
        "job_id",
        UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        comment="Reference to job that failed",
    ),
    Column(
        "consumer_id",
        UUID(as_uuid=True),
        ForeignKey("consumers.id", ondelete="CASCADE"),
        nullable=False,
        comment="Reference to consumer",
    ),
    Column(
        "error_type",
        ENUM(ErrorType, name="error_type_enum", create_type=False),
        nullable=False,
        comment="Category of error",
    ),
    Column("error_code", String(50), nullable=True, comment="Specific error code"),
    Column(
        "error_message", Text, nullable=False, comment="Human-readable error message"
    ),
    Column("stack_trace", Text, nullable=True, comment="Full stack trace if available"),
    Column(
        "context",
        JSONB,
        nullable=True,
        comment="Additional context (step, url, screenshot_path, etc.)",
    ),
    Column(
        "created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Record creation timestamp",
    ),
    comment="Failure logs for debugging and monitoring",
)


# Export all tables
__all__ = [
    "metadata",
    "consumers",
    "consumer_sessions",
    "bills",
    "jobs",
    "failure_logs",
]
