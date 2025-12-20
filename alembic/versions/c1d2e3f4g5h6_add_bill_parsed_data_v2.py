"""Add bill_parsed_data_v2 table with JSONB structure

Revision ID: c1d2e3f4g5h6
Revises: b2c3d4e5f6g7
Create Date: 2025-12-20

This migration creates the V2 version of bill_parsed_data with:
- JSONB columns for grouped fields (218 -> ~15 columns)
- Indexed frequently-queried scalar fields
- Better query performance and schema flexibility
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

# revision identifiers
revision = "c1d2e3f4g5h6"
down_revision = "b2c3d4e5f6g7"
branch_labels = None
depends_on = None

# Schema name from environment or default
SCHEMA = "msedcl"


def upgrade() -> None:
    # Create bill_parsed_data_v2 table
    op.create_table(
        "bill_parsed_data_v2",
        # Primary key
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        # Foreign key to bills
        sa.Column(
            "bill_id",
            UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.bills.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        # Indexed scalar columns (frequently queried)
        sa.Column("consumer_no", sa.String(50), nullable=True),
        sa.Column("bill_month_of", sa.String(50), nullable=True),
        sa.Column("bill_date", sa.Date, nullable=True),
        sa.Column("due_date", sa.Date, nullable=True),
        sa.Column("total_current_bill", sa.Numeric(14, 2), nullable=True),
        sa.Column("total_bill_rounded", sa.Numeric(14, 2), nullable=True),
        sa.Column("total_consumption_kwh", sa.Numeric(14, 3), nullable=True),
        sa.Column("total_consumption_kvah", sa.Numeric(14, 3), nullable=True),
        sa.Column("avg_pf", sa.Numeric(6, 4), nullable=True),
        sa.Column("billed_pf", sa.Numeric(6, 4), nullable=True),
        sa.Column("billed_demand_kva", sa.Numeric(12, 2), nullable=True),
        sa.Column(
            "validation_status", sa.String(20), nullable=False, server_default="pending"
        ),
        sa.Column("parser_used", sa.String(50), nullable=True),
        sa.Column("parsed_at", sa.DateTime(timezone=True), nullable=True),
        # JSONB columns for grouped data
        sa.Column("consumer_details", JSONB, nullable=True, server_default="{}"),
        sa.Column("security_info", JSONB, nullable=True, server_default="{}"),
        sa.Column("tod_zones", JSONB, nullable=True, server_default="{}"),
        sa.Column("meter_readings", JSONB, nullable=True, server_default="{}"),
        sa.Column("consumption", JSONB, nullable=True, server_default="{}"),
        sa.Column("charges", JSONB, nullable=True, server_default="{}"),
        sa.Column("electricity_duty", JSONB, nullable=True, server_default="{}"),
        sa.Column("solar_data", JSONB, nullable=True, server_default="{}"),
        sa.Column("payment_info", JSONB, nullable=True, server_default="{}"),
        sa.Column("validation_data", JSONB, nullable=True, server_default="{}"),
        # Timestamps
        sa.Column(
            "created_at", sa.DateTime, nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()
        ),
        schema=SCHEMA,
    )

    # Create indexes
    op.create_index(
        "ix_parsed_v2_bill_id",
        "bill_parsed_data_v2",
        ["bill_id"],
        schema=SCHEMA,
    )

    op.create_index(
        "ix_parsed_v2_consumer_no",
        "bill_parsed_data_v2",
        ["consumer_no"],
        schema=SCHEMA,
    )

    op.create_index(
        "ix_parsed_v2_bill_date",
        "bill_parsed_data_v2",
        ["bill_date"],
        schema=SCHEMA,
    )

    op.create_index(
        "ix_parsed_v2_validation_status",
        "bill_parsed_data_v2",
        ["validation_status"],
        schema=SCHEMA,
    )

    op.create_index(
        "ix_parsed_v2_consumer_month",
        "bill_parsed_data_v2",
        ["consumer_no", "bill_month_of"],
        schema=SCHEMA,
    )

    op.create_index(
        "ix_parsed_v2_total_bill",
        "bill_parsed_data_v2",
        ["total_current_bill"],
        schema=SCHEMA,
    )

    # GIN index for JSONB columns (for querying inside JSONB)
    op.execute(f"""
        CREATE INDEX ix_parsed_v2_consumer_details_gin
        ON {SCHEMA}.bill_parsed_data_v2
        USING GIN (consumer_details);
    """)

    op.execute(f"""
        CREATE INDEX ix_parsed_v2_charges_gin
        ON {SCHEMA}.bill_parsed_data_v2
        USING GIN (charges);
    """)


def downgrade() -> None:
    # Drop indexes
    op.drop_index(
        "ix_parsed_v2_charges_gin", table_name="bill_parsed_data_v2", schema=SCHEMA
    )
    op.drop_index(
        "ix_parsed_v2_consumer_details_gin",
        table_name="bill_parsed_data_v2",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_parsed_v2_total_bill", table_name="bill_parsed_data_v2", schema=SCHEMA
    )
    op.drop_index(
        "ix_parsed_v2_consumer_month", table_name="bill_parsed_data_v2", schema=SCHEMA
    )
    op.drop_index(
        "ix_parsed_v2_validation_status",
        table_name="bill_parsed_data_v2",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_parsed_v2_bill_date", table_name="bill_parsed_data_v2", schema=SCHEMA
    )
    op.drop_index(
        "ix_parsed_v2_consumer_no", table_name="bill_parsed_data_v2", schema=SCHEMA
    )
    op.drop_index(
        "ix_parsed_v2_bill_id", table_name="bill_parsed_data_v2", schema=SCHEMA
    )

    # Drop table
    op.drop_table("bill_parsed_data_v2", schema=SCHEMA)
