"""SQLAlchemy Core schema with ENUMs

Revision ID: 002
Revises: 001
Create Date: 2024-12-03

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None


def upgrade() -> None:
    # Create ENUM types
    consumer_status_enum = postgresql.ENUM("active", "inactive", "suspended", "pending_verification", "blocked", name="consumer_status_enum")
    consumer_status_enum.create(op.get_bind(), checkfirst=True)

    job_type_enum = postgresql.ENUM("login", "fetch_bill", "download_pdf", "extract_data", "ocr_process", "store_bill", name="job_type_enum")
    job_type_enum.create(op.get_bind(), checkfirst=True)

    job_status_enum = postgresql.ENUM("pending", "running", "success", "failed", "retry", "cancelled", name="job_status_enum")
    job_status_enum.create(op.get_bind(), checkfirst=True)

    error_type_enum = postgresql.ENUM(
        "network_error",
        "login_error",
        "parsing_error",
        "ocr_error",
        "storage_error",
        "validation_error",
        "unknown_error",
        "timeout_error",
        name="error_type_enum",
    )
    error_type_enum.create(op.get_bind(), checkfirst=True)

    # Update consumers table - add status column with ENUM
    with op.batch_alter_table("consumers", schema=None) as batch_op:
        batch_op.add_column(sa.Column("status", postgresql.ENUM("active", "inactive", "suspended", "pending_verification", "blocked", name="consumer_status_enum"), nullable=False, server_default="active"))

    # Create consumer_sessions table
    op.create_table(
        "consumer_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False, server_default=sa.func.gen_random_uuid()),
        sa.Column("consumer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("session_token", sa.String(500), nullable=True),
        sa.Column("cookies_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("user_agent", sa.String(500), nullable=True),
        sa.Column("ip_address", sa.String(50), nullable=True),
        sa.Column("login_time", sa.DateTime(), nullable=True),
        sa.Column("last_activity", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["consumer_id"], ["consumers.id"], ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_consumer_sessions_consumer_id"), "consumer_sessions", ["consumer_id"], unique=False)
    op.create_index(op.f("ix_consumer_sessions_is_active"), "consumer_sessions", ["is_active"], unique=False)

    # Create jobs table
    op.create_table(
        "jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False, server_default=sa.func.gen_random_uuid()),
        sa.Column("consumer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("bill_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("job_type", postgresql.ENUM("login", "fetch_bill", "download_pdf", "extract_data", "ocr_process", "store_bill", name="job_type_enum"), nullable=False),
        sa.Column("status", postgresql.ENUM("pending", "running", "success", "failed", "retry", "cancelled", name="job_status_enum"), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("start_time", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("end_time", sa.DateTime(), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("max_retries", sa.Integer(), nullable=False, server_default=sa.text("3")),
        sa.Column("result_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["bill_id"], ["bills.id"], ),
        sa.ForeignKeyConstraint(["consumer_id"], ["consumers.id"], ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_jobs_bill_id"), "jobs", ["bill_id"], unique=False)
    op.create_index(op.f("ix_jobs_consumer_id"), "jobs", ["consumer_id"], unique=False)
    op.create_index(op.f("ix_jobs_job_type"), "jobs", ["job_type"], unique=False)
    op.create_index(op.f("ix_jobs_priority"), "jobs", ["priority"], unique=False)
    op.create_index(op.f("ix_jobs_status"), "jobs", ["status"], unique=False)

    # Create failure_logs table
    op.create_table(
        "failure_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False, server_default=sa.func.gen_random_uuid()),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("consumer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "error_type",
            postgresql.ENUM("network_error", "login_error", "parsing_error", "ocr_error", "storage_error", "validation_error", "unknown_error", "timeout_error", name="error_type_enum"),
            nullable=False,
        ),
        sa.Column("error_message", sa.Text(), nullable=False),
        sa.Column("error_code", sa.String(100), nullable=True),
        sa.Column("stack_trace", sa.Text(), nullable=True),
        sa.Column("context_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("severity", sa.String(20), nullable=False, server_default="error"),
        sa.Column("resolved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["consumer_id"], ["consumers.id"], ),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_failure_logs_consumer_id"), "failure_logs", ["consumer_id"], unique=False)
    op.create_index(op.f("ix_failure_logs_created_at"), "failure_logs", ["created_at"], unique=False)
    op.create_index(op.f("ix_failure_logs_error_type"), "failure_logs", ["error_type"], unique=False)
    op.create_index(op.f("ix_failure_logs_job_id"), "failure_logs", ["job_id"], unique=False)
    op.create_index(op.f("ix_failure_logs_resolved"), "failure_logs", ["resolved"], unique=False)

    # Update bills table - add index on bill_date if not exists
    with op.batch_alter_table("bills", schema=None) as batch_op:
        batch_op.create_index("ix_bills_bill_date", ["bill_date"], unique=False)


def downgrade() -> None:
    # Drop failure_logs table
    op.drop_index(op.f("ix_failure_logs_resolved"), table_name="failure_logs")
    op.drop_index(op.f("ix_failure_logs_job_id"), table_name="failure_logs")
    op.drop_index(op.f("ix_failure_logs_error_type"), table_name="failure_logs")
    op.drop_index(op.f("ix_failure_logs_created_at"), table_name="failure_logs")
    op.drop_index(op.f("ix_failure_logs_consumer_id"), table_name="failure_logs")
    op.drop_table("failure_logs")

    # Drop jobs table
    op.drop_index(op.f("ix_jobs_priority"), table_name="jobs")
    op.drop_index(op.f("ix_jobs_status"), table_name="jobs")
    op.drop_index(op.f("ix_jobs_job_type"), table_name="jobs")
    op.drop_index(op.f("ix_jobs_consumer_id"), table_name="jobs")
    op.drop_index(op.f("ix_jobs_bill_id"), table_name="jobs")
    op.drop_table("jobs")

    # Drop consumer_sessions table
    op.drop_index(op.f("ix_consumer_sessions_is_active"), table_name="consumer_sessions")
    op.drop_index(op.f("ix_consumer_sessions_consumer_id"), table_name="consumer_sessions")
    op.drop_table("consumer_sessions")

    # Remove status column from consumers table
    with op.batch_alter_table("consumers", schema=None) as batch_op:
        batch_op.drop_column("status")

    # Drop ENUM types
    op.execute('DROP TYPE IF EXISTS error_type_enum')
    op.execute('DROP TYPE IF EXISTS job_status_enum')
    op.execute('DROP TYPE IF EXISTS job_type_enum')
    op.execute('DROP TYPE IF EXISTS consumer_status_enum')
