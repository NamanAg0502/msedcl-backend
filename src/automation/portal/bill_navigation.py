"""Bill navigation automation for MSEDCL portal.

This module handles navigation on bill pages and extraction of bill metadata.
"""

from typing import Dict, List

from playwright.async_api import Page

from src.automation.browser import PageHelper
from src.automation.portal.base_automation import BasePortalAutomation
from src.core.config import settings
from src.utils.exceptions import BrowserAutomationException


class BillNavigation(BasePortalAutomation):
    """Handles navigation and extraction on MSEDCL bill pages.

    This class manages:
    - Navigation to bill dashboard
    - Consumer selection
    - Bill list extraction from table
    """

    # Bill dashboard selectors
    CONSUMER_LIST_TABLE = "table#grdCustList"
    CONSUMER_RADIO = "input[name='radCustList']"
    VIEW_HISTORY_BTN = (
        "button#viewHistoryButton, input#viewHistoryButton, #viewHistoryButton"
    )
    BILLING_DETAILS_TABLE = "table#grdCustBillingDetails"
    BILLING_DETAILS_ROWS = "table#grdCustBillingDetails tbody tr"

    # Download icon selectors
    DOWNLOAD_ICON = [
        "img[src*='ieicon']",
        "img[title='View/Download']",
        "img[onclick*='popUpPrintBillHTML']",
    ]

    async def navigate_to_dashboard(self, page: Page) -> None:
        """Navigate to bill dashboard and wait for consumer list.

        Args:
            page: Playwright Page instance

        Raises:
            BrowserAutomationException: If navigation fails
        """
        try:
            self.log.info("Navigating to bill dashboard")

            page_helper = self._create_page_helper(page)
            await self._wait_for_navigation(page)

            # Wait for consumer list table
            try:
                await page.wait_for_selector(
                    self.CONSUMER_LIST_TABLE,
                    timeout=10000,
                )
                self.log.info("Consumer list table found on dashboard")

            except Exception:
                self.log.warning(
                    "Consumer list table not found, attempting URL navigation"
                )

                # Try direct navigation if configured
                bill_url = getattr(settings, "MSEDCL_BILL_URL", None)
                if bill_url:
                    await page_helper.goto(bill_url, wait_until="domcontentloaded")
                    await page.wait_for_selector(
                        self.CONSUMER_LIST_TABLE,
                        timeout=10000,
                    )
                else:
                    raise BrowserAutomationException(
                        "Consumer list table not found and no bill URL configured"
                    )

            self.log.info("Successfully navigated to bill dashboard")

        except BrowserAutomationException:
            raise
        except Exception as e:
            self.log.error(
                "Failed to navigate to bill dashboard", error=str(e), exc_info=True
            )
            raise BrowserAutomationException(
                f"Failed to navigate to bill dashboard: {e}"
            )

    async def select_consumer(self, page: Page) -> None:
        """Select first consumer and view billing history.

        Args:
            page: Playwright Page instance

        Raises:
            BrowserAutomationException: If selection or click fails
        """
        try:
            self.log.info("Selecting consumer and viewing history")

            # Select first consumer radio button
            consumer_radio = page.locator(self.CONSUMER_RADIO).first
            await consumer_radio.click()
            self.log.debug("Consumer radio button selected")

            await page.wait_for_timeout(500)

            # Click View History button
            await page.click(self.VIEW_HISTORY_BTN)
            self.log.debug("View History button clicked")

            # Wait for billing details table
            await page.wait_for_selector(
                self.BILLING_DETAILS_TABLE,
                timeout=10000,
            )
            self.log.info("Billing details table loaded")

        except Exception as e:
            self.log.error(
                "Failed to select consumer and view history",
                error=str(e),
                exc_info=True,
            )
            raise BrowserAutomationException(
                f"Failed to select consumer and view history: {e}"
            )

    async def extract_bill_list(self, page: Page) -> List[Dict]:
        """Extract bill metadata from billing details table.

        Table columns (typical structure):
        0: Bill Month (e.g., "Oct 2025")
        1: Consumption (Units)
        2: Status
        3: Bill Amount
        4: Prompt Payment Date
        5: Due Date
        6: View/Download icon

        Args:
            page: Playwright Page instance

        Returns:
            List of bill dictionaries with metadata:
            - row_index: int
            - bill_month: str
            - consumption_units: str
            - status: str
            - bill_amount: str
            - prompt_payment_date: str
            - due_date: str
            - has_download_icon: bool

        Raises:
            BrowserAutomationException: If extraction fails
        """
        try:
            self.log.info("Extracting bill list from table")

            bill_list = []

            # Get all bill rows (tbody tr excludes header)
            rows = await page.query_selector_all(self.BILLING_DETAILS_ROWS)

            if not rows:
                self.log.warning("No bill rows found in table")
                return []

            self.log.info(f"Found {len(rows)} bill rows")

            for row_idx, row in enumerate(rows):
                try:
                    cells = await row.query_selector_all("td")

                    if len(cells) < 6:
                        self.log.debug(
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
                        self.log.debug(f"Row {row_idx} has empty bill_month, skipping")
                        continue

                    # Check if download icon exists
                    has_download_icon = False
                    for selector in self.DOWNLOAD_ICON:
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
                    self.log.debug(f"Extracted bill: {bill_month} - {bill_amount}")

                except Exception as e:
                    self.log.warning(f"Failed to extract row {row_idx}", error=str(e))
                    continue

            self.log.info(f"Successfully extracted {len(bill_list)} bills")
            return bill_list

        except Exception as e:
            self.log.error("Failed to extract bill list", error=str(e), exc_info=True)
            raise BrowserAutomationException(f"Failed to extract bill list: {e}")
