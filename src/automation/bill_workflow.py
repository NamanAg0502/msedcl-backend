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

from src.automation.bill_templates.detector import TemplateDetector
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


# =============================================================================
# DOWNLOAD HANDLERS (Per Template)
# =============================================================================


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

        # Use TemplateDetector to detect and download
        detector = TemplateDetector()
        filepath = await detector.detect_and_download(
            page=bill_popup,
            consumer_no=consumer_no,
            bill_month=bill_month,
            uploads_dir=UPLOADS_DIR,
        )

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
