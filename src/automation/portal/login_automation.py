"""Login automation for MSEDCL portal.

This module handles the login workflow automation including CAPTCHA solving and OTP verification.
"""

import time
from typing import Optional, Tuple

from playwright.async_api import Page

from src.automation.browser import PageHelper
from src.automation.captcha import CaptchaExtractor, CaptchaSolver
from src.automation.otp import OTPFetcher
from src.automation.portal.base_automation import BasePortalAutomation
from src.core.config import settings
from src.utils.exceptions import (
    BrowserAutomationException,
    CAPTCHAException,
    OTPError,
)


class LoginAutomation(BasePortalAutomation):
    """Handles MSEDCL portal login automation.

    This class manages:
    - Navigation to login page
    - Credentials filling
    - CAPTCHA solving
    - OTP generation and verification
    - Login submission
    """

    # Login form selectors
    SELECTORS = {
        "login_name_input": "input[name='loginId'], input[id='loginId'], input[name='loginName'], input[id*='loginName'], input[placeholder*='Login']",
        "password_input": "input[name='password'], input[type='password'], input[id*='password'], input[placeholder*='Password']",
        "captcha_img": "canvas#captcha, canvas[id*='captcha'], div#divCaptcha canvas, img#captchaImage, img[alt*='captcha'], img[src*='captcha'], img[src*='Captcha'], img[id*='captcha'], img[id*='Captcha']",
        "captcha_input": "input[id='txtInput'], input[name='captchaInput'], input[id*='captcha'], input[placeholder*='Captcha']",
        "generate_otp_btn": "button#loginButton, button#generateOtpBtn, input[type='submit'][value*='Generate OTP'], button[value*='Generate OTP'], input[value*='Generate OTP']",
        "otp_input": "input[id='txtOTP'], input[name='txtOTP'], input[name='txtEmailOTP'], input[id='txtEmailOTP'], input[name='emailOtp'], input[id='emailOtp'], input[id*='emailOtp'], input[id*='EmailOtp'], input[id*='OTP'], input[id*='otp'], input[placeholder*='OTP'], input[placeholder*='otp'], input[type='text']:not([id='loginId']):not([id='password']):not([id='txtInput'])",
        "login_btn": "button#loginButtonOTP, button#loginBtn, input[type='submit'][value*='Login'], button[value*='Login']",
    }

    def __init__(self, captcha_solver: CaptchaSolver, otp_fetcher: OTPFetcher):
        """Initialize login automation.

        Args:
            captcha_solver: CaptchaSolver instance for CAPTCHA solving
            otp_fetcher: OTPFetcher instance for retrieving OTPs from email
        """
        super().__init__()
        self.captcha_solver = captcha_solver
        self.otp_fetcher = otp_fetcher

    async def navigate_to_portal(self, page: Page) -> None:
        """Navigate to MSEDCL login page.

        Args:
            page: Playwright Page instance

        Raises:
            BrowserAutomationException: If navigation fails
        """
        try:
            self.log.info("Navigating to login page", url=settings.MSEDCL_LOGIN_URL)

            page_helper = self._create_page_helper(page)
            await page_helper.goto(settings.MSEDCL_LOGIN_URL, wait_until="networkidle")

            self.log.info("Successfully navigated to login page")

        except Exception as e:
            self.log.error(
                "Failed to navigate to login page", error=str(e), exc_info=True
            )
            raise BrowserAutomationException(
                f"Failed to navigate to login page: {str(e)}"
            )

    async def fill_credentials(
        self, page: Page, login_name: str, password: str
    ) -> None:
        """Fill login credentials (username and password).

        Args:
            page: Playwright Page instance
            login_name: Login username
            password: Login password

        Raises:
            BrowserAutomationException: If filling credentials fails
        """
        try:
            self.log.info("Filling login credentials", login_name=login_name)

            page_helper = self._create_page_helper(page)

            # Fill login name
            await page_helper.wait_and_fill(
                self.SELECTORS["login_name_input"], login_name, timeout=10000
            )
            self.log.debug("Login name filled")

            # Fill password
            await page_helper.wait_and_fill(
                self.SELECTORS["password_input"], password, timeout=10000
            )
            self.log.debug("Password filled")

            self.log.info("Login credentials filled successfully")

        except Exception as e:
            self.log.error(
                "Failed to fill login credentials", error=str(e), exc_info=True
            )
            raise BrowserAutomationException(
                f"Failed to fill credentials: {str(e)}"
            )

    async def solve_captcha(self, page: Page) -> str:
        """Solve CAPTCHA on login page.

        Args:
            page: Playwright Page instance

        Returns:
            Solved CAPTCHA text

        Raises:
            CAPTCHAException: If CAPTCHA solving fails
        """
        try:
            self.log.info("Solving CAPTCHA")

            page_helper = self._create_page_helper(page)

            # Extract CAPTCHA image
            captcha_image_bytes = await CaptchaExtractor.extract_from_page(
                page, self.SELECTORS["captcha_img"]
            )

            # Solve CAPTCHA
            captcha_text, confidence = await self.captcha_solver.solve(
                captcha_image_bytes
            )

            if not captcha_text:
                raise CAPTCHAException("CAPTCHA solving returned empty text")

            self.log.info(
                "CAPTCHA solved successfully",
                text=captcha_text,
                confidence=confidence,
            )

            return captcha_text

        except CAPTCHAException:
            raise
        except Exception as e:
            self.log.error("Failed to solve CAPTCHA", error=str(e), exc_info=True)
            raise CAPTCHAException(f"Failed to solve CAPTCHA: {str(e)}")

    async def generate_otp(self, page: Page, captcha_solution: str) -> tuple[bool, Optional[float]]:
        """Fill CAPTCHA solution and click Generate OTP button.

        This method detects if CAPTCHA was invalid by listening for error dialogs.

        Args:
            page: Playwright Page instance
            captcha_solution: Solved CAPTCHA text

        Returns:
            Tuple of (success, timestamp):
            - success: True if OTP generated successfully, False if invalid CAPTCHA
            - timestamp: Unix timestamp when OTP button was clicked (None if failed)

        Raises:
            BrowserAutomationException: If operation fails
        """
        try:
            self.log.info("Generating OTP with CAPTCHA solution")

            page_helper = self._create_page_helper(page)

            # Fill CAPTCHA solution
            await page_helper.wait_and_fill(
                self.SELECTORS["captcha_input"], captcha_solution, timeout=10000
            )
            self.log.debug("CAPTCHA solution filled")

            # Set up dialog listener to detect invalid CAPTCHA
            dialog_accepted = False
            dialog_message = None

            async def handle_dialog(dialog):
                nonlocal dialog_accepted, dialog_message
                self.log.info(
                    "Dialog detected after Generate OTP",
                    type=dialog.type,
                    message=dialog.message,
                )
                dialog_message = dialog.message
                await dialog.accept()
                dialog_accepted = True
                self.log.debug("Dialog accepted")

            page.on("dialog", handle_dialog)

            # Click Generate OTP button and capture timestamp
            await page_helper.wait_and_click(
                self.SELECTORS["generate_otp_btn"], timeout=10000
            )
            otp_timestamp = time.time()  # Capture timestamp right after click
            self.log.debug("Generate OTP button clicked")

            # Wait briefly for dialog to appear
            await page.wait_for_timeout(1000)

            # Remove listener
            page.remove_listener("dialog", handle_dialog)

            # Check if dialog was detected (indicates invalid CAPTCHA)
            if dialog_accepted:
                self.log.warning(
                    "Invalid CAPTCHA dialog detected", message=dialog_message
                )
                return (False, None)

            self.log.info("OTP generation successful")
            return (True, otp_timestamp)

        except Exception as e:
            self.log.error("Failed to generate OTP", error=str(e), exc_info=True)
            raise BrowserAutomationException(f"Failed to generate OTP: {str(e)}")

    async def fetch_otp(self, email: str, timestamp: float = None) -> str:
        """Fetch OTP from email.

        Args:
            email: Email address where OTP was sent
            timestamp: Optional timestamp when OTP was generated (defaults to 15s ago)

        Returns:
            OTP string

        Raises:
            OTPError: If OTP retrieval fails
        """
        try:
            # Default to 15 seconds ago to account for clock skew
            if timestamp is None:
                timestamp = time.time() - 15

            self.log.info("Fetching OTP from email", email=email, timestamp=timestamp)

            otp = await self.otp_fetcher.fetch_otp(
                target_email=email,
                timeout_seconds=settings.OTP_TIMEOUT_SECONDS,
                poll_interval=settings.OTP_POLL_INTERVAL,
                after_timestamp=timestamp,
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

    async def submit_otp(self, page: Page, otp: str) -> bool:
        """Fill OTP and submit login form.

        This method detects if OTP was invalid by listening for error dialogs.

        Args:
            page: Playwright Page instance
            otp: OTP from email

        Returns:
            True if login successful (no error dialog)
            False if error dialog appeared (invalid OTP)

        Raises:
            BrowserAutomationException: If filling OTP or submitting fails
        """
        try:
            self.log.info("Submitting OTP for login")

            page_helper = self._create_page_helper(page)

            # Set up dialog listener to detect invalid OTP
            dialog_accepted = False
            dialog_message = None

            async def handle_dialog(dialog):
                nonlocal dialog_accepted, dialog_message
                self.log.info(
                    "Dialog detected after Login",
                    type=dialog.type,
                    message=dialog.message,
                )
                dialog_message = dialog.message
                await dialog.accept()
                dialog_accepted = True
                self.log.debug("Dialog accepted")

            # Fill OTP
            await page_helper.wait_and_fill(
                self.SELECTORS["otp_input"], otp, timeout=10000
            )
            self.log.debug("OTP filled")

            # Add dialog listener
            page.on("dialog", handle_dialog)

            # Click Login button
            await page_helper.wait_and_click(self.SELECTORS["login_btn"], timeout=10000)
            self.log.debug("Login button clicked")

            # Wait briefly for dialog or navigation
            await page.wait_for_timeout(2000)

            # Remove listener
            page.remove_listener("dialog", handle_dialog)

            # Check if dialog was detected (indicates invalid OTP)
            if dialog_accepted:
                self.log.warning("Invalid OTP dialog detected", message=dialog_message)
                return False

            # Try to wait for navigation (confirms success)
            try:
                await self._wait_for_navigation(page, timeout=5000)
                self.log.info("Login navigation successful")
            except Exception as e:
                self.log.debug(
                    "Navigation wait timed out, but OTP may still be valid", error=str(e)
                )

            self.log.info("Login submission successful")
            return True

        except Exception as e:
            self.log.error(
                "Failed to submit OTP for login", error=str(e), exc_info=True
            )
            raise BrowserAutomationException(f"Failed to submit OTP: {str(e)}")
