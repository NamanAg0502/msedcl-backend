"""Add mobile_number column to consumers table

Revision ID: 5a97c88dbe65
Revises: 25d76d50f199
Create Date: 2025-12-06 01:58:08.046418

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5a97c88dbe65'
down_revision: Union[str, None] = '25d76d50f199'
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('consumers', sa.Column('mobile_number', sa.VARCHAR(length=20), nullable=True, comment='Mobile number for consumer account'))


def downgrade() -> None:
    op.drop_column('consumers', 'mobile_number')
