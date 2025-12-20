"""remove_unique_constraint_on_email_assigned

Revision ID: 1493d6bac662
Revises: c1e3430bf002
Create Date: 2025-12-11 21:05:18.091715

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '1493d6bac662'
down_revision: Union[str, None] = 'c1e3430bf002'
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None


def upgrade() -> None:
    # Remove unique constraint and index on email_assigned
    # Using raw SQL to handle if they don't exist
    op.execute('ALTER TABLE msedcl.consumers DROP CONSTRAINT IF EXISTS uq_consumers_email_assigned')
    op.execute('DROP INDEX IF EXISTS msedcl.ix_consumers_email_assigned')


def downgrade() -> None:
    # Re-add unique constraint on email_assigned
    op.create_unique_constraint('uq_consumers_email_assigned', 'consumers', ['email_assigned'])
