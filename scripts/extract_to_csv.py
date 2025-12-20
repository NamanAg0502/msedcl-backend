#!/usr/bin/env python3
"""Extract bill data from PDFs and export to CSV.

This script directly extracts data from PDF files and exports to CSV,
without requiring database access.

Usage:
    python scripts/extract_to_csv.py <pdf_path_or_directory> [--output FILE]

Examples:
    # Single PDF
    python scripts/extract_to_csv.py docs/2024-12.pdf

    # All PDFs in a directory
    python scripts/extract_to_csv.py docs/

    # Custom output
    python scripts/extract_to_csv.py docs/ --output my_bills.csv
"""

import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))


async def extract_to_csv(input_path: Path, output_path: Path) -> None:
    """Extract bill data from PDFs and export to CSV."""
    from src.parser.extractor.pdfplumber_extractor import PdfplumberExtractor
    from src.parser.templates.ht_industrial_patterns import extract_all_fields
    from src.parser.exporter.excel_exporter import ExcelExporter

    # Find PDF files
    if input_path.is_file():
        pdf_files = [input_path]
    else:
        pdf_files = sorted(input_path.glob("*.pdf"))

    if not pdf_files:
        print(f"No PDF files found in: {input_path}")
        return

    print(f"Found {len(pdf_files)} PDF file(s)")

    # Initialize extractor
    extractor = PdfplumberExtractor()
    await extractor.initialize()

    bills = []
    for i, pdf in enumerate(pdf_files, 1):
        print(f"[{i}/{len(pdf_files)}] Processing: {pdf.name}...", end=" ")

        try:
            result = await extractor.extract(pdf)

            if not result.success:
                print(f"FAILED: {result.error}")
                continue

            # Build tables text
            tables_text = ""
            for table in result.tables:
                for row in table:
                    tables_text += " | ".join(str(cell) for cell in row) + "\n"

            # Extract fields
            fields = extract_all_fields(result.raw_text, tables_text)

            # Add source file info
            fields["_source_file"] = pdf.name
            fields["_extracted_at"] = datetime.now().isoformat()

            bills.append(fields)
            print(f"OK ({len(fields)} fields)")

        except Exception as e:
            print(f"ERROR: {e}")

    await extractor.cleanup()

    if not bills:
        print("No bills extracted successfully")
        return

    # Export to CSV
    exporter = ExcelExporter()

    # Remove metadata fields for clean export
    clean_bills = []
    for bill in bills:
        clean_bill = {k: v for k, v in bill.items() if not k.startswith("_")}
        clean_bills.append(clean_bill)

    # Export with all columns (include empty ones for baseline compatibility)
    csv_path = exporter.export_csv(clean_bills, output_path, include_empty_columns=True)

    print(f"\n{'='*60}")
    print(f"CSV exported to: {csv_path}")
    print(f"Bills exported: {len(bills)}")
    print(f"File size: {csv_path.stat().st_size:,} bytes")


async def main():
    parser = argparse.ArgumentParser(description="Extract bill data from PDFs to CSV")
    parser.add_argument(
        "input",
        type=str,
        help="PDF file or directory containing PDFs",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        default=None,
        help="Output CSV file path (default: bills_<timestamp>.csv)",
    )

    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Input path not found: {input_path}")
        sys.exit(1)

    # Generate default output path
    if args.output:
        output_path = Path(args.output)
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = Path(f"output/bills_{timestamp}.csv")

    # Ensure output directory exists
    output_path.parent.mkdir(parents=True, exist_ok=True)

    await extract_to_csv(input_path, output_path)


if __name__ == "__main__":
    asyncio.run(main())
