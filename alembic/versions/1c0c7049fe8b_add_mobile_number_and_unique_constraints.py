"""add_mobile_number_and_unique_constraints

Revision ID: 1c0c7049fe8b
Revises: f5b17ae72ca3
Create Date: 2025-12-06 01:24:28.736186

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '1c0c7049fe8b'
down_revision: Union[str, None] = 'f5b17ae72ca3'
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None


def upgrade() -> None:
    # Add mobile_number column
    op.add_column('consumers', sa.Column('mobile_number', sa.String(length=20), nullable=True))

    # Add unique constraint to email
    op.create_unique_constraint('uq_consumers_email', 'consumers', ['email'])

    # Add index on email
    op.create_index('ix_consumers_email', 'consumers', ['email'])

    # Add unique constraint to username
    op.create_unique_constraint('uq_consumers_username', 'consumers', ['username'])

    # Add index on username
    op.create_index('ix_consumers_username', 'consumers', ['username'])


def downgrade() -> None:
    # Remove indexes and constraints in reverse order
    op.drop_index('ix_consumers_username', table_name='consumers')
    op.drop_constraint('uq_consumers_username', 'consumers', type_='unique')

    op.drop_index('ix_consumers_email', table_name='consumers')
    op.drop_constraint('uq_consumers_email', 'consumers', type_='unique')

    op.drop_column('consumers', 'mobile_number')
