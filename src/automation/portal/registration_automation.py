"""Registration automation for MSEDCL portal.

This module handles the registration workflow automation including OTP verification.
"""

from typing import Optional, Union

from playwright.async_api import Page

from src.automation.browser import PageHelper
from src.automation.otp_service import OTPService, OTPType
from src.automation.portal.base_automation import BasePortalAutomation
from src.core.config import settings
from src.utils.exceptions import BrowserAutomationException, OTPError


class RegistrationAutomation(BasePortalAutomation):
    """Handles MSEDCL portal registration automation.

    This class manages:
    - Navigation to registration page
    - Form filling with consumer details
    - OTP generation and verification (using IMAP IDLE)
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

    def __init__(self, otp_service: OTPService):
        """Initialize registration automation.

        Args:
            otp_service: OTPService instance for retrieving OTPs from email
        """
        super().__init__()
        self.otp_service = otp_service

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
        login_name_generator: callable = None,
        max_login_retries: int = 3,
    ) -> str:
        """Fill registration form and submit.

        This method performs the complete registration flow:
        1. Connect to IMAP and mark watermark (parallel with form fill)
        2. Fill consumer details (number, mobile, email)
        3. Click Generate OTP button
        4. Wait for OTP using IMAP IDLE (instant push notification)
        5. Fill OTP, login name, and password
        6. Submit registration
        7. If login name collision, retry with new login name (same OTP)

        Args:
            page: Playwright Page instance
            consumer_number: MSEDCL consumer number (12 digits)
            mobile_number: Mobile number
            email: Email address for OTP
            login_name: Desired login username
            password: Account password
            login_name_generator: Async callable that returns a new unique login name
            max_login_retries: Max retries for login name collision (default 3)

        Returns:
            The login name that was successfully used

        Raises:
            BrowserAutomationException: If form filling or submission fails
            OTPError: If OTP retrieval fails
        """
        try:
            self.log.info("Filling registration form", consumer_number=consumer_number)

            page_helper = self._create_page_helper(page)

            # Connect to IMAP if not already connected
            if not self.otp_service._connected:
                await self.otp_service.connect(email)

            # Fill consumer details
            await self._fill_consumer_details(
                page_helper, consumer_number, mobile_number, email
            )

            # Mark watermark BEFORE clicking Generate OTP (instant - no fetch)
            await self.otp_service.mark_watermark()

            # Generate OTP
            otp_success = await self._generate_otp(page_helper)
            if not otp_success:
                raise BrowserAutomationException(
                    "Failed to generate OTP - validation error detected. "
                    "Please check that all fields (consumer number, mobile, email) are filled correctly."
                )

            # Wait for OTP using IMAP IDLE (push notification - much faster!)
            otp = await self._fetch_otp()

            # Try to submit with login name, retry on collision
            current_login_name = login_name
            for attempt in range(1, max_login_retries + 1):
                self.log.info(
                    f"Submitting registration (attempt {attempt}/{max_login_retries})",
                    login_name=current_login_name,
                )

                # Fill credentials and submit
                (
                    registration_success,
                    error_message,
                ) = await self._fill_credentials_and_submit(
                    page_helper, otp, current_login_name, password
                )

                if registration_success:
                    self.log.info(
                        "Registration form submitted successfully",
                        login_name=current_login_name,
                    )
                    return current_login_name

                # Check if it's a login name collision
                error_lower = (error_message or "").lower()
                if (
                    "login name already exist" in error_lower
                    or "already exist" in error_lower
                ):
                    if login_name_generator and attempt < max_login_retries:
                        self.log.warning(
                            "Login name collision, generating new name",
                            old_login_name=current_login_name,
                        )
                        current_login_name = await login_name_generator()
                        self.log.info(
                            "Retrying with new login name",
                            new_login_name=current_login_name,
                        )
                        continue
                    else:
                        raise BrowserAutomationException(
                            f"Login name collision after {attempt} attempts: {error_message}"
                        )
                else:
                    raise BrowserAutomationException(
                        f"Registration failed: {error_message or 'Unknown error'}"
                    )

            raise BrowserAutomationException(
                f"Registration failed after {max_login_retries} attempts"
            )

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
        """Fill consumer number, mobile, and email fields."""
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

    async def _generate_otp(self, page_helper: PageHelper) -> bool:
        """Click Generate OTP button and return success status.

        Sets up dialog listener to detect validation errors.

        Returns:
            True if OTP generated successfully, False if validation error detected
        """
        self.log.debug("Generating OTP")

        # Set up dialog listener to handle multiple dialogs
        dialog_messages = []

        async def handle_dialog(dialog):
            self.log.info(
                "Dialog detected after Generate OTP",
                type=dialog.type,
                message=dialog.message,
            )
            dialog_messages.append(dialog.message)
            await dialog.accept()
            self.log.debug("Dialog accepted")

        page_helper.page.on("dialog", handle_dialog)

        # Click Generate OTP button
        try:
            await page_helper.page.wait_for_selector(
                self.SELECTORS["generate_otp_btn"],
                state="visible",
                timeout=10000,
            )
            await page_helper.page.click(
                self.SELECTORS["generate_otp_btn"],
                timeout=5000,
            )
            self.log.debug(
                "Element clicked", selector=self.SELECTORS["generate_otp_btn"]
            )
        except Exception as e:
            if dialog_messages:
                self.log.debug(
                    "Click may have been interrupted by dialog, continuing..."
                )
            else:
                raise

        # Wait for dialogs to be processed
        await page_helper.page.wait_for_timeout(2000)

        # Remove listener
        page_helper.page.remove_listener("dialog", handle_dialog)

        # Check if any dialog was a validation error
        success_indicators = [
            "otp has been sent",
            "do you want to continue",
            "will get otp",
        ]
        error_indicators = [
            "please enter valid",
            "invalid",
            "already exist",
            "error",
            "required field",
            "missing",
        ]

        for msg in dialog_messages:
            msg_lower = msg.lower()

            # First check if it's a success/confirmation message
            is_success = any(ind in msg_lower for ind in success_indicators)
            if is_success:
                self.log.debug("Success/confirmation dialog handled", message=msg)
                continue

            # Then check if it's an error
            is_error = any(ind in msg_lower for ind in error_indicators)
            if is_error:
                self.log.warning("Validation error dialog detected", message=msg)
                return False
            else:
                self.log.debug("Dialog handled", message=msg)

        self.log.info("OTP generation initiated")

        # Brief wait for email to be sent (not the full delivery time)
        await page_helper.page.wait_for_timeout(1000)

        return True

    async def _fetch_otp(self) -> str:
        """Fetch registration OTP using IMAP IDLE.

        Uses the pre-connected OTPService with watermark for fast retrieval.

        Returns:
            OTP string

        Raises:
            OTPError: If OTP retrieval fails
        """
        try:
            self.log.info("Waiting for OTP with IMAP IDLE")

            otp = await self.otp_service.wait_for_otp(
                otp_type=OTPType.REGISTRATION,
                timeout_seconds=settings.OTP_TIMEOUT_SECONDS,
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
    ) -> tuple[bool, Union[str, None]]:
        """Fill OTP, login name, password and submit registration.

        Returns:
            Tuple of (success, error_message)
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

        # Set up dialog listener to detect registration failures
        dialog_accepted = False
        dialog_message = None

        async def handle_dialog(dialog):
            nonlocal dialog_accepted, dialog_message
            self.log.info(
                "Dialog detected after Registration Submit",
                type=dialog.type,
                message=dialog.message,
            )
            dialog_message = dialog.message
            await dialog.accept()
            dialog_accepted = True
            self.log.debug("Dialog accepted")

        page_helper.page.on("dialog", handle_dialog)

        # Submit form
        await page_helper.wait_and_click(
            self.SELECTORS["submit_btn"],
            timeout=10000,
        )

        # Wait briefly for dialog or navigation
        await page_helper.page.wait_for_timeout(2000)

        # Remove listener
        page_helper.page.remove_listener("dialog", handle_dialog)

        # Check if dialog was detected (indicates registration failure)
        if dialog_accepted:
            self.log.warning(
                "Registration failure dialog detected", message=dialog_message
            )
            return (False, dialog_message)

        # Try to wait for navigation (confirms success)
        try:
            await page_helper.wait_for_navigation(timeout=10000)
            self.log.info("Registration navigation successful")
        except Exception as e:
            self.log.debug(
                "Navigation wait timed out, but registration may still be successful",
                error=str(e),
            )

        self.log.debug("Registration submitted successfully")
        return (True, None)
