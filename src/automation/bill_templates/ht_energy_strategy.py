"""HT Energy Bill strategy for downloading bills from HTML wrapper pages.

This strategy handles Template D: HT (High Tension) bills that display an HTML
wrapper page with an embedded PDF that needs to be extracted and downloaded.
"""

import re
from pathlib import Path
from urllib.parse import urljoin

from playwright.async_api import Page

from src.automation.bill_templates.base import BillTemplateStrategy
from src.utils.exceptions import BrowserAutomationException


class HTEnergyBillStrategy(BillTemplateStrategy):
    """Strategy for downloading HT (High Tension) Energy Bills (Template D).

    HT bills display an HTML wrapper page with the PDF embedded via:
    - iframe tags
    - embed tags
    - object tags
    - anchor links
    - JavaScript variables/URLs in page content

    This strategy attempts multiple extraction methods in sequence.
    """

    async def detect(self, page: Page) -> bool:
        """Detect if page is an HT Energy Bill HTML page.

        Checks page title for "HT Energy Bill" indicator.

        Args:
            page: Playwright Page instance

        Returns:
            True if HT bill is detected, False otherwise
        """
        try:
            page_title = await page.title()
            if page_title and "ht energy bill" in page_title.lower():
                self.log.info("Detected HT Energy Bill HTML page")
                return True

            return False

        except Exception as e:
            self.log.warning("Error during HT bill detection", error=str(e))
            return False

    async def download(
        self,
        page: Page,
        consumer_no: str,
        bill_month: str,
        uploads_dir: Path,
    ) -> Path:
        """Download PDF from HT bill HTML page.

        Attempts 5 extraction strategies in order:
        1. iframe with PDF source
        2. embed tag with PDF
        3. object tag with PDF
        4. anchor link to PDF
        5. regex search in page HTML for PDF URLs

        Args:
            page: Page with HT bill HTML loaded
            consumer_no: Consumer number for filename
            bill_month: Bill month for filename
            uploads_dir: Directory to save the PDF

        Returns:
            Path to downloaded PDF file

        Raises:
            BrowserAutomationException: If PDF URL cannot be found or download fails
        """
        log = self.log.bind(consumer_no=consumer_no, bill_month=bill_month)

        try:
            log.info("Extracting PDF from HT bill HTML page")

            # Strategy 1: Look for iframe with PDF source
            log.debug("Strategy 1: Checking for PDF in iframe")
            iframe = await page.query_selector(
                "iframe[src*='.pdf'], iframe[src*='pdf'], iframe[src*='Bill']"
            )
            if iframe:
                pdf_url = await iframe.get_attribute("src")
                if pdf_url:
                    log.info("Found PDF URL in iframe", url=pdf_url)
                    return await self._download_from_url(
                        page, pdf_url, consumer_no, bill_month, uploads_dir
                    )

            # Strategy 2: Look for embed tag with PDF
            log.debug("Strategy 2: Checking for PDF in embed tag")
            embed = await page.query_selector(
                "embed[src*='.pdf'], embed[src*='pdf'], embed[type='application/pdf']"
            )
            if embed:
                pdf_url = await embed.get_attribute("src")
                if pdf_url:
                    log.info("Found PDF URL in embed tag", url=pdf_url)
                    return await self._download_from_url(
                        page, pdf_url, consumer_no, bill_month, uploads_dir
                    )

            # Strategy 3: Look for object tag with PDF
            log.debug("Strategy 3: Checking for PDF in object tag")
            obj = await page.query_selector(
                "object[data*='.pdf'], object[data*='pdf'], object[type='application/pdf']"
            )
            if obj:
                pdf_url = await obj.get_attribute("data")
                if pdf_url:
                    log.info("Found PDF URL in object tag", url=pdf_url)
                    return await self._download_from_url(
                        page, pdf_url, consumer_no, bill_month, uploads_dir
                    )

            # Strategy 4: Look for anchor link containing PDF
            log.debug("Strategy 4: Checking for PDF link in anchor tags")
            link = await page.query_selector("a[href*='.pdf'], a[href*='pdf']")
            if link:
                pdf_url = await link.get_attribute("href")
                if pdf_url:
                    log.info("Found PDF URL in anchor link", url=pdf_url)
                    return await self._download_from_url(
                        page, pdf_url, consumer_no, bill_month, uploads_dir
                    )

            # Strategy 5: Regex search in page HTML for PDF URLs
            log.debug("Strategy 5: Regex search for PDF URLs in page content")
            page_content = await page.content()
            pdf_url_pattern = r'(https?://[^\s\'"]+\.pdf[^\s\'"]*|https?://[^\s\'"]+/[^\s\'"]*[Bb]ill[^\s\'"]*\.pdf[^\s\'"]*)'
            pdf_urls = re.findall(pdf_url_pattern, page_content)

            if pdf_urls:
                pdf_url = pdf_urls[0]  # Take first match
                log.info("Found PDF URL via regex in page content", url=pdf_url)
                return await self._download_from_url(
                    page, pdf_url, consumer_no, bill_month, uploads_dir
                )

            # No PDF found - log debugging info
            log.error(
                "Could not find PDF URL in HT bill page using any strategy",
                page_url=page.url,
                page_title=await page.title(),
                html_preview=page_content[:2000] if page_content else "empty",
            )
            raise BrowserAutomationException(
                "Could not find PDF URL in HT bill page after trying 5 strategies"
            )

        except BrowserAutomationException:
            raise
        except Exception as e:
            log.error("Failed to download HT bill", error=str(e), exc_info=True)
            raise BrowserAutomationException(f"Failed to download HT bill: {e}")

    async def _download_from_url(
        self,
        page: Page,
        pdf_url: str,
        consumer_no: str,
        bill_month: str,
        uploads_dir: Path,
    ) -> Path:
        """Download PDF from a direct URL.

        Handles both relative and absolute URLs. Uses the page's browser context
        to maintain session cookies.

        Args:
            page: Current page (for navigation context and cookies)
            pdf_url: URL of the PDF (can be relative or absolute)
            consumer_no: Consumer number for filename
            bill_month: Bill month for filename
            uploads_dir: Directory to save the PDF

        Returns:
            Path to downloaded PDF file

        Raises:
            BrowserAutomationException: If download fails
        """
        log = self.log.bind(
            consumer_no=consumer_no,
            bill_month=bill_month,
            pdf_url=pdf_url,
        )

        try:
            # Generate safe filename
            safe_bill_month = bill_month.replace(" ", "-").replace("/", "-")
            filename = f"{consumer_no}_{safe_bill_month}.pdf"
            filepath = uploads_dir / filename

            # Convert relative URL to absolute
            absolute_pdf_url = urljoin(page.url, pdf_url)
            log.info("Downloading PDF from URL", absolute_url=absolute_pdf_url)

            # Fetch PDF using browser context (maintains session/cookies)
            context = page.context
            response = await context.request.get(absolute_pdf_url)

            if not response.ok:
                raise BrowserAutomationException(
                    f"Failed to fetch PDF: HTTP {response.status} {response.status_text}"
                )

            # Save PDF content to file
            pdf_content = await response.body()
            filepath.write_bytes(pdf_content)

            log.info(
                "PDF downloaded successfully",
                filepath=str(filepath),
                size_bytes=len(pdf_content),
            )

            return filepath

        except BrowserAutomationException:
            raise
        except Exception as e:
            log.error("Failed to download PDF from URL", error=str(e), exc_info=True)
            raise BrowserAutomationException(f"Failed to download PDF from URL: {e}")
