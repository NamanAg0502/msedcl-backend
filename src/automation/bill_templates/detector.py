"""Template detector using Chain of Responsibility pattern.

This module detects which bill template strategy to use and delegates
download operations to the appropriate strategy.
"""

import asyncio
from pathlib import Path

import structlog
from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from src.automation.bill_templates.base import BillTemplateStrategy
from src.automation.bill_templates.ht_energy_strategy import HTEnergyBillStrategy
from src.automation.bill_templates.pdf_viewer_strategy import PDFViewerStrategy
from src.utils.exceptions import BrowserAutomationException


class TemplateDetector:
    """Detects bill template type and delegates download to appropriate strategy.

    Uses Chain of Responsibility pattern to try each strategy's detection
    method in sequence until one matches.

    Strategies are tried in order:
    1. PDFViewerStrategy (most common)
    2. HTEnergyBillStrategy (less common)
    3. Future strategies...
    """

    def __init__(self):
        """Initialize detector with all available strategies."""
        self.log = structlog.get_logger(__name__)

        # Register all strategies in priority order
        self.strategies: list[BillTemplateStrategy] = [
            PDFViewerStrategy(),
            HTEnergyBillStrategy(),
            # Add future strategies here:
            # HTMLEnglishStrategy(),
            # HTMLMarathiStrategy(),
        ]

        self.log.info(
            "Template detector initialized",
            strategy_count=len(self.strategies),
            strategies=[s.__class__.__name__ for s in self.strategies],
        )

    async def detect_and_download(
        self,
        page: Page,
        consumer_no: str,
        bill_month: str,
        uploads_dir: Path,
        max_retries: int = 3,
    ) -> Path:
        """Detect template type and download bill PDF.

        This is the main entry point for bill download. It:
        1. Waits for page to fully load
        2. Tries each strategy's detect() method in sequence
        3. On match, calls that strategy's download() method
        4. Retries entire process on failure (page might still be loading)

        Args:
            page: Playwright Page with bill loaded
            consumer_no: Consumer number for filename
            bill_month: Bill month (e.g., "Oct 2025")
            uploads_dir: Directory to save downloaded PDF
            max_retries: Number of detection attempts with delays

        Returns:
            Path to downloaded PDF file

        Raises:
            BrowserAutomationException: If no template detected after retries
                                       or if download fails
        """
        log = self.log.bind(
            consumer_no=consumer_no,
            bill_month=bill_month,
        )

        # Wait for page to load
        try:
            log.info("Waiting for page to fully load")
            await page.wait_for_load_state("networkidle", timeout=30000)
        except PlaywrightTimeoutError:
            log.warning("Network idle timeout, proceeding with detection anyway")

        # Retry detection loop
        for attempt in range(1, max_retries + 1):
            log.debug(f"Template detection attempt {attempt}/{max_retries}")

            try:
                # Try each strategy in order
                for strategy in self.strategies:
                    strategy_name = strategy.__class__.__name__
                    log.debug(f"Trying {strategy_name}...")

                    try:
                        if await strategy.detect(page):
                            log.info(f"Template detected: {strategy_name}")

                            # Download using matched strategy
                            filepath = await strategy.download(
                                page=page,
                                consumer_no=consumer_no,
                                bill_month=bill_month,
                                uploads_dir=uploads_dir,
                            )

                            log.info(
                                "Bill downloaded successfully",
                                strategy=strategy_name,
                                filepath=str(filepath),
                            )

                            return filepath

                    except Exception as e:
                        log.warning(
                            f"{strategy_name} detection/download failed",
                            error=str(e),
                        )
                        # Continue to next strategy

                # No strategy matched - wait and retry
                if attempt < max_retries:
                    log.debug("No template matched, waiting 2s before retry")
                    await asyncio.sleep(2)

            except Exception as e:
                log.warning(f"Error during detection attempt {attempt}", error=str(e))
                if attempt < max_retries:
                    await asyncio.sleep(2)

        # All retries exhausted - log debug info
        await self._log_detection_failure(page)

        raise BrowserAutomationException(
            f"Could not detect bill template type after {max_retries} attempts. "
            f"Tried {len(self.strategies)} strategies."
        )

    async def _log_detection_failure(self, page: Page) -> None:
        """Log detailed page information when detection fails.

        Args:
            page: Page that failed detection
        """
        try:
            page_url = page.url
            page_title = await page.title()
            page_html = await page.content()

            self.log.error(
                "Template detection failed - page details",
                url=page_url,
                title=page_title,
                html_preview=page_html[:2000] if page_html else "empty",
                strategies_tried=[s.__class__.__name__ for s in self.strategies],
            )

        except Exception as e:
            self.log.error(
                "Template detection failed and could not capture page details",
                error=str(e),
            )
