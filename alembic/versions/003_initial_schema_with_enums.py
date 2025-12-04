"""Initial schema with ENUMs

Revision ID: 003
Revises: 002
Create Date: 2024-12-03 12:00:00.000000

"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# Import migration utilities
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from src.db.migration_utils import create_enum_type, drop_enum_type
from src.models.enums import ConsumerStatus, JobType, JobStatus, ErrorType

# revision identifiers, used by Alembic.
revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None


def upgrade() -> None:
    # Step 0: Ensure required extensions are available
    # gen_random_uuid() is available in PostgreSQL 13+ by default
    # For older versions, uncomment the line below:
    # op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')

    # Step 1: Create all ENUM types first
    create_enum_type(ConsumerStatus, "consumer_status_enum")
    create_enum_type(JobType, "job_type_enum")
    create_enum_type(JobStatus, "job_status_enum")
    create_enum_type(ErrorType, "error_type_enum")

    # Step 1.5: Create function for automatic updated_at timestamp
    op.execute("""
        CREATE OR REPLACE FUNCTION update_updated_at_column()
        RETURNS TRIGGER AS $$
        BEGIN
            NEW.updated_at = NOW();
            RETURN NEW;
        END;
        $$ language 'plpgsql';
    """)

    # Step 2: Drop old tables if they exist (from previous migrations)
    # This allows clean migration from old schema
    op.execute("DROP TABLE IF EXISTS failure_logs CASCADE")
    op.execute("DROP TABLE IF EXISTS jobs CASCADE")
    op.execute("DROP TABLE IF EXISTS consumer_sessions CASCADE")
    op.execute("DROP TABLE IF EXISTS bills CASCADE")
    op.execute("DROP TABLE IF EXISTS consumers CASCADE")
    op.execute("DROP TABLE IF EXISTS task_logs CASCADE")

    # Step 3: Create consumers table
    op.create_table(
        "consumers",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.func.gen_random_uuid(),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            unique=True,
            comment="Foreign key to auth.users (Supabase auth)",
        ),
        sa.Column(
            "msedcl_consumer_id",
            sa.String(50),
            nullable=False,
            unique=True,
            comment="MSEDCL consumer number",
        ),
        sa.Column(
            "login_name",
            sa.String(100),
            nullable=False,
            comment="MSEDCL portal login username",
        ),
        sa.Column(
            "password_encrypted",
            sa.Text,
            nullable=False,
            comment="Encrypted password for MSEDCL portal",
        ),
        sa.Column(
            "email_assigned",
            sa.String(255),
            nullable=False,
            comment="Email address assigned to this consumer account",
        ),
        sa.Column(
            "status",
            postgresql.ENUM(
                *[e.value for e in ConsumerStatus],
                name="consumer_status_enum",
                create_type=False,
            ),
            nullable=False,
            server_default=sa.text("'pending'"),
            comment="Consumer account status",
        ),
        sa.Column(
            "last_bill_date",
            sa.Date,
            nullable=True,
            comment="Date of the last bill downloaded",
        ),
        sa.Column(
            "last_sync_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=True,
            comment="Timestamp of last successful sync",
        ),
        sa.Column(
            "failure_reason",
            sa.Text,
            nullable=True,
            comment="Reason for failure if status is failed",
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            comment="Record creation timestamp",
        ),
        sa.Column(
            "updated_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            comment="Record last update timestamp",
        ),
        comment="Consumer accounts for MSEDCL bill automation",
    )
    op.create_index(
        op.f("ix_consumers_msedcl_consumer_id"),
        "consumers",
        ["msedcl_consumer_id"],
        unique=False,
    )
    # Create trigger for updated_at on consumers table
    op.execute("""
        CREATE TRIGGER update_consumers_updated_at
        BEFORE UPDATE ON consumers
        FOR EACH ROW
        EXECUTE FUNCTION update_updated_at_column();
    """)

    # Step 4: Create consumer_sessions table
    op.create_table(
        "consumer_sessions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.func.gen_random_uuid(),
        ),
        sa.Column(
            "consumer_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            unique=True,
            comment="Reference to consumer",
        ),
        sa.Column(
            "session_data",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="Playwright storage state (cookies, localStorage, sessionStorage)",
        ),
        sa.Column(
            "validated_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            comment="Timestamp when session was validated",
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            comment="Record creation timestamp",
        ),
        sa.ForeignKeyConstraint(
            ["consumer_id"],
            ["consumers.id"],
            ondelete="CASCADE",
        ),
        comment="Browser session storage for authenticated consumers",
    )

    # Step 5: Create bills table
    op.create_table(
        "bills",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.func.gen_random_uuid(),
        ),
        sa.Column(
            "consumer_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            comment="Reference to consumer",
        ),
        sa.Column(
            "bill_month",
            sa.Date,
            nullable=False,
            comment="First day of the billing month (YYYY-MM-01)",
        ),
        sa.Column(
            "bill_number", sa.String(50), nullable=True, comment="MSEDCL bill number"
        ),
        sa.Column(
            "amount", sa.Numeric(10, 2), nullable=True, comment="Bill amount in INR"
        ),
        sa.Column("due_date", sa.Date, nullable=True, comment="Bill due date"),
        sa.Column(
            "storage_path",
            sa.Text,
            nullable=False,
            comment="Path to bill PDF in cloud storage (e.g., R2)",
        ),
        sa.Column(
            "storage_url",
            sa.Text,
            nullable=True,
            comment="Presigned URL for bill PDF (regenerated on demand)",
        ),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Extra bill information (units, charges breakdown, etc.)",
        ),
        sa.Column(
            "downloaded_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            comment="Timestamp when bill was downloaded",
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            comment="Record creation timestamp",
        ),
        sa.ForeignKeyConstraint(
            ["consumer_id"],
            ["consumers.id"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "consumer_id", "bill_month", name="uq_bills_consumer_month"
        ),
        comment="Downloaded bills for consumers",
    )
    op.create_index(
        op.f("ix_bills_consumer_id"),
        "bills",
        ["consumer_id"],
        unique=False,
    )

    # Step 6: Create jobs table
    op.create_table(
        "jobs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.func.gen_random_uuid(),
        ),
        sa.Column(
            "type",
            postgresql.ENUM(
                *[e.value for e in JobType],
                name="job_type_enum",
                create_type=False,
            ),
            nullable=False,
            comment="Type of job (registration or sync)",
        ),
        sa.Column(
            "consumer_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            comment="Reference to consumer",
        ),
        sa.Column(
            "status",
            postgresql.ENUM(
                *[e.value for e in JobStatus],
                name="job_status_enum",
                create_type=False,
            ),
            nullable=False,
            server_default=sa.text("'pending'"),
            comment="Current job status",
        ),
        sa.Column(
            "priority",
            sa.Integer,
            nullable=False,
            server_default=sa.text("1"),
            comment="Job priority (higher = more important)",
        ),
        sa.Column(
            "attempt",
            sa.Integer,
            nullable=False,
            server_default=sa.text("0"),
            comment="Number of execution attempts",
        ),
        sa.Column(
            "retry_after",
            postgresql.TIMESTAMP(timezone=True),
            nullable=True,
            comment="Timestamp when job can be retried",
        ),
        sa.Column(
            "claimed_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=True,
            comment="Timestamp when job was claimed by worker",
        ),
        sa.Column(
            "claimed_by",
            sa.String(100),
            nullable=True,
            comment="Worker identifier that claimed job",
        ),
        sa.Column(
            "error_message",
            sa.Text,
            nullable=True,
            comment="Error message if job failed",
        ),
        sa.Column(
            "error_code",
            sa.String(50),
            nullable=True,
            comment="Error code for categorization",
        ),
        sa.Column(
            "bills_pending",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Array of bill months pending download",
        ),
        sa.Column(
            "bills_completed",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Array of bill months successfully downloaded",
        ),
        sa.Column(
            "started_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=True,
            comment="Timestamp when job execution started",
        ),
        sa.Column(
            "completed_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=True,
            comment="Timestamp when job execution completed",
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            comment="Record creation timestamp",
        ),
        sa.Column(
            "updated_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            comment="Record last update timestamp",
        ),
        sa.ForeignKeyConstraint(
            ["consumer_id"],
            ["consumers.id"],
            ondelete="CASCADE",
        ),
        comment="Background jobs for registration and bill synchronization",
    )
    op.create_index(
        op.f("ix_jobs_consumer_id"),
        "jobs",
        ["consumer_id"],
        unique=False,
    )
    # Create trigger for updated_at on jobs table
    op.execute("""
        CREATE TRIGGER update_jobs_updated_at
        BEFORE UPDATE ON jobs
        FOR EACH ROW
        EXECUTE FUNCTION update_updated_at_column();
    """)
    op.create_index(
        op.f("ix_jobs_status"),
        "jobs",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_jobs_priority"),
        "jobs",
        ["priority"],
        unique=False,
    )
    # Composite index for job queue queries (status, priority DESC, created_at ASC)
    op.execute("CREATE INDEX ix_jobs_queue ON jobs (status, priority DESC, created_at)")

    # Step 7: Create failure_logs table
    op.create_table(
        "failure_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.func.gen_random_uuid(),
        ),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            comment="Reference to job that failed",
        ),
        sa.Column(
            "consumer_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            comment="Reference to consumer",
        ),
        sa.Column(
            "error_type",
            postgresql.ENUM(
                *[e.value for e in ErrorType],
                name="error_type_enum",
                create_type=False,
            ),
            nullable=False,
            comment="Category of error",
        ),
        sa.Column(
            "error_code", sa.String(50), nullable=True, comment="Specific error code"
        ),
        sa.Column(
            "error_message",
            sa.Text,
            nullable=False,
            comment="Human-readable error message",
        ),
        sa.Column(
            "stack_trace",
            sa.Text,
            nullable=True,
            comment="Full stack trace if available",
        ),
        sa.Column(
            "context",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Additional context (step, url, screenshot_path, etc.)",
        ),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            comment="Record creation timestamp",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["consumer_id"],
            ["consumers.id"],
            ondelete="CASCADE",
        ),
        comment="Failure logs for debugging and monitoring",
    )


def downgrade() -> None:
    # Drop triggers first
    op.execute("DROP TRIGGER IF EXISTS update_jobs_updated_at ON jobs")
    op.execute("DROP TRIGGER IF EXISTS update_consumers_updated_at ON consumers")

    # Drop function
    op.execute("DROP FUNCTION IF EXISTS update_updated_at_column()")

    # Drop tables in reverse order (respecting foreign key constraints)
    op.drop_table("failure_logs")
    # Drop composite index before dropping jobs table
    op.execute("DROP INDEX IF EXISTS ix_jobs_queue")
    op.drop_table("jobs")
    op.drop_table("bills")
    op.drop_table("consumer_sessions")
    op.drop_table("consumers")

    # Drop ENUM types
    drop_enum_type("error_type_enum")
    drop_enum_type("job_status_enum")
    drop_enum_type("job_type_enum")
    drop_enum_type("consumer_status_enum")
