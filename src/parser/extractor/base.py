"""Base extractor interface for PDF parsing."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import structlog


@dataclass
class ExtractionResult:
    """Result from PDF extraction."""

    success: bool
    raw_text: str = ""
    tables: List[List[List[str]]] = field(default_factory=list)
    markdown: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    extractor_name: str = ""

    def get_all_text(self) -> str:
        """Get combined text from all sources."""
        parts = [self.raw_text]
        for table in self.tables:
            for row in table:
                parts.append(" | ".join(str(cell) for cell in row))
        return "\n".join(parts)


class BaseExtractor(ABC):
    """Abstract base class for PDF extractors."""

    def __init__(self):
        self.log = structlog.get_logger(self.__class__.__name__)
        self._initialized = False

    @property
    @abstractmethod
    def name(self) -> str:
        """Extractor name for logging."""
        pass

    @abstractmethod
    async def initialize(self) -> bool:
        """Initialize extractor resources (models, etc.).

        Returns:
            True if initialization successful
        """
        pass

    @abstractmethod
    async def extract(self, pdf_path: Path) -> ExtractionResult:
        """Extract content from PDF.

        Args:
            pdf_path: Path to PDF file

        Returns:
            ExtractionResult with extracted content
        """
        pass

    async def cleanup(self) -> None:
        """Cleanup resources. Override if needed."""
        pass

    def is_initialized(self) -> bool:
        """Check if extractor is initialized."""
        return self._initialized
