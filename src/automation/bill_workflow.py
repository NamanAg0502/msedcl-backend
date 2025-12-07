"""Bill download workflow automation functions for MSEDCL portal.

This module handles the complete bill download flow:
1. Navigate to bill dashboard after login
2. Select consumer and view billing history
3. Extract bill metadata from table
4. Download bills (supports multiple template types)
5. Save PDFs to local storage

Template Types:
- Template A: PDF Viewer embedded in new tab (Chrome PDF viewer)
- Template B: HTML bill with "View Printable Version" button (English)
- Template C: HTML bill with language dropdown (Marathi) - requires language switch
- Template D: HT Energy Bill HTML page - uses print-to-PDF

All templates ultimately produce a PDF download.
"""

import asyncio
from pathlib import Path
from typing import Optional

import structlog
from playwright.async_api import (
    BrowserContext,
    Download,
    Page,
    TimeoutError as PlaywrightTimeoutError,
)

from src.automation.browser import PageHelper
from src.core.config import settings
from src.utils.exceptions import BrowserAutomationException

logger = structlog.get_logger()

# Directory for storing downloaded bills
UPLOADS_DIR = Path("./uploads")
UPLOADS_DIR.mkdir(exist_ok=True)


# =============================================================================
# SELECTORS
# =============================================================================


class BillSelectors:
    """Centralized selector definitions for bill workflow."""

    # Bill History Table (main page after login)
    CONSUMER_LIST_TABLE = "table#grdCustList"
    CONSUMER_RADIO = "input[name='radCustList']"
    VIEW_HISTORY_BTN = (
        "button#viewHistoryButton, input#viewHistoryButton, #viewHistoryButton"
    )
    BILLING_DETAILS_TABLE = "table#grdCustBillingDetails"
    BILLING_DETAILS_ROWS = "table#grdCustBillingDetails tbody tr"

    # Download icons in bill table (globe icon)
    DOWNLOAD_ICON = [
        "img[src*='ieicon']",
        "img[title='View/Download']",
        "img[onclick*='popUpPrintBillHTML']",
    ]

    # Template A: PDF Viewer (Chrome's built-in PDF viewer with Shadow DOM)
    # Use css selectors that pierce shadow DOM (>> for shadow piercing in Playwright)
    PDF_VIEWER = "pdf-viewer#viewer"
    PDF_VIEWER_TOOLBAR = "pdf-viewer#viewer >> viewer-toolbar#toolbar"
    PDF_VIEWER_TITLE = "pdf-viewer#viewer >> viewer-toolbar#toolbar >> #title"
    PDF_VIEWER_DOWNLOAD_BTN = (
        "pdf-viewer#viewer >> viewer-toolbar#toolbar >> "
        "viewer-download-controls#downloads >> cr-icon-button#save"
    )
    # Alternative: direct embed element
    PDF_EMBED = "embed[type='application/x-google-chrome-pdf']"

    # Template B: HTML Bill (English)
    VIEW_PRINTABLE_VERSION_BTN = [
        "a:has-text('View Printable Version')",
        "button:has-text('View Printable Version')",
        "input[value='View Printable Version']",
    ]
    PRINT_DOWNLOAD_BTN = [
        "input[value='Print / Download']",
        "button:has-text('Print / Download')",
        "input[value='Print/Download']",
        "#btnPrint",
    ]

    # Template C: HTML Bill (Marathi) - language dropdown
    LANGUAGE_DROPDOWN = (
        "select[name*='lang'], select#ddlLanguage, select[onchange*='language']"
    )


class BillTemplate:
    """Enum-like class for bill template types."""

    PDF_VIEWER = "pdf_viewer"  # Template A
    HTML_ENGLISH = "html_english"  # Template B
    HTML_MARATHI = "html_marathi"  # Template C
    HTML_HT = "html_ht"  # Template D - HT (High Tension) bills
    UNKNOWN = "unknown"


# =============================================================================
# NAVIGATION FUNCTIONS
# =============================================================================


async def navigate_to_bill_dashboard(page_helper: PageHelper) -> None:
    """Navigate to bill dashboard page.

    After login, user should be on dashboard. This function ensures
    the consumer list table is visible.

    Args:
        page_helper: PageHelper instance

    Raises:
        BrowserAutomationException: If navigation fails
    """
    log = logger.bind(function="navigate_to_bill_dashboard")

    try:
        log.info("Navigating to bill dashboard")
        await page_helper.page.wait_for_load_state("domcontentloaded")

        # Wait for consumer list table
        try:
            await page_helper.page.wait_for_selector(
                BillSelectors.CONSUMER_LIST_TABLE,
                timeout=10000,
            )
            log.info("Consumer list table found on dashboard")
        except PlaywrightTimeoutError:
            log.warning("Consumer list table not found, attempting URL navigation")

            bill_url = getattr(settings, "MSEDCL_BILL_URL", None)
            if bill_url:
                await page_helper.goto(bill_url, wait_until="domcontentloaded")
                await page_helper.page.wait_for_selector(
                    BillSelectors.CONSUMER_LIST_TABLE,
                    timeout=10000,
                )
            else:
                raise BrowserAutomationException(
                    "Consumer list table not found and no bill URL configured"
                )

        log.info("Successfully navigated to bill dashboard")

    except BrowserAutomationException:
        raise
    except Exception as e:
        log.error("Failed to navigate to bill dashboard", error=str(e), exc_info=True)
        raise BrowserAutomationException(f"Failed to navigate to bill dashboard: {e}")


async def select_consumer_and_view_history(page_helper: PageHelper) -> None:
    """Select first consumer and click view history button.

    Args:
        page_helper: PageHelper instance

    Raises:
        BrowserAutomationException: If selection or click fails
    """
    log = logger.bind(function="select_consumer_and_view_history")

    try:
        log.info("Selecting consumer and viewing history")

        # Select first consumer radio button
        consumer_radio = page_helper.page.locator(BillSelectors.CONSUMER_RADIO).first
        await consumer_radio.click()
        log.info("Consumer radio button selected")

        await page_helper.page.wait_for_timeout(500)

        # Click View History button
        await page_helper.page.click(BillSelectors.VIEW_HISTORY_BTN)
        log.info("View History button clicked")

        # Wait for billing details table
        await page_helper.page.wait_for_selector(
            BillSelectors.BILLING_DETAILS_TABLE,
            timeout=10000,
        )
        log.info("Billing details table loaded")

    except Exception as e:
        log.error(
            "Failed to select consumer and view history",
            error=str(e),
            exc_info=True,
        )
        raise BrowserAutomationException(
            f"Failed to select consumer and view history: {e}"
        )


# =============================================================================
# BILL EXTRACTION
# =============================================================================


async def extract_bill_list_from_table(page_helper: PageHelper) -> list[dict]:
    """Extract bill list from billing details table.

    Table columns (based on screenshot):
    0: Bill Month (e.g., "Oct 2025")
    1: Consumption (Units)
    2: Status
    3: Bill Amount
    4: Prompt Payment Date
    5: Due Date
    6: View/Download icon

    Args:
        page_helper: PageHelper instance

    Returns:
        List of bill dictionaries with metadata and row_index for download

    Raises:
        BrowserAutomationException: If extraction fails
    """
    log = logger.bind(function="extract_bill_list_from_table")

    try:
        log.info("Extracting bill list from table")

        bill_list = []

        # Get all bill rows (skip header row)
        rows = await page_helper.page.query_selector_all(
            BillSelectors.BILLING_DETAILS_ROWS
        )

        if not rows:
            log.warning("No bill rows found in table")
            return []

        log.info(f"Found {len(rows)} bill rows")

        for row_idx, row in enumerate(rows):
            try:
                cells = await row.query_selector_all("td")

                if len(cells) < 6:
                    log.debug(
                        f"Row {row_idx} has insufficient cells ({len(cells)}), skipping"
                    )
                    continue

                # Extract cell text
                bill_month = await cells[0].text_content()
                consumption_units = await cells[1].text_content()
                status = await cells[2].text_content()
                bill_amount = await cells[3].text_content()
                prompt_payment_date = await cells[4].text_content()
                due_date = await cells[5].text_content()

                # Clean values
                bill_month = bill_month.strip() if bill_month else ""
                consumption_units = (
                    consumption_units.strip() if consumption_units else ""
                )
                status = status.strip() if status else ""
                bill_amount = bill_amount.strip() if bill_amount else ""
                prompt_payment_date = (
                    prompt_payment_date.strip() if prompt_payment_date else ""
                )
                due_date = due_date.strip() if due_date else ""

                # Skip empty rows
                if not bill_month:
                    log.debug(f"Row {row_idx} has empty bill_month, skipping")
                    continue

                # Check if download icon exists in this row
                has_download_icon = False
                for selector in BillSelectors.DOWNLOAD_ICON:
                    icon = await row.query_selector(selector)
                    if icon:
                        has_download_icon = True
                        break

                bill = {
                    "row_index": row_idx,
                    "bill_month": bill_month,
                    "consumption_units": consumption_units,
                    "status": status,
                    "bill_amount": bill_amount,
                    "prompt_payment_date": prompt_payment_date,
                    "due_date": due_date,
                    "has_download_icon": has_download_icon,
                }

                bill_list.append(bill)
                log.debug(f"Extracted bill: {bill_month} - {bill_amount}")

            except Exception as e:
                log.warning(f"Failed to extract row {row_idx}", error=str(e))
                continue

        log.info(f"Successfully extracted {len(bill_list)} bills")
        return bill_list

    except Exception as e:
        log.error("Failed to extract bill list", error=str(e), exc_info=True)
        raise BrowserAutomationException(f"Failed to extract bill list: {e}")


# =============================================================================
# TEMPLATE DETECTION
# =============================================================================


async def detect_bill_template(page: Page, max_retries: int = 5) -> str:
    """Detect which bill template type the page is displaying.

    Waits for the page to fully load and retries detection multiple times
    since bill pages can take time to render their content.

    Args:
        page: Playwright Page instance (the new tab/popup)
        max_retries: Number of detection attempts (with 2s delay between)

    Returns:
        Template type string from BillTemplate class
    """
    log = logger.bind(function="detect_bill_template")

    try:
        # Wait for network to be idle (page fully loaded)
        log.info("Waiting for page to fully load...")
        await page.wait_for_load_state("networkidle", timeout=30000)

    except PlaywrightTimeoutError:
        log.warning("Network idle timeout, proceeding with detection anyway")

    # Retry detection multiple times as content may load dynamically
    for attempt in range(1, max_retries + 1):
        log.debug(f"Template detection attempt {attempt}/{max_retries}")

        try:
            # Check for PDF viewer (Template A) - uses Shadow DOM
            # Method 1: Check for pdf-viewer element (main container)
            pdf_viewer = await page.query_selector(BillSelectors.PDF_VIEWER)
            if pdf_viewer:
                log.info("Detected Template A: PDF Viewer (pdf-viewer element found)")
                return BillTemplate.PDF_VIEWER

            # Method 2: Check for Chrome PDF embed element
            pdf_embed = await page.query_selector(BillSelectors.PDF_EMBED)
            if pdf_embed:
                log.info("Detected Template A: PDF Viewer (embed element found)")
                return BillTemplate.PDF_VIEWER

            # Method 3: Check page title for PDF indicators
            page_title = await page.title()
            if page_title and (
                "pdf" in page_title.lower() or "bill pdf" in page_title.lower()
            ):
                # Check if it's an HT bill (HTML page with HT in title)
                if "ht energy bill" in page_title.lower():
                    log.info("Detected Template D: HT Energy Bill (HTML)")
                    return BillTemplate.HTML_HT

                # Double-check by looking for viewer elements using locator
                viewer_locator = page.locator("pdf-viewer")
                if await viewer_locator.count() > 0:
                    log.info("Detected Template A: PDF Viewer (via title and locator)")
                    return BillTemplate.PDF_VIEWER

            # Check for language dropdown (Template C - Marathi)
            lang_dropdown = await page.query_selector(BillSelectors.LANGUAGE_DROPDOWN)
            if lang_dropdown:
                log.info("Detected Template C: HTML Bill (Marathi)")
                return BillTemplate.HTML_MARATHI

            # Check for View Printable Version button (Template B - English HTML)
            for selector in BillSelectors.VIEW_PRINTABLE_VERSION_BTN:
                btn = await page.query_selector(selector)
                if btn:
                    is_visible = await btn.is_visible()
                    if is_visible:
                        log.info("Detected Template B: HTML Bill (English)")
                        return BillTemplate.HTML_ENGLISH

            # Check for Print/Download button directly
            for selector in BillSelectors.PRINT_DOWNLOAD_BTN:
                btn = await page.query_selector(selector)
                if btn:
                    is_visible = await btn.is_visible()
                    if is_visible:
                        log.info("Detected printable view with Print/Download button")
                        return BillTemplate.HTML_ENGLISH

            # If not the last attempt, wait and retry
            if attempt < max_retries:
                log.debug(f"No template detected, waiting 2s before retry...")
                await page.wait_for_timeout(2000)

        except Exception as e:
            log.warning(f"Error during detection attempt {attempt}", error=str(e))
            if attempt < max_retries:
                await page.wait_for_timeout(2000)

    # Log page info for debugging
    current_url = page.url
    page_title = await page.title()

    # Capture page HTML for debugging (first 5000 chars)
    try:
        page_html = await page.content()
        log.warning(
            "Could not detect bill template type after all retries",
            url=current_url,
            title=page_title,
            html_preview=page_html[:5000] if page_html else "empty",
        )
    except Exception as e:
        log.warning(
            "Could not detect bill template type after all retries",
            url=current_url,
            title=page_title,
            html_error=str(e),
        )

    return BillTemplate.UNKNOWN


# =============================================================================
# DOWNLOAD HANDLERS (Per Template)
# =============================================================================


async def download_pdf_from_viewer(
    page: Page,
    context: BrowserContext,
    consumer_no: str,
    bill_month: str,
) -> Path:
    """Download PDF from Chrome PDF viewer (Template A).

    Args:
        page: Page with PDF viewer
        context: Browser context for download handling
        consumer_no: Consumer number for filename
        bill_month: Bill month for filename

    Returns:
        Path to downloaded PDF file

    Raises:
        BrowserAutomationException: If download fails
    """
    log = logger.bind(
        function="download_pdf_from_viewer",
        consumer_no=consumer_no,
        bill_month=bill_month,
    )

    try:
        log.info("Downloading PDF from viewer")

        # Use locator to pierce Shadow DOM and find download button
        # The selector chain: pdf-viewer >> viewer-toolbar >> viewer-download-controls >> cr-icon-button#save
        download_btn = page.locator(BillSelectors.PDF_VIEWER_DOWNLOAD_BTN)

        # Check if button exists
        if await download_btn.count() == 0:
            # Try alternative: direct #save button within downloads control
            download_btn = page.locator(
                "pdf-viewer >> viewer-download-controls >> #save"
            )

        if await download_btn.count() == 0:
            # Last resort: look for any download button with aria-label
            download_btn = page.locator("cr-icon-button[aria-label='Download']")

        if await download_btn.count() == 0:
            raise BrowserAutomationException("Download button not found in PDF viewer")

        log.info("Found download button, clicking...")

        # Set up download handler
        async with page.expect_download(timeout=30000) as download_info:
            await download_btn.first.click()
            log.info("Download button clicked")

        download: Download = await download_info.value
        log.info("Download started", suggested_filename=download.suggested_filename)

        # Generate filename
        safe_bill_month = bill_month.replace(" ", "-").replace("/", "-")
        filename = f"{consumer_no}_{safe_bill_month}.pdf"
        filepath = UPLOADS_DIR / filename

        # Save the file
        await download.save_as(filepath)
        log.info("PDF saved", filepath=str(filepath))

        return filepath

    except PlaywrightTimeoutError:
        log.error("Download timed out")
        raise BrowserAutomationException("PDF download timed out")
    except Exception as e:
        log.error("Failed to download PDF from viewer", error=str(e), exc_info=True)
        raise BrowserAutomationException(f"Failed to download PDF: {e}")


async def download_pdf_from_html_english(
    page: Page,
    context: BrowserContext,
    consumer_no: str,
    bill_month: str,
) -> Path:
    """Download PDF from HTML bill page - English (Template B).

    Flow: Click "View Printable Version" -> New popup -> Click "Print/Download"

    Args:
        page: Page with HTML bill
        context: Browser context for popup handling
        consumer_no: Consumer number for filename
        bill_month: Bill month for filename

    Returns:
        Path to downloaded PDF file

    Raises:
        BrowserAutomationException: If download fails
    """
    log = logger.bind(
        function="download_pdf_from_html_english",
        consumer_no=consumer_no,
        bill_month=bill_month,
    )

    # TODO: Implement Template B flow
    # 1. Click "View Printable Version" button
    # 2. Wait for new popup
    # 3. Click "Print/Download" button
    # 4. Capture download

    log.warning("Template B (HTML English) not yet implemented")
    raise BrowserAutomationException("Template B not yet implemented")


async def download_pdf_from_html_marathi(
    page: Page,
    context: BrowserContext,
    consumer_no: str,
    bill_month: str,
) -> Path:
    """Download PDF from HTML bill page - Marathi (Template C).

    Flow: Change language to English -> Click "View Printable Version" ->
          New popup -> Click "Print/Download"

    Args:
        page: Page with Marathi HTML bill
        context: Browser context for popup handling
        consumer_no: Consumer number for filename
        bill_month: Bill month for filename

    Returns:
        Path to downloaded PDF file

    Raises:
        BrowserAutomationException: If download fails
    """
    log = logger.bind(
        function="download_pdf_from_html_marathi",
        consumer_no=consumer_no,
        bill_month=bill_month,
    )

    # TODO: Implement Template C flow
    # 1. Find language dropdown
    # 2. Change to English
    # 3. Wait for page reload
    # 4. Follow Template B flow

    log.warning("Template C (HTML Marathi) not yet implemented")
    raise BrowserAutomationException("Template C not yet implemented")


async def download_pdf_from_html_ht(
    page: Page,
    context: BrowserContext,
    consumer_no: str,
    bill_month: str,
) -> Path:
    """Download PDF from HT Energy Bill HTML page (Template D).

    HT bills display an HTML wrapper page with embedded PDF viewer or iframe.
    This function finds the actual PDF URL and downloads it.

    Args:
        page: Page with HT bill HTML
        context: Browser context
        consumer_no: Consumer number for filename
        bill_month: Bill month for filename

    Returns:
        Path to downloaded PDF file

    Raises:
        BrowserAutomationException: If download fails
    """
    log = logger.bind(
        function="download_pdf_from_html_ht",
        consumer_no=consumer_no,
        bill_month=bill_month,
    )

    try:
        log.info("Looking for PDF embedded in HT bill page")

        # Strategy 1: Look for iframe with PDF source
        iframe = await page.query_selector("iframe[src*='.pdf'], iframe[src*='pdf'], iframe[src*='Bill']")
        if iframe:
            pdf_url = await iframe.get_attribute("src")
            if pdf_url:
                log.info("Found PDF in iframe", url=pdf_url)
                return await download_pdf_from_url(page, pdf_url, consumer_no, bill_month)

        # Strategy 2: Look for embed tag with PDF
        embed = await page.query_selector("embed[src*='.pdf'], embed[src*='pdf'], embed[type='application/pdf']")
        if embed:
            pdf_url = await embed.get_attribute("src")
            if pdf_url:
                log.info("Found PDF in embed tag", url=pdf_url)
                return await download_pdf_from_url(page, pdf_url, consumer_no, bill_month)

        # Strategy 3: Look for object tag with PDF
        obj = await page.query_selector("object[data*='.pdf'], object[data*='pdf'], object[type='application/pdf']")
        if obj:
            pdf_url = await obj.get_attribute("data")
            if pdf_url:
                log.info("Found PDF in object tag", url=pdf_url)
                return await download_pdf_from_url(page, pdf_url, consumer_no, bill_month)

        # Strategy 4: Look for any link containing PDF
        link = await page.query_selector("a[href*='.pdf'], a[href*='pdf']")
        if link:
            pdf_url = await link.get_attribute("href")
            if pdf_url:
                log.info("Found PDF link", url=pdf_url)
                return await download_pdf_from_url(page, pdf_url, consumer_no, bill_month)

        # Strategy 5: Check page content for PDF URLs in JavaScript or HTML
        page_content = await page.content()
        import re
        pdf_url_pattern = r'(https?://[^\s\'"]+\.pdf[^\s\'"]*|https?://[^\s\'"]+/[^\s\'"]*[Bb]ill[^\s\'"]*\.pdf[^\s\'"]*)'
        pdf_urls = re.findall(pdf_url_pattern, page_content)
        if pdf_urls:
            pdf_url = pdf_urls[0]
            log.info("Found PDF URL in page content", url=pdf_url)
            return await download_pdf_from_url(page, pdf_url, consumer_no, bill_month)

        # If no PDF found, log page details for debugging
        log.error(
            "Could not find PDF in HT bill page",
            page_url=page.url,
            page_title=await page.title(),
            html_preview=page_content[:2000] if page_content else "empty"
        )
        raise BrowserAutomationException("Could not find PDF URL in HT bill page")

    except BrowserAutomationException:
        raise
    except Exception as e:
        log.error("Failed to download HT bill", error=str(e), exc_info=True)
        raise BrowserAutomationException(f"Failed to download HT bill: {e}")


async def download_pdf_from_url(
    page: Page,
    pdf_url: str,
    consumer_no: str,
    bill_month: str,
) -> Path:
    """Download PDF from a direct URL.

    Args:
        page: Current page (for navigation context)
        pdf_url: URL of the PDF to download (can be relative or absolute)
        consumer_no: Consumer number for filename
        bill_month: Bill month for filename

    Returns:
        Path to downloaded PDF file

    Raises:
        BrowserAutomationException: If download fails
    """
    log = logger.bind(
        function="download_pdf_from_url",
        consumer_no=consumer_no,
        bill_month=bill_month,
        pdf_url=pdf_url,
    )

    try:
        # Generate filename
        safe_bill_month = bill_month.replace(" ", "-").replace("/", "-")
        filename = f"{consumer_no}_{safe_bill_month}.pdf"
        filepath = UPLOADS_DIR / filename

        # Convert relative URL to absolute if needed
        from urllib.parse import urljoin
        absolute_pdf_url = urljoin(page.url, pdf_url)
        log.info("Downloading PDF from URL", absolute_url=absolute_pdf_url)

        # Use the page's context to make an API request to download the PDF
        # This avoids the issue of the browser displaying the PDF instead of downloading it
        context = page.context

        # Fetch the PDF content using the browser context (maintains session/cookies)
        response = await context.request.get(absolute_pdf_url)

        if not response.ok:
            raise BrowserAutomationException(
                f"Failed to fetch PDF: HTTP {response.status} {response.status_text}"
            )

        # Save the PDF content to file
        pdf_content = await response.body()
        filepath.write_bytes(pdf_content)

        log.info("PDF downloaded successfully", filepath=str(filepath), size_bytes=len(pdf_content))
        return filepath

    except BrowserAutomationException:
        raise
    except Exception as e:
        log.error("Failed to download PDF from URL", error=str(e), exc_info=True)
        raise BrowserAutomationException(f"Failed to download PDF from URL: {e}")


# =============================================================================
# MAIN DOWNLOAD ORCHESTRATOR
# =============================================================================


async def download_bill_by_row_index(
    page_helper: PageHelper,
    row_index: int,
    consumer_no: str,
) -> Path:
    """Download bill by clicking download icon in specific row.

    This is the main entry point for bill download. It:
    1. Clicks the globe icon in the specified row
    2. Waits for new tab to open
    3. Detects template type
    4. Calls appropriate download handler
    5. Closes popup and returns to bill history

    Args:
        page_helper: PageHelper instance (bill history page)
        row_index: Index of bill row to download
        consumer_no: Consumer number for filename

    Returns:
        Path to downloaded PDF file

    Raises:
        BrowserAutomationException: If download fails (aborts batch)
    """
    log = logger.bind(
        function="download_bill_by_row_index",
        row_index=row_index,
        consumer_no=consumer_no,
    )

    bill_popup: Optional[Page] = None
    printable_popup: Optional[Page] = None

    try:
        log.info("Starting bill download")

        # Get the row
        rows = await page_helper.page.query_selector_all(
            BillSelectors.BILLING_DETAILS_ROWS
        )

        if row_index >= len(rows):
            raise BrowserAutomationException(
                f"Row index {row_index} out of range (found {len(rows)} rows)"
            )

        row = rows[row_index]

        # Extract bill month for filename
        cells = await row.query_selector_all("td")
        bill_month_cell = cells[0] if cells else None
        bill_month = ""
        if bill_month_cell:
            bill_month = (await bill_month_cell.text_content() or "").strip()

        log.info(f"Downloading bill for: {bill_month}")

        # Find download icon (globe icon)
        download_icon = None
        for selector in BillSelectors.DOWNLOAD_ICON:
            download_icon = await row.query_selector(selector)
            if download_icon:
                log.debug(f"Found download icon with selector: {selector}")
                break

        if not download_icon:
            raise BrowserAutomationException(
                f"Download icon not found in row {row_index}"
            )

        # Click icon and wait for new tab
        context = page_helper.page.context

        async with context.expect_page(timeout=15000) as new_page_info:
            await download_icon.click()
            log.info("Download icon clicked, waiting for new tab")

        bill_popup = await new_page_info.value
        log.info("New tab opened", url=bill_popup.url)

        # Wait for page to fully load (networkidle waits for no network activity)
        try:
            await bill_popup.wait_for_load_state("networkidle", timeout=30000)
            log.info("Bill page fully loaded")
        except PlaywrightTimeoutError:
            log.warning("Network idle timeout, proceeding anyway")
            # Still try to proceed - page might be usable

        # Detect template type (with retries)
        template_type = await detect_bill_template(bill_popup)
        log.info(f"Detected template: {template_type}")

        # Download based on template
        filepath: Path

        if template_type == BillTemplate.PDF_VIEWER:
            filepath = await download_pdf_from_viewer(
                page=bill_popup,
                context=context,
                consumer_no=consumer_no,
                bill_month=bill_month,
            )

        elif template_type == BillTemplate.HTML_ENGLISH:
            filepath = await download_pdf_from_html_english(
                page=bill_popup,
                context=context,
                consumer_no=consumer_no,
                bill_month=bill_month,
            )

        elif template_type == BillTemplate.HTML_MARATHI:
            filepath = await download_pdf_from_html_marathi(
                page=bill_popup,
                context=context,
                consumer_no=consumer_no,
                bill_month=bill_month,
            )

        elif template_type == BillTemplate.HTML_HT:
            filepath = await download_pdf_from_html_ht(
                page=bill_popup,
                context=context,
                consumer_no=consumer_no,
                bill_month=bill_month,
            )

        else:
            raise BrowserAutomationException(f"Unknown template type: {template_type}")

        log.info("Bill downloaded successfully", filepath=str(filepath))
        return filepath

    except BrowserAutomationException:
        raise
    except Exception as e:
        log.error("Bill download failed", error=str(e), exc_info=True)
        raise BrowserAutomationException(f"Bill download failed: {e}")

    finally:
        # Clean up: close popups and return to bill history
        if printable_popup:
            try:
                await printable_popup.close()
                log.debug("Closed printable popup")
            except Exception:
                pass

        if bill_popup:
            try:
                await bill_popup.close()
                log.debug("Closed bill popup")
            except Exception:
                pass


# =============================================================================
# BATCH DOWNLOAD
# =============================================================================


async def download_all_bills(
    page_helper: PageHelper,
    consumer_no: str,
    bills: list[dict],
) -> list[Path]:
    """Download all bills for a consumer.

    Downloads bills sequentially. Aborts on first failure.

    Args:
        page_helper: PageHelper instance (bill history page)
        consumer_no: Consumer number
        bills: List of bill metadata from extract_bill_list_from_table()

    Returns:
        List of paths to downloaded PDF files

    Raises:
        BrowserAutomationException: If any download fails
    """
    log = logger.bind(
        function="download_all_bills",
        consumer_no=consumer_no,
        total_bills=len(bills),
    )

    log.info("Starting batch bill download")

    downloaded_files: list[Path] = []

    for idx, bill in enumerate(bills):
        if not bill.get("has_download_icon", True):
            log.warning(f"Bill {bill['bill_month']} has no download icon, skipping")
            continue

        log.info(
            f"Downloading bill {idx + 1}/{len(bills)}",
            bill_month=bill["bill_month"],
        )

        try:
            filepath = await download_bill_by_row_index(
                page_helper=page_helper,
                row_index=bill["row_index"],
                consumer_no=consumer_no,
            )
            downloaded_files.append(filepath)

            # Small delay between downloads to avoid rate limiting
            await page_helper.page.wait_for_timeout(1000)

        except BrowserAutomationException as e:
            log.error(
                "Batch download aborted due to failure",
                failed_bill=bill["bill_month"],
                error=str(e),
            )
            raise

    log.info(
        "Batch download completed",
        downloaded_count=len(downloaded_files),
    )

    return downloaded_files
