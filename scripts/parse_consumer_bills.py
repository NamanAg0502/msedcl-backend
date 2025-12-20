#!/usr/bin/env python3
"""Parse unparsed bills for a specific consumer.

This script finds all bills for a given consumer that don't have parsed data
and parses them directly (without creating jobs).

Usage:
    python scripts/parse_consumer_bills.py <consumer_id> [--dry-run] [--limit N]

Arguments:
    consumer_id     UUID of the consumer

Options:
    --dry-run       Show what would be done without actually parsing
    --limit N       Maximum number of bills to parse (default: no limit)
    --clean         Delete existing parsed data before parsing (re-parse all bills)
"""

import argparse
import asyncio
import sys
from pathlib import Path
from uuid import UUID

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))


async def main():
    parser = argparse.ArgumentParser(
        description="Parse unparsed bills for a specific consumer"
    )
    parser.add_argument(
        "consumer_id",
        type=str,
        help="UUID of the consumer",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be done without actually parsing",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of bills to parse",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Delete existing parsed data before parsing (re-parse all bills)",
    )

    args = parser.parse_args()

    # Validate consumer_id as UUID
    try:
        consumer_id = UUID(args.consumer_id)
    except ValueError:
        print(f"ERROR: Invalid consumer_id UUID: {args.consumer_id}")
        sys.exit(1)

    # Import dependencies
    from sqlalchemy import select, and_, not_
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

    from src.core.config import get_settings
    from src.models.tables import bills, consumers, bill_parsed_data
    from src.repositories.bill_repository import BillRepository
    from src.repositories.consumer_repository import ConsumerRepository
    from src.repositories.parsed_data_repository import ParsedDataRepository
    from src.repositories.storage_repository import get_storage_repository
    from src.parser.service import ParserService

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
    print("MSEDCL Bill Parser - Consumer Bills")
    print("=" * 60)
    print(f"\nConsumer ID: {consumer_id}")

    if args.dry_run:
        print("\n*** DRY RUN MODE - No parsing will be done ***\n")

    if args.limit:
        print(f"Limiting to {args.limit} bills")

    async with session_factory() as session:
        # Get consumer info
        consumer_repo = ConsumerRepository(session)
        consumer = await consumer_repo.get_by_id(consumer_id)

        if not consumer:
            print(f"ERROR: Consumer {consumer_id} not found")
            sys.exit(1)

        print(f"Consumer Number: {consumer.msedcl_consumer_id}")

        # Clean existing parsed data if requested
        if args.clean:
            print("\nCleaning existing parsed data...")
            from sqlalchemy import delete

            # Get bill IDs for this consumer
            bill_ids_query = select(bills.c.id).where(bills.c.consumer_id == consumer_id)
            bill_ids_result = await session.execute(bill_ids_query)
            bill_ids = [row[0] for row in bill_ids_result.fetchall()]

            if bill_ids:
                # Delete parsed data for these bills
                delete_stmt = delete(bill_parsed_data).where(
                    bill_parsed_data.c.bill_id.in_(bill_ids)
                )
                result = await session.execute(delete_stmt)
                await session.commit()
                print(f"Deleted {result.rowcount} parsed data records")

                # Reset bill parsing_status to pending
                from sqlalchemy import update
                update_stmt = (
                    update(bills)
                    .where(bills.c.id.in_(bill_ids))
                    .values(parsing_status="pending")
                )
                await session.execute(update_stmt)
                await session.commit()
                print(f"Reset {len(bill_ids)} bills to 'pending' parsing_status")

        # Find unparsed bills
        print("\nFinding unparsed bills...")

        # Subquery to get bill_ids that already have parsed data
        parsed_bill_ids = select(bill_parsed_data.c.bill_id)

        # Query bills that don't have parsed data
        # Note: Database schema uses bill_date, pdf_url, created_at
        # (different from the model which has bill_month, storage_path, downloaded_at)
        from sqlalchemy import column
        query = (
            select(
                bills.c.id,
                column("pdf_url").label("pdf_url"),
                column("bill_date").label("bill_date"),
                bills.c.created_at,
            )
            .select_from(bills)
            .where(
                and_(
                    bills.c.consumer_id == consumer_id,
                    not_(bills.c.id.in_(parsed_bill_ids)),
                    column("pdf_url").isnot(None),  # Only bills with PDF
                )
            )
            .order_by(bills.c.created_at.desc())
        )

        if args.limit:
            query = query.limit(args.limit)

        result = await session.execute(query)
        unparsed_bills = result.fetchall()

        if not unparsed_bills:
            print("No unparsed bills found!")
            await engine.dispose()
            return

        print(f"Found {len(unparsed_bills)} unparsed bills")

        if args.dry_run:
            print("\nBills that would be parsed:")
            for bill in unparsed_bills:
                date_str = bill.bill_date.strftime("%Y-%m-%d") if bill.bill_date else "unknown"
                print(f"  - {date_str}: {bill.pdf_url}")
            print(f"\nTotal: {len(unparsed_bills)} bills")
            await engine.dispose()
            return

        # Initialize storage and parser
        storage_repo = get_storage_repository()
        parser_service = ParserService()

        print("\nInitializing parser...")
        if not await parser_service.initialize():
            print("ERROR: Failed to initialize parser service")
            sys.exit(1)

        # Parse each bill - use fresh session for each to avoid greenlet issues
        success_count = 0
        error_count = 0

        try:
            for i, bill in enumerate(unparsed_bills, 1):
                date_str = bill.bill_date.strftime("%Y-%m-%d") if bill.bill_date else "unknown"
                print(f"\n[{i}/{len(unparsed_bills)}] Parsing bill from {date_str}...")

                # Use fresh session for each bill to avoid greenlet context issues
                async with session_factory() as bill_session:
                    bill_repo = BillRepository(bill_session)
                    parsed_repo = ParsedDataRepository(bill_session)

                    try:
                        # Update bill parsing_status to processing
                        await bill_repo.update(bill.id, {"parsing_status": "processing"})

                        # Download PDF
                        print(f"  Downloading from {bill.pdf_url}...")
                        pdf_bytes = await storage_repo.download_bill_pdf(bill.pdf_url)
                        print(f"  Downloaded {len(pdf_bytes)} bytes")

                        # Parse PDF
                        print("  Parsing PDF...")
                        fields, validation_result = await parser_service.parse_pdf_bytes(
                            pdf_bytes=pdf_bytes,
                            bill_id=bill.id,
                            consumer_no=consumer.msedcl_consumer_id,
                        )

                        # Prepare and save data
                        storage_data = parser_service.prepare_for_storage(fields, validation_result)
                        parsed_data = await parsed_repo.create(storage_data)

                        # Update bill parsing_status
                        await bill_repo.update(bill.id, {"parsing_status": "completed"})

                        print(f"  ✓ Parsed successfully!")
                        print(f"    Validation: {validation_result.status}")
                        print(f"    Confidence: {validation_result.confidence_score:.2f}")
                        print(f"    Fields extracted: {len(fields)}")

                        success_count += 1

                    except Exception as e:
                        print(f"  ✗ Failed: {str(e)}")
                        error_count += 1

                        # Update bill parsing_status to failed - use fresh session
                        try:
                            async with session_factory() as err_session:
                                err_bill_repo = BillRepository(err_session)
                                await err_bill_repo.update(bill.id, {"parsing_status": "failed"})
                        except Exception:
                            pass

        finally:
            await parser_service.cleanup()

        print("\n" + "=" * 60)
        print(f"Parsing Complete!")
        print(f"  Success: {success_count}")
        print(f"  Errors: {error_count}")
        print("=" * 60)

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
