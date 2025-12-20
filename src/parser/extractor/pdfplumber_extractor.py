"""pdfplumber-based PDF extractor for MSEDCL bills.

Uses pdfplumber for text and table extraction.
Designed for MSEDCL HT Industrial bills based on benchmark testing.

Benchmark Results (Dec 2024):
- Accuracy: 98.2% (160/163 non-empty fields)
- Time: ~3s per bill
- Memory: ~51MB
"""

import asyncio
from pathlib import Path
from typing import List, Optional

from src.parser.extractor.base import BaseExtractor, ExtractionResult


class PdfplumberExtractor(BaseExtractor):
    """PDF extractor using pdfplumber.

    Combines text extraction and table parsing for comprehensive
    data extraction from MSEDCL HT Industrial bills.

    This is the recommended extractor based on benchmark testing:
    - Best accuracy (98.2%)
    - Good balance of speed and memory
    - Extracts both text and tables effectively
    """

    def __init__(self):
        """Initialize pdfplumber extractor."""
        super().__init__()
        self._pdfplumber = None

    @property
    def name(self) -> str:
        return "pdfplumber"

    async def initialize(self) -> bool:
        """Initialize pdfplumber library."""
        if self._initialized:
            return True

        try:
            self.log.info("Initializing pdfplumber...")

            # Verify pdfplumber is installed
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self._verify_installation)

            self._initialized = True
            self.log.info("pdfplumber initialized successfully")
            return True

        except ImportError as e:
            self.log.error("pdfplumber not installed", error=str(e))
            return False
        except Exception as e:
            self.log.error("Failed to initialize pdfplumber", error=str(e))
            return False

    def _verify_installation(self) -> None:
        """Verify pdfplumber is installed (runs in thread pool)."""
        import pdfplumber

        self._pdfplumber = pdfplumber
        self.log.debug("pdfplumber library verified")

    async def extract(self, pdf_path: Path) -> ExtractionResult:
        """Extract content from PDF using pdfplumber.

        Args:
            pdf_path: Path to PDF file

        Returns:
            ExtractionResult with extracted content
        """
        if not self._initialized:
            return ExtractionResult(
                success=False,
                error="pdfplumber not initialized",
                extractor_name=self.name,
            )

        try:
            self.log.info("Extracting with pdfplumber", pdf_path=str(pdf_path))

            # Run extraction in thread pool
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(None, self._extract_sync, pdf_path)

            return result

        except Exception as e:
            self.log.error(
                "pdfplumber extraction failed",
                pdf_path=str(pdf_path),
                error=str(e),
            )
            return ExtractionResult(
                success=False,
                error=str(e),
                extractor_name=self.name,
            )

    def _extract_sync(self, pdf_path: Path) -> ExtractionResult:
        """Synchronous extraction (runs in thread pool)."""
        import pdfplumber

        all_text = []
        all_tables: List[List[List[str]]] = []
        page_count = 0

        with pdfplumber.open(str(pdf_path)) as pdf:
            page_count = len(pdf.pages)

            for page_num, page in enumerate(pdf.pages):
                # Extract text
                page_text = page.extract_text() or ""
                all_text.append(f"--- Page {page_num + 1} ---\n{page_text}")

                # Extract tables
                tables = page.extract_tables()
                for table in tables:
                    if table:
                        # Convert None cells to empty strings and stringify all values
                        cleaned_table = [
                            [str(cell) if cell is not None else "" for cell in row]
                            for row in table
                        ]
                        all_tables.append(cleaned_table)

        # Combine text from all pages
        raw_text = "\n\n".join(all_text)

        # Create markdown representation with tables
        markdown = self._create_markdown(all_text, all_tables)

        return ExtractionResult(
            success=True,
            raw_text=raw_text,
            tables=all_tables,
            markdown=markdown,
            metadata={
                "page_count": page_count,
                "table_count": len(all_tables),
                "extractor_version": "pdfplumber",
            },
            extractor_name=self.name,
        )

    def _create_markdown(
        self, text_pages: List[str], tables: List[List[List[str]]]
    ) -> str:
        """Create markdown representation of extracted content.

        Args:
            text_pages: Text from each page
            tables: Extracted tables

        Returns:
            Markdown formatted string
        """
        parts = []

        # Add text content
        parts.append("# Extracted Text\n")
        parts.extend(text_pages)

        # Add tables in markdown format
        if tables:
            parts.append("\n# Extracted Tables\n")
            for idx, table in enumerate(tables):
                parts.append(f"\n## Table {idx + 1}\n")
                parts.append(self._table_to_markdown(table))

        return "\n".join(parts)

    def _table_to_markdown(self, table: List[List[str]]) -> str:
        """Convert table to markdown format.

        Args:
            table: Table as list of rows

        Returns:
            Markdown table string
        """
        if not table:
            return ""

        lines = []

        # Header row
        header = table[0] if table else []
        lines.append("| " + " | ".join(str(cell) for cell in header) + " |")

        # Separator
        lines.append("| " + " | ".join("---" for _ in header) + " |")

        # Data rows
        for row in table[1:]:
            lines.append("| " + " | ".join(str(cell) for cell in row) + " |")

        return "\n".join(lines)

    async def cleanup(self) -> None:
        """Cleanup pdfplumber resources."""
        self._pdfplumber = None
        self._initialized = False
        self.log.info("pdfplumber cleaned up")
