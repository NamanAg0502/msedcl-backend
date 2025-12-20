"""Add missing columns to bill_parsed_data table

Revision ID: b2c3d4e5f6g7
Revises: a1b2c3d4e5f6
Create Date: 2025-12-14

Adds the following columns that were being extracted by parser but not stored:
- wheeling_rate, fac_rate, tax_rate (charge rates)
- solar_export_meter_no, solar_gen_meter_no (solar meter numbers)
- prompt_payment_discount, load_factor_incentive, incremental_consumption_rebate,
  bulk_consumption_rebate, tax_collection_at_source, region_subsidy,
  textile_subsidy, govt_subsidy (incentives, rebates & subsidies)
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b2c3d4e5f6g7'
down_revision: Union[str, None] = 'a1b2c3d4e5f6'
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None

SCHEMA = 'msedcl'


def upgrade() -> None:
    # Rate columns
    op.add_column(
        'bill_parsed_data',
        sa.Column('wheeling_rate', sa.Numeric(10, 4), nullable=True),
        schema=SCHEMA
    )
    op.add_column(
        'bill_parsed_data',
        sa.Column('fac_rate', sa.Numeric(10, 4), nullable=True),
        schema=SCHEMA
    )
    op.add_column(
        'bill_parsed_data',
        sa.Column('tax_rate', sa.Numeric(10, 4), nullable=True),
        schema=SCHEMA
    )

    # Solar meter numbers
    op.add_column(
        'bill_parsed_data',
        sa.Column('solar_export_meter_no', sa.String(50), nullable=True),
        schema=SCHEMA
    )
    op.add_column(
        'bill_parsed_data',
        sa.Column('solar_gen_meter_no', sa.String(50), nullable=True),
        schema=SCHEMA
    )

    # Incentives, Rebates & Subsidies
    op.add_column(
        'bill_parsed_data',
        sa.Column('prompt_payment_discount', sa.Numeric(14, 2), nullable=True),
        schema=SCHEMA
    )
    op.add_column(
        'bill_parsed_data',
        sa.Column('load_factor_incentive', sa.Numeric(14, 2), nullable=True),
        schema=SCHEMA
    )
    op.add_column(
        'bill_parsed_data',
        sa.Column('incremental_consumption_rebate', sa.Numeric(14, 2), nullable=True),
        schema=SCHEMA
    )
    op.add_column(
        'bill_parsed_data',
        sa.Column('bulk_consumption_rebate', sa.Numeric(14, 2), nullable=True),
        schema=SCHEMA
    )
    op.add_column(
        'bill_parsed_data',
        sa.Column('tax_collection_at_source', sa.Numeric(14, 2), nullable=True),
        schema=SCHEMA
    )
    op.add_column(
        'bill_parsed_data',
        sa.Column('region_subsidy', sa.Numeric(14, 2), nullable=True),
        schema=SCHEMA
    )
    op.add_column(
        'bill_parsed_data',
        sa.Column('textile_subsidy', sa.Numeric(14, 2), nullable=True),
        schema=SCHEMA
    )
    op.add_column(
        'bill_parsed_data',
        sa.Column('govt_subsidy', sa.Numeric(14, 2), nullable=True),
        schema=SCHEMA
    )


def downgrade() -> None:
    # Drop incentives, rebates & subsidies
    op.drop_column('bill_parsed_data', 'govt_subsidy', schema=SCHEMA)
    op.drop_column('bill_parsed_data', 'textile_subsidy', schema=SCHEMA)
    op.drop_column('bill_parsed_data', 'region_subsidy', schema=SCHEMA)
    op.drop_column('bill_parsed_data', 'tax_collection_at_source', schema=SCHEMA)
    op.drop_column('bill_parsed_data', 'bulk_consumption_rebate', schema=SCHEMA)
    op.drop_column('bill_parsed_data', 'incremental_consumption_rebate', schema=SCHEMA)
    op.drop_column('bill_parsed_data', 'load_factor_incentive', schema=SCHEMA)
    op.drop_column('bill_parsed_data', 'prompt_payment_discount', schema=SCHEMA)

    # Drop solar meter numbers
    op.drop_column('bill_parsed_data', 'solar_gen_meter_no', schema=SCHEMA)
    op.drop_column('bill_parsed_data', 'solar_export_meter_no', schema=SCHEMA)

    # Drop rate columns
    op.drop_column('bill_parsed_data', 'tax_rate', schema=SCHEMA)
    op.drop_column('bill_parsed_data', 'fac_rate', schema=SCHEMA)
    op.drop_column('bill_parsed_data', 'wheeling_rate', schema=SCHEMA)
