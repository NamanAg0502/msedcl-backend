#!/usr/bin/env python3
"""Backfill script to create parsing jobs for existing bills.

This script finds all bills that don't have parsed data yet
and creates parsing jobs for them.

Usage:
    python scripts/backfill_parsing.py [--dry-run] [--limit N] [--consumer CONSUMER_NO]

Options:
    --dry-run       Show what would be done without creating jobs
    --limit N       Maximum number of jobs to create (default: no limit)
    --consumer NO   Only backfill bills for specific consumer number
"""

import argparse
import asyncio
import sys
from pathlib import Path
from uuid import uuid4

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import select, insert, and_, not_
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from src.core.config import get_settings
from src.models.tables import bills, jobs, consumers, bill_parsed_data
from src.models.enums import JobType, JobStatus


async def get_unparsed_bills(
    session: AsyncSession,
    consumer_no: str | None = None,
    limit: int | None = None,
) -> list:
    """Get bills that don't have parsed data.

    Args:
        session: Database session
        consumer_no: Optional consumer number filter
        limit: Maximum results

    Returns:
        List of (bill_id, consumer_id, consumer_no, bill_month) tuples
    """
    # Subquery to get bill_ids that already have parsed data
    parsed_bill_ids = select(bill_parsed_data.c.bill_id)

    # Query bills that don't have parsed data
    query = (
        select(
            bills.c.id,
            bills.c.consumer_id,
            consumers.c.msedcl_consumer_id,
            bills.c.bill_month,
        )
        .join(consumers, bills.c.consumer_id == consumers.c.id)
        .where(
            and_(
                not_(bills.c.id.in_(parsed_bill_ids)),
                bills.c.storage_path.isnot(None),  # Only bills with PDF
            )
        )
        .order_by(bills.c.created_at.desc())
    )

    if consumer_no:
        query = query.where(consumers.c.msedcl_consumer_id == consumer_no)

    if limit:
        query = query.limit(limit)

    result = await session.execute(query)
    return list(result.fetchall())


async def get_existing_parsing_jobs(
    session: AsyncSession,
    bill_ids: list,
) -> set:
    """Get bill_ids that already have pending/processing parsing jobs.

    Args:
        session: Database session
        bill_ids: List of bill UUIDs to check

    Returns:
        Set of bill_ids with existing jobs
    """
    if not bill_ids:
        return set()

    query = (
        select(jobs.c.bill_id)
        .where(
            and_(
                jobs.c.bill_id.in_(bill_ids),
                jobs.c.type == JobType.PARSING.value,
                jobs.c.status.in_([
                    JobStatus.PENDING.value,
                    JobStatus.PROCESSING.value,
                    JobStatus.WAITING_RETRY.value,
                ]),
            )
        )
    )

    result = await session.execute(query)
    return {row[0] for row in result.fetchall()}


async def create_parsing_jobs(
    session: AsyncSession,
    bills_to_parse: list,
    existing_jobs: set,
    dry_run: bool = False,
) -> int:
    """Create parsing jobs for unparsed bills.

    Args:
        session: Database session
        bills_to_parse: List of (bill_id, consumer_id, consumer_no, bill_month)
        existing_jobs: Set of bill_ids with existing jobs
        dry_run: If True, don't actually create jobs

    Returns:
        Number of jobs created
    """
    created = 0

    for bill_id, consumer_id, consumer_no, bill_month in bills_to_parse:
        # Skip if already has a pending job
        if bill_id in existing_jobs:
            print(f"  Skipping {consumer_no} {bill_month}: already has pending job")
            continue

        if dry_run:
            print(f"  Would create job for {consumer_no} {bill_month} (bill_id={bill_id})")
            created += 1
            continue

        # Create parsing job
        job_id = uuid4()
        insert_stmt = insert(jobs).values(
            id=job_id,
            type=JobType.PARSING.value,
            consumer_id=consumer_id,
            bill_id=bill_id,
            status=JobStatus.PENDING.value,
            priority=0,  # Lower priority than new bills
            attempt=0,
        )

        await session.execute(insert_stmt)
        print(f"  Created job {job_id} for {consumer_no} {bill_month}")
        created += 1

    if not dry_run:
        await session.commit()

    return created


async def main():
    parser = argparse.ArgumentParser(
        description="Backfill parsing jobs for existing bills"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be done without creating jobs",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of jobs to create",
    )
    parser.add_argument(
        "--consumer",
        type=str,
        default=None,
        help="Only backfill bills for specific consumer number",
    )

    args = parser.parse_args()

    # Get settings
    settings = get_settings()

    if not settings.DATABASE_URL:
        print("ERROR: DATABASE_URL not set")
        sys.exit(1)

    # Create database connection
    connect_args = {}
    if settings.DATABASE_SCHEMA and settings.DATABASE_SCHEMA != "public":
        connect_args["server_settings"] = {
            "search_path": f"{settings.DATABASE_SCHEMA}, public"
        }

    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=False,
        connect_args=connect_args,
    )

    session_factory = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    print("=" * 60)
    print("MSEDCL Bill Parsing Backfill Script")
    print("=" * 60)

    if args.dry_run:
        print("\n*** DRY RUN MODE - No jobs will be created ***\n")

    if args.consumer:
        print(f"Filtering by consumer: {args.consumer}")

    if args.limit:
        print(f"Limiting to {args.limit} jobs")

    async with session_factory() as session:
        # Find unparsed bills
        print("\nFinding bills without parsed data...")
        unparsed_bills = await get_unparsed_bills(
            session,
            consumer_no=args.consumer,
            limit=args.limit,
        )

        if not unparsed_bills:
            print("No unparsed bills found!")
            return

        print(f"Found {len(unparsed_bills)} unparsed bills")

        # Check for existing jobs
        print("\nChecking for existing parsing jobs...")
        bill_ids = [b[0] for b in unparsed_bills]
        existing_jobs = await get_existing_parsing_jobs(session, bill_ids)
        print(f"Found {len(existing_jobs)} bills with existing jobs")

        # Create jobs
        print("\nCreating parsing jobs...")
        created = await create_parsing_jobs(
            session,
            unparsed_bills,
            existing_jobs,
            dry_run=args.dry_run,
        )

        print("\n" + "=" * 60)
        if args.dry_run:
            print(f"Would create {created} parsing jobs")
        else:
            print(f"Created {created} parsing jobs")
        print("=" * 60)

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
