#!/usr/bin/env python3
"""Export parsed bills to CSV.

Usage:
    python scripts/export_bills_csv.py <consumer_id> [--output FILE]

Examples:
    python scripts/export_bills_csv.py 666f8a51-cf1e-4df5-96b4-4ea82ce6a5e4
    python scripts/export_bills_csv.py 666f8a51-cf1e-4df5-96b4-4ea82ce6a5e4 --output my_bills.csv
"""

import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path
from uuid import UUID

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))


async def export_bills(consumer_id: UUID, output_path: Path) -> None:
    """Export all parsed bills for a consumer to CSV."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

    from src.core.config import get_settings
    from src.parser.exporter.excel_exporter import ExcelExporter

    settings = get_settings()

    if not settings.DATABASE_URL:
        print("ERROR: DATABASE_URL not set")
        return

    # Create async engine
    db_url = settings.DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://")
    engine = create_async_engine(db_url)
    async_session = async_sessionmaker(engine, expire_on_commit=False)

    async with async_session() as session:
        # Get consumer info
        result = await session.execute(
            text("SELECT msedcl_consumer_id FROM consumers WHERE id = :id"),
            {"id": str(consumer_id)},
        )
        consumer = result.fetchone()
        if not consumer:
            print(f"Consumer not found: {consumer_id}")
            return

        consumer_no = consumer[0]
        print(f"Exporting bills for consumer: {consumer_no}")

        # Get all parsed bill data
        result = await session.execute(
            text("""
                SELECT
                    bp.*,
                    b.bill_month
                FROM bill_parsed_data bp
                JOIN bills b ON bp.bill_id = b.id
                WHERE b.consumer_id = :consumer_id
                ORDER BY b.bill_month DESC
            """),
            {"consumer_id": str(consumer_id)},
        )
        rows = result.fetchall()
        columns = result.keys()

        if not rows:
            print("No parsed bills found. Run parse_consumer_bills.py first.")
            return

        # Convert to list of dicts
        bills = []
        for row in rows:
            bill = dict(zip(columns, row))
            # Convert dates to strings for CSV
            for key, value in bill.items():
                if hasattr(value, "isoformat"):
                    bill[key] = value.isoformat()
            bills.append(bill)

        print(f"Found {len(bills)} parsed bills")

        # Export to CSV
        exporter = ExcelExporter()
        csv_path = exporter.export_csv(bills, output_path)

        print(f"\nCSV exported to: {csv_path}")
        print(f"File size: {csv_path.stat().st_size:,} bytes")

    await engine.dispose()


async def main():
    parser = argparse.ArgumentParser(description="Export parsed bills to CSV")
    parser.add_argument("consumer_id", type=str, help="Consumer UUID")
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        default=None,
        help="Output CSV file path (default: bills_<consumer_no>_<date>.csv)",
    )

    args = parser.parse_args()

    try:
        consumer_id = UUID(args.consumer_id)
    except ValueError:
        print(f"Invalid consumer ID: {args.consumer_id}")
        sys.exit(1)

    # Generate default output path
    if args.output:
        output_path = Path(args.output)
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = Path(f"output/bills_{timestamp}.csv")

    # Ensure output directory exists
    output_path.parent.mkdir(parents=True, exist_ok=True)

    await export_bills(consumer_id, output_path)


if __name__ == "__main__":
    asyncio.run(main())
