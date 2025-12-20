"""PDF Extractor implementations."""

from src.parser.extractor.base import BaseExtractor, ExtractionResult
from src.parser.extractor.pdfplumber_extractor import PdfplumberExtractor
from src.parser.extractor.docling_extractor import DoclingExtractor

# Legacy extractors (kept for backwards compatibility)
from src.parser.extractor.mineru_extractor import MinerUExtractor
from src.parser.extractor.paddle_extractor import PaddleExtractor

__all__ = [
    "BaseExtractor",
    "ExtractionResult",
    "PdfplumberExtractor",
    "DoclingExtractor",
    "MinerUExtractor",
    "PaddleExtractor",
]
