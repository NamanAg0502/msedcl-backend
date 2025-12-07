"""Registration automation for MSEDCL portal.

This module handles the registration workflow automation including OTP verification.
"""

import time

from playwright.async_api import Page

from src.automation.browser import PageHelper
from src.automation.otp import OTPFetcher
from src.automation.portal.base_automation import BasePortalAutomation
from src.core.config import settings
from src.utils.exceptions import BrowserAutomationException, OTPError


class RegistrationAutomation(BasePortalAutomation):
    """Handles MSEDCL portal registration automation.

    This class manages:
    - Navigation to registration page
    - Form filling with consumer details
    - OTP generation and verification
    - Registration submission
    """

    # Registration form selectors
    SELECTORS = {
        "consumer_id_input": "input[name='consumerNumber']",
        "mobile_number_input": "input[name='mobileNumber']",
        "email_input": "input[name='email']",
        "generate_otp_btn": "button#btnGenerateOTP",
        "otp_input": "input[id='txtEmailOTP']",
        "login_name_input": "input[name='loginName']",
        "password_input": "input[id='password']",
        "confirm_password_input": "input[id='confirmPassword']",
        "submit_btn": "button#submitButton",
    }

    def __init__(self, otp_fetcher: OTPFetcher):
        """Initialize registration automation.

        Args:
            otp_fetcher: OTPFetcher instance for retrieving OTPs from email
        """
        super().__init__()
        self.otp_fetcher = otp_fetcher

    async def navigate_to_portal(self, page: Page) -> None:
        """Navigate to MSEDCL registration page.

        Args:
            page: Playwright Page instance

        Raises:
            BrowserAutomationException: If navigation fails
        """
        try:
            self.log.info(
                "Navigating to registration page",
                url=settings.MSEDCL_REGISTRATION_URL,
            )

            page_helper = self._create_page_helper(page)
            await page_helper.goto(
                settings.MSEDCL_REGISTRATION_URL, wait_until="networkidle"
            )

            self.log.info("Successfully navigated to registration page")

        except Exception as e:
            self.log.error(
                "Failed to navigate to registration page",
                error=str(e),
                exc_info=True,
            )
            raise BrowserAutomationException(
                f"Failed to navigate to registration page: {str(e)}"
            )

    async def fill_and_submit_form(
        self,
        page: Page,
        consumer_number: str,
        mobile_number: str,
        email: str,
        login_name: str,
        password: str,
    ) -> None:
        """Fill registration form and submit.

        This method performs the complete registration flow:
        1. Fill consumer details (number, mobile, email)
        2. Click Generate OTP button
        3. Fetch OTP from email
        4. Fill OTP, login name, and password
        5. Submit registration

        Args:
            page: Playwright Page instance
            consumer_number: MSEDCL consumer number (12 digits)
            mobile_number: Mobile number
            email: Email address for OTP
            login_name: Desired login username
            password: Account password

        Raises:
            BrowserAutomationException: If form filling or submission fails
            OTPError: If OTP retrieval fails
        """
        try:
            self.log.info("Filling registration form", consumer_number=consumer_number)

            page_helper = self._create_page_helper(page)

            # Fill consumer details
            await self._fill_consumer_details(
                page_helper, consumer_number, mobile_number, email
            )

            # Generate and fetch OTP
            otp_timestamp = await self._generate_otp(page_helper)
            otp = await self._fetch_otp(email, otp_timestamp)

            # Fill credentials and submit
            await self._fill_credentials_and_submit(
                page_helper, otp, login_name, password
            )

            self.log.info("Registration form submitted successfully")

        except (BrowserAutomationException, OTPError):
            raise
        except Exception as e:
            self.log.error(
                "Failed to fill registration form",
                error=str(e),
                exc_info=True,
            )
            raise BrowserAutomationException(
                f"Failed to fill registration form: {str(e)}"
            )

    async def _fill_consumer_details(
        self,
        page_helper: PageHelper,
        consumer_number: str,
        mobile_number: str,
        email: str,
    ) -> None:
        """Fill consumer number, mobile, and email fields.

        Args:
            page_helper: PageHelper instance
            consumer_number: Consumer number
            mobile_number: Mobile number
            email: Email address
        """
        self.log.debug("Filling consumer details")

        await page_helper.wait_and_fill(
            self.SELECTORS["consumer_id_input"],
            consumer_number,
            timeout=10000,
        )

        await page_helper.wait_and_fill(
            self.SELECTORS["mobile_number_input"],
            mobile_number,
            timeout=10000,
        )

        await page_helper.wait_and_fill(
            self.SELECTORS["email_input"],
            email,
            timeout=10000,
        )

        self.log.debug("Consumer details filled")

    async def _generate_otp(self, page_helper: PageHelper) -> float:
        """Click Generate OTP button and return timestamp.

        Sets up dialog listener to handle any confirmation dialogs.

        Args:
            page_helper: PageHelper instance

        Returns:
            Timestamp when OTP was generated (for email filtering)
        """
        self.log.debug("Generating OTP")

        # Set up dialog listener
        dialog_accepted = False

        async def handle_dialog(dialog):
            nonlocal dialog_accepted
            self.log.info(
                "Dialog detected after Generate OTP",
                type=dialog.type,
                message=dialog.message,
            )
            await dialog.accept()
            dialog_accepted = True
            self.log.debug("Dialog accepted")

        page_helper.page.on("dialog", handle_dialog)

        # Capture timestamp before clicking
        otp_timestamp = time.time()

        # Click Generate OTP button
        await page_helper.wait_and_click(
            self.SELECTORS["generate_otp_btn"],
            timeout=10000,
        )

        # Wait for dialog to be handled
        await page_helper.page.wait_for_timeout(1000)

        # Remove listener
        page_helper.page.remove_listener("dialog", handle_dialog)

        if dialog_accepted:
            self.log.debug("Dialog was handled")

        self.log.info("OTP generation initiated", timestamp=otp_timestamp)

        # Wait for OTP email to arrive
        await page_helper.page.wait_for_timeout(10000)

        return otp_timestamp

    async def _fetch_otp(self, email: str, otp_timestamp: float) -> str:
        """Fetch OTP from email.

        Args:
            email: Email address where OTP was sent
            otp_timestamp: Timestamp when OTP was generated

        Returns:
            OTP string

        Raises:
            OTPError: If OTP retrieval fails
        """
        try:
            self.log.info("Fetching OTP from email", email=email)

            otp = await self.otp_fetcher.fetch_otp(
                target_email=email,
                timeout_seconds=settings.OTP_TIMEOUT_SECONDS,
                poll_interval=settings.OTP_POLL_INTERVAL,
                after_timestamp=otp_timestamp,
            )

            if not otp:
                raise OTPError("OTP not found in email")

            self.log.info("OTP received successfully", otp_length=len(otp))
            return otp

        except OTPError:
            raise
        except Exception as e:
            self.log.error("Failed to fetch OTP", error=str(e), exc_info=True)
            raise OTPError(f"Failed to fetch OTP: {str(e)}")

    async def _fill_credentials_and_submit(
        self,
        page_helper: PageHelper,
        otp: str,
        login_name: str,
        password: str,
    ) -> None:
        """Fill OTP, login name, password and submit registration.

        Args:
            page_helper: PageHelper instance
            otp: OTP from email
            login_name: Login username
            password: Account password
        """
        self.log.debug("Filling credentials and submitting")

        # Fill OTP
        await page_helper.wait_and_fill(
            self.SELECTORS["otp_input"],
            otp,
            timeout=10000,
        )

        # Fill login name
        await page_helper.wait_and_fill(
            self.SELECTORS["login_name_input"],
            login_name,
            timeout=10000,
        )

        # Fill password
        await page_helper.wait_and_fill(
            self.SELECTORS["password_input"],
            password,
            timeout=10000,
        )

        # Fill confirm password
        await page_helper.wait_and_fill(
            self.SELECTORS["confirm_password_input"],
            password,
            timeout=10000,
        )

        # Submit form
        await page_helper.wait_and_click(
            self.SELECTORS["submit_btn"],
            timeout=10000,
        )

        # Wait for navigation after submission
        await page_helper.wait_for_navigation(timeout=10000)

        self.log.debug("Registration submitted")
