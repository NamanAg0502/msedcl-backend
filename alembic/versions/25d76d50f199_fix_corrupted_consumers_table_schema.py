"""Fix corrupted consumers table schema

Revision ID: 25d76d50f199
Revises: 4d4f47d678c7
Create Date: 2025-12-06 01:52:26.638475

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '25d76d50f199'
down_revision: Union[str, None] = '4d4f47d678c7'
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None


def upgrade() -> None:
    # Drop all dependent tables first (due to ForeignKey constraints)
    op.drop_table('failure_logs')
    op.drop_table('consumer_sessions')
    op.drop_index('ix_jobs_consumer_id', table_name='jobs')
    op.drop_index('ix_jobs_priority', table_name='jobs')
    op.drop_index('ix_jobs_queue', table_name='jobs')
    op.drop_index('ix_jobs_status', table_name='jobs')
    op.drop_table('jobs')
    op.drop_index('ix_bills_bill_number', table_name='bills')
    op.drop_index('ix_bills_consumer_id', table_name='bills')
    op.drop_table('bills')
    op.drop_index('ix_task_logs_consumer_id', table_name='task_logs')
    op.drop_index('ix_task_logs_status', table_name='task_logs')
    op.drop_index('ix_task_logs_task_type', table_name='task_logs')
    op.drop_table('task_logs')
    op.drop_index('ix_consumers_consumer_number', table_name='consumers')
    op.drop_index('ix_consumers_email_assigned', table_name='consumers')
    op.drop_index('ix_consumers_login_name', table_name='consumers')
    op.drop_table('consumers')

    # Recreate consumers table with correct schema (including server_default for id)
    op.create_table('consumers',
        sa.Column('id', postgresql.UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('msedcl_consumer_id', sa.VARCHAR(length=50), nullable=False, unique=True, index=True),
        sa.Column('login_name', sa.VARCHAR(length=100), nullable=False, unique=True, index=True),
        sa.Column('password_encrypted', sa.TEXT(), nullable=False),
        sa.Column('email_assigned', sa.VARCHAR(length=255), nullable=False, unique=True, index=True),
        sa.Column('status', postgresql.ENUM('pending', 'active', 'suspended', 'failed', name='consumer_status_enum', create_type=False), nullable=False, server_default=sa.text("'pending'")),
        sa.Column('last_bill_date', sa.Date(), nullable=True),
        sa.Column('last_sync_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column('failure_reason', sa.TEXT(), nullable=True),
        sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('login_name', name='uq_consumers_login_name'),
        sa.UniqueConstraint('email_assigned', name='uq_consumers_email_assigned'),
        sa.UniqueConstraint('msedcl_consumer_id', name='uq_consumers_msedcl_consumer_id'),
        comment='Consumer accounts for MSEDCL bill automation'
    )

    # Recreate consumer_sessions table
    op.create_table('consumer_sessions',
        sa.Column('id', postgresql.UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('consumer_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('session_data', postgresql.JSONB(), nullable=False),
        sa.Column('validated_at', postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('consumer_id'),
        sa.ForeignKeyConstraint(['consumer_id'], ['consumers.id'], ondelete='CASCADE'),
        comment='Browser session storage for authenticated consumers'
    )

    # Recreate bills table
    op.create_table('bills',
        sa.Column('id', postgresql.UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('consumer_id', postgresql.UUID(as_uuid=True), nullable=False, index=True),
        sa.Column('bill_month', sa.Date(), nullable=False),
        sa.Column('bill_number', sa.VARCHAR(length=50), nullable=True),
        sa.Column('amount', sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column('due_date', sa.Date(), nullable=True),
        sa.Column('storage_path', sa.TEXT(), nullable=False),
        sa.Column('storage_url', sa.TEXT(), nullable=True),
        sa.Column('metadata', postgresql.JSONB(), nullable=True),
        sa.Column('downloaded_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('consumer_id', 'bill_month', name='uq_bills_consumer_month'),
        sa.ForeignKeyConstraint(['consumer_id'], ['consumers.id'], ondelete='CASCADE'),
        comment='Downloaded bills for consumers'
    )

    # Recreate jobs table
    op.create_table('jobs',
        sa.Column('id', postgresql.UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('type', postgresql.ENUM('registration', 'sync', name='job_type_enum', create_type=False), nullable=False),
        sa.Column('consumer_id', postgresql.UUID(as_uuid=True), nullable=False, index=True),
        sa.Column('status', postgresql.ENUM('pending', 'processing', 'waiting_retry', 'completed', 'failed', 'failed_permanent', name='job_status_enum', create_type=False), nullable=False, server_default=sa.text("'pending'"), index=True),
        sa.Column('priority', sa.Integer(), nullable=False, server_default=sa.text('1'), index=True),
        sa.Column('attempt', sa.Integer(), nullable=False, server_default=sa.text('0')),
        sa.Column('retry_after', postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column('claimed_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column('claimed_by', sa.VARCHAR(length=100), nullable=True),
        sa.Column('error_message', sa.TEXT(), nullable=True),
        sa.Column('error_code', sa.VARCHAR(length=50), nullable=True),
        sa.Column('bills_pending', postgresql.JSONB(), nullable=True),
        sa.Column('bills_completed', postgresql.JSONB(), nullable=True),
        sa.Column('started_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column('completed_at', postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['consumer_id'], ['consumers.id'], ondelete='CASCADE'),
        sa.Index('ix_jobs_queue', 'status', sa.text('priority DESC'), 'created_at'),
        comment='Background jobs for registration and bill synchronization'
    )

    # Recreate failure_logs table
    op.create_table('failure_logs',
        sa.Column('id', postgresql.UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('job_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('consumer_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('error_type', postgresql.ENUM('transient', 'session', 'credential', 'portal', 'system', name='error_type_enum', create_type=False), nullable=False),
        sa.Column('error_code', sa.VARCHAR(length=50), nullable=True),
        sa.Column('error_message', sa.TEXT(), nullable=False),
        sa.Column('stack_trace', sa.TEXT(), nullable=True),
        sa.Column('context', postgresql.JSONB(), nullable=True),
        sa.Column('created_at', postgresql.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['job_id'], ['jobs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['consumer_id'], ['consumers.id'], ondelete='CASCADE'),
        comment='Failure logs for debugging and monitoring'
    )


def downgrade() -> None:
    # Drop all tables to rollback to previous migration
    op.drop_table('failure_logs')
    op.drop_table('jobs')
    op.drop_table('bills')
    op.drop_table('consumer_sessions')
    op.drop_table('consumers')
    # The previous migration will recreate the old schema structure
