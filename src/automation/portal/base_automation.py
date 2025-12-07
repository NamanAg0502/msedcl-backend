"""Base class for MSEDCL portal automation.

This module provides common functionality for all portal automation classes.
"""

import structlog
from playwright.async_api import Dialog, Page

from src.automation.browser import PageHelper


class BasePortalAutomation:
    """Base class for MSEDCL portal automation operations.

    Provides common utilities for:
    - PageHelper creation
    - Navigation waiting
    - Dialog handling
    - Logging
    """

    def __init__(self, log: structlog.BoundLogger = None):
        """Initialize base automation.

        Args:
            log: Optional bound logger (will create new one if not provided)
        """
        self.log = log or structlog.get_logger(self.__class__.__name__)

    def _create_page_helper(self, page: Page) -> PageHelper:
        """Create PageHelper instance for page.

        Args:
            page: Playwright Page instance

        Returns:
            PageHelper wrapper
        """
        return PageHelper(page, self.log)

    async def _wait_for_navigation(
        self, page: Page, timeout: int = 10000
    ) -> None:
        """Wait for page navigation to complete.

        Args:
            page: Playwright Page instance
            timeout: Timeout in milliseconds

        Raises:
            TimeoutError: If navigation times out
        """
        await page.wait_for_load_state("domcontentloaded", timeout=timeout)
        self.log.debug("Page navigation completed")

    async def _handle_dialog(self, dialog: Dialog) -> None:
        """Handle JavaScript alerts/confirms/prompts.

        Logs the dialog and automatically accepts it.

        Args:
            dialog: Playwright Dialog instance
        """
        self.log.info(
            "Dialog detected",
            message=dialog.message,
            type=dialog.type,
        )
        await dialog.accept()
        self.log.debug("Dialog accepted")

    async def _wait_for_timeout(self, page: Page, milliseconds: int) -> None:
        """Wait for specified time.

        Args:
            page: Playwright Page instance
            milliseconds: Time to wait in milliseconds
        """
        await page.wait_for_timeout(milliseconds)
