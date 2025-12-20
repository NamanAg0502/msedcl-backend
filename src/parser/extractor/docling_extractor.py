"""Docling-based PDF extractor (fallback extractor)."""

import asyncio
from pathlib import Path
from typing import List, Optional

from src.parser.extractor.base import BaseExtractor, ExtractionResult


class DoclingExtractor(BaseExtractor):
    """PDF extractor using Docling library.

    Docling is used as a fallback when MinerU fails.
    Generally lighter weight but may have less accurate table extraction.
    """

    def __init__(self):
        """Initialize Docling extractor."""
        super().__init__()
        self._converter = None

    @property
    def name(self) -> str:
        return "Docling"

    async def initialize(self) -> bool:
        """Initialize Docling converter."""
        if self._initialized:
            return True

        try:
            self.log.info("Initializing Docling...")

            # Run in thread pool to avoid blocking
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self._load_converter)

            self._initialized = True
            self.log.info("Docling initialized successfully")
            return True

        except ImportError as e:
            self.log.error("Docling not installed", error=str(e))
            return False
        except Exception as e:
            self.log.error("Failed to initialize Docling", error=str(e))
            return False

    def _load_converter(self) -> None:
        """Load Docling converter (runs in thread pool)."""
        from docling.document_converter import DocumentConverter

        self._converter = DocumentConverter()
        self.log.debug("Docling converter loaded")

    async def extract(self, pdf_path: Path) -> ExtractionResult:
        """Extract content from PDF using Docling.

        Args:
            pdf_path: Path to PDF file

        Returns:
            ExtractionResult with extracted content
        """
        if not self._initialized:
            return ExtractionResult(
                success=False,
                error="Docling not initialized",
                extractor_name=self.name,
            )

        try:
            self.log.info("Extracting with Docling", pdf_path=str(pdf_path))

            # Run extraction in thread pool
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None, self._extract_sync, pdf_path
            )

            return result

        except Exception as e:
            self.log.error(
                "Docling extraction failed",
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
        from docling.document_converter import DocumentConverter

        # Use existing converter or create new one
        converter = self._converter or DocumentConverter()

        # Convert PDF
        result = converter.convert(str(pdf_path))

        # Get markdown export
        markdown_content = result.document.export_to_markdown()

        # Extract tables
        tables = self._extract_tables(result)

        # Get plain text
        raw_text = result.document.export_to_text() if hasattr(result.document, "export_to_text") else ""
        if not raw_text:
            raw_text = self._extract_text_from_markdown(markdown_content)

        return ExtractionResult(
            success=True,
            raw_text=raw_text,
            tables=tables,
            markdown=markdown_content,
            metadata={
                "page_count": len(result.document.pages) if hasattr(result.document, "pages") else 0,
                "extractor_version": "docling-2.x",
            },
            extractor_name=self.name,
        )

    def _extract_tables(self, result) -> List[List[List[str]]]:
        """Extract table data from Docling result."""
        tables = []

        try:
            # Docling document structure
            if hasattr(result.document, "tables"):
                for table in result.document.tables:
                    table_data = self._parse_docling_table(table)
                    if table_data:
                        tables.append(table_data)
        except Exception as e:
            self.log.warning("Failed to extract tables from Docling", error=str(e))

        return tables

    def _parse_docling_table(self, table) -> List[List[str]]:
        """Parse a Docling table into rows/cells."""
        rows = []

        try:
            # Docling table structure
            if hasattr(table, "data"):
                # DataFrame-like structure
                if hasattr(table.data, "to_dict"):
                    df_dict = table.data.to_dict("records")
                    if df_dict:
                        # Header row
                        rows.append(list(df_dict[0].keys()))
                        # Data rows
                        for record in df_dict:
                            rows.append([str(v) for v in record.values()])

            elif hasattr(table, "cells"):
                # Cell-based structure
                max_row = max((c.row for c in table.cells), default=0)
                max_col = max((c.col for c in table.cells), default=0)

                grid = [["" for _ in range(max_col + 1)] for _ in range(max_row + 1)]

                for cell in table.cells:
                    grid[cell.row][cell.col] = str(cell.text).strip()

                rows = grid

        except Exception as e:
            self.log.debug("Docling table parse error", error=str(e))

        return rows

    def _extract_text_from_markdown(self, markdown: str) -> str:
        """Extract plain text from markdown content."""
        import re

        text = markdown

        # Remove images
        text = re.sub(r"!\[.*?\]\(.*?\)", "", text)

        # Remove links but keep text
        text = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", text)

        # Remove code blocks
        text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)

        # Remove inline code
        text = re.sub(r"`.*?`", "", text)

        # Remove headers markup
        text = re.sub(r"^#+\s*", "", text, flags=re.MULTILINE)

        # Remove bold/italic
        text = re.sub(r"\*+", "", text)
        text = re.sub(r"_+", "", text)

        # Clean whitespace
        text = re.sub(r"\n{3,}", "\n\n", text)

        return text.strip()

    async def cleanup(self) -> None:
        """Cleanup Docling resources."""
        self._converter = None
        self._initialized = False
        self.log.info("Docling cleaned up")
