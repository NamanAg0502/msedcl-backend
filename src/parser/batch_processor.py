"""Batch processor for MSEDCL bill PDFs.

Processes multiple PDF files, extracts data, exports to Excel,
and uploads to Supabase storage.
"""

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import structlog

from src.core.logging import get_logger
from src.parser.extractor.pdfplumber_extractor import PdfplumberExtractor
from src.parser.exporter.excel_exporter import ExcelExporter
from src.parser.templates.ht_industrial_patterns import extract_all_fields
from src.storage.supabase_client import SupabaseStorageClient

logger = get_logger(__name__)


class BatchProcessor:
    """Process multiple PDF bills and export to Excel."""

    def __init__(self):
        """Initialize batch processor."""
        self.extractor = PdfplumberExtractor()
        self.exporter = ExcelExporter()
        self.storage = SupabaseStorageClient()
        self.log = structlog.get_logger(__name__)

    async def initialize(self):
        """Initialize the extractor."""
        await self.extractor.initialize()

    async def cleanup(self):
        """Cleanup resources."""
        await self.extractor.cleanup()

    async def process_pdf(self, pdf_path: Path) -> dict[str, Any]:
        """Process a single PDF and extract fields.

        Args:
            pdf_path: Path to PDF file.

        Returns:
            Dictionary of extracted fields.
        """
        self.log.info("Processing PDF", path=str(pdf_path))

        result = await self.extractor.extract(pdf_path)

        if not result.success:
            self.log.error("PDF extraction failed", path=str(pdf_path), error=result.error)
            return {"_error": result.error, "_file": str(pdf_path)}

        # Build tables text
        tables_text = ""
        for table in result.tables:
            for row in table:
                tables_text += " | ".join(str(cell) for cell in row) + "\n"

        # Extract fields using patterns
        fields = extract_all_fields(result.raw_text, tables_text)

        # Add metadata
        fields["_source_file"] = pdf_path.name
        fields["_extracted_at"] = datetime.now().isoformat()

        self.log.info("PDF processed successfully", path=str(pdf_path), fields_count=len(fields))

        return fields

    async def process_directory(
        self,
        directory: Path,
        pattern: str = "*.pdf",
    ) -> list[dict[str, Any]]:
        """Process all PDFs in a directory.

        Args:
            directory: Directory containing PDF files.
            pattern: Glob pattern for PDF files.

        Returns:
            List of extracted field dictionaries.
        """
        pdf_files = sorted(directory.glob(pattern))

        if not pdf_files:
            self.log.warning("No PDF files found", directory=str(directory), pattern=pattern)
            return []

        self.log.info("Processing directory", directory=str(directory), file_count=len(pdf_files))

        results = []
        for pdf_path in pdf_files:
            try:
                fields = await self.process_pdf(pdf_path)
                results.append(fields)
            except Exception as e:
                self.log.error("Failed to process PDF", path=str(pdf_path), error=str(e))
                results.append({"_error": str(e), "_file": str(pdf_path)})

        return results

    async def process_files(self, pdf_paths: list[Path]) -> list[dict[str, Any]]:
        """Process a list of PDF files.

        Args:
            pdf_paths: List of paths to PDF files.

        Returns:
            List of extracted field dictionaries.
        """
        self.log.info("Processing files", file_count=len(pdf_paths))

        results = []
        for pdf_path in pdf_paths:
            try:
                fields = await self.process_pdf(pdf_path)
                results.append(fields)
            except Exception as e:
                self.log.error("Failed to process PDF", path=str(pdf_path), error=str(e))
                results.append({"_error": str(e), "_file": str(pdf_path)})

        return results

    def export_to_excel(
        self,
        bills: list[dict[str, Any]],
        output_path: Path,
    ) -> Path:
        """Export extracted bills to Excel.

        Args:
            bills: List of bill dictionaries.
            output_path: Path for output Excel file.

        Returns:
            Path to created Excel file.
        """
        self.log.info("Exporting to Excel", output_path=str(output_path), bill_count=len(bills))

        # Remove metadata fields for clean export
        clean_bills = []
        for bill in bills:
            clean_bill = {k: v for k, v in bill.items() if not k.startswith("_")}
            clean_bills.append(clean_bill)

        return self.exporter.export(clean_bills, output_path)

    async def upload_excel_to_supabase(
        self,
        excel_path: Path,
        storage_folder: str = "exports",
    ) -> str:
        """Upload Excel file to Supabase storage.

        Args:
            excel_path: Path to Excel file.
            storage_folder: Folder in Supabase bucket.

        Returns:
            Storage path in Supabase.
        """
        self.log.info("Uploading Excel to Supabase", path=str(excel_path))

        # Read Excel file
        with open(excel_path, "rb") as f:
            excel_content = f.read()

        # Generate storage path
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        storage_path = f"{storage_folder}/{excel_path.stem}_{timestamp}.xlsx"

        # Upload to Supabase
        client = self.storage._get_client()
        client.storage.from_(self.storage.bucket_name).upload(
            path=storage_path,
            file=excel_content,
            file_options={
                "content-type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "upsert": "true",
            },
        )

        self.log.info("Excel uploaded to Supabase", storage_path=storage_path)

        return storage_path

    async def process_and_export(
        self,
        pdf_paths: list[Path] | Path,
        output_excel: Path,
        upload_to_supabase: bool = False,
    ) -> dict[str, Any]:
        """Process PDFs, export to Excel, and optionally upload to Supabase.

        Args:
            pdf_paths: List of PDF paths or directory path.
            output_excel: Path for output Excel file.
            upload_to_supabase: Whether to upload Excel to Supabase.

        Returns:
            Dictionary with results:
                - bills_processed: Number of bills processed
                - bills_failed: Number of failed extractions
                - excel_path: Path to Excel file
                - supabase_path: Supabase storage path (if uploaded)
        """
        await self.initialize()

        try:
            # Process PDFs
            if isinstance(pdf_paths, Path) and pdf_paths.is_dir():
                bills = await self.process_directory(pdf_paths)
            elif isinstance(pdf_paths, Path):
                bills = await self.process_files([pdf_paths])
            else:
                bills = await self.process_files(pdf_paths)

            # Count successes and failures
            successful = [b for b in bills if "_error" not in b]
            failed = [b for b in bills if "_error" in b]

            # Export to Excel
            excel_path = self.export_to_excel(successful, output_excel)

            result = {
                "bills_processed": len(successful),
                "bills_failed": len(failed),
                "excel_path": str(excel_path),
                "failed_files": [b.get("_file") for b in failed],
            }

            # Upload to Supabase if requested
            if upload_to_supabase and successful:
                try:
                    supabase_path = await self.upload_excel_to_supabase(excel_path)
                    result["supabase_path"] = supabase_path
                    result["supabase_url"] = await self.storage.get_public_url(supabase_path)
                except Exception as e:
                    self.log.error("Failed to upload to Supabase", error=str(e))
                    result["supabase_error"] = str(e)

            return result

        finally:
            await self.cleanup()


async def main():
    """Example usage."""
    processor = BatchProcessor()

    # Process single PDF
    pdf_path = Path(__file__).parent.parent.parent / "docs" / "2024-12.pdf"
    output_excel = Path(__file__).parent.parent.parent / "output" / "bills_export.xlsx"

    # Ensure output directory exists
    output_excel.parent.mkdir(parents=True, exist_ok=True)

    result = await processor.process_and_export(
        pdf_paths=[pdf_path],
        output_excel=output_excel,
        upload_to_supabase=False,  # Set to True when Supabase is configured
    )

    print(f"Processed {result['bills_processed']} bills")
    print(f"Failed: {result['bills_failed']}")
    print(f"Excel saved to: {result['excel_path']}")

    if "supabase_url" in result:
        print(f"Supabase URL: {result['supabase_url']}")


if __name__ == "__main__":
    asyncio.run(main())
