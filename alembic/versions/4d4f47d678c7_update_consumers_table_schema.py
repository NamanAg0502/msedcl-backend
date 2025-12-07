"""update_consumers_table_schema

Revision ID: 4d4f47d678c7
Revises: 1c0c7049fe8b
Create Date: 2025-12-06 01:38:25.945790

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '4d4f47d678c7'
down_revision: Union[str, None] = '1c0c7049fe8b'
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None


def upgrade() -> None:
    # Drop dependent foreign keys first
    op.drop_constraint('consumer_sessions_consumer_id_fkey', 'consumer_sessions', type_='foreignkey')
    op.drop_constraint('jobs_consumer_id_fkey', 'jobs', type_='foreignkey')
    op.drop_constraint('failure_logs_consumer_id_fkey', 'failure_logs', type_='foreignkey')

    # Drop existing constraints and indexes on consumers
    op.drop_constraint('uq_consumers_email', 'consumers', type_='unique')
    op.drop_constraint('uq_consumers_username', 'consumers', type_='unique')
    op.drop_index('ix_consumers_email', table_name='consumers')
    op.drop_index('ix_consumers_username', table_name='consumers')

    # Remove unused columns
    op.drop_column('consumers', 'name')
    op.drop_column('consumers', 'service_address')
    op.drop_column('consumers', 'phone')
    op.drop_column('consumers', 'is_active')
    op.drop_column('consumers', 'last_login_attempt')
    op.drop_column('consumers', 'login_failure_count')
    op.drop_column('consumers', 'mobile_number')

    # Rename columns to match Core table definition
    op.alter_column('consumers', 'consumer_number', new_column_name='msedcl_consumer_id')
    op.alter_column('consumers', 'username', new_column_name='login_name')
    op.alter_column('consumers', 'password', new_column_name='password_encrypted')
    op.alter_column('consumers', 'email', new_column_name='email_assigned')

    # Add unique constraints and indexes on new column names
    op.create_unique_constraint('uq_consumers_login_name', 'consumers', ['login_name'])
    op.create_index('ix_consumers_login_name', 'consumers', ['login_name'])

    op.create_unique_constraint('uq_consumers_email_assigned', 'consumers', ['email_assigned'])
    op.create_index('ix_consumers_email_assigned', 'consumers', ['email_assigned'])

    # Add missing columns for the Core table schema
    op.add_column('consumers', sa.Column('last_sync_at', postgresql.TIMESTAMP(timezone=True), nullable=True, comment='Timestamp of last successful sync'))
    op.add_column('consumers', sa.Column('failure_reason', sa.Text(), nullable=True, comment='Reason for failure if status is failed'))

    # Add status column
    op.add_column('consumers', sa.Column('status', postgresql.ENUM('pending', 'active', 'failed', 'completed', name='consumer_status_enum', create_type=False), nullable=False, server_default=sa.text("'pending'")))

    # Re-add foreign keys
    op.create_foreign_key('consumer_sessions_consumer_id_fkey', 'consumer_sessions', 'consumers', ['consumer_id'], ['id'], ondelete='CASCADE')
    op.create_foreign_key('jobs_consumer_id_fkey', 'jobs', 'consumers', ['consumer_id'], ['id'], ondelete='CASCADE')
    op.create_foreign_key('failure_logs_consumer_id_fkey', 'failure_logs', 'consumers', ['consumer_id'], ['id'], ondelete='CASCADE')


def downgrade() -> None:
    # Drop foreign keys
    op.drop_constraint('consumer_sessions_consumer_id_fkey', 'consumer_sessions', type_='foreignkey')
    op.drop_constraint('jobs_consumer_id_fkey', 'jobs', type_='foreignkey')
    op.drop_constraint('failure_logs_consumer_id_fkey', 'failure_logs', type_='foreignkey')

    # Drop new columns
    op.drop_column('consumers', 'status')
    op.drop_column('consumers', 'failure_reason')
    op.drop_column('consumers', 'last_sync_at')

    # Drop new constraints and indexes
    op.drop_index('ix_consumers_email_assigned', table_name='consumers')
    op.drop_constraint('uq_consumers_email_assigned', 'consumers', type_='unique')
    op.drop_index('ix_consumers_login_name', table_name='consumers')
    op.drop_constraint('uq_consumers_login_name', 'consumers', type_='unique')

    # Rename columns back to original names
    op.alter_column('consumers', 'email_assigned', new_column_name='email')
    op.alter_column('consumers', 'password_encrypted', new_column_name='password')
    op.alter_column('consumers', 'login_name', new_column_name='username')
    op.alter_column('consumers', 'msedcl_consumer_id', new_column_name='consumer_number')

    # Re-add dropped columns
    op.add_column('consumers', sa.Column('mobile_number', sa.VARCHAR(length=20), nullable=True))
    op.add_column('consumers', sa.Column('login_failure_count', sa.INTEGER(), server_default=sa.text('0'), nullable=False))
    op.add_column('consumers', sa.Column('last_login_attempt', postgresql.TIMESTAMP(), nullable=True))
    op.add_column('consumers', sa.Column('is_active', sa.BOOLEAN(), server_default=sa.text('true'), nullable=False))
    op.add_column('consumers', sa.Column('phone', sa.VARCHAR(length=20), nullable=True))
    op.add_column('consumers', sa.Column('service_address', sa.VARCHAR(length=500), nullable=True))
    op.add_column('consumers', sa.Column('name', sa.VARCHAR(length=255), nullable=False))

    # Re-add old indexes and constraints
    op.create_index('ix_consumers_username', 'consumers', ['username'])
    op.create_unique_constraint('uq_consumers_username', 'consumers', ['username'])
    op.create_index('ix_consumers_email', 'consumers', ['email'])
    op.create_unique_constraint('uq_consumers_email', 'consumers', ['email'])

    # Re-add foreign keys
    op.create_foreign_key('consumer_sessions_consumer_id_fkey', 'consumer_sessions', 'consumers', ['consumer_id'], ['id'], ondelete='CASCADE')
    op.create_foreign_key('jobs_consumer_id_fkey', 'jobs', 'consumers', ['consumer_id'], ['id'], ondelete='CASCADE')
    op.create_foreign_key('failure_logs_consumer_id_fkey', 'failure_logs', 'consumers', ['consumer_id'], ['id'], ondelete='CASCADE')
