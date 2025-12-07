"""MSEDCL portal automation template"""

import asyncio
import structlog
import time
from typing import cast
from playwright.async_api import Page
from src.automation.captcha import CaptchaSolver
from src.automation.otp import OTPFetcher
from src.automation.session_manager import SessionManager
from src.automation.templates.base import BaseAutomation
from src.automation.login_workflow import (
    LOGIN_SELECTORS,
    navigate_to_login_page,
    fill_login_credentials,
    solve_captcha_with_retry,
    validate_captcha_and_generate_otp,
    fetch_otp_from_email,
    fill_otp_and_submit,
    clear_captcha_field,
    validate_otp_and_submit,
)
from src.automation.register_workflow import (
    navigate_to_registration_page,
    fill_registration_details,
)
from src.automation.bill_workflow import (
    navigate_to_bill_dashboard,
    select_consumer_and_view_history,
    extract_bill_list_from_table,
    download_bill_by_row_index,
)
from src.core.config import settings
from src.models.consumer import Consumer
from src.utils.exceptions import (
    BrowserAutomationException,
    LoginException,
    CAPTCHAException,
    OTPError,
    RegistrationException,
)

logger = structlog.get_logger()


class MSEDCLTemplate(BaseAutomation):
    """MSEDCL portal automation template"""

    def __init__(
        self,
        page: Page,
        consumer: dict,
        session_manager: SessionManager,
        log: structlog.BoundLogger,
        otp_fetcher: OTPFetcher | None = None,
        captcha_solver: CaptchaSolver | None = None,
    ):
        """Initialize MSEDCL template

        Args:
            page: Playwright page instance
            session_manager: Session manager instance
            captcha_solver: CAPTCHA solver instance
            otp_fetcher: OTP fetcher instance
            log: Structured logger instance
        """
        super().__init__(
            page=page,
            consumer=consumer,
            session_manager=session_manager,
            log=log,
            otp_fetcher=otp_fetcher,
            captcha_solver=captcha_solver,
        )

    async def register(self, consumer: dict) -> None:
        """Execute MSEDCL registration flow.

        Steps:
        1. Navigate to registration page
        2. Fill registration details
        3. Solve CAPTCHA with retries
        4. Generate OTP and validate CAPTCHA
        5. Fetch OTP from email
        6. Fill OTP and submit
        7. Verify registration success

        Raises:
            RegistrationException: If registration fails after all retries
        """
        self.log.info("Starting MSEDCL registration flow")

        try:
            await navigate_to_registration_page(self.page)
            await fill_registration_details(self.page, consumer=consumer)

        except Exception as e:
            self.log.error("Error in MSEDCL registration flow", error=str(e))
            raise RegistrationException(f"Registration failed: {str(e)}")

    async def login(self, consumer: Consumer) -> None:
        """Execute MSEDCL login flow.

        Steps:
        1. Navigate to login page
        2. Fill credentials (once)
        3. Solve CAPTCHA with retries
        4. Generate OTP and validate CAPTCHA
        5. Fetch OTP from email
        6. Fill OTP and submit
        7. Verify login success

        Raises:
            LoginException: If login fails after all retries
        """
        max_workflow_retries = settings.LOGIN_MAX_WORKFLOW_RETRIES
        max_captcha_retries = settings.LOGIN_MAX_CAPTCHA_RETRIES

        for workflow_attempt in range(1, max_workflow_retries + 1):
            try:
                # Step 1: Navigate to login page
                await navigate_to_login_page(self.page)

                login_name = str(consumer.login_name)
                password = str(consumer.password_encrypted)
                await fill_login_credentials(
                    self.page,
                    login_name=login_name,
                    password=password,
                )

                # Step 3: Verify CAPTCHA solver is available
                if not self.captcha:
                    raise LoginException("CAPTCHA solver not initialized")

                # Capture timestamp before CAPTCHA solving starts
                # This ensures OTP emails sent during CAPTCHA solving are not filtered out
                otp_generation_timestamp = time.time() - 15

                # Solve CAPTCHA with retries
                captcha_validated = False
                for captcha_attempt in range(1, max_captcha_retries + 1):
                    try:
                        # Solve CAPTCHA
                        await solve_captcha_with_retry(
                            self.page,
                            cast(CaptchaSolver, self.captcha),
                            max_attempts=max_captcha_retries,
                        )

                        # Validate CAPTCHA by generating OTP
                        (
                            captcha_valid,
                            has_error_dialog,
                        ) = await validate_captcha_and_generate_otp(self.page)

                        if captcha_valid:
                            self.log.info("CAPTCHA validated successfully")
                            captcha_validated = True
                            # Clean up all captcha images after successful validation
                            if self.captcha and hasattr(self.captcha, "storage"):
                                try:
                                    files_deleted = (
                                        self.captcha.storage.cleanup_all_images()
                                    )
                                    self.log.info(
                                        "Cleaned up captcha images",
                                        files_deleted=files_deleted,
                                    )
                                except Exception as e:
                                    self.log.warning(
                                        "Failed to cleanup captcha images", error=str(e)
                                    )
                            break

                        # Invalid CAPTCHA - handle retry
                        self.log.warning(
                            "CAPTCHA validation failed, retrying",
                            attempt=captcha_attempt,
                        )
                        if captcha_attempt < max_captcha_retries:
                            await clear_captcha_field(self.page)
                            continue
                        else:
                            raise CAPTCHAException(
                                f"Failed to validate CAPTCHA after {max_captcha_retries} attempts"
                            )

                    except CAPTCHAException as e:
                        if captcha_attempt >= max_captcha_retries:
                            raise
                        self.log.warning("CAPTCHA error, retrying", error=str(e))
                        await clear_captcha_field(self.page)
                        continue

                if not captcha_validated:
                    if workflow_attempt < max_workflow_retries:
                        self.log.warning("CAPTCHA validation failed, retrying workflow")
                        continue
                    raise LoginException("Failed to validate CAPTCHA after all retries")

                # Step 4: Fetch OTP from email with retries on invalid OTP dialog
                email = settings.GMAIL_ACCOUNT
                if not email:
                    raise LoginException("Email credentials not provided")

                # wait for 10 seconds
                await asyncio.sleep(5)

                max_otp_retries = settings.LOGIN_MAX_OTP_RETRIES
                otp_validated = False
                for otp_attempt in range(1, max_otp_retries + 1):
                    try:
                        otp = await fetch_otp_from_email(
                            cast(OTPFetcher, self.otp),
                            email=email,
                            otp_generation_timestamp=otp_generation_timestamp,
                        )
                        if not otp:
                            raise OTPError("Failed to fetch OTP from email")

                        self.log.info(f"OTP fetched, attempting submission (attempt {otp_attempt})")

                        # Step 5: Fill OTP and submit with dialog detection
                        (
                            otp_valid,
                            has_error_dialog,
                        ) = await validate_otp_and_submit(self.page, otp)

                        if otp_valid:
                            self.log.info("OTP validated successfully")
                            otp_validated = True
                            break

                        # Invalid OTP - handle retry
                        self.log.warning(
                            "OTP validation failed, retrying",
                            attempt=otp_attempt,
                        )
                        if otp_attempt < max_otp_retries:
                            # Clear OTP field and refetch from email
                            try:
                                await self.page.wait_and_fill(
                                    LOGIN_SELECTORS["otp_input"],
                                    "",
                                    timeout=5000,
                                )
                            except Exception as e:
                                self.log.debug("Failed to clear OTP field", error=str(e))
                            await asyncio.sleep(2)  # Wait before retrying
                            continue
                        else:
                            raise OTPError(
                                f"Failed to validate OTP after {max_otp_retries} attempts"
                            )

                    except OTPError as e:
                        if otp_attempt >= max_otp_retries:
                            raise
                        self.log.warning("OTP error, retrying", error=str(e))
                        await asyncio.sleep(2)
                        continue

                if not otp_validated:
                    if workflow_attempt < max_workflow_retries:
                        self.log.warning("OTP validation failed, retrying workflow")
                        continue
                    raise LoginException("Failed to validate OTP after all retries")

                # Step 6: Verify login success
                self.log.info("Login completed successfully")
                return

            except (CAPTCHAException, OTPError) as e:
                if workflow_attempt < max_workflow_retries:
                    self.log.warning(
                        "Login error, retrying workflow",
                        error=str(e),
                        attempt=workflow_attempt,
                    )
                    continue
                raise LoginException(f"Login failed: {str(e)}")
            except Exception as e:
                self.log.error(
                    "Unexpected error in login workflow",
                    error=str(e),
                    exc_info=True,
                )
                if workflow_attempt < max_workflow_retries:
                    continue
                raise LoginException(f"Login failed after all retries: {str(e)}")

        raise LoginException("Login failed after all workflow retries")

    async def navigate_to_bills(self) -> None:
        """Navigate to bill history page.

        Workflow:
        1. Navigate to bill dashboard
        2. Select first consumer
        3. Click view history button

        Raises:
            BrowserAutomationException: If navigation fails
        """
        self.log.info("Starting bill navigation workflow")

        try:
            # Navigate to bill dashboard
            await navigate_to_bill_dashboard(self.page)

            # Select consumer and view history
            await select_consumer_and_view_history(self.page)

            self.log.info("Successfully navigated to bill history")

        except Exception as e:
            self.log.error("Bill navigation failed", error=str(e), exc_info=True)
            raise BrowserAutomationException(f"Failed to navigate to bills: {str(e)}")

    async def get_available_bills(self) -> list[dict]:
        """Get list of available bills from billing details table.

        Returns:
            List of bill dictionaries with keys:
                - bill_id: Bill identifier (date string)
                - bill_date: Bill date string
                - bill_amount: Bill amount string
                - due_date: Due date string
                - row_index: Row index in table (for download)

        Raises:
            BrowserAutomationException: If extraction fails
        """
        self.log.info("Extracting available bills from page")

        try:
            bills = await extract_bill_list_from_table(self.page)
            self.log.info(f"Successfully extracted {len(bills)} bills")

            return bills

        except Exception as e:
            self.log.error("Bill extraction failed", error=str(e), exc_info=True)
            raise BrowserAutomationException(f"Failed to extract bill list: {str(e)}")

    async def download_bill(self, bill_info: dict) -> str:
        """Download single bill HTML content.

        Args:
            bill_info: Bill information dictionary with 'row_index' key

        Returns:
            Bill HTML content as string

        Raises:
            BrowserAutomationException: If download fails
        """
        row_index = bill_info.get("row_index")
        if row_index is None:
            raise BrowserAutomationException("bill_info must contain 'row_index' key")

        self.log.info(f"Downloading bill at row index {row_index}")

        try:
            success, result = await download_bill_by_row_index(self.page, row_index)

            if not success or not result:
                raise BrowserAutomationException(f"Failed to download bill: {result}")

            self.log.info(f"Successfully downloaded bill (size: {len(result)} bytes)")
            return result

        except BrowserAutomationException as e:
            raise e
        except Exception as e:
            raise BrowserAutomationException(f"Bill download failed: {str(e)}")

    async def get_bill_history_html(self) -> str:
        """Get the HTML content of the current bill history page.

        This captures the entire page HTML from the bill history table view,
        which includes all bills visible on the page.

        Returns:
            HTML content as string

        Raises:
            BrowserAutomationException: If unable to get page HTML
        """
        self.log.info("Extracting bill history page HTML")

        try:
            # Get the full page HTML content from the underlying Playwright page
            html_content = await self.page.page.content()

            if not html_content or len(html_content) < 100:
                raise BrowserAutomationException(
                    "Page HTML content is empty or too small"
                )

            self.log.info(
                f"Successfully extracted page HTML (size: {len(html_content)} bytes)"
            )
            return html_content

        except Exception as e:
            self.log.error("Failed to extract bill history HTML", error=str(e))
            raise BrowserAutomationException(
                f"Failed to extract bill history HTML: {str(e)}"
            )
