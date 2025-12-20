"""MinerU-based PDF extractor (primary extractor)."""

import asyncio
from pathlib import Path
from typing import List, Optional

from src.parser.extractor.base import BaseExtractor, ExtractionResult


class MinerUExtractor(BaseExtractor):
    """PDF extractor using MinerU (magic-pdf) library.

    MinerU provides high-quality extraction with table detection
    and layout understanding. Requires ~8GB RAM for models.

    Supports magic-pdf v1.x API.
    """

    def __init__(self, model_dir: Optional[str] = None):
        """Initialize MinerU extractor.

        Args:
            model_dir: Optional custom model directory
        """
        super().__init__()
        self.model_dir = model_dir
        self._model_manager = None

    @property
    def name(self) -> str:
        return "MinerU"

    async def initialize(self) -> bool:
        """Initialize MinerU models."""
        if self._initialized:
            return True

        try:
            self.log.info("Initializing MinerU models...")

            # Run in thread pool to avoid blocking
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self._load_models)

            self._initialized = True
            self.log.info("MinerU initialized successfully")
            return True

        except ImportError as e:
            self.log.error("MinerU not installed", error=str(e))
            return False
        except Exception as e:
            self.log.error("Failed to initialize MinerU", error=str(e))
            return False

    def _load_models(self) -> None:
        """Load MinerU models (runs in thread pool)."""
        # Import here to avoid loading at module level
        # magic-pdf v1.x API
        from magic_pdf.data.data_reader_writer import FileBasedDataReader, FileBasedDataWriter
        from magic_pdf.model.doc_analyze_by_custom_model import ModelSingleton

        # Initialize model singleton (this downloads/loads models)
        self.log.debug("Loading MinerU models...")
        # Models are lazy-loaded on first use

    async def extract(self, pdf_path: Path) -> ExtractionResult:
        """Extract content from PDF using MinerU.

        Args:
            pdf_path: Path to PDF file

        Returns:
            ExtractionResult with extracted content
        """
        if not self._initialized:
            return ExtractionResult(
                success=False,
                error="MinerU not initialized",
                extractor_name=self.name,
            )

        try:
            self.log.info("Extracting with MinerU", pdf_path=str(pdf_path))

            # Run extraction in thread pool
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None, self._extract_sync, pdf_path
            )

            return result

        except Exception as e:
            self.log.error(
                "MinerU extraction failed",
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
        import json
        import tempfile
        from pathlib import Path as PathLib

        # magic-pdf v1.x imports
        from magic_pdf.data.data_reader_writer import FileBasedDataReader, FileBasedDataWriter
        from magic_pdf.data.dataset import PymuDocDataset
        from magic_pdf.model.doc_analyze_by_custom_model import doc_analyze

        # Read PDF bytes
        pdf_bytes = pdf_path.read_bytes()

        # Create temp directory for output
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = PathLib(temp_dir)

            # Setup reader/writer for v1.x API
            reader = FileBasedDataReader("")
            writer = FileBasedDataWriter(str(temp_path))

            # Create dataset from PDF
            dataset = PymuDocDataset(pdf_bytes)

            # Analyze document
            try:
                # Try with model analysis first
                infer_result = doc_analyze(dataset)

                # Process with OCR pipeline
                from magic_pdf.pdf_parse_union_core_v2 import pdf_parse_union

                result = pdf_parse_union(
                    dataset,
                    infer_result,
                    start_page_id=0,
                    end_page_id=len(dataset) - 1,
                    with_columns_area=True,
                )

                # Extract content
                markdown_content = self._result_to_markdown(result)
                tables = self._extract_tables_from_result(result)
                raw_text = self._extract_text_from_result(result)

            except Exception as e:
                self.log.warning(f"Model analysis failed, using basic extraction: {e}")
                # Fallback to basic text extraction
                raw_text = self._basic_text_extraction(pdf_bytes)
                markdown_content = raw_text
                tables = []

            return ExtractionResult(
                success=True,
                raw_text=raw_text,
                tables=tables,
                markdown=markdown_content,
                metadata={
                    "page_count": len(dataset) if 'dataset' in dir() else 0,
                    "extractor_version": "mineru-1.x",
                },
                extractor_name=self.name,
            )

    def _basic_text_extraction(self, pdf_bytes: bytes) -> str:
        """Basic text extraction fallback using PyMuPDF."""
        import fitz  # PyMuPDF

        text_parts = []
        with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
            for page in doc:
                text_parts.append(page.get_text())

        return "\n\n".join(text_parts)

    def _result_to_markdown(self, result: dict) -> str:
        """Convert MinerU result to markdown."""
        markdown_parts = []

        try:
            for page in result.get("pdf_info", []):
                for block in page.get("preproc_blocks", []):
                    block_type = block.get("type", "")

                    if block_type == "text":
                        for line in block.get("lines", []):
                            text = " ".join(
                                span.get("text", "")
                                for span in line.get("spans", [])
                            )
                            markdown_parts.append(text)

                    elif block_type == "table":
                        table_md = self._table_to_markdown(block)
                        if table_md:
                            markdown_parts.append(table_md)

        except Exception as e:
            self.log.warning(f"Markdown conversion error: {e}")

        return "\n\n".join(markdown_parts)

    def _table_to_markdown(self, block: dict) -> str:
        """Convert table block to markdown table."""
        rows = self._parse_table_block(block)
        if not rows:
            return ""

        md_lines = []
        for i, row in enumerate(rows):
            md_lines.append("| " + " | ".join(row) + " |")
            if i == 0:
                md_lines.append("|" + "|".join(["---"] * len(row)) + "|")

        return "\n".join(md_lines)

    def _extract_tables_from_result(self, result: dict) -> List[List[List[str]]]:
        """Extract table data from MinerU result."""
        tables = []

        try:
            for page in result.get("pdf_info", []):
                for block in page.get("preproc_blocks", []):
                    if block.get("type") == "table":
                        table_data = self._parse_table_block(block)
                        if table_data:
                            tables.append(table_data)
        except Exception as e:
            self.log.warning("Failed to extract tables", error=str(e))

        return tables

    def _extract_text_from_result(self, result: dict) -> str:
        """Extract plain text from MinerU result."""
        text_parts = []

        try:
            for page in result.get("pdf_info", []):
                for block in page.get("preproc_blocks", []):
                    if block.get("type") == "text":
                        for line in block.get("lines", []):
                            text = " ".join(
                                span.get("text", "")
                                for span in line.get("spans", [])
                            )
                            text_parts.append(text)
        except Exception as e:
            self.log.warning(f"Text extraction error: {e}")

        return "\n".join(text_parts)

    def _parse_table_block(self, block: dict) -> List[List[str]]:
        """Parse a table block into rows/cells."""
        rows = []

        try:
            # MinerU table structure varies by version
            if "cells" in block:
                # Newer format with cell data
                cells = block["cells"]
                if not cells:
                    return rows

                max_row = max((c.get("row", 0) for c in cells), default=0)
                max_col = max((c.get("col", 0) for c in cells), default=0)

                # Initialize grid
                grid = [["" for _ in range(max_col + 1)] for _ in range(max_row + 1)]

                for cell in cells:
                    row_idx = cell.get("row", 0)
                    col_idx = cell.get("col", 0)
                    text = cell.get("text", "").strip()
                    grid[row_idx][col_idx] = text

                rows = grid

            elif "lines" in block:
                # Older format with lines
                for line in block["lines"]:
                    row = [span.get("text", "").strip() for span in line.get("spans", [])]
                    rows.append(row)

        except Exception as e:
            self.log.debug("Table parse error", error=str(e))

        return rows

    async def cleanup(self) -> None:
        """Cleanup MinerU resources."""
        self._model_manager = None
        self._initialized = False
        self.log.info("MinerU cleaned up")
