"""Abstract base class for bill download strategies.

This module defines the interface that all bill template strategies must implement.
Each template strategy handles a specific bill page layout pattern.
"""

from abc import ABC, abstractmethod
from pathlib import Path

import structlog
from playwright.async_api import Page


class BillTemplateStrategy(ABC):
    """Abstract base class for bill download strategies.

    Each concrete strategy implements detection and download logic
    for a specific bill page template type.
    """

    def __init__(self):
        """Initialize strategy with logger."""
        self.log = structlog.get_logger(self.__class__.__name__)

    @abstractmethod
    async def detect(self, page: Page) -> bool:
        """Detect if this template matches the current page.

        Args:
            page: Playwright Page instance to inspect

        Returns:
            True if this strategy can handle the page, False otherwise
        """
        pass

    @abstractmethod
    async def download(
        self,
        page: Page,
        consumer_no: str,
        bill_month: str,
        uploads_dir: Path,
    ) -> Path:
        """Download bill PDF using this template's strategy.

        Args:
            page: Playwright Page with bill loaded
            consumer_no: Consumer number for filename
            bill_month: Bill month (e.g., "Oct 2025")
            uploads_dir: Directory to save the PDF

        Returns:
            Path to the downloaded PDF file

        Raises:
            BrowserAutomationException: If download fails
        """
        pass