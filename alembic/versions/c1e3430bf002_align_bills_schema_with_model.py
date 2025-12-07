"""align_bills_schema_with_model

Revision ID: c1e3430bf002
Revises: e82f921c174b
Create Date: 2025-12-07 15:42:52.015024

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c1e3430bf002'
down_revision: Union[str, None] = 'e82f921c174b'
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None


def upgrade() -> None:
    """Align bills table schema with current Bill model.

    Changes:
    - Rename bill_month -> bill_date and change from date to timestamp
    - Remove amount column (replaced by energy_charges, fixed_charges, taxes, total_amount)
    - Remove storage_path, storage_url (replaced by pdf_url)
    - Remove metadata (replaced by raw_data)
    - Remove downloaded_at (using created_at/updated_at)
    - Add all missing columns from Bill model
    """
    # msedcl schema
    op.execute("ALTER TABLE IF EXISTS msedcl.bills RENAME COLUMN bill_month TO bill_date")
    op.execute("ALTER TABLE IF EXISTS msedcl.bills ALTER COLUMN bill_date TYPE timestamp USING bill_date::timestamp")

    # Add missing columns with defaults/nullability
    op.execute("""
        ALTER TABLE IF EXISTS msedcl.bills
        ADD COLUMN IF NOT EXISTS billing_period_start timestamp NOT NULL DEFAULT now(),
        ADD COLUMN IF NOT EXISTS billing_period_end timestamp NOT NULL DEFAULT now(),
        ADD COLUMN IF NOT EXISTS energy_charges numeric(10, 2) NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS fixed_charges numeric(10, 2) NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS taxes numeric(10, 2) NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS total_amount numeric(10, 2) NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS previous_reading integer,
        ADD COLUMN IF NOT EXISTS current_reading integer,
        ADD COLUMN IF NOT EXISTS units_consumed integer,
        ADD COLUMN IF NOT EXISTS status varchar(20) NOT NULL DEFAULT 'pending',
        ADD COLUMN IF NOT EXISTS pdf_url varchar(500),
        ADD COLUMN IF NOT EXISTS pdf_size integer,
        ADD COLUMN IF NOT EXISTS raw_data text,
        ADD COLUMN IF NOT EXISTS notes text,
        ADD COLUMN IF NOT EXISTS updated_at timestamp NOT NULL DEFAULT now()
    """)

    # Drop old columns
    op.execute("ALTER TABLE IF EXISTS msedcl.bills DROP COLUMN IF EXISTS amount")
    op.execute("ALTER TABLE IF EXISTS msedcl.bills DROP COLUMN IF EXISTS storage_path")
    op.execute("ALTER TABLE IF EXISTS msedcl.bills DROP COLUMN IF EXISTS storage_url")
    op.execute("ALTER TABLE IF EXISTS msedcl.bills DROP COLUMN IF EXISTS metadata")
    op.execute("ALTER TABLE IF EXISTS msedcl.bills DROP COLUMN IF EXISTS downloaded_at")

    # public schema (same changes)
    op.execute("ALTER TABLE IF EXISTS public.bills RENAME COLUMN bill_month TO bill_date")
    op.execute("ALTER TABLE IF EXISTS public.bills ALTER COLUMN bill_date TYPE timestamp USING bill_date::timestamp")

    op.execute("""
        ALTER TABLE IF EXISTS public.bills
        ADD COLUMN IF NOT EXISTS billing_period_start timestamp NOT NULL DEFAULT now(),
        ADD COLUMN IF NOT EXISTS billing_period_end timestamp NOT NULL DEFAULT now(),
        ADD COLUMN IF NOT EXISTS energy_charges numeric(10, 2) NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS fixed_charges numeric(10, 2) NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS taxes numeric(10, 2) NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS total_amount numeric(10, 2) NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS previous_reading integer,
        ADD COLUMN IF NOT EXISTS current_reading integer,
        ADD COLUMN IF NOT EXISTS units_consumed integer,
        ADD COLUMN IF NOT EXISTS status varchar(20) NOT NULL DEFAULT 'pending',
        ADD COLUMN IF NOT EXISTS pdf_url varchar(500),
        ADD COLUMN IF NOT EXISTS pdf_size integer,
        ADD COLUMN IF NOT EXISTS raw_data text,
        ADD COLUMN IF NOT EXISTS notes text,
        ADD COLUMN IF NOT EXISTS updated_at timestamp NOT NULL DEFAULT now()
    """)

    op.execute("ALTER TABLE IF EXISTS public.bills DROP COLUMN IF EXISTS amount")
    op.execute("ALTER TABLE IF EXISTS public.bills DROP COLUMN IF EXISTS storage_path")
    op.execute("ALTER TABLE IF EXISTS public.bills DROP COLUMN IF EXISTS storage_url")
    op.execute("ALTER TABLE IF EXISTS public.bills DROP COLUMN IF EXISTS metadata")
    op.execute("ALTER TABLE IF EXISTS public.bills DROP COLUMN IF EXISTS downloaded_at")


def downgrade() -> None:
    """Revert bills table schema to previous state."""
    # This downgrade is complex and may result in data loss
    # msedcl schema
    op.execute("ALTER TABLE IF EXISTS msedcl.bills RENAME COLUMN bill_date TO bill_month")
    op.execute("ALTER TABLE IF EXISTS msedcl.bills ALTER COLUMN bill_month TYPE date USING bill_month::date")

    # Add back old columns
    op.execute("""
        ALTER TABLE IF EXISTS msedcl.bills
        ADD COLUMN IF NOT EXISTS amount numeric,
        ADD COLUMN IF NOT EXISTS storage_path text,
        ADD COLUMN IF NOT EXISTS storage_url text,
        ADD COLUMN IF NOT EXISTS metadata jsonb,
        ADD COLUMN IF NOT EXISTS downloaded_at timestamp with time zone
    """)

    # Drop new columns
    op.execute("""
        ALTER TABLE IF EXISTS msedcl.bills
        DROP COLUMN IF EXISTS billing_period_start,
        DROP COLUMN IF EXISTS billing_period_end,
        DROP COLUMN IF EXISTS energy_charges,
        DROP COLUMN IF EXISTS fixed_charges,
        DROP COLUMN IF EXISTS taxes,
        DROP COLUMN IF EXISTS total_amount,
        DROP COLUMN IF EXISTS previous_reading,
        DROP COLUMN IF EXISTS current_reading,
        DROP COLUMN IF EXISTS units_consumed,
        DROP COLUMN IF EXISTS status,
        DROP COLUMN IF EXISTS pdf_url,
        DROP COLUMN IF EXISTS pdf_size,
        DROP COLUMN IF EXISTS raw_data,
        DROP COLUMN IF EXISTS notes,
        DROP COLUMN IF EXISTS updated_at
    """)

    # public schema (same changes)
    op.execute("ALTER TABLE IF EXISTS public.bills RENAME COLUMN bill_date TO bill_month")
    op.execute("ALTER TABLE IF EXISTS public.bills ALTER COLUMN bill_month TYPE date USING bill_month::date")

    op.execute("""
        ALTER TABLE IF EXISTS public.bills
        ADD COLUMN IF NOT EXISTS amount numeric,
        ADD COLUMN IF NOT EXISTS storage_path text,
        ADD COLUMN IF NOT EXISTS storage_url text,
        ADD COLUMN IF NOT EXISTS metadata jsonb,
        ADD COLUMN IF NOT EXISTS downloaded_at timestamp with time zone
    """)

    op.execute("""
        ALTER TABLE IF EXISTS public.bills
        DROP COLUMN IF EXISTS billing_period_start,
        DROP COLUMN IF EXISTS billing_period_end,
        DROP COLUMN IF EXISTS energy_charges,
        DROP COLUMN IF EXISTS fixed_charges,
        DROP COLUMN IF EXISTS taxes,
        DROP COLUMN IF EXISTS total_amount,
        DROP COLUMN IF EXISTS previous_reading,
        DROP COLUMN IF EXISTS current_reading,
        DROP COLUMN IF EXISTS units_consumed,
        DROP COLUMN IF EXISTS status,
        DROP COLUMN IF EXISTS pdf_url,
        DROP COLUMN IF EXISTS pdf_size,
        DROP COLUMN IF EXISTS raw_data,
        DROP COLUMN IF EXISTS notes,
        DROP COLUMN IF EXISTS updated_at
    """)
