"""Create public schema for platform - shared by mobile, dashboard, and backend sync

Revision ID: 002_public_schema
Revises: e82f921c174b
Create Date: 2025-12-12

This migration creates the PUBLIC schema tables that are:
- Shared by all three apps (mobile, dashboard, backend)
- Read/write by dashboard and mobile
- Write-only by backend (syncing bills)
- The single source of truth for platform data
"""

# revision identifiers, used by Alembic.
revision = '002_public_schema'
down_revision = '1493d6bac662'
branch_labels = None
depends_on = None

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, ENUM, TIMESTAMP, JSONB


def upgrade() -> None:
    # Ensure public schema exists
    op.execute("CREATE SCHEMA IF NOT EXISTS public")

    # ============================================================================
    # Create ENUM types for public schema
    # ============================================================================
    op.execute("""
        DO $$ BEGIN
            CREATE TYPE agent_role_enum AS ENUM ('admin', 'evaluator', 'proposal_maker', 'sales');
        EXCEPTION
            WHEN duplicate_object THEN null;
        END $$;
    """)

    op.execute("""
        DO $$ BEGIN
            CREATE TYPE consumer_status_enum AS ENUM (
                'consumer_added',
                'evaluation_pending',
                'evaluation_done',
                're_evaluation_pending',
                're_evaluation_done',
                'proposal_pending',
                'proposal_done',
                're_proposal_pending',
                're_proposal_done',
                'forward_proposal',
                'sales_decision',
                'follow_up_pending',
                'follow_up_decision',
                'paid',
                'inactive',
                'next_month_prospect',
                'sales_forward_pending',
                'sales_forward_rejected',
                'sales_reply',
                'sales_followup_pending',
                'sales_followup_rejected'
            );
        EXCEPTION
            WHEN duplicate_object THEN null;
        END $$;
    """)

    op.execute("""
        DO $$ BEGIN
            CREATE TYPE priority_enum AS ENUM ('low', 'medium', 'high');
        EXCEPTION
            WHEN duplicate_object THEN null;
        END $$;
    """)

    op.execute("""
        DO $$ BEGIN
            CREATE TYPE payment_type_enum AS ENUM ('full', 'installment');
        EXCEPTION
            WHEN duplicate_object THEN null;
        END $$;
    """)

    op.execute("""
        DO $$ BEGIN
            CREATE TYPE payment_status_enum AS ENUM ('pending', 'completed', 'failed', 'refunded');
        EXCEPTION
            WHEN duplicate_object THEN null;
        END $$;
    """)

    op.execute("""
        DO $$ BEGIN
            CREATE TYPE change_source_enum AS ENUM ('system', 'admin', 'evaluator', 'sales', 'scheduler');
        EXCEPTION
            WHEN duplicate_object THEN null;
        END $$;
    """)

    # ============================================================================
    # 1. USERS TABLE - Consumer app users
    # ============================================================================
    op.create_table(
        'users',
        sa.Column('id', UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), primary_key=True),
        sa.Column('first_name', sa.String(100), nullable=False),
        sa.Column('last_name', sa.String(100), nullable=False),
        sa.Column('phone_number', sa.String(15), unique=True, nullable=False, index=True),
        sa.Column('email', sa.String(255), unique=True, nullable=False, index=True),
        sa.Column('status', sa.String(50), nullable=False, default='active'),
        sa.Column('last_login_at', TIMESTAMP(timezone=True), nullable=True),
        sa.Column('created_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='public',
        comment='Consumer app users (mobile & web)'
    )
    op.create_index('idx_users_email', 'users', ['email'], schema='public')
    op.create_index('idx_users_phone', 'users', ['phone_number'], schema='public')

    # ============================================================================
    # 2. AGENTS TABLE - Admin dashboard staff users
    # ============================================================================
    op.create_table(
        'agents',
        sa.Column('id', sa.String(50), primary_key=True),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('email', sa.String(255), unique=True, nullable=False, index=True),
        sa.Column('phone', sa.String(20), nullable=True),
        sa.Column('role', ENUM('admin', 'evaluator', 'proposal_maker', 'sales', name='agent_role_enum', create_type=False), nullable=False),
        sa.Column('password_hash', sa.String(255), nullable=False),
        sa.Column('active', sa.Boolean(), nullable=False, default=True),
        sa.Column('created_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('last_login', TIMESTAMP(timezone=True), nullable=True),
        sa.Column('updated_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='public',
        comment='Admin dashboard staff users (evaluators, proposal makers, sales, admins)'
    )
    op.create_index('idx_agents_email', 'agents', ['email'], schema='public')
    op.create_index('idx_agents_role', 'agents', ['role'], schema='public')
    op.create_index('idx_agents_active', 'agents', ['active'], schema='public')

    # ============================================================================
    # 3. CONSUMER_ACCOUNTS TABLE - Platform consumer records
    # ============================================================================
    op.create_table(
        'consumer_accounts',
        sa.Column('id', UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), primary_key=True),
        sa.Column('user_id', UUID(as_uuid=True), sa.ForeignKey('public.users.id', ondelete='CASCADE'), nullable=True, index=True),
        sa.Column('consumer_number', sa.String(50), unique=True, nullable=False, index=True),
        sa.Column('status', ENUM('consumer_added', 'evaluation_pending', 'evaluation_done', 're_evaluation_pending',
                                're_evaluation_done', 'proposal_pending', 'proposal_done', 're_proposal_pending',
                                're_proposal_done', 'forward_proposal', 'sales_decision', 'follow_up_pending',
                                'follow_up_decision', 'paid', 'inactive', 'next_month_prospect',
                                'sales_forward_pending', 'sales_forward_rejected', 'sales_reply',
                                'sales_followup_pending', 'sales_followup_rejected',
                                name='consumer_status_enum', create_type=False),
                  nullable=False, default='consumer_added'),
        sa.Column('registered_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('registered_by', sa.String(50), sa.ForeignKey('public.agents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('assigned_to', sa.String(50), sa.ForeignKey('public.agents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('bill_details_excel', sa.String(500), nullable=True),
        sa.Column('evaluation_sheet', sa.String(500), nullable=True),
        sa.Column('evaluation_uploaded_by', sa.String(50), sa.ForeignKey('public.agents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('evaluation_uploaded_at', TIMESTAMP(timezone=True), nullable=True),
        sa.Column('proposal_sheet', sa.String(500), nullable=True),
        sa.Column('proposal_uploaded_by', sa.String(50), sa.ForeignKey('public.agents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('proposal_uploaded_at', TIMESTAMP(timezone=True), nullable=True),
        sa.Column('last_updated', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('created_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='public',
        comment='Consumer accounts - platform records for all consumers'
    )
    op.create_index('idx_consumer_accounts_consumer_number', 'consumer_accounts', ['consumer_number'], schema='public')
    op.create_index('idx_consumer_accounts_status', 'consumer_accounts', ['status'], schema='public')
    op.create_index('idx_consumer_accounts_user_id', 'consumer_accounts', ['user_id'], schema='public')
    op.create_index('idx_consumer_accounts_registered_by', 'consumer_accounts', ['registered_by'], schema='public')
    op.create_index('idx_consumer_accounts_assigned_to', 'consumer_accounts', ['assigned_to'], schema='public')

    # ============================================================================
    # 4. CONSUMER_STATUS_HISTORY TABLE - Audit trail for status changes
    # ============================================================================
    op.create_table(
        'consumer_status_history',
        sa.Column('id', UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), primary_key=True),
        sa.Column('consumer_account_id', UUID(as_uuid=True), sa.ForeignKey('public.consumer_accounts.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('from_status', sa.String(100), nullable=True),
        sa.Column('to_status', sa.String(100), nullable=False),
        sa.Column('changed_by_user_id', UUID(as_uuid=True), sa.ForeignKey('public.users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('changed_by_agent_id', sa.String(50), sa.ForeignKey('public.agents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('change_source', ENUM('system', 'admin', 'evaluator', 'sales', 'scheduler', name='change_source_enum', create_type=False),
                  nullable=False, default='system'),
        sa.Column('created_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='public',
        comment='Audit trail of consumer status changes'
    )
    op.create_index('idx_consumer_status_history_consumer_id', 'consumer_status_history', ['consumer_account_id'], schema='public')
    op.create_index('idx_consumer_status_history_to_status', 'consumer_status_history', ['to_status'], schema='public')

    # ============================================================================
    # 5. BILL_FILES TABLE - Bills synced from backend
    # ============================================================================
    op.create_table(
        'bill_files',
        sa.Column('id', UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), primary_key=True),
        sa.Column('consumer_account_id', UUID(as_uuid=True), sa.ForeignKey('public.consumer_accounts.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('file_name', sa.String(255), nullable=False),
        sa.Column('month', sa.Integer(), nullable=True),
        sa.Column('year', sa.Integer(), nullable=True),
        sa.Column('storage_url', sa.String(500), nullable=True),
        sa.Column('created_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='public',
        comment='Bill files synced from backend automation'
    )
    op.create_index('idx_bill_files_consumer_id', 'bill_files', ['consumer_account_id'], schema='public')
    op.create_index('idx_bill_files_year_month', 'bill_files', ['year', 'month'], schema='public')

    # ============================================================================
    # 6. BILL_EXTRACTED_DATA TABLE - Parsed bill data
    # ============================================================================
    op.create_table(
        'bill_extracted_data',
        sa.Column('id', UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), primary_key=True),
        sa.Column('consumer_account_id', UUID(as_uuid=True), sa.ForeignKey('public.consumer_accounts.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('bill_month', sa.Date(), nullable=True),
        sa.Column('consumer_name', sa.String(255), nullable=True),
        sa.Column('address', sa.Text(), nullable=True),
        sa.Column('meter_no', sa.String(100), nullable=True),
        sa.Column('date_of_connection', sa.Date(), nullable=True),
        sa.Column('sanctioned_load_kw', sa.Numeric(10, 2), nullable=True),
        sa.Column('connected_load_kw', sa.Numeric(10, 2), nullable=True),
        sa.Column('contract_demand_kva', sa.Numeric(10, 2), nullable=True),
        sa.Column('tariff', sa.String(100), nullable=True),
        sa.Column('category', sa.String(100), nullable=True),
        sa.Column('total_consumption_kwh', sa.Numeric(12, 2), nullable=True),
        sa.Column('total_amount', sa.Numeric(12, 2), nullable=True),
        sa.Column('due_date', sa.Date(), nullable=True),
        sa.Column('extracted_fields', JSONB(), nullable=True),
        sa.Column('created_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='public',
        comment='Extracted data from bills for display in consumer account dashboard'
    )
    op.create_index('idx_bill_extracted_data_consumer_id', 'bill_extracted_data', ['consumer_account_id'], schema='public')

    # ============================================================================
    # 7. EVALUATIONS TABLE - Evaluation documents
    # ============================================================================
    op.create_table(
        'evaluations',
        sa.Column('id', UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), primary_key=True),
        sa.Column('consumer_account_id', UUID(as_uuid=True), sa.ForeignKey('public.consumer_accounts.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('document_url', sa.String(500), nullable=True),
        sa.Column('document_name', sa.String(255), nullable=True),
        sa.Column('evaluation_number', sa.Integer(), nullable=False, default=1),
        sa.Column('is_current', sa.Boolean(), nullable=False, default=False),
        sa.Column('uploaded_by', sa.String(50), sa.ForeignKey('public.agents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('uploaded_at', TIMESTAMP(timezone=True), nullable=True),
        sa.Column('approved_by', sa.String(50), sa.ForeignKey('public.agents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('approved_at', TIMESTAMP(timezone=True), nullable=True),
        sa.Column('is_approved', sa.Boolean(), nullable=True),
        sa.Column('created_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='public',
        comment='Evaluation documents uploaded by evaluators'
    )
    op.create_index('idx_evaluations_consumer_id', 'evaluations', ['consumer_account_id'], schema='public')
    op.create_index('idx_evaluations_is_current', 'evaluations', ['is_current'], schema='public')

    # ============================================================================
    # 8. PROPOSALS TABLE - Proposal documents
    # ============================================================================
    op.create_table(
        'proposals',
        sa.Column('id', UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), primary_key=True),
        sa.Column('consumer_account_id', UUID(as_uuid=True), sa.ForeignKey('public.consumer_accounts.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('evaluation_id', UUID(as_uuid=True), sa.ForeignKey('public.evaluations.id', ondelete='SET NULL'), nullable=True),
        sa.Column('document_url', sa.String(500), nullable=True),
        sa.Column('document_name', sa.String(255), nullable=True),
        sa.Column('proposal_number', sa.Integer(), nullable=False, default=1),
        sa.Column('is_current', sa.Boolean(), nullable=False, default=False),
        sa.Column('created_by', sa.String(50), sa.ForeignKey('public.agents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('approved_by', sa.String(50), sa.ForeignKey('public.agents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('approved_at', TIMESTAMP(timezone=True), nullable=True),
        sa.Column('is_approved', sa.Boolean(), nullable=True),
        sa.Column('forwarded_to_consumer', sa.Boolean(), nullable=False, default=False),
        sa.Column('forwarded_at', TIMESTAMP(timezone=True), nullable=True),
        sa.Column('forwarded_by', sa.String(50), sa.ForeignKey('public.agents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('updated_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='public',
        comment='Proposal documents created by proposal makers'
    )
    op.create_index('idx_proposals_consumer_id', 'proposals', ['consumer_account_id'], schema='public')
    op.create_index('idx_proposals_is_current', 'proposals', ['is_current'], schema='public')

    # ============================================================================
    # 9. WORK_LIST_ITEMS TABLE - Task management
    # ============================================================================
    op.create_table(
        'work_list_items',
        sa.Column('id', UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), primary_key=True),
        sa.Column('consumer_account_id', UUID(as_uuid=True), sa.ForeignKey('public.consumer_accounts.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('description', sa.String(500), nullable=False),
        sa.Column('category', sa.String(100), nullable=True),
        sa.Column('priority', ENUM('low', 'medium', 'high', name='priority_enum', create_type=False), nullable=False, default='medium'),
        sa.Column('completed_at', TIMESTAMP(timezone=True), nullable=True),
        sa.Column('created_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='public',
        comment='Work list items (tasks) for consumer accounts'
    )
    op.create_index('idx_work_list_items_consumer_id', 'work_list_items', ['consumer_account_id'], schema='public')
    op.create_index('idx_work_list_items_priority', 'work_list_items', ['priority'], schema='public')

    # ============================================================================
    # 10. NOTES TABLE - Staff collaboration
    # ============================================================================
    op.create_table(
        'notes',
        sa.Column('id', UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), primary_key=True),
        sa.Column('consumer_account_id', UUID(as_uuid=True), sa.ForeignKey('public.consumer_accounts.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('created_by', sa.String(50), sa.ForeignKey('public.agents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_by_name', sa.String(255), nullable=True),
        sa.Column('action', sa.String(100), nullable=True),
        sa.Column('created_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='public',
        comment='Notes and comments for consumer accounts'
    )
    op.create_index('idx_notes_consumer_id', 'notes', ['consumer_account_id'], schema='public')
    op.create_index('idx_notes_created_by', 'notes', ['created_by'], schema='public')

    # ============================================================================
    # 11. SERVICE_REQUESTS TABLE - Consumer service requests
    # ============================================================================
    op.create_table(
        'service_requests',
        sa.Column('id', UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), primary_key=True),
        sa.Column('consumer_account_id', UUID(as_uuid=True), sa.ForeignKey('public.consumer_accounts.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('user_id', UUID(as_uuid=True), sa.ForeignKey('public.users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('service_types', sa.Text(), nullable=False, comment='Array of service types as JSON'),
        sa.Column('status', sa.String(50), nullable=False, default='requested'),
        sa.Column('requested_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='public',
        comment='Consumer service requests (Solar, APFC, etc.)'
    )
    op.create_index('idx_service_requests_consumer_id', 'service_requests', ['consumer_account_id'], schema='public')
    op.create_index('idx_service_requests_user_id', 'service_requests', ['user_id'], schema='public')

    # ============================================================================
    # 12. CONSUMER_PAYMENTS TABLE - Payment records
    # ============================================================================
    op.create_table(
        'consumer_payments',
        sa.Column('id', UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), primary_key=True),
        sa.Column('consumer_account_id', UUID(as_uuid=True), sa.ForeignKey('public.consumer_accounts.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('user_id', UUID(as_uuid=True), sa.ForeignKey('public.users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('service_fee', sa.Numeric(12, 2), nullable=False),
        sa.Column('payment_type', ENUM('full', 'installment', name='payment_type_enum', create_type=False), nullable=False),
        sa.Column('number_of_installments', sa.Integer(), nullable=True),
        sa.Column('amount_per_installment', sa.Numeric(12, 2), nullable=True),
        sa.Column('transaction_id', sa.String(100), nullable=True, unique=True),
        sa.Column('transaction_date', TIMESTAMP(timezone=True), nullable=True),
        sa.Column('receipt_url', sa.String(500), nullable=True),
        sa.Column('paid_by', sa.String(255), nullable=True),
        sa.Column('paid_at', TIMESTAMP(timezone=True), nullable=True),
        sa.Column('razorpay_order_id', sa.String(100), nullable=True),
        sa.Column('razorpay_payment_id', sa.String(100), nullable=True),
        sa.Column('razorpay_signature', sa.String(255), nullable=True),
        sa.Column('status', ENUM('pending', 'completed', 'failed', 'refunded', name='payment_status_enum', create_type=False),
                  nullable=False, default='pending'),
        sa.Column('created_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        sa.Column('updated_at', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='public',
        comment='Payment records for consumers'
    )
    op.create_index('idx_consumer_payments_consumer_id', 'consumer_payments', ['consumer_account_id'], schema='public')
    op.create_index('idx_consumer_payments_transaction_id', 'consumer_payments', ['transaction_id'], schema='public')

    # ============================================================================
    # 13. AUDIT_LOGS TABLE - Compliance & change tracking
    # ============================================================================
    op.create_table(
        'audit_logs',
        sa.Column('id', UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), primary_key=True),
        sa.Column('consumer_account_id', UUID(as_uuid=True), sa.ForeignKey('public.consumer_accounts.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('action', sa.String(255), nullable=False),
        sa.Column('performed_by', sa.String(50), sa.ForeignKey('public.agents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('performed_by_name', sa.String(255), nullable=True),
        sa.Column('details', sa.Text(), nullable=True),
        sa.Column('timestamp', TIMESTAMP(timezone=True), nullable=False, server_default=sa.text('now()')),
        schema='public',
        comment='Audit logs for compliance and change tracking'
    )
    op.create_index('idx_audit_logs_consumer_id', 'audit_logs', ['consumer_account_id'], schema='public')
    op.create_index('idx_audit_logs_timestamp', 'audit_logs', ['timestamp'], schema='public')

    # ============================================================================
    # Create trigger function to update last_updated on consumer_accounts
    # ============================================================================
    op.execute("""
        CREATE OR REPLACE FUNCTION public.update_consumer_last_updated()
        RETURNS TRIGGER AS $$
        BEGIN
            UPDATE public.consumer_accounts
            SET last_updated = NOW()
            WHERE id = NEW.consumer_account_id;
            RETURN NEW;
        END;
        $$ language 'plpgsql';
    """)

    # Create triggers for related table inserts
    op.execute("""
        DROP TRIGGER IF EXISTS update_consumer_on_note_insert ON public.notes;
        CREATE TRIGGER update_consumer_on_note_insert
            AFTER INSERT ON public.notes
            FOR EACH ROW EXECUTE FUNCTION public.update_consumer_last_updated();
    """)

    op.execute("""
        DROP TRIGGER IF EXISTS update_consumer_on_work_item_insert ON public.work_list_items;
        CREATE TRIGGER update_consumer_on_work_item_insert
            AFTER INSERT ON public.work_list_items
            FOR EACH ROW EXECUTE FUNCTION public.update_consumer_last_updated();
    """)

    op.execute("""
        DROP TRIGGER IF EXISTS update_consumer_on_audit_log_insert ON public.audit_logs;
        CREATE TRIGGER update_consumer_on_audit_log_insert
            AFTER INSERT ON public.audit_logs
            FOR EACH ROW EXECUTE FUNCTION public.update_consumer_last_updated();
    """)


def downgrade() -> None:
    # Drop triggers
    op.execute("DROP TRIGGER IF EXISTS update_consumer_on_audit_log_insert ON public.audit_logs")
    op.execute("DROP TRIGGER IF EXISTS update_consumer_on_work_item_insert ON public.work_list_items")
    op.execute("DROP TRIGGER IF EXISTS update_consumer_on_note_insert ON public.notes")
    op.execute("DROP FUNCTION IF EXISTS public.update_consumer_last_updated()")

    # Drop tables (in reverse order of creation to respect FKs)
    op.drop_table('audit_logs', schema='public')
    op.drop_table('consumer_payments', schema='public')
    op.drop_table('service_requests', schema='public')
    op.drop_table('notes', schema='public')
    op.drop_table('work_list_items', schema='public')
    op.drop_table('proposals', schema='public')
    op.drop_table('evaluations', schema='public')
    op.drop_table('bill_extracted_data', schema='public')
    op.drop_table('bill_files', schema='public')
    op.drop_table('consumer_status_history', schema='public')
    op.drop_table('consumer_accounts', schema='public')
    op.drop_table('agents', schema='public')
    op.drop_table('users', schema='public')

    # Drop ENUM types
    op.execute("DROP TYPE IF EXISTS change_source_enum")
    op.execute("DROP TYPE IF EXISTS payment_status_enum")
    op.execute("DROP TYPE IF EXISTS payment_type_enum")
    op.execute("DROP TYPE IF EXISTS priority_enum")
    op.execute("DROP TYPE IF EXISTS consumer_status_enum")
    op.execute("DROP TYPE IF EXISTS agent_role_enum")
