"""Initial database schema

Revision ID: 001
Revises:
Create Date: 2024-12-03

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None


def upgrade() -> None:
    # Create EXTENSION for UUID
    op.execute('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"')

    # Create consumers table
    op.create_table(
        "consumers",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False, server_default=sa.func.uuid_generate_v4()),
        sa.Column("consumer_number", sa.String(50), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("service_address", sa.String(500), nullable=True),
        sa.Column("phone", sa.String(20), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("username", sa.String(255), nullable=False),
        sa.Column("password", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_bill_date", sa.DateTime(), nullable=True),
        sa.Column("last_login_attempt", sa.DateTime(), nullable=True),
        sa.Column("login_failure_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("consumer_number"),
    )
    op.create_index(op.f("ix_consumers_consumer_number"), "consumers", ["consumer_number"], unique=False)

    # Create bills table
    op.create_table(
        "bills",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False, server_default=sa.func.uuid_generate_v4()),
        sa.Column("consumer_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("bill_number", sa.String(50), nullable=False),
        sa.Column("bill_date", sa.DateTime(), nullable=False),
        sa.Column("due_date", sa.DateTime(), nullable=False),
        sa.Column("billing_period_start", sa.DateTime(), nullable=False),
        sa.Column("billing_period_end", sa.DateTime(), nullable=False),
        sa.Column("energy_charges", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("fixed_charges", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("taxes", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("total_amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("previous_reading", sa.Integer(), nullable=True),
        sa.Column("current_reading", sa.Integer(), nullable=True),
        sa.Column("units_consumed", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("pdf_url", sa.String(500), nullable=True),
        sa.Column("pdf_size", sa.Integer(), nullable=True),
        sa.Column("raw_data", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["consumer_id"], ["consumers.id"], ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bill_number"),
    )
    op.create_index(op.f("ix_bills_bill_number"), "bills", ["bill_number"], unique=False)
    op.create_index(op.f("ix_bills_consumer_id"), "bills", ["consumer_id"], unique=False)

    # Create task_logs table
    op.create_table(
        "task_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False, server_default=sa.func.uuid_generate_v4()),
        sa.Column("consumer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("task_type", sa.String(50), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("start_time", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("end_time", sa.DateTime(), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("error_type", sa.String(100), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("result_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["consumer_id"], ["consumers.id"], ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_task_logs_consumer_id"), "task_logs", ["consumer_id"], unique=False)
    op.create_index(op.f("ix_task_logs_task_type"), "task_logs", ["task_type"], unique=False)
    op.create_index(op.f("ix_task_logs_status"), "task_logs", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_task_logs_status"), table_name="task_logs")
    op.drop_index(op.f("ix_task_logs_task_type"), table_name="task_logs")
    op.drop_index(op.f("ix_task_logs_consumer_id"), table_name="task_logs")
    op.drop_table("task_logs")
    op.drop_index(op.f("ix_bills_consumer_id"), table_name="bills")
    op.drop_index(op.f("ix_bills_bill_number"), table_name="bills")
    op.drop_table("bills")
    op.drop_index(op.f("ix_consumers_consumer_number"), table_name="consumers")
    op.drop_table("consumers")
    op.execute('DROP EXTENSION IF NOT EXISTS "uuid-ossp"')
