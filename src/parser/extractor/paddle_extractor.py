"""PaddleOCR-based PDF extractor using basic OCR."""

import asyncio
from pathlib import Path
from typing import Optional

from src.parser.extractor.base import BaseExtractor, ExtractionResult


class PaddleExtractor(BaseExtractor):
    """PDF extractor using PaddleOCR.

    Uses basic PaddleOCR for text extraction. Lightweight and memory efficient.
    """

    def __init__(self, lang: str = "en"):
        """Initialize PaddleOCR extractor.

        Args:
            lang: Language for OCR (default: "en")
        """
        super().__init__()
        self.lang = lang
        self._ocr = None

    @property
    def name(self) -> str:
        return "PaddleOCR"

    async def initialize(self) -> bool:
        """Initialize PaddleOCR models."""
        if self._initialized:
            return True

        try:
            self.log.info("Initializing PaddleOCR...")

            # Run in thread pool to avoid blocking
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self._load_models)

            self._initialized = True
            self.log.info("PaddleOCR initialized successfully")
            return True

        except ImportError as e:
            self.log.error("PaddleOCR not installed", error=str(e))
            return False
        except Exception as e:
            self.log.error("Failed to initialize PaddleOCR", error=str(e))
            return False

    def _load_models(self) -> None:
        """Load PaddleOCR models (runs in thread pool)."""
        from paddleocr import PaddleOCR

        # Initialize basic PaddleOCR for text extraction
        # This is lightweight compared to PPStructureV3
        self._ocr = PaddleOCR(
            lang=self.lang,
            use_angle_cls=True,
        )

        self.log.debug("PaddleOCR models loaded")

    async def extract(self, pdf_path: Path) -> ExtractionResult:
        """Extract content from PDF using PaddleOCR.

        Args:
            pdf_path: Path to PDF file

        Returns:
            ExtractionResult with extracted content
        """
        if not self._initialized:
            return ExtractionResult(
                success=False,
                error="PaddleOCR not initialized",
                extractor_name=self.name,
            )

        try:
            self.log.info("Extracting with PaddleOCR", pdf_path=str(pdf_path))

            # Run extraction in thread pool
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(None, self._extract_sync, pdf_path)

            return result

        except Exception as e:
            self.log.error(
                "PaddleOCR extraction failed",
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
        import fitz  # PyMuPDF for PDF to image conversion
        import numpy as np
        from PIL import Image
        import io

        # Convert PDF pages to images for OCR
        pdf_doc = fitz.open(str(pdf_path))
        all_text = []
        page_count = len(pdf_doc)

        for page_num in range(page_count):
            page = pdf_doc[page_num]

            # Convert page to image (2x zoom for better OCR)
            mat = fitz.Matrix(2.0, 2.0)
            pix = page.get_pixmap(matrix=mat)

            # Convert to numpy array for PaddleOCR
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            img_array = np.array(img)

            # Run OCR on the image
            result = self._ocr.ocr(img_array)

            # Parse OCR results
            page_text = self._parse_ocr_result(result)
            all_text.append(f"--- Page {page_num + 1} ---\n{page_text}")

        pdf_doc.close()

        # Combine results
        raw_text = "\n\n".join(all_text)

        return ExtractionResult(
            success=True,
            raw_text=raw_text,
            tables=[],  # Basic OCR doesn't extract tables
            markdown=raw_text,
            metadata={
                "page_count": page_count,
                "extractor_version": "paddleocr",
            },
            extractor_name=self.name,
        )

    def _parse_ocr_result(self, result: list) -> str:
        """Parse PaddleOCR result into text.

        PaddleOCR returns: [[[box, (text, confidence)], ...], ...]

        Args:
            result: PaddleOCR output

        Returns:
            Extracted text content
        """
        if not result or not result[0]:
            return ""

        text_lines = []

        # Sort by vertical position (y coordinate of top-left corner)
        items = []
        for line in result[0]:
            if line and len(line) >= 2:
                box = line[0]
                text_info = line[1]
                if isinstance(text_info, (list, tuple)) and len(text_info) >= 1:
                    text = str(text_info[0])
                    y_pos = box[0][1] if box else 0  # Top-left y coordinate
                    items.append((y_pos, text))

        # Sort by y position and join
        items.sort(key=lambda x: x[0])
        text_lines = [item[1] for item in items]

        return "\n".join(text_lines)

    async def cleanup(self) -> None:
        """Cleanup PaddleOCR resources."""
        self._ocr = None
        self._initialized = False
        self.log.info("PaddleOCR cleaned up")
