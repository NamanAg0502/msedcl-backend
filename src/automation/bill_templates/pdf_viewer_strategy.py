"""PDF Viewer strategy for downloading bills from Chrome PDF viewer.

This strategy handles Template A: Bills displayed in Chrome's built-in PDF viewer
with Shadow DOM components.
"""

from pathlib import Path

from playwright.async_api import Download, Page, TimeoutError as PlaywrightTimeoutError

from src.automation.bill_templates.base import BillTemplateStrategy
from src.utils.exceptions import BrowserAutomationException


class PDFViewerStrategy(BillTemplateStrategy):
    """Strategy for downloading bills from Chrome PDF Viewer (Template A).

    This template uses Shadow DOM with the following structure:
    - pdf-viewer#viewer (main container)
    - viewer-toolbar#toolbar (contains controls)
    - viewer-download-controls#downloads (download button container)
    - cr-icon-button#save (actual download button)
    """

    # Selectors for PDF viewer components
    PDF_VIEWER = "pdf-viewer#viewer"
    PDF_EMBED = "embed[type='application/x-google-chrome-pdf']"

    # Shadow DOM selectors (use >> for piercing)
    PDF_VIEWER_DOWNLOAD_BTN = (
        "pdf-viewer#viewer >> viewer-toolbar#toolbar >> "
        "viewer-download-controls#downloads >> cr-icon-button#save"
    )
    PDF_VIEWER_DOWNLOAD_ALT1 = "pdf-viewer >> viewer-download-controls >> #save"
    PDF_VIEWER_DOWNLOAD_ALT2 = "cr-icon-button[aria-label='Download']"

    async def detect(self, page: Page) -> bool:
        """Detect if page is using Chrome PDF viewer.

        Checks for:
        1. pdf-viewer element (Shadow DOM container)
        2. Chrome PDF embed element
        3. "pdf" in page title

        Args:
            page: Playwright Page instance

        Returns:
            True if PDF viewer is detected, False otherwise
        """
        try:
            # Method 1: Check for pdf-viewer element
            pdf_viewer = await page.query_selector(self.PDF_VIEWER)
            if pdf_viewer:
                self.log.info("Detected PDF viewer: pdf-viewer element found")
                return True

            # Method 2: Check for Chrome PDF embed element
            pdf_embed = await page.query_selector(self.PDF_EMBED)
            if pdf_embed:
                self.log.info("Detected PDF viewer: embed element found")
                return True

            # Method 3: Check page title for PDF indicators
            page_title = await page.title()
            if page_title and "pdf" in page_title.lower():
                # Exclude HT bills (they also have "pdf" in title but are HTML)
                if "ht energy bill" not in page_title.lower():
                    # Double-check with locator
                    viewer_locator = page.locator("pdf-viewer")
                    if await viewer_locator.count() > 0:
                        self.log.info("Detected PDF viewer: title and locator match")
                        return True

            return False

        except Exception as e:
            self.log.warning("Error during PDF viewer detection", error=str(e))
            return False

    async def download(
        self,
        page: Page,
        consumer_no: str,
        bill_month: str,
        uploads_dir: Path,
    ) -> Path:
        """Download PDF from Chrome PDF viewer.

        This method:
        1. Locates the download button in Shadow DOM
        2. Sets up download handler
        3. Clicks the button
        4. Waits for download to complete
        5. Saves with proper filename

        Args:
            page: Page with PDF viewer loaded
            consumer_no: Consumer number for filename
            bill_month: Bill month for filename (e.g., "Oct 2025")
            uploads_dir: Directory to save the PDF

        Returns:
            Path to downloaded PDF file

        Raises:
            BrowserAutomationException: If download button not found or download fails
        """
        log = self.log.bind(consumer_no=consumer_no, bill_month=bill_month)

        try:
            log.info("Downloading PDF from viewer")

            # Try to locate download button (pierce Shadow DOM)
            download_btn = page.locator(self.PDF_VIEWER_DOWNLOAD_BTN)

            # Fallback to alternative selectors
            if await download_btn.count() == 0:
                log.debug("Primary download button not found, trying alternative 1")
                download_btn = page.locator(self.PDF_VIEWER_DOWNLOAD_ALT1)

            if await download_btn.count() == 0:
                log.debug("Alternative 1 not found, trying alternative 2")
                download_btn = page.locator(self.PDF_VIEWER_DOWNLOAD_ALT2)

            if await download_btn.count() == 0:
                raise BrowserAutomationException(
                    "Download button not found in PDF viewer (tried all selectors)"
                )

            log.info("Found download button, initiating download")

            # Set up download handler and click button
            async with page.expect_download(timeout=30000) as download_info:
                await download_btn.first.click()
                log.debug("Download button clicked")

            download: Download = await download_info.value
            log.info("Download started", suggested_filename=download.suggested_filename)

            # Generate safe filename
            safe_bill_month = bill_month.replace(" ", "-").replace("/", "-")
            filename = f"{consumer_no}_{safe_bill_month}.pdf"
            filepath = uploads_dir / filename

            # Save the downloaded file
            await download.save_as(filepath)
            log.info("PDF saved successfully", filepath=str(filepath))

            return filepath

        except PlaywrightTimeoutError:
            log.error("PDF download timed out (30s)")
            raise BrowserAutomationException("PDF download timed out after 30 seconds")
        except BrowserAutomationException:
            raise
        except Exception as e:
            log.error("Failed to download PDF from viewer", error=str(e), exc_info=True)
            raise BrowserAutomationException(f"Failed to download PDF from viewer: {e}")
