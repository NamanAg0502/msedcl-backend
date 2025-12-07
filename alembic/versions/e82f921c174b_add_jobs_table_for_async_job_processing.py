"""add jobs table for async job processing

Revision ID: e82f921c174b
Revises: 5a97c88dbe65
Create Date: 2025-12-07 14:48:48.284413

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e82f921c174b'
down_revision: Union[str, None] = '5a97c88dbe65'
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None


def upgrade() -> None:
    # Create ENUM types (only if they don't exist)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE job_type_enum AS ENUM ('registration', 'sync');
        EXCEPTION
            WHEN duplicate_object THEN null;
        END $$;
    """)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE job_status_enum AS ENUM ('pending', 'processing', 'waiting_retry', 'completed', 'failed', 'failed_permanent');
        EXCEPTION
            WHEN duplicate_object THEN null;
        END $$;
    """)
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE error_type_enum AS ENUM ('transient', 'session', 'credential', 'portal', 'system');
        EXCEPTION
            WHEN duplicate_object THEN null;
        END $$;
    """)

    # Create jobs table
    op.create_table(
        'jobs',
        sa.Column('id', sa.dialects.postgresql.UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('type', sa.dialects.postgresql.ENUM('registration', 'sync', name='job_type_enum', create_type=False), nullable=False, comment='Type of job (registration or sync)'),
        sa.Column('consumer_id', sa.dialects.postgresql.UUID(as_uuid=True), nullable=False, comment='Reference to consumer'),
        sa.Column('status', sa.dialects.postgresql.ENUM('pending', 'processing', 'waiting_retry', 'completed', 'failed', 'failed_permanent', name='job_status_enum', create_type=False), nullable=False, server_default=sa.text("'pending'"), comment='Current job status'),
        sa.Column('priority', sa.Integer(), nullable=False, server_default=sa.text('1'), comment='Job priority (higher = more urgent)'),
        sa.Column('attempt', sa.Integer(), nullable=False, server_default=sa.text('0'), comment='Number of attempts made'),
        sa.Column('retry_after', sa.dialects.postgresql.TIMESTAMP(timezone=True), nullable=True, comment='Do not retry before this time'),
        sa.Column('claimed_at', sa.dialects.postgresql.TIMESTAMP(timezone=True), nullable=True, comment='When job was claimed by worker'),
        sa.Column('claimed_by', sa.String(length=255), nullable=True, comment='Worker ID that claimed the job'),
        sa.Column('error_message', sa.Text(), nullable=True, comment='Error message if failed'),
        sa.Column('error_code', sa.dialects.postgresql.ENUM('transient', 'session', 'credential', 'portal', 'system', name='error_type_enum', create_type=False), nullable=True, comment='Error classification'),
        sa.Column('bills_pending', sa.Integer(), nullable=True, comment='Number of bills to download'),
        sa.Column('bills_completed', sa.Integer(), nullable=True, comment='Number of bills downloaded'),
        sa.Column('started_at', sa.dialects.postgresql.TIMESTAMP(timezone=True), nullable=True, comment='When job processing started'),
        sa.Column('completed_at', sa.dialects.postgresql.TIMESTAMP(timezone=True), nullable=True, comment='When job completed/failed'),
        sa.Column('created_at', sa.dialects.postgresql.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()'), comment='Job creation timestamp'),
        sa.Column('updated_at', sa.dialects.postgresql.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()'), comment='Last update timestamp'),
        sa.ForeignKeyConstraint(['consumer_id'], ['consumers.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        comment='Async job queue for background tasks'
    )

    # Create indexes
    op.create_index('ix_jobs_consumer_id', 'jobs', ['consumer_id'])
    op.create_index('ix_jobs_status', 'jobs', ['status'])
    op.create_index('ix_jobs_created_at', 'jobs', ['created_at'])
    op.create_index('ix_jobs_priority_status', 'jobs', ['priority', 'status'])


def downgrade() -> None:
    # Drop indexes
    op.drop_index('ix_jobs_priority_status', table_name='jobs')
    op.drop_index('ix_jobs_created_at', table_name='jobs')
    op.drop_index('ix_jobs_status', table_name='jobs')
    op.drop_index('ix_jobs_consumer_id', table_name='jobs')

    # Drop table
    op.drop_table('jobs')

    # Drop ENUM types
    op.execute("DROP TYPE IF EXISTS error_type_enum")
    op.execute("DROP TYPE IF EXISTS job_status_enum")
    op.execute("DROP TYPE IF EXISTS job_type_enum")
