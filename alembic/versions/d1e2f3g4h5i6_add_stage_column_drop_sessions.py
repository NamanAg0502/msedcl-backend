"""Add stage column to jobs and drop consumer_sessions table

Revision ID: d1e2f3g4h5i6
Revises: c1d2e3f4g5h6
Create Date: 2025-12-20

This migration:
- Adds 'stage' column to jobs table for workflow stage tracking
- Drops consumer_sessions table (session management removed)
"""

import sqlalchemy as sa

from alembic import op

# revision identifiers
revision = "d1e2f3g4h5i6"
down_revision = "c1d2e3f4g5h6"
branch_labels = None
depends_on = None

# Schema name from environment or default
SCHEMA = "msedcl"


def upgrade() -> None:
    # Add stage column to jobs table
    op.add_column(
        "jobs",
        sa.Column(
            "stage",
            sa.String(50),
            nullable=True,
            comment="Current workflow stage (e.g., reg_started, sync_login_completed)",
        ),
        schema=SCHEMA,
    )

    # Create index on stage column for filtering
    op.create_index(
        "ix_jobs_stage",
        "jobs",
        ["stage"],
        schema=SCHEMA,
    )

    # Drop consumer_sessions table (no longer needed)
    op.drop_table("consumer_sessions", schema=SCHEMA)


def downgrade() -> None:
    # Recreate consumer_sessions table
    op.create_table(
        "consumer_sessions",
        sa.Column(
            "id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "consumer_id",
            sa.dialects.postgresql.UUID(as_uuid=True),
            sa.ForeignKey("consumers.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "session_data",
            sa.dialects.postgresql.JSONB,
            nullable=False,
        ),
        sa.Column(
            "validated_at",
            sa.dialects.postgresql.TIMESTAMP(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.dialects.postgresql.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        schema=SCHEMA,
    )

    # Drop stage index
    op.drop_index("ix_jobs_stage", table_name="jobs", schema=SCHEMA)

    # Drop stage column
    op.drop_column("jobs", "stage", schema=SCHEMA)
