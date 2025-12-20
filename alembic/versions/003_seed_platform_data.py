"""Seed platform data - link existing msedcl consumers to public schema

Revision ID: 003_seed_platform_data
Revises: 002_public_schema
Create Date: 2025-12-12

This migration seeds the public schema with:
1. Test agents (admin, evaluator, proposal_maker, sales)
2. Test users (consumer app users)
3. Consumer accounts linked from msedcl.consumers
4. Sample bill extracted data for display
"""

# revision identifiers, used by Alembic.
revision = '003_seed_platform_data'
down_revision = '002_public_schema'
branch_labels = None
depends_on = None

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text


def upgrade() -> None:
    # ============================================================================
    # Seed AGENTS (Admin Dashboard Staff Users)
    # ============================================================================
    op.execute("""
        INSERT INTO public.agents (id, name, email, phone, role, password_hash, active, created_at)
        VALUES
            ('ADMIN001', 'Admin User', 'admin@msedcl.local', '+91-9876543210', 'admin', 'admin123', true, NOW()),
            ('EVAL001', 'Rahul Evaluator', 'rahul.eval@msedcl.local', '+91-9876543211', 'evaluator', 'eval123', true, NOW()),
            ('PROP001', 'Priya Proposal', 'priya.prop@msedcl.local', '+91-9876543212', 'proposal_maker', 'prop123', true, NOW()),
            ('SALES001', 'Suresh Sales', 'suresh.sales@msedcl.local', '+91-9876543213', 'sales', 'sales123', true, NOW())
        ON CONFLICT (id) DO NOTHING;
    """)

    # ============================================================================
    # Seed USERS (Consumer App Users) - Test users
    # ============================================================================
    op.execute("""
        INSERT INTO public.users (id, first_name, last_name, phone_number, email, status, created_at)
        VALUES
            ('550e8400-e29b-41d4-a716-446655440001'::uuid, 'Rajesh', 'Kumar', '+91-9876543220', 'rajesh.kumar@example.com', 'active', NOW()),
            ('550e8400-e29b-41d4-a716-446655440002'::uuid, 'Anjali', 'Sharma', '+91-9876543221', 'anjali.sharma@example.com', 'active', NOW()),
            ('550e8400-e29b-41d4-a716-446655440003'::uuid, 'Vikram', 'Patel', '+91-9876543222', 'vikram.patel@example.com', 'active', NOW())
        ON CONFLICT (phone_number) DO NOTHING;
    """)

    # ============================================================================
    # Seed CONSUMER_ACCOUNTS from existing msedcl.consumers
    # Backtrack: Link existing backend automation consumers to platform
    # ============================================================================
    op.execute("""
        INSERT INTO public.consumer_accounts (id, user_id, consumer_number, status, registered_at, registered_by, created_at)
        SELECT
            gen_random_uuid() as id,
            u.id as user_id,
            c.msedcl_consumer_id as consumer_number,
            CASE c.status
                WHEN 'pending' THEN 'consumer_added'
                WHEN 'registered' THEN 'evaluation_pending'
                WHEN 'active' THEN 'evaluation_pending'
                ELSE 'consumer_added'
            END as status,
            NOW() as registered_at,
            'ADMIN001' as registered_by,
            NOW() as created_at
        FROM msedcl.consumers c
        LEFT JOIN public.users u ON
            u.phone_number = (
                -- Try to find matching user by pattern (you can customize this)
                CASE
                    WHEN c.mobile_number IS NOT NULL AND c.mobile_number != ''
                    THEN '+91-' || c.mobile_number
                    ELSE NULL
                END
            )
        WHERE NOT EXISTS (
            SELECT 1 FROM public.consumer_accounts ca
            WHERE ca.consumer_number = c.msedcl_consumer_id
        )
        LIMIT 100;  -- Limit to first 100 consumers for safety
    """)

    # ============================================================================
    # Seed BILL_FILES from existing msedcl.bills
    # ============================================================================
    op.execute("""
        INSERT INTO public.bill_files (id, consumer_account_id, file_name, month, year, storage_url, created_at)
        SELECT
            gen_random_uuid() as id,
            ca.id as consumer_account_id,
            b.storage_path as file_name,
            EXTRACT(MONTH FROM b.bill_month)::integer as month,
            EXTRACT(YEAR FROM b.bill_month)::integer as year,
            b.storage_url as storage_url,
            b.downloaded_at as created_at
        FROM msedcl.bills b
        INNER JOIN msedcl.consumers mc ON mc.id = b.consumer_id
        INNER JOIN public.consumer_accounts ca ON ca.consumer_number = mc.msedcl_consumer_id
        WHERE NOT EXISTS (
            SELECT 1 FROM public.bill_files bf
            WHERE bf.consumer_account_id = ca.id
            AND bf.file_name = b.storage_path
        );
    """)

    # ============================================================================
    # Seed CONSUMER_STATUS_HISTORY from consumer_accounts
    # ============================================================================
    op.execute("""
        INSERT INTO public.consumer_status_history (id, consumer_account_id, from_status, to_status, changed_by_agent_id, change_source, created_at)
        SELECT
            gen_random_uuid() as id,
            ca.id as consumer_account_id,
            NULL as from_status,
            ca.status as to_status,
            'ADMIN001' as changed_by_agent_id,
            'system' as change_source,
            ca.created_at as created_at
        FROM public.consumer_accounts ca
        WHERE NOT EXISTS (
            SELECT 1 FROM public.consumer_status_history csh
            WHERE csh.consumer_account_id = ca.id
        );
    """)

    # ============================================================================
    # Seed BILL_EXTRACTED_DATA - Sample data for display
    # ============================================================================
    op.execute("""
        INSERT INTO public.bill_extracted_data (id, consumer_account_id, consumer_name, bill_month, created_at)
        SELECT
            gen_random_uuid() as id,
            ca.id as consumer_account_id,
            ca.consumer_number as consumer_name,
            NOW()::date as bill_month,
            NOW() as created_at
        FROM public.consumer_accounts ca
        WHERE NOT EXISTS (
            SELECT 1 FROM public.bill_extracted_data bed
            WHERE bed.consumer_account_id = ca.id
        )
        LIMIT 100;
    """)


def downgrade() -> None:
    # Delete seeded data (in reverse order)
    op.execute("DELETE FROM public.bill_extracted_data WHERE consumer_name IS NOT NULL")
    op.execute("DELETE FROM public.consumer_status_history WHERE change_source = 'system'")
    op.execute("DELETE FROM public.bill_files")
    op.execute("DELETE FROM public.consumer_accounts")
    op.execute("DELETE FROM public.users WHERE phone_number LIKE '+91-%'")
    op.execute("DELETE FROM public.agents WHERE id IN ('ADMIN001', 'EVAL001', 'PROP001', 'SALES001')")
